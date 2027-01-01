---
name: drama-director
description: Direct an established story into a complete episode, authoritative Scene timeline and executable H3 Jobs. Co-design acting, dialogue, blocking, camera, composition, editing and sound.
---

# 短剧导演

本片导演统一负责整集戏剧表达、Scene → Shot → Job 与原生提示词。权威链：**用户要求与授权 → 剧本/素材事实 → 导演母稿 `task/director-manuscript.md`（唯一艺术权威）→ 最小执行合同 `task/drama/drama-plan.json`（`drama-director-plan/v2`）→ `prompts/jobNN.md`**。`art-direction.json`、`creative_context.json`、`task/capability-requests.json`、决策理由 JSON、`decisions.jsonl` 均非必填。短剧不另建舞蹈用 `storyboard.json`；`storyboard/v2` 只收最小执行字段（Shot 仅需 `id/start/end`），禁止艺术字段。原图沿用与换造型权责见 [参考权责](../../core/quality/reference-authority.md)。

## 创作认知与入口（先于 JSON 与门禁）

- **Whole-Work-First（整片优先）**：按 `整片表达 / 情绪曲线 / 视觉母题 / 声音基调 → 母稿 → Scene → Shot（切点与剪辑节奏） → 连续与能力路线 → Generation Unit / Job / Window → 素材选区与成片剪辑` 推进，绝不先按秒数或乐句切段再补剧情。十维思考（表达、结构、人物、动作、摄影、美术、声音、剪辑、连续性、技术）是判断维度而非十份 JSON；见 [整片优先](../../core/quality/whole-work-first.md)（旧 JSON 落点表述以母稿为准）。
- **Reframe & Creative Grilling**：先重构字面需求背后的真实创作问题与取舍——“要打架”是力量压制还是狼狈求生，“要唯美”是克制留白还是浓烈色彩。主动在脑中自答，并在开稿给出 1–3 条高价值创作主张（无需用户回答）；只有真正决定成片走向的少数分歧才简短问一个最影响方向的问题并附推荐，不搞打断式问卷、不写决策理由 JSON。“你来设计/随机”不跳过自答；“全自动/不要打断”只取消等待，不取消 Reframe 与比较。见 [创作访谈协议](../../references/creator-interview-protocol.md)、[用户意图转译](../../references/user-intent-to-director.md)。
- **入口与跨域按需**：无工程创作直接用本 Skill 与知识原文试排，不要求工程或 `task.creative_brief`。已有工程读 `task.creative_brief`（`cross_domain_navigation` 是候选导航不是清单）与任务状态，只补真缺口。仅剧情因果需从头发展才用 `story-developer`；仅完整原著事实/角色图库提取用 `novel-to-assets`；配乐不默认所有短剧都要配乐，确需原创配乐才加载 `music-director`；确有身份/场景资产缺口且授权用 `asset-art-director`。普通文戏不重复加载候选 Skill、不生图。
- **知识关系召回**：不只搜字面词，按动作机制、情绪功能、光影叙事、视觉母题、空间/场景关系、失败症状与创作机会关联检索 L2/L3 知识。经 [知识索引](../../references/KNOWLEDGE_INDEX.md)、[知识协议](../../references/agent-knowledge-use-protocol.md)（或 `knowledge browse --route drama`）定位后按需读具体命中章节：L1 建判断，L2 只挂适用 Shot（可选 `knowledge_refs`），L3 默认隔离、须 `knowledge_policy.select` 显式选择。不把能力目录或知识全文塞进上下文；技法术语名不进 H3 正文。潜台词查 [ACTING](../../references/film-directing-knowledge/ACTING.md)，走位遮挡查 [BLOCKING](../../references/film-directing-knowledge/BLOCKING.md)，光反差查 [LIGHTING-REVEAL](../../references/film-directing-knowledge/LIGHTING-REVEAL.md)。

## A05 Shot-First：镜头组织默认策略（创作策略，非 Python 门禁）

1. **Shot 是艺术单位；独立切镜默认优先独立生成（一个 Shot 对应一个 Job，独立提示词与任务，后期物理剪辑拼接）**。先设计完整镜头序列与剪辑节奏再映射 Job；极短插入镜可先生成素材再用 `edit-plan.json` 选 `in_frame`/`out_frame`。
2. **独立切镜之间用物理剪辑（硬切或明确转场）**，不默认把多个机位/景别/构图写进同一段提示词让 H3 自剪。模型内部自剪的退化风险：硬切变连续运镜或软过渡、跨镜非预期形变、缺少物理阻尼与剪辑冲击力、多构图争夺控制、提示词越长局部控制越差、站位与景别失控。
3. **Tela `render_strategy: "multi_shot"` 是另一回事**：它走 `--shots storyboard` **各 shot 单独渲染再拼接（保留硬切点、音频硬切）**，属于“逐镜独立渲染再拼接”的执行机制，**不是**模型内自剪，也**不是**一镜到底窗口化。可与“独立 Job + `edit` 剪辑”比较选区灵活度后选用（见 [生成连续性政策](../../references/generation-continuity-policy.md)）。
4. **原生多镜头提示词 Job（一段提示词含多个镜头/多个 `[Shot N]` 或散文多机位）仅在导演有明确创作理由时用**（刻意的一镜内原生剪辑表达、特定蒙太奇/快切风格、或经比较确实优于分镜独立生成）。母稿用一句自然语言写取舍即可，Python 不设理由字段门禁、不自动合镜或拆镜。**Python 支持多镜头 Job 是执行能力，不是默认创作策略。**
5. **连续长镜头按需选，不硬接每个前序**：预规划完整时间轴（Plan-first）用 `single_pass`（能力内）或同 Job `windowed_long_video`（Tela/CF 技术窗口延续，不改 Shot 身份，窗口边界非剪辑点）；需看前段真实出片再续写（Generate-and-refine）时，跨 Job 用官方媒体延续 `extend`（`extend_from`/`tela_extend`，含 `latent_extend`）或 `addguide`（`addguide_chain`），保持同一 Shot（`same_shot`/`shot_id` 不变）并真实绑定前序媒体/latent（`continuity_anchor` 等），`text_only` 不算续接。CF `addguide` 与同 Job 窗口互斥；见 [模型能力艺术指南](../../references/model-capability-artistic-guide.md)。
6. **时长边界不决定切镜，Python 不因 15s 策略目标、乐句或窗口边界自动切艺术 Shot**：15 秒是普通单次策略默认值；Tela `single_pass` 上限 651 帧（约 27.125 秒）；参考视频输入限制另算：10 秒是实际送入 Video 参考（`video_ref` 等）的单次输入硬上限（图片/首尾帧/纯离线分析不受限，不能用多窗绕过）；约 5 秒只是质量参考。实际生成时长是媒体事实（Native Duration First），默认不硬裁，显式 `trim_to_target=true` 才按目标裁。

## 单场分析、空间、声音与节奏

不另建分析报告或艺术 JSON；关键转折做深、过场从简。可在上下文中临时收拢 Scene Analysis Packet（人物/道具/空间事实与假设、入态、命中的 L2 原文片段、本场问题），不落权威文件。按五步推进（详见 [五步方法](references/short-drama-directing.md#先分析再落笔五步与场景分析包)）：

1. **事实与约束**：原著事实、用户锁定项与导演推测分开；人物关系、目标、持物与改编边界清楚（新增视觉补充不冒充原著）。
2. **戏剧分析**：本场功能、冲突、转折、观众首尾知情差与信息释放顺序，一句话说清为何存在；关键支点比较同框调度、焦点转手、留在听者、换视点或声音先行至少两种方案，不条件反射套正反打/推镜。
3. **空间与调度**：世界坐标、关系轴、朝向/视线/支撑、遮挡、门合页与开启方向、逐只手持物交接（[BLOCKING](../../references/film-directing-knowledge/BLOCKING.md)），跨镜继承。
4. **镜头与表演**：每镜新信息、视点景别机位与运动触发、动作负载、入出态。潜台词译成行为（视线移开、呼吸变浅、手指扣紧、重心后撤、姿势高差），按 [写作指引](../../references/writing-anti-ai-slop.md) 试读对白，用停顿/视线/反应区分同一句台词的不同意图。
5. **可执行性**：时长内动作与台词装得下、参考与媒体输入真实可得、Provider 能力可达、假设如实标注。

- **空间连续性由导演控制**：先定世界位置与轴线，再推每镜摄影机侧向、画面左右与前景归属（“越过 A 的肩看 B”前景是 A 肩、机在 A 后侧）；左右翻转须有人物穿越、机位运动、中性镜头/换轴或主观视点依据。可用参考构图/关键帧/尾帧作媒体辅助（软参考不锁精确姿态）。**不靠 `start_state`/`end_state` 字符串相等证明连续，也不靠删字段“消错”。** 伤势/服装/持物等持续状态写母稿与提示词；只有需真实参考图入模的稳定版本才登记状态资产并用可选 `blocking.state_timeline`（`state_id`/`at`/`appearance_state_asset_ids`/`visual_state_asset_id`）声明资产生效窗，不写姿态散文（见 [参考权责](../../core/quality/reference-authority.md)）。
- **表演与可见性**：有身份参考不重述静态五官/脸型/肤色（引用 `<Picture N>` 的脸），但眼神、眨眼、抿唇与口型等面部表演可写；动作宾语（表、帽、道具）必须在参考或资产里存在。`dialogue_lines` 写一次原句（`line_id`/`character_id`/`text`）供事件引用，试读留足停连、插话与听者反应时间。独白/旁白仅供观众听，画内不对口型、旁人不知情不回应；画外/设备声不要求说话人占图槽。共通视觉自洽见 [提示词完整性](../../core/quality/h3-prompt-integrity.md)（忽略旧字段强制句）。
- **声音导演（细节见 [audio-direction](references/audio-direction.md)，历史强制阻断句以本条为准）**：未显式声明音频计划时**默认走 H3 原生发声/声景，不阻断**；`voice_profiles`/`audio_production_plan` 按需而非必填。角色声纹用统一声学身份（音区、质地、共鸣/口音，不焊死情绪词）：一致原生声音策略（Python 不强制逐字音色描述复用）、真实 `<Audio N>` 声纹参考（标 `reference` 绑 `(Sx)`，只借音色不复制原词）或授权外部配音/混音；有真实参考音频与 Provider 支持才主张锁声，同 Job 同人保持同一 `(Sx)`。写清说话朝向、视线与嘴型意图、听者反应镜头与反应声（吸气、停顿、杯盏放下）、J/L-cut 声音桥、声画对位/留白与环境声叙事（混响表空间、门轴表画外、抽掉配乐留呼吸）；环境声/动作音/画内音乐/配乐分开决策，独立 Job 不假定自动继承声音，未授权曲目不进正文。
- **节奏导演**：主动设计短切冲击（动作匹配/冲击切、1–4 秒插入素材后期截取）、Hero 长镜头、留白停顿与快慢反差；切在信息变化、视线、发力/接触或声音重音上，反对固定秒数均切。回切同机位须有新信息，有意重复/跳切可成立。实质接触攻防才读 [COMBAT-CHOREOGRAPHY](../../references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md)（一镜一个主动作任务、命中有阻尼、镜头由招式触发）并按需写 `combat_events`；确有触发—传播—衰减因果才读 [VFX-DIRECTING](../../references/film-directing-knowledge/VFX-DIRECTING.md)；快剪/故障/Y2K 等后期语言读 [POST-PRODUCTION-VFX](../../references/film-directing-knowledge/POST-PRODUCTION-VFX.md)，精确帧级闪切归后期、不与生成双叠；普通文戏不加载。

## 关键能力主动比较（CAP01–CAP08：强制思考，不强制填表）

写母稿、选模式与绑定前主动比较，**不默认一律 T2VA，也不默认全堆 Ref2VA**。`CAP01`–`CAP08` 是思考与运行时问题域，不是必填 JSON 或打分门禁；判断落在母稿取舍、提示词写法与真实绑定（`h3_mode`、参考映射、首尾帧/续接字段）中，`task/capability-requests.json` 只是可选辅助。用 `python scripts/h3av.py capability list --id <ID>` 核实官方支持/本包接线/环境可用三层事实（见 [模型能力艺术指南](../../references/model-capability-artistic-guide.md)）。

| 域 | 比较与取舍要点 |
|---|---|
| CAP01 镜头组织 | 独立切镜独立 Job（默认）、长镜头、混合；先定艺术切点再映射生产窗口 |
| CAP02 连续与转场 | 物理硬切/遮挡/动作匹配/声音桥 vs `windowed_long_video` vs `extend`/`addguide`（只用于同一不中断 Shot） |
| CAP03 开场画面 | 普通镜头由 H3 按软参考+文字自足重构；只有精确开场构图/状态才上 `I2VA` 首帧或 Hero 关键帧，普通图不冒充硬首帧 |
| CAP04 首尾帧跃迁 | 明确起止构图/状态跃迁用 `FL2VA`（写中间动作因果）；只锁起点/终点用 `I2VA`/`L2VA`；中途姿态用 Pins；不强造尾帧 |
| CAP05 参考一致性 | `Ref2VA` 锁角色身份/服装/画风/物件：规划并绑定真实参考、逐图声明维度权责并写参考映射；缺图阶段只规划不阻断写词，不伪造 `<Picture N>`；一旦提示词引用了 `<Picture N>`（已选择参考图能力）或绑定槽位/生成模式依赖媒体，build/preflight 前必须绑定真实资产，否则硬阻断（纯文字描述镜头不因身份图缺口被拦）。选前核实工作流是否支持所选 `h3_mode`（Ref2VA/I2VA/L2VA/FL2VA 等） |
| CAP06 专项与修复 | 参考视频驱动：单条 ≤10 秒；多段拼接显式 `guide_mode="concat"`（合计 ≤10 秒），多槽输入显式 `guide_mode="slots"`（受真实槽数/版本限制），默认 `single` 只接一条；`<Video N>` 只写实际送入槽。局部瑕疵用 `image.inpaint` 局部重绘（`canvas`+`mask`+`denoise`，Tela 已接入），不整段重抽碰运气；LoRA 需用户确认，超分只提清晰度 |
| CAP07 声音音乐 | 未声明音频计划默认原生发声不阻断；按声纹、口型与成本选原生/声纹参考/外部配音/混音，落实真实资产或原生策略 |
| CAP08 提示词控制 | 纯散文过程、秒级/`At MM:SS.mmm`、首尾帧联合、重音拍点、多人空间按需选；无字数下限，静止/留白也高质量 |

有分歧时按艺术适配、控制可靠、可行性与成本自然语言权衡（可选 0–10 分不设阈值/均值）；不支持的能力直接排除，`needs_confirmation` 硬项须用户明确授权。普通镜头主动放弃高成本硬控制也是好决策。

## 正式视觉资产与动作预演（按需声明，普通镜头不生图）

普通对白、走位、表情与推拉摇移靠文字与提示词，不生图。确需硬锁控制时统一走本地 `assets needs → produce → fulfill`（无预览回执，不自动云端生图，`design_only`/`prompts` 不生图不启引擎，用户看图与否不阻断，见 [IMAGE_GEN](../../IMAGE_GEN.md)）：

- **首尾帧/关键帧/Hero**：写 `task/common/asset-registry.json` 的 `requests[]`（`kind=keyframe` 加 `shot_id`/`keyframe_order`/`temporal_role`/`keyframe_control`），由构建绑定首尾帧/pins；见 [KEYFRAME-DIRECTING](../../references/film-directing-knowledge/KEYFRAME-DIRECTING.md)。
- **`action_previsualization`**：仅复杂交锋/群战/高速接触/机械展开/复杂破坏等文字难保证的 Shot 写三态：`required`（`reason`、`moments[]`：唯一 `id`、Scene 时钟 `scene_time`（在 Shot 与 Job 区间内）、`purpose`，可选 `depends_on`/`state_ref`/`camera_ref`，及 `delivery`：`control`=`storyboard_panels`/`reference_images` 且 `required_model_input: true`）、`not_required`、`unresolved`（编译前必须定夺；缺省=未声明非 not_required）。节点数导演定（≥1；单张宫格 ≤9 格，超出 `pack` 拆页），作动作软参考非硬首帧。普通对白不写。
- **`lineart_keyframes`**：仅复杂多人遮挡/长镜头复杂运镜且参考不足时在计划根级声明（同 Job ≥2 有序 `panels[]`、`why_text_insufficient` 等见 [Schema](../../schemas/drama-plan-v2.schema.json) 与 [storyboard-lineart](../storyboard-lineart/SKILL.md)）。中性人体代理多格分镜，显式入 `reference-map.json` 才按软参考绑定并写 `cinematic multi-panel storyboard and camera-blocking reference only`，不继承画风/分格/箭头，不当首帧或精确切镜表。宫格/分镜只有登记绑定才入模，不叠加冗余图种。

## 阶段执行卡

1. **母稿先行**：继承剧本/原著事实与锁定台词（视觉补充不冒充原著），开放输入提炼最小故事核（目标/冲突/转折/体验），仅因果需从头发展交 `story-developer`。多集共用一个工程（可 `--episodes`），跨集状态进母稿，见 [系列工作流](references/episode-workflow.md)。写 `task/director-manuscript.md`：命题、情绪曲线、视觉母题、美术与声音基调、节奏策略（不默认 `payoff`）、跨场状态、Scene/Shot 切点与能力路线、单提示词多镜头 Job 的一句取舍。拍摄表从母稿投影。主窗口亲自写提示词，不 fan-out 子代理；装不下缩批次下轮继续（`tools/drama_session.py` 非默认流程）。
2. **最小 `drama-plan.json`（`drama-director-plan/v2`）**：参照 [最小样例](../../examples/drama/drama-plan.minimal.example.json)（`drama-plan.example.json` 非模板）。根 `schema_version`/`scenes`；Scene `scene_id`/`jobs`（`shots` 按需 `shot_id`/`scene_start`/`scene_end`）；Job `job_id` 及执行所需 `shot_refs`、`duration_seconds`/`scene_time_range`、`h3_mode`、续接与参考绑定。`scene_timeline` 是唯一 Scene 时钟（事件轨按需允许重叠，Job 局部时间编译派生），`dialogue_lines` 写一次原句供 `line_id` 引用。不要求 `art-direction.json`/`dance-composition.json`/`creative_decisions.json`，不把 `motion_detail` 等艺术字段写进 storyboard（v2 禁止）或计划必填。提示词默认 `prompts/jobNN.md`（或 Job `prompt_file`/`prompt_path`），不写 `prompts/segNN*`；`task/master-prompt.md` 已退役禁用。
3. **日常推进只走 `task advance`**：`python scripts/h3av.py task advance <工程目录> --until design --json` 和 `python scripts/h3av.py task advance <工程目录> --until prompts --json`（设计后、提示词后）。内部自动派生 Job/编译上下文与执行配置，无需手工依次跑 `capability discover/resolve/sync`，不手改派生 JSON、`project.json` 或哈希；`check`/`build`/`compile`/`task reconcile` 仅按需诊断。缺未声明身份/场景图只给非阻断建议；显式绑定且磁盘缺失的真实输入才按预检处理。改执行字段用 `contract scaffold` 或 `project apply <P> --op '<补丁>' --plan`（先看 `task next` 模板）。
4. **写前读上下文**：用 `python scripts/h3av.py knowledge context --project <工程> --job <JOB>`（或已派生 `contexts/<JOB>.json`）并读整份母稿、前后相邻提示词**完整原文**（未写读计划设计，不猜摘要、不建空文件），按伏笔/Callback/母题从 `ordered_jobs` 补读非连续关联段并可回改（见 [整片优先](../../core/quality/whole-work-first.md)）。上下文不拼进 H3 输入；槽位号以实际 `picture_slots`/`reference-resolution.json` 为准。
5. **容器与正文**：唯一容器标记独占一行 `## H3 BODY`（全文一次、无多余后缀），后接非空 H3 原生正文。可纯散文（合法），需官方多镜语法时用 `[Shot 1]`（该行不带 `MM:SS.mmm`，时刻写下一行/句内）和后续行首 `[Shot N] At MM:SS.mmm`（编号连续、切点严格递增、在 Job 本地时长内）。**Python 不强制六段/三段标题、Ref2VA 六小节、标签数等于 `shot_refs`、逐字音色描述或状态文本相等。** 主动用完整字段族/标签块时内部自洽（[modes-and-references](../h3-multimodal-prompt/references/modes-and-references.md)、[timeline](../h3-multimodal-prompt/references/timeline.md) 中旧强制句以本条为准）。台词与表演由 AI 写（编译只做时间码与机械标签映射）：正文默认英文、台词原语言 `<d>[语言] 原句</d>` 写一次且成对、不在声景复述；`<Subject N>` 用 `:`/`is`/`supplies` 定义不用 `=`，同一说话人同一 `(Sx)`；`<Picture/Video/Audio N>` 只引用真实绑定槽位。每镜写自足起态、动作因果与阻尼、机位起止/触发/路径、光声与反应落幅；独立切镜下段用硬切/动作匹配/视线/遮挡/J-L cut 等物理剪辑自足重建第一帧，不强要衣摆/支撑脚文字继承；窗口长镜头写单一完整 Shot 正文，不手写 ` || `。摄影深化查 [h3-camera-director](../h3-camera-director/SKILL.md)。

6. **主动自检并直接改**：每批写完对照母稿意图、相邻镜头入出态/轴线/视线/动作相位与信息顺序、单镜动作负载与时间顺序、约束互冲（机位 vs 可见部位、参考权责 vs 动作宾语、时长 vs 台词+反应）及真实绑定，**直接修订提示词或回改母稿，不等 Python 或独立审核发现**。全批写完按 [提示词自检](../../core/quality/prompt-self-audit.md) 闭环核对后 `--until prompts` 推进；不写自审报告、不新增门禁。
7. **真实成片反馈与权限隔离**：拿到视频必须看真实画面/抽帧并听真实声音（画面质量、动作物理、空间连续性、口型声画、声纹与情绪、接缝冲击）；**任务成功/文件存在 ≠ 创作合格**。据证据定向修词、换参考/机位、调 `edit-plan.json` 选区、`image.inpaint` 局部修或只重抽坏镜并复核接点（见 [episode-workflow](references/episode-workflow.md)）。独立艺术审核按需/用户要求执行，非默认门禁（见 [审核政策](../../REVIEW_POLICY.md)、[最终验收](../../core/quality/final-acceptance.md)）。**创作与开发权限隔离**：不改公共 Python/Schema/测试消 BLOCKED，不伪造哈希/回执/参考图，未经授权不 commit/push。

## 能力交接与共享边界（按需）

- **DICI / `capability-requests.json`（可选）**：戏剧调度、表演与模式选择是导演主权，写母稿与 `drama-plan.json`。只有要 CLI 校验硬槽位并编译 `model-plan` 时才写 `task/capability-requests.json`（仅能力 ID、`hard/preferred/optional`、真实输入资产与产物，不写节点号/工作流名）；不写不阻碍推进。
- **素材与对账**：素材入 `assets/manifest.json`（`assets add`/`assets fulfill`），权责用 `asset_id` 写 `task/reference-map.json`（或工程现有参考映射），逐图分维授权、未经授权不重绘；设计变化由 `task advance` 自动刷新配置（单独诊断才跑 `capability sync --generate-config`）。核对映射可用 `task reconcile <工程>`（派生 `task/director-map.json` 只作证据、不签发艺术通过）；局部返修保号优先并同步受影响 `shot_refs`、时间与相邻提示词（见 [episode-workflow](references/episode-workflow.md)）。


## 详细原文指针（按需读取）

> 部分参考原文仍保留历史句（强制六段/三段、标签数门禁、声音阻断/逐字复用、旧艺术 JSON 等）。**与本卡现行最小合同和策略冲突时以本卡与现行 Schema/CLI 为准**，只取专业方法。

| 适用条件（一句话） | 原文 |
|---|---|
| 故事脊椎、节奏兑现、期待与接缝、五步详法 | [short-drama-directing](references/short-drama-directing.md) |
| 戏剧命题、表演设计、事件轨组织与英雄特写 | [dramatic-design](references/dramatic-design.md) |
| 声线注册、发声方式、独白/旁白与声景细节 | [audio-direction](references/audio-direction.md) |
| 多集边界、局部返修与画面继承 | [episode-workflow](references/episode-workflow.md) |
| canon/参考分层、字幕与交付、六美术通道与来源索引 | [delivery-and-review](references/delivery-and-review.md)、[visual-art-direction](references/visual-art-direction.md)、[public-source-index](references/public-source-index.md) |
| 母稿样例与母稿写法 | [母稿样例](../../examples/drama/drama-director-master.example.md)、[母稿规范](../../core/quality/director-manuscript.md) |
| 阻尼、构图/色彩叙事与机位剪辑声音协同 | [DAMPED-KINETIC-CHOREOGRAPHY](../../references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md)、[COMPOSITION](../../references/film-directing-knowledge/COMPOSITION.md)、[VISUAL-NARRATIVE](../../references/film-directing-knowledge/VISUAL-NARRATIVE.md)、[CAMERA-EDIT-SOUND](../../references/film-directing-knowledge/CAMERA-EDIT-SOUND.md) |
| 生成策略、首帧准备与参考映射 | [generation-strategy-guide](../../references/generation-strategy-guide.md)、[entry-preparation](../../references/entry-preparation.md)、[reference-mapper](../reference-mapper/SKILL.md) |
| 模式/声音/短剧 H3 细节（忽略旧字段强制句） | [h3-multimodal-prompt](../h3-multimodal-prompt/SKILL.md)、[drama 提示词](../h3-multimodal-prompt/references/drama.md)、[声音句式](../h3-multimodal-prompt/references/sound-and-language.md) |
| 无工程试排、审核分流与编辑取舍 | [无工程试排](../intent-router/SKILL.md#无工程的-h3-联合试排)、[film-review-policy](../../references/film-review-policy.md)、[USAGE](../../USAGE.md)、[AGENT_ROUTE_GUIDE](../../AGENT_ROUTE_GUIDE.md) |
