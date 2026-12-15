# 来源与许可 / Credits & Licenses

本项目代码（`__init__.py`、`engine.py`、`web/`、`tools/`）以 MIT 许可发布。
`dict_zh.json` / `dict_words.json` 是多个来源汇总整理的词库，各来源及其许可如下。

## 1. 本项目手写内容（MIT）

- 翻译引擎、规则表（比喻 / 动宾 / 场景模式 / 细节 / 组合扩写 / 同义词簇 / 权重规则）
- 手写词条约 1500 条（情绪、光影、场景、构图、NSFW 等）
- `dict_words.json` 兜底词表 636 条

## 2. ComfyUI-PromptBlocks（MIT）

- 仓库：https://github.com/MagnusLunar/ComfyUI-PromptBlocks
- 作者：MagnusLunar，Copyright (c) 2026
- 用途：`data/tags.tsv`（106,626 条中英对照）与 `data/categories.tsv`（5,497 条分组）
- 处理：过滤、去重、分类映射、NSFW 关键词补标后净导入 58,703 条
- 许可：MIT License

`tags.tsv` 原始词库来自 **ComfyUI-KKMLMF-Nodes**（MIT，Copyright (c) 2026 kkmlimingfeng）。

`categories.tsv` 的词与分组来自 **Physton/sd-webui-prompt-all-in-one**（MIT，Copyright (c) 2023 Physton）。

## 3. Comfyui-Anima-Wardrobe-V5（PolyForm Strict 1.0.0）

- 仓库：https://github.com/lingdongbudong/Comfyui-Anima-Wardrobe-V5
- 作者：灵冻不冻（lingdongbudong）
- 用途：`presets/` 下的 `anima_v4_characters.json`（2390 角色 / 284 作品）、
  `anima_v4_pools.json`（1134 组选项）、`character_outfits.json`、`anima_v4_scenes.json`
- 导入方式：只取「中文名称 → 英文标签」这一层映射，未复制代码与界面素材
- 许可说明：该仓库自 2026-11-24 起为 PolyForm Strict License 1.0.0，
  此前的历史版本为 GPL-3.0；许可原文以其仓库 `LICENSE` / `NOTICE.md` 为准。
  若你计划再分发本仓库的 `dict_zh.json`，请先核对该来源的许可要求。

## 4. 其他

- Danbooru 标签体系：标签名为社区通用事实命名，无独立版权主张
- 词典中的中文释义为上述各来源提供的译名，本项目只做去重与归类

---

# Licenses (full text for MIT sources)

```
MIT License

Copyright (c) 2026 kkmlimingfeng

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

```
MIT License

Copyright (c) 2023 Physton

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
