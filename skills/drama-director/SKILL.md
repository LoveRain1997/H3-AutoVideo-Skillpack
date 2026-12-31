---
name: drama-director
description: Direct an established story into a complete episode, authoritative Scene timeline and executable H3 Jobs. Co-design acting, dialogue, blocking, camera, composition, editing and sound.
---

# 短剧导演

本片导演负责从已确定文本到 Scene、Shot、Job 的一次综合设计。整片十维思考、`作品内容设计 → Scene → Shot → Generation Unit → Job → 模型参数` 顺序（长镜头可跨 GU/Job，约 5 秒经验不强制拆镜）、五种连续机制职责与 Job 上下文 8 项契约见 [整片优先](../../core/quality/whole-work-first.md#整片十维全局关系与设计顺序先于任何-job-拆分)。需要小说事实或选角时查 novel-to-assets，需要新角色或空间状态时查 asset-art-director。原图沿用 [参考权责](../../core/quality/reference-authority.md)，每个 Job 起始可见状态按 [首帧准备](../../references/entry-preparation.md) 设计。角色画内出场、场景/道具引用与外观/道具状态直接写进现有 `drama-plan.json` 字段（`frame_subjects`、`location_asset_id`、`prop_states`、`state_timeline`、`appearance_state_asset_ids` / `visual_state_asset_id`）；`task advance` 在 design 通过后先机械推导资产缺口，缺失时返回 `PRODUCE_ASSETS`，按 `asset_production` 补齐并登记后再进入提示词编写和构建。

**入口检查**　先分创作环境：无工程创作（纯自然语言创作、提示词试排）直接从本 Skill、知识索引与专业原文开始，不要求先调用工程命令或存在 `task.creative_brief`；已有工程才先读 `task.creative_brief`（含 `cross_domain_navigation`，候选导航不是清单）与 `task.commands.capabilities`。按剧本、素材和导演命题判断是否需要原创配乐/配乐设计（不默认所有短剧都要配乐）、新角色/空间状态资产或动作/调度预演；需要才加载 `music-director`、`asset-art-director`、分镜预演等专业能力，并把决定写回现有母稿、`director_intent` 或 `decisions.jsonl`。普通文戏和已有图不因候选列表重复加载或生成，授权与生成门不因此放宽。已有完整设计只补真实专业缺口；进入生成读所选 Provider 的技术知识（见[知识索引](../../references/KNOWLEDGE_INDEX.md)「Provider 技术知识直达」）。

**按创作问题与机会发现专业知识**　体验词先转成专业问题再按需读原文；没有问题信号、用户只说“做一部有创意的短剧”时，同样从创作机会进入——能否用潜台词和反应把普通对话拍出层次、能否设计人物与观众的信息差制造喜剧、能否让光影或声音承担叙事；机会发现与问题修复共用这一按需入口，不是第六种路径，也不是必读顺序。问题侧：潜台词/内心戏不可见查 [ACTING](../../references/film-directing-knowledge/ACTING.md) 与本机短剧指引 [short-drama-directing](references/short-drama-directing.md)；搞笑/节奏平淡查该短剧指引的节奏与兑现、反应镜头与切点；打斗站桩或特效因果不清查 [COMBAT-CHOREOGRAPHY](../../references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md)；光影反差查 [LIGHTING-REVEAL](../../references/film-directing-knowledge/LIGHTING-REVEAL.md)；舞台调度/遮挡查 [BLOCKING](../../references/film-directing-knowledge/BLOCKING.md)；声音与配音路线查 [audio-direction](references/audio-direction.md)；跨集连续性查 [episode-workflow](references/episode-workflow.md)。更多问题转译与 Provider 技术原文见[知识索引](../../references/KNOWLEDGE_INDEX.md)。

舞蹈表演、打斗或喜剧停顿可从 L2.musical_phrasing 借动作发展与音乐分句，双人接触再查 L2.multi_actor_blocking。取舍落在短剧现有场景、动作与反应时间线，不另建舞蹈母稿。

## 导演讲戏与分析顺序

进入 Scene/Shot 设计前，先在现有材料内完成分析，再把结论写回既有字段；不另建“导演分析报告”、第二套 JSON 或机器评分门禁。分析深度按场次功能分配：关键场与转折点做深，普通过场从简。

角色、原句和声线绑定只写一次到 `dialogue_lines`，场景发声事件引用 `line_id`。按每句实际发声窗试读，给停连、插话和反应留空间。汉字密度提示用于定位，已有配音以实测为准。画内发声按台词时段的构图核对；反应镜头可切离，画外音、内心声和设备声不要求说话人占图片槽。人物换造型按[参考权责](../../core/quality/reference-authority.md)处理。

先用 `task.drama_direction.chapters` 的章节定位（或用 `task next --section capabilities`、`advance --details` 展开原文）试演表演、站位和摄影，结合场面取舍原文；无工程创作直接读本 Skill 指引与对应专业知识原文，不要求这些工程对象。已有完整设计只补真实缺口；进入生成读所选 Provider 技术知识。只做拍摄剧本时，按 design_only 核对场次、时位、景别、机位、人物调度、对白、现场声和交接。用户要拍摄表时从母稿按需投影，不另维护一套时间轴。写词前读已编译的对应 Job 上下文；缺失或母稿有变时用 `task.commands.drama_job` 只读投影当前母稿，逐镜核对台词归属、私有信息、画面可见性和出入态。首镜标签独占一行，镜内动作和对白时间码另起行。

**先定人物和道具的变化，再分镜。** 通读全剧，沿故事时间找出会改变后续表演的事实。初次出场定基准，关键事件定变化发生的时刻、影响和持续到哪里，再决定观众何时看到。先选好所需服装、伤妆和道具版本及首个可见镜头，再安排站位、用手、视线、机位和切点。分集、切场与离画本身不改变世界状态。按[跨场状态](references/episode-workflow.md#跨场状态)用 `inherit_persistent_state` 草稿提交初态与变化，未变部分交给编译器。只写进现有母稿，不另交状态表。

每场开工前，把现有资料临时收拢为一份 **Scene Analysis Packet**（只供本场判断，不另存为权威文件）：本场涉及的人物、道具与空间事实，人物和道具的入态与未决假设，适用的 L2 原文片段，本场要回答的分析问题。只取本场需要的原文，不把整集或全库灌入上下文；需要读取原文时按[知识使用协议](../../references/agent-knowledge-use-protocol.md)执行。

**逐场判断专项需求**　对照原作和用户意图，辨别口述、实际接触、追击与特效因果。多人遮挡、细微表情、道具交接等按具体问题选取原文。武打与特效按下文选技法，先读再设计。只保留实际采用的设计和必要依据，试片与正式工程执行相同顺序。

按五步顺序推进，前一步没立住不跳到下一镜：

1. **事实与约束**：分清已确认与推测。人物关系、目标、持有物、时空、用户硬约束与未决项先列清。
2. **戏剧分析**：本场功能、冲突、转折、观众在开场与结尾各知道什么、期待与兑现、信息释放顺序；能一句话说清这场戏为什么存在。
3. **空间与调度**：场景坐标、初始位置、权力关系、轴线、遮挡、群像模式与走位触发；涉及门窗开合、人物进出场或持物切镜时按 [BLOCKING §2.5](../../references/film-directing-knowledge/BLOCKING.md) 定清门合页与开启方向、进出预告与落点、逐只手持物承接，写入 Scene 基线与 `movements[]` 后跨镜继承；关键转折比较两种以上调度并写清取舍。
4. **镜头与表演**：每镜给观众什么新信息，视点、景别、机位、运动、动作负载、台词节奏与重音、入态→出态；先形成镜头意图，再写 H3 提示词。按[短剧写作指引](../../references/writing-anti-ai-slop.md) §2 试读相邻对白，辨认角色是在试探、搪塞、答应还是另有所图。若换个人说也毫无区别，回查双方关系和各自知道的事。原句锁定时用停顿、视线或反应表现差异。
5. **可执行性与风险**：时长、引擎能力、参考图权责、连续性、是否需要动作预演、尚未确定的假设。

写回现有位置：前两步落到 `director_intent` 与 Scene 字段，第三、四步落到 `blocking`、`camera_design` 与 Shot 字段，第五步进入现有能力、阶段与审核检查。关键选择记“决定、理由、代价”，未决假设不得伪装成已确认。详细方法见[五步分析](references/short-drama-directing.md#先分析再落笔五步与场景分析包)。

**分镜前**　按[导演决策完整性](../../core/quality/director-sovereignty.md#02-导演决策完整性最小协议)先确定跨场变化与声线。逐场从人物目标、知情范围和现场空间推演表演。对白先试读到句尾，给听者反应和动作交接留时间。根据观众需要看到的变化确定切点和镜头长度，再把镜头映射到 Job 或窗口。长镜头跨段时先落实可用的承接素材。

## 阶段执行卡

多集短剧共用一个工程、系列圣经、资产库、reference-map 和 drama-plan。分集交付按 [系列工作流](references/episode-workflow.md) 登记集界与跨集状态，禁止按输出文件数新建工程。

1. 按 [episode-workflow 上游边界](references/episode-workflow.md) 接收故事：完整剧本/已定 story 包忠实继承；一句话、角色素材或开放委托由当前导演直接提炼最小故事核心进入导演设计与提示词，只有剧情因果本身需从头发展时才先经 story-developer。保留用户原文事实、改编忠实度、人物资产与明确标注的假设。
2. 按[节奏与兑现](references/short-drama-directing.md#节奏与兑现)落实整集风格。先按 [DIRECTING.md §5A](../../references/film-directing-knowledge/DIRECTING.md) 从人物目标、信息差、行动策略和观众认知发现艺术机会；重要戏剧支点比较同框调度、焦点转手与切换视点各自保留的反应、证据和悬念，试演完整戏剧块并回到全集。把潜台词变为具体行为变化，不用“眼神复杂、电影感推镜”替代导演判断。以整集为创作单位，先确定导演命题、故事模型、作品形态、观众认知和信息释放，并在 `director_intent`（或兼容的 `episode_engine.rhythm_preference` / `style_brief`）记录总导演风格与节奏策略；用户明确选择优先，未指定时由总导演结合作品、受众与原作决定，不自动套用 `payoff` 或任何默认风格。快慢、静动、固定/运动与配乐密度必须服务该选择，不设艺术配额。作品有超自然、机甲或特摄规则时，在 `director_intent.execution_intent` 写清世界规则与冲击帧/变速策略（精确帧级顿帧/冲击帧只在成片审核后走编辑路线，不默认与模型生成叠加）。动笔列 Scene/Shot 前先做一次导演提案：在有意义的分歧处比较不同处理（如留在听者/同框调度/焦点转手/切换视点/声音先行），选最能放大支点反应与观众认知的一种，并写清牺牲了哪条更容易看懂但更普通的路；不要条件反射地落到正反打、推镜或对称构图。
3. 在 task/drama/drama-plan.json（drama-director-plan/v2）组织 Scene → Shot → Job。Scene 的 scene_timeline 是唯一时钟，七轨 actor/performance/dialogue/reaction/camera/composition/sound 允许真实重叠；Job 局部时间由编译器派生，不手写第二套时间轴。Shot 是导演剪辑单位，每个 Job 只覆盖一个 Shot，长镜头可跨多个 Job。先按表演和剪辑定切点，再分配生成窗口。动作、对白与反应可短至一瞬。当前 v2 的独立 Job 须为 4–600 整秒，另受引擎限制。短事件优先放在同镜七轨时间轴。若必须换机位且短于最小窗口，明确提出剪辑取舍，不能把额外时长写进成片或承诺自动裁切。作品需要快切/闪切/蒙太奇、负片/半色调/故障/图形色场或参考视频后期继承时，按需读 `references/film-directing-knowledge/POST-PRODUCTION-VFX.md`（`L2.post_production_vfx`），区分参考继承 / 生成观察 / 成片后期；普通写实文戏不默认启用。**复杂动作镜头**（双人兵器交锋、群战、高速连续攻防、机甲近身战、变身/合体/机械展开、大规模魔法释放、复杂爆炸与破坏等）由导演在对应 Shot 上按显式三态记录 `action_previsualization`：`status: "required"` 时写 `reason`（动作类型/理由）、`moments[]`（每个 `id` / `scene_time`（Scene 时钟）/ `purpose`，可选 `note` / `state_ref`（本 Scene 状态快照 `state_id`）/ `camera_ref`（本 Scene `camera_events[].event_id`）/ `depends_on[{moment_id, inherit[]}]`（依赖 DAG，`inherit` 取 `pose/blocking/equipment/damage/environment/camera`，拒绝循环、未来依赖、未知 ID；项也可写 `{source, inherit}` 指向跨 Shot / 跨 Job 的上游静帧）、`delivery.control`（`storyboard_panels`=动作宫格，或 `reference_images`=单张关键接触姿态图）、`delivery.required_model_input: true`；`status: "not_required"` 时可不写 `reason`、不带 `moments`/`delivery`；`status: "unresolved"` 表示尚未决定，正式编译前必须先改成 required 或 not_required，不得进入编译或生成；不写该字段表示未声明动作预演，不等同于 not_required。动作节点数量与选点由导演决定（不设固定关键帧/宫格数量，需要时至少 1 个；单张动作宫格最多九格，超过九个节点时 `pack` 按 Scene 时钟顺序拆成多张 `action-<job>-shotNN-01.png`、`-02.png`…，绑定校验合并各页覆盖全部节点），`scene_time` 必须落在该 Shot 与所属 Job 的 Scene 时间区间内；普通对白、普通行走不写，不由脚本按关键词判断复杂度。`purpose` 除 `preparation/windup/dash/weapon_contact/contact/impact_reaction/recoil/recovery/finish/other` 外，高速连续攻防还可用 `disengage`（借力脱离）、`reposition`（换位）、`reacquire`（重新锁定）、`cast_release`（移动施法释放）、`false_finish`（假性结束）；阶段允许重叠，脱离动作可直接成为下一击预备，只给需要控制收益的时刻出图。**武打、特效与特摄**（可选，按需声明）：有实质对抗的 Scene 在 `scenes[].combat_events` 写攻防链（`CBT-*`，可选六阶段 `phases`：`stimulus`/`preparation`/`drive`/`contact`/`impact`/`recovery`，写清触发、支点、接触点、`outcome` 与后续）；有特效/特摄的 Scene 在 `scenes[].vfx_events` 写 `VFX-*`（`trigger_ref` 指向真实触发事件，`layer` 用 L1 前景到 L6 大环境六层，写清 `source`/`behavior`/`attached_to`）。兵器与关键实体在 `blocking.prop_states` 登记唯一 `asset_id`、`holder`、`grip`、`state` 及 `droppable`/`transferable`/`holsterable`/`breakable`/`vfx_attached`；机甲部件损伤与战损复用 `asset-registry` 状态版本（`variant_of`/`state_key`/`effective_scope`）与 `blocking.state_timeline` 继承，不另建机甲资产库或独立动作/特效母稿。判断方法按需读 L2 `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md`、`VFX-DIRECTING.md`；`references/style-packs/` 属 L3 风格层、默认隔离，须项目 `knowledge_policy.select` 显式选择并在对应镜头 `knowledge_refs` 声明后才加载；普通文戏不写这些字段。
4. 回切同主体同景别时，先说清观众这次新看到什么。可保留有意重复的机位，让反应或空间关系变化；缺乏新信息时比较留在听者、同框或省去切镜，再写预演词。摄影取舍按需查共享 `skills/h3-camera-director/SKILL.md` 及适用详细原文；固定机位仍是需要理由、物理观察位置和构图的摄影决策。短剧不另建摄影文件。在同一次导演判断中落实角色目标、刺激、动作、反应、站位、视线、构图、摄影机起点/触发/路径/落幅、声源及信息揭示。画面为何这样取景、全片视觉母题/跨镜尺度/色彩叙事按需读 `references/film-directing-knowledge/COMPOSITION.md`、`VISUAL-NARRATIVE.md`（L2，先项目 `knowledge_policy.select`）；分镜静帧的三层画面意图可写进 Shot 的可选 `still_design`（不强制填写）。每一场都能解释人物行动和观众理解的因果关系。
5. 声音身份优先（Voice Identity First）与人物关系模型。**先选角，后定分镜**：进入正式剧本/分镜和视频生产前，为每个发声角色确定声线身份、试音验证并建立唯一 `voice_profiles`（一个角色同语言只有一个 `base`，年龄/伪装/设备用带 `scope` 的 `variant`），显式记录 `status`（`VOICE_CANDIDATE → VOICE_VALIDATED → LOCKED → VOICE_FROZEN`，换声走 `VOICE_MIGRATION` 新版本，不覆盖旧档案）。在 `audio_production_plan` 中逐角色声明 `production_route`（`audio.voice_generation` / `h3_native` / `h3_voice_reference` / `audio_lock`）、`identity_requirement`（`strict` / `flexible`），并逐台词事件声明 `production_route`、`timing_policy` 与 `continuity_scope`；同一作品允许多种路线混合。**不得静默落入 `native_av`**：未写声音设计时 `audio direct` / `produce` / build 阻断并返回 `NEEDS_AUDIO_DESIGN`。`strict` 角色默认优先经实测验证的 H3 音色参考（`h3_voice_reference`），明确选择外部配音路线时才调用通用能力 `audio.voice_generation`（TTS 引擎由音频适配层解耦选择，见 [声音导演 §0.1](references/audio-direction.md)）；选 `h3_native` 必须提供跨 Job 同声证据；`h3_voice_reference` 与 `audio_lock` 未实测时标记 `UNVERIFIED` 并阻断，不能伪装 `SUPPORTED`。每句对白还须声明五维关系：`character_id`（Speaker）、`addressee_character_id`、`listener_character_ids`、`gaze_target_character_id`（不等同于 Addressee）与 Scene `blocking`；旁白/内心 `voiceover` 不设画内受话者、听者或视线目标，不泄露给不知情人物。声音制作细节、状态机、能力矩阵和混合路线见 audio-direction.md；H3 句式见 sound-and-language.md §7.1。环境声、动作音、画内音乐、观众配乐在 `sound_events` / `music_events` 独立决策，不绑定单一全局策略，也不假定前一 Job 自动继承声音。
6. 多场作品的每场（含单镜）、单场多镜或多 Job 用 `blocking.state_timeline` 承接开工时设计的持续世界状态（时间点、人物位置/姿态/支撑/朝向、道具、事件依据）；仅在状态改变或跨越动作的边界需要新快照，其他时间继承。Job 的 handoff 身体/道具视图由编译器取 Scene 状态，禁止写第二套冲突状态。同场景连续 Job 明确 `continuity_anchor`，按真实 reference-map 的 `runtime_refs`、目标机位关键帧、AddGuide、Tela extend 或原生关键帧承接；`text_only` 不能冒充连续段界的视觉输入，也不默认为文字。普通参考不是硬首帧，换机位不得把旧机位硬钉。只在同一 Shot 内考虑合并 Job。写 H3 前按 Scene 连读导演计划，先画清人物和道具相对位置、朝向、视线目标、支撑与遮挡，再决定观众在哪一侧、跟谁移动、何时看到新信息。相邻镜对照出镜末态与入镜起态，换轴、跳时或故意复用构图时让观众能辨认变化依据。回切可保留同机位，检查本次动作、反应或信息是否可读。把取舍写回原 Shot 的 composition、camera_design 和衔接字段。预演不取代文字导演计划，不自动升格为首帧。看图时先判断人物此刻在做什么、关系是否变化、观众先看到什么，再决定改表演/调度/机位；不要把返修只做成改提示词或重抽同一张图。双人同框的静帧写明本镜的空间关系、谁在画面左/右，以及哪只手朝哪个方向做动作；人物关系的变化要落到姿势高度差和手势上，不靠代词或抽象表情词传递。背景与道具连续性只写当前构图可见或被带入后续的范围，不逐镜复述无关元素；固定机位或运动镜头按摄影决策描述。没有参考图的家长/配角可设计成局部入画的配角动作（如一只手臂）承担叙事，主角回应留在同框；无对白情绪推进可以用姿势与道具接触写。声明了 `action_previsualization`（`status: "required"`）的 Shot，预演按导演声明的每个动作节点各出一张真实静帧、不设固定关键帧/宫格数量，`pack` 合成 Job 专用纯图动作宫格（`action_montages`）；`status: "not_required"` 不生成动作时刻静帧；`status: "unresolved"` 不得进入编译或生成。机器检查通过并自动登记后须将动作宫格登记为 `action_storyboard` 参考、按 `<Picture N>` 写用法并重新 build/pack（自动登记），才能通过 `check --stage build` 与 `h3av run`（流程见 `IMAGE_GEN.md`，有限权责见 `core/quality/reference-authority.md`）。动作宫格不是硬首帧、不是身份/服装/场景权威；强制输入动作参考不等于强制模型逐格复现；精确帧级顿帧/冲击帧若导演要求，只能在成片审核后走编辑路线，不默认与模型生成叠加。

`generate` 有导演计划即可看 `storyboard.auto`，但不默认生成图片；普通镜头按导演文字设计与提示词推进，不产生缺稿或线稿覆盖要求。先分清机制：普通对白、普通表演/表情特写、常规走位/正反打、普通推拉摇移/跟拍、普通场景背景，以及叙事上重要但视觉调度不复杂的镜头直接写提示词；需要真实特殊开场画面时优先复用已有参考，确需设计真实画面用 Opening Hero Keyframe/真实关键帧，不自动触发线稿；复杂动作过程/接触状态用 `action_previsualization`；只有复杂多人调度、追逐、长镜头/复杂运镜、群体空间或道具视线调度且生成能明显改善 H3 遵循度时，才在 `task/drama/drama-plan.json` 根级 `lineart_keyframes` 显式选多格 **Cinematic Storyboard** 序列：条目含 `id`/锚点 `shot_id`/`purpose`/`why_text_insufficient`/`subject`/`scene`/同一 Job 至少 2 个有序 `panels[]`（每格 `shot_id`/`time_start`/`time_end`/`shot_size`/`camera_position`/`camera_movement`/`characters`/`blocking`/`action`/`continuity`），缺必要性理由、单格或 Panel 时间越界/重叠、跨 Job 拒绝计划；或显式声明真实关键帧/必需动作预演时，才按共享 [storyboard-lineart](../storyboard-lineart/SKILL.md) 与 `IMAGE_GEN.md` 用已授权本地引擎生成对应图片；`lineart_keyframes` 只用于多格专业分镜，不与真实关键帧 `keyframe_shots`、动作预演 `action_previsualization`、Opening Hero 互相替代或默认叠加。不设每镜/每段/整片线稿数量或覆盖率，一个多格分镜可解决多个相关调度问题，已有参考足够时不重复生成，同一问题不得同时生成真实开场图和白盒分镜。资产按 `LINEART-<keyframe_id>` 登记，`preview --source lineart --execute` 只拼版/登记选中条目，不调用生图模型。分镜必须是中性人体代理的多格专业导演分镜（人物/分镜/运镜/时间/调度；红色实线/箭头摄影机路径方向、蓝色箭头人物路径、绿色目标站位、虚线遮挡视线），不画服装设计稿、角色立绘、鞋履、发型、服装变体或单张姿势图；不默认绑定全部 Shot，只有显式写入 `reference-map.json` 的分镜才进入 H3 并按固定写法声明 `cinematic multi-panel storyboard and camera-blocking reference only`，仅取跨格空间关系、镜头顺序/构图变化、摄影机运动方向/意图、调度与跨格承接，不继承线稿画风/分格/编号/箭头/标注色；不是首帧，实际时间轴/镜头边界/运镜/动作复用导演 `panels[]` 与 Shot 时间轴编译进正式提示词，不另写冲突设计，不宣称按宫格精确切镜。禁止云端生图、远程 API、子代理绕过与本地不可用自动回退。`design_only`/`prompts` 不强制预演；画布反馈可选，不设人工确认门禁。

7. 完成设计后交给 `task advance` 自动检查 design 边界；Job context 也由推进自动编译，只有单独重生成时才运行内部工具。写好整集母稿与每 Job 上下文，主窗口忠实编译 H3 正文；写正文前读取 `director_intent`（或兼容的 episode_engine.rhythm_preference 与 style_brief）及其版本指纹，按已声明的表演、镜头、声音与节奏策略落笔，不得擅自替换风格或套用无关模板；`declared=false` 时先由总导演补充决策。对照实际输入检查上游 `shot_id` 存在（跨 Scene 重名时带 `scene_id`）、上游是动作镜头时写明 `moment: action:<id>`、没有用图片依赖去传递本应由状态时间轴承载的状态。drama_session.py 仅是用户明确授权的可选实验，且默认不向上下文重复注入 Skill，不是正常流程。未运行、未验证或待修复如实记录，不以文件存在替代成片验收。

动作节点与跨镜头 visual_continuity 见 [画面继承与时刻选择](references/episode-workflow.md#画面继承与时刻选择)。

## 统一 Director 2.0 映射与成片对账

短剧与 MV 共用同一套导演执行映射：需要单独诊断时用 `task reconcile P [--write]` 构建并写入 `task/director-map.json`（脚本派生，不手写，不签发通过），把 `drama-plan.json` 的 Scene → 导演 Shot → Job（可多 Job 覆盖同一 Shot）→ `[Shot N]` 提示词锚点 → `project.json` 生成输出 → 已批准视觉分镜静帧连成一张表，同时检查 Scene 提示词覆盖、Job 复用设计指纹与相邻 Job handoff——相邻 Job 的 `handoff_out` 与下一 Job 的 `handoff_in` 结构化字段不一致时报 `E_CONTINUITY_JOB_HANDOFF`。视觉分镜只有静帧 `content_fingerprint` 与当前设计一致才记 CURRENT，提示词/计划修改后记 STALE，缺失记 UNVERIFIED/MISSING，未知不冒充有效。Job 完成时 Runner 把设计指纹写入 `.run_state.json` 的 `design_digest`，旧段复用必须三方一致，旧记录没有生成时绑定会报 `E_REUSE_SOURCE_UNBOUND`。

成片验收继续走统一 `film-review <成片> --project <项目根> --route drama`：技术切点对账只把结构化硬切纳入（短剧按现有剪辑关系声明，未声明只计 unclassified），短剧的剧情完整性、因果连续性、表演自然度、空间连续性、对白完整性、视觉一致性、特效物理、叙事节奏与摄影艺术性作为**统一最终审核里的路线专属评审维度**，不新增平行门禁、不把结构检查当艺术通过结论。知识仍按具体创作问题按需检索，不为了完成阅读手续而阅读。

**从原作选技法（导演责任）**　收到故事、进入设计前，导演必须按 Scene/Shot 对原文和用户创作意图作一次语义判断：这里是否真的发生实质性对抗、近身搏斗、兵器接触、连续闪避或追击，或存在会改变人物动作/关系/状态的特效因果？判断的是动作在戏里的作用，不是出现了哪个词或哪件道具。舞台挥剑表演、舞蹈道具、口述回忆、比喻性“打斗”不自动算武打；真实交锋即使没有出现“武打”二字也要识别。需要了解模块或入口时用 `knowledge browse --route drama` / `task.drama_direction` 查询，不要求导演先背模块 ID。先核对 `task.drama_direction.action_requirements` 与原句，缺失按[短剧需求交接](../../references/agent-knowledge-use-protocol.md)修正。用户明确要求已派生选择，其余导演判断写入 `creative_context.knowledge_policy.select`，再落实到 `drama-plan.json` 相关 Scene/Shot 的 `knowledge_refs` 与事件，不新建第二套判断文件。知识选择与内容生成分开：选中知识只表示应读取并按它判断，不强制把每场戏写成完整攻防链或特效表。**有实质交锋却未选 `L2.combat_melee`、或 `combat_events` 已写但项目有效选择未包含它，视为漏关联，不得进入提示词或生成；`vfx_events` 与 `L2.vfx_directing` 同规。** 后期图形/剪辑语言同作语义判断：即使未出现“后期”术语，只要意图或参考片呈现高密度快剪、闪切、蒙太奇、负片/半色调、故障/VHS/印刷/图形棚、千禧Y2K等可见后期语言，或导演判断短切片/后期能明显改善卡点精度、动作可读性或返修成本，也应选 `L2.post_production_vfx` 并在相关 Shot 声明，不靠关键词门禁。

- **武打**：确有实质攻防时选 `L2.combat_melee`，只在相关 Scene 写 `combat_events`；按实际交锋写阶段与后果，不凑阶段数。复杂动作镜头逐镜决定 `action_previsualization`，普通对白、行走和纯舞蹈不写。分镜时同步设计节奏密度：一个镜头/Job 只承担一个主要动作任务，多组攻防拆开；打戏开场直接进入动作，命中瞬间留可见停顿，切点落在发力或命中处；不要把多组完整对招挤进同一生成窗口，并让连续镜头在密度、写法与快慢节奏上有变化，避免每镜套成同一张表。运镜同步按 `COMBAT-CHOREOGRAPHY.md` §2.2.7 设计：镜头由起手/接触/错身/追击触发，速度跟招式同拍（预摆—急跟或甩移—命中短顿/震动/滞后—回稳或再捕捉），用低机位、过肩、前景遮挡与局部受力形成武打纵深，不把镜头写成每镜平视双人、匀速慢推或左右平摇。方法见 `COMBAT-CHOREOGRAPHY.md` §2.2。
- **特效**：确有触发、传播、衰减或残留因果时选 `L2.vfx_directing`，只在相关 Scene 写 `vfx_events`；装饰性光效或氛围词不自动升格为特效事件。
- **后期剪辑与图形风格**：明确需要，或意图/参考视频语义上呈现高密度快剪、闪切、蒙太奇、负片/半色调、故障/VHS/印刷/图形棚、千禧Y2K/Hyperpop等后期图形语言时，按需选 `L2.post_production_vfx` 并读 `POST-PRODUCTION-VFX.md`（口语检索别名见 §10；0 命中先 `knowledge browse --route drama`）；区分参考继承 / 生成观察 / 成片后期，普通写实文戏不加载。**短切片的收益**：在真实硬切、重拍、插入镜头、图形/背景状态变化或动作/冲击峰值处拆 1–4 秒（3 秒可行，1 秒也可由系统生成后裁剪），可换来单切片单一任务的动作/表演可读性、提示词密度不被长段稀释、卡点与接触精度、失败只重抽该段、独立段并行/续跑、后期独立裁切调序与插入后期效果、长程漂移隔离；完整清单与代价见该文件 §7.1–7.3。连续表演/动作链不因想写短而拆新镜头；同一 Shot 内细化控制用 `generation_units`/窗口化/Extend/AddGuide，1–3 帧后期插入闪切不等同于新增 H3 Shot。`post_edit` 项只在现有设计/交付说明记录后期清单，不改写成 H3 正文硬保证，同一效果不模型+后期双叠。
- **多人调度、构图、摄影、视觉母题**：按实际 Scene/Shot 需要选择对应 L2 技法，只给相关镜头写 `knowledge_refs`，不因一场有戏就给全片广播。
- 在 `drama_direction.decisions` 或 Job 的 `direction_scope.guidance.decisions` 看到 `preview_without_event`，按镜号与 Scene 时间回看预演。兵器接触或施法节点未被对应事件覆盖，先辨别是时刻错位、原作确有动作遗漏，还是单纯展示。按事实修正母稿，排除项保持排除，普通展示不补虚构事件。提示不代表自动选择或已读。
- 选择了技法却没有任何对应事件时，用 `selected_without_events` 回查原作和选用范围：确认需要就补设计，确认不需要就取消选择，不留空引用。普通文戏、日常舞蹈和有意留白保持普通导演流程；排除项优先，不自动解除。先用 `task.drama_direction.chapters` 的定位按需读原文（或 `--details` / `--section capabilities` 展开）试演场面；按默认方案拍不清的关键转折，比较调度与观看位置并在原 Shot 交代取舍。遇到 `undeclared` / `unresolved` 明确是否需要动作预演。

**知识查询**：按具体戏剧问题用 `knowledge search --library drama` 查场面调度、叙事、声音和摄影方法；用 `--library performance` 查具体微表情/可见表演，用 `--library camera` 查物理机位，需要武打/特效时用 `--library combat` 查 L2 武打动作链、兵器/机甲实体与特效层次，需要后期剪辑/图形风格时用 `--library post_vfx` 查 `POST-PRODUCTION-VFX.md`（词面子串检索，多词按空白拆分；常见口语名如快剪/老电视/赛博/千禧/Y2K 见文件 §10；0 命中先 `knowledge browse --route drama` 换中英别名，不当作不存在；`--project P` 下 excluded 命中会跳过）；L3 风格包默认隔离，只有项目 `knowledge_policy.select` 显式选择后才进入相关知识/镜头上下文。原文读取后再落实到 Scene 时间轴。69 KB 的 drama-plan-v2.schema.json 不需要作为叙事知识全文注入；写字段时查对应结构，完整设计由现有 schema/阶段合同核验。

## 交付及原有权威

权威链：用户合同 → 原始故事/Canon → task/drama/drama-plan.json → 逐 Job 编译上下文 → prompts/jobNN.md。重大决策、完整剧情、台词、表演与分镜全部写入 task/drama/drama-plan.json；不另建 task/episode-master.md。适用参考映射、能力登记及真实审核证据按现有合同保留；精确清单见原文 §12 与现有 schema。不沿用旧项目批准或旧计划格式。纯设计/提示词不强制生成执行配置；实际构建和生成仍按 DICI、引擎锁及明确授权。工程内读写母稿统一走确定性合同工具：`contract scaffold` 先读 `allowed_values`（含全部嵌套枚举）与 `missing_facts` 再落笔，初始持久状态用 `inherit_persistent_state: true` 由提交时规范化器自动展开；改少量已有字段用 `project apply <P> --op '<set补丁JSON>' --plan` 预演后落盘（`task next` 的 `commands.patch_design` 给现成命令模板），不为此写临时 Python 脚本拼装或全量重提 JSON。资产缺口未闭合只约束正式 `prompts/jobNN.md` 编译与 `build`/`run`；无工程试排与用户审阅阶段的 H3 提示词草稿按 [intent-router 无工程交付两层](../intent-router/SKILL.md#无工程的-h3-联合试排) 同步交付。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/episode-workflow.md](references/episode-workflow.md) | 上游故事、独立审核、整集创作、权威链（§1–4） |
| [references/dramatic-design.md](references/dramatic-design.md) | 戏剧命题、七轨时间轴、表演、摄影及声音（§5–7） |
| [references/delivery-and-review.md](references/delivery-and-review.md) | Core、知识研究、旧计划迁移、提示词与交付（§8–12） |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

## 能力交接（DICI）

`drama-plan.json` 成立后，把 Job 级的功能需求写成 `task/capability-requests.json`：人物/场景/道具锚点、开场英雄特写、身份与服装参考、硬首帧/软参考、原生时间码关键帧、模型路线校验/编译、字幕与合并。每条只写能力 ID、`hard/preferred/optional`、输入资产、标准产物与下游；不写节点号、工作流文件名、Tela 参数或 `build-config`。

**Scene/Shot/Job 的戏剧调度、分镜设计与表演判断是导演主权，不写成 capability request。** 模型路线由 AI 导演选，请求只要求脚本校验并编译 `model-plan`。

`task advance` 在能力阶段自动读取 `task/capability-requests.json` 刷新能力事实并生成配置，不替 AI 做决定；单独诊断或重生成时才运行 `python scripts/h3av.py capability resolve --request task/capability-requests.json --out task/capability-resolution.json --strict`。硬要求被 `blocked/unknown` 时不得写最终提示词或进入编译；`needs_confirmation` 必须先取得用户对付费/发布的明确答复。短剧导演保留 Scene/Shot/Job 的戏剧调度主权，不替功能 Skill 决定图像模型、引擎或工作流。

## 共享素材 / 时长 / 审核规则

- 角色、场景、开场关键帧等素材统一登记 `assets/manifest.json`（`h3av assets add` 或缺口流程的 `h3av assets fulfill`），`reference-map.json` 用 `asset_id` 声明身份/服装/世界权责；Job 级 `reference_ids` 不必手写，由导演设计与资产关系自动派生。上游设计或素材变化后运行 `h3av capability sync --project P --generate-config` 自动刷新并使受影响凭证失效，不让 AI 手动记忆 discover→resolve→decisions-check 命令串。
- Native Duration First：`target_seconds` 是导演设计目标，`generation_frames` 只是请求网格估算，H3 实际生成时长是媒体事实；默认不按目标帧硬裁切，Runner 按真实媒体事实合成/分集并写入 `run.json`。短剧仍按分集与台词/口型/叙事验收；只有项目显式 `trim_to_target=true` 才启用旧交付裁切预算，不把预设帧数当生成硬校验。
- 对白短剧审核重点是台词、口型、说话人状态与叙事连续性，不设全任务统一 ±1s 时间差阈值；脚本只算实际时间差，`film_review --timeline` 抽 1fps 概览/台词口型定点/局部 4fps 密帧（单表最多 9 格），无视觉识别时明确标记视觉未执行，不自动判通过。

局部返修查 references/episode-workflow.md 末节。成片先按根目录 references/film-review-policy.md 分流，需取舍时按 USAGE.md 的 edit 流程生成并复核候选。

## 落笔与交付

按 references/episode-workflow.md 逐镜核对。生成上下文后先修 picture_issues，再按 picture_slots 写正文。预演范围见 [路线表](../../AGENT_ROUTE_GUIDE.md)，操作见 [图片执行](../../IMAGE_GEN.md)。
