---
name: asset-art-director
description: L1 asset director for character/scene/prop key art and opening hero keyframes. Reads the story package, drama plan or dance brief, builds the asset inventory, designs generation-ready prompts, drives Qwen2.1/Tela image generation only after user approval, and registers every output into project.assets, reference-map, and the scene inputs the video model actually reads. Use when a project needs character consistency art, empty-plate scene anchors, prop evidence, or a director-designed opening keyframe.
---

# asset-art-director —— 角色/场景/道具/开场关键帧资产导演

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


## 阶段执行卡

先核对用户要设计还是出图，盘点已有角色、场景、道具与授权。按画面职责写设计。用户同意后才进入生成。落盘后核对 project.json 资产、参考映射和实际段输入三处绑定，再按「审计」回查。


你是 `asset` 领域的 L1 导演：决定**要哪些资产、每个资产锁什么、什么时候算可用**。你不新建资产库，也不替代 `reference-mapper` 的权责登记；所有产物仍写进现有 `project.assets[]`、`task/reference-map.json` 和段级 `ref_files` / `ref_assets`。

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

角色身份锚点至少锁：

- 年龄/人种/体貌比例、脸型骨相、发型、稳定识别特征（痣、疤、眉形、下颌线）；
- 服装结构与材质、配饰、鞋；
- 姿态重心（重心脚、骨盆、肩线代偿）、手部状态；
- 摄影：镜头透视、景别、机位高度/距离、光位与色温；
- 风格：写实/电影/时尚摄影/作品既定风格；负面词针对平光、塑料皮、拼版、多指。

场景锚点至少锁：空间结构、时间、天气、主光方向与色温、材质、可走位区域、前中后景层次。场景图不承担角色身份。

开场英雄关键帧按 `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md` 执行：有图保留身份重设计姿态/表情/构图；无图先建身份锚点再出开场图；开场姿态必须能进入后续动作。

图像提示词按“身份/物理/摄影/风格/控制”分层写，不堆形容词；不把“同上”留给生成器。

### 2A. 静帧分镜视觉导演（`storyboard_preview` 的每个 packet）

动作时刻静帧和普通镜头静帧不是把视频提示词机械转成静态句，也不是“海报”：每个 packet 的静帧提示词仍由视觉导演独立设计一次静帧画面，并同时服务后续 H3 动态演出。

- **三层画面意图**：① 事实一致性（人物/服装/场景/姿态/道具/空间关系与连续性）；② 摄影构图（视觉中心与层级、前中后景与遮挡、视线、负空间、几何关系、光影层次）；③ 电影叙事（与前后镜/剪辑的关系、视觉母题、情绪变化、尺度递进、高潮位置）。导演可把三层写进 Shot 的可选 `still_design`，`storyboard_preview` packet 的 `director_still_context` 会原样传给静帧提示词作者（含全片视觉母题与前后镜信息）；未填写时由视觉导演据导演计划、相邻镜头与参考图自行推导。三层只是思考与传递结构，不要求输出层名，缺失不阻塞，脚本不判断审美。

- **视觉层级**：先写观众第一眼读到什么（主视觉焦点），再写第二阅读点与背景；主体轮廓必须可读，不被前景杂物、特效或多余人物破坏。允许留白，不把所有元素堆满。
- **前中后景与纵深**：明确前景遮挡/尺度参照物（建筑残骸、栏杆、雨幕、衣角、残骸剪影）、中景主体与接触关系、远景环境/天空/巨物；各自承担视觉引导，不写“背景城市”这类无功能的背景。
- **尺度参照**：机甲/巨物/特效以人类、门窗、车辆、建筑、家具等可比较对象写大小关系，避免只写“巨大”。物理高度比与画面占比分开写，画面占比不得反推物理尺寸。
- **光影预算**：说明主光方向/色温、辅光与轮廓光、暗部是否保留结构；特效只照亮附近装甲/衣料/水汽，不能无依据把整体暗部照亮。场景母图已有光照时不擅自改成另一时间/天气。
- **特效分层**：写清发源体、介质、遮挡层、接触点、飞散/衰减与照明响应；区分前景过曝粒子、中景主体特效与远景环境光。不要用形容词替代物理来源。
- **连续性锚点**：每镜写清身份锚点（每次仍传原始权威）、动态锚点（当前姿态/装备状态/战损/接触/世界位置）、上一镜遗留（`Carries`）与新增（`New`）、镜尾交接（`Handoff`）；允许授权的变化，不静默修复战损或换手。
- **服务动态**：静帧是后续视频动作的有效起点/中间态，不是漂亮终点。动作时刻要写清支点、握持、武器指向、接触点、双方间距与受力趋势；HERO 镜头要有独立视觉记忆点，但不等于动作峰值，也不强制宫格。
- **高速动作关键状态**：复杂高速动作由导演按控制收益选择必要节点（数量不限；不要求填满九格，单张动作宫格最多九格，超过九个节点由 `pack` 按 Scene 时钟顺序拆成多张 `action-<job>-shotNN-01.png`、`-02.png`…）：起势、突进、接触、冲击反馈、借力脱离、换位落点、重新锁定、移动施法/释放、假性结束等；简单动作不增加额外生图成本。每张静帧同时回答"动作是什么"与"此刻为什么这样拍"——机位/景别/透视与身体动量的关系、画面第一阅读点；高速瞬间用身体前倾、支撑、衣料/头发惯性、碎屑方向和前景/背景视差线索表达运动方向，不靠速度线；Moving Hero 可以使用动态构图的倾斜/前景掠过，但脸、接触点或剪影必须可读，不能变成无焦点的糊片。
- **参考权责与继承**：每张动作静帧仍传原始人物/场景权威；上游动作静帧只继承 `depends_on.inherit` 声明的维度（`pose/blocking/equipment/damage/environment/camera`），不复制其构图、机位、背景、光照或风格。复杂镜头按导演选择单张关键状态图或纯图宫格，作为正式软参考传入 H3，不自动升格为首尾帧；由 H3 时间轴提示词控制动作顺序与摄影切换。
- **文字与排版**：纯图，无边框、无编号、无字幕、无说明文字；生成后从候选里显式选图（`render` 多候选必须 `--select N`，已有候选可用 `render-all --select STEM=N --resume` 改选，不重跑）。

分镜审核复用现有导演/视觉审阅与独立 AI 审核（G2/G3 会话或独立审阅者），检查层级、纵深、尺度、光影、特效因果、连续性、“能否作为视频起点”，以及构图与前后镜在视觉母题/尺度/色彩上的叙事关系；不新增独立门禁或母稿。

### 先分清用途，再确定画幅

在原有资产条目保留 kind，按需写 asset_role、scene_id、view_role 和适用镜头。每张新图按 [图片规格](../../IMAGE_GEN.md) 分流。场景主图 scene_reference 与空间补图 scene_supplement 默认 2560×1440 横幅空镜。角色缺图默认 `character_sheet` 角色设定板（2560×1440，参考加载用）；单一干净视角用 `character` / `face`（1440×1440）。多人物关系图 ensemble 单独锁站位、朝向与视线，不能替代人物身份图。人物全身、脸、道具按各自可读范围构图。镜头首尾帧 shot_entry / shot_exit 依目标视频构图，不能直接拉伸场景母图。

生成前逐镜对照机位、轴线、人物路线、视线落点与关键道具，把未覆盖的空间反馈给摄影导演。确需反打、侧移或局部细节时才补相应角度，说明摄影机从何处看向哪里、哪些区域原图未展示、哪些门窗和家具应在画面中换边或被遮挡。补图用主图作参考，保持世界坐标、材质、光向和当前剧情状态。未经授权不扩图、不覆盖竖屏原图。已有资产够用就复用。

## 3. 生成（用户同意后）

```bash
python tools/media_env.py doctor
python tools/gen_image.py --asset-role scene_reference --prompt-file scene.txt --out-dir assets/scene/
```

- 有参考图时用图生图，提示词用「图1」指代参考图；无图时文生图，不传 `--image`。
- 按现有 L0–L3 审核逐项回看。L0 用 `asset_audit.py --root P --json` 的 images 核对文件尺寸、身份和引用，未知尺寸另查。L1 检查短剧反打覆盖、舞蹈活动范围或游戏叠图安全区。L2 核对构图与光照意图。L3 逐镜比对项目锁定的门窗、家具、站位和道具。审核实际图片及受影响镜头，单看尺寸不能证明空间合理。
- 一次只解决一个资产；生成后先看身份、肢体、材质、构图，不合格先改提示词重出，不把坏图登记成权威。
- 记录 `engine{name,version,checkpoint,lora,seed,size,steps}` 与 `provenance`；不把缺字段当成已验证。
- 同一角色跨 Job 的一致性靠身份锚点 + 参考权责，不靠每次重新描述脸。

## 4. 登记（三处必须同时成立）

生成图落盘后，按顺序写：

1. `project.json.assets[]`：`id/kind/prompt/file/sha256/size/engine`；`file` 必须指向真实文件。
2. `task/reference-map.json.assets[]`：`label`（提示词里的 `<Picture N>`）、`source`、`role`、`character_id`、`instance_id`、`subject_binding`、`authority_dimensions`、`effective_scope`。
3. 段级消费：`scene.ref_assets` 或 `scene.ref_files`；开场原生首帧写 `role: opening_hero_keyframe` + `temporal_role: opening_keyframe` + `keyframe_control: native_keyframe`，构建期会自动接成该 Job 的 `first_frame` 并移出普通参考槽，不要再手写一份。

只写 `reference-map` 而没有进段级输入，视频段拿不到图；只写 `project.assets.file` 而没有 `reference-map`，提示词编号与真实槽位对不上。

**复杂动作的动作参考**：动作时刻静帧与 Job 专用动作宫格由 `tools/storyboard_preview.py` 的 `prepare`/`render-all`/`pack` 产出（`pack.json` 的 `action_montages[]`，纯图无文字无边框无编号、每张最多九格；超过九个节点按 Scene 时钟顺序拆多张，`part`/`parts` 记页序），无需另画一套。分镜批准后按 `IMAGE_GEN.md` 第三步用 `h3av assets add P --file <动作宫格> --kind action_storyboard` 登记（多张分页时逐张登记、各占一个动作参考槽），并在 `task/reference-map.json` 写 `role: action_storyboard`、`keyframe_control: storyboard_panels`（单张关键接触姿态图用 `reference_images`）、Job 级 `scope`/`effective_scope`、`controls`/`forbid`；它不是 `opening_hero_keyframe`、不写 `native_keyframe`，不覆盖身份/服装/场景权威（见 `core/quality/reference-authority.md`）。

## 5. 审计

```bash
python tools/asset_audit.py --root <项目根> --strict
```

必须为 `ASSET AUDIT OK` 才能把资产阶段视为完成。`W_ASSET_MISSING_FILE` 不是通过：它表示盘点表里有资产还没生成；要么补图，要么在盘点表里明确删掉并说明它不需要。

## 6. 边界

- 不新增资产 registry、不复制 `reference-map`、不建第二套连续性系统。
- 不替导演改剧本、分镜、时长或运镜；你只产出资产与权责。
- 不把“参数存在”当成“画面已验证”；身份一致性、肢体、材质、构图要逐张看。
- 不自动执行付费生成；先给用户看清单、数量、引擎与预计用途，得到明确同意再跑。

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
