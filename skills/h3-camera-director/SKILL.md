---
name: h3-camera-director
description: domain_scope=dance. Design physically plausible camera trajectories for H3 dance video as one timeline synchronized 1:1 with the dancer (NO DEGREE LAW, no numeric angles or measurements). Use when a dance prompt needs camera design, together with dance-choreography and h3-multimodal-prompt. The drama route has its own camera language inside drama-director/SKILL.md (locked/moving with triggers) and must NOT load this skill.
---

# Skill: Camera Design as a Second Dancer

> 校验口径（2026-12-09）：脚本只约束产出格式，唯一入口 `tools/gate.py` → `tools/final_format.py`；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

## 0. What this skill produces, and how it is organised

- 前置：编舞合同已 `CONTRACT_PASS`；机位视角一律以动作库 **I 章 25 类视角的物理定义**为准，E 章是纪律与映射，不是视角本体。
- 产物是 `storyboard.json`，与 `dance-composition.json` 共用同一条段内时间轴：每个动作点的北京时间 = 机位响应的同一时间；每次运动必须有触发动作与落幅。
- 场景要素（天体、天气、地面、光向）默认随参考图风格与歌词/歌词分析；用户要求放开创作时按用户意图执行，只须在 `source` 里注明依据类型。文件名、项目标题、上一轮摘要不算依据，但也不构成创作限制。
- 写完 `storyboard.json` 才允许编译提示词；缺这份产物，`gate.py` 直接判 `CONTEXT_INCOMPLETE`。

One **camera design per shot**: a single continuous trajectory that runs on the same clock as the dancer. Placement and movement are not two settings to reconcile afterwards — they are the same design, written once, then compiled verbatim into the prompt.

The design system has four layers, and each layer answers one question:

| Layer | Question | Output |
|---|---|---|
| Intent | what must this shot let the viewer read? | one sentence: the readable event |
| Placement | where does a real camera sit to read it? | side / height relation / framing |
| Trajectory | how does that camera respond as she moves? | ordered behaviors, each with trigger and end framing |
| Compile | how does this become prompt text? | placement → behaviors → settle, in words |

Designing is choosing and ordering these layers. Sequencing the sentences is step four, not step one.

## 1. NO DEGREE LAW — relations, not numbers

H3 reads spatial relations, not measurements. Write height, distance and path as relations; write optics as framing.

| Dimension | Design language | Not this |
|---|---|---|
| Support | tripod-locked / handheld / gimbal-follow / slider / dolly | — |
| Side | in front / behind the shoulder / outside the arc / rear three-quarter / true side | — |
| Height | floor level / knee height / waist height / chest height / eye line / directly above | "1.5 m above the floor" |
| Framing | extreme close / close / medium / full body / wide | "2.6 m away" |
| Optics | wide / normal / long lens | "35 mm" |
| Path | lateral truck / short arc at her outside / rise with the body / shoulder pass | "moved 3 m" |
| Trigger | foot lands / arm opens / body sinks / turn begins / phrase peak | — |
| Process | fast follow / slow approach / descending in sync with the body | — |
| End framing | face close-up / full body / rear three-quarter | — |

The law binds both layers: no degrees, centimetres, metres or millimetres appear in the storyboard camera block or in the compiled H3 prompt. Time codes, beat numbers and phrase positions stay exact — those are the clock, not camera physics.

A low viewpoint is physically below the subject and looks upward; a top-down view is truly above her with the axis pointing at the floor; a side view occupies the side. Perspective comes from where the camera actually is.

## 1B. Two viewpoint methods

**(a) Real placement** — a camera physically in the scene: "the camera starts behind her shoulder and follows the turn along the outside arc."

**(b) Imagined placement** — define the view by imagining a device placed in the space, phrased as a viewpoint, never as a prop:

```text
Use an imagined floor-placed phone camera viewpoint.
The lens sits close to the ground and looks upward at her.
The device itself is never visible.
Preserve natural facial proportions and keep her upper body readable as she moves above the lens.
```

Canonical imagined placements: floor phone looking up (extreme low); action-cam at her feet (foot detail); behind the shoulder (follow); hugging the skirt's outer edge (low close track); directly above (true top-down); passing under a raised arm (low pass).

Both methods keep the device out of frame, keep the face recognisable at extreme angles, and start every movement from a dancer action.

## 2. Placement baseline

The viewpoint comes from a real camera at a physically plausible position in the shared environment. Support equipment stays outside the frame. Perspective follows actual location, height, orientation and framing; it is not simulated by crop, rotation, warp or digital zoom.

## 3. One trajectory on one timeline

A shot may carry several behaviors in sequence — opening frame → triggered move → mid-shot motion → settle. Each behavior has its own trigger from the dancer or a beat. A locked camera writes `MOVEMENT: none` / `TRIGGER: none`; locking is one valid trajectory, not the default and not a lower grade.

Design order inside a shot:

1. establish the starting placement and first framing;
2. let the choreography read in frame;
3. move when she changes level, travels, turns, reveals a relation or reaches an expressive event;
4. settle and hold once the framing lands.

The H3 vocabulary, used as words rather than labels:

- Zoom = focal length changes, body stays;
- Push-in / pull-out = body translates forward / back;
- Pan = lens rotates horizontally from a fixed body;
- Truck = body translates sideways;
- Tilt = lens pivots vertically;
- Pedestal = body moves vertically;
- Arc = body travels along a real arc;
- Tracking = body follows a moving subject along a described path.

## 4. Writing discipline

- Every behavior starts from a dancer action or a beat, and ends on an end framing.
- One trajectory per shot; when a second behavior is needed, it begins on a new trigger.
- Height and distance are written as relations to her body and to the frame.
- The camera settles before the segment hands off, so the next shot starts from a readable frame.
- A locked camera is a designed choice: state it, and let the internal framing, foreground and focus carry the shot.

## 5. Intent → trajectory patterns

This table is a design palette, not a checklist. Choose the pattern that serves the readable event; combine patterns only when a new trigger earns it.

| Readable event | Trajectory pattern |
|---|---|
| A turn or spin | hold the opening frame, then arc around her outside as the turn begins, settle as she stops |
| A level change (kneel → stand, stand → floor) | rise or sink with her body, keeping the same side |
| Travel across the space | lateral truck or follow at her pace, letting the background shift |
| A face or eye reveal | settle to close and hold; the camera stops before the reveal completes |
| An extension line (backbend, leg line) | low side placement, hold through the extension, no drift |
| The scale of the space | retreat to wide or let her leave the frame |
| A peak that must be remembered | lock the frame (Hero lock) through the peak and the breath after it |
| A relation between two points in space | shoulder pass or occlusion-reveal, timed to her crossing |

## 6. Camera block — five parts, written once

1. **Placement** — support and position relative to her, expanded into the viewpoint map in `references/physical-camera-and-movement.md` when unusual or imagined.
2. **Geometry** — height, framing, side and target as relations.
3. **Trajectory** — ordered behaviors: path, amplitude, and speed when meaningful.
4. **Triggers** — the dancer action or beat that starts each behavior.
5. **End framing** — where the camera settles and what the last frame reads.

A locked camera states parts 3–5 as `MOVEMENT: none` / `TRIGGER: none` / end framing unchanged.

## 7. Compiling to the H3 prompt

Write the block in design order, one continuous sentence chain: placement → first behavior with its trigger → later behaviors with their triggers → settle. Keep the same words the storyboard uses; the prompt restates the design, it does not re-invent it. Numbers stay out; time codes and beat positions stay in.

## 8. Hero lock

When a technique, landing, face reveal or line must read clearly, the camera locks into a stable composition through the peak and the breath after it, then either settles or hands off. During the lock, the framing holds; motion inside the frame carries the shot.

## 9. Design self-check

Read the shot back and answer six design questions:

1. What was this shot for — did the readable event land?
2. Does every movement have a trigger from her body or the beat?
3. Does the placement match what had to be readable? **Camera Feasibility (P1)**: check the geometric triangle of subject path, camera position, camera facing and framing. A camera "behind her right shoulder" cannot also show her face finding the lens at the same moment - if the action requires front-facing eyes, the camera must be in front (slightly off-axis) or the shot must cut. `tools/final_format.py` reports `E_CAMERA_VIEWPOINT_CONFLICT` for the decidable subset (behind-shoulder + lens-eye); off-axis geometry that still works is an AI review decision. Resolve contradictions before delivery, never by adding more description on top.
4. Does the end framing settle before the hand-off?
5. Is anything unreadable because of foreshortening, occlusion or an extreme angle?
6. Is the whole block written in relations, with no measurements?
7. Is the locked-off choice a deliberate observation position (stated reason) rather than the default for every segment? A batch in which most segments are `fully locked` is a **review signal**, not a scoring penalty — `tools/final_format.py` reports `W_CAMERA_LOCKED_RATIO`, and the independent reviewer decides whether the camera design serves the work. Camera description must state an observation stance or a motivated move, not only a placement (`W_CAMERA_NO_MOTIVE`).

A "no" is a design revision, not a score deduction.

跨路线矛盾审计：机位承诺（视角、光向、遮挡、空间尺度）与 `references/contradiction-audit.md` 的审计项对齐；同一镜头内相互冲突的机位或光向，交付前按该文档逐条消解。

