# 共享影视摄影与剪辑 — trajectory-and-review

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 先读核心入口及适用条款；旧版全文覆盖仅适用 v1。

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

Read the shot back and answer these design questions:

0. **Why does this shot exist?** Could the previous shot have continued? Why a close-up here, why this viewpoint, why lock the camera here, why must this image wait until the movement releases before cutting? If the only answer is "more variety" or "more cinematic", the directing is not finished yet. A shot that continues the previous one across a generation boundary (`continued_from`) must carry the same camera design as that earlier shot.
1. What was this shot for — did the readable event land?
2. Does every movement have a trigger from her body or the beat?
3. Does the placement match what had to be readable? **Camera Feasibility (P1)**: check the geometric triangle of subject path, camera position, camera facing and framing. A camera "behind her right shoulder" cannot also show her face finding the lens at the same moment - if the action requires front-facing eyes, the camera must be in front (slightly off-axis) or the shot must cut. This geometry is a director and independent-review judgment against the actual render; no script infers it from prompt wording. Resolve contradictions before delivery, never by adding more description on top.
4. Does the end framing settle before the hand-off?
5. Is anything unreadable because of foreshortening, occlusion or an extreme angle?
6. Is the whole block written in relations, with no measurements?
7. Is the locked-off choice a deliberate observation position (stated reason) rather than the default for every segment? A batch in which most segments are `fully locked` is a **review signal**, not a scoring penalty — the independent reviewer decides whether the camera design serves the work. Camera description must state an observation stance or a motivated move, not only a placement. `tools/final_format.py` no longer implements `W_CAMERA_LOCKED_RATIO` or `W_CAMERA_NO_MOTIVE`; these are director/reviewer judgments, not machine warnings (see `dance-quality-system/evaluation/compliance-gates.md`).
8. **Does the coverage show a real body event?** If this is a close-up, what exactly is the hand/foot/waist/face doing, and does the shot preserve direction, speed, support and body state? If this is full body, what action or spatial relation does it establish? Does the cut back to full body re-establish the dancer's position instead of resetting her?
9. **Does the ending keep faces readable?** H3 generation degrades faces when the subject becomes very small or the camera pulls far away. For a face/emotion/line beat, hold or tighten the framing and settle on a readable face size instead of ending on a large pull-out; if the scene needs distance, cut or hand off before the face becomes too small. This is a generation-feasibility judgement, not a ban on wide shots.

A "no" is a design revision, not a score deduction.

跨路线矛盾审计：机位承诺（视角、光向、遮挡、空间尺度）与 `references/contradiction-audit.md` 的审计项对齐；同一镜头内相互冲突的机位或光向，交付前按该文档逐条消解。



## 跨业务适用边界（现行）

本文舞蹈例子保留作为技法案例；短剧/动作迁移同样使用物理机位、视线、景别、构图、运动触发与剪辑知识。短剧输出到 drama-plan 的 Scene/Shot/camera/composition，不要求 storyboard 或编舞文件。动作迁移保持源动作与当前授权。世界空间与画面左右分开，固定摄影仍需位置、构图、叙事理由；不能以镜头变化重置身体支撑和道具。无固定运镜/景别配额。

## 10. 动作与冲击摄影（可选，配合 `COMBAT-CHOREOGRAPHY.md` 与 `VFX-DIRECTING.md`）

- **先关系轴，后机位**：写清双方在世界空间的位置、朝向与主要攻击路线（`combat_events`），再决定摄影机在轴线的哪一侧；同一动作段内不无故越轴。
- **接触点可读**：每个重要交锋至少有一个机位能同时看清"谁的身体/兵器、接触在哪里、结果怎样"；近景/微距交代材质与冲击时，仍需前一镜或同镜交代空间关系。
- **冲击摄影是导演层选择**：可用接触瞬间的镜头震动、短促推近、轻微滞后再回稳、被冲击物撞向前景、接触可读的短暂凝滞与随后回速等表现。写进设计记录时用物理关系描述（摄影机在哪、何时动、为什么动），不写焦距毫米数、角度度数或速度倍率作为正文事实。
- **镜头是特效的一层**：前景尘雾/雨幕/火星（L1）可短暂遮挡形成纵深，但关键接触点与人物面部不能被长期盖住；`vfx_events[].occludes_action` 为真时写明遮挡时长与让开时机。
- **精确帧级留到剪辑**：2–3 帧顿帧、单帧剪影反相冲击帧、精确变速曲线，H3 只能请求近似观感，不能保证帧级；导演要求精确帧级时，成片审核后走现有编辑路线处理，不默认与模型生成叠加。
- **评审关注**：接触点是否可读、轴线是否稳定、摄影机运动是否由动作触发、冲击镜头是否服务交锋而不是炫技；这些是导演/AI 评审判断，脚本不按关键词判分。
