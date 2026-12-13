---
name: h3-camera-director
description: domain_scope=dance. Cinematography and editing direction for an H3 dance MV, designed together with the choreography (not appended after it). Every shot answers what the viewer must see and feel, why now, and how framing, physical viewpoint, perspective, focal character, focus, foreground and camera movement realise it. A Segment is a generation window and may hold several shots; a shot may span a generation boundary. NO DEGREE LAW. Use with dance-director, dance-choreography and h3-multimodal-prompt. The drama route has its own camera language inside drama-director/SKILL.md (locked/moving with triggers) and must NOT load this skill.
---

# Skill: Cinematography and Editing Direction (摄影与剪辑指导)

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> **导演主权 + 提示词 Integrity Rev.1**：主窗口写作必须完整落实导演设计的机位设计、不得压缩或替换，禁止交子代理代写（主权制度 `core/quality/director-sovereignty.md`）。机位可见性与空间自洽的权威规范见 `core/quality/h3-prompt-integrity.md` §3.1–3.3（本文件是摄影设计权威，不复制规范正文）。本模块特有检查：每个 Shot 的机位物理位置、前景/背景主体、可见身体部位与构图是否相容；Camera Track 与 Character Track 分开——锁定机位可观察移动人物，角色移动不算机位移动；OTS 与正脸不是词面冲突，要靠实际主体身份判断。语义几何自洽由 G2/G3 独立 AI 审计（`core/quality/prompt-self-audit.md`），脚本不按关键词判可见性。

## 0. What this skill produces, and how it is organised

**Camera work is not a list of movement verbs (PUSH / TRACK / ARC). It is the design of what the audience actually sees.** The director first decides what the viewer should see and feel at this moment and why now; framing, physical viewpoint, perspective, focal character, focus, foreground and camera movement are how that intent is realised. The choreography is designed in the same pass (`dance-choreography` §第二阶段): the movement can change so that the camera can read it, and the camera plan can change because of how the movement actually travels.

- 前置：导演构思（`task/art-direction.json`）已在场；机位视角一律以动作库 **I 章 25 类视角的物理定义**为准，E 章是纪律与映射，不是视角本体。
- 产物是 `storyboard.json` 的 **Shot Timeline**：镜头是导演单位，与 `dance-composition.json` 共用同一条时间轴；每个动作点的北京时间 = 机位响应的同一时间；每次运动必须有触发动作与落幅。
- **Segment 是生成窗口，Shot 是导演镜头，两者没有一一对应关系。** 一个生成段可以是一个连续长镜头，也可以是「全身 → 手部特写 → 回到人物」，还可以是局部动作遮挡后切到面部揭示；一个镜头也可以跨过生成边界（后一段首镜头用 `continued_from` 指回前一段末镜头，两边机位设计是同一套）。是否切镜、何时切镜由导演决定；镜头数量、运动次数、景别种类都不是质量指标。
- 场景要素（天体、天气、地面、光向）默认随参考图风格与歌词/歌词分析；用户要求放开创作时按用户意图执行，只须在 `source` 里注明依据类型。文件名、项目标题、上一轮摘要不算依据，但也不构成创作限制。
- 写完 `storyboard.json` 才允许编译提示词；缺这份产物，阶段门禁（`python scripts/h3av.py check`）按产物合同直接报 `E_ARTIFACT_MISSING`。

Each **shot** is designed once, in three judgments, then compiled verbatim into the prompt:

| Judgment | Question | Written as |
|---|---|---|
| Viewing purpose | What new information or feeling must this shot deliver, and why must it exist now? | `visual_goal` + `necessity` (one sentence; "makes it more cinematic" is not a reason) |
| Visual realisation | What framing, physical viewpoint, perspective, focal character, focus, foreground and movement let the viewer see it? | `size` / `subject` / `composition` / `camera` block / `focus` / `foreground` |
| Time and editing | When does it begin, when does it reach its visual accent, how does it leave, and how does it relate to the next shot? | `start` / `end` / `cut_reason_in` / `cut_reason_out` / `handoff_point` |

Not every shot needs every change. One continuous take, a locked camera and an unmoving focus are all mature directing choices when they are the reason for the shot.

## 0B. The shot-language system

Every shot is designed through these dimensions; each answers a directing question, and a shot may use only the ones it needs.

| Dimension | The director's question |
|---|---|
| Shot size | Does the viewer need the whole body or one part right now? |
| Composition | Where does the performer sit in the frame, and in what relation to the space? |
| Physical viewpoint | From where does a real camera watch her? |
| Perspective | How is the distance between her and the environment expressed? |
| Focal character | Is the emphasis on spatial depth or on compressing the space? |
| Focus | Where should the eye go first, and how does attention travel after that? |
| Foreground | Can sleeve, hair, body or a space element create occlusion and layering? |
| Camera movement | Why move now, and along what path? |
| Cut | Why leave this image for the next one? |
| Point of view | Objective, subjective, or shifting between them? |

**多人/双人关系与视点**：需要判断关系线、三角形机位、越轴补偿、视觉分句、切点或声音桥时，读 `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md`，术语查 `GLOSSARY.md`；舞者空间基线读 `DANCE-SPACE.md`。这些是可选语法，不是必须凑齐的机位数量；舞蹈可以有意打破轴线，但必须让观众读得出空间翻转。

## 0C. 舞蹈视觉覆盖与局部特写

镜头覆盖不是“全身 + 几个特写”的配额，而是导演对“观众此刻该看身体的哪一部分、为什么”的设计。可用五种覆盖：

| 覆盖 | 看什么 | 使用条件 |
|---|---|---|
| A. 全身动作覆盖 | 完整动作链、脚步、重心、空间位移、旋转与舞蹈整体性 | 观众理解舞蹈的基本参照；Hero、连续旋转、跳跃等需要完整身体信息时不得被不合适的特写遮掉 |
| B. 面部特写 | 眼神、眨眼、垂眸、回望、微笑收回、抬颏 | 必须与当下表演事件关联，不是无事件的美貌镜头 |
| C. 手部局部特写 | 腕部转动、指尖展开、手掌翻转、拂袖、手臂经过面部 | 抓住真正正在发生的手部动作 |
| D. 腰胯与躯干特写 | 腰部波浪、肩胯分离、侧腰延展、躯干扭转、曲线控制 | 让观众看见发力与身体关系，不只是构图变化 |
| E. 腿脚与服装细节 | 脚尖点地、交叉步、重心落地、裙摆甩动、衣袖与头发惯性 | 与动作或音乐重音有真实对应 |

- **全身镜头确保动作主体可读；局部特写抓住真正正在发生的身体事件；特写结束后要有合理的重新建立全身关系的方式。** 不必每个镜头都覆盖所有部位，导演按当前动作与音乐决定。
- **局部特写不等于 insert。** 如果特写正在展示舞蹈动作（腕部旋转、指尖展开、脚尖点地），它仍然是 `shot_type=dance`，并对应真实的 `motion_refs`；只有饰品、环境、道具的独立展示才使用真正的 `insert`。不能把局部特写写成不需要舞蹈动作的空镜。
- 镜头切换到局部时，不能丢失动作方向、速度、支撑与身体状态；局部镜头不能让人物突然换位、换手或重新开始动作。

**Three transition systems are not the same thing.** A choreographic transition is how one movement develops into the next phrase (`dance-composition.json`). A shot / editorial transition is how the camera changes what is observed — framing, focus, visual information (this file). A segment handoff is how two independently generated videos keep body state and direction (`creative_decisions.json`). A cut that re-reveals the performer from her right hand, up the arm, to her shoulder and profile is an editorial design; it is not the same claim as "her hand is at the sternum in both segments".

**E-chapter timing is causal, not simultaneous.** Real 1:1 synchronisation means the body and the camera share one time axis with an explicit cause: the camera may prepare early, respond in sync, follow late, or deliberately lock. For an accent at 6.0 s: reframe from 5.0 s, finish the pre-position by 5.7 s, let the movement peak at 6.0 s, then recover together. That is still one synchronised timeline — not a push-in added after the movement ends.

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

Read the shot back and answer these design questions:

0. **Why does this shot exist?** Could the previous shot have continued? Why a close-up here, why this viewpoint, why lock the camera here, why must this image wait until the movement releases before cutting? If the only answer is "more variety" or "more cinematic", the directing is not finished yet. A shot that continues the previous one across a generation boundary (`continued_from`) must carry the same camera design as that earlier shot.
1. What was this shot for — did the readable event land?
2. Does every movement have a trigger from her body or the beat?
3. Does the placement match what had to be readable? **Camera Feasibility (P1)**: check the geometric triangle of subject path, camera position, camera facing and framing. A camera "behind her right shoulder" cannot also show her face finding the lens at the same moment - if the action requires front-facing eyes, the camera must be in front (slightly off-axis) or the shot must cut. `tools/final_format.py` reports `E_CAMERA_VIEWPOINT_CONFLICT` for the decidable subset (behind-shoulder + lens-eye); off-axis geometry that still works is an AI review decision. Resolve contradictions before delivery, never by adding more description on top.
4. Does the end framing settle before the hand-off?
5. Is anything unreadable because of foreshortening, occlusion or an extreme angle?
6. Is the whole block written in relations, with no measurements?
7. Is the locked-off choice a deliberate observation position (stated reason) rather than the default for every segment? A batch in which most segments are `fully locked` is a **review signal**, not a scoring penalty — the independent reviewer decides whether the camera design serves the work. Camera description must state an observation stance or a motivated move, not only a placement. `tools/final_format.py` no longer implements `W_CAMERA_LOCKED_RATIO` or `W_CAMERA_NO_MOTIVE`; these are director/reviewer judgments, not machine warnings (see `dance-quality-system/evaluation/compliance-gates.md`).
8. **Does the coverage show a real body event?** If this is a close-up, what exactly is the hand/foot/waist/face doing, and does the shot preserve direction, speed, support and body state? If this is full body, what action or spatial relation does it establish? Does the cut back to full body re-establish the dancer's position instead of resetting her?

A "no" is a design revision, not a score deduction.

跨路线矛盾审计：机位承诺（视角、光向、遮挡、空间尺度）与 `references/contradiction-audit.md` 的审计项对齐；同一镜头内相互冲突的机位或光向，交付前按该文档逐条消解。

## DICI 能力接口

`creative.camera_design` · 输入 `scene_plan` / `choreography` · 输出 `camera_plan` · 不拥有表演、资产生成、模型运行时选择。导演按能力请求调用；摄影机设计只写物理观察位置、运动和剪辑关系，不写节点、模板或 `first_frame` 槽位。

