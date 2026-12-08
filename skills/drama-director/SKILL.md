---
name: drama-director
description: AI-native drama director. States a verifiable directorial thesis, models story causality and audience cognition, co-designs performance/blocking/camera/focus/edit/sound per beat, compiles scenes into Jobs with a six-track overlapping timeline, and passes structure validation plus independent review before any H3 prompt. Produces task/drama/drama-plan.json (drama-director-plan/v1) and per-Job contexts via build_drama_job_context.py. Never outputs image storyboards; fixed camera, silence and slow pace are legitimate directorial choices.
---

# drama-director —— AI 原生短剧导演（AI-Native Drama Director）

> **核心原则：先理解再设计——导演命题 → 故事与观众模型 → 表演/摄影/剪辑协同设计 → 模拟与独立评审 → 编译执行。**
> 拉片知识、决策卡、固定片型、100 分评分卡**不再是活动流程**：它们退为可按问题读取的研究证据（见 §5），不决定镜头怎么拍。

## 全集先行（Whole-Work-First，最高优先级）

规范原文：`core/quality/whole-work-first.md`；硬门：`tools/check_whole_work_first.py`。

- **创作单位是整集**，不是 15 秒片段。15 秒只是执行上限，按实际镜头长度切。
- 开工前写 `task/creative_context.json`（`route: drama`、`unit: episode NN`），必备 Skill / 物料 / 设计产物按 `core/quality/route-units.json` 的 drama 行配置，由 `tools/check_creative_context.py` 对账。
- 开工前一次性注入：导演/剧作/人物/场景/摄影/连续性/提示词各 Skill 的**原文有效指令**、本集全部剧本与人物场景资产、对白与声音资料、上一集结尾帧、引擎能力。
- 一次性完成整集：剧情与戏剧结构、节奏与情绪曲线、人物行为变化、全集台词、场景与镜头调度、摄影与转场、服装道具环境连续性，写成 `task/episode-master.md`（从本集第一帧到最后一帧的连续母稿）。
- 母稿评审通过后，才按镜头完整性与 H3 时长切成 `prompts/jobNN.md`。切分只能继承：上一段出口状态（位置/姿态/动作/服装/光线）、本段真实对白与时间位置、下一段入口；**不许重新编剧、改人物行为、重排镜头**。
- 上一段实际生成帧可提 2–3 张作为下一段参考，必须标注为"上一段生成帧"，不得当作新的人物或场景参考图。
- 引擎装不下母稿设计时（例如工作流只吃图参考），在母稿阶段就改写并写明损失，不在切分时谎称无损。

## 评审分工（先读 `reviews/README.md`）

脚本 `tools/validate_drama_director_plan.py` 只查合同：schema / 引用 / 时间轴 / handoff 声明 / 授权哈希。剧情、人物、分镜叙事、连续性归独立评审，维度与证据要求见 `reviews/`（`drama-review` / `character-review` / `storyboard-review` / `continuity-review`）。评分产物用 `review-report/v2`，交付线 80 见 `core/quality/quality-bar.json`；没有评分就是 `UNSCORED`，不是通过。

## 0. 定位与权威链

本 Skill 是剧作分析与 H3 提示词之间的**独立导演规划层**，在 Creative OS 中属于 L1 领域导演：

```text
用户合同（L2 权威）→ 本 Skill 产出 task/drama/drama-plan.json（v1）
`drama_plan` 是 `core/quality/route-units.json` 为本路线登记的 design 合同，默认路径 `task/drama/drama-plan.json`；`tools/check_creative_context.py` 按 manifest 的 path+sha256 对账，`tools/validate_drama_director_plan.py check` 是它唯一的结构门。
    → tools/validate_drama_director_plan.py 结构门
    → 独立评审（review-report/v2，self_review 不满足独立性）
    → 状态置 approved → tools/check_capability_readiness.py 能力就绪门（CAPABILITY-READY）
    → tools/build_drama_job_context.py 逐 Job 编译上下文（能力门默认开启）
    → h3-multimodal-prompt 写 H3 提示词（只消费已批准计划 + 编译上下文）
```

- 三个概念分层：**戏剧场景（Scene）/ 镜头（Shot）/ 生成任务（Job）**。一个 Job 通常承载一个真实镜头；时长上限来自工作流真实能力（默认 15s 是容量不是艺术规则）。
- **不变式**：用户原话、参考图逐维权威、Canon 事实、工作流真实能力永远优先于导演创意；导演不得为展示技巧新增原剧本没有的道具/人物/光影。
- **六轨时间轴**（actor/performance/dialogue/reaction/camera/composition）允许真实重叠——边推文件边说话、边走边说都是合法结构；不存在"五项容量加法"。

## 1. 导演工作流（可回退，不再固定线性七阶段）

每个阶段有输入、输出与完成条件；评审发现问题就回到对应上游阶段，建议 2–3 轮有边界修订，仍有重大问题标 `needs_human_decision`。

**A. Brief 与事实接地**：读取 `task/common/user-contract.json`（原话/硬约束/自由度/审批门）与 source-manifest；区分事实/参考/推断/允许创作。完成条件：每条关键事实有 Canon 依据或明确标为推断。

**B. 故事世界建模**（写入 `story_model`）：每个角色——外在目标/深层需求恐惧/当前策略/底线/知识状态（knows-believes-hides-unknown）/关系状态；每场——进入状态、因果链（`EV-*`：cause→action→consequence）、关键刺激与反应。完成条件：主要角色的行为能解释为目标和策略的结果。

**C. 观众认知建模**（写入每场 `audience_state`）：观众此刻知道什么/怀疑什么/不该知道什么/注意力应落点；`reveal_plan` 记录每条关键信息的计划揭示点与**不得提前暴露**的边界。完成条件：揭示次序有依据，观众不会被要求理解画面中尚未出现的信息。

**D. 导演命题与构思**：每场先写一句可验证的命题（`directorial_thesis`）：观众先注意到什么、何时意识到什么、最终如何重新理解人物。允许朴素方案——**固定机位、静默、慢节奏不是缺陷**；不为"有创意"强行加运动、前景、光效。

**E. 表演/调度/摄影/焦点/剪辑/声音协同设计**：每个 Shot 回答——观众看谁、哪些事实必须可见/必须暂不暴露、演员的可见动作与状态变化、摄影机立场（objective/subjective/hybrid 及理由）、是否移动/为何此刻移动、构图与信息关系、切点带来什么新信息、声音提供什么。结构字段见 `schemas/drama-director-plan-v1.schema.json`。

**F. 编译 Scene → Shot → Job**：六轨事件全部用 Job 本地秒 `[start, end)`；每个 Job 必须写 `scene_time_range: [start, end)`（Scene 时钟，相邻 Job 不重叠、不留未声明空隙），并优先用 `beat_refs` 显式声明承载的 Beat。Beat 的 `time_hint` 也是 Scene 时钟——缺 `scene_time_range` 的旧计划只能按 Job 顺序推导，Context 会标 `legacy_derived` 并可能选错 Beat。对白文本唯一权威在 `dialogue_lines`；事件的 `character_id` 必须等于该 `line_id` 的说话人（`E_DIALOGUE_SPEAKER_MISMATCH`）。相邻 Job 的 `handoff_out → handoff_in` 必须衔接人物 position/orientation/pose/gaze/motion、持物 state/holder/location、机位与 world。

**G. 结构门**：`python tools/validate_drama_director_plan.py check task/drama/drama-plan.json` 全绿才可送审（错误码族 `E_SCHEMA/E_ID/E_REF/E_TIME/E_TIMEBASE/E_AUTH/E_APPROVAL` 阻断，`W_CAMERA/W_HANDOFF/W_LEGACY_TIMEBASE/W_TIMEBASE_GAP` 交评审判断）。Context 编译后用 `python tools/check_drama_consistency.py --root . --plan task/drama/drama-plan.json --context-dir task/drama/contexts --out task/drama/consistency-report.json` 出清单：`STALE/MISSING_HASH` 的 Context 禁止提交。

**H. 独立评审 → 修订 → 批准**：评审产出 `review-report/v2`（severity/dimension/evidence_location/impact/repair_scope）；`reviewer_type=self_review` 不得称为独立评审、不满足批准门。修订后 `plan_version += 1`；批准要求：无未解 critical、`review_refs` 非空、`input_hashes.contract` 与现行合同一致（用户改了合同就必须重新过审）。

**I0. 能力就绪门（Capability Readiness Gate，批准之后、任何 Context 编译之前）**：`python tools/check_capability_readiness.py .` 读 `task/drama/drama-plan.json` 的 `status` 与各 Job 的 `h3_mode`、`task/creative_context.json` 的 `execution.engine` 与 `task/common/capability-registry.json`，输出 `CAPABILITY-READY OK/FAIL`。能力引用只来自这几处结构化字段：`h3_mode` → 能力 ID `video.h3.<mode>`（如 Ref2VA → `video.h3.ref2va`），`execution.engine` → registry 的 `provider`，同 provider 记录必须 `status=verified`。**`verified` 是标签不是证明**：记录还必须带非空 `evidence`、`verified_at`、`model_id`，且形如路径的 evidence 文件必须真实存在，否则 `E_CAPABILITY_EVIDENCE_MISSING`。Registry 按 `core/schemas/capability-registry.schema.json` 完整校验（内置校验器，无第三方依赖），同一 `capability_id + provider` 重复即 `E_REGISTRY_DUPLICATE`。**提示词或计划正文里的“低机位/环绕/甩镜/复杂动作”等词永远不触发能力需求，也不构成能力证据**——它们是艺术实现质量，由成片评估（J）判定。错误码族 `E_REGISTRY_SCHEMA/E_REGISTRY_DUPLICATE/E_CAPABILITY_PLAN_NOT_APPROVED/E_CAPABILITY_ENGINE_UNKNOWN/E_CAPABILITY_MISSING/E_CAPABILITY_PROVIDER_MISMATCH/E_CAPABILITY_UNVERIFIED/E_CAPABILITY_EVIDENCE_MISSING/E_CAPABILITY_DURATION_EXCEEDED` 任一出现即阻断编译，退回执行方案（换 provider / 换模式）或先补真实验证；`W_CAPABILITY_KNOWN_LIMIT/W_CAPABILITY_DECLARED_UNREGISTERED` 交评审。Registry 由 `examples/drama/capability-registry.json` 复制到项目后填写；**AI 不得根据提示词、模型名或理论规格写入或升级 `status`，C1–C4 等级不进 `status` 字段**——`verified` 只能由真实生成记录（视频文件 + 运行日志 + 评估证据写入 `evidence`）升级，且只证明记录声明的 provider + 模式范围。

**I. Job 上下文编译**：`python tools/build_drama_job_context.py task/drama/drama-plan.json --job S01 --out task/generation/contexts/S01.json`——只编译当前镜头必要信息 + 跨镜头连续性状态（硬约束/在画角色与资产/六轨事件/交接/验收/输入哈希），不把全项目塞进每个 Job。**能力门默认开启**：计划未 approved、或本 Job 所需能力没有带证据的 verified 记录时退出码 3，不产出 Context。`--no-capability-gate` 仅供迁移/调试，产出的 Context 标 `capability.gate=bypassed`，`check_drama_consistency.py` 将其列为 `CAPABILITY_BYPASSED` 并判失败——不得用它编译 H3 提示词。

**J. 成片反馈**：有真实视频才做成片评估；无视频必须写 `NOT_RUN`，`NOT_RUN` 永不解释为 PASS。

**K. 艺术自检（提示词成稿之后、环境自检之前）**：投喂只有两样——本业务导演台（`core/quality/director-stand.md` 的 `## 短剧导演台`）+ `prompts/jobNN.md` 全部提示词；生成器 `python -I -X utf8 -B dance-quality-system\build_review_request.py --route drama --project <项目目录> --write` 落成 `task/review-request.md`，单份自足、提示词全文内嵌，**不带** plan、Context、哈希、参考图、编排。交给另一个 AI 会话（不是写提示词的人），一次读完全片、一次把待改点列全，回执固定 `task/art-review.md`、首行为第几轮：只做艺术判断——不评分、不编号、不建字段、不写条数；一行一条「哪一镜／原句／哪里不对／改成什么方向」；末句明写能不能往下走。写提示词的一方按回执一次改完，下一轮只核验收。**结构门全绿不等于艺术通过，艺术自检不过不进生成。**

**L. 环境自检（脚本生成之后、提交之前）**：离线跑一遍，不连服务、不发请求——`python runner/run_all.py --check --config project.json`；工作流结构、孤儿节点、悬空引用、映射、节点注册与模型文件在场性走 `python tools/verify_workflow_inputs.py`；`extra_model_paths.yaml` 走 `python tools/validate_extra_model_paths.py`（未验过就会带空模型列表启动，故障拖到 POST /prompt 才暴露）。权重在场与 checkpoint/quant 配对在这一步核对，缺什么列什么，不静默换模型。环境自检不过不许提交任务，也不许拿“先跑跑看”当验证。

## 2. 表演设计

- Beat 是"戏剧状态发生变化的最小有意义单位"——不是每句台词一个 Beat，也不要求每个 Beat 切镜。
- 关键转折的 Beat 必须成立：`stimulus → visible_action → opponent_response → state_change`；微小 Beat 可简化，但**不得只有"紧张""愤怒"这类抽象情绪**——要写可见的身体行为。
- 每个位移写当下动机（`blocking.movements[].purpose`），"靠近=亲密""后退=恐惧"一类的全局映射不存在。
- 表演事件引用真实刺激（`stimulus_ref`/`trigger_ref`），不为"有动作"添加无因果行为。

## 3. 摄影机设计

- `locked`：必须写 `locked_rationale`——固定机位让观众看到什么、为什么不动更好。**锁机位是满分方案，不是偷懒。**
- `moving`：必须有 start_position / trigger / path / speed_profile / end_position / final_composition / motivation；`trigger` 引用真实事件或 Beat，**"镜头慢慢推进"本身不是动机**。
- 普通运动的开始不早于触发事件；预判运动显式标 `trigger_relation=anticipatory` 并写明观众目的。
- 焦点交接（`focus_design`）、声音关系（`sound_relation`）按需写，写就要能执行。

## 4. 与共享 Core 的关系

- 事实只写进 `task/common/canon.json`（`source_fact` 必须有来源；`creative_proposal` 不得伪装原著）；本计划通过 `evidence_refs: CAN-*` 引用，不复制事实正文。
- 参考图权责只在 `task/common/reference-registry.json` 逐维声明；计划的构图/机位描述**不得覆盖 `authoritative` 维度**。
- 资产（锚点/状态图）引用 `AST-*`；canonical 锚点变更属于审批门动作。
- 重大取舍追加 `task/common/decisions.jsonl`（候选数量不是固定配额，低风险选择直接定但留一句理由）。

## 5. 知识的正确用法（研究证据，不是流程步骤）

拉片研究原文（`research-archive/drama-lapian-research/`，已移出活动 references 路径）、决策卡、物理机位词典降级为**非规范性参考**：

- 仅当导演存在明确的未知问题时按需读取；不存在"每场必须检索 2–4 条候选"的要求。
- 检索结果只是证据候选，不得自动决定镜头类型或运镜；采用时在 `technique_refs` 或 Decision 里留痕，原文不进 H3 正文。
- `DR-*` 规则编号、技法名、研究解释**永远不出现在 H3 提示词正文**。

## 6. 旧体系（migration-only，不是活动流程）

`director-plan` v1/v2/v3、D0–D6 阶段、`task/director_plan.json`、`knowledge_decisions`、100 分评分卡、A/B/C/对话戏片型、决策卡情境映射均为**遗留合同**：

- 旧计划用 `python tools/migrate_legacy_plans.py migrate <旧计划> --out task/drama/drama-plan.json --report <报告>` 单向迁移；输入只读、`dropped` 必须为零、迁出即 `needs_review`，**旧 approve 不自动继承**。
- 新任务禁止再产出 v1/v2/v3 计划或旧评分卡字段；本 Skill 与旧 Validator（`tools/validate_drama_plan.py`）没有活动依赖。

## 7. 交付物清单（缺一不可进入 H3 提示词）

> **矛盾诊断（编译前硬前置）**：写 H3 提示词前按 `references/contradiction-audit.md` 检查镜头语法 / 动作与时间窗 / 运镜与动作 / 参考图权限 / 段间承接 / 声音与内容六类冲突。机器可判项交校验器，语义项交独立评审；任一 FAIL 未解决不得编译 final。

> **模式先定（写正文前第一步）**：按 `h3-multimodal-prompt` §1 用参考实际供给判模式（多图/多参考 = Ref2VA），Job 的 `h3_mode` 必须与正文字段族一致：Ref2VA 只能写六段（`subject_definitions → summary → retention_analysis → detailed_description → overall_soundscape → non_diegetic_music`），其余模式只能写 `integrated_multimodal_description` 三段族。模式缺失或混用由 `tools/audit_drama_prompts.py` 与 Runner 直接判失败，不靠写作者记忆。

> **画面美术**：每一镜的画面基调（光向、软硬、光比、色温、色彩、景深、质感）按 `references/visual-art-direction.md` 的六个美术通道定；Scene 先定基调，Job 只承接、不另起一套。**每个 Scene 的 `art_direction` 五键（lighting/color/depth/texture/mood）必填**，`tools/validate_drama_director_plan.py` 直接拦缺项；示例计划与测试夹具同样按此填，空着不算“可选”。

> **交接可执行**：每个 Job 的 `handoff_in` / `handoff_out` 必须带英文 `prompt_anchor`，相邻 Job 的 `out` 与下一个 `in` 必须是同一句；正文开头与 `SEGMENT ENDING` 逐字复述它。只写中文描述或留空壳（四键全空）会被计划校验器拦，提示词也就无法证明接得上。

| 产物 | 路径 | 完成条件 |
|---|---|---|
| 导演计划 | `task/drama/drama-plan.json`（v1） | 结构门全绿 |
| 评审报告 | `task/reviews/`（review-report/v2） | 独立评审，无未解 critical |
| 批准状态 | 计划 `status=approved` | review_refs + input_hashes 一致 |
| 能力登记 | `task/common/capability-registry.json`（capability-registry/v1） | 所需 `video.h3.<mode>` 在当前 provider 下 `status=verified` 且带真实 `evidence`/`verified_at`/`model_id`，`CAPABILITY-READY OK` |
| Job 上下文 | `task/generation/contexts/<JOB>.json` | 每个 Job 一份，`capability.gate=passed` |
| H3 提示词 | 由 h3-multimodal-prompt 按上下文产出 | 只消费已批准计划 |

**禁止**：没有过结构门的计划写最终提示词；一个 Job 塞多个真实镜头（无固定时长豁免流程不成立）；把"电影感""专业运镜"当要求写进提示词；把规则编号或中文规划注记写进 H3 正文。
