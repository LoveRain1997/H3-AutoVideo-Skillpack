---
name: h3-autovideo-skillpack
description: 从一句话、详细文案或已有素材创作 H3 视频，按需联动 ACE 原创配乐、本地生图、口型与镜头设计。开发故事、编排舞蹈 MV、导演短剧、迁移动作、制作 Galgame 与正式视觉资产。按用户目标交付设计、H3 提示词或可执行的 ComfyUI / Tela 工程，支持已有工程检查与恢复。
---

# H3 AutoVideo

先确认用户要交付什么、已有哪些素材、本次停在哪一步。收到创意、一段文案、一组素材、已有 H3 提示词或完整方案时，先按 [单输入创作升级入口](skills/intent-router/SKILL.md#单输入创作升级入口) 完成入口判断：识别输入成熟度、主路线、Creative Grilling 的真正机会、隐含的音乐/资产/分镜需求、H3 模式建议与待授权项；这不等于执行授权，也不把“没有工程”当成停止条件，不强制所有输入都走故事开发。所有新创作任务与重大方向调整都按 [创作访谈协议](references/creator-interview-protocol.md) §2A.1 先做默认强制的 Reframe 认知重构，再进入默认面向用户的启发式 Creative Grilling（§2A）；全部原生提示词完成后按 §2A.2 执行创作闭环自检。每个作品由一位业务导演统筹设计，专业知识按问题取用，结果写回同一业务母稿。工程事实、编译、校验、调度和恢复交给 CLI。创作主权、导演决策与原生提示词写作的最高依据是[核心铁律](core/quality/director-sovereignty.md)，各业务 Skill 只引用对应条款，不复制正文。开发与测试先遵循 [项目设计纲领](PROJECT_PRINCIPLES.md) 再按改动范围工作；纯创作任务不需要加载该文件。

无工程也能创作与试排。需要音乐、配图等协作时，由当前 AI 按[单输入入口](skills/intent-router/SKILL.md#单输入创作升级入口)调用 `knowledge browse --brief`，读取返回的专业原文并落实到作品。默认交付导演设计与对应的模型提示词草稿（用户明确只要提案、显式故事层未定或缺用户声称的源素材真实路径时停在提案/条件稿）；草稿对未绑定参考写明待绑权责、不伪造槽号，正式 `prompts/jobNN.md` 编译与 `build` 在工程资产闭合后由 `task advance` 推进，不把故事分册或分工表数量当作完成证明。

## 定位与权限

1. 当前目录有 `AGENT_START_HERE.md` 和 `runner/run_all.py` 时以这里为仓库根。DSH 根入口和各子 Skill 安装副本均读同目录 `SKILLPACK_ROOT` 标记（旧副本回查根 Skill 的标记）。以标记指向的完整源仓库为权威；子 Skill 的相对原文路径从源仓库 skills/对应目录解析。路径失效或安装冲突先恢复正确来源，不使用旧副本代替。
2. 首次使用执行 `python scripts/h3av.py status`，未初始化时用 `init`。后文命令均接在 `python scripts/h3av.py` 之后，P 代表用户工程路径。
3. 只查看工程时用 `inspect --project P`。已有工程先核对路线、配置和阶段；新建工程见 [工作区](PROJECT_WORKSPACE.md)。首次或恢复创作按下方阶段入口执行。
4. 用户授权限定执行范围。只做设计或提示词时不启动引擎、不安装模型。自动模式可记录假设，用户沉默不能代替确认。运行中先查状态和日志，避免重复提交。Windows 跨轮次长任务（批量生成、放大）直接跑 CLI `h3av project run <项目>` 或 `h3av run --project <项目>`：非交互环境（agent/管道/无 TTY）CLI 默认自动以系统级独立进程后台运行并立即返回（显式 `--detach` 可强制，`--wait` 强制前台），日志 `run.log`、pid `run.pid`，不依赖工具是否支持后台任务；禁止用会话绑定的 `run_in_background` 承载长任务。下一轮读 `run.pid` / `run.log` / 输出目录续看。
5. **本地素材优先**　用户已提供足以完成任务的本地视频、图片、音频或其他参考素材时，直接围绕这些素材完成反推、设计、提示词与执行；不搜索源视频标题、作者、发布平台或水印账号，也不调查与当前创作无关的背景。素材标题、水印、作者名与平台标识默认只是附带信息或画面噪声。只访问用户指定的工程和完成任务必需的依赖文件，不为试探环境遍历其他本地工程目录或打开无关作品；相邻工程仅在任务明确依赖其素材、产物或用户指定时访问。只有用户明确要求网络调研、提供网络链接作为源素材、缺少完成作品所必需的素材，或角色/历史/专业事实需要核实时，才按需做外部检索；不为此另写审批或搜索回执。
6. **环境诊断按需**　`doctor`、`tela check` / `tela doctor` 等环境与引擎探测只在用户授权执行、正式生成前锁定引擎或排查恢复故障时运行；纯设计、反推与提示词写作阶段不预先探测设备。

**图片权限**　所有生图、重绘和正式视觉资产只走本机 ComfyUI 或本机 Tela 的已支持路线；本地不可用时保留提示词和待执行状态，不上传素材，也不改用在线或云端生图。画面读取按用途承担对应职责：**参考素材分析**（核对参考素材的实际可见内容、人物数量、画幅和干扰元素，建立身份/环境/风格权责）、**用户指定查看**（按用户指定的图片与目的读取）允许直接执行；**复杂视觉问题定位**（多人调度、遮挡、空间关系、画面冲突）与**关键帧质量判断**按需读取相关图片；**成片视觉验收**按[审核政策](REVIEW_POLICY.md)查看联系表、字幕带及所需密帧，宿主支持时播放原片并试听，用既有回执的 `evidence_reviewed` 记录实际证据、`unverified_scope` 记录未验证范围，缺播放或试听能力时如实交付说明而不写成已播放通过。日常素材生成默认由用户查看本地图反馈，不要求逐张打开，无实际问题的重复查看不鼓励；提示词独立审核只读文字，也不委派其他模型代看未授权图片。提供路径、授权生成或授权一次读图只覆盖对应用途。脚本本地校验格式、哈希、拼版和素材输入照常执行。

首次使用或旧版用户收到私人库未初始化提示时，用 `private init` 补建空库并告知一次可保存经验。按 `private status` 的授权范围读取。遇到可复用经验可建议保存，用户明确同意后才写入。私人库不可用时继续创作。

## 选择业务

按交付终点查 [路线表](AGENT_ROUTE_GUIDE.md)。收到自然语言输入先按 [用户意图 → 导演意图](references/user-intent-to-director.md) 把创作目标转译为创作问题（不把形容词直接当工具或检索词），由 `skills/intent-router/SKILL.md` 的单输入创作升级入口完成入口判断与跨领域机会规划，再进入对应业务路线。灯光、摄影、编舞细节、未指定的音乐与低风险结构参数由你按作品自主决定；自主决定不等于跳过启发式创作——默认模式为面向用户的启发式创作：每次新创作/重大方向调整先按 §2A.1 Reframe 做专业认知重构，进入设计前按 §2A 把本轮 1–3 条高价值创作机会、关键术语与推荐方向写给用户看（不要求回答，也不以存在歧义为前提），能自决的事项提出主张后直接推进；只有方向冲突或翻拍保留范围有重大歧义时才反问一个关键选择，用户明确要求一起打磨时加深启发式反问。“随机发挥”“你来设计”“按你的专业判断”不等于跳过启发式；只有用户明确说“全自动 / 无人值守 / 不要打断 / 直接做完”才切 §3.1 全自动，且全自动只取消等待，不取消 Reframe、推敲与提示词完成后的创作闭环自检。先理解整片与导演设计，再调用 CLI 执行机械工作；检查通过不代替设计与真实作品交付，完整作品要推进到成片与如实验收（详见 [项目设计纲领](PROJECT_PRINCIPLES.md) §3.1）。承诺强度按[实现层级](core/quality/README.md#实现层级确定性执行真实条件提示词引导与导演意图)：FFmpeg/绑定/混音等可执行事实才可承诺执行；参考/首尾帧只证明输入条件，不保证模型遵循；文字时间码、动作、运镜、口型与多人调度是软引导，精确帧级效果交实际后期；叙事、风格与观众感受由导演设计并实际看片验收。视频工程以 `agent_head.director` 指示的导演为主，阅读其完整执行卡。先试演全片，重要段落比较持续观看、场面调度与剪辑的实际得失，再分镜分段。专业参考用于解决具体问题，尊重用户锁定与原始素材权威。

图片只用于导演确定的视觉控制目的：普通镜头直接用文字设计与 H3 提示词，不生成图片；需要角色/场景资产、首尾帧、中间关键帧、Opening Hero、多格专业导演分镜（`lineart_keyframes` → `storyboard_lineart`）或动作分解宫格（`action_previsualization.required` → `action_storyboard`）时，由导演主动声明并通过通用图片能力生产与登记，详见 [storyboard-lineart](skills/storyboard-lineart/SKILL.md) 与 [IMAGE_GEN.md](IMAGE_GEN.md)。多格分镜与动作分解宫格是最终视觉规划资产，不二次拼版；没有预览画布、预览审批或用户确认阶段，用户不查看图片也不阻塞生产。正式资产经 reference-map 绑定后直接进入 H3，分镜只在显式绑定时作为软参考，不是首帧；首尾帧由导演联合设计并直接绑定原生输入槽。禁止云端生图与回退。

## 阶段恢复与执行

日常用 `task advance P [--until STAGE] [--file 设计输入.json] --json`。CLI 提交、派生并检查到需要创作、依赖或授权的位置。直接处理返回的 `task` 和问题，不再例行调用 next。详见[阶段推进](USAGE.md#批量设计与阶段推进)。

- 新视频工程示例 `project create P --template dance --scope prompts`。按目标替换路线与范围。连续短剧只建一次，例如 `project create P --template drama --episodes 5 --scope generate`。按 [短剧导演](skills/drama-director/SKILL.md) 共用母稿和参考资产，按镜头分配 Job，按集导出。短剧的音频合同校验、方向、时长与制作预览在 design / prompts 阶段或显式 `--details` / `--section capabilities` 时附带在 `audio_direction.auto`；`generate` 短剧与舞蹈/MV 在已有导演计划时按通用资产机制列出正式资产需求（`assets needs`，不启动图片生成）。`task advance` 只处理计划、派生、编译与正式资产依赖；不自动生成图片，也不维护预览进度。导演执行映射用 `task reconcile P [--write]` 单独诊断；决策成立后能力发现刷新、配置生成也由推进自动完成；只在需要绑定、生成候选、单独诊断或处理缺口时调用底层命令。
- 创作先按[单输入创作升级入口](skills/intent-router/SKILL.md#单输入创作升级入口)识别输入成熟度，再做[需求强化](skills/intent-router/SKILL.md#需求强化)（Creative Grilling，交互规则见[创作访谈协议](references/creator-interview-protocol.md)，每次新创作/重大方向调整默认先按 §2A.1 Reframe 做认知重构，默认面向用户启发式创作；局部修改、技术修复与续跑继承已有决定）：故事种子发展故事，详细来稿只深化未用机会，成熟方案只补真缺口；先据授权素材与已有决定形成创作主张，并在回复中向用户说出关键创作机会（不需回答），能自决就推进，必要时每轮只问一个关键选择；收敛时提醒下游：全部原生提示词完成后按 §2A.2 执行创作闭环自检。没有工程时在回复中给出简短提案：主路线、创作命题与结构、是否已有/需要音乐与哪些图片参考、正式视觉资产与 H3 模式建议、现在能做的与待授权项，再按确认范围进入导演或只交提示词稿。工程内沿用 `task.creative_brief`（含 `cross_domain_navigation` 候选导航，不是需求清单；只选实际需要，简单作品可零跨领域调度），需要补齐实际跨领域缺口但下游不重访已完成推敲，未决素材依据不得当作事实写词。创作知识的跨域协同/替代/取舍线索按 [知识使用协议](references/agent-knowledge-use-protocol.md) §0 用 `knowledge browse --around <知识ID>` 与 `knowledge chapter` 获取；表达诉求先做创作设计，不让检查工具或执行命令充当艺术答案。
- 先读当前阶段的 `task.director_decisions`，按[导演决策完整性](core/quality/director-sovereignty.md#02-导演决策完整性最小协议)处理。首次直接进入设计时，先对照原始需求定交付边界、素材权责与技术条件，再分场、分镜。恢复时只重做受改动影响的选择。
- 按 `current_sources`、`focus_sources` 定位适用原文。需要正文用 `task.commands.sources`、`reading page` 或 `advance --details`。已读且未变的内容不重复取用，无需登记。见[知识使用协议](references/agent-knowledge-use-protocol.md)；专业知识按其中的五种按需路径发现（任务驱动、创作问题与机会驱动、知识关联 `--around`、能力驱动、已选 Provider 技术知识直达），可任选或组合，不是五道必经流程，不设必读顺序。无工程创作直接读当前专业 Skill、知识索引与原文，不要求先调用工程命令；已有工程再结合 `task` 客观状态与候选导航。
- 写入前确认当前 `task` 所需的合同字段；确需核对字段或单独诊断时用 `inspect --project P --contracts`、`check --project P --stage STAGE`、`compile --project P`。创作意图由主窗口决定，先用 `capability render-plan --project P` 确认画幅、参考和窗口取舍。日常推进仍用 `task advance` 自动检查，按 `task` / `repair_context` 修复来源；BLOCKED 或 NOT_RUN 停在当前阶段。
- 舞蹈 MV 设计先用 `task.creative_exploration` 指向的舞句与摄影原文试演（默认给章节定位，正文用 `task.commands.read_source` 或 `advance --details` 读取）。进入写词后按 `task.commands.dance_job` 取当前 Job，沿相邻出入态落实到镜头。
- 文案先认说话人、对象和用途。按 [写作指引](references/writing-anti-ai-slop.md) §2 或任务返回的 `writing.guidance` 起草，标题、简介、口播、译配、题字、交付说明也适用。润色尽量保留原话，用户只要检查时指出原句和影响即可。锁定的对白、歌词、署名和技术字段照录。按[落笔提示](core/quality/prompt-self-audit.md)解决设计冲突。全部原生提示词完成后按同文件 §0 / 创作访谈协议 §2A.2 执行一次创作闭环自检：读实际提示词正文，对照原话与锁定项、Reframe 认知、Creative Grilling 主张与用户选择、导演决策、实绑资产与执行能力、相邻段落，发现实质遗漏直接修正对应设计或提示词；不重开访谈、不另交自检报告、不新增检查器或门禁。独立评审仅在用户要求时按[审核政策](REVIEW_POLICY.md)执行。
- 构建与恢复用 `project prepare P --plan` 查看计划。静态执行检查用 `run --project P --preflight-only`。短剧 generate 与舞蹈/MV 用文字导演设计推进；只有存在显式 `lineart_keyframes` / 关键帧请求 / 动作分解宫格声明时，才按 [正式视觉资产生产](IMAGE_GEN.md) 通过 `assets needs → assets produce → assets fulfill` 生成、登记并绑定正式资产；多格分镜与动作分解宫格直接作为最终资产，不拼版、不设固定镜数、不等待用户确认，用户可随时查看。仅在用户授权视频生成后进入 `project run P`。短剧在运行后继续 `task advance P --json`。按 [成片验收](REVIEW_POLICY.md) 查看实际视频、听对白、核对全部分集并提交回执。只有最终返回 DELIVER 才能交付。生成成功、资产登记或提示词 PASS 都不能代替成片验收。

安装与维护见 [运行手册](SKILL_OPERATIONS.md)，操作示例见 [使用教程](USAGE.md)。
