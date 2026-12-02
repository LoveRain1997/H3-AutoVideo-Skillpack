# 参数映射（动态参数 → 工作流字段）

## 可动态填充的参数集（本 skillpack 语义）

| 参数 | 语义 | 目标（示例） | 类型 |
|---|---|---|---|
| `prompt` | 该段完整 H3 提示词 | 提示词节点 widget | string |
| `image` | 参考图（本地路径 → 上传后服务器名） | LoadImage.image | 文件名 |
| `audio` | 该段音乐片段（本地路径 → 服务器名） | LoadAudio.audio | 文件名 |
| `seconds` | 该段时长（秒，float） | PrimitiveFloat.value | float（帧数由图内 17k+5 公式推导） |
| `seed` | 采样种子 | RandomNoise.noise_seed | int |
| `aspect_ratio` | 画幅 | ResolutionSelector.aspect_ratio | combo 字符串（用图内原值措辞，如 "9:16 (Portrait Widescreen)"） |
| `megapixels` | 分辨率面积 MP | ResolutionSelector.megapixels | float |

**固定参数不入映射**：模型文件名、sigmas、采样器、attention 后端、preview 设置
——这些属于"这套工作流的配方"，跨段不变，由工作流自身携带。

## 映射写法

每个参数在 workflow-analysis.json 里：

```json
"duration": {"available": true, "node_id": "227", "input_name": "value",
             "kind": "widget", "class": "PrimitiveFloat",
             "consumer_path": ["227", "224", "136", "125", "..."]}
```

- `consumer_path` 是"真实生效"的证据链（输入 → 条件/采样 → 输出）。
- `kind=widget` 表示直接写字段值；连线字段不可直接写。

## 组合规则（分段生成时）

- 同一次任务的**全部段共用同一工作流与同一 analysis**；段间差异只有
  prompt / image / audio / seconds / seed（及可选尺寸）。
- 多参考图（N 张）：若图有多个 LoadImage（ref_image_0..N-1），analysis 的
  `inputs.image` 支持 `slots: [{node_id, field}]` 数组写法；段数据给
  `images: [路径1, 路径2, …]` 按 `<Picture 1..N>` 顺序填。单槽图（单 LoadImage）
  只支持 1 张。
- **时长与音频必须一致**：段 audio 时长 ≈ seconds；提示词里"Create an exact
  N.NNN-second …"的秒数、audio 实长、seconds 参数三者对齐（误差 <0.2s）。
- combo 值必须用图内**原样措辞**（object_info 或现有值），不得自造 "9:16"。

## 诚实边界

- 无法确认的字段 → `available=false` + 原因；**不要为"看起来像"的节点写映射**。
- 图片槽位编号与提示词 `<Picture N>` 的对应关系由 segment-plan 决定并跨段一致，
  不得每段重排。
