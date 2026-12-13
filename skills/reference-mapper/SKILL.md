---
name: reference-mapper
description: Assign an explicit authority scope to every user-supplied reference image before any prompt is written (identity / world / environment / pose / camera / style / prop / previous-frame). Use when the user provides multiple images for a dance or short-drama video; prevents an identity-only image from silently taking over the world or an environment reference being reduced to costume only.
---

# reference-mapper —— 参考图权责映射（强制，先于编舞/提示词）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> **导演主权 + 提示词 Integrity Rev.1**：主窗口写作必须继承导演设计的参考权责，不得压缩或替换，禁止交子代理代写（主权制度 `core/quality/director-sovereignty.md`）。权责维度总表见 `core/quality/h3-prompt-integrity.md` §3.4/§3.5，运行时参考帧声明见 §运行时参考帧（本文件下面的权威维度表与 §1.5 是本模块权威，不复制正文）。本模块特有检查：静态图与动态参考帧的维度权威不能互斥、服装文字与 Costume Reference 冲突、位置冲突、同一维度多槽争权。运行时参考帧（generated_video_frame）只占静态图没有的权威维度（姿态/手位/道具持有），声明时写清 `authority`、来源 Job 与 `capture.mode`，构建期预留槽位、运行期截图注入。语义冲突由 G2/G3 独立 AI 审计（`core/quality/prompt-self-audit.md`），脚本只查编号、槽位与依赖。

用户上传的每张图片必须先确定「它能证明什么、不能证明什么」，再写进 `task/reference-map.json`（构建读取的具体文件/槽位映射）。共享 Core 启用时，同一权责还要写进 `task/common/reference-registry.json` 的逐维声明；registry 是权责裁决层，map 是执行落点层，map 不得把 registry 的 `authoritative` 维度降级、换图或扩大范围。禁止把所有图片默认当成同一种参考。

## 0. 图片即事实：参考图是外观权威（默认规则，先于一切）

**用户指定为主参考的那张图，在其授权维度内就是视觉事实。** 提示词只声明「这张图对应谁、保留哪些维度」，**不再用文字重复描述图中人物的外观**——不写脸型、发型、发色、体型、身高、肤色、年龄感、服装细节。文字二次描述会与图片冲突，是生成结果偏离参考图的主要原因。

```text
subject_definitions:
<Picture 1> is the visual identity authority for LIU.
Preserve LIU's depicted appearance as shown.
Do not reinterpret or restate her visual features.

<Picture 2> is the visual identity authority for XIN.
Preserve XIN's depicted appearance as shown.
Do not reinterpret or restate the character's visual features.

<Picture 3> is the environment authority for this scene.
Preserve the depicted room and its spatial arrangement.
```

- **不取消角色锚定。** `Picture → character_id → Subject` 的映射仍必须准确、逐条写死；取消的只是没有必要的二次外观描写，以及可能与图片冲突的文字设定。
- **只在用户明确要求改动时描述改动**：要求换发型/换装/加装饰，就只写改动的那一项，并注明是基于哪张图改的；要求把 A 图人物的风格转到 B 图，就写清哪些维度转移、哪些仍归原图。
- **不许用文字改写图片的实际呈现**：图片里的人物如果存在未成年或幼态歧义，不能用 `child's build` 之类描述「改小」，也不能借此进入性化提示词——这类问题在角色资料与编译前检查里处理，处理不了就不编译。
- 机器只提示不复述：`tools/h3_rules/contracts.py` 在声明了身份权威之后又出现外观重述时报 `W_APPEARANCE_RESTATED` 供评审核对；用户明确要求外观变化时，在提示词里写一行 `APPEARANCE CHANGE` 声明即可解除该提示。

## 1. 角色枚举（对齐 schemas/reference-map.schema.json）

| 用户可见说法 | 内部角色 | 能约束 | 不能越权 |
|---|---|---|---|
| 人物身份/服装参考 | `identity_costume` | 脸、发型、服装、体态比例 | 不接管环境、灯光、姿势 |
| 完整场景主参考（人物+环境） | `world_master` | WHO + WHERE + 世界整体锚点 | — |
| 只参考环境 | `environment` | 空间、背景、光线关系 | 不改人物身份 |
| 姿势/身体结构参考 | `pose_structure` | 姿态、身体结构 | 不替换人物身份 |
| 镜头构图参考 | `camera_composition` | 画面构图、机位关系 | 不改世界内容 |
| 画风参考 | `style` | 视觉风格 | 不挪用角色或环境内容 |
| 道具参考 | `prop` | 指定道具外观与持物关系 | — |
| 开场英雄特写 | `opening_hero_keyframe` | 身份/服装/风格，或开场姿态/表情/构图（按行拆分） | 不把特写裁切和姿势传给后续 Job |
| 上一段前部画面（最多 2 张） | `previous_segment_early_frame` | 普通空间/陈设/光线/颜色/人物位置视觉参考 | 不覆盖本段主参考；不提供精确姿态、机位或构图权威 |

> **`previous_segment_frame`（上一段末帧）已从 schema 移除**，不要再用：末帧续接已废弃。

> 素材职责表回答「这张图控制什么」；「参考某个案例继承什么」另见
> `references/reference-inheritance-contract.md`，两者必须同时写。

## 1.2 要不要做参考增强（AI 的判断，脚本只执行）

参考增强是一件独立能力：脚本按开关注入固定参考说明，AI 只决定「要不要、哪几段、哪几张图、
每张图控制什么、什么绝对不能迁移」。三种典型判断：

- **不需要**：人物与场景已有权威参考图，本段动作/服装/镜头都能由现有素材明确表达。
- **需要**：服装局部、特殊装饰、道具、场景细节无法从主参考图确定，补一张能明显改善。
- **加了反而有害**：新图含不需要的人物/背景/姿势/剧情事件，或与权威图冲突——不要为了凑数量加图。

决定「要」之后，在 `build-config.json` 写 `reference_assist: {enabled: true}`，并把每张图的
职责写进 `reference-map.json.assets[]`；**不要**自己算 `<Picture N>` 编号，也不要手写一长段
参考说明模板——编号与固定说明由构建期生成（见 `references/parameter-catalog.md` 与
`skills/python-script-generator/references/build-config.md`）。

段与段之间默认**自动继承上一段的参考清单**（`per_segment` 里 `inherit_from` / `add` / `remove`）；
继承是配置继承，不抽上一段视频、不依赖上一段产物。

**裁剪只能导演指定**：需要从一张图里取局部（服装细节、道具、纹样）时，在 `assets[]` 里写
`crop: {left, top, width, height}`（原图左上角为原点、像素、越界构建失败）。脚本只按声明的
区域裁，**不许猜**「大概这里」；没声明 crop 的图不裁、不依赖 Pillow。同一张原图要两个区域就
登记两个素材（两个 label），构建期会得到两个副本、两个 `<Picture N>`，不会被去重合并。

## 1.5 素材职责表（Asset Lock Table，强制）

§1 只回答"这张图是什么角色"；本节回答"它到底授权控制什么、必须保留什么、禁止继承什么、在哪些段/镜头生效"。**每张进入工程的图片/视频/音频都要有一行**，写进 `reference-map.json.assets[]`。表中编号沿用 H3 官方标签 `<Picture N>` / `<Video N>` / `<Audio N>` / `<Subject N>`，**不使用其他模型的 `@Image N` 写法**。

| 素材标签 | 来源 | 控制对象（授权继承） | 必须保留 | 禁止继承 | 生效范围 |
|---|---|---|---|---|---|
| `<Picture N>` identity_costume | 用户图 | 面部、发型、体型比例、服装 | 身份与服装逐项一致 | 原图背景、姿势、光线、文字、画面裁切 | 指定 Segment / Shot |
| `<Picture N>` world_master | 用户图 | WHO + WHERE + 世界锚点 | 人物身份、环境、光线基准 | 不覆盖其他 Picture 指定的换装/道具 | 全片，或声明的段范围 |
| `<Picture N>` environment | 用户图 | 空间、背景、光线关系 | 环境结构与色调 | 不覆盖人物身份、服装、体态 | 指定段 |
| `<Picture N>` pose_structure | 用户图 | 姿态与身体结构 | 肢体关系与重心 | 不替换身份/服装/环境 | 指定 Beat |
| `<Picture N>` camera_composition | 用户图 | 构图、机位关系 | 画面组织方式 | 不改世界内容与人物身份 | 指定 Shot |
| `<Picture N>` style | 用户图 | 视觉风格 | 色调、质感、审美取向 | 不挪用原图角色或具体场景内容 | 全片 |
| `<Picture N>` prop | 用户图 | 指定道具外观 | 道具形状、材质、持物关系 | 不把道具图的人物/环境带入 | 出现的段 |
| `<Video N>` | 用户视频 | 动作、运镜、节奏、原始动作视频 | 声明继承的那个维度（见继承契约） | 未声明继承的身份、材质、环境、服装 | 指定段 |
| `<Audio N>` | 用户音频 | 音色、对白、BGM、节奏 | 声明继承的声音特征 | 噪声、未授权的说话人、未声明的 BGM | 指定段 |
| `previous_segment_early_frame` | 上一段产物（前部，最多 2 张） | 空间、陈设、光线、颜色、人物位置 | 这些视觉关系 | 不继承精确姿态、支撑、机位、构图、动量 | 紧接的下一段，仅普通参考 |
| `opening_hero_keyframe` | 导演设计并生成的衍生图 | 人物身份/服装，或开场姿态/表情/构图（按行拆分） | 声明的身份、外观、开场姿态 | 后续 Job 的裁切、姿势、表情和镜头位置，除非导演明确要求 | 身份 `all`；开场姿态 `job:S01` |

**多职责同一张图**：分别写多行，逐行标明控制对象与权重边界；两行不得互相矛盾（例如既授权改服装又要求服装逐项一致）。出现冲突时按 §5 矛盾诊断处理，不自行选一个。

### 1.6 资产版本：身份、状态、运行时帧分开

先读 `references/film-directing-knowledge/ASSET-STATES.md`。本节只补判断，不替换 `reference-map.json`：

- **身份资产**：脸、骨相、体型比例、稳定识别特征；一个角色只有一个 `<Subject N>`。
- **稳定状态资产**：一套服装、发型、伤势、妆容、年龄段；可以多状态，但都挂同一身份。
- **运行时状态**：某一镜的姿态、手位、道具持有、身体朝向；由分镜和运行时参考帧声明，不升级为新人物。
- 脱外套、换装、战损是**服装/状态变化**，不是新人物；不要因为服装变化额外创建 `<Subject N>`。
- 一次抬手、一次坐下是**瞬时动作**，不需要新人物资产；写进镜头设计即可。
- 上一段视频提取的参考帧只继承声明过的姿态/手位/道具状态，不继承身份、服装设计、世界与光向。
- 新状态跨 Job 延续时，登记为稳定状态资产并在 `handoff` 声明；只在一镜出现时，优先写镜头设计。
- 命名要能追溯“谁/什么 + 哪个状态”，不要用 `final_v2_new`；`reference-map.json` 仍是唯一权威。

### 1.6.1 开场英雄关键帧（可选）

需要导演式开场特写时，先读 `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md`，再按本节登记。开场图是**衍生视觉资产**，不是新角色、不是新资产系统。

- **两条权责拆开登记**：身份/服装/风格一行用 `role: identity_costume`、`effective_scope: ["all"]`（或声明范围）；开场姿态/表情/构图另一行用 `role: opening_hero_keyframe`、`effective_scope: ["job:S01"]`。后续 Job 只继承第一行的身份外观，不自动继承第二行的裁切和姿势。开场行写 all 会被构建拒绝。
- **字段**：`role: opening_hero_keyframe`、`character_id`、`instance_id`、`subject_binding`、`authority_dimensions`、`temporal_role: opening_keyframe`、`keyframe_order: 1`、`time_position: 0`、`shot_id`。满足关键帧字段时构建期会要求完整绑定。
- **原生首帧由构建期自动接线**：`keyframe_control: native_keyframe` 且 `effective_scope` 精确命中一个 Job 时，`task/build.py` 会把同一路径写进该 Job 的 `first_frame`，并补齐 `generation_strategy.keyframes.first` 的 `source/owner`；同时把它从普通 `ref_files` 和 Picture 槽中移除，避免硬首帧与参考图同用。不要再手工重复写一份；手工写了不同值会触发构建冲突。FL2VA 的 `last_frame` 仍需导演另行声明。
- **原生 vs 软参考**：`keyframe_control: native_keyframe` 只能在模型 Profile 的 `first_frame_anchor` 为 `native` 且模板真的接住 `first_frame` 槽时使用；否则写 `reference_images`，提示词只能说视觉引导，不得说首帧锁定。FL2VA / I2VA / L2VA 的首帧槽不能和普通参考图、引导视频或 pins 同用；需要“首帧 + 多参考”时把身份烧进开场图或改走软参考路线。
- **无参考图**：先建立角色视觉身份锚点，再生成开场图；简单单段可把开场图直接作为初始锚点，但必须说明这是新建立的创作身份，不是还原不存在的原图。
- **不传播**：`opening_keyframe` 只在开场 Job 具有姿态/构图权威；后续 Job 不得因为引用了同一张图就复制特写姿势。

### 1.7 每张图都要回答“对象、维度、时间、不继承”

只写“参考图 2 是女主参考”不够。每张图至少写清：

1. **对象**：`character_id` / `<Subject N>` / asset owner；多人图逐人绑定，不把相似人物合并。
2. **维度**：身份、脸、头发、服装、妆容、年龄外观、伤势、身体状态、饰品、姿态、道具、环境、灯光、构图或风格。
3. **时间**：全片、某集、某 Scene、某 Shot、某 Job；`scope` 必须能被解析，不用“后面几段”这种模糊词。
4. **不继承**：图片里的其他人物、模特身份、背景、姿势、道具、灯光，哪些明确禁止迁移。

推荐在 `reference-map.json.assets[]` 写 `character_id`、`asset_id`、`state_key`、`authority_dimensions`、`effective_scope`，与 `controls` / `preserve` / `forbid` 保持一致；这些是可选关联字段，不另造资产表。

`effective_scope` 可以是字符串或数组；数组按“任一命中”生效，构建器与 `scope` 共用区间解析（`S01-S19`、`1-3` 都认）。同一段里同一 `character_id` 的同一 `authority_dimensions` 被两张图同时声称时，构建器直接报冲突并停止，不按数组顺序、Picture 编号或“最后一张覆盖”自动选择；解决方式是删一张、缩窄 `effective_scope`，或把冲突维度从其中一张的 `authority_dimensions` 中移除；构建器不会读 `forbid` 替你消解维度冲突。

**服装模特不是目标角色**：服装图带另一张脸时，只能授权服装；必须写“只迁移该角色的服装，不继承参考模特的脸、发型、身份或背景”。用户给“整图最终画面”时，按用户授权保留 WHO+WHERE+world，不擅自降级为只锁脸。

**同维度冲突不静默裁决**：同一 Scene 两张图都声称服装全权威时，必须报冲突，要求用户选择或由 AI 给出明确建议并记录理由；不得按上传顺序、Picture 编号或“最后一张覆盖”自动决定。

**参考清单继承 ≠ 授权时间延长**：`per_segment` 继承的是素材可用性，不是旧服装/妆发 scope 的自动续期。状态结束（换装、卸妆、伤愈、时间跳跃）后，旧图不再因为被继承而继续成为当前权威；当前状态必须由 Scene/Job 的时间和 `effective_scope` 重新解析。

### 1.7.1 服装覆盖度是可见事实，不是类型词

参考图一旦授权 `costume` / `world_master`，它的**实际覆盖度**就是权威：领口高度、廓形、袖型、开衩位置与高度、纱层透明度、紧身度、下摆、鞋履、露肤范围。必须写进 `assets[].appearance_coverage`，不能只用“广袖长裙”“古风仙裙”这类类型词概括。

- 类型词只说明风格，不说明画面。图里是紧身胸衣 + 高开衩 + 半透明纱层，就不能写成“宽松广袖长裙”；外层纱袍有广袖，不等于内层是宽松长裙。
- `art-direction` 要求“清冷端庄/收敛”时，先对图：图本身高开衩、紧身、半透明，就不能一边把它当服装权威、一边指望提示词让模型自己收高开衩。两条路选一条：换一张覆盖度符合的参考图；或在提示词写 `APPEARANCE CHANGE`，并明确哪些维度不再由该图授权。
- 覆盖度冲突属于**参考图录入/导演决策**，不是生成失败；不得出片后把“服装被性感化”当成模型自行发挥。
- `appearance_coverage` 只记录可见事实，不评价美丑，也不替代 `authority_dimensions`；它是 `costume` 维度的子事实。



同一个角色在同一个连续镜头里的起始帧、中间动作帧、结束帧，是**同一人物在不同时间点的姿态采样**，不是多个人物，也不是要求模型把这些姿势同时放进一个画面。先由镜头调度确定本镜头有几个人物、每个角色有几个可见实例，再分配 `<Subject N>`；**关键帧张数永远不决定人物数量**。

需要在 `reference-map.json.assets[]` 逐帧写清（字段全部可选，但一旦写任何一个关键帧字段，就必须写全）：

| 字段 | 含义 |
| --- | --- |
| `shot_id` | 所属连续镜头 |
| `character_id` | 这张帧中的角色身份 |
| `instance_id` | 同一镜头中的具体可见实例，如 `CHAR-001-INST-01` |
| `instance_kind` | `primary`（真实身体）/ `reflection` / `screen` / `photo` / `flashback_self` / `clone` / `disguise_double` |
| `subject_binding` | 本 Job 内绑定的 H3 Subject，如 `<Subject 1>` |
| `keyframe_order` | 镜头内 1-based 顺序 |
| `time_position` | 0..1 的归一化时间位置 |
| `temporal_role` | `start` / `intermediate` / `action_peak` / `end` |
| `keyframe_control` | `native_keyframe` / `reference_images` / `storyboard_panels` |
| `state_asset_ids` | 该帧有效的视觉状态资产 |

硬规则：

- 单人连续镜头：同一 `shot_id + character_id` 的所有关键帧复用同一个 `instance_id` 与同一个 `subject_binding`；出现两个 `primary` 实例直接报错。
- 只有剧情明确要求镜像、屏幕、照片、克隆、替身、过去/现在同框时，才允许第二个可见实例，并且每一帧都写 `instance_kind`；镜中/屏幕/照片里的影像不算新增故事人物。
- 同一组关键帧只能声明一种 `keyframe_control`。**只有 `native_keyframe` 才能说模型收到时间码硬关键帧**；普通多图参考是 `reference_images` 软约束，构建器会在提示词里如实标注，不得宣称已具备原生时间插值。
- 多格分镜图用 `storyboard_panels`，按面板时间顺序解释，不把每格里的同一人物当成同框群像。
- 构建期会生成 `reference-resolution.json` 的 `keyframe_groups` 和提示词里的 `KEYFRAME TEMPORAL BINDING` 段；不要在正文里另写一套互相矛盾的 Subject 定义。

## 2. 强制流程

1. **清点（必须实际看图，禁止凭文件名/用户描述推断内容）**：列出每张图的尺寸、构图、是否含完整环境、人物姿势（站/蹲/回眸/局部），并逐张判定以下可见性——
   - **脸是否可见**：完整正脸 / 侧脸 / 背对 / **裁掉脸（画面从脖子或锁骨以下开始，只有身体与服装）** / 面部被遮挡或虚化；
   - **发型发色是否可见**：可见（则可作为外观锚定）/ 不可见；
   - **服装是否可见**：可见（则可作服装参考）/ 不可见；
   - **背景是否可见**：完整环境 / 局部 / 无。
   **裁脸图（服装写真/半身无头图）只能当"纯服装参考"**：脸、头饰、身份必须由有脸的权威图提供，禁止把它当完整人物图去做身份匹配或推断"换脸冲突"。用户说"图2/图3 变装"时，先确认图里有没有脸：无脸 ⇒ 需求=只换服装，脸与背景锁权威图。
   > 教训（2026-12-04）：用户给了"薰衣草卧室里的双马尾少女4.png"作刻晴变装目标，AI 未看图、凭文件名判定"脸型不同→身份冲突"，实际该图从脖子以下开始、根本没有脸。正确需求是"图1 的脸+背景不变，跳舞过程中脱掉外套后露出图2 的服装"。据此写出的 `identity/faces permanent authority` 与变装指令冲突，导致刻晴整段没变装。

1. **变装（costume reveal）≠ 换装（costume swap）**：用户说"变装"时，默认指**在跳舞的动作过程中服装发生可见的物理变化**（如举臂时拉开外套、转身时甩脱外套、外套滑落后露出里面的服装），不是遮脸瞬间切换、不是剪辑、不是淡入淡出。图1 = 穿外套的起始状态，图2/图3 = 脱掉外套后露出的服装（"里面那套"）。提示词必须写出**脱衣动作本身**（open/unbutton → slide off shoulders → cast aside/settle，外套有真实重力与去处），并让该动作与舞蹈动作同一条运动链；禁止只写 `at the moment of occlusion, transition appearance`（那是换装不是变装）。
2. **建议**：为每张图给出角色建议 + 依据（图上可见证据）。
3. **确认**：有歧义时问用户；用户明确说"图1是最终画面"时，图1 = `world_master`。
4. **落盘**：写入 `task/reference-map.json`，每条含 `file`、`role`、`can_constrain`、`must_not_override`、`reason`；并为每张素材写一条 `assets[]`（§1.5 职责表：`label`、`source`、`controls[]`、`preserve[]`、`forbid[]`、`scope`）。职责表与角色表必须一致，冲突按 §5 矛盾诊断处理。
5. **逐段分配**：每段声明使用哪些图，各图的槽位顺序（`<Picture 1>`、`<Picture 2>`…）。

## 3. 硬规则

- 只有一张人物图且不含环境时：**不得**在提示词里用文字反复描述环境并声称"图片锁定"——这是文字重建，必须在 trace 里标 `environment_reconstructed_by_text: true`。
- 用户指定 Picture 1 为 WHO+WHERE+world 权威时：正文写一次 `Respect and preserve the original environment, background appearance, costume colors and visual character of <Picture 1>` 即可。**不要每段重新定义天气、光线颜色、天空明暗或背景亮度**——雨/冷光/残旗属于原图事实，反复文字重写会让模型重新生成世界而非保留它。`tools/h3_rules/contracts.py` 在声明了身份权威之后又判断正文出现外观重述时报 `W_APPEARANCE_RESTATED` 供评审核对（只提示、不统计环境词、不阻断）；用户明确要求换景时按用户意图走（见本文件末尾创作放开条款）。
- 服装/道具因动作产生形变（袖摆、裙摆、流苏运动）不等于允许重新设计服装颜色或材质；这些动态维度在 `mutable_dimensions` 声明，身份/颜色/材质保持权威。
- **Segment Reference Manifest（多模态引用合同，P1）**：同一个 `<Picture N>` 标签在不同段可以绑定不同真实图片（SEG01 的 Picture2 是跪姿参考，SEG19 的 Picture2 是背部服饰细节），但必须在 `task/reference-manifest.json` 逐段记录 `picture_id → 真实资产路径 + 职责`，不能仅凭编号推断身份。审计器 `W_PICTURE_BINDING_DYNAMIC` 提示核对，绑定错误由独立评审确认。
- **Audio Design 三层分离**：`overall_soundscape` 只写全局环境底噪（雨、风）并声明持续继承；`non_diegetic_music` 只绑定 `<Audio 1>` 与源时间窗；局部动作音效（袖子拖地、脚步落地）只在该段确实发生该动作时写。`W_SFX_UNMOTIVATED` 提示"每段重复同一局部音效但该段没有对应动作"——全局声与局部声各归其位，不复制粘贴。
- 多图时：主参考图放 `<Picture 1>`，辅助图放 `<Picture 2>`；辅助图若只给比例，必须显式写"不得覆盖主参考的世界"。
- 同一段内不得让两张图同时声称 `world_master`。
- **无脸的服装参考图**：提示词必须写成"脸/头饰/身份由 `<Picture 1>` 唯一提供，`<Picture N>` ONLY supplies the clothing（明确列出服装：上衣/下装/袜子），do NOT adopt its face/hairstyle/background"；禁止用笼统的 `transition appearance to <Picture N>`（会被模型理解成连脸一起换，或与"脸锁图1"冲突后整体放弃变装）。
- 段间 hand-off 先判断继承什么，再决定参考：空间/陈设/光线可由前部普通参考图承担；身体状态（支撑脚、重心、手位、朝向、道具）需要时，用 `runtime_refs` 显式截上一段 `start` / `end` / `seconds` 的一帧作普通 `<Picture N>` 软参考，并为每张图写清职责。普通参考不保证精确复现，不得冒充首尾帧或原生时间码关键帧。只有 >15 秒同一不中断镜头才显式走 `MiniMaxH3AddGuide`，且节点必须真实接通；Tela 走同一 Job 的 `windowed_long_video`。

## 4. 交付

`task/reference-map.json`：

```json
{
  "references": [
    {"picture": 1, "file": "回眸照.png", "role": "world_master",
     "scopes": ["identity", "environment", "lighting", "visual_world"],
     "notes": "含完整矿洞+人物回眸姿势，WHO+WHERE 权威"},
    {"picture": 2, "file": "正面照.png", "role": "identity_costume",
     "scopes": ["identity", "costume"],
     "notes": "全身正面但无完整环境；SEG01 只提供身体比例，不覆盖回眸照世界"}
  ],
  "assets": [
    {"label": "<Picture 1>", "role": "world_master", "source": "回眸照.png",
     "controls": ["人物身份", "环境", "光线基准"],
     "preserve": ["WHO+WHERE 整片一致"],
     "forbid": ["不覆盖 <Picture 2> 指定的补充服装"],
     "scope": "全片"},
    {"label": "<Picture 2>", "role": "identity_costume", "source": "正面照.png",
     "controls": ["身体比例", "服装"],
     "preserve": ["脸/身份由 <Picture 1> 唯一锁"],
     "forbid": ["原图背景", "矿洞环境的重建权利"],
     "scope": "SEG01-SEG02"}
  ],
  "per_segment": {
    "SEG01": ["<Picture 1>=回眸照", "<Picture 2>=正面照(比例only)"],
    "SEG02": ["<Picture 1>=正面照(唯一参考)"]
  },
  "warnings": ["SEG02 正面照不含矿洞环境：矿洞空间由文字延续，非图片锁定"]
}
```

## 5. 图1本身含多人时的锚定（WHO / WHERE / WHEN，强制）

**触发条件**：`<Picture 1>` 一张图里就出现 2+ 人物（合照、双人设定图、多人海报），且没有参考视频。注意与 motion_transfer 的「源视频多 performer → 图1角色映射」区分：那里编号锚的是源视频 performer，这里编号直接锚图1里的每个人。

**核心原则**：先给每个人建立独立 Subject 身份 → 再建立人物之间的位置关系 → 把身份锚定贯穿整个视频。**禁止用「左边的人 / 右边的人」代替人物身份**——左右只是初始定位，不是身份。

### 5.1 分配唯一身份（WHO）

- 以图1为人物和场景的主要依据，按画面**初始位置从左到右**分配 `<Subject 1>` / `<Subject 2>` / `<Subject 3>`…。
- **Subject 编号 = 人物身份，一旦分配不可改变**；左/中/右只是图1中的初始空间定位。
- 后续人物移动、交换站位、镜头切换，编号都不变。不得因为某人后来走到画面右侧就把他从 `<Subject 1>` 改成 `<Subject 2>`。
- **确认门**：若用户知道角色名或有明确身份主张，必须先问用户确认「哪个 Subject 对应谁」，不能只凭左右自行认定；无人可问时按初始位置分配并在 `reference-map.json` 标注 `identity_source: "initial_position"`。

### 5.2 每人独立身份特征（禁止合并描述）

每个 Subject 单独写：面部特征、发型与发色、服装、体型与身高、初始位置、人物关系。目的是让模型能区分每一个人。

- 反例（禁止）：`Two beautiful characters standing together, wearing their original outfits.`
- 正例：分别定义 `<Subject 1>` = 图1左侧人物（保留其自身面部/发型/服装/身体比例），`<Subject 2>` = 图1右侧人物（同样各自独立）。
- 不得把两个角色的特征合并成一段共同描述，否则会出现串脸、趋同、服装互换。

### 5.3 空间关系锚定（WHERE）

除身份外，明确图1的原始构图：谁左谁右、谁前景谁背景、两人距离、是否遮挡/接触/牵手、各自身体朝向与视线方向。

- **身份与站位是两个独立约束**。若动作要求交换位置，允许空间位置变化，但禁止交换身份、面部、服装。
- 沿用原图互动关系，不擅加图1里没有的身体接触。

### 5.4 Picture → Subject 映射（防止外观串位）

按 Picture → Video → Audio 三参考分层：

| 参考 | 权限 |
|---|---|
| `<Picture 1>` | 多人原始构图、人物身份、环境与场景的权威依据 |
| `<Picture 2>` / `<Picture 3>` | 指定 Subject 的人物外观补充，必须显式声明对应谁 |
| `<Video 1>` | 只提供动作、镜头、剪辑与运动参考 |
| `<Audio 1>` | 只提供节奏、时间与声音参考 |

- 必须写死 `<Picture 2> → <Subject 1>`、`<Picture 3> → <Subject 2>` 之类的映射。
- 不得只把多张人物图丢给模型却不指定对应，否则必然串位。
- **图1本身就是多人最终效果图时**：图1是多人身份与原始构图的权威；其他人像只能补充对应角色，不能重新解释或覆盖图1里其他人物。

### 5.5 提示词组织（交给 h3-multimodal-prompt 落地）

本 Skill 只产出 Ref2VA 六段字段族（`subject_definitions` → `summary` → `retention_analysis` → `detailed_description` → `overall_soundscape` → `non_diegetic_music`，见 h3-multimodal-prompt §2/§4）。每张参考图的权责在 `retention_analysis` 里逐条声明，正文按 `subject_definitions` 定义的角色使用标签。

Ref2VA 的多人锚定写法：`subject_definitions` 里写死 `<Picture N> → <Subject M>`，`retention_analysis` 逐图给关系词（`fully_preserved` 等），身份与场景的绑定落到 `detailed_description`。可直接照下面这段：

```text
subject_definitions:

<Subject 1>:
The person initially positioned on the left side of <Picture 1>.
Maintain this subject's own facial identity, hairstyle, hair color,
clothing, body proportions and distinctive visual appearance.

<Subject 2>:
The person initially positioned on the right side of <Picture 1>.
Maintain this subject's own facial identity, hairstyle, hair color,
clothing, body proportions and distinctive visual appearance.

summary:
Two distinct people from <Picture 1> carry their own identities through the described actions.

retention_analysis:
<Picture 1> — fully_preserved: identities, hairstyles, clothing, body proportions and the original composition.
<Picture 2> — partially_preserved: [只补第二角色的外观，不覆盖图1构图；没有则删掉本行]

detailed_description:
[Shot 1]
<Picture 1> is the authoritative visual reference for the original
multi-person composition, character identities, environment and scene.

Keep <Subject 1> and <Subject 2> as two distinct, individually
identified people throughout the entire sequence.

Their Subject identities remain unchanged even when their screen
positions, poses, body orientations or interactions change.

Preserve each person's original visual identity independently.
Maintain the intended spatial relationships and interactions
between the subjects according to the described actions.

overall_soundscape: [环境声；无则 explicit silence]

non_diegetic_music: [配乐；无则 explicit silence]
```

人数必须显式锁定（`<Picture 1>` 有 N 人就定义 N 个 Subject，不增不减）。

### 5.6 防错表

| 常见问题 | 正确处理方式 |
|---|---|
| 两人长相逐渐趋同 | 每人独立定义身份特征 |
| 左右身份互换 | Subject 编号固定，不随位置变化 |
| 服装互换 | 服装归属于各自 Subject |
| 生成第三个人 | 明确图1人数及各 Subject 对应关系 |
| 两人变成一人 | 明确每个 Subject 独立且持续存在 |
| 参考图导致串位 | 显式声明 Picture → Subject 映射 |
| 移动后身份丢失 | 以身份特征追踪，不只依赖画面位置 |

**三层锚定记忆法**：WHO（谁是谁：独立编号+五官/发型/服装/体型）→ WHERE（谁在哪里：初始站位/前后/距离/遮挡/互动）→ WHEN（动作之后是否同一个人：跨镜头/跨动作/跨场景的身份连续性）。

## DICI 能力接口

| 项 | 内容 |
|---|---|
| capabilities | `reference.authority_mapping`、`video.condition.first_frame`、`video.condition.soft_reference`、`video.condition.timed_keyframe`、`video.condition.runtime_ref` |
| input_contract | `asset_inventory`、`director_intent` |
| output_contract | `reference_map`、`reference_resolution` |
| script_dependencies | `templates/build.py` |
| does_not_own | 资产生成、模型运行时选择、镜头设计、付费授权 |

导演请求 `video.condition.first_frame` 时，本 Skill 只登记开场图的身份权与开场姿态权；能否成为原生首帧由模型 Profile 和构建器共同校验。请求 `video.condition.soft_reference` 时只能登记为普通 Picture，不得对用户声称“第一帧已锁定”。两种语义必须在 `reference-map` 分条登记、分别接线。


