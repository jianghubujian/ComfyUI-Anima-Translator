"""生成「anima翻译器-简单工作流.json」（ComfyUI 图形界面格式）。

结构：
  CLIPLoader ─→ 翻译器.clip
                ↓ positive / negative
              正面 / 负面 CLIPTextEncode ─→ KSamplerAdvanced（一采）
  UNETLoader ─────────────────────────→ KSamplerAdvanced
  EmptyLatent ───────────────────────→ KSamplerAdvanced ─→ LatentUpscaleBy ─→ KSamplerAdvanced（二采）
  VAELoader ─────────────────────────→ VAEDecodeTiled ─→ SaveImage

输出：
  D:\\Comfy-Desktop\\ComfyUI-Installs\\ComfyUI\\ComfyUI\\user\\default\\workflows\\anima翻译器-简单工作流.json
  D:\\杂项\\anima翻译器-简单工作流.json（副本）
"""

import json
import os
import uuid

OUT1 = r"C:\Users\江湖\Documents\anima翻译器-简单工作流.json"
OUT2 = r"C:\Users\江湖\Documents\anima翻译器-简单工作流_copy.json"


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


TEXT = "黄昏的图书馆里，绿发少女坐在书架间看书，龙角，逆光"

nodes = [
    # 1 UNETLoader
    node(1, "UNETLoader", [-520, 160], [300, 82],
         [w("unet_name", "COMBO"), w("weight_dtype", "COMBO")],
         [{"name": "MODEL", "type": "MODEL", "links": [1, 2], "slot_index": 0}],
         ["anima-base-v1.0.safetensors", "default"], title="① 主模型 UNET", order=1),
    # 2 CLIPLoader
    node(2, "CLIPLoader", [-520, 40], [300, 106],
         [w("clip_name", "COMBO"), w("type", "COMBO"), w("device", "COMBO")],
         [{"name": "CLIP", "type": "CLIP", "links": [3, 4, 5], "slot_index": 0}],
         ["qwen_3_06b_base.safetensors", "stable_diffusion", "default"],
         title="② 文本编码器（也是翻译用的大模型）", order=2),
    # 3 VAELoader
    node(3, "VAELoader", [-520, 300], [300, 58],
         [w("vae_name", "COMBO")],
         [{"name": "VAE", "type": "VAE", "links": [17], "slot_index": 0}],
         ["qwen_image_vae.safetensors"], title="③ VAE", order=3),
    # 4 翻译器
    node(4, "AnimaPromptTranslator", [-180, 40], [440, 440],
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
    # 13 翻译报告
    node(13, "AnimaTextDisplay", [-180, 520], [440, 140],
         [{"name": "text", "type": "STRING", "link": 8}, w("label", "STRING")],
         [],
         ["翻译报告"], title="翻译报告（命中数 / LLM 情况）", order=5),
    # 5 正面 CLIPTextEncode
    node(5, "CLIPTextEncode", [320, 40], [400, 150],
         [{"name": "clip", "type": "CLIP", "link": 4},
          {"name": "text", "type": "STRING", "widget": {"name": "text"}, "link": 6}],
         [{"name": "CONDITIONING", "type": "CONDITIONING", "links": [9, 10], "slot_index": 0}],
         ["（由翻译器输出，已连接）"], title="⑤ 正面提示词框", order=6),
    # 6 负面 CLIPTextEncode
    node(6, "CLIPTextEncode", [320, 250], [400, 150],
         [{"name": "clip", "type": "CLIP", "link": 5},
          {"name": "text", "type": "STRING", "widget": {"name": "text"}, "link": 7}],
         [{"name": "CONDITIONING", "type": "CONDITIONING", "links": [11, 12], "slot_index": 0}],
         ["（由翻译器输出，已连接）"], title="⑥ 负面提示词框", order=7),
    # 7 EmptyLatentImage
    node(7, "EmptyLatentImage", [320, 450], [320, 110],
         [w("width", "INT"), w("height", "INT"), w("batch_size", "INT")],
         [{"name": "LATENT", "type": "LATENT", "links": [13], "slot_index": 0}],
         [832, 1216, 1], title="⑦ 画布 832×1216", order=8),
    # 8 一采
    node(8, "KSamplerAdvanced", [760, 40], [340, 340],
         [{"name": "model", "type": "MODEL", "link": 1},
          {"name": "positive", "type": "CONDITIONING", "link": 9},
          {"name": "negative", "type": "CONDITIONING", "link": 11},
          {"name": "latent_image", "type": "LATENT", "link": 13},
          w("add_noise", "COMBO"), w("noise_seed", "INT"), w("steps", "INT"),
          w("cfg", "FLOAT"), w("sampler_name", "COMBO"), w("scheduler", "COMBO"),
          w("start_at_step", "INT"), w("end_at_step", "INT"),
          w("return_with_leftover_noise", "COMBO")],
         [{"name": "LATENT", "type": "LATENT", "links": [14], "slot_index": 0}],
         ["enable", 20261215, "fixed", 9, 1.3, "euler", "simple", 0, 10000, "disable"],
         title="⑧ 一采 · 9 步 cfg1.3", order=9),
    # 9 LatentUpscaleBy
    node(9, "LatentUpscaleBy", [760, 430], [300, 82],
         [{"name": "samples", "type": "LATENT", "link": 14},
          w("upscale_method", "COMBO"), w("scale_by", "FLOAT")],
         [{"name": "LATENT", "type": "LATENT", "links": [15], "slot_index": 0}],
         ["bislerp", 1.5], title="⑨ 放大 1.5× → 1248×1824", order=10),
    # 10 二采
    node(10, "KSamplerAdvanced", [1130, 40], [340, 340],
         [{"name": "model", "type": "MODEL", "link": 2},
          {"name": "positive", "type": "CONDITIONING", "link": 10},
          {"name": "negative", "type": "CONDITIONING", "link": 12},
          {"name": "latent_image", "type": "LATENT", "link": 15},
          w("add_noise", "COMBO"), w("noise_seed", "INT"), w("steps", "INT"),
          w("cfg", "FLOAT"), w("sampler_name", "COMBO"), w("scheduler", "COMBO"),
          w("start_at_step", "INT"), w("end_at_step", "INT"),
          w("return_with_leftover_noise", "COMBO")],
         [{"name": "LATENT", "type": "LATENT", "links": [16], "slot_index": 0}],
         ["enable", 20261215, "fixed", 10, 1.0, "euler", "simple", 7, 10000, "disable"],
         title="⑩ 二采 · 10 步 cfg1.0（从第7步接）", order=11),
    # 11 VAEDecodeTiled
    node(11, "VAEDecodeTiled", [1500, 40], [300, 160],
         [{"name": "samples", "type": "LATENT", "link": 16},
          {"name": "vae", "type": "VAE", "link": 17},
          w("tile_size", "INT"), w("overlap", "INT"),
          w("temporal_size", "INT"), w("temporal_overlap", "INT")],
         [{"name": "IMAGE", "type": "IMAGE", "links": [18], "slot_index": 0}],
         [512, 64, 64, 8], title="⑪ 解码", order=12),
    # 12 SaveImage
    node(12, "SaveImage", [1850, 40], [420, 360],
         [{"name": "images", "type": "IMAGE", "link": 18}, w("filename_prefix", "STRING")],
         [{"name": "images", "type": "IMAGE", "links": [], "slot_index": 0}],
         ["animax/translated"], title="⑫ 保存到 output/animax/translated", order=13),
]

links = [
    [1, 1, 0, 8, 0, "MODEL"],       # UNET → 一采 model
    [2, 1, 0, 10, 0, "MODEL"],      # UNET → 二采 model
    [3, 2, 0, 4, 0, "CLIP"],        # CLIP → 翻译器 clip
    [4, 2, 0, 5, 0, "CLIP"],        # CLIP → 正面 encode
    [5, 2, 0, 6, 0, "CLIP"],        # CLIP → 负面 encode
    [6, 4, 0, 5, 1, "STRING"],      # 翻译器 positive → 正面 text
    [7, 4, 1, 6, 1, "STRING"],      # 翻译器 negative → 负面 text
    [8, 4, 2, 13, 0, "STRING"],     # 翻译器 report → 报告显示
    [9, 5, 0, 8, 1, "CONDITIONING"],   # 正面 → 一采 positive
    [10, 5, 0, 10, 1, "CONDITIONING"], # 正面 → 二采 positive
    [11, 6, 0, 8, 2, "CONDITIONING"],  # 负面 → 一采 negative
    [12, 6, 0, 10, 2, "CONDITIONING"], # 负面 → 二采 negative
    [13, 7, 0, 8, 3, "LATENT"],     # EmptyLatent → 一采 latent
    [14, 8, 0, 9, 0, "LATENT"],     # 一采 → 放大
    [15, 9, 0,10, 3, "LATENT"],     # 放大 → 二采 latent
    [16, 10, 0, 11, 0, "LATENT"],   # 二采 → 解码
    [17, 3, 0, 11, 1, "VAE"],       # VAE → 解码
    [18, 11, 0, 12, 0, "IMAGE"],    # 解码 → SaveImage
]

wf = {
    "id": str(uuid.uuid4()),
    "revision": 0,
    "last_node_id": 13,
    "last_link_id": 18,
    "nodes": nodes,
    "links": links,
    "groups": [],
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
        assert ids[on]["outputs"][oslot]["links"] and lid in ids[on]["outputs"][oslot]["links"], \
            f"link {lid} 未出现在输出 links"
        assert ids[tn]["inputs"][tslot]["link"] == lid, f"link {lid} 目标 link 未回写"
        lk[lid] = l
    assert len(lk) == len(wf["links"]), "link id 重复"
    print("校验通过：节点", len(ids), "连线", len(lk))


validate(wf)
json.dump(wf, open(OUT1, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
json.dump(wf, open(OUT2, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("写出:", OUT1)
print("写出:", OUT2)
