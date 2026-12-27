---
name: storyboard-lineart
description: Produce unified professional cinematic storyboard line art for original and remake projects. Use director shot timelines for original work and verified source-video frames for remakes, with a shared 960x540 review format; formal line art is also the default per-shot storyboard and body-pose soft-reference control for H3 video generation, never an identity, costume, footwear or style authority.
---

# 统一专业影视分镜线稿

## 定位

本 Skill 是导演镜头计划的**专业分镜线稿转译、审核与镜头控制参考层**，不是独立导演，也不是现有静帧预演（hero still）的替代品。

所有项目使用同一套专业电影分镜线稿规范：

- 原创：根据导演 Shot Timeline 绘制线稿。
- 翻拍：从原视频抽取真实帧，再转换为统一风格线稿。
- 两种模式进入同一套只读无限画布审核。

最终原则：**原创画线稿，翻拍抽真实帧再转线稿；两种模式统一审阅。正式线稿在 H3 中固定作为“分镜与静态身体姿势参考”（storyboard and body-pose reference only）进入视频生成；它只提供构图、机位、调度与单帧身体姿势，不提供身份、服装、鞋履、场景、材质、灯光或道具权威，线稿画风不进入成片。**

正式绘制提示词见 [references/prompt.md](references/prompt.md)。

## 四项独立资产

| 资产 | 用途 | 权威 |
|---|---|---|
| 短剧 `task/drama/drama-plan.json`、舞蹈/MV `task/storyboard.json` | 正式导演镜头计划：Shot、时间、动作、机位、剪辑 | 导演计划唯一权威 |
| `source-frames/` | 翻拍原片真实抽帧，保留原始分辨率 | 翻拍摄影事实证据 |
| `storyboard-lineart/` | 统一专业分镜线稿 | 审核表达；在 H3 中固定作为分镜与静态身体姿势软参考，不替代原始帧或身份/服装/鞋履权威 |
| `task/storyboard-preview.json` | 已登记的线稿与 Shot 绑定，按 Shot 回查母稿时间码和翻拍依据 | 检索与对账索引 |

原始抽帧必须保留；线稿只是原始抽帧或导演设计的可视化表达，不能替代原始帧，也不能覆盖导演计划。

## H3 镜头控制绑定

正式分镜线稿生成后，视频工程默认把每张线稿按 Shot 绑定到对应 Job 的 `reference-map.json`，角色为 `camera_composition`（`authority_dimensions`: `camera_composition`、`staging_blocking`）：

- 只约束：摄影机位置/高度/距离、镜头透视、景别、人物站位/前后层次、前景遮挡、该镜单帧身体姿势/重心。
- 不约束且必须 `forbid`：黑白铅笔/墨线画风、纸张底色、分格框、标注文字、运动箭头；人物身份/脸部、发型、服装、鞋履、场景材质、灯光、道具外观；线稿的静态姿势不等于动作时间、速度、表情或道具状态，动作过程以提示词时间轴与导演设计为准。
- 绑定资产用 `h3av assets add P --file <线稿> --kind storyboard_lineart --id LINEART-<ShotID>` 登记；`source` 与 manifest 路径一致，`effective_scope` 写明对应 Job，不默认继承到下一 Job。
- `reference-map.json` 继续登记 `role: camera_composition`、`authority_dimensions: [camera_composition, staging_blocking]`；这是资产登记分类，不代表提示词只能说 camera/staging。提示词层必须使用下节固定的 `storyboard and body-pose reference only` 写法。线稿仍不得登记为 `pose_structure`、不得进入 `pose_reference_shots`，也不占用首尾帧或原生 pins；它不是硬姿态控制。
- 提示词必须逐个 Shot 引用对应线稿 Picture，并按下一节固定英文模板写清“分镜与静态身体姿势参考”的权限和冲突覆盖；不得只写泛泛的“参考线稿构图”或自拟简称。
- 每张线稿占一个普通 Picture 槽，受工作流参考槽上限约束（Tela 当前 8 槽）。槽位不足时优先保留镜头线稿，在导演设计层合并或移除次要道具图，并用文字外观补足；不得静默丢线稿，也不得为迁就旧槽位方案删掉承接上一段的运行时参考。
- 线稿是分镜预演的正式默认资产：按 Shot 进入 `storyboard-preview.json` 的 `asset_kind: storyboard_lineart` 回执（`shot_id`、`asset_id`、`image`、`sha256`、`content_fingerprint`）；它不是 `storyboard_keyframe`，不成为首尾帧或身份权威，不写 `keyframe_*` / `time_position` 字段。
- 只有用户或导演明确说明某镜不需要线稿控制时才可按镜豁免，并在工程决策中记录原因。

## H3 线稿提示词固定写法

线稿进入 H3 提示词时，固定称为 **`storyboard and body-pose reference only`（分镜与静态身体姿势参考）**；禁止只写 `CAMERA AND STAGING DIAGRAM`、`planning-only`、`camera_composition reference` 或其它自拟简称来替代完整权限声明。每次使用线稿的 Job 必须写齐第 1–4 块；发生线稿与权威参考冲突时还必须写第 5 块。只替换 `<Picture N>`、`<Picture X>`、`[Shot N]` 与实际冲突维度，不得删减权限边界：

1. `subject_definitions` 固定块（保留英文原句）：

   ```text
   <Picture N> is a black-and-white storyboard and body-pose reference only: use it ONLY for framing, camera position, subject placement, blocking and body pose. <Picture N> is not an authority for identity, face, hair, costume, fabric, colors, footwear, scene, materials or lighting.
   ```

2. 映射句：
   - 单图单镜：`It maps to [Shot 1] only.`
   - 多格/多镜：`Read its panels from left to right and top to bottom; it maps to [Shot 1] and [Shot 2].`

3. `retention_analysis` 固定块：

   ```text
   The storyboard and body-pose reference is a soft reference for framing, viewpoint, subject placement, blocking and body pose only, never for identity, costume, footwear, props or scene. Do not inherit its black-and-white pencil or ink drawing style, paper texture, panel borders, arrows, numbers, annotations, hair, face, body identity, costume, scene materials or lighting.
   ```

4. 每个 `[Shot N]` 的固定引用句，必须紧跟在该 Shot 的时间锚点与首个动作句之前：

   ```text
   <Picture N> is the storyboard and pose reference for this shot only, for framing and body pose only, never for shoes or costume.
   ```

5. 线稿与权威参考冲突时的固定覆盖句（以鞋履为例，其它维度按同样句式替换）：

   ```text
   Footwear comes exclusively from <Picture X>: [从权威参考逐项写清正向外观]. Ignore the [线稿中的错误画法] drawn in <Picture N>; never render [错误替代项].
   ```

   该覆盖句放入 `subject_definitions` 后，必须在每个受影响的 `[Shot N]` 动作句后重复一次正向权威细节（如 `[权威鞋型] stays exactly as in <Picture X> through the whole shot.`），不能只写一次泛泛的“以图1为准”。不得把线稿中的错误鞋履、服装、身体细节或道具继续当作可选风格保留。

- 线稿画错服装、鞋履或身体细节时，先用上述提示词覆盖做短测验证，再决定是否返修线稿；不要先重画线稿。项目无其它约定时，短测采用保持原参考槽与 seed 的 0.8MP、前 5 秒；有效后再逐段由 AI 亲自改写并推广，不用脚本批量替换提示词。
- 一句话检查：读者能否从 `subject_definitions`、`retention_analysis` 和每个 `[Shot N]` 三处都看出——线稿只给分镜构图和身体姿势，身份/鞋服/场景归其它权威，且冲突项已被逐镜覆盖。

## 默认规格

正式分镜线稿默认 **960×540（16:9）**，不按全高清制作。

| 用途 | 分辨率 |
|---|---|
| 快速草图 | 640×360 |
| 正式分镜审核（默认） | 960×540 |
| 复杂多人、动作细节 | 1280×720 |
| 翻拍原始抽帧 | 保留原始视频分辨率 |
| 最终视频 | 沿用原项目输出规格 |

- 默认 960×540；复杂多人或动作细节才单镜升档到 1280×720。
- 不进行超分辨率，不生成 2K、4K 分镜。
- 多格分镜按单格尺寸控制，不把整张拼版无限放大。
- 翻拍抽帧先保留原始分辨率，转换后的线稿统一输出 960×540。
- 线条清晰，人物轮廓和关节不能糊；背景只保留必要空间轮廓，不画复杂材质。

## 工作流程

1. **读取导演 Shot Timeline**：以导演母稿中的 Shot ID、时间码、动作、机位、景别、构图和剪辑为准，不新增计划外的镜头、人物、动作或道具。
2. **显式识别输入模式**：`ORIGINAL` 或 `REMAKE`，不得把原创构思和翻拍事实混为一谈。
3. **原创模式**：遵守 [本地绘图与读图权限](../../IMAGE_GEN.md)，按导演设计和参考资产使用 [绘制提示词](references/prompt.md) 绘制；不得自行重设计姿势、机位或场景。
4. **翻拍模式**：
   - 先完整分析连续视频，不以固定秒数抽帧了事。
   - 自动识别镜头切换点、动作起始、动作峰值、动作结束、摄影机运动变化、人物位置变化、构图变化。
   - 选择有代表性的原始帧，保留原始分辨率存入 `source-frames/`。
   - 将选中帧转换为 960×540 统一线稿；同一 Shot 可有多张线稿，但每张抽帧不自动成为新 Shot。
   - 运镜必须结合连续视频分析；单帧无法确认的运镜或动作轨迹标记待分析，不得猜测。
   - 不得直接把原片截图当最终分镜图，也不得让 AI 重新想象原片人物和动作。
5. **统一标注**：每格保留 Shot ID、时间码、景别、摄影机位置、运镜方向、动作说明和镜头持续时间；翻拍额外标记源视频时间码，原创标记导演计划时间码。标注简短，不遮挡主体。
6. **登记**：用 `LINEART-<shot_id>` 登记各镜正式线稿，拼版后从现有回执的 shots 查询绑定。翻拍源帧及时间码留在原有素材与导演计划中。
7. **只读审核**：在只读无限画布按音乐/剧情时间轴展示全部 Shot 和关键帧；审核只查看与反馈，不改原始帧和导演计划。

## 翻拍摄影事实保留要求

| 项目 | 要求 |
|---|---|
| 人物位置 | 保留原始位置 |
| 人物姿态 | 保留实际姿态 |
| 人物比例 | 保留画面中的原始比例 |
| 摄影机位 | 保留原始透视和角度 |
| 景别 | 保留原始景别 |
| 构图 | 保留原始构图 |
| 运镜 | 根据连续原视频分析并标注 |
| 背景 | 只绘制实际可见的空间关系 |
| 动作轨迹 | 根据连续抽帧分析 |
| 时间码 | 保留原视频准确时间 |

## 运镜标记

使用专业摄影符号：`PAN`、`TILT`、`DOLLY`、`TRACK`、`CRANE`、`ARC`、`ZOOM`。

- 翻拍模式必须由连续视频判定运镜，不能仅凭一张截图猜测。
- 原创模式标记导演计划中的运镜设计。
- 单帧无法确认的运动保持待分析，不写成确定事实。

## 禁止事项

- 不生成照片级图片、角色概念图或彩色概念艺术。
- 不改变原片人物姿势、构图或摄影机位。
- 不凭空增加道具、人物、动作或镜头。
- 不把不同时间的动作合并成一个画面，不画同一人物的多个分身。
- 不把单帧推测当作真实运镜。
- 不将线稿登记为人物身份、服装、鞋履、场景、道具或画风权威；进入 H3 时固定作为分镜与静态身体姿势软参考，必须按「H3 线稿提示词固定写法」声明权限、禁止继承线稿画风/标注/箭头并逐镜覆盖冲突项。
- 不混用原创设计和翻拍真实帧。
- 不使用超分辨率，不输出 2K/4K 分镜线稿。

## 与三层分镜产物的关系

- **第一层 专业分镜线稿（默认必需）**：本 Skill 的线稿是普通分镜审阅的正式默认产物；按 Shot 生成/登记后用 `h3av image --project P preview --source lineart --execute` 自动拼版、机器检查、登记 `task/storyboard-preview.json` 并生成只读画布，不等待人工确认，也不调用 Qwen/ComfyUI 写实静帧。
- **第二层 真实画面锚点（按需）**：原视频抽帧、身份/场景参考、真实首尾帧、动作时刻静帧与舞蹈 `keyframe_shots` 才走 `preview --source still --execute`；线稿不冒充 hero still、关键帧或首尾帧。
- **第三层 H3 视频输入（自动编译）**：导演按 Shot 将线稿声明到 `reference-map.json` 的 `camera_composition` 软参考槽，编译到实际 `<Picture N>` 后由提示词按「H3 线稿提示词固定写法」逐 Shot 声明为 `storyboard and body-pose reference only`，用 `storyboard.auto.picture_bindings` 对照编译槽位。编译记录不能证明已送入模型，实际请求另核对引擎执行证据。
- 人工审核只作反馈，不阻断默认绑定与自动推进；用户提出修改时只返修受影响的线稿与对应镜头绑定。

## 当前接入状态

本 Skill 已定义流程、规格、资产合同、镜头控制绑定规则与正式提示词；线稿文件生成由当前会话按本规范执行，工程侧用 `h3av assets add --kind storyboard_lineart --id LINEART-<ShotID>` 登记资产，`preview --source lineart --execute` 负责正式预演回执，`reference-map.json` / `h3av build` 负责编译到对应 Job 的 Picture 槽。当前项目中的 hero still 或既有静帧不能当作本 Skill 的线稿交付。