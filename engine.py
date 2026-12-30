"""Anima 提示词翻译器 · 翻译引擎（ComfyUI 节点用）。

中文 → Danbooru 标签，同时生成正面与负面提示词。
不依赖任何 API：本地词典（dict_zh.json）+ 规则引擎（dict_words.json 兜底）。
也提供 LoRA 元数据解析（lora_report / add_alias），供节点面板调用。
"""

from __future__ import annotations

import json
import os
import re
import struct
import sys

QUALITY = "masterpiece, best quality, very awa, newest"


def resource(name: str) -> str:
    """资源查找顺序：exe 同目录 → 打包内置 → 源码目录。

    把 dict_zh.json 放在 exe 旁边就能改词库，不用重新打包。
    """
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        external = os.path.join(exe_dir, name)
        if os.path.exists(external):
            return external
        return os.path.join(sys._MEIPASS, name)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), name)


DICT_FILE = resource("dict_zh.json")
WORDS_FILE = resource("dict_words.json")


BUCKETS = ("adj", "adv", "verb", "noun", "place", "time", "quant", "conj", "misc")


def load_words():
    """载入带词性的词表，返回 (中文→英文, 中文→词性)。兼容旧的扁平结构。"""
    try:
        with open(WORDS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {}, {}

    words, pos = {}, {}
    if "words" in data and isinstance(data["words"], dict):
        # 旧结构：扁平字典
        for k, v in data["words"].items():
            words[k], pos[k] = v, "misc"
        return words, pos

    for bucket in BUCKETS:
        for k, v in (data.get(bucket) or {}).items():
            k = k.strip()
            if k and v:
                words[k] = v
                pos[k] = bucket
    return words, pos


WORDS, POS = load_words()
WORD_KEYS = sorted(WORDS.keys(), key=lambda k: -len(k))
DICT_PATH = DICT_FILE          # 实际可写路径，可能是 exe 同目录


def load_dict():
    with open(DICT_FILE, encoding="utf-8") as f:
        return json.load(f)


DICT = load_dict()
ORDER = DICT["_meta"]["order"]

ENTRIES = []
TAG_CN = {}


def rebuild_index():
    """重建匹配索引与标签反查表（词库变动后调用）。"""
    global ENTRIES, TAG_CN
    entries = []
    for cat in ORDER:
        for item in DICT.get(cat, []):
            for kw in str(item["zh"]).split("|"):
                kw = kw.strip()
                if kw:
                    entries.append((kw, cat, item["tag"], item.get("weight"), item.get("raw", False)))
    entries.sort(key=lambda x: -len(x[0]))
    ENTRIES = entries

    # 标签反查表：短的中文写法更像直接释义，优先采用
    tag_cn = {}
    for kw, cat, tag, w, raw in sorted(entries, key=lambda e: len(e[0])):
        for t in tag.split(","):
            tag_cn.setdefault(t.strip().lower(), kw)
    TAG_CN = tag_cn


rebuild_index()


def writable_dict_path() -> str:
    """确保词库落在可写位置：如果现在读的是打包内置的文件，先复制一份到 exe 同目录。"""
    global DICT_PATH
    if not getattr(sys, "frozen", False):
        DICT_PATH = DICT_FILE
        return DICT_PATH
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    external = os.path.join(exe_dir, "dict_zh.json")
    if os.path.exists(external):
        DICT_PATH = external
    else:
        import shutil
        shutil.copyfile(DICT_FILE, external)
        DICT_PATH = external
    return DICT_PATH


def add_alias(zh: str, tag: str, category: str = "character") -> dict:
    """往词库加一条中文别名 → 标签。已存在则跳过。"""
    zh = (zh or "").strip()
    tag = (tag or "").strip()
    if not zh or not tag:
        return {"added": False, "reason": "空值"}

    # 标签已在词库里（任意分类），不再重复添加
    for c in ORDER:
        for it in DICT.get(c, []):
            if tag.lower() in [t.strip().lower() for t in str(it["tag"]).split(",")]:
                return {"added": False, "reason": "标签已存在", "zh": zh, "tag": tag}
    # 别名已被占用
    for c in ORDER:
        for it in DICT.get(c, []):
            if zh in [k.strip() for k in str(it["zh"]).split("|")]:
                return {"added": False, "reason": "别名已存在", "zh": zh, "tag": tag,
                        "existing": it["tag"]}

    bucket = DICT.setdefault(category, [])
    if category not in ORDER:
        ORDER.append(category)
    bucket.append({"zh": zh, "tag": tag, "_auto": True})

    rebuild_index()
    try:
        path = writable_dict_path()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(DICT, f, ensure_ascii=False, indent=2)
        return {"added": True, "zh": zh, "tag": tag, "path": path}
    except Exception as exc:
        return {"added": False, "reason": "写入失败：" + str(exc), "zh": zh, "tag": tag}


# ---------------------------------------------------------------- 翻译引擎

def match_entries(text: str):
    """最长优先匹配，命中的关键词从文本里挖掉，避免重复命中。"""
    rest = text
    hits = []
    for kw, cat, tag, weight, raw in ENTRIES:
        if kw in rest:
            hits.append((cat, tag, weight, raw, kw))
            rest = rest.replace(kw, " " * len(kw))
    return hits


def match_entries_keep_residual(text: str):
    """同 match_entries，但把没命中的中文原样返回，供兜底翻译使用。"""
    rest = text
    hits = []
    for kw, cat, tag, weight, raw in ENTRIES:
        if kw in rest:
            hits.append((cat, tag, weight, raw, kw))
            rest = rest.replace(kw, " ")
    return hits, rest


def order_hits(hits):
    idx = {c: i for i, c in enumerate(ORDER)}
    # 同分类内按命中位置保持原样
    return sorted(hits, key=lambda h: idx.get(h[0], 99))


def fmt_tag(tag: str, weight: str | None, raw: bool):
    tag = tag.strip()
    if raw:
        return tag                      # hand-drawnfeel 这类必须裸写
    if weight:
        return "(%s:%s)" % (tag, weight)
    return tag


def build_positive(text: str, nsfw: bool):
    hits, residual = match_entries_keep_residual(text)
    hits = order_hits(hits)
    if not nsfw:
        hits = [h for h in hits if h[0] != "nsfw"]
    tags = [QUALITY]
    seen = set()
    facts = {
        "hair_color": None, "hair_len": None, "eye_color": None,
        "glasses": False, "hat": False, "night": False, "day": False,
        "indoor": False, "outdoor": False, "lying": False, "pool": False,
        "solo": False, "nsfw": False, "full_body": False, "crouch": False,
        # 细节增强用
        "person": False, "face": False, "clothes": False, "camera": False,
        "pose": False, "light": False, "scene": False, "closeup": False,
        "water": False, "snow": False, "rain": False, "action": False,
    }
    for cat, tag, weight, raw, kw in hits:
        for single in [t.strip() for t in tag.split(",") if t.strip()]:
            key = single.lower()
            if key in seen:
                continue
            seen.add(key)
            tags.append(fmt_tag(single, weight, raw))

        # 收集事实，供负面提示词推导
        low = tag.lower()
        if cat == "hair":
            if "hair" in low and any(c in low for c in ("green", "white", "black", "red", "pink", "blonde", "blue", "purple", "brown")):
                facts["hair_color"] = low.split()[0]
            if any(k in low for k in ("long hair", "short hair", "medium hair", "very long")):
                facts["hair_len"] = "long" if "long" in low else ("short" if "short" in low else "medium")
        if cat == "eyes" and "eyes" in low:
            facts["eye_color"] = low.split()[0]
        if "glasses" in low:
            facts["glasses"] = True
        if low.startswith("hat") or "hat" in low:
            facts["hat"] = True
        if cat == "light":
            if "night" in low:
                facts["night"] = True
            if low.startswith("day") or "noon" in low or "morning" in low:
                facts["day"] = True
        if cat == "scene":
            if "indoor" in low:
                facts["indoor"] = True
            if "outdoor" in low:
                facts["outdoor"] = True
            if "pool" in low:
                facts["pool"] = True
        if cat == "pose" and any(k in low for k in ("lying", "on stomach", "on back", "prone")):
            facts["lying"] = True
        if cat == "count" and "solo" in low:
            facts["solo"] = True
        if cat == "nsfw":
            facts["nsfw"] = True
        if cat == "camera" and "full body" in low:
            facts["full_body"] = True
        if cat == "pose" and any(k in low for k in ("squatting", "kneeling", "seiza")):
            facts["crouch"] = True

        # ---- 细节增强需要的事实 ----
        if cat == "count":
            facts["person"] = True
        if cat in ("character",):
            facts["person"] = True
        if cat == "face" or "eyes" in low or "expression" in low or "blush" in low:
            facts["face"] = True
        if cat == "clothes":
            facts["clothes"] = True
        if cat == "camera":
            facts["camera"] = True
            if any(k in low for k in ("close-up", "face focus", "portrait", "upper body")):
                facts["closeup"] = True
        if cat == "pose":
            facts["pose"] = True
        if cat == "light":
            facts["light"] = True
        if cat == "scene":
            facts["scene"] = True
            if any(k in low for k in INDOOR_KEYS):
                facts["indoor"] = True
            if any(k in low for k in OUTDOOR_KEYS):
                facts["outdoor"] = True
            if any(k in low for k in ("pool", "beach", "ocean", "water", "rain", "snow")):
                facts["water"] = True
            if "snow" in low:
                facts["snow"] = True
            if "rain" in low:
                facts["rain"] = True
        if cat == "action":
            facts["action"] = True

    return ", ".join(tags), facts


HAIR_ALL = ["black hair", "white hair", "blonde hair", "brown hair", "red hair", "pink hair", "blue hair", "purple hair", "green hair"]
EYE_ALL = ["blue eyes", "green eyes", "red eyes", "yellow eyes", "purple eyes"]


FUNCTION_WORDS = {
    "in", "at", "on", "and", "or", "but", "so", "because", "from", "toward",
    "facing", "while", "again", "still", "just now", "a bit", "a little",
    "around", "between", "after", "before", "like", "as if", "as though",
    "the air", "seemingly", "making", "very", "quite",
}

CJK = re.compile(r"[\u4e00-\u9fff]+")


# ---------------------------------------------------------------- 场景整句模式
# 环境描写有固定写法，逐词翻必然散架，这里整句映射成英文短语，优先匹配。
# ---------------------------------------------------------------- 比喻与成语
# 抽象描写没有对应词，按整句映射成英文意象短语。放在最前面，优先于逐词。
METAPHORS = [
    (r"像(被|给)时间(舔|啃|磨)过(一样|似的|一般)?", "worn thin by time"),
    (r"岁月(的)?痕迹", "traces of time"),
    (r"像(一)?幅(画|油画|照片)(一样|似的)?", "like a painting"),
    (r"像(被)?掏空(了)?(一样|似的)?", "hollowed out"),
    (r"死一般(的)?(寂静|安静|沉默)", "dead silence"),
    (r"空气(仿佛|好像)?凝固(了)?", "the air frozen still"),
    (r"时间(仿佛|好像)?(静止|停住)(了|一样)?", "time standing still"),
    (r"像(是)?(在)?(梦里|梦境)(一样|似的)?", "like a dream"),
    (r"如梦(似幻|一般)", "dreamlike"),
    (r"恍如隔世", "like another lifetime"),
    (r"像(被)?(谁)?(掐住|扼住)喉咙", "breath caught in the throat"),
    (r"(心口|胸口|心)(像|仿佛)?(被)?(什么)?(揪住|攥住|捏住|抓了一下)", "a tight ache in the chest"),
    (r"心口(发紧|一紧)", "a tight ache in the chest"),
    (r"像(一)?块(石头|铅)(压|坠)在(心口|胸口)", "a weight pressing on the chest"),
    (r"(呼吸)?(一下子)?(停|滞)(了|住)", "breath hitching"),
    (r"像(被)?(钉|定)在原地", "rooted to the spot"),
    (r"(动|挪)不(了|动)", "unable to move"),
    (r"浑身(发僵|僵住|僵冷)", "body going stiff"),
    (r"像(被)?(抽|夺)走了(力气|力气一样)", "strength drained away"),
    (r"(声音|嗓音)(像|仿佛)(被)?(砂纸)?(磨过|沙哑)", "voice worn rough"),
    (r"像(是)?(隔)着(一层)?(水|雾|纱)(看|听)", "as if through a veil"),
    (r"蒙(了|上)一层(灰|雾|纱)", "veiled in haze"),
    (r"(安静|静)得(像|如同)(坟墓|墓地)", "silent as a grave"),
    (r"(冷|凉)(得)?(像|如同)(冰|冰块)", "cold as ice"),
    (r"(软|柔)(得)?(像|如同)(水|棉花)", "soft as water"),
    (r"(轻|薄)(得)?(像|如同)(纸|羽毛)", "light as paper"),
    (r"像(一)?张(旧|老)(照片|相片)", "like an old photograph"),
    (r"像(是)?从(旧)?(梦里|记忆里)(走)?出来", "as if stepped out of a memory"),
    (r"褪色(的)?记忆", "faded memory"),
    (r"(呼吸|气息)(交|缠)在一起", "breaths mingling"),
    (r"(空气|呼吸)(变得)?(黏|粘)(稠|腻)", "the air turning thick"),
    (r"像(是)?(被)?(火)?烧过(一样|似的)?", "as if scorched"),
    (r"烧(得|的)?(嗓子|喉咙)发干", "throat burning dry"),
    (r"(眼|眼睛)(里)?(像|仿佛)(有)?(水光|雾)", "eyes glistening"),
    (r"(眼眶|眼睛)(发|一)热", "eyes stinging"),
    (r"眼神(空空的|发空|空了)", "empty eyes"),
    (r"(心|胸口)(口)?(一)?(沉|坠)", "heart dropping"),
    (r"(喉咙|嗓子)(发紧|哽住)", "throat tightening"),
    (r"像(是)?(要)?(把)?(人)?(吞|吸)进去", "as if about to swallow everything"),
    (r"(光|光线)(像|仿佛)(水|潮水)(一样)?(漫|涌)过来", "light flooding in like water"),
    (r"(声音|脚步)(像|仿佛)(从)?(很远|远处)(传来|飘来)", "sounds drifting from far away"),
    (r"(空|空荡)(得)?(能|可以)(听见)?(回声)", "empty enough to echo"),
]

# ---------------------------------------------------------------- 动词+宾语模板
# 中文的动宾结构逐词拆会断，这里整条映射。
VO_PATTERNS = [
    (r"(拢|收|掖|拉|理)(了)?(拢)?(一)?(下)?(袖口|袖子|衣领|领口|衣摆|裙摆)",
     "adjusting own sleeve"),
    (r"(抱|搂|揽)(着|住|紧)?(自己的)?(膝盖|双腿|膝)", "hugging own knees"),
    (r"(抱|搂)(着|住)?(枕|靠垫|抱枕)", "hugging a pillow"),
    (r"(撑|托|支)(着|住)?(下巴|脸|腮)", "chin resting on hand"),
    (r"(咬|啃)(着|住)?(嘴唇|下唇|唇)", "biting own lip"),
    (r"(攥|握|捏)(紧|住)?(拳头|拳)", "clenching fists"),
    (r"(揉|擦|抹)(了)?(一下)?(眼睛|眼角|眼)", "rubbing own eyes"),
    (r"(拨|撩|拂|拢)(了)?(一下)?(头发|刘海|发丝|鬓角)", "brushing hair aside"),
    (r"(裹|拉|拢)(紧|上)?(外套|大衣|披肩|毯子|被子)", "pulling a coat tight"),
    (r"(撑|打)(着|起)?(伞)", "holding an umbrella"),
    (r"(蹲|弯)(下|着)?(身|腰)?(捡|拾|拿)(起)?", "picking something up"),
    (r"(拍|轻拍)(了)?(一下)?(肩|肩膀|背)", "patting a shoulder"),
    (r"(扶|撑|按)(着)?(桌|桌沿|桌边|栏杆|窗台|门框)", "steadying a hand on the surface"),
    (r"(抱|捧)(着)?(书|书本|书堆)", "holding a book"),
    (r"(翻|掀)(开|动)?(书页|纸页|书)", "turning pages"),
    (r"(合|阖)(上)?(书|书本)", "closing the book"),
    (r"(端|捧|举)(着)?(杯|杯子|茶杯|咖啡)", "holding a cup"),
    (r"(喝|抿)(了)?(一口|一下)?(水|茶|咖啡|酒)", "taking a sip"),
    (r"(低|垂)(下|着)?(头|脑袋)", "head lowered"),
    (r"(抬|扬)(起)?(头|下巴|脸)", "head raised"),
    (r"(侧|偏)(过)?(头|脸)", "head tilted"),
    (r"(闭|合)(上)?(眼睛|眼)", "eyes closed"),
    (r"(睁|张)(开)?(眼睛|眼)", "eyes opened"),
    (r"(眨|眨巴)(了)?(一下)?(眼睛|眼)", "blinking"),
    (r"(叹|呼)(了)?(一口气|口气)", "letting out a breath"),
    (r"(吸|抽)(了)?(一口气|口气|气)", "drawing a breath"),
    (r"(屏|憋)(住)?(呼吸|气)", "holding breath"),
    (r"(喘|呼)(着)?(粗气|气)", "panting"),
    (r"(捂|盖|蒙)(住)?(嘴|口|脸)", "covering own mouth"),
    (r"(摇|晃)(了)?(一下)?(头|脑袋)", "shaking head"),
    (r"(点|颔)(了)?(一下)?(头)", "nodding"),
    (r"(转|扭)(过)?(身|头)", "turning around"),
    (r"(迈|走)(开|过|进|出)", "walking away"),
    (r"(停|站)(住|定)", "stopping still"),
    (r"(靠|倚)(在|着)?(墙|门|窗|栏杆|桌)", "leaning against something"),
    (r"(坐|跪|趴)(在|到)?(地|地板|床|椅|台阶)", "settling down"),
    (r"(伸|探)(出|了)?(手|指尖)", "reaching out a hand"),
    (r"(收|缩)(回|了)?(手)", "pulling the hand back"),
    (r"(攥|抓|揪)(住|紧)?(衣角|衣摆|床单|被角)", "gripping the fabric"),
    (r"(抚|摸|蹭)(了)?(一下)?(脸|脸颊|额头|头发)", "touching own face"),
    (r"(咬|含)(着)?(手指|指尖|指节)", "fingers at the lips"),
    (r"(遮|挡)(住)?(眼|眼睛|视线)", "shielding own eyes"),
    (r"(拢|收)(紧|了)?(外套|领口|披肩)", "drawing the collar closer"),
]

SCENE_PATTERNS = [
    (r"(阳光|日光|月光|夕照)[^，。]{0,6}(从|透过|穿过)(.+)", "{0} streaming in through {2}"),
    (r"(阳光|日光)[^，。]{0,4}(斜射|照进来|射进来)", "slanting sunlight"),
    (r"(光线|光)[^，。]{0,4}(渐渐|慢慢)[^，。]{0,4}(暗|弱)下来", "the light slowly dimming"),
    (r"(尘埃|灰尘|浮尘)[^，。]{0,6}(浮动|漂浮|浮沉|飘浮)", "dust motes drifting in the air"),
    (r"(空气|四周)[^，。]{0,4}(弥漫|充满)着([^，。；,.!?]{2,8})", "the air filled with {2}"),
    (r"窗外[^，。]{0,4}(下雨|雨)", "rain falling outside the window"),
    (r"窗外[^，。]{0,4}(下雪|雪)", "snow falling outside the window"),
    (r"(雪|雪花)[^，。]{0,4}(还在下|仍在下|飘落|落下)", "snow still falling"),
    (r"(雾气|薄雾|水汽)[^，。]{0,4}(弥漫|升腾|飘)", "mist drifting in the air"),
    (r"(热气|蒸汽)[^，。]{0,4}(升腾|冒出)", "steam rising"),
    (r"(灯光|灯)[^，。]{0,4}(昏黄|暖黄|橘黄|柔和)", "soft warm lamplight"),
    (r"(阴影|影子)[^，。]{0,4}(拉长|拖长)", "long shadows stretching across"),
    (r"(风)[^，。]{0,4}(吹|拂)(动|过)?(.+)?", "wind stirring the air"),
    (r"(静|安静)[^，。]{0,4}(听得见|能听见)([^，。；,.!?]{2,10})", "so quiet you can hear {2}"),
    (r"(一片|完全)[^，。]{0,2}(寂静|安静)", "dead silence"),
    (r"(雨|雨水)[^，。]{0,4}(打在|敲在|落在)([^，。；,.!?]{2,8})", "rain hitting {2}"),
    (r"(水面|积水)[^，。]{0,4}(反光|映出|倒映)([^，。；,.!?]{2,8})", "reflections on the water"),
    (r"(光|灯光)[^，。]{0,4}(落在|洒在|打在)([^，。；,.!?]{2,8})", "light falling on {2}"),
    (r"(空气|屋子|房间)[^，。]{0,4}(很|有点|有些)(冷|凉|闷|潮)", "the air feels {3}"),
    (r"(书架|书页|纸张)[^，。]{0,4}(泛黄|发黄)", "yellowed pages"),
    (r"(远处|远方)[^，。]{0,4}(传来|响起)([^，。；,.!?]{2,10})", "{2} coming from the distance"),
]

SCENE_RE = [(re.compile(p), tpl) for p, tpl in SCENE_PATTERNS]


PREPOSITIONS = ("in", "on", "at", "by", "under", "over", "through", "beside", "against", "into", "onto", "to", "of")


# ---------------------------------------------------------------- 同义复指
# 同一簇里只保留最先出现的那个标签，避免 slick / wet surface 重复表达。
SYNONYM_CLUSTERS = [
    {"slick", "wet", "damp", "moist", "wet surface", "wet ground", "wet floor"},
    {"quiet", "silent", "silence", "dead silence"},
    {"old", "worn out", "aged", "weathered"},
    {"detailed", "highly detailed", "very detailed"},
    {"soft lighting", "gentle lighting"},
    {"sunlight", "sun light"},
    {"moonlight", "moon light"},
    {"floor", "ground"},
    {"blurry", "out of focus"},
    {"smile", "light smile"},
    {"shadow", "shadows"},
    {"reflection", "reflections"},
]


def dedupe_synonyms(tags):
    """同义词簇内只留第一个。tags 是字符串列表。"""
    seen = set()
    out = []
    for tag in tags:
        low = tag.strip().lower().strip("()")
        # 去掉权重写法 (tag:1.2) → tag
        low = re.sub(r":\d+(\.\d+)?$", "", low).strip()
        cluster = None
        for cl in SYNONYM_CLUSTERS:
            if low in cl:
                cluster = id(cl)
                break
        if cluster is not None:
            if cluster in seen:
                continue
            seen.add(cluster)
        out.append(tag)
    return out


def tidy_phrase(p: str) -> str:
    """清理英文短语：合并重复介词、去掉连续重复词、去掉孤立介词。"""
    if not p:
        return ""
    p = re.sub(r"\s+", " ", p).strip(" ,")
    # on on the ground → on the ground
    for prep in PREPOSITIONS:
        p = re.sub(rf"\b{prep}\s+{prep}\b", prep, p)
    # 连续重复单词
    words = p.split()
    dedup = []
    for w in words:
        if not dedup or dedup[-1].lower() != w.lower():
            dedup.append(w)
    # 结尾不能是孤立介词或悬空小品词
    DANGLING = set(PREPOSITIONS) | {"off", "out", "up", "down", "into", "onto", "over", "with"}
    while dedup and dedup[-1].lower() in DANGLING:
        dedup.pop()
    return " ".join(dedup)


def apply_patterns(table, text: str, kind: str = ""):
    """通用正则模板应用：命中即替换成英文短语，返回 (短语列表, 剩余中文)。"""
    out, left = [], text
    for rx_text, tpl in table:
        rx = re.compile(rx_text)
        for m in list(rx.finditer(left)):
            phrase = tpl
            # 模板里没有占位符，直接可用
            phrase = tidy_phrase(phrase)
            if phrase and not re.search(r"[\u4e00-\u9fff]", phrase) and phrase not in out:
                out.append(phrase)
            left = left.replace(m.group(0), " ", 1)
    return out, left


def match_scene_patterns(text: str):
    """整句模式匹配，返回 (英文短语列表, 被消耗掉的中文)。"""
    out, left = [], text
    for rx, tpl in SCENE_RE:
        for m in list(rx.finditer(left)):
            groups = [g or "" for g in m.groups()]
            try:
                phrase = tpl.format(*groups).strip()
            except Exception:
                continue
            # 把捕获组里的中文再过一遍词表，能翻就换成英文
            for gi, g in enumerate(groups):
                if g and re.search(r"[\u4e00-\u9fff]", g):
                    en = translate_fragment(g)
                    if en:
                        phrase = phrase.replace(g, en, 1)
            # 捕获组自带介词时，模板里的介词会重复
            phrase = re.sub(r"\b(on|in|at)\s+(on|in|at)\b", r"\1", phrase)
            phrase = re.sub(r"\s+", " ", phrase).strip(" ,")
            phrase = tidy_phrase(phrase)
            # 还带中文说明捕获组没翻出来，整句丢弃，绝不把中文塞进提示词
            if phrase and not re.search(r"[\u4e00-\u9fff]", phrase) and phrase not in out:
                out.append(phrase)
            left = left.replace(m.group(0), " ", 1)
    return out, left


def translate_fragment(frag: str) -> str:
    """把一小段中文按词表拼成英文（用于模式捕获组）。"""
    words = []
    i = 0
    while i < len(frag):
        hit = None
        for k in WORD_KEYS:
            if frag.startswith(k, i):
                hit = k
                break
        if hit:
            if WORDS[hit]:
                words.append(WORDS[hit])
            i += len(hit)
        else:
            i += 1
    return " ".join(words[:4])


def compose_clause(seg: str):
    """段内按词性重组语序：形容词→名词，副词→动词，处所后置。

    返回 (英文短语, 未翻译的中文片段)。
    """
    tokens, unknown, i = [], [], 0
    while i < len(seg):
        hit = None
        for k in WORD_KEYS:
            if seg.startswith(k, i):
                hit = k
                break
        if hit:
            tokens.append((hit, WORDS[hit], POS.get(hit, "misc")))
            i += len(hit)
        else:
            # 连续未识别字符攒成片段
            j = i
            while j < len(seg) and not any(seg.startswith(k, j) for k in WORD_KEYS[:200]):
                j += 1
                if j - i > 6:
                    break
            chunk = seg[i:j]
            if re.search(r"[\u4e00-\u9fff]", chunk):
                unknown.append(chunk)
            i = j if j > i else i + 1

    if not tokens:
        return "", "".join(unknown)

    adj_buf, adv_buf, noun_ph, verb_ph, places, times, miscs = [], [], "", "", [], [], []
    for zh, en, pos in tokens:
        if pos == "adj":
            adj_buf.append(en)
        elif pos == "quant":
            adj_buf.append(en)
        elif pos == "adv":
            adv_buf.append(en)
        elif pos == "noun":
            noun_ph = " ".join(adj_buf + [en])
            adj_buf = []
        elif pos == "verb":
            verb_ph = " ".join(adv_buf + [en])
            adv_buf = []
        elif pos == "place":
            places.append(en)
        elif pos == "time":
            times.append(en)
        elif pos == "misc":
            miscs.append(en)
        # conj 丢掉，避免英文里出现孤立的 in / and

    # 残留的形容词没有名词可挂，丢掉；残留副词并入最后
    parts = []
    verb_full = (" ".join(adv_buf) + " " + verb_ph).strip() if adv_buf else verb_ph
    if noun_ph and verb_full:
        parts.append(f"{noun_ph} {verb_full}")
    elif verb_full:
        parts.append(verb_full)
    elif noun_ph:
        parts.append(noun_ph)
    # 动词已带介词时，处所去掉自己的介词，避免 "condensing into on the glass"
    vw = verb_ph.rstrip().split()
    if vw and vw[-1].lower() in PREPOSITIONS:
        fixed_places = []
        for p in places:
            pw = p.split()
            first = pw[0].lower() if pw else ""
            if first in PREPOSITIONS:
                # 用处所的介词替换动词尾部的介词：condensing into + on the glass → condensing on the glass
                verb_ph = " ".join(vw[:-1] + [pw[0]])
                p = " ".join(pw[1:])
            fixed_places.append(p)
        places = fixed_places
    # 处所紧跟动词，避免出现 "in the air floating"
    parts.extend(places)
    parts.extend(times)
    parts.extend(miscs)

    phrase = " ".join(p for p in parts if p).strip()
    phrase = tidy_phrase(phrase)
    if re.search(r"[\u4e00-\u9fff]", phrase):
        phrase = ""
    return phrase, "".join(unknown)


def fallback_sentence(residual: str):
    """残余中文 → (英文短语, 未翻译片段列表)。先整句模式，再逐段重组。"""
    if not residual or not WORD_KEYS:
        return "", []

    # 先跑比喻/成语，再跑动宾模板，最后才逐词
    meta_phrases, left = apply_patterns(METAPHORS, residual, "meta")
    vo_phrases, left = apply_patterns(VO_PATTERNS, left, "vo")
    pat_phrases, left = match_scene_patterns(left)

    clauses = []
    for p in list(meta_phrases) + list(vo_phrases) + list(pat_phrases):
        if p and p not in clauses:
            clauses.append(p)
    unknown_all = []

    for seg in re.split(r"[，。；！？、,.!?;:\n]+", left):
        seg = seg.strip()
        if not seg or not re.search(r"[\u4e00-\u9fff]", seg):
            continue
        phrase, unknown = compose_clause(seg)
        if phrase:
            clauses.append(phrase)
        if unknown:
            unknown_all.append(unknown)

    # 去重
    seen, kept = set(), []
    for c in clauses:
        k = c.lower()
        if k and k not in seen:
            seen.add(k)
            kept.append(c)

    # 未翻译片段：去重、限长
    NOISE = set("的地得了着过是在里上下面边个把被让使和一不有些很太都也又就才")
    uniq = []
    for u in unknown_all:
        u = re.sub(r"\s+", "", u).strip()
        core = [ch for ch in u if ch not in NOISE]
        if len(core) >= 2 and u not in uniq:
            uniq.append(u)
    return ", ".join(kept), uniq[:6]


# ---------------------------------------------------------------- 标签加权
# (正则, 权重)。只匹配裸标签，顺序即优先级。
WEIGHT_RULES = [
    # 露骨部位与行为
    (r"^(nipples|areola|erect nipples)$", 1.2),
    (r"^(pussy|labia|clitoris)$", 1.25),
    (r"^(anus|ass)$", 1.2),
    (r"^(nude|completely nude)$", 1.3),
    (r"^(topless|bottomless)$", 1.3),
    (r"^(spread legs|legs apart)$", 1.25),
    (r"^(sex|penetration|creampie|cum in pussy)$", 1.3),
    (r"^(fellatio|oral|deepthroat|cunnilingus)$", 1.3),
    (r"^(cum|cum on face|cum on breasts|cum on stomach)$", 1.25),
    (r"^(ahegao|orgasm|squirting)$", 1.25),
    (r"^(masturbation|fingering)$", 1.25),
    (r"^(wet pussy|pussy juice)$", 1.2),
    (r"^(bondage|shibari|tentacles|bestiality)$", 1.25),
    (r"^(pregnant|pregnant belly)$", 1.2),
    # 露出程度
    (r"^(cleavage|underboob|sideboob)$", 1.15),
    (r"^(navel|bare shoulders|bare back|bare midriff)$", 1.1),
    (r"^(bra|panties|thong|lingerie)$", 1.15),
    (r"^(exposed|undressing|clothes removed)$", 1.15),
    (r"^(thighs|inner thigh|bare legs)$", 1.15),
    (r"^(wet skin|sweat|sweat drop|water drops)$", 1.1),
    (r"^(thighhighs|pantyhose|fishnet|garter belt)$", 1.15),
    # 服装锚点
    (r"^(school uniform|serafuku|sailor collar)$", 1.2),
    (r"^(bikini|swimsuit|one-piece swimsuit|school swimsuit)$", 1.2),
    (r"^(maid|maid outfit|maid headdress)$", 1.2),
    (r"^(kimono|yukata|china dress|hanfu)$", 1.2),
    (r"^(wedding dress|evening gown)$", 1.2),
    (r"^(knight armor|breastplate|pauldrons)$", 1.15),
    (r"^(dress|skirt|pleated skirt|miniskirt)$", 1.1),
    # 姿态锚点
    (r"^(straddling|on all fours|all fours)$", 1.2),
    (r"^(lying|on back|on stomach|prone)$", 1.15),
    (r"^(kneeling|squatting)$", 1.15),
    (r"^(hand on own cheek|own hands clasped)$", 1.15),
    # 镜头锚点
    (r"^(from above|from below|from behind)$", 1.15),
    (r"^(close-up|upper body|cowboy shot|full body)$", 1.1),
    (r"^(three-quarter view|from side|profile)$", 1.12),
    # 场景锚点
    (r"^(library|classroom|bedroom|swimming pool|poolside|beach|street|city)$", 1.2),
    (r"^(night|sunset|evening|god rays|backlighting)$", 1.2),
    # 人物主体
    (r"^(1girl|1boy|2girls|solo)$", 1.1),
]

WEIGHT_RES = [(re.compile(p), w) for p, w in WEIGHT_RULES]
WEIGHTED = re.compile(r"^\(.+\)$|^[^()]*:\d")


def apply_weights(pos: str, extra: float = 1.1) -> str:
    """给裸标签套权重。已有权重、带转义括号的角色名不动。"""
    out = []
    for raw in pos.split(","):
        tag = raw.strip()
        if not tag:
            continue
        low = tag.lower()
        # 已带权重的跳过
        if WEIGHTED.match(tag):
            out.append(tag)
            continue
        # 转义括号的角色名不加权，避免解析错乱
        if "\\(" in tag or "\\" in tag:
            out.append(tag)
            continue
        w = None
        for rx, ww in WEIGHT_RES:
            if rx.match(low):
                w = ww
                break
        # 角色名（带括号但没转义）也给一点权重
        if w is None and "(" in tag:
            w = extra
        if w:
            out.append(f"({tag}:{w})")
        else:
            out.append(tag)
    return ", ".join(out)


def build_negative(facts, nsfw: bool):
    neg = [
        "(worst quality, low quality:1.4)", "lowres", "jpeg artifacts", "blurry",
        "bad anatomy", "bad hands", "extra fingers", "missing fingers",
        "extra limbs", "deformed face", "bad proportions",
        "watermark", "signature", "text", "logo",
        "(3d:1.1)", "(cgi:1.1)", "plastic skin",
    ]
    if facts.get("hair_color"):
        neg.append("wrong hair color")
        neg += [h for h in HAIR_ALL if not h.startswith(facts["hair_color"])]
    if facts.get("hair_len") == "long":
        neg += ["short hair", "buzz cut"]
    elif facts.get("hair_len") == "short":
        neg += ["long hair"]
    if facts.get("eye_color"):
        neg.append("wrong eye color")
        neg += [e for e in EYE_ALL if not e.startswith(facts["eye_color"])]
    if facts.get("glasses"):
        neg += ["glasses off", "no glasses"]
    if facts.get("hat"):
        neg += ["hat missing", "no hat"]
    if facts.get("night"):
        neg += ["day", "daylight", "bright sunlight", "noon"]
    if facts.get("day"):
        neg += ["night", "dark scene"]
    if facts.get("indoor"):
        neg.append("outdoors")
    if facts.get("outdoor"):
        neg.append("indoors")
    if facts.get("lying"):
        neg += ["standing", "floating", "wrong perspective"]
    if facts.get("pool"):
        neg += ["indoor pool water wrong", "dry skin"]
    if facts.get("solo"):
        neg += ["multiple girls", "2girls", "1boy", "crowd", "other people"]
    if facts.get("full_body"):
        neg += ["cropped legs", "out of frame"]
    if facts.get("crouch"):
        neg += ["standing"]
    if not nsfw and not facts.get("nsfw"):
        neg += ["nude", "topless", "nsfw"]

    seen, out = set(), []
    for t in neg:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return ", ".join(out)



# ---------------------------------------------------------------- 细节增强

DETAIL_RULES = [
    # (条件键, 触发值, 追加标签)
    ("person", True, ["detailed face", "detailed eyes", "individual hair strands"]),
    ("face", True, ["eyelashes", "detailed skin", "soft skin shading"]),
    ("clothes", True, ["detailed clothes", "fabric folds", "clothing wrinkles"]),
    ("pose", True, ["natural pose", "weight shift", "fabric tension"]),
    ("camera", True, ["cinematic composition", "professional framing"]),
    ("closeup", True, ["depth of field", "bokeh"]),
    ("indoor", True, ["room interior details", "ambient occlusion", "soft shadows"]),
    ("outdoor", True, ["atmospheric perspective", "distant scenery details"]),
    ("night", True, ["rim light", "glowing highlights", "dark ambient shadows"]),
    ("day", True, ["natural light falloff", "sunlit highlights"]),
    ("light", True, ["volumetric lighting", "light and shadow contrast"]),
    ("scene", True, ["detailed background", "environment details"]),
    ("water", True, ["water reflections", "wet surface highlights"]),
    ("rain", True, ["rain streaks", "puddle reflections"]),
    ("snow", True, ["snow particles", "cold breath vapor"]),
    ("lying", True, ["fabric folds on surface", "contact shadows"]),
    ("pool", True, ["water surface caustics", "reflected light on skin"]),
    ("action", True, ["motion tension", "dynamic posture"]),
    ("hair_color", True, ["hair highlights", "strand shading"]),
    ("eye_color", True, ["detailed iris", "eye highlights"]),
    ("glasses", True, ["lens reflection", "thin frame detail"]),
    ("hat", True, ["hat brim shadow", "fabric texture on the hat"]),
    ("solo", True, ["clean composition", "single subject focus"]),
    ("full_body", True, ["full figure framing", "consistent proportions"]),
]


# ---------------------------------------------------------------- 场景归属
# 场景标签本身不含 indoor/outdoor 字样，靠这张表推断，组合扩写才不会退化成万金油。
INDOOR_KEYS = (
    "library", "classroom", "bedroom", "living room", "kitchen", "bathroom",
    "bathhouse", "bookstore", "bookshop", "cafe", "coffee", "bar", "restaurant",
    "dining", "mall", "shopping", "office", "meeting room", "corridor", "hallway",
    "stairwell", "stairs", "basement", "warehouse", "church", "temple", "castle",
    "throne", "tavern", "inn", "dorm", "fitting room", "elevator", "train interior",
    "bus interior", "airplane", "hospital", "laboratory", "gymnasium", "club room",
    "music room", "art room", "theater", "cinema", "aquarium", "museum", "gallery",
    "store", "supermarket", "izakaya", "tea house", "bakery", "hotel", "restroom",
    "sauna", "indoor", "reading room", "student council", "infirmary", "auditorium",
    "podium", "cubicle", "waiting room", "aisle", "stacks", "tatami", "kotatsu",
    "bathtub", "mirror", "kitchen counter", "long table", "whiteboard",
)
OUTDOOR_KEYS = (
    "street", "city", "alley", "beach", "ocean", "sea", "forest", "field",
    "grassland", "meadow", "mountain", "rooftop", "balcony", "garden", "park",
    "riverside", "riverbank", "lakeside", "lake", "waterfall", "desert", "snowfield",
    "glacier", "ruins", "battlefield", "campsite", "marketplace", "market", "bridge",
    "dock", "pier", "harbor", "port", "lighthouse", "railway", "platform",
    "playground", "amusement", "outdoor", "poolside", "shrine", "torii", "bamboo",
    "maple", "snow", "rain", "night sky", "star", "courtyard", "city wall",
    "gate tower", "grass", "petals", "cherry", "sunflower", "vineyard", "orchard",
    "paddy", "reed", "canyon", "cliff", "cave", "swamp",
)

# ---------------------------------------------------------------- 组合扩写
# 事实组合 → 整句场景短语。命中条件越具体越优先，输出更贴近原句。
COMPOSITES = [
    # —— 具体场景优先 ——
    ({"pool": True}, ["poolside atmosphere", "chlorine-blue water glow"]),
    ({"rain": True, "outdoor": True},
     ["wet street shining under the lights", "rain-soaked air"]),
    ({"rain": True}, ["rain-soaked air", "damp atmosphere"]),
    ({"snow": True}, ["cold snowy air", "breath visible in the cold"]),
    ({"water": True, "person": True},
     ["wet skin catching the light", "damp sheen on the body"]),
    ({"lying": True, "indoor": True},
     ["body settled into the surface", "weight sinking into the mattress"]),
    ({"lying": True}, ["relaxed reclining posture", "body stretched along the surface"]),
    ({"crouch": True}, ["low crouched posture", "compact silhouette"]),
    ({"person": True, "face": True, "closeup": True},
     ["face filling the frame", "expression caught in detail"]),
    ({"clothes": True, "light": True},
     ["fabric catching the light", "cloth texture picked out by the lighting"]),
    ({"clothes": True, "pose": True},
     ["clothes creasing with the pose", "fabric following the body"]),
    # —— 室内外氛围 ——
    ({"indoor": True, "night": True},
     ["a quiet room at night", "warm lamplight pooling in the corner"]),
    ({"indoor": True, "light": True},
     ["light falling through the window onto the floor", "soft window light across the room"]),
    ({"indoor": True, "person": True},
     ["a quiet moment indoors", "unhurried indoor atmosphere"]),
    ({"outdoor": True, "night": True},
     ["a night scene outdoors", "cool night air around the figure"]),
    ({"outdoor": True, "day": True},
     ["bright daylight scene", "clear daytime atmosphere"]),
    ({"outdoor": True, "light": True},
     ["open sky above", "light stretching into the distance"]),
    ({"night": True, "light": True},
     ["neon and lamplight mixing in the dark", "glow against the night"]),
    ({"day": True, "indoor": True},
     ["daylight filling the room", "clean daylight tones"]),
    ({"person": True, "action": True},
     ["mid-action moment", "movement caught in the frame"]),
    ({}, ["atmospheric scene", "mood-driven composition"]),
]


def composite_expand(facts, limit: int = 3):
    """按声明顺序取整句场景短语，具体的排前面，通用条目兜底。"""
    picked = []
    for cond, phrases in COMPOSITES:
        if cond and not all(facts.get(k) == v for k, v in cond.items()):
            continue
        for p in phrases:
            if p not in picked:
                picked.append(p)
        if len(picked) >= limit:
            break
    return picked[:limit]


def complexity_of(text: str, hits: int) -> int:
    """0=短句 1=中等 2=长难句。字数、分句数、命中数三项打分。"""
    n = len(text)
    clauses = len([c for c in re.split(r"[，。；！？、,.!?;:\n]+", text) if c.strip()])
    score = 0
    if n >= 24:
        score += 1
    if n >= 48:
        score += 1
    if clauses >= 4:
        score += 1
    if clauses >= 7:
        score += 1
    if hits >= 5:
        score += 1
    if hits >= 9:
        score += 1
    if score >= 3:
        return 2
    if score >= 1:
        return 1
    return 0


# 基准细节：不管句子长短，都补一点点，让画面不至于太素
BASE_DETAILS = [
    ("person", "detailed face"),
    ("face", "detailed eyes"),
    ("clothes", "detailed clothes"),
    ("pose", "natural pose"),
    ("scene", "detailed background"),
    ("light", "soft lighting"),
    ("camera", "cinematic composition"),
]


def base_details(facts, limit: int = 3):
    """按识别到的事实取最基础的细节标签，最多 limit 个。"""
    out = []
    for key, tag in BASE_DETAILS:
        if facts.get(key):
            out.append(tag)
        if len(out) >= limit:
            break
    return out


def expand_details(facts, level: int):
    """按复杂度补细节。level=0 不补，1 补三成，2 补七成。"""
    if level <= 0:
        return []
    WET_TAGS = {
        "water reflections", "wet surface highlights", "rain streaks",
        "puddle reflections", "snow particles", "cold breath vapor",
        "water surface caustics", "reflected light on skin",
    }
    wet_ok = bool(facts.get("outdoor") or facts.get("pool"))
    wanted = []
    for key, val, tags in DETAIL_RULES:
        if facts.get(key) == val:
            for t in tags:
                if not wet_ok and t in WET_TAGS:
                    continue
                wanted.append(t)
    # 1 级只取前段（更基础的），2 级全上
    if level == 1:
        wanted = wanted[:6]
    return wanted


# ---------------------------------------------------------------- 双人画面

# 双人触发词：中文里表明「画面里有两个人」的写法
DUO_RE = re.compile(
    r"(两人|二人|两个人|两人一起|双人|同框|面对面|两人之间|彼此|两人各自|两人同时|"
    r"2girls|2boys|情侣|恋人|夫妻|兄妹|姐弟|兄弟|双胞胎|搭档|"
    r"两个女孩|两个女生|两个男孩|两个少年|一对|男女|一男一女|一女一男|一男两女|两男一女|"
    r"哥哥和妹妹|姐姐和弟弟|兄弟俩|姐妹俩|姐弟俩|兄妹俩|"
    r"两人并排|两人并肩|两人对坐|一个.{1,6}一个|一边.{1,8}一边)"
)

# 双人专用补充标签：命中时追加
DUO_TAGS = [
    "2people",
    "two people interacting",
    "shared frame",
]

# 双人专用负面：防止画成单人，或两个粘在一起
DUO_NEG = [
    "solo", "solo focus", "1girl alone", "single subject",
    "crossed arms between them", "merged bodies",
    "overlapping faces", "fused limbs", "conjoined",
]

# 双人分配句式：「一个…一个…」「一边…一边…」→ 拆成两个分句
SPLIT_RE = re.compile(r"(?:一个|一边|前者|后者|左边|右边)([^，。；]{1,18})(?:一个|一边|前者|后者|左边|右边)")


KINSHIP = ("哥哥", "弟弟", "妹妹", "姐姐", "父亲", "母亲", "爸爸", "妈妈")


def is_duo(text: str) -> bool:
    """判断是否为双人画面。"""
    if DUO_RE.search(text):
        return True
    # 亲属词成对出现（哥哥…妹妹 / 姐弟…）也算双人；单个「妹妹」不算
    return sum(1 for k in KINSHIP if k in text) >= 2


def duo_split_clauses(text: str):
    """把「一个…一个…」分配句式拆出来，返回 [(分句A, 分句B)] 列表。"""
    out = []
    for m in SPLIT_RE.finditer(text):
        out.append(m.group(0))
    return out


def duo_inject(pos: str, text: str, weights: bool = True):
    """双人画面：去掉 solo 类误命中标签，补双人标签。"""
    parts = [p.strip() for p in pos.split(",") if p.strip()]
    cleaned = []
    for p in parts:
        low = p.lower()
        base = low.strip("()").split(":")[0].strip()
        # 双人句里 solo / 1girl, solo 这种单人独占标签要去掉（保留 1girl/1boy 人数）
        if base in ("solo", "solo focus", "1girl alone", "single subject"):
            continue
        if base == "1girl" and re.search(r"2girls|two girls", text):
            continue
        if base == "1boy" and re.search(r"2boys|two boys", text):
            continue
        cleaned.append(p)
    have = {p.lower().strip("()").split(":")[0].strip() for p in cleaned}
    for t in DUO_TAGS:
        if t not in have:
            cleaned.append(t)
    return ", ".join(cleaned)



# ---------------------------------------------------------------- 分段翻译
# 把画面描述拆成 5 个维度分别翻译，避免不同维度互相干扰（比如服装颜色被当成发色）
SEGMENTS = ("scene", "camera", "character", "clothes", "light")

# 每个分段只保留属于该维度的分类，其余分类标签丢弃
_SEG_KEEP = {
    "scene": ("scene",),
    "camera": ("camera",),
    "character": ("count", "character", "body", "hair", "eyes", "face", "emotion",
                  "pose", "action", "style"),
    "clothes": ("clothes", "prop"),
    "light": ("light",),
}

# 分段额外提示词（补分段专属标签）
_SEG_EXTRA = {
    "scene": [],
    "camera": [],
    "character": [],
    "clothes": [],
    "light": [],
}


def translate_segment(text: str, segment: str, nsfw: bool = False, weights: bool = True):
    """只翻译某一个分段，返回该段翻译后的英文标签串。"""
    text = (text or "").strip()
    if not text:
        return ""
    res = translate(text, nsfw, weights)
    pos = res["positive"]
    keep = _SEG_KEEP.get(segment, ())
    # 去掉质量串
    parts = [p.strip() for p in pos.split(",") if p.strip()]
    out = []
    for p in parts:
        base = p.lower().strip("()").split(":")[0].strip()
        if base in ("masterpiece", "best quality", "very awa", "newest"):
            continue
        out.append(p)
    # 过滤：只保留属于该段分类的标签（用分类反查）
    if segment in _SEG_KEEP:
        cat_of = {}
        for c in ORDER:
            for it in DICT.get(c, []):
                for t in str(it["tag"]).split(","):
                    cat_of.setdefault(t.strip().lower(), c)
        keep_set = set()
        for c in keep:
            for it in DICT.get(c, []):
                for t in str(it["tag"]).split(","):
                    keep_set.add(t.strip().lower())
        kept = []
        for p in out:
            b = p.lower().strip("()").split(":")[0].strip()
            if b in keep_set or b in ("1girl", "1boy", "2girls", "2boys", "solo"):
                kept.append(p)
        out = kept
    return ", ".join(out)


def translate_segments(segments, nsfw: bool = False, weights: bool = True):
    """五个分段输入 → 合并后的 (positive, negative, report)。"""
    from_parts = []
    shown = []
    for name in SEGMENTS:
        t = (segments or {}).get(name, "")
        if not t or not str(t).strip():
            continue
        part = translate_segment(t, name, nsfw, weights)
        if part:
            from_parts.append(part)
            shown.append((name, part))
    pos = ", ".join(from_parts)
    # 负面：用合并后的文本重算一次，取最全的
    merged_text = "，".join(str(segments.get(n, "")).strip() for n in SEGMENTS if str(segments.get(n, "")).strip())
    res = translate(merged_text, nsfw, weights) if merged_text else {"positive": "", "negative": "", "untranslated": []}
    neg = res.get("negative", "")
    report = "分段：" + " / ".join(f"{n} {len(p.split(',')) if p else 0}标签" for n, p in shown)
    return pos, neg, report, shown



# ---------------------------------------------------------------- 模型版本（MOSS / Krea2）
# Anima 吃 Danbooru 标签串；MOSS 和 Krea2 更吃自然语言，所以把标签结果再组织成句子。

MODELS = ("anima", "moss", "k2")

# MOSS 官方推荐的负面 tag（官方向导）
MOSS_NEG = "nsfw, worst quality, bad anatomy, watermark, jpeg artifact"
# Krea2 负面：短、干净（长串对 Krea2 没用）
K2_NEG = "worst quality, low quality, lowres, blurry, bad anatomy, bad hands, extra fingers, watermark, signature, text, logo"

# 从词典分类里提炼可读的「场景/人物」短语
_CAT_ORDER = ("count", "character", "body", "hair", "eyes", "face", "emotion",
              "clothes", "pose", "action", "camera", "scene", "light", "style", "prop", "nsfw")


def _tag_category_map():
    """标签 → 分类（取第一个命中的分类）。用于把命中标签按维度分组。"""
    m = {}
    for c in ORDER:
        for it in DICT.get(c, []):
            for t in str(it["tag"]).split(","):
                m.setdefault(t.strip().lower(), c)
    return m


def _split_tags(pos: str):
    out = []
    for raw in pos.split(","):
        t = raw.strip()
        if not t:
            continue
        out.append(t)
    return out


def _strip_quality(tags):
    q = {"masterpiece", "best quality", "very awa", "newest", "highres", "absurdres"}
    return [t for t in tags if t.lower().strip("()").split(":")[0].strip() not in q]


def _natural_from_tags(tags, with_weights=False):
    """把标签序列转成自然语言：MOSS/K2 大概能读的英文短语串。"""
    phrases = []
    for t in tags:
        raw = t.strip()
        if not raw:
            continue
        core = raw
        if not with_weights:
            core = re.sub(r"^\((.+?):[\d.]+\)$", r"\1", raw)
        core = core.replace("\\", "").replace("_", " ").strip()
        if core:
            phrases.append(core)
    return ", ".join(phrases)


# ---- 自然语言句子生成 -------------------------------------------------

# 生成句子时各维度最多取几个词（太多会读起来像 tag 串）
_SENT_LIMITS = {"who": 2, "look": 4, "wear": 3, "pose": 2, "scene": 2, "light": 2}

# 分类关键词（判断一个标签属于哪个维度）
_DIM_KEYS = {
    "who": ("1girl", "1boy", "2girls", "2boys", "solo", "mature female", "multiple"),
    "look": ("hair", "eyes", "breasts", "body", "skin", "ears", "horns", "tail",
             "wings", "fangs", "abs", "thighs", "mole", "tattoo"),
    "wear": ("shirt", "dress", "skirt", "uniform", "vest", "bikini", "coat", "jacket",
             "pants", "shorts", "gloves", "boots", "socks", "hat", "glasses", "collar",
             "ribbon", "bow", "armor", "apron", "cape", "swimsuit", "kimono", "yukata",
             "sweater", "hoodie", "necklace", "choker", "belt", "scarf", "leotard"),
    "pose": ("sitting", "standing", "lying", "prone", "on back", "on stomach",
             "kneeling", "squatting", "reading", "holding", "looking", "reclining",
             "leaning", "sleeping", "face-to-face", "crossed legs",
             "arms up", "hand on", "hand in", "own hands"),
    "scene": ("library", "bookshelf", "room", "street", "pool", "beach", "classroom",
              "outdoor", "indoor", "floor", "table", "window", "sky", "sunset", "night",
              "forest", "garden", "city", "station", "shrine", "castle", "field",
              "between bookshelves", "poolside", "bed", "couch", "desk", "hallway"),
    "light": ("light", "backlight", "sunlight", "shadow", "ray", "glow", "dusk",
              "lamplight", "moonlight", "sunset", "evening", "god rays"),
    "face": ("blush", "smile", "smiling", "expressionless", "tears", "crying", "shy",
             "embarrassed", "closed eyes", "open mouth", "looking at viewer"),
}


def _plain(t):
    """把 (tag:1.2) 变成 tag，去转义、去下划线。"""
    t = str(t).strip()
    t = re.sub(r"^\((.+?):[\d.]+\)$", r"\1", t)
    t = t.replace("\\", "").replace("_", " ").strip()
    return t


def _classify(tag):
    low = tag.lower()
    for dim, keys in _DIM_KEYS.items():
        if any(k in low for k in keys):
            return dim
    return None


def _pick_sentence_parts(pos):
    """从标签串里按维度挑出句子用的词，返回 dict。

    优先级：先选简单名词短语，跳过 details / abstract 类的词。
    """
    tags = [_plain(t) for t in _strip_quality(_split_tags(pos))]
    skip = {"detailed face", "detailed eyes", "detailed clothes", "detailed background",
            "detailed skin", "detailed hair", "individual hair strands", "natural pose",
            "weight shift", "fabric tension", "fabric folds", "clothing wrinkles",
            "soft lighting", "volumetric lighting", "light and shadow contrast",
            "detailed background", "environment details", "clean composition",
            "single subject focus", "soft skin shading", "eyelashes"}
    groups = {}
    for t in tags:
        if not t or t in skip:
            continue
        # 细节类短语不该进句子的名词位（否则像 "room interior details" 会误进 look）
        low0 = t.lower()
        if "details" in low0 or low0.startswith("detailed "):
            continue
        # 颜色词（绿发/白发）不带 hair 后缀时会进 look 也不影响
        low = t.lower()
        for dim in ("who", "look", "wear", "pose", "scene", "light"):
            if any(k in low for k in _DIM_KEYS[dim]):
                groups.setdefault(dim, []).append(t)
                break
    # 去重保留少量
    out = {}
    for dim, items in groups.items():
        lim = _SENT_LIMITS.get(dim, 3)
        seen, kept = set(), []
        for it in items:
            if it.lower() not in seen:
                seen.add(it.lower())
                kept.append(it)
            if len(kept) >= lim:
                break
        out[dim] = kept
    return out


def _join_words(words, sep=", "):
    words = [w for w in words if w]
    if not words:
        return ""
    if len(words) == 1:
        return words[0]
    return sep.join(words[:-1]) + " and " + words[-1]


def _sentence_from_tags(pos, facts=None):
    """用模板拼 2-4 句英文描述。

    结构：
      A girl with green hair and horns, wearing a school uniform and a vest,
      is sitting in a library. She looks shy. Soft evening light and backlighting.
    """
    parts = _pick_sentence_parts(pos)
    who_all = parts.get("who", [])
    who = [w for w in who_all if not w.lower().startswith("solo")]
    look = [t for t in parts.get("look", []) if any(k in t for k in
            ("hair", "eyes", "horns", "ears", "tail", "wings"))][:3]
    wear = parts.get("wear", [])[:3]
    pose = parts.get("pose", [])[:2]
    scene = [t for t in parts.get("scene", [])
             if "atmosphere" not in t and "moment" not in t and "details" not in t][:1]
    light = parts.get("light", [])[:2]
    face = parts.get("face", [])[:2]

    # 人数：多个 count 词只留第一个（2girls 优先于 1girl）
    subj = who[0] if who else ""

    s = []
    plural = bool(subj and (subj.startswith("2") or subj.startswith("3") or subj.startswith("multiple") or "girls" in subj or "boys" in subj))
    be = "are" if plural else "is"
    if subj or look:
        if subj:
            head = subj
        else:
            head = "A figure"
        if look:
            head += " with " + _join_words(look)
        s.append(head)
    if wear:
        s.append("wearing " + _join_words(wear))
    if pose:
        s.append(be + " " + _join_words(pose))
    if scene:
        s.append("in " + _join_words(scene))
    if s:
        # 拼成一句："1girl with green hair, wearing ..., is sitting in a library."
        first = s[0]
        rest = s[1:]
        # 把 wearing 并入第一句；is ... 也并入
        sentence = first
        for r in rest:
            if r.startswith("wearing"):
                sentence += ", " + r
            elif r.startswith("is ") or r.startswith("are "):
                sentence += ", " + r
            elif r.startswith("in "):
                sentence += " " + r
        if not sentence.endswith("."):
            sentence += "."
        out_sents = [sentence]
    else:
        out_sents = []
    if face:
        out_sents.append("She looks " + _join_words(face) + ".")
    if light:
        out_sents.append(_join_words(light) + ".")
    return " ".join(out_sents).strip()


def _expanded_tags_for_model(res):
    """把 Anima 结果里所有可读短语集中起来（细节 + 组合扩写 + 残片）。"""
    out = []
    for key in ("details", "composites"):
        for t in res.get(key) or []:
            out.append(t)
    if res.get("fallback"):
        out.append(res["fallback"])
    return out


def _extra_words(res, sentence, limit=6):
    """句尾补的细节短语：details / composites / fallback 里句子没提到的。"""
    low = sentence.lower()
    out = []
    for t in _expanded_tags_for_model(res):
        for piece in str(t).split(","):
            p = _plain(piece)
            if p and p.lower() not in low and p not in out:
                out.append(p)
        if len(out) >= limit:
            break
    return out[:limit]


def translate_moss(text: str, nsfw: bool = False, weights: bool = True):
    """MOSS-Image：自然语言段落 + 少量补词。"""
    res = translate(text, nsfw, weights)
    sentence = _sentence_from_tags(res["positive"])
    extra = _extra_words(res, sentence, limit=6)
    if sentence:
        pos = sentence + (" " + ", ".join(extra) if extra else "")
    else:
        pos = _natural_from_tags(_strip_quality(_split_tags(res["positive"])), with_weights=False)
    neg = MOSS_NEG.replace("nsfw, ", "") if nsfw else MOSS_NEG
    report = f"MOSS · 命中 {res.get('hits', 0)} 词条 · 自然语言 {len(sentence.split())} 词"
    return {"positive": pos, "negative": neg, "report": report,
            "fallback": res.get("fallback", ""), "untranslated": res.get("untranslated", [])}


def translate_k2(text: str, nsfw: bool = False, weights: bool = True):
    """Krea2：自然语言 + 少量补词（构图听话、程度准）。"""
    res = translate(text, nsfw, weights)
    sentence = _sentence_from_tags(res["positive"])
    extra = _extra_words(res, sentence, limit=5)
    if sentence:
        pos = sentence + (" " + ", ".join(extra) if extra else "")
    else:
        pos = _natural_from_tags(_strip_quality(_split_tags(res["positive"])), with_weights=False)
    report = f"K2 · 命中 {res.get('hits', 0)} 词条 · 自然语言 {len(sentence.split())} 词"
    return {"positive": pos, "negative": K2_NEG, "report": report,
            "fallback": res.get("fallback", ""), "untranslated": res.get("untranslated", [])}


def translate_model(text: str, model: str = "anima", nsfw: bool = False, weights: bool = True):
    """按模型版本翻译。anima=原标签串，moss/k2=自然语言版本。"""
    m = (model or "anima").lower()
    if m == "moss":
        return translate_moss(text, nsfw, weights)
    if m == "k2":
        return translate_k2(text, nsfw, weights)
    r = translate(text, nsfw, weights)
    r["report"] = f"Anima · 命中 {r.get('hits', 0)} 词条"
    return r



def translate(text: str, nsfw: bool, weights: bool = True):
    # 比喻和动宾模板必须先于标签匹配，否则关键词会被词库先吃掉
    pre_phrases, text2 = apply_patterns(METAPHORS, text)
    vo_phrases, text2 = apply_patterns(VO_PATTERNS, text2)
    pre_phrases = list(dict.fromkeys(pre_phrases + vo_phrases))

    pos, facts = build_positive(text2, nsfw)

    duo = is_duo(text)
    if duo:
        # 双人句：去掉 solo / solo focus 这类单人独占标签，补双人标签
        pos = duo_inject(pos, text, weights)
        facts["solo"] = False
        facts["duo"] = True

    # 关键词事实补全：雨雪水面这些常出现在描写里，不一定是标签
    if re.search(r"雨|rain", text2):
        facts["rain"] = True
        facts["water"] = True
    if re.search(r"雪|snow", text2):
        facts["snow"] = True
    if re.search(r"水|泳池|池|海|湖|河", text2):
        facts["water"] = True
    if re.search(r"夜|霓虹|夜灯", text2):
        facts["night"] = True
    if re.search(r"晨|白天|正午|阳光", text2):
        facts["day"] = True
    neg = build_negative(facts, nsfw)
    if duo:
        # 双人画面：去掉为了单人加的 solo/crowd 反词，补双人纠错词
        for bad in ("multiple girls", "2girls", "1boy", "crowd", "other people"):
            neg = ", ".join(t.strip() for t in neg.split(",") if t.strip() != bad)
        neg = neg + ", " + ", ".join(DUO_NEG)
    hits = len(match_entries(text2))

    # 词库没覆盖的部分，翻成英文短语
    _, residual = match_entries_keep_residual(text2)
    phrase, untranslated = fallback_sentence(residual) if residual.strip() else ("", [])
    if phrase:
        # 去掉已经被标签覆盖的短语，避免 standing 这类词重复出现
        low = pos.lower()
        kept = []
        for clause in phrase.split(", "):
            toks = [t for t in clause.replace(",", " ").split() if len(t) > 2]
            if toks and all(t in low for t in toks):
                continue
            kept.append(clause)
        phrase = ", ".join(kept)

    # 细节：短句补基准层，长句在基准层上叠加
    level = complexity_of(text2, hits)
    details = []
    have = {t.strip().lower() for t in pos.split(",")}

    def push(tags):
        for tag in tags:
            if tag.lower() not in have:
                have.add(tag.lower())
                details.append(tag)

    if level == 0:
        push(base_details(facts, limit=3))
    elif level == 1:
        push(base_details(facts, limit=3))
        push(expand_details(facts, 1))
        details = details[:9]
    else:
        push(base_details(facts, limit=3))
        push(expand_details(facts, 2))

    # 组合扩写：按句子复杂度决定补几条
    comp_limit = 1 if level == 0 else (2 if level == 1 else 3)
    composites = []
    have2 = {t.strip().lower() for t in pos.split(",")}
    for p in composite_expand(facts, limit=comp_limit):
        if p.lower() not in have2:
            have2.add(p.lower())
            composites.append(p)

    if duo:
        # 双人画面：single subject focus 这类细节是单人的，删掉
        details = [x for x in details if x not in ("clean composition", "single subject focus")]
    if details:
        pos = pos + ", " + ", ".join(details)
    if composites:
        pos = pos + ", " + ", ".join(composites)

    # 同义复指去重（标签区与细节区一起过）
    parts = [p.strip() for p in pos.split(",") if p.strip()]
    parts = dedupe_synonyms(parts)
    pos = ", ".join(parts)

    # 标签加权
    if weights:
        pos = apply_weights(pos)

    if pre_phrases:
        pre_txt = ", ".join(dict.fromkeys(pre_phrases))
        phrase = (pre_txt + ", " + phrase).strip(", ") if phrase else pre_txt
    if phrase:
        pos = pos + ", " + phrase

    return {"positive": pos, "negative": neg, "hits": hits,
            "fallback": phrase, "details": details, "level": level,
            "untranslated": untranslated, "composites": composites,
            "engine": "local"}


# ---------------------------------------------------------------- LoRA 解析

def parse_safetensors_bytes(raw: bytes):
    if len(raw) < 12:
        raise ValueError("文件太小，不是 safetensors")
    n = struct.unpack("<Q", raw[:8])[0]
    if n <= 0 or n > 50 * 1024 * 1024:
        raise ValueError("头部长度异常，可能不是 safetensors")
    header = json.loads(raw[8:8 + n].decode("utf-8", "ignore"))
    return header.get("__metadata__") or {}, [k for k in header if k != "__metadata__"]


def explain_tag(tag: str) -> str:
    t = tag.lower().replace("\\", "").strip()
    if t in TAG_CN:
        return TAG_CN[t]
    for k, v in TAG_CN.items():
        if k and k in t:
            return v
    return ""


def lora_report(raw: bytes, filename: str):
    meta, tensors = parse_safetensors_bytes(raw)
    base = (meta.get("ss_sd_model_name") or meta.get("base_model")
            or meta.get("lora_base_model") or "")
    b = str(base).lower()
    arch = "MOSS" if "moss" in b or meta.get("ss_base_model_version") == "moss" else (
        "anima" if "anima" in b or meta.get("ss_base_model_version") == "anima" else "未知")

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

    return {
        "file": filename,
        "size_mb": round(len(raw) / 1024 / 1024, 1),
        "arch": arch,
        "base": base,
        "rank": str(meta.get("ss_network_dim") or meta.get("lora_rank") or ""),
        "alpha": str(meta.get("ss_network_alpha") or ""),
        "triggers": triggers,
        "char_tags": char_tags,
        "tags": top,
        "explained": [{"tag": t, "cn": explain_tag(t)} for t in top[:16]],
        "tensor_count": len(tensors),
    }
