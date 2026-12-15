---
name: h3-shot-continuity
description: "Design and audit H3 multi-shot cuts so they read as camera changes, not scene jumps. Use when an H3 prompt contains [Shot N], when a rendered clip shows a hard cut or sudden frame jump, when choosing single-shot vs multi-shot for a dance or drama segment, or when merging segments into a full film."
---

# H3 Shot Continuity

## Core fact

In H3 prompt syntax, `[Shot N] At MM:SS.mmm` is a **hard cut**, not a transition. H3 has no dissolve, soft cut or crossfade parameter. Every `[Shot N]` restarts composition.

The timestamp is an intent, not a frame-accurate command. H3 may cut early or late. In the SEG01 test, a written cut at `5.751` appeared around `3.4`; never grade a prompt by whether the cut landed on the exact timecode.

## Cut budget

For a dance segment of roughly 15 seconds:

1. Prefer **0 cuts** when one continuous action can read in one framing.
2. Allow **1 cut** only when it reveals new information: face, hand, foot, skirt, or a meaningful scale change.
3. Do not use 3+ shots in one short segment. Each extra cut resets the viewer's spatial map.
4. Never cut mid-breath, mid-turn or mid-weight-transfer. Cut on a landing, a lock, or the first frame of a new action.
5. If the edit needs more than one cut, generate separate clips and assemble in post; do not force all cuts into one H3 prompt.

## Match-cut triad

A hard cut reads as a camera change only when all three hold:

- **Same world**: same background, architecture, weather, light direction and palette.
- **Same axis**: same left-to-right orientation and eyeline; no mirror flip.
- **Continuous body scale**: the subject does not jump from tiny full-body to tight close-up without a motivated reveal.

If the background changes across the cut, the viewer reads a scene change, not a cut. Action continuity alone does not save it.

## Reference-image environment

A static pose reference carries its own background. If adjacent shots need the same world, keep that background; do not clean it to neutral gray on one side only.

- Picture 1 owns face and identity.
- Picture 2 owns costume and body proportion.
- Picture 3 owns pose and near-to-far perspective, but its environment leaks into the film.
- If a clean plate is unavoidable, use the same clean plate on both sides of the cut. Do not mix temple and studio backgrounds.

## Prompt pattern

```text
[Shot 1] — LOW WIDE — ...
<action in real time; camera may push in, but does not cut>

[Shot 2] At 00:05.751, the camera cuts to MEDIUM — ...
<continue the same body state on the same axis and background; cut on a landing>
```

Rules:

- `[Shot 1]` carries no timestamp; later shots use `At MM:SS.mmm`.
- Write the cut as a camera reposition, not a new scene.
- Do not write `dissolve`, `soft transition`, `crossfade` or `whip transition` and expect H3 to execute it.
- Do not cut immediately after a breath or before a weight transfer completes.

## Render audit

1. Probe duration, resolution and frame count.
2. Run scene detection, but treat it as a hint: same-background cuts can score low.
3. Build a 0.5s contact sheet and a 1s contact sheet. Check whether each cut reads as camera change or scene change.
4. Compare the rendered movement and timing with the complete choreography and the intended music accents. Judge meaningful body-state changes, deliberately sustained motion and stillness in context; do not use event counts or adjectives as a quality verdict.

## Segment seams

`merged.mp4` is a direct concatenation. Segment boundaries are also hard cuts, even when each segment is single-shot.

- For a smooth full film, add post crossfade or overlap at segment seams.
- Keep adjacent segments in the same world, light and palette; otherwise the seam reads as a location change.
- Do not rely on H3 to create a transition between separately generated segments.

## A/B protocol

When cut count or cut position is uncertain, prototype instead of arguing:

- Render three variants from the same prompt, seed, audio and references: 0 cuts, 1 match cut, 2 cuts.
- Compare blind: can a viewer identify the cut as a scene change?
- Keep the variant that preserves the action and the world; let the user make the final preference call.
- Record the observed cut time and the reason it passed or failed; do not encode the exact time as a universal rule.

## Anti-patterns

- Three shots in a 14-second dance, each 2–4 seconds long.
- A cut at 2.9s during the first breath.
- Low-wide temple on one side, neutral studio on the other.
- Writing `soft transition` and expecting H3 to obey.
- Adding a checker that requires a cut to equal a fixed timestamp; H3 will drift and the check will lie.
