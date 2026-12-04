# 每段 API 选择与开关识别（2026-12-04 定案）

适用：一个项目里不同段需要不同能力（单图 / 双图变装 / 参考视频 / 特殊 LoRA 开关 / 续接流程）。Runner 已支持 `scenes[].video_workflow` 与 `scenes[].video_map` 覆盖顶层默认；本文件规定 AI 如何分析、询问与落盘。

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
| bool 开关 | `PrimitiveBoolean`、`ComfySwitchNode`、任何 BOOLEAN 输入 | 读节点 title/label + 当前 value，翻译成用户能懂的意图（如"开启高清细节""使用加速 LoRA""启用特效层"），逐个问用户开/关 |
| LoRA 加载器 | `LoraLoaderModelOnly` 等 | 按名字分类（见 §3），列出名称与 strength，提示用户是否保留/关闭 |
| 特殊流程 | 续接/衔接节点、多输出、条件分支 | 说明用途，问本段是否需要 |

## 3. LoRA 分类：加速 LoRA ≠ 特效 LoRA

**禁止因为名字带 LoRA 就一律关闭**。按文件名关键词分类，并在摘要里明确标注：

- **加速类**（默认保留，关闭会显著变慢）：含 `turbo` / `4step` / `8step` / `lightning` / `LCM` / `distill` / `speed` / `quant` 等。
- **特效/风格类**（可询问用户是否关闭）：含 `DANCE` / `style` / `cinema` / `film` / `卡点` / `enhance` / `detail` / `beauty` / `anime` 等，或由用户提供语义说明。
- **无法判定**：不要猜，直接把文件名给用户，问是加速还是特效、是否保留。

询问模板：

```
【LoRA 开关】
本段 API 含 3 个 LoRA：
- A（加速类，默认保留）：xxx_turbo_4step.safetensors
- B（特效类，建议确认）：DANCE-minimax-h3.safetensors，strength 0.65
- C（特效类，建议确认）：舞蹈卡点滑块.safetensors，strength 1.5

B/C 是否关闭？关闭后动作风格/卡点会变化，生成速度基本不变。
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
