# 主窗口提示词设计与返修参考

下列原有专业检查只供主窗口按问题查阅，不附加给 G2/G3，不要求逐条输出。素材依据用用户声明与工程合同，不能擅自看图。

```text
0B. Dynamic Style & Task Audit (L0–L3, within this same pass)
First read the resolved `director_intent` from the current business plan (or the route master's embedded `director_intent` / compatible legacy fields). Do not impose an undeclared default style. Apply only the layers relevant to this task and work:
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
  - This repair pass operates on the written prompt, storyboard, and design evidence. Do not treat a generated video as a substitute prompt audit; if a separate visual check was requested and is available, use its observed discrepancy only as evidence to trace back to a design or prompt instruction, then repair that instruction at its source instead of appending generic negative wording.
  - Do not claim that a prompt will guarantee perfect generation.
  - Do not invent missing scene geometry.
  - Do not mechanically force characters to remain stationary.
  - Do not force every shot to be frontal.
  - Do not turn all motion into camera motion.
  - Do not change the intended choreography or dramatic action merely to silence a warning.
  - Do not replace artistic judgment with keyword counting.
```
