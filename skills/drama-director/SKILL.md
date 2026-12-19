---
name: drama-director
description: Direct an established story into a complete episode, authoritative Scene timeline and executable H3 Jobs. Co-design acting, dialogue, blocking, camera, composition, editing and sound.
---

# 短剧导演

**已有图默认继承，不重绘视觉设计。** 仅用户明确要求或已获授权的特殊剧情确需改变外观/世界状态时，才改变指定维度；没有现成合格目标图时，必须先用原始权威图（必要时附当前状态图）走现有图生图框架，生成并登记正式状态参考，再供视频或 Galgame 使用。禁止仅靠视频正文重新设定既有款式、颜色、妆发或持续性伤妆。已有合格目标状态图直接复用；普通姿态、运镜、表情和构图变化不等于外观变化。 详细规则见仓库根 `core/quality/reference-authority.md`。

**角色来自外部角色图库时**：图库设定卡（含标题文字、三视图分格、边框或排版条）只作选角与设计底稿，不是可直接使用的身份参考；用户确认选角后，先按 `skills/novel-to-assets/references/character-library-casting.md` 产出无文字、无排版条、无边框、无分镜格的干净角色图并登记权威参考，再进入导演计划与提示词。


**首帧准备必做**：先定义实际第一帧的身体/表演状态、摄影高度与距离、透视、空间关系、视线及连续状态，再进入后续动作。舞蹈 storyboard.segments[].entry_preparation、短剧 scenes[].jobs[].entry_preparation 为生成起点唯一决策；内部 Shot 仍设计自己的开场状态，不重复强制生图。开场/新场/新观察角度可按需设计特别首帧；后续优先从 Scene 时钟、blocking.state_timeline、handoff_in/out 和 continuity_mode 继承。换机位或反应镜头不能重置姿态、眼睛、道具、位置、视线、对白进度和表演状态。同镜头续接允许重构或派生目标首帧用于还原接缝，但不能重新入戏；后续非继承策略记录 boundary_tradeoff。用已有状态、用户描述或实际证据评估原图；未知合法，不强制 AI 识图。四种策略及复杂图生图执行条件见仓库根 `references/entry-preparation.md`。


## 阶段执行卡

1. 接收完整故事/剧本或 story/00-package.md。只有一句话、角色素材或片段先进入 story-developer，不能直接补故事后列 Job。保留用户原文事实、改编忠实度、人物资产与未确认假设。
2. 按[节奏与兑现](references/short-drama-directing.md#节奏与兑现)落实整集风格。先按 [DIRECTING.md §5A](../../references/film-directing-knowledge/DIRECTING.md) 从人物目标、信息差、行动策略和观众认知发现艺术机会；重要戏剧支点按需比较不同表演、观看与听觉实现，试演完整戏剧块并回到全集。把潜台词变为具体行为变化，不用“眼神复杂、电影感推镜”替代导演判断。以整集为创作单位，先确定导演命题、故事模型、作品形态、观众认知和信息释放，并在 `director_intent`（或兼容的 `episode_engine.rhythm_preference` / `style_brief`）记录总导演风格与节奏策略；用户明确选择优先，未指定时由总导演结合作品、受众与原作决定，不自动套用 `payoff` 或任何默认风格。快慢、静动、固定/运动与配乐密度必须服务该选择，不设艺术配额。
3. 在 task/drama/drama-plan.json（drama-director-plan/v2）组织 Scene → Shot → Job。Scene 的 scene_timeline 是唯一时钟，七轨 actor/performance/dialogue/reaction/camera/composition/sound 允许真实重叠；Job 局部时间由编译器派生，不手写第二套时间轴。Shot 是导演剪辑单位，Job 是生成窗口，可包含多个镜头。
4. 先读取共享 `skills/h3-camera-director/SKILL.md` 及适用详细原文；固定机位仍是需要理由、物理观察位置和构图的摄影决策。短剧不另建摄影文件。在同一次导演判断中落实角色目标、刺激、动作、反应、站位、视线、构图、摄影机起点/触发/路径/落幅、声源及信息揭示。每一场都能解释人物行动和观众理解的因果关系。
5. 设计原生声画：voice_profiles 固定跨 Job 的声线；每句对白有明确 speaker/vocal_mode/delivery，音画同步与画外方向来自计划。涉及心理活动先决定无声表演或私人 voiceover，独白不泄露给其他人物、不驱动口型；混合对白按实际时间窗处理。详细听觉权责及 H3 句式见 audio-direction.md §2.1 和 sound-and-language.md §7.1。环境声、动作音、画内音乐、观众配乐区分，不假定后期配音或前一 Job 自动继承声音。
6. 多镜或多 Job 的 Scene 用 `blocking.state_timeline` 登记持续世界状态（时间点、人物位置/姿态/支撑/朝向、道具、事件依据）；仅在状态改变或跨越动作的边界需要新快照，其他时间继承。Job 的 handoff 身体/道具视图由编译器取 Scene 状态，禁止写第二套冲突状态。同场景连续 Job 明确 `continuity_anchor`，按真实 reference-map、目标机位关键帧、AddGuide 或用户已接受的文字软约束取舍；不默认为文字。普通参考不是硬首帧，换机位不得把旧机位硬钉。先比较合并 Job 的可行性。分镜预演按 `IMAGE_GEN.md` 执行：短剧在提示词 G2/G3 独立复核通过并 `h3av build` 得到最新 `project.json` 后、进入 `h3av check --stage build` / `h3av run` 前，必须用本地 Qwen 图像引擎按全部计划镜头生成真实预演图、合成纯图片宫格并完成视觉确认，签发 `task/storyboard-preview.json`；缺失、过期或未确认会被执行门禁阻断。预演不取代文字导演计划，不自动升格为首帧。
7. 完成设计后用 h3av check --stage design。写好整集母稿与每 Job 上下文，主窗口忠实编译 H3 正文；写正文前读取 `director_intent`（或兼容的 episode_engine.rhythm_preference 与 style_brief）及其版本指纹，按已声明的表演、镜头、声音与节奏策略落笔，不得擅自替换风格或套用无关模板；`declared=false` 时先由总导演补充决策。G1 由主窗口自审，G2 逐镜和 G3 全片必须交独立子代理或独立会话。按 audit-basis 的 L0–L3 分类给证据，无法独立复核就停在待审。drama_session.py 仅是用户明确授权的可选实验，不是正常流程。未运行、未验证或待修复如实记录，不以文件存在替代成片验收。

**知识查询**：按具体戏剧问题用 `knowledge search --library drama` 查场面调度、叙事、声音和摄影方法；用 `--library performance` 查具体微表情/可见表演，用 `--library camera` 查物理机位。原文读取后再落实到 Scene 时间轴。69 KB 的 drama-plan-v2.schema.json 不需要作为叙事知识全文注入；写字段时查对应结构，完整设计由现有 schema/阶段合同核验。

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
先读 references/episode-workflow.md 的逐镜核对要求。生成上下文后，先修 picture_issues，再按 picture_slots 写本段正文。提示词复核通过并 `h3av build` 后，按 `IMAGE_GEN.md` 用本地 Qwen 图像引擎对全部计划镜头执行 `prepare` → 逐镜写 `<packet-stem>.txt` → `render-all` → `pack`，实际查看纯图片宫格分镜页检查人物、场景、心理与行动逻辑、站位、机位与跨镜连续性；发现问题回到导演计划/H3 正文修正并重走流程，确认后 `approve` 签发 `task/storyboard-preview.json`，才能通过 `h3av check --stage build` 与 `h3av run`。`h3av storyboard` 文字/参数核对板仅作辅助，不能用传参表或示意卡代替真实图片宫格与独立判断。禁止填充占位图、删除人物绑定、扩大全片作用域、修改工程依赖绕过检查。
