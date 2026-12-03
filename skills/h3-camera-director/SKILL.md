---
name: h3-camera-director
description: Design physically plausible camera paths for H3 dance video, synchronized 1:1 with dancer motion on an absolute timecode (NO DEGREE LAW, no top-down angles). Use when a dance prompt needs camera design, together with dance-choreography and h3-multimodal-prompt.
---

# Skill: Physical Camera Directing for H3 Dance

## Goal
Design a physically plausible camera that watches and responds to the dancer. Camera movement is not decoration added after choreography; it is a second motion trajectory coordinated with the dancer on the same timeline.

## 1. NO DEGREE LAW

Do not rely on numeric angle labels as shorthand. Describe:
- physical placement relative to the performer and environment;
- height above the floor and relative to body landmarks;
- camera-to-subject distance;
- which side/front/rear/three-quarter position it occupies;
- optical-axis direction and target;
- physical path through space;
- what perspective/foreground/visible surfaces result;
- movement trigger and end position.

A low viewpoint must be physically below the subject and looking upward; top-down must be truly above the performer with the optical axis directed vertically toward the floor; a side view must occupy the actual side position, not be faked by rotating or cropping an image.

## 2. Physical camera baseline

The viewpoint comes from a real camera at a physically plausible position in the shared environment. The camera and support equipment remain outside the recorded frame. Perspective follows actual camera location, height, orientation, distance and optics; do not simulate it with crop, rotation, warp or digital zoom.

## 3. Camera placement and camera movement are separate

Placement: position, height, distance, side, target, optical axis.
Movement: type, path, amplitude, speed, trigger, end position and end framing.

Use the H3 official distinction:
- Zoom = focal length changes while camera body remains in place.
- Push-in/pull-out = camera body translates forward/backward.
- Pan = lens rotates horizontally from a fixed position.
- Truck = camera body translates sideways.
- Tilt = lens pivots vertically.
- Pedestal = camera body moves vertically.
- Arc = camera travels along an actual spatial arc.
- Tracking = camera follows a moving subject along a described path.

## 4. Camera movement discipline

Default order:
1. establish camera's physical starting position;
2. let choreography read in frame;
3. move only when the dancer changes level, travels, turns, reveals a relation or reaches an expressive event;
4. settle and hold when the visual result is reached.

Default: one primary camera behavior per segment. Add a secondary move only if the subject changes level or the spatial relation changes meaningfully. A camera can remain locked; explicitly mark `MOVEMENT: none` and `TRIGGER: none`.

Do not use random handheld shake, camera bob on every step, automatic reframing for every beat, decorative orbits, repeated push/pull, unnecessary whip pans, digital zoom, artificial parallax or a camera that changes position without traveling through space.

## 5. Movement vocabulary as paths, not labels

The source camera library contains a practical lexicon including:
- PUSH-IN / PULL-BACK
- TRACK
- PASS
- WRAP
- RISE / DROP
- FLOOR SLIDE
- OCCLUSION / REVEAL
- WHIP PAN
- RECOIL
- HERO LOCK

Each move needs a physical start, path, trigger and end. Do not paste the word alone and expect H3 to infer a camera trajectory.

## 6. Five-part camera block

Every non-static move should state:
1. CAMERA POSITION
2. CAMERA GEOMETRY (height, distance, side, target/axis)
3. CAMERA MOVEMENT (physical path, type, amplitude and speed if meaningful)
4. MOVEMENT TRIGGER (the dancer's action/onset/timecode)
5. END CAMERA POSITION and final framing

## 7. Camera combinations

Complex camera paths may chain several physical behaviors (front-follow → lateral travel → shoulder pass → reacquire, etc.), but each transition must be caused by a real dancer movement or spatial reveal. Treat the ten combinations in the source library as recipes, not mandatory presets. Do not reuse one combination in every segment.

## 8. Hero Lock

When a major technique, landing, face reveal or line needs to read clearly, the camera may lock into a stable composition. During an explicit Hero Lock, do not continue orbiting, pushing, drifting or adding micro-shake unless the plan calls for a specific, bounded exception.
