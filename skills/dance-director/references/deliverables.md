# 舞蹈 MV 导演 — deliverables

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 完整作品与素材仍整体分析，文中全库在场、一次性注入、全文覆盖均只适用 v1；不要把按需检索理解为割裂全片。

## 3. 全程一致性（导演红线）

- **世界观一致**：world_master 图锁定的环境/光线/风格跨段不漂移；段间只有动作
  与镜头变化。
- **能量/结构弧线（可选）**：如导演选择传统 energy curve（如起势→推进→高潮→收束），可跨段规划；但纯舞、慢板、静止、反高潮、回环或恒定能量作品同样成立，不要求整片或每段都有峰值，也不要求编舞服从单一弧线。
- **段界二选一**：要么真实一镜到底无缝（同 Job 窗口化 / Tela extend_from / ComfyUI AddGuide 真实绑定），要么写清标准影视转场（硬切景别反差、局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、插入/反应镜头、拍点硬切、声音桥等），两侧各自写清第一帧与切点；不要把“衣摆/发丝/重心/支撑脚继承”写成独立 H3 能保证的事实。详见 `references/segment-continuity-and-handoff.md`。
- **诚实边界**：素材没有的信息不编造（无音乐不写 BPM，无歌词不写字位）。

## 4. 交付清单

> **字幕默认关闭**：舞蹈项目不默认烧字幕；没有台词行也不应生成字幕。用户明确要歌词/对白字幕时，才在 `features.subtitles=true` 下提供 `scene.lines`，由 Runner 合并后烧录；不要把歌词 SRT 当作成片字幕自动加上。

你写的只有这些：`task/creative_context.json`、`task/build-config.json`、`task/reference-map.json`、`task/music-analysis.json`（有音频才写）、`task/art-direction.json`（导演构思，全片方向的权威）、`task/dance-composition.json`（编舞唯一权威）、`task/storyboard.json`、`task/creative_decisions.json`、`task/segment-plan.json`、`prompts/segNN.md`（使用多 Job 时为 `prompts/segNN-jMM.md`）；复用旧段时写 `task/segment-reuse.json`。仅在请求独立审核时由系统记录到 `task/reviews/prompt-review-calls/`，主导演 G1 自检留在会话；不写 `task/art-review.md` 或 `task/prompt-audit.md`。`task/knowledge_trace.json` 只在本次实际使用专业知识时登记，不为完成阅读手续而写。同一导演意图只在其权威文件完整表达一次（编舞在 dance-composition，镜头时间轴在 storyboard，视觉方向在 art-direction），不另写 master-prompt.md 等母稿，其他产物引用或由脚本派生，不重复扩写。
`cuts_manifest.json`、`project.json`、`workflow*.api.json`、`task/gate-status.json`、`task/director-map.json` 由脚本生成，不手写、不手改。director-map 在需要诊断时由 `task reconcile --write` 生成，无需手动维护；不生成 `全部提示词合并.md` 或审核请求 Markdown。
清单之外不建文件（`prompt_audit.json`、`art-review-upgrade.json`、`time_contract.json`、`compile_status.json`、`h3-segments.json`、`workflow-analysis.json` 都不写）；每项产物谁在读见 `core/quality/deliverables.md`。全部写完后跑一次 `python scripts/h3av.py check --project <项目根> --stage prompts`：合同层查存在/数量/命名，格式层报 JSON/字段/时间码/标签位置；BLOCKED 按每条 ERROR 的 Path/Reason/Action 修完重跑，PASS 才算阶段完成。它不判断作品好坏。

### 视觉分镜设计与按需图片预演（`task/art-direction.json` 的 `previsualization`）

导演视觉设计是舞蹈 MV 的正式必需阶段；图片预演不是必需阶段，默认关闭，不存在全 Shot 图片覆盖率，也不以图片数量验收。导演通过文字为每个计划镜头完成构图、景别、表演、情绪与剪辑关系设计；**不要求固定镜头数或每段八镜**，一镜到底就设计 1 个镜头，对白/喜剧/蒙太奇按真实镜头数覆盖。**Cinematic Storyboard Lineart** 是稀缺的可选多格导演分镜工具，只用于文字与现有参考难以表达的复杂镜头调度（多人舞站位/队形变化/交错换位、双人相对位置与接触、复杂打斗/群体动作、长镜头摄影机路线、追逐、复杂遮挡与时间调度等），且生成能明显改善 H3 遵循度时，由导演在 `task/storyboard.json` 根级 `lineart_keyframes` 显式选中并写清 `purpose`、`why_text_insufficient` 与同一 Job 内至少 2 个有序 `panels[]`；普通 Shot、普通单人动作和普通镜头切换只需文字设计，不生成线稿；不设每镜/每段/整片数量或覆盖率，一个多格分镜可解决多个相关调度问题，已有参考足够时不重复生成。

- **导演自由选择预演表达方式，只解决真正需要视觉控制的关键问题**：普通镜头用文字设计；需要真实特殊开场画面时优先复用合适参考，确需设计真实画面才走 Opening Hero Keyframe/真实关键帧，不自动触发线稿；确需动作过程参考时用 `action_previsualization`（`status: "required"`）声明动作关键状态序列；复杂多人/双人/长镜头/追逐/群体调度才选多格专业导演分镜。不要为了凑数量给每个镜头机械生成同一种静帧或分镜；关键帧不等于线稿需求，不能把所有舞蹈动作都归为特殊调度，也不能把每次镜头切换变成线稿需求；同一视觉问题不同时生成真实开场图和白盒分镜。
- 视觉预演按需口径：默认不要求分镜、静帧或 `task/storyboard-preview.json`。只有 `task/storyboard.json` 根级 `lineart_keyframes` 显式选中的多格分镜序列（资产 `LINEART-<keyframe_id>`；`preview --source lineart --execute` 只校验/拼版选中条目，机器检查含 `lineart_assets`/`lineart_keyframes` 并核对 `panels[]`/`panel_count`/`panels_sha256`/`why_text_insufficient`）或显式真实关键帧/动作预演才需要图片；普通 Shot 不缺稿、不按覆盖率考核。`lineart_keyframes`、`keyframe_shots`、`action_previsualization`、Opening Hero 相互独立：不因不需要分镜取消必要的真实关键帧、Opening Hero 或动作预演，也不因需要其中一种默认再生成另一套。图片生成默认关闭，只走已授权本地引擎，禁止云端/远程/子代理绕过与自动回退。动作预演仍按 `action_previsualization` 三态（`required` 写 `reason`/`moments[]`/`delivery`；`not_required` 可不写 `reason`；`unresolved` 阻断）；`keyframe_shots`/姿态参考走 `preview --source still --execute`。`preview`、`pack`、`approve` 不构成必须人工参与的串行流程，也没有强制弹窗或 `AWAIT_USER_REVIEW` 阻断。查看/筛选用 `h3av image --project P canvas`，局部返修按对应 source 的 `--invalidate KEY` 只重做受影响条目；画布只负责反馈，不替代机器检查，不查看时任务继续推进。
- **视觉预演策略**（`art-direction.json` 的 `previsualization.policy`）：可选 `keyframe_only` 或 `none`（缺省视作 none）；`keyframe_only` 也必须先有显式 `lineart_keyframes` / `keyframe_shots` / 动作预演才触发图片，不会自动全 Shot 建图。它不控制动作时刻是否预演（只看 `action_previsualization.status`）；`reason` 写明哪些视觉控制问题需要图片或为什么文字已足够。
- 分镜设计与 H3 参考策略解耦：`keyframe_shots` 独立填写 `task/storyboard.json` 的 `shot.id`（或 `shot_id`），只决定哪些已通过机器检查并自动登记的静帧升级为正式 H3 参考；空数组表示所有静帧仅用于导演视觉审查，不进入模型。所有被选静帧默认登记为 `camera_composition` / `reference_mode: composition_only`，只提供构图，**不按排序自动分配姿态参考**。导演确实需要姿态/表情约束时，在 `previsualization.pose_reference_shots` 中显式选出 `keyframe_shots` 内的镜头；自动登记把它登记为 `pose_structure`（姿态/表情/构图）软参考，其余保持 `composition_only`。机器检查通过时脚本自动把选定静帧登记为 `storyboard_keyframe` 资产并写入 `reference-map.json`（`scope`/`effective_scope` 限定对应 Job，写入 controls/preserve/forbid 和 `keyframe_bindings` 回执），无需手写资产登记或等待 `approve`；`approve` 仅用于在用户本人明确给出看图反馈时可选地记录 `review`，与 `validation` 机器检查分开，不能由自动流程伪造。随后在提示词中用编译出的实际 `<Picture N>` 说明它的权责并重新 build。没有原生时间码绑定时，一个 Job 不建议放多张姿态参考，也不把多张姿态图当成精确动作时间轴控制。
- 镜头 id 不存在、静帧缺失或绑定被删会在自动登记/交付检查中以 `E_STORYBOARD_KEYFRAME_UNBOUND` 拦截；其余静帧只作导演审查，不进入模型。静帧软参考不替代身份/服装/场景权威，也不自动成为首帧或时间关键帧。
- `task advance` 在 build/preflight 附带只读 `storyboard.auto` 计划，但不会启动生图。只有声明了显式关键帧/动作预演而缺少机器检查通过的已登记回执时，交付检查才报 `E_STORYBOARD_PREVIEW_MISSING` 等阻断；没有任何显式需求时 `NOT_REQUIRED`，不要求回执。不存在等待人工确认的阻断。

### Shot / Job / Segment 分层与多 Job 生成窗口

- **Segment（`storyboard.segments[]`）** 是音乐段、音频切片与整段 Shot Timeline 的权威单元；默认整段只生成一个 Job，其 id 沿用 `SEGnn`，提示词为 `prompts/segNN.md`，旧工程无需改动。
- 需要更精细的生成窗口时，在对应 Segment 内写可选 `jobs[]`。每个 Job 用 `id`（按顺序 `SEGnn-JMM`）与 `shots`（按时间轴顺序列出本段 shot id）把镜头连续分区覆盖全段；不规定每段或每 Job 的镜数。每个 Job 自动编译为一个 Scene、独立的 `prompts/segNN-jMM.md` 与按相对时间切好的音频切片，Job 内提示词重新使用 `[Shot 1..N]`；`seconds` 由首尾镜头推导。**设计层不设固定秒数上限或下限**：1 秒、3 秒、30 秒、60 秒或更长都可按内容/音乐/剪辑设计；Tela 超单窗由构建自动进入 `windowed_long_video`（构建期生成窗口计划与逐窗提示词），跨 Job / ComfyUI 超单窗走已接通的 Extend / AddGuide / 多 Job 拼接，AI 不手填底层窗口参数。
- **舞句完整性优先于 Job 数量**：用 `dance_phrase_id` 标记完整舞句，优先一个连续 Job 承载整句，再在 Job 内安排摄影镜头。确需跨 Job 或跨 Segment 拆分同一舞句时，先选段界方案：真正一镜到底无缝（同 Job `windowed_long_video`、Tela `extend_from` 或 ComfyUI `AddGuide` 真实绑定）或标准影视转场（拍点硬切、动作匹配剪辑、局部特写开场、视线引导、前景遮挡、甩镜、声音桥等），由 `entry_preparation` 核对本段第一帧与实际绑定；不要求独立段精确继承上一段支撑脚、动作相位或衣摆/发丝。没有任何起点声明或必要执行条件不成立时 `dance_jobs` 才以 `DanceJobsError` 阻断。当前 Job 编译仍以 Segment 为上级边界，跨 Segment 的完整舞句优先让段界落在自然舞句/拍点交接处，按所选段界方案设计，不假装已支持跨段合并 Job。
- `jobs[]` 多 Job 段落的 `action_previsualization`、`visual_dependencies`、`entry_preparation` 与 `generation_strategy` 写到具体 Job；`reference-map.per_segment` 的 scope 使用 Job id，或使用全片级素材。Job 划分不改变分镜预演口径：没有显式 `lineart_keyframes` / 真实关键帧 / 动作预演就不生成图片；需要图片时只按显式选中的关键帧及其所属 Shot 建项，不存在按全局 shot id 全量覆盖的要求。

### 镜头映射、连续性与旧段复用对账

- 需要镜头执行对账时单独运行 `python scripts/h3av.py task reconcile <项目根> [--write]`，生成并写入 `task/director-map.json`（脚本派生，不手写）。它把每个计划 Shot 映射到所属 Segment/Job、Job 内镜号、全局时间码、提示词 `[Shot N]` 锚点、视觉分镜静帧状态（CURRENT/STALE/UNVERIFIED/MISSING）与 Job 输出哈希；同时列出相邻镜的 `end_state` / `handoff_point` / `start_state` / 入点转场，以及 `visual_dependencies` 图与结构化错误（带 job_id/shot_id/key/stage）。
- 统计口径分层：`jobs_with_valid_output` 只表示 Job 文件完成且哈希匹配；`shots_with_output_binding` 表示镜头绑定到该 Job 输出；`shots_with_visual_evidence` 与 `shots_verified` 只有真实逐镜看片/抽帧验收才可更新，模块不签发视觉通过结论。已登记视觉预演只有 `content_fingerprint` 存在且与当前设计一致才记 CURRENT，缺失记 UNVERIFIED，不用未知冒充有效。
- 连续性只核对可机械判定的声明：Job 内镜头时间相邻、跨 Job 的 `continued_from` / `continues_as` 互指且只连接 Job 首尾镜、非首镜具备入点转场或切镜理由、以及视觉依赖图无缺节点/成环。**硬切只认结构化 `transition_kind: hard_cut`**；叠化/遮挡转场/连续运镜/长镜头阶段等单独列出，未声明类型计入 `unclassified`，不从自由文本猜测。人物与表演状态是否自然衔接仍由导演和评审对照 `director-map.json` 阅读，不由脚本判艺术通过。成片对账同理：只把声明硬切与检测切点做容差匹配，其他边界单列，不把结构对账当通过结论。
- 复用旧工程已生成的段时，写 `task/segment-reuse.json`：`{"schema":"segment-reuse/v1","reused":[{"job_id":"当前 Job id","source_project":"旧工程目录（相对当前工程或绝对路径）","source_job":"旧工程 Job id"}]}`。Job 完成时 Runner 会把当时的设计指纹写入 `.run_state.json` 的 `design_digest`；`director-map` 校验当前设计、旧工程当前设计与生成时指纹三者一致，并核对旧段产物字节。旧完成记录没有 `design_digest`（如旧工程在本次升级前生成）会报 `E_REUSE_SOURCE_UNBOUND`，必须在旧工程按当前设计重新生成后才能复用；旧工程改设计后不能把旧视频洗成新设计产物。声明合法但尚未复制到当前工程时标记 `VALID_NOT_MATERIALIZED`，仅复制同一字节后才标记 `VALID_MATERIALIZED`；旧段复用不能绕过当前提示词与本次视觉审核。

## 用户可见选项（先过 USER_INPUT_GUIDE.md，禁止裸问技术参数）

每次提问按固定文案给出：用途、通俗选项、推荐、默认、选择后果；用户答「按推荐」即全部采用推荐值。

- **创作任务类型**（写 `task_type`）：根据图片原创 / 整首音乐 MV / 参考视频复刻 / 只分析图片；无法确定才问，默认按素材自动识别。
- **参考图角色**：AI 先读图自动建议，再对歧义图确认；选项严格对应 `schemas/reference-map.schema.json` 的 9 个 role（identity_costume / world_master / environment / pose_structure / camera_composition / style / prop / opening_hero_keyframe / action_storyboard）。快捷问法：图1控制完整人物与场景 / 图1只锁人物 / AI 逐图判断后确认。不得把所有图默认同一角色，不得把 WHO+WHERE 图降级为 identity-only。
- **舞种/气质**：宅舞、韩舞、抖舞、古风、爵士现代、角色剧情、视频复刻、自动识别（默认）；气质自动匹配音乐（推荐）。这些是意图标签而非动作库精确分类；风格动作知识未随包交付或不可检索时明确降级为通用编舞，不得假称已用完整动作库。
- **运镜审美**：导演自动设计（推荐）、稳定清楚、近距离细节、低机位纵深、俯拍、视频复刻、少移动。专业机位参数收进高级设置；以物理位置/距离/高度/路径为主，数字仅作辅助锚点，不要求用户输入角度数字。
- **对口型/歌词**：纯舞蹈不对口型（默认）/ 全程 / 指定歌词段 / 表演说话；歌词来源 SRT（推荐）/ 原文需校对时间轴 / ASR 草稿须人工校对后实切 / 纯音乐 / 无音乐。BPM、首拍、鼓点由音乐分析工具测量，置信度不足标注「未测得」，不向用户索要。
- **画幅/清晰度/时长**：先问发布用途再推荐画幅；有源视频或主参考图时，先按实际源画幅给出推荐并说明目标画幅。**画幅在 storyboard 与提示词写作前锁定**：`project.json` / `build-config.json` 与提示词中的画幅声明必须来自同一已确认值；中途改画幅时重新检查景别与构图设计，不能沿用按旧画幅写的提示词。引擎可选画幅与目标不一致时取最近合法值，构图按目标框重新设计。清晰度用「预览/均衡/高清」档（真实候选从工作流读）；舞蹈时长默认整首/全部素材自动组织，**导演层不设固定秒数上下限**（1 秒、3 秒、30 秒、60 秒或更长均可按音乐/内容设计），用户不手算每段秒数；音频切段默认值来自音乐分析（常见约 10–15 秒），但那是分析打包默认，不是导演创作上限。执行层按锁定引擎自动单窗/窗口化/跨 Job 拼接：ComfyUI 单窗 15 秒，Tela `single_pass` 27.125 秒、更长自动 `windowed_long_video`（工程防呆上限 600 秒）。

## 子任务类型（2026-12-02 审核 D-04，写进 project.json.task_type）

| task_type | 输入 | 产物边界 |
|---|---|---|
| create_from_image | 图(1+) + 可选音乐 | 正向编舞；音乐缺席=纯文本节奏 |
| create_from_full_song | 整曲(±歌词) | 歌词感知切割 manifest + 分段生成 |
| reconstruct_from_video | 源视频+素材 | 证据化重建；默认不切源视频/音频 |
| analyze_image_only | 仅图 | 只分析不生成；不虚构未出现的运动 |
不同 task_type 选择不同工具与产物，不得用单一 mode=dance 兼容所有流程。


### 原唱与镜头时间

纯舞也读 `dance_review.singing.vocal_overlap`，按歌词重叠区对照实际景别、节拍和画面职责。该表是时钟交集，不证明有可见嘴部或实际发声。输入策略见 [双轨分工](../../../references/dual-track-audio.md)。试演承重腿如何蹬地、髋肩如何反向带出下一步。抽掉想象道具后仍应看得出舞句的动力和情绪。机械质感若属用户意图，可让关节分离与流动段形成反差。

1. 先核母带版本、起点、歌词和实际演唱。用已校对的定时歌词生成 `task/cuts_manifest.json`。按段号、段起点与 `lyric_events` 定位同词的本次出现。段内秒数等于原曲秒数减本段起点。LRC 行首不能充当句中某字的起点。若有同源 `task/<SRT同名>.align.json` 或切割事件自带 chars，按同句、同时间窗及字符位置取片段估计；只有句级数据时先听校，无法核实就标明缺口或选完整句。
2. 在 `task/storyboard.json` 顶层写 `singing`。纯舞或原唱作画外配乐用 `none`，全唱用 `full`，仅重点句用 `selected`。后者在起唱镜写 `"singing_cues":[{"line":2,"text":"要演唱的连续原词"}]`，line 从本段 1 开始，整句省略 text。保留原唱的其他句子不要求出镜演唱。旧计划没有策略时只诊断可定位的同词发声，别把对白当唱句。
3. 分镜后执行 `python scripts/h3av.py audit-basis --project P`。读取 `dance_review.singing.cues` 的 local、shot、overlaps 和 precision。核对 errors 与 warnings。起唱应属于相应镜头，优先试正面或四分之三角度的可读脸部。舞蹈、侧脸和句中切镜均可有意采用，明确续唱、声音保留或切离嘴部的目的，不能为凑口型损害编舞。
4. 假如同一 LoadAudio 同时连接 H3 参考和 CreateVideo，换干声会改变交付音轨。先核接线与授权，只有具备独立驱动和母带封装路径、同起点同长度且核实延迟时才分轨。不得把音频条件称为逐音素锁定。成片须按选中唱句实际听看起音、尾音、接缝和混音，区分模型偏差与母带时钟漂移。
