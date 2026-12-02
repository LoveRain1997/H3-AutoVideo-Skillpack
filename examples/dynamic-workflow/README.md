# dynamic-workflow 示例：H3终章 Ref2VA 舞蹈视频工作流（分析演示 · 不可直接执行）

真实案例（节点 ID 全部来自当次导出，不可复用到其他工作流）。
**本示例是分析演示（illustrative），不是可执行 fixture**——源工作流缺视频保存节点。

## 文件
- `workflow-analysis.json`：真实分析产出（2026-12-02 审核修订后）。
- 源工作流：`H3终章！天阶遵循度仿生流+本命完结篇+api.json`（用户当次提供）。

## 分析结论

| 项 | 结果 | 证据（consumer_path） |
|---|---|---|
| 图片输入 | LoadImage **199**.image | 199 → 136(Ref2VA) → 125(Sampler) → 121 |
| 音频输入 | LoadAudio **182**.audio | 182 → 136 → 125 → 121 |
| 提示词 | PrimitiveStringMultiline **238**.value | 238 → 136 → 125 → 121 |
| 种子 | RandomNoise **129**.noise_seed | 129 → 125 → 121 |
| 时长(秒) | PrimitiveFloat **227**.value | 227 → 224(17k+5) → 136.length → 125 → 121 |
| 尺寸 | ResolutionSelector **228**（9:16, 0.8MP） | 228 → 136.width/height |
| **视频输出** | **不可用 → analysis_status=degraded** | VAEDecode 121/122 是终端无消费者 |

## 修复路径（P0-03 定案：Runner 不改图）

UI 版有 VHS_VideoCombine，但 API 导出把它丢了。处理方式：**在 ComfyUI 里补
CreateVideo+SaveVideo 后重新 Export (API)，再重新分析**——不写 graph_patches
期待 Runner 在执行时偷偷补图；`workflow-analysis.json` 中的补丁字段已移除。
