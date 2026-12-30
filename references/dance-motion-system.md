# Dance Motion System · Rev.1.14 Core Rules

## Canonical source

`dance-motion-chain-h3.md` Rev.1.14 (2026-11-28) is the canonical action catalog. This file summarizes how to use it; it is not a substitute for the complete catalog.

## Action-chain definition

A reusable motion chain is a complete 2–8 beat choreography unit with a defined entry state and exit state. Relative beat positions are portable across BPM grids; actual seconds must be calculated from the measured song timing when audio exists.

A chain is not “an action name”. It is a physically executable sequence; the practical body-mechanics checklist in `skills/dance-choreography/references/movement-and-continuity.md` is a thinking aid, not a mandatory ten-item form.

## Three simultaneous layers

- Persistent style engine: one underlying groove/respiration state across the phrase.
- Motion-chain layer: the specific movement events and transitions.
- Micro-expression layer: offbeat head, gaze, wrist, fingers and subtle shoulders.

Do not allow the micro layer to obscure the main action or create unrelated fidgeting.

## Chain linking

`previous.out_state == next.in_state` in physical terms. State includes:
- weight-bearing foot / weight distribution;
- pelvis and torso direction;
- arm/hand placement;
- head/gaze direction;
- prop and floor-contact status;
- remaining momentum in hair, sleeves and skirt.

If states do not match, add a justified transition chain or revise one chain. Never silently reset to neutral.

## Density as reference, not quota

Library empirical starting points:
- cute idol/宅舞: 2–3 motion chains + 2-beat pose/hold per 8 beats;
- fast classical: 4–6 actions per 8 beats;
- slow classical: 1–2 actions per 8 beats, with breath, gaze and costume follow-through.

Use these only as non-binding estimates, accounting for the actual tempo, movement difficulty, camera workload and visual readability. They never become a PASS/FAIL, a WARNING or a default taste.

## Rotation, Hero and repetition are creative choices

Every action category — turns, leaps, splits, floor work, freezes, pull-backs — is optional source material. There is no action blacklist, no whole-work turn limit, no required or forbidden recipe for the opening, chorus, climax or ending, and no Hero count quota. Hero means a complete motion chain carrying an important visual / performance / narrative role; it is not a synonym for a spin, a jump or a single result pose. A Hero placed anywhere in the work is the director's call.

Repetition, return and variation are decided by the work: a chain, a gesture or a motif may repeat, come back transformed or stay exactly as it was. Whether it works is judged by the independent AI art review with the music and the whole piece in view, not by a script counting turns or repeats. Distinguishing mechanisms (turn, airborne exchange, line/balance, ground-axis rotation, reveal) helps the dancer and the model read the movement; it is not a rule to vary for its own sake.

## Action capacity and failure diagnosis

- 0.3–0.6 s: one crisp accent.
- 0.6–1.2 s: one short complete chain.
- 1.2–2.5 s: one compound phrase with a readable progression (peak/recovery only when designed).
- Longer: multi-phase phrase or Hero action with enough room for preparation, execution, braking and next entry.

These are rough observed design capacities. A short window overloaded with many actions often collapses into repeated arm/shoulder swaying. A spin without an explicit axis, count and braking state may become a partial turn or endless rotation. A list of isolated actions without force transfer is not a dance phrase. Camera timing is a director choice: the camera may lead, sync with, trail, or deliberately hold through a body action; align it with the intended observation, not a fixed timing rule.

## Segment length: complete phrases, not fixed short bars

The 10 s engine limit is a ceiling, not a target, and beat subdivision is not a segmentation rule. Do not slice a continuous dance into uniform short Jobs by bar count (e.g. one Job per 6 beats / 2.88 s): frequent Job boundaries break movement flow and turn planned seams into jump cuts. Prefer 7–8 s complete dance phrases per Job when the source or choreography has enough continuity, and put the internal camera cuts at the source's own cut beats inside the same generation instead of generating one Job per cut. At each Job seam, design a physical action relay (e.g. a hair whip that lands, an arm sweeping down into open arms, a hand at the temple continuing into fingers combing through hair, a hands-on-hips freeze carrying into the hip sway) and match the exit state word-for-word to the next entry. The segment duration must equal its own audio slice and video-guide slice; when a source video guides the dance, cut one independent 24 fps slice per Job and bind it as `<Video 1>` so the choreography is restored beat by beat.

## Source catalog organization

The canonical library contains A–L families, including:
- A: cute idol / 宅舞 chains;
- B: high-energy / 抖舞 chains;
- C: classical Chinese dance / 身韵 chains;
- D: multi-person dance coordination rules;
- E: camera planning rules;
- F: same-song different-structure examples;
- G: Hero technique families and implementation levels;
- H: finished single-dancer reference prompts;
- I: 25 physical camera views;
- J: pose-and-camera language and empirical recipes;
- K: historical reverse-engineered chain index K1–K324 (count derived from source; verify with build_catalogs.py), now closed;
- L: finished T2VA examples and continuation prompts;
- N: reusable original composite phrases, including N1 ballet traveling footwork and petit allegro; full design evidence, not reverse-engineered footage.

Source families are navigation aids, not exclusive style bins. Search the entire motion corpus by concrete movement mechanics, then adapt expression, amplitude and rhythm to the current work. A mature adult, elegant, playful or cool performance may combine appropriate techniques across families; compare actual bodily mechanisms across the whole piece to avoid accidental repetition. Keep intentional reprises. No cross-family quota or artistic keyword gate.

New reverse-engineering knowledge is stored as complete reports, not as new K IDs. Within a D-series report, an action may be indexed as `Dxxx-Ayy`; this identifier is for library navigation only and must never appear in the final H3 prompt.
