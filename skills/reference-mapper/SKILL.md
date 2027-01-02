---
name: reference-mapper
description: Inspect actual reference assets and assign explicit identity, world, costume, pose, camera, prop and continuity authority before video design or prompting.
---

# 参考图权责映射

主窗口决定每个素材的控制维度和适用范围，按冲突查本模块。编号、哈希及实际槽序使用编译结果。

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。

**先定权责，再绑槽位**　参考映射是导演能力决策的一部分（整片参考原则 → 段落需要 → 镜头实际绑定，见 [导演主权 §0.3](../../core/quality/director-sovereignty.md#03-关键能力决策门禁critical-capability-decision-gate)）。明确人物身份、完整服装/体态、面部近景、场景、四分之三/反打视角、多人站位、动作参考视频、摄影机参考、源视频结构证据分别控制什么；翻拍与动作迁移不得混淆，源视频可以只用于分析剧情/镜头/动作而不送入 H3。是否需要额外生成参考资产由真实创作缺口决定，不默认堆图，也不把身份图自动当首帧。绑定顺序固定为**本镜景别与构图设计 → 所需权责 → 与目标景别兼容的参考图**：禁止按手头哪张参考图长得像这段景别反推或改写镜头景别（参考图裁切不继承为本镜构图，见 [参考图权责](../../core/quality/reference-authority.md)）；面部/近景参考只承担身份或面部细节时，须在权责说明里写明不承担全身构图权威，防止提示词里的全身设计被参考图裁切拉成胸上近景。能力不支持或槽位不足时回导演改方案，不静默丢参考、伪造权威或偷偷换引擎。


## 阶段执行卡

写词前查看 DICI 逐 Job 的 `picture_budget`、`picture_assets`、`picture_order`、`picture_roles`。先算本次实际选择的工作流可用槽，再按本镜失败代价取舍。资产库、候选图与正式发送的 Picture 分开记录。候选图不重复占槽，只有选定的正式资产进入 `reference-map.json` 与模型输入；必须独立锁定的人物和场景保留原权威。未用满合法，容量未知须查实际工作流。超限回到 per_segment 或改用受支持的控制方式，核对输入顺序再编译，禁止截断、隐式捆绑或偷偷换引擎。

1. **先看素材，再登记权责**：映射前由主窗口核对每张图的实际可见内容——画幅/尺寸、几个角色、是谁、什么场景、朝向、是否带界面文字或水印、是否只是源视频里的一帧。主窗口有视觉能力时直接看图并把观察写入素材登记；无法识别时交用户确认，不能凭文件名、抽取时间点或上下文猜测。**每张参考卡只承担其实际确认的用途**：身份卡只绑定画面中已确认的角色（用户明确指定多人设定图时可同时锁多角，但能裁成单人卡时优先单人卡），不把同框的其他角色/水印/字幕一并当作外观权威；环境图只给一个空间。合影/双人同框/带其他角色或水印字幕的源帧先裁切成干净参考卡（保留原图作为来源证据，不覆盖原文件），再登记为正式身份或空间权威。源视频帧先作为重建证据，不能未经确认就升级成人物身份、门禁空间或镜头构图权威。运行时生成截图与软参考宫格仍只作为承接输入，不拿来反向定义人物身份。裁脸图不能独立提供完整身体信息。**非身份参考（机甲、漫画纹理、道具、环境、姿势）也必须检查实际画面是否带可辨认人脸或完整同角色轮廓**：裁掉文字/水印不等于无脸，必须裁到只剩获授权维度（无脸、无第二人物）并用新 `asset_id` 登记派生图；原图只留作来源证据，不进入正式参考槽。
2. 为每张图建立对象、控制维度、时间范围、不继承项。用户指定的主参考在授权维度内为视觉事实，不用文字重建脸型、发型、衣服或背景；脸部在 H3 视频提示词中只引用参考图，不写任何五官/脸型/肤色描写（必要时只用非五官特征作短正向锚点，见 `references/authority-and-asset-states.md` §0）。**画风默认跟随主参考图自带画风**，未获用户明确要求时不写反向风格锁。允许用户明确要求的变化，记录冲突裁决；不凭技术偏好改动身份或场景。多角色作品缺少独立身份卡时，先补干净单人参考；没有该角色权威图时明确标记缺口和补图/生成计划，不拿别人的近景或单人图充当其身份依据。
3. 统一素材身份：源文件先用 `h3av assets add P --file <源文件> --kind source_video`（现有 `asset_manager.py`）登记进 `assets/manifest.json`，由清单管理 asset_id、路径、媒体类型、哈希与状态。在 `task/reference-map.json` 写实际素材、角色、`asset_id`、scopes、资产职责和 per_segment 绑定；存在 manifest 时每条参考权责必须带已登记 `asset_id`，`source` 必须与 manifest 路径一致。素材被修改或旧哈希失效时由生成器报错，不静默沿用旧凭证。共享 Core 启用时，同一权责写入现有 reference-registry，registry 决定权责，map 决定执行位置。字段、角色值及合法示例以 schema 和详细原文为准。短剧的 `reference_ids` 不要求 AI 逐 Job 手写：`drama_binding` 会按导演计划的画内角色、场景、道具、状态资产与 `effective_scope` 自动派生；`h3av assets needs P` 列出缺失/不可用资产及未获批状态，选定图后 `h3av assets fulfill P --requirement <ID> --file <IMG> --approve` 会登记并生成对应参考条目与 `<Picture N>` 标签，再由编译器分配实际槽位。派生条目只有在资产已登记进 manifest 与 reference-map 后才真正进入槽位；编译后核对 Job 上下文 `appearance_state_bindings`，`unbound_asset_ids` 非空表示声明状态尚未被模型接收，不能当作已绑定。
4. 同一人一个 Subject，编号不随位置变化；多人分别绑定身份/服装及初始空间关系。移动、遮挡、接触和后续站位要在导演时间轴中保持身份连续，禁止人物融合或无依据新增角色。
5. 身份图、服装状态、场景图、姿势参考、开场正式关键帧及运行时截图是不同用途。普通 Picture 不保证硬首帧；运行时截图须声明来源 Job、capture 与参考用途 authority；按源提示词时间轴预选1–9个本地秒数（timeline_grid），由 build 预留一个槽、Runner 自动拼图注入。截图只补充信息，不继承机位、不覆盖导演调度、不作 pins、不要求识图。不要机械截图比例或自动传递上一段姿态。正式首尾帧须对应实际 frame_conditions 和模式；没有预览草稿资产，只有已登记正式资产。
   **动作分镜参考（`action_storyboard`）**：复杂动作镜头由 `action_previsualization.status="required"` 经通用资产链路派生 `action_storyboard:<job_id>` 需求；用 `h3av assets produce P --requirement action_storyboard:<job_id> --prompt-file <FILE>` 生成动作分解宫格，AI 选图后 `h3av assets fulfill P --requirement action_storyboard:<job_id> --file <选定图> --approve`。`fulfill` 自动登记正式 `asset_kind: action_storyboard` 资产并写入 `task/reference-map.json`：`role: action_storyboard`、`keyframe_control: storyboard_panels`（单张关键接触姿态图用 `reference_images`）、`scope` / `effective_scope` 限定到对应 Job（如 `job:S01`；动作参考不默认继承到下一段，需复用就在该段显式 `per_segment` 绑定）、`controls` 写身体力学/间距/兵器轨迹/接触关系/反应姿态、`forbid` 写不覆盖身份/服装/场景权威。它永不写 `keyframe_control: native_keyframe`、`opening_keyframe`、`shot_id`/`time_position` 等时间关键帧字段，也不能放进首尾帧。来源凭据是正式资产 manifest 的文件 sha256，不存在预览回执或批准印章；动作参考只占普通 Picture 槽（`<Picture N>` 由编译器决定），不是硬首帧、不保证模型逐格复现动作。
   **多格专业导演分镜镜头控制（`storyboard_lineart`，仅显式绑定）**：默认没有任何线稿进入 H3。只有导演显式选中的多格 **Cinematic Storyboard Lineart**（`lineart_keyframes` 中同一 Job 至少 2 个有序 Panel）且确需该镜头复杂调度/构图控制时，才登记并写入 `reference-map.json`：经 `h3av assets needs P` 派生 `storyboard_lineart:<keyframe_id>`，`assets produce --prompt-file <FILE>` 生成、`assets fulfill --file <选定图> --approve` 自动登记 `LINEART-<keyframe_id>` 并写 `role: camera_composition`、`authority_dimensions: [camera_composition, staging_blocking]`、`scope`/`effective_scope` 限定到对应 Job、`source` 与 manifest 路径一致。线稿只提供以下有限权责，不把它当普通姿势图或真实关键帧：

   | 维度 | 分镜可以提供 |
   | --- | --- |
   | Camera | 机位、景别、镜头透视、运镜类型/方向/路径意图与落幅 |
   | Blocking | 多人站位、朝向、遮挡、空间调度、人物移动路径与目标站位 |
   | Composition | 跨格构图变化、主体与视觉焦点 |
   | Temporal layout | Shot 顺序、Panel 时间范围与节奏规划（不是硬时间轴） |
   | Continuity | 人物位置、动作、机位与前后格承接 |

   `controls` 只写上述维度与各格身体状态/重心；`forbid` 明确写不继承黑白线稿画风/铅笔墨线/纸张/分格/边框/标注/编号/红蓝绿箭头/运动箭头，不覆盖人物身份/脸部/发型/服装/鞋履、场景材质、灯光、道具外观。分镜不是硬时间轴：Panel 时间码、镜头切换与运镜落幅意图用于规划和提示词编排，但实际镜头顺序、时间、运镜执行、动作与切镜仍由正式提示词和源视频/时间锚点承接，不能宣称 H3 会按宫格精确切镜或按每格时间码执行。分镜只占普通 Picture 槽，不写 `keyframe_control`/`shot_id`/`time_position` 等关键帧字段，不作首尾帧、不做 Opening Hero，不得登记为 `pose_structure`；不得自动把所有分镜绑定到所有 Shot 或为每个 Shot 预留槽位。参考槽不足时优先保留身份/场景权威和真正绑定的关键帧，在导演层合并或移除次要图并用文字补足；不得静默漏绑。H3 提示词固定按 `skills/storyboard-lineart/SKILL.md`「H3 输入：显式选择才绑定」写 `cinematic multi-panel storyboard and camera-blocking reference only`，只取 Camera/Blocking/Composition/Temporal layout/Continuity 五类规划、禁止分镜画风/分格/箭头/标注色，并逐镜覆盖鞋服/身份等冲突项；不得自拟简称。未写入 `reference-map.json` 的分镜不进入模型；多格分镜不要求全 Shot 覆盖率，也不做二次拼版。
   **生成图片时的输入容量与权责**：生图后端一次接收全部图片输入，总数上限由 `image_engine_adapter.describe_reference_capabilities` 给出（当前 Qwen 路线为 `tools/gen_image.py` 的 16）。`assets produce` 复用通用 `gen_image` 能力；超限时由导演/IMAGE_GEN 按本镜风险减少输入参考，不靠截断或偷偷换引擎。用于提示词描述的 `reference-resolution.json` 权责（role/controls/forbid）不自动成为新资产的权威；新生成的正式资产必须经 `assets fulfill` 登记后才进入 `reference-map.json`。
6. 执行绑定由脚本派生：动作迁移的 `master/transfer-plan.json` 派生每段 `source_start/end`、`video_ref` 与 `segment-plan.json`；manifest 与实际 policy 决定是否改用已登记的净化/姿态/遮罩引导视频。AI 不重复手填 `source_video`、场景级 `video_ref` 或派生计划。
7. `motion_transfer` 必须在 `reference-map.json` 根字段（或 `task/motion-reference-policy.json`）声明 `motion_reference_policy`：六个 transfer_* 布尔权责、`background_risk`、`mitigation`、`mitigation_note`；高风险缓解必须给出实际处理并登记的 `mitigation_asset_id`，否则按能力缺失报告，不能只靠提示词声称不会继承源背景。
8. 逐 Job 核对实际槽序及作用范围，发现同维度争权、素材缺失、类型与能力不匹配或授权不清先交导演/用户裁决。脚本在 design/capability 阶段检查未注册 asset_id、ID 不一致、路径/哈希失效与参考权责是否传入执行配置；语义冲突在落笔时解决。不得靠关键词判断外观与空间自洽。

## 角色选择

identity_costume：人物身份/服装；world_master：用户指定的完整视觉世界；environment：环境；pose_structure：姿态结构；camera_composition：构图；style：画风；prop：道具；opening_hero_keyframe：有明确职责的正式开场资产；action_storyboard：已批准动作宫格/关键动作姿态的软参考（有限权责，见执行卡第 5 条）。运行时参考与旧角色名的合法形状查原文和当前 schema，不自行创造枚举。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/authority-and-asset-states.md](references/authority-and-asset-states.md) | 图片权威、角色枚举、增强、资产版本与逐维职责（§0–1.7） |
| [references/binding-and-delivery.md](references/binding-and-delivery.md) | 实际看图、冲突处理、槽位与交付（§2–4） |
| [references/multi-person.md](references/multi-person.md) | 多人身份、空间关系与防融合（§5） |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

## DICI 能力接口

| 项 | 内容 |
|---|---|
| capabilities | `reference.authority_mapping`、`video.condition.first_frame`、`video.condition.soft_reference`、`video.condition.timed_keyframe`、`video.condition.runtime_ref`、`video.condition.motion_reference_mitigation` |
| input_contract | `asset_inventory`、`director_intent` |
| output_contract | `reference_map`、`reference_resolution` |
| script_dependencies | `templates/build.py` |
| does_not_own | 资产生成、模型运行时选择、镜头设计、付费授权 |

导演请求 `video.condition.first_frame` 时，本 Skill 只登记开场图的身份权与开场姿态权；能否成为原生首帧由模型 Profile 和构建器共同校验。请求 `video.condition.soft_reference` 时只能登记为普通 Picture，不得对用户声称“第一帧已锁定”。两种语义必须在 `reference-map` 分条登记、分别接线。


