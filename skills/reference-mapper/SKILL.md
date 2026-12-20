---
name: reference-mapper
description: Inspect actual reference assets and assign explicit identity, world, costume, pose, camera, prop and continuity authority before video design or prompting.
---

# 参考图权责映射

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


## 阶段执行卡

写词前查看 DICI 逐 Job 的 `picture_budget`、`picture_assets`、`picture_order`、`picture_roles`。先算本次实际选择的工作流可用槽，再按本镜失败代价取舍。资产库、用于制作分镜的母图、获批预演、正式发送的 Picture 分开记录。只用于制作预演的图不重复占槽；必须独立锁定的人物和场景保留原权威。未用满合法，容量未知须查实际工作流。超限回到 per_segment 或改用受支持的控制方式，核对输入顺序再编译，禁止截断、隐式捆绑或偷偷换引擎。

1. 根据用户提供的素材身份、权责、导演计划与文件事实登记参考，未经用户明确要求禁止 AI 识图。无法从文字确定的关键素材身份由用户说明；不凭文件名猜测。不得读取运行时生成截图或软参考宫格做 AI 视觉审查，也不寻找其他视觉 AI；短剧生成前的真实图片分镜预演按 `IMAGE_GEN.md` 交用户逐页确认，不写入正式 reference-map。裁脸图不能独立提供完整身体信息。
2. 为每张图建立对象、控制维度、时间范围、不继承项。用户指定的主参考在授权维度内为视觉事实，不用文字重建脸型、发型、衣服或背景。允许用户明确要求的变化，记录冲突裁决；不凭技术偏好改动身份或场景。
3. 统一素材身份：源文件先用 `h3av assets add P --file <源文件> --kind source_video`（现有 `asset_manager.py`）登记进 `assets/manifest.json`，由清单管理 asset_id、路径、媒体类型、哈希与状态。在 `task/reference-map.json` 写实际素材、角色、`asset_id`、scopes、资产职责和 per_segment 绑定；存在 manifest 时每条参考权责必须带已登记 `asset_id`，`source` 必须与 manifest 路径一致。素材被修改或旧哈希失效时由生成器报错，不静默沿用旧凭证。共享 Core 启用时，同一权责写入现有 reference-registry，registry 决定权责，map 决定执行位置。字段、角色值及合法示例以 schema 和详细原文为准。
4. 同一人一个 Subject，编号不随位置变化；多人分别绑定身份/服装及初始空间关系。移动、遮挡、接触和后续站位要在导演时间轴中保持身份连续，禁止人物融合或无依据新增角色。
5. 身份图、服装状态、场景图、姿势参考、开场正式关键帧及运行时截图是不同用途。普通 Picture 不保证硬首帧；运行时截图须声明来源 Job、capture 与参考用途 authority；按源提示词时间轴预选1–9个本地秒数（timeline_grid），由 build 预留一个槽、Runner 自动拼图注入。截图只补充信息，不继承机位、不覆盖导演调度、不作 pins、不要求识图。不要机械截图比例或自动传递上一段姿态。正式首尾帧须对应实际 frame_conditions 和模式；预演草稿不登记为权威。
   **动作分镜参考（`action_storyboard`）**：只有在 `task/storyboard-preview.json` 已批准后才把 `pack.json` 里 `action_montages[]` 的动作宫格（或动作时刻静帧）用 `h3av assets add P --file previews/storyboard/<pack>/action-<job>-shotNN.png --kind action_storyboard` 登记为正式资产，再写入 `task/reference-map.json`：`role: action_storyboard`、`keyframe_control: storyboard_panels`（单张关键接触姿态图用 `reference_images`）、`scope` / `effective_scope` 限定到对应 Job（如 `job:S01`；动作参考不默认继承到下一段，需复用就在该段显式 `per_segment` 绑定）、`controls` 写身体力学/间距/兵器轨迹/接触关系/反应姿态、`forbid` 写不覆盖身份/服装/场景权威。它永不写 `keyframe_control: native_keyframe`、`opening_keyframe`、`shot_id`/`time_position` 等时间关键帧字段，也不能放进首尾帧。来源凭据是已批准回执的图片哈希（`action_montages[].sha256` 或 `shots[].sha256`）；未审阅图片不登记。动作参考只占普通 Picture 槽（`<Picture N>` 由编译器决定），不是硬首帧、不保证模型逐格复现动作。
   **分镜预演的图片输入容量与权责**：预演静帧由图片后端一次接收全部图片输入——本 Job 的普通参考、原生首尾帧、运行时承接图（占原参考槽位）、上游静帧——每张各占一个输入位，总数上限由 `image_engine_adapter.describe_reference_capabilities` 给出（当前 Qwen 路线为 `tools/gen_image.py` 的 16）。预演脚本在启动引擎前核对总数，超限报 `E_VISUAL_REFERENCE_CAPACITY` 并列出各类占用，不自动丢任何参考；超限时由导演按本镜风险决定减哪条依赖或参考，再回到映射调整，不靠截断或偷偷换引擎。上游静帧与承接图只是预演期的辅助输入：编译器把每张输入的权责（取自 `reference-resolution.json` 里已声明的 role / controls / forbid）写进实际生图提示词，它们不登记进 `reference-map.json`，不成为身份、服装或场景权威；跨 Job 借静帧辅助生图也不同于跨 Job 借宫格满足 `required_model_input`。
6. 执行绑定由脚本派生：动作迁移的 `master/transfer-plan.json` 派生每段 `source_start/end`、`video_ref` 与 `segment-plan.json`；manifest 与实际 policy 决定是否改用已登记的净化/姿态/遮罩引导视频。AI 不重复手填 `source_video`、场景级 `video_ref` 或派生计划。
7. `motion_transfer` 必须在 `reference-map.json` 根字段（或 `task/motion-reference-policy.json`）声明 `motion_reference_policy`：六个 transfer_* 布尔权责、`background_risk`、`mitigation`、`mitigation_note`；高风险缓解必须给出实际处理并登记的 `mitigation_asset_id`，否则按能力缺失报告，不能只靠提示词声称不会继承源背景。
8. 逐 Job 核对实际槽序及作用范围，发现同维度争权、素材缺失、类型与能力不匹配或授权不清先交导演/用户裁决。脚本在 design/capability 阶段检查未注册 asset_id、ID 不一致、路径/哈希失效与参考权责是否传入执行配置；语义冲突进入 G2/G3 审核。不得靠关键词判断外观与空间自洽。

## 角色选择

identity_costume：人物身份/服装；world_master：用户指定的完整视觉世界；environment：环境；pose_structure：姿态结构；camera_composition：构图；style：画风；prop：道具；opening_hero_keyframe：有明确职责的正式开场资产；action_storyboard：已批准动作宫格/关键动作姿态的软参考（有限权责，见执行卡第 5 条）。运行时参考与旧角色名的合法形状查原文和当前 schema，不自行创造枚举。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/authority-and-asset-states.md](references/authority-and-asset-states.md) | 图片权威、角色枚举、增强、资产版本与逐维职责（§0–1.7） |
| [references/binding-and-delivery.md](references/binding-and-delivery.md) | 实际看图、冲突处理、槽位与交付（§2–4） |
| [references/multi-person.md](references/multi-person.md) | 多人身份、空间关系与防融合（§5） |

先读核心执行卡，再读取当前任务适用的详细原文；执行卡不是完整专业知识。已有视频工程用 `reading plan --project P --stage design` 定位，`reading page` 按原文行号续读。参考图映射在 prompts 阶段也可回查。尚未建工程时直接按上表打开适用章节。v2 的适用原文由阶段回执绑定来源身份，不自动全文注入；v1 保留全部旧正文覆盖。与根 SKILL.md 的现行版本口径冲突时以根入口和现有实际合同为准；不要恢复已退役的额外门禁。

## DICI 能力接口

| 项 | 内容 |
|---|---|
| capabilities | `reference.authority_mapping`、`video.condition.first_frame`、`video.condition.soft_reference`、`video.condition.timed_keyframe`、`video.condition.runtime_ref`、`video.condition.motion_reference_mitigation` |
| input_contract | `asset_inventory`、`director_intent` |
| output_contract | `reference_map`、`reference_resolution` |
| script_dependencies | `templates/build.py` |
| does_not_own | 资产生成、模型运行时选择、镜头设计、付费授权 |

导演请求 `video.condition.first_frame` 时，本 Skill 只登记开场图的身份权与开场姿态权；能否成为原生首帧由模型 Profile 和构建器共同校验。请求 `video.condition.soft_reference` 时只能登记为普通 Picture，不得对用户声称“第一帧已锁定”。两种语义必须在 `reference-map` 分条登记、分别接线。


