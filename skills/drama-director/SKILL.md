---
name: drama-director
description: Direct an established story into a complete episode, authoritative Scene timeline and executable H3 Jobs. Co-design acting, dialogue, blocking, camera, composition, editing and sound.
---

# 短剧导演

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。

**角色来自外部角色图库时**：图库设定卡（含标题文字、三视图分格、信息条、边框或灰底）就是标准 `character_sheet` 设定板。用户确认选角前只作选角与设计底稿、不写入参考绑定；确认后可直接登记为单人身份参考（参考加载用），但 H3 提示词 Look Block 必须写清障句（灰棚/分格/标签/信息条不继承，见 `skills/asset-art-director/references/character-design-sheet.md`）。只有消费端需要单一干净视角（Galgame 立绘、表情差分、派生首帧底稿）时，才按 `skills/novel-to-assets/references/character-library-casting.md` 产出无文字、无排版条、无边框、无分镜格的干净角色图再登记。


**首帧准备必做**：先定义实际第一帧的身体/表演状态、摄影高度与距离、透视、空间关系、视线及连续状态，再进入后续动作。舞蹈 storyboard.segments[].entry_preparation、短剧 scenes[].jobs[].entry_preparation 为生成起点唯一决策；内部 Shot 仍设计自己的开场状态，不重复强制生图。开场/新场/新观察角度可按需设计特别首帧；后续优先从 Scene 时钟、blocking.state_timeline、handoff_in/out 和 continuity_mode 继承。换机位或反应镜头不能重置姿态、眼睛、道具、位置、视线、对白进度和表演状态。同镜头续接允许重构或派生目标首帧用于还原接缝，但不能重新入戏；后续非继承策略记录 boundary_tradeoff。用已有状态、用户描述或实际证据评估原图；未知合法，未经用户明确要求禁止 AI 识图。四种策略及复杂图生图执行条件见仓库根 `references/entry-preparation.md`。


## 阶段执行卡

1. 接收完整故事/剧本或 story/00-package.md。只有一句话、角色素材或片段先进入 story-developer，不能直接补故事后列 Job。保留用户原文事实、改编忠实度、人物资产与未确认假设。
2. 按[节奏与兑现](references/short-drama-directing.md#节奏与兑现)落实整集风格。先按 [DIRECTING.md §5A](../../references/film-directing-knowledge/DIRECTING.md) 从人物目标、信息差、行动策略和观众认知发现艺术机会；重要戏剧支点按需比较不同表演、观看与听觉实现，试演完整戏剧块并回到全集。把潜台词变为具体行为变化，不用“眼神复杂、电影感推镜”替代导演判断。以整集为创作单位，先确定导演命题、故事模型、作品形态、观众认知和信息释放，并在 `director_intent`（或兼容的 `episode_engine.rhythm_preference` / `style_brief`）记录总导演风格与节奏策略；用户明确选择优先，未指定时由总导演结合作品、受众与原作决定，不自动套用 `payoff` 或任何默认风格。快慢、静动、固定/运动与配乐密度必须服务该选择，不设艺术配额。作品有超自然、机甲或特摄规则时，在 `director_intent.execution_intent` 写清世界规则与冲击帧/变速策略（精确帧级顿帧/冲击帧只在成片审核后走编辑路线，不默认与模型生成叠加）。
3. 在 task/drama/drama-plan.json（drama-director-plan/v2）组织 Scene → Shot → Job。Scene 的 scene_timeline 是唯一时钟，七轨 actor/performance/dialogue/reaction/camera/composition/sound 允许真实重叠；Job 局部时间由编译器派生，不手写第二套时间轴。Shot 是导演剪辑单位，Job 是生成窗口，可包含多个镜头。**复杂动作镜头**（双人兵器交锋、群战、高速连续攻防、机甲近身战、变身/合体/机械展开、大规模魔法释放、复杂爆炸与破坏等）由导演在对应 Shot 上声明 `action_previsualization`：`required: true`、`reason`（动作类型/理由）、`moments[]`（每个 `id` / `scene_time`（Scene 时钟）/ `purpose`，可选 `note` / `state_ref`（本 Scene 状态快照 `state_id`）/ `camera_ref`（本 Scene `camera_events[].event_id`）/ `depends_on[{moment_id, inherit[]}]`（依赖 DAG，`inherit` 取 `pose/blocking/equipment/damage/environment/camera`，拒绝循环、未来依赖、未知 ID；项也可写 `{source, inherit}` 指向跨 Shot / 跨 Job 的上游静帧））、`delivery.control`（`storyboard_panels`=动作宫格，或 `reference_images`=单张关键接触姿态图）、`delivery.required_model_input: true`。动作节点数量与选点由导演决定（数量不限，至少 1 个；单张动作宫格最多九格，超过九个节点时 `pack` 按 Scene 时钟顺序拆成多张 `action-<job>-shotNN-01.png`、`-02.png`…，绑定校验合并各页覆盖全部节点），`scene_time` 必须落在该 Shot 与所属 Job 的 Scene 时间区间内；普通对白、普通行走不写，不由脚本按关键词判断复杂度。`purpose` 除 `preparation/windup/dash/weapon_contact/contact/impact_reaction/recoil/recovery/finish/other` 外，高速连续攻防还可用 `disengage`（借力脱离）、`reposition`（换位）、`reacquire`（重新锁定）、`cast_release`（移动施法释放）、`false_finish`（假性结束）；阶段允许重叠，脱离动作可直接成为下一击预备，只给需要控制收益的时刻出图。**武打、特效与特摄**（可选，按需声明）：有实质对抗的 Scene 在 `scenes[].combat_events` 写攻防链（`CBT-*`，可选六阶段 `phases`：`stimulus`/`preparation`/`drive`/`contact`/`impact`/`recovery`，写清触发、支点、接触点、`outcome` 与后续）；有特效/特摄的 Scene 在 `scenes[].vfx_events` 写 `VFX-*`（`trigger_ref` 指向真实触发事件，`layer` 用 L1 前景到 L6 大环境六层，写清 `source`/`behavior`/`attached_to`）。兵器与关键实体在 `blocking.prop_states` 登记唯一 `asset_id`、`holder`、`grip`、`state` 及 `droppable`/`transferable`/`holsterable`/`breakable`/`vfx_attached`；机甲部件损伤与战损复用 `asset-registry` 状态版本（`variant_of`/`state_key`/`effective_scope`）与 `blocking.state_timeline` 继承，不另建机甲资产库或独立动作/特效母稿。判断方法按需读 L2 `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md`、`VFX-DIRECTING.md`；`references/style-packs/` 属 L3 风格层、默认隔离，须项目 `knowledge_policy.select` 显式选择并在对应镜头 `knowledge_refs` 声明后才加载；普通文戏不写这些字段。
4. 先读取共享 `skills/h3-camera-director/SKILL.md` 及适用详细原文；固定机位仍是需要理由、物理观察位置和构图的摄影决策。短剧不另建摄影文件。在同一次导演判断中落实角色目标、刺激、动作、反应、站位、视线、构图、摄影机起点/触发/路径/落幅、声源及信息揭示。画面为何这样取景、全片视觉母题/跨镜尺度/色彩叙事按需读 `references/film-directing-knowledge/COMPOSITION.md`、`VISUAL-NARRATIVE.md`（L2，先项目 `knowledge_policy.select`）；分镜静帧的三层画面意图可写进 Shot 的可选 `still_design`（不强制填写）。每一场都能解释人物行动和观众理解的因果关系。
5. 设计原生声画：voice_profiles 固定跨 Job 的声线；每句对白有明确 speaker/vocal_mode/delivery，音画同步与画外方向来自计划。涉及心理活动先决定无声表演或私人 voiceover，独白不泄露给其他人物、不驱动口型；混合对白按实际时间窗处理。详细听觉权责及 H3 句式见 audio-direction.md §2.1 和 sound-and-language.md §7.1。环境声、动作音、画内音乐、观众配乐区分，不假定后期配音或前一 Job 自动继承声音。战斗/特效场景的 `sound_events` 用 `trigger_ref` 指向对应 `CBT-*`/`VFX-*`（蓄力、位移、接触、炮击、环境破坏、结束余声），对白清晰优先；H3 原生对白与拟音分轨（或项目实际接入的音频制作能力）按工程实际音频能力选择，不强制统一音频引擎。
6. 多镜或多 Job 的 Scene 用 `blocking.state_timeline` 登记持续世界状态（时间点、人物位置/姿态/支撑/朝向、道具、事件依据）；仅在状态改变或跨越动作的边界需要新快照，其他时间继承。Job 的 handoff 身体/道具视图由编译器取 Scene 状态，禁止写第二套冲突状态。同场景连续 Job 明确 `continuity_anchor`，按真实 reference-map、目标机位关键帧、AddGuide 或用户已接受的文字软约束取舍；不默认为文字。普通参考不是硬首帧，换机位不得把旧机位硬钉。先比较合并 Job 的可行性。分镜预演按 `AGENT_ROUTE_GUIDE.md` 的 scope 边界与 `IMAGE_GEN.md` 执行：`delivery_scope=generate` 短剧在提示词 G2/G3 复核通过并 `h3av build` 得到当前 `project.json` 后、进入 `h3av check --stage build` / `h3av run` 前，经已注册图片适配层完成全部计划镜头真实预演、纯图宫格与用户看图确认，签发 `task/storyboard-preview.json`；缺失、过期或未确认由合同阻断；`design_only`/`prompts` 不强制且不启动引擎。预演不取代文字导演计划，不自动升格为首帧。声明了 `action_previsualization` 的 Shot，预演按每个动作节点各出一张真实静帧，`pack` 合成 Job 专用纯图动作宫格（`action_montages`）；批准后须将动作宫格登记为 `action_storyboard` 参考、按 `<Picture N>` 写用法并重新 build/pack/approve，才能通过 `check --stage build` 与 `h3av run`（流程见 `IMAGE_GEN.md`，有限权责见 `core/quality/reference-authority.md`）。动作宫格不是硬首帧、不是身份/服装/场景权威；强制输入动作参考不等于强制模型逐格复现；精确帧级顿帧/冲击帧若导演要求，只能在成片审核后走编辑路线，不默认与模型生成叠加。
7. 完成设计后用 h3av check --stage design。写好整集母稿与每 Job 上下文，主窗口忠实编译 H3 正文；写正文前读取 `director_intent`（或兼容的 episode_engine.rhythm_preference 与 style_brief）及其版本指纹，按已声明的表演、镜头、声音与节奏策略落笔，不得擅自替换风格或套用无关模板；`declared=false` 时先由总导演补充决策。G1 由主窗口自审，G2 按批和 G3 全片交独立审稿人，只评提示词艺术性，不看图，不逐镜交表。L0–L3 由主窗口在 G1 核对，无法独立复核时 G2/G3 记 `NOT_RUN`（已审但独立性无法验证记 `UNVERIFIED`）；声明了 `visual_continuity` 的镜头也在 G1 核对：上游 `shot_id` 存在（跨 Scene 重名时带 `scene_id`）、上游是动作镜头时写明 `moment: action:<id>`、没有用图片依赖去传递本应由状态时间轴承载的状态。drama_session.py 仅是用户明确授权的可选实验，不是正常流程。未运行、未验证或待修复如实记录，不以文件存在替代成片验收。

**跨镜头画面连续性（分镜预演的图片依赖）**：预演以单张静帧为生成单位，永久资产每次重传，上游静帧只按声明的维度被有限继承。是否声明由导演按画面连续性风险判断，写在 Shot 的 `visual_continuity` 上（`depends_on[{source: {scene_id?, shot_id, moment?}, inherit[]}]`，可配 `still_time` / `state_ref` 钉住这张静帧的时刻与状态；只给某个动作时刻加上游时写在该 moment 的 `depends_on` 里）；脚本不按关键词推断，编译器只做寻址换算与维度收窄。发生换装、受伤、换武器、换场景、时间跳跃之后，旧静帧不再是画面锚点——连续性交给 `blocking.state_timeline` 与状态资产，必要时先准备事件之后状态的正式状态图。

| 情形 | 是否声明图片依赖 | 写法要点 |
|---|---|---|
| 同一动作跨镜延续（上一镜的动作在本镜继续） | 声明 | 上游是动作镜头时用 `moment: action:<id>` 指到具体时刻；`inherit` 写 `pose` / `blocking` |
| 受伤、换装、换武器之后的第一镜 | 只借姿态 / 机位 | 持续维度由状态时间轴与状态资产给出；上游早于事件时，编译器会剔除已被改变的维度并记录原因 |
| 同一 Scene 内回到此前的场景或机位 | 按需声明 | 通常 `environment` / `camera`；位置与道具以当前状态快照为准 |
| 借用另一个 Scene 的上游静帧 | 谨慎 | 跨 Scene 只能借 `pose` / `camera`；伤痕、装备、环境由本 Scene 的时间轴与状态资产承载 |
| 换机位、反应镜头、同场景新角度 | 不声明 | 姿态与位置来自同一世界状态快照，构图由本镜设计，不继承上游裁切 |
| 硬切、时间跳跃、换场景 | 不声明 | 断开图片依赖、保留世界状态，由状态时间轴与新场景资产接管 |
| 倒叙 / 闪回的制作依赖 | 允许 | 依赖只要求无环，不要求故事时间先后；上游晚于下游也可以 |
| 镜头级静帧需要一个明确的代表性时刻 | 写 `still_time` 或 `state_ref` | hero 未钉住时刻时世界状态记为未解析，不会自动借用镜头起点的状态 |

普通镜头每个 Shot 只有一张镜头级静帧：不写 `moment` 就是它，`entry / hero / exit` 没有图可指。声明了 `depends_on` 的动作镜头，镜头级的 `pose / blocking / camera` 只到达它最早的动作时刻。

**知识查询**：按具体戏剧问题用 `knowledge search --library drama` 查场面调度、叙事、声音和摄影方法；用 `--library performance` 查具体微表情/可见表演，用 `--library camera` 查物理机位，需要武打/特效时用 `--library combat` 查 L2 武打动作链、兵器/机甲实体与特效层次（`--project P` 下 excluded 命中会跳过）；L3 风格包默认隔离，只有项目 `knowledge_policy.select` 显式选择后才进入相关知识/镜头上下文。原文读取后再落实到 Scene 时间轴。69 KB 的 drama-plan-v2.schema.json 不需要作为叙事知识全文注入；写字段时查对应结构，完整设计由现有 schema/阶段合同核验。

## 交付及原有权威

权威链：用户合同 → 原始故事/Canon → task/drama/drama-plan.json → 逐 Job 编译上下文 → prompts/jobNN.md。重大决策与素材依据沿用现有文件。至少保留 task/episode-master.md、适用参考映射、能力登记及审核证据；精确清单见原文 §12 与现有 schema。旧导演计划仅迁移，不继承旧批准。纯设计/提示词不强制生成；实际构建和生成仍按 DICI、引擎锁及明确授权。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/episode-workflow.md](references/episode-workflow.md) | 上游故事、独立审核、整集创作、权威链（§1–4） |
| [references/dramatic-design.md](references/dramatic-design.md) | 戏剧命题、七轨时间轴、表演、摄影及声音（§5–7） |
| [references/delivery-and-review.md](references/delivery-and-review.md) | Core、知识研究、旧计划迁移、提示词与交付（§8–12） |

先读核心执行卡，再读取当前任务适用的详细原文；执行卡不是完整专业知识。已有视频工程用 `reading plan --project P --stage design` 定位，`reading page` 按原文行号续读。参考图映射在 prompts 阶段也可回查。尚未建工程时直接按上表打开适用章节。v2 的适用原文由阶段回执绑定来源身份，不自动全文注入；v1 保留全部旧正文覆盖。与根 SKILL.md 的现行版本口径冲突时以根入口和现有实际合同为准；不要恢复已退役的额外门禁。

## 能力交接（DICI）

`drama-plan.json` 成立后，把 Job 级的功能需求写成 `task/capability-requests.json`：人物/场景/道具锚点、开场英雄特写、身份与服装参考、硬首帧/软参考、原生时间码关键帧、模型路线校验/编译、字幕与合并。每条只写能力 ID、`hard/preferred/optional`、输入资产、标准产物与下游；不写节点号、工作流文件名、Tela 参数或 `build-config`。

**Scene/Shot/Job 的戏剧调度、分镜设计与表演判断是导演主权，不写成 capability request。** 模型路线由 AI 导演选，请求只要求脚本校验并编译 `model-plan`。

运行 `python scripts/h3av.py capability resolve --request task/capability-requests.json --out task/capability-resolution.json --strict`。硬要求被 `blocked/unknown` 时不得写最终提示词或进入编译；`needs_confirmation` 必须先取得用户对付费/发布的明确答复。短剧导演保留 Scene/Shot/Job 的戏剧调度主权，不替功能 Skill 决定图像模型、引擎或工作流。

## 共享素材 / 时长 / 审核规则

- 角色、场景、开场关键帧等素材统一登记 `assets/manifest.json`（`h3av assets add`），`reference-map.json` 用 `asset_id` 声明身份/服装/世界权责；上游设计或素材变化后运行 `h3av capability sync --project P --generate-config` 自动刷新并使受影响凭证失效，不让 AI 手动记忆 discover→resolve→decisions-check 命令串。
- 生成时长与交付时长分离：`target_seconds` 是导演目标，引擎网格生成帧数与 `postprocess.trim_to_target` 裁切帧由脚本派生，最终审片针对裁切后成片；跨段参考帧取实际保留尾帧，固定帧率帧级量化误差如实记录。
- 对白短剧审核重点是台词、口型、说话人状态与叙事连续性，不设全任务统一 ±1s 时间差阈值；脚本只算实际时间差，`film_review --timeline` 抽 1fps 概览/台词口型定点/局部 4fps 密帧（单表最多 9 格），无视觉识别时明确标记视觉未执行，不自动判通过。

局部返修查 references/episode-workflow.md 末节。成片先按根目录 references/film-review-policy.md 分流，需取舍时按 USAGE.md 的 edit 流程生成并复核候选。

## 落笔与交付
先读 references/episode-workflow.md 的逐镜核对要求。生成上下文后，先修 picture_issues，再按 picture_slots 写本段正文。短剧真实分镜预演按 `AGENT_ROUTE_GUIDE.md` 的 scope 表和 `IMAGE_GEN.md` 执行：`delivery_scope=generate` 时，`h3av build` 后经图片能力适配层完成全部计划镜头真实预演、纯图宫格、逐镜视觉核对并 `approve` 签发 `task/storyboard-preview.json`，才能通过 `h3av check --stage build` 与 `h3av run`；`design_only`/`prompts` 不强制且不启动引擎。`h3av storyboard` 文字/参数核对板仅辅助，不能用传参表或示意卡代替真实图片宫格与独立判断。禁止填充占位图、删除人物绑定、扩大全片作用域、修改工程依赖绕过检查。
