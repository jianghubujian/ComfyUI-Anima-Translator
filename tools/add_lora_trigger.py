"""给 safetensors LoRA 的 __metadata__ 写入触发词（trigger_word / ss_tag_frequency 等）。

safetensors 文件结构：
  [8 字节 little-endian 头长度 n][n 字节 JSON 头（含 __metadata__ 与各张量描述）][张量数据]
只改头部的 JSON，并把数据区原样搬到新头后面；头部长度字段跟着更新。
头部通常有 4 字节空格对齐，重写后保持对齐即可。

用法：
  python add_lora_trigger.py <源文件> <输出文件> <触发词> [权重]

只改 __metadata__，不动张量。加完后本工具的 LoRA 面板能直接解析出触发词。
"""

import json
import struct
import sys


def add_trigger(src, dst, trigger, extra_meta=None):
    with open(src, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        raw_hdr = f.read(n)
        header = json.loads(raw_hdr.decode("utf-8"))
        data = f.read()

    meta = dict(header.get("__metadata__") or {})
    meta["trigger_word"] = trigger
    # 也写一个 ss_output_name，面板的 _lora_payload 会读它
    meta.setdefault("ss_output_name", trigger.replace("\\", ""))
    if extra_meta:
        meta.update(extra_meta)
    header["__metadata__"] = meta

    # 重新序列化，保持 4 字节对齐
    hdr_bytes = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    pad = (4 - len(hdr_bytes) % 4) % 4
    hdr_bytes += b" " * pad

    with open(dst, "wb") as f:
        f.write(struct.pack("<Q", len(hdr_bytes)))
        f.write(hdr_bytes)
        f.write(data)
    print("写出:", dst)
    print("  trigger_word =", trigger)
    print("  头部长度:", n, "->", len(hdr_bytes))


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("用法: python add_lora_trigger.py <源文件> <输出文件> <触发词> [key=value ...]")
        raise SystemExit(1)
    extra = {}
    for a in sys.argv[4:]:
        if "=" in a:
            k, v = a.split("=", 1)
            extra[k] = v
    add_trigger(sys.argv[1], sys.argv[2], sys.argv[3], extra or None)
