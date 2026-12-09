---
name: h3-multimodal-prompt
description: Write a complete H3 prompt in the correct official generation mode (T2VA/I2VA/Ref2VA) from the integrated dance composition, storyboard, music and references, or, for mode=drama, compile one Job of the approved director plan. Use as the final prompt-writing step - after the DANCE_PROMPT_COMPLIANCE_AUDIT gate for dance, after the director-plan review for drama.
---

# Skill: H3 Multimodal Prompt Writing (Dance) and Compilation (Drama)

> 校验口径（2026-12-09）：脚本只约束产出格式，唯一入口 `tools/gate.py` → `tools/final_format.py`；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

## Goal
For dance: write each segment as one complete H3 prompt from the integrated choreography, camera, reference and audio design. For `mode=drama`: compile one Job of the approved director plan. Both use the correct official video-generation mode.

## 0. 编译前置（三关，缺一不许写一个字的提示词）

| 门 | 命令 | 不过的后果 |
|---|---|---|
| 输入完整性 | `tools\gate.py <项目根>` | `CONTEXT_INCOMPLETE`：Skill 未全文读、图未看、音频未听、约束未记录 |
| 全片母稿 | `tools\gate.py <项目根>` | 母稿缺失或没覆盖全时间轴 |
| 编舞合同 | `check_composition.py contract` | 非 `CONTRACT_PASS`（`BLOCKED` / `NOT_RUN` 都停） |

写完之后再跑 `tools\final_format.py <项目根>`：段数、段号、时长、版本必须与母稿一致；母稿与每段都带同一个 `version:`，混版即失败。提示词与母稿属于同一支舞、同一套镜头与光线设计。

两条路线的写作方式不同：

- **Dance 路线——导演整合写作。** 每段 prompt 由 AI 从整合编舞（`dance-composition.json`）、`storyboard.json`、音乐时间轴与参考图出发写成一段完整连贯的 H3 prompt：本段在全片中的作用与情绪、动作的实际执行过程与姿态传递、重拍与歌词事件、人物/服装/场景与参考图权责、镜头构图与物理机位、运镜触发、剪辑与段间衔接，以及当前 H3 模式要求的字段与多模态标签。动作库机制、音乐、人物、环境与摄影在正文里融合成流畅的舞蹈表达；为动作清晰、H3 可执行性和段间衔接做合理的表达与局部适配是允许的。不是把 chain description 原样拼进 prompt，也不要求正文出现动作库编号。整支舞的构思与母稿一致；不为单段跑通而重置人物、机位或光线。
- **Drama 路线——按批准计划编译。** `mode=drama` 的提示词只依据 approved `task/drama/drama-plan.json` 编译（§9），不在编译时新增动作、换机位、改光向、添道具。

## Design model — six layers, one document

An H3 prompt is a design document a model has to read, not a form to fill in. It answers six questions in a fixed order, and each answer has one authority source:

| Layer | Question | Where it lands | Authority |
|---|---|---|---|
| Identity | who is on screen | `subject_definitions` / integrated description | anchors: registry slots, `<Picture N>` assigned that role |
| World | where this happens | reference-authority line + description | Picture 1's world, the scene's art direction |
| Clock | when each thing happens | local cut timestamps, `[Shot N]` | the approved segment plan and its beats |
| Body | what she physically does | `detailed_description` | the integrated choreography (library mechanics, adaptations and original movement), written as one continuous dance |
| Camera | how it is seen | one trajectory carried through the Shots | the storyboard camera block, compiled verbatim |
| Sound | what is heard | `overall_soundscape` / `non_diegetic_music` / timeline events | §7 sound field |

Design order is identity → world → clock → body → camera → sound; compiling order follows the same sequence, because each later layer has to be readable inside the earlier ones. The document is written once in that order, so nothing is "filled in afterwards".

Two rules hold across all six layers: identity and looks are delegated to anchors and never restated in words; camera and world relations are written as relations, never as measurements (`h3-camera-director` §1).

## 0. Pre-write gate (mandatory, before ANY `segNN.md`)
The prompt body is compiled from these three decisions, so all three exist before the first sentence is written:
1. **Private layer**: was it offered in P0? If the user enabled it, were the route's entries loaded (see `PRIVATE_LAYER.md`)?
2. **LoRA decision**: does `task/lora_decision.json` exist with `status=approved` and every enabled LoRA `user_confirmed=true` (see `LORA_DECISION.md`)? If LoRA/private rules apply and the file is missing or `pending_review`, **stop and ask the user — do NOT write prompts**. Trigger words or style rules decided after prompts exist force a full rewrite.
3. **Consistency registry & anchors**: prompts reach reference images only through the task's consistency registry — the art bible (visual bible + character/scene/prop visual entries), the slot registry (characters/scenes/props/address table), and the image batch plan the user confirmed (batch 0 = leads + this episode's scenes; tell the user the recommended scale before generating). Every character/scene/prop in the body resolves to a registry slot; identity and looks are delegated to anchors. If the user provides no image workflow at all, the first segment runs T2VA with the characters fully locked in words, and its last frame becomes the character reference for the rest of the episode. Contract: `skills/python-script-generator/references/reference-strategy.md`.
The gate runs at the point of execution, not only in the entry documents.

## 1. Select the mode

The mode is decided by what the references actually supply, not by preference:

| References on hand | Mode | What the body designs |
|---|---|---|
| text only | T2VA | the whole visual and audio timeline from words |
| one first frame | I2VA | the development that follows from that frame |
| first + last frame | FL2VA | the continuous path from first to last |
| final frame only | L2VA | a plausible path that lands on that frame |
| multiple / full references | Ref2VA | the six-section format with a stated relationship per reference |

Each prompt uses one of these formats exactly; a partial mix produces a hybrid no workflow accepts.

## 2. Required field structures

### T2VA / I2VA / FL2VA / L2VA

Use the exact alignment instruction for the chosen mode when applicable, followed by:

```text
integrated_multimodal_description: ...
overall_soundscape: ...
non_diegetic_music: ...
```

**Single audio authority**: `non_diegetic_music` is the only field that states how `<Audio 1>` is used; it must name the tag explicitly. **`<Audio 1>` is the pre-cut, complete soundtrack supplied for THIS segment** — the upstream切割 has already split the source track into SEG01.mp3, SEG02.mp3, … . Use the entire file continuously and unchanged from the first video frame to the last; no added music, no looping, no re-timing. Never write original full-track offsets (`from 147.44s to 161.84s of the source track`) into the prompt: H3 never sees the full track and would be asked to re-cut audio it cannot access. `retention_analysis` and `non_diegetic_music` never maintain two separate descriptions of the same audio fact — the compiler emits both from one `Audio Scope` record. `tools/final_format.py` reports `E_AUDIO_GLOBAL_OFFSET` (original-track offsets) and `E_AUDIO_REQUIRE_H3_CUT` (asks H3 to cut audio) - these check that the pre-cut contract is not contradicted. Field placement itself is a design matter and is not mechanically checked. Segment-local time facts live in the upstream切割清单, not in the H3 body.

### Ref2VA

Use exactly these six sections, in order:

```text
subject_definitions:
...
summary:
...
retention_analysis:
...
detailed_description:
...
overall_soundscape:
...
non_diegetic_music:
...
```

**The six-section family is only for Ref2VA** — that is, whenever the request actually uses reference conditioning: reference images (including multi-image references with no video at all), reference video, or reference audio. A `<Video 1>` guide video is one possible reference input, not a precondition for Ref2VA. Every other mode uses `integrated_multimodal_description` — shipping a Ref2VA-shaped prompt to a non-Ref2VA workflow is a field-contract failure (`E_FIELD_CONTRACT`), not a naming difference. The compile gate reads the workflow's actual input slots before choosing the family; it does not infer the mode from whether a video file happens to exist.

## 3. Reference-label discipline

Labels are the vocabulary the body uses to point at material. Each one is defined once, given a role, and then kept stable across every field.

- Exact labels with spaces and case: `<Picture 1>`, `<Video 1>`, `<Audio 1>`, `<Subject 1>`.
- One role per label, written once at first mention, unchanged afterwards.
- `<Subject N>` is reusable referenced content; `<Picture N>` is a concrete frame or shot-planning anchor; `<Video N>` supplies source motion or temporal structure; `<Audio N>` supplies an audio signal.
- Labels exist for the assets the user actually provided; a role the user did not supply stays in words.
- An identity/costume image carries identity and costume. Environment, lighting, props, camera and starting pose come from whichever reference was assigned those roles.
- When the user designated Picture 1 as WHO+WHERE+world authority, it keeps the full visual world role; identity is one part of it, not its whole scope.
- **The image is the fact; the prompt declares the mapping, not the face.** A Picture assigned identity authority is not re-described in words: name who it anchors and what it preserves (`<Picture 1> is the visual identity authority for LIU. Preserve her depicted appearance as shown. Do not reinterpret or restate her visual features.`), and stop there. No second pass over face shape, hair, skin, body type, age impression or costume details — that text competes with the image and is the usual cause of drift. Describe appearance only when the user explicitly asked to change it, and then only the changed item, under a single `APPEARANCE CHANGE` line. `tools/h3_rules/contracts.py` flags `W_APPEARANCE_RESTATED` for the review; it is a signal, not a gate.
- **同一人物只有一个 `<Subject N>`**：新增服饰、妆面、局部特写参考图时，把该图的职责并入已有 Subject 的锚定说明（如 "<Picture 2> supplies only the close costume detail"），**不再新建第二个 Subject**——即使写了 "same identity"，模型仍可能按两个人物实体解析。这条由评审核对（脚本不判）；只有画面里确有第二个人物时才增加 `<Subject N>`，并遵守 §5 的多人锚定。
- **Multi-person `<Picture 1>`**: every person in the image gets a separate `<Subject N>` with independent facial / hair / outfit / body anchors (see `reference-mapper` §5). Subject numbers are identities and stay fixed while screen position changes. State the person count, write each Picture→Subject mapping, and bind identities with their spatial relations in `subject_definitions` + `detailed_description` for Ref2VA, or in `integrated_multimodal_description` for the other modes (the two field families are mode-specific — one prompt uses one family).
- **Asynchronous duet**: each `<Subject N>` gets its own action paragraph. The non-leading performer has a concrete, renderable still state (folded arms, weight on one leg, head turned toward the partner) rather than a bare "stays still", and the body names the exact second when the observing performer joins. A non-symmetrical ending describes each performer's final pose independently.
- When Video 1 serves as motion/camera reference only, the body states that the target takes its visual world from Picture 1 and that the scene itself comes from Picture 1.
- **A previous segment's last-frame still is used one of two ways, and the director states which (never a default).** (1) **Tail-frame chain** (`seam_method: tail_frame_chain`): the rendered last frame is the next segment's hard first frame (tail-frame template, first frame only); camera, light direction and blocking are written identically across the seam, and per the engine reference that segment carries no reference images, guide video or pins. (2) **Keyframe reconstruction** (`seam_method: keyframe_reconstruction`): the still is a continuity *reference*, not a boundary frame — the new segment may recompose, and what the still carries is declared per dimension, because four authorities are separate: identity and costume, scene and visual world, the current motion start, and camera and composition. As a **motion-start anchor** (`motion_start_anchor` in `creative_decisions.json`) it carries support, weight, pose, facing and local momentum, while camera, framing, shot size and composition are explicitly discarded; used only for `visual_consistency` it retains person and world only. It enters through Ref2VA with `partially_preserved` retention that states which categories are kept and which change, and never on an AddGuide segment (the guide frames already carry it). A seam may also be a **hard cut** (`hard_cut`): the previous frame is not used at all and continuity rests on the handoff text and the regular references. Hard cuts carry no tail frame (`reference-strategy.md`); dance segments that recompose use keyframe reconstruction only. Without a real tail frame or a working guide, a prompt must not claim continuous continuation in words alone.

## 4. Ref2VA retention relationships

Use correct relationship labels for each referenced Subject/Audio:
- `fully_preserved`: full scope retained.
- `partially_preserved`: only specified categories retained; describe what changes.
- `transferred`: a specified property moves to a new carrier.
- `weak_reference`: only a quality/style is referenced and may be adapted.

Audio relation:
- `fully_copy`: supplied audio is reused 1:1 as complete soundtrack.
- `partially_copy`: only a part/layer is reused or edited.
- `reference`: audio informs style/timing/timbre/content without direct signal copying.
- `weak_reference`: only a broad class/quality is used.

When audio is only a timing guide, state `partially_copy` and note that it supplies rhythm only.

**Audio input contract**: the audio file delivered to a segment is already the complete, pre-cut soundtrack for that segment (`audio_file` → `ref_audio_0`). Use it in full, from the first frame to the last. The relationship word is `fully_copy` for this case. Original-track offsets belong in `cuts_manifest.json`, which records how the full song was split; never repeat that metadata in the H3 body. A segment without its own `audio_file` has no `<Audio 1>` to inject - write the soundscape in words instead.

## 5. Shot and time syntax

The segment has one clock. Cuts and camera moves both live on it.

- `[Shot 1]` has no timestamp.
- Later `[Shot N]` entries begin with a strictly increasing cut timestamp inside the Job duration: `[Shot 2] At 00:03.500, the camera cuts to...`.
- **Official cut-time format is `MM:SS.mmm`** (`00:03.500`). New prompts use it everywhere. Older `MM:SS.hh` (`00:03.50`) and `N.NNs` (`3.50s`) bodies still parse, but one prompt batch may not mix families. `tools/final_format.py` reports `E_TIMECODE` / `E_SHOT_SYNTAX`; the rule is about the model being able to place the cut, not style.
- `[Shot 1]` never carries a timestamp, and the shot count must equal the Job's `shot_refs`. A Job is one H3 generation, not necessarily one shot.
- Local timestamps use the segment's own clock; global source timestamps stay out of the segment body (the exact `<Audio 1>` source window is declared in §4, not in the action timeline).
- The action and its camera response share one timeline and, where the design allows, one Shot description.
- A cut earns its place by adding new visual information (subject, space, state, viewpoint, time); a framing change inside the same setup reads better as camera movement than as a new Shot.
- How a segment enters, and whether its boundary needs a camera change, is designed once in §6.1 and not restated per Shot.

## 6. Dance-specific prompt content

### 6.1 Boundary decisions: intent first, tool second

A boundary is a **director's decision about what the audience should see**, not a signal-processing result. Decide in this order; the tool follows the intent:

1. **Should the image be continuous?** Does the audience need to watch the same body state carry across the cut? Music continuity alone does not answer this — a line may still be singing while the director deliberately cuts to a low-angle close-up of a sleeve crossing the lens, revealing a new pose.
2. **What exactly continues?** Full-body weight/support/momentum, or only a local detail (wrist, sleeve edge, gaze)? State the carried element concretely.
3. **Which technique realizes it?** Full-body continuation → **AddGuide** (the workflow's `MiniMaxH3AddGuide` feeding previous frames). Local detail → Match Cut / a frame reference. A deliberate change of framing, viewpoint or mood → independent generation.
4. **Is it actually wired?** AddGuide exists only when the real workflow exposes the guide input, `task/creative_decisions.json` records `addguide.use`, and `project.json` `video_ref` hands the previous segment's video to the guide node. A prompt saying `continue directly` cannot replace that connection. `tools/final_format.py` blocks the decision/wiring mismatch.

**Music continuity is a reference signal, never a use condition.** A continuing lyric or phrase is material for the *artistic* choice; it does not by itself select AddGuide. **Choreographic theme continuity is not body-state continuity either** — a recurring figure-eight may legitimately return from a fresh setup.

AddGuide is a generation-control technique, not a transition design. Its single authoritative contract is `references/creative-decisions.md` §A/§B and `tools/final_format.py`; this section merely says how the decision reaches the prompt. Do not duplicate that contract here, and do not treat its budget as a quota: consecutive-use limits record a continuity pattern, not a target to fill.

**Workflow capability:** when the supplied workflow has no guide-frame input, every boundary is an independent generation and the opening Shot carries the transition through camera design (new observation side, lateral slide, short arc, level change or occlusion). Record it as `unsupported` in the decision file, not as a wordy prompt workaround.

**Entry mode by decision:**

| AddGuide | Entry mode | Opening Shot camera |
|---|---|---|
| yes | `CONTINUOUS HANDOFF` | hold or drift slightly; the carried pose bridges the boundary |
| yes, with identity/outfit reaffirmation | `VISUAL RE-ANCHOR + BODY HANDOFF` | gentle reposition that supports the re-anchor |
| no, opening segment | `INITIAL REFERENCE` | establish the world and both performers from `<Picture 1>` |
| no, new phrase | `REFERENCE RESET` | deliberate camera change |

**Writing the entry** — the first line of `detailed_description` states the chosen mode plus the concrete body state, before reference authority:

`CONTINUOUS HANDOFF: continue directly from S01's final frame — both performers hold hands at chest height and are still leaning toward each other.`

`REFERENCE RESET: both performers start from the composition in <Picture 1>, facing forward in separate lanes.`

### 6.2 Other dance rules

Read the segment as a design, section by section:

- **Authority first**: open with reference authority and the target visual mode.
- **Engine and in-state**: state the persistent dance engine and the segment's in-state.
- **Body before labels**: write the segment's movement as executable, continuous body mechanics — where the weight is, what the hands do, how the spine travels, how one motion hands over to the next — fusing library mechanics, adaptations and original movement into the dance this segment performs. Library chain IDs stay in the composition for traceability; the body never needs one.
- **One clock**: body movement and camera trajectory share one absolute local timeline, so a camera change lands on the beat that caused it.
- **Peak and recovery**: name the segment's main peak and its recovery explicitly; a window that ends mid-action ends there because that is the intended hand-off state.
- **Outgoing state**: close with the exact outgoing physical state, except for the final segment.
- **Audio use**: when the segment has an `audio_file`, `<Audio 1>` is that complete pre-cut file, bound to `ref_audio_0`, used in full with no re-cut. When no `audio_file` is supplied, no `<Audio 1>` tag is emitted.
- **Vocal performance**: ordinary dance keeps mouth and voice out of the performance; `(S1)` and `<d>[Language]...` appear only for a requested vocal performance with verified lyric timing.
- **Lyrics as structure**: lyrics supply emotion and phrase structure; objects, scenery and props come from the reference authority.
- **Final check**: before a segment prompt is final, run `DANCE_PROMPT_COMPLIANCE_AUDIT.md` (10 checks). Write library chains as concrete visible behavior; keep camera moves on the body's timeline; claim audio/frame alignment only where the H3 17k+5 frame grid supports it. If the Rev.1.14 action library is unavailable in this environment, mark the audit as downgraded rather than claiming library-level choreography.

## 7. Sound field separation

Three fields, three sources:

- Action-synchronous physical sound sits on the main timeline next to the action that makes it. A sound that happens on a visible contact (foot landing, door hinge, glass hitting the floor) is written at that moment, not only in the summary.
- Environmental ambience and physical sound fill `overall_soundscape`, 1–4 English sentences, one paragraph. Use `N/A` only when the user explicitly asked for complete silence.
- Audience-only score fills `non_diegetic_music`, 1–3 sentences, instrumentation + tempo + dynamic development, no abstract mood words. Use `N/A` when there is no audience score.
- Sound a character can hear (phone, speaker, TV, stage playback, radio) stays on the diegetic timeline in the main body. Only the audience hears the score.
- Every sound has a source: a user request, the location, or a contact that physically produces it — which is why the design writes the source, not just the sound.
- Dialogue stays foreground; ambience and score must not bury the line.

**Vocal modes decide the picture.** The director plan's `dialogue_lines[].vocal_mode` is authoritative:

| Mode | Body must say | Picture consequence |
|---|---|---|
| on-screen dialogue | `The woman (S1) says …: <d>[Chinese] …</d>` | face readable, mouth moves with the words |
| off-screen dialogue | `A man (S2) calls from the corridor beyond the door, his voice approaching from outside the frame: …` | speaker not in frame; voice direction stated |
| voiceover | `says in an off-screen voiceover: <d>…</d> while her lips remain completely closed` | the on-screen character's lips stay closed; never write it as lip-sync |
| device playback | `The phone speaker (S1) crackles with a filtered voice: …` | device named; no mouth movement caused by the device |
| singing | speaker ID + `<d>[Language] lyric</d>` + singing delivery | performance and mouth shape agree with the song |
| group vocal | `(S1,S2)` with `simultaneous` or overlapping delivery stated | each mouth has a visible source |

Official wording is fixed for voiceover (`says in an off-screen voiceover`) and for dialogue crossing a cut (`<scenetrans>` plus "continues seamlessly across the cut"); speech truncated by the video end uses `<cutoff>`. A `<scenetrans>` binds one prompt's shots; it never binds two independently generated Jobs.

## 8. Prompt language

H3 prompt body is English by default. The user's language is used for analysis and the Chinese production document. Original lyrics/dialogue keep their original wording inside `<d>` only when requested. The body holds directly executable English description; planning IDs and explanations stay in the production document.

## 9. Drama Job (mode=drama)

**Current path (drama-director-plan/v2)**: a drama prompt is compiled only from a **user-confirmed** `task/drama/drama-plan.json` — (a) the user has confirmed the plan in `task/approval.json` (`{artifact, sha256, confirmed_by, at}`; the sha256 must match the current plan), (b) an **independent** review has run **one round** and its findings are recorded as improvement notes (`task/reviews/…`, `reviewer_type != self_review`). The review is advice, not a gate: a `REVISE` verdict neither blocks compilation nor triggers another review round — the user decides. `python tools/gate.py <项目根>` checks output format only; it does not validate the plan's content against its schema. When the plan exists but `prompts/jobNN.md` does not, it reports `INCOMPLETE`, which is not a pass. The generation model receives the per-Job compiled context (`python tools/build_drama_job_context.py <plan> --job <JOB>`); the context carries the user's hard constraints and creative freedom, the directorial thesis, characters/assets in frame, the six-track timeline, handoffs, acceptance criteria and input hashes — "the plan was on disk" is not "the model knew".

**Legacy plans (migration-only)**: the old `task/director_plan.json` (v1–v3) contract and its tools (`validate_drama_plan.py`, `build_drama_generation_context.py`, decision cards, scorecard) were retired on 2026-12-07. A legacy plan must be migrated first — `python tools/migrate_legacy_plans.py migrate <旧计划> --out task/drama/drama-plan.json --report <报告>` — and then pass the full new gate (input is read-only, migrated status is `needs_review`, the old `approve` is NOT carried over); `final_format.py` fails closed with `DRAMA-PLAN-LEGACY` on any legacy plan. The independence rule is identical on both paths: the plan author's own review is `self_review` and cannot satisfy the gate; there is no finished-film verdict until actual frames are reviewed.

> Before composing the H3 prompt, read the complete generation context, source authority, approved directing decisions, synchronized performance and camera timeline, and acceptance criteria. The prompt must realize these decisions as visible and executable screen behavior. Fill missing details through concrete blocking and camera position rather than generic cinematic language. Preserve user constraints and source facts above optional creative conventions.

**依据与正文分离**：技法依据、验收标准、审核规则只存在于上下文（模型输入）；H3 正文只保留画面、人物行为、摄影机行为、台词与声音描述。模型可以知道某次运镜来自哪条导演决策与理由，但正文只写当前场景里摄影机的具体运动，不写规则 ID、案例编号或审核解释。

**完整提示词忠实编译原则**（Faithful Compilation Principle）：

1. AI 必须完整理解已批准的导演设计，并将其转化为连贯、具体、可执行的 H3 提示词。
2. 不得因为提示词长度、模板或程序转换而省略关键动作、人物关系、空间关系、摄影机设计、声音和结束状态。
3. 不得为了补充细节而擅自改变导演已经决定的动作、人物位置、机位、光线和场景。
4. 如果导演计划缺少生成所必需的信息，应返回上游补充，而不是由编译阶段凭空猜测。
5. 成稿后，AI 自己完整阅读一次提示词，确认正文忠实表达导演设计，并且符合当前 H3 模式的官方写作要求。
6. 代码只负责结构和技术事实（稳定 ID、文件命名、时长、素材引用、结构化配置），不代替 AI 完成提示词创作——翻译表、拼装函数和模板不得重新创作人物行为、摄影和空间描述。

Compile the plan's approved performance actions and technique decisions into visible, executable description: a Beat's `visible_action` / `opponent_response` become actor behaviour in the body; a Shot's `performance_direction` and visual evidence become picture description. Keep the plan's identity map (character → Subject → reference slot) and prop states authoritative. A technique is expressed only through its `execution_target` Shot, in current-scene terms - never by quoting the source case's blocking, props, light or style. A Shot with empty `technique_refs` is a valid baseline and needs no special treatment.

- Compile **one Job at a time**. A Job is one H3 generation and may carry **one or several real shots** (`shot_refs`): the body writes `[Shot 1] … [Shot 2] At 00:03.500 …` one to one with the plan's list. Use a second shot only when the cut brings new information (reaction, shot/reverse shot, insert, reveal, time jump); a framing change inside one setup is camera movement, not a new shot. FL2VA still favours one continuous shot unless the user explicitly asks for cuts.
- Open with the Job's `handoff_in` as the visible starting state (character position, gaze, camera position) unless it is the first Job of a scene; close with the exact `handoff_out`.
- Write blocking as positions and framing relations in words (in front / behind the shoulder / close / full body) — never metres. The movement's meaning stays in the plan; the prompt writes the visible blocking only.
- One Job follows one continuous camera trajectory per shot: write the opening position, how it travels with the action, and the end framing; a second behavior arrives on a new trigger. `The camera is absolutely locked off` is one valid trajectory.
- An intentional axis cross happens between Jobs: place the next Job's camera on the other side of the axis and state the flipped screen direction with its motive (`intentional, not an error`).
- The body writes current-scene blocking and camera position; rule ids and decision-card names stay in the context, angles stay out, and style words are replaced by visible picture results.
- A shot longer than the generation limit is split at a dramatic node into consecutive Jobs that share one shot id; the later Job repeats the earlier `handoff_out` as its opening state.
- **Job length follows the content, not the ceiling.** 15s is the one-shot generation upper bound, not a target: write the length the performance, action, dialogue, camera move and reaction actually need (H3 accepts whole seconds from 4 to 15; a beat or reaction shot may run 4–6s, an exchange 8–12s). Do not top every Job up to 15s, and do not pad a segment with extra events, lines or empty shots just to fill the time.
- **Sound does not continue across a Job boundary by itself.** The previous Job's generated audio is not inherited by the next one. Keep one complete line inside one Job; split continuous dialogue only at a natural pause; repeat the plan's `handoff_in.audio` state in words so voice, ambience, music and off-screen direction are re-established. `<scenetrans>` is for shots inside one prompt, never for two Jobs.
- **15s is a hard cap of the model, and this skill never argues with it.** A single generation never exceeds 15s, whatever the user asks for ("a 40s uncut take", "one continuous shot of the whole room"). Those requests are answered by splitting into consecutive clips of ≤15s, never by one long Job. How each seam is joined is the drama director's recorded decision (`seam_method`, see `drama-director/references/short-drama-directing.md` §6): an unbroken take is only possible as a tail-frame chain — clip N's rendered last frame becomes clip N+1's first frame (tail-frame template, first frame only), with camera position, lens, light direction and blocking declared identical across the seam; a seam may instead be reconstructed from the keyframe or simply hard-cut.
- **Silence is a design, not a defect.** A Job with no `lines[]` still needs something visibly *happening* or *held* on screen - a state change, a prop moving, someone entering or leaving, or an intentional hold whose dramatic value the generation context justifies. Silence length is not a rule: a long wordless confrontation is legitimate when the context's dramatic purpose calls for it; a wordless hold that only fills time is not. Whether the silence is worth it is judged by the independent review, not by a stopwatch.

### 9.1 Drama pre-final audit (run before marking a Job prompt final)

One Job at a time, check against the director plan's `lines[]` and hand-off state. Any failed check means rework the prompt; do not ship on a generic pass.

**Machine gate — structure only.** The blocking checks are the ones a file can decide: field family and section order, `[Shot]` syntax/count, verbatim line text, voice-tag ownership, handoff anchors, banned residue, sound sentence budgets. A keyword hit cannot prove a shot works: face readability, voiceover lip closure, off-screen space, device audibility and art realisation are reported as notes and judged by the independent review. Do not add new regex gates for meaning.

**Who runs what:** the file-decidable items below run in `python tools/final_format.py --root <任务目录>` (report with `--report task/reviews/prompt-art-audit.md`), and the same checks run inside `run_all.py` before every `--check` or render. Semantics stay with the independent review; a pass here is not an artistic approval.

0. **Mode & field family**: the Job declares `h3_mode`; Ref2VA prompts carry exactly the six sections in §2 order and per-reference retention markers; every other mode carries `integrated_multimodal_description` and no Ref2VA-only fields. Missing mode or a mixed family is a blocking error, not a warning.

1. **Speaker ownership**: every spoken line in the body maps to a `lines[]` entry with the same speaker, language and verbatim text; no invented words, no trimmed lines.
2. **Visible speaker**: a line with `vocal_mode: on_screen_dialogue` shows a readable face and a mouth moving with the words; `off_screen_dialogue` states where the voice comes from and gets no `<Subject N>` unless an asset defines them; `voiceover` keeps the on-screen character's lips closed; `device_playback` names the device. `face_visible` alone does not decide the mode. *Review item: the machine gate only leaves a note.*
3. **Listener does not steal the lip-sync**: the listener's reactions (gaze, breath, small gesture) are written as reaction beats, never over the speaker's mouth; keep the speaker's mouth authoritative during the line.
4. **Reaction shot trio**: a beat that turns on a reaction carries (a) the speaker's line/action, (b) the listener's visible response, (c) the resulting state; do not cut to a reaction without the trigger being on record.
5. **Sound layering follows §7**: dialogue sits on the main timeline; ambience/physical sounds go to `overall_soundscape`; score to `non_diegetic_music`. Dialogue stays foreground; ambience and score must not bury the line.
6. **No unassigned voice**: every `(S1)/(S2)` voice resolves to a plan speaker; no narrator voice appears unless the plan declares `narration`.
7. **Continuity lock**: opening state repeats `handoff_in`, closing state repeats `handoff_out`; knowledge / prop / emotional state carried in must still hold at the cut.
8. **Planning residue out of the body**: `DR-*` ids, decision-card names, numeric angles and generic style filler stay in the context; intent is realised through blocking and camera position.
9. **Visual art consistency**: lighting direction/softness, warm-cool tone, palette, depth of field and texture follow the Scene's `art_direction`; they hold across Jobs in the same space, and match the reference-asset color/lighting lock. No invented light, filter or color cast not grounded in the reference.
10. **Lines do the work of speech, not of scenery**: no line exists only to name the place, the hour or the relationship; if the frame can show it, the line does not say it. Short fragmented lines are legitimate dialogue rhythm (interruption, stammering, rapid exchange) when the design calls for them - flag the pattern for review only when the fragments carry no intent.
11. **Shot syntax**: `[Shot 1]` carries no timestamp; every later shot has `At MM:SS.mmm`; cut times strictly increase and stay inside the Job; the number of shots equals `shot_refs`.
12. **Vocal mode realised**: voiceover uses the official phrase and a closed mouth; off-screen dialogue names its direction; device playback names the device; a listener never takes over the speaker's mouth. *Review item: the machine gate only leaves a note.*
13. **Sound budgets**: `overall_soundscape` 1–4 sentences, `non_diegetic_music` 1–3 sentences; `N/A` only for explicit silence / no score; diegetic music stays in the body; every sound event has a visible or stated trigger, and dialogue stays in front of the mix.

Failures become `review-report/v1` findings (dimension + severity + evidence location): speaker/face issues → `prompt_realization`; reaction/continuity gaps → `continuity`; art-direction drift or inconsistent lighting/color → `reference_authority`; lines doing the work of scenery, or a silent Job whose emptiness the context cannot justify, are reviewed under the independent prompt review, not by a stopwatch in the validator.

## 10. Speaker IDs and ambiguous user constraints

- **Speaker IDs are per Job.** `(S1)` is the first voice that actually sounds inside that Job's own timeline; IDs do not carry across Jobs. In a 13-Job drama the same character may be `(S1)` in S01 and `(S2)` in S05. Do not renumber to keep one character's ID "stable across the film", and state the convention in the delivery notes so the reader is not surprised.
- **Voice identity is not the speaker ID.** The plan's `voice_profiles[].voice_id` (VOICE-001) is the cross-Job character voice; `(S1)` is only this prompt's sounding order. Write the voice description from the profile once, then reuse it, so the same character does not change timbre between Jobs.
- **A voice from behind a subjective camera**: `the man whose eyes the camera is (S1) says, off-screen, <d>...</d>`. The speaker gets no `<Subject N>` unless a reference asset defines him.
- **Ambiguous constraints are settled at the confirmation gate, not by default.** When a user constraint can be read more than one way (`the man does not appear`: may his hands enter a first-person frame?), write the reading you used into the plan and list it as an explicit question in the confirmation summary.

