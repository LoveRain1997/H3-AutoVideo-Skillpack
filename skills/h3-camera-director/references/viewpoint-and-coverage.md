# 共享影视摄影与剪辑 — viewpoint-and-coverage

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 先读核心入口及适用条款；旧版全文覆盖仅适用 v1。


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



## 跨业务适用边界（现行）

本文舞蹈例子保留作为技法案例；短剧/动作迁移同样使用物理机位、视线、景别、构图、运动触发与剪辑知识。短剧输出到 drama-plan 的 Scene/Shot/camera/composition，不要求 storyboard 或编舞文件。动作迁移保持源动作与当前授权。世界空间与画面左右分开，固定摄影仍需位置、构图、叙事理由；不能以镜头变化重置身体支撑和道具。无固定运镜/景别配额。

## 参考构图与目标裁切

先核对参考图能提供多少身体、服装和环境信息。比原图更远会暴露未给出的细节，先确认允许补全或补充素材。比全身参考更近时，写清画面下沿切到哪里、必须看见的手势与应留在画外的部位。例：腰部以上入画，双手停在胸前，膝盖和鞋留在画外。单写景别名或主体百分比可能仍被参考图带回全身。

连续动作优先保持空间和身体连续。跨全身与近景时明确是有意切镜还是连续推近，给出剪辑动机、动作接点或摄影机路径。跨度过大且无可靠过渡时考虑拆 Job 或派生构图参考。允许有动机的突切、固定机位、长镜头和自由景别变化。

## 动作式定场
来人推门侧身绕过桌角，把钥匙搁向窗边却碰到陌生茶杯。跟随手部停住再让观众看清杯沿，入口、家具、窗与异常事件随动作建立。若空间关系本身是悬念，可以先给全景或延后揭示。跨切点记录接触瞬间和运动方向，剪辑时按实拍相位选择。
