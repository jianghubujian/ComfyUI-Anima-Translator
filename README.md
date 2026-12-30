# ComfyUI-Anima-Translator

面向 [Anima](https://huggingface.co/) 模型的提示词翻译节点：把中文画面描述翻成 Danbooru 标签（正面 + 负面），**纯离线**；先查本地词典，翻不出来的残片再交给工作流里的 CLIP 大模型（如 Qwen3-0.6B）补译。附带 LoRA 触发词面板和一个可直接运行的简单 Anima 工作流。

- 词典：**65,308 条记录 / 65,928 个可匹配关键词 / 18 个分类**
- 中英对照、中文写作、离线、零第三方依赖（只用 ComfyUI 自带的库）
- 触发器/角色/场景/服装/NSFW 全覆盖，打开 18+ 才出成人标签
- 节点上的「📦 选择 LoRA / 触发词」按钮：读 `.safetensors` 元数据，列出触发词与训练标签（带中文释义），点一下插入提示词

## 安装

**方法一：ComfyUI Manager** → 搜索 `ComfyUI-Anima-Translator` 或通过 Git 地址安装：

```
https://github.com/jianghubujian/ComfyUI-Anima-Translator
```

**方法二：手动克隆**

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/jianghubujian/ComfyUI-Anima-Translator.git
```

**方法三：下载 ZIP**

下载仓库 ZIP，解压到 `ComfyUI/custom_nodes/`，确保文件夹名为 `ComfyUI-Anima-Translator`。

装完后重启 ComfyUI，即可在节点搜索里看到「Anima/翻译」分类。

> 不需要额外模型。大模型补译复用你工作流里已有的 CLIP（Anima 的 `qwen_3_06b_base`，或 MOSS 的 `qwen3.5_9b`），不额外下载任何东西。

## 节点

| 节点 | 作用 |
|---|---|
| `Anima 提示词翻译器` | 输入中文 → 输出 `positive` / `negative` / `report` 三段文本；底部按钮可选 LoRA、提取触发词 |
| `Anima 文本预览` | 把文本显示在节点上（输出节点） |

> 早期版本的 `AnimaTranslateAndEncode`（翻译并编码）与 `AnimaLoRAParser`（LoRA 解析）已合并进 `AnimaPromptTranslator`：
> LoRA 解析变成了节点上的按钮，编码由 CLIPTextEncode 完成。旧工作流如仍引用那两个节点，需替换为 `AnimaPromptTranslator` + CLIPTextEncode。

### 参数说明

| 控件 | 内部名 | 说明 |
|---|---|---|
| 中文描述 | `text` | 要翻译的画面描述 |
| 18+ 模式 | `nsfw` | 关时过滤成人标签；开时启用 NSFW 词条与提示词模板 |
| 标签加权 | `weights` | 输出 `(tag:1.2)` 形式 |
| 大模型补翻译 | `use_llm` | 是否把翻不出的残片交给 `clip` 翻译 |
| 翻译模式 | `llm_mode` | `仅未识别片段`（只翻残片，默认）/ `整句补充`（整句发给大模型再合并） |
| 最大 Token | `max_tokens` | 大模型生成上限，默认 100 |
| 温度 | `temperature` | 0 = 稳定输出，默认 0.3 |
| 种子 | `seed` | 大模型采样种子 |
| 自定义提示词模板 | `llm_prompt` | 可选，`{text}` 占位；留空用内置模板 |

### 接线

```
CLIPLoader ──→ [CLIP 大模型] 翻译器.clip（可选，不接就纯词典）
中文 ──────→ [中文描述] 翻译器.text
                ├─ [正面提示词] positive → 正面 CLIPTextEncode.text
                ├─ [负面提示词] negative → 负面 CLIPTextEncode.text
                └─ [翻译报告]   report   → Anima 文本预览
```

插槽上有中文显示名（CLIP 大模型 / 正面提示词 / 负面提示词 / 翻译报告），悬停有提示。把 CLIPTextEncode 的 `text` 字段右键「转换为输入」再连 `positive`（示例工作流里已经连好了）。

### LoRA 按钮

在翻译器节点底部：**📦 选择 LoRA / 触发词**

- 列出 `models/loras` 下全部 LoRA（含子目录），顶部可搜索
- 选中后读取 `.safetensors` 文件头：架构、底模、rank、alpha、张量数、大小
- **触发词（训练预设）**：`trigger_word` → `modelspec.title` → `ss_output_name`，加上训练标签里的角色标签
- **训练标签**：`ss_tag_frequency` 频次前 24，附中文释义（最多显示前 16 个）
- 点标签或「全部插入」直接追加到 `text`
- 「写入本地词库」：把当前 LoRA 文件名作为中文别名写入 `dict_zh.json`

没有训练元数据的 LoRA（作者导出时抹掉了）会显示「没有训练元数据」，这是正常情况。

## 示例工作流

`examples/anima翻译器-示例工作流.json`：14 个节点（含一个使用说明 Note）、18 条连线，自动做了三块分组（① 模型加载 / ② 提示词翻译 / ③ 双段采样 → 解码 → 保存）。翻译器的正负面输出直接接 CLIPTextEncode，翻译报告接到 Anima 文本预览。

```
CLIPLoader ─→ 翻译器
              ├─ positive → 正面 CLIPTextEncode ┐
              ├─ negative → 负面 CLIPTextEncode ┤
              └─ report   → 翻译报告（Anima 文本预览）
UNETLoader ───────────────────────────────→ 一采 → 放大 1.5× → 二采 → 解码 → 保存
EmptyLatent ──────────────────────────────→ 一采
```

配置：832×1216，一采 40 步 cfg 4.0，放大 bislerp 1.5×，二采 40 步 cfg 4.0 从第 20 步接（无官方加速 LoRA 的默认值）。如果你装了官方加速 LoRA，可以减步：一采 9 步 cfg 1.3 → 二采 10 步 cfg 1.0 从第 7 步接。

节点带中文标题（①…⑫）、翻译器插槽带中文显示名（CLIP 大模型 / 正面提示词 / 负面提示词 / 翻译报告），并附一张使用说明 Note。

### 怎么用

1. ComfyUI 菜单 **Workflow → Open** 选 `examples/anima翻译器-示例工作流.json`
2. 在 ④ 号的「中文描述」里写中文
3. 要角色就点节点底部的「📦 选择 LoRA / 触发词」
4. 运行

## 双人画面

一句话里出现两个人时，引擎会自动做双人处理（1.3.0 新增）：

- 检测：`两人 / 二人 / 两个人 / 双人 / 同框 / 面对面 / 情侣 / 恋人 / 夫妻 / 兄弟 / 姐妹 / 兄妹 / 姐弟 / 双胞胎 / 搭档 / 两个女孩 / 一男一女 / 哥哥和妹妹`，以及亲属词成对出现（哥哥+妹妹）
- 去掉单人独占标签：`solo` / `solo focus` / `single subject` 不再出现（`1girl` 保留，人数仍由 `2girls` 表达）
- 补双人标签：`2people`、`two people interacting`、`shared frame`
- 负面提示词：去掉单人的反词（`multiple girls / 2girls / crowd`），补双人纠错词 `solo, solo focus, 1girl alone, single subject, crossed arms between them, merged bodies, overlapping faces, fused limbs, conjoined`
- 词库补齐：`男人/女人/哥哥/弟弟/妹妹/姐姐/父亲/母亲`、`情侣/夫妻/搭档/朋友/双胞胎/主仆/师徒`、`两人/二人/一男两女/两男一女`
- 修掉误指向词条（`两人→twoearle`、`镜头→talnory`、`哥哥→gothorita`、`一个→a~chan`、`女人→womi`）

```
输入：两个女孩在图书馆里，绿发少女和白发少女面对面坐着，一个看书一个托腮
输出：2girls, 1girl, green hair, white hair, sitting, face-to-face, reading, book,
      library, 2people, two people interacting, shared frame, …
负面：…, solo, solo focus, 1girl alone, single subject, crossed arms between them,
      merged bodies, overlapping faces, fused limbs, conjoined
```

## 翻译引擎是怎么工作的

处理顺序（改动时注意先后）：

```
① 比喻/成语整句      METAPHORS       「像被时间舔过一样」→ worn thin by time
② 动词+宾语模板      VO_PATTERNS     「拢了拢袖口」→ adjusting own sleeve
③ 词库标签匹配       dict_zh.json    最长优先，命中后挖空
④ 场景模式匹配       SCENE_PATTERNS  环境描写固定写法
⑤ 逐词重组           compose_clause  形容词→名词→动词→处所
⑥ 自动细节           DETAIL_RULES    短句基准层 + 长句针对性层
⑦ 组合扩写           COMPOSITES      事实组合 → 整句场景短语
⑧ 未识别短语并入     （词表级翻译）
⑨ 同义去重           SYNONYM_CLUSTERS
⑩ 标签加权           WEIGHT_RULES
```

①② 必须在 ③ 之前，否则关键词会被词库先吃掉，模板匹配不到。

未识别残片在开启 `use_llm` 且接入 `clip` 时再走大模型：

```
clip.tokenize(prompt) → clip.generate(...) → clip.decode(...)
    → 取第一条有效行 → 代词映射（she→1girl）→ 去重 → 套权重 → 合并
```

## 词典

- `dict_zh.json`：65,308 条记录 / 65,928 关键词 / 18 分类（count、character、body、hair、eyes、face、emotion、clothes、pose、action、camera、scene、light、style、prop、misc、nsfw、quality）
- `dict_words.json`：636 条兜底词表，按词性分 9 桶（adj/adv/verb/noun/place/time/quant/conj/misc）

### 来源与许可

| 来源 | 内容 | 许可 |
|---|---|---|
| 手写扩充 + 规则引擎 | ~1500 条（情绪/光影/场景/构图/NSFW） | MIT（本项目） |
| [ComfyUI-PromptBlocks](https://github.com/MagnusLunar/ComfyUI-PromptBlocks) `data/tags.tsv` | 106,626 条中英对照，净导入 58,703 条 | MIT |
| 同上 `data/categories.tsv` | 5,497 条分组（映射到本项目分类） | MIT |
| [Comfyui-Anima-Wardrobe-V5](https://github.com/lingdongbudong/Comfyui-Anima-Wardrobe-V5) `presets/` | 2390 角色 + 284 作品 + 场景/装扮/段落选项 | PolyForm Strict 1.0.0（2026-11-24 起） |
| [ComfyUI-KKMLMF-Nodes](https://github.com/kkmlimingfeng/ComfyUI-KKMLMF-Nodes) | tags.tsv 原始词库 | MIT |
| [Physton/sd-webui-prompt-all-in-one](https://github.com/Physton/sd-webui-prompt-all-in-one) | categories.tsv 词与分组 | MIT |

详细许可文本与出处见 [CREDITS.md](CREDITS.md)。

## 文件

```
ComfyUI-Anima-Translator/
├── __init__.py                 节点定义 + LLM 调用 + LoRA 路由
├── engine.py                   翻译引擎（词典匹配 + 规则）
├── dict_zh.json                主词库
├── dict_words.json             兜底词表
├── js/anima_translator_ui.js   节点按钮、LoRA 面板、控件与插槽中文名
├── examples/anima翻译器-示例工作流.json
├── tools/                      词库导入脚本、示例工作流生成脚本（含本机路径，仅供参考）
├── README.md
├── CREDITS.md
├── LICENSE
└── pyproject.toml
```

## 已知限制

- 大模型补译用 Qwen3-0.6B base 时，`整句补充` 偶尔会编出原句没有的标签；默认的 `仅未识别片段` 更稳。换更强的 CLIP（如 MOSS 的 9B 编码器）效果更好。
- 词库是穷举匹配，没收录的表达翻不出就交给大模型，再翻不出会列在报告里。
- 改词库或换模型后需要重启 ComfyUI（词典在导入时加载）。

## License

MIT —— 见 [LICENSE](LICENSE) 与 [CREDITS.md](CREDITS.md)。

## 分段翻译模式（v1.4.0）

节点上新增 `segment_mode` 开关和五个分段输入框，打开后分别翻译、再合成：

| 输入框 | 内部名 | 内容 |
|---|---|---|
| 场景（背景） | `seg_scene` | 环境、地点、天气 |
| 视角 | `seg_camera` | 镜头角度、景别、构图 |
| 角色（动作神态） | `seg_character` | 人数、角色、发型表情、动作姿态 |
| 服装 | `seg_clothes` | 服装、配饰、道具 |
| 光影 | `seg_light` | 光线、色调、氛围 |

打开方式：把「分段翻译模式」设为开，分别填五个框，`text` 留空即可。

每个分段只保留属于该维度的标签（scene→场景类、camera→镜头类、character→人物/表情/姿态类、clothes→服装/道具类、light→光线类），所以五个框的配色、发型、视角不会互相污染。分段模式下不额外加细节层和组合扩写，输出更干净；关闭开关则恢复原样走整句翻译。

```
seg_scene     黄昏的图书馆里，两排书架之间   → bookshelf, between bookshelves, library, sunset
seg_camera    四分之三侧脸，俯视            → three-quarter view, from above
seg_character 绿发少女坐在书架间看书，龙角   → 1girl, green hair, dragon horns, sitting, reading, book
seg_clothes   校服马甲                      → school uniform, vest
seg_light     逆光，尘埃在光柱里浮动        → backlighting, god rays, dust motes
```

## 预设场合

节点底部新增「🎭 预设场合」按钮，打开列出 13 个预设场景（黄昏图书馆、雨夜街头、夏日海边、樱花神社、雪天教室、天台、演唱会、赛博朋克、幻想森林、温泉、女仆咖啡厅、猫娘……），可按名称或分类筛选，点「填入中文框」替换当前中文，点「追加」接在原文后面。

预设数据在 `presets.json`，加场景直接往里加一条：

```json
{"id": "my_scene", "name": "场景名", "category": "分类", "text": "中文描述"}
```

接口：`GET /anima-translator/presets`。
## v1.4.1 调整

- 五个分段输入框**只在打开「分段翻译模式」时显示**；关闭时只显示「中文描述」（全局翻译框），两个输入模式互斥不会同时出现。
- 分段模式下五个框都空时，自动回退用「中文描述」全局 text，不会输出空结果。
- 预设支持自定义本地保存：预设面板右上角「＋ 保存当前为预设」把当前中文描述存成预设；自定义预设有「编辑 / 删除」；存在节点目录 `presets_user.json`（与内置 `presets.json` 分开），内置 13 条预设仍保留。
- 新增接口：`POST /anima-translator/presets/save`、`POST /anima-translator/presets/delete`。
## 可选下载：LoRA 权重

下面两个 LoRA 是**可选项**，不装插件和示例工作流照样能用（示例工作流默认 40 步 cfg4.0，不需要加速 LoRA）。

| 文件 | 大小 | 说明 |
|---|---|---|
| `si.safetensors` | 132 MB | 角色 LoRA：祀（Arknights），触发词 `si \(arknights\)` |
| `anima-official-lora.safetensors` | 142 MB | Anima 官方加速 LoRA（原文件名 官方lora.safetensors），装了它可把示例工作流减步 |

下载页：https://github.com/jianghubujian/ComfyUI-Anima-Translator/releases/tag/v1.4.2

**放哪里**：放进 `ComfyUI/models/loras/anima/`（或你 loras 目录下的 anima 子目录）。

**要不要装**：

- 不装：照常使用，示例工作流用默认 40 步。
- 想画祀：装 `si.safetensors`，在翻译器节点点「📦 选择 LoRA / 触发词」选它、插入触发词。
- 想提速：装 `anima-official-lora.safetensors` 接到 UNETLoader 后面，按示例工作流 Note 里的减步数设置。

许可证归原作者所有，这里仅作转载；若权利人要求可随时移除。
## MOSS / K2 模型版本（v1.5.0）

节点新增 `model` 下拉（显示为「目标模型」），三个选项：

| 选项 | 输出形态 | 适配模型 |
|---|---|---|
| `anima` | Danbooru 标签串 + 权重 `(tag:1.2)` | Anima |
| `moss` | 英文自然语言句子 + 少量补充短语 | MOSS-Image |
| `k2` | 英文自然语言句子 + 少量补充短语 | Krea2 |

**同一套词典**，只是把标签结果按模型风格重组：

- `anima`：保持原有标签串（含权重、细节层、组合扩写）
- `moss` / `k2`：把标签按 人数→外观→服装→姿势→场景→光线 拼成英文句子，例如：

```
输入：黄昏的图书馆里，绿发少女坐在两排书架之间，一手托腮一手翻着书页，校服马甲，逆光，尘埃在光柱里浮动

anima：masterpiece, best quality, ..., (1girl:1.1), (solo:1.1), green hair, (school uniform:1.2), vest, sitting, ...
moss ：1girl with green hair, wearing school uniform and vest, is sitting in bookshelf. evening and backlighting. detailed face, ...
k2  ：1girl with green hair, wearing school uniform and vest, is sitting in bookshelf. evening and backlighting. detailed face, ...
```

- MOSS 负面用官方推荐短串：`nsfw, worst quality, bad anatomy, watermark, jpeg artifact`（18+ 开时去掉 nsfw）
- K2 负面用短串：`worst quality, low quality, lowres, blurry, bad anatomy, bad hands, extra fingers, watermark, signature, text, logo`
- 分段翻译模式同样支持 `model`：五段合并后按模型转成自然语言
- 18+ 开关照常生效；双人画面照常识别（2girls → are sitting）

> 参考：MOSS 官方 user guide 说明 MOSS-Image 支持自然语言 / Tag 串 / JSON Layout 多种输入，默认推荐英文、负面推荐短串；Krea2 同理。