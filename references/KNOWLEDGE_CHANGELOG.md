# Knowledge Changelog

> **历史记录**：本条以下按日期倒序记录当时的变化。文中出现的 `tools/…`、`scripts/…`、`schemas/…`、`skills/…` 路径均为**当次变更时的快照**，后来被删除或改名的文件仅作历史说明，不代表当前仓库仍存在该文件；现行文件以 `KNOWLEDGE_INDEX.md` 与仓库实际文件为准。

## 舞蹈摄影机编舞与主体近距知识入库（2027-01-01）

- **新增 L2 `L2.choreocinematography`**：`references/film-directing-knowledge/CHOREOCINEMATOGRAPHY.md` 收录舞蹈摄影机编舞（Choreocinematography）与主体近距/选择性人体构图九部分——核心判断、物理距离优先于焦段替代、人体像素优先不等于全身优先、局部裁切/前景身体层/负空间/动态几何、动态构图起幅—过程—落幅、摄影机围绕舞者的运动短语（近距弧线/反向环绕/侧向跟随/垂直升降/低位揭示/前景穿越/甩镜/急推/制动/领先滞后/交错通过）与密度控制、舞蹈设计不止姿态串（脚法/重心/反旋/流动/路径/高低/动力对比/音乐性/舞句）、音乐同步不止时间戳、失败模式诊断与 10 条启发式导演自检。
- **接入现有导演与提示词入口**：`core/quality/mv-directing.md` §2/§3/§4 补主体近距、摄影机参与编舞、动态构图与舞蹈音乐性；`skills/dance-director`（总入口、阶段卡、directing-and-continuity §2.2A）、`skills/dance-choreography`（核心卡、composition-workflow 舞句诊断表）、`skills/h3-camera-director`（核心卡、viewpoint-and-coverage §0C）、`core/quality/prompt-self-audit.md`（舞蹈 MV 影像表达自检）、`skills/h3-multimodal-prompt`（SKILL 索引与 dance.md 写作条款）按需指向新模块；明确不默认全身、不用长焦冒充物理近距、面部优先只限镜头职责、摄影机围绕舞者而非逃离舞蹈、短镜不必每镜重走完整起承转合、音画同步不止时间戳。
- **注册与索引同步**：`core/quality/route-reading-contract.json` 新增 `knowledge_entries.L2.choreocinematography`、`knowledge_libraries.choreocinematography`、语义域映射（camera/action/space/time）与 L1 dance/camera 关联边；`references/KNOWLEDGE_INDEX.md`、`references/KNOWLEDGE_SOURCE_INDEX.md`、`references/film-directing-knowledge/README.md` 同步导航。不新增 Schema、JSON 字段、脚本、门禁或景别/运镜/切点配额。
- **证据边界**：来自专业 MV/舞蹈影像通用导演方法与用户导演笔记的整理，属判断层知识；未做 H3 A/B 出片验证，不宣称模型已验证近距环绕、遮挡揭示或速度变化；成片精度仍需按实际素材、参考/关键帧/分段/后期验收。

## 连续生成能力按作用阶段分类重整与 Extend/AddGuide 认知纠偏（2027-01-01）

- **按作用阶段而非技术新旧划分四类能力**（写入 `references/generation-continuity-policy.md` §1 作为单一权威，同步 `model-capability-artistic-guide.md` §2、`whole-work-first.md` 连续机制表、`director-sovereignty.md` 铁律 06 CAP01/CAP02 与运行时 CAP01/CAP02 题面）：① 生成过程中的连续性（Single Pass、Tela Sliding Window、CF Context Windows，服务 Plan-first 预规划整镜，窗口非剪辑点）；② 已有媒体条件下的后续生成（Tela Extend 默认媒体桥接 + `latent_extend: true` 走 `video.latent_extend` 视频潜空间直传、CF AddGuide，服务 Generate-and-refine 看前段实际出片再设计后段的跨任务迭代，视频条件引导≠跨任务 AV latent 整体延续）；③ 镜头状态约束（首尾帧/FL2VA/时间码 Pins，附与窗口/Extend 的真实组合互斥矩阵）；④ 独立镜头与影视剪辑（有真实导演切点时独立生成再剪辑，不强制视频续接）。
- **三个核心判断问题与三大案例**：有无真实导演切镜、整段是否已预先设计完、后续是否依赖前次实际出片；完整收录 20s 预规划一镜到底、7s+9s 分阶段反馈连续镜头、7s+9s 有切点独立分镜三案例及三种工作模式对比表，正面说明分开生成不等于需要视频续接。
- **纠偏与清理过时合同**：删除 ComfyUI AddGuide 人为的“总时长必须 >15s”政策门槛（`templates/build.py` `addguide_policy_errors` 与 `tools/generation_strategy.py`），同时把 `video_ref` 补严为必须显式指向工程内前段 `segments/<id>.mp4`（拒绝文字或普通软参考冒充媒体条件）；更新 `continuity_capability.py` 与 `engine-capability-contract.md` 等十余处过时描述（补 Tela 已接入的视频潜空间直传 `video.latent_extend`、区分音视频联合 latent 不可用、补上 CF Context Windows 作为预规划长镜头的优先窗口机制，修复 `generation-strategy-guide.md` 中重复三次同一能力 ID 的病句）。
- **针对性测试**：新增 `tests/test_continuity_stage_cognition.py`（真实 `plan`/`compile_window_prompts`/`_bridge_args`/候选编译/`capability list` CLI 验证三大案例与组合互斥边界），更新 `test_generation_compiler.py` 对应合同测试；相关 237 项测试通过。

## 镜头优先生产（Shot-First）、剪辑主权与运动单元生成架构修订（2027-01-01）

- **通用认知与政策单一权威**：`references/generation-continuity-policy.md` §0 重写扩展为剪辑主权、三种连续性（作品/剪辑/物理）、Scene/Shot/Generation Unit/Job/Window/Editorial Clip/Final Timeline 概念解耦、Shot-First 四条生产路线（独立镜头默认、连续长镜头、原生多镜头主动选、混合）、主动剪辑技法机会库、Motion Unit Generation（生成素材时长≠成片镜头时长；后期变速不能凭空创造缺失摄影机位移）与翻拍摄真实切点原则；§7.4 补 `h3av edit` 执行合同；修正文末重复 `## 10` 编号为 `## 13`。
- **执行链缺口补齐（复用现有 `tools/edit_plan.py`，不新建剪辑系统）**：`h3av edit` 路线范围由 drama/dance 扩展到 `motion_transfer`（native/master/silent 音轨），新增可选等速 `speed`（0.25–4，成片输出帧数 `round(源帧跨度*speed)`，限 `master`/`silent` 音轨保护对白口型）；`check_deliverables.py` 与 `project_cli.py` 的 edit 计划对账/入口提示同步覆盖舞蹈与迁移路线（仅在工程确有 `task/edit/edit-plan.json` 时触发）。
- **导演决策与入口对齐**：`whole-work-first.md` 改为镜头优先顺序（删除短剧 CF 15s/Tela 27.125s 定任务数、动作迁移 N 源=N 任务、短剧单 Shot/舞蹈 Job 内切镜的旧差异默认）；`director-sovereignty.md` 铁律 06 CAP01（镜头与连续性）与 CAP08（剪辑与后期）强化并融入 Editorial Segmentation（不加新编号），运行时 `video.design.CAP01` 与 `video.final.G04` 题面同步；同步舞蹈编舞、分段规划与翻拍切分入口。运动编舞文档 §03 补物理分段+后期变速组合与位移不可由变速凭空创造的交叉说明。
- **验证**：新增 `tests/test_shot_first_production.py` 8 个真实 FFmpeg 渲染+映射场景测试（8s PV 13 独立素材剪成 8s、脚部连续到面部、12s 环绕不拆 5s、0.3s 闪镜取区间、正反打原声与口型保护、连续舞蹈+局部特写混剪、翻拍重切与参考/提示词绑定、等速后期变速与原生多镜头主动选择），连同既有剪辑/源时间轴/阅读合同测试共 181 项通过。

## 动态摄影与运动编舞知识重构、自检去偏置与完整实验原文恢复（2027-01-01）

- **整体重写 `DAMPED-KINETIC-CHOREOGRAPHY.md` 认知结构**：标题改为「动态摄影、运动动力学与时间编舞」，组织为 01 专业认知、02 技法知识、03 创作方法、04 H3 实证知识与完整提示词库、05 创作诊断五部分；删除开头六阶段阻尼公式锚点、运动层级“谁服从谁”、运动以停驻为目标、JSON 字段映射、注册/路由/HNSW 触发说明与独立 16 项自检清单；阻尼与停驻降为普通可选技法，新增「运动关系与多层协同」「四种精度层次区分」。
- **逐字恢复 A–F 六组完整 H3 提交提示词**：从本地原始运行文件 `BENCH_MOTION_15S_6SHOT` 实验项目的 `task/motion_benchmark_shots.py` 与 `output/motion_dynamics_benchmark/prompt.txt` 按脚本真实拼接公式恢复 A（对照）、B、C、D（失败）、E、F 全部完整提交文本（含共同 STYLE、完整 ACTION/CAMERA、机械阻力句与实验尾句）；记录真实模型/LoRA/采样器/sigma 分支/544×800/73 帧与拼接裁切偏移（C/E 裁掉前 13 帧）；如实记录 F 的 CAMERA 推进未充分实现。
- **自检去艺术偏置**：重写 `core/quality/prompt-self-audit.md` 运动自检与自检原则，明确自检只检查导演选定的运动语言是否被正文实现，禁止把连续运动改成阻尼停驻；加入专业原理/艺术技法/实验经验/技术约束四类知识的自检用法区分；同步合同 locator/能力描述与相关索引。

## 运动质感、非线性速度与时间编舞知识扩充（2027-01-01）

- **扩充既有 L2 `L2.damped_kinetic_choreography`**：`references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md` 从阻尼式节奏编舞扩充为「运动质感、非线性速度与时间编舞（Motion Dynamics & Temporal Choreography）」，保留原 ID、文件名与核心运动模型章节，新增 Action/Timing/Spacing/Key Pose/Motion Hierarchy/Follow-through/Motion Rendering/Editorial Rhythm 八层设计、非线性速度与运动渲染技法库、L1–L4 导演决策层级、体验词语义触发表（供 Reframe/HNSW，不是关键词脚本）、失败现象与修正方向、生产实现选择（提示词/参考/关键帧/后期）。
- **保留有效原文与证据边界**：收录 2027-01-01 真实 H3 分段组合实验（`BENCH_MOTION_15S_6SHOT`）中 B（临界阻尼推进+指数缓出+活态停驻）、C（速度坡道+时间减速）、E（甩镜锁定+模糊转清晰）、F（关键姿态主导+延迟惯性余动+活态停驻）四组实际英文原文，并逐组注明实验条件、可见效果、未实现部分与适用范围；`Dramatic temporal deceleration` 标为部分有效，弹簧式摄影机 / 摄影机过冲回弹 / 衰减振荡标为未明确实现，亚秒级运动控制标为尚未测试；明确组合验证不能归因于单关键词独立因果。
- **接入现有自检与注册**：`core/quality/prompt-self-audit.md` §1 增加运动设计读回检查，复用创作闭环自检，不新增审核阶段或评分；`core/quality/route-reading-contract.json` 更新模块能力/加载条件/关联，`KNOWLEDGE_INDEX.md`、`KNOWLEDGE_SOURCE_INDEX.md`、`film-directing-knowledge/README.md` 同步导航；未新增脚本、Schema、JSON 字段或硬门禁。

## 阻尼式节奏编舞知识模块（2026-12-31）

- **新增 L2 `L2.damped_kinetic_choreography`**：`references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md` 收录阻尼式节奏编舞（Damped Kinetic Choreography）——快速启动→瞬间加速→非线性减速→接近静止→微小余动→下一次爆发；姿态停驻（living stillness）、惯性余动、多层运动错相与独立收束、景别跳跃、前景擦镜、重音式变速，以及 Hero/峰值/收束“突兀”问题的进入—减速—停驻—余动—再启动修复方法。
- **按需调用、非固定模板**：明确用于 Hero/峰值/段尾/开场突兀、动作或运镜匀速到点硬停、停驻像冻结、头发衣摆不与躯干错开等创作问题；不固化成每秒停顿模板，用户明确要匀速/机械节拍/静止/反节奏流动时排除。精确帧级速度曲线/定格留给后期或授权参考继承，不写成 H3 硬保证。
- **落点与接线**：注册到 `knowledge_entries`、`knowledge_libraries.damped_kinetic`、知识总索引与来源索引；在 `film-directing-knowledge/README.md`、`dance-director`、`dance-choreography`、`h3-camera-director`（trajectory §8A）、`h3-multimodal-prompt`（dance/blockbuster-density）与 `mv-directing.md` 增加按需入口；不新增 Schema、Gate、JSON、资产系统或节奏配额。
- **证据边界**：来自 2026-12-31 用户对 8.02s、1080×1620、60 FPS（481 帧）参考视频的抽帧观察拆解；未做逐帧光流测量与音频拍点检测，不确认原作者是否后期变速/补帧或使用特定生成模型，属于可见效果方法论与待验证写法。

## 写实逆光无衣人体轮廓写法入库（2026-12-30）

- **补录项目验收写法**：`LIGHTING-REVEAL.md` §5 新增「真实逆光无衣人体轮廓｜项目验收写法（Ref2VA 暗场）」，来自圣诞舞厅双人暗场舞蹈项目的成片（如 SEG01-J02）用户验收与统一提示词。核心为真实逆光遮光形成无服装体积的写实人体轮廓，只保留头饰、鞋型与鞋跟；核心英文段可直接复用，验收范围限该项目的暗场镜头效果。
- **主体权责同步**：该写法的 `subject_definitions` 只授权身份、发型、头饰、身体比例与鞋型，`retention_analysis` 释放参考服装，双人用发型/头饰而非服装颜色区分；硬首帧模式需先把首帧重绘为无衣逆光轮廓，Ref2VA 暗场按六字段直接写。
- **旧候选重新定位**：原「写实逆光剪影」改为保留服装暗影的旧候选；原「真实逆光人体轮廓｜轮廓光」改为保留现有造型的 rim light/exposure lock 候选。两者不用于无衣人体轮廓目标，避免与项目验收写法混用。
- **边界同步**：§0、§1、§6 与 `KNOWLEDGE_SOURCE_INDEX.md` / `KNOWLEDGE_INDEX.md` / `film-directing-knowledge/README.md` / `h3-multimodal-prompt` 路由措辞同步：亮暗场身份、比例、姿态连续；保留服装暗影时服装连续，选择无衣人体轮廓时暗场显式释放服装体积，不把单一项目验收扩称为跨题材或全部动作质量验证。

## 剪影反差实现路径纠偏与慢歌卡点模块（2026-12-28）

- **纠偏：精确剪影反差不由单次推理完成**。`LIGHTING-REVEAL.md` 改为先做实现方式选择：精确纯黑剪影/图形化轮廓变化走 `Hard Cut + Graphic Match Cut + Solid Black Silhouette + Contour Redrawing + First-Frame Conditioning`：先独立生成亮场任务，提取切点实际帧，重绘暗场纯黑剪影首帧，再以首帧条件生成暗场任务，最后 0 帧硬切拼接、不溶解不渐亮不插帧；不再把“同一镜头内灯光渐变＋12秒一镜到底”作为默认答案。
- **明确反面清单**：一次任务同时写 `One unbroken take`、`No cut`、`Front key drops away`、`Warm-gold-rimmed black silhouettes`、`Layered tulle train falls dark and opaque` 等，会把模型推向普通逆光/压暗，且服装轮廓（蓬裙、拖尾）仍然存在；视觉连续性与生成连续性分开。
- **新增 L2 `L2.slow_rhythm_accents`**：`SLOW-SONG-ACCENTS.md` 收录动作/停顿/运镜/剪辑四类卡点、慢起快收（Slow Preparation, Sharp Accent）、动静反差、局部卡点、延迟卡点、反拍切分、慢歌剪辑卡点与卡点 LoRA 动作动力学（Anticipation/Acceleration/Hit/Abrupt Stop/Freeze/Hold/Rebound/Release/Follow-through），以及音乐层→视觉映射；强调慢歌不是匀速摆拍、BPM 网格不等于真实重音、加载 LoRA 不等于生效。
- 注册到 `knowledge_entries`、`knowledge_libraries.slow_accents`、知识索引与来源索引；不新增 Schema/Gate/JSON。

## 光影揭示与剪影反差知识模块（2026-12-28）

- **新增 L2 `L2.lighting_reveal`**：`references/film-directing-knowledge/LIGHTING-REVEAL.md` 整理 Light Reveal / Visual Reveal + Visual Concealment 的判断框架，覆盖曝光与逆光剪影（Normal Exposure、Backlighting、Backlit Silhouette、Silhouette、Rim Light、Light-Dark Contrast、Low-Key/High-Key、Exposure Control、Background Overexposure）、时间变化/剪辑（Lighting Transition、Exposure Shift、Flash Transition、Flash to Black、Luminance Transition、Match Cut、Match on Action、Rhythmic Editing、Jump Cut）、构图/姿态（Body/Pose Silhouette、Negative Space、Limb Separation、Silhouette Readability、Dynamic Pose、Visual Center of Gravity、Shape Recognition）与视觉叙事（Visual Contrast、Visual Reveal、Visual Concealment、Visual Information Reduction、Shape Contrast、Light and Shadow Storytelling、Perceptual Reversal、Visual Illusion）；明确逆光剪影≠轮廓光、画内 Lighting Transition≠切镜 Match Cut/Flash Transition。
- **按需调用、非固定模板**：提供显影式（暗→亮）、隐形式（亮→暗）、呼吸式与跨段承接四条路径，以及彩色逆光、频闪、透光材质、体积光四类扩展的适用条件；普通日常舞蹈/无照明叙事/用户要全程看清服装时排除，不要求每个镜头都做灯光切换。
- **反误教边界**：同一人物、同一服装、同一比例与连续姿态；暗场是服装纹理/颜色退入阴影、只留外轮廓与姿态可读，不是换装、脱衣、服装透明、全黑或简单降曝光；透光材质只写薄纱/丝绸透光，不写整件衣服透明。
- 注册到 `knowledge_entries`、`knowledge_libraries.lighting_reveal`、知识总索引与 `film-directing-knowledge/README.md`，并在 `CAMERA-EDIT-SOUND.md` 光线节补按需指针；不新增 Schema、Gate、JSON 或执行链路。

## 导演时长去限制与特效后期术语库（2026-12-27）

- **导演层不再设固定秒数**：所有路线以内容、音乐、动作和剪辑需要设计 1 秒、3 秒、15 秒、30 秒、60 秒或更长单元；`tools/gen_build_config.py` 移除 transfer-plan 的 5–15 秒检查，并在 Tela 超过 `single_pass` 651 帧时自动把未声明显式策略的段切到 `windowed_long_video`（构建期自动算窗口与逐窗提示词，短片按 17j+5 网格生成后裁到目标帧）。ComfyUI 仍按真实能力使用单窗 / 同 Shot AddGuide 链 / 多 Job 拼接，不伪造跨窗自动续接。
- **新增 L2 `L2.post_production_vfx`**：`references/film-directing-knowledge/POST-PRODUCTION-VFX.md` 收录剪辑节奏、摄影-生成交互、负片/半色调/故障/图形色场等术语；每条按参考继承 / 生成观察 / 成片后期三种执行路径区分，不设每拍必切、固定镜头数或固定后期配额。注册到 `knowledge_libraries.post_vfx`、`knowledge_entries`、知识总索引与导演按需入口；普通写实文戏/日常舞蹈排除，默认不加载。
- **精确帧级规则纠偏**：有 `<Video N>` 的 Ref2VA 翻拍/动作迁移可按源时间声明继承源视频的剪辑与后期图形；无参考 T2VA/I2VA 仍只写可观察观感，精确 1–3 帧闪切/反相冲击帧/变速曲线留给成片后期；同一效果不默认模型+后期双叠。
- **短切片规则**：硬切/闪切/蒙太奇/背景图形状态变化处可按需拆 1–4 秒短切片（3 秒可行）；连续舞句/同一 Shot 不随意拆新镜头，需拆执行单元时保留同一 `shot_id` 与连续性承接。1–3 帧后期插入的闪切不需逐帧 H3 Shot/线稿；若作为 H3 镜头则进入 Shot Timeline；多格专业导演分镜只由 `lineart_keyframes` 显式选择触发，不默认覆盖每个镜头。
- **短切片收益对导演显性化**：`POST-PRODUCTION-VFX.md` §7.1–7.3 与 dance/drama 导演文档统一说明短切片收益（单一任务可读性、密度兑现、卡点/接触精度、失败隔离与低成本返修、并行/续跑、后期编辑自由、长程漂移隔离、声音/口型对拍、VFX 分层）及代价（连续表演/舞句不宜硬拆、Tela 1 秒仍按最小 39 帧网格后裁剪、边界成本与并行依赖），明确按戏选择而非配额。
- **技法选择识别补强**：`L2.post_production_vfx` 的 `load_when` 扩展到语义/参考视频线索（高密度快剪、千禧Y2K/Hyperpop、VHS/印刷/故障/图形棚、短切片收益判断）而不依赖关键词门禁；知识协议 L2 表与检索说明补入 `post_vfx`；新增 `POST-PRODUCTION-VFX.md` §10 口语/英文检索别名，`knowledge search --library` 改为按空白拆词并提示词面检索边界，0 命中先 browse；修正 `drama-plan-v2`、`transfer-plan-v1` 与 audio splitting 文档残留的固定秒数描述。

## 全局作品一致性纠偏：硬切不是状态断开、跨资产来源与输入依赖（2026-12-22）

- 语义纠正：`transition.type=hard_cut` 只是剪辑方式，不再单独免除表演/世界状态承接；只有导演显式 `continuity_reference: ["none"]`（或明确的跳时/换场）才表示段界不承接，而静态身份/服装事实仍由参考权责承担。`camera_relation` 取任何值（含 reset）都不豁免。
- 来源不限于紧邻前段：状态级段界的来源可以是作品内任何更早持有该状态的单元（如第四场回到第一场伤势、第六段回到第一段空间），也可由实际绑定的目标状态关键帧或登记了 `state_key` 的正式状态资产承担（后者需真的进入本段实际输入）。禁止继续强化“必须来自上一段”的绑定。
- 真实来源与控制强度：普通 `first_frame` / `last_frame` / 任意非空 `pins` 不再算段界载体；`runtime_refs` 必须有真实 `source_job`、非 False `required` 和非空 `authority`，`video_ref`/`extend_from` 必须指向实际源段。时间关键帧现在同时从 reference-map 的 `assets` 与 `references` 读取，按 `temporal_role` 与 `effective_scope` 归属目标段，排除 `action_storyboard`，并在编译后的 `references` 或 `frame_conditions` 中确认实际绑定，避免“任意一张全局关键帧”误通过。
- 失效传播补全：运行记录沿用 `.run_state.json` 的 `deps`，除上游段产物哈希外新增 `file:<工程内路径>` 静态输入哈希（人物/场景/状态图、首尾帧、声音、外部导引视频）。角色重新定妆、状态图或音色换版会让使用它的已完成段及其下游被 `stale_units` 点名并由交付门禁以 `E_DEPENDENCY_STALE` 拦截。`.run_state.json` 损坏在门禁以 `E_DEPENDENCY_STATE_CORRUPT` 阻断，不视为“无依赖”。
- 文档收敛：`generation-continuity-policy.md`、`entry-preparation.md`、`creative-decisions.md`、`segment-continuity-and-handoff.md` 与 `reference-map.schema.json` 统一为“按作品事实选择权威来源，不强制紧邻前段或固定技术”；硬切与 `reference-authority.md` 的持续状态规则不再冲突。
- 边界：本轮没有把工作流扩槽从建议升级为构建期自动执行，也没有激活 `cf.addguide_continuation` / `tela.windowed_long_video` 两个 candidate 策略；不启动真实视频生成。测试以合同/单元测试为准，不代表成片视觉一致性已验证。

## 一致性总则：需求独立于首帧方法、失效传播、合法适配（2026-12-22）

- 纠正上一条的规避口：把“是否需要承接”绑在 `entry_preparation.method` 上，AI 改成 reuse_reference 再补一条 boundary_tradeoff 就能通过，模型输入不变。现在段界需求从导演设计本身解析（`tools/entry_preparation.py` 的 `seam_requirement`）：`transition.type=hard_cut` 是设计上的断开；continued_from / addguide / extend_from 是同一镜头延续，需要真实连续机制；其余边界决定都要求至少一个来自紧邻前段的真实输入。`camera_relation` 的任何取值（含 reset）都不免除承接。改方法、补理由都不取消需求，只有改设计才会。
- 去掉“start 帧不算状态载体”的绝对规则：截图位置不等于参考用途，脚本不看图就不该替导演下结论；取哪一帧由导演按需要继承的状态选择。
- 纠正：段内窗口重叠（windowed_long_video 的 overlap）不是段界载体，它只延续这一段自己的窗口。段界载体是 runtime_refs、原生首帧/钉帧、AddGuide、extend。
- hard_cut 不得同时声明 `continuity_reference: previous_early_frames / workflow_guide_video`（自相矛盾）。
- 失效传播：Runner 把每段生成时所用上游产物的 sha256 写进现有运行记录（`.run_state.json` 的 `deps`），不建新账本。`tools/run_dependencies.py` 据此找出仍按旧上游生成的段（含间接依赖）；运行开始时点名，交付门禁以 `E_DEPENDENCY_STALE` 拦截。
- 合法适配：`tools/expand_workflow_image_slots.py` 改为可导入（`expand_workflow` / `expansion_advice`）。参考图超出工作流槽位时，能力决策与构建的报错改为先给出合法适配路径（ComfyUI 扩槽、Tela set_inputs 或换模板），并写明不得为迁就槽位删掉承接上一段的输入。
- 文档收敛：三条原则、段界需求级别、四个概念、计划/绑定/观察三种记录统一放在 `references/generation-continuity-policy.md` §0；`entry-preparation.md` 只保留首帧建立并引用它。
- 短剧连续性统一：关闭 `same_scene_new_angle` / `reaction_shot` 的 `text_only` 零视觉输入豁免（`tools/drama_state.py` 在设计态与绑定态都拒绝，schema 移除该枚举）；短剧仍可用 `runtime_ref`、`target_keyframe`、`native_start`、`addguide`、`tela_extend`，不强制所有镜头使用上一段截图。Runner 的 `run_dependencies.py` 随工程脚手架和构建复制，独立工程启动不会缺模块。
- 未做：长视频/AddGuide 策略仍是 candidate 且 `workflow_resolver.py` 无流程调用；派生工作流的自动登记。

## 连续性声明必须绑定真实输入（2026-12-22）

- 缺口：舞蹈路线的 `entry_preparation.method=inherit_state` 没有任何绑定检查，`creative_decisions.boundaries[].continuity_reference` 没有任何代码消费；短剧有接缝绑定门禁而舞蹈没有。结果是声明“承接上一段状态”、实际每段只带同一张静态图独立生成，门禁全过。
- 规则（`tools/entry_preparation.py`）：新项目（`entry_preparation_required=true`）中，舞蹈段声明 `inherit_state` 必须有来自紧邻前段的真实输入。设计阶段查声明（`runtime_refs`、`prev_last_frame`、AddGuide、窗口重叠、build-config overrides），构建后与 Runner 提交前查编译结果的真实输入顺序；只取前段开头帧（`capture.mode=start`）不算状态载体。`continuity_reference` 写了 `previous_early_frames` 必须有 `source_job` 为该前段的 `runtime_refs`，写了 `workflow_guide_video` 必须接通 addguide。不一致报 `E_ENTRY_PREPARATION`。
- 词汇：`references/entry-preparation.md` §1.2 定义作品一致性 / 表演连续性 / 镜头连续性 / 生成连续性互不推断，以及计划 / 绑定 / 观察三种记录；`inherit_from` / `inherit_chain` 只是静态参考清单的配置继承。
- 边界：只核对声明与绑定、绑定与请求，不输出“画面一致”；旧项目无强制标记不阻断；短剧仍由 `continuity_anchor` 与 `drama_state.binding_errors` 负责。

## 执行架构收敛 01–03

删除通用执行缓存。工程、编译与门禁在进程内传递结构化结果。任务查询只读，推进按范围编译，同一次推进的构建与预检共享交付合同，单独检查重新计算。审核摘要取自同一份实时依据。

## SC-P0 — 长剧情分镜连续性（Storyboard Continuity）(2026-12-20)

- 原则：**单张静帧是生成单位，永久资产每次重传，上游静帧只按声明的维度被有限继承**。现有同 Shot 动作依赖 DAG 扩展为全剧一张视觉依赖图（新共享模块 `tools/storyboard_continuity.py`：节点 `(job, shot, moment)`、三类边、校验、稳定拓扑序、上下游闭包、维度收窄、渲染指纹；`templates/build.py` 与 `tools/storyboard_preview.py` 共用）。不新增 Skill、平行状态时间轴或独立质量门禁；剧情状态仍只由 `blocking.state_timeline` 与状态资产承载。
- 声明与编译：`drama-plan-v2` 的 Shot 新增可选 `visual_continuity`（`still_time`、`state_ref`、`depends_on[{source: {scene_id?, shot_id, moment?}, inherit[]}]`），动作时刻的 `depends_on` 项新增 `{source, inherit}` 形态（原 `{moment_id, inherit}` 存储不变，旧工程零迁移）。`h3av build` 两遍编译：先收齐全计划 Shot→Job 映射，再把导演寻址换算成 Job 节点身份写入 `project.json` 段级 `visual_dependencies` / `moments[].visual_depends_on`（`project.schema.json` 登记），全部段装配完后做一次全图校验（未知节点、自依赖、成环、维度越界报 `E_VISUAL_DEPENDENCY_*`）。普通镜头每个 Shot 只有一张镜头级静帧：不写 `moment` 即指向它，`entry/hero/exit` 无图可指、直接拒绝；跨镜头依赖只要求无环（倒叙制作依赖合法），同 Shot 动作依赖仍拒绝未来时刻。
- 继承收窄（逐节点，原因入回执）：镜头级声明的 `pose/blocking/camera` 只到达动作镜头的入口节点；两张静帧之间状态时间轴已改变的维度剔除（`state_changed`，上游静帧不得覆盖已发生的剧情变化）；未钉住时刻的镜头级上游按其时间窗内任一状态比较；来自另一个 Scene 的静帧只借 `pose/camera`；全部被剔除的上游图不进输入。同 Shot 动作依赖照传图片、宫格绑定不变，只收窄写入提示词的范围句。
- 执行层：`packet()` 仅为声明了跨镜头依赖的静帧增加 `visual_dependencies` 键（其余数据包逐字节不变），并在 draft 目录写出 `<stem>.context.json`（该静帧时刻的世界状态与每条依赖的实际继承/剔除）。渲染前产出唯一有序 `input_plan`（普通参考 → 原生首尾帧 → 上游静帧；运行时承接图占原参考槽位），总数超后端容量（`image_engine_adapter.describe_reference_capabilities`，单一来源 `gen_image.MAX_REFS`）在启动引擎前报 `E_VISUAL_REFERENCE_CAPACITY`，不自动丢参考。每张正式提示词末尾由编译器追加不可关闭的 `Reference authority (binding contract, compiler-applied)`（逐张输入权责、承接图免责、被剔除维度的禁止继承句、按本静帧自身时刻解析的 `World state`、机位归属）；`--experimental-plain-prompt` 只作 A/B 对照，回执标记后 `pack` 拒绝（`E_STORYBOARD_PREVIEW_EXPERIMENTAL`）。`render-all` 按全剧拓扑序串行调度，以逐节点 `render_fingerprint` 统一失效判定（编译后提示词、有序输入及权责、原生帧、运行时替换、上游依赖、引擎实现文件哈希、seed、画幅、候选数、编译器版本；模型权重 / ComfyUI 版本 / 输出分辨率列为 `evidence_missing`），新增 `--dry-run`、`--invalidate`、`--jobs`、`--include-dependencies`、`--state-detail`，每次真实运行写 `render-report.json`；渲染先在 `.staging/` 完成再原子换入，旧版本在新版本完整生成后才移入 `_superseded/`。运行时承接图按既有精确合同取来源 Job 最早的 entry / 最晚的 exit 静帧（按静帧真实 moment 判定），缺合格静帧在渲染任何镜头前报出。`pack` 改两阶段（先建全节点索引再核对依赖，上游可跨 Job/Shot），新增 `--per-page`（只重新拼版）与 `--continuity-board`（可选对照图，不是宫格页、不进模型输入）；`validate_manifest` 增加跨镜头依赖对账（`E_VISUAL_DEPENDENCY_STALE`）。
- 顺带修复：`prepare()` 处理动作镜头时覆盖了 `moment` 参数，同一 Job 中排在动作镜头之后的普通镜头会用错误的 moment 渲染并报错（既有潜在缺陷，旧夹具未触发）；`build.py` 对不带 `shots` 的短剧 Job 按导演 `shot_refs` 的实际数量取校验节点。
- 文档：`IMAGE_GEN.md` 新增「长剧情的跨镜头连续性」（声明、收窄表、授权块、容量、调度与局部返修范围表、事件驱动的锚点重校准、验证范围）并更新承接图、`--resume`、`pack` 行为描述；`core/quality/reference-authority.md` 新增 §3.2 跨镜头有限继承；`skills/drama-director/SKILL.md` 新增事件驱动的连续性判断表与 G1 核对项；`skills/reference-mapper/SKILL.md` 新增预演图片输入容量与权责；`AGENT_ROUTE_GUIDE.md` 新增局部返修入口。
- 测试：新增 `tests/test_storyboard_continuity.py` 31 项（T01–T25，含三场景 27 张静帧经 build → prepare → render-all → pack → approve → validate 的端到端回归，全部使用模拟后端）；`tests/test_action_previsualization.py` 的 schema 断言随 `depends_on` 的双形态更新。
- 诚实边界：**未经真机验证**——授权块对画面质量的影响、模型是否遵循跨镜头的有限继承，只能由用户看图确认。内容指纹仍为 `storyboard-content/v4`（整 Scene 子树入指纹）：交付的是依赖级的局部返修，不是任意计划修改的单镜失效；GPU 并发、普通镜头的 entry/exit 额外静帧留作后续。

## HR-G / HR-H / HR-I — 电影美学、克苏鲁与超现实风格包、静帧三层画面意图 (2026-12-20)

- **HR-G 共享电影美学与视觉叙事（L2，按需选择）**：新增 `references/film-directing-knowledge/COMPOSITION.md`（`L2.cinematic_composition`：视觉中心与层级、非对称视觉平衡、多层框景、尺度反差、叙事负空间、动态几何构图、不完整对称、光影构图；`L2.front_mid_back_negative_space` 改指其 §2）与 `VISUAL-NARRATIVE.md`（`L2.visual_motif`：母题建立→变奏→回收与业务迁移；`L2.visual_scale_progression`：跨镜头视觉尺度控制，人物内部→身体/道具→空间/建筑→环境/天空→回到人物，不依赖特效、不规定镜头数；`L2.color_narrative`：跨镜头色彩叙事）。`L2.visual_scale_escalation` 保留为特效蓄放分支。`drama-plan-v2` 的 `directorial_thesis` 增加可选 `visual_motif`；`blockbuster-density.md`、`CAMERA-EDIT-SOUND.md`、`VFX-DIRECTING.md` 补充分工与指针；舞蹈沿用既有 `art-direction.json` 的 `visual_motif` / `motifs[]`。
- **HR-H 克苏鲁与超现实风格包（L3，默认隔离）**：新增 `references/style-packs/cosmic-horror.md`，收录空间/时间/尺度/因果/认知异常、现实侵蚀、假性恢复、理性抵抗八种演出机制；核心原则为恐怖来自人物所处的世界、人物保持真实优雅理性、不简化为触手/黑背景/紫光；服从用户授权与参考图权责。`L3.cosmic_horror` 由 `planned` 改为 `packaged`，加入 `style_packs` 库文件与 `style-packs/INDEX.md`；默认 `excluded`，须项目 `knowledge_policy.select` 且镜头 `knowledge_refs` 声明才注入。`L3.victorian_romanticism` 仍为预留未随包。
- **HR-I 分镜静帧摄影与叙事信息传递**：`drama-plan-v2` 与舞蹈 `storyboard.schema.json` 的 shot 增加可选 `still_design`（`facts` 事实一致性 / `composition` 摄影构图 / `narrative` 电影叙事 / 可选 `motif`），均为导演撰写、非必填、不设固定数量。`tools/storyboard_preview.py`：`packet()` 说明改为三层导演意图；新增 `_still_context()` 从 `task/drama/drama-plan.json` 或 `task/storyboard.json` + `task/art-direction.json` 读取导演已写的 `still_design`、全片视觉母题、场景 `art_direction` 与前后镜/剪辑摘要，作为 `director_still_context` 传入 packet；该上下文纳入 `content_fingerprint`，改 `still_design` 或母题会使旧静帧失效。`IMAGE_GEN.md`、`asset-art-director`、`h3-camera-director`、`drama-director`、`storyboard-review.md` 同步三层意图与审核问题；脚本只传递结构、不判断审美。
- 测试：`tests/test_knowledge_architecture.py` 更新条目计数（37 = 9 L1 + 18 L2 + 10 L3），新增电影美学 L2 条目、构图/视觉叙事文档、克苏鲁风格包隔离与八机制、schema 可选字段测试；`tests/test_storyboard_preview.py` 新增 `StillDesignContextTests`（drama 前后镜/母题/风格上下文、指纹失效、舞蹈 storyboard 上下文）。

## HR-00 — 知识分层、按需加载与风格隔离 (2026-12-20)

- 原则：**共享能力不等于共享风格，知识可用不等于默认读取**。知识架构分四层：L0 核心执行（必读）、L1 业务导演（按路线必读）、L2 专业技法（按镜头需求选择）、L3 特殊风格与案例（默认隔离）。
- `core/quality/route-reading-contract.json` 新增 `progressive.knowledge_architecture`（层/四态/6 级优先级/策略位置/索引路径/诚实边界）与 `progressive.knowledge_entries`（34 个条目：9 L1 / 15 L2 / 10 L3）。`knowledge_libraries` 中 camera/performance/drama/dance/continuity/music 为 L1 默认导航；`combat` 降为 L2（仅 COMBAT-CHOREOGRAPHY/VFX-DIRECTING）；`action`、`style_packs`、`hero_actions` 为 L3 `default_navigation:false`；`knowledge_sources_shared` 的 4 个案例标 L3 且 `selection: explicit`。
- Hit & Run 知识重新归属：摄影机超越/重新捕捉、爆发制动换位、Moving Hero、动作与情绪交叉剪辑、多级视觉尺度递进、前后景与负空间、连续攻防接触反馈、移动施法、多阶段能量释放归 L2；月轮/新月/金色法阵、墓园/魔女/巨兽、非欧几何/认知侵蚀归 L3 案例 `L3.hit_and_run_case`（未随包，须用户提供案例并授权）。通用技法不得携带案例元素。
- 四态：`required` / `selected` / `available`（可检索不进上下文，不等于推荐全读）/ `excluded`（明确排除）。项目级策略 `task/creative_context.json -> knowledge_policy`（`select` / `exclude` / `exclude_layers`）；镜头级 `knowledge_refs` 位于 `storyboard.json` shots、`drama-plan.json` shots、`transfer-plan.json` segments、`galgame story-master.json` scenes（schema 均加可选字段）。
- 镜头级风格隔离：项目 select 的 L3/L2 不等于每镜注入；单镜只收本镜 `knowledge_refs` 声明且项目已授权的条目。优先级：用户要求/禁止 ＞ 参考图权责与项目锁定 ＞ 当前场景/镜头导演意图 ＞ 已选 L3 风格 ＞ 已选 L2 技法 ＞ 历史案例建议。
- 新增 `tools/knowledge_architecture.py`：`resolve()` 输出四态与 issue code（未知 ID/策略无效/冲突/路由不兼容/未打包/依赖缺失），`shot_context()` 计算镜头注入清单并检查未授权/被排除/未知引用，`check_repo()` 校验索引存在、条目/依赖、库文件覆盖、L3 未进默认导航或路线必读列表。`tools/reading_receipt.py`：`knowledge_browse` 改为索引级四态；`reading_plan` 仅将 L1 默认导航与项目 selected 路径列入知识路径；`stage_execution_card` 增加索引与四态摘要。`scripts/h3av.py`：`knowledge browse/search` 支持 `--project`（search 跳过 excluded），新增 `knowledge context --project P [--shot S]` 与 `knowledge check [--project P | --repo]`，`_gate_contract_check` 接入 `check_project`。
- 文档：新增 `references/KNOWLEDGE_INDEX.md`、`references/style-packs/INDEX.md`、`references/source-library/INDEX.md`；更新 `references/film-directing-knowledge/README.md`、`references/agent-knowledge-use-protocol.md`、`references/KNOWLEDGE_SOURCE_INDEX.md`、`SKILL.md`、`AGENT_ROUTE_GUIDE.md` 与 intent-router / drama-director / h3-camera-director 知识查询说明。
- 诚实边界：脚本只检查 Skill 自身构建的上下文/索引/检索/结构化引用，不能证明外部 AI 未读取其他文件；不按关键词判断画面风格，不以 Token 数作为艺术质量指标。


## Rev0.17.0 — engine semantics, LoRA host linears, syntax and anchor chain (2026-12-12)

- Engine fields are split: `video_engine` / `image_source_engine` / `model_template` / `lora_decision`. The old `engine` / `image_engine` remain aliases; image generation never falls back to the video engine. `engine-lock/v2` adds `UNRESOLVED / PROVISIONAL / BUILD_PROBE / READY / CONFIRMED / BLOCKED / ALTERNATIVE_REVIEW` and a protected user lock.
- Tela LoRA compatibility is judged in three layers: recognized prefixes, registered host linears, implemented load handlers. `0.5.4` / `0.5.18` have no audio host Linear; `0.5.19` registers them. Static pruning is `COMPATIBLE_PRUNED`, never `VERIFIED` before a real render.
- H3 syntax has one parser for `[Shot N]`, the three official `<Subject N>` forms, field families, `shot_refs`, and voice hashes.
- Anchor chain checks enforce non-empty `handoff_in/out.prompt_anchor`, equality in continuous modes, appearance-state boundaries, SHA256 receipts and stale-receipt detection. Semantic review remains an independent receipt, not a script judgment.
- Decision status projects LoRA / scene assets / previews / P4 into one overall state; `SKIPPED`, `NOT_RUN` and `PENDING` never become `PASS`.


## Draft Rev.0.1

- Establishes scope for the H3 Dance knowledge layer only.
- Pins the motion-chain source to Rev.1.14 (2026-11-28) and the repository commit supplied in `KNOWLEDGE_SOURCE_INDEX.md`.
- Consolidates style engines, motion-chain 10-element standard, segment time-window integrity, camera physicalization, 1:1 movement/camera synchronization, music evidence, lyric-safe song splitting and H3 official prompt modes.
- Separates no-audio behavior from source-music analysis; no fabricated BPM/onset/lyrics.
- Keeps dynamic CF workflow analysis and Python execution explicitly outside this package.
- Marks full action catalog and report archive import as required before claiming complete offline action retrieval.

## Rev0.4 — drama-director decision layer (short drama)

- Adds `skills/drama-director/` between script analysis (`novel-to-assets`) and prompt writing (`h3-multimodal-prompt`): dramatic beats → blocking → film type → shot design → time budgeting → Job hand-off (SD1–SD6), with Scene / Shot / H3 Job kept separate and one real Shot per Job.
- Vendors the director-decision corpus under `references/source-library/lapian-research/` (`01_拍摄技巧总纲.md` 558 IF-THEN rules + 57 scene blueprints, `03_H3风格复刻指南.md`, the 198 and 193 analysis reports) unchanged from `LoveRain1997/h3-prompt-journal`.
- Adds `skills/drama-director/references/decision-cards.md` (22 curated cards) and `rule-index.json` (addressable `DR-*` index aliases generated by `tools/build_drama_rule_index.py`; the aliases are not original numbering).
- Adds `schemas/director-plan.schema.json`, `tools/validate_drama_plan.py`, the `mode=drama` gate in `tools/validate_prompts.py`, and `examples/drama/director-plan.example.json`.
- Re-scopes "no storyboard" for drama: image storyboards stay banned; a text shot design in `task/director_plan.json` is now mandatory before any final drama prompt. Dance / galgame / motion_transfer rules are unchanged.

## Rev0.4-p0.4 — build template and script system (2026-12-05)

- Turns the per-task build script into a template: `templates/build.py` is copied verbatim to `task/build.py` and never edited; the AI writes only `task/build-config.json` (`schemas/build-config.schema.json`, contract in `skills/python-script-generator/references/build-config.md`). The template assembles segments from the director plan, a cuts manifest, a segment plan or an explicit list; copies and trims workflow files; writes `project.json`, `execution-policy.json`, the merged prompt file and preview variants; moves the Runner's pre-submission checks to build time; and always ends with the repo validators.
- Adds `examples/build-config.{drama,dance,motion-transfer}.example.json` and `tests/test_build_template.py`. Two real tasks (a 13-segment POV drama, an 11-segment dance with first and continuation workflows) were reproduced key-for-key from template plus config. These JSON files were later moved to `tests/fixtures/build-config/` and are test fixtures only.
- Fixes the launcher templates: the `.bat` entry forwards `%*`, `start_gen.ps1` hands `$args` to `run_all.py` (so `--config <variant>` works from a double-click entry), and `extra_model_paths.yaml` maps `vae_approx`.
- Adds `validate_drama_plan.py check --finalize`, and aligns `EXPECTED_OUTPUT.md` with what the unified Runner really does (no start-segment or run-option prompts).
- Process rules from the same session: the P0 gate only waives the workflow file; structural parameters (viewpoint, reference roles, cast visibility, per-segment cap, whether to render at all) are locked before the first shot; every route ends with "what is still missing for the next stage"; prompt-only tasks use the fixed task directory from the start; a plan is validated as soon as it is written.

## Rev0.4-p0.5 — galgame contract and Ren'Py export alignment (2026-12-05)

- Schema (`schemas/galgame-project.schema.json`) now matches the runtime and template: `kind` enum adds `character_anchor` / `scene_anchor`; registers `settings.sfx_click`, `image_generation.generate_mode` / `image_to_image_required_for_variants`, and node `chapter` / `route`.
- Ren'Py export (`galgame_launcher.py` `build_renpy_script`) now mirrors the HTML runtime: `cg_mode=fullscreen` CG nodes no longer overlay character sprites; sprites hidden on exit / expression swap via per-node diff `hide`; script header emits `config.save_slots` and `config.has_autosave` from `settings`.
- `renpy_export_selfcheck` gains a gate: a fullscreen CG block must not contain a `show` sprite line.
- Regression tests in `tests/test_galgame_renpy_conditions.py` (CG mode, sprite exit/hide, settings header, self-check catch) and `tests/test_galgame_launcher.py` (schema contract).

## Rev0.4-p0.6 — script-craft layer for pacing and on-screen visibility (2026-12-05)

- Adds `skills/drama-director/references/script-craft.md`: the text layer between the script and the director plan. Pacing rules R1-R6 (a wordless breath runs 2-4s; anything longer must be a visible state change; one Job one information point; one line one job) and picture rules V1-V5 (place, time and relationship belong to the frame; one information-carrying prop per scene; the picture leads the line by half a beat; psychology through small actions), each tied to rule ids in the vendored lapian corpus.
- Adds decision cards DC-23 (a wordless stretch must carry an event) and DC-24 (lines do the work of speech, not of scenery), bringing the deck to 24.
- Diagnostic method recorded in `script-craft.md` (auto subtitles end each cue where the next starts, so the leftover span is the wordless picture time; measure wordless stretches, fragment runs, lines that state psychology or name places, and stakes per minute). It is a heuristic, not a gate.
- Boundary set by the user: the source transcript and the scratch analysis and test scripts built around it are task material and stay in the session workspace; only the resulting rules were merged. Scratch scripts never live inside the repository; `.gitignore` gets a last-resort block for common scratch names and subtitle files, and P7 adds a per-file status check before committing.
- `validate_drama_plan.py` adds soft warnings on the plan's locked lines and capacities: `RHY-LONG-SILENCE`, `RHY-NO-EVENT`, `LINE-FRAGMENT-RUN`, `LINE-EXPOSITION`; the scorecard's D6 deducts for them.
- Evidence: a 62-minute short-drama transcript measuring 24% dialogue coverage, 22 wordless stretches over 30s, 38% fragment lines and 0.6 stakes per minute. Tests: new cases in `tests/test_drama_director.py`.

## Rev0.4-p0.7 — five-layer consistency system: art layer, registry, ledgers, references (2026-12-06)

- Rewrites `skills/python-script-generator/references/reference-strategy.md` as the full consistency architecture for multi-segment generation, replacing the earlier image-only framing: **layer 0 art** (a visual bible plus character/scene/prop visual entries — the generation recipe for every anchor image; wardrobe/makeup changes are story events on a state machine), **layer 1 slot registry** (character/scene/prop slots plus an address table; one anchor per slot, never regenerated; AU rewrites retire minor-coded source cards before any anchor is made), **layer 2 ledgers** (presence, prop state machine, address-change history, light-variant continuity — exported from the director plan, checked per Job, with lint rules: a newly present character needs an on-screen introduction or a declared ellipsis; an address flip needs a prior established address; prop states cannot jump), **layer 3 prompts** (every entity resolves to a registry slot; identity delegated to anchors, never restated; only registered increments written), plus the image batch strategy (art bible first, then batch 0 = leads + this episode's scenes, batch 1/2 per recurrence, keyframes never pre-generated) with a scale-recommendation formula, and a refined keyframe rule: use the most recent segment-final frame that actually contains the current shot's leads, falling back to earlier frames.
- Fixed naming contract (`segments/{JOB_ID}.mp4`, `keyframes/{JOB_ID}_last.png`, `refs/chars|scenes/*_anchor.png`) so every prompt can be written in one pass before any segment exists; keyframe-extract pseudo-scene stays inside the single-Runner contract; Ref2VA six-section templates carry the three-layer safeguard against misreading a keyframe as a first/last frame.
- **Authority boundary**: 引导帧 AddGuide decisions stay with §6.1 (dance signal table) and drama SD5; the reference doc carries no second decision table.
- `h3-multimodal-prompt`: the pre-write gate gains the registry-and-anchors check (art bible + slot registry + confirmed batch plan); §3 gains the keyframe-is-not-a-boundary-frame discipline; §6.1 records that the default drama workflow also carries AddGuide (UI 续接 group, bypassed by default).

## Rev0.4-p0.8 — single authority: UI workflow only, on-the-fly API, qwen multi-image (2026-12-06)

- **templates 里不再维护 API 副本**：删除舞蹈/短剧/qwen21 三份 API 副本（漂移实锤：副本缺续接链与 LoadAudio、qwen 副本 images.image_2 错接显示节点）。`workflow-to-api.md` 升级为"定制一律从 UI 版现场生成 API（ui_to_api + 按需定制），产物落任务目录"；`workflow-recipes.md` 底料条目改为 UI-only。
- **ui_to_api 修复纯 widget 丢失（根因级）**：无 inputs 条目的节点（UNET/CLIP/VAE Loader、Power Lora Loader、ResolutionSelector、Seed、ManualSigmas、TextEncodeQwenImage21 等）的 widget 值此前被静默丢弃，服务端落到类默认值——qwen 底料会换错三个模型文件、短剧底料丢全部 12 个 LoRA。现按前端导出语义补回 `widgets_values_named`（跳过 divider/按钮/预览/control_after_generate 等 UI 专用 widget），已有连线/已发出的键不动。
- **qwen 图片路线多图打通**：`TextEncodeQwenImage21.images` 是 autogrow 槽（1-based，上限 16）；`gen_image.py` 改为 UI 现场转换 + 按任务图数接线（图1 复用底料 14→6 链，图2 起动态扩 LoadImage→Scale 链）；prompt 直接写编码器节点 9 的 `prompt` widget（UI 节点 16 只喂"看图生文"辅助链，与生图无关）；文生图运行/导出同时摘除主参考链，作者本机桩图不再触发 LoadImage 执行失败。
- **一份派生工作流同时服务锚点图与变体图**：映射新增 `switch_by_refs`（按 refs 有无切文生图/图生图潜在源）与 `image_input.primary_slot/scale_node`（make_workflow 随 refs 摘/接主槽）；Runner 侧 `render` 的占位符注入支持 `start_index`（默认 0 行为不变），单槽 `image_input` 消费 refs[0]、多槽键从 refs[1:] 起注入，摘除循环按 start 偏移；`build.py` 占位符校验与 `resolve_node` 探测同步按 start_index。
- **qwen UI 底料清理**：摘除 images.image_2←showAnything 错接连线（link 6）；按 IMAGE_GEN.md 既有 LoRA 规则移除 lora_2/3/4（其中 lora_4 为 on 状态且不在随包下载清单，必炸），仅留一致性无偏移 0.7。
- `expand_workflow_image_slots.py` 通用化：`--target-class/--slot-prefix/--start/--max-slots/--scale` 支持 qwen autogrow（1-based）与 H3（0-based）两种槽结构。
- **Runner 内嵌转换器同步 widget 恢复**：run_all.py 内嵌的 ui_to_api 副本补同一修复（pyrunner 路线此前同样丢短剧 LoRA 清单），parity 测试增加纯 widget 恢复 + UI 专用 widget 剔除用例。
- **新增 `tools/add_lora.py`**：用户确认加 LoRA 后的统一加挂入口——`Power Lora Loader (rgthree)` 追加 `lora_{N+1}`（服务端 `load_loras(**kwargs)` 收任意 `lora_*` 键、无槽位上限，已从本机 rgthree 源码证实）、`LoraLoaderModelOnly` 插链（下游自动改接）与 `--replace`；带 UI 格式拒绝、禁止覆盖原文件、多候选必须 `--node` 等守卫。`workflow-to-api.md` 底料表、`IMAGE_GEN.md` LoRA 规则、`LORA_DECISION.md` §五同步引用；回归测试 `tests/test_add_lora.py` 15/15 通过。
- 离线回归 31/31 通过（转换恢复/摘链/扩槽/多槽语义/双态工作流）；仓库测试 3 failed 101 passed，与 HEAD 完全一致（失败为既有 DANCE-CHOREO-MISSING 校验门，与本批无关）。

## Rev0.4-p0.9 — qwen image route: first batch-0 execution and its fixes (2026-12-06)

- Execution evidence: EP1 batch 0 (male lead anchor, female lead anchor, two scene plates; txt2img 1024², fixed seeds 20261206-09) generated and registered per the naming contract in `refs/`, with prompts compiled from the art bible and AU character visual entries — the five-layer system's first full closed loop (art bible → recipe → anchors → hung back into prompts as Subject/authority references).
- `tools/gen_image.py` fix: the bundled UI base's `filename_prefix` carries a `%date:...%` template that only expands in the web UI; submitted via API it entered the filename verbatim, Windows parsed the colon as an NTFS data stream, every run overwrote the same 0-byte output file, and all history segments pointed to the last image. The tool now expands the template at submit time and appends a `_s{seed}` suffix for uniqueness.
- `cf-server-bootstrap.md`: launch env gains UTF-8 trio + proxy removal (a ComfyUI log emoji threw `UnicodeEncodeError: 'gbk' codec` on redirected stdout and killed the server on first boot); model-presence verification is now authoritative against the running instance's `object_info` with per-class field names, guarding against stale `extra_model_paths.yaml` pointing at an empty directory making file-existence checks falsely report "all present".
- `IMAGE_GEN.md`: records the filename_prefix trap, model-root wiring via a task-level `extra_model_paths.yaml` + `--extra-model-paths-config`, verified Chinese prompts, the field mapping table, and the known issue that `setup_comfyui.py plan --preset qwen-image` can falsely report "All present" (fix owned by that tool's in-flight refactor).
- `reference-strategy.md`: registry lifecycle gains the standard task-side artifact list (art-bible / reference-map / knowledge_trace / segment-chain).
- Variant derivation follows the `workflow-to-api.md` §5 symmetric rule: switch states follow task inputs (the bypassed snapshot is not authoritative); every declared input chain (anchors / keyframes / `video_ref` / audio) must be enabled and traced along the wires to the final `SaveVideo` output, checked item by item against the declared `audio_file` / `ref_files` / `video_ref`.

## Rev0.4-p0.10 — drama base LoRA cleanup: effect slots removed, acceleration untouched (2026-12-06)

- The drama default UI base's `Power Lora Loader (rgthree)` carried 12 effect LoRA slots (电影感/换头/换身/Edge0T_H3_AV etc.), one of them ON — none of them acceleration. All 12 entries removed from both `widgets_values` and `widgets_values_named` (the p0.8 restore reads the named map; cleaning only `widgets_values` silently resurrects the list on the next conversion). Acceleration LoRA `minimax_h3_ref2v_turbo_4step` on node 169 is untouched (R-003 default keep). Adding LoRAs back goes through `tools/add_lora.py` + `LORA_DECISION.md` user confirmation, same as the qwen base.
- Same-session task instantiation (EP1, six segments): first/cont/kf variants derived from the cleaned base all show zero effect slots; build green. `setup_comfyui.py plan --preset qwen-image` known issue from p0.9 stands (presence check fooled by stale extra paths; fix owned by the tool's in-flight refactor).

## Rev0.4-p0.11 — execution-round constraints: scaffold verifier, LoRA dual-source cleaner, in-graph keyframe recipe (2026-12-06)

- Adds `tools/verify_task_scaffold.py`: scripts the PROJECT_SCAFFOLD §2/§4 constraints — launch trio and Runner byte-identical to the shipped templates, build artifacts present, prompts carry the H3 BODY marker and match the segment count, model paths task-local, no stray scripts in the task root; `--fix` re-copies the copyable items from the repo, everything else is reported for human handling. Verified on the live EP1 task (pass) and a stripped synthetic dir (fix path fills the trio).
- Follow-up (same day): the standalone cleaner tool was withdrawn — the 12-slot removal was a one-time template fix ordered by the user, not a routine deletion operation. The durable lesson (Power Lora Loader edits must clear both `widgets_values` and `widgets_values_named`) moved into workflow-to-api.md as an editing caution.
- workflow-recipes: R-001 amended to the SaveVideo contract (the enable_continue_chain product still outputs VHS_VideoCombine gifs; post-surgery per workflow-to-api §5: drop the VHS output, add CreateVideo+SaveVideo, converge Ref2VA reference slots to the task's anchors, close chains the task doesn't declare); new R-004 (in-graph last-frame continuity reference via video_ref — keyframes never become files, the naming contract dissolves).
- reference-strategy.md: the keyframe section now prefers the in-graph last-frame chain (R-004) over the extract-pseudo-scene; the file-based naming contract stays as the two-phase fallback. Power Lora Loader prop-name examples in the same doc were genericized (source-novel anchors are project material).
- Evidence: EP1 project.json built green with all six scenes wired (S02 AddGuide chain via video_ref; S04-S06 keyframe variant with per-scene video_ref); task scaffold verifier passes on the live task.

## Rev0.4-p0.12 — enable_continue_chain SaveVideo contract fix + preview plugin removal (2026-12-06)

- `tools/enable_continue_chain.py` three fixes, verified on both H3 bases: (1) leaf preference now SaveVideo-first - the tool previously picked VHS_VideoCombine (gifs key, rejected by the current Runner contract) when the group contained both; (2) the disable loop no longer bypasses output-class nodes inside the enabled chain reach (CreateVideo 174 was being cut, stranding a lone SaveVideo); (3) enabled VHS_LoadVideo nodes get format=None (AnimateDiff default hazard).
- VHS_VideoCombine outputs in the enabled chain are swapped in-graph to CreateVideo + SaveVideo (videos key), so both drama and dance cont variants are contract-compliant without manual post-surgery (verified: dance cont 39 nodes SaveVideo 213_sv; drama cont 36 nodes SaveVideo 184).
- Both shipped bases (dance/drama UI) had their ModelPreviewOverrideKJ preview nodes removed with the model chain wired direct (KJNodes itself stays - the cont chain depends on its GetImageRangeFromBatch); workflow-to-api pitfall list records the trap. Same removal applied to the EP1 and dance-v4 task-side API variants.
- EP1 two-segment run passed end-to-end on the fixed derivation: S01 first-chain (3 anchors, Ref2VA -> SaveVideo 92), S02 AddGuide continuation (video_ref injected, LoadVideo 362 frames, SaveVideo 184), merged 21.32s 672x1216@24.

## Rev0.4-p0.13 — dual engine: Tela glue layer alongside ComfyUI (2026-12-06)

- Adds an `engine` switch (`comfyui` default / `tela`) to the pipeline: the AI writes `engine` in `task/build-config.json`, `templates/build.py` passes it through, and `runner/run_all.py` picks the engine from `--engine` > `project.json.engine` > `comfyui`. Segment plans, prompts, reference mapping, build config, state machine, resume and concat are shared; only the engine, template and maps differ. ComfyUI behaviour is unchanged (the 140 pre-existing tests still pass).
- Tela lane = a single-node parameter template in ComfyUI-API shape (`TelaVideo` / `TelaImage`; `templates/tela/`), referenced from the build config with `skillpack://` so no machine path ever appears in a config. Maps keep the existing vocabulary; `video_input` targets `ref_video_0` (motion guide) or `chain_last_frame` (continuation: the previous segment's last frame becomes the last `<Picture N>`, following Tela's documented I2V recipe).
- Runner gains `TelaClient` (HTTP `tela serve`: `/v1/videos` job, poll, `/content`, delete) and `TelaCliClient` (one `tela render` per segment, tree-killed on timeout), an ASCII staging work dir (Tela is a narrow-char entry on Windows), a start-up weight check (`/v1/models` or `tela doctor --json`) that lists what is missing instead of silently swapping models, and honest failure semantics: render failure needs `--retry-failed`, a job gone from the server is resubmitted, a timed-out segment is reclaimed on the next run instead of resubmitted, and a cancel attempt reports whether Tela accepted it.
- Validators became engine-aware without changing ComfyUI rules: `tools/validate_prompts.py` counts the continuation frame as a picture slot, allows `<Video 1>` only on Tela guide segments, and does not spend continuation budget on guide segments; `verify_task_scaffold.py` does not require `extra_model_paths.yaml` for Tela tasks; `verify_workflow_inputs.py` skips Tela templates.
- `templates/start_gen.ps1` branches on the engine: the Tela branch starts its own `tela serve`, waits for `/health`, runs the Runner with `--base-url`, and kills the server it started; `tela_transport=cli` starts no server; `tela_autostart: false` connects only. Same discipline as the ComfyUI branch — no online reuse; server lifetime is bound to the window.
- `tools/tela_env.py check`: read-only probe (finds `tela`, reads `tela doctor --json`, checks files against `templates/tela/profiles.json`, prints each missing file with the official download command). It never downloads or installs; in `--json` mode every exit code emits a JSON object. Downloading stays a user-confirmed step documented in `TELA_SETUP_GUIDE.md`.
- Docs and AI flow: new `TELA_SETUP_GUIDE.md` (install, weights, model directory, verification, licence — official facts only) and `skills/python-script-generator/references/tela-engine.md` (template format, maps, input order, transports, failure semantics, preflight). Entry docs now carry the Tela lane: the engine question at P0 (`FIXED_PIPELINE.md`, `USER_INPUT_GUIDE.md §0.6`, `skills/intent-router/SKILL.md`), the read-only probe and confirmation gate before any download, the P4 summary contents, P5 launch, P6 monitoring and the per-engine stop contract.
- Pre-existing defects found by the new end-to-end tests and fixed: (1) `make_concat` interleaved silent lavfi inputs between segment inputs, so the filtergraph indices were wrong and ffmpeg failed whenever a silent segment was followed by more segments; (2) each silent segment was padded with 3600 s of silence, stretching the merged file to an hour per silent segment; (3) the continuation-dependency preflight read the placeholder name, so "chain points to a later segment" was never caught; (4) `tela_env.py` looked LoRAs up by id in a table keyed by file name, so a missing LoRA was never reported; (5) the launcher's Tela branch built a `cmd /c "…"` command that starts with a quote, so cmd stripped the first and last quotes and `tela serve` could never start (syntax parsing cannot catch this).
- Tests: `tests/test_runner_tela.py`, `tests/test_tela_env.py`, `tests/test_launcher_tela.py` (runs the real PowerShell launcher against a fake `tela serve` and a stub Runner; Windows only), `tests/test_runner_concat.py` (silent-segment regression), `tests/tela_support.py` (fake tela CLI and HTTP server), and Tela cases in `tests/test_build_template.py`.
- Verification status: everything above is covered by automated tests against fake Tela processes. **No real-GPU run has been done** — the templates' sampling recipes come from Tela's documentation and are marked as such; `TELA_SETUP_GUIDE.md §12` and `tela-engine.md §12` are where real-machine results get recorded.

## Rev0.4-p0.14 — 运行层参数（段范围 / 段间休息 / 完成后关机）与清晰度接线 (2026-12-06)

- New `runtime` block in `task/build-config.json` → `project.json`: `segments` (from / to / only), `rest` (every / minutes), `shutdown` (enabled / delay_s). Runner CLI mirrors it (`--segments`, `--from-seg`, `--to-seg`, `--force-rerun`, `--rest-every`, `--rest-minutes`, `--shutdown`, `--no-shutdown`, `--shutdown-delay`, `--aspect-ratio`, `--megapixels`). One precedence rule everywhere: **启动参数 > `project.json` 的 `runtime` > 包默认值**; the effective values and their sources are printed as one `运行层参数` line in `run.log`. Runtime params are **not** part of the segment fingerprint, so narrowing the segment set never re-runs the segments that were not selected.
- Segment range only decides the *submission set*: prompts, reference images, audio and durations on a segment are untouched. Already-finished segments are still skipped by the product-file rule. `--force-rerun` re-runs the selected segments and renames the old product to `<name>.prev<ext>` first, so nothing is lost.
- Segment rest defaults to **every 3 segments / 10 minutes** and only ever happens between two segments (never inside a submitted task). ComfyUI frees VRAM through `POST /free` (`unload_models` + `free_memory`); engines without that endpoint (Tela) degrade to a plain wait and say so in the log. The log records which rest, after which segment, how long it waited, and whether the VRAM release actually happened.
- Shutdown is **off by default**. It fires only after every selected segment succeeded and the merged file exists; a failed, interrupted or errored run never reaches it. `--silent` does not trigger it unless it was explicitly enabled. Windows `shutdown /s /t`; the request is logged and written to `shutdown-requested.txt` before it runs.
- Continuity integrity (R5): a mapped `image_input` / `audio_input` / `video_input` slot that gets no value is now a hard failure naming the slot instead of silently submitting the workflow's stale default (ComfyUI lane only — a Tela slot's default empty string legitimately means "not provided"). A `video_ref` pointing at a missing segment product names the broken dependency chain, and a continuation segment without a `video_input` mapping is rejected outright.
- Resolution wiring (R1): `output.quality_profile` (`preview` 0.3 / `standard` 0.8 / `high` 1.2; `custom` needs an explicit `megapixels` or `width`+`height`) is resolved to MP at build time and gated by `capabilities.megapixels`. Declaring an aspect ratio / MP **without wiring it to the workflow's resolution node is a build-time error** that names the node — the old behaviour was a silent no-op. A resolution change re-runs the affected segments automatically (old product kept as `.prev`), and the concat step refuses to merge segments of different sizes instead of upscaling silently.
- Input/output directories (R6): an empty `comfy_input_dir` now means **the task directory's own `input/`**, which is exactly what the launcher passes to the instance as `--input-directory` — so assets stop landing in the ComfyUI installation directory. An explicit value is probed at start-up (exists and writable) and every copied slice is checked against the instance's own input directory with `GET /view?filename=…&type=input` (the `/object_info` options list is a cached snapshot and is only used as a hint). The shipped dance example had `C:/ComfyUI/input` hardcoded — that is fixed.
- Tests: `tests/test_runner_runtime.py` (38 cases: precedence, segment range, slot guard, dependency chain, input probe, rest, shutdown, resolution re-run, mixed-resolution concat, CLI range). Full suite: **298 passed**.
- Verification status: all of the above is covered by automated tests. The R1 wiring error and the R6 visibility probe were additionally verified against a real workflow's `ResolutionSelector` node (115) in a live task directory; no GPU generation was triggered by this change.

## Rev0.4-p0.15 — 启动器引擎切换与运行时稳健性 (2026-12-06)

- `templates/start_gen.ps1` 现在一次性决定引擎，并把决定交给 Runner：**`--engine`（命令行）> `project.json` 的 `engine` > 交互问一次**。问句固定为 `引擎：[1] ComfyUI   [2] Tela`，**回车 = 默认**：工程声明了 `engine` 就用它，没声明就是 **ComfyUI**。选定的引擎以 `--engine <engine>` 传给 `run_all.py`，因此**启动器是引擎的唯一决定方**（Runner 自己仍只认 `project.json`，不再有第二份真相）；换引擎真的会换 Runner 走的通道，而不只是换个日志。
- `--silent` / `--no-interactive` 不问：直接用 `project.json` 的 `engine`，没声明就是 ComfyUI；重定向的 stdin（自动化）用带短超时的轮询读一行，**不会把自动化挂死**；真控制台用 `Read-Host` 交互。启动器不认识的引擎（`--engine flux`）在起任何服务之前就被拒；工程声明与实际选择不一致时先打一行「警告」，Runner 随后也会因模板类型不符而拒绝。
- **同一脚本里的编码缺陷（挡住上面这条功能）**：`Get-Content -Raw` 不带 `-Encoding` 时在 PS 5.1 按 ANSI 读，UTF-8 无 BOM 的 JSON 只要含中文就被读坏——`project.json` 是静默失败（`engine`、`server` 全被忽略，引擎因此落到默认分支），`execution-policy.json` 会打一行 `WARN` 并让 `comfy_input_dir` / `comfy_output_dir` 全部落空。两处读取都改成 `-Encoding UTF8`（带 BOM / 不带 BOM 都验证过）。
- **Runner 自举在 Windows 上的崩溃**：`bootstrap_environment()` 用 `os.execve` 切到项目 `.venv` 解释器，而 Windows 上 `os.execve` 会以访问冲突崩掉（`0xC0000005`；本机 Python 3.13.5 的系统解释器与 venv 解释器都能复现，连 exec 自己都崩）——「在任务目录里 `python run_all.py`」这条被 README 记录的路径整条死掉，退出码也没了。Windows 改为子进程 + 透传退出码（stdout/stderr 仍是当前控制台，进度照样实时刷），POSIX 仍用 `execve`。启动器路径本来不受影响（它自己设 `H3AV_BOOTSTRAP_DONE=1`，跳过自举切换）。
- Tests: `tests/test_launcher_tela.py` 增补引擎选择用例（答 2 把 ComfyUI 工程切到 Tela 通道、答 1 把 Tela 工程切到 ComfyUI 通道、回车保留工程声明的引擎、`--silent` 不问、无声明时默认 ComfyUI、非法引擎被拒、中文 JSON 能被读出来），Runner 的 argv 断言补上 `--engine` 这一对参数；新增 `tests/test_runner_bootstrap.py`（临时目录里真跑一次 venv 切换，确认不崩且退出码透传）。全量：**308 passed**。
- Verification status: 启动器在临时任务目录里对假 `tela` 服务与桩 Runner 真跑通过（无真实 GPU 运行）。ComfyUI 通道的 `--engine` 交接在脚本里断言过，但没有进测试执行流——该通道固定占用 8188 端口，不适合放进单测。


## Rev0.4-p0.16 — 连续性两档政策 (2026-12-09)

- 新增唯一权威 `references/generation-continuity-policy.md`：普通连续性默认取上一段前部最多 2 张普通参考图（建议 10% / 30%，禁止尾帧），不指定首帧/尾帧、不继承机位/景别/姿态；只有导演明确设计同一个不中断镜头且总时长 >15 秒，才拆 Job 并显式使用 `MiniMaxH3AddGuide`。
- 舞蹈 / 短剧 / H3 提示词 / reference-mapper / build-config / reference-strategy / tela-engine / examples 同步改写，删除把“段间动作承接”默认解释成尾帧续接的旧口径。
- 执行层：`templates/build.py` 不再把 `segments/*.mp4` 自动映射为 `chain_last_frame`，新增 `addguide` 字段与 AddGuide 真实接线校验（未 bypass、CONDITIONING 到 BasicGuider、再进采样器、image 上游为 VHS_LoadVideo）；`runner/run_all.py` 删除自动抽末帧注入，旧 `chain_input` 明确报废弃；`tools/tela_migrate.py` 不再推荐 `chain_last_frame`；`tools/enable_continue_chain.py` 写出前校验 AddGuide 真接通；`tools/engine_smoke_matrix.py` 移除旧 chain 用例，改为前部普通参考。
- Schema：`creative-decisions`、`drama-plan-v2`、`drama-director-plan-v1`、`project`、`build-config` 更新；`seam_method` 不再必填，旧枚举值迁移。
- Tests：新增 `tests/test_continuity_policy.py`；更新 build / Tela view / drama example。构建、计划合同、Runner runtime、mock integration、workflow preflight 通过；完整 Tela E2E 受本机 fake media 路径影响未全跑。

## Rev0.13.0 — 故事剧本完整交付与小说项目状态 (2026-12-12)

- 吸收 `PenglongHuang/chinese-novelist-skill` v2.4.0（MIT，commit `15b6100`）的章节状态、章节摘要、逐章写前/写后、信息边界、数字一致性、完成门槛与 retcon 影响面，改写为 `references/narrative/novel-project-state.md`。未导入 Node 脚本、`02-写作计划.json`、书房界面、固定 3000 字、每章强制钩子或并行写作状态机。
- 新增 `references/narrative/screenplay-delivery.md`：完整短剧成稿九项、单集/多集/系列单元剧分流、`00-delivery.md` 模板、分场正文格式、结尾兑现、交棒与检查表；明确大纲、梗概、分集表、“省略”不能冒充完整剧本，交付级别必须诚实。
- `story-developer`、`screenplay-writing`、`novel-writing`、`creator-interview-protocol`、`narrative/README` 同步；短剧进入写作前先定作品形态，剧本阶段仍不受 H3 单 Job 15 秒限制。
- `story-regression-cases.md` 扩到 STORY-01–19：新增完整短剧、按 AI 判断直接完成、爱情、悬疑、12 集连续剧、喜剧、完整剧本交导演不重编。必须真实模型会话执行，未运行只能记 `NOT_RUN`。
- Tests：`tests/test_story_development_contract.py` 22 项通过；全量 1279 passed / 43 skipped。行为回归与真实剧本质量 `NOT_RUN`，不得把合同测试当创作能力验证。

## Rev0.14.0 — 角色连续性与多模态权威 (2026-12-12)

- 身份与外观状态拆开：`handoff.characters[].appearance_state_asset_ids`、`handoff.appearance_transition(kind+reason)`；asset-registry 增 `state_family/effective_scope`，reference-map 增 `character_id/asset_id/state_key/authority_dimensions/effective_scope`，reference-registry 增妆发/年龄/伤势/身体状态/饰品/胡须/表情等可选权威维度。
- 修复 Job Context 声线漏选：实际发声行不再依赖 `voice_profile_id` 是否存在；缺失/未知/角色不匹配写 `voice_binding_errors`，仍保留该角色 base profile；新增 `speaker_bindings`、`voice_profile_hashes`、`appearance_state` 与外观连续性警告。
- `voiceProfile` 增 `voice_family_id/voice_kind/variant_of/scope/profile_version/description_hash`；同一角色同一语言只允许一个 base，variant 必须有 scope；新增 `tools/voice_profile_hash.py` 生成/检查固定声线描述 hash。
- `drama.py` 增声线注册/绑定/hash 检查与外观状态资产 owner/active/transition 检查；固定描述缺失、音色参考未注入只记 `N_*`，不冒充听辨质量。
- 文档同步：ASSET-STATES 状态包/时间范围/双胞胎与身体互换；reference-mapper 对象/维度/时间/不继承与服装模特边界；audio-direction 固定声线、`<Audio N>` reference vs `fully_copy`、系列声线族；h3-prompt-integrity 与 G2/G3 审计加视觉状态/声音身份两条轨道；人物与连续性评审加声线漂移与外观状态证据。
- `templates/build.py` 消费 `effective_scope`（数组任一命中），并把 `character_id/state_key/authority_dimensions` 带进参考条目；同一角色同一维度被两张图同时声称时直接报冲突，不按数组顺序或 Picture 编号自动选。跨 Scene 外观状态仍由评审人工比较。
- Tests：新增 `tests/test_character_continuity_contract.py` 19 项、`test_reference_scope.py` 4 项新增；全量 1302 passed / 43 skipped。真实同脸/同服装/同声线回归 `NOT_RUN`，未启动模型、未连 ComfyUI/Tela。

## Rev0.15.0 — Script-first 工程配置 (2026-12-12)

- 新增 `tools/gen_build_config.py` 与 `h3av config generate`：从 `project.json`、`reference-map.json`、`cuts_manifest` / `segment_plan`、实际提示词、Tela `profiles.json` 与 `tela-video-ref2va.json` 生成 `task/build-config.json` 和 `task/build-config.source.json`；缺失、重复、映射不完整直接报错，不猜引擎、素材、段数或时长。
- Schema 只作程序校验合同，不再是 AI 的复制模板；六个 `build-config.*.example.json` 移到 `tests/fixtures/build-config/`，正常流程不复制任何示例。
- `segment-plan` 的逐段 `ref_files` / `audio_file` 写入 `scenes.overrides`；`cuts_manifest.file` 映射为 `audio_file` 并生成 `derive` / `copy`；Tela 生成 `output.align=32`，能力值统一取 `single_pass_frames=651`、`single_pass_seconds=27.125`、`fps=24`、`max_segment_seconds=120`。
- 修复：`_gate_run_tool(capture=False)` 三元组解包；`final_format` 在 prompts 阶段检查 `## H3 BODY` 缺失/空正文；`describe_generation` 全量输出参考图/音频/视频/LoRA 描述与 `segment_ids`，不再 `[:3]` / `[:300]` 截断。
- 文档同步：`build-config.md`、`tela-engine.md`、`python-script-generator/SKILL.md`、`workflow-adapter/SKILL.md`、`FIXED_PIPELINE.md`、`PROJECT_SCAFFOLD.md`、`USAGE.md`、`TROUBLESHOOTING.md`。
- Tests：新增 `tests/test_gen_build_config.py` 11 项、`tests/test_h3av_gate_unpack.py` 3 项，`test_delivery_and_gate` / `test_describe_generation` 增用例；全量 1319 passed / 43 skipped / 25 subtests。全新工程完成 `project create → config generate --preflight → build → describe_generation`；真实模型出片 `NOT_RUN`。


## Rev0.16.0 — 连续镜头多关键帧的人物唯一性与时序绑定 (2026-12-12)

- `reference-map.assets[]` 新增可选 `shot_id`、`instance_id`、`instance_kind`、`subject_binding`、`keyframe_order`、`time_position`、`temporal_role`、`keyframe_control`、`state_asset_ids`；关键帧字段必须成组出现，不另建关键帧数据库。
- 构建器把同一 `shot_id + character_id` 的多张帧编译为 `keyframe_groups`：同一角色同一镜头必须复用同一 `instance_id` 与同一 `Subject`；两个 `primary` 实例、跨段 Subject 变化、order/time 重复、字段缺失或混用输入机制直接报错。镜像/屏幕/照片/克隆/替身必须显式写非 primary 的 `instance_kind`。
- 提示词新增脚本注入的 `KEYFRAME TEMPORAL BINDING` 段：说明这些 Picture 是同一人物的按时间排序帧，姿态按顺序发生，人物数量由镜头 cast/blocking 决定；只有 `native_keyframe` 才声明原生时间码硬控制，普通多图参考如实写 `reference_images` 软约束，多格分镜写 `storyboard_panels`。
- `reference-resolution` 增 `keyframe_groups` 与引用项关键帧字段；`ASSET-STATES`、`reference-mapper`、`h3-prompt-integrity`、`prompt-self-audit` 同步“关键帧数量不等于人物数量”。
- Tests：新增 `tests/test_keyframe_binding.py` 6 项；全量 1325 passed / 43 skipped。真实模型出片与 `IDENTITY_INSTANCE_DUPLICATION` 视觉检出 `NOT_RUN`。

