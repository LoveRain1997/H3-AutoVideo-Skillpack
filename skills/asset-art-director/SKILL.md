---
name: asset-art-director
description: L1 asset director for character/scene/prop key art and opening hero keyframes. Reads the story package, drama plan or dance brief, builds the asset inventory, designs generation-ready prompts, drives Qwen2.1/Tela image generation only after user approval, and registers every output into project.assets, reference-map, and the scene inputs the video model actually reads. Use when a project needs character consistency art, empty-plate scene anchors, prop evidence, or a director-designed opening keyframe.
---

# asset-art-director —— 角色/场景/道具/开场关键帧资产导演

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。

## 触发与交接

独立资产任务在这里完成视觉设计。已有作品只在缺少必要资产、产生新状态或用户明确要求独立美术交付时介入；消费业务导演确定的叙事功能、机位范围和状态，不重写镜头。接手时先核对 `task.creative_brief` 的约束、授权与已完成取舍；只处理导演计划或资产请求中确有功能需要的缺口，不因跨领域候选导航自行扩图或生成。

## 0. 先判两件事

1. **资产是不是故事/编舞真的需要**：角色身份、场景世界、可争夺道具、开场特写；没有叙事功能的“漂亮图”不建。
2. **是否已有可用图**：已有图优先锁定，不重生成；缺所需资产或已授权新视觉状态图才进入生成流。授权分档（权威 `tools/asset_requirements.py::production_authorized_by_default`）：`character_identity`（仅显式投影为需求时）、`keyframe` / `storyboard_lineart` / `action_storyboard`（导演显式声明即授权）默认授权自动生成；`scene_environment`（`master`/`reverse`/`supplement` 全部视角）与道具、状态图默认不自动授权，需显式 `--authorized`（用户已授权范围内由 AI 加上，或取得同意后执行），沉默不算同意。**授权不等于创作必要性**：身份图缺口不阻断设计与提示词（可用已有图、补齐图或文字描述身份不生成图）；但已声明的执行依赖由 Python 保证——一旦导演选择身份参考能力（提示词实际引用对应 `<Picture N>` 或 Job 显式绑定身份参考），实际生成前必须绑定真实有效身份参考资产。候选图登记为身份权威前的视觉确认点（`fulfill --approve`）保留。

## 1. 自动盘点（先做，不先画）

短剧先用 `h3av assets needs <P>` 只读投影资产需求与缺口：角色身份来自 Shot/Job 的 `reference_character_ids` 或已声明身份参考，`frame_subjects` 只用于可见性与已有映射复用；场景取 `location_asset_id`；只在至少一个 Shot 用 `scene_views` 显式声明视角时才派生对应视角需求（`scene:{SID}:environment:master/:reverse/:supplement:<view_id>`）；未声明任何 `scene_views` 不派生场景环境需求，由文字描述支撑。道具取 `prop_states` 与 handoff，状态取 `appearance_state_asset_ids`/`visual_state_asset_id`；导演额外需要的多人构图、关键帧或场景补图写在同一 `task/common/asset-registry.json` 的 `requests[]`，不另建台账。已有资产（manifest/registry/reference-map）按 owner、state_key、active、approved、文件存在、scope 与视图职责（`view_role`/`view_id`）机械匹配；覆盖则复用，缺口才生产。需要新角色或空间状态时查本 Skill；独立资产任务仍按盘点表记录创作判断。

读 `story/00-package.md`、`task/drama/drama-plan.json`（或舞蹈 brief/分镜）、`task/reference-map.json`、`project.json.assets[]`，输出资产盘点表：`asset_id`（如 `CHAR-001`/`SCN-003`/`PROP-002`/`OPEN-001`）、`kind`（character/scene/prop/asset）、`why`（承担什么叙事功能，删掉丢什么）、`status`（locked/missing/derived）、`authority`（身份、服装、发型、体貌、场景世界、光线、道具材质、姿态、构图）、`scope`（全片/集/Scene/Job，必须可解析）、`consumer`（哪些 Job 的 `ref_assets`/`ref_files`/`first_frame` 真正会读）。

- 同功能次要角色、同类场景可合并以减少资产与转场成本，合并写进 `decisions.jsonl`。
- 换装、战损、妆容变化是同一角色的**状态资产**，不是新身份；一个角色只有一个 `<Subject N>`。已有图时图生图派生新状态文件，不覆盖母版；按 asset-registry（如启用）记 canonical_asset_id/variant_of/state_key/scope，新图只接管授权变化维度，原图仍管其他维度。
- 场景图是空镜：不站人、无字幕、无分镜格。角色身份底图默认 `character_sheet` 设定板（左大特写+FRONT/SIDE/BACK 全身三视图+可选底部信息条，中性灰棚；写法见 [character-design-sheet.md](references/character-design-sheet.md)）；需要单一干净视角时（Galgame 立绘、表情差分、派生底稿、单帧参考）再出 `character` 干净单图：无排版、无边框、无多视图拼版。设定板灰棚/分格/标签不进成片，H3 Look Block 写清障句。
- 道具图单件、纯背景、材质可读；默认 `asset_role: prop`、1440×1440（可显式 16:9 横板主图+折叠态插框一图两态）。
- 机甲、怪兽、Q 版公仔等巨物/非人主体同规格：默认 `character_sheet` 灰棚三视图（2560×1440），特写换主体全貌/头部；Look Block 清障范围相应替换（如 discard grey studio background, panel dividers and labels of `<Picture N>`）；战损/强化状态以当前有效设定板为母版派生，不覆盖母版。

## 2. 设计每个资产的画面（导演层，不是“写好看”）

角色身份锚点（**设定板/生图阶段**用；进入 H3 视频提示词时不重述五官形状/脸型/肤色等静态身份特征，身份由参考图承担，锚定优先非五官特征，但眼神/表情/口型等表演可写）至少锁：年龄/人种/体貌比例、脸型骨相、发型、稳定识别特征（痣、疤、眉形、下颌线）；服装结构与材质、配饰、鞋；姿态重心（重心脚、骨盆、肩线代偿）、手部状态；摄影（镜头透视、景别、机位高度/距离、光位与色温）；风格（写实/电影/时尚摄影/既定风格；支持负向的后端可写负向，H3 主链路改成正向物理/光学描述：真实光源与明暗层次、皮肤纹理、单幅画面、五指结构）。写角色/定妆/关键帧提示词缺审美判断时，读 [角色设定表](references/character-design-sheet.md) 的「视觉审美与画风分档」（四柱审美参考、画风分档、动漫角色真人化、资产职责）；写实质感或真人化写成纹理堆砌时读 [写实导演](../../references/film-directing-knowledge/REALISM-DIRECTING.md)。

场景锚点至少锁：空间结构、时间、天气、主光方向与色温、材质、可走位区域、前中后景层次；场景图不承担角色身份。开场英雄关键帧按 `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md`：有图保留身份重设计姿态/表情/构图；无图先建身份锚点再出开场图；开场姿态必须能进入后续动作。图像提示词按“身份/物理/摄影/风格/控制”分层写，不堆形容词，不把“同上”留给生成器。单幅视觉实现按 [构图与纵深](../h3-camera-director/references/viewpoint-and-coverage.md#单幅画面的视觉实现)。封面、海报、片头卡需用字时按 [写作指引](../../references/writing-anti-ai-slop.md) §2 分开画面描述与实际题字；只让获准的字出现，标题/品牌/姓名/署名原样保留，别把给美术的指令印在图上。

**先分用途再定画幅**：原有资产条目保留 kind，按需写 asset_role、scene_id、view_role 与适用镜头；每张新图按 [图片规格](../../IMAGE_GEN.md) 分流。场景主图 `scene_reference` 与空间补图 `scene_supplement` 默认 2560×1440 横幅空镜；角色缺图默认 `character_sheet` 2560×1440（参考加载用），单一干净视角 `character`/`face` 1440×1440；多人物关系图 `ensemble` 单独锁站位、朝向与视线，不替代身份图。人物全身、脸、道具按各自可读范围构图；`shot_entry`/`shot_exit` 依目标视频构图，不拉伸场景母图。

场景资产按导演实际设计生产，不套固定双图模板：只需单方向只出 `master`；正反打才出 `master`+`reverse`；四分之三反打或其它机位出 `master`+`supplement:<view_id>`；同方向不同景别优先复用已有场景参考，用户已提供足够参考不重复生成。`master`/`reverse` 是**视角职责**不是固定构图。导演场景布局是空间一致性最高权威：`master` 只确定已可见区域视觉事实，`reverse`/`supplement` 必须依据场景布局（门窗、家具、站位、世界坐标与光源世界位置）生成主视角未覆盖方向，不是旋转 master，也不能任由生图模型补全门窗；反打/补充以同场景已登记 master 为参考，登记时自动写 `derived_from`（来源资产 ID+内容哈希，只作依赖提示，不自动废弃/触发审核）；master 变化时导演自行判断反打图是否仍可用。视角识别有误（如实际反打却登记 master）用 `h3av assets reclassify-view <P> --asset-id <ID> --view-role <master|reverse|supplement> [--view-id <ID>] [--viewpoint '<JSON>']` 显式纠正，asset_id/文件/哈希不变；普通 `fulfill` 不改已登记视角职责。生成前逐镜对照机位、轴线、人物路线、视线落点与关键道具，把未覆盖空间反馈给业务导演；确需反打/侧移/局部细节才补角度，说明摄影机从何处看向哪里、哪些区域原图未展示、哪些门窗家具应换边或被遮挡；补图用主图作参考，保持世界坐标、材质、光向与当前剧情状态。未经授权不扩图、不覆盖竖屏原图，已有资产够用就复用。

## 生成与登记

短剧资产缺口分三时点：**导演设计与 H3 提示词编写**阶段缺口不阻断——未声明资产绑定的镜头直接用导演文字设计与原生提示词推进；缺口生图提示词与供用户审阅的 H3 提示词草稿（标注待绑资产与权责、不伪造 `<Picture N>` 槽号、放草稿目录不冒充正式 `prompts/`）同步完成，不等候选图挑完才动笔；未授权本地生图试排只做缺口清单、生图提示词与 `--dry-run` 计划。**正式提示词编译**只在正文实际引用 `<Picture N>` 等绑定槽时核对真实槽位（引用未绑定槽位即报错，不臆造槽位）。**视频 build/run** 前，导演已声明的执行依赖必须是真实有效资产：已绑定参考/首尾帧/关键帧/身份参考/前序媒体缺失由 `E_BOUND_MEDIA_MISSING` 等真实文件检查拦下，声明 I2VA/FL2VA/L2VA 却没有可用首/尾帧槽同样阻断，并返回可行动根因（补齐绑定后重跑，或由导演改设计/模式）；未声明绑定、仅靠文字描述的镜头不因身份图缺口被拦。`assets needs` 仍给缺口清单与 `prompt_file`/`produce_command`/`fulfill_command`。

流程：导演按画面设计写生图提示词 → `h3av assets produce <P> --requirement <ID> --prompt-file <FILE>`（`character_identity`/`keyframe`/`storyboard_lineart`/`action_storyboard` 由导演显式声明即授权，不需 `--authorized`；`scene_environment` 全部视角与道具/状态图需显式 `--authorized`，未取得同意只允许 `--dry-run`；反打/补充生成前必须先有已登记同场景 master 参考，`reference_images` 自动带上）→ 看候选图 → `h3av assets fulfill <P> --requirement <ID> --file <选定图> --approve`（场景环境按需求自带 `view_role` 登记，反打/补充自动写 `derived_from`；可用 `--view-role/--view-id/--viewpoint` 补充；已登记改视角走 `assets reclassify-view`）。`fulfill` 只做机械登记：复制并哈希入 `assets/manifest.json`，更新 owner/state/approval/scope/view_role/viewpoint/derived_from，在 `task/reference-map.json` 追加参考与资产条目、自动分配下一个 `<Picture N>` 并派生 `effective_scope` 与默认 controls/preserve/forbid 文本；角色身份资产按 `character_id` 跨集复用不重复生成。未获确认或状态不符可先登记为 draft；外观不符先重做不硬绑。Shot 用 `scene_views` 显式声明本镜使用的场景视角（不声明=本镜不用场景环境参考），Job 只注入其镜头声明的场景参考。

执行见 [本地图片](../../IMAGE_GEN.md)。AI 对真实候选图做艺术判断并选定（用户可随时查看，不看阻塞）；选定后用 `assets fulfill` 登记并绑定（无对应需求用 `assets add`），声明用途、授权维度、范围与消费者；按 [参考映射](../reference-mapper/SKILL.md) 交工程编译；用 `python tools/asset_audit.py --root P --strict` 检查登记与实际段绑定。冲突先修源映射，保持编译产物可重建。

**复杂动作动作参考**：导演 `action_previsualization.status="required"` 经通用资产请求派生 `action_storyboard:<job_id>`；按 [IMAGE_GEN.md](../../IMAGE_GEN.md) 写提示词，`h3av assets produce P --requirement action_storyboard:<job_id> --prompt-file <FILE>` 生成 Job 专用动作分解宫格（纯图无文字/边框/编号，每张最多九格；超过九个节点按 Scene 时钟顺序拆多张正式资产，逐张登记、各占一个动作参考槽），AI 选图后 `h3av assets fulfill P --requirement action_storyboard:<job_id> --file <选定图> --approve` 自动登记并写 `reference-map.json`：`role: action_storyboard`、`keyframe_control: storyboard_panels`（单张关键接触姿态图用 `reference_images`）、Job 级 `scope`/`effective_scope`、`controls` 写身体力学/间距/兵器轨迹/接触关系/反应姿态、`forbid` 不覆盖身份/服装/场景；永不写 `native_keyframe`/`opening_keyframe`/时间关键帧字段。多格宫格就是最终规划资产，不做二次拼版、展示板或预览回执；真实动作时刻静帧在 `task/common/asset-registry.json` 的 `requests[]` 以 `kind=keyframe` 同链路登记。

## 7. DICI 能力接口

| 项 | 内容 |
|---|---|
| capabilities | `visual.asset_inventory`、`visual.identity_anchor`、`visual.scene_anchor`、`visual.prop_anchor`、`visual.opening_hero_keyframe`、`visual.image_generation` |
| input_contract | `asset_inventory`、`creative_intent`、`reference_authority` |
| output_contract | `generated_asset`、`asset_role`、`reference_map_update` |
| script_dependencies | `tools/gen_image.py`、`tools/asset_audit.py` |
| does_not_own | 故事、镜头设计、模型运行时选择、引擎切换、付费授权 |

导演用 `task/capability-requests.json` 请求这些能力，不按文件名点名；Resolve 后本 Skill 只按资产角色与导演意图设计/生成，不替导演决定作品结构。完成后必须把文件同时登记到 `project.assets[]`、`reference-map` 和段级输入，再跑 `python tools/asset_audit.py --strict`。

## 单张与特效参考

单张独立补图可走 `IMAGE_GEN.md`；素材跨镜复用、承担身份/空间约束或参与特效设计时，即使一张也走资产登记。特效参考沿用 kind=asset，标识如 FX01，按现有参考映射声明用途；描述发生位置、作用尺度、材质、光色、遮挡、反射和要保留的背景，例如“窗外蓝白电弧照亮右侧窗框，保留原墙面与人物轮廓”。仅授权借鉴光效时不继承图中人物、构图或机位；运动与发生时机写视频时间轴。歌曲封面或看图配乐按根 `references/ace-music.md` 区分图像与声音职责。
