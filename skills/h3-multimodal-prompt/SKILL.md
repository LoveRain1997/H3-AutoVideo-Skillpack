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

Do not say `fully_copy` if audio is only a timing guide.

## 5. Shot and time syntax

- `[Shot 1]` has no timestamp.
- Later `[Shot N]` entries begin with strictly increasing local cut timestamps inside the segment duration.
- Local timestamps use the segment's own clock; do not use global source timestamps in the segment body.
- Put the action and its camera response on the same timeline and, where possible, in the same Shot description.
- A cut should add new visual information; a small framing change may be better described as camera movement rather than a new Shot.
- **Segment boundary and the "one-take" exception (2026-12-06 user rule).** "One-take" here means ONLY the **default workflow's native continuation chain** (`video_ref` + guide-frame AddGuide, max 3 consecutive segments) — NOT a single mega-call generating the whole span.
  - **If the workflow HAS a continuation chain AND the design calls for a seamless run** (bounded to ≤3 consecutive segments): the pose handoff can carry the boundary; the camera may hold or drift slightly. This is the only case where body continuity alone is acceptable.
  - **If the workflow has NO continuation chain** (user-supplied workflow without it): do NOT design seamless mode at all. Every segment is an independent generation; a pose handoff MUST be paired with a camera change in the opening Shot (new observation angle, lateral slide, short arc, level change or occlusion transition) to carry the splice.
  - **Even with the default workflow, seamlessness is a design choice, not automatic.** Reset points (`REFERENCE RESET`) and every segment beyond the 3-segment continuation budget must open with a deliberate camera change. Decide per segment from the choreography design; never assume "default workflow = all segments seamless".
  - Record which segments use the native chain in `project.json.video_ref` / build config; the validator derives the mode from that field.

## 6. Dance-specific prompt content

### 6.1 Segment entry mode — hard-bound to `video_ref` (2026-12-06 user rule)

Every segment declares ONE entry mode at the very top of `detailed_description`, BEFORE reference authority. Four legal modes:

| Mode | Meaning | Allowed when |
|---|---|---|
| `INITIAL REFERENCE` | first segment; establish world and both performers from `<Picture 1>` | `video_ref` is empty AND it is the opening segment |
| `CONTINUOUS HANDOFF` | **inherit the previous segment's exact visible out-state**; visual world still locked to `<Picture 1>` | **MANDATORY whenever `video_ref` is set** (the workflow feeds the previous video's guide frames) |
| `REFERENCE RESET` | re-anchor world/identity/posture from `<Picture 1>`; no previous posture carried | ONLY when `video_ref` is empty AND this is a deliberate reset point |
| `VISUAL RE-ANCHOR + BODY HANDOFF` | image reaffirms identity/outfit/world while the body inherits the previous out-state | allowed with or without `video_ref` |

**Hard rule:** a segment WITH `video_ref` MUST NOT use `REFERENCE RESET`. The workflow already continues the previous frames pixel-wise; a reset prompt fights the guide frames and produces visually cut, disconnected segments. If a reset is genuinely wanted, clear `video_ref` in `project.json` and use the first-frame workflow instead.

Write the entry state as an explicit prose line at the top of `detailed_description`, e.g.:
`CONTINUOUS HANDOFF: continue directly from S01's final frame — both performers are holding hands at chest height and still leaning toward each other. Do not release, re-grip, or restart from a neutral stance.`

A handoff note buried at the END of a segment (after the Shots) does not count — the model has already established the world from the reference by then. Entry state goes FIRST.

### 6.2 Other dance rules

- Start with reference authority and target visual mode.
- State persistent dance engine and segment in-state.
- Expand each selected motion chain into executable body mechanics; do not put library IDs in H3 body.
- Synchronize body movement and camera trajectory on one absolute local timeline.
- Explicitly state the main peak and recovery; do not end a window halfway through an action unless that is the intentional hand-off state.
- End with exact outgoing physical state, except for the final segment.
- If using `<Audio 1>` as the original audio slice, specify its actual relationship and exact segment-local scope. Do not restart the full track or loop a slice unless asked.
- For ordinary dance, no lip-sync by default. Use `(S1)` and `<d>[Language]...` only for requested vocal performance with verified lyric timing.
- Lyrics guide emotion and phrase structure; do not turn their nouns into objects, scenery or choreography props.
- **Before calling a segment prompt final, run `DANCE_PROMPT_COMPLIANCE_AUDIT.md` (10 checks). Do not substitute generic action names for library chains; do not leave camera moves on a separate timeline; do not claim exact audio/frame alignment when H3's 17k+5 frame grid differs. If the Rev.1.14 action library is unavailable in this environment, mark the audit as downgraded instead of pretending library-level choreography.**

## 7. Sound field separation

- Action-synchronous physical sounds belong in the main timeline where needed.
- Environmental ambience and physical sounds belong in `overall_soundscape`.
- Audience-only score belongs in `non_diegetic_music`.
- Sounds audible to the character (phone, speaker, TV, stage playback) are diegetic timeline events, not automatically non-diegetic music.
- Do not invent sound effects just because a visual action occurs; use user request or reliable source evidence.

## 8. Prompt language

H3 prompt body is English by default. The user's language is used for analysis and the Chinese production document. Original lyrics/dialogue keep their original wording inside `<d>` only when requested. Do not put Chinese planning IDs, explanatory notes or unexpanded abbreviations into the H3 prompt body.

## 9. Drama Job (mode=drama)

A drama prompt is compiled from `task/director_plan.json` after its 10-item director review passed (`skills/drama-director/SKILL.md`).

- Compile **one Job at a time**, and a Job holds **one real Shot**: the body describes a single camera setup and never contains `[Shot 2]` or later. Cuts live in the assembly layer.
- Open with the Job's `handoff_in` as the visible starting state (character position, gaze, camera position) unless it is the first Job of a scene; close with the exact `handoff_out`.
- Write blocking as visible positions and distances. The meaning of a movement stays in the plan; do not explain it in the prompt.
- State one primary camera behaviour with its physical start, path, trigger (the character action that starts it) and end framing — or `the camera is absolutely locked off`. Never stack push, orbit, truck and pull inside one Job.
- An intentional axis cross happens between Jobs: place the next Job's camera on the other side of the axis and state the flipped screen direction with its motive (`intentional, not an error`).
- No rule text, decision-card names or `DR-*` ids in the body; no numeric angles; no "cinematic" / "professional camera work" as instructions — realise them through blocking and camera position.
- A shot longer than the generation limit is split at a dramatic node into consecutive Jobs that share one shot id; the later Job repeats the earlier `handoff_out` as its opening state.
- **Job length follows the content, not the ceiling.** 15s is the one-shot generation upper bound, not a target: write the length the performance, action, dialogue, camera move and reaction actually need (a beat or reaction shot may run 3–6s, an exchange 8–12s). Do not top every Job up to 15s, and do not pad a segment with extra events, lines or empty shots just to fill the time.
- **Silence must carry an event.** A Job with no `lines[]`: describe the visible change that fills the time (a state change, a prop moving, someone entering or leaving); a wordless hold that only breathes stays within 4 s unless the shot is the plan's `pause` shot. Motion that repeats without changing anything is not an event.

### 9.1 Drama pre-final audit (run before marking a Job prompt final)

One Job at a time, check against the director plan's `lines[]` and hand-off state. Any failed check means rework the prompt; do not ship on a generic pass.

1. **Speaker ownership**: every spoken line in the body maps to a `lines[]` entry with the same speaker, language and verbatim text; no invented words, no trimmed lines.
2. **Visible speaker**: a speaking role's face is readable when the line is spoken (`face_visible: true`); an off-screen speaker is tagged `off-screen` and gets no `<Subject N>` unless an asset defines them.
3. **Listener does not steal the lip-sync**: the listener's reactions (gaze, breath, small gesture) are written as reaction beats, never over the speaker's mouth; keep the speaker's mouth authoritative during the line.
4. **Reaction shot trio**: a beat that turns on a reaction carries (a) the speaker's line/action, (b) the listener's visible response, (c) the resulting state; do not cut to a reaction without the trigger being on record.
5. **Sound layering follows §7**: dialogue sits on the main timeline; ambience/physical sounds go to `overall_soundscape`; score to `non_diegetic_music`. Dialogue stays foreground; ambience and score must not bury the line.
6. **No unassigned voice**: every `(S1)/(S2)` voice resolves to a plan speaker; no narrator voice appears unless the plan declares `narration`.
7. **Continuity lock**: opening state repeats `handoff_in`, closing state repeats `handoff_out`; knowledge / prop / emotional state carried in must still hold at the cut.
8. **No planning residue**: no `DR-*` ids, decision-card names, numeric angles, or "cinematic / professional camera work" filler in the body; realise intent through blocking and camera position.
9. **Visual art consistency**: lighting direction/softness, warm-cool tone, palette, depth of field and texture follow the Scene's `art_direction`; they hold across Jobs in the same space, and match the reference-asset color/lighting lock. No invented light, filter or color cast not grounded in the reference.
10. **Lines do the work of speech, not of scenery**: no line exists only to name the place, the hour or the relationship; if the frame can show it, the line does not say it. Fragments of a few characters appear only when a character is interrupted.

Failures map to the scorecard: speaker/face issues → D7; reaction/continuity gaps → D3/D8; art-direction drift or inconsistent lighting/color → D4; wordless stretches without an event, or lines doing the work of scenery, map to D6.

## 10. Speaker IDs and ambiguous user constraints

- **Speaker IDs are per Job.** `(S1)` is the first voice that actually sounds inside that Job's own timeline; IDs do not carry across Jobs. In a 13-Job drama the same character may be `(S1)` in S01 and `(S2)` in S05. Do not renumber to keep one character's ID "stable across the film", and state the convention in the delivery notes so the reader is not surprised.
- **A voice from behind a subjective camera**: `the man whose eyes the camera is (S1) says, off-screen, <d>...</d>`. The speaker gets no `<Subject N>` unless a reference asset defines him.
- **Ambiguous constraints are settled at the confirmation gate, not by default.** When a user constraint can be read more than one way (`the man does not appear`: may his hands enter a first-person frame?), write the reading you used into the plan and list it as an explicit question in the confirmation summary.
