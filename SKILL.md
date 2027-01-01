---
name: h3-autovideo-skillpack
description: 从一句话、详细文案或已有素材创作 H3 视频，按需联动 ACE 原创配乐、本地生图、口型与镜头设计。开发故事、编排舞蹈 MV、导演短剧、迁移动作、制作 Galgame 与正式视觉资产。按用户目标交付设计、H3 提示词或可执行的 ComfyUI / Tela 工程，支持已有工程检查与恢复。
---

# H3 AutoVideo

先确认用户要交付什么、已有哪些素材、本次停在哪一步。收到创意、一段文案、一组素材、已有 H3 提示词或完整方案时，先按[单输入创作升级入口](skills/intent-router/SKILL.md#单输入创作升级入口)完成入口判断：识别输入成熟度、主路线、隐含的音乐/资产/分镜需求、H3 模式建议与待授权项。入口判断不是执行授权；没有工程不是停止条件，也不强制所有输入都走故事开发。每个作品由一位业务导演统筹设计，专业知识按问题取用，结果写回同一业务母稿；工程事实、编译、校验、调度和恢复交给 CLI。

**创作规则只在协议维护一处**：新创作与重大方向调整先按[创作访谈协议](references/creator-interview-protocol.md) §2A.1 做强制 Reframe 认知重构，再进入默认面向用户的启发式创作（§2A：进入设计前把本轮 1–3 条高价值创作机会与推荐方向写给用户看，不要求回答）；只有用户明确说“全自动 / 无人值守 / 不要打断 / 直接做完”才切 §3.1（只取消等待，不取消 Reframe、推敲与自检）；局部修改、技术修复与续跑继承已有决定。全部原生提示词完成后按 §2A.2 执行一次创作闭环自检（读实际提示词正文）。条文细节不复述。艺术设计的唯一权威是自然语言导演母稿 `task/director-manuscript.md`（见[导演母稿](core/quality/director-manuscript.md)），最小执行 JSON 只写执行事实；创作主权与工程职责边界的最高依据是[核心铁律](core/quality/director-sovereignty.md)，各业务 Skill 只引用对应条款。开发与测试先遵循[项目设计纲领](PROJECT_PRINCIPLES.md)；纯创作任务不需要加载该文件。

无工程也能创作与试排。需要音乐、配图等协作时，由当前 AI 按单输入入口调用 `knowledge browse --brief`，读取返回的专业原文并落实到作品。默认交付导演设计与对应的模型提示词草稿；用户明确只要提案、故事层显式未定，或用户声称的源素材未给出真实路径时，停在提案/条件稿，写清待绑权责，不伪造槽号或路径。正式 `prompts/jobNN.md` 的编译与 `build` 在工程资产闭合后由 `task advance` 推进；不把故事分册或分工表数量当作完成证明。

## 定位与权限

1. 当前目录有 `AGENT_START_HERE.md` 和 `runner/run_all.py` 时以这里为仓库根。以标准 Skill 卡片安装（`install --target`）的根入口与各子 Skill 读同目录 `SKILLPACK_ROOT` 标记（旧副本回查根 Skill 的标记）；以标记指向的源仓库为权威，子 Skill 相对原文路径从源仓库 `skills/<名>/` 解析。路径失效或安装冲突先恢复正确来源，不使用旧副本代替。
2. 首次使用执行 `python scripts/h3av.py status`（只读），未初始化再用 `init`。后文命令均接在 `python scripts/h3av.py` 之后，P 代表用户工程路径。
3. 只查看工程用 `inspect --project P`。已有工程先核对路线、配置与阶段；新建工程见[工作区](PROJECT_WORKSPACE.md)。
4. 用户授权限定执行范围：只做设计或提示词时不启动引擎、不安装模型。自动模式可记录假设，用户沉默不能代替确认。运行中先查状态和日志，避免重复提交。Windows 跨轮次长任务（批量生成、放大）直接跑 `project run <项目>` 或 `run --project <项目>`：非交互环境（agent/管道/无 TTY）CLI 默认以系统级独立进程后台运行并立即返回（`--detach` 强制，`--wait` 前台），日志 `run.log`、pid `run.pid`；禁止用会话绑定的 `run_in_background` 承载长任务。下一轮读 `run.pid` / `run.log` / 输出目录续看。
5. **本地素材优先**　用户已提供足以完成任务的本地视频、图片、音频或其他参考素材时，直接围绕这些素材完成反推、设计、提示词与执行；不搜索源视频标题、作者、平台或水印账号，也不调查无关背景。只访问用户指定的工程和任务必需的依赖文件，不为试探环境遍历其他本地工程目录或打开无关作品；相邻工程仅在任务明确依赖时访问。只有用户明确要求网络调研、提供网络链接作为源素材、缺少完成作品必需的素材，或角色/历史/专业事实需要核实时，才按需外部检索，不为此另写审批或搜索回执。
6. **环境诊断按需**　`doctor`、`tela doctor` 等环境与引擎探测只在用户授权执行、正式生成前锁定引擎或排查恢复故障时运行；`status` 只是只读状态查询，不算环境探测。纯设计、反推与提示词写作阶段不预先探测设备。

**图片权限**　所有生图、重绘和正式视觉资产只走本机 ComfyUI 或本机 Tela 的已支持路线；本地不可用时保留提示词和待执行状态，不上传素材，也不改用在线或云端生图。画面读取按用途承担对应职责：**参考素材分析**（核对参考素材的实际可见内容、人物数量、画幅和干扰元素，建立身份/环境/风格权责）与**用户指定查看**允许直接执行；**复杂视觉问题定位**与**关键帧质量判断**按需读取；**成片视觉验收**按[审核政策](REVIEW_POLICY.md)查看联系表、字幕带及所需密帧，宿主支持时播放原片并试听，用既有回执的 `evidence_reviewed` 记录实际证据、`unverified_scope` 记录未验证范围，缺播放或试听能力时如实交付说明而不写成已播放通过。日常素材生成默认由用户查看本地图反馈，不要求逐张打开；提示词独立审核只读文字，不委派其他模型代看未授权图片。提供路径、授权生成或授权一次读图只覆盖对应用途。脚本本地校验格式、哈希、拼版和素材输入照常执行。

首次使用或旧版用户收到私人库未初始化提示时，用 `private init` 补建空库并告知一次可保存经验。按 `private status` 的授权范围读取。遇到可复用经验可建议保存，用户明确同意后才写入。私人库不可用时继续创作。

## 选择业务

按交付终点查[路线表](AGENT_ROUTE_GUIDE.md)。收到自然语言输入先按[用户意图 → 导演意图](references/user-intent-to-director.md)把创作目标转译为创作问题（不把形容词直接当工具或检索词），再由 `skills/intent-router/SKILL.md` 完成入口判断与跨领域机会规划，进入对应业务路线。灯光、摄影、编舞细节、未指定的音乐与低风险结构参数由你按作品自主决定，启发式与反问边界见首段和协议 §2A。先理解整片与导演设计，再调用 CLI 执行机械工作；检查通过不代替设计与真实作品交付，完整作品要推进到成片与如实验收（见 [REVIEW_POLICY.md](REVIEW_POLICY.md)）。承诺强度按[实现层级](core/quality/README.md#实现层级确定性执行真实条件提示词引导与导演意图)：FFmpeg/绑定/混音等可执行事实才可承诺执行；参考/首尾帧只证明输入条件，不保证模型遵循；文字时间码、动作、运镜、口型与多人调度是软引导，精确帧级效果交实际后期；叙事、风格与观众感受由导演设计并实际看片验收。视频工程以 `agent_head.director` 指示的导演为主，阅读其完整执行卡。先试演全片，重要段落比较持续观看、场面调度与剪辑的实际得失，再分镜分段。专业参考用于解决具体问题，尊重用户锁定与原始素材权威。

图片只用于导演确定的视觉控制目的：普通镜头直接用文字设计与 H3 提示词，不生成图片；需要角色/场景资产、首尾帧、中间关键帧、Opening Hero、多格专业导演分镜（`lineart_keyframes` → `storyboard_lineart`）或动作分解宫格（`action_previsualization.required` → `action_storyboard`）时，由导演主动声明并通过通用图片能力生产与登记，详见 [storyboard-lineart](skills/storyboard-lineart/SKILL.md) 与 [IMAGE_GEN.md](IMAGE_GEN.md)。多格分镜与动作分解宫格是最终视觉规划资产，不二次拼版；没有预览画布、预览审批或用户确认阶段，用户不查看图片也不阻塞生产。正式资产经 reference-map 绑定后直接进入 H3，分镜只在显式绑定时作为软参考，不是首帧；首尾帧由导演联合设计并直接绑定原生输入槽。禁止云端生图与回退。

## 阶段恢复与执行

日常用 `task advance P [--until STAGE] [--file 设计输入.json] --json` 推进：CLI 提交、派生并检查到需要创作、依赖或授权的位置，直接处理返回的 `task` 和问题。`task next P --json` 只用于只读查询当前阶段、来源与命令模板，不是推进入口。详见[阶段推进](USAGE.md#批量设计与阶段推进)。

- 新视频工程示例 `project create P --template dance --scope prompts`，按目标替换路线与范围。连续短剧只建一次（`--template drama --episodes 5 --scope generate`）：按[短剧导演](skills/drama-director/SKILL.md)共用母稿与参考资产，按镜头分配 Job，按集导出。`task advance` 只处理计划、派生、编译与正式资产依赖，不自动生成图片；`design`/`prompts` 阶段按需带出 `audio_direction.auto` 与 `assets needs`（不启动图片生成）。导演执行映射用 `task reconcile P [--write]` 单独诊断；能力发现刷新与配置生成由推进自动完成，只在需要绑定、生成候选、单独诊断或处理缺口时调用底层命令。
- 推敲与自检按[创作访谈协议](references/creator-interview-protocol.md)执行（§2A 推敲、§2A.1 Reframe、§2A.2 创作闭环自检），本文不重复条文。工程内艺术唯一权威是导演母稿 `task/director-manuscript.md`（见[导演母稿](core/quality/director-manuscript.md)）；`task.creative_brief`（按需用 `task next P --section capabilities` 展开 `cross_domain_navigation` 候选导航，不是需求清单，只选实际需要，简单作品可零跨领域调度）与 `task.director_decisions` 只作上下文与决策导航，先读当前阶段决策，按[导演决策完整性](core/quality/director-sovereignty.md#02-导演决策完整性最小协议)处理（强制考虑不等于强制记录）；首次直接进入设计时先定交付边界、素材权责与技术条件，再分场、分镜；恢复时只重做受改动影响的选择。
- 按[知识使用协议](references/agent-knowledge-use-protocol.md)的「获取方式分流」取用知识。已知核心方法直接读权威小节，开放问题用 `knowledge search --semantic` 分别发现候选并回读原文。用实际素材与用户约束比较方案，把选择落实到母稿、原生提示词和接缝，工程能力用 `capability list --id` 核实。维护/沉淀知识原文时遵循[维护规范](references/knowledge-lifecycle-maintenance.md)。各路径可任选或组合，无工程创作不要求先跑命令，已读且未变的内容不重复取用。按 `current_sources`、`focus_sources` 定位适用原文，需要正文用 `task.commands.sources`、`reading page` 或 `advance --details`。
- 写入前确认当前 `task` 所需合同字段；确需单独诊断时用 `inspect --project P --contracts`、`check --project P --stage STAGE`、`compile --project P`，`metrics` 查看执行测量摘要。创作意图由主窗口决定，先用 `capability render-plan --project P` 确认画幅、参考和窗口取舍。日常推进仍用 `task advance`，按返回的 `task` / `repair_context` 修复；BLOCKED 或 NOT_RUN 停在当前阶段。
- 舞蹈 MV 先按乐句试演连续动作和摄影，再安排生成边界。进入写词后按 `task.commands.dance_job` 取当前 Job，沿相邻出入态落实到镜头。
- 文案先认说话人、对象和用途，按[写作指引](references/writing-anti-ai-slop.md) §2 或任务返回的 `writing.guidance` 起草，标题、简介、口播、译配、题字、交付说明同样适用。润色尽量保留原话，用户只要检查时指出原句和影响即可；锁定的对白、歌词、署名和技术字段照录；落笔冲突按[落笔提示](core/quality/prompt-self-audit.md)解决。独立评审仅在用户要求时按[审核政策](REVIEW_POLICY.md)执行。
- 构建与恢复用 `project prepare P --plan` 查看计划，静态检查用 `run --project P --preflight-only`。短剧 generate 与舞蹈/MV 用文字导演设计推进；只有存在显式 `lineart_keyframes` / 关键帧请求 / 动作分解宫格声明时，才按[正式视觉资产生产](IMAGE_GEN.md)走 `assets needs → assets produce → assets fulfill` 生成、登记并绑定正式资产，不拼版、不设固定镜数、不等待用户确认。用户授权视频生成后才进入 `project run P`；短剧运行后继续 `task advance P --json`。按[成片验收](REVIEW_POLICY.md)实际查看视频（画面、关键动作、镜头接缝）并试听涉及的声音、核对全部分集并如实记录回执（未实际检查的范围写入 `unverified_scope`，禁止用 `evidence_reviewed` 填字冒充已看片），按回执与 `task advance` 的 DELIVER 结论交付并如实附带未验证范围说明；Build PASS、生成成功或提示词 PASS 都不能代替成片验收与用户验收。

安装与维护见[运行手册](SKILL_OPERATIONS.md)，操作示例见[使用教程](USAGE.md)。
