# 短剧导演 — dramatic-design

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。默认交付文字导演计划；按需要可按 IMAGE_GEN.md 独立生产正式视觉资产，不替代计划或批准。创作确认与生成授权分开。

## 5. 导演计划：你要回答的问题

> 本文件首先回答导演创作问题。文中出现的 JSON 字段名仅是真实执行需要时的可选记录位置，不是要逐项填写的表单；艺术设计优先写在自然语言母稿和 H3 提示词里。

每个阶段有输入与完成条件；评审发现问题就回到对应上游阶段。

**开工前检查上游故事包**：先确认 `story/00-package.md` 存在，或用户提供了完整剧本/故事包。只有一句话、人物设定或角色图时，不得直接进入故事世界建模；先退回 `story-developer` 完成故事方向、人物关系、冲突、信息差与剧本。故事包里的 `user_confirmation: not_obtained` 不是阻断条件，但必须在导演计划中保留其假设与未解决风险，不能把它改写成用户已确认。

**故事世界建模**（写在剧本/自然语言导演母稿中，不写入执行 JSON）：每个角色——外在目标/深层需求恐惧/当前策略/底线/知识状态（knows-believes-hides-unknown）/关系状态；每场——进入状态、因果链（`EV-*`：cause→action→consequence）、关键刺激与反应。完成条件：主要角色的行为能解释为目标和策略的结果。

**观众认知建模**（写在导演设计中，不写入执行 JSON）：观众此刻知道什么/怀疑什么/不该知道什么/注意力应落点；记录每条关键信息的计划揭示点与**不得提前暴露**的边界。完成条件：揭示次序有依据。

**导演命题**：每场先写一句可验证的命题（写在自然语言母稿中，不写入执行 JSON）：观众先注意到什么、何时意识到什么、最终如何重新理解人物。允许朴素方案——**固定机位、静默、慢节奏不是缺陷**；不为“有创意”强行加运动、前景、光效。

**全片判断**：在命题之前先读 `references/film-directing-knowledge/DIRECTING.md`，用 Spine、戏剧块、支点、类型合同、视点与封闭/开放形式作出选择；这些判断写在自然语言导演母稿与 H3 提示词中，不另建导演 JSON。类型合同决定视觉与节奏基准，不是海报上的标签。

**作品形态与故事引擎**（写在自然语言导演母稿中，不写入执行 JSON）：先判作品形态（竖屏连续 / 横屏 / 单集短篇 / 多集 / 改编 / 原创），画幅、单集时长、集数、叙事节奏、单 Job 容量是五个不同参数。单集按 开场建立期待 → 人物行动 → 升级改变观众理解 → 情绪兑现 → 集尾改变下一步期待 来设计；分清信息悬念、行动悬念、情绪悬念三种钩子；追踪承诺过的期待有没有回收，不要求每集一次反转。多集项目把整部剧的故事引擎（戏剧前提、主角驱动力、对抗机制、人物弧、长期悬念、线索账本、关系变化）写成自然语言系列母稿，每集不复制正文。

**场景事件链**：关键转折按 刺激 → 意图 → 策略 → 可见行为 → 对手反应 → 关系变化 → 观众认知 推导。人物可以通过沉默、回避、微小反应和行动策略产生强烈戏剧效果，不靠一直大喊或快速动作。

**时间轴分析（写在 Shot 与 Job 之前，六步）**：① 剧情时间预算——每场起止、Beat 的触发/行动/反应/结果、动作与对白所需的真实时间、停顿与沉默；不按字数机械配秒。② 人物表演时间轴——每个人物每一刻在做什么、看哪里、是否在聆听，允许并行。③ 对白与声音时间轴——逐句标说话者、画面内外、声源方向、是否需要口型、是否重叠、是否在窗口末尾被截断。④ 摄影机时间轴——机位与运动挂在同一事件坐标上，写清触发点。⑤ 音画联合时间轴——每个声音绑定触发它的动作，声床、非语言人声、画内音乐、观众配乐各有进出。⑥ 冲突检查——台词是否被切碎、聆听时是否已切走、声画是否提前/滞后、环境声是否无故中断、动作是否做得完。方法原文与判据见 `references/short-drama-directing.md` §5.5。

**协同设计**：每个 Shot 回答——观众看谁、哪些事实必须可见/必须暂不暴露、演员的可见动作与状态变化、摄影机立场（objective/subjective/hybrid 及理由）、是否移动/为何此刻移动、构图与信息关系、切点带来什么新信息、**这一镜的声音提供什么（对白方式、音效触发、声源方位、与上一镜的声音交接）**。结构字段见 `schemas/drama-plan-v2.schema.json`。

**声音身份与对白关系先于分镜设计**。按 audio-direction.md 先做声音选角与 Voice Profile（状态 `VOICE_CANDIDATE → VOICE_VALIDATED → LOCKED/VOICE_FROZEN`），再在 `audio_production_plan` 中逐角色声明 `production_route` 与 `identity_requirement`，逐台词事件声明 `production_route` / `timing_policy` / `continuity_scope`；不再静默默认 `native_av`，`h3_voice_reference`、`audio_lock` 无实测证据时标 `UNVERIFIED` 并阻断，不伪装 `SUPPORTED`。同一作品允许 `index_tts`、`h3_native`、已验证音色参考、音频锁定混合；固定声线（`strict`）优先独立 TTS 或经验证音色参考，`h3_native` 必须提供跨 Job 同声证据；即时呼吸、笑声、惊叫与动作身体声可由 H3 原生承担。每个发声角色建一份 `voice_profiles`（声线跨 Job 稳定）：同一角色同一语言只有一个 `base`；年龄/伪装/设备用有 `scope` 的 `variant`；跨语言可共享 `voice_family_id`。若使用 `voice_description` 作为声音身份描述，则在每个独立 Job 保持同一描述，`description_hash` 由工程编译自动填充（`tools/voice_profile_hash.py` 仅作独立检查）；纯 H3 Native 或真实音色参考路线可直接在提示词/参考资产中表达，不强制填写 `voice_description`。`delivery` 只在 Provider 真正支持表演指令的路线填写（如 IndexTTS）；Provider 不支持时不要填写，也不得填写后由执行层拒绝。`<Audio N>` 只作音色参考时写 `reference` 并绑定目标 `(Sx)`，不得把参考音频的原台词或整轨当成本段内容；模板没有音频槽位时不得假装已注入。每条台词声明 `vocal_mode`（on_screen_dialogue / off_screen_dialogue / voiceover / device_playback / singing / group_vocal）、`delivery` 与五维人物关系：`character_id`（Speaker）、`addressee_character_id`（Addressee，可空）、`listener_character_ids`（实际听者）、`gaze_target_character_id`（视线目标，不等同 Addressee；差异由导演设计决定，无需理由字段）与 `blocking`（站位/朝向/左右关系）。旁白/内心 `voiceover` 不设画内受话者、听者或视线目标，不泄露给不知情人物；台词不得自动分配给错误角色或让角色面向错误对象。每个声音事件写进 `scene_timeline.sound_events`（来源、触发、方位、距离、声学质感、同步要求），环境声/动作音/配乐在 `audio_production_plan.sound_events` / `music_events` 独立决定制作路线；每场在自然语言声音设计与提示词中写声床、画内音乐、观众配乐、空间声学、混音层次与静默策略；需要程序声音生产时只把真实声床/音乐素材与事件写进 `audio_direction.ambience_beds` / `diegetic_music` / `non_diegetic_score`，不再把空间声学和混音层次作为 JSON 必填项。画外对白与旁白不能混用；画内音乐不能写进 `non_diegetic_music`。方法见 `references/audio-direction.md`；CLI 用 `drama_timeline.dialogue_relation_errors` / `scene_dialogue_ledger` 对白与 Blocking 对账。

**编译 Scene → Shot → Job**：`scene_timeline` 的事件（actor/performance/dialogue/reaction/camera/composition/sound 七轨按实际存在填写，不强制全填）全部用 Scene 本地秒 `[start, end)`，这是唯一权威事件源；Job 只写 `scene_time_range: [start, end)`（相邻不重叠、不留未声明空隙）与 `duration_seconds`（见[短剧导演](../SKILL.md)的 Job 时长边界，动作和对白保留 Scene 秒数精度）。构建与执行层按锁定引擎自动选择：Tela 普通短片段（≤124 帧）用 `single_pass`；导演明确选择的不中断长镜头超过单窗时，生产层自动进入统一长镜头能力 `video.continuity.long_shot` 的 `windowed_long_video`（同一 Job，构建期生成窗口计划与逐窗提示词，工程防呆上限 600 秒；禁止单窗长视频），需看前段实际出片再做分阶段反馈迭代的跨 Job 同镜头续接用 `tela_extend`（默认媒体桥接，Tela 0.6+ CLI 可加 `latent_extend: true` 潜空间直传）；ComfyUI 单窗 ≤15 秒，预先规划的更长连续镜头优先同 Job `windowed_long_video`（`MiniMaxH3ContextWindows`），需基于前段实际出片跨任务迭代时才用真实接通的 AddGuide 链（同 `shot_id` 无切镜，不限 >15s）；AI 不手算窗口帧数，也不按引擎秒数把导演设计截短或反推艺术切镜。若导演设计本身是多个镜头，按真实切镜拆 Shot，不因总时长超过 124 帧或单窗上限就合并成一个 `windowed_long_video` Job。编译器负责减去起点、裁切窗口并生成 Job 本地时间轴。Shot 用 `scene_start` / `scene_end` 标出自己在场景里的位置。Beat 的 `time_hint` 也是 Scene 时钟。对白文本唯一权威在 `dialogue_lines`；事件的 `character_id` 必须等于该 `line_id` 的说话人。相邻 Job 的人物状态、持物、机位与声音连续性写在自然语言母稿和各自原生提示词中；JSON 不写 `handoff`、不比较文字字段，也不代表独立 H3 Job 会自动继承上一段音频或精确复制身体状态。独立 Job 的段界按标准影视转场（硬切景别反差、局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、声音桥等，下一段自足建立第一帧）或真实一镜到底无缝机制设计；需要真实参考图的服装/妆发/伤势/年龄/伪装走最小快照 `appearance_state_asset_ids`，旧图不因 reference-map 自动继承而续期。

**修订与确认**　修改计划时更新版本，重查受影响的镜头与交接。若用户明确约定先确认，以当前版本为准。旧版 `task/approval.json` 只反映当时的计划，不授予执行权限。

**能力登记（事实陈述，不是放行依据）**：每个 Job 的 `h3_mode` 对应能力 ID `video.h3.<mode>`，目录只登记 `video.h3.ref2va`、`video.h3.fl2va`、`video.h3.i2va`、`video.h3.l2va`、`video.h3.t2va`（Ref2VA → `video.h3.ref2va`），不得自行拼出未登记的模式 ID；其中 T2VA 目前只有提示词字段族、没有模板/构建路径，硬请求必须 blocked，不能当 ready；`execution.engine` 对应 registry 的 `provider`；`verified` 只表示该 provider 下用这个模式真实生成过，并带 `evidence`（视频文件 + 运行记录）、`verified_at`、`model_id`。模板见 `examples/drama/capability-registry.json`。**提示词或计划里的“低机位/环绕/甩镜/复杂动作”永远不触发能力需求，也不是能力证据**——那是艺术实现质量，由成片评估判定。**你不得根据提示词、模型名或理论规格写入或升级 `status`；C1–C4 之类等级不进 `status` 字段。** 编译 Job 上下文时只把这个状态原样写入并提示一次。

## 6. 表演设计

**内心戏先定信息边界**：原著心理活动保留为心理活动，不能因方便生成把它擅自变成当面对白。先决定无声行为、私人内心独白（voiceover）或明确叙述者的旁白；若改为真实说话，须在现有改编决策/来源记录中说明，并重审听者知情及后续剧情因果。写出心理刺激、目标/策略、观众可见的行为与结果；独白不替代可见行为，行为也不必逐字演绎台词。按声音导演 §2.1 用既有七轨及 dialogue_lines/voice_profiles 编排：谁在思考、谁的声音、何时可闻、谁在剧中能听到、实际表情/口型与摄影。无声戏无需虚构 dialogue_lines；明确可听独白才写 voiceover。落笔时检查这些设计是否已经决定，导演 核对实现及知情状态；不新增平行台账或规定每场必须出现独白。

**表演素材库**：涉及人物情绪、面部特写、微表情或潜台词时，读取 `references/human-performance-expression-library.md` 原文。素材库提供的是表演语言，不是统一答案——先根据人物动机与戏剧情境作出表演判断，再从库里挑具体面部与身体行为：同样委屈，可以低头忍泪、强撑微笑，也可以眼神转冷。把选中的细节写进表演自然语言和 H3 提示词，不要求写入执行 JSON；表演事件只保留时间、人物和真实执行所需字段。跨 Job 的可见表演残留写在自然语言母稿与下一 Job 原生提示词中；没有真实续接机制时按标准影视转场自足建立第一帧，不能要求独立 H3 精确复制表情状态；需要真实参考图的角色外观状态写 `blocking.state_timeline[].characters[].appearance_state_asset_ids`，剧本变化理由写在母稿。不让上一段强忍泪水下一段突然灿烂微笑。不新增 `facial_expression` 字段，不把九阶段情绪链当成所有人物必走的公式。**阶段边界**：素材库的面部/微表情词汇留在导演设计层（及关键帧生图）；编译 H3 视频提示词时，把可见表演写成语视线方向、头部朝向、呼吸与停顿、手部/肩背/重心动作，以及按剧情需要的眨眼、皱眉、微笑、下颌紧绷、嘴唇运动与口型等面部表演，不重述五官形状、脸型、肤色等静态身份特征来重画参考图的身份。

**表演判断依据**：先读 `references/film-directing-knowledge/ACTING.md` 判断目标、障碍、策略、表演拍与可见行为，再回素材库挑具体细节；素材库是词汇，不是判断。空间调度与多人关系先读同目录 `BLOCKING.md`，写进自然语言导演母稿与 H3 提示词；执行 JSON 只保留角色 id 与外观状态资产绑定，不另建站位文件。

- Beat 是“戏剧状态发生变化的最小有意义单位”——不是每句台词一个 Beat，也不要求每个 Beat 切镜。
- 关键转折的 Beat 必须成立：`stimulus → visible_action → opponent_response → state_change`；微小 Beat 可简化，但**不得只有“紧张”“愤怒”这类抽象情绪**——要写可见的身体行为。
- 每个位移写当下动机；“靠近=亲密”“后退=恐惧”一类的全局映射不存在，位移与动机写在自然语言母稿和 H3 提示词中，不写入执行 JSON。
- 表演事件引用真实刺激（`stimulus_ref`/`trigger_ref`），不为“有动作”添加无因果行为。

### 6.1 导演式英雄特写开场（可选）

当人物登场需要一个表情/眼神钩子，或观众必须先记住这张脸和这身造型时，读 `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md`，判断是否启用 `opening_hero_keyframe`。它不是每集必做，也不替代开场事件。

- **适合**：人物首次登场需要视觉记忆点；开场用一个表情制造悬念/关系张力；原参考图不适合直接当首帧；整部作品需要统一人物视觉身份。
- **不适合**：故事必须从事件/动作过程开始；开场关键是环境或多人空间关系；特写会打断因果；已有镜头设计已经足够。
- **设计内容**：主视觉焦点、头部朝向/肩线/手部关系、眼神与微表情、物理机位与特写范围、前景/背景层次、开场后的动作或剪辑出口。机位按真实高度、距离、支撑位置和构图写。
- **必须有后续**：开场特写要能接到下一拍（眼神变化→转头→镜头拉开→进入事件），不能只是静态海报。
- **接线**：生成图登记 `reference-map`；原生首帧只在模型 `first_frame_anchor: native` 且模板接住 `first_frame` 时声明，否则只能作为普通 `<Picture N>` 软参考；后续 Job 不继承特写裁切和姿势。

## 7. 摄影机设计与成片反馈

**判断依据**：机位、切点、光线与声音的联合设计先读 `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md`；多人关系线与越轴判断同目录 `BLOCKING.md`。背景、光比、镜头家族是 P1 声明的一部分，单镜只改真正变化的一维；提示词仍只写可观察结果，不写硬件档位；焦距/角度/距离数字仅可作与可观察物理关系一致的辅助锚点。

- `locked`：必须写 `locked_rationale`——固定机位让观众看到什么、为什么不动更好。**锁机位是满分方案，不是偷懒。**
- `moving`：必须有 start_position / trigger / path / speed_profile / end_position / final_composition / motivation；`trigger` 引用真实事件或 Beat，**“镜头慢慢推进”本身不是动机**。
- 普通运动的开始不早于触发事件；预判运动显式标 `trigger_relation=anticipatory` 并写明观众目的。
- 焦点交接（`focus_design`）、声音关系（`sound_relation`）按需写，写就要能执行。
- **剪辑关系写在镜头之间**（在自然语言导演设计和镜头提示词中说明，不再写入 `edit_relation` JSON）：动作匹配、视线匹配、正反打、反应镜头、道具插入、声音先行、信息揭示、心理性跳切、时间跳跃或平行剪辑。每次切换回答：切之前观众看到什么，切之后又多知道了什么。一个反应镜头可能比连续三个推进镜头更有价值。
- **制作可行性**：同场景共用视觉资产，同一人物跨场景保持身份与造型，道具的出现、交接、损坏、消失有事件依据，多人戏提前规划位置与出入场；计划要能看出重复建景与不必要的素材生成。
- **成片反馈**：有真实视频才做成片评估；无视频必须写 `NOT_RUN`，`NOT_RUN` 永不解释为 PASS。

## 持续状态与共享摄影执行补充（现行）

摄影由共享 h3-camera-director 与短剧导演协同，落实现有 Shot/camera/composition，不产生第二个摄影计划。锁定机位也必须说明物理观察位置、构图及选择理由。先按 Scene 世界布局定位人物，再按镜头推导画面左右；镜头不能改变身体支撑。动作发生后的持续表演事实写在自然语言母稿与后续原生提示词中；`blocking.state_timeline` 只记录需要真实参考图绑定的稳定视觉状态资产，不保存姿态/位置文字，也不派生 Job handoff。具体合同见 references/generation-continuity-policy.md。先比较当前引擎下合并不必要的独立采样窗口是否合适，不为减少数量牺牲叙事或控制。每个同场景接缝明确真实连续性实现，不能因生成方便退回默认人物姿势。

按[节奏与兑现](short-drama-directing.md#节奏与兑现)落实整集风格。

## 8. 武打、特效与特摄（可选）

有实质对抗或特效表现的 Scene 才写，普通对白戏不写。**适用性由导演按 Scene/Shot 作语义判断，不由脚本按关键词触发**：看动作是否真的改变人物状态、力量关系或后续行动，是否形成攻击—回应—接触结果，或是否存在触发—传播—衰减的特效因果。舞台挥剑表演、舞蹈道具、口述回忆、比喻性打斗不算武打；没有明说“武打”的真实交锋仍应选择。**动作链只属于实质武打/近身对抗等细分剧情**：普通文戏即使有端碗、放下、递物、走位、坐下等日常动作，也按剧本级“人物做什么 + 表演/反应 + 分镜运镜”写，不写动作链、不套攻防六阶段、不生成动作分解宫格；持物动作必须写清道具随手移动或落到支撑面/交接后松手，禁止手放下而道具悬空。详见[短剧动作观](short-drama-directing.md#短剧动作观)。用 `knowledge browse --route drama` / `task.drama_direction` 查模块入口，仅需定向注入时才写项目 `knowledge_policy.select` 与相关镜头 `knowledge_refs`；模块选择只授权读取和判断，不代表必须生成完整事件表，只写本场真实发生的部分。判断方法读 `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md`（六阶段攻防链、八类动作、兵器/机甲实体与战损）与 `VFX-DIRECTING.md`（六层特效、因果、世界规则、冲击帧边界），风格参照 `references/style-packs/` 三套风格包；术语与实例检索可用 `knowledge search --library combat "动作或特效机制"`。

- **动作链**：`scenes[].combat_events`（`CBT-*`，Scene 时钟）写清 `actor`、`targets`、`action`、可选 `phases`（`stimulus`/`preparation`/`drive`/`contact`/`impact`/`recovery`）、`support`、`weapon_refs`、`contact`、`outcome`、`state_after`、`follow_up_ref`；`trigger_ref` 指向真实刺激事件/Beat/前序动作。
- **特效**：`scenes[].vfx_events`（`VFX-*`）写 `trigger_ref`（真实因果）、`layer`（L1 前景–L6 大环境）、`source`、`behavior`、`attached_to`、`occludes_action`、`sound_refs`；同一动作的阶段有不同特效行为；世界规则（轻功/魔导/机甲惯性/特摄爆炸）写入 `director_intent.execution_intent`，不在每镜临时换规则。
- **实体登记**：兵器/关键实体在 `blocking.prop_states` 写唯一 `asset_id`、`holder`、`grip`、`state` 与 `droppable`/`transferable`/`holsterable`/`breakable`/`vfx_attached`；机甲部件损伤与战损用 `asset-registry` 状态版本（`variant_of`/`state_key`/`effective_scope`）与 `blocking.state_timeline` 继承，不新建机甲资产库；每镜正文的兵器数量与持有手守恒。
- **冲击与声音**：精确 2–3 帧顿帧/剪影反相冲击帧/变速只在成片审核后走编辑路线，不默认与模型生成叠加；`sound_events` 用 `trigger_ref` 指向 `CBT-*`/`VFX-*`（见 `audio-direction.md` §3.1），对白清晰优先，音频路线按项目实际能力选择。
- **脚本只验事实**：`drama_timeline.py` 只查事件时间是否落在 Scene 时钟内、阶段是否重叠/越界、引用 ID 是否存在、`weapon_refs` 是否已在 `blocking.prop_states` 登记；不判断动作好不好看，也不按关键词强制任何场次写这些字段。是否需要武打/特效知识由导演在 `creative_context.knowledge_policy` 和 `drama-plan.json` 的现有声明中负责，不另建第二套判断产物。

## 原著进入视频的改编取舍

只在未确定改编方案时处理。已有剧本或用户锁定的事实直接继承，按用户选定的忠实度与所需节奏决定变化。小说提取提供原文证据，以下方法由本片导演在同一设计内选用。

- **拆章取爽点**：通读全文，按剧情节点切出完整的戏剧事件；标出每章的情绪高点、揭示与反转。
- **叙述转媒介**：小说里的心理、议论、概括性叙述要换成短剧能承载的媒介，**按内容选媒介，不是全部改成动作**——可用人物行动及其后果、对白、旁白、主观视角镜头、环境意象、沉默、声音。只有"心理活动导致了可见的选择或后果"时才转成行动；细腻的内心活动可以保留为旁白或意象，不为视觉化把心理全改写成动作。
- **人物场景合并**：同功能的次要人物、同类场景可合并，减少资产与转场成本；合并记为改编决定。
- **单集化切分与卡点**：把事件排进集/段，按叙事目标选择悬念、兑现或余韵。
- **台词口语化**：书面叙述转成能说的台词，程度按用户选的改编忠实度；落笔就从能读出声、人能说出口的口语初稿写起，不先写书面金句再改（生成写法与复改边界见[去 AI 味写作规范](../../../references/writing-anti-ai-slop.md) §2、§5）。
