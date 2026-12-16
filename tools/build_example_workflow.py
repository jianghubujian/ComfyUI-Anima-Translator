"""生成「anima翻译器-示例工作流.json」（ComfyUI 图形界面格式）。

节点（13 + 1 个 Note）：
  ① UNETLoader  ② CLIPLoader  ③ VAELoader
  ④ AnimaPromptTranslator ← 写中文；底部按钮选 LoRA
  ⑤⑥ CLIPTextEncode（正/负面，text 由翻译器连入）
  ⑦ EmptyLatentImage 832×1216
  ⑧ KSamplerAdvanced 一采 9 步 cfg 1.3 → ⑨ LatentUpscaleBy 1.5× → ⑩ KSamplerAdvanced 二采 10 步 cfg 1.0（从第 7 步接）
  ⑪ VAEDecodeTiled → ⑫ SaveImage
  ⑬ AnimaTextDisplay 显示翻译报告
  ⑭ Note 使用说明

用法：python build_example_workflow.py [输出路径]
"""

import json
import os
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(os.path.dirname(HERE), "examples", "anima翻译器-示例工作流.json")
TEXT = "黄昏的图书馆里，绿发少女坐在书架间看书，龙角，逆光"

NOTE = """【怎么用】
1. 在「中文描述」里写中文画面描述
2. 要角色：点节点底部「📦 选择 LoRA / 触发词」，选 LoRA，点触发词或标签插入
3. 直接运行，正面 / 负面提示词会自动流进 ⑤ ⑥ 两个提示词框

【参数速查】
· 18+ 模式：打开才出成人标签
· 标签加权：输出 (tag:1.2) 这种写法
· 大模型补翻译：词库翻不出的残片交给 CLIP 大模型（本图接的是 qwen_3_06b_base）
· 翻译模式：仅未识别片段（稳）/ 整句补充（全，小模型会编）
· 最大 Token / 温度 / 种子：只影响大模型补翻译那一步

【本图设置】
832×1216 · 一采 40 步 cfg4.0 → 放大 1.5× → 二采 40 步 cfg4.0 从第 20 步接（装了官方加速 LoRA 可减步）"""


def w(name, typ="STRING"):
    return {"name": name, "type": typ, "widget": {"name": name}, "link": None}


def node(nid, ntype, pos, size, inputs, outputs, widgets, title=None, order=0):
    n = {
        "id": nid, "type": ntype, "pos": pos, "size": size, "flags": {},
        "order": order, "mode": 0, "inputs": inputs, "outputs": outputs,
        "properties": {"Node name for S&R": ntype},
        "widgets_values": widgets,
    }
    if title:
        n["title"] = title
    return n


nodes = [
    node(1, "UNETLoader", [-560, 180], [320, 82],
         [w("unet_name", "COMBO"), w("weight_dtype", "COMBO")],
         [{"name": "MODEL", "type": "MODEL", "links": [1, 2], "slot_index": 0}],
         ["anima-base-v1.0.safetensors", "default"], title="① 主模型 UNET", order=1),
    node(2, "CLIPLoader", [-560, 40], [320, 106],
         [w("clip_name", "COMBO"), w("type", "COMBO"), w("device", "COMBO")],
         [{"name": "CLIP", "type": "CLIP", "links": [3, 4, 5], "slot_index": 0}],
         ["qwen_3_06b_base.safetensors", "stable_diffusion", "default"],
         title="② 文本编码器（也是补翻译用的大模型）", order=2),
    node(3, "VAELoader", [-560, 300], [320, 58],
         [w("vae_name", "COMBO")],
         [{"name": "VAE", "type": "VAE", "links": [17], "slot_index": 0}],
         ["qwen_image_vae.safetensors"], title="③ VAE", order=3),
    node(4, "AnimaPromptTranslator", [-180, 40], [460, 460],
         [
             {"name": "clip", "type": "CLIP", "link": 3},
             w("text", "STRING"), w("nsfw", "BOOLEAN"), w("weights", "BOOLEAN"),
             w("use_llm", "BOOLEAN"), w("llm_mode", "COMBO"), w("max_tokens", "INT"),
             w("temperature", "FLOAT"), w("seed", "INT"), w("llm_prompt", "STRING"),
         ],
         [
             {"name": "positive", "type": "STRING", "links": [6], "slot_index": 0},
             {"name": "negative", "type": "STRING", "links": [7], "slot_index": 1},
             {"name": "report", "type": "STRING", "links": [8], "slot_index": 2},
         ],
         [TEXT, False, True, True, "仅未识别片段", 100, 0.3, 42, "fixed", ""],
         title="④ 中文提示词翻译器（按钮 → 选 LoRA）", order=4),
    node(13, "AnimaTextDisplay", [-180, 540], [460, 150],
         [{"name": "text", "type": "STRING", "link": 8}, w("label", "STRING")],
         [],
         ["翻译报告"], title="翻译报告（命中数 / 细节 / LLM 情况）", order=5),
    node(5, "CLIPTextEncode", [340, 40], [420, 150],
         [{"name": "clip", "type": "CLIP", "link": 4},
          {"name": "text", "type": "STRING", "widget": {"name": "text"}, "link": 6}],
         [{"name": "CONDITIONING", "type": "CONDITIONING", "links": [9, 10], "slot_index": 0}],
         ["（由翻译器输出，已连接）"], title="⑤ 正面提示词框", order=6),
    node(6, "CLIPTextEncode", [340, 230], [420, 150],
         [{"name": "clip", "type": "CLIP", "link": 5},
          {"name": "text", "type": "STRING", "widget": {"name": "text"}, "link": 7}],
         [{"name": "CONDITIONING", "type": "CONDITIONING", "links": [11, 12], "slot_index": 0}],
         ["（由翻译器输出，已连接）"], title="⑥ 负面提示词框", order=7),
    node(7, "EmptyLatentImage", [340, 420], [420, 110],
         [w("width", "INT"), w("height", "INT"), w("batch_size", "INT")],
         [{"name": "LATENT", "type": "LATENT", "links": [13], "slot_index": 0}],
         [832, 1216, 1], title="⑦ 画布 832×1216", order=8),
    node(8, "KSamplerAdvanced", [800, 40], [340, 340],
         [{"name": "model", "type": "MODEL", "link": 1},
          {"name": "positive", "type": "CONDITIONING", "link": 9},
          {"name": "negative", "type": "CONDITIONING", "link": 11},
          {"name": "latent_image", "type": "LATENT", "link": 13},
          w("add_noise", "COMBO"), w("noise_seed", "INT"), w("steps", "INT"),
          w("cfg", "FLOAT"), w("sampler_name", "COMBO"), w("scheduler", "COMBO"),
          w("start_at_step", "INT"), w("end_at_step", "INT"),
          w("return_with_leftover_noise", "COMBO")],
         [{"name": "LATENT", "type": "LATENT", "links": [14], "slot_index": 0}],
         ["enable", 20261215, "fixed", 40, 4.0, "euler", "simple", 0, 10000, "disable"],
         title="⑧ 一采 · 40 步 cfg4.0", order=9),
    node(9, "LatentUpscaleBy", [800, 430], [340, 82],
         [{"name": "samples", "type": "LATENT", "link": 14},
          w("upscale_method", "COMBO"), w("scale_by", "FLOAT")],
         [{"name": "LATENT", "type": "LATENT", "links": [15], "slot_index": 0}],
         ["bislerp", 1.5], title="⑨ 放大 1.5× → 1248×1824", order=10),
    node(10, "KSamplerAdvanced", [1180, 40], [340, 340],
         [{"name": "model", "type": "MODEL", "link": 2},
          {"name": "positive", "type": "CONDITIONING", "link": 10},
          {"name": "negative", "type": "CONDITIONING", "link": 12},
          {"name": "latent_image", "type": "LATENT", "link": 15},
          w("add_noise", "COMBO"), w("noise_seed", "INT"), w("steps", "INT"),
          w("cfg", "FLOAT"), w("sampler_name", "COMBO"), w("scheduler", "COMBO"),
          w("start_at_step", "INT"), w("end_at_step", "INT"),
          w("return_with_leftover_noise", "COMBO")],
         [{"name": "LATENT", "type": "LATENT", "links": [16], "slot_index": 0}],
         ["enable", 20261215, "fixed", 40, 4.0, "euler", "simple", 20, 10000, "disable"],
         title="⑩ 二采 · 40 步 cfg4.0（从第 20 步接）", order=11),
    node(11, "VAEDecodeTiled", [1560, 40], [300, 160],
         [{"name": "samples", "type": "LATENT", "link": 16},
          {"name": "vae", "type": "VAE", "link": 17},
          w("tile_size", "INT"), w("overlap", "INT"),
          w("temporal_size", "INT"), w("temporal_overlap", "INT")],
         [{"name": "IMAGE", "type": "IMAGE", "links": [18], "slot_index": 0}],
         [512, 64, 64, 8], title="⑪ 解码", order=12),
    node(12, "SaveImage", [1900, 40], [420, 360],
         [{"name": "images", "type": "IMAGE", "link": 18}, w("filename_prefix", "STRING")],
         [{"name": "images", "type": "IMAGE", "links": [], "slot_index": 0}],
         ["animax/translated"], title="⑫ 保存到 output/animax/translated", order=13),
    node(14, "Note", [-180, 730], [460, 300], [], [],
         [NOTE], title="使用说明", order=14),
]

links = [
    [1, 1, 0, 8, 0, "MODEL"],
    [2, 1, 0, 10, 0, "MODEL"],
    [3, 2, 0, 4, 0, "CLIP"],
    [4, 2, 0, 5, 0, "CLIP"],
    [5, 2, 0, 6, 0, "CLIP"],
    [6, 4, 0, 5, 1, "STRING"],
    [7, 4, 1, 6, 1, "STRING"],
    [8, 4, 2, 13, 0, "STRING"],
    [9, 5, 0, 8, 1, "CONDITIONING"],
    [10, 5, 0, 10, 1, "CONDITIONING"],
    [11, 6, 0, 8, 2, "CONDITIONING"],
    [12, 6, 0, 10, 2, "CONDITIONING"],
    [13, 7, 0, 8, 3, "LATENT"],
    [14, 8, 0, 9, 0, "LATENT"],
    [15, 9, 0, 10, 3, "LATENT"],
    [16, 10, 0, 11, 0, "LATENT"],
    [17, 3, 0, 11, 1, "VAE"],
    [18, 11, 0, 12, 0, "IMAGE"],
]

groups = [
    {"id": 1, "title": "① 模型加载", "bounding": [-600, -10, 420, 400], "color": "#3f789e", "flags": {}},
    {"id": 2, "title": "② 提示词翻译（写中文 → 正/负面提示词）", "bounding": [-220, -10, 1040, 690], "color": "#8a6d3b", "flags": {}},
    {"id": 3, "title": "③ 双段采样 → 解码 → 保存", "bounding": [760, -10, 1600, 560], "color": "#3f789e", "flags": {}},
]

wf = {
    "id": str(uuid.uuid4()),
    "revision": 0,
    "last_node_id": 14,
    "last_link_id": 18,
    "nodes": nodes,
    "links": links,
    "groups": groups,
    "config": {},
    "extra": {"ds": {"scale": 0.72, "offset": [420, 160]}},
    "version": 0.4,
}


def validate(wf):
    ids = {n["id"]: n for n in wf["nodes"]}
    lk = {}
    for l in wf["links"]:
        lid, on, oslot, tn, tslot, typ = l
        assert on in ids and tn in ids, f"link {lid} 节点不存在"
        assert 0 <= oslot < len(ids[on]["outputs"]), f"link {lid} 输出槽越界"
        assert 0 <= tslot < len(ids[tn]["inputs"]), f"link {lid} 输入槽越界"
        assert ids[on]["outputs"][oslot]["type"] == typ, f"link {lid} 源类型不符"
        assert ids[tn]["inputs"][tslot]["type"] == typ, f"link {lid} 目标类型不符"
        assert lid in (ids[on]["outputs"][oslot].get("links") or []), f"link {lid} 未出现在输出 links"
        assert ids[tn]["inputs"][tslot]["link"] == lid, f"link {lid} 目标 link 未回写"
        lk[lid] = l
    assert len(lk) == len(wf["links"]), "link id 重复"
    print("校验通过：节点", len(ids), "连线", len(lk))


out = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT
validate(wf)
json.dump(wf, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("写出:", out)
