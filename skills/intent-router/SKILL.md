---
name: intent-router
description: 从用户目标识别 H3 创作与制作交付：故事开发、音乐与舞蹈/舞蹈 MV、短剧/剧集、动作迁移与翻拍、Galgame、视觉资产、成片审查/修复与跨领域编排；按需要主动发现专业能力与知识，不把输入压缩成固定路线或关键词。
---

# 意图路由

## 单输入创作升级入口

Single-Input Creative Upgrade。所有创作共享的入口行为，不是新业务路线，不新增 JSON、报告、阶段或门禁。用户给创意、文案、素材、已有提示词或完整方案后，先判断作品目标、输入成熟度与真正需要的能力，再交现有主路线；用户不需要预先知道要不要音乐导演、资产导演、正式视觉资产或 H3 模式。

### 无工程的 H3 联合试排

由 AI 读懂自然语言，按终点选择主路线与专业能力。需要结构化路由时调用 `python scripts/h3av.py knowledge browse --route <路线> --brief "<原话或保留锁定项的委托>"`；已选定专业入口可加 `--use ...`。纯自然语言对话可直接读对应专业 Skill，不必先跑命令链。长文用 UTF-8 标准输入 `--brief -`；一句话舞蹈也要先确定音乐来源。已有工程沿用 `task advance`。

- 试排默认在对话内交付；用户指定模拟目录时，所有写入以该目录为根。草稿区分已锁定内容、候选与待授权项；不编造路径、素材或参考槽。
- 试排只开放 `assignments` 构思；`planned` 是所选入口与技术依赖清单，不是强制执行顺序。`--story-source seed|screenplay|none|undecided` 缺省 `none`：`seed` 才交 story-developer 推导人物因果；`screenplay` 沿用已有剧本；`none` 用于动作、表演、光影、运镜或开放短片，直接由业务导演设计。不强制发展故事。
- 舞蹈用 AI 判断音乐来源：`--music-source original|existing|none`；只有明确无音乐才用 none；遇到 NEEDS_MUSIC_DECISION 先补选，不默认静音。
- 只做提案或提示词时直接给对应交付物；不冒充已通过资产绑定与编译校验的正式 `prompts/jobNN.md`；`h3_prompt_ready` 仅表示正式工程编译输入就绪。
- 用户方案/提示词/分析授权不含创建工程、调用图片/音频/视频模型或扩图授权；真实提交生成仍按 `USER_INPUT_GUIDE.md` §8 确认门执行。

### 先完成入口判断

1. **交付目标与权限**：分清设计/提示词/分析、独立音乐、视频工程或多领域项目；锁定用户已说的时间、画幅、帧率、人物、服装、场景、动作、屏幕方向、声音与禁止项。未获明确授权不建工程、不启动模型、不把提案当授权。
2. **输入成熟度**：
   - 一句话/故事种子：叙事与媒介未成立才走 `story_seed → story-developer`；非叙事的一句话视频/舞蹈/配乐直接进业务路线，不强制发展故事。
   - 详细文案/分镜/已有提示词/完整方案：不重造故事、不重做已完成决定，只补编舞、音乐、摄影、表演、连续性与跨领域缺口。
   - 图片/音频/视频或参考视频 + 人物图：说明素材能支持与不能证明什么；参考视频先区分动作迁移与翻拍，只给人物图不擅自虚构人物故事。
3. **Creative Grilling（默认面向用户的启发式创作 + 自主决策）**：按[创作访谈协议](../../references/creator-interview-protocol.md) §2A.1 做 Reframe，再按 §2A 推敲、比较有实质差异的做法与代价。灯光、摄影丰富度、LoRA、未指定音乐和普通结构参数默认由 AI 自决，但把 1–3 条高价值创作机会、关键术语与推荐方向写进回复（不需用户回答）。用户说“随机发挥/你来设计/按你的专业判断”不取消启发；只有重大方向冲突才问 1 个最影响方向的问题并附推荐；用户说“全自动/无人值守/不要打断/直接做完”才切协议 §3.4 全自动（只取消等待，不取消 Reframe、推敲与自检）。成熟方案只补真缺口；局部修改、技术修复与续跑继承已有决定。收敛时提醒：全部原生提示词完成后按协议 §4 做创作闭环自检。
4. **跨领域机会规划（先构思，后调度）**：先按协议 §2A.2 主动探索跨领域艺术机会——其他艺术门类、媒介实验或表演传统的机制，或现有能力能打开的新观看方式，能否让这部作品超出一眼可猜的常规组合；有真正增益的机会再判断需要哪些专业入口：**music-director**（已有音乐、仅需设计/提示词，还是待授权生成）、**asset-art-director / 图片流程**（角色身份、服装、场景、首尾帧/关键帧、Opening Hero、动作分解宫格；只走本地正式资产链路）、**镜头/分镜**（复杂调度才评估多格专业导演分镜）、**h3-multimodal-prompt**（按已有素材建议 T2VA / I2VA / FL2VA / Ref2VA；无素材写成“有 X 才走 Y”，不虚构 `<Picture N>`、`<Audio N>` 或首尾帧绑定）。不要求每个项目调用全部专业入口；没有真正增益就不借跨领域，极简、非叙事、纯类型也可以是主动选择；`cross_domain_navigation` 只是能力导航，不能代替创意构思。建议模式必须有素材/能力证据。
5. **形成提案并交接**：回复给出简短创作升级提案——主路线与交付范围、创作命题与结构、本轮创作启发、跨领域需求、现在能做的与待授权项、唯一待决问题（如有），并提醒全部原生提示词完成后执行协议 §4 创作闭环自检。交接按现有权威落点（不新增 `creative-intake`、`creative-brief-v2` 或第二决策账本）：
   - 创意命题、取舍与艺术选择写入 `task/director-manuscript.md`（唯一艺术权威），不另建 `director_intent` / `art-direction.json` 必填表；用户明确裁决/授权可记到 `project.manifest.json` 交付范围或 `task/common/decisions.jsonl`；客观素材与音乐事实按需写 `task/creative_context.json` 或素材登记。未决项留在当前提案说明，不强制 `open_questions` 表。
   - 需要原创音乐/配乐设计时，先在路线母稿记明用途与边界，再交 `music-director` 写独立 `music-plan.json`（工程内为 `task/music/music-plan.json`）；音乐生成仍待授权。
   - 人物身份、场景或道具缺口写入业务导演母稿的参考/资产声明与 `task/common/asset-registry.json#requests`（短剧由导演计划字段派生），已授权才由 `asset-art-director` 生产，不默认生图。
   - 正式视觉资产只在需要时声明：多格分镜写入 `task/storyboard.json` 或短剧 `task/drama/drama-plan.json` 根级 `lineart_keyframes`；动作分解宫格由 `action_previsualization` 声明；首尾帧/中间关键帧/Opening Hero 写入 `task/common/asset-registry.json#requests`（`kind=keyframe`，带 `shot_id`/`keyframe_order`/`temporal_role`/`keyframe_control`）；普通镜头不声明。没有预览画布、审批或确认阶段。
   - H3 模式建议记在路线意图/决策中；真实模式与参考槽以实际素材、锁定引擎与 capability/model-plan 编译证据为准。
   已有工程先读 `task.creative_brief`（`--details` 含 `cross_domain_navigation` 候选导航，不是需求清单）与 `task.commands.capabilities`；在其上补实际需要，不重启已完成推敲。简单作品可零跨领域调度；用户说“只测试/只出提示词/不建项目”时停在提案或提示词稿。

| 输入 | 入口动作 |
|---|---|
| 只给一句创意 | 主动发展创意，识别媒介与体验；叙事未成立才走故事开发 |
| 详细舞蹈文案 | 不重新采访，直接找编舞、音乐、摄影和连续性提升机会 |
| 详细短剧剧本 / 已有分镜 | 保留原文事实，检查戏剧、表演、分镜和连续性，不重造故事 |
| 参考视频 + 人物图 | 自动区分动作迁移与翻拍，先做源视频取证 |
| 只给人物图片 | 判断能支持哪些作品与视觉约束，不擅自虚构故事 |
| 已有 H3 提示词 | 检查创作意图和可执行性，必要时只优化缺口 |
| 完整创作方案 | 不重做已完成决定，只补真实缺口与待授权项 |

## 阶段执行卡

先判断交付物。无工程联合试排的 `--route` 只用 `dance`、`drama`、`motion_transfer`、`galgame`、`music`。故事开发、单独出图、线稿、工具接入与审片直接读专业入口，不把任务标签当路线参数。已有工程沿用原路线。全自动不替代确认或授权。

| 用户目的与输入 | 路线及下一步 |
|---|---|
| 一句话故事创意、角色概念、世界观或原创小说/剧本 | `story_seed` → `story-developer`，形成故事包后才决定媒介，不建视频工程；非叙事简短想法不强制发展故事 |
| 只写歌词/改写/原曲填词/多语填词/空耳 | **music-director** 作词填词：交付歌词即止，不启动模型、不建视频工程 |
| 原创歌曲、纯音乐、编曲设计、Suno/ACE 提示词 | **music-director**：只要设计/提示词即止；要成品音频需用户授权，走 ACE 适配层 |
| 短剧配乐、舞蹈原创曲、Galgame BGM/主题曲/角色歌、看图配乐 | **music-director** 专业实现；总导演定情绪节奏与用途，配乐不擅改上游意图；独立歌曲不建视频工程 |
| 已有音乐要 BPM/节拍/结构/歌词时间轴分析 | **music-analysis**：只做分析，不重新生成 |
| 已有母带交接给编舞/短剧/Galgame | 不重新生成：登记后按目标交接；先作曲再编舞才进 music-director |
| 舞蹈、已有音乐或歌词驱动编舞、卡点或无音乐正向编舞 | `dance` → `dance-director` 依据全曲与素材统一编舞和摄影 |
| 小说只改编剧本 | `story-developer` 交付完整剧本即停，不进入视频工程 |
| 完整剧本要制作视频或明确角色短片 | `drama` → `drama-director` 统一整集设计；原文事实与选角按需查 `novel-to-assets` |
| 开放短片、单镜头、非叙事街景或纯动作场面 | `drama` → `drama-director`，试排用 `--story-source none`。从画面变化、调度和声音入手，不强加人物、故事或对白 |
| 对打、武侠、动作特效 | AI 按时间轴选择主责。原创打斗归 `drama`，音乐主导的编舞归 `dance`，源片动作锁定归 `motion_transfer`。交锋读[武打调度](../../references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md)，涉及雨水、光效等因果另读[视效导演](../../references/film-directing-knowledge/VFX-DIRECTING.md)，区分现场表现与后期制作。用户无需点名技法，知识命中不证明引擎能执行 |
| 指定画风或询问风格锁定 | 先查[风格包索引](../../references/style-packs/INDEX.md)的适用与排除条件，例如水墨武侠。无检索命中不代表没有风格包，项目采用遵守 L3 选择及镜头范围 |
| 旁白、配音、环境声或事件音效 | 原路线导演先划分原声、H3 原生声与外部声，按需查[声音设计](../drama-director/references/audio-direction.md)。外部配音用 `audio.voice_generation`，环境及事件用 `audio.sfx_generation`。仅设计不生产，生成前核实授权，保留锁定音轨 |
| 用户自带 ComfyUI 工作流 | `execution.workflow_analysis` → `cf-workflow-analyzer` 只读核实 API 格式、输入输出与连线。仅分析到此停止。要求接入才交 `workflow-adapter` 做 `image_map` / `video_map`，不猜节点或启动工作流 |
| 已有镜头需拆段、规划长镜窗口或切音频 | `creative.segment_planning` → `video-segment-planner` 根据实际帧率、引擎边界与镜头时间轴映射 Job，技术分段不新增剪辑切点 |
| 已有成片要求审查、找问题或返修 | [审核政策](../../REVIEW_POLICY.md) → 原路线导演。按授权检查实际影音与母稿的差异，标明受影响时间范围，区分已见事实与推测。只诊断不改片，返修限于授权范围 |
| 目标音乐主导，可取舍源镜、重排节奏并原创编舞 | `dance` → `dance-director` 的 [fusion](../../core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化)，`video-reverse` 辅助取证 |
| 参考视频反推、动作迁移、换人替换、翻拍/重制（动作迁移与翻拍） | `motion_transfer` → `video-reverse`：先判动作迁移 vs 翻拍；固定动作迁移走 §6B 模板，改动作/表情/分镜/剪辑走逐镜翻拍规范；源视频逐个分析、联合分析后再编译 |
| 按需多格专业导演分镜 | `storyboard-lineart`：普通镜头不生图；只有显式 `lineart_keyframes` 才用通用 assets 生成中性人体代理 Cinematic Storyboard Lineart 并登记；不二次拼版；仅显式绑定 `reference-map.json` 才作 `camera_composition` 软参考 |
| 仅定妆/场景/道具图片或图片分析 | `image_only` → `asset-art-director` 或只分析，按交付目标停止 |
| 视觉小说、可点击分支、互动阅读、存档 | `galgame` → `galgame-director` / runtime，Ren'Py 原生工程 |
| 多领域交付、明确项目化管理 | `creative_os` → `creative-orchestrator`，使用共享 Core |
| 玩法型游戏 | `game` 能力未就绪，如实说明，不误入 Galgame |

## 关键规则

- 有实质歧义只确认会改变方向的高影响问题，其余可自决项给推荐默认值；无人值守可记假设并自决；不拆成 4–7 个并列问题追问。`user_confirmation` 不得伪造。新建工程目录命名按 [工作区](../../PROJECT_WORKSPACE.md) 由 AI 自选告知，不单设路径命名确认。
- 音乐是独立业务路线：不写 `project.json`、不判视频引擎、不建视频工程；需要落导演意图写 `music-plan.json`。纯歌词、纯设计、纯提示词不启动模型或音频服务。
- 路线隔离只是默认加载顺序，不是能力隔离：舞蹈/短剧/Galgame 工程需要原创音乐或配乐时读 [music-director](../music-director/SKILL.md)，跨域发现不改变主业务路线。
- 只有完整小说/剧本原文才触发 `novel-to-assets`；只有参考视频才触发 `video-reverse`。故事层不列 Scene/Shot/Job 或写 H3。
- 视频工程按现有入口登记 mode 与交付范围 `design_only/prompts/build/generate`；已有工程先 inspect，不重建或切引擎。纯设计/提示词/反推报告/图片/Galgame 纯文本不判视频引擎、不探测、不安装。真正视频执行前确定 ComfyUI 或 Tela 并锁引擎；不因权重缺失自动切引擎；试跑与真实验收分开。
- 连续剧集用同一 `drama` 工程，创建时可传 `--episodes N`，先定共享人物造型、场景布局、道具来源与跨集知情状态；每集时长只约束交付，不预设生成任务数量。
- 正式视觉资产按 [IMAGE_GEN](../../IMAGE_GEN.md) 与 [AGENT_ROUTE_GUIDE](../../AGENT_ROUTE_GUIDE.md) 的 scope 边界：只有显式 `lineart_keyframes` / 关键帧请求 / `action_previsualization.required` 才经通用 `assets needs → produce → fulfill` 触发本地图片能力；没有显式需求不生成图片、不产生资产需求、不要求预览产物。禁止宿主云端生图、远程 API、子代理绕过与本地不可用自动回退；用户许可图片生产不等于视频生成授权。
- 按需分镜流程：默认只用导演文字设计与 H3 提示词；普通镜头不声明图片需求；复杂开场/调度锚点/动作分解宫格由导演显式声明并按 [storyboard-lineart](../storyboard-lineart/SKILL.md)、[IMAGE_GEN](../../IMAGE_GEN.md) 与 [h3-multimodal-prompt](../h3-multimodal-prompt/SKILL.md) 执行；图片不自动用于视频输入或首帧。
- 短剧交接前核对用户原句：用户明确要求的交锋/因果特效归入 `user_requirements`，不把导演推测记作用户要求。
- 导演设计时以 `reading plan` / `task next` 的 `knowledge_navigation`（或 `knowledge browse --route R [--project P]`）作索引入口：L1 导演判断、L2 技法按需、L3 风格/案例默认隔离（须 `knowledge_policy.select` 显式选择）。先按 [知识使用协议](../../references/agent-knowledge-use-protocol.md) 用具体问题检索，再由 AI 写回母稿；`cross_domain_navigation` 用于执行能力候选，知识协同用 `related`；不生成知识图 JSON。

## 详细原文

- [references/routing-and-interaction.md](references/routing-and-interaction.md)：故事预路由、意图引导、判定表、跨路线规则。
- [references/engine-and-model.md](references/engine-and-model.md)：执行引擎锁与逐 Job 模型路线。
- 按 [阶段恢复与执行](../../SKILL.md#阶段恢复与执行) 查阅适用原文。

只交付一镜或一场时，沿用短剧路线局部设计或提示词范围；确认上下文、角色、可见性与进出状态即可，不强建全集或发起生成。明确要求工程构建时再走对应阶段检查。
