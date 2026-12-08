---
name: drama-director
description: AI-native short-drama director. States a verifiable directorial thesis, recognises the work format, builds the series and episode story engines (optional series layer, hook types, expectation tracking), models scene events and audience cognition, co-designs performance/blocking/camera/focus/edit/sound per beat with vertical and horizontal grammars, and compiles scenes into Jobs with a six-track overlapping timeline and an explicit continuity_mode per Job. Editing relations live between shots; a Job boundary is not a cut. Passes structure validation plus independent review before any H3 prompt. Produces task/drama/drama-plan.json (drama-director-plan/v1), task/episode-master.md and per-Job contexts. The model writes everything first, then runs one script (tools/gate.py) that verifies the output and releases the execution flow. Never outputs image storyboards; fixed camera, silence and slow pace are legitimate directorial choices.
---

# drama-director —— AI 原生短剧导演（AI-Native Drama Director）

> **核心原则：先理解再设计——导演命题 → 故事与观众模型 → 表演/摄影/剪辑协同设计 → 模拟与独立评审 → 编译执行。**
> 拉片知识、决策卡、固定片型、100 分评分卡**不是活动流程**：它们退为可按问题读取的研究证据（§9），不决定镜头怎么拍。

## 1. 工作方式：AI 做创作，写完只跑一次测试

你的时间花在读懂故事、写计划、写母稿、写提示词上。全部写完后，整条路线**只运行一个脚本**：

```text
python tools/gate.py . --report task/gate-report.md
```

它自动识别路线，按顺序跑完适用于短剧的全部校验，一次报全问题；报告里的错误码就是修文件的依据。

| 你写什么 | 写完后它会核什么 |
|---|---|
| `task/creative_context.json`（`route: drama`、`unit: episode NN`、已读 Skill 列表、物料、`execution.engine`） | 必备 Skill 与物料是否齐全且有证据 |
| 整集 `task/drama/drama-plan.json` | 设计合同 + 结构门（schema / 引用 / 时间轴 / handoff / 授权哈希 / 审批） |
| 独立评审通过，计划 `status=approved` | 能力登记：每个 Job 的 `h3_mode` 在当前 provider 下有带真实证据的 `verified` 记录；随后**自动一次编译全部 Job Context** 并核对与计划一致 |
| `task/episode-master.md` 评审通过并切成 `prompts/jobNN.md` | 母稿先于分段；H3 字段族 / 引用 / 时间码 / 交接锚点 / 对白权威全部合法 |
| `project.json` 与工作流 | 交付文件齐全；环境自检属于执行流程，由 `runner/run_all.py --check` 在提交前自动执行 |

- **失败处理**：读报告里的错误码 → 修对应文件 → 再跑一次。不要为了让脚本变绿去改创作判断；创作问题回独立评审，数据问题修数据。
- **不手算哈希、不手抄门状态**：`creative_context.json` 里的设计文件 `sha256` 与 `gate.contract` 由它按真实结果回写。
- **不绕门**：`--no-capability-gate` 一类旁路参数只给迁移/调试，产出的 Context 会被判为 `CAPABILITY_BYPASSED`。
- 艺术自检材料用 `python -I -X utf8 -B dance-quality-system/build_review_request.py --route drama --project <项目目录> --write` 生成一次（§11），这是除测试脚本外唯一需要运行的脚本。
- 错误码速查（完整含义以报告为准）：`E_SCHEMA/E_ID/E_REF/E_TIME/E_TIMEBASE/E_AUTH/E_APPROVAL` → 修计划；`E_REGISTRY_*/E_CAPABILITY_*` → 修 `task/common/capability-registry.json` 或执行方案（§5）；`E_DIALOGUE_SPEAKER_MISMATCH` → 说话人与 `dialogue_lines` 不符；`STALE/MISSING_HASH/CAPABILITY_BYPASSED` → 计划改过后重跑；`E_SUBJECT_* / E_TIMECODE_* / E_AUDIO_* / PRM` → 修提示词。

## 2. 创作单位是整集（Whole-Work-First，最高优先级）

规范原文：`core/quality/whole-work-first.md`。

- **创作单位是整集**，不是 15 秒片段。15 秒是单次生成的**硬上限**，不是可谈的偏好：某个 Job 超过 15 秒就是错，无论用户怎么说。
- **"一镜到底"只能靠尾帧续接实现，不存在单次生成的长镜头。** 用户要 30 秒不剪切，就切成 2 个 ≤15 秒的 Job，后一条的首帧 = 前一条真实渲染出来的尾帧（FL2VA 链），并在两条里把机位、镜头、光向、人物走位写成同一套，接缝处不得改机位或换构图。把 40 秒写进一个 Job 的 `duration_seconds`，是这条业务最容易被带偏的地方，必须当场拒绝并改成分段链。
- 开工时一次性注入：导演/剧作/人物/场景/摄影/连续性/提示词各 Skill 的**原文有效指令**、本集全部剧本与人物场景资产、对白与声音资料、上一集结尾帧、引擎能力。
- 一次性完成整集：剧情与戏剧结构、节奏与情绪曲线、人物行为变化、全集台词、场景与镜头调度、摄影与转场、服装道具环境连续性，写成 `task/episode-master.md`（从本集第一帧到最后一帧的连续母稿）。
- 母稿评审通过后，才按镜头完整性与 H3 时长切成 `prompts/jobNN.md`。切分只能继承：上一段出口状态（位置/姿态/动作/服装/光线）、本段真实对白与时间位置、下一段入口；**不许重新编剧、改人物行为、重排镜头**。
- 上一段实际生成帧可提 2–3 张作为下一段参考，必须标注为“上一段生成帧”，不得当作新的人物或场景参考图。
- 引擎装不下母稿设计时（例如工作流只吃图参考），在母稿阶段就改写并写明损失，不在切分时谎称无损。

## 3. 评审分工

脚本只查合同：schema / 引用 / 时间轴 / handoff 声明 / 授权哈希。剧情、人物、分镜叙事、连续性归**独立评审**（另一个 AI 会话，`reviewer_type=self_review` 不满足独立性），维度与证据要求见 `reviews/`（`drama-review` / `character-review` / `storyboard-review` / `continuity-review`）。评审产物用 `review-report/v2`，交付线见 `core/quality/quality-bar.json`；没有评分就是 `UNSCORED`，不是通过。评审发现问题就回到对应设计阶段，建议 2–3 轮有边界修订，仍有重大问题标 `needs_human_decision`。

## 4. 权威链

```text
用户合同（L2 权威，task/common/user-contract.json）
  → task/drama/drama-plan.json（drama-director-plan/v1，本路线的设计合同）
  → 独立评审 → status=approved
  → 能力登记 task/common/capability-registry.json（执行层能做什么）
  → 每个 Job 的上下文 task/generation/contexts/<JOB>.json
  → H3 提示词（只消费已批准计划 + 编译上下文）
```

- 三个概念分层：**戏剧场景（Scene）/ 镜头（Shot）/ 生成任务（Job）**。一个 Job 通常承载一个真实镜头；时长上限来自工作流真实能力（默认 15s 是容量不是艺术规则）。
- **不变式**：用户原话、参考图逐维权威、Canon 事实、工作流真实能力永远优先于导演创意。要分清两件事：**原著事实不能冒充，创作提案可以新增**。小说没有写到的闪电、倒影、环境声、象征性道具、光影设计，只要服务于戏剧表达并且在用户选定的改编忠实度（`adaptation_fidelity`：`strict` 不新增剧情元素，`light` 可加视觉与过场，`fast` / `free` 可加原创内容）之内，就是正当的导演工作；把它们写进计划的导演决策并标明是新增，不写成原著事实。禁止的是无依据地乱加，以及超出用户授权范围。
- **六轨时间轴**（actor/performance/dialogue/reaction/camera/composition）允许真实重叠——边推文件边说话、边走边说都是合法结构；不存在“五项容量加法”。
- **五个创作层级**（方法见 `references/short-drama-directing.md`）：系列（多集项目才启用）→ 单集 → 场景 → 镜头 → H3 执行。上层决定下层，下层不反过来改上层；单集短篇不强迫建立系列圣经。
- **Job 边界不等于剪辑边界（硬规则）。** 剪辑关系写在 Shot 与 Shot 之间（`edit_relation`），每个 Job 声明 `continuity_mode`：`same_shot_continuation` 继承姿态、动量、机位、构图、位置与道具；`same_scene_new_angle` 只继承空间位置、朝向、眼神、道具与表演状态，景别与构图按剪辑意图变化；`time_jump` / `location_change` / `reaction_shot` 各按方法文件 §6 的表继承。上一段画面进入 `reference_ids` 时要写明各维度继承权限。
- **画幅有各自的摄影语法。** `episode_engine.format` 为 `vertical` 或 `horizontal`：竖屏用上下纵深组织人物、近景与局部保证手机可读；横屏用横向空间、双人同框、过肩与正反打。不设景别配额，不规定切镜频率。

## 5. 导演计划：你要回答的问题

每个阶段有输入与完成条件；评审发现问题就回到对应上游阶段。

**故事世界建模**（写入 `story_model`）：每个角色——外在目标/深层需求恐惧/当前策略/底线/知识状态（knows-believes-hides-unknown）/关系状态；每场——进入状态、因果链（`EV-*`：cause→action→consequence）、关键刺激与反应。完成条件：主要角色的行为能解释为目标和策略的结果。

**观众认知建模**（写入每场 `audience_state`）：观众此刻知道什么/怀疑什么/不该知道什么/注意力应落点；`reveal_plan` 记录每条关键信息的计划揭示点与**不得提前暴露**的边界。完成条件：揭示次序有依据。

**导演命题**：每场先写一句可验证的命题（`directorial_thesis`）：观众先注意到什么、何时意识到什么、最终如何重新理解人物。允许朴素方案——**固定机位、静默、慢节奏不是缺陷**；不为“有创意”强行加运动、前景、光效。

**作品形态与故事引擎**（写入 `episode_engine`，多集项目另写 `series_context`）：先判作品形态（竖屏连续 / 横屏 / 单集短篇 / 多集 / 改编 / 原创），画幅、单集时长、集数、叙事节奏、单 Job 容量是五个不同参数。单集按 开场建立期待 → 人物行动 → 升级改变观众理解 → 情绪兑现 → 集尾改变下一步期待 来设计；分清信息悬念、行动悬念、情绪悬念三种钩子；用 `expectation_ledger` 追踪承诺过的期待有没有回收，不要求每集一次反转。系列层只管整部剧的故事引擎（戏剧前提、主角驱动力、对抗机制、人物弧、长期悬念、线索账本、关系变化），单集只引用。

**场景事件链**：关键转折按 刺激 → 意图 → 策略 → 可见行为 → 对手反应 → 关系变化 → 观众认知 推导。人物可以通过沉默、回避、微小反应和行动策略产生强烈戏剧效果，不靠一直大喊或快速动作。

**协同设计**：每个 Shot 回答——观众看谁、哪些事实必须可见/必须暂不暴露、演员的可见动作与状态变化、摄影机立场（objective/subjective/hybrid 及理由）、是否移动/为何此刻移动、构图与信息关系、切点带来什么新信息、声音提供什么。结构字段见 `schemas/drama-director-plan-v1.schema.json`。

**编译 Scene → Shot → Job**：六轨事件全部用 Job 本地秒 `[start, end)`；每个 Job 必须写 `scene_time_range: [start, end)`（Scene 时钟，相邻 Job 不重叠、不留未声明空隙），并优先用 `beat_refs` 显式声明承载的 Beat。Beat 的 `time_hint` 也是 Scene 时钟——缺 `scene_time_range` 的旧计划只能按 Job 顺序推导，Context 会标 `legacy_derived` 并可能选错 Beat。对白文本唯一权威在 `dialogue_lines`；事件的 `character_id` 必须等于该 `line_id` 的说话人。相邻 Job 的 `handoff_out → handoff_in` 必须衔接人物 position/orientation/pose/gaze/motion、持物 state/holder/location、机位与 world。

**批准**：修订后 `plan_version += 1`；批准要求：无未解 critical、`review_refs` 非空、`input_hashes.contract` 与现行合同一致（用户改了合同就必须重新过审）。

**能力登记（测试脚本放行的依据）**：每个 Job 的 `h3_mode` 对应能力 ID `video.h3.<mode>`（Ref2VA → `video.h3.ref2va`），`execution.engine` 对应 registry 的 `provider`；只有 `status=verified` 且带真实 `evidence`（视频文件 + 运行记录）、`verified_at`、`model_id` 的记录才放行。模板见 `examples/drama/capability-registry.json`。**提示词或计划里的“低机位/环绕/甩镜/复杂动作”永远不触发能力需求，也不是能力证据**——那是艺术实现质量，由成片评估判定。**你不得根据提示词、模型名或理论规格写入或升级 `status`；C1–C4 之类等级不进 `status` 字段。** `verified` 只证明记录声明的 provider + 模式范围。

## 6. 表演设计

- Beat 是“戏剧状态发生变化的最小有意义单位”——不是每句台词一个 Beat，也不要求每个 Beat 切镜。
- 关键转折的 Beat 必须成立：`stimulus → visible_action → opponent_response → state_change`；微小 Beat 可简化，但**不得只有“紧张”“愤怒”这类抽象情绪**——要写可见的身体行为。
- 每个位移写当下动机（`blocking.movements[].purpose`），“靠近=亲密”“后退=恐惧”一类的全局映射不存在。
- 表演事件引用真实刺激（`stimulus_ref`/`trigger_ref`），不为“有动作”添加无因果行为。

## 7. 摄影机设计与成片反馈

- `locked`：必须写 `locked_rationale`——固定机位让观众看到什么、为什么不动更好。**锁机位是满分方案，不是偷懒。**
- `moving`：必须有 start_position / trigger / path / speed_profile / end_position / final_composition / motivation；`trigger` 引用真实事件或 Beat，**“镜头慢慢推进”本身不是动机**。
- 普通运动的开始不早于触发事件；预判运动显式标 `trigger_relation=anticipatory` 并写明观众目的。
- 焦点交接（`focus_design`）、声音关系（`sound_relation`）按需写，写就要能执行。
- **剪辑关系写在镜头之间**（`edit_relation`）：动作匹配、视线匹配、正反打、反应镜头、道具插入、声音先行、信息揭示、心理性跳切、时间跳跃或平行剪辑。每次切换回答：切之前观众看到什么，切之后又多知道了什么。一个反应镜头可能比连续三个推进镜头更有价值。
- **制作可行性**：同场景共用视觉资产，同一人物跨场景保持身份与造型，道具的出现、交接、损坏、消失有事件依据，多人戏提前规划位置与出入场；计划要能看出重复建景与不必要的素材生成。
- **发行合规**（可选 `release_compliance`）：目标地区、作品类别与备案 / 许可状态、版权状态、AI 生成内容标识。面向中国大陆公众播出适用《微短剧发展管理办法》（2026-09-01 施行，AI 生成内容须在每集明显位置添加提示标识）；它不反过来限制摄影或表演。
- **成片反馈**：有真实视频才做成片评估；无视频必须写 `NOT_RUN`，`NOT_RUN` 永不解释为 PASS。

## 8. 与共享 Core 的关系

- 事实只写进 `task/common/canon.json`（`source_fact` 必须有来源；`creative_proposal` 不得伪装原著）；本计划通过 `evidence_refs: CAN-*` 引用，不复制事实正文。
- 参考图权责只在 `task/common/reference-registry.json` 逐维声明；计划的构图/机位描述**不得覆盖 `authoritative` 维度**。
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

> **模式先定（写正文前第一步）**：按 `h3-multimodal-prompt` §1 用参考实际供给判模式（多图/多参考 = Ref2VA），Job 的 `h3_mode` 必须与正文字段族一致：Ref2VA 只能写六段（`subject_definitions → summary → retention_analysis → detailed_description → overall_soundscape → non_diegetic_music`），其余模式只能写 `integrated_multimodal_description` 三段族。

> **矛盾诊断（写正文前）**：按 `references/contradiction-audit.md` 检查镜头语法 / 动作与时间窗 / 运镜与动作 / 参考图权限 / 段间承接 / 声音与内容六类冲突。机器可判项由测试脚本报告，语义项交独立评审；任一 FAIL 未解决不得定稿。

> **画面美术**：每一镜的画面基调（光向、软硬、光比、色温、色彩、景深、质感）按 `references/visual-art-direction.md` 的六个美术通道定；Scene 先定基调，Job 只承接、不另起一套。**每个 Scene 的 `art_direction` 五键（lighting/color/depth/texture/mood）必填**。

> **交接可执行**：每个 Job 的 `handoff_in` / `handoff_out` 必须带英文 `prompt_anchor`，相邻 Job 的 `out` 与下一个 `in` 必须是同一句；正文开头与 `SEGMENT ENDING` 逐字复述它。

> **艺术自检（成稿通过测试脚本之后、提交之前）**：投喂包里有——本业务导演台（`core/quality/director-stand.md` 的 `## 短剧导演台`）、导演计划与整集母稿（设计依据，用来核对设计有没有被真正执行）、全部 `prompts/jobNN.md`（评审对象）；用 §1 的生成器落成 `task/review-request.md`，单份自足、原文内嵌，**不带** Context、哈希、参考图。交给另一个 AI 会话（不是写提示词的人），一次读完全片、一次把待改点列全，回执固定 `task/art-review.md`、首行为第几轮：只做艺术判断——不评分、不编号、不建字段、不写条数；一行一条「哪一镜／原句／哪里不对／改成什么方向」；末句明写能不能往下走。写提示词的一方按回执一次改完，下一轮只核验收。**结构门全绿不等于艺术通过，艺术自检不过不进生成。**

## 12. 交付物清单（缺一不可进入 H3 提示词）

| 产物 | 路径 | 完成条件 |
|---|---|---|
| 创作上下文 | `task/creative_context.json` | 必备 Skill 与物料有证据（测试脚本核） |
| 导演计划 | `task/drama/drama-plan.json`（v1） | 结构门全绿（测试脚本核） |
| 评审报告 | `task/reviews/`（review-report/v2） | 独立评审，无未解 critical |
| 批准状态 | 计划 `status=approved` | review_refs + input_hashes 一致 |
| 能力登记 | `task/common/capability-registry.json`（capability-registry/v1） | 所需 `video.h3.<mode>` 在当前 provider 下 `verified` 且带真实证据 |
| Job 上下文 | `task/generation/contexts/<JOB>.json` | 由测试脚本自动编译，每个 Job 一份 |
| 整集母稿 | `task/episode-master.md` | 先于任何分段提示词存在并通过评审 |
| H3 提示词 | `prompts/jobNN.md`，由 h3-multimodal-prompt 按上下文产出 | 测试脚本全绿 + 艺术自检通过 |

**清单之外不建文件**：逐镜分镜 Markdown、镜头表、人物小传、情节分析、自评与进度记录都不写——镜头设计只存在于 `drama-plan.json` 和 `prompts/jobNN.md`，取舍理由只有重大项才追加 `task/common/decisions.jsonl`。每个产物谁在读见 `core/quality/deliverables.md`。

**禁止**：没有过结构门的计划写最终提示词；一个 Job 塞多个真实镜头（无固定时长豁免流程不成立）；把“电影感”“专业运镜”当要求写进提示词；把规则编号或中文规划注记写进 H3 正文；在写作过程中逐个运行校验脚本。
