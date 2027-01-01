# 每段 API 选择与开关识别（2026-12-04 定案）

适用：一个项目里不同段需要不同能力（单图 / 双图变装 / 参考视频 / 特殊 LoRA 开关 / 续接流程）。Runner 已支持 `scenes[].video_workflow` 与 `scenes[].video_map` 覆盖顶层默认；本文件规定 AI 如何分析、询问与落盘。

## 0. 先判格式，再找"被导出的那一条链"（强制）

**失败案例**：只看了用户给的一份 API 格式工作流（30 节点、纯首段链），就断言"没有续接能力、
需要手动加节点"。但同一套工作流的 UI 格式原文件（65 节点 / 96 连线）里本来就有完整的
「首段 / 续接」双链与一键切换分组，只是导出 API 时按当时的 bypass 状态把续接组整个裁掉了。

判定与检查顺序：

1. **判格式**：顶层含 `nodes` / `links` / `groups` = UI 格式（完整图，含布局、分组、注释）；
   纯 `"节点号": {"class_type", "inputs"}` 字典 = API 格式（Runner 只能吃这种）。
2. **API 格式可能只是 UI 工作流其中一条链的导出**。若用户说"这个工作流里有 X 流程"而当前
   API 里找不到，先去找同套的 UI 格式原文件核对，**禁止直接下"要手动加节点/手动裁素材"的结论**。
3. **UI 格式必查三处**：
   - `groups[].title`：中文分组标题常直接写「首段」「续接」「开启加速 lora」；
   - `nodes[].mode`：`4` = bypass，被整组旁路的往往就是另一条完整链（续接、特殊采样、后处理）；旁路状态是导出快照，是否启用由任务输入决定（见 `workflow-to-api.md` §5 开关组件）；
   - `MarkdownNote.widgets_values`：作者写的用法、参数区间、后期约定（例如"末尾 N 帧加噪、
     剪辑时把前 N 帧裁掉"），这类信息只在 UI 格式里存在。
4. **逐条读 `links` 还原数据流**，别只看节点类型清单就推断能力。多个 `LoadVideo`、
   多个 `SaveVideo`、两个 `Switch` 分支通常意味着多条可切换的链。
5. **bool 开关要顺着连线读到 `ComfySwitchNode` 的 `on_true` / `on_false` 目标**再判断它控制什么；
   不要按节点标题或"看起来像续接开关"就下结论（常见真身是加速 LoRA / 采样步数切换）。
6. **双链落地**：把 UI 里两条链分别导出为两份 API，共用节点保持相同 id（提示词 / 图片 /
   音频 / 时长 / 模型），仅输出节点与视频注入节点不同；用 `scenes[].video_workflow` +
   段级 `video_map`（`video_output` / `video_input`）分配，不要改 Runner 代码。
7. **UI → API 转换**：widget 值按 `/object_info` 或本地节点源码的 `INPUT_TYPES` 确认参数名；
   前端字段（`choose video to upload`、`videopreview`、`control_after_generate`）不写进 API；
   前端 COMBO 默认值（如 `format` / `tiny_vae`）必须对照运行环境复核，别直接继承。

## 1. 一段一 API（能力驱动，不强制统一）

**允许**每段用不同工作流 JSON。判定顺序：

1. **输入槽位数**：该段要传几张图 / 有没有音频 / 有没有参考视频 → 选含对应槽位的工作流（单图段不要塞进双图工作流；参考视频段必须有 `ref_videos` 槽）。
2. **特殊能力**：段需要续接/衔接流程、特定输出节点、不同采样步数 → 选对应 API。
3. **映射随 API 走**：换 API 必须重写该段 `video_map`（节点号按新 API 定位），禁止复用旧节点 ID。段级 `video_map` 必须含 `prompt` 与 `video_output`。

落盘示例：

```json
{
  "video_workflow": "workflow_default.api.json",
  "video_map": {"prompt": {"node": "138", "field": "value"}, "video_output": {"node": "92"}},
  "scenes": [
    {"id": "S01", "video_workflow": "workflow_single.api.json", "video_map": {...}},
    {"id": "S06", "video_workflow": "workflow_dual.api.json", "video_map": {...}},
    {"id": "S09", "video_workflow": "workflow_refvideo.api.json", "video_map": {...}}
  ]
}
```

未写段级字段的段沿用顶层默认。指纹按段 API + 段映射计算，换 API 会自动触发该段重跑。

## 2. API 分析必须输出"开关清单"

解析用户给的 API 后，在确认摘要里逐项列出并让用户决定，不许静默沿用工作流里的旧值：

| 类别 | 识别对象 | 处理方式 |
|---|---|---|
| 图片/音频/视频槽 | `LoadImage` / `LoadAudio` / `ref_videos` 槽 | 数槽位，声明每段传几张/哪张；关闭的槽要从图里摘掉连线，不能填占位图 |
| bool 开关 | `PrimitiveBoolean`、`ComfySwitchNode`、任何 BOOLEAN 输入 | 顺着连线读 `on_true`/`on_false` 目标，翻译成用户能懂的意图（如"开启高清细节""使用加速 LoRA""启用特效层"），逐个问用户开/关；不要按标题猜 |
| LoRA 加载器 | `LoraLoaderModelOnly` 等 | 按 Provider 配置分类（见 §3），列出名称与 strength；Provider 默认加速 LoRA 自动保留，创作型/未知 LoRA 按 `task/lora_decision.json` 已记录的导演决策保留或关闭，不在此处临时改选 |
| 分组 / 旁路组 / 注释 | UI 格式的 `groups[].title`、`mode:4` 的整组节点、`MarkdownNote` | 列出被旁路的完整链及其用途（续接/后处理/备选采样）；注释里的参数区间与后期约定要写进方案 |
| 特殊流程 | 续接/衔接节点、多输出、条件分支 | 说明用途，问本段是否需要；优先复用工作流内建链，不要自己另造一套 |

## 3. LoRA 分类：Provider 默认加速 ≠ 创作型 LoRA

**禁止因为名字带 LoRA 就一律关闭，也不按文件名关键词直接豁免。** 先查 Provider 权威配置（`LORA_DECISION.md §四`），并在摘要里明确标注：

- **Provider 默认加速/兼容 LoRA**（自动保留，不逐次询问用户）：文件名与强度匹配 ComfyUI `config/project-defaults.json` 的 `cf_video.loras`（`role=turbo` 或 `kind=acceleration`）或 Tela `templates/tela/profiles.json` 的 `official_defaults.ref2va` / `profiles.*.checkpoints.*.lora`（如 `pika_h3_flex_ref2va_v1_bf16.safetensors @ 1.0`，配套 lcm / 6 步 / cfg 1.0）。CLI 校验权重存在性与采样兼容；修改强度、模式或采样参数后不再自动豁免。
- **创作型 LoRA**（导演在完整设计后通过能力决策选定并记录在 `task/lora_decision.json`）：人物身份、艺术风格、动作/运镜/光影等专项，含 `DANCE` / `style` / `cinema` / `film` / `卡点` / `enhance` / `detail` / `beauty` / `anime` 等，或由用户提供语义说明；即使 project-defaults 标 `required=false` 也只是候选，不自动启用。工作流分析阶段只核对是否与决策一致，不临时加入新 LoRA，也不要求用户逐次确认日常创作选择；未记录在决策中的 LoRA 不得写入执行图。
- **未知来源/无法判定**：不要猜，先核实来源与能力；不能在不记录决策的情况下保留。

摘要模板（列出实际活动项与决策状态，不要求用户逐项答复；只有修改既有工作流引入未登记的额外 LoRA 时才需说明并补记决策）：

```
【LoRA 清单】
本段 API 含 3 个 LoRA：
- A（Provider 默认加速，已保留）：xxx_turbo_4step.safetensors
- B（创作型，task/lora_decision.json 已记录）：example_dance_style.safetensors，strength 0.65
- C（创作型，task/lora_decision.json 已记录）：example_rhythm_lora.safetensors，strength 1.2
```

## 4. 关闭节点/开关的正确做法

- 禁用节点：设 `"mode": 4`（bypass）或 `"mode": 2`（mute）；但对无输入的 `LoadImage` 无意义。
- 干净移除：删节点及其连线（如删第二个 LoadImage 时同步删 `ref_images.ref_image_1`）。
- bool 开关：改 `PrimitiveBoolean.value`（true/false）或切换 `ComfySwitchNode.switch` 引用；要在摘要里写清改了哪个、改成什么。
- 任何改动后都要重新跑全量 COMBO 校验（对照 `/object_info`），不改映射的节点号。

## 5. 每次确认摘要必含

1. 本段用哪份 API（文件名 + 工作流名/用途）；
2. 传几张图、各图对应哪个 Subject / 哪个槽；
3. 本段启用的 bool 开关及其意图；
4. 保留/关闭的 LoRA 及分类；
5. 模型文件名（UNET / LoRA / CLIP 至少 UNET+LoRA）。

无明确确认不得提交任务。
