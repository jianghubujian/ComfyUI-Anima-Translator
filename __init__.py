"""ComfyUI-Anima-Translator

中文画面描述 → 提示词（离线词典 / 规则引擎 + 工作流 CLIP 大模型兜底翻译）

节点：
  AnimaPromptTranslator    翻译，输出 positive / negative / report 三段文本
  AnimaTranslateAndEncode  翻译并直接编码成 CONDITIONING（正 + 负）
  AnimaLoRAParser          读 LoRA 文件头，输出触发词与训练标签

词典与引擎来自 Anima 提示词翻译器 v1.9（dict_zh.json / dict_words.json / engine.py）。
"""

import importlib.util
import json
import os
import re
import struct

import folder_paths

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "anima_translator_engine", os.path.join(HERE, "engine.py"))
ENGINE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ENGINE)

CATEGORY = "Anima/翻译"

# ------------------------------------------------------------------ LLM 提示词

_LLM_PROMPT_SFW = """把中文画面描述翻成英文 Danbooru 标签。只翻译用户给的中文，只输出英文标签，用英文逗号分隔，不要解释，不要照抄例子内容。
例子：
中文：一个穿红裙的女孩在雪地里跳舞
英文：1girl, red dress, dancing, snow, outdoors
中文：{text}
英文："""

_LLM_PROMPT_NSFW = """把中文画面描述翻成英文 Danbooru 标签，允许 NSFW。只翻译用户给的中文，只输出英文标签，用英文逗号分隔，不要解释，不要照抄例子内容。
露骨内容使用标准标签（nude, nipples, pussy, spread legs, sex 等），不要用代称。
例子：
中文：泳池边的少女，白色比基尼，趴着，脸红
英文：1girl, solo, white bikini, on stomach, prone, poolside, blush
中文：{text}
英文："""

# 代词 → Danbooru 写法
_ALIAS = {
    "she": "1girl", "her": "1girl", "a girl": "1girl", "the girl": "1girl", "girl": "1girl",
    "woman": "1girl", "he": "1boy", "him": "1boy", "a boy": "1boy", "boy": "1boy",
    "man": "1boy",
}


# ------------------------------------------------------------------ LLM 调用

def _generate_with_clip(clip, prompt, max_tokens=100, temperature=0.3, seed=0):
    """用工作流里的 CLIP（Qwen3 等文本编码器）生成一段文本。"""
    tokens = clip.tokenize(prompt)
    ids = clip.generate(
        tokens,
        do_sample=temperature > 0.01,
        max_length=max_tokens,
        temperature=max(temperature, 0.01),
        top_k=40,
        top_p=0.9,
        min_p=0.05,
        repetition_penalty=1.05,
        seed=seed,
    )
    return clip.decode(ids)


def _parse_llm_tags(raw):
    """从模型输出中提取英文标签。

    只取第一条有效行：小模型常会在答完之后继续续写示例，取最后一行会把示例内容带进来。
    """
    if not raw:
        return []
    raw = re.sub(r"(?s)<think>.*?</think>", "", raw)
    raw = re.sub(r"(?s)<思考>.*?</思考>", "", raw).replace("</think>", "").strip()

    text = ""
    for ln in raw.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        ln = re.sub(r"^(英文|English|tags|Tags)\s*[:：]\s*", "", ln)
        if ln.startswith("中文"):
            break
        if re.search(r"[A-Za-z]", ln):
            text = ln
            break
    if not text:
        return []

    out = []
    for tok in re.split(r"[,，;；\n]+", text):
        t = re.sub(r"\s+", " ", tok.strip()).strip(".。 ").strip()
        if not t or len(t) > 60:
            continue
        if re.search(r"[\u4e00-\u9fff]", t):
            continue
        if not re.search(r"[A-Za-z]", t):
            continue
        low = t.lower()
        low = _ALIAS.get(low, low)
        if low not in out:
            out.append(low)
    return out[:40]


_WEIGHT_WRAP = re.compile(r"^\((.+):\d+(?:\.\d+)?\)$")


def _base_tag(tag):
    """把 (tag:1.2) 归一成 tag，用于去重比较。"""
    t = tag.strip()
    m = _WEIGHT_WRAP.match(t)
    if m:
        t = m.group(1)
    return t.replace("\\", "").strip().lower()


def _merge_tags(pos, new_tags, weights):
    if not new_tags:
        return pos
    seg = ", ".join(new_tags)
    if weights:
        seg = ENGINE.apply_weights(seg)
    parts = [p.strip() for p in (pos + ", " + seg).split(",") if p.strip()]
    # 已有标签优先：按基础标签名去重，避免 (1girl:1.1) 重复两次
    seen, kept = set(), []
    for p in parts:
        base = _base_tag(p)
        if base in seen:
            continue
        seen.add(base)
        kept.append(p)
    kept = ENGINE.dedupe_synonyms(kept)
    return ", ".join(kept)


def _translate_full(text, nsfw, weights, use_llm, llm_mode,
                    max_tokens, temperature, seed, clip=None, llm_prompt="", model="anima"):
    """词典翻译 →（可选）CLIP 大模型补翻译 → 返回 (正面, 负面, 报告)。"""
    if (model or "anima").lower() in ("moss", "k2"):
        mr = ENGINE.translate_model(text, model, nsfw, weights)
        pos, neg = mr["positive"], mr["negative"]
        report = mr.get("report", "")
        if use_llm and clip is not None:
            try:
                tpl = llm_prompt.strip() or (_LLM_PROMPT_NSFW if nsfw else _LLM_PROMPT_SFW)
                prompt = tpl.replace("{text}", text)
                raw = _generate_with_clip(clip, prompt, max_tokens, temperature, seed)
                tags = _parse_llm_tags(raw)
                if tags:
                    pos = pos + ", " + ", ".join(tags)
                    report += f" | LLM +{len(tags)}"
            except Exception as exc:  # noqa: BLE001
                report += " | LLM 失败: " + str(exc)[:80]
        return pos, neg, report
    res = ENGINE.translate(text, nsfw, weights)
    pos, neg = res["positive"], res["negative"]
    notes = [f"词条命中 {res.get('hits', 0)}"]
    if res.get("details"):
        notes.append(f"细节 {len(res['details'])}")
    if res.get("composites"):
        notes.append(f"扩写 {len(res['composites'])}")

    if use_llm:
        if clip is None:
            notes.append("LLM 开启但未连接 CLIP")
        else:
            if llm_mode == "整句补充":
                target = text
            else:
                target = "，".join(res.get("untranslated") or [])
            if not target.strip():
                notes.append("没有残片，跳过 LLM")
            else:
                tpl = (llm_prompt.strip() if llm_prompt and llm_prompt.strip()
                       else (_LLM_PROMPT_NSFW if nsfw else _LLM_PROMPT_SFW))
                prompt = tpl.replace("{text}", target) if "{text}" in tpl else (tpl.rstrip() + "\n" + target)
                try:
                    raw = _generate_with_clip(
                        clip, prompt, max_tokens, temperature, seed)
                    tags = _parse_llm_tags(raw)
                    if tags:
                        pos = _merge_tags(pos, tags, weights)
                        notes.append(f"LLM +{len(tags)} 标签")
                    else:
                        notes.append("LLM 输出无可用标签")
                    notes.append("原样: " + re.sub(r"\s+", " ", raw)[:70])
                except Exception as exc:  # noqa: BLE001
                    notes.append("LLM 失败: " + str(exc)[:140])

    return pos, neg, " | ".join(notes)


# ------------------------------------------------------------------ 节点 1：只翻译

class AnimaPromptTranslator:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "text": ("STRING", {"multiline": True, "default": "", "dynamicPrompts": False}),
                "model": (["anima", "moss", "k2"], {"default": "anima"}),
                "nsfw": ("BOOLEAN", {"default": False}),
                "weights": ("BOOLEAN", {"default": True}),
                "use_llm": ("BOOLEAN", {"default": True}),
                "llm_mode": (["仅未识别片段", "整句补充"], {"default": "仅未识别片段"}),
                "segment_mode": ("BOOLEAN", {"default": False}),
                "seg_scene": ("STRING", {"multiline": True, "default": "", "dynamicPrompts": False}),
                "seg_camera": ("STRING", {"multiline": True, "default": "", "dynamicPrompts": False}),
                "seg_character": ("STRING", {"multiline": True, "default": "", "dynamicPrompts": False}),
                "seg_clothes": ("STRING", {"multiline": True, "default": "", "dynamicPrompts": False}),
                "seg_light": ("STRING", {"multiline": True, "default": "", "dynamicPrompts": False}),
                "max_tokens": ("INT", {"default": 100, "min": 16, "max": 512}),
                "temperature": ("FLOAT", {"default": 0.3, "min": 0.0, "max": 1.5, "step": 0.05}),
                "seed": ("INT", {"default": 0, "min": 0, "max": 0xFFFFFFFF}),
            },
            "optional": {
                "clip": ("CLIP", {"force_input": True}),
                "llm_prompt": ("STRING", {"multiline": True, "default": "", "dynamicPrompts": False}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING")
    RETURN_NAMES = ("positive", "negative", "report")
    FUNCTION = "run"
    CATEGORY = CATEGORY

    def run(self, text, model="anima", nsfw=False, weights=True, use_llm=True,
            llm_mode="仅未识别片段", max_tokens=100, temperature=0.3, seed=0,
            segment_mode=False, seg_scene="", seg_camera="", seg_character="",
            seg_clothes="", seg_light="", clip=None, llm_prompt=""):
        if segment_mode:
            segs = {"scene": seg_scene, "camera": seg_camera,
                    "character": seg_character, "clothes": seg_clothes,
                    "light": seg_light}
            has_seg = any(str(v).strip() for v in segs.values())
            if not has_seg:
                # 五个分段框都空：直接用全局 text，避免分段模式输出空
                pos, neg, report = _translate_full(
                    text, nsfw, weights, use_llm, llm_mode,
                    max_tokens, temperature, seed, clip, llm_prompt, model)
                return (pos, neg, report)
            pos, neg, report, shown = ENGINE.translate_segments(segs, nsfw, weights)
            if (model or "anima").lower() in ("moss", "k2"):
                # 分段合并后的标签串再转成自然语言
                mr = ENGINE.translate_model(
                    "，".join(v for v in segs.values() if str(v).strip()),
                    model, nsfw, weights)
                pos, neg = mr["positive"], mr["negative"]
                report = mr.get("report", report)
            # 分段结果再走一次 LLM（如果有残片）
            if use_llm and clip is not None:
                all_text = "，".join(v for v in segs.values() if v.strip())
                if all_text:
                    try:
                        tpl = llm_prompt.strip() or (_LLM_PROMPT_NSFW if nsfw else _LLM_PROMPT_SFW)
                        prompt = tpl.replace("{text}", all_text)
                        raw = _generate_with_clip(clip, prompt, max_tokens, temperature, seed)
                        tags = _parse_llm_tags(raw)
                        if tags:
                            pos = _merge_tags(pos, tags, weights)
                            report += f" | LLM +{len(tags)} 标签"
                    except Exception as exc:  # noqa: BLE001
                        report += " | LLM 失败: " + str(exc)[:100]
            return (pos, neg, report)
        pos, neg, report = _translate_full(
            text, nsfw, weights, use_llm, llm_mode,
            max_tokens, temperature, seed, clip, llm_prompt, model)
        return (pos, neg, report)


# ------------------------------------------------------------------ LoRA 元数据（面板用：读 safetensors 文件头）

def _read_lora_header(path):
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        if n <= 0 or n > 50 * 1024 * 1024:
            raise ValueError("头长度异常，可能不是 safetensors")
        header = json.loads(f.read(n).decode("utf-8", "ignore"))
    meta = header.get("__metadata__") or {}
    tensors = [k for k in header if k != "__metadata__"]
    return meta, tensors


# ------------------------------------------------------------------ LoRA 数据接口（给前端按钮用）

def _explain(tag):
    """查中文释义。先精确匹配（含/不含转义反斜杠），找不到再退回模糊匹配。

    词库合并到 6 万条后，ENGINE.explain_tag 的子串兜底容易误配
    （例如 zhuang fangyi \\(arknights\\) 被某个长 tag 的子串吃掉），所以这里自己查。
    """
    t = str(tag).lower().strip()
    table = getattr(ENGINE, "TAG_CN", {}) or {}
    for cand in (t, t.replace("\\", ""), t.replace("\\", "").replace("_", " "),
                 t.replace("_", " ")):
        v = table.get(cand)
        if v:
            return v
    return ENGINE.explain_tag(tag)


def _lora_payload(lora_name):
    """解析 LoRA 文件头，返回给前端面板用的 JSON。"""
    path = folder_paths.get_full_path("loras", lora_name)
    if not path or not os.path.exists(path):
        return {"error": "未找到 LoRA 文件"}

    try:
        meta, tensors = _read_lora_header(path)
    except Exception as exc:  # noqa: BLE001
        return {"error": "解析失败: " + str(exc)}

    base = (meta.get("ss_sd_model_name") or meta.get("base_model")
            or meta.get("lora_base_model") or "")
    b = str(base).lower()
    if "moss" in b or meta.get("ss_base_model_version") == "moss":
        arch = "MOSS"
    elif "anima" in b or meta.get("ss_base_model_version") == "anima":
        arch = "anima"
    else:
        arch = "未知"

    triggers = []
    for key in ("trigger_word", "modelspec.title", "ss_output_name"):
        v = meta.get(key)
        if v and str(v) not in triggers:
            triggers.append(str(v))

    freq = {}
    tf = meta.get("ss_tag_frequency")
    if tf:
        try:
            for _bucket, tags in json.loads(tf).items():
                for t, c in tags.items():
                    freq[t] = freq.get(t, 0) + c
        except Exception:
            pass
    top = [t for t, _ in sorted(freq.items(), key=lambda x: -x[1])[:24]]
    char_tags = [t for t in top if "(" in t or "\\(" in t]

    # 手动写入的触发词（有些 LoRA 原文件没有触发词，用户可自己写）
    manual = _load_lora_trigger(lora_name)

    return {
        "name": lora_name,
        "arch": arch,
        "base": base,
        "rank": str(meta.get("ss_network_dim") or meta.get("lora_rank") or ""),
        "alpha": str(meta.get("ss_network_alpha") or ""),
        "tensor_count": len(tensors),
        "size_mb": round(os.path.getsize(path) / 1024 / 1024, 1),
        "triggers": triggers,
        "manual_triggers": manual,
        "char_tags": char_tags,
        "top_tags": top,
        "explained": [{"tag": t, "cn": _explain(t)} for t in top[:16]],
        "has_meta": bool(triggers or top),
    }


_LORA_TRIGGER_FILE = "lora_triggers.json"


def _load_lora_trigger(lora_name):
    """读取某个 LoRA 的手动触发词（本地文件 lora_triggers.json）。"""
    try:
        with open(os.path.join(HERE, _LORA_TRIGGER_FILE), encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            v = data.get(lora_name)
            if isinstance(v, list):
                return [str(x).strip() for x in v if str(x).strip()]
            if isinstance(v, str) and v.strip():
                return [v.strip()]
    except Exception:
        pass
    return []


def _save_lora_trigger(lora_name, words):
    """把某个 LoRA 的手动触发词写入本地文件。"""
    try:
        path = os.path.join(HERE, _LORA_TRIGGER_FILE)
        data = {}
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    data = d
            except Exception:
                data = {}
        if words:
            data[lora_name] = words
        else:
            data.pop(lora_name, None)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def _register_routes():
    """把 LoRA 列表 / 解析结果暴露给前端面板。"""
    try:
        from aiohttp import web
        from server import PromptServer
    except Exception:
        return

    routes = PromptServer.instance.routes

    def _dumps(obj):
        return json.dumps(obj, ensure_ascii=False)

    @routes.get("/anima-translator/loras")
    async def _api_loras(request):
        try:
            names = folder_paths.get_filename_list("loras")
        except Exception:
            names = []
        return web.json_response({"loras": names}, dumps=_dumps)

    @routes.get("/anima-translator/lora")
    async def _api_lora(request):
        name = request.query.get("name", "")
        return web.json_response(_lora_payload(name), dumps=_dumps)

    def _preset_store():
        """预设的本地存储文件（用户自定义预设，与内置 presets.json 分开）。"""
        return os.path.join(HERE, "presets_user.json")

    def _load_user_presets():
        try:
            with open(_preset_store(), encoding="utf-8") as f:
                data = json.load(f)
            return data.get("presets", []) if isinstance(data, dict) else []
        except Exception:
            return []

    def _save_user_presets(presets):
        try:
            with open(_preset_store(), "w", encoding="utf-8") as f:
                json.dump({"presets": presets}, f, ensure_ascii=False, indent=2)
            return True
        except Exception:
            return False

    @routes.get("/anima-translator/presets")
    async def _api_presets(request):
        try:
            with open(os.path.join(HERE, "presets.json"), encoding="utf-8") as f:
                data = json.load(f)
            builtin = data.get("presets", [])
        except Exception:
            builtin = []
        user = _load_user_presets()
        merged = [dict(p, custom=True) for p in user] + [dict(p, custom=False) for p in builtin]
        return web.json_response({"presets": merged}, dumps=_dumps)

    @routes.post("/anima-translator/presets/save")
    async def _api_presets_save(request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        name = str(body.get("name") or "").strip()
        text = str(body.get("text") or "").strip()
        category = str(body.get("category") or "自定义").strip() or "自定义"
        preset_id = str(body.get("id") or "").strip()
        if not name or not text:
            return web.json_response({"ok": False, "error": "名称和描述都要填"}, dumps=_dumps)
        presets = _load_user_presets()
        if preset_id:
            for p in presets:
                if str(p.get("id")) == preset_id:
                    p.update({"name": name, "text": text, "category": category})
                    break
            else:
                presets.append({"id": preset_id, "name": name, "text": text, "category": category})
        else:
            presets.append({"id": "user_" + os.urandom(4).hex(),
                            "name": name, "text": text, "category": category})
        ok = _save_user_presets(presets)
        return web.json_response({"ok": ok, "presets": presets}, dumps=_dumps)

    @routes.post("/anima-translator/presets/delete")
    async def _api_presets_delete(request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        preset_id = str(body.get("id") or "").strip()
        if not preset_id:
            return web.json_response({"ok": False, "error": "缺少 id"}, dumps=_dumps)
        presets = _load_user_presets()
        left = [p for p in presets if str(p.get("id")) != preset_id]
        ok = _save_user_presets(left)
        return web.json_response({"ok": ok, "presets": left}, dumps=_dumps)

    @routes.get("/anima-translator/lora_trigger")
    async def _api_lora_trigger_get(request):
        name = request.query.get("name", "")
        return web.json_response({"name": name, "triggers": _load_lora_trigger(name)}, dumps=_dumps)

    @routes.post("/anima-translator/lora_trigger")
    async def _api_lora_trigger_save(request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        name = str(body.get("name") or "").strip()
        words = body.get("triggers") or []
        if isinstance(words, str):
            words = [w.strip() for w in words.replace("，", ",").split(",") if w.strip()]
        words = [str(w).strip() for w in words if str(w).strip()]
        if not name:
            return web.json_response({"ok": False, "error": "缺少 LoRA 名"}, dumps=_dumps)
        ok = _save_lora_trigger(name, words)
        return web.json_response({"ok": ok, "triggers": words}, dumps=_dumps)

    @routes.post("/anima-translator/add_alias")
    async def _api_add_alias(request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        alias = str(body.get("alias") or "").strip()
        tag = str(body.get("tag") or "").strip()
        if not alias or not tag:
            return web.json_response({"added": False, "reason": "参数不全"}, dumps=_dumps)
        res = ENGINE.add_alias(alias, tag)
        return web.json_response(res, dumps=_dumps)


_register_routes()


# ------------------------------------------------------------------ 节点 4：文本预览（输出节点）

class AnimaTextDisplay:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "text": ("STRING", {"forceInput": True, "multiline": True}),
                "label": ("STRING", {"default": "结果", "multiline": False}),
            },
        }

    RETURN_TYPES = ()
    FUNCTION = "run"
    OUTPUT_NODE = True
    CATEGORY = CATEGORY

    def run(self, text, label="结果"):
        return {"ui": {"text": [label + ":\n" + text]}}


# ------------------------------------------------------------------ 注册

NODE_CLASS_MAPPINGS = {
    "AnimaPromptTranslator": AnimaPromptTranslator,
    "AnimaTextDisplay": AnimaTextDisplay,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "AnimaPromptTranslator": "Anima 提示词翻译器",
    "AnimaTextDisplay": "Anima 文本预览",
}

WEB_DIRECTORY = "./js"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
