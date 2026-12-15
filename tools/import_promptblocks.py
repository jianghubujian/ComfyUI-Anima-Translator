"""把 ComfyUI-PromptBlocks 的 10 万条中英词库导入 Anima 翻译器词库。

来源：https://github.com/MagnusLunar/ComfyUI-PromptBlocks
  data/tags.tsv       英文标签 \t 中文释义（106626 行）
  data/categories.tsv 英文标签 \t 分组（5497 行）

处理：
  1. 过滤噪音：无中文 / 单字 / 超过 30 字 / 中文占比 < 50% / 含竖线 / 同文
  2. 中文别名去重（已有词条优先）
  3. 分类映射 + 关键词兜底：outfit→clothes、expression→face、r18→nsfw、
     person→hair/eyes/count/body，未分类的按关键词猜
  4. 新增 prop / misc 两个分类，插在 style 与 nsfw 之间

用法：python import_promptblocks.py <输出路径>
"""

import collections
import io
import json
import os
import re
import sys

SRC = r"C:\Users\江湖\Documents\PromptBlocks_src"
BASE = r"D:\Comfy-Desktop\ComfyUI-Installs\ComfyUI\ComfyUI\custom_nodes\ComfyUI-Anima-Translator\dict_zh.json"

CJK = re.compile(r"[\u4e00-\u9fff]")

NSFW_RE = re.compile(
    r"nude|naked|nipple|breast|pussy|penis|sex\b|sexual|cum\b|orgasm|masturbat|"
    r"bondage|bdsm|topless|bottomless|panties|lingerie|underwear|bra\b|thong|"
    r"ahegao|futanari|yaoi|yuri|tentacle|fetish|erotic|lewd|nsfw|r18|"
    r"areola|labia|clitoris|anus|ass\b|fellatio|fellat|deepthroat|creampie|"
    r"cunnilingus|squirting|rape|dildo|vibrator|penetration|spread legs|"
    r"exposed|undress|see-through|wet pussy|pussy juice|sex toy|sensitive$|"
    r"questionable$|explicit$|straddling|on all fours|doggystyle|missionary|"
    r"girl on top|standing sex|group sex|orgy|pregnant|breastfeeding|lactation|"
    r"bestiality|suspension|blindfold|gag\b|collar|leash|handcuffs|nipple clamps|"
    r"shibari|rope bondage|public indecency|exhibitionism|wardrobe malfunction|"
    r"rolling eyes|eye roll|tongue out|drool|thighs|inner thigh|navel|"
    r"bare shoulders|bare back|bare midriff|cleavage|underboob|sideboob"
)

CAT_SIMPLE = {
    "outfit": "clothes",
    "scene": "scene",
    "action": "action",
    "style": "style",
    "expression": "face",
    "camera": "camera",
    "prop": "prop",
    "r18": "nsfw",
}

CAMERA_RE = re.compile(
    r"view|angle|shot|close-up|cowboy|depth of field|blur|focus|bokeh|"
    r"from above|from below|from behind|from side|perspective|panorama|"
    r"fisheye|silhouette|symmetry|framing|portrait|profile|"
    r"upper body|full body|lower body|centered|composition|"
    r"wide shot|long shot|medium shot|dutch|tsurime|tareme|"
    r"looking at|looking (away|down|up|back|to the side)|"
    r"looking to the side|head tilt|eye focus|face focus|"
    r"film grain|chromatic aberration|vignetting|lens flare|"
    r"foreshortening"
)

COUNT_RE = re.compile(r"^(\d+\s*(girl|boy|girls|boys|other)|\d+others|solo|"
                      r"multiple (girls|boys|others)|crowd|no humans|empty)$")

OUTFIT_RE = re.compile(
    r"shirt|dress|skirt|coat|jacket|pants|shorts|jeans|sweater|hoodie|"
    r"uniform|kimono|yukata|bikini|swimsuit|lingerie|bra\b|panties|"
    r"socks|stockings|thighhighs|pantyhose|boots|shoes|sneakers|sandals|"
    r"gloves|glasses|eyewear|hat|cap|beret|helmet|crown|ribbon|bow\b|"
    r"necklace|earrings|bracelet|ring\b|watch|choker|collar|scarf|shawl|"
    r"cape|apron|armor|pauldrons|gauntlet|belt|tie\b|necktie|briefs|"
    r"leotard|bodysuit|corset|garter|fishnet|cloak|robe|costume|outfit|"
    r"accessories|eyepatch|mask|goggles|headband|hairband|hairclip|"
    r"hairpin|hair ornament|veil|wings|tail|horns|ears|halo|painted nails|"
    r"nail polish|makeup|lipstick|eyeshadow|necklace|anklet|"
    r"uniform|scarf|maid|nurse|serafuku|sailor collar|serafuku"
)

SCENE_RE = re.compile(
    r"room|street|forest|library|school|classroom|bedroom|kitchen|bathroom|"
    r"house|building|city|town|village|beach|sea|ocean|lake|river|pool|"
    r"sky|outdoors|indoors|sunset|sunrise|night|day|morning|evening|"
    r"dusk|dawn|noon|cloud|rain|snow|wind|window|door|wall|floor|"
    r"ceiling|grass|flower|tree|plant|mountain|field|garden|park|"
    r"station|train|bus|car|airplane|castle|church|temple|shrine|"
    r"market|shop|store|restaurant|cafe|café|bar|bed|sofa|couch|chair|"
    r"table|desk|shelf|bookshelf|bookcase|curtain|light|lamp|lantern|"
    r"neon|shrine|gate|bridge|ruin|ruins|cave|waterfall|desert|"
    r"island|harbor|port|dock|ship|boat|space|galaxy|stars|moon|"
    r"puddle|grassland|meadow|cliff|valley|canyon|beach|"
    r"stage|auditorium|theater|cinema|gym|playground|"
    r"stairs|staircase|rooftop|balcony|terrace|corridor|hallway|"
    r"basement|attic|elevator|escalator|crowd|background|"
    r"hair|eyes|skin|sweat|tears|blush|scar|tattoo|muscular|"
    r"smile|frown|expression|open mouth|closed mouth|"
    r"sitting|standing|lying|walking|running|jumping|holding|"
    r"reading|writing|eating|drinking|sleeping|smoking|"
    r"fighting|dancing|singing|playing|swimming|"
    r"posing|leaning|kneeling|squatting|bending|stretching|"
    r"straddling|crouching|hugging|kissing|carrying|"
    r"masterpiece|best quality|high quality|worst quality|"
    r"low quality|normal quality|highres|absurdres|lowres|"
    r"bad anatomy|bad hands|extra digits|missing fingers|"
    r"watermark|signature|username|artist name|logo|text\b|"
    r"1girl|1boy|solo|multiple|"
    r"horror|scary|comic|manga|anime|realistic|photo|sketch|"
    r"watercolor|oil painting|pixel art|3d|cgi|lineart|"
    r"monochrome|greyscale|colored|flat color|cel shading|"
    r"chibi|furry|anthro"
)

BODY_RE = re.compile(
    r"hair|eyes?\b|eyelashes|eyebrows|skin|body|figure|torso|hip|"
    r"waist|thigh|legs|foot|feet|arm\b|arms\b|hand\b|hands\b|"
    r"finger|nail|face|cheek|lip\b|lips\b|nose|mouth|teeth|tongue|"
    r"ear\b|ears\b|neck|shoulder|back\b|chest|breast|belly|navel|"
    r"tattoo|scar|mole|freckle|sweat|muscle|muscular|slim|chubby|"
    r"fat\b|tall|short|young|old\b|mature|teen|adult|child|"
    r"loli|shota|furry|kemonomimi|ears|tail|wings|horn|halo|"
    r"fangs|tongue|feet|armpit|abs\b|collarbone|thighs|"
    r"dark skin|pale skin|tan\b|tanlines|glasses|eyepatch"
)


def guess_cat(en, cat):
    low = en.lower()
    if cat:
        if cat == "person":
            if COUNT_RE.search(low):
                return "count"
            if re.search(r"\bhair\b|\bhairstyle\b|\bbangs\b|sidelocks|twintails|ponytail|braid|bun\b", low):
                return "hair"
            if re.search(r"\beye|\biris\b", low):
                return "eyes"
            if re.search(r"\bface\b|eyeshadow|lipstick|makeup|eyelashes|eyebrows|blush", low):
                return "face"
            return "body"
        return CAT_SIMPLE.get(cat, "misc")
    # 没有分类信息：靠关键词
    if NSFW_RE.search(low):
        return "nsfw"
    if COUNT_RE.search(low):
        return "count"
    if CAMERA_RE.search(low):
        return "camera"
    if re.search(r"\bhair\b|bangs|sidelocks|twintails|ponytail|braid|hairbun|bun\b|ahoge|hime cut|bob cut|pixie cut", low):
        return "hair"
    if re.search(r"\beyes?\b|iris\b|pupils\b", low):
        return "eyes"
    if re.search(r"\bface\b|expression|smile|frown|blush|tears|crying|angry|surprised|scared|sleepy|smirk|pout|grin|open mouth|closed mouth|tongue|fang\b|sweat drop", low):
        return "face"
    if OUTFIT_RE.search(low):
        return "clothes"
    if BODY_RE.search(low):
        return "body"
    if re.search(r"\bsitting\b|\bstanding\b|\blying\b|\bwalking\b|\brunning\b|\bjumping\b|\bholding\b|\breading\b|\bwriting\b|\beating\b|\bdrinking\b|\bsleeping\b|\bposing\b|\bleaning\b|\bkneeling\b|\bsquatting\b|\bbending\b|\bstretching\b|\bsmoking\b|\bfighting\b|\bdancing\b|\bsinging\b|\bplaying\b|\bswimming\b|\bhugging\b|\bkissing\b|\bcarrying\b|\bstraddling\b|\bcrouching\b|\bshielding\b|\badjusting\b|\bwiping\b|\btouching\b|\bstroking\b|\bgripping\b|\bpressing\b|\bpressing\b", low):
        return "action"
    if SCENE_RE.search(low):
        return "scene"
    if re.search(r"style|quality|masterpiece|art\b|artist|photo|photograph|realistic|anime|manga|comic|illustration|sketch|watercolor|painting|drawing|pixel|3d|cgi|lineart|monochrome|greyscale|colored|cel shading|chi |chibi|furry|anthro|render|poster|cover|logo", low):
        return "style"
    return "misc"


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\江湖\Documents\dict_zh_merged.json"
    d = json.load(io.open(BASE, encoding="utf-8"))
    order = d["_meta"]["order"]

    # 新分类插入位置：style 之后、nsfw 之前
    if "style" in order:
        pos = order.index("style") + 1
        for newcat in ("prop", "misc"):
            if newcat not in order:
                order.insert(pos, newcat)
                pos += 1
    d.setdefault("prop", [])
    d.setdefault("misc", [])

    zh_seen = set()
    tag_seen = set()
    for cat in order:
        for it in d.get(cat, []):
            for k in str(it["zh"]).split("|"):
                zh_seen.add(k.strip().lower())
            for t in str(it["tag"]).split(","):
                tag_seen.add(t.strip().lower())

    cats = {}
    for ln in io.open(os.path.join(SRC, "data_categories.tsv"), encoding="utf-8"):
        if ln.startswith("#") or not ln.strip():
            continue
        p = ln.rstrip("\n").split("\t")
        if len(p) >= 2:
            cats[p[0].lower()] = p[1]

    stats = collections.Counter()
    for ln in io.open(os.path.join(SRC, "data_tags.tsv"), encoding="utf-8"):
        p = ln.rstrip("\n").split("\t")
        if len(p) != 2:
            stats["格式"] += 1
            continue
        en, zh = p[0].strip(), p[1].strip()
        if not en or not zh:
            stats["空"] += 1
            continue
        if zh.lower() == en.lower() or "|" in zh:
            stats["过滤"] += 1
            continue
        if not CJK.search(zh) or len(zh) <= 1 or len(zh) > 30:
            stats["长度"] += 1
            continue
        if len(CJK.findall(zh)) / len(zh) < 0.5:
            stats["中文占比低"] += 1
            continue
        if zh.lower() in zh_seen:
            stats["中文已有"] += 1
            continue
        if en.lower() in tag_seen:
            stats["标签已有"] += 1
            continue

        cat = guess_cat(en, cats.get(en.lower(), ""))
        d.setdefault(cat, []).append({"zh": zh, "tag": en})
        zh_seen.add(zh.lower())
        tag_seen.add(en.lower())
        stats["导入 " + cat] += 1

    json.dump(d, io.open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    total = sum(len(d.get(c, [])) for c in order)
    print("写出:", out_path)
    print("新导入:", sum(v for k, v in stats.items() if k.startswith("导入")))
    for k, v in stats.most_common():
        print(f"  {k:16}{v}")
    print("总记录:", total)
    for c in order:
        print(f"  {c:10}{len(d.get(c, []))}")


if __name__ == "__main__":
    main()
