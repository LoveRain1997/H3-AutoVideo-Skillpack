---
name: h3-multimodal-prompt
description: Compile an approved dance/camera/reference/audio plan into a complete H3 prompt in the correct official generation mode (T2VA/I2VA/Ref2VA). Use as the final prompt-writing step, after the DANCE_PROMPT_COMPLIANCE_AUDIT gate.
---

# Skill: H3 Multimodal Dance Prompt Assembly

## Goal
Compile the approved dance, camera, reference and audio plan into a complete H3 prompt using the correct official video-generation mode.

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
- **Multi-person `<Picture 1>`**: give every person in the image a separate `<Subject N>` with its own independent facial / hair / outfit / body anchors (see `reference-mapper` §5). Subject numbers are identities and never change with screen position. Lock the exact person count, state each Picture→Subject mapping explicitly, and bind identities plus their spatial relations in `integrated_multimodal_description`. Never merge two people into one shared appearance sentence or use left/right as a substitute for identity.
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

## 6. Dance-specific prompt content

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
