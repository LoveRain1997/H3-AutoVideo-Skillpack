# API 格式工作流图分析

## 格式判别

| 特征 | API 格式 | 界面格式 |
|---|---|---|
| 顶层 | `{"节点id": {class_type, inputs}}` 字典 | `{"nodes":[…], "links":[…], "definitions"?}` |
| 连接 | `inputs.字段 = ["源节点id", 槽位]` | `links` 数组 + 节点 `inputs[].link` |
| 子图 | 已展开（无 definitions） | 可能有 `definitions.subgraphs` |

**界面格式必须先转换**。转换语义（与 ComfyUI 前端 API 导出对齐）：

1. **子图展开**：`definitions.subgraphs` 里的节点用 `<实例id>_<内部id>` 平铺；
   实例的输入/输出经 SubgraphInputNode(-10)/SubgraphOutputNode(-20) 桥接：
   - 实例 widget 槽位按 sg 输入**类型**（INT/FLOAT/STRING/COMBO/BOOLEAN）计数
     消费 `widgets_values`——**已转连线的 widget 槽位仍占位**（值被连线覆盖）。
     这是子图导入最常见的错位坑。
   - 实例的连线输入沿父作用域 link 找源。
2. **bypass（mode=4）穿透**：bypass 节点不产出 API 节点；它的输出链接改接到其
   **同类型已连线输入**的源（透传）；无同类型连线（如 bypass 的 LoadImage）=
   边死亡，下游可选输入省略。
3. **MarkdownNote/Note 剪除**；从输出节点反推可达集，孤儿节点剪除。
4. 转换后逐字段核对 widget 值是否串位（COMBO 类最易错位）。

## 结构分析步骤

1. **节点清单**：`class_type` 计数，标出模型加载器（UNETLoader/CLIPLoader/
   VAELoader/LoraLoader*）、条件节点（MiniMaxH3ReferenceToVideo /
   MiniMaxH3ImageToVideo / CLIPTextEncode）、采样（SamplerCustomAdvanced/
   KSampler*/BasicGuider/SamplerSelect）、输入（LoadImage/LoadAudio）、输出。
2. **连接表**：`inputs` 里所有 `["id", slot]` 建反向邻接；确定每个节点的消费者。
3. **终端节点**：无消费者的节点。终端不是输出——VAEDecode 终端而无保存节点 =
   没有产物文件。
4. **模式判别**：MiniMaxH3ReferenceToVideo 在场 = Ref2VA（多参考，`<Picture N>`
   标签制）；MiniMaxH3ImageToVideo = 首尾帧模式。

## H3 Ref2VA 特有结构（常见形状）

```
LoadImage → ref_images.ref_image_N ┐
LoadAudio → ref_audios.ref_audio_N ├→ MiniMaxH3ReferenceToVideo ┬→ conditioning → BasicGuider ┐
PrimitiveStringMultiline → prompt  │                              └→ latent → SamplerCustomAdvanced
PrimitiveFloat(秒) → ComfyMathExpression(17k+5) → length           │
ResolutionSelector → width/height                                  │
RandomNoise → noise → SamplerCustomAdvanced ← KSamplerSelect ← ManualSigmas
```

H3 帧数公式：`max(5, round(a * 24)) + (5 - (max(5, round(a * 24)) % 17)) % 17`
（24fps、17k+5 网格对齐；秒 → 帧）。时长参数应写秒（float），公式链自动算帧。
