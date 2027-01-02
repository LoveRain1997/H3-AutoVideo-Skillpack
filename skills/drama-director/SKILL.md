---
name: drama-director
description: Direct an established story into a complete episode, authoritative Scene timeline and executable H3 Jobs. Co-design acting, dialogue, blocking, camera, composition, editing and sound.
---

# 短剧导演

本片导演统一负责整集戏剧表达、Scene → Shot → Job 与原生提示词。权威链：**用户要求与授权 → 剧本/素材事实 → 导演母稿 `task/director-manuscript.md`（唯一艺术权威）→ 最小执行合同 `task/drama/drama-plan.json`（`drama-director-plan/v2`）→ `prompts/jobNN.md`**。`creative_context.json`、`task/capability-requests.json`、决策理由 JSON、`decisions.jsonl` 均非必填。短剧不另建舞蹈用 `storyboard.json`；`storyboard/v2` 只收最小执行字段（Shot 仅需 `id/start/end`），禁止艺术字段。原图沿用与换造型权责见 [参考权责](../../core/quality/reference-authority.md)。

## 创作认知与入口（先于 JSON 与门禁）

- **Whole-Work-First（整片优先）**：按 `整片表达 / 情绪曲线 / 视觉母题 / 声音基调 → 母稿 → Scene → Shot（切点与剪辑节奏）→ 连续与能力路线 → Generation Unit / Job / Window → 素材选区与成片剪辑` 推进，绝不先按秒数或乐句切段再补剧情。十维（表达、结构、人物、动作、摄影、美术、声音、剪辑、连续性、技术）是判断维度而非十份 JSON；见 [整片优先](../../core/quality/whole-work-first.md)。
- **Reframe & Creative Grilling**：先重构字面需求背后的真实创作问题与取舍——“要打架”是力量压制还是狼狈求生，“要唯美”是克制留白还是浓烈色彩。主动脑内自答，并在开稿给出 1–3 条高价值创作主张（无需用户回答）；只有真正决定成片走向的分歧才简短问 1 个最影响方向的问题并附推荐，不写决策理由 JSON。“你来设计/随机”不跳过自答；“全自动/不要打断”只取消等待。见 [创作访谈协议](../../references/creator-interview-protocol.md)、[用户意图转译](../../references/user-intent-to-director.md)。
- **入口与跨域按需**：无工程创作直接用本 Skill 与知识原文试排，不要求工程或 `task.creative_brief`。已有工程读 `task.creative_brief`（`--section capabilities`，`cross_domain_navigation` 是候选导航不是清单）与任务状态，只补真缺口。仅剧情因果需从头发展才用 `story-developer`；仅完整原著事实/角色图库提取用 `novel-to-assets`；配乐不默认所有短剧都要配乐，确需原创配乐才加载 `music-director`；确有身份/场景资产缺口且授权用 `asset-art-director`。普通文戏不重复加载候选 Skill、不生图。
- **知识关系召回**：按动作机制、情绪功能、光影叙事、视觉母题、空间关系、失败症状与创作机会关联检索 L2/L3 知识；经 [知识索引](../../references/KNOWLEDGE_INDEX.md)、[知识协议](../../references/agent-knowledge-use-protocol.md) 或 `knowledge browse --route drama` 定位后按需读具体命中章节：L1 建判断，L2 只挂适用 Shot（可选 `knowledge_refs`），L3 默认隔离、须 `knowledge_policy.select` 显式选择。潜台词查 [ACTING](../../references/film-directing-knowledge/ACTING.md)，走位遮挡查 [BLOCKING](../../references/film-directing-knowledge/BLOCKING.md)，光反差查 [LIGHTING-REVEAL](../../references/film-directing-knowledge/LIGHTING-REVEAL.md)。想不出怎么设计时先读 [生成式导演思维](../../references/film-directing-knowledge/GENERATIVE-DIRECTING.md) §01/§03 找戏眼与方向；具体方法查各领域文件：表演与反预期 `ACTING.md §8`、地位与利益博弈 `BLOCKING.md §7`、情绪气场构图 `COMPOSITION.md §7`、观众可读/信息差/匹配剪辑 `VISUAL-NARRATIVE.md §9–10`、节奏与悬念 `CAMERA-EDIT-SOUND.md §10`；纯 2D 动画读 `ANIME-2D-DIRECTING.md`；写实质感或角色真人化被写成堆砌毛孔、锐化、颗粒时读 `REALISM-DIRECTING.md`。

## A05 Shot-First：镜头组织默认策略（创作策略，非 Python 门禁）

1. **Shot 是艺术单位；独立切镜默认优先独立生成**（一个 Shot 对应一个 Job、独立提示词与任务，后期物理剪辑拼接）；先设计完整镜头序列与剪辑节奏再映射 Job。极短插入镜可先生成素材再用 `edit-plan.json` 选 `in_frame`/`out_frame`。
2. **独立切镜之间用物理剪辑（硬切或明确转场）**，不默认把多个机位/景别/构图写进同一段提示词让 H3 自剪（内部自剪会退化成软过渡、形变、缺阻尼与构图争夺）。
3. **Tela `render_strategy: "multi_shot"` 是另一回事**：走 `--shots storyboard` 各 shot 单独渲染再拼接（保留硬切点、音频硬切），属于逐镜独立渲染，不是模型内自剪，也不是一镜到底窗口化；可与独立 Job + `edit` 比较选区灵活度后选用。
4. **原生多镜头 Job 仅在导演有明确创作理由时用**（刻意的一镜内原生剪辑、特定蒙太奇/快切，或经比较确实优于分镜独立生成）；母稿一句自然语言写取舍即可，Python 不设理由字段门禁、不自动合镜或拆镜。
5. **连续长镜头按需选，不硬接每个前序**：预规划完整时间轴用 `single_pass`（能力内）或同 Job `windowed_long_video`（技术窗口延续，不改 Shot 身份，窗口边界非剪辑点）；需看前段真实出片再续写时，跨 Job 用官方媒体延续 `extend` 或 `addguide`（保持同一 Shot，真实绑定前序媒体/latent，`text_only` 不算续接）；CF `addguide` 与同 Job 窗口互斥。
6. **时长边界不决定切镜**：15 秒是普通单次策略默认值；Tela `single_pass` 上限 651 帧（约 27.125 秒）；10 秒是实际送入 Video 参考单次输入硬上限；约 5 秒是质量参考。实际生成时长是媒体事实，默认不硬裁，显式 `trim_to_target=true` 才按目标裁。不得由 Python 因策略目标或窗口边界自动切艺术 Shot。

## 单场分析、空间、声音与节奏

不另建分析报告或艺术 JSON；关键转折做深、过场从简。可在上下文临时收拢 Scene Analysis Packet（事实/假设、入态、命中的 L2 原文片段、本场问题），不落权威文件。按五步推进（详见 [五步方法](references/short-drama-directing.md#先分析再落笔五步与场景分析包)）：

1. **事实与约束**：原著事实、用户锁定项与导演推测分开；人物关系、目标、持物与改编边界清楚。
2. **戏剧分析**：本场功能、冲突、转折、观众首尾知情差与信息释放顺序，一句话说清为何存在；关键支点比较同框调度、焦点转手、留在听者、换视点或声音先行至少两种方案，不条件反射套正反打/推镜。
3. **空间与调度**：世界坐标、关系轴、朝向/视线/支撑、遮挡、门合页方向、逐只手持物交接；跨镜继承（[BLOCKING](../../references/film-directing-knowledge/BLOCKING.md)）。
4. **镜头与表演**：每镜新信息、视点景别机位与运动触发、动作负载、入出态。潜台词译成行为（视线移开、呼吸变浅、手指扣紧、重心后撤），按 [写作指引](../../references/writing-anti-ai-slop.md) 试读对白，用停顿/视线/反应区分意图。
5. **可执行性**：时长内动作与台词装得下、参考与媒体输入真实可得、Provider 能力可达、假设如实标注。

- **空间连续性由导演控制**：先定世界位置与轴线，再推每镜摄影机侧向、画面左右与前景归属；“越过 A 的肩看 B”前景是 A 肩、机在 A 后侧。左右翻转须有人物穿越、机位运动、中性镜头/换轴或主观视点依据。不靠 `start_state`/`end_state` 字符串相等证明连续，也不靠删字段“消错”；伤势/服装/持物写母稿与提示词，只有需真实参考图入模的稳定版本才登记状态资产并用可选 `blocking.state_timeline` 声明生效窗。
- **表演与可见性**：有身份参考不重述静态五官/脸型/肤色（引用 `<Picture N>` 的脸），但眼神、眨眼、抿唇与口型等面部表演可写；动作宾语（表、帽、道具）必须在参考或资产里存在。`dialogue_lines` 写一次原句供事件引用，试读留足停连、插话与听者反应时间。独白/旁白仅供观众听，画内不对口型、旁人不知情不回应；画外/设备声不要求说话人占图槽。共通视觉自洽见 [提示词完整性](../../core/quality/h3-prompt-integrity.md)。
- **声音导演（细节见 [audio-direction](references/audio-direction.md)）**：未显式声明音频计划时默认走 H3 原生发声/声景，不阻断；`voice_profiles`/`audio_production_plan` 按需而非必填。角色声纹用统一声学身份（音区、质地、共鸣/口音，不焊死情绪词）：一致原生声音策略、真实 `<Audio N>` 声纹参考（标 `reference` 绑 `(Sx)`，只借音色不复制原词）或授权外部配音/混音；有真实参考音频与 Provider 支持才主张锁声，同 Job 同人保持同一 `(Sx)`。写清说话朝向、视线与嘴型意图、听者反应镜头与反应声、J/L-cut 声音桥、声画对位/留白与环境声叙事；环境声/动作音/画内音乐/配乐分开决策，独立 Job 不假定自动继承声音，未授权曲目不进正文。
- **节奏导演**：主动设计短切冲击（动作匹配/冲击切、1–4 秒插入素材后期截取）、Hero 长镜头、留白停顿与快慢反差；切在信息变化、视线、发力/接触或声音重音上，反对固定秒数均切。回切同机位须有新信息，有意重复/跳切可成立。实质接触攻防才读 [COMBAT-CHOREOGRAPHY](../../references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md) 并按需写 `combat_events`；确有触发—传播—衰减因果才读 [VFX-DIRECTING](../../references/film-directing-knowledge/VFX-DIRECTING.md)；快剪/故障/Y2K 等后期语言读 [POST-PRODUCTION-VFX](../../references/film-directing-knowledge/POST-PRODUCTION-VFX.md)，精确帧级闪切归后期，普通文戏不加载。
- **短剧动作观（不滥用动作链）**：短剧不是舞蹈或武打，默认靠「人物想做什么、做什么、说什么、怎么反应」的剧本级表演，配合分镜切点、景别、机位运动、视线与表情/反应推进；不写舞蹈拍点动作链或武打六阶段式动作链，不用动作链代替剧本。`combat_events`、`action_previsualization` 动作分解宫格只在**细分剧情**中由导演显式决策：实质武打/近身对抗、舞台或舞蹈表演、特技/威亚/复杂器械、以身体动作过程本身为观看对象的动作奇观；普通文戏、对白、日常持物（端碗、放碗、递杯、开门、坐下）只用剧本级动作描述，不写动作链、不生动作分解宫格。**持物按接触关系写**：手移动时写明道具随手移动，手放下/松开前必须写明道具落到哪个支撑面/交给哪只手、何时松指；不得只写“她放下手”而让碗、杯、手机仍悬空。详见 [短剧导演方法](references/short-drama-directing.md) 与 [BLOCKING](../../references/film-directing-knowledge/BLOCKING.md)。

## 关键能力主动比较（CAP01–CAP08：强制思考，不强制填表）

写母稿、选模式与绑定前主动比较，不默认一律 T2VA，也不默认全堆 Ref2VA。`CAP01`–`CAP08` 是思考与运行时问题域，不是必填 JSON 或打分门禁；判断落在母稿取舍、提示词写法与真实绑定中，`task/capability-requests.json` 只是可选辅助。用 `python scripts/h3av.py capability list --id <ID>` 核实官方支持/本包接线/环境可用三层事实（见 [模型能力艺术指南](../../references/model-capability-artistic-guide.md)）。具体问题用 `task next P --section capabilities` 查看，`--details` 展开专项。

## 正式视觉资产与动作预演（按需声明，普通镜头不生图）

普通对白、走位、表情与推拉摇移靠文字与提示词，不生图。确需硬锁控制时统一走本地 `assets needs → produce → fulfill`（无预览回执，不自动云端生图，`design_only`/`prompts` 不生图不启引擎，见 [IMAGE_GEN](../../IMAGE_GEN.md)）：

- `composition.frame_subjects` 表示可见人物；要角色身份参考时在 Shot 或 Job 声明 `reference_character_ids`；普通入场无需重复填写 `entry_preparation`，详见 [入场准备](../../references/entry-preparation.md)。
- 需要固定起止画面、动作过程或多镜空间调度时，再比较**真实关键帧**、`action_previsualization`（仅细分剧情的复杂动作过程，如武打、舞蹈/舞台、特技、复杂多人肢体接触；普通日常持物/走位不用）与 `lineart_keyframes`（仅文字与参考难表达的复杂调度）。按 [IMAGE_GEN](../../IMAGE_GEN.md) 声明和绑定，分镜不承担身份或首帧权责；普通端碗/放碗/递物靠提示词写清接触与放置关系。

## 阶段执行卡

1. **母稿先行**：继承剧本/原著事实与锁定台词（视觉补充不冒充原著），开放输入提炼最小故事核（目标/冲突/转折/体验），仅因果需从头发展交 `story-developer`。多集共用一个工程（可 `--episodes`），跨集状态进母稿，见 [系列工作流](references/episode-workflow.md)。写 `task/director-manuscript.md`：命题、情绪曲线、视觉母题、美术与声音基调、节奏策略、跨场状态、Scene/Shot 切点与能力路线、单提示词多镜头 Job 的一句取舍。主窗口亲自写提示词，不 fan-out 子代理。
2. **最小 `drama-plan.json`（`drama-director-plan/v2`）**：参照 [最小样例](../../examples/drama/drama-plan.minimal.example.json)。根 `schema_version`/`scenes`；Scene `scene_id`/`jobs`（`shots` 按需 `shot_id`/`scene_start`/`scene_end`）；Job `job_id` 及执行所需 `shot_refs`、`duration_seconds`/`scene_time_range`、`h3_mode`、续接与参考绑定。`scene_timeline` 是唯一 Scene 时钟（事件轨按需允许重叠，Job 局部时间编译派生），`dialogue_lines` 写一次原句供 `line_id` 引用。不另建艺术 JSON 或决策账本，不把 `motion_detail` 等艺术字段写进 storyboard（v2 禁止）或计划必填。提示词默认 `prompts/jobNN.md`（或 Job `prompt_file`/`prompt_path`），不写 `prompts/segNN*`；`task/master-prompt.md` 已退役禁用。逐 Job 渐进创作时也可追加到 `prompts/prompts-master.md`（每 Job 以独占行 `<!-- JOB: <job_id> -->` 开头），全部完成后用 `python scripts/h3av.py task split-prompts <工程>` 切分为声明的独立文件；母文件不是执行提示词。
3. **日常推进只走 `task advance`**：`python scripts/h3av.py task advance <工程目录> --until design --json` 与 `--until prompts --json`；内部自动派生 Job/编译上下文与执行配置，无需手工依次跑 `capability discover/resolve/sync`，不手改派生 JSON、`project.json` 或哈希；`check`/`build`/`compile`/`task reconcile` 按需诊断。缺未声明身份/场景图只给非阻断建议；显式绑定且磁盘缺失的真实输入才按预检处理。改执行字段用 `contract scaffold` 或 `project apply <P> --op '<补丁>' --plan`。
4. **写前读上下文**：取 `knowledge context --project <工程> --job <JOB>`，按[整片优先 · 渐进式创作](../../core/quality/whole-work-first.md)读母稿、`music_facts`（只帮助理解风格、律动、乐句与能量反差；节奏与时间精度由导演设计，见 [mv-directing §2B](../../core/quality/mv-directing.md)）、相邻提示词原文（母文件已完成块优先），参考图首次查看后相同且未变化的图继承视觉认知、不强制每个 Job 重复读取，新增/换绑/修改/冲突或上下文中断时按需重看参考图/关联成片；从 `ordered_jobs` 按需补读非连续关联段。每次只完成并自检当前 Job 再进入下一 Job；上下文不拼进 H3 输入，槽位号以实际 `picture_slots`/`reference-resolution.json` 为准。
5. **容器与正文**：唯一容器标记独占一行 `## H3 BODY`（全文一次），后接非空 H3 原生正文。可纯散文；需官方多镜语法时用 `[Shot 1]`（该行不带 `MM:SS.mmm`）和后续 `[Shot N] At MM:SS.mmm`（编号连续、切点严格递增、在 Job 本地时长内）。Python 不强制六段/三段标题、Ref2VA 六小节、标签数等于 `shot_refs`、逐字音色描述或状态文本相等；主动用完整字段族/标签块时内部自洽。台词与表演由 AI 写（编译只做时间码与机械标签映射）：正文默认英文、台词原语言 `<d>[语言] 原句</d>` 写一次且成对、不在声景复述；`<Subject N>` 用 `:`/`is`/`supplies` 定义不用 `=`，同一说话人同一 `(Sx)`；`<Picture/Video/Audio N>` 只引用真实绑定槽位。每镜写自足起态、人物做什么与动作因果（持物写明接触与落点/交接）、机位起止/触发/路径、光声与反应落幅；阻尼/停驻只在导演明确选择且适合本镜时用，不是每镜必填模板；独立切镜下段用物理剪辑自足重建第一帧，不强要衣摆/支撑脚文字继承；窗口长镜头写单一完整 Shot 正文，不手写 ` || `。摄影深化查 [h3-camera-director](../h3-camera-director/SKILL.md)。
6. **主动自检并直接改**：每写完一个 Job 立即按 [提示词自检](../../core/quality/prompt-self-audit.md)核对母稿意图、相邻镜头入出态/轴线/视线/动作相位、动作负载与约束并直接修正当前正文或回改相邻/母稿，再进入下一 Job；全片完成后做创作闭环核对后 `--until prompts` 推进；不写自审报告、不新增门禁。
7. **真实成片反馈与权限隔离**：拿到视频必须看真实画面/抽帧并听真实声音（画面质量、动作物理、空间连续性、口型声画、声纹与情绪、接缝冲击）；任务成功/文件存在 ≠ 创作合格。据证据定向修词、换参考/机位、调 `edit-plan.json` 选区、`image.inpaint` 局部修或只重抽坏镜并复核接点（见 [episode-workflow](references/episode-workflow.md)）。独立艺术审核按需/用户要求执行，非默认门禁（见 [审核政策](../../REVIEW_POLICY.md)、[最终验收](../../core/quality/final-acceptance.md)）。不改公共 Python/Schema/测试消 BLOCKED，不伪造哈希/回执/参考图，未经授权不 commit/push。

## 能力交接与共享边界（按需）

- **DICI / `capability-requests.json`（可选）**：戏剧调度、表演与模式选择是导演主权，写母稿与 `drama-plan.json`。只有要 CLI 校验硬槽位并编译 `model-plan` 时才写 `task/capability-requests.json`（仅能力 ID、`hard/preferred/optional`、真实输入资产与产物，不写节点号/工作流名）；不写不阻碍推进。
- **素材与对账**：素材入 `assets/manifest.json`，权责用 `asset_id` 写 `task/reference-map.json`，逐图分维授权、未经授权不重绘；设计变化由 `task advance` 自动刷新配置；核对映射可用 `task reconcile <工程>`（派生 `task/director-map.json` 只作证据、不签发艺术通过）；局部返修保号优先并同步受影响 `shot_refs`、时间与相邻提示词。

## 详细原文指针（按需读取）

> 部分参考原文仍保留历史句（强制六段/三段、标签数门禁、声音阻断等）。与本卡现行最小合同和策略冲突时以本卡与现行 Schema/CLI 为准，只取专业方法。

| 适用条件（一句话） | 原文 |
|---|---|
| 故事脊椎、节奏兑现、期待与接缝、五步详法 | [short-drama-directing](references/short-drama-directing.md) |
| 戏剧命题、表演设计、事件轨组织与英雄特写 | [dramatic-design](references/dramatic-design.md) |
| 声线注册、发声方式、独白/旁白与声景细节 | [audio-direction](references/audio-direction.md) |
| 多集边界、局部返修与画面继承 | [episode-workflow](references/episode-workflow.md) |
| canon/参考分层、字幕与交付、六美术通道 | [delivery-and-review](references/delivery-and-review.md)、[visual-art-direction](references/visual-art-direction.md)、[public-source-index](references/public-source-index.md) |
| 母稿样例与规范 | [母稿样例](../../examples/drama/drama-director-master.example.md)、[母稿规范](../../core/quality/director-manuscript.md) |
| 运动语言（可选）、构图/色彩叙事与机位剪辑声音协同 | [DAMPED-KINETIC-CHOREOGRAPHY](../../references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md)、[COMPOSITION](../../references/film-directing-knowledge/COMPOSITION.md)、[VISUAL-NARRATIVE](../../references/film-directing-knowledge/VISUAL-NARRATIVE.md)、[CAMERA-EDIT-SOUND](../../references/film-directing-knowledge/CAMERA-EDIT-SOUND.md) |
| 生成策略、首帧准备与参考映射 | [generation-strategy-guide](../../references/generation-strategy-guide.md)、[entry-preparation](../../references/entry-preparation.md)、[reference-mapper](../reference-mapper/SKILL.md) |
| 模式/声音/短剧 H3 细节 | [h3-multimodal-prompt](../h3-multimodal-prompt/SKILL.md)、[drama 提示词](../h3-multimodal-prompt/references/drama.md)、[声音句式](../h3-multimodal-prompt/references/sound-and-language.md) |
| 无工程试排、审核分流与编辑取舍 | [无工程试排](../intent-router/SKILL.md#无工程的-h3-联合试排)、[film-review-policy](../../references/film-review-policy.md)、[USAGE](../../USAGE.md)、[AGENT_ROUTE_GUIDE](../../AGENT_ROUTE_GUIDE.md) |
