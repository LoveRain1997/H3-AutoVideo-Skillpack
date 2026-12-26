---
name: asset-art-director
description: L1 asset director for character/scene/prop key art and opening hero keyframes. Reads the story package, drama plan or dance brief, builds the asset inventory, designs generation-ready prompts, drives Qwen2.1/Tela image generation only after user approval, and registers every output into project.assets, reference-map, and the scene inputs the video model actually reads. Use when a project needs character consistency art, empty-plate scene anchors, prop evidence, or a director-designed opening keyframe.
---

# asset-art-director —— 角色/场景/道具/开场关键帧资产导演

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。

## 触发与交接

独立资产任务在这里完成视觉设计。已有作品只在缺少必要资产、产生新状态或用户明确要求独立美术交付时介入。消费业务导演确定的叙事功能、机位范围和状态，不重写镜头。已有合适素材直接按参考权责使用。

## 0. 先判两件事

1. **资产是不是故事/编舞真的需要**：角色身份、场景世界、可争夺道具、开场特写。没有叙事功能的“漂亮图”不建。
2. **是否已有可用图**：已有图优先锁定，不重生成。缺少所需资产或已授权的新视觉状态图才进入生成流；生成属于高影响动作，必须先说明数量、引擎、尺寸、用途并取得用户明确同意，沉默不算同意。

## 1. 自动盘点（先做，不先画）

读 `story/00-package.md`、`task/drama/drama-plan.json`（或舞蹈 brief / 分镜）、`task/reference-map.json`、`project.json.assets[]`，输出一张资产盘点表：

| 字段 | 要求 |
|---|---|
| `asset_id` | 稳定 id，如 `CHAR-001` / `SCN-003` / `PROP-002` / `OPEN-001` |
| `kind` | `character` / `scene` / `prop` / `asset` |
| `why` | 它在故事/编舞里承担什么；删掉会丢什么信息 |
| `status` | `locked`（已有图）/ `missing`（要生成）/ `derived`（从已有图派生） |
| `authority` | 身份、服装、发型、体貌、场景世界、光线、道具材质、姿态、构图 |
| `scope` | 全片 / 某集 / 某 Scene / 某 Job；必须可解析 |
| `consumer` | 哪些 Job 真正会读它（`ref_assets` / `ref_files` / `first_frame`） |

合并规则：

- 同功能次要角色、同类场景可合并，减少资产与转场成本；合并写进 `decisions.jsonl`。
- 换装、战损、妆容变化是同一角色的**状态资产**，不是新身份；一个角色只有一个 `<Subject N>`。已有图时以图生图派生新状态文件，不覆盖母版；按现有 asset-registry（如启用）记录 canonical_asset_id / variant_of / state_key / scope，令新图只接管授权变化维度，原图仍管其他维度。
- 场景图是空镜：不站人、不带字幕、不带分镜格。角色身份底图默认出角色设定板 `character_sheet`（左大特写 + FRONT/SIDE/BACK 全身三视图 + 可选底部信息条，中性灰棚，供参考槽加载；写法见 [references/character-design-sheet.md](references/character-design-sheet.md)）；需要单一干净视角时（Galgame 立绘、表情差分、派生底稿、只要一张单帧参考）再出 `character` 干净单图：无排版、无边框、无多视图拼版。设定板里的灰棚、分格、标签与文字不进成片——H3 Look Block 写清障句。
- 道具图单件、纯背景、材质可读；默认 `asset_role: prop`、1440×1440（可显式指定 16:9 横板放主图 + 折叠态插框一图两态）。
- 机甲、怪兽、Q 版公仔等**巨物/非人身份主体**与人物同一规格：默认 `character_sheet` 灰棚三视图设定板（2560×1440），特写换成主体全貌/头部特写；进 H3 的 Look Block 同样写清障句，清障范围把灰棚/分格/标签/信息条换成该主体的对应元素（如「discard the grey studio background, panel dividers and labels of <Picture N>」）。派生战损/强化状态时以当前有效设定板为母版做图生图状态变体（`variant_of`/`state_key`），不覆盖母版。

## 2. 设计每个资产的画面（导演层，不是“写好看”）

角色身份锚点（**设定板/生图阶段**的设计锚点，只用于生成参考图；进入 H3 视频提示词时脸部零文字描写、只引用参考图，锚定只用非五官特征）至少锁：

- 年龄/人种/体貌比例、脸型骨相、发型、稳定识别特征（痣、疤、眉形、下颌线）；
- 服装结构与材质、配饰、鞋；
- 姿态重心（重心脚、骨盆、肩线代偿）、手部状态；
- 摄影：镜头透视、景别、机位高度/距离、光位与色温；
- 风格：写实/电影/时尚摄影/作品既定风格；支持负向字段的后端可针对平光、塑料皮、拼版、多指，H3 主链路改写为正向物理/光学描述（真实光源与明暗层次、皮肤纹理、单幅画面、五指结构）。

场景锚点至少锁：空间结构、时间、天气、主光方向与色温、材质、可走位区域、前中后景层次。场景图不承担角色身份。

开场英雄关键帧按 `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md` 执行：有图保留身份重设计姿态/表情/构图；无图先建身份锚点再出开场图；开场姿态必须能进入后续动作。

图像提示词按“身份/物理/摄影/风格/控制”分层写，不堆形容词；不把“同上”留给生成器。


单幅镜头的视觉实现按 [构图与纵深](../h3-camera-director/references/viewpoint-and-coverage.md#单幅画面的视觉实现) 取用。

### 先分清用途，再确定画幅

在原有资产条目保留 kind，按需写 asset_role、scene_id、view_role 和适用镜头。每张新图按 [图片规格](../../IMAGE_GEN.md) 分流。场景主图 scene_reference 与空间补图 scene_supplement 默认 2560×1440 横幅空镜。角色缺图默认 `character_sheet` 角色设定板（2560×1440，参考加载用）；单一干净视角用 `character` / `face`（1440×1440）。多人物关系图 ensemble 单独锁站位、朝向与视线，不能替代人物身份图。人物全身、脸、道具按各自可读范围构图。镜头首尾帧 shot_entry / shot_exit 依目标视频构图，不能直接拉伸场景母图。

生成前逐镜对照机位、轴线、人物路线、视线落点与关键道具，把未覆盖的空间反馈给业务导演。确需反打、侧移或局部细节时才补相应角度，说明摄影机从何处看向哪里、哪些区域原图未展示、哪些门窗和家具应在画面中换边或被遮挡。补图用主图作参考，保持世界坐标、材质、光向和当前剧情状态。未经授权不扩图、不覆盖竖屏原图。已有资产够用就复用。

## 生成与登记

执行见 [本地图片](../../IMAGE_GEN.md)。候选视觉效果交用户查看。用户选择后用 `assets add` 登记，声明用途、授权维度、范围及消费者。按 [参考映射](../reference-mapper/SKILL.md) 交给工程编译；通过 `tools/asset_audit.py --root P --strict` 检查登记与实际段绑定。发现冲突先修源映射，保持编译产物可重建。

**复杂动作的动作参考**：动作时刻静帧与 Job 专用动作宫格由 `tools/storyboard_preview.py` 的 `prepare`/`render-all`/`pack` 产出（`pack.json` 的 `action_montages[]`，纯图无文字无边框无编号、每张最多九格；超过九个节点按 Scene 时钟顺序拆多张，`part`/`parts` 记页序），无需另画一套。分镜批准后按 `IMAGE_GEN.md`用 `h3av assets add P --file <动作宫格> --kind action_storyboard` 登记（多张分页时逐张登记、各占一个动作参考槽），并在 `task/reference-map.json` 写 `role: action_storyboard`、`keyframe_control: storyboard_panels`（单张关键接触姿态图用 `reference_images`）、Job 级 `scope`/`effective_scope`、`controls`/`forbid`；它不是 `opening_hero_keyframe`、不写 `native_keyframe`，不覆盖身份/服装/场景权威（见 `core/quality/reference-authority.md`）。

## 7. DICI 能力接口

| 项 | 内容 |
|---|---|
| capabilities | `visual.asset_inventory`、`visual.identity_anchor`、`visual.scene_anchor`、`visual.prop_anchor`、`visual.opening_hero_keyframe`、`visual.image_generation` |
| input_contract | `asset_inventory`、`creative_intent`、`reference_authority` |
| output_contract | `generated_asset`、`asset_role`、`reference_map_update` |
| script_dependencies | `tools/gen_image.py`、`tools/asset_audit.py` |
| does_not_own | 故事、镜头设计、模型运行时选择、引擎切换、付费授权 |

导演用 `task/capability-requests.json` 请求这些能力，不按文件名点名。Resolve 之后本 Skill 只按输入的资产角色与导演意图设计/生成，不替导演决定作品结构。生成完成后必须把文件同时登记到 `project.assets[]`、`reference-map` 和段级输入，再跑 `python tools/asset_audit.py --strict`。

## 单张与特效参考

单张独立补图可走 IMAGE_GEN.md。当素材跨镜头复用、承担身份或空间约束、参与特效设计时，即使只有一张也走资产登记。特效参考沿用 kind=asset，标识如 FX01，按现有参考映射声明用途。描述发生位置、作用尺度、材质、光色、遮挡、反射和要保留的背景。示例“窗外蓝白电弧照亮右侧窗框，保留原墙面与人物轮廓”。仅授权借鉴光效时，不继承图中人物、构图或机位。运动与发生时机写入视频时间轴。

歌曲封面或看图配乐按根目录 references/ace-music.md 区分图像与声音职责。
