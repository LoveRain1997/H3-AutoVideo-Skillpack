---
name: h3-shot-continuity
description: Design and audit H3 shot and Job seams across dance, drama and motion transfer using real world state, camera and reference authority.
---

# H3 Shot Continuity

Use the shared [generation continuity policy](../../references/generation-continuity-policy.md) and [camera director](../h3-camera-director/SKILL.md). This card does not add a second timeline, fixed cut quota, required camera movement or alternate approval system.

- A native H3 [Shot N] is a requested change of shot; [Shot 1] has no timestamp, later shots use the current H3 format. A written cut time is not proof that the model actually cut on that frame. Validate actual output before claiming it.
- Design each cut with a visible positive change—scale, camera angle, subject relationship, foreground, or newly revealed space. Same-angle, same-scale neighboring shots read as a jump rather than a cut; if that change is not intended, design one continuous shot instead. Preserve the action's direction, support foot, body state, and screen-side ownership across the cut.
- Scene, Shot, Job and computational window are separate. A camera change may preserve world time and body state; a genuine time/location jump must be designed. Do not reset stance, support, gaze, props, costume or character identity just because framing changes.
- Keep world axis and actual light sources distinct from screen coordinates. An intentional reverse angle or reveal can change screen positions while world positions remain consistent. Check what the camera can actually see and avoid impossible geometry.
- Derive reference responsibilities from the actual reference-map, not a universal Picture number. Ordinary runtime_refs inherit selected body/prop/world state, not an automatically inherited camera. Native first-frame/timed pins constrain the image and may also constrain composition; a new angle needs a target-angle frame or soft state reference. Same shot continuation is not automatically latent continuation.
- Compare fewer Jobs, model-internal cuts, separate Jobs with true anchors and applicable native continuations. Choose the route that serves the whole scene and actual engine; no shot-count rule, forced pause or mandatory A/B samples.
- In pre-generation G1/G2/G3 inspect actual design, physical state, timeline, references, prompt and execution binding. Scripts check facts; an AI reviewer evaluates semantic geometry and art. After generation use technical film-review; when the user requests a visual check (or the host explicitly authorizes it), sample frames and record observed continuity discrepancies as supplementary evidence in the project review area—without turning them into a new automatic gate. For runtime_refs select up to nine source-local timeline times before generation; the runner composes one soft reference grid without reading it into the AI context. It never locks the target shot or requires a visual accepted receipt. Human visual review is optional and unverified when absent. Do not knowingly propagate a known wrong pose. The user's intended cut or intentional stillness is not a defect.

A cut or change of scale can be appropriate when it reveals information, advances emotion, follows music or supports spatial legibility. Exact decisions belong to the director. See the current H3 mode format, rather than adding planning identifiers to final prompt syntax.

- **Keep the three clocks aligned:** music facts (music-analysis/cuts_manifest), performance events (dance-composition motions and storyboard performance_events), and edit cuts (Shot Timeline). A cut should land on a declared music/body event and say why in cut_reason_in/cut_reason_out; preserve the complete dance phrase unless the interruption is a deliberate director choice. Do not use a cut or camera move to disguise missing body action or reset the dancer into a default pose.
