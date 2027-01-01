# 本地图片生成与正式视觉资产生产

## 生产原则

**图片只用于导演确定的视觉控制目的，不设预览、画布、拼版或用户确认阶段。**

1. **按需生成、资产按需生产**：普通镜头直接用导演文字设计与 H3 提示词推进，不生成任何图片；已有合格资产直接复用。导演根据控制问题主动决定需要哪些正式视觉资产：身份/场景/道具资产、首尾帧、中间关键帧、Opening Hero Keyframe、多格专业导演分镜（`storyboard_lineart`）、动作分解宫格（`action_storyboard`）。**场景环境图未在镜头 `scene_views` 显式声明视角时不自动派生需求**（场景文字描述即可支撑创作），且 `scene_environment` 默认不自动授权生产；出场角色身份图缺口本身由导演权衡（可在文字提示词中描述身份特征，不强制生图阻断）。
2. **不互相冒充**：身份设定板不能冒充分镜；多格分镜不能冒充真实开场、首尾帧或动作分解；动作分解宫格不能作为原生首帧或时间码关键帧。四类机制分工见 [Opening Hero](references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md)、[关键帧导演](references/film-directing-knowledge/KEYFRAME-DIRECTING.md) 与 [参考权责](core/quality/reference-authority.md)。
3. **多格分镜是最终资产**：`storyboard_lineart` 与 `action_storyboard` 是完整视觉规划资产，生成为正式图片后直接登记与绑定，不二次拼版、不生成总览板或展示版。
4. **唯一图片生产路线**：导演设计 → `assets needs` 推导需求 → 导演/IMAGE_GEN 写生图提示词 → `assets produce`（通用 `gen_image` 能力）→ AI 对真实候选图做艺术判断 → `assets fulfill` 登记并绑定参考 → H3 直接生成。普通镜头无图片需求时跳过整条图片链，直接写 H3 提示词并生成。
5. **只在本机已授权引擎执行**：禁止宿主云端生图、远程图片生成 API、子代理绕过；本地引擎不可用时保留阻塞/待执行状态，不自动切线上模型。默认本机 ComfyUI + Qwen2.1；用户确认可用的本机 Tela + H3-Image 路线按 [Tela 指南](TELA_SETUP_GUIDE.md) 核实后使用。
6. **没有用户看图确认环节**：AI 负责选图与艺术判断；用户随时可查看最终资产，但看不看图都不阻塞生产。`assets fulfill --approve` 只是资产登记状态，不是预览审批。

## 职责和权限

IMAGE_GEN 是导演意图到静帧图像的专业转译层（Director-to-Image Translation），不是独立导演、第二套分镜系统或预览流水线。它消费导演已确定的画面意图与参考资产，把导演设计转成生图模型能准确执行的可视描述；缺少镜头决策时返回所属业务导演。按 [图片权限](SKILL.md#定位与权限) 执行。

### 权责表

| 项目 | 导演 | IMAGE_GEN |
|---|---|---|
| 需要哪些视觉资产、镜头与时刻 | 决定 | 忠实执行，不增加镜头或替换方案 |
| 身体姿态、构图与透视实现 | 提出意图 | 专业细化成可见描述 |
| 参考图权责与继承范围 | 决定 | 检查实际绑定与模型输入 |
| 视觉转译与模型适配 | 提供目标与依据 | 负责转译、提示词编译和画面完整性检查 |
| 候选图艺术判断 | 最终取舍（AI 可代行选图） | 看片、挑候选、说明问题与替代方案 |

三个原则：**忠实性优先**；**最小必要补充**；**专业能力增益**。

### 视觉能力职责矩阵

| 视觉能力 | 必须解决的问题 | 什么时候不需要 | 正式资产登记与绑定 |
|---|---|---|---|
| 身份参考图 | 人物外观与身份（脸、发型、体型、基础服装识别） | 已有身份图直接复用；无人物镜头不需要；导演选择以文字描述身份而不绑定身份图时也可不生成 | `identity_costume`，经 reference-map 编译为软参考 `<Picture N>` |
| 多视角参考图 | 特殊视角下身份和结构；按需声明的场景反打/补充视角 | 常规机位已有参考时不补；未在 `scene_views` 声明时不产生场景视角需求 | 角色/场景视角资产，场景带 `view_role`/`view_id` |
| 场景参考图 | 环境与空间（结构、材质与光向锚点） | 默认不生：只有镜头显式声明 `scene_views` 对应视角才派生需求；即使派生，场景环境图默认也不自动授权生产（需 `--authorized` 或用户授权范围） | `scene_environment` 软参考注入对应 Job |
| 首尾帧 / 中间关键帧 | 明确起始、结束或中间视觉状态 | 普通软参考足够、无精确控制需求时不生成 | 真实关键帧经通用资产请求登记，构建期绑定 `first_frame`/`last_frame`/timed pins |
| Opening Hero Keyframe | 精确开场第一瞬间构图与状态 | 开场可自然进入、普通参考已够时不生成 | `opening_hero_keyframe` + `temporal_role=opening_keyframe` + `keyframe_control=native_keyframe`，构建期自动接首帧 |
| 多格专业导演分镜（`storyboard_lineart`） | 复杂调度与画面关系（多人换位、交错遮挡、运镜路线、跨格空间承接） | 普通镜头、普通对白/推拉跟拍、已有参考解决同一问题时 | 正式资产 `LINEART-<keyframe_id>`，显式绑定后仅作 `camera_composition` 软参考；**不是首帧** |
| 动作分解宫格（`action_storyboard`） | 复杂动作过程的关节、重心、接触、受力与状态变化 | `action_previsualization.status=not_required` 或文字可写清时 | 正式资产 `ACTION-<job_id>`，绑定 `action_storyboard` 软参考，不冒充身份权威或硬首帧 |
| 运行时参考 | 真实跨段承接（上一段真实尾帧、Tela 窗口重叠、AddGuide 链） | 独立新镜头、有意换场时不强行承接 | 构建/连续生成策略派生，核对真实媒体与输入槽 |

### 参考绑定纵向链路

```
导演设计（Shot / Scene / reference-map 意图）
→ 资产需求（assets needs：drama plan / 资产登记 requests）
→ 正式视觉资产（assets produce → assets fulfill，写 assets/manifest.json、资产登记与 task/reference-map.json）
→ 构建产物（templates/build.py 写出 reference-resolution.json、project.json 的 ref_files 与 <Picture N> 槽位）
→ 实际模型输入（runner/run_all.py 提交图像输入与 runs/<run_id>/request_evidence/）
→ 生成结果（成片画面）
```

- **构建期**：`templates/build.py` 展开段级参考继承与 `reference-map`，生成 `reference-resolution.json` 与 `project.json` 的 `ref_files`；`opening_hero_keyframe` 原生关键帧自动接首帧，时间关键帧/动作分镜按真实插槽绑定。
- **执行前**：`runner/run_all.py` 核对每段 `ref_files` 与 `reference-resolution.json` 一致，并调用 `tools/drama_binding.py::action_binding_errors` 核对动作参考的编译 `<Picture N>`/`input_slot`、真实文件哈希、非首尾帧、非 native pin。
- **实际请求核验**：`tools/engine_request_evidence.py` 对照 `runs/<run_id>/request_evidence/*.json` 的 `inputs[]` 与 `reference-resolution.json`；动作参考必须以软参考 `control="reference"` 进入输入。
- **成片结果核验**：对照实际成片画面；机器检查通过只证明输入链成立，不等于成片通过。

## 转译流程

1. **读取导演设计**：分镜/镜头设计、参考意图、相邻镜头与母稿。
2. **识别镜头目的**：这一帧让观众先看到什么、承担什么叙事/情绪/节奏功能。
3. **提取五类信息**：人物与关系、动作当前时刻、摄影方式与视角、空间与接触、情绪与视线。
4. **核对参考与继承状态**：按 `reference-map` 和编译出的实际参考确认哪些必须继承、哪些是新增可见区域。
5. **做专业视觉转译**：按需细化动作、摄影、情绪、空间、连续性与画面完整性，不堆术语、不重写导演意图。
6. **编译生图提示词**：按实际参考顺序使用 `<image1>` 等；以正向可见的物理描述替代否定句，写清当前画面可见事实与构图位置。
7. **生成并看片**：AI 对真实候选图做艺术判断——第一眼读到什么、是否忠实于设计、构图/姿态/透视/空间是否成立、有无参考冲突。按五类归因处理：
   - **设计问题**：向导演反馈，由导演改母稿后重新生成受影响资产；
   - **转译问题**：改写提示词并重生成；
   - **模型能力问题**：记录边界，改选可实现的替代表现；
   - **参考冲突**：回查参考权责与真实绑定，消除冲突后重做；
   - **随机生成偏差**：保持参数重抽或换种子。
8. **登记与绑定**：选定图经 `assets fulfill` 进入正式资产链；随后 build，使绑定进入 `reference-resolution.json` 与实际模型输入。

## 引擎与输入

默认使用本机 ComfyUI + Qwen2.1。视频引擎与图片引擎互不绑定。引擎不支持或不可用时保留待执行/阻塞状态，不切换、不回退。

画幅由 `tools/asset_canvas.py` 按用途派生；项目镜头类资产未显式指定时取项目画幅。图片默认 2.0MP，视频输出独立。图生图默认按编辑语法工作：写清保留维度与改变维度，不重新设计整张图。引擎适配器检查参考容量和接线。

## 资产与候选：通用生产闭环

命令均在仓库根执行，P 代表工程目录。

```text
python scripts/h3av.py assets needs P
python scripts/h3av.py assets produce P --requirement <ID> --prompt-file <FILE>
python scripts/h3av.py assets fulfill P --requirement <ID> --file <选定图> --approve
```

- **`assets needs`**：从导演计划与 `task/common/asset-registry.json` 的 `requests` 推导正式资产需求、匹配已有 manifest/资产登记/reference-map，输出 covered 或 gap。普通镜头无需求、或场景未声明 `scene_views` 时不产生对应图片任务。日常 `task advance` 会把需求摘要带出供导演判断，**不自动生成图片、不因未声明资产阻断设计到提示词**。
- **`assets produce`**：按需求调用通用 `gen_image` 能力生成本地候选到 `assets/candidates/<requirement>/`。默认授权唯一权威是 `tools/asset_requirements.py` 的 `production_authorized_by_default`：`character_identity`（在显式投影为需求时）、`keyframe` / `storyboard_lineart` / `action_storyboard`（导演显式声明即授权）默认返回 True；`scene_environment`（`master` / `reverse` / `supplement` 全部视角）默认返回 False，场景补充视角、道具与状态图同样默认 False——这些都需显式传 `--authorized`（在用户已授权范围内由 AI 加上，或取得用户授权后执行）才会实际生图。`--dry-run` 只输出命令。
- **选图与 `assets fulfill`**：AI 查看候选后选定符合设计的图；`fulfill` 自动登记 `assets/manifest.json`、`task/common/asset-registry.json`、`task/reference-map.json` 并分配 `<Picture N>`。已有角色身份资产跨集复用，不重复生成。只有用户明确要求亲自挑图时才等待用户选定。
- **区分真实媒体阻断与导演权衡项**：只有导演显式声明、且被绑定为该 Job 必需输入槽（如已选定的 `derived_keyframe` 正式派生图、原生首尾帧/关键帧、声明的 `lineart_keyframes` 等）的真实媒体资产缺失，才构成构建阻断，此时列出缺哪项 `requirement`/`asset_id`、服务哪个 Shot/Job 的哪项能力、解除条件。**出场角色身份图缺口本身由导演权衡**：可以选用已有身份图、补齐身份图，也可以在文字提示词中描述身份特征而不生成身份图，不因身份图缺口强制阻断生图或设计推进。不用占位图、删参考或手改回执放行，也不谎报完成。
- **不因能补图而滥补**：只为导演已选能力必需的缺口补齐；普通镜头不自动补关键帧、分镜、场景环境图或多视角图。

场景环境资产按视角职责登记 `view_role`（`master` / `reverse` / `supplement`+`view_id`）并可带 `viewpoint`。**Shot 在 `scene_views` 显式声明本镜需要的场景视角**（如 `["master"]`、`["master","reverse"]` 或 `["supplement:side"]`）：只有显式声明了哪个视角，才派生对应视角的需求；未声明 `scene_views`（省略或空数组）时不默认 `master`、不派生任何场景环境图需求。若同一镜头同时声明了 `master` 与 `reverse`/`supplement`，反打/补充需求记录 `depends_on_requirement_id` 指向主视角：主视角尚未 `fulfill` 前需先生产并登记主视角（提供 `reference_images` 后 `produce` 才可执行派生），`fulfill` 自动记录 `derived_from`；若只声明 `reverse` 而未声明 `master`，则直接派生该反打需求（已有同场景主视角图时自动作为参考，没有也不强制补主视角）。纠正视角用 `assets reclassify-view P --asset-id <ID> --view-role reverse [--view-id v1] [--viewpoint '<JSON>']`。手动登记本地已有图片用 `assets add --help`。

### 通用资产请求：时间关键帧 / 多格分镜 / 动作分解宫格

所有正式视觉资产都走同一请求车道：在 `task/common/asset-registry.json` 的 `requests[]` 声明需求，`assets produce → assets fulfill` 生产登记并写入 reference-map；没有第二套关键帧台账或预览回执。

| `kind` | 关键字段 | reference-map 绑定 | 说明 |
|---|---|---|---|
| `keyframe` | `asset_id`、`shot_id`、`keyframe_order>=1`、`temporal_role`（`opening_keyframe`/`start`/`intermediate`/`action_peak`/`end`）、`keyframe_control`（`native_keyframe`/`reference_images`）及可选 `time_position`（0..1）、`character_id`、`instance_id`、`instance_kind` | 复制上述时间字段；Opening Hero 用 `reference_role=opening_hero_keyframe`、`temporal_role=opening_keyframe`、`keyframe_order=1`、`keyframe_control=native_keyframe`，构建期自动接 `first_frame` | I2VA/FL2VA/L2VA 直接生成真实首帧/尾帧/中间关键帧并绑定，不经预览；中间时刻按时间码/位置进入 timed pins |
| `storyboard_lineart` | `asset_id`（建议 `LINEART-<keyframe_id>`）、`shot_id`、`panels`（需求元数据） | `reference_role=camera_composition`；不写任何 `keyframe_*` 字段，不作首帧/姿态硬控 | 多格专业导演分镜就是完整视觉规划资产，不二次拼版；生成提示词按 [storyboard-lineart](skills/storyboard-lineart/SKILL.md) 母板写 |
| `action_storyboard` | `asset_id`（建议 `ACTION-<job_id>`）、`keyframe_control=storyboard_panels` 或 `reference_images`、`moment_ids` | `reference_role=action_storyboard`；禁止 `shot_id`/`keyframe_order`/`time_position`/`temporal_role` 等时间关键帧字段 | 动作分解宫格作为动作/接触关系软参考；复杂动作是否必需由导演 `action_previsualization.status` 三态决定 |

- **多格分镜声明**：导演计划根级 `lineart_keyframes[]` 自动派生 `storyboard_lineart:{id}` 需求（每条须有 `id`、锚点 `shot_id`、`purpose`、`why_text_insufficient`、`subject`、`scene`、同一 Job 至少 2 个有序 `panels[]`）。普通镜头无条目即不需要，不报缺稿。
- **动作分解声明**：镜头或 Job 的 `action_previsualization.status="required"` 自动派生 `action_storyboard:{job}` 需求；`not_required` 不产出、`unresolved` 阻断正式编译。超过九格时由导演按 Scene 时钟顺序拆成多张正式 `action_storyboard` 资产。
- **分镜 H3 输入**：只有写入 reference-map 的已登记分镜才编译为 `<Picture N>` 软参考；提示词按 [storyboard-lineart](skills/storyboard-lineart/SKILL.md)「H3 输入：显式选择才绑定」固定声明 `cinematic multi-panel storyboard and camera-blocking reference only`，只取人物空间关系、镜头顺序与构图变化、摄影机方向与意图、调度承接；不继承线稿画风、分格、边框、编号、箭头与标注色；不宣称 H3 按宫格时间码执行。
- **动作宫格 H3 输入**：绑定后进入实际 `<Picture N>` 槽位并保持软参考 `control="reference"`；不得占 `first_frame`/`last_frame`/native pin。

## 异常

环境或节点缺失查 [ComfyUI 安装](COMFYUI_SETUP_GUIDE.md)。容量冲突回查实际参考权责；文件或哈希不一致先定位源资产再重新生成并 fulfill。保留失败诊断，不能用占位图、删参考或手改回执放行。
