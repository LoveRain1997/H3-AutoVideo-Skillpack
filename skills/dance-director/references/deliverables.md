# 舞蹈 MV 导演 — deliverables

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 完整作品与素材仍整体分析，文中全库在场、一次性注入、全文覆盖均只适用 v1；不要把按需检索理解为割裂全片。

## 3. 全程一致性（导演红线）

- **世界观一致**：world_master 图锁定的环境/光线/风格跨段不漂移；段间只有动作
  与镜头变化。
- **能量弧线**：整首歌的 energy curve（起势→推进→高潮→收束）跨段规划，段内
  编舞服从整弧。
- **衔接三件套**：段首承接句/段尾交接句/局部视觉接力（见
  `references/segment-continuity-and-handoff.md`）——交接状态写具体身体部位。
- **诚实边界**：素材没有的信息不编造（无音乐不写 BPM，无歌词不写字位）。

## 4. 交付清单

> **字幕默认关闭**：舞蹈项目不默认烧字幕；没有台词行也不应生成字幕。用户明确要歌词/对白字幕时，才在 `features.subtitles=true` 下提供 `scene.lines`，由 Runner 合并后烧录；不要把歌词 SRT 当作成片字幕自动加上。

你写的只有这些：`task/creative_context.json`、`task/build-config.json`、`task/reference-map.json`、`task/music-analysis.json`（有音频才写）、`task/art-direction.json`（导演构思，全片方向的权威）、`task/dance-composition.json`、`task/storyboard.json`、`task/creative_decisions.json`、`task/knowledge_trace.json`、`task/segment-plan.json`、`task/master-prompt.md`、`prompts/segNN.md`（使用多 Job 时为 `prompts/segNN-jMM.md`）；复用旧段时写 `task/segment-reuse.json`。评审会话写 `task/art-review.md`。
`cuts_manifest.json`、`project.json`、`workflow*.api.json`、`全部提示词合并.md`、`review-request.md`、`task/gate-status.json`、`task/director-map.json` 由脚本生成，不手写、不手改。
清单之外不建文件（`prompt_audit.json`、`art-review-upgrade.json`、`time_contract.json`、`compile_status.json`、`h3-segments.json`、`workflow-analysis.json` 都不写）；每项产物谁在读见 `core/quality/deliverables.md`。全部写完后跑一次 `python scripts/h3av.py check --project <项目根> --stage prompts`：合同层查存在/数量/命名，格式层报 JSON/字段/时间码/标签位置；BLOCKED 按每条 ERROR 的 Path/Reason/Action 修完重跑，PASS 才算阶段完成。它不判断作品好坏。

### 全片视觉分镜设计（`task/art-direction.json` 的 `previsualization`）

全片视觉分镜是舞蹈 MV 的正式导演阶段，不再是可选生图模式。分镜静帧的职责是让导演先看见并确认每个计划镜头的构图、景别、表演、情绪与剪辑关系；**不要求固定镜头数或每段八镜**，一镜到底就设计 1 个镜头，对白/喜剧/蒙太奇按真实镜头数覆盖。

- 覆盖率口径：`task/storyboard.json` 中每个计划 Shot 至少一张 shot-level 静帧；声明 `action_previsualization` 的 Shot 按声明的动作时刻逐帧覆盖（同一镜头可有多个关键视觉状态）。`preview` → 授权后 `--execute` 生图 → `pack` 纯图页 → 用户在拼版上确认 → `approve` 签发 `task/storyboard-preview.json`。查看/筛选时可用 `h3av image --project P canvas` 生成离线无限画布：按镜头平移缩放、比较候选并导出 `storyboard-selection.json`，用 `apply-selection` 更新选定候选或写入局部返修清单，再以 `preview --execute --invalidate KEY` 只重渲指定镜头；画布和返修清单都不替代用户确认。
- `policy: "required"` 是唯一合法值；`art-direction.json` 缺省或没有 `previsualization` 块时按 required 处理，不再接受 `none`/`advisory` 跳过。`reason` 写明本片视觉分镜的导演关注点（构图/表演/连续性/节奏等）。
- 分镜设计与 H3 参考策略解耦：`keyframe_shots` 独立填写 `task/storyboard.json` 的 `shot.id`（或 `shot_id`），只决定哪些已批准静帧升级为正式 H3 参考；空数组表示所有静帧仅用于导演视觉审查，不进入模型。用户在拼版上确认并执行 `approve` 时，脚本自动把选定静帧登记为 `storyboard_keyframe` 资产，并以 `pose_structure` 软参考权责写入 `reference-map.json`（`scope`/`effective_scope` 限定对应 Job，写入 controls/preserve/forbid 和 `keyframe_bindings` 回执）；无需手写资产登记。随后在提示词中用编译出的实际 `<Picture N>` 说明它的权责并重新 build。
- 镜头 id 不存在、静帧缺失或绑定被删会在 `approve`/交付检查中以 `E_STORYBOARD_KEYFRAME_UNBOUND` 拦截；其余静帧只作导演审查，不进入模型。静帧软参考不替代身份/服装/场景权威，也不自动成为首帧或时间关键帧。
- `task advance` 在 build/preflight 会自动附带只读 `storyboard.auto` 计划，不启动生图。build/generate 前缺少批准回执或覆盖不全，交付检查会报 `E_STORYBOARD_PREVIEW_MISSING` / `E_STORYBOARD_PREVIEW_COVERAGE` 等阻断。

### Shot / Job / Segment 分层与多 Job 生成窗口

- **Segment（`storyboard.segments[]`）** 是音乐段、音频切片与整段 Shot Timeline 的权威单元；默认整段只生成一个 Job，其 id 沿用 `SEGnn`，提示词为 `prompts/segNN.md`，旧工程无需改动。
- 需要更精细的生成窗口时，在对应 Segment 内写可选 `jobs[]`。每个 Job 用 `id`（按顺序 `SEGnn-JMM`）与 `shots`（按时间轴顺序列出本段 shot id）把镜头连续分区覆盖全段；不规定每段或每 Job 的镜数。每个 Job 自动编译为一个 Scene、独立的 `prompts/segNN-jMM.md` 与按相对时间切好的音频切片，Job 内提示词重新使用 `[Shot 1..N]`；`seconds` 由首尾镜头推导，不再受单段 5–15 秒限制。
- `jobs[]` 多 Job 段落的 `action_previsualization`、`visual_dependencies`、`entry_preparation` 与 `generation_strategy` 写到具体 Job；`reference-map.per_segment` 的 scope 使用 Job id，或使用全片级素材。分镜静帧仍按 `task/storyboard.json` 的全局 shot id 全量覆盖，Job 划分不改变分镜预演口径。

### 镜头映射、连续性与旧段复用对账

- `python scripts/h3av.py task reconcile <项目根> --write` 生成 `task/director-map.json`（脚本派生，不手写）：把每个计划 Shot 映射到所属 Segment/Job、Job 内镜号、全局时间码、提示词 `[Shot N]` 锚点、当前有效的视觉分镜静帧与生成输出哈希；同时列出相邻镜的 `end_state` / `handoff_point` / `start_state` / 入点转场，以及 `visual_dependencies` 图与错误。
- 连续性只核对可机械判定的声明：Job 内镜头时间相邻、跨 Job 的 `continued_from` / `continues_as` 互指且只连接 Job 首尾镜、非首镜具备入点转场或切镜理由，以及视觉依赖图无缺节点/成环。人物与表演状态是否自然衔接仍由导演和评审对照 `director-map.json` 阅读，不由脚本判艺术通过。
- 复用旧工程已生成的段时，写 `task/segment-reuse.json`：`{"schema":"segment-reuse/v1","reused":[{"job_id":"当前 Job id","source_project":"旧工程目录（相对当前工程或绝对路径）","source_job":"旧工程 Job id"}]}`。`task reconcile` 会比较当前与旧 Job 的设计指纹（提示词、镜头时间轴与分镜字段、参考图/音频/首尾帧哈希，不含项目路径）和旧段产物的完成记录哈希；当前设计已变、旧产物缺失或字节不符、当前段文件不是该旧产物都会报错。声明合法但尚未复制到当前工程时标记 `VALID_NOT_MATERIALIZED`，仅复制同一字节后才标记 `VALID_MATERIALIZED`；旧段复用不能绕过当前提示词与本次视觉审核。

## 用户可见选项（先过 USER_INPUT_GUIDE.md，禁止裸问技术参数）

每次提问按固定文案给出：用途、通俗选项、推荐、默认、选择后果；用户答「按推荐」即全部采用推荐值。

- **创作任务类型**（写 `task_type`）：根据图片原创 / 整首音乐 MV / 参考视频复刻 / 只分析图片；无法确定才问，默认按素材自动识别。
- **参考图角色**：AI 先读图自动建议，再对歧义图确认；选项严格对应 `schemas/reference-map.schema.json` 的 8 个 role（identity_costume / world_master / environment / pose_structure / camera_composition / style / prop / previous_segment_frame）。快捷问法：图1控制完整人物与场景 / 图1只锁人物 / AI 逐图判断后确认。不得把所有图默认同一角色，不得把 WHO+WHERE 图降级为 identity-only。
- **舞种/气质**：宅舞、韩舞、抖舞、古风、爵士现代、角色剧情、视频复刻、自动识别（默认）；气质自动匹配音乐（推荐）。这些是意图标签而非动作库精确分类；风格动作知识未随包交付或不可检索时明确降级为通用编舞，不得假称已用完整动作库。
- **运镜审美**：导演自动设计（推荐）、稳定清楚、近距离细节、低机位纵深、俯拍、视频复刻、少移动。专业机位参数收进高级设置；一律 NO DEGREE LAW（物理位置/距离/高度/路径），不要求用户输入角度数字。
- **对口型/歌词**：纯舞蹈不对口型（默认）/ 全程 / 指定歌词段 / 表演说话；歌词来源 SRT（推荐）/ 原文需校对时间轴 / ASR 草稿须人工校对后实切 / 纯音乐 / 无音乐。BPM、首拍、鼓点由音乐分析工具测量，置信度不足标注「未测得」，不向用户索要。
- **画幅/清晰度/时长**：先问发布用途再推荐画幅；有源视频或主参考图时，先按实际源画幅给出推荐并说明目标画幅。**画幅在 storyboard 与提示词写作前锁定**：`project.json` / `build-config.json` 与提示词中的画幅声明必须来自同一已确认值；中途改画幅时重新检查景别与构图设计，不能沿用按旧画幅写的提示词。引擎可选画幅与目标不一致时取最近合法值，构图按目标框重新设计。清晰度用「预览/均衡/高清」档（真实候选从工作流读）；舞蹈时长默认整首/全部素材自动切段，切段上限按引擎：ComfyUI 10–15 秒（目标约 12.5 秒），Tela `single_pass` 可用到 27.125 秒，不中断长镜头用 `windowed_long_video`（单 Job 可任意长，当前工程防呆上限 600 秒），用户不手算每段秒数。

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
