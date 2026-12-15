# workflow-parameter-gap-report —— 工作流参数全量差异

**取证基线**：`templates/dance-default-workflow/工作流-ui.json`（63 节点 / 34 种类型），仓库 `0.29.0 @ 15e7ecf+`。
**方法**：机械抽取每类节点的 widget 字段与输入名，与 `tools/parameter_catalog.py::CF_NODE_PARAMS`、能力目录、Schema、配置生成器、Checker 逐项比对。原始机器数据见本目录 `../gap_data.json`（仓库内 `gap_data.json`）。

## 断点定义

C1 能力未注册｜C2 已注册无映射｜C3 参数未登记｜C4 Schema 不支持｜C5 生成器不传递｜C6 Build 不应用｜C7 Checker 不校验｜C8 Runner 未验证。

## 参数逐项八态表（与生成链路有关的部分）

| 参数/节点 | 工作流存在 | 能力已注册 | 参数已登记 | Schema 支持 | 生成器支持 | 最终图能接收 | Checker 能验证 | 实际运行验证 | 断点 |
|---|---|---|---|---|---|---|---|---|---|
| BasicScheduler.scheduler | ✅ #167/#177/#200/#203 | ✅ sampling.sigma_schedule | ✅ CF_NODE_PARAMS | ✅ sampling.profile | ✅ apply_sigma_schedule→ledger | ✅ mapping(node,field) | ✅ 11 项真实枚举（ComfyUI 0.47.3 /object_info） | ❌ 未出片 | C8 |
| BasicScheduler.steps | ✅ 同上 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ 1..10000（真实节点域） | ❌ | C8 |
| BasicScheduler.denoise | ✅ 同上 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ 0..1 | ❌ | C8 |
| ExtendIntermediateSigmas.steps | ✅ #201/#204 | ✅ | ✅（本轮新增） | ✅ overrides | ✅ | ✅ | ✅ 1..100（真实节点域） | ❌ | C8 |
| ExtendIntermediateSigmas.start_at_sigma | ✅ | ✅ | ✅ | ✅ overrides | ✅ | ✅ | ✅ -1.0..20000（真实节点域） | ❌ | C8 |
| ExtendIntermediateSigmas.end_at_sigma | ✅ | ✅ | ✅ | ✅ overrides | ✅ | ✅ | ✅ 0..20000（真实节点域） | ❌ | C8 |
| ExtendIntermediateSigmas.spacing | ✅ | ✅ | ✅ | ✅ overrides | ✅ | ✅ | ✅ linear/cosine/sine（真实节点域） | ❌ | C8 |
| PrimitiveBoolean.value (#161) | ✅ 1 个 | ❌ 不注册为 sigma 开关 | ❌ 故意不登记 | ❌ 故意不支持 | ❌ 禁止写 | — | ✅ 耦合检测拒绝切换 | ❌ | **有意阻断**：同时控制 #160 模型/LoRA，见 topology 报告 |
| ComfySwitchNode 选择 (#159/#160/#175) | ✅ 3 个 | 部分（model.route_selection） | ❌ 非参数化 | — | 仅拓扑检测 | 需人工改图 | ✅ graph signature | ❌ | C2/C7 |
| LoraLoaderModelOnly.lora_name/strength | ✅ #169 | ✅ model.route_selection | ✅ CF_NODE_PARAMS | ✅ parameters | ✅ ledger | ✅ | ✅ | ❌ | C8 |
| UNETLoader.unet_name/weight_dtype | ✅ #170 | ✅ model.route_selection | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | C8 |
| MiniMaxH3ReferenceToVideo 图片槽 | ✅ #136/#191 | ✅ video.h3.ref2va | 槽位由 reference-mapper 管理 | ✅ | ✅ | ✅ | ✅ | 部分（既有测试） | C8 |
| LoadAudio / TrimAudioDuration | ✅ 各 1（bypass） | 部分 execution.video_generation | ❌ 非 CF 参数 | ✅ audio_file | ✅ | ✅ | ✅ | ❌ | C2 |
| GetImageRangeFromBatch / ImageAddNoise（续接 22 帧） | ✅ 全 bypass | ✅ execution.video_generation | ❌ 非可覆盖参数 | ✅ addguide | ✅ R-005 配方 | ✅ | ✅ wiring 硬校验 | 既有实证 R-005 | C8 |
| ResolutionSelector / PrimitiveFloat（时长） | ✅ | ❌ 未注册独立能力 | ❌ | ✅ seconds | ✅ | ✅ | ✅ | ❌ | C1 |
| MarkdownNote（5 个，含高/低动态文字） | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | **伪规则**：只有文字，无节点值/映射/验证，不得当 Recipe |

## 差异分类汇总

- `registered_and_mapped`：BasicScheduler 3 字段、ExtendIntermediateSigmas 4 字段（本轮补齐）、UNETLoader、LoraLoaderModelOnly、CLIPLoader、VAELoader、KSamplerSelect。
- `workflow_only`（有节点无可覆盖参数）：ComfySwitchNode、PrimitiveBoolean、PrimitiveFloat/PrimitiveStringMultiline、ResolutionSelector、GetImageRangeFromBatch、ImageAddNoise、VHS_LoadVideo、VAEDecode(Audio)、easy showAnything、MarkdownNote。**其中 PrimitiveBoolean 有意保持 worklfow_only**。
- `catalog_only`：无（参数目录条目均来自真实工作流或模板）。
- `schema_missing / generator_missing / checker_missing`：sigma 七字段本轮已全部补齐；其余见上表。
- `unknown`：续接链整链 mode=4 的实际执行语义、高/低动态视觉差异——需真实出片。

## 不得由文档代替实现的伪规则

| 文档说法 | 现状 | 判定 |
|---|---|---|
| “高动态 beta/8+扩展[2,0.75,0,linear] / 低动态 beta/4+扩展[3,0.75,0,linear] 可选” | MarkdownNote 有文字；当前图无 beta/4 节点；#161 耦合模型路线 | **伪规则**，已在 workflow-recipes 标为结构证据、非配方 |
| “导演可直接控制 Sigma 策略” | 能力 needs_derivation，只能覆盖当前路径参数 | 限定实现，非已验证能力 |
| “PARAM_NOT_IN_CATALOG 会构建失败” | 实为 warning；映射节点/字段不存在才是 error | 已按源码纠正，报告未夸大 |
