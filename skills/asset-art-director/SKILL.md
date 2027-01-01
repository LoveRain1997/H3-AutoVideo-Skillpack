---
name: asset-art-director
description: L1 asset director for character/scene/prop key art and opening hero keyframes. Reads the story package, drama plan or dance brief, builds the asset inventory, designs generation-ready prompts, drives Qwen2.1/Tela image generation only after user approval, and registers every output into project.assets, reference-map, and the scene inputs the video model actually reads. Use when a project needs character consistency art, empty-plate scene anchors, prop evidence, or a director-designed opening keyframe.
---

# asset-art-director —— 角色/场景/道具/开场关键帧资产导演

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。

## 触发与交接

独立资产任务在这里完成视觉设计。已有作品只在缺少必要资产、产生新状态或用户明确要求独立美术交付时介入。消费业务导演确定的叙事功能、机位范围和状态，不重写镜头。已有合适素材直接按参考权责使用。接手时先核对 `task.creative_brief` 的约束、授权与已完成取舍；只处理导演计划或资产请求中确有功能需要的缺口，不因跨领域候选导航自行扩图或生成。

## 0. 先判两件事

1. **资产是不是故事/编舞真的需要**：角色身份、场景世界、可争夺道具、开场特写。没有叙事功能的“漂亮图”不建。
2. **是否已有可用图**：已有图优先锁定，不重生成。缺少所需资产或已授权的新视觉状态图才进入生成流。授权分档（权威：`tools/asset_requirements.py::production_authorized_by_default`）：`character_identity`（仅在显式投影为需求时）、`keyframe` / `storyboard_lineart` / `action_storyboard`（导演显式声明即授权）默认授权自动生成；`scene_environment`（`master` / `reverse` / `supplement` 全部视角）与道具、状态图默认不自动授权，需显式 `--authorized`（在用户已授权范围内由 AI 加上，或取得用户同意后执行），沉默不算同意。**授权不等于创作必要性**：身份图缺口不阻断导演设计与提示词（可采用已有图、补齐图或在文字中描述身份不生成图）；但已声明的执行依赖由 Python 保证——一旦导演选择了身份参考能力（提示词实际引用对应 `<Picture N>` 或 Job 显式绑定身份参考），实际生成前必须绑定真实有效的身份参考资产。候选图登记为身份权威前的视觉确认点（`fulfill --approve`）保留。

## 1. 自动盘点（先做，不先画）

短剧工程先用 `h3av assets needs <P>` 只读投影导演计划推导的资产需求与缺口：角色身份需求来自 Shot / Job 的 `reference_character_ids` 或已声明身份参考，`frame_subjects` 仅用于可见性和已有映射复用，场景取 `location_asset_id`，只在至少一个 Shot 用 `scene_views` 显式声明视角时才派生对应视角需求（`scene:{SID}:environment:master` / `:reverse` / `:supplement:<view_id>` 均仅在声明时成立；未声明任何 `scene_views` 时不派生场景环境需求，由文字描述支撑场景），道具取 `prop_states` 与 handoff，角色/道具状态取 `appearance_state_asset_ids` / `visual_state_asset_id`，导演额外需要的多人构图、关键帧或场景补图写在同一 `task/common/asset-registry.json` 的 `requests[]`，不另建需求台账。已有资产（manifest / registry / reference-map）按 owner、state_key、active、approved、文件存在、scope 与视图职责（`view_role`/`view_id`）机械匹配；覆盖则复用，缺口才进入生产。需要新角色或空间状态时查本 Skill；独立资产任务仍按以下盘点表记录创作判断。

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

角色身份锚点（**设定板/生图阶段**的设计锚点，只用于生成参考图；进入 H3 视频提示词时不重述五官形状/脸型/肤色等静态身份特征，身份由参考图承担，锚定优先用非五官特征，但眼神、表情、口型等面部表演可写）至少锁：

- 年龄/人种/体貌比例、脸型骨相、发型、稳定识别特征（痣、疤、眉形、下颌线）；
- 服装结构与材质、配饰、鞋；
- 姿态重心（重心脚、骨盆、肩线代偿）、手部状态；
- 摄影：镜头透视、景别、机位高度/距离、光位与色温；
- 风格：写实/电影/时尚摄影/作品既定风格；支持负向字段的后端可针对平光、塑料皮、拼版、多指，H3 主链路改写为正向物理/光学描述（真实光源与明暗层次、皮肤纹理、单幅画面、五指结构）。

场景锚点至少锁：空间结构、时间、天气、主光方向与色温、材质、可走位区域、前中后景层次。场景图不承担角色身份。

开场英雄关键帧按 `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md` 执行：有图保留身份重设计姿态/表情/构图；无图先建身份锚点再出开场图；开场姿态必须能进入后续动作。

图像提示词按“身份/物理/摄影/风格/控制”分层写，不堆形容词；不把“同上”留给生成器。

单幅镜头的视觉实现按 [构图与纵深](../h3-camera-director/references/viewpoint-and-coverage.md#单幅画面的视觉实现) 取用。

封面、海报、片头卡需用字时，按[写作指引](../../references/writing-anti-ai-slop.md) §2 把画面描述和实际题字分开。只让获准的字出现在画面里。指定标题、品牌、姓名和署名原样保留，别把给美术的指令印在图上。

### 先分清用途，再确定画幅

在原有资产条目保留 kind，按需写 asset_role、scene_id、view_role 和适用镜头。每张新图按 [图片规格](../../IMAGE_GEN.md) 分流。场景主图 scene_reference 与空间补图 scene_supplement 默认 2560×1440 横幅空镜。角色缺图默认 `character_sheet` 角色设定板（2560×1440，参考加载用）；单一干净视角用 `character` / `face`（1440×1440）。多人物关系图 ensemble 单独锁站位、朝向与视线，不能替代人物身份图。人物全身、脸、道具按各自可读范围构图。镜头首尾帧 shot_entry / shot_exit 依目标视频构图，不能直接拉伸场景母图。

场景资产按导演实际设计生产，不套固定双图模板：只在 Shot 实际需要单方向时只出 `master`，正反打才出 `master` + `reverse`，四分之三反打或其它机位出 `master` + 对应 `supplement:<view_id>`；同方向不同景别优先复用已有场景参考，用户已提供足够参考图时不重复生成。`master` / `reverse` 是**视角职责**，不是固定美术构图。导演场景布局是空间一致性的最高权威：`master` 只确定已可见区域的视觉事实，`reverse` / `supplement` 必须依据场景布局（门窗、家具、人物站位、世界坐标与光源世界位置）生成主视角未覆盖方向的空间，不是对 master 图做图像旋转，也不能任由生图模型补全门窗。反打/补充视角以同场景已登记 master 图为参考并在登记时自动写 `derived_from`（来源资产 ID + 内容哈希，只作依赖提示，不自动废弃、不触发审核）；master 内容变化时导演自行判断反打图是否仍可用。视角识别有误（例如某图实际是反打却登记成 master）用 `h3av assets reclassify-view <P> --asset-id <ID> --view-role <master|reverse|supplement> [--view-id <ID>] [--viewpoint '<JSON>']` 显式纠正，asset_id、文件与哈希保持不动；普通 `fulfill` 不改已登记资产的视角职责。

生成前逐镜对照机位、轴线、人物路线、视线落点与关键道具，把未覆盖的空间反馈给业务导演。确需反打、侧移或局部细节时才补相应角度，说明摄影机从何处看向哪里、哪些区域原图未展示、哪些门窗和家具应在画面中换边或被遮挡。补图用主图作参考，保持世界坐标、材质、光向和当前剧情状态。未经授权不扩图、不覆盖竖屏原图。已有资产够用就复用。

## 生成与登记

短剧资产缺口分三个时点处理：**导演设计与 H3 提示词编写**阶段缺口不阻断——未声明资产绑定的镜头直接用导演文字设计与原生提示词推进；缺口的生图提示词与供用户审阅的 H3 提示词草稿（标注待绑资产与权责、不伪造 `<Picture N>` 槽号、放草稿目录不冒充正式 `prompts/`）同步完成，不等候选图挑完才动笔；未授权本地生图的试排阶段只做缺口清单、生图提示词与 `--dry-run` 计划。**正式提示词编译**只在正文实际引用 `<Picture N>` 等绑定槽时核对真实槽位（引用未绑定槽位即报错，不臆造槽位）。**视频 `build` / `run`** 前，导演已声明的执行依赖必须是真实有效资产：已绑定的参考/首尾帧/关键帧/身份参考/前序媒体缺失由 `E_BOUND_MEDIA_MISSING` 等真实文件检查拦下，声明 I2VA/FL2VA/L2VA 却没有可用首/尾帧槽位同样阻断，并返回可行动根因（补齐并绑定真实文件后重跑，或由导演改设计/生成模式）；未声明绑定、仅靠文字描述的镜头不因身份图缺口被拦。`assets needs` 仍给出缺口清单与 `prompt_file` / `produce_command` / `fulfill_command`。流程是：导演按画面设计写生图提示词 → `h3av assets produce <P> --requirement <ID> --prompt-file <FILE>`（`character_identity` / `keyframe` / `storyboard_lineart` / `action_storyboard` 由导演显式声明即授权，不需 `--authorized`；`scene_environment` 全部视角与道具/状态图需显式 `--authorized`，未取得用户同意时只允许 `--dry-run`；生成反打/补充视角前必须先有已登记的同场景 master 参考，`reference_images` 自动带上）→ 看候选图 → `h3av assets fulfill <P> --requirement <ID> --file <选定图> --approve`（场景环境需求按需求自带 `view_role` 登记，反打/补充视角自动写 `derived_from`；可用 `--view-role/--view-id/--viewpoint` 补充视角说明；已登记资产改视角走 `assets reclassify-view`）。`fulfill` 只做机械登记：复制并哈希入 `assets/manifest.json`，更新资产登记的 owner/state/approval/scope/view_role/viewpoint/derived_from，在 `task/reference-map.json` 追加参考与资产条目、自动分配下一个 `<Picture N>` 标签并派生 `effective_scope` 与默认 controls/preserve/forbid 文本；角色身份资产按 `character_id` 跨集复用，不重复生成。未获确认或状态不符的图可先登记为 draft；外观不符先重做而非硬绑。Shot 用 `scene_views` 显式声明本镜使用的场景视角（不声明 = 本镜不使用场景环境参考），Job 只注入其镜头声明的场景参考。

执行见 [本地图片](../../IMAGE_GEN.md)。AI 对真实候选图做艺术判断并选定（用户可随时查看，不查看不阻塞生产）。选定后用 `assets fulfill` 登记并绑定（无对应需求时用 `assets add`），声明用途、授权维度、范围及消费者。按 [参考映射](../reference-mapper/SKILL.md) 交给工程编译；通过 `tools/asset_audit.py --root P --strict` 检查登记与实际段绑定。发现冲突先修源映射，保持编译产物可重建。

**复杂动作的动作参考**：导演 `action_previsualization.status="required"` 经通用资产请求车道派生 `action_storyboard:<job_id>` 需求；照 [IMAGE_GEN.md](../../IMAGE_GEN.md) 写生图提示词，用 `h3av assets produce P --requirement action_storyboard:<job_id> --prompt-file <FILE>` 生成 Job 专用动作分解宫格（纯图无文字无边框无编号、每张最多九格；超过九个节点时由导演按 Scene 时钟顺序拆多张正式 `action_storyboard` 资产，多张分页时逐张登记、各占一个动作参考槽），AI 选图后 `h3av assets fulfill P --requirement action_storyboard:<job_id> --file <选定图> --approve` 自动登记并写 `reference-map.json`：`role: action_storyboard`、`keyframe_control: storyboard_panels`（单张关键接触姿态图用 `reference_images`）、Job 级 `scope`/`effective_scope`、`controls` 写身体力学/间距/兵器轨迹/接触关系/反应姿态、`forbid` 写不覆盖身份/服装/场景。它永不写 `native_keyframe`、`opening_keyframe` 或时间关键帧字段，不覆盖身份/服装/场景权威（见 `core/quality/reference-authority.md`）。多格宫格就是最终视觉规划资产，不做二次拼版、不生成展示板或预览回执；真实动作时刻静帧在 `task/common/asset-registry.json` 的 `requests[]` 以 `kind=keyframe` 同链路登记。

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
