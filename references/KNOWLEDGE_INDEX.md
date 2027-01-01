# H3 AutoVideo 知识总索引（L0–L3 · 四态 · 默认隔离）

> 这是知识导航入口，不是正文。索引只给**能力描述、适用条件、排除条件、依赖与文件入口**；AI 先读索引，再按当前导演问题/镜头需要读取对应原文。
> 机器可读的同一份注册表在 `core/quality/route-reading-contract.json` 的 `progressive.knowledge_architecture` 与 `progressive.knowledge_entries`；本文件与注册表必须一致（`python scripts/h3av.py knowledge check --repo` 会做事实核对）。

## 0. 分析问题入口（先问问题，再读原文）

索引不是知识，命中也不代表已经读过。按当前分析问题找到入口后，仍按阅读协议读取适用的完整原文；不要把“查过索引”当成“已经理解”。

用户常用体验词（“感染力”“高级感”“冲击力”“自然”“搞笑”“电影感”）不是检索关键词，而是需要先翻译成专业问题的线索：例如“没感染力”可能是表演没有可见行为、镜头没有观看动机、音乐重音没有落到身体或剪辑把反应切丢。没有问题信号时也可以从创作机会进入：摄影机能否成为舞蹈表达的一部分、能否建立有辨识度的动作母题、能否用光影/剪辑/表演或人物与观众的信息差创造价值——机会发现与问题修复共用同一个按需入口，不为找问题而找问题。按问题表或 `knowledge browse --around <知识ID>` 的关联邻域找入口，不由脚本词面匹配替导演判断。五种按需发现路径（任务 / 创作问题与机会 / 知识关联 / 能力 / Provider）及边界见 `agent-knowledge-use-protocol.md`，它们可任选或组合，不是五道必经流程。

| 分析问题 | 先看哪里 | 产出到哪 |
|---|---|---|
| 人物前倾还是摄影机推进，如何选择竖屏机位、处理跨镜曝光漂移 | [物理摄影机与运镜](physical-camera-and-movement.md) 的机位、朝向、竖屏反推案例与光色连续性 | 导演母稿、分镜摄影路径、提示词画面证据 |
| 这场戏为什么存在，转折和观众认知怎么变 | `skills/drama-director/references/short-drama-directing.md` 五步分析、`references/film-directing-knowledge/DIRECTING.md` | `director_intent`、Scene 功能与节拍 |
| 人物关系怎么用空间表达 | `references/film-directing-knowledge/BLOCKING.md` 空间基线、多人关系与三角形、遮挡 | `blocking`、调度取舍 |
| 多人对话怎么站、怎么切、谁挡谁 | `references/film-directing-knowledge/BLOCKING.md` 多人关系与三角形、`skills/h3-camera-director/SKILL.md` | 自然语言空间调度与镜头提示词、`camera_design`；执行 JSON 只留角色 id/状态绑定 |
| 打斗为什么像站桩发光，动作怎么受力 | `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md` 完整攻防链、Hit & Run、反模式 | `combat_events`、Shot、`action_previsualization` |
| 打戏运镜为什么像普通跟拍，没有专业武打感 | `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md` §2.2.7 武打运镜，`skills/h3-camera-director/references/trajectory-and-review.md` §10–11 | `camera_design`、`camera_events`、Shot 镜头正文 |
| 对白为什么没有戏，表演怎么落到身体 | `references/film-directing-knowledge/ACTING.md` 目标/障碍/策略、可见行为、表演残留 | `dialogue`、`performance_events` |
| 这个镜头为什么应该存在，空间允许怎么拍 | `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` 摄影动机、切点、导演试演，`skills/drama-director/references/short-drama-directing.md` 镜头层 | Shot 时间/引用与自然语言镜头提示词、`camera_design`（不写 `edit_relation` JSON） |
| 快切、闪切、负片、半色调、故障、VHS/印刷、千禧Y2K或图形化后期风格怎么写，短切片有什么收益/代价，哪些交给参考或后期 | `references/film-directing-knowledge/POST-PRODUCTION-VFX.md` 三层执行路径、术语表、短切片收益与代价（§7）、技法识别与语义召回（§10） | 剪辑/图形设计、需读知识引用、成片后期清单 |
| 关灯后如何保持真人摄影感，怎么选无衣人体轮廓、保留服装暗影或实心纯黑剪影 | `references/film-directing-knowledge/LIGHTING-REVEAL.md` §0 选择光影目标，§5 真实逆光无衣人体轮廓验收写法、保留服装暗影候选与实心剪影原句 | `art-direction`、`storyboard` 任务拆分、cut/keyframe 绑定、亮场/暗场独立提示词 |
| 慢歌为什么跳成匀速摆拍，卡点 LoRA 怎么配合动作速度曲线 | `references/film-directing-knowledge/SLOW-SONG-ACCENTS.md` 四类卡点、慢起快收、动静反差、局部/延迟/反拍、剪辑卡点与动作阶段词 | `dance-composition` 节奏、`storyboard` 动作时间轴、H3 动作动力学提示词 |
| 需要设计人物/摄影机运动轨迹、速度变化、多层协同、关键姿态、运动渲染或时间编舞，或动作机械、速度平、摄影没表现力、画面忙乱、翻拍不像原片 | [动态摄影、运动动力学与时间编舞](film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md) 01 专业认知、02 技法知识、03 创作方法与提示词表达、04 H3 实测 A–F 完整提示词库与未实现边界、05 多维创作诊断；阻尼与停驻仅为可选技法 | 导演运动语言设计、动作与摄影过程描述、跨镜运动组织、H3 镜头提示词改写 |
| 舞蹈 MV 为什么每镜全身+重复推拉环绕+拍点硬切、镜头远离舞蹈、画面像动作记录；主体如何拍得近、局部怎么裁、摄影机怎么围绕舞者运动 | [舞蹈摄影机编舞、主体近距与动态构图](film-directing-knowledge/CHOREOCINEMATOGRAPHY.md) 01 主体近距与选择性人体构图、02 动态构图、03 摄影机编舞、04 舞蹈设计不止摆姿势、05 音乐同步不止时间戳、06 失败模式、07 启发式自检 | 导演母稿的镜头设计、动作/摄影共同设计、H3 镜头提示词；不设景别/运镜/切点配额 |
| 文案、台词、旁白、歌词、提示词正文或评审写得空、飘、像 AI 腔 | `references/writing-anti-ai-slop.md` 的 `## 2. 按任务落笔`（落笔即用，子节按任务选）、`## 3. 中文常见模式（写作线索，不是禁词表）`、`## 4. 英文提示词与英文正文`、`## 5. 按文案类型的落点`、`## 6. 落笔后自检`、`## 7. 改与不改`（也可直接传 `--locator "§2"` 按章节号读） | 直接从初稿写成的文案/提示词/台词/评审，或复改、检测式审阅的模式清单与改法 |
| 这段戏在当前引擎和时长下能不能做 | `TELA_SETUP_GUIDE.md`、现有能力与连续性规则 | 能力请求、动作预演、未决项 |
| 人物行为不自然（没有动机或像摆姿势） | `references/film-directing-knowledge/ACTING.md` 的「`## 2. 五个判断`」「`## 3. 可见行为：H3 真正能拍到的部分`」；动作因果查 `skills/dance-choreography/references/movement-and-continuity.md` 的「`## 身体机制清单（思考清单，不是必填项）`」 | 自然语言表演母稿与提示词中的可见行为、动作时间轴与提示词身体过程 |
| 舞蹈缺乏发展（一直重复同一强度或原地摆） | `skills/dance-choreography/references/movement-and-continuity.md` 的「`## 表演命题、发展与动力连续性`」「`## 重复、变奏与回归：由作品决定`」；`skills/dance-choreography/references/composition-workflow.md` 的「`### 表演命题与发展（MV 写法）`」；音乐重音查 `references/film-directing-knowledge/SLOW-SONG-ACCENTS.md` | `dance-composition` 舞句发展、动作母题变奏与动静反差 |
| 多人位置难以表达（谁在哪、谁挡谁说不清） | `references/film-directing-knowledge/BLOCKING.md` 的「`### 2.3 多人关系与三角形`」「`## 4. 遮挡与画面层`」；舞蹈查 `references/film-directing-knowledge/DANCE-SPACE.md` 的「`## 2. 独舞、双人、群舞`」；复杂空间关系按需评估 `skills/storyboard-lineart/SKILL.md` | 自然语言空间调度、机位俯仰、轴线与提示词；执行 JSON 只留角色 id/外观状态绑定，按需多格线稿 |
| 镜头缺少表达力（运镜很多但看完没感觉） | `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` 的「`## 1. 摄影：只改有动机的维度`」「`## 3. 视觉分句与切点`」；构图查 `references/film-directing-knowledge/COMPOSITION.md` 的「`## 1. 先定视觉中心，再定平衡`」；母题查 `references/film-directing-knowledge/VISUAL-NARRATIVE.md` 的「`## 1. 视觉母题（Visual Motif）是什么`」 | 镜头动机、视觉中心、剪辑切点与母题变奏 |
| 音画缺乏联系（画面和音乐/对白各走各的） | `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` 的「`## 4. 声音：先设计听点，再设计配乐`」；对白与声景查 `skills/drama-director/references/audio-direction.md` 的「`## 3. 声音事件（sound_events）`」「`## 4. 场景声景（audio_direction）`」；卡点查 `references/film-directing-knowledge/SLOW-SONG-ACCENTS.md` 的「`## 6. 音乐层到视觉表现的映射`」 | 听音视角、音乐重音对应动作/切点、声音事件进出点 |
| 音乐事件（强拍/弱起/切分/鼓花/突停/乐句过渡/终击）怎么对应动作、镜头、灯光与剪辑 | `skills/music-director/references/media-scoring.md` §2A、`skills/h3-camera-director/SKILL.md`「音乐事件作为摄影与剪辑的触发」、`skills/h3-multimodal-prompt/SKILL.md` 音乐事件正文写法 | 导演母稿的音乐事件响应、镜头触发、提示词段内时间表 |
| 什么时候该先定起始/结束画面再设计运动，尾帧怎样定义动作落点、戏剧结果、变身、灯光或循环，首尾两帧怎样成对推演 | `references/film-directing-knowledge/KEYFRAME-DIRECTING.md` 的「## 3. 首尾边界之间的发展机制」「## 4. 导演流程：作品先行，关键帧在后」「## 5. 首尾帧成对设计」「## 6. 首尾帧之间的视频提示词」「## 8. 生成策略选择：按艺术需求，不按技术优劣」 | 首尾视觉目标、动作发展过程、灯光/声音/摄影多轴时间轴、按真实能力选择 I2VA/FL2VA/L2VA/Ref2VA/连续机制 |
| 多源翻拍时原曲、目标母带与参考视频节奏冲突以谁为准，Cover 能保留什么 | `skills/music-director/SKILL.md`「多源翻拍：先定音乐策略与时间轴」、`references/ace-music.md`「Cover 参考翻唱：控制边界与节奏保真分层」、`references/music-evidence-and-onset.md`「Source song vs target master」、`core/quality/mv-directing.md` §1C | 音乐策略与三种时间轴、源/母带分开分析、舞句与镜头设计 |
| 多个不相干视频如何重组成一支 MV（取哪些素材、镜头怎么接、如何不显拼凑） | `core/quality/mv-directing.md` §1A 多源素材粒度与 §1C 母带定稿规则、`skills/dance-director/references/directing-and-continuity.md`「2.3A 跨来源镜头组合与原创桥接（多源融合）」、`skills/h3-camera-director/SKILL.md`「多源素材的摄影语言继承与统一」 | 素材取舍与机制继承、跨来源剪辑组合/桥接、统一摄影语法 |
| 源动作与目标音乐时长/重音不合，如何重排而非等比拉伸 | `skills/dance-choreography/references/composition-workflow.md`「源动作到目标音乐的时间转换」、`skills/dance-director/SKILL.md`「节奏权威」、`references/music-evidence-and-onset.md`「DTW alignment is post-generation calibration」 | 动作时间转换与事件锚点、镜头与舞句按母带重排 |
| 人物身份容易漂移（跨镜头换脸或服装状态乱跳） | `core/quality/reference-authority.md` 的「`### 2.1 按维度裁权（不设整图万能优先级）`」；状态生效范围查 `references/film-directing-knowledge/ASSET-STATES.md` 的「`### 2.2 状态必须有生效范围，旧状态不会自动续期`」「`## 3. 参考帧只继承声明的维度`」 | 参考权责表、状态资产与生效镜头范围、镜头 `reference_ids` |
| 连续长镜头难以生成（跨段断裂或硬拆碎） | `references/generation-continuity-policy.md` 的「`## 5. 情况 C：真正连续镜头与三种执行机制`」；短剧接缝查 `skills/drama-director/references/short-drama-directing.md` 的「`## 6. 连续性：Job 边界不等于剪辑边界（硬规则）`」；舞蹈跨段交接查 `references/segment-continuity-and-handoff.md` 的「`### One long dance, multiple generation jobs`」 | 镜头边界设计与窗口/续接机制选择、跨 Job 交接状态 |
| 多镜头硬切被塞进单个多镜头 Job 导致切点漂移/景别被弱化，或成片极短闪镜让模型运动展不开；想知道物理分段与运动单元生成怎么做 | `references/generation-continuity-policy.md` 的 `## 0`（剪辑主权、三种连续性与镜头优先生产）及 `### 7.4`（h3av edit 物理分段素材选取与 Final Timeline 剪辑）；`core/quality/whole-work-first.md` 顺序铁律与 `director-sovereignty.md` CAP01/CAP08 | Shot-First 独立素材默认、作品/剪辑/物理三种连续性、生成时长≠成片时长、帧选区与速度处理 |
| 视觉反差不明显（画面平、亮暗没有变化过程） | `references/film-directing-knowledge/LIGHTING-REVEAL.md` 的「`## 0. 先做实现方式选择（本模块最重要的一节）`」「`## 1. 核心视觉机制：视觉揭示 + 视觉隐藏`」；尺度与构图反差查 `references/film-directing-knowledge/COMPOSITION.md` 的「`## 3. 尺度反差与不完整对称`」「`## 4. 光影也是构图`」；色彩查 `references/film-directing-knowledge/VISUAL-NARRATIVE.md` 的「`## 4. 跨镜头色彩叙事`」 | 光影目标、亮暗转换过程、尺度/色彩对照与关键帧/提示词设计 |
| 人物/画面缺少压迫感或权力张力 | `references/film-directing-knowledge/COMPOSITION.md` 的「`## 3. 尺度反差与不完整对称`」「`## 4. 光影也是构图`」；`skills/drama-director/references/audio-direction.md` 的「`## 4. 场景声景（audio_direction）`」；空间占位查 `references/film-directing-knowledge/BLOCKING.md` | 机位/焦段/遮挡/对手距离与回应延迟/声景衰减的联合设计；起步 `--around L1.space_blocking L2.cinematic_composition` |
| 两人争吵不说话 / 内心戏不可见 | `references/film-directing-knowledge/ACTING.md` 的「`### 2.5 潜台词（Subtext）`」「`### 3.1 倾听与反应`」「`### 3.5 心理活动与内心独白`」 | 视线回避/锁定、距离与遮挡变化、手头事务中断、停顿与声景取舍；起步 `--around L1.performance_directing L2.micro_expression` |
| 喜剧/搞笑短剧节奏平淡、笑点在切镜里丢掉 | `skills/drama-director/references/short-drama-directing.md` 的「`## 节奏与兑现`」「`## 场面试演与取舍`」；反应镜头查 `references/film-directing-knowledge/ACTING.md` 的「`### 3.1 倾听与反应`」；切点查 `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` 的「`## 3. 视觉分句与切点`」 | 铺垫—反常—打断/停顿—反应落点的节拍分配，说话者与听者镜头的时长取舍；起步 `--around L1.drama_directing L2.emotional_montage` |

### 跨专业组合

舞句间有对白、心理声或停口反应，从 L2.performance_sound 连到 L2.h3_voice 或微表情。反过来，短剧追逐、仪式或喜剧兑现可从 L2.musical_phrasing 找重心和停顿。多人接触连到多人调度，揭光连到音乐分句。按问题选读，保留当前业务母稿。

### Provider 技术知识直达（选定实现后再读对应章节）

`capability list --id <ID>` 给出 `owner_skills`、实现状态与 notes；已选定实现时直接读它的技术原文，不必全库盲搜，也不把其他 Provider 的文档一并加载。只读当前实际选用的一项。本表是通用 Provider 导航的唯一维护处：具体实现的技术入口由 `core/abstraction/capability-catalog.json` 的实现 `notes` / `direction_source` 承担，模式专属字段写法由所属专业 Skill 承担，`agent-knowledge-use-protocol.md` 只解释发现方法：

| 已选实现 / Provider | 直接技术原文（`knowledge chapter --path ... --locator ...` 或直接 Read） | 用途 |
|---|---|---|
| H3 Ref2VA | `skills/h3-multimodal-prompt/references/modes-and-references.md` → `### 2.1 Ref2VA`；`skills/h3-multimodal-prompt/references/foundations.md` | 六字段、参考槽权责与写作准备 |
| H3 T2VA / I2VA / FL2VA / L2VA | `skills/h3-multimodal-prompt/references/modes-and-references.md` → `### 2.2 非 Ref2VA（T2VA / I2VA / FL2VA / L2VA）`、`### 2.3 开场英雄关键帧的输入语义`；导演侧边界与成对设计见 `references/film-directing-knowledge/KEYFRAME-DIRECTING.md` | 三字段结构、首尾帧/关键帧语义与可用性 |
| H3 原生声音 / 外部配音 / 音乐音效 | `skills/drama-director/references/audio-direction.md` → `## 0.1 声音能力的执行层边界`、`## 0. H3 原生音画的三处落点`；`skills/h3-multimodal-prompt/references/sound-and-language.md` | 声线路线、声景/配乐落点与 Provider 边界 |
| ACE-Step | `references/ace-music.md` → `## 从需求到声音`（能力目录实现同时给出 `direction_source/direction_locator`） | 原创音乐/歌曲与复用判断 |
| Qwen Image | `IMAGE_GEN.md`（参考权责与执行边界）+ `skills/reference-mapper/SKILL.md` | 资产、关键帧、参考维度裁权 |
| Tela / ComfyUI | `skills/python-script-generator/references/tela-engine.md` 或 `references/model-selection-policy.md` | 引擎能力、窗口/续接与执行约束 |

完整五路径协议与阶段边界见 `agent-knowledge-use-protocol.md`「五种按需发现路径」。目录/文档登记只证明技术路径存在，不证明本机可用或已出片验证。

### 专项领域章节速查与知识域过滤

下表给已知方向时的精确章节定位；更开放的问题直接用 `knowledge search --semantic` 跨域召回（不必先对号入表）。语义语料的 17 个知识域（唯一声明在合同 `knowledge_architecture.semantic.domains`）可用于 `--domain` 收窄：

`创作认知 creation`、`叙事设计 narrative`、`表演设计 performance`、`动作设计 action`、`摄影设计 camera`、`时间设计 time`、`空间设计 space`、`光影美术 lighting`、`连续性 continuity`、`参考控制 reference`、`图像资产 image_asset`、`声音设计 sound`、`翻拍与迁移 adaptation`、`模型能力 model_capability`、`Provider 知识 provider`、`失败经验 failure`、`执行规范 execution`。

已知模型能力的创作用途问题可用 `--domain 模型能力` 语义召回（例如 `references/model-capability-artistic-guide.md`），再用 `capability list --id` 核实。

`python scripts/h3av.py knowledge chapter --path <文件> --locator "<下表章节>" [--route R] [--project P]`（下表 `chapter` 同样不阻断跨路线读取）

| 专项领域 | 精确章节定位（文件 + `--locator`） | 推荐语义域（可选 `--domain`） |
|---|---|---|
| 表演与情绪 | `references/film-directing-knowledge/ACTING.md` → `## 2. 五个判断`、`### 3.1 倾听与反应`、`### 3.5 心理活动与内心独白` | `performance`（表演设计） |
| 摄影与空间 | `references/physical-camera-and-movement.md` → `## Movement discipline laws`、`## 物理机位与人物朝向`；`references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` → `## 1. 摄影：只改有动机的维度`；`references/film-directing-knowledge/CHOREOCINEMATOGRAPHY.md` → `## 03 摄影机编舞（Choreocinematography）` | `camera`（摄影设计）、`space`（空间设计） |
| 编舞与音乐 | `skills/dance-choreography/references/movement-and-continuity.md` → `## 表演命题、发展与动力连续性`；`references/film-directing-knowledge/SLOW-SONG-ACCENTS.md` → `## 2. 慢歌的动作设计`；`references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md` → `## 02 技法知识`（动作机制编号另可用 `--motion` 精确查） | `action`（动作设计）、`time`（时间设计） |
| 灯光与色彩 | `references/film-directing-knowledge/LIGHTING-REVEAL.md` → `## 1. 核心视觉机制：视觉揭示 + 视觉隐藏`；`references/film-directing-knowledge/VISUAL-NARRATIVE.md` → `## 4. 跨镜头色彩叙事` | `lighting`（光影美术） |
| 剪辑与转场 | `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` → `## 3. 视觉分句与切点`、`## 8. 剪辑结构与实现` | `time`（时间设计）、`continuity`（连续性） |
| 人物与场景一致性 | `core/quality/reference-authority.md` → `### 2.1 按维度裁权（不设整图万能优先级）`；`references/film-directing-knowledge/ASSET-STATES.md` → `### 2.2 状态必须有生效范围，旧状态不会自动续期`；`skills/drama-director/references/visual-art-direction.md` → `## 三、连续性规则` | `continuity`（连续性）、`reference`（参考控制） |
| 声音与对白 | `skills/drama-director/references/audio-direction.md` → `## 0. 声音导演计划（audio_production_plan）`、`## 2. 对白的六种发声方式`、`## 1. 全片声线注册（voice_profiles）`；`references/dual-track-audio.md` → `## 先决定谁在发声` | `sound`（声音设计） |
| 参考素材与视觉控制 | `core/quality/reference-authority.md` → `## 1. 默认锁定与创作空间`；`IMAGE_GEN.md` → `### 权责表`；`skills/storyboard-lineart/SKILL.md` → `## 线稿使用原则：只用于复杂镜头调度` | `reference`（参考控制）、`image_asset`（图像资产） |
| 连续生成与长镜头 | `references/generation-continuity-policy.md` → `## 5. 情况 C：真正连续镜头与三种执行机制`；`references/segment-continuity-and-handoff.md` → `### Job 交接如何派生`、`### Segment boundary: seamless one-take or standard film transition` | `continuity`（连续性）、`model_capability`（模型能力） |

## 1. 四层（L0–L3）

| 层 | 名称 | 管什么 | 默认状态 |
|---|---|---|---|
| L0 | 核心执行层 | 路由、参考图权责、连续性、交付合同、审核机制（路线阅读合同的 `current` 来源与核心 Skill） | `required` |
| L1 | 业务导演层 | 舞蹈/MV、短剧、动作迁移、Galgame、音乐及共享导演判断 | `required`（只限当前路线兼容模块） |
| L2 | 专业技法层 | 高速摄影、复杂编舞、武打攻防、特效导演、特效后期剪辑与图形风格、Hero 构图、情绪蒙太奇、微表情、多人调度、电影构图、视觉母题、跨镜视觉尺度与色彩叙事、前后景/负空间、去 AI 味写作 | `available`（可检索，不进上下文） |
| L3 | 特殊风格与案例层 | 水墨武侠、重型机甲特摄、魔导奇幻、克苏鲁与超现实、维多利亚（预留）、Hit & Run 原始案例、各类参考提示词案例 | `excluded`（默认隔离） |

**共享能力不等于共享风格，知识可用不等于默认读取。** 通用技法即使来自某个特殊案例，也只把技法本身放进 L2；案例的角色、场景、法阵、怪物、数值与美术元素留在 L3。

跨短剧、舞蹈/MV 的整片艺术结构语言（Hook、Promise、Setup/Payoff、Tension、Information Gap、Misdirection、Reveal、Twist、Climax/Anti-climax、Motif/Variation/Callback、Breathing Space/Afterglow）统一收在 [core/quality/whole-work-first.md](../core/quality/whole-work-first.md#跨业务艺术结构creative-dramaturgy导演认知不是检查表)，并与 [VISUAL-NARRATIVE.md](film-directing-knowledge/VISUAL-NARRATIVE.md)、[MV 导演](../core/quality/mv-directing.md) 和编舞字段互通；它是导演认知，不是新知识层、必填 24 项清单或评分 Schema。写词时的连续/非连续上下文路径与阅读责任同见 [双向创作上下文](../core/quality/whole-work-first.md#双向创作上下文mandatory-creative-context)。

## 2. 四态与项目/镜头声明

| 状态 | 含义 | 怎么写 |
|---|---|---|
| `required` | 当前路线默认必读范围（L0 + 当前路线 L1）；阶段强绑定仍以阅读计划 `current` 为准 | 路线合同决定；不需要手写 |
| `selected` | 项目已选 | 来自 `knowledge_policy.select` 或[短剧明确需求](agent-knowledge-use-protocol.md)；镜头 `knowledge_refs` 只引用项目有效选择 |
| `available` | 可检索但不进入当前上下文；不是推荐全读 | 不写任何字段；用 `knowledge search --semantic` 按专业问题定位（已知精确术语才用词面定位） |
| `excluded` | 明确排除，不得主动加载或检索命中 | `knowledge_policy.exclude` / `exclude_layers`；或 L3 未选择时默认隔离。跨路线 `routes` 标签不拦截检索、显式 `select` 或镜头引用，检索跨域命中标 `cross_route` |

项目级示例（普通日常舞蹈，明确不要特效/幻想/战斗）：

```json
"knowledge_policy": {
  "select": ["L2.micro_expression"],
  "exclude": ["L2.combat_melee", "L2.vfx_directing", "L2.mobile_casting", "L2.multi_stage_energy", "L2.visual_scale_escalation"],
  "exclude_layers": ["L3"],
  "note": "用户明确日常写实、无特效无幻想"
}
```

镜头级示例（项目允许克苏鲁风格，但只有部分镜头使用；单镜头只接收本镜 `knowledge_refs`）：

```json
// task/storyboard.json -> segments[].shots[] 或 task/drama/drama-plan.json -> scenes[].shots[]
{"shot_id": "SEG02-SH04", "knowledge_refs": ["L2.high_speed_camera", "L2.explosive_momentum"]}
```

- 项目 `select` 只代表“本片可能用到”；**未写入该镜 `knowledge_refs` 的 L2/L3 不会注入该镜**。
- 典型镜头表（奥黛丽 MV 例）：贵族书房开场=`L2.hero_composition`/`L2.micro_expression`（不注入克苏鲁实体）；普通旋裙=`L2.complex_choreography`/`L2.explosive_momentum`；镜面异常=项目级风格 + 本镜声明；精神闪避=`L2.high_speed_camera`+`L2.explosive_momentum`；最终空座=`L2.front_mid_back_negative_space`/`L1.performance_directing`（不注入高速摄影与持续特效）。

## 3. 优先级覆盖（低优先级不得覆盖高优先级）

1. 用户明确要求与禁止项
2. 参考图视觉权责与项目锁定
3. 当前场景及镜头导演意图
4. 已选定的特殊风格知识（L3）
5. 已选定的通用专业技法（L2）
6. 历史案例与经验建议（L3 案例/复盘）

例：用户要求保持图 1 的白天自然光，即使选择了克苏鲁风格也不得自动变成黑夜；用户明确不要特效，即使参考了 Hit & Run 的高速摄影，也不得生成能量冲击波。

## 4. L1 · 业务导演层（按路线）

| ID | 能力 | 适用 / 加载条件 | 排除条件 | 文件入口 |
|---|---|---|---|---|
| `L1.directing_judgment` | 全片判断：Spine、戏剧块、支点、类型合同、视点、导演声明 | 舞蹈/短片/动作迁移/Galgame 设计 | — | `references/film-directing-knowledge/DIRECTING.md`、`GLOSSARY.md` |
| `L1.camera_directing` | 物理机位、运动纪律、摄影/剪辑/声音联合设计 | 设计机位、光线、切点、声音 | — | `references/physical-camera-and-movement.md`、`film-directing-knowledge/CAMERA-EDIT-SOUND.md` |
| `L1.performance_directing` | 目标/障碍/策略/潜台词转可见行为 | 角色表演、情绪转折 | — | `references/film-directing-knowledge/ACTING.md` |
| `L1.space_blocking` | 空间基线、关系线、走位、遮挡 | 站位与空间调度 | — | `references/film-directing-knowledge/BLOCKING.md` |
| `L1.continuity` | 入态出态、交接、资产状态与参考帧继承 | 跨镜头连续性 | — | `references/segment-continuity-and-handoff.md`、`continuity-evidence.md`、`ASSET-STATES.md` |
| `L1.dance_directing` | 身体机制、支撑、节拍、衣料惯性、舞句空间 | 舞蹈 / 动作迁移 | 非舞蹈路线默认不加载 | `references/dance-motion-system.md` 等 4 篇（见 `film-directing-knowledge/README.md`） |
| `L1.dance_motion_library` | Rev.1.14 主动作库：身体机制/动作链/摄影范本 | 舞蹈路线按乐句检索并回读条目 | 不要求全文预读 | `references/source-library/dance-motion-chain-h3-Rev1.14.md` |
| `L1.drama_directing` | 短片叙事、场面、声音、视觉美术方向 | 短剧 / 动作迁移 | 非短剧路线默认不加载 | `skills/drama-director/references/*.md` |
| `L1.music_directing` | 作词、曲式、编曲、演唱、曲风、配乐 | 音乐路线 | 视频路线默认不加载（跨路线可检索） | `skills/music-director/references/*.md` |

## 5. L2 · 专业技法层（按镜头需求选择）

| ID | 能力 | 适用 / 加载条件 | 排除条件 | 依赖 | 文件入口（章节） |
|---|---|---|---|---|---|
| `L2.lighting_reveal` | 光影揭示与剪影反差：真实逆光无衣人体轮廓、保留服装暗影、实心剪影、暗场原句与硬切 | 需要靠照明状态改变显隐服装/轮廓信息，或用户明确提到光影揭示/剪影反差 | 普通日常舞蹈且无照明叙事；用户明确全程看清服装/不要暗场/不要闪；无实景逆光条件 | — | `references/film-directing-knowledge/LIGHTING-REVEAL.md` |
| `L2.performance_sound` | 听点、发声者与倾听反应 | 对白、内心声、声音桥、非语言声 | 无听点变化 | — | `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` 第 4 节 |
| `L2.h3_voice` | H3 发声角色与可见口型 | 歌唱、画内对白、画外回应、独白 | 非 H3 交付 | — | `skills/h3-multimodal-prompt/references/sound-and-language.md` 第 7 节 |
| `L2.musical_phrasing` | 音乐分句与动作动力 | 喜剧停顿、武打、双人舞、灯光重音 | 无动作与节奏关系 | — | `skills/dance-choreography/references/movement-and-continuity.md`、`skills/music-director/references/media-scoring.md` |
| `L2.slow_rhythm_accents` | 慢歌卡点与节奏层次：动作/停顿/运镜/剪辑四类卡点、慢起快收、动静反差、局部/延迟/反拍、剪辑卡点与卡点 LoRA 动作动力学 | 慢歌被写成匀速摆拍、需要慢而准的落点与卡点 LoRA 配合、用户提到慢歌卡点/节奏层次 | 快节奏纯炫技、无音乐驱动或用户明确要求完全匀速/冥想式流动 | — | `references/film-directing-knowledge/SLOW-SONG-ACCENTS.md` |
| `L2.damped_kinetic_choreography` | 运动动力学、动态摄影与时间编舞五部分：运动独立语言与七个专业维度（轨迹/时间与间距/姿态构图/力量动力/多层协同/运动渲染/时间编舞）、人物与摄影技法库、组合方法与提示词表达（区分设计/提示词引导/模型控制/成片四层精度）、H3 基准 BENCH_MOTION_15S_6SHOT A–F 六组逐字完整提交提示词（含成功、部分成功与未实现案例）与多维创作诊断；阻尼抵达与活态停驻只是可选技法之一 | 需要为镜头设计人物动作、摄影机运动、空间相对关系、速度曲线、关键姿态、运动模糊/视差或跨镜动量，而不仅是动作顺序；导演想探索持续流动、速度坡道、多层协同、弹性回摆、阻尼抵达、活态停驻、匀速或静止留白等不同运动语言，并需要专业维度与技法词汇；动作显得机械、速度平、摄影机只是记录、画面忙乱、节奏平淡或跨镜动量断裂，需要从多个专业维度诊断并比较不同解决方案；希望参考 H3 真实实测过的完整提示词原文（含 ACTION、CAMERA、全局描述与效果/未实现记录）来改写当前镜头的运动提示词 | 纯静态对话或完全不涉及动作、摄影机运动与剪辑节奏的场景；只查询精确后期变速参数或 Schema 字段而不涉及运动创意设计的纯技术参数问题（走 Provider 配置与 Schema） | — | `references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md` |
| `L2.choreocinematography` | 舞蹈摄影机编舞、主体近距与选择性人体构图：物理距离优先于焦段替代、全身不等于默认画质上限、局部裁切/前景层次/负空间/动态几何、摄影机围绕舞者的运动短语与密度控制、舞蹈设计不止姿态串（脚法/重心/反旋/流动/路径/高低/对比/音乐性/舞句）、音乐同步不止时间戳、失败诊断与启发式自检 | 舞蹈 MV/动作迁移中每镜全身居中、镜头远离舞蹈、主体近距/选择性构图/摄影机编舞不足，或需要设计贴身距离、局部构图、动态构图、摄影机运动短语与短镜起止；画面像动作记录而非舞蹈影像时 | 用户明确要求远景全景记录、固定机位舞台记录或监控式纯观察；非舞蹈/动作迁移路线且不涉及舞蹈影像或 MV 摄影设计 | — | `references/film-directing-knowledge/CHOREOCINEMATOGRAPHY.md` |
| `L2.dance_vfx` | 舞蹈特效触发、消退与曝光 | 明确选择舞蹈特效 | 未授权特效 | — | `references/film-directing-knowledge/DANCE-VFX.md` |
| `L2.high_speed_camera` | Tracking Burst、Whip Pan、Impact Cut、Camera Lag、Reacquisition、Speed Contrast | 高速运动镜头、目标出画后重新捕捉、快慢反差 | 普通静态镜头；明确不要高速运镜 | — | `skills/h3-camera-director/references/trajectory-and-review.md` §11 |
| `L2.explosive_momentum` | 爆发、制动、换位、动量继承、快速回脸 | 复杂动作、重拍爆发、双人接力 | 普通舒缓舞句 | — | `film-directing-knowledge/DANCE-SPACE.md` §9 |
| `L2.moving_hero` | Moving Hero：运动中高潮构图与视觉锚点 | 动态 Hero：旋裙、回眸、走秀高潮 | 固定机位静态构图 | — | `trajectory-and-review.md` §11 |
| `L2.emotional_montage` | 动作与情绪交叉剪辑、切点后重建空间 | 情绪特写与动作互切、情绪蒙太奇 | 单镜头无剪辑 | — | `CAMERA-EDIT-SOUND.md` §3 |
| `L2.visual_scale_escalation` | 特效能量的多阶段尺度蓄放（局部蓄能→结构成形→尺度扩大→释放→衰减） | 视觉高潮需要特效能量的多阶段蓄放 | 明确不要特效/超常尺度 | `L2.vfx_directing` | `VFX-DIRECTING.md` §1.1 |
| `L2.visual_scale_progression` | 跨镜头视觉尺度控制：人物内部→身体/道具→空间/建筑→环境/天空→回到人物；正常参照、每镜一级跃迁、高潮后回收（不依赖特效） | 视觉高潮设计、跨镜尺度递进 | 明确不需要跨镜尺度设计或仅单镜任务 | — | `film-directing-knowledge/VISUAL-NARRATIVE.md` §3 |
| `L2.color_narrative` | 跨镜头色彩叙事：色彩基线、事件触发的色彩转折、母题色与色温/光比推进 | 跨镜色彩推进或色彩/光比转折 | 单镜任务；参考图/用户已锁定色彩且无跨镜需求 | — | `film-directing-knowledge/VISUAL-NARRATIVE.md` §4 |
| `L2.cinematic_composition` | 电影级构图：视觉中心与层级、非对称平衡、多层框景、尺度反差、叙事负空间、动态几何、不完整对称、光影构图 | 摄影设计需要决定画面为什么这样取景 | 简单正拍/空镜/极简构图同样合法；不强制每镜使用多种手法 | — | `film-directing-knowledge/COMPOSITION.md` |
| `L2.front_mid_back_negative_space` | 前中后景、负空间、遮挡层次（通用构图） | 摄影设计、空间层次 | 不强制每镜使用 | — | `film-directing-knowledge/COMPOSITION.md` §2、`BLOCKING.md` §4 |
| `L2.complex_choreography` | 独舞/双人/群舞空间谱、路径、支撑与镜头关系 | 复杂编舞、群舞调度 | 普通单人或静态舞句 | — | `film-directing-knowledge/DANCE-SPACE.md` |
| `L2.combat_melee` | 六阶段攻防链、Hit & Run 连续攻防循环、八类动作、兵器/机甲实体与战损 | 武打、近身对抗、群战、连续攻防 | 普通对话、日常舞蹈、无对抗项目 | — | `film-directing-knowledge/COMBAT-CHOREOGRAPHY.md` |
| `L2.vfx_directing` | 六层特效、因果、遮挡可读性、冲击帧边界、声音派生 | 明确存在能量/魔法/爆炸/冲击特效 | 用户明确不要特效；日常写实 | — | `film-directing-knowledge/VFX-DIRECTING.md` |
| `L2.post_production_vfx` | 剪辑节奏、参考视频后期继承、负片/半色调/故障/VHS/印刷/图形色场等可见风格、短切片收益与代价、技法识别提示与成片后期边界 | 明确或语义需要快切/闪切/蒙太奇、高密度卡点、VHS/印刷/故障/图形化后期风格、千禧Y2K等，或需说明源视频后期继承/改写 | 用户明确不要特效或后期图形风格；普通写实文戏、日常舞蹈；只有“高级感/电影感”泛化词 | — | `film-directing-knowledge/POST-PRODUCTION-VFX.md` |
| `L2.mobile_casting` | 移动施法：位移、施法、瞄准、释放并行与反作用 | 明确存在施法/法器/超自然释放 | 无施法/超自然能力 | `L2.vfx_directing` | `VFX-DIRECTING.md` §1.1 |
| `L2.multi_stage_energy` | 多阶段能量释放：蓄能→成形→扩大→释放→衰减 | 明确存在能量特效或多阶段蓄放 | 无能量特效 | `L2.vfx_directing` | `VFX-DIRECTING.md` §1.1 |
| `L2.micro_expression` | 15 条微表情原文条目与转译要求 | 情绪特写、微表情、舞者神态 | 无人物表情需求 | — | `references/human-performance-expression-library.md` |
| `L2.hero_composition` | Hero 构图与开场英雄关键帧 | 开场英雄特写、Hero 构图 | 未启用 Hero 构图 | — | `film-directing-knowledge/OPENING-HERO-KEYFRAME.md` |
| `L2.multi_actor_blocking` | 多人关系线、三角形调度、遮挡层次 | 多人对话、群戏、主次调度 | 单人镜头 | — | `BLOCKING.md` §2.3、§4 |
| `L2.visual_motif` | 视觉母题与母题变奏：建立→变奏→回收、业务迁移、母题缺席 | 需要全片视觉母题、母题变奏或回收设计 | 不强制填写/不设固定数量；不强制每镜使用视觉母题 | — | `film-directing-knowledge/VISUAL-NARRATIVE.md` §1 |
| `L2.anti_ai_slop` | 去 AI 味写作：§2 按任务提供短指引（故事、短剧、互动、歌曲、舞蹈、迁移、画面、发布、交付和编辑）、复改/审阅用中文 A–F 模式、英文提示词空词与句式模式、按文案类型落点与落笔后自检 | 写作阶段按需取对应业务的口吻与边界；复改或检测式审阅 AI 腔 | 无文字产出；逐字原文/锁定台词不动；不靠 AI 检测器评分或判断作者身份 | — | `references/writing-anti-ai-slop.md` |

> 构图（`COMPOSITION.md`）、视觉母题/尺度/色彩叙事（`VISUAL-NARRATIVE.md`）为 L2 通用技法，按镜头需求选择；克苏鲁与超现实（`style-packs/cosmic-horror.md`）为 L3 风格包，默认隔离、须项目显式选择。

## 6. L3 · 特殊风格与案例层（默认隔离，必须显式选择）

| ID | 类型 | 能力 | 加载条件 | 排除条件 | 依赖 | 文件入口 |
|---|---|---|---|---|---|---|
| `L3.ink_wash_wuxia` | 风格 | 水墨武侠摄影美学、世界规则、材质与节奏 | 明确要求水墨武侠/写意武侠 | 未 `select` 即隔离；明确不要武侠 | — | `references/style-packs/ink-wash-wuxia.md` |
| `L3.heavy_mecha_tokusatsu` | 风格 | 重型机甲特摄：尺度、轴线、战损、暴雨反馈 | 明确要求重型机甲/特摄 | 未 `select` 即隔离；明确不要机甲 | — | `references/style-packs/heavy-mecha-tokusatsu.md` |
| `L3.magitek_fantasy` | 风格 | 魔导奇幻：符文武器、法阵、护盾、能量代价 | 明确要求魔导/魔法机械奇幻 | 未 `select` 即隔离；明确不要魔法 | `L2.vfx_directing` | `references/style-packs/magitek-fantasy.md` |
| `L3.cosmic_horror` | 风格 | 克苏鲁与超现实：空间/时间/尺度/因果/认知异常、现实侵蚀、假性恢复、理性抵抗；恐怖来自世界，人物保持真实优雅理性 | 用户或项目明确要求克苏鲁/超现实心理不安，且 `knowledge_policy.select` 显式选择 | 未 `select` 即隔离；明确不要恐怖/超现实/心理惊悚；日常/写实项目 | — | `references/style-packs/cosmic-horror.md` |
| `L3.victorian_romanticism` | 风格（预留） | 维多利亚/古典浪漫室内、肖像光线与服饰 | 明确要求且已随包 | 未随包提供 | — | 未随包（`status: planned`） |
| `L3.hit_and_run_case` | 案例（未随包） | 月轮/新月/金色法阵、墓园/魔女/巨兽、非欧几何/认知侵蚀等原始案例元素 | 用户提供该案例并明确要求借鉴 | 默认隔离；不得由通用技法反推 | — | 未随包（`status: not_packaged`） |
| `L3.action_vfx_reference_patterns` | 案例 | 武打/特效/特摄参考提示词与复盘 | 需对照原始参考写法且项目已选 | 默认隔离；不得复制角色/场景/数值 | — | `references/source-library/action-vfx-reference-patterns.md` |
| `L3.jushen_gaoda_case` | 案例 | 巨神高达 63 条语料机制索引 | 需目标水平参照且项目已选 | 默认隔离 | — | `references/source-library/jushen-gaoda-case-index.md` |
| `L3.video_reverse_t2va_13` | 案例 | 13 支视频历史反推提示词与对照 | 视频反推探索且项目已选 | 默认隔离；不是现行模板 | — | `references/source-library/video-reverse-t2va-13.md` |
| `L3.hero_action_cases` | 案例 | Hero 动作/开场迭代案例与复盘（G6、俯拍伸手回撤） | 明确借鉴该案例机制 | 默认隔离；不照搬初始姿势 | — | `references/source-library/hero-actions/` 两篇 |

## 7. Hit & Run 知识归属（吸收但隔离）

| 知识内容 | 归属 | 加载条件 |
|---|---|---|
| 摄影机超越与重新捕捉 | `L2.high_speed_camera` | 高速运动镜头 |
| 爆发、制动、换位 | `L2.explosive_momentum` | 复杂动作 |
| Moving Hero | `L2.moving_hero` | 动态 Hero 设计 |
| 动作与情绪交叉剪辑 | `L2.emotional_montage` | 有对应叙事需求 |
| 多级视觉尺度递进 | `L2.visual_scale_progression`（跨镜通用）+ `L2.visual_scale_escalation`（特效蓄放分支） | 视觉高潮设计 |
| 前中后景与负空间 | `L2.front_mid_back_negative_space`（通用构图） | 摄影设计 |
| 连续攻防与接触反馈 | `L2.combat_melee` | 武打或战斗 |
| 移动施法 | `L2.mobile_casting`（L2 专业分支） | 明确存在施法 |
| 多阶段能量释放 | `L2.multi_stage_energy`（L2 专业分支） | 明确存在能量特效 |
| 月轮、新月、金色法阵 | `L3.hit_and_run_case` / 对应 L3 风格包 | 对应风格或项目授权 |
| 墓园、魔女、巨兽 | `L3.hit_and_run_case` | 明确借鉴该案例 |
| 非欧几何、认知侵蚀 | `L3.cosmic_horror`（已随包）/ `L3.hit_and_run_case`（原始案例未随包） | 超现实或克苏鲁需求（项目显式选择风格） |

舞蹈/MV 的迁移写法（速度反差、动量继承、重拍定势、快速回脸）只在 `L2` 条目/`DANCE-SPACE.md §9` 中描述技法本身，不携带月轮、法阵、墓园、魔女、巨兽等原始案例元素。

## 8. 命令与诚实边界

- `python scripts/h3av.py knowledge browse --route R [--project P]`：查看四层索引、四态、默认导航（L1）、条件技法/隔离风格与紧凑 `related_map`（仅非排除/非隔离关系目标）；不返回正文。关系边事实只存在 `knowledge_entries[].related`，本索引不重复维护。
- `python scripts/h3av.py knowledge browse --route R [--project P] --around <知识ID...> [--depth 1或2]`：只返回这些种子知识的 `synergy/alternatives/tradeoffs/failures` 关系邻域（带来源、说明与章节 `path`/`locator`，自动过滤 `excluded`/`incompatible`/L3，合并去重并防环），不输出全量目录。
- `python scripts/h3av.py knowledge chapter --path <文件> [--locator "<完整标题含 #>"] [--project P] [--route R]`：按精确标题返回大纲或章节完整正文（含行号与 sha256），`excluded` 条目不交付正文。
- `python scripts/h3av.py knowledge search --semantic "<检索意图1>" "<检索意图2>" [--domain 知识域] [--route R] [--project P] [--limit K] [--detail l1|l2|l3] [--mmr] [--exact | --hnsw] [--no-auto-refresh]`：已知章节直接读取，开放问题可一次传入多个独立意图，检索、原文展开和跨域使用遵循[知识使用协议](agent-knowledge-use-protocol.md)。
- `python scripts/h3av.py knowledge index [--status]` / `--build` / `--rebuild` / `--benchmark`：查索引状态（`ready`/`stale`/`not_built`/`incompatible`/`corrupt`）/ 增量刷新（复用未变向量只编码变化块、原子替换）/ 全量重编码重建（模型迁移用）/ 对照精确余弦搜索基准。生命周期、知识质量治理与上下文增强规范唯一维护在[语义知识库与 HNSW 索引维护规范](knowledge-lifecycle-maintenance.md)。
- `python scripts/h3av.py knowledge search --library all "术语" [--project P] [--route R]`：已知精确术语的词面子串定位；`excluded`（无论是否传 `--project`）条目跳过并列入 `excluded_skipped`，跨路线知识允许召回并标 `cross_route`，命中标 `kind_hint`（`creative_method`/`case`）。
- `python scripts/h3av.py knowledge context --project P [--shot ID]`：按项目 `knowledge_policy` 与镜头 `knowledge_refs` 输出每镜注入清单、未注入的项目已选知识及问题。
- `python scripts/h3av.py knowledge check [--repo] [--project P] [--index]`：事实检查——索引入口/文件存在、知识域映射完整、路由兼容、依赖可解析、排除项未加载、L3 未被列为全局必读/默认导航、镜头未注入未授权风格；`--repo` 附带本地索引状态展示，加 `--index` 严格核验本地派生索引与当前语料指纹一致（非 `ready` 报 BLOCKED）。
- 脚本只约束 Skill 自己构建的上下文、阅读计划、检索与结构化镜头引用；**不能证明外部 AI 从未自行读取其他文件**，也不按关键词判断画面是否“克苏鲁”或是否有艺术质量，不强制每镜使用视觉母题，不以 Token 数作为艺术质量指标。