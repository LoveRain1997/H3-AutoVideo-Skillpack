---
name: storyboard-lineart
description: Produce on-demand cinematic multi-panel director storyboards (neutral anatomical proxies with camera/blocking annotations) only when the director explicitly selects a lineart_keyframes sequence for an exceptional visual staging problem. Never draw every Shot by default, never generate costume/fashion plates, never merge with Opening Hero Keyframe or action previsualization, and never auto-enter H3 without an explicit reference-map binding; the storyboard is a composition, staging and camera-plan soft reference only.
---

# Cinematic Storyboard Lineart — 影视专业导演分镜规划图

`storyboard-lineart` 的产物不是单张姿势图，而是把一段复杂视频的导演设计转成可阅读的**多格连续专业导演分镜**：人物、分镜、运镜、时间与调度在同一张（或多张）有序 Panel 中成立。**普通镜头靠导演设计和提示词，复杂调度才考虑专业分镜，不为使用图片能力制造需求。**

## 四种机制（不得混淆或默认叠加）

| 机制 | 解决的问题 | 产物/入口 | 进入 H3 |
|---|---|---|---|
| H3 Direct Prompt | 普通动作、运镜、构图 | 不生成图片，直接写提示词 | 正常提示词 |
| Opening Hero Keyframe | 真实特殊开场画面 | 真实画面资产 | 按 `reference-authority` 显式登记；可原生首帧或软参考 |
| Cinematic Storyboard Lineart | 复杂镜头调度的静态规划 | 计划根级 `lineart_keyframes` | 仅显式绑定 `reference-map.json` 后作 `camera_composition` 软参考；不是首帧 |
| Action Previsualization | 复杂动作过程（关节、重心、接触、受力、状态） | `action_previsualization` | 按动作参考规则绑定；不负责完整摄影调度 |

线稿不是首帧，不提供角色外观；需要真实开场画面用 Opening Hero 或真实关键帧，不先生成白盒分镜再生成真实开场图。同一复杂打斗若分镜已能表达站位与动作状态就不重复；只有确实需要关节/接触的近距力学状态才补动作预演。

## 线稿使用原则：只用于复杂镜头调度

**开放场景**（不是逐项清单）：多人舞蹈队形/交错换位/前后景；双人舞身体互动；武打攻防与镜头跟随；群体调度；长镜头/复杂追逐的摄影路径；多镜头蒙太奇；复杂剧情多人位置/道具交互/视线遮挡；低高机位/环绕/极端透视等特殊摄影；其他文字难传达的特殊静态调度。普通单人宅舞、普通站立/行走/转身、普通近景/远景/推拉跟拍、普通表情/对白/场景背景不需要线稿；**不把所有舞蹈归为特殊调度，不把每次切镜变成线稿需求**。

导演先完成全片音乐/剧情/表演/摄影/剪辑与 Shot Timeline，再判断是否同时满足：**特殊性**（有普通镜头不具备的特殊调度）、**必要性**（仅文字与已有参考难表达，写 `why_text_insufficient`）、**收益性**（生成分镜能明显提高遵循度）。只有同时满足才在导演计划根级 `lineart_keyframes` 显式登记序列：写明 `id`、锚点 `shot_id`、`purpose`、`why_text_insufficient`、`subject`、`scene`、`panels[]`；无可复用资产且同一问题没有有效分镜；使用已授权本地图片引擎。不满足就不生成。

**明确禁止**：普通镜头画图；为增加视觉资料/展示工作量生成；每镜一张或每段固定数量；为覆盖率或按镜头数/时长计算；单张姿势图冒充多格分镜；用分镜替代 Opening Hero 或动作预演；生成服装设计稿、角色立绘、时装展示或装饰插画。**数量与窗口**：不设最低/最高数量或覆盖率，允许整部作品无分镜；一个多格分镜可解决多个相关问题；典型窗口 10–15 秒复杂调度但不是硬门槛，不固定六格/九格，面板由时间变化、剪辑点和调度节点决定，至少 2 个有序 Panel；内容过多按时间/Job 拆多个显式条目。

## 唯一触发入口：`lineart_keyframes`

写在现有导演计划根级，不新增平行系统：舞蹈/MV 在 `task/storyboard.json`，短剧在 `task/drama/drama-plan.json`，其他路线用各自计划文件同名根级字段。一个条目代表**同一 Job 内一个多格分镜序列**，所有 Panel 的 `shot_id` 必须存在于计划且与锚点同属一个 Job；跨 Job 拆多条。字段：
```json
{"id":"SB07A","shot_id":"SEG07-SH01","purpose":"具体导演控制问题","why_text_insufficient":"现有文字参考为何不足","subject":"人物A/B全身","scene":"场景","panels":[{"shot_id":"SEG07-SH01","time_start":0.0,"time_end":2.0,"shot_size":"medium full shot","camera_position":"物理机位、高度、朝向、与场景关系","camera_movement":{"type":"tracking","direction":"left to right","path":"摄影机路径","end_framing":"落幅构图"},"characters":[{"label":"A","position":"foreground left","orientation":"facing right","action":"steps forward"}],"blocking":"移动路线、遮挡、站位","action":"动作变化","continuity":"承接上一格/开场状态"}]}
```
- `id` 只允许 `[A-Za-z0-9_-]{1,48}`；资产 id 固定 `LINEART-<id>`；锚点 `shot_id` 等于 `panels[0].shot_id`，Panel 按 Shot 顺序严格递增，不跨 Job；Panel 时间按所属 Shot 本地时间轴校验（跨 Shot 可合法重置）。
- 同 Shot 相邻 Panel 不重叠/倒退；刻意留白/停顿/动作省略造成时间空洞时，在后一个 Panel 写 `time_gap_reason`，否则机器检查拒绝。同一人物跨格同 `label`，进出画可缺席但不得换号冒充。
- `purpose` 或 `why_text_insufficient` 空泛、无 `panels`、少于 2 个 Panel、引用不存在 Shot、时间越界、空洞无理由或跨 Job 均属设计错误，先修计划，不私自生成。没有该字段、空数组或省略 = 不需要分镜，`assets needs` 不报缺稿。

每个 Panel 必写：`time_start`/`time_end`（所属 Shot 本地秒或时间码，`0..Shot 时长` 且 `end>start`）；`shot_id`、`shot_size`；`camera_position`（物理位置、高度、方向、空间关系）；`camera_movement`（`static/dolly_in/dolly_out/pan/tilt/tracking/orbit/crane/other`、方向、路径、落幅）；`characters[]`（稳定编号 A/B/C、位置、朝向、动作）；`blocking`、`action`（路线、距离、遮挡、目标站位、动作变化）；`continuity`（可选 `time_gap_reason`）。`assets needs` 只做机械结构校验；镜头衔接、调度与语义由导演/评审复核。Panel 设计来自现有 Shot 时间轴、摄影、人物状态与动作设计，结构化 `panels[]` 是分镜图权威输入，图片只是视觉表达。

## 白盒分镜视觉规范

必须表达：多格连续分镜，每格有时间起止、Shot 编号、景别；中性人体代理，多人数量、稳定编号、站位、朝向、距离、前后层次、遮挡与接触，同人跨格不串位；景别、主体、焦点、前中后景与必要场景几何；物理机位、观察方向、运动路径与落幅，不同运动类型分别标明（不能全画成一条箭头）；每格姿态、动作、位置、构图随时间变化与承接；多人同时行动、交错、互动、进出画与朝向关系。

| 标注 | 含义 |
|---|---|
| 红色实线 / 红色箭头 | 摄影机运动路径 / 方向 |
| 蓝色箭头 | 人物移动路径 |
| 绿色标记 | 人物最终站位或目标位置 |
| 虚线 | 遮挡、视线或空间关系辅助线 |
| Shot 编号/时间 | 镜头顺序与时间点 |

摄影机运动区分 Dolly In/Out（物理前后）、Pan/Tilt（原位转动）、Tracking（跟随）、Orbit（环绕）、Crane（升降）、Static（固定）。图示颜色只用于导演分镜标注，不代表成片灯光/服装/场景颜色。

**必须排除**：服装款式/裙摆/袖口/褶皱/布料/鞋履/发型/面部美术/角色立绘/时装展示；装饰插画、成片级材质灯光色彩渲染（仅灰阶中性代理+规定标注色）；单张孤立姿势图、无时间/镜头编号/调度的漂亮小图、与 `panels[]` 不对应的额外格；生图模型自行添加镜头、人物、道具、服装、机位、动作；分镜标注色/线进入最终视频。

**规格**：默认 960×540（16:9），按项目画幅等比例适配；需要可读性时可更高，但不超分、不输出 2K/4K。一张至少 2 个有序 Panel，不固定格数，每格对应 `panels[]` 一条；复杂 Job 拆多个显式条目。翻拍保留源帧与时间码，只转换被选中的复杂调度序列。

## 工作流程

1. 导演完成全片设计与 Shot Timeline；识别真正复杂调度，判断 Direct Prompt / Opening Hero / 专业分镜 / 动作预演哪一种能解决；仅后者之一通过三性时写 `lineart_keyframes`。
2. `h3av assets needs P` 自动派生 `storyboard_lineart:<keyframe_id>`（资产 `LINEART-<id>`）。
3. 按条目读 `panels[]`、`purpose`、`why_text_insufficient`，按 [references/prompt.md](references/prompt.md) 写正式生图提示词（如 `task/assets-prompts/LINEART-<keyframe_id>.txt`）；逐格列时间、Shot、景别、机位、运镜、人物、调度、承接，不扩成服装稿或额外分镜。
4. `h3av assets produce P --requirement storyboard_lineart:<keyframe_id> --prompt-file <文件>`；复用 `gen_image` 本地引擎与项目画幅，不可用时保留阻塞，不调云端/远程 API/子代理绕过。
5. AI 看真实候选做艺术判断，选定后 `h3av assets fulfill P --requirement storyboard_lineart:<keyframe_id> --file <图> --approve`；登记 `assets/manifest.json` 与 `task/reference-map.json`（`camera_composition`），资产 id `LINEART-<id>`。多格分镜就是最终规划资产：不做二次拼版、总览板、展示产物或预览回执。用户不查看图片不阻塞推进。
6. 设计问题先改计划/`panels[]` 与提示词，只重做受影响条目并重新 fulfill；无意义图直接删除，不用补图掩盖空洞。

## H3 输入：显式选择才绑定

只有导演明确需要且已登记的分镜才写入 `task/reference-map.json`，角色 `camera_composition`、`authority_dimensions: [camera_composition, staging_blocking]`，限定对应 Job（`assets fulfill` 自动写入）；不自动绑到所有 Shot，不为每镜预留 Picture 槽。软参考只提供五类有限权责：**Camera**（机位、景别、透视、运镜方向与意图）、**Blocking**（站位、朝向、遮挡、空间调度）、**Composition**（跨格构图变化与焦点）、**Temporal layout**（镜头顺序、Panel 时间关系，不是硬时间轴）、**Continuity**（位置、动作与跨格承接）；不覆盖身份/脸部/发型、服装/鞋履、场景材质、灯光、道具外观或画风，不作首尾帧、`pose_structure` 或原生关键帧。

**固定声明（必须写齐，不得自拟简称）**：只有 `reference-map.json` 显式绑定的多格 Cinematic Storyboard Picture 才声明为 `cinematic multi-panel storyboard and camera-blocking reference only`。按实际 `<Picture N>` 号写：
1. `subject_definitions` 固定句：`<Picture N> is a cinematic multi-panel storyboard and camera-blocking reference only: use its panels in reading order ONLY for panel-to-panel spatial relationships, shot order and composition changes, camera position and camera movement direction/intent, blocking, and action/position continuity across panels. <Picture N> is not an authority for identity, face, hair, costume, fabric, colors, footwear, scene, materials or lighting. Do not inherit its black-and-white pencil or ink drawing style, paper texture, panel borders, panel numbers, arrows, annotations or annotation colors. Follow the timed shot text for actual shot boundaries, durations, camera execution and actions; never treat the panels as a hard cut list or frame-accurate timeline.`
2. 映射句：`It maps to [Shot 1] only.`；多格/多镜用 `Read its panels in reading order (left to right, top to bottom); it maps to [Shot 1] and [Shot 2].` 编号与实际图片顺序一致。
3. `retention_analysis` 固定块：`The cinematic multi-panel storyboard and camera-blocking reference is a soft reference for panel-to-panel spatial relationships, shot order and composition changes, camera position, camera movement direction and intent, blocking, and action/position continuity only, never for identity, costume, footwear, props or scene. Do not inherit its black-and-white pencil or ink drawing style, paper texture, panel borders, numbers, arrows, annotations or annotation colors, hair, face, body identity, costume, scene materials or lighting. Do not treat its panels as exact cut points or frame-accurate timecodes; the timed shot text controls actual shot boundaries, timing, camera execution and actions.`
4. 每个 `[Shot N]` 时间锚点后、动作句前固定写：`<Picture N> is the cinematic multi-panel storyboard and camera-blocking reference for this shot only: use the relevant panels for shot order, framing, staging, blocking, camera-movement intent and panel-to-panel continuity only, never for shoes, costume or identity.`
5. 线稿与身份/服装/鞋履/道具/场景权威冲突时，在 `subject_definitions` 写 `[Dimension] comes exclusively from <Picture X>: [正向权威描述]. Ignore the [线稿中的错误画法] drawn in <Picture N>; never render [错误替代项].`，并在每个受影响 `[Shot N]` 动作句后重复一次正向权威细节，不能只写泛泛“以图X为准”。

H3 正文仍按 Shot 时间轴写真实动作过程；读取宫格只取跨格空间关系、镜头顺序/构图变化、机位与运动方向/意图、调度与承接；不继承线稿画风/纸张/分格/边框/编号/箭头/注释/标注色。实际镜头边界、时间、运镜、动作与切镜由 timed text 执行，不宣称 H3 按宫格精确切镜或逐帧复现。运镜、调度与承接复用导演 `panels[]`/Shot 时间轴，不另写冲突设计；必须改变先改导演计划与 Panel 再重画线稿。除非用户要求线稿成片，否则声明最终介质（如 live-action cinematic footage）。官方依据：MiniMax H3 Full-Reference Mode Guide §2.2 允许 Picture 作 storyboard/shot-planning reference 并要求说明映射 Shot 与规划信息；§2.3 将 Video 用于源剪辑/运镜/节奏/时间结构；**官方没有承诺专门线稿识别保证**，遵循度须真实 H3 对照验证。

参考槽不足时优先保留真正绑定的分镜图，在导演设计层合并或移除次要道具图并用文字补足；不静默漏绑或因线稿删掉身份/场景权威图。当前接入走通用资产链：`tools/asset_requirements.py` 派生校验需求，`tools/gen_image.py` + `tools/asset_canvas.py` 投影画幅，`assets fulfill` 写 `asset_kind: storyboard_lineart` 与 `camera_composition` 软参考；无独立预览/拼版/批准印章/第二套台账。基础校验通过不等于模型消费、逐格执行或成片通过，实际成片仍按 [审核政策](../../REVIEW_POLICY.md) 验收。
