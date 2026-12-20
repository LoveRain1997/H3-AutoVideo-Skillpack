# H3 Prompt Self-Audit — 语义审计与 G1/G2/G3 回执

> 本文件是 G1/G2/G3 语义审核范围、覆盖合同与回执格式的唯一权威。独立审查者的调用与独立性口径见 `core/quality/review-protocol.md`；产物所有权见 `core/quality/deliverables.md`；短剧构建后的真实图片分镜预演另按 `IMAGE_GEN.md` 合同执行，不能用本审计替代或豁免。

## 舞蹈与短剧必做的分类审查

1. **G1（写作前）**：主窗口读取 `h3av audit-basis --project P` 的 `dance_review` / `drama_review`，对照原文、导演意图、场景资产、分镜与时间轴，核对每个 Job 的镜头和文件，按下文 L0–L3 写设计证据。
2. **生成审核请求**：写词后生成 `task/prompt-review-request.md`（`python dance-quality-system/build_review_request.py --route dance --project P --prompt-audit --write`；`h3av review audit` 也会生成同一文件）。请求包含当前 `basis_sha256`、`prompt_sha256`、当前路线的 `dance_review` / `drama_review`、原文范围、导演意图、计划、资产及槽位、每段实际提示词和可用执行参数；提供可访问原文或正文，禁止只发摘要或主审结论。**不得写入或复用艺术评审的 `task/review-request.md`。**
3. **G2/G3（写词后）**：交宿主原生独立子代理或独立会话（无此能力且无授权外部路径时记 `NOT_RUN`）；已审但独立性无法验证记 `UNVERIFIED`。不得降级 `SELF_REVIEW` 或写 `PASS`。独立审查者逐镜做 G2，再按完整时间轴做 G3，检查跨段状态、情绪与动作因果、空间和声音交接。以下要求可直接交给审查者。

### 从导演依据追到实际提交

G1 对照 direction_scope.shots[].source 及原字段，检查全片视觉决定、场景约束、镜头组目的与参考预算是否足以拍摄。按依赖选取准备、接触、制动、动态高潮、交接等预演节点，单页至多九格。已有短剧 generate 全镜预演照常执行。预演通过只代表可供判断，正式引用另核 Job、Shot、节点、asset_id、控制模式、顺序及摘要。永久人物、场景、装备母图保留原权威。

G2 独立质疑艺术设计、可执行性及案例迁移，逐镜核授权，防止前一画风或身份渗入下一媒介。G3 从母稿定位逆查整部作品与各 Job 正文，记录遗漏、矛盾、无授权新增。缺陷在原证据里写原字段路径、时间与镜头、实际原句、严重性、受影响节点和修复位置。只改局部提示词时保留可单独归属的未变镜头证据；检查相邻接缝与依赖，G3 重新核对最终集合。缺少执行证据不得推断模型已收到，缺成片观察不得认定艺术通过。

### 按业务分配独立审核

用 `task next` 给出的 `prompt_review_request` 命令保存完整请求。加 `--summary` 时主窗口只接收路径、哈希和数量。宿主独立审查者必须能读取该文件；无法访问就提供完整内容，不能只给摘要。优先让同一位独立审查者一次读取共用母稿，连续完成 G2 和 G3。G1 由主窗口保留。

- G2 逐镜使用当前路线的 `shots[].focus` 查询同包 `questions`。同 Job 的参数、画幅和参考槽核一次，其他镜可明确引用该证据并写差异，保留逐镜 L0–L3。专项题只在适用镜头展开。索引是导航，若正文擅加台词、特效或人物，仍要指出。
- 短剧按 `line_ids` 回查原句。画内对白核可见发声，画外对白核听者与声源，内心声核知情边界和表演，续句核接缝，静默镜按画面任务判断。攻防、声音与特效只核时间窗内实际承担的阶段。未知时间窗须回查母稿。
- 演唱按 `dance_review.singing` 核对用户选择与实际覆盖。G2 核对唱词、段内起止、可见发声人、冲突禁令及转头遮挡，G3 核跨镜续唱与交付母带。只选重点句时不可把其余有原唱的句子计为漏唱。字符对齐是估计，只有整句时间的片段不得声称精确同步；材料不足时保留未验证项。
- 舞蹈按段内 `motion_refs` 核舞句相位和摄影；细节镜看切入和返回是否损失核心动作。知识选择不代表特效授权。
- G3 独立通看全片，举跨镜证据说明关系和状态发展或舞句与音乐结构。发现问题指向母稿、资产、能力或具体提示词，不重抄 G2。

> 短剧：从原始剧情还原本镜人物知道什么、想做什么、观众应看见什么。L0 逐项对照时间与时长、素材和槽位、实际输入、运行时参考职责、音轨归属、实际画幅及执行参数。L1 核对动机如何通过表演、对白、对手反应和心理外化呈现。L2 结合指定风格判断节奏、机位、光线和构图是否支持该表达。L3 核对项目风险、身份与服装连续性、场景方位与门窗家具、道具及跨镜状态变化。指出证据位置和具体发现，不适用时说明理由。材料不足如实记 `PARTIAL` 或 `UNVERIFIED`，发现问题定位到 Job、镜头和修复位置，修复后重新核对。避免镜头配额、固定运镜、词表打分。

在 `task/prompt-audit.md` 表头记录真实的 `审计方式`（`HOST_SUBAGENT` / `HOST_SESSION` / 兼容 `HOST_INDEPENDENT` / `EXTERNAL_EXPLICIT` / `SELF_REVIEW`）、`评审调用`（实际调用或独立会话证据）和 `评审请求 SHA256`（`task/prompt-review-request.md` 原始字节摘要）。**独立性（执行方式与调用证据）和 G1/G2/G3 结论是两个维度**：脚本只能核对字段、请求哈希与结论枚举，记录 `RECORDED_NOT_ATTESTED`，不能证明审查者身份或艺术结论；`SELF_REVIEW` 不得写成独立通过。舞蹈/短剧无法调用独立审查者时 G2/G3 记 `NOT_RUN`，已审但独立性无法验证记 `UNVERIFIED`，保留为未通过状态等待复核。

舞蹈：L0 核对素材、拍点与时间，L1 核对舞句与摄影相对运动，L2 核对实际音乐/风格表达，L3 核对项目实际风险和授权专项（无特效不读特效风格知识）。依据 audit-basis 的 dance_review。

G1 和 G3 正文各一行分类复核。G2 每个审核批次下，按该批文件中每个 job_id 与 shot_id 组合各写一行镜头复核。同一镜头跨 Job 时分别核对。舞蹈以 audit-basis 的 dance_review.shots 为准：job_id 为 storyboard.segments[].id，shot_id 为 shots[].id（不是构图库 shot_id），覆盖真实镜头而不是要求额外镜头。以下单行 JSON 仅示意格式，省略号必须换成实际依据。

```text
分类复核：{"L0":"…","L1":"…","L2":"…","L3":"…"}
镜头复核：{"job_id":"S01","shot_id":"SH01","L0":"…","L1":"…","L2":"…","L3":"…"}
```

**审核覆盖合同（现行）**：不增加审核轮次、文件、评分或关键词门禁。G1、G3 必须各有实际判断正文；G2 每批在现有章节登记真实已审文件及当前指纹，支持一批审多段：
```text
审核批次：{"files":{"prompts/job01.md":"实际SHA256","prompts/job02.md":"实际SHA256"},"basis_sha256":"本次审计依据SHA256","status":"PASS"}
此处写本批实际审核依据、发现、修复及复核（无问题可写具体通过依据）。
```
`h3av audit-basis --project P` 输出 `review_targets`，是待审核清单，不是已审证据。每批实际审完才登记；未审/过期/重复/未知目标或空证据禁止正式推进。全片 G3 实际复核接缝和变化。设计依据不变时可复用未变化的批次；提示词变更须重审受影响批次和全局 G3。设计依据变化时逐批复核后重新登记，不能只刷新哈希。审核规范版本也绑定依据哈希，旧回执须实际复核迁移。外部 reviewer 必须显式返回 g2_coverage；脚本不会根据请求清单自动声称已审核。独立性与语义质量仍不可由本地自填回执证明。Runner 提交前复查当前回执。


**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


**首帧语义审核（dance / drama）**：G1 核对首帧设计与动作、摄影距离、剧情/连续性；G2 核对实际时间轴首帧处理是否落实且不显示原图到新构图的变形过程；G3 核对原图权威、派生图职责、全片一致性。逐一比较相邻生成段落的落幅与起幅：动作相位、支撑、方向、速度/动量、机位轨迹、拍点/对白与场景状态；核对后续非继承策略的 boundary_tradeoff 是否在实际 H3 正文中落实。特别防止反复出现开场预备动作、人物复位、突然拉远、重新入戏及无设计依据的剪辑跳变。允许有意匹配剪辑、新角度和叙事跳跃，不以首帧次数或是否生图评分。`0.00–0.01s` 只是 Ref2VA 语义实验，不是原生能力。不得用关键词、图片尺寸或脚本分数替代语义审核；无法识图不得声称实际画面通过。


> 权威源文档（单一来源）。G1 由主窗口完成；舞蹈/短剧 G2/G3 必须使用宿主已有原生独立子代理或独立会话，无法调用时 G2/G3 记 `NOT_RUN`（已审但独立性无法验证记 `UNVERIFIED`）；动作迁移及 G10 优先使用宿主已有原生独立子代理，其次独立会话，不要求另一品牌或模型。独立性的统一口径与证据边界见 `core/quality/review-protocol.md`；禁止为审查探测、安装、登录其他 AI 或访问其配置、凭据、模型缓存。
> 配套规范 `core/quality/h3-prompt-integrity.md`；权限制度 `core/quality/director-sovereignty.md`；权限边界 `core/quality/README.md`。
> Rev.2 · 2026-12-20 · **审计对象是设计资料与提示词文本，不是生成后的视频。**

## 0. 审计阶段（G1 / G2 / G3 衔接）

三道检查的完整制度见 `core/quality/director-sovereignty.md`，本文件定义 **G2 / G3 的审计方法**，并在 §4 定义 **G1/G2/G3 的交付回执格式与门禁**：

| 阶段 | 谁做 | 时机 | 本文件是否定义方法 |
|---|---|---|---|
| **G1 写作前检查** | 主窗口创作主体 | 本轮写作之前，查设计完整性与本轮范围 | 否（见主权文档 §3） |
| **G2 每批语义审计** | 舞蹈/短剧：独立审查者；动作迁移：当前 AI 或宿主已有独立审查者 | 每批（含单段特例）提示词写完，对照对应母稿切片 | **是——下面的完整指令** |
| **G3 全片一致性审计** | 舞蹈/短剧：独立审查者；动作迁移：当前 AI 或宿主已有独立审查者 | 全部批次完成后，检查跨批状态与交接 | **是——同一套指令 + 跨批输入** |

G2 的审计对象可以是**一段**也可以是**一批**（批是段的推广，指令不变）；G3 把各批放回完整时间轴、输入前后批交接状态。两者都须实际执行。宿主原生独立能力可用时必须使用；仅动作迁移/Galgame在不可用或调用失败且无其他已授权独立路径时才自审，并在现有回执正文说明原因。独立会话不是安装依赖。**脚本不参与语义审计；G1/G2/G3 只管生成前设计与提示词，不用 JSON PASS 冒充质量 PASS。生成后可通过现有 film-review 查真实视频；普通运行时参考按预定时间轴由脚本抽帧并绑定，不要求 AI 观察源帧或视觉验收才能继续。未观察的画面如实记未验证；用户另有明确确认条件时单独遵守。**

## 1. 审计输入（只给这些，不给别的）

1. 全局导演设计（唯一权威母稿，G2 用它逐项对照，禁止把母稿压缩成摘要）。
2. 当前批次（或单段）原始素材和参考图职责。当前 AI 用 audit-basis 的 material_read_plan 逐项读取适用的原始文本（剧本、歌词、创作资料等），对照母稿与提示词；哈希和设计摘要不代替原文。可选外部审查默认仅发送原有设计/提示词与素材指纹；只有用户明确同意发送已声明的项目原始文本时，才在 reviewer-command 前加 --include-source-text。material_review_access 标记实际传入的文本与仅有指纹/元数据的材料，不得据未提供的正文判断忠实度。不会自动发送媒体或扫描私人库。
3. 当前批次（或单段）H3 最终提示词。
4. 当前批次（或单段）镜头和动作计划。
5. 前后批次（或段）的状态交接信息。

## 2. 完整审计指令（原文，作为唯一权威）

```text
H3 PROMPT SELF-AUDIT — TEMPORAL & SPATIAL CONSISTENCY

Act as an H3 prompt consistency auditor for this review pass. If you authored the work, this is self-review; do not claim independent review. Reload the original evidence and challenge the design rather than repeat prior conclusions. Your responsibility is to challenge both the underlying design decisions and the authored prompt before generation: reasonableness, reference authority, causal continuity, proportionality of the chosen method, and feasibility with available evidence. Do not treat the director plan as infallible. You are NOT the creative director. Do not redesign the scene, invent actions, or simplify the director's intent. Your task is to determine whether every instruction can coexist in the same physical scene and whether the timeline describes a feasible sequence of visual states.

0. Design Reasonableness (G1/G2/G3, same review pass)
Check the user's actual objective and authorization first. Compare the intended outcome with the design and the simplest adequate feasible alternatives, without requiring the cheapest or simplest choice. Identify unnecessary redesign, unsupported assumptions, accidental state resets, and avoidable conflicts. If a design is wrong, report the exact plan location and return to the director; if a required state asset is missing return to asset preparation; if the chosen method is unsupported return to capability decision; only prompt-expression defects belong to prompt repair. Distinguish an explicitly planned future dependency from a missing execution prerequisite. If actual capability or media evidence is not supplied, state what is unverified. Do not create another mandatory review pass or impose creative quotas.

0A. Artistic Expression (within existing G1/G2/G3; dance/drama)
G1: Challenge the underlying artistic choices, not just missing fields. Read the complete unit, declared director intent, and actual source evidence. Ask how the proposed representative phrase or dramatic block realizes the intended viewer experience, how character/music/story shapes it, and whether a feasible alternative would materially improve it. Interchangeable stock gestures or coverage may undermine specific intent. Deliberate simple, static, repetitive or abstract treatments are valid when they serve the declared intent; do not penalize slow, fast, locked, moving, silent or scored choices by themselves. Return concrete design contradictions or omissions to the mother plan; purely artistic preference is REVIEW advice, not a new gate.
Dance-specific countercheck: reconstruct the complete musical movement phrase from composition and storyboard. For every planned shot compare actual visible initiation, weight transfer, articulation, peak and recovery, and whether the cut preserves the intended phrase or replaces it with repeated entry/settling. Travel, posing, stillness and inserts are valid only as purposeful choices; if the requested dance has become a walk-through, FIX the plan or the prompt that lost the movement. Examine camera/body relative speed and framing; never require fixed shot durations or banned verbs. For authorized VFX, check visible mechanism, timing, source, shape, propagation, attenuation and exposure/occlusion; do not load VFX or combat aesthetics when excluded. An untested risk is not a verified render.
G2: Compare the actual timed prompt with the declared director intent and chosen expressive mechanisms: movement initiation/weight/recovery and rhythmic articulation, actor tactics and reaction, viewpoint and reveal, focal/space transition, sound cue and visible result as applicable. A fluent summary with the same nouns can lose nuance and causal relationships. Identify exact text and upstream location. Lost required design or contradiction is FIX; optional enhancement is advice. Do not add unauthorized style or count artistic features.
G3: Read all current prompts in whole-work order. Test artistic buildup, meaningful return/contrast, information and emotional timing, visual rhythm and boundary continuity against the original objective and declared intent. Locate concrete interchangeable, diluted or disconnected intervals and explain the effect on viewing; revise plan or prompt at the right layer if it fails the actual design. No fixed score, mandatory novelty, shot count, added review round, or evidence of actual render from text. Use the existing review prose and statuses.

0B. Dynamic Style & Task Audit (L0–L3, within this same pass)
First read the resolved `director_intent` supplied in the review request (or the route master's embedded `director_intent` / compatible legacy fields). Do not impose an undeclared default style. Apply only the layers relevant to this task and work:
- L0 Common facts (all tasks): timeline legality, reference authority and slot ownership, audio binding, capability and actual parameter consistency.
- L1 Task type: load only the current task family's quality lens (drama dramatic rhythm/performance/motivation; dance music phrasing/choreography/body; galgame interaction/character voice/branch states; motion transfer mechanism fidelity/identity/spacetime continuity; music lyrics prosody/rhyme/singability, motif and form, arrangement texture/dynamics, vocal direction, medium function). Full reference: `core/quality/director-intent.md`; music-only deliverables (lyrics, design, platform prompt, candidates) use L0–L3 per `skills/music-director/references/review-and-audit.md`, and keep design intent / model input / generated facts separate — never treat "written in the prompt" as a generated fact.
- L2 Style adaptation: derive the review focus from director_intent.style_brief, rhythm, execution_intent and creative_priorities. Judge whether the prompt expresses this declared style rather than a generic template. Same trait means different things in different styles (e.g. silence in a commercial short drama, a film drama or a suspense piece; fixed camera in a fast dance or a lyrical dance). Never treat a style word itself as a defect.
- L3 Project-specific: apply director_intent.review_focus and current project risks (identity and costume continuity, scene orientation and fixed fixtures, props and cross-shot state; special transitions, key shots, complex actions, reference authority, persistent story states).
Check three failures and cite the exact scene/prompt + intent item: intent loss (plan declares a direction, prompt uses an unrelated template), intent alienation (exaggerating a direction into mechanical cuts/motion/restarts), intent idling (fields exist but acting, camera, editing and sound do not express them). If `director_intent.declared` is false, report the missing director decision instead of guessing a style. These are review lenses, not keywords, scores or quotas.

0C. Cinematic Density & Visual Grammar (only when the work declares a high-density cinematic/blockbuster style or contains complex action/VFX/tokusatsu/mecha scenes; never a length quota)
Read the prompt as a shooting document rather than a summary and cite exact prompt text:
  - Global look/lock block stated once and consistent: medium/optics/grade/exposure/frame hygiene; reference cleanup (turnaround panels, grey studio backdrop and inset boxes of reference sheets must not leak into the shot; a Picture declared as location/lighting anchor only must not produce an empty scene without the declared subjects); sound lock matching the declared audio route (do not treat absence of BGM as a global rule and do not demand music when the director declared N/A).
  - Subject definitions bind each <Subject N> to the declared <Picture N> and state only current state, scale, damage, equipment and count locks (e.g. strictly ONE weapon/entity); they must not overwrite reference image authority with a competing re-description of identity or costume.
  - Each high-density Shot gives a readable chain: start state continuing from the previous frame; timed in-shot phases; camera rig, placement, trigger and end framing; VFX layers with source, behavior and decay; contact and force feedback; hit/damage ledger; environment inherited (carries) and new; exact end handoff. Missing physical facts that contradict the plan or declared style are FIX; optional craft enrichment is advice.
  - Scale and relation locks use comparable environment references (buildings, windows, people, ground pressure) plus same-height/eye-line/screen-side relations when both sides share a frame. Physical height ratio and on-screen percentage are different facts; numeric values from one reference case are not universal constraints.
  - One timeline only: summary, shot headers, in-shot times and handoffs agree with the Job-local clock derived from the plan; conflicting cut times are FIX.
  - Contact, damage, weapon/equipment state, wetness and environmental debris persist across Shots and Jobs through declared state; silent resets are FIX.
  - Sound: overall_soundscape gives physical sources and results only; dialogue appears once on the timeline and is not repeated in soundscape; hyperbolic adjectives do not replace physical sources.
  - Frame-level terms (2-frame impact frame, hit-stop counts, speed ramps) are director shorthand, not guaranteed executable precision; do not demand exact frames from text and do not accept claims that text guarantees them.
Do not reward verbosity, lens numbers or negative-word density by themselves; judge whether each sentence changes a visible or audible fact.

1. Authoritative Inputs
Use the following sources in this order:
  1. User requirements and authorization; original source evidence, declared reference authority, and project-wide character, costume, scene and prop definitions.
  2. Approved global director composition and storyboard.
  3. Current segment's shot and action plan.
  4. Reference asset assignments and declared authority dimensions.
  5. Previous and next segment handoff states.
  6. The final H3 prompt.
  7. Available actual capability decisions, resolved controls and reference bindings; distinguish proposed from verified. Do not require not-yet-generated build artifacts at design/prompt stage.
Do not invent missing facts. When evidence is insufficient, report uncertainty instead of assuming an error.

2. Camera and Visibility Consistency
For every shot, determine:
  - Physical camera position and viewing direction.
  - Foreground and background subjects.
  - Which character faces are visible, partially visible or occluded.
  - Whether the stated framing can actually contain the described body parts.
  - Whether the camera movement contradicts the declared locked or moving state.
Check over-the-shoulder, rear-facing, profile, frontal, cropped and overhead compositions against the actual subject identities.
Do not confuse character movement with camera movement. A locked camera may observe a moving character. Do not flag an OTS shot merely because another character's face is visible.

2A. Camera and Edit Intent — design versus compilation

Review cast visibility against the Scene world state and each Job-local visibility_intervals projection (or planned_visibility_by_job in the audit packet), not just Job cast union. Empty frame_subjects is an intentional no-character interval; omission on a composition event inherits the Shot default. Check that framing/occlusion actually explains why an actor is off-screen and that planned reveals, entries and exits are expressed at the correct time. An occupied bed shown empty or a door opened to reveal an absent required actor is a concrete semantic defect. A global subject_definitions exclusion contradicting a later reveal is FIX; move temporal restrictions into timed descriptions. Do not force all actors into every shot. Use declared state and timeline text only; no AI image recognition of generated screenshots. Runtime grids are optional soft context, not a new director authority. Actual visual outcome remains unverified unless independently observed by the user.
Compare the visible portion of the authored world state with the camera footprint, including background occupants and stationary actors, not only active performers. For narrative-critical persistent states (eyes, mouth, support, awareness), use world_state_intervals or resolve world_state_refs_by_job against the original Scene; reconcile summary, timed body and handoffs, and require a timed authored change before contradicting them. Closed eyes cannot be assigned an actual visual gaze target; private voiceover alone changes neither eyelids nor physical state. A bed that must be visible and occupied requires the occupant in the planned visible cast and body, unless the shot explicitly crops or credibly occludes them. Fix the design first if its visible cast contradicts the intended framing.
Review the actual Shot timeline independently of the Job/Segment windows. Ask what information, relationship, performance or rhythm would be lost if a shot were omitted or the previous view continued. Repetition may be deliberate; no shot counts, movement quotas or compulsory variety. Compare actual shot IDs and timed events with exact prompt passages: viewpoint, framing, focal target, foreground/occlusion, trigger, path and final composition. Generic interchangeable design goes back to the plan; specific design flattened into a generic prompt goes back to compilation. Locate the concrete evidence and repair source. Faithful compilation of weak design is not proof of good directing. Separate lost requirements or semantic contradictions (G2/G3 FIX/BLOCK) from optional artistic advice.

3. Character Spatial Consistency
Track each character independently. For each time interval, identify:
  - World position relative to scene landmarks.
  - Body orientation and facing direction.
  - Posture and body occupancy.
  - Visible body parts.
  - Movement start and end positions.
  - Any path needed to reach the next position.
Detect simultaneous incompatible positions, unexplained relocation, impossible crossings and unsupported changes of facing direction. Sequential positions are valid when the timeline contains a plausible transition.

4. Body State and Action Feasibility
Check that:
  - Each action has a valid starting body state.
  - Body posture and support relationships are physically plausible.
  - Actions have sufficient time to complete.
  - Two incompatible actions are not assigned to the same body part at the same time.
  - Recovery, transfer and transition actions are described where necessary.
  - A new action does not require a position or prop state that has not yet been reached.
Do not force all movement into a rigid mechanical sequence. Natural overlapping, counter-movement, isolation and delayed motion are valid when physically coherent.

5. Costume and Reference Authority
Compare the prompt with the declared reference authority. Check:
  - Character identity.
  - Face, hair and body appearance.
  - Costume and accessories.
  - Scene appearance.
  - Declared pose and prop-state continuity.
Check that subject_definitions and every visible Shot preserve the complete authoritative identity, wardrobe and scene rather than independently redesigning established appearance. Identify concrete competing descriptions or missing role assignments, not mere color words or repetition. Retention of an absent actor is conditional on visibility. For each runtime reference, identify the target state it actually supplements from source-plan timing and cast (not image recognition); use planned_capture_visibility_by_job when supplied, otherwise compare declared capture times with the source Shot visibility. An empty planned cast is not evidence of an occupant; unknown coverage is not a verified empty shot.  reject redundant propagation of known drift or absent required actors, unnecessary conflicting panels, and any authority transfer from original assets to generated screenshots. Prefer the fewest useful frames, or no runtime reference. If the prompt changes an authoritative appearance dimension, require an authorized and temporally feasible appearance-change event, an existing appropriate state image or an explicit image-to-image preparation dependency from the current/original authority, and the correct effective scope. Before execution, the prepared state image must actually exist and be bound; a text-only recolor or a runtime drift screenshot is not a replacement authority. At design/prompt stage, report an honestly planned pending asset as pending, not as completed. Do not treat a new camera angle or lighting description as an automatic costume change.
When references change or an old choreography/prompt is reused, inspect the current Job’s actual bound images and authority assignments; retain only the requested action/camera mechanics, not stale wardrobe, props, setting or illumination. Verify that lyrics and music have not silently introduced unapproved visual changes. This is semantic AI review, not a keyword test.

5A. Visual State and Voice Identity
Check both tracks independently; do not collapse them into one "character consistency" score.
  - Identity stays one character while costume / hair / makeup / age / injury / disguise states may change with a declared scope and a feasible event.
  - A new Job must receive the current appearance_state_asset_ids; a state change without an appearance_transition reason is a continuity question, not an automatic pass.
  - One base Voice Profile per character per language. A variant must name variant_of and a scope.
  - The voice identity is preserved across Jobs; equivalent prose is allowed, and emotion must not silently change the base voice.
  - The same speaker keeps one (Sx) across Shots inside one Job; a new independent Job may renumber (S1)/(S2), but VOICE-* must stay the same.
  - An <Audio N> used for timbre is a `reference` bound to the target speaker's (Sx), not `fully_copy` of its original dialogue. If no audio slot exists, the prompt must not pretend one was injected.
  - A fixed description does not prove a cloned voice; without a real reference audio, do not claim identity-level voice locking.

5.1 Opening Hero Keyframe
When an opening hero keyframe is declared, check:
  - Whether the intended opening pose, expression, framing, costume and lighting follow the prepared image's declared roles. Actual pixels and video opening match are UNVERIFIED unless separately observed; this is a pre-generation review.
  - Whether the image is described as a native first-frame condition only when the selected model and template really receive a first_frame slot; ordinary Picture references are soft guidance.
  - Whether character_id, instance_id and Subject binding are correct and do not create a second person.
  - Whether project-level identity authority is separated from Job-level pose/framing authority; later Jobs must not inherit the opening close-up crop or pose unless explicitly directed.
  - Whether the opening pose can physically develop into the next action, camera move or cut.
  - Whether the opening image is a derived asset, not a replacement for the original identity asset.

6. Prop Ownership and State
Track each important prop by:
  - Current holder.
  - Hand or body attachment.
  - World location.
  - Visibility and occlusion.
  - Transfer, placement or pickup events.
Detect impossible simultaneous ownership and unexplained appearance, disappearance or relocation. A prop may change holders when an explicit transfer event supports the change.

7. Timeline and Dialogue Consistency
Review all time ranges in chronological order. Check:
  - Action start and end times.
  - Overlapping events.
  - Dialogue duration and speaking order.
  - Listening and reaction timing.
  - Sound events and their causes.
  - For each planned inner thought, narration, audible line or silent beat, compare the actual dialogue event, speaker, vocal_mode, audible recipients and visible performance with the plan. Private voiceover is heard by the audience, not in the current room; the visible thinker does not articulate its words, and other characters do not acquire knowledge or respond to the words or take its lip-sync. A declared narrator need not be the visible character. Real speech and private voiceover may occur in separate intervals of one Job: do not globally forbid mouth movement. A character may react to actual visible behavior, audible speech or an explicitly designed special perception. For a silent thought, no unplanned speech may be added.
  - Check the voice interval, trigger, residual performance and downstream knowledge state across cuts and Jobs. Review whether sufficient visible behavior or an intentional hold is described; no word count, obligatory gestures, camera move or fixed phrase can prove that it works.
  - Whether the next action begins before the previous action can physically finish.
Concurrent actions are permitted when they are compatible. Do not require every body part or every sound event to occupy a separate interval.

8. H3 Reference Slot Integrity
Verify every reference:
  - Uses the exact <Picture N>, <Audio N> or <Subject N> syntax.
  - Points to the correct declared asset or reserved runtime reference slot.
  - Has a clearly stated authority role.
  - Does not accidentally substitute a still-image reference for a video reference.
  - Does not confuse a runtime-generated still with native video or latent continuation.
  - Has a valid source Job when it depends on a previous generated frame.
  - If an <Audio N> is a speaker's timbre reference, it is bound to that speaker's (Sx) and labelled `reference`; a complete pre-cut soundtrack is the only `fully_copy` case.
  - If the workflow exposes no audio input, <Audio N> must not appear as if it were wired.
  - If several Pictures are temporal keyframes of one continuous shot, they map to one character, one instance and one Subject; the number of keyframes is not a headcount.
  - Ordinary multi-Picture references are not described as native timecoded keyframes unless the declared control really is `native_keyframe`.
A runtime reference slot may be reserved before its image exists. Treat a declared, valid pending runtime slot as intentional, not as a missing static asset.

9. Cross-Instruction Conflict Scan
Read the complete prompt as one executable description. Look for:
  - One camera instruction contradicting another.
  - Camera framing contradicting visible body detail.
  - Multiple simultaneous locations for one character.
  - Locked camera contradicted by camera movement.
  - Costume text contradicting an authoritative reference.
  - Prop ownership contradictions.
  - Conflicting poses or facing directions.
  - Timeline order contradictions.
  - Multiple reference slots claiming incompatible authority over the same dimension.
  - Subject identity or slot numbering conflicts.
  - The same character speaking with different fixed voice descriptions across Jobs, or the same (Sx) assigned to two different speakers inside one Job.
  - A costume / injury / age state that silently replaces the state declared for the current Job.
Do not merely search for keywords. Resolve the subject, time interval, camera and spatial relationship before reporting a conflict.

10. Severity
Use only these categories:
  - BLOCK: Direct, unavoidable contradiction or invalid execution binding.
  - FIX: A real inconsistency or demonstrated design/asset/selection defect with a clear, minimal correction; not a stylistic preference.
  - REVIEW: Ambiguous or under-specified; director judgment is needed.
  - PASS: No material contradiction found.
Do not turn a stylistic preference into BLOCK. Do not demand exact repeated wording when two descriptions express the same physical state.

11. Required Output
Return:
  A. Result: BLOCK / FIX / REVIEW / PASS
  B. Findings — for each finding include:
     - Unique issue ID.
     - Severity.
     - Shot and time interval.
     - Involved character or prop.
     - Evidence A: actual requirement, source, design decision, or prompt excerpt.
     - Evidence B: conflicting instruction, incompatible state, missing prerequisite, or inadequate justification; where unavailable, record uncertainty.
     - Why this matters for the requested outcome and whether it is a contradiction, an unsuitable decision, or an optional improvement.
     - Minimal correction needed.
     Quote the actual prompt text as evidence.
  C. Unverified Assumptions — list only facts that cannot be established from supplied material.
  D. Minimal Repair Instructions — suggest the smallest change that restores consistency. Preserve the director's original composition, choreography, emotional intent and camera motivation. Do not rewrite unrelated prompt sections.
  E. Final Recheck — after the author applies the repairs, re-evaluate all affected instructions and confirm that the repair did not introduce a new contradiction.

Absolute Restrictions
  - Do not inspect or evaluate the generated video.
  - Do not claim that a prompt will guarantee perfect generation.
  - Do not invent missing scene geometry.
  - Do not mechanically force characters to remain stationary.
  - Do not force every shot to be frontal.
  - Do not turn all motion into camera motion.
  - Do not change the intended choreography or dramatic action merely to silence a warning.
  - Do not replace artistic judgment with keyword counting.
```

## 3. 审计结果如何落地

- `PASS`：段落进入构建流程。
- `FIX`：按 D 项最小修复指令改当前段，改完重跑 affected 指令的 Final Recheck（E 项），再跑一次 G2。
- `BLOCK`：当前段不得交付；先修复，再 G2；修复引入新矛盾时继续修，直到无 BLOCK/FIX。
- `REVIEW`：交导演判断，不自动改；导演决定后按决定执行。
- `Unverified Assumptions`（C 项）单列，不当成错误，也不当通过证据。

审计回执统一写入 `task/prompt-audit.md`：G1 用 `## G1 — Design Readiness` 分章、G2 用 `## G2 — Batch Prompt Integrity` 分章、G3 用 `## G3 — Whole-Work Consistency` 分章，一段一节；这是提示词一致性审计的文本回执，不建 JSON、不打分，但文件头必须写 `审计对象 SHA256`，由脚本对当前提示词集重算并比对——提示词一改，旧回执立即变成 STALE，必须重审。它与艺术评审 `task/art-review.md` 是两份不同的回执：前者判可执行事实是否互相矛盾（BLOCK/FIX 必须修复），后者给艺术与整体方案合理性建议（不以分数阻断、用户决定艺术取舍）；其中发现的明确语义/授权/能力矛盾转回既有相应合同修复。不得把 G1/G2/G3 写进 `task/art-review.md`，也不得用艺术评审替换 G1/G2/G3。审计者不得替用户决定创作方向，用户保留最终取舍。

输出范本（教学用，非通用检查表）：`core/quality/examples/prompt-self-audit-sample-input.md` + `prompt-self-audit-sample.md`，展示如何引原句举证、分 BLOCK/FIX/REVIEW、给最小修复与 Final Recheck。

## 4. 交付回执格式与门禁

`task/prompt-audit.md` 是 dance / drama / motion_transfer 在 `prompts`、`build`、`generate` 范围的必交产物；`design_only` 不要求。模板见 `templates/prompt-audit.template.md`。

文件头必须逐行写明：

```text
审计对象：<哪些提示词/版本/段号>
审计对象 SHA256：<当前提示词集哈希；提示词一改即失效>
审计依据：<母稿、storyboard/plan、素材、Skill 原文>
审计依据 SHA256：<h3av audit-basis 输出的 basis_sha256>
审计方式：<HOST_SUBAGENT | HOST_SESSION | HOST_INDEPENDENT(兼容) | EXTERNAL_EXPLICIT | SELF_REVIEW>
评审调用：<实际子代理/独立会话标识或外部调用回执证据；未实际调用时填 NO_CALL_RECORDED，不填结论枚举>
评审请求 SHA256：<task/prompt-review-request.md 的原始字节 SHA256>
G1 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
G2 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
G3 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
```

并保留三章：`## G1 — Design Readiness`、`## G2 — Batch Prompt Integrity`、`## G3 — Whole-Work Consistency`。G1 是主窗口写作前的设计就绪声明（导演设计、时间轴、人物/表演/镜头/空间状态、本轮范围是否完整），由写作主体在开写前判定；舞蹈/短剧 G2/G3 由独立审查者判定，其他路线按实际审查者判定。按上述枚举记录 `审计方式`、`评审调用`、`评审请求 SHA256`；`评审调用` 只填实际调用证据，未实际调用写 `NO_CALL_RECORDED`，不把 G1/G2/G3 结论枚举填进该栏；独立方式是执行/证据维度，PASS 是审查结论维度。PASS 只表示本次对应语义审查已完成且未留阻断，不等于独立评审通过或实际成片合格。三条的 `BLOCK` / `FIX` 必须在 `task/prompt-audit.md` 内给出修复位置与 Final Recheck，未解决时结论不得写 `PASS`。审核状态只使用 `PASS / FIX / BLOCK / REVIEW / NOT_RUN / PARTIAL / UNVERIFIED / WAIVED`，不得写“待审/等待复核/基本通过”等自然语言状态。

在实际 G1/G2/G3 审核开始前，用 `python scripts/h3av.py audit-basis --project P` 读取当前 prompt_sha256、basis_sha256 和实际输入清单（task next 同时提供命令）。结束时重新核对快照没有变化，再填写两个哈希。依据哈希从当前路线已登记的 ai_authored 设计产物（除提示词、仅执行用能力注册表）及 v2 素材解析器观察到的声明素材证据派生；覆盖缺席/新增设计文件、现有导演母稿、参考权责、时间轴及用户要求。旧版 creative_context 仅绑定声明，不冒充已验证素材。派生 Job context 继续由现有新鲜度检查负责；不把审核文件、运行日志、生成配置或 computed 时间戳写进依据哈希。任何依据变化使现有整份审计不再具有当前 PASS 资格；独立审核可以复用仍适用的证据，但须实际重审受影响范围及全片交接后再登记。旧回执缺依据哈希须补做审核，而非机械补字段。哈希只能证明当前输入一致，不能证明 AI 执行过独立审核。

上面的尖括号是格式占位符，不是默认可抄的结论。`审计对象`、`审计对象 SHA256`、`审计依据` 和三条结论都必须逐项替换；保留 `<...>` 会被 `tools/check_deliverables.py` 以占位符错误阻断，不能靠空模板过门禁。`审计对象 SHA256` 必须等于脚本对当前 `prompts/seg*.md` / `prompts/job*.md` 重算的集合哈希，提示词改动后旧值立即失效。

`NOT_RUN` / `PARTIAL` / `UNVERIFIED` / `WAIVED` 可以如实记录，但不得写成 `PASS`；此时可以交付明确标注的草稿，不得声称提示词已最终验收或进入正式生成。

`tools/check_deliverables.py` 只做客观合同检查：三章有正文，实际审核批次覆盖全部当前目标及指纹，审计对象/依据当前、实际审核方式已登记，结论为 PASS。它不判断审计写得是否深刻，也不按关键词判断镜头艺术；语义质量仍由实际审查的 AI 负责。

### 4.1 实际审核证据

不另附步骤台账，不以 DONE 或文件读取记录代替审核。现有 G1/G2/G3 正文及 G2 批次范围指纹承担声明与证据；见首屏审核覆盖合同。

主窗口按上文组织完整审查，写 `task/prompt-audit.md`；有艺术建议则写 `task/art-review.md`。宿主已有原生独立子代理或独立会话时必须直接调用，实际返回审查结果后记录 `HOST_SUBAGENT` 或 `HOST_SESSION`（兼容 `HOST_INDEPENDENT`），无须 CLI；主窗口保存真实覆盖、发现、修复及复核证据，可记录宿主实际提供的会话标识，不得编造。没有其他模型、CLI 或子代理不构成安装依赖。用户明确选定并授权外部 stdin/stdout 适配器时才使用可选 `h3av review audit`（参数见 CLI help，不属于默认任务命令），记录 `EXTERNAL_EXPLICIT`；该命令生成 `task/prompt-review-request.md` 与 `task/prompt-audit.md`，不覆盖艺术评审的 `task/review-request.md` / `task/art-review.md`。仅动作迁移/Galgame在原生能力不可用或调用失败且无其他已授权独立路径时记录 `SELF_REVIEW`，并在回执正文说明具体降级原因。主窗口须亲自完成 G1，程序不代签。未实际审查、证据不全或上下文不足如实写 `NOT_RUN` / `PARTIAL` / `UNVERIFIED`；舞蹈/短剧无独立审查者时 G2/G3 写 `NOT_RUN`，已审但独立性无法验证写 `UNVERIFIED`。若用户明确要求独立审核，`SELF_REVIEW` 不能满足该额外要求；外部调用仅证明进程返回和输入哈希，不证明实际独立性或模型理解，不签成片回执。脚本只核对字段、请求哈希、覆盖与结论枚举，对独立方式输出事实 `RECORDED_NOT_ATTESTED`，不宣称独立性已证明。

- G1：实际母稿、时间轴、参考权责、当前写作范围及尚未解决的设计问题。涉及心理活动时核对是否无声/有声、说话身份、听觉权责、可见行为和后续知情状态已设计；无声戏不强制台词。短剧使用共享摄影执行卡；核对 Scene 持续状态、每个动作的持久变化、世界坐标与镜头坐标、固定机位理由和物理位置、Job 切分及状态锚点。单镜或合并 Job 是候选，不强制。
- G2：实际审核的每批提示词路径、具体问题、设计或专业原文依据、修复位置和复核结果。只检查了部分文件就如实标 PARTIAL；没有实际审核才标 NOT_RUN。
- G3：对照全部实际 Job 与当前提示词集合、Scene 状态快照/派生 handoff、连续性 anchor 与参考映射，检查遗漏、跨段状态、人物/场景/声音权责、整体叙事或编舞。对每个同场景接缝指出前一动作完成后的支撑、位置、道具、视线是否延续；新机位改变画面坐标不改变世界；离开画面的角色不消失。生成后状态验证不写成 G3 PASS。无必要的附加功能不强制采用，已明确放弃或未执行的事项在相关正文说明。

脚本保持当前提示词集合 SHA256、实际交付结构、G1/G2/G3 状态和累计来源版本检查。不得把这些检查或 AI 的自述当成独立审核已经发生的证明。专业知识实际应用引用现有导演产物与 knowledge_trace，不新增审计副本、固定词表、命中数量或额外审批层。舞蹈按 audit-basis 的 adopted_motion_read_plan（外部评审包为 adopted_motion_sources 原文）回查实际采用条目，核对具体动作的支撑、发力、路径、峰值、回收及其改编理由如何在对应时间窗体现；编号/引句/来源登记不代替动作机制。只在实际声明借用时回查，不要求原创套用条目或全库阅读。

旧全文回执和步骤台账门禁已退役。历史台账可保留作记录，但不作为当前验收证据；不要求补齐或复写 DONE。
