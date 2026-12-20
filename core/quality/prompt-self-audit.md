# H3 Prompt Self-Audit — 语义审计与 G1/G2/G3 回执

> 本文件是 G1/G2/G3 语义审核范围、覆盖合同与回执格式的唯一权威。独立审查者的调用与独立性口径见 `core/quality/review-protocol.md`；产物所有权见 `core/quality/deliverables.md`；短剧构建后的真实图片分镜预演另按 `IMAGE_GEN.md` 合同执行，不能用本审计替代或豁免。

## 0. 职责与范围

- G1 由主窗口对照用户需求、原始母稿、导演意图、参考权责、能力和时间轴。舞蹈与短剧写一行 `分类复核：{"L0":"事实","L1":"业务","L2":"风格","L3":"风险"}`，用本次实际证据替换示例。脚本负责参数、哈希、音轨、槽位及实际提交校验。
- G2 由独立审稿人阅读本批全部 H3 正文，仅审艺术性。舞蹈关注舞句、音乐表现、身体与摄影；短剧关注动机、心理外化与表演；其他专项按镜头取舍。每批一句实际判断，只有问题写段/镜、原因与最小修复。不交逐镜 L0–L3 表。
- G3 通读全片提示词，仅简评整体艺术发展和关键接缝，不逐对复述。可由同一独立审稿人连续完成。独立性、调用与未执行状态按 `review-protocol.md`。舞蹈和短剧无法独立复核记 NOT_RUN，无法验证记 UNVERIFIED，均不能放行。

## 1. 纯文字投喂

运行 `python dance-quality-system/build_review_request.py --route dance --project P --prompt-audit --write --summary`，换成实际路线。给审稿人传保存的请求正文，勿传工作区、图片、素材清单、执行参数、全量母稿、G1 意见或聊天历史。关闭审稿人工具权限，禁止读图、访问项目、联网和生图。默认由用户自行查看本地预演图。仅用户明确请求时主窗口可按范围看图，提示词审核仍保持纯文本。

长片可在宿主允许时并行分批。先保存完整请求，再以同一命令去掉 `--write --summary`，用 `--g2-batch 1/4` 至 `4/4` 分别取得各批输入。按实际完成范围登记各批及独立调用证据，所有批次须对应同一完整请求摘要。G3 只做一次全片复核。批数按需要决定。

**审核覆盖合同（现行）**：不增加审核轮次、文件、评分或关键词门禁。G1、G3 必须各有实际判断正文；G2 每批在现有章节登记真实已审文件及当前指纹，支持一批审多段：
```text
审核批次：{"files":{"prompts/job01.md":"实际SHA256","prompts/job02.md":"实际SHA256"},"basis_sha256":"本次审计依据SHA256","status":"PASS"}
此处写本批实际审核依据、发现、修复及复核（无问题可写具体通过依据）。
```
`h3av audit-basis --project P` 输出 `review_targets`，是待审核清单，不是已审证据。每批实际审完才登记；未审/过期/重复/未知目标或空证据禁止正式推进。全片 G3 实际复核接缝和变化。设计依据不变时可复用未变化的批次；提示词变更须重审受影响批次和全局 G3。设计依据变化时逐批复核后重新登记，不能只刷新哈希。审核规范版本也绑定依据哈希，旧回执须实际复核迁移。外部 reviewer 必须显式返回 g2_coverage；脚本不会根据请求清单自动声称已审核。独立性与语义质量仍不可由本地自填回执证明。Runner 提交前复查当前回执。


**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


## 2. 主窗口设计与修复备查

下列原有专业检查只供主窗口按问题查阅，不附加给 G2/G3，不要求逐条输出。素材依据用用户声明与工程合同，不能擅自看图。

```text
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

只在实际审完当前范围后记录 PASS。FIX 或 BLOCK 给出最小可执行修复，主窗口处理后重审受影响范围，G3 对最终版本复核。模板见 `templates/prompt-audit.template.md`。不得自动转移旧 PASS。

## 4. 交付回执格式与门禁

使用现有 `task/prompt-audit.md`，登记当前对象、依据、哈希、审计方式、评审调用、完整请求 SHA256、G1/G2/G3 结论和 Final Recheck。状态使用 PASS / FIX / BLOCK / REVIEW / NOT_RUN / PARTIAL / UNVERIFIED / WAIVED。旧逐镜记录若继续提交仍须完整有效。旧全量审核包须按纯文字合同重新生成并复核。

### 4.1 实际审核证据

G1 主窗口实际核查。G2 每批记录已审文件及指纹、具体简评与必要修复。G3 记录全片艺术结论。文件、状态和调用声明不能证明理解或艺术质量。定位、授权、预演和最终成片验收各自保留原有执行检查。
