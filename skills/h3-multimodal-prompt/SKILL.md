---
name: h3-multimodal-prompt
description: Compile an approved dance or drama plan (camera/reference/audio, or the drama director plan) into a complete H3 prompt in the correct official generation mode (T2VA/I2VA/Ref2VA). Use as the final prompt-writing step - after the DANCE_PROMPT_COMPLIANCE_AUDIT gate for dance, after the director-plan review for drama.
---

# Skill: H3 Multimodal Dance Prompt Assembly

## Goal
Compile the approved dance, camera, reference and audio plan — or, for `mode=drama`, one Job of the approved director plan — into a complete H3 prompt using the correct official video-generation mode.

## 0. Pre-write gate (mandatory, before ANY `segNN.md`)
Before writing a single H3 prompt, check:
1. **Private layer**: was it offered in P0? If the user enabled it, were the route's entries loaded (see `PRIVATE_LAYER.md`)?
2. **LoRA decision**: does `task/lora_decision.json` exist with `status=approved` and every enabled LoRA `user_confirmed=true` (see `LORA_DECISION.md`)? If LoRA/private rules apply and the file is missing or `pending_review`, **stop and ask the user — do NOT write prompts**. Trigger words or style rules decided after prompts are written force a full rewrite.
3. **Consistency registry & anchors**: prompts assume reference images only through the task's consistency registry — the art bible (visual bible + character/scene/prop visual entries), the slot registry (characters/scenes/props/address table), and the image batch plan the user confirmed (batch 0 = leads + this episode's scenes; tell the user the recommended scale before generating). Every character/scene/prop in the body must resolve to a registry slot; identity and looks are delegated to anchors, never restated. If the user provides no image workflow at all, the first segment runs T2VA with the characters fully locked in words, and its last frame becomes the character reference for the rest of the episode. Contract: `skills/python-script-generator/references/reference-strategy.md`.
Never write prompts first and fill these in later. This gate follows the execution point, not just the entry docs.

## 1. Select the mode

- **T2VA**: no reference picture; generate the visual/audio timeline from text.
- **I2VA**: one first-frame reference; begin from it and develop forward.
- **FL2VA**: first and last frame references; describe the continuous path from first to last.
- **L2VA**: final-frame reference; describe a plausible path that lands on the final frame.
- **Ref2VA**: multiple/full references and reference relationships; use the six-section format.

Do not combine partial formats into an unofficial hybrid.

## 2. Required field structures

### T2VA / I2VA / FL2VA / L2VA

Use the exact alignment instruction for the chosen mode when applicable, followed by:

```text
integrated_multimodal_description: ...
overall_soundscape: ...
non_diegetic_music: ...
```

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

## 3. Reference-label discipline

- Use exact labels with spaces and case: `<Picture 1>`, `<Video 1>`, `<Audio 1>`, `<Subject 1>`.
- Define the role of every reference once and keep it stable through all fields.
- `<Subject N>` represents reusable referenced content; `<Picture N>` is a concrete frame or shot-planning anchor; `<Video N>` supplies source video/reference motion or temporal structure; `<Audio N>` supplies an audio signal.
- Do not create labels for assets that were not provided.
- For identity/costume-only images, do not let them override environment, lighting, props, camera or starting pose unless assigned those roles.
- For user-designated Picture 1 WHO+WHERE+world authority, preserve the full visual world as instructed. Do not turn it into identity-only.
- **Multi-person `<Picture 1>`**: give every person in the image a separate `<Subject N>` with its own independent facial / hair / outfit / body anchors (see `reference-mapper` §5). Subject numbers are identities and never change with screen position. Lock the exact person count, state each Picture→Subject mapping explicitly, and bind identities plus their spatial relations in `subject_definitions` + `detailed_description` for Ref2VA, or in `integrated_multimodal_description` for T2VA/I2VA/FL2VA/L2VA (the two field families are mode-specific — never mix them). Never merge two people into one shared appearance sentence or use left/right as a substitute for identity.
- **Asynchronous duet**: never collapse a two-person phrase into `Both characters dance`. Write a separate action paragraph for each `<Subject N>`; give the non-leading performer a concrete, renderable still state (folded arms, weight on one leg, head turned toward partner) instead of a bare "stays still"; state the exact second when the observing performer joins. For a non-symmetrical ending, describe each performer's final pose independently and forbid a forced symmetric freeze. See `video-reverse` §4C.
- When Video 1 is only a motion/camera reference, describe that the target takes its visual world from Picture 1; do not retain Video 1's background or scene.
- **A previous segment's last-frame still is a continuity reference, never a boundary frame.** It enters only through Ref2VA with `partially_preserved` retention that explicitly discards camera, framing, pose and composition; the body states the segment does not start from it and does not end on it. Never declare it through FL2VA/L2VA, and never attach it to an AddGuide segment (the guide frames already carry it). Hard cuts skip it entirely (`reference-strategy.md`).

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

## 5. Shot and time syntax

- `[Shot 1]` has no timestamp.
- Later `[Shot N]` entries begin with strictly increasing local cut timestamps inside the segment duration.
- Local timestamps use the segment's own clock; do not use global source timestamps in the segment body.
- Put the action and its camera response on the same timeline and, where possible, in the same Shot description.
- A cut should add new visual information; a small framing change may be better described as camera movement rather than a new Shot.
- How a segment enters (and whether its boundary needs a camera change) is defined once in §6.1 from workflow capability and design intent; do not restate it here.

## 6. Dance-specific prompt content

### 6.1 Segment entry and the AddGuide decision

The AI decides, segment by segment, whether a boundary uses **引导帧 AddGuide** (the workflow's `MiniMaxH3AddGuide` node feeding the previous segment's frames). The decision is a design choice made from the lyrics, phrase structure and choreography — it is derived from the material, not requested as a parameter. First record the boundary decision in `task/creative_decisions.json` (`references/creative-decisions.md`: transition type, continuity reference, AddGuide yes/no with reason), then implement it in `project.json` via `video_ref`: set to the previous segment's video when AddGuide is chosen, empty otherwise.

**Input signals:**

| Signal | Effect on the AddGuide decision |
|---|---|
| A lyric line continues across the boundary, a phrase flows into the next, or the user asks for "一镜到底 / 无缝对接 / seamless / 连贯不切" | choose AddGuide for that boundary |
| A new lyric phrase, a musical break, an explicit reset in the choreography, or a camera change that needs a fresh setup | start a new independent segment |
| Consecutive AddGuide segments reach 3 | the next boundary starts a new independent segment |

AddGuide runs in groups of at most **3 consecutive segments**. Its purpose is visual continuity across a phrase; a 4th segment opens with a fresh reference and a new camera setup.

**Workflow capability:** AddGuide requires the workflow to expose the guide-frame input. The user-supplied workflow may lack it; in that case every boundary is an independent generation and the opening Shot carries the transition with a camera change (new observation side, lateral slide, short arc, level change or occlusion transition). The default dance workflow and the default drama workflow both have AddGuide available (each UI version carries the 续接 group, bypassed by default; the continuation API variant is derived per `workflow-to-api.md`).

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

- Start with reference authority and target visual mode.
- State persistent dance engine and segment in-state.
- Expand each selected motion chain into executable body mechanics; the chain ID stays in the composition for traceability, and the H3 body writes the expanded movement.
- Synchronize body movement and camera trajectory on one absolute local timeline.
- Explicitly state the main peak and recovery; do not end a window halfway through an action unless that is the intentional hand-off state.
- End with exact outgoing physical state, except for the final segment.
- If using `<Audio 1>` as the original audio slice, specify its actual relationship and exact segment-local scope. Do not restart the full track or loop a slice unless asked.
- For ordinary dance, no lip-sync by default. Use `(S1)` and `<d>[Language]...` only for requested vocal performance with verified lyric timing.
- Lyrics guide emotion and phrase structure; objects, scenery and props come from the reference authority, not from lyric nouns.
- **Before calling a segment prompt final, run `DANCE_PROMPT_COMPLIANCE_AUDIT.md` (10 checks). Write library chains as concrete visible behavior; keep camera moves on the same timeline as the body; claim audio/frame alignment only where the H3 17k+5 frame grid supports it. If the Rev.1.14 action library is unavailable in this environment, mark the audit as downgraded instead of pretending library-level choreography.**

## 7. Sound field separation

- Action-synchronous physical sounds belong in the main timeline where needed.
- Environmental ambience and physical sounds belong in `overall_soundscape`.
- Audience-only score belongs in `non_diegetic_music`.
- Sounds audible to the character (phone, speaker, TV, stage playback) are diegetic timeline events, not automatically non-diegetic music.
- Sound comes from a user request or a grounded source; a visual action on its own does not generate a sound effect.

## 8. Prompt language

H3 prompt body is English by default. The user's language is used for analysis and the Chinese production document. Original lyrics/dialogue keep their original wording inside `<d>` only when requested. The body holds directly executable English description; planning IDs and explanations stay in the production document.

## 9. Drama Job (mode=drama)

**Current path (drama-director-plan/v1)**: a drama prompt is compiled only from an **approved** `task/drama/drama-plan.json` — (a) `tools/validate_drama_director_plan.py check` passes the structural gate, (b) an **independent** review (`review-report/v1`, `reviewer_type != self_review`) returns `APPROVE` with no unresolved critical findings, and (c) the plan's `input_hashes.contract` still matches the current user contract. The generation model must receive the per-Job compiled context: run `python tools/build_drama_job_context.py task/drama/drama-plan.json --job <JOB> --out task/generation/contexts/<JOB>.json` and pass that context file as model input. The compiler refuses nothing silently: if the job is missing it fails. The context carries the user's hard constraints and creative freedom, the directorial thesis, characters/assets in frame, the six-track timeline, handoffs, acceptance criteria and input hashes — "the plan was on disk" is not "the model knew".

**Legacy plans (migration-only)**: the old `task/director_plan.json` (v1–v3) contract and its tools (`validate_drama_plan.py`, `build_drama_generation_context.py`, decision cards, scorecard) were retired on 2026-12-07. A legacy plan must be migrated first — `python tools/migrate_legacy_plans.py migrate <旧计划> --out task/drama/drama-plan.json --report <报告>` — and then pass the full new gate (input is read-only, migrated status is `needs_review`, the old `approve` is NOT carried over); `validate_prompts.py` fails closed with `DRAMA-PLAN-LEGACY` on any legacy plan. The independence rule is identical on both paths: the plan author's own review is `self_review` and cannot satisfy the gate; there is no finished-film verdict until actual frames are reviewed.

> Before composing the H3 prompt, read the complete generation context, source authority, approved directing decisions, synchronized performance and camera timeline, and acceptance criteria. The prompt must realize these decisions as visible and executable screen behavior. Fill missing details through concrete blocking and camera position rather than generic cinematic language. Preserve user constraints and source facts above optional creative conventions.

**依据与正文分离**：技法依据、验收标准、审核规则只存在于上下文（模型输入）；H3 正文只保留画面、人物行为、摄影机行为、台词与声音描述。模型可以知道某次运镜来自哪条导演决策与理由，但正文只写当前场景里摄影机的具体运动，不写规则 ID、案例编号或审核解释。

Compile the plan's approved performance actions and technique decisions into visible, executable description: a Beat's `visible_action` / `opponent_response` become actor behaviour in the body; a Shot's `performance_direction` and visual evidence become picture description. Keep the plan's identity map (character → Subject → reference slot) and prop states authoritative. A technique is expressed only through its `execution_target` Shot, in current-scene terms - never by quoting the source case's blocking, props, light or style. A Shot with empty `technique_refs` is a valid baseline and needs no special treatment.

- Compile **one Job at a time**, and a Job holds **one real Shot**: the body describes a single camera setup and never contains `[Shot 2]` or later. Cuts live in the assembly layer.
- Open with the Job's `handoff_in` as the visible starting state (character position, gaze, camera position) unless it is the first Job of a scene; close with the exact `handoff_out`.
- Write blocking as positions and framing relations in words (in front / behind the shoulder / close / full body) — never metres. The movement's meaning stays in the plan; the prompt writes the visible blocking only.
- One Job follows one continuous camera trajectory: write the opening position, how it travels with the action, and the end framing; a second behavior arrives on a new trigger. `The camera is absolutely locked off` is one valid trajectory.
- An intentional axis cross happens between Jobs: place the next Job's camera on the other side of the axis and state the flipped screen direction with its motive (`intentional, not an error`).
- The body writes current-scene blocking and camera position; rule ids and decision-card names stay in the context, angles stay out, and style words are replaced by visible picture results.
- A shot longer than the generation limit is split at a dramatic node into consecutive Jobs that share one shot id; the later Job repeats the earlier `handoff_out` as its opening state.
- **Job length follows the content, not the ceiling.** 15s is the one-shot generation upper bound, not a target: write the length the performance, action, dialogue, camera move and reaction actually need (a beat or reaction shot may run 3–6s, an exchange 8–12s). Do not top every Job up to 15s, and do not pad a segment with extra events, lines or empty shots just to fill the time.
- **Silence is a design, not a defect.** A Job with no `lines[]` still needs something visibly *happening* or *held* on screen - a state change, a prop moving, someone entering or leaving, or an intentional hold whose dramatic value the generation context justifies. Silence length is not a rule: a long wordless confrontation is legitimate when the context's dramatic purpose calls for it; a wordless hold that only fills time is not. Whether the silence is worth it is judged by the independent review, not by a stopwatch.

### 9.1 Drama pre-final audit (run before marking a Job prompt final)

One Job at a time, check against the director plan's `lines[]` and hand-off state. Any failed check means rework the prompt; do not ship on a generic pass.

1. **Speaker ownership**: every spoken line in the body maps to a `lines[]` entry with the same speaker, language and verbatim text; no invented words, no trimmed lines.
2. **Visible speaker**: a speaking role's face is readable when the line is spoken (`face_visible: true`); an off-screen speaker is tagged `off-screen` and gets no `<Subject N>` unless an asset defines them.
3. **Listener does not steal the lip-sync**: the listener's reactions (gaze, breath, small gesture) are written as reaction beats, never over the speaker's mouth; keep the speaker's mouth authoritative during the line.
4. **Reaction shot trio**: a beat that turns on a reaction carries (a) the speaker's line/action, (b) the listener's visible response, (c) the resulting state; do not cut to a reaction without the trigger being on record.
5. **Sound layering follows §7**: dialogue sits on the main timeline; ambience/physical sounds go to `overall_soundscape`; score to `non_diegetic_music`. Dialogue stays foreground; ambience and score must not bury the line.
6. **No unassigned voice**: every `(S1)/(S2)` voice resolves to a plan speaker; no narrator voice appears unless the plan declares `narration`.
7. **Continuity lock**: opening state repeats `handoff_in`, closing state repeats `handoff_out`; knowledge / prop / emotional state carried in must still hold at the cut.
8. **Planning residue out of the body**: `DR-*` ids, decision-card names, numeric angles and generic style filler stay in the context; intent is realised through blocking and camera position.
9. **Visual art consistency**: lighting direction/softness, warm-cool tone, palette, depth of field and texture follow the Scene's `art_direction`; they hold across Jobs in the same space, and match the reference-asset color/lighting lock. No invented light, filter or color cast not grounded in the reference.
10. **Lines do the work of speech, not of scenery**: no line exists only to name the place, the hour or the relationship; if the frame can show it, the line does not say it. Short fragmented lines are legitimate dialogue rhythm (interruption, stammering, rapid exchange) when the design calls for them - flag the pattern for review only when the fragments carry no intent.

Failures become `review-report/v1` findings (dimension + severity + evidence location): speaker/face issues → `prompt_realization`; reaction/continuity gaps → `continuity`; art-direction drift or inconsistent lighting/color → `reference_authority`; lines doing the work of scenery, or a silent Job whose emptiness the context cannot justify, are reviewed under the independent prompt review, not by a stopwatch in the validator.

## 10. Speaker IDs and ambiguous user constraints

- **Speaker IDs are per Job.** `(S1)` is the first voice that actually sounds inside that Job's own timeline; IDs do not carry across Jobs. In a 13-Job drama the same character may be `(S1)` in S01 and `(S2)` in S05. Do not renumber to keep one character's ID "stable across the film", and state the convention in the delivery notes so the reader is not surprised.
- **A voice from behind a subjective camera**: `the man whose eyes the camera is (S1) says, off-screen, <d>...</d>`. The speaker gets no `<Subject N>` unless a reference asset defines him.
- **Ambiguous constraints are settled at the confirmation gate, not by default.** When a user constraint can be read more than one way (`the man does not appear`: may his hands enter a first-person frame?), write the reading you used into the plan and list it as an explicit question in the confirmation summary.
