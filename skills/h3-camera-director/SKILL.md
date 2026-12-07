---
name: h3-camera-director
description: domain_scope=dance. Design physically plausible camera paths for H3 dance video, synchronized 1:1 with dancer motion on an absolute timecode (NO DEGREE LAW, no top-down angles). Use when a dance prompt needs camera design, together with dance-choreography and h3-multimodal-prompt. The drama route has its own camera language inside drama-director/SKILL.md (locked/moving with triggers) and must NOT load this skill.
---

# Skill: Physical Camera Directing for H3 Dance

## Goal
Design a physically plausible camera that watches and responds to the dancer. Camera movement is not decoration added after choreography; it is a second motion trajectory coordinated with the dancer on the same timeline.

> **矛盾诊断（编译前硬前置）**：写 H3 提示词前按 `references/contradiction-audit.md` 检查镜头语法 / 动作时间窗 / 运镜触发 / 参考图权限 / 段间承接 / 声音内容的冲突。
机器可判项交 checker，语义项交独立评审；任一 FAIL 未解决不得编译 final。

## 1. NO DEGREE LAW — and no physical numbers either

**H3 is insensitive to numbers.** Do not rely on numeric angle labels (45°, 120°, 180°) AND do not specify concrete physical measurements (no "1.5m above the floor", "2.6m away", "moved 3 metres"). Describe height, distance and movement with **spatially meaningful natural language** instead:

| Dimension | Write (natural language) | Never write (numbers) |
|---|---|---|
| Support | tripod-locked / handheld / gimbal-follow / slider / dolly | — |
| Relative position | in front / behind the shoulder / outside the pair / rear three-quarter | — |
| Height | close to the floor / knee height / waist height / eye-line / directly above | "1.5m above the floor" |
| Distance | extreme close / close / medium / full-body wide | "2.6m away" |
| Path | lateral truck / short arc at their outside / rise with the body / shoulder pass | "moved 3m" |
| Trigger | foot lands / arm opens / body sinks / turn begins | — |
| Process | fast follow / slow approach / descending in sync with the body | — |
| End framing | face close-up / two-person full body / rear three-quarter | — |

Everything that must be described:
- physical placement relative to the performer and environment;
- height **as a body-relative relation**, and distance **as a framing relation**;
- which side/front/rear/three-quarter position it occupies;
- optical-axis direction and target;
- physical path through space, its trigger and end position;
- resulting perspective/foreground/visible surfaces.

A low viewpoint must be physically below the subject and looking upward; top-down must be truly above the performer with the optical axis directed vertically toward the floor; a side view must occupy the actual side position, not be faked by rotating or cropping an image.

**Exception — time codes are NOT camera physics:** audio/music time, Segment boundaries and `[Shot N]` cut points stay precise (`00:03.200` etc.). Only physical camera/space measurements are banned.

## 1B. Two viewpoint methods (both required in the toolbox)

**(a) Real-camera placement** — a gimbal/slider/handheld camera physically located in the scene: "the camera starts behind the performer's shoulder and follows the turn along the outside arc."

**(b) Imagined camera placement (虚构机位法)** — define the view by imagining a device placed somewhere in the space, e.g. a phone lying flat on the floor looking up. Phrase it as a viewpoint, not a prop:

```text
Use an imagined floor-placed smartphone camera viewpoint.
The lens is close to the ground and looks upward toward the performer.
The phone itself is NEVER visible.
Preserve natural facial proportions and keep the upper body readable
as the performer moves above the lens.
```

Canonical imagined placements: floor phone looking up (extreme low); action-cam at the dancer's feet (foot detail); camera behind the shoulder (follow); camera hugging the skirt's outer edge (low close track); camera directly above (true top-down); camera passing under a raised arm (low穿越 composition).

**Rules for both methods:** imagine the placement, never show the device; no degrees, no centimetres/metres; no phone/camera/operator in frame; even extreme low viewpoints must keep the face recognisable and avoid perspective distortion; movement must be triggered by a real dancer action. The two methods can be combined — e.g. open on an imagined floor-phone view, let the feet pass the foreground, then switch to a gimbal follow as the performer rises.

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

## 6. Camera block

Every camera move is described in five parts, in order:

1. CAMERA POSITION — support method and placement relative to the performer; expand into the full viewpoint map in `references/physical-camera-and-movement.md` when the placement is unusual or imagined (optical axis, visible perspective, foreground result). The support device itself is never in frame.
2. CAMERA GEOMETRY — height, distance, side and target as spatial relations in words.
3. CAMERA MOVEMENT — physical path, type, amplitude and, when meaningful, speed.
4. MOVEMENT TRIGGER — the dancer action or spatial reveal that starts the move.
5. END CAMERA POSITION — where the camera settles and the final framing.

A locked camera states parts 4–5 as `MOVEMENT: none` / `TRIGGER: none`.

## 7. Camera combinations

Complex camera paths may chain several physical behaviors (front-follow → lateral travel → shoulder pass → reacquire, etc.), but each transition must be caused by a real dancer movement or spatial reveal. Treat the ten combinations in the source library as recipes, not mandatory presets. Do not reuse one combination in every segment.

## 8. Hero Lock

When a major technique, landing, face reveal or line needs to read clearly, the camera may lock into a stable composition. During an explicit Hero Lock, do not continue orbiting, pushing, drifting or adding micro-shake unless the plan calls for a specific, bounded exception.
