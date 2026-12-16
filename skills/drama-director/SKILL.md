---
name: drama-director
description: AI-native short-drama director. States a verifiable directorial thesis, recognises the work format, builds the series and episode story engines (optional series layer, hook types, expectation tracking), models scene events and audience cognition, analyses the scene on one authoritative timeline (performance, dialogue, sound, camera on the same clock), co-designs performance/blocking/camera/focus/edit/sound per beat with vertical and horizontal grammars, directs the whole soundtrack (voice profiles, vocal modes, sound events, ambience, diegetic music, audience score) because H3 generates picture and audio together with no post-dubbing, and compiles scenes into Jobs with a seven-track timeline (Scene clock authoritative, Job-local times derived). A Job may carry one or several real shots. Editing relations live between shots; each Job declares what it must carry over (continuity_mode), how its seam is realized (normal reference by default; an uninterrupted shot beyond the locked engine's single-pass window uses the engine's real continuation path — ComfyUI AddGuide or Tela windowed_long_video), and what sound state must be re-established (audio handoff). A Job boundary is not a cut, and picture continuity is not sound continuity. The plan is reviewed in one round (advice only), confirmed by the user when they choose to, and the written output may be format-checked; no gate blocks H3 prompt writing. Produces task/drama/drama-plan.json (drama-director-plan/v2), task/episode-master.md and per-Job contexts. The model writes everything first, then runs the stage gate via the unified entry (python scripts/h3av.py check --stage design, then --stage prompts) that enforces the artifact contract and checks output format; scripts never judge the directing. Never outputs image storyboards; fixed camera, silence and slow pace are legitimate directorial choices.
---

# drama-director —— AI 原生短剧导演（AI-Native Drama Director）

## 阶段执行卡

先核对完整原剧情、人物资产和改编边界，再读全剧设计与验收规则。把人物意图、台词、反应与摄影调度落入 task/drama/drama-plan.json，按 Job 时间轴复核并执行 design 检查。


> **上游边界**：本 Skill 接收已经成立的故事/剧本。用户只有一句话、人物、世界观或片段时，先走 `skills/story-developer/SKILL.md`；故事开发不写 Scene/Shot/Job、不写 H3 提示词，交棒后再由本 Skill 做整集导演。**本 Skill 不替用户从空白创意写故事，也不把“先列 Job”当成故事开发。** 接收完整剧本时先复述并继承其人物、事件、关键对白、结局与交付级别；导演不重新编剧。若剧本不成立，说明原因并退回 `story-developer` 修，不在导演层静默改人物、事件、对白或结局。
>
> **导演前检查（强制，规则 C）**：如果收到的只有一句话、人物设定或角色图，先查 `story/00-package.md`（或用户提供的完整剧本/故事包）。没有故事包、没有完整剧本、也没有已确认的故事核心时，**退回 `story-developer`，不得自行补写完整故事后继续出片**。全自动、无人值守、角色图很多，都不是绕过故事包的理由。

> **核心原则：先理解再设计——导演命题 → 故事与观众模型 → 表演/摄影/剪辑协同设计 → 模拟与独立评审 → 编译执行。**

> **导演主权 + 提示词 Integrity Rev.1（生成前）**：主权制度 `core/quality/director-sovereignty.md`（提示词主窗口亲自写完、禁止 fan-out 子代理代写；导演设计唯一权威，样板合格才继续逐批写）、提示词规范 `core/quality/h3-prompt-integrity.md`、审计指令 `core/quality/prompt-self-audit.md`。G1 设计与本轮范围不完整就不开写；每批 Job 写完跑 G2 对照母稿审计（人物站位/视线/OTS/对白对象/道具状态/空间反应 + 九项内部结构），全部完成后跑 G3 全片一致性；BLOCK/FIX 先做最小修复再构建。生成后按短剧创作契约独立审核实际音视频。本模块只给业务特有检查点，语义质量交独立审计 AI，脚本不按关键词判。
> 拉片知识、决策卡、固定片型、100 分评分卡**不是活动流程**：它们退为可按问题读取的研究证据（§9），不决定镜头怎么拍。

## 短剧 Job 生成与独立审核

按 [短剧创作契约](../../references/drama-creative-contract.md) 准备原文、人物资产、技法依据与验收标准。新短剧每个 Job 用 tools/drama_session.py 调用生成与独立审核，宿主直接写作也要将同一份完整 context 传给两次独立调用。G7 在 Scene 台词事件上标注同步关系，G8 关联人物、摄影和构图，固定机位与有触发的复合路径均可。成片审核只用对应真实音视频，缺片记 NOT_RUN。独立评审保留证据，风格建议不扣结构分。

## 1. 工作方式：AI 做创作，写完只跑一次测试

你的时间花在读懂故事、写计划、写母稿、写提示词上。创作全程不跑脚本、不等 PASS；阶段交付边界必须过统一入口门禁。计划写完：

```text
python scripts/h3av.py check --project . --stage design
```

提示词全部写完：

```text
python scripts/h3av.py check --project . --stage prompts
```

它先按产物合同查存在/数量/命名/引用，再报 JSON、字段族、编号顺序、时间码、标签角色与版本位置；BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，PASS 才算阶段完成（格式层单独 PASS 不算）。`INCOMPLETE` 只是提示计划已有、`prompts/jobNN.md` 还没写，**不是审批失败**，也不阻止继续写。`--stage prompts` 还要求 `task/prompt-audit.md` 的 G1/G2/G3 结论为 PASS；未执行或未解决 BLOCK/FIX 不得通过。

| 你写什么 | 脚本核什么 | 谁来判断内容 |
|---|---|---|
| `task/creative_context.json`（`route: drama`、`unit: episode NN`、已读 Skill 列表、物料、`execution.engine`） | 不核 | 你自己开工前对照本 Skill |
| 整集 `task/drama/drama-plan.json` | JSON 是否合法、字段族与 Schema 结构、编号引用是否指向真实 Shot、时间码与 `continuity_mode` 字段是否成形；**不检查合同/Canon 文件是否存在，不读能力状态** | 计划是否符合 schema、编号引用、时间轴、交接是否衔接，由你按 schema 写全，评审核对 |
| 独立评审一轮，用户在 `task/approval.json` 确认计划（可选） | 不核 | 评审只提建议；用户确认是偏好记录，不是写作前置 |
| `task/episode-master.md` 与 `prompts/jobNN.md` | 格式：编号顺序与数量、时长与版本、字段族、时间码、标签角色、图片引擎字段；entry/outgoing 两句只报 note | 剧作、表演、镜头与剪辑归评审 |
| `project.json` 与工作流 | 不核；环境自检属于执行流程，由 `runner/run_all.py --check` 在提交前自动执行 | — |

- **失败处理**：报告里有格式错误，按文件与字段位置修改；没有创作问题就不必改。不要为了让脚本变绿去改创作判断。
- **脚本不替你把关计划内容，也不签发批准。** JSON 写错会在编译 Job 上下文时报错；字段缺失、交接是否成立，按 schema 写全并由评审核对。
- 编译 Job 上下文用 `python tools/build_drama_job_context.py task/drama/drama-plan.json --all-jobs`，每个 Job 生成 `task/generation/contexts/<JOB>.json`。它把能力状态如实写进上下文，不拦截。
- 艺术自检材料用 `python -I -X utf8 -B dance-quality-system/build_review_request.py --route drama --project <项目目录> --write` 生成一次（§11）。
- 报告代码速查：`E_DELIVERY_MISSING` → 计划已有、`prompts/jobNN.md` 未写；`E_NAME_SEQUENCE / E_COUNT_MISMATCH / E_DURATION_MISMATCH / E_VERSION_MIXED` → 修编号、时长与版本；`E_FIELD_CONTRACT / E_TIMECODE / E_LABEL_ROLE / E_PLANNING_RESIDUE` → 修格式；`N_*` 与 `NOTE` 是建议，不是失败。

## 2. 创作单位是整集（Whole-Work-First，最高优先级）

规范原文：`core/quality/whole-work-first.md`。

- **创作单位是整集**，不是某个固定秒数的片段。单次生成上限由已锁定引擎决定：ComfyUI 每 Job 15 秒；Tela `single_pass` 651 帧（约 27.125 秒/24fps），更长走同一 Job 的 `windowed_long_video`（单 Job 可任意长，当前工程防呆上限 600 秒）。某个 Job 超过对应引擎上限就是错，无论用户怎么说。
- **单次生成做不出超过引擎单窗上限的长镜头。** 用户要 30 秒不剪切：ComfyUI 下切成 2 个 ≤15 秒的 Job，只有导演明确要求“同一不中断镜头”时后段才显式走 `MiniMaxH3AddGuide`；Tela 下 30 秒仍是同一 Job，声明 `render_strategy=windowed_long_video`，由构建期按 `17j+5` 网格分窗，不拆 Job、不用 AddGuide。普通换机位、换景别、反应镜头按普通参考图和剪辑设计完成，不默认续接。判定见 `references/generation-continuity-policy.md`。把 40 秒写进 ComfyUI Job 的 `duration_seconds`，是这条业务最容易被带偏的地方，必须当场改成引擎允许的执行结构。
- 开工时一次性注入：导演/剧作/人物/场景/摄影/连续性/提示词各 Skill 的**原文有效指令**、本集全部剧本与人物场景资产、对白与声音资料、上一集结尾帧、引擎能力。
- 一次性完成整集：剧情与戏剧结构、节奏与情绪曲线、人物行为变化、全集台词、场景与镜头调度、摄影与转场、服装道具环境连续性，写成 `task/episode-master.md`（从本集第一帧到最后一帧的连续母稿）。
- 母稿完成后即可按镜头完整性与 H3 时长切成 `prompts/jobNN.md`；不等待评审批准。切分只能继承：上一段出口状态（位置/姿态/动作/服装/光线）、本段真实对白与时间位置、下一段入口；**不许重新编剧、改人物行为、重排镜头**。
- 上一段实际生成帧可以作为下一段普通参考，但必须**逐项判断继承什么**：空间/陈设/光线是一类，人物身体状态（坐姿、手位、支撑、朝向、道具）是另一类。需要身体状态时，用 `runtime_refs` 显式截 `start` / `end` / `seconds` 的帧，作普通 `<Picture N>` 软参考，并标注“上一段生成帧”，不得当作新的人物或场景主参考。每一张图写明它只提供什么，不继承机位、构图与精确姿态；不得把自动末帧链当成硬关键帧。
- 引擎装不下母稿设计时（例如工作流只吃图参考），在母稿阶段就改写并写明损失，不在切分时谎称无损。

## 3. 评审分工

脚本只查产出格式（见 §1）。剧情、人物、分镜叙事、连续性归**独立评审**（另一个 AI 会话，`reviewer_type=self_review` 不满足独立性），维度与证据要求见 `reviews/`（`drama-review` / `character-review` / `storyboard-review` / `continuity-review`）。评审只跑一轮，只提改进建议：`REVISE` 和 critical 都不阻断流程，是否采纳由用户决定。评审产物用 `review-report/v2`；没有评分就是 `UNSCORED`，不是失败，也不是通过——它只是没有分数。**这里说的是艺术评审；G1/G2/G3 提示词一致性审计不在此列，仍按 §14/导演主权文档执行，BLOCK/FIX 未解决不得构建，也不能用艺术评审替代 G1/G2/G3。**

机检与评审的分界是**能不能只从格式判定**：文件名、数量、时长、字段族、时间码、编号顺序由脚本阻断；台词是否逐字、声音字段句数、交接锚点、风格词、脸部是否可读、旁白是否真的闭口、画外空间是否可信、美术是否落地、表演与剪辑是否成立，全部只记 note，结论归独立评审。不要为了覆盖率继续加正则门禁——关键词命中不能证明一个镜头成立，关键词缺失也不能证明它不成立。

## 4. 权威链

```text
用户合同（L2 权威，task/common/user-contract.json）
  → task/drama/drama-plan.json（drama-director-plan/v2，本路线的设计合同）
  → 独立评审一轮（只提建议）
  → 用户确认 task/approval.json（可选记录，不是闸门）
  → 能力登记 task/common/capability-registry.json（执行层能做什么，事实陈述）
  → 每个 Job 的上下文 task/generation/contexts/<JOB>.json
  → H3 提示词（读取计划与上下文即可，无批准前置）
```

- 三个概念分层：**戏剧场景（Scene）/ 镜头（Shot）/ 生成任务（Job）**。一个 Job 可以承载一个或多个真实镜头（`shot_refs`）；时长上限来自已锁定引擎的真实能力（ComfyUI 单 Job 15 秒；Tela `single_pass` 约 27.125 秒，`windowed_long_video` 单 Job 可任意长，当前工程防呆上限 600 秒），不是艺术规则。
- **不变式**：用户原话、参考图逐维权威、Canon 事实、工作流真实能力永远优先于导演创意。要分清两件事：**原著事实不能冒充，创作提案可以新增**。小说没有写到的闪电、倒影、环境声、象征性道具、光影设计，只要服务于戏剧表达并且在用户选定的改编忠实度（`adaptation_fidelity`：`strict` 不新增剧情元素，`light` 可加视觉与过场，`fast` / `free` 可加原创内容）之内，就是正当的导演工作；把它们写进计划的导演决策并标明是新增，不写成原著事实。禁止的是无依据地乱加，以及超出用户授权范围。
- **七轨时间轴**（actor/performance/dialogue/reaction/camera/composition/sound）允许真实重叠——边推文件边说话、边走边说都是合法结构；不存在“五项容量加法”。**时钟只有一个权威源：`scene_timeline`（Scene 时钟）。** `job.timeline` 是编译器按 Job 窗口裁切换算出来的局部视图（`t_Job = t_Scene − t_JobStart`），导演不再手写第二套时间轴。
- **五个创作层级**（方法见 `references/short-drama-directing.md`）：系列（多集项目才启用）→ 单集 → 场景 → 镜头 → H3 执行。上层决定下层，下层不反过来改上层；单集短篇不强迫建立系列圣经。
- **Job 边界不等于剪辑边界（硬规则）。** 剪辑关系写在 Shot 与 Shot 之间（`edit_relation`，场景的第一个镜头写 `scene_opening`）。每个 Job 写 `continuity_mode`，说明它必须承接什么——`scene_opening` 没有前序状态；`same_shot_continuation` 要接上姿态、动量、机位、构图、位置与道具；`same_scene_new_angle` 只承接空间位置、朝向、眼神、道具与表演状态；`time_jump` / `location_change` / `reaction_shot` 各按方法文件 §6 的表。**视觉上怎么接是另一个决策**：只要不是彻底硬切到新场景/新时间，就必须判断是否用 `runtime_refs` 显式截取上一段有意义的身体状态帧作普通参考，哪怕本段换机位；空间参考与身体状态参考可以同时存在。普通参考是软约束，不冒充首尾帧或原生时间码关键帧。只有超过已锁定引擎的单窗上限且明确要求同一不中断镜头时，才走该引擎的真实续接路径——ComfyUI 拆 Job 并启用 `MiniMaxH3AddGuide`，Tela 在同一 Job 内声明 `windowed_long_video`。完整规则见 `references/generation-continuity-policy.md`。`seam_method` / `tail_frame_chain` / `keyframe_reconstruction` 不再作为新项目的必填字段。
- **画幅有各自的摄影语法。** `episode_engine.format` 为 `vertical` 或 `horizontal`：竖屏用上下纵深组织人物、近景与局部保证手机可读；横屏用横向空间、双人同框、过肩与正反打。不设景别配额，不规定切镜频率。

## 5. 导演计划：你要回答的问题

每个阶段有输入与完成条件；评审发现问题就回到对应上游阶段。

**开工前检查上游故事包**：先确认 `story/00-package.md` 存在，或用户提供了完整剧本/故事包。只有一句话、人物设定或角色图时，不得直接进入故事世界建模；先退回 `story-developer` 完成故事方向、人物关系、冲突、信息差与剧本。故事包里的 `user_confirmation: not_obtained` 不是阻断条件，但必须在导演计划中保留其假设与未解决风险，不能把它改写成用户已确认。

**故事世界建模**（写入 `story_model`）：每个角色——外在目标/深层需求恐惧/当前策略/底线/知识状态（knows-believes-hides-unknown）/关系状态；每场——进入状态、因果链（`EV-*`：cause→action→consequence）、关键刺激与反应。完成条件：主要角色的行为能解释为目标和策略的结果。

**观众认知建模**（写入每场 `audience_state`）：观众此刻知道什么/怀疑什么/不该知道什么/注意力应落点；`reveal_plan` 记录每条关键信息的计划揭示点与**不得提前暴露**的边界。完成条件：揭示次序有依据。

**导演命题**：每场先写一句可验证的命题（`directorial_thesis`）：观众先注意到什么、何时意识到什么、最终如何重新理解人物。允许朴素方案——**固定机位、静默、慢节奏不是缺陷**；不为“有创意”强行加运动、前景、光效。

**全片判断**：在命题之前先读 `references/film-directing-knowledge/DIRECTING.md`，用 Spine、戏剧块、支点、类型合同、视点与封闭/开放形式作出选择；能落进 `directorial_thesis` 的可选字段（`spine` / `type_contract` / `point_of_view` / `form` / `fulcrum`）就落，不另建导演 JSON。类型合同决定视觉与节奏基准，不是海报上的标签。

**作品形态与故事引擎**（写入 `episode_engine`）：先判作品形态（竖屏连续 / 横屏 / 单集短篇 / 多集 / 改编 / 原创），画幅、单集时长、集数、叙事节奏、单 Job 容量是五个不同参数。单集按 开场建立期待 → 人物行动 → 升级改变观众理解 → 情绪兑现 → 集尾改变下一步期待 来设计；分清信息悬念、行动悬念、情绪悬念三种钩子；用 `expectation_ledger` 追踪承诺过的期待有没有回收，不要求每集一次反转。多集项目把整部剧的故事引擎（戏剧前提、主角驱动力、对抗机制、人物弧、长期悬念、线索账本、关系变化）写成一份独立文件，用 `series_context_ref` 记录路径和哈希，每集不复制正文。

**场景事件链**：关键转折按 刺激 → 意图 → 策略 → 可见行为 → 对手反应 → 关系变化 → 观众认知 推导。人物可以通过沉默、回避、微小反应和行动策略产生强烈戏剧效果，不靠一直大喊或快速动作。

**时间轴分析（写在 Shot 与 Job 之前，六步）**：① 剧情时间预算——每场起止、Beat 的触发/行动/反应/结果、动作与对白所需的真实时间、停顿与沉默；不按字数机械配秒。② 人物表演时间轴——每个人物每一刻在做什么、看哪里、是否在聆听，允许并行。③ 对白与声音时间轴——逐句标说话者、画面内外、声源方向、是否需要口型、是否重叠、是否在窗口末尾被截断。④ 摄影机时间轴——机位与运动挂在同一事件坐标上，写清触发点。⑤ 音画联合时间轴——每个声音绑定触发它的动作，声床、非语言人声、画内音乐、观众配乐各有进出。⑥ 冲突检查——台词是否被切碎、聆听时是否已切走、声画是否提前/滞后、环境声是否无故中断、动作是否做得完。方法原文与判据见 `references/short-drama-directing.md` §5.5。

**协同设计**：每个 Shot 回答——观众看谁、哪些事实必须可见/必须暂不暴露、演员的可见动作与状态变化、摄影机立场（objective/subjective/hybrid 及理由）、是否移动/为何此刻移动、构图与信息关系、切点带来什么新信息、**这一镜的声音提供什么（对白方式、音效触发、声源方位、与上一镜的声音交接）**。结构字段见 `schemas/drama-plan-v2.schema.json`。

**声音设计是导演的一等信息（没有后期配音）**：对白、旁白、画外音、呼吸、环境声、动作音效、画内音乐与观众配乐全部由 H3 在生成时完成，不安排后期配音。每个发声角色建一份 `voice_profiles`（声线跨 Job 稳定）：同一角色同一语言只有一个 `base`；年龄/伪装/设备用有 `scope` 的 `variant`；跨语言可共享 `voice_family_id`。固定 `voice_description` 在每个独立 Job 逐字复用，`description_hash` 由 `tools/voice_profile_hash.py` 生成；情绪只写 `delivery`，不改基础音色。`<Audio N>` 只作音色参考时写 `reference` 并绑定目标 `(Sx)`，不得把参考音频的原台词或整轨当成本段内容；模板没有音频槽位时不得假装已注入。每条台词声明 `vocal_mode`（on_screen_dialogue / off_screen_dialogue / voiceover / device_playback / singing / group_vocal）与 `delivery`（情绪、强度、语速、呼吸）；每个声音事件写进 `scene_timeline.sound_events`（来源、触发、方位、距离、声学质感、同步要求）；每场写 `audio_direction`（声床、画内音乐、观众配乐、空间声学、混音层次、静默策略）。旁白用官方句式并写明画面人物闭嘴；画外对白与旁白不能混用；画内音乐不能写进 `non_diegetic_music`。方法见 `references/audio-direction.md`。

**编译 Scene → Shot → Job**：`scene_timeline` 七轨全部用 Scene 本地秒 `[start, end)`，这是唯一权威事件源；Job 只写 `scene_time_range: [start, end)`（相邻不重叠、不留未声明空隙）与 `duration_seconds`（按已锁定引擎上限取整秒：ComfyUI 4–15；Tela `single_pass` 4–27；Tela `windowed_long_video` 单 Job 可任意长（当前防呆上限 600 秒），并带 `render_strategy`），编译器负责减去起点、裁切窗口并生成 Job 本地时间轴。Shot 用 `scene_start` / `scene_end` 标出自己在场景里的位置。Beat 的 `time_hint` 也是 Scene 时钟。对白文本唯一权威在 `dialogue_lines`；事件的 `character_id` 必须等于该 `line_id` 的说话人。相邻 Job 的 `handoff_out → handoff_in` 必须衔接人物 position/orientation/pose/gaze/motion、持物 state/holder/location、机位与 world，**并且 `audio` 必须逐字一致**——视频续接只续画面，不续声音。人物的服装/妆发/伤势/年龄/伪装走 `appearance_state_asset_ids`，跨边界变化必须用 `appearance_transition.kind + reason` 说明；旧状态不因 reference-map 自动继承而续期。

**确认**：修订后 `plan_version += 1`。评审一轮的意见由用户决定是否采纳；用户确认记录写在 `task/approval.json`（`{artifact, sha256, confirmed_by, at}`）。计划一旦改动，哈希就变，原确认自然失效，需要重新确认——不写 `status=approved`，也不靠脚本拦截。

**能力登记（事实陈述，不是放行依据）**：每个 Job 的 `h3_mode` 对应能力 ID `video.h3.<mode>`，目录只登记 `video.h3.ref2va`、`video.h3.fl2va`、`video.h3.i2va`、`video.h3.l2va`、`video.h3.t2va`（Ref2VA → `video.h3.ref2va`），不得自行拼出未登记的模式 ID；其中 T2VA 目前只有提示词字段族、没有模板/构建路径，硬请求必须 blocked，不能当 ready；`execution.engine` 对应 registry 的 `provider`；`verified` 只表示该 provider 下用这个模式真实生成过，并带 `evidence`（视频文件 + 运行记录）、`verified_at`、`model_id`。模板见 `examples/drama/capability-registry.json`。**提示词或计划里的“低机位/环绕/甩镜/复杂动作”永远不触发能力需求，也不是能力证据**——那是艺术实现质量，由成片评估判定。**你不得根据提示词、模型名或理论规格写入或升级 `status`；C1–C4 之类等级不进 `status` 字段。** 编译 Job 上下文时只把这个状态原样写入并提示一次。

## 6. 表演设计

**表演素材库**：涉及人物情绪、面部特写、微表情或潜台词时，读取 `references/human-performance-expression-library.md` 原文。素材库提供的是表演语言，不是统一答案——先根据人物动机与戏剧情境作出表演判断，再从库里挑具体面部与身体行为：同样委屈，可以低头忍泪、强撑微笑，也可以眼神转冷。把选中的细节写进现有字段即可：`beats.stimulus`（为什么变）、`character_intentions`（想要什么）、`tactics`（隐藏还是表达）、`visible_actions`（可见表演）、`performance_events.visible_behavior`（眉眼、唇颌、呼吸、生理反应）、`reaction_events.behavior`（对手反应）、`state_change`（关系变化）。跨 Job 用 `handoff_out.prompt_anchor` / 下一 Job 的 `handoff_in.prompt_anchor` 保住可见表情状态，两句必须逐字一致；角色级外观状态写 `handoff.characters[].appearance_state_asset_ids`，变化必须用 `appearance_transition.kind + reason` 说明。不让上一段强忍泪水下一段突然灿烂微笑。不新增 `facial_expression` 字段，不把九阶段情绪链当成所有人物必走的公式。

**表演判断依据**：先读 `references/film-directing-knowledge/ACTING.md` 判断目标、障碍、策略、表演拍与可见行为，再回素材库挑具体细节；素材库是词汇，不是判断。空间调度与多人关系先读同目录 `BLOCKING.md`，写进 `blocking` 现有字段，不另建站位文件。

- Beat 是“戏剧状态发生变化的最小有意义单位”——不是每句台词一个 Beat，也不要求每个 Beat 切镜。
- 关键转折的 Beat 必须成立：`stimulus → visible_action → opponent_response → state_change`；微小 Beat 可简化，但**不得只有“紧张”“愤怒”这类抽象情绪**——要写可见的身体行为。
- 每个位移写当下动机（`blocking.movements[].purpose`），“靠近=亲密”“后退=恐惧”一类的全局映射不存在。
- 表演事件引用真实刺激（`stimulus_ref`/`trigger_ref`），不为“有动作”添加无因果行为。

### 6.1 导演式英雄特写开场（可选）

当人物登场需要一个表情/眼神钩子，或观众必须先记住这张脸和这身造型时，读 `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md`，判断是否启用 `opening_hero_keyframe`。它不是每集必做，也不替代开场事件。

- **适合**：人物首次登场需要视觉记忆点；开场用一个表情制造悬念/关系张力；原参考图不适合直接当首帧；整部作品需要统一人物视觉身份。
- **不适合**：故事必须从事件/动作过程开始；开场关键是环境或多人空间关系；特写会打断因果；已有镜头设计已经足够。
- **设计内容**：主视觉焦点、头部朝向/肩线/手部关系、眼神与微表情、物理机位与特写范围、前景/背景层次、开场后的动作或剪辑出口。机位按真实高度、距离、支撑位置和构图写。
- **必须有后续**：开场特写要能接到下一拍（眼神变化→转头→镜头拉开→进入事件），不能只是静态海报。
- **接线**：生成图登记 `reference-map`；原生首帧只在模型 `first_frame_anchor: native` 且模板接住 `first_frame` 时声明，否则只能作为普通 `<Picture N>` 软参考；后续 Job 不继承特写裁切和姿势。

## 7. 摄影机设计与成片反馈

**判断依据**：机位、切点、光线与声音的联合设计先读 `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md`；多人关系线与越轴判断同目录 `BLOCKING.md`。背景、光比、镜头家族是 P1 声明的一部分，单镜只改真正变化的一维；提示词仍只写可观察结果，不写硬件档位与角度数字。

- `locked`：必须写 `locked_rationale`——固定机位让观众看到什么、为什么不动更好。**锁机位是满分方案，不是偷懒。**
- `moving`：必须有 start_position / trigger / path / speed_profile / end_position / final_composition / motivation；`trigger` 引用真实事件或 Beat，**“镜头慢慢推进”本身不是动机**。
- 普通运动的开始不早于触发事件；预判运动显式标 `trigger_relation=anticipatory` 并写明观众目的。
- 焦点交接（`focus_design`）、声音关系（`sound_relation`）按需写，写就要能执行。
- **剪辑关系写在镜头之间**（`edit_relation`）：动作匹配、视线匹配、正反打、反应镜头、道具插入、声音先行、信息揭示、心理性跳切、时间跳跃或平行剪辑。每次切换回答：切之前观众看到什么，切之后又多知道了什么。一个反应镜头可能比连续三个推进镜头更有价值。
- **制作可行性**：同场景共用视觉资产，同一人物跨场景保持身份与造型，道具的出现、交接、损坏、消失有事件依据，多人戏提前规划位置与出入场；计划要能看出重复建景与不必要的素材生成。
- **成片反馈**：有真实视频才做成片评估；无视频必须写 `NOT_RUN`，`NOT_RUN` 永不解释为 PASS。

## 8. 与共享 Core 的关系

- 事实只写进 `task/common/canon.json`（`source_fact` 必须有来源；`creative_proposal` 不得伪装原著）；本计划通过 `evidence_refs: CAN-*` 引用，不复制事实正文。
- 参考图权责分两层：`task/common/reference-registry.json` 逐维声明 `authoritative / reference_only / inspiration_only / forbidden`（共享 Core 启用时是权责裁决层）；`task/reference-map.json` 把同一权责落到每个 Job 的具体文件与槽位（构建实际读取层）。两层必须同向：map 不得把 registry 的 `authoritative` 维度降级或换图，registry 改了权责就要同步 map。计划的构图/机位描述**不得覆盖 `authoritative` 维度**。
- **图片是事实，提示词只声明映射。** 用户指定为主参考的图在其授权维度内就是外观权威：提示词写「哪张图对应谁、保留哪些维度」，不再用文字复述脸型、发型、发色、肤色、体型、身高、服装细节。只有用户明确要求改动时才描述改动项，并写一行 `APPEARANCE CHANGE`。缺字段、缺映射是错误；多写一段外观描写同样是错误，会和图片打架。
- 资产（锚点/状态图）引用 `AST-*`；canonical 锚点变更属于审批门动作。
- 重大取舍追加 `task/common/decisions.jsonl`（候选数量不是固定配额，低风险选择直接定但留一句理由）。

## 9. 知识的正确用法（研究证据，不是流程步骤）

拉片研究原文（`research-archive/drama-lapian-research/`，已移出活动 references 路径）、决策卡、物理机位词典降级为**非规范性参考**：

- 仅当导演存在明确的未知问题时按需读取；不存在“每场必须检索 2–4 条候选”的要求。
- 检索结果只是证据候选，不得自动决定镜头类型或运镜；采用时在 `technique_refs` 或 Decision 里留痕，原文不进 H3 正文。
- `DR-*` 规则编号、技法名、研究解释**永远不出现在 H3 提示词正文**。

## 10. 旧体系（migration-only，不是活动流程）

`director-plan` v1/v2/v3、D0–D6 阶段、`task/director_plan.json`、`knowledge_decisions`、100 分评分卡、A/B/C/对话戏片型、决策卡情境映射均为**遗留合同**：旧计划先用 `python tools/migrate_legacy_plans.py migrate <旧计划> --out task/drama/drama-plan.json --report <报告>` 单向迁移（输入只读、`dropped` 必须为零、迁出即 `needs_review`，**旧 approve 不自动继承**），再按 §1 写完、跑一次测试脚本。新任务禁止再产出 v1/v2/v3 计划或旧评分卡字段。

## 11. 写 H3 提示词：成稿规则（测试脚本核的就是这些）

> **模式先定（写正文前第一步）**：先按 `model-plan` 的 `profile_id` 与 Job 硬需求定 `h3_mode`，再按 `h3-multimodal-prompt` §1 选字段族；参考图数量只影响 Ref2VA 内部的槽位，不单独决定模式。Job 的 `h3_mode` 必须与正文字段族一致：Ref2VA 只能写六段（`subject_definitions → summary → retention_analysis → detailed_description → overall_soundscape → non_diegetic_music`），其余模式只能写 `integrated_multimodal_description` 三段族。

> **导演判断怎么进正文**：按 `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` 的 H3 落点表，把空间、表演拍、切点、光向、声源分别写进 `detailed_description`、`overall_soundscape`、`non_diegetic_music`；术语名（Spine、Fulcrum、Triangle）不进入正文。剧情目的留在 `summary`，参考权责留在 `retention_analysis`，不要把导演分析整段复制进提示词。

> **矛盾诊断（写正文前）**：按 `references/contradiction-audit.md` 检查镜头语法 / 动作与时间窗 / 运镜与动作 / 参考图权限 / 段间承接 / 声音与内容六类冲突。格式问题由测试脚本报告，语义冲突交评审并按用户确认的意见处理。

> **画面美术**：每一镜的画面基调（光向、软硬、光比、色温、色彩、景深、质感）按 `references/visual-art-direction.md` 的六个美术通道定；Scene 先定基调，Job 只承接、不另起一套。**每个 Scene 的 `art_direction` 五键（lighting/color/depth/texture/mood）必填**。

> **交接可执行**：每个 Job 的 `handoff_in` / `handoff_out` 必须带英文 `prompt_anchor`，相邻 Job 的 `out` 与下一个 `in` 必须是同一句；正文开头与 `SEGMENT ENDING` 逐字复述它。

> **艺术自检（格式检查通过之后、提交之前）**：投喂包里有——本业务导演台（`core/quality/director-stand.md` 的 `## 短剧导演台`）、导演计划与整集母稿（设计依据，用来核对设计有没有被真正执行）、全部 `prompts/jobNN.md`（评审对象）；用 §1 的生成器落成 `task/review-request.md`，单份自足、原文内嵌，**不带** Context、哈希、参考图。交给另一个 AI 会话（不是写提示词的人），一次读完全片、一次把待改点列全，回执固定 `task/art-review.md`、首行为第几轮：只做艺术判断——不评分、不编号、不建字段、不写条数；一行一条「哪一镜／原句／哪里不对／改成什么方向」；末句明写能不能往下走。写提示词的一方按回执修改，是否采纳、能否进入生成由用户确认。**格式全绿不等于艺术通过。**

> **字幕默认开启（短剧专属）**：短剧成片默认烧字幕；舞蹈与动作反推默认关闭。字幕只从 `scene.lines` 取：每行必须有 `text`、段内相对 `in`/`out`，由 Runner 生成 SRT/ASS 并在合并后烧录。导演层不写第二套字幕时间轴，也不靠 ASR 猜台词；没有台词行就不产出字幕。

## 12. 交付物清单（缺一不可进入 H3 提示词）

| 产物 | 路径 | 完成条件 |
|---|---|---|
| 创作上下文 | `task/creative_context.json` | 开工前自查：已读 Skill、物料、`execution.engine` 写全 |
| 导演计划 | `task/drama/drama-plan.json`（v2） | 按 schema 写全（含 `scene_timeline` 七轨、`voice_profiles`、每场 `audio_direction`、每个 Shot 的 `edit_relation`、每个 Job 的 `shot_refs` / `continuity_mode` / `handoff.audio`；不再要求 `seam_method`） |
| 评审报告 | `task/reviews/`（review-report/v2） | 独立评审一轮，意见已记录 |
| 用户确认 | `task/approval.json` | `sha256` 与当前计划一致 |
| 能力登记 | `task/common/capability-registry.json`（capability-registry/v1） | 如实登记：`verified` 的记录带真实证据 |
| Job 上下文 | `task/generation/contexts/<JOB>.json` | `python tools/build_drama_job_context.py <计划> --all-jobs`，每个 Job 一份 |
| 整集母稿 | `task/episode-master.md` | 先于任何分段提示词存在 |
| H3 提示词 | `prompts/jobNN.md`，由 h3-multimodal-prompt 按上下文产出 | 格式检查通过，用户确认可以进入生成 |

**清单之外不建文件**：逐镜分镜 Markdown、镜头表、人物小传、情节分析、自评与进度记录都不写——镜头设计只存在于 `drama-plan.json` 和 `prompts/jobNN.md`，取舍理由只有重大项才追加 `task/common/decisions.jsonl`。每个产物谁在读见 `core/quality/deliverables.md`。

**禁止**：计划未经用户确认就写最终提示词；一个 Job 的 `[Shot]` 数量与 `shot_refs` 对不上，或把互不相关的场景硬塞进一个 Job；把“电影感”“专业运镜”当要求写进提示词；把规则编号或中文规划注记写进 H3 正文；在写作过程中逐个运行校验脚本。

## 能力交接（DICI）

`drama-plan.json` 成立后，把 Job 级的功能需求写成 `task/capability-requests.json`：人物/场景/道具锚点、开场英雄特写、身份与服装参考、硬首帧/软参考、原生时间码关键帧、模型路线校验/编译、字幕与合并。每条只写能力 ID、`hard/preferred/optional`、输入资产、标准产物与下游；不写节点号、工作流文件名、Tela 参数或 `build-config`。

**Scene/Shot/Job 的戏剧调度、分镜设计与表演判断是导演主权，不写成 capability request。** 模型路线由 AI 导演选，请求只要求脚本校验并编译 `model-plan`。

运行 `python scripts/h3av.py capability resolve --request task/capability-requests.json --out task/capability-resolution.json --strict`。硬要求被 `blocked/unknown` 时不得写最终提示词或进入编译；`needs_confirmation` 必须先取得用户对付费/发布的明确答复。短剧导演保留 Scene/Shot/Job 的戏剧调度主权，不替功能 Skill 决定图像模型、引擎或工作流。
