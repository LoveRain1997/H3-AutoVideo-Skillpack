# Whitebox Storyboard Keyframe — Generation Master Prompt

## When to use this prompt

Use this prompt **only** when the director has explicitly selected one `lineart_keyframes` entry in `task/storyboard.json` (dance) or `task/drama/drama-plan.json` (drama), and the entry provides `id`, `shot_id`, `time_position`, `purpose`, `subject`, `scene`.

Do **not** use this prompt to generate:

- lineart for every planned Shot;
- costume plates, dress variants, character sheets, fashion illustrations, hairstyle studies or footwear designs;
- generic “concept art” or decorative illustrations;
- action previews, real stills, hero frames or final-film renders;
- any image without a concrete shot, time, subject, scene and one clear control purpose.

If the director did not explicitly request lineart, do not generate an image. Ordinary shots are handled by text direction and H3 prompts. If the local authorized image engine is unavailable, stop; never fall back to a host cloud image generator or remote image API.

## Core rule

**The output is a cinematic whitebox storyboard keyframe, not character art, fashion illustration, costume design or a beauty portrait.**

Represent every performer as a neutral, simplified anatomical proxy / mannequin with basic proportions and joint structure. Preserve only the spatial composition, camera geometry, body proportions, joint positions, pose, weight distribution, blocking, sightlines, occlusion and physical interaction required to communicate the selected keyframe.

## Input packet

Fill only from the selected director keyframe and its bound references:

- `keyframe_id`: `{id}`
- `shot_id`: `{shot_id}`
- `time_position`: `{time_position}`
- `purpose`: `{purpose}`
- `subject`: `{subject}`
- `scene`: `{scene}`
- `aspect_ratio`: project aspect ratio (default 16:9; 960×540)
- `camera`: camera position, height, distance, lens perspective, shot size
- `blocking`: left/right, foreground/midground/background, occlusion and contact
- `pose`: body orientation, weight-bearing leg, center of gravity, limb positions at this exact moment
- `environment_geometry`: only necessary floor/wall/door/furniture/set outlines needed to read space

## Output specification

Produce one clean professional whitebox keyframe:

1. **Framing and camera first**: reproduce the selected shot’s aspect ratio, shot size, perspective, horizon and camera height. Keep the composition readable at a glance.
2. **Neutral anatomical proxies**: draw performers as hairless, featureless anatomical mannequins with clear head, torso, pelvis and limb joints. No facial likeness, makeup, hair design, eyelashes, jewelry or identity markers.
3. **Blocking and action**: show exact stance, weight distribution, support foot, limb positions that belong to this single moment, contact points and occlusion. Do not merge different times into one figure and do not draw clones of the same performer.
4. **Environment as geometry**: draw only the minimum spatial structure needed to read depth, foreground/midground/background and scale. No rendered materials, fabric, detailed set dressing or final lighting.
5. **Monochrome line drawing**: clean black/grey line work on a plain white/off-white ground; light value fills only when needed to separate overlapping figures or foreground/background layers. No color, no painterly rendering, no cinematic lighting.
6. **Optional short production annotation**: keep only `keyframe_id`, `shot_id`, `time_position`, shot size and one short camera/pose note if labels are enabled. Labels must sit in margins, never cover bodies. When the project requires pure image-only output, omit all text and label boxes.
7. **No costume or styling**: do not draw dress silhouettes, skirts, cuffs, pleats, fabric texture, footwear design, hairstyle, bodice detail or accessory styling. If the director’s reference images contain costumes, treat them only as identity/context inputs for the real film; the whitebox drawing must strip them down to neutral anatomy and pose.

## Forbidden

- costume design, dress variations, fashion plates, character turnaround sheets, portraits, beauty shots;
- hairstyle, face art, makeup, footwear design, fabric/fur/sequin rendering;
- decorative illustration, poster art, concept painting, color key art, realistic lighting render;
- arbitrary multi-panel sheets; more than one panel only when the selected keyframe explicitly requires a sequential action state, and every panel must map to a declared time/purpose;
- unrelated shots, invented characters, extra props, invented camera angles or a different action;
- text overlays covering the subject, watermarks or logos.

## Copy-ready prompt block

```text
Create ONE cinematic whitebox storyboard keyframe as monochrome line art on a plain light background. The image is a spatial and motion-control diagram, not character art, not a fashion illustration and not costume design. Represent every performer as a neutral, simplified anatomical proxy (hairless, featureless mannequin with clear basic proportions and joints); exclude clothing design, dress shapes, skirts, sleeves, folds, fabric texture, footwear design, hairstyle, facial features, makeup and accessories. Preserve only the camera framing, shot size, perspective, horizon, performer placement left/right and foreground/midground/background, blocking, body orientation, joint positions, weight distribution, support foot, limb positions, sightlines, contact, occlusion and necessary scene geometry for this single selected moment.

Keyframe: {id}; Shot: {shot_id}; Time: {time_position}; Purpose: {purpose}; Subject: {subject}; Scene: {scene}. Aspect ratio: {aspect_ratio}. Camera: {camera}. Blocking: {blocking}. Pose and weight: {pose}. Environment geometry: {environment_geometry}. Clean readable contour lines; use simple grey value only to separate overlapping layers; no color, no painterly rendering, no final lighting, no costume detail, no hairstyle, no footwear styling, no decorative illustration, no extra shots, no clones, no merged action phases, no watermark. If annotation is requested, place only the keyframe id, shot id, time position and one short camera note in the margin without covering the figures.
```

## Quick self-check before generation

Ask: does this image control a specific framing, blocking, contact or pose problem that text cannot express? Does every visible line belong to camera geometry, anatomy, pose, blocking or spatial structure? If the answer is no, or the image is mainly showing clothes, hair, beauty or costume variants, do not generate it.