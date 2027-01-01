---
name: intent-router
description: Identify the user's intended deliverable and select story development, music direction, dance, drama, motion transfer, Galgame, image-only or cross-domain orchestration. Do not infer execution authorization.
---

# 意图路由

## 单输入创作升级入口

Single-Input Creative Upgrade。所有创作共享的入口行为，不是新业务路线，不新增 JSON、报告、阶段或门禁。用户只需给创意、文案、素材、已有提示词或完整方案，入口先判断作品目标、输入成熟度与真正需要的能力，再交给现有主路线；用户不需要预先知道要不要音乐导演、资产导演、正式视觉资产或 H3 模式。

### 无工程的 H3 联合试排

由当前 AI 读懂自然语言，按终点选择主路线和要补的专业能力。需要结构化路由或能力查询时才调用 `python scripts/h3av.py knowledge browse --route <路线> --brief "<原话或保留锁定项的委托>"`（已选定专业入口或能力 ID 再追加 `--use ...`，目录中的专业实现和明确的生图、作曲职责随所选能力交接，目录检查不证明已获授权或已实测；未选不传，省略 `--story-source` 时默认 `none` 直接进业务导演）。纯自然语言创作对话可直接读取对应专业 Skill 原文，不必先跑命令链。长文从 UTF-8 标准输入给 `--brief -`；用户只说一句也无需填选项。一句话舞蹈同样先确定音乐来源。简明、单领域任务可直接取专业原文。已有工程沿用 `task advance`。

例如用户要“原创女声跟唱的手势舞，配角色图”，由 AI 选 `--route dance --use music-director asset-art-director`。已有母带用 `music-analysis`，只做画外纯配乐别加唱句；有现成图只需映射可选 `reference-mapper`。借鉴源片加 `video-reverse`，忠实迁移则由它主导。按需取用 `h3-shot-continuity` 等。不得用关键词命中率替用户决定创意。已明确整片规格才可加 `--delivery 宽x高 帧率 帧数`，24fps 单镜试算不替代真实编译和后期核验。

试排只开放 `assignments` 当前构思，`planned` 是所选专业入口及真实技术依赖清单，不是强制执行顺序。由 AI 按作品目标选择 `--story-source seed|screenplay|none|undecided`（缺省 `none`）：`seed` 用于剧情/人物因果本身要从头发展的故事种子，交故事开发推导人物关系和情绪线；`screenplay` 沿用已有剧本；`none` 用于动作场面、情绪表演、光影氛围、运镜或开放短片，直接由业务导演提炼故事核心并设计，不走故事分册。舞蹈由 AI 判断 `--music-source original|existing|none`，只有明确无音乐用 none。遇到 NEEDS_MUSIC_DECISION 先据素材和委托补选，不能默认静音。表演命题、场景与镜头限制由 AI 按作品目标确定。专业细节（逐段时位、屏幕方向、唱句可见性、参考槽与音乐执行）读对应专业 Skill 原文，不在入口重复。要求保留原声却未提供原声时，可以设计 ACE 备选，不能说已还原。

入口只识别主路线、真实需求与跨域机会，不替主导演做专业知识发现，也不强制网络研究、固定提案数量或专业团队排程。进入主导演后按[知识使用协议](../../references/agent-knowledge-use-protocol.md)的五种按需路径发现所需知识。

**无工程交付由 AI 按用户终点决定**：

试排默认在对话内交付。用户另指定模拟目录时，先解析输出绝对路径，所有写入以该目录为根，避免工作目录落在 Skill 仓库。草稿里区分已锁定内容与候选。声音尚待授权时先让表演在无该声部时也成立，候选声音单列，模式与素材未定就保留条件。交稿前从成稿反查镜号、起落幅与声画取舍是否仍对应母稿。
- 用户要导演设计、提示词或分析时，按对应专业 Skill 的交付说明给出所需成果；需要提示词草稿时直接写对应模式的草稿，不冒充已通过资产绑定与编译校验的正式 `prompts/jobNN.md`；`h3_prompt_ready` 只表示正式工程编译输入就绪。
- 故事层显式未定或舞蹈音乐来源未定时，先据现有委托判断并补选。用户明确只要方案、试排或声称提供的源素材没有真实路径时加 `--proposal-only`——写清楚要问的素材路径，同时对不依赖源片细节的部分照常给条件构思，绝不编造源片内容或路径。
- **正式工程编译文件**：当前 AI 依据所属母稿和本段上下文写提示词正文，`task advance` 负责该路线支持的工程字段编译与检查；用户授权建项推进时直接进入工程流程，不重复把同一内容拆成多套手工文件。正式提示词定稿前仍需完成母稿设计检查与真实参考绑定；先出草稿不等于跳过正式工程检查。

### 先完成入口判断

1. **交付目标与权限**：先分清要设计/提示词/分析、独立音乐、视频工程还是多领域项目；锁定用户已说的时间、画幅、帧率、镜头、人物、服装、场景、动作、屏幕方向、声音与禁止项。未获明确授权不创建工程、不启动图片/音频/视频模型，也不把提案当授权。
2. **输入成熟度**（决定 Creative Grilling 的方式）：
   - 一句话或故事种子：故事尚未成立且目标涉及叙事/媒介未定时，走 `story_seed → story-developer`；非叙事的一句话视频/舞蹈/配乐想法直接进业务路线，不强制发展故事。
   - 详细文案 / 分镜 / 已有提示词 / 完整方案：不重造故事、不重做已完成决定，只从编舞、音乐、摄影、表演、连续性或跨领域缺口里找真正能提升作品的地方。
   - 素材（图片/音频/视频）或参考视频 + 人物图：先说明素材能支持什么与不能证明什么；参考视频先区分动作迁移与翻拍，只给人物图不擅自虚构人物故事。
3. **Creative Grilling（默认面向用户的启发式创作 + 自主决策）**：所有新创作与重大方向调整默认执行——先按[用户意图转译](../../references/user-intent-to-director.md)把自然语言转成创作问题，并按[创作访谈协议](../../references/creator-interview-protocol.md) §2A.1 做默认强制的 Reframe 认知重构（识别真正问题/术语映射/跨领域迁移/隐含需求/手段与目标/需求重构/创作机会；口语、情绪词或类比尤其要做扎实），再按 §2A 推敲、比较有实质差异的做法、收益与代价。灯光、摄影丰富度、LoRA、未指定的音乐和普通结构参数默认由 AI 自主决定，但能自决不取消启发：进入设计前把 1–3 条高价值创作机会、关键术语与推荐方向写进回复（不需要用户回答，也不以存在歧义为前提），能自决的事项提出主张后直接推进；**“随机发挥”“你来设计”“按你的专业判断”不等于跳过启发式**，照常给主张与机会，只是不等待回答；只有翻拍保留范围重大歧义或两种作品方向明显冲突时才问一个最影响方向的问题并附推荐；用户明确要求共同打磨创意时加深启发式反问；只有用户明确说“全自动 / 无人值守 / 不要打断 / 直接做完”才切[协议 §3.1](../../references/creator-interview-protocol.md) 全自动（只取消等待，不取消 Reframe、推敲与最终自检）。成熟方案只补真缺口，不重复询问已锁定内容；局部修改、纯技术修复与续跑继承已有决定，不重启完整启发式流程。收敛时提醒下游：全部原生提示词完成后按协议 §2A.2 执行创作闭环自检。
4. **跨领域机会规划**（只调度实际需要）：按文案与素材判断是否涉及 **music-director**（已有音乐、仅需 ACE 配乐提示词/设计，还是待授权生成）、**asset-art-director / 图片流程**（人物身份、服装、场景、真实首尾帧/中间关键帧、Opening Hero、动作分解宫格；只走本地正式资产链路、按导演控制问题声明）、**镜头/分镜**（复杂调度才评估多格专业导演分镜，普通镜头用导演文字设计与提示词）、**h3-multimodal-prompt**（按已有素材建议 T2VA / I2VA / FL2VA / Ref2VA；无素材写成“有 X 才走 Y”，不虚构 `<Picture N>`、`<Audio N>` 或首尾帧绑定）。不要求每个项目调用全部专业 Skill；建议模式必须有素材/能力证据，锁定正式引擎仍走现有流程。
5. **形成提案并交接**：在回复中给出简短创作升级提案——主路线与交付范围、创作命题与结构、本轮创作启发（关键术语重构/创作机会与主张，若有）、跨领域需求（音乐/资产/分镜/H3 模式）、现在能做的与待授权项、唯一待决问题（如有），并带上“全部原生提示词完成后执行创作闭环自检”的提醒（协议 §2A.2）。创作方向明确且属于已授权范围时直接进入现有主路线；真实提交生成仍按 `USER_INPUT_GUIDE.md` §8 确认门执行，用户限定只出提案或提示词时停在对应交付物。交接按现有权威落点（不新增 `creative-intake`、`creative-brief-v2` 或第二决策账本）：
   - 创意命题、取舍与艺术选择统一写进 `task/director-manuscript.md`（唯一艺术权威），不另建 `director_intent` / `art-direction.json` 必填表。用户明确裁决或授权范围按需记录到 `project.manifest.json` 交付范围或 `task/common/decisions.jsonl`；客观素材来源与音乐事实按需写 `task/creative_context.json`（仅在有音乐来源/明确要求时）或素材登记。未决项留在当前提案说明，不强制 `open_questions` 表。
   - 需要原创音乐/配乐设计时，在路线母稿的导演意图或决策中记明用途与边界，再交 `music-director` 写 `task/music/music-plan.json`（独立歌曲写 `music-plan.json`）；音乐生成仍待授权。
   - 人物身份、场景或道具缺口写入业务导演母稿的参考/资产声明与 `task/common/asset-registry.json#requests`（短剧由导演计划字段派生），已授权才由 `asset-art-director` 生产，不默认生图。
   - 正式视觉资产只在需要时声明：多格分镜写入 `task/storyboard.json` 或短剧 `task/drama/drama-plan.json` 根级 `lineart_keyframes`；动作分解宫格由现有 `action_previsualization` 声明；首尾帧/中间关键帧/Opening Hero 写入 `task/common/asset-registry.json#requests`（`kind=keyframe`，带 `shot_id`/`keyframe_order`/`temporal_role`/`keyframe_control`）；普通镜头不声明。没有预览画布、审批或用户确认阶段。
   - H3 模式建议记在路线意图/决策中；真实模式与参考槽以实际素材、锁定引擎和 capability/model-plan 编译证据为准，不虚构 `<Picture N>`、`<Audio N>` 或首尾帧绑定。
   已有工程先读 `task.creative_brief`（含 `cross_domain_navigation` 候选导航，不是需求清单）与 `task.commands.capabilities`，在其上补齐实际需要的跨领域判断，不重启已完成推敲；简单作品可零跨领域调度。用户说“只测试/只出提示词/不建项目”时停在提案或提示词稿。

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

先判断用户要交付什么，而不是先创建工程或安装模型。完整素材不是完整故事；全自动仅改变交互方式，不减少阶段，也不等于用户已确认。

| 用户目的与输入 | 路线及下一步 |
|---|---|
| 一句话故事创意、叙事角色概念、世界观、不完整故事，或原创小说/剧本 | story_seed 预路由 → story-developer，形成故事包后才决定媒介，不建 project.json；非叙事的舞蹈/音乐/视频简短想法按下面对应业务路线进入，不强制发展故事 |
| 只写歌词 / 改写歌词 / 原曲填词 / 多语填词 / 空耳 | **music-director**（作词·填词交付）：交付歌词即止，不启动模型、不建视频工程 |
| 原创歌曲、纯音乐、编曲设计、Suno 或 ACE 提示词 | **music-director**：先判终点——只要设计或平台提示词时交付即止；要成品音频时用户授权后走适配层（当前 ACE，见 `references/ace-music.md`） |
| 短剧配乐、舞蹈原创曲、Galgame BGM/主题曲/角色歌、看图配乐 | **music-director** 专业实现；总导演确定情绪节奏与业务用途，配乐不擅改上游意图。独立歌曲不建视频工程；只有确需视频/Galgame 交付时才进入对应路线 |
| 已有音乐，要 BPM / 节拍 / 结构 / 歌词时间轴分析 | **music-analysis**（`skills/music-analysis/SKILL.md`）：只调用分析能力，不重新生成 |
| 已有母带，要交接给编舞 / 短剧 / Galgame / 游戏 | **不重新生成**：登记后按目标交接（舞蹈先实测分析；短剧绑 audio_asset_id；Galgame 用 bgm_file/sfx_file）；先作曲再编舞才进 music-director |
| 舞蹈、已有音乐或歌词驱动编舞、卡点或无音乐的正向编舞 | dance → dance-director 依据全曲与素材统一编舞和摄影 |
| 小说只改编剧本 | story-developer 交付完整剧本即停，不进入视频工程 |
| 完整故事/短剧剧本要制作视频或明确的角色短片创作 | drama → drama-director 统一整集设计，原文事实与选角按需查 novel-to-assets |
| 目标音乐主导，允许取舍源镜、重排节奏并原创编舞 | dance → dance-director 的 [fusion](../../core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化)，video-reverse 辅助取证 |
| 参考视频反推、动作迁移、换人替换，或翻拍/重制 | motion_transfer → video-reverse：先判「动作迁移 vs 翻拍」——原动作/分镜/剪辑不改、只换人换景走 §6B 固定动作迁移模板；要改动作/表情/分镜/剪辑走逐镜翻拍提示词规范。全部源视频逐个分析、联合分析后再编译提示词 |
| 按需多格专业导演分镜 | `storyboard-lineart`：普通镜头不生图，只有导演在 `lineart_keyframes` 显式选中的多格序列才用通用 `assets` 能力生成中性人体代理的 **Cinematic Storyboard Lineart** 并登记 `storyboard_lineart`（同一 Job 至少 2 个有序 Panel，表达人物/分镜/运镜/时间/调度，默认 960×540，不画服装/发型/鞋履/时装稿或单张姿势图）；不二次拼版；只有显式绑定到 `reference-map.json` 才作为 `camera_composition` 软参考，不冒充首帧或 Opening Hero。 |
| 仅定妆/场景/道具图片或图片分析 | image_only → asset-art-director 或只分析，按交付目标停止 |
| 视觉小说、可点击分支、互动阅读、存档 | galgame → galgame-director / runtime，Ren'Py 原生工程（`task/galgame/assets.json` + `game/*.rpy`） |
| 多领域交付、明确项目化管理 | creative_os → creative-orchestrator，使用共享 Core |
| 玩法型游戏 | game 能力未就绪，如实说明，不误入 Galgame |

- 若有实质歧义，只确认会改变方向的高影响问题，其余可自决项给推荐默认值并合并成一条简洁确认说明，不拆成 4–7 个并列问题逐个追问。无人值守可记录假设并自决；故事种子比较方向后形成紧凑故事包（短剧单集试排默认合并为 `story/00-package.md` 一份索引/核心/人物关系与世界信息 + 剧本正文，连续性并入同文件或同目录单表，不为凑目录拆多本分册），`user_confirmation` 不得伪造。新建工程目录命名按 [工作区 W1/W3](../../PROJECT_WORKSPACE.md) 由 AI 自选告知，不单设一轮路径命名确认。
- 音乐是独立业务路线：**不写 `project.json`、不判视频引擎、不建视频工程**；需要落导演意图时写 `music-plan.json`（视频/Galgame 工程内为 `task/music/music-plan.json`）。纯歌词、纯设计、纯提示词不启动任何模型或音频服务。
- 跨路线音乐发现：单输入创作升级入口先按作品目标评估音乐需求，说明是已有音乐、仅需 ACE 配乐提示词/设计，还是待授权生成；已进入舞蹈/短剧/Galgame 工程但总导演决定做原创音乐或配乐时，`director_opportunities` 的 `cross_domain` 含 `creative.music_direction`，按需加载 `skills/music-director/SKILL.md`；`knowledge browse` 的 `cross_route_libraries` 与 [知识协议](../../references/agent-knowledge-use-protocol.md)支持跨路线发现音乐技法。**路线隔离只是默认加载顺序，不是能力隔离，也不改变当前工程主业务路线。**
- 只有完整小说/剧本原文才触发 novel-to-assets；只有参考视频才触发 video-reverse。故事层不列 Scene/Shot/Job 或写 H3。已有完整小说/剧本、用户只要求把现成角色图库标记并选角提取时，按 drama → novel-to-assets 的 P0 处理；图库本身不是故事，不能代替 story-developer。
- 视频工程按现有项目入口登记 mode 与交付范围 design_only/prompts/build/generate；已有工程先 inspect，不重建或切换引擎。纯设计、提示词、反推报告、图片、Galgame 纯文本不判定视频执行引擎、不探测、不安装。
- 真正视频执行前确定 ComfyUI 或 Tela，并保持工程引擎锁。按实际引擎、模型与 Job 需求决策，不凭自然语言直接推断某个节点、模板或模型。不因权重缺失自动切引擎。模型路线和 LoRA、采样在锁定引擎内按现有 DICI 处理；试跑和真实验收分开。
- 建项前区分连续剧集与互不相关的独立作品。连续剧集用同一 drama 工程，创建时传 `--episodes N`，先确定共享人物造型、场景布局、道具来源和跨集知情状态。每集时长只约束交付，不预设一个生成任务。
- 正式视觉资产按 `IMAGE_GEN.md` 与 `AGENT_ROUTE_GUIDE.md` 的 scope 边界执行：只有显式 `lineart_keyframes` / 关键帧请求 / `action_previsualization.required` 才经通用 `assets needs → produce → fulfill` 触发本地图片能力；没有显式需求时不生成图片、不产生资产需求、不要求任何预览产物，用户不查看图片也不影响推进。多格分镜与动作分解宫格生成为正式资产后直接绑定，不二次拼版；正式资产登记后经构建进入 H3，分镜不自动用于首帧；`design_only`/`prompts` 不强制且不启动引擎。禁止宿主云端生图、远程 API、子代理绕过与本地不可用自动回退；用户许可图片生产不等于视频生成授权。
- 按需分镜流程：默认只用导演文字设计与 H3 提示词，不生成图片。普通镜头不声明图片需求；只有需要真实特殊开场画面、复杂调度视觉锚点或复杂动作分解宫格时，才由导演在现有计划字段或通用资产请求中显式声明并按 [storyboard-lineart](../storyboard-lineart/SKILL.md)、[IMAGE_GEN](../../IMAGE_GEN.md) 与 [h3-multimodal-prompt](../h3-multimodal-prompt/SKILL.md) 的规则执行。分镜细节与 H3 固定声明写在对应专业文档，不在入口重复。图片不自动用于视频输入或首帧；`design_only`/`prompts` 不强制且不启动引擎，也不绕过权限走云端生图。
- 短剧交接前核对用户原句。按[知识使用协议](../../references/agent-knowledge-use-protocol.md)把用户明确要求拍出的交锋和因果特效归入已有 `user_requirements`，让导演首次设计即收到明确要求与对应技法章节定位（正文用 `task next --section capabilities` 或 `reading page` 按需读取）。不得把导演推测记作用户要求。
- 涉及导演设计时以 `reading plan` / `task next` 的 `knowledge_navigation`（或 `knowledge browse --route R [--project P]`）作为索引入口：按实际路线加载 L1 导演判断，L2 技法按镜头需求选择，L3 风格/案例默认隔离（须项目 `knowledge_policy.select` 显式选择），不默认全读。当用户提出「丰富运镜」「更有压迫感」「动作自然」等体验诉求时，先按[知识使用协议](../../references/agent-knowledge-use-protocol.md) §0 走创作知识与方法层：用 [`references/KNOWLEDGE_INDEX.md`](../../references/KNOWLEDGE_INDEX.md) §0 问题入口或 `knowledge browse --route R --around <已选知识ID>` 展开协同/替代/取舍/失败邻域（种子 ID 取自知识目录条目的 `id` 或 `--brief`/`reading plan` 返回的知识 ID，不凭空猜），再由 AI 设计机位、调度、动作或声音写回母稿；`knowledge chapter` 的 `--locator` 支持完整标题（含 `#` 前缀，见 `references/KNOWLEDGE_INDEX.md` 反引号内原文）或章节号（如 `§2`、`2.1`），写错会返回真实候选标题。检查工具与执行命令只在后续工程阶段验证结构或落实执行，不作为创作答案。`cross_domain_navigation` 用于执行能力候选，知识协同用 `related`；不生成 `knowledge_graph.json` 等中间文件。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/routing-and-interaction.md](references/routing-and-interaction.md) | 故事预路由、意图引导、判定表、跨路线规则 |
| [references/engine-and-model.md](references/engine-and-model.md) | 执行引擎锁与逐 Job 模型路线 |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

只交付一镜或一场时，沿用短剧路线的局部设计或提示词范围。确认上下文、角色、可见性与进出状态即可，不强建全集或发起生成。明确要求工程构建时再走对应阶段检查。

## 需求强化

所有创作路线在正式导演设计前默认执行 Creative Grilling（面向用户的启发式创作），且每次新创作或重大方向调整先按[创作访谈协议](../../references/creator-interview-protocol.md) §2A.1 做强制 Reframe 认知重构：按[用户意图转译](../../references/user-intent-to-director.md)理解七层需求与创作问题，从实际素材和用户目标找到值得改变的地方，先给出有依据的创作主张，并把本轮 1–3 条高价值创作机会与推荐方向写进回复让用户看见（不需回答，不以歧义为前提）。已明确或可自决的事项在提出主张后直接推进（灯光、摄影、LoRA、未指定音乐等细节默认自决）；必要时每轮只问一个最影响方向的选择。“随机发挥”“你来设计”“按你的专业判断”不等于跳过启发式；“全自动 / 无人值守 / 不要打断 / 直接做完”才切协议 §3.1 全自动，且只取消等待、不取消 Reframe 与推敲；只有用户明确要共同打磨时才加深连续启发式反问。局部修改、技术修复与续跑继承已有决定。收敛时提醒下游：全部原生提示词完成后按协议 §2A.2 执行创作闭环自检（读实际提示词正文，发现实质遗漏直接修正；不新增检查器、评分或门禁）。完整规则见[创作访谈协议](../../references/creator-interview-protocol.md)的 Creative Grilling 章；它不是新阶段、问卷或审核，结论写回现有权威，不新建文件或门禁。

任何创作或改稿先分开交付范围、用户硬要求、可发挥处和素材权限。只要增强提示词就交付增强稿并停。清理旧视频独立核对产物范围，创作授权不含删除、读图、上传或生成授权。

一句话先发展核心体验，素材多先找互补和冲突，详细来稿只深化未用机会，成熟设计只补真缺口，明确锁定则原样传递并指出不可执行处。结合实测素材和适用专业技法比较可行选择，留下有收益的决定、依据和取舍。例如果剧情动作能接成舞步，就确定谁回应谁、为什么在这处乐句变化，具体步法交给编舞。证据不足标未决，不凭文件名猜事实。

工程内先读 `task.creative_brief`（含 `cross_domain_navigation`），核对用户合同、已有选择和材料证据。`cross_domain_navigation` 是候选导航不是需求清单：只按作品实际需要调用专业 Skill，不需要就不加载，简单作品可零跨领域调度。把用户原意留在 user_requirements，创意选择写入本路线母稿的目标、风格、优先级和参考权责（放弃方向与重大取舍一句记入 `task/common/decisions.jsonl`），交给主责导演。没有工程时直接用当前创作稿。无需额外报告。写词前对照原意和实际素材，核实保留项、变化过程及明确舍弃项是否落到对应表演、镜头或声音。
