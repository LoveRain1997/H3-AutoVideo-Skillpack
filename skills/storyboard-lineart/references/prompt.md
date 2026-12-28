# Cinematic Storyboard Lineart — Generation Master Prompt

## When to use this prompt

Use this prompt **only** when the director has explicitly selected one `lineart_keyframes` entry in `task/storyboard.json` (dance) or `task/drama/drama-plan.json` (drama), the entry provides `id`, `shot_id`, `purpose`, `why_text_insufficient`, `subject`, `scene` and `panels[]` (at least two ordered panels, all in the same planned Job), **and** the sequence represents an exceptional multi-shot visual staging problem that text direction and existing references cannot reliably express.

Do **not** use this prompt for Opening Hero Keyframe (a real special opening picture), action previsualization (action mechanics/contact states), a real still/keyframe for H3, or an ordinary shot. Those are separate mechanisms.

## Cinematic Storyboard — Exceptional Visual Control Only

This is a specialized directing and visual-planning tool, not a routine storyboard generation task.

Generate a storyboard sheet only when the selected sequence represents a genuinely difficult visual staging problem that cannot be communicated reliably through text direction and existing references.

Valid use cases include, but are not limited to:

- complex multi-performer choreography, duet crossings, fights and group blocking with changing positions and occlusion;
- long takes, tracking runs and chases where camera path, performer paths and frame entries/exits interact;
- multi-shot montage or complex drama staging where shot sizes, camera positions, cuts and visual continuity must be planned together;
- unusual cinematic framing, extreme camera angles, orbit/crane moves and perspective geometry;
- spatial relationships, contact and overlap that are difficult to communicate accurately through text alone;
- other exceptional visual arrangements explicitly identified by the director.

These examples are not a checklist and do not require image generation.

Do not generate storyboard lineart for ordinary solo dance, standing, walking, turning, ordinary close-ups/wide shots, ordinary push-in/follow shots, dialogue, facial expressions, ordinary scene backgrounds or merely important narrative moments.

A keyframe or shot change is not automatically a reason to generate a storyboard.

If existing references or text direction are sufficient, do not generate an image. Do not generate both an Opening Hero real image and a whitebox storyboard for the same visual problem.

Use the minimum number of sheets necessary; one sheet may contain several related panels and solve several related constraints. Each sheet is always a **multi-panel sequence** (at least two panels), never a single isolated pose drawing; panel count follows the declared `panels[]`, not a fixed six/nine-grid template.

Represent people as neutral anatomical proxies. Exclude costume design, clothing details, footwear, hairstyle, facial aesthetics and decorative illustration. The storyboard annotation colors and arrows are directorial notation only and must never be treated as final film colors or props.

The image-generation model must not expand the director's stated scope: it must not add extra shots, characters, costumes, props, camera angles, panels or design requirements beyond the declared `panels[]`.

## Core rule

**The output is one multi-panel cinematic whitebox director storyboard sheet, not a single pose drawing, character art, fashion illustration, costume design or beauty portrait.**

It must let a director, cinematographer and choreographer read how the selected sequence is shot: who is where and facing where, shot size and framing, physical camera position and movement path, what changes over time, and how performers move, cross, overlap, interact and exit.

Represent every performer as a neutral, simplified anatomical proxy / mannequin with basic proportions and joint structure. Preserve spatial composition, camera geometry, shot size, perspective, body proportions, joint positions, pose, weight distribution, blocking, sightlines, occlusion and physical interaction required to communicate the selected sequence.

## Input packet

Fill only from the selected director entry and its bound references:

- `id`: `{id}`
- `shot_id` (anchor shot): `{shot_id}`
- `purpose`: `{purpose}`
- `why_text_insufficient`: `{why_text_insufficient}`
- `subject`: `{subject}`
- `scene`: `{scene}`
- `aspect_ratio`: project aspect ratio (default 16:9; 960×540)
- `panels[]`: the ordered structured panels from the director plan; every panel carries:
  - `shot_id`, `time_start`, `time_end`, `shot_size`
  - `camera_position`, `camera_movement` (`type`, `direction`, `path`, `end_framing`)
  - `characters[]` (`label`, `position`, `orientation`, `action`)
  - `blocking`, `action`, `continuity`; optional `time_gap_reason` when the director deliberately leaves a same-shot pause/jump between this panel and the previous one
- `environment_geometry`: only necessary floor/wall/door/furniture/set outlines needed to read space (derived from the plan/reference, not invented)

Render exactly the declared panels in order. Do not merge two panels into one, drop a panel, reorder panels, or invent a panel not present in `panels[]`.

## Output specification

Produce one clean multi-panel professional director storyboard sheet:

1. **Grid and order**: lay out every declared Panel in chronological reading order (left-to-right, top-to-bottom), each in a bordered panel with panel number, `shot_id`, shot size and `time_start–time_end` in the margin. At least two panels; no single full-page pose. Keep panel borders/labels outside the figure.
2. **Panel content**: each panel shows its declared framing/camera position/perspective/shot size; neutral anatomical proxies for the declared cast; stable cast labels A/B/C across panels; blocking, action state, foreground/midground/background, occlusion/contact and necessary scene geometry.
3. **Cast identity**: never swap labels between panels; never draw clones of the same performer inside a panel. If a cast member enters/exits, show that change only as declared.
4. **Camera notation**: mark physical camera position and viewing direction per panel; draw **red solid lines** for camera movement paths and **red arrows** for camera movement direction; label the movement type explicitly (`Dolly In`, `Dolly Out`, `Pan`, `Tilt`, `Tracking`, `Orbit`, `Crane`, `Static` or the declared `other` term). Do not draw every camera move as the same generic arrow; show start position and end framing.
5. **Blocking notation**: draw **blue arrows** for performer movement paths, **green marks** for final/target positions, and **dashed lines** for occlusion, sightlines or spatial relations. Where the plan says static/no move, say so explicitly rather than inventing motion.
6. **Time and continuity**: each panel's time range, shot size, action state and continuity/transition must match the declared Panel; adjacent panels must read as temporal/spatial continuity or declared cut, not unrelated pretty pictures. Do not draw a sequence that cannot connect from panel to panel.
7. **Neutral whitebox styling**: clean black/grey contour lines on plain white/off-white; light grey value only when needed to separate overlapping layers; red/blue/green annotation strokes used only for the declared camera/blocking diagram. No costume styling, no rendered materials, no final cinematic lighting, no decorative illustration.
8. **No costume or styling**: do not draw dress silhouettes, skirts, cuffs, pleats, fabric texture, footwear design, hairstyle, bodice detail, makeup or accessory styling. Strip performers to neutral anatomy, pose and blocking.
9. **No extra panels or art**: do not add a separate character sheet, poster, beauty shot, extra angle, extra shot, watermark or logo. If a top-down blocking inset genuinely clarifies the same sequence, it may appear inside the same sheet as a small auxiliary diagram only when it corresponds to the declared panels; it is not an extra image.

## Forbidden

- single-panel pose drawing, mannequin pose sheet or isolated keyframe instead of a multi-panel storyboard;
- costume design, dress variations, fashion plates, character turnaround sheets, portraits, beauty shots;
- hairstyle, face art, makeup, footwear design, fabric/fur/sequin rendering;
- decorative illustration, poster art, concept painting, color key art, realistic lighting render;
- extra panels, extra shots, invented characters, added props, invented costumes, extra camera angles or actions not in `panels[]`;
- using storyboard lineart as a real Opening Hero frame, identity reference, first frame, last frame or hard timeline control;
- text/annotation covering the figures; watermarks or logos;
- calling a host cloud image generator or remote image API; stop if the authorized local image engine is unavailable.

## Copy-ready prompt block

```text
Create ONE multi-panel cinematic whitebox director storyboard sheet as monochrome line-art panels on a plain light background with red/blue/green directorial camera-blocking annotations. This is a professional directing and staging plan, not character art, not a fashion illustration, not costume design and not a single pose study. Divide the sheet into the exact declared panels in chronological reading order; each panel has a thin panel border and a small margin label with panel number, Shot ID, shot size and time range outside the figures. Represent every performer as a neutral, simplified anatomical proxy (hairless, featureless mannequin with clear basic proportions and joints); exclude clothing design, dress shapes, skirts, sleeves, folds, fabric texture, footwear design, hairstyle, facial features, makeup and accessories.

Sequence: {id}; Anchor Shot: {shot_id}; Purpose: {purpose}; Why text and existing references are insufficient: {why_text_insufficient}; Subject: {subject}; Scene: {scene}. Aspect ratio: {aspect_ratio}. Panels (in order):
[For each declared panel:]
Panel {n} — Shot {shot_id}; Time {time_start}–{time_end}; Shot size {shot_size};
Camera position {camera_position}; Camera movement {camera_movement.type} — direction {camera_movement.direction}; path {camera_movement.path}; end framing {camera_movement.end_framing};
Cast: {for each character: label, position, orientation, action};
Blocking: {blocking}; Action: {action}; Continuity: {continuity}.

Draw each panel's exact framing, perspective and camera placement. Mark camera movement with a red solid path line, red arrowhead for direction and an explicit movement-type label (Dolly In / Dolly Out / Pan / Tilt / Tracking / Orbit / Crane / Static) outside the figures; mark performer movement paths with blue arrows, target/final positions with green marks and occlusion/sightlines/spatial relations with dashed lines. Keep cast labels A/B/C consistent across all panels; never swap labels or draw clones. Adjacent panels must show temporal/spatial continuity and declared cuts exactly as listed. Scene as minimal geometric outlines only. Annotation colors are directorial notation only, never final film colors. No costume detail, no hairstyle, no footwear styling, no decorative illustration, no extra panels, no extra shots, no invented characters or props, no watermark. If annotation is requested, keep all labels in panel margins without covering figures.
```

## Quick self-check before generation

Ask all of the following before generating:

1. Is this a genuinely complex multi-shot staging problem (multi-performer blocking, crossings, fights, long-take camera path, chase, montage continuity, extreme camera geometry), rather than an ordinary shot? If not, do not generate.
2. Do `purpose` and `why_text_insufficient` explain why existing text direction and references cannot reliably express it? If not, do not generate.
3. Would one multi-panel storyboard materially improve H3's adherence to staging, camera plan, blocking or spatial relationships? If not, do not generate.
4. Does every declared panel have time range, shot ID, shot size, camera position, camera movement, cast positions/orientations/actions, blocking, action and continuity—and does the sheet render exactly those panels in order? If not, do not generate.
5. Is the output a multi-panel sheet (at least two panels), not a single pose drawing, and is every visible line only anatomy, camera/blocking geometry, scene structure or declared directorial annotation? If it drifts into costume, hair, beauty, fashion or decorative illustration, do not generate or reject the result.
6. Is the minimum number of sheets used, and are existing references or registered lineart already sufficient? If so, do not generate. Never generate both a real Opening Hero image and a whitebox storyboard for the same problem.