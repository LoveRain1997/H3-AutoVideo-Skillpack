---
name: h3-autovideo-skillpack
description: 开发故事、编排舞蹈 MV、导演短剧、迁移动作、制作 Galgame 与图片预演。按用户目标交付设计、H3 提示词或可执行的 ComfyUI / Tela 工程，支持已有工程检查与恢复。
---

# H3 AutoVideo

先确认用户要交付什么、已有哪些素材、本次停在哪一步。每个作品由一位业务导演统筹设计，专业知识按问题取用，结果写回同一业务母稿。工程事实、编译、校验、调度和恢复交给 CLI。开发与测试先遵循 [项目设计纲领](PROJECT_PRINCIPLES.md) 再按改动范围工作；纯创作任务不需要加载该文件。

## 定位与权限

1. 当前目录有 `AGENT_START_HERE.md` 和 `runner/run_all.py` 时以这里为仓库根。DSH 根入口和各子 Skill 安装副本均读同目录 `SKILLPACK_ROOT` 标记（旧副本回查根 Skill 的标记）。以标记指向的完整源仓库为权威；子 Skill 的相对原文路径从源仓库 skills/对应目录解析。路径失效或安装冲突先恢复正确来源，不使用旧副本代替。
2. 首次使用执行 `python scripts/h3av.py status`，未初始化时用 `init`。后文命令均接在 `python scripts/h3av.py` 之后，P 代表用户工程路径。
3. 只查看工程时用 `inspect --project P`。已有工程先核对路线、配置和阶段；新建工程见 [工作区](PROJECT_WORKSPACE.md)。首次或恢复创作按下方阶段入口执行。
4. 用户授权限定执行范围。只做设计或提示词时不启动引擎、不安装模型。自动模式可记录假设，用户沉默不能代替确认。运行中先查状态和日志，避免重复提交。Windows 跨轮次长任务（批量生成、放大）直接跑 CLI `h3av project run <项目>` 或 `h3av run --project <项目>`：非交互环境（agent/管道/无 TTY）CLI 默认自动以系统级独立进程后台运行并立即返回（显式 `--detach` 可强制，`--wait` 强制前台），日志 `run.log`、pid `run.pid`，不依赖工具是否支持后台任务；禁止用会话绑定的 `run_in_background` 承载长任务。下一轮读 `run.pid` / `run.log` / 输出目录续看。

**图片权限**　所有生图、重绘和分镜预演只走本机 ComfyUI 或本机 Tela 的已支持路线。禁止在线生图、宿主自带云生图工具、远程 API、代理转发及云端回退。本地不可用就保留提示词和待执行状态，不上传素材。默认由用户查看本地图并反馈；AI 不打开、预览、反推或识别图片，也不委派其他模型看图。**例外：用户为本工程提供的参考素材在建立参考权责/首帧前，主窗口须核对实际可见内容、人物数量、画幅和干扰元素，作为设计输入核验；仅限这些已提供素材，不得扩展到生成结果、无关图片或反向猜提示词。** 其他图片仅用户明确要求 AI 查看时，主窗口按指定图片和目的读取。提供路径、授权生成、要求自检或授权一次读图均不代表授权其他读图。脚本本地校验格式、哈希、拼版和授权生成的素材输入照常执行。提示词独立审核始终只读文字。

首次使用或旧版用户收到私人库未初始化提示时，用 `private init` 补建空库并告知一次可保存经验。按 `private status` 的授权范围读取。遇到可复用经验可建议保存，用户明确同意后才写入。私人库不可用时继续创作。

## 选择业务

按交付终点查 [路线表](AGENT_ROUTE_GUIDE.md)。模糊输入由 `skills/intent-router/SKILL.md` 分流。视频工程以 `agent_head.director` 指示的导演为主，阅读其完整执行卡。先试演全片，重要段落比较持续观看、场面调度与剪辑的实际得失，再分镜分段。专业参考用于解决具体问题，尊重用户锁定与原始素材权威。

原创与翻拍共用统一专业分镜线稿时查 [storyboard-lineart](skills/storyboard-lineart/SKILL.md)：原创依导演 Shot Timeline 画线稿，翻拍先抽真实视频帧再转线稿，默认 960×540；普通分镜审阅默认以线稿为正式产物，全部计划 Shot 按 `<shot_id>` 登记为 `storyboard_lineart` 后运行 `h3av image --project P preview --source lineart --execute` 自动拼版、机器检查、登记 `task/storyboard-preview.json` 并生成只读画布，不等待人工确认、不调用 Qwen 写实静帧。真实静帧/动作时刻/关键帧按需走 `preview --source still --execute`；正式线稿同时按 Shot 绑定到 H3 `camera_composition` 镜头/站位软参考，只约束机位/构图/站位，不成为身份/画风权威，也不作为首尾帧。

## 阶段恢复与执行

日常推进统一用 `task advance P [--until STAGE] [--file 设计输入.json] --json`：提交创作输入后，CLI 自动完成设计事务、确定性派生、阶段检查和上下文准备，直到遇到需要创作设计、提示词编写、来源阅读、独立审核、依赖处理或用户授权的节点才停止。停止结果里的 `task` 直接给出当前目标、所需产物、必要来源上下文、问题与下一步命令，先读 `task`，不需要再额外执行一次 `task next`。只读恢复或补读长文时再用 `task next P --json --brief` 与 `section_queries`。按 `stop_reason` 补足创作、来源或独立审核，不为每份 JSON 新写生成脚本。返修与预检见 [批量设计与阶段推进](USAGE.md#批量设计与阶段推进)。

- 新视频工程示例 `project create P --template dance --scope prompts`。按目标替换路线与范围。短剧的音频合同校验、方向、时长与制作预览已由推进流程自动附带在 `audio_direction.auto`；`generate` 短剧与舞蹈/MV（全片视觉分镜默认 required）在 build/preflight 且已有 `project.json` 时会自动准备分镜静帧文本包与只读预览计划（`storyboard.auto`，不启动图片生成）。决策成立后能力发现刷新、配置生成也由推进自动完成；只在需要绑定、生成候选、单独诊断或处理缺口时调用底层命令。
- 读 `task.stage_context` 原文，用 `continue_command` 续完核心资料；先读适用的 `focus_sources`，再按需读取 `reference_materials`。用 `reading page --project P --stage design --path PATH --text --max-lines 60` 按游标续读。`reading open --project P --stage design` 登记来源。指纹、摘要、截断输出均不能证明读懂并应用。
- 写入前确认当前 `task` 所需的合同字段；确需核对字段或单独诊断时用 `inspect --project P --contracts`、`check --project P --stage STAGE`、`compile --project P`。创作意图由主窗口决定，先用 `capability render-plan --project P` 确认画幅、参考和窗口取舍。日常推进仍用 `task advance` 自动检查，按 `task` / `repair_context` 修复来源；BLOCKED 或 NOT_RUN 停在当前阶段。
- 舞蹈与短剧 G1 由主窗口核对设计与事实；G2 分批和 G3 全片交宿主原生独立子代理或独立会话，由独立 AI 艺术总监评审完整创作链（创意、剧本/编舞、人物、表演、导演、分镜、动作、剪辑、声音、H3 提示词），不只审最后一段提示词，不检查 JSON/哈希/Schema/CLI 等机器合同字段。按 [审核合同](REVIEW_POLICY.md) 与 [艺术总监评审标准](core/quality/art-director-review.md) 执行；缺独立能力记 NOT_RUN，独立性无法验证记 UNVERIFIED，均不放行；正常生产链禁止启动外部 AI CLI。其他路线依各自交付合同。
- 构建与恢复用 `project prepare P --plan` 查看计划。静态执行检查用 `run --project P --preflight-only`。短剧 generate 与舞蹈/MV 先完成[本地分镜预演并自动登记](IMAGE_GEN.md)（覆盖全部计划镜头/动作时刻；不设固定镜数；不等待人工确认，用户可随时查看）。仅在用户授权视频生成后进入 `project run P`。技术通过与艺术验收分别报告。

安装与维护见 [运行手册](SKILL_OPERATIONS.md)，操作示例见 [使用教程](USAGE.md)。
