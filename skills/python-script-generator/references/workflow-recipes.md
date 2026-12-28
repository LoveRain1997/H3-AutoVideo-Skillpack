# workflow-recipes —— 测试通过的改造配方登记簿

> 用户工作流经本包改造**测试通过后**，AI 必须把这次的修改回写成一条配方（"模板修复代码"）。

**随包路线底料（不是配方，是起点）**：
- **舞蹈**：`templates/dance-default-workflow/`（UI 版，默认 UNET `Minimax-h3_Singularity_ref2va_v3_pruned_int8.safetensors`，16GB 档；显存 >16GB 改 `Minimax-h3_Singularity_ref2va_v3_int8.safetensors`）
- **短剧**：`templates/drama-default-workflow/`（UI 版，默认 UNET `Minimax-h3_Singularity_ref2va_v3_pruned_int8.safetensors`，16GB 档；显存 >16GB 改 `Minimax-h3_Singularity_ref2va_v3_int8.safetensors`）
- **互动小说生图**：`templates/qwen21-image/`（UI 版 + `galgame-image-map.json`；API 一律现场转换，不维护副本）

两份 H3 底料结构同源（首段/续接双链 + rgthree 组开关），R-001/R-002/R-003 对两者都适用；差异只在其余节点/默认参数（舞蹈的 `Float` 节点 227=fps 24、短剧的 `Power Lora Loader` 节点）——**映射节点 ID 前先跑 `analyze_workflow.py` 核对**。CF 主力 UNET 已统一为 Singularity V3：16GB 档 `..._v3_pruned_int8.safetensors`，显存 >16GB 用 `..._v3_int8.safetensors`；两条模板默认写 16GB 档，构建前按本机显存核对并同步 `UNETLoader.unet_name`。
> 配方是可复用的转换规则：下次遇到**同签名**的工作流，直接套用，不再从零分析。

## 登记格式（每条一个段落）

```markdown
### R-<序号>：<一句话用途>
- 触发签名：<判定条件——出现哪些节点类/字段/分组名即套用>
- 前置：<需要什么插件/模型/输入>
- 修改：<精确操作——工具命令或 API JSON 编辑步骤>
- 验证：<怎么确认改对了>
- 首次实证：<日期 + 项目>
```

## 已登记配方

### R-001：H3 默认工作流开续接链
- 触发签名：UI 工作流含 `MiniMaxH3AddGuide` + rgthree 组「续接」整组 bypass（分析器报 `group '续接' fully bypassed`）
- 前置：ComfyUI 核心 ≥0.38（`MiniMaxH3AddGuide` 内置）、VideoHelperSuite + KJNodes + rgthree + Easy-Use 已装；续接段有参考视频
- 修改：`python tools/enable_continue_chain.py <ui.json> --group 续接 --out workflow_cont.api.json`；**工具产物输出仍为 VHS_VideoCombine（gifs 键，2026-12-06 起 Runner 只认 SaveVideo 的 videos 键）**，需按 workflow-to-api §5 后处理：删 VHS 输出节点 → 补 CreateVideo（截尾帧 + 新段生成音轨）→ SaveVideo（videos 键）→ 收敛 Ref2VA 参考槽到任务锚图（删作者示例 LoadImage）→ 关任务不用的链（如 LoadAudio）
- 验证：API 含 `MiniMaxH3AddGuide`、`VHS_LoadVideo≥1`、**输出唯一且为 SaveVideo**、无作者示例 LoadImage 残留、转换 0 警告；`run_all.py --check` 通过
- 首次实证：2026-12-05，随包默认工作流（66 节点 → 续接版 39 节点）；2026-12-06 按 SaveVideo 合同修正（EP1 实测：不做后处理时 history 全指向同一 VHS 输出）

### R-002：Ref2VA 扩图片槽
- 触发签名：API 或 UI 含 `MiniMaxH3ReferenceToVideo` 且活跃 LoadImage 数 < 需求图数（分析器报 `only N active image slot`）
- 前置：无额外依赖
- 修改：`python tools/expand_workflow_image_slots.py <api.json> --add K --out <new.json>`（上限 ref_image_0..8）
- 验证：LoadImage 节点数 = 需求图数；Runner 自动扫描注入路径逐个填满
- 首次实证：2026-12-05，随包 API 1 槽 → 6 图版

### R-003：H3 加速 LoRA 开关（保留默认）
- 触发签名：`LoraLoaderModelOnly` 文件名含 turbo/4step/lightning/lcm，且由 `ComfySwitchNode`+`PrimitiveBoolean` 控制（分析器标 `acceleration(default keep)`）
- 前置：LoRA 文件在 models/loras
- 修改：默认**不动**（保留 1.0）；用户明确要关时改控制 bool 的 value=false 或删 169 节点连线
- 验证：跑一段对比确认时长/显存变化符合预期
- 首次实证：2026-12-04，v3 舞蹈任务

### R-004：末帧连续性参考链（同场小切的关键帧，不落盘）
- 触发签名：同场小切段需要上一段末帧做连续性参考（身份/妆造/光线），但 Runner 场景合同无运行中抽取（关键帧无法在提交前落盘）
- 前置：上一段产物 `segments/{prev}.mp4`；Ref2VA 参考槽有富余（ref_image_0..8）
- 修改：派生工作流加两节点——`VHS_LoadVideo`（inputs.video=上一段产物占位、format=None、force_rate=0）→ `GetImageRangeFromBatch`（start_index=-1、num_frames=1）→ 接 `Ref2VA.ref_images.ref_image_N`；场景字段 `video_ref=segments/{prev}.mp4` + `video_map.video_input={node, field: video, source: source_video}`（Runner 上传并改写该节点）
- 验证：`--check` 通过；图内连线 LoadVideo→Range→ref 槽可达；提示词不给该参考 <Picture> 标号（同引导帧惯例）
- 首次实证：2026-12-06，EP1 S04–S06（`wf_kf`，32 节点）

### R-005：AddGuide 尾 22 帧 + 加噪续接（官方长视频口径）
- 触发签名：段级 `addguide: true`，需要真正不中断的跨段镜头；或接缝出现“重复一小段 + 发亮发油”的观感
- 前置：VideoHelperSuite（`VHS_LoadVideo`）、KJNodes（`GetImageRangeFromBatch`）、ComfyUI 内置 `ImageAddNoise`、`MiniMaxH3AddGuide`；上一段成片已落盘
- 修改：派生工作流加三节点——`VHS_LoadVideo`（`video`=上一段产物占位、`format=None`、`frame_load_cap=0` 整段解码、`skip_first_frames=0`）→ `GetImageRangeFromBatch`（`start_index=-1`、`num_frames=22`）→ `ImageAddNoise`（`seed=567`、`strength=0.5`，0.2–0.5 可调）→ `MiniMaxH3AddGuide.image`，`frame_idx=0`。现成入口：`python tools/enable_continue_chain.py <ui.json> --group 续接 --out <api.json>`，转换时自动补这两个节点
- 为什么是 22：`MiniMaxH3AddGuide` 的图像批次向下取整到 `17k+5` 网格（5/22/39…）；22 是网格上第一个能承载“尾段连续动作”的档位，比 5 帧更不容易在接缝处顶出换姿
- 为什么加噪：纯帧复制会让续接首部偏亮偏滑（俗称油腻）；0.2–0.5 的噪声能压住这种“过度干净”的高光过渡
- 交付口径：这 22 帧是上一段的复刻，属于重复内容，**出片后不进成片**——剪辑/合并阶段按段头裁掉 22 帧再拼，不在生成端裁（生成端裁会破坏音频与帧数对齐）
- 验证：API 里 `AddGuide.image` 的可达上游必须依次经过 `ImageAddNoise → GetImageRangeFromBatch → VHS_LoadVideo`，三段节点都在且未 bypass；`BasicGuider.conditioning` 接 `AddGuide`。构建与 Runner 都硬校验这条（`addguide_wiring_errors()`），不足 22 帧/没加噪/VHS 被截帧直接失败
- 首次实证：2026-12-15，CF 舞蹈 13 段接力（对照官方 `H3-官方长视频` 工作流的 22 帧 + 加噪写法）

### R-006：Ref2VA 补参考视频/音频槽（autogrow 缺槽）
- 单轨直驱时，audio_input 映射的同一 LoadAudio 同时接封装 audio 和 H3 的 ref_audios.ref_audio_0。发现与构建仅对全工作流各段均为单轨且缺参考槽的明确接线自动补齐。双轨、混用或已有接线先核实，不另添空载音轨。
- 触发签名：API 图含 `MiniMaxH3ReferenceToVideo`，项目声明了 `video_ref`/`video_refs` 或参考音频，但节点的 inputs 里没有 `ref_videos.ref_video_0` / `ref_audios.ref_audio_0`（常见于复用别处导出的仅参考图 API 图）
- 前置：无额外依赖；视频加载需装有 VideoHelperSuite（`VHS_LoadVideo`）
- 自动路径：`project create --engine comfyui` 的 `motion_transfer` 默认图已自带 `VHS_LoadVideo → ref_videos.ref_video_0` 与 `video_map.video_input`；已有工程在构建期 `prepare_workflows` 中**只有工程/段实际声明了外部参考视频（`source_video`、`video_ref`、`video_refs`、`guide_video`）**时，才自动补 `ref_videos.ref_video_0` 与 `video_map.video_input`（notes 会写明）。纯参考图翻拍即使 `mode=motion_transfer`，只要源视频只作离线证据、没有上述声明，就不会补空 VHS；预检遇到空 `VHS_LoadVideo → ref_videos` 接线会报 `E_EMPTY_VIDEO_SLOT`
- 手动/已有非默认图：`python tools/expand_workflow_ref_slots.py <api.json> --videos 1 --audios 1 --out <refs.api.json>`；按需增槽（节点上限各 3），缺哪个补哪个：视频槽挂 `VHS_LoadVideo`（`force_rate=24`、`format=None`、`frame_load_cap=0`），音频槽挂 `LoadAudio`。已有槽原样保留
- 验证：节点 inputs 含目标 `ref_videos.ref_video_0` / `ref_audios.ref_audio_0` 且指向新建的加载节点；重复运行显示 `all requested reference slots already wired`；送模型前参考视频必须先切成约 5–7 秒短段（翻拍/动作迁移同规则，见 `h3-remake-segment-video-before-cf-ref2va`）
- 首次实证：2026-12-25，蓝天三支翻拍（源 API 仅接 `ref_image_0`，补出 `ref_videos.ref_video_0` + `ref_audios.ref_audio_0` 后跑通 7 段）

## 结构证据（非配方）：Sigma 调度路径拓扑

> 本节记录**工作流原件取证事实**，不是经过出片验证的配方，也不表示导演可以切换高/低动态策略。配方必须满足上面的回写规则（测试通过），这里只登记结构证据与耦合风险。

- 取证对象：`templates/dance-default-workflow/工作流-ui.json`（2026-12-15 逐节点核对）。
- 主链 `#159 ComfySwitchNode`（mode=0）：`on_false=#167 BasicScheduler(simple/20/1)`，`on_true=#201 ExtendIntermediateSigmas(2, 0.75, 0, linear) ← #200 BasicScheduler(beta/12/1)`；输出喂主采样器 `#125`。
- 续接链 `#175`（mode=4 bypass）：`on_false=#177(simple/20)`，`on_true=#204(扩展, 同参数) ← #203(beta/8)`；采样器 `#182` 同样 bypass。
- **耦合**：`#161 PrimitiveBoolean(value=true)` 同时驱动 `#159`、`#160`、`#175` 三个 Switch；`#160` 在 `#170 UNET` 与 `#169 Turbo LoRA` 之间选模型。**#161 不是纯 Sigma 开关**，改它会连模型路线一起改。
- MarkdownNote（#199/#232）写有 `beta/8+扩展[2,...]`（高动态）、`beta/4+扩展[3,...]`（低动态）建议，但当前活动主链是 `beta/12+扩展[2,...]`，图中**不存在** `beta/4+扩展[3,...]` 节点值；这些文字不是已验证 Recipe。
- 当前实现：`tools/sigma_schedule.py` 按结构发现节点，只覆盖**当前活动路径**的 BasicScheduler/ExtendIntermediateSigmas 参数，登记进 `parameter-ledger/v1`；检测并拒绝切换耦合控制变量；能力 `sampling.sigma_schedule` 状态 `needs_derivation`（非 ready）。视觉差异未做对照出片验证。
- 要做成真正可切换的策略配方，必须先解耦控制信号并以 API 图证明模型路线不受影响，再按回写规则登记（含对照实验与失败条件）。

## 回写规则

1. **时机**：改造后的工作流**测试通过**即登记（转换 0 警告 + 输出/槽位结构正确 + `--check` 通过）；不必等真实出片。执行失败或结构不完整的不进。
2. **粒度**：一条配方 = 一个可复用转换，含精确命令/编辑步骤；不写用户私有信息（路径、私有触发词）。
3. **去重**：新配方与已有 R-xxx 触发签名相同 → 合并进旧条目（补充变体），不另开。
4. **使用**：分析器建议命中某条触发签名时，AI 直接引用配方执行，跳过从零分析；签名不完全匹配才走完整六步。
