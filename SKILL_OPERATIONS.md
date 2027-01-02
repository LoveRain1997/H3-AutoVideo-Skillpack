# H3 运行与配置手册

> **定位：CLI 维护与排障手册。** 创作 AI 日常只使用 `python scripts/h3av.py task advance P --json`（并按需使用 `inspect --project P`、`knowledge context`、`knowledge search`），由 `task advance` 自动完成能力发现与刷新、决策核对、派生合同同步、哈希绑定与工程编译。创作 AI **无需**手工依次执行底层 `capability discover`、`capability resolve`、`decisions-check`、`sync`，也无需手工刷新哈希或同步派生合同。本文中的底层子命令只供维护、单独诊断或排障使用；入口和阅读版本以根 `SKILL.md` 为准。

按操作定位章节。

## 用户环境门（跨 Agent，普通 Skill 独立可用）

**任何宿主**（标准 Agent Skill / Codex / Claude Code 等）首次调用本 Skill 时，先跑一次：

```bash
python scripts/h3av.py status || python scripts/h3av.py init
```

`init` 是一次性、幂等的：只在用户目录（`~/.h3-autovideo` 或 `H3AV_HOME`）登记安装状态、生效 Skill 来源、个人知识权限；**init 本身不扫描磁盘、不导入项目、不下载模型、不改官方仓库**。已初始化时 `status` 返回 0，不再重复向导；没有 Hook 的宿主在下次 Skill 被调用时检查版本，不会后台访问 GitHub。安装与下载的确认门见根 `SKILL.md` 和 `AGENT_ROUTE_GUIDE.md` 触发条件。

**环境检查完成 ≠ 创作任务已明确。** 环境门通过后紧跟 `skills/intent-router/references/routing-and-interaction.md` §意图引导——主动帮用户明确要做什么，而不是只汇报"环境就绪，请给任务"。当用户已在首次消息里给出足够意图信号时，直接进入路由判定与创作；信号不足就引导，不抛固定问卷（只问本次真正缺的关键项）。参考环节（非机械固定阶段，已明确的信息直接继承、不重复询问）：

`环境门检查 → 根 Skill 加载 → 用户意图引导 → 需求分析 → 必要信息补齐（仅高价值歧义） → 工作流路由 → 素材确认 → 执行`

环境报告（INITIALIZED / 版本 / 路径 / Skill 状态）是**附带的检查结果**，不是交互终点，也不单独占用一轮回复。

**诊断与安装**：`h3av.py doctor`（未初始化返回 0，状态 `NEEDS_INIT`；`--capability <能力>`、`--all`、`--json`、`--fix`、`--strict` 按需）；`h3av.py setup --capability <能力> [--network cn] [--apply]` 负责能力安装路由（复用现有安装器，缺自动实现的给人工步骤）；`h3av.py install --target <skills 目录>` 是通用宿主安装。`--fix` 只补目录与初始化，**不会**重新计算清单；manifest 指纹不符说明文件被改，安全做法是重装或从可信发行包恢复。

**版本与升级**：包版本唯一权威是仓库根的 `VERSION.json`（`package_version`，SemVer）；`h3av.py manifest` 把它同步进 `PACKAGE_MANIFEST.json`，`h3av.py doctor` 校验两者一致。用户问"什么版本/怎么升级"时跑 `python scripts/h3av.py version`（或 `--version`），它给出仓库地址、更新与宿主副本核对步骤；只查新版不改动文件用 `h3av.py update --check`（只读、24h 缓存、离线不阻塞）。**Python / 核心 / Tela 的支持范围以 `python scripts/h3av.py compat` 的输出为准（`--json` 给 Agent），不要凭记忆报版本号。不要手改清单里的 version。**

## 人类入口：一键启动 + CLI

0.21.0 起移除桌面工程台（tkinter）。本包只保留两个人类入口：

1. **一键启动**：`一键启动.bat` 是 `templates/start_gen.ps1` 的薄包装器（原样转发 `%*`），而 `start_gen.ps1` 是共享 Runner / 公共 CLI 的稳定包装器，不是第二套生产逻辑。四种模式明确分离：
   - **仅启动服务** `--serve-only`（别名 `--service-only` / `--no-generate`）：启动已锁定引擎服务（ComfyUI 或 server 通道的 `tela serve`）并驻留，写 `server.pid` 后退出，**不提交任何生成任务**（Tela `transport=cli` 无常驻服务，打印说明并退出 0）；
   - **提交 / 继续生成**：默认或 `--submit` / `--resume`（断点续跑：已完成有效段自动跳过，未完成/失败段继续，自动注入 `--retry-failed`）；加 `--regenerate` 强制重跑所选段（传真实 Runner 旗标 `--force-rerun`，可配合 `--segments`）；
   - **停止受管进程** `--stop`：按 `run.pid` / `server.pid` 终止进程树并清理 pid 文件，不启动服务、不提交生成；
   - **仅预览配置** `--preview`：只读预览工程方案，不起服务、不生成。
   端口回退与本次窗口参数只对当次启动与 Runner 生效，不改写 `execution-policy.json` / `project.json`。
2. **CLI**：`python scripts/h3av.py ...` 或 `python launcher/entry.py ...`。CLI 是执行入口，一键启动不复制 Runner 生产逻辑。

工程不放进 Skillpack 本体：新建时用保存位置（默认 `$H3AV_PROJECTS_HOME` 或 `~/H3Projects`）+ 工程名称 + 类型（舞蹈/短剧）确定工程；引擎由 AI 依据官方能力事实与创作需求选定（用户显式指定/锁定优先；仅当能力取舍涉及硬件、成本或大体积下载授权时才与用户确认），不把「ComfyUI 还是 Tela」作为常规问题抛给用户。所有入口都只调 `project create`：`project add` 只登记、`project restore` 原样还原，三者都不重新路由已有 `engine`。创建时写入 `engine_lock`，此后 **项目级锁定，不得中途切换**；要换引擎只能新建项目、重做能力分析与导演设计。同一入口也支持无人值守调用（AI 直接用，不弹窗）：

```bash
python scripts/h3av.py project create D:/H3Projects/demo --template dance --scope generate --engine comfyui
python scripts/h3av.py project create D:/H3Projects/demo --template dance --scope generate --engine tela
python scripts/h3av.py project run D:/H3Projects/demo            # 构建 + 生成
python scripts/h3av.py project run D:/H3Projects/demo --dry-run --build-only
```

仅创作时 `--scope design_only/prompts` 不探测引擎；`--engine auto` 可暂不选择。执行工程使用 `--scope build/generate`，按用户明确选择或 AI 依据能力事实完成的能力路由锁定引擎。确需显式指定首次锁定时，可用 `project engine confirm P --engine comfyui` 或 `--engine tela`；已有明确选择只允许确认原引擎，refresh 不得重新选择。执行使用 engine-lock/v2；旧锁不能自动迁移或在 Runner 临时放行。实际能力和锁以当前 CLI 输出为准，静态配置或锁确认不等于生成授权。旧工程升级详见 USAGE.md。

`tools/build_launcher_exe.py` 可用 PyInstaller 打成 **纯 CLI** exe 启动壳（不内嵌 CLI/Runner，仍从仓库读）。冻结后 **EXE 不是 Python 解释器**：它解析仓库根与真实 Python（`H3AV_PYTHON` > 当前控制 Python / PATH（工程 .venv 只用于生成层）），再委派 `python scripts/h3av.py …`；因此运行机需要 Python 3.9+。`__runtime` 打印它找到的根与解释器；打包后必须真实跑 `__runtime`、`--version`、`project list --json` 三项自检，再谈“能双击”。不能把 `sys.executable` 当 python 去启动 `h3av.py` / 共享 `templates/build.py` / `runner/run_all.py`。

两个策略开关对应 CLI 的同一套接口（不需要 `--force`）：`reference_assist.enabled`（工程级）、`shot_execution.mode`（工程默认 + Job 级，**只在 ComfyUI 工程可用**）。参考解析产物用 `python scripts/h3av.py project resolution <工程>` 读取，CLI 只显示、不重新解析。

工程级引擎视图与参数 Target 层是两件事。`engine-views.json` 记录 `active_engine`、两份视图路径与创作源/投影指纹。**视图可以派生校验，active_engine 不能中途切换**：已撤销 `switch` 入口；要换引擎请新建项目。

```bash
python scripts/h3av.py project engine list <工程>
python scripts/h3av.py project engine validate <工程> --engine tela
python scripts/h3av.py project engine derive <工程> --to tela      # 只派生对照视图，不改 active
python scripts/h3av.py project engine refresh <工程>               # 只报告；已锁定不回写引擎
```

`derive` 只派生并校验目标视图，不改 active、不改剧本/分镜/提示词；不存在切换当前工程引擎的命令。`project run` 只按 `project.json.engine` 选配置，并拒绝与它不一致的 `--engine`。创作源变了，旧视图是 `stale`，拒绝继续生成；Tela→ComfyUI 只能走已登记的 ComfyUI 工作流模板，不把 Tela 单节点 JSON 逆向成节点图。实际执行前必须有明确且已确认的引擎锁。

`project engine refresh` 先展示原引擎、推荐引擎和四门明细；默认只报告，用户确认后才带 `--yes` 写配置，取消不改任何文件。CLI 不复制能力判断，也不在后台自动换引擎。

工程素材库（`asset-manifest/v1`，清单 `assets/manifest.json`）：

```bash
python scripts/h3av.py assets add <工程> --file D:/refs/person.png --kind reference_image
python scripts/h3av.py assets add <工程> --url https://example.com/ref.png
python scripts/h3av.py assets list <工程>
python scripts/h3av.py assets remove <工程> --id img_001
```

素材按 SHA256 + kind 去重，ID 稳定（`img_/vid_/aud_/msk_/doc_`）。URL 只允许 http/https，拒绝 localhost、私网、链路本地、带账号密码的地址；每跳重定向重新校验。模型权重不进素材库。`remove` 默认只撤销登记，`--delete-file` 才删实体文件。

工程备份（`h3av-project-backup/v1`）：

```bash
python scripts/h3av.py project backup <工程>
python scripts/h3av.py project inspect <zip>
python scripts/h3av.py project restore <zip> --to <新目录>
```

备份包含创作源、提示词、素材、配置、引擎视图、参考解析、runs 与成片，排除虚拟环境、引擎目录和模型权重（只记录依赖）。生成任务处于 `queued/running/pause_requested/stop_requested/stopping` 时拒绝生成“完整”备份，除非显式 `--allow-running`。还原只写新目录，校验清单、大小、SHA256，拒绝路径穿越与符号链接；还原后重新登记工程。

工程任务生命周期（`task-state/v1` + `task-control/v1`，状态在 `runs/<task_id>/task-state.json`，控制在同目录 `control.json`）：

```bash
python scripts/h3av.py task start <工程>
python scripts/h3av.py task list <工程>
python scripts/h3av.py task status <工程> --id <task_id>
python scripts/h3av.py task pause <工程> --id <task_id>
python scripts/h3av.py task resume <工程> --id <task_id>
python scripts/h3av.py task stop <工程> --id <task_id>
python scripts/h3av.py task rerun <工程>
python scripts/h3av.py task rerun <工程> --segments 1,5
python scripts/h3av.py task rerun <工程> --from 3 --to 7
```

`task start` 派生后台 worker 调 `project run`，默认给 Runner 加 `--silent`；同一工程只允许一个未结束任务。`pause`/`stop` 写控制文件，Runner 在**当前段完成后**停在段边界，不是挂起进程；`stop` 超过宽限期才终止进程树。日志在 `runs/<task_id>/task.log`，状态机是 `queued → running → paused → running → completed/failed/cancelled`。

`task rerun` 是用户级重跑入口：不带段范围会归档旧产物、`run.log`、`.run_state.json` 后构建+生成全片；`--segments 1,5` 只重跑指定段；`--from 3 --to 7` 只重跑第 3 到第 7 段并保留其他段；`--purge` 整片重跑时直接删除；`--dry-run` 只报告计划。`3` / `S3` / `S03` 都归一成 `S03`。底层 `task reset` 保留给“只清跑、暂不启动”的场景。

## 仓库根解析协议（SKILLPACK_ROOT）

用 `install --target` 以标准卡片安装的根和子 Skill 各有 `SKILL.md` 与 `SKILLPACK_ROOT` 标记，子 Skill 自带 references 副本方便宿主打开；完整原文、schemas、tools、runner 仍以源仓库为权威。解析顺序固定：

1. **本会话工作区**若就是源仓库（存在 `AGENT_START_HERE.md` + `runner/run_all.py`）→ 直接用工作区根，不需标记文件。
2. 否则读取当前 Skill 同目录的 `SKILLPACK_ROOT`，旧副本回查根 Skill 标记，得到仓库根 `ROOT`。安装冲突不会自动覆盖，先比较、备份旧副本到 skills 目录外再显式重装。
3. 所有相对引用按 `ROOT/<path>` 解析，例如 `ROOT/references/source-library/...`、`ROOT/tools/final_format.py`、`ROOT/skills/<name>/SKILL.md`。
4. 标记文件缺失或路径失效 → 明确告知用户"知识库不可达，请重新运行安装脚本或提供仓库路径"，**不得凭记忆补写知识内容**。

**核心分工**：AI 负责理解与生成；执行引擎（ComfyUI 或 Tela）负责执行；Runner 负责可靠调用与取回结果。ComfyUI 路线使用用户提供或包内底料派生的实际 API 图；Tela 路线下用包内单节点参数模板（`templates/tela/`）。两条路线本包都不实现执行引擎、不独立运行工作流。

## 读法：按当前任务打开对应文件；完整范围由知识协议定义

下表是**导航索引**：一行一行往下走，只打开当前任务真正需要的那一行（该行内部还有细则时再往下钻）。表格右列是权威出处——规则以那里为准。

**按任务打开不等于只读片段。** 本创作单元必需物料仍需完整覆盖；专业 Skill 取核心与完整适用原文；完整、定向、抽样、截断续读与证据记录的边界见 `references/agent-knowledge-use-protocol.md`。不要通读整个仓库或全部业务 Skill。

| 当前要做什么 | 打开（按顺序） | 权威出处 |
|---|---|---|
| 判定任务类型（必做第一步） | `skills/intent-router/SKILL.md` | 判定表 + 执行引擎判定表 |
| 要回答“为什么这样拍 / 走位 / 表演 / 不越轴 / 剪辑与声音” | `references/film-directing-knowledge/README.md` → `DIRECTING.md` / `GLOSSARY.md` / `BLOCKING.md` / `ACTING.md` / `CAMERA-EDIT-SOUND.md` / `DANCE-SPACE.md` / `ASSET-STATES.md` / `COMBAT-CHOREOGRAPHY.md` / `VFX-DIRECTING.md`；风格参考 `references/style-packs/` | 判断层：写进业务线现有 Schema，不新增 JSON、不新增 Gate、不产出提示词正文 |
| 只有一句话/人物/世界观/片段，或要原创小说/剧本/互动故事 | `skills/story-developer/SKILL.md` + `references/creator-interview-protocol.md` | 先故事后媒介；不写 project.json、不列 Job、不判引擎 |
| 开工前的结构参数、用户输入预检、工作流条件门 | `USER_INPUT_GUIDE.md`（§0.3 故事、§0.5 工作流、§0.6 引擎文案） | 各节 |
| 私人库首次使用、相关创作知识或可复用经验 | `PRIVATE_LAYER.md` | 自动补建空库；读取按授权；有价值时主动建议保存，明确同意才写入；永不进本仓库 |
| 只做设计不出片（编舞 / 镜头 / 反推 / 提示词） | 根 `SKILL.md` → 命中路线核心及适用原文 | 各路线小节 |
| 真正出片（要跑生成任务） | 根 `SKILL.md` 与 `task advance`（`task next` 只读查询）；创作职责链见 [FIXED_PIPELINE.md](FIXED_PIPELINE.md#执行顺序) | 实际阶段合同及执行授权 |
| 人类入口与运行参数（一键启动菜单、`run_all.py` 旗标、段间休息、官方超分） | 本文件「人类入口：一键启动 + CLI」节 + `USAGE.md` | CLI 是唯一执行入口 |
| 交付物合同、目录结构、文件命名 | `core/quality/route-units.json` + `core/quality/deliverables.md` + `PROJECT_SCAFFOLD.md` | 机器产物合同 / 阅读说明 / 工程结构 |
| 知识引用与溯源（读取策略、三层证据、trace 字段、降级） | `references/agent-knowledge-use-protocol.md` + 根 `SKILL.md` 的阶段阅读 | 协议 / 铁律 |
| 环境缺失（没装 ComfyUI、缺插件、缺模型、缺 Tela） | `COMFYUI_SETUP_GUIDE.md` / `TELA_SETUP_GUIDE.md` | 安装引导 |
| 遇错（命令没跑起来 ≠ 脚本报错） | `TROUBLESHOOTING.md` | 现象 / 根因 / 对策 |
| 段间连续性（先判断继承什么，再选技术） | `references/generation-continuity-policy.md` | 非硬切场景即使换机位也要判断身体状态；普通参考 / `runtime_refs` 显式截帧 / 多关键帧 / AddGuide / 窗口化不能互相冒充 |
| 模型路线与 AI 选模（Job 级） | `references/model-selection-policy.md` + `references/model-profiles/catalog.json` | Engine Lock ≠ Model Lock；按 Job 选 Profile、Adapter、采样；脚本只验证可行性 |
| 导演要功能能力 / 换实现不改导演文件 | `core/abstraction/README.md` + `references/capability-abstraction/director-interface.md` | DICI：导演只写 `capability-requests.json`；日常由 `task advance` 自动驱动已登记实现解析（`h3av capability resolve` 仅作单独诊断）；硬要求未满足即 `hard_blocked`，不静默降级 |
| 参考增强 / 段级参考继承 / 一镜到底 | `skills/reference-mapper/references/authority-and-asset-states.md` §1.2 + `skills/python-script-generator/references/build-config.md` | `reference_assist` 开关 + `reference-map.json` 的 `per_segment`（默认继承上一段，唯一继承权威；`runtime_refs` 显式截帧）+ `shot_execution.mode`（工程默认 + Job 级覆盖）+ `assets[].crop`（导演指定区域，脚本不猜） |
| 引擎到底能不能做到某种连续性 / 参数落在哪里 | `references/engine-capability-contract.md` | 五个连续性能力标识 + 四层参数账本；能力事实只从真实工作流算 |
| 参数有哪些 / 装了哪些模型 / 怎么改工程配置 | `references/parameter-catalog.md` | 动态参数描述 + 模型清单 + `h3av.py` 的 project / config / models / params 命令 |
| 短剧导演规划（Scene → Shot → Job） | `skills/drama-director/SKILL.md` | 导演规划层 |
| 参考视频反推 / 动作迁移 | `skills/video-reverse/SKILL.md` | 反推协议 |
| 舞蹈问题定位 | `DANCE_PROMPT_COMPLIANCE_AUDIT.md` | 按节拍、动作与视点排查 |
| 按需独立文字审核 | `core/quality/review-protocol.md` | 当前覆盖与增量复审 |
| Galgame | `GALGAME_MODE.md` + `skills/galgame-director/SKILL.md` + `skills/galgame-runtime/SKILL.md` | 模式说明 |
| 图片生成（补图 / 正式首尾帧与关键帧 / 多格导演分镜 / 动作分解宫格） | `IMAGE_GEN.md` | 统一走本地通用资产链路；没有预览工程与用户确认阶段 |
| 知识库版本变更 | Git 提交历史 | 变更记录 |

## 两种执行引擎（视频，二选一）

| | ComfyUI | Tela |
|---|---|---|
| 是什么 | 节点式生成平台，用户自带 API 工作流 | MiniMax-H3 的原生推理引擎，一个可执行文件 |
| 工作流 | 用户提供，AI 分析后写映射 | 不需要；用包内模板 `templates/tela/` |
| 规则 | `skills/workflow-adapter`、`skills/python-script-generator/references/workflow-to-api.md` | `skills/python-script-generator/references/tela-engine.md` |
| 安装引导 | `COMFYUI_SETUP_GUIDE.md` | `TELA_SETUP_GUIDE.md` |

怎么选：用户显式指定优先（含“用我自带的工作流”）；没说时按本机四道能力门（全过选 Tela，否则 ComfyUI）；两种都不可用就停下说明限制。判定表在 `skills/intent-router/SKILL.md`。`python scripts/h3av.py project create`（内部转发 `tools/project_cli.py`）把选中的引擎、来源与理由写进 `task/build-config.json`（`engine` + `engine_route`）；不生成 `NEXT_STEPS.md`，后续步骤由 `h3av task advance` 给出。段计划、提示词与参考图权责在两种引擎下相同，构建与 Runner 由 Skillpack 共享脚本直接执行。

纯设计可暂不选引擎；进入执行前确认并写入 `engine_lock`，已有选择此后不按本机安装情况重新选择。路由规则（四道能力门、显式 Tela 不可用即失败且不静默换引擎、不做自动回退、旧工程缺 `engine` 的处理、Tela 迁移判级）由 `tools/engine_capability.py` 执行；人读版见 `README.md`，Agent 判定表见 `skills/intent-router/SKILL.md`。

**四层策略不要混用**（混用就会出现「文档说默认 Tela、代码默认 CF、某工程却已退役」三种口径）：

| 层 | 权威文件 | 回答什么 |
|---|---|---|
| 新工程默认路由 | `tools/engine_capability.py::decide()` + `templates/build.py::resolve_engine_route()` | 新建工程默认选哪个引擎（Capability-aware Tela-first；能力不足落 ComfyUI） |
| 工程引擎策略 | 工程根 `engine-policy.json` | 这个工程现在允许哪些引擎执行（`parallel / converge / retired`） |
| 退役证据 | `task/engine-retirement/evidence-*.json` | 这个工程有没有资格进入 `retired` |
| 单次执行许可 | `engine_retire_gate.enforce()` | 这一次 build/run 能不能起这个引擎 |

`engine-policy.json` 缺失时怎么解读、已 `retired` 的工程还能不能起某个引擎，见 `core/quality/engine-retirement.md`。

引导视频槽位、硬件门禁、窗口参数的两条通道、ComfyUI 参考视频槽位等引擎事实以 `skills/python-script-generator/references/tela-engine.md` 为准，参数吸收库见同目录 `reference-workflows.json`；判断“引擎到底能不能做到”先读 `references/engine-capability-contract.md`，换引擎前用 `h3av capability context --project P` 核对工程实际情况（不再依赖 `workflow-capability.md`）。

## 升级与能力回归（换版本 / 改模板 / 改 Runner 后必做）

按 `skills/python-script-generator/references/engine-upgrade-runbook.md` 走；矩阵工具是 `python tools/engine_smoke_matrix.py`（不加 `--run` 只做静态审计）。

## 用户输入易用性（强制）

生成 `project.json`、提示词或执行脚本前必须完成用户输入预检（完整规则见 `USER_INPUT_GUIDE.md`，静态选项见 `config/user-input-options.json`）：

- 设置分四类：AI 自动确定 / 工作流固定 / 需要用户选择 / 可选高级设置。
- 任何需要用户选择的字段必须提供通俗选项、明确推荐、默认值和选择影响，**禁止裸问技术参数**；比例与分辨率先按发布用途提出推荐，再从本次工作流实际可用值中生成选项，用户不直接猜像素。
- 工作流固定或不支持的参数显示为固定/不可用，不得列为可选，也不得静默忽略用户选择；舞蹈模式与短剧模式必须分别使用对应的输入选项。
- 所有建议值必须标识来源（包内默认 / 工作流允许值 / 素材推断 / 创作建议），不得把建议冒充实际支持；用户可回复「按推荐」或「全部自动」接受建议，AI 不得重复询问已经明确或已自动确定的字段。
- 输出执行配置前必须展示设置摘要，并校验比例、尺寸、FPS、时长、参考图槽位、音频能力彼此一致。

## 共享骨架（两意图共用）

- `runner/run_all.py`：单文件 Runner，同时服务 ComfyUI 与 Tela 两条通道。
- `skills/cf-workflow-analyzer` / `skills/workflow-adapter`：分析用户导出的 API 工作流（界面格式先纠正），沿连线验证输入/输出/参数，写映射；确认不了就留空报错，不编造。
- 产物合同以 `core/quality/route-units.json` 为机器权威，`core/quality/deliverables.md` 仅作职责说明；不再保留平行的 `EXPECTED_OUTPUT.md` 交付合同。
- `TERMINOLOGY.md`：文案用词的唯一权威（IR、编译、合同、静态检查、门禁、回执、来源凭证、准入、能力解析等）；新写或改写的文档先对照它。
- `DANCE_PROMPT_COMPLIANCE_AUDIT.md` 供舞蹈镜头返修时查阅。
- `skills/video-reverse/SKILL.md`：动作迁移反推强制协议；参考视频复刻或换人必须先反推再写提示词，禁止凭空创作动作。
- `skills/drama-director/SKILL.md`：短剧导演规划层（AI 原生导演）；计划写完后直接读用，设计和提示词按阶段校验。每个短剧 Job 对应一个 Shot，长镜可跨 Job。
- `USER_INPUT_GUIDE.md` + `schemas/` + `config/` + `examples/`：用户向导、合同与可运行样例；`tools/`：内置 workflow-tools 与 audio-lyric-splitter（歌词可有可无）。
- `--check` 在终端打印输出配置摘要（比例/清晰度/最终宽高/帧率），不写管理文档；完整能力事实走 `h3av capability context --project P`，供用户核对。

## 硬边界

- **公共脚本只在 Skillpack 维护**：构建和运行由 `h3av build` / `h3av run` 调用 Skillpack 内的公共构建与 Runner 模块；项目目录不复制构建脚本或 Runner 副本。AI 读取用户工作流并把 API 图作为项目产物存进项目目录，`task/build-config.json` 引用它。
- **一段一 API**：`scenes[].video_workflow` / `scenes[].video_map` 可覆盖顶层默认，允许单图段/双图段/参考视频段/不同 LoRA 开关段各用各的工作流；换 API 必须重写该段映射，指纹按段计算。分析 API 时必须输出 bool 开关意图与 LoRA 分类（未修改的 Provider 默认加速/兼容 LoRA 自动保留、不逐次询问；创作型/未知 LoRA 按完整导演设计后记录的 `task/lora_decision.json` 保留或关闭，不要求用户逐项审批），规则见 `skills/python-script-generator/references/per-segment-api.md` 与 `LORA_DECISION.md`。
- **任务资料不进仓库，skill 只吸收写作经验**：临时脚本、补丁、验证脚本、诊断报告，以及用户的原始剧本、台词、字幕，一律放会话工作区；仓库内只放有测试、有文档接入、已登记 `PACKAGE_MANIFEST.json` 的正式文件；提交前逐项核对 `git status`，按显式路径添加。
- **Tela 长视频**：15 秒不是 Tela 的导演上限。`windowed_long_video` 的窗口计划由构建期计算，AI 不手填；提示词用 ` || ` 一窗一块，块数等于窗口数。显存预算只决定用哪套工作流 / 权重档，永远不作为切窗、缩时长、降分辨率的理由。细则见 `skills/python-script-generator/references/tela-engine.md` §9/§11 与 `TROUBLESHOOTING.md` §28–30。

## 用户确认门（强制）

素材与路径确认、创作成果确认、执行配置授权、当前 API 告知与停止收尾以 [USER_INPUT_GUIDE.md §8](USER_INPUT_GUIDE.md#8-生成前确认门单一权威) 为单一权威，本节不重复规则。运维入口见「人类入口：一键启动 + CLI」（含 `--stop`）与 [FIXED_PIPELINE.md](FIXED_PIPELINE.md#执行顺序)。

### 执行环境单一权威

`tools/runtime_paths.py` 统一控制层解释器定位与生成环境准备。合同、构建、后台 Worker 使用控制 Python；`H3AV_PYTHON` 可由用户明确指定。生成环境默认是项目隔离 `.venv`，显式 `H3AV_PYTHON` 则由用户自行管理，Skill 不自动安装到该解释器。纯创作、`check`、`run --preflight-only` 不安装；预检仅在已验证实际生成环境时报告 PASS。正式 `run` 在合同通过后准备并验证实际解释器；一键启动先走相同的 `run --prepare-only`（不提交模型）。Runner 复核同一生成环境，不自行安装、不信任旧 `H3AV_BOOTSTRAP_DONE`。环境缺失是 NOT_RUN，不是创作错误。
