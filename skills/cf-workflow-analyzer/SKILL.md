---
name: cf-workflow-analyzer
description: Analyze any ComfyUI API-format workflow JSON to identify real inputs, configurable parameters, outputs and the HTTP execution protocol. Produces workflow-analysis.json. Does not execute workflows, does not hardcode node IDs, and never invents mappings it cannot verify from the graph.
---

# CF Workflow Analyzer

**边界**：ComfyUI 是工作流执行服务器。你只分析它导出的 API 格式 JSON，产出
`workflow-analysis.json`（映射合同）；执行由 ComfyUI HTTP 端完成，本 skill 不
运行/解释工作流、不实现节点引擎。

## 工作流（每次任务必做）

外部 CF 视频图先按 [统一接入步骤](../../USAGE.md#接入外部-comfyui-视频工作流) 运行 `python scripts/h3av.py workflow 源文件 --intake 新目录`。核对报告的活动路径与实际 API 后再采用映射。多分支分别核对最终提示词、参考、音频、LoRA、各级种子和输出，不沿用其他图节点号。

1. **确认格式**：API 格式 = `{"节点id": {class_type, inputs}}` 字典。界面格式
   （`{nodes:[…], links:[…]}`）**先纠正再分析，不要直接拒绝任务**：
   - 运行 `python tools/workflow-tools/ui_to_api.py <用户发的.json> -o task/workflow.api.json`
     自动转换（子图展开 / bypass 穿透 / 孤儿剪除，全程打警告）；
   - 转换警告必须逐条转述给用户，特别是
     `first_frame 源头为空（bypass 死边）`——意味着参考图槽位实际不可用，
     需要用户在 ComfyUI 里**解除 bypass 后重新导出**；
   - 转换结果没有输出节点时（工具退出码 2）诚实告知：先补保存节点再继续；
   - 同时告诉用户标准做法：ComfyUI 开 Dev Mode → **Export (API)** 重导一份，
     手动导出件永远优先于自动转换件。
   格式细节见 `references/workflow-graph-analysis.md`。
2. **识别输出**：先找输出类节点（SaveVideo / VHS_VideoCombine / SaveImage /
   SaveAnimated* / SaveWEBM / SaveAUDIO）。找不到 → 检查 VAEDecode /
   VAEDecodeAudio / CreateVideo 是否为无消费者的终端节点——是则**视频输出不可用**，
   如实报告 `outputs.video.available=false` + 缺失原因 + 修复建议
   （补 CreateVideo+SaveVideo 后重导出，或写 graph_patches）。**绝不在输出不明时
   直接写脚本。**
3. **识别输入**（每项必须做连接验证）：
   - 图片：LoadImage 类节点 → 其输出接到哪（Ref2VA 的 `ref_images.ref_image_N` /
     多参考图的 ref_image 槽）。
   - 音频：LoadAudio → `ref_audios.ref_audio_N` 等。
   - 提示词：PrimitiveStringMultiline / CLIPTextEncode 的 text/value 字段。
   - 参数：RandomNoise 的 seed、PrimitiveFloat/Int 的时长（沿数学链确认 → 帧数
     17k+5 表达式）、ResolutionSelector 的 aspect_ratio/megapixels。
   - **验证原则：不能因为名字像输入就认定它生效——沿连线确认它最终到达条件/
     采样/保存节点。**（`references/input-node-identification.md`）
4. **参数映射**：把"要由本任务动态填的字段"列为 `parameters`，每项给出
   node_id + field + 当前值。固定值（模型名、sigmas、采样器）不列为动态参数。
   （`references/parameter-mapping.md`）
5. **执行协议**：提交 `POST /prompt`、状态 `GET /history/{id}`、下载
   `GET /view`、上传 `POST /upload/image`（multipart, overwrite=true）——
   这些是 ComfyUI 原生协议，固定不变。（`references/api-execution-protocol.md`）
6. **验证**：核对 `analysis_status` 与必填字段齐全（本包不存在 runner/cf_client.py，勿引用；分析结果可由 workflow-adapter 做交叉核对）
   与 warnings。可用时再对目标 CF 的 `/object_info` 核对类是否在册。
   （`references/workflow-validation.md`）
7. **能力报告（用户可见，禁止编造）**：把技术事实写入 `workflow-analysis.json.parameters.resolution`（`status`=adjustable/fixed/unknown、`combo` 实际比例、`mp_values`/`mp_range`、固定 `width`/`height`、`align`）、`parameters.fps`（status/值），以及 `project.json.capabilities`（image_slots / audio_input / aspect_ratio / megapixels / fps / duration / subtitles / dialogue_audio，状态只允许 supported / adjustable / fixed / unknown / unsupported）。用户只能看到由这些真实值翻译的「竖屏/横屏、预览/均衡/高清、24fps 固定、支持几张图、能否注入音频」；工作流不支持的不得列为可选，未确认的显示「无法从工作流确认」。
8. **产出** `workflow-analysis.json`（schema：`schemas/workflow-analysis.schema.json`）。
   无法确认的项 `available=false` 并写明原因——**编造映射是本 skill 的唯一死罪。**

## 输出合同（要点）

```json
{
  "workflow": {"name", "format": "api_v1", "sha256", "node_count", "analysis_status"},
  "inputs": {"image": {"available", "node_id", "input_name", "consumer_path"},
             "audio": {...}, "prompt": {...}},
  "parameters": {"seed": {...}, "duration": {...}, "resolution": {...}},
  "outputs": {"video": {"available", "node_id", "class", "missing_reason", "fix_hint"}},
  "execution": {"submit", "status", "download", "upload"},
  "graph_patches": [], "warnings": []
}
```

- `graph_patches`：当导出件缺保存节点等场景，用 add_node/connect/set_input 补图；
  补丁由 runner 确定性执行，分析者只声明不执行。
- `consumer_path`：该输入沿连线到条件/采样/保存节点的路径——这是"真实生效"的证据。

## 真实案例（必读）

`examples/dynamic-workflow/`：H3终章 api.json 的分析实例——LoadImage(199)→
`ref_images.ref_image_0`、LoadAudio(182)→`ref_audios.ref_audio_0`、
PrimitiveStringMultiline(238)=prompt、PrimitiveFloat(227)→17k+5 帧数数学、
RandomNoise(129)=seed、ResolutionSelector(228)=9:16/0.8MP；**输出缺失**（UI 版有
VHS_VideoCombine，API 导出丢了）→ 如实报 degraded + 修复路径。
