# 共享影视摄影与剪辑 — viewpoint-and-coverage

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 先读核心入口及适用条款；旧版全文覆盖仅适用 v1。


# Skill: Cinematography and Editing Direction (摄影与剪辑指导)

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../../../REVIEW_POLICY.md)。

> **导演主权 + 提示词 Integrity Rev.1**：主窗口写作必须完整落实导演设计的机位设计、不得压缩或替换，禁止交子代理代写（主权制度 `core/quality/director-sovereignty.md`）。机位可见性与空间自洽的权威规范见 `core/quality/h3-prompt-integrity.md` §3.1–3.3（本文件是摄影设计权威，不复制规范正文）。本模块特有检查：每个 Shot 的机位物理位置、前景/背景主体、可见身体部位与构图是否相容；Camera Track 与 Character Track 分开——锁定机位可观察移动人物，角色移动不算机位移动；OTS 与正脸不是词面冲突，要靠实际主体身份判断。语义取舍由导演对照实际镜头决定。

## 0. What this skill produces, and how it is organised

**Camera work is not a list of movement verbs (PUSH / TRACK / ARC). It is the design of what the audience actually sees.** The director first decides what the viewer should see and feel at this moment and why now; framing, physical viewpoint, perspective, focal character, focus, foreground and camera movement are how that intent is realised. The choreography is designed in the same pass (`dance-choreography` §第二阶段): the movement can change so that the camera can read it, and the camera plan can change because of how the movement actually travels.

- 前置：导演构思（`task/director-manuscript.md`）已在场；机位视角一律以动作库 **I 章 25 类视角的物理定义**为准，E 章是纪律与映射，不是视角本体。
- 产物写入 `task/director-manuscript.md` 的镜头设计与提示词；`task/storyboard.json`（`storyboard/v2`）只保留 **Shot Timeline** 最小执行字段（镜头是导演单位，与导演设计的动作共用同一条时间轴）；每个动作点的北京时间 = 机位响应的同一时间；每次运动必须有触发动作与落幅。
- **Segment 是生成窗口，Shot 是导演镜头，两者没有一一对应关系。** 一个生成段可以是一个连续长镜头，也可以是「全身 → 手部特写 → 回到人物」，还可以是局部动作遮挡后切到面部揭示；一个镜头也可以跨过生成边界（后一段首镜头用 `continued_from` 指回前一段末镜头，两边机位设计是同一套）。是否切镜、何时切镜由导演决定；镜头数量、运动次数、景别种类都不是质量指标。
- 场景要素（天体、天气、地面、光向）默认随参考图风格与歌词/歌词分析；用户要求放开创作时按用户意图执行，只须在 `source` 里注明依据类型。文件名、项目标题、上一轮摘要不算依据，但也不构成创作限制。
- 先把最小镜头执行时间轴落到 `task/storyboard.json`（`storyboard/v2`：镜头起止、生成单元、真实承接），再由 AI 依据 `task/director-manuscript.md` 与执行时间轴直接写正式提示词；`storyboard.json` 不编译或改写艺术设计。缺这份执行时间轴时，阶段门禁（`python scripts/h3av.py check`）按产物合同报 `E_ARTIFACT_MISSING`。

Each **shot** is designed once, in three judgments, then written directly and faithfully into the prompt by the AI (not compiled from an art JSON):

| Judgment | Question | Written as |
|---|---|---|
| Viewing purpose | What new information or feeling must this shot deliver, and why must it exist now? | Director manuscript: `visual_goal` + `necessity` (one sentence; "makes it more cinematic" is not a reason) |
| Visual realisation | What framing, physical viewpoint, perspective, focal character, focus, foreground and movement let the viewer see it? | Director manuscript + prompt: `size` / `subject` / `composition` / `camera` / `focus` / `foreground` |
| Time and editing | When does it begin, when does it reach its visual accent, how does it leave, and how does it relate to the next shot? | Execution timeline: `start` / `end` / `transition_kind`；入出态与剪辑设计写在导演母稿与提示词 |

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
| A. 全身动作覆盖 | 完整动作链、脚步、重心、空间位移、旋转与舞蹈整体性 | 观众理解舞蹈的常用参照；Hero、连续旋转或跳跃需要完整身体可读，但导演可有意用局部或遮挡切走部分信息，只要观看意图成立 |
| B. 面部特写 | 眼神、眨眼、垂眸、回望、微笑收回、抬颏 | 通常与当下表演或观看目的关联；有意拍无事件的面部或氛围也可成立，只要服务导演选择 |
| C. 手部局部特写 | 腕部转动、指尖展开、手掌翻转、拂袖、手臂经过面部 | 可展示正在发生的手部动作，也可用于有明确意图的局部美学或空镜 |
| D. 腰胯与躯干特写 | 腰部波浪、肩胯分离、侧腰延展、躯干扭转、曲线控制 | 可让观众看见发力与身体关系，也可仅作构图或氛围选择 |
| E. 腿脚与服装细节 | 脚尖点地、交叉步、重心落地、裙摆甩动、衣袖与头发惯性 | 可与动作或音乐事件对应，也可有意脱拍或作静态观察 |

- **全身镜头与局部特写都是导演选择**：全身可确保动作主体可读，局部特写可抓住某一刻的身体事件，也可有意切走信息；不必每个镜头都覆盖所有部位，也不要求特写结束后重新建立全身关系。
- **局部特写可以是舞蹈动作，也可以是 insert。** 如果特写展示舞蹈动作（腕部旋转、指尖展开、脚尖点地），它仍可对应 `shot_type=dance` 和 `motion_refs`；如果是饰品、环境或道具的独立展示，则使用 `insert`。空镜、定格或有意的局部美学镜头也可以成立。
- 镜头切换到局部时，若导演意图是保持动作连续，就写清动作方向、速度、支撑与身体状态，避免人物突然换位、换手或重新开始；若导演有意跳切、断章或重新开始，也可以成立并写清观看关系。
- **景别由“此刻必须读到的身体部位”决定**：当脚步、落地、蹲起、跳跃、旋转或地面位移是当前主信息时，通常先设计能看到头顶到脚底和地面接触线的全身/全景镜头；只有腰胯以上表演成为主信息，或导演有意只拍局部时，才用中近景。构图锚点用正向内容写清（地面接触线、脚底到画面下沿的余量、手在胸前结束），不靠否定句保底。全身不是默认画质上限，局部也不必每镜回到全身；面部特写只在眼神/表情/口型/身份是主信息时优先脸部像素，不能压过舞蹈的身体机制。需要主体近距、选择性人体构图、摄影机围绕舞者编舞与动态构图时，按需读[舞蹈摄影机编舞、主体近距与动态构图](../../../references/film-directing-knowledge/CHOREOCINEMATOGRAPHY.md)。
- **切镜是否需要可见变化由导演决定**：若希望观众读成新镜头，可让后一镜在景别、摄影角度、主体关系、前景或新空间信息上发生明确变化；若要有意同景别重复、匹配切、情绪压迫或保持同一观看关系，也可以成立，或设计为一个连续镜头。切镜后是否保留动作方向、支撑脚、屏幕左右归属，按导演意图写清；不默认用重设姿势提示切镜。

**Three transition systems are not the same thing.** A choreographic transition is how one movement develops into the next phrase (design written in `task/director-manuscript.md`; `storyboard/v2` `motion_refs` references the agreed motion library IDs). A shot / editorial transition is how the camera changes what is observed — framing, focus, visual information (this file). A physical segment boundary between independently generated videos is either a real seamless one-take mechanism (wired same-Job windowing / Tela extend_from / ComfyUI AddGuide) or a standard film transition (hard cut with size/angle contrast, local detail close-up opening, eyeline match, match cut on action, foreground occlusion, whip pan, downbeat cut, sound bridge); the next Job establishes its own first frame and is not asked to keep exact body state, support foot, momentum or direction from text or a soft reference. A cut that re-reveals the performer from her right hand, up the arm, to her shoulder and profile is an editorial design; it is not the same claim as "her hand is at the sternum in both segments".

**E-chapter timing is causal, not simultaneous.** Real 1:1 synchronisation means the body and the camera share one time axis with an explicit cause: the camera may prepare early, respond in sync, follow late, or deliberately lock. For an accent at 6.0 s: reframe from 5.0 s, finish the pre-position by 5.7 s, let the movement peak at 6.0 s, then recover together. That is still one synchronised timeline — not a push-in added after the movement ends.

## 1. RELATION FIRST — physical geometry carries; numbers are auxiliary anchors

H3 reads spatial relations, not stand-alone measurements. Write height, distance and path as relations; write optics as framing. Focal length, angle or distance numbers may appear only as auxiliary style anchors, must accompany an independently executable physical relation, and must stay consistent with it; never let a number replace or contradict the physical relation.

| Dimension | Design language | Avoid |
|---|---|---|
| Support | tripod-locked / handheld / gimbal-follow / slider / dolly | — |
| Side | in front / behind the shoulder / outside the arc / rear three-quarter / true side | — |
| Height | floor level / knee height / waist height / chest height / eye line / directly above | "1.5 m above the floor" as the only description |
| Framing | extreme close / close / medium / full body / wide | "2.6 m away" as the only description |
| Optics | wide / normal / long lens | "35 mm" as the only description |
| Path | lateral truck / short arc at her outside / rise with the body / shoulder pass | "moved 3 m" as the only description |
| Trigger | foot lands / arm opens / body sinks / turn begins / phrase event | — |
| Process | fast follow / slow approach / descending in sync with the body | — |
| End framing | face close-up / full body / rear three-quarter | — |

A stand-alone degree, centimetre, metre or millimetre value must not replace physical relation. If a director intentionally uses a focal length, angle or distance number as an auxiliary style anchor, keep the physical relation independently executable and consistent with it; explicit and consistent director parameters are not defects merely for being numeric. Time codes, beat numbers and phrase positions stay exact — those are the clock, not camera physics.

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

Both methods keep the device out of frame, keep the face recognisable at extreme angles where the face is meant to be seen, and tie camera movement to an intended trigger (dancer action, music event, spatial reveal, or a deliberate camera-only motivation).

## 2. Placement baseline

The viewpoint comes from a real camera at a physically plausible position in the shared environment. Support equipment stays outside the frame. Perspective follows actual location, height, orientation and framing; it is not simulated by crop, rotation, warp or digital zoom.



## MV 摄影：观看关系写在 `camera` 字段

整片 MV 摄影规则见 [mv-directing.md](../../../core/quality/mv-directing.md) §4；写入导演母稿的镜头设计并直接写成提示词，`storyboard/v2` 只保留镜头起止、生成单元、真实承接与 `motion_refs` 等最小执行字段，不另建摄影表：

- **物理观察位置**：承载、相对人物的方位、高度、距离、朝向，以及人物与环境/前景的空间关系；物理关系必须能独立执行。焦距/角度/距离数字只能作辅助风格锚点，且须与物理关系一致，不替代或矛盾。
- **运动与视差**：见[轨迹 §5A](trajectory-and-review.md)，先分开人物与相机的世界运动，再判断画面中谁移动。
- **构图与光轴**：谁在画内、遮挡与视线、视觉中心与第二阅读点。保持场景坐标与[光色基准](../../../references/physical-camera-and-movement.md#光色连续性与曝光漂移)。
- **摄影与表演共同设计**：先定这个乐句让观众以什么距离/关系看，再写机位与运动；固定机位也要有成立的位置与观看目的。
- **触发**：运动由动作相位、接触、视线、空间揭示或音乐事件启动，落幅服务下一个观看状态；不按时间表自动推进。

## 跨业务适用边界（现行）

本文舞蹈例子保留作为技法案例；短剧/动作迁移同样使用物理机位、视线、景别、构图、运动触发与剪辑知识。短剧输出到 drama-plan 的 Scene/Shot/camera/composition，不要求 storyboard 或编舞文件。动作迁移保持源动作与当前授权。世界空间与画面左右分开，固定摄影仍需位置、构图、叙事理由；不能以镜头变化重置身体支撑和道具。无固定运镜/景别配额。

## 参考构图与目标裁切

先核对参考图能提供多少身体、服装和环境信息。比原图更远会暴露未给出的细节，先确认允许补全或补充素材。比全身参考更近时，写清画面下沿切到哪里、必须看见的手势与应留在画外的部位。例：腰部以上入画，双手停在胸前，膝盖和鞋留在画外。单写景别名或主体百分比可能仍被参考图带回全身。

连续动作优先保持空间和身体连续。跨全身与近景时明确是有意切镜还是连续推近，给出剪辑动机、动作接点或摄影机路径。跨度过大且无可靠过渡时考虑拆 Job 或派生构图参考。允许有动机的突切、固定机位、长镜头和自由景别变化。

## 动作式定场
来人推门侧身绕过桌角，把钥匙搁向窗边却碰到陌生茶杯。跟随手部停住再让观众看清杯沿，入口、家具、窗与异常事件随动作建立。若空间关系本身是悬念，可以先给全景或延后揭示。跨切点记录接触瞬间和运动方向，剪辑时按实拍相位选择。

## 单幅画面的视觉实现

正式关键帧和动作时刻静帧不是把视频提示词机械转成静态句，也不是“海报”：每张正式资产的生图提示词仍由视觉导演独立设计一次静帧画面，并同时服务后续 H3 动态演出。

- **三层画面意图**：① 事实一致性（人物/服装/场景/姿态/道具/空间关系与连续性）；② 摄影构图（视觉中心与层级、前中后景与遮挡、视线、负空间、几何关系、光影层次）；③ 电影叙事（与前后镜/剪辑的关系、视觉母题、情绪变化、尺度递进、高潮位置）。导演可把三层写进 Shot 的可选 `still_design`，写正式关键帧/多格分镜生图提示词时直接读取该设计及全片视觉母题与前后镜信息；未填写时由视觉导演据导演计划、相邻镜头与参考图自行推导。三层只是思考与传递结构，不要求输出层名，缺失不阻塞，脚本不判断审美。

- **视觉层级**：先写观众第一眼读到什么（主视觉焦点），再写第二阅读点与背景；主体轮廓必须可读，不被前景杂物、特效或多余人物破坏。允许留白，不把所有元素堆满。
- **前中后景与纵深**：明确前景遮挡/尺度参照物（建筑残骸、栏杆、雨幕、衣角、残骸剪影）、中景主体与接触关系、远景环境/天空/巨物；各自承担视觉引导，不写“背景城市”这类无功能的背景。
- **尺度参照**：机甲/巨物/特效以人类、门窗、车辆、建筑、家具等可比较对象写大小关系，避免只写“巨大”。物理高度比与画面占比分开写，画面占比不得反推物理尺寸。
- **光影预算**：说明主光方向/色温、辅光与轮廓光、暗部是否保留结构；特效只照亮附近装甲/衣料/水汽，不能无依据把整体暗部照亮。场景母图已有光照时不擅自改成另一时间/天气。
- **特效分层**：写清发源体、介质、遮挡层、接触点、飞散/衰减与照明响应；区分前景过曝粒子、中景主体特效与远景环境光。不要用形容词替代物理来源。
- **连续性锚点**：每镜写清身份锚点（每次仍传原始权威）、动态锚点（当前姿态/装备状态/战损/接触/世界位置）、上一镜遗留（`Carries`）与新增（`New`）、镜尾交接（`Handoff`）；允许授权的变化，不静默修复战损或换手。
- **服务动态**：静帧是后续视频动作的有效起点/中间态，不是漂亮终点。动作时刻要写清支点、握持、武器指向、接触点、双方间距与受力趋势；若导演定义了 HERO 镜头，应有其服务意图的视觉重点，但不等于动作峰值，也不强制宫格。
- **高速动作关键状态**：复杂高速动作由导演按控制收益选择必要节点（数量不限；不要求填满九格，单张动作宫格最多九格，超过九个节点由 `pack` 按 Scene 时钟顺序拆成多张 `action-<job>-shotNN-01.png`、`-02.png`…）：例如起势、突进、接触、冲击反馈、借力脱离、换位落点、重新锁定、移动施法/释放、假性结束等；简单动作不增加额外生图成本。每张静帧同时回答"动作是什么"与"此刻为什么这样拍"——机位/景别/透视与身体动量的关系、画面第一阅读点；高速瞬间用身体前倾、支撑、衣料/头发惯性、碎屑方向和前景/背景视差线索表达运动方向，不靠速度线；Moving Hero 可以使用动态构图的倾斜/前景掠过，但脸、接触点或剪影必须可读，不能变成无焦点的糊片。
- **参考权责与继承**：每张动作静帧仍传原始人物/场景权威；上游动作静帧只继承 `depends_on.inherit` 声明的维度（`pose/blocking/equipment/damage/environment/camera`），不复制其构图、机位、背景、光照或风格。复杂镜头按导演选择单张关键状态图或纯图宫格，作为正式软参考传入 H3，不自动升格为首尾帧；由 H3 时间轴提示词控制动作顺序与摄影切换。
- **文字与排版**：纯图，无边框、无编号、无字幕、无说明文字；生成后从候选里显式选图（`render` 多候选必须 `--select N`，已有候选可用 `render-all --select STEM=N --resume` 改选，不重跑）。
