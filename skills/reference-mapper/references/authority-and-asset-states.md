# 参考图权责映射 — authority-and-asset-states

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 先读核心入口及适用条款；旧版全文覆盖仅适用 v1。


# reference-mapper —— 参考图权责映射（强制，先于编舞/提示词）

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../../../REVIEW_POLICY.md)。

> **导演主权 + 提示词 Integrity Rev.1**：主窗口写作必须继承导演设计的参考权责，不得压缩或替换，禁止交子代理代写（主权制度 `core/quality/director-sovereignty.md`）。权责维度总表见 `core/quality/h3-prompt-integrity.md` §3.4/§3.5，运行时参考帧声明见 §运行时参考帧（本文件下面的权威维度表与 §1.5 是本模块权威，不复制正文）。本模块特有检查：静态图与动态参考帧的维度权威不能互斥、服装文字与 Costume Reference 冲突、位置冲突、同一维度多槽争权。普通运行时参考帧（generated_video_frame）只补充信息，不覆盖导演计划、不锁定下一段。优先使用时间轴 timeline_grid 的1–9个源 Job 本地秒数，合成一个普通图片槽，不要求 AI 识图，声明时写清 `authority`、来源 Job 与 `capture.mode`，构建期预留槽位、运行期截图注入。语义取舍由导演对照实际镜头决定。

用户上传的每张图片必须先确定「它能证明什么、不能证明什么」，再写进 `task/reference-map.json`（构建读取的具体文件/槽位映射）。共享 Core 启用时，同一权责还要写进 `task/common/reference-registry.json` 的逐维声明；registry 是权责裁决层，map 是执行落点层，map 不得把 registry 的 `authoritative` 维度降级、换图或扩大范围。禁止把所有图片默认当成同一种参考。

## 0. 图片即事实：参考图是外观权威（默认规则，先于一切）

**用户指定为主参考的那张图，在其授权维度内就是视觉事实。** 提示词只声明「这张图对应谁、保留哪些维度」，**脸部一律零文字描写**——不写五官、脸型/骨相、肤色/肤质、眉眼唇颧颌等任何面部描写，也不把表情或光效落到面部部位；脸只引用参考图。其余外观默认不复述细节，必要时只用非五官特征（发型发色、发饰耳饰、服装结构与配色、配饰、体型轮廓、道具/特效）作短正向锚点。文字对脸的二次描述会与图片冲突，是模型按文字重绘脸、生成结果偏离参考图的主要原因。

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
- **画风默认跟随参考图**：没有用户明确要求改变画风时，主参考图自带的画风就是默认视觉事实，不自行发明反向画风锁，也不在提示词里写与参考图相反的风格、媒介、质感或色彩方向。需要额外风格控制时才登记独立 `style` 参考；用户明确要求换画风时，写清目标画风、来源图与转移维度，并记录授权。
- 机器不判断文字是否在重述外观：身份权威图之外，文字只写映射与保留维度；是否构成冲突由独立评审对照出片判断。用户明确要求外观变化时，只写被要求改动的那一项。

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
| `<Video N>` | 用户视频 | 动作、运镜、节奏、原始动作视频 | 声明继承的那个维度（见继承合同） | 未声明继承的身份、材质、环境、服装 | 指定段 |
| `<Audio N>` | 用户音频 | 音色、对白、BGM、节奏 | 声明继承的声音特征 | 噪声、未授权的说话人、未声明的 BGM | 指定段 |
| `previous_segment_early_frame` | 上一段产物（前部，最多 2 张） | 空间、陈设、光线、颜色、人物位置 | 这些视觉关系 | 不继承精确姿态、支撑、机位、构图、动量 | 紧接的下一段，仅普通参考 |
| `opening_hero_keyframe` | 导演设计并生成的衍生图 | 人物身份/服装，或开场姿态/表情/构图（按行拆分） | 声明的身份、外观、开场姿态 | 后续 Job 的裁切、姿势、表情和镜头位置，除非导演明确要求 | 身份 `all`；开场姿态 `job:S01` |

**多职责同一张图**：分别写多行，逐行标明控制对象与权重边界；两行不得互相矛盾（例如既授权改服装又要求服装逐项一致）。出现冲突时按 §5 矛盾诊断处理，不自行选一个。

### 1.6 资产版本：身份、状态、运行时帧分开

先读 `references/film-directing-knowledge/ASSET-STATES.md`。本节只补判断，不替换 `reference-map.json`：

- **身份资产**：脸、骨相、体型比例、稳定识别特征（用于设定板/生图设计与人工核对；进 H3 视频提示词时脸部只引用参考图，不写五官/骨相/肤色文字）；一个角色只有一个 `<Subject N>`。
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

