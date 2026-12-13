---
name: h3-autovideo-skillpack
description: 统一创作 Skillpack（故事开发 + 舞蹈 MV + 短剧视频 + 动作迁移 + Galgame 视觉小说，AI 自动判断意图）。故事开发把一句话/人物/世界观发展为小说、短剧剧本或互动故事方案，不写镜头与提示词；视频模式由用户提供素材；执行引擎二选一——ComfyUI（用户自带 API 工作流，AI 分析/设计/映射）或 Tela（包内单节点参数模板，Runner 直连引擎）；引擎锁定不等于模型锁定：AI 按 Job 在 Ref2VA / FL2VA / pi-H3 等模型路线间选择，决定 checkpoint、Adapter、LoRA 与采样，再由脚本验证本机可行性；单文件 Runner 调用 HTTP API 产成分段与合成视频；动作迁移把源视频动作反推为可执行 H3 计划；Galgame 使用独立零依赖 Python 标准库启动器 + 浏览器原生 UI，可选 ComfyUI 后台图片预生成。不出图像分镜（短剧必出文字版导演镜头设计）、不实现执行引擎、不硬编码节点 ID。
---

# H3 AutoVideo Skillpack（故事开发 + 舞蹈 + 短剧 + Galgame 统一包）

> 三条边界（2026-12-11 修订）：创作阶段 AI 自主分析、导入知识、构思与写作，脚本不参与创意与艺术判断；每个规定的阶段交付边界必须经唯一公开入口 `python scripts/h3av.py`（inspect / check / build / run）做确定性合同检查——**没通过不得宣布阶段完成，也不得进入依赖阶段**；`gate.py`、`final_format.py`、`verify_task_scaffold.py`、`check_deliverables.py` 是内部模块，AI 不直接调用。评审只跑一轮建议，不阻断（见仓库根 `REVIEW_POLICY.md`）。

> **主窗口写作（全业务线统一，权威源 `core/quality/director-sovereignty.md`）：提示词由主窗口的同一创作主体亲自写完，禁止 fan-out 子代理分批代写。可以委派渲染、校验与独立审计，但不得委派提示词写作。** 上下文/Token/吞吐限制不能成为外包写作或降规格的理由；装不下就缩小本轮写作范围、下一轮在主窗口继续，不把段落丢给代理。设计完整 → 自己写的样板合格 → 才继续逐批写；G1 写作前检查、G2 每批独立审计、G3 全片一致性，审计问题回主窗口修复。各业务线只引用权威源，不复制正文。

> **最高质量原则：提示词 AI 级自检是硬交付，不是建议。** 任何 H3 提示词在标 FINAL、交付或进入 build/run 前，必须完成 G1/G2/G3，并把回执写入 `task/prompt-audit.md`；G1/G2/G3 未执行、部分执行、无法验证或用户明确跳过，必须写 `NOT_RUN` / `PARTIAL` / `UNVERIFIED` / `WAIVED`，不得写 `PASS`。`DANCE_PROMPT_COMPLIANCE_AUDIT.md` 的 10 项只是结构自检，不能替代 G1/G2/G3。方法见 `core/quality/prompt-self-audit.md`。

> **批次规划（同一权威源 §3）：剧情单元是一级对象，Job 数量不是固定分组标准；批次只决定主窗口分几次写，不决定交给谁写。** 以剧情完整性定边界、复杂度定粒度、可用上下文作硬上限（单批默认 ≤5 Job、输入 ≤65% 预算）；达到上限时在完整 Beat / Shot / Job 边界拆分并建立状态交接，不删减表演与动作细节。

> **AI 必读入口：`AGENT_START_HERE.md`。** 任何任务先读它，再由 `skills/intent-router/SKILL.md` 分流到对应任务路线（G0–G8 仅适用于舞蹈创作）。**本文件只是能力与边界的索引，各专题正文只存在于对应文件里，本文件不重复抄写。** 违反首读顺序 = 本次任务不合格。

> **电影导演知识层（判断层，不是第二套流程）：`references/film-directing-knowledge/README.md`。** 当任务需要回答“为什么这样拍、走位怎么设计、表演怎么落地、多人对话怎么不越轴、剪辑/声音为什么在此处发生”时，先读该层的 `DIRECTING.md`（P0A/P1 全片判断）、`GLOSSARY.md`（术语）、`BLOCKING.md` / `ACTING.md` / `CAMERA-EDIT-SOUND.md` / `DANCE-SPACE.md`（P3/P4 设计）、`ASSET-STATES.md`（P2 资产版本），再把判断写进现有 `drama-plan.json` / `dance-composition.json` / `storyboard.json`，最后编译 H3 提示词。它不新增 JSON、不新增 Gate、不产出提示词正文，也不得覆盖业务线导演与现有 Schema 的权威。

## 用户环境门（跨 Agent，普通 Skill 独立可用）

**任何宿主**（普通 Agent Skill / DSH / Codex / Claude Code）首次调用本 Skill 时，先跑一次：

```bash
python scripts/h3av.py status || python scripts/h3av.py init
```

`init` 是一次性、幂等的：只在用户目录（`~/.h3-autovideo` 或 `H3AV_HOME`）登记安装状态、生效 Skill 来源、个人知识权限；**init 本身不扫描磁盘、不导入项目、不下载模型、不改官方仓库**。官方底模缺失由 `python tools/setup_tela.py plan` 只读列缺，用户确认后 `apply --plan <plan.json> --confirmed` 才下载；低层 `tela_env.py ensure-ref2va --yes` 仅作手动兜底。ComfyUI 路线由 `python tools/setup_comfyui.py plan` 只读列缺，用户确认后 `apply --confirmed` 才下载/解压 ComfyUI、插件与模型；没有 `--confirmed` 一律拒绝。已初始化时 `status` 返回 0，不再重复向导。没有 Hook 的宿主在下次 Skill 被调用时检查版本，不会后台访问 GitHub。

**环境检查完成 ≠ 创作任务已明确。** 环境门通过后必须紧跟 `skills/intent-router/SKILL.md §意图引导`——主动帮用户明确要做什么，而不是只汇报"环境就绪，请给任务"。仅当用户已在首次消息里给出足够意图信号时，才直接进入路由判定；信号不足就引导，不抛固定问卷（只问本次真正缺的关键项）。完整流程固定为：

`环境门检查 → 根 Skill 加载 → 用户意图引导 → 需求分析 → 必要信息补齐 → 工作流路由 → 素材确认 → 执行`

环境报告（INITIALIZED / 版本 / 路径 / Skill 状态）是**附带的检查结果**，不是交互终点，也不单独占用一轮回复。

用户私人知识通过 `python scripts/h3av.py knowledge register <目录>` 只读登记、`knowledge search` 检索、`knowledge verify` 校验指纹；个人数据永不写入本仓库或公开清单。宿主的生命周期 Hook 只是可选自动化适配，不承载任何核心逻辑，参见 `references/HOST_ADAPTERS.md`。

**版本与升级**：包版本唯一权威是仓库根的 `VERSION.json`（`package_version`，SemVer）；`h3av.py manifest` 把它同步进 `PACKAGE_MANIFEST.json`，`h3av.py doctor` 校验两者一致。用户问"什么版本/怎么升级"时跑 `python scripts/h3av.py version`（或 `--version`），它给出仓库地址 <https://github.com/LoveRain1997/H3-AutoVideo-Skillpack> 与两步升级路径（`git pull --ff-only` → 重跑安装脚本 → `doctor`）。只查新版不改动文件用 `h3av.py update --check`（只读、24h 缓存、离线不阻塞）。**Python / 核心 / Tela 的支持范围用 `python scripts/h3av.py compat`（`--json` 给 Agent）；最低 Python 3.9、Tela 0.4.31，验证基线 0.5.4，高于基线只提示先冒烟，不冒充已支持。不要手改清单里的 version。**

## 人类入口：一键启动 + CLI

0.21.0 起移除桌面工程台（tkinter）。本包只保留两个人类入口：

1. **一键启动**：双击工程根/工程内的 `一键启动.bat`，调 `templates/start_gen.ps1` 的交互菜单（建工程、跑工程、看状态、Tela 权重确认等）；
2. **CLI**：`python scripts/h3av.py ...` 或 `python launcher/entry.py ...`。CLI 是唯一执行入口，一键启动只把菜单选择转成 CLI 命令。

工程不放进 Skillpack 本体：新建时选保存位置（默认 `$H3AV_PROJECTS_HOME` 或 `~/H3Projects`）+ 工程名称 + 类型（舞蹈/短剧）+ 引擎（确认 ComfyUI / Tela）。所有入口都只调 `project create`：`project add` 只登记、`project restore` 原样还原，三者都不重新路由已有 `engine`。创建时写入 `engine_lock`，此后 **项目级锁定，不得中途切换**；要换引擎只能新建项目、重做能力分析与导演设计。同一入口也支持无人值守调用（AI 直接用，不弹窗）：

```bash
python launcher/entry.py project create D:/H3Projects/demo --template dance --engine comfyui
python launcher/entry.py project create D:/H3Projects/demo --template dance --engine tela
python launcher/entry.py project run D:/H3Projects/demo            # 构建 + 生成
python launcher/entry.py project run D:/H3Projects/demo --dry-run --build-only
```

`--engine` 在**建工程时**选择一次：`comfyui` 不探测直接写；`tela` 仍要过四道能力门，不可用时创建直接失败（退出码 2），不留下半成品工程，也不静默换成 ComfyUI。`auto` 只允许作为创建时的能力路由入口，落盘必须是具体引擎；构建/Runner 不再接受 `auto`。无人值守且授权 AI 按能力门选型时，用 `--engine auto --accept-route`：`engine_lock` 记 `selected_by=capability_route_accepted`、`authority=CAPABILITY_ROUTE`、`status=CONFIRMED`，不冒充“用户显式指定”。如果只用 `--engine auto` 建了工程，锁是 `PROVISIONAL`，正式生成前必须由用户显式确认一次：`python scripts/h3av.py project engine confirm <工程目录>`；该命令会重跑引擎能力门，把 `build-config.json` / `project.json` / `creative_context.json` 三处锁一起推进到 `CONFIRMED`，并追加路由历史。`project engine refresh --yes` 也会在重检能力门后同步重建锁；已 `CONFIRMED/READY` 的工程只报告、不改 active。`engine_lock` 记录 `selected_by / selected_at / reason / capability_snapshot_sha256 / workflow_sha256`，旧工程无锁时标 `legacy_engine_unconfirmed`，下一次生成前必须确认一次。

工程内的 `H3AutoVideo.bat` 默认**不再生成**（`H3AV_LAUNCHER_BATS=1` 才生成；机制问题未清零前不进主流程）。生成时契约是：无参数 = 构建 + 生成，带参数原样转 CLI；`H3_SKILLPACK_ROOT` 下有 `H3AutoVideo.exe` 时优先调 exe。`tools/build_launcher_exe.py` 可用 PyInstaller 打成 **纯 CLI** exe 启动壳（不内嵌 CLI/Runner，仍从仓库读）。冻结后 **EXE 不是 Python 解释器**：它解析仓库根与真实 Python（`H3AV_PYTHON` > 工程 `.venv` > PATH），再委派 `python scripts/h3av.py …`；因此运行机需要 Python 3.9+。`__runtime` 打印它找到的根与解释器；打包后必须真实跑 `__runtime`、`--version`、`project list --json` 三项自检，再谈“能双击”。不能把 `sys.executable` 当 python 去启动 `h3av.py` / `task/build.py` / `run_all.py`。

两个策略开关对应 CLI 的同一套接口（不需要 `--force`）：`reference_assist.enabled`（工程级）、`shot_execution.mode`（工程默认 + Job 级，**只在 ComfyUI 工程可用**）。参考解析产物用 `python scripts/h3av.py project resolution <工程>` 读取，CLI 只显示、不重新解析。

工程级引擎视图与参数 Target 层是两件事。`engine-views.json` 记录 `active_engine`、两份视图路径与创作源/投影指纹。**视图可以派生校验，active_engine 不能中途切换**：已锁定的工程执行 `switch` 到另一个引擎会被拒绝；要换引擎请新建项目。

```bash
python scripts/h3av.py project engine list <工程>
python scripts/h3av.py project engine validate <工程> --engine tela
python scripts/h3av.py project engine derive <工程> --to tela      # 只派生对照视图，不改 active
python scripts/h3av.py project engine switch <工程> --to tela      # 已锁定则拒绝
python scripts/h3av.py project engine refresh <工程>               # 只报告；已锁定不回写引擎
```

`derive` 只派生并校验目标视图，不改 active、不改剧本/分镜/提示词；`switch` 仅对没有 `engine_lock` 的旧工程可用，已有锁的工程一律拒绝。`project run` 只按 `project.json.engine` 选配置，并拒绝与它不一致的 `--engine`。创作源变了，旧视图是 `stale`，拒绝继续生成；Tela→ComfyUI 只能走已登记的 ComfyUI 工作流模板，不把 Tela 单节点 JSON 逆向成节点图。旧工程 `project.json` 没有 `engine` 时不再默认 ComfyUI：Runner 报错，要求先确认并重建。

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

安装到 DSH 的 skill 只有 `SKILL.md`，其引用的 `references/`、`schemas/`、`tools/`、`runner/` 仍在源仓库。解析顺序固定：

1. **本会话工作区**若就是源仓库（存在 `AGENT_START_HERE.md` + `runner/run_all.py`）→ 直接用工作区根，不需标记文件。
2. 否则读取 `<DSH skills 根>/h3-autovideo-skillpack/SKILLPACK_ROOT`（安装脚本写入的一行绝对路径）= 仓库根 `ROOT`。
3. 所有相对引用按 `ROOT/<path>` 解析，例如 `ROOT/references/source-library/...`、`ROOT/tools/final_format.py`、`ROOT/skills/<name>/SKILL.md`。
4. 标记文件缺失或路径失效 → 明确告知用户"知识库不可达，请重新运行安装脚本或提供仓库路径"，**不得凭记忆补写知识内容**。

**核心分工**：AI 负责理解与生成；执行引擎（ComfyUI 或 Tela）负责执行；Runner 负责可靠调用与取回结果。ComfyUI 路线下工作流永远是**用户自带的 API 参数模板**；Tela 路线下用包内单节点参数模板（`templates/tela/`）。两条路线本包都不实现执行引擎、不独立运行工作流。

## 读法：按当前任务打开对应文件；完整范围由知识协议定义

下表是**导航索引**：一行一行往下走，只打开当前任务真正需要的那一行（该行内部还有细则时再往下钻）。表格右列是权威出处——规则以那里为准。

**按任务打开不等于只读片段。** 当前路线 Skill 与本单元必需物料仍需完整覆盖；完整、定向、抽样、截断续读与证据记录的边界见 `references/agent-knowledge-use-protocol.md`。不要通读整个仓库或全部业务 Skill。

| 当前要做什么 | 打开（按顺序） | 权威出处 |
|---|---|---|
| 判定任务类型（必做第一步） | `skills/intent-router/SKILL.md` | 判定表 + 执行引擎判定表 |
| 只有一句话/人物/世界观/片段，或要原创小说/剧本/互动故事 | `skills/story-developer/SKILL.md` + `references/creator-interview-protocol.md` | 先故事后媒介；不写 project.json、不列 Job、不判引擎 |
| 开工前的结构参数、用户输入预检、工作流条件门 | `USER_INPUT_GUIDE.md`（§0.3 故事、§0.5 工作流、§0.6 引擎文案） | 各节 |
| 只做设计不出片（编舞 / 镜头 / 反推 / 提示词） | `AGENT_START_HERE.md` 对应路线小节 → 路线内的 skill | 各路线小节 |
| 真正出片（要跑生成任务） | `FIXED_PIPELINE.md` P0–P7 | P0–P7 |
| 交付物格式、目录结构、文件命名 | `EXPECTED_OUTPUT.md` + `PROJECT_SCAFFOLD.md` | 交付契约 / 命名规范 |
| 知识引用与溯源（读取策略、三层证据、trace 字段、降级） | `references/agent-knowledge-use-protocol.md` + `AGENT_START_HERE.md` §二/§三 | 协议 / 铁律 |
| 环境缺失（没装 ComfyUI、缺插件、缺模型、缺 Tela） | `COMFYUI_SETUP_GUIDE.md` / `TELA_SETUP_GUIDE.md` | 安装引导 |
| 遇错（命令没跑起来 ≠ 脚本报错） | `TROUBLESHOOTING.md` | 现象 / 根因 / 对策 |
| 段间连续性（先判断继承什么，再选技术） | `references/generation-continuity-policy.md` | 非硬切场景即使换机位也要判断身体状态；普通参考 / `runtime_refs` 显式截帧 / 多关键帧 / AddGuide / 窗口化不能互相冒充 |
| 模型路线与 AI 选模（Job 级） | `references/model-selection-policy.md` + `references/model-profiles/catalog.json` | Engine Lock ≠ Model Lock；按 Job 选 Profile、Adapter、采样；脚本只验证可行性 |
| 导演要功能能力 / 换实现不改导演文件 | `core/abstraction/README.md` + `references/capability-abstraction/director-interface.md` | DICI：导演只写 `capability-requests.json`；`h3av capability resolve` 选已登记实现；硬要求未满足即 `hard_blocked`，不静默降级 |
| 参考增强 / 段级参考继承 / 一镜到底 | `skills/reference-mapper/SKILL.md` §1.2 + `skills/python-script-generator/references/build-config.md` | `reference_assist` 开关 + `reference-map.json` 的 `per_segment`（默认继承上一段，唯一继承权威；`runtime_refs` 显式截帧）+ `shot_execution.mode`（工程默认 + Job 级覆盖）+ `assets[].crop`（导演指定区域，脚本不猜） |
| 引擎到底能不能做到某种连续性 / 参数落在哪里 | `references/engine-capability-contract.md` | 五个连续性能力标识 + 四层参数账本；能力事实只从真实工作流算 |
| 参数有哪些 / 装了哪些模型 / 怎么改工程配置 | `references/parameter-catalog.md` | 动态参数描述 + 模型清单 + `h3av.py` 的 project / config / models / params 命令 |
| 短剧镜头规划（SD1–SD6） | `skills/drama-director/SKILL.md` | 导演规划层 |
| 参考视频反推 / 动作迁移 | `skills/video-reverse/SKILL.md` | 反推协议 |
| 舞蹈提示词定稿前结构自检 | `DANCE_PROMPT_COMPLIANCE_AUDIT.md` | 10 项结构自检；不替代 G1/G2/G3 |
| Galgame | `GALGAME_MODE.md` + `skills/galgame-director/SKILL.md` + `skills/galgame-runtime/SKILL.md` | 模式说明 |
| 图片生成（补图 / 生图工作流） | `IMAGE_GEN.md` | 能力说明 |
| 知识库版本变更 | `references/KNOWLEDGE_CHANGELOG.md` | 变更记录 |

## 两种执行引擎（视频，二选一）

| | ComfyUI | Tela |
|---|---|---|
| 是什么 | 节点式生成平台，用户自带 API 工作流 | MiniMax-H3 的原生推理引擎，一个可执行文件 |
| 工作流 | 用户提供，AI 分析后写映射 | 不需要；用包内模板 `templates/tela/` |
| 规则 | `skills/workflow-adapter`、`skills/python-script-generator/references/workflow-to-api.md` | `skills/python-script-generator/references/tela-engine.md` |
| 安装引导 | `COMFYUI_SETUP_GUIDE.md` | `TELA_SETUP_GUIDE.md` |

怎么选：用户指定 > 用户自带并指定为自己的 ComfyUI 工作流 > 本机能力门（四道全过选 Tela，否则 ComfyUI）> 两者都不可用时列出准备成本让用户选（判定表见 `skills/intent-router/SKILL.md`）。`python tools/project_cli.py project create` 会自动按上面顺序选一次，把引擎、来源与理由写进 `task/build-config.json`（`engine` + `engine_route`）和 `NEXT_STEPS.md`。段计划、提示词、参考图权责、`task/build-config.json`、Runner、一键启动在两种引擎下相同；换引擎只改 `engine`、模板、映射三处。

引擎确认发生在**导演设计之前**。新工程可让 `project create --engine auto` 在创建时过一次能力门（runtime ≥0.4.31、NVIDIA sm_86/89/120/121、Ref2VA 权重可用、`tela-video-ref2va.json` 存在），但落盘必须是具体 `comfyui` / `tela`，并写 `engine_lock`；构建与运行阶段不再接受 `auto`，也不再按本机安装情况重新选择。AMD / 无 CUDA / sm_75 / sm_80 / 缺权重 / 缺模板的机器创建时落 ComfyUI，并把没过的门写进 `engine_route.reasons`；四门全过可落 Tela。**显式 Tela 在建工程时也要过四道门**：能验证且任一门失败就直接失败，不静默改 ComfyUI；`H3AV_DISABLE_TELA_PROBE=1` 时按“无法验证”放行并留 warning。`allow_automatic_fallback` 永久为 false：运行中缺二进制、缺权重、OOM 都原样报错，不自动换引擎、不按段混用。已有工程 `build-config.json` 没写 engine 时，仅保留 `project.json.engine`（`existing_project`）；没有旧工程则构建失败。`project engine refresh` 对已锁定工程只报告，不回写引擎。构建同时产出 `video-job-spec.json`（引擎中立任务规格，含 `render_strategy` / `window_plan`，不含提示词正文）。迁移前先跑 `python tools/tela_migrate.py --project <任务目录>` 判 M0–M4：M1 直接迁、M2 拆段、M3 走 Hybrid、M4 留 ComfyUI。

**四层策略不要混用**（混用就会出现「文档说默认 Tela、代码默认 CF、某工程却已退役」三种口径）：

| 层 | 权威文件 | 回答什么 |
|---|---|---|
| 新工程默认路由 | `tools/engine_capability.py::decide()` + `templates/build.py::resolve_engine_route()` | 新建工程默认选哪个引擎（Capability-aware Tela-first；能力不足落 ComfyUI） |
| 工程引擎策略 | 工程根 `engine-policy.json` | 这个工程现在允许哪些引擎执行（`parallel / converge / retired`） |
| 退役证据 | `task/engine-retirement/evidence-*.json` | 这个工程有没有资格进入 `retired` |
| 单次执行许可 | `engine_retire_gate.enforce()` | 这一次 build/run 能不能起这个引擎 |

`engine-policy.json` 缺失时按 `parallel` 解读、默认引擎按 `tela` 记——这只影响「没声明策略的工程怎么读」，不改变新工程的构建路由。已进入 `retired` 的工程（当前是锚工程 `proj_drama`）在任何正式入口都不能再起 ComfyUI，见 `core/quality/engine-retirement.md §6`。

**动作/舞蹈引导视频两边都能做，槽位数不同**：Tela 0.4.36 起一次请求可带多条 guide（`<Video 1..K>`，模板 `ref_video_0..3` 共 **4 槽**；0.5.4 实测 2 条、3 条直接出片），Runner 先读 `/health` 版本：≥0.4.36 就逐条归一后分槽直送，0.4.31 及以下只能 1 条、多段会被 ffmpeg 归一拼成一条并把 `<Video 2..N>` 归一到 `<Video 1>`；条数超过槽数直接报错。**多 guide + `audio=forced` 必须另给独立音频**（`audio_input`/`ref_audio_0`），否则提交前就拦。**硬件门禁**：Tela 官方只支持 RTX 30/40/50（sm_86/89/120/121），sm_75/80 明确不支持；`tela doctor` 的 `untested` 不能当 READY，探针不会自动选模，Runner 对 `unsupported` 直接停、对 `untested` 只警告。**Tela 窗口参数两条通道不同**：`server` 只能把真实窗口帧数写进 `tela serve` 启动参数，请求级 `window_*` 被忽略；`cli` 由 Runner 按段级 `window_plan` 把 `--window-frames/--window-overlap/--window-blend/--window-rope` 追加到每个 Job。`windowed_long_video` 第一阶段只走 cli。ComfyUI 的 `MiniMaxH3ReferenceToVideo` 有 `ref_videos.ref_video_0..2`（**最多 3 条**，输入是 24 fps、2–15 s 的 IMAGE 帧序列，要靠 `VHS_LoadVideo` 之类的加载节点喂帧，不是文件名直给）。参考库里各工作流的底模/步数/LoRA/加载参数见 `skills/python-script-generator/references/reference-workflows.md`（由 `tools/absorb_reference_workflows.py` 自动提取，`VHS_LoadVideo` 的每个参数都能在 Tela 侧找到等价的预归一）。换引擎前先看 `workflow-capability.md` 的「动作/舞蹈引导视频」一行。

## 升级与能力回归（换版本 / 改模板 / 改 Runner 后必做）

按 `skills/python-script-generator/references/engine-upgrade-runbook.md` 走：下载新版 → 对 `SHA256SUMS` 校验 → 解压到**独立目录**（旧版保留）→ `--version` 与 `/health` 的 `version` 对齐 → 静态审计槽位 → 最小质量矩阵真跑 → 改 `execution-policy.json` 的 `tela_bin`。矩阵工具：`python tools/engine_smoke_matrix.py --project <工程目录> --run`（固定 0.1 MP / 1 秒 / 22 帧 / 2 步，自动起停服务，覆盖 3 个图片用例 + 8 个视频组合，报告写进 `<工程>/.engine-smoke/<时间戳>/report.md`）；只做静态审计去掉 `--run`，CF 视图加 `--engine comfyui`。

## 环境缺失时（新手引导）
用户第一次用、不会装 ComfyUI、或本机缺 H3 插件/模型时，按 `COMFYUI_SETUP_GUIDE.md` 完整引导（安装 → 插件 → 模型 → 工作流导出 → 验证，含全部下载地址）；随包默认工作流在 `templates/dance-default-workflow/`、`templates/drama-default-workflow/`、`templates/qwen21-image/`。引导脚本是 `python tools/setup_comfyui.py plan`（只读，含 Python/Git/7-Zip/FFmpeg/aria2c 与全部模型直链）和 `apply --plan plan.json --confirmed`（用户确认后才下载/解压 ComfyUI、装插件、下模型；无确认标记直接拒绝）。用 Tela 引擎而本机没有 `tela` 或缺权重时，按 `TELA_SETUP_GUIDE.md` 引导（先跑只读探针 `python tools/tela_env.py check`；权重清单用 `python tools/setup_tela.py plan` 生成，用户确认后才 `apply --confirmed` 下载；缺失清单经用户明确同意后才下载）。**禁止**只说"请自行安装"；**禁止**未经确认自行下载或安装。服务生命周期见 `skills/python-script-generator/references/cf-server-bootstrap.md` 与同目录 `tela-engine.md`。

## 用户私有资料层（可选，P0 每次询问）

用户可能有自己的 LoRA 触发器、私有提示词写法、私人锚点图，需在生成深层 H3 提示词前学习，但**不得进入本公开仓库**。协议见 `PRIVATE_LAYER.md`，建立模板见 `templates/private-layer/`。默认不启用；每次任务开场询问，用户确认并给路径后才按方向加载。

## 工作流 API 确认（条件门）

**工作流 API 不是全局前置门槛**：只有用户要求**实际生成**图片/视频时，才索取对应工作流 API JSON；只要提示词、编舞/运镜设计、视频反推的设计阶段、Galgame 纯文本一律不索取。详细询问文案、两种 JSON 的区分方法与导出步骤见 `USER_INPUT_GUIDE.md §0.5`。**执行引擎是 Tela 时不向用户索取任何工作流**（视频用包内模板，生图仍走 ComfyUI）。

- 用户给的若是**界面格式**（顶层有 `nodes`/`links`）：如实告知，用 `tools/workflow-tools/ui_to_api.py` 转换并核实输出节点；无可达输出节点即阻断，让用户回 ComfyUI 用 **Export (API)** 重导。
- 只有 API 格式的映射才能写进 `project.json`；换工作流/重导出后必须重新 `--check`，不复用旧节点映射。

## 意图自动判断（AI 第一步必做）

判定表在 `skills/intent-router/SKILL.md`（dance / drama / motion_transfer / galgame / image_only）。视频意图把判断结果写进 `project.json` 的 `"mode"`（**hybrid 不是第三种 mode**，混合用 features 表达）；Runner 只在 mode 缺失时按素材特征兜底推断。**Galgame 意图使用独立 `galgame.json`，不伪造 `project.json`、不调用 `run_all.py`**。两者都判断不出时**停下询问用户，不许猜**。

## Galgame 专用流程

互动文字/视觉小说走 `skills/galgame-director/SKILL.md` + `skills/galgame-runtime/SKILL.md`：先生成 Canon Ledger（原文事实账本）、角色/场景设定、路线图、节点台词与分支、视觉资产计划，再生成 `galgame.json`。默认只提供下一步、分支选择、route flags、3 个手动存档槽与自动存档；UI 用 Python 标准库本地服务 + 浏览器原生 HTML/CSS/JS，无第三方依赖。

- **零依赖启动**：`python galgame_launcher.py --project galgame.json`；检查用 `--check`。
- **模拟图片测试**：`python galgame_launcher.py --project galgame.json --mock-images`（加 `--mock-force` 覆盖）。用标准库 `zlib/struct` 手写占位 PNG，无需 ComfyUI 即可测试对话框、分支、存档全流程。详见 `GALGAME_MODE.md §10`。
- **真实生图（可选）**：AI 分析用户自带的 ComfyUI API 生图工作流，产出 `image_map.json`；启动器按玩家进度后台预生成，缺图先占位、完成后自动刷新，不弹窗打断阅读。没有工作流时纯文字/已有图片照样能玩。

## 用户输入易用性（强制）

生成 `project.json`、提示词或执行脚本前必须完成用户输入预检（完整规则见 `USER_INPUT_GUIDE.md`，静态选项见 `config/user-input-options.json`）：

- 设置分四类：AI 自动确定 / 工作流固定 / 需要用户选择 / 可选高级设置。
- 任何需要用户选择的字段必须提供通俗选项、明确推荐、默认值和选择影响，**禁止裸问技术参数**；比例与分辨率先按发布用途提出推荐，再从本次工作流实际可用值中生成选项，用户不直接猜像素。
- 工作流固定或不支持的参数显示为固定/不可用，不得列为可选，也不得静默忽略用户选择；舞蹈模式与短剧模式必须分别使用对应的输入选项。
- 所有建议值必须标识来源（包内默认 / 工作流允许值 / 素材推断 / 创作建议），不得把建议冒充实际支持；用户可回复「按推荐」或「全部自动」接受建议，AI 不得重复询问已经明确或已自动确定的字段。
- 输出执行配置前必须展示设置摘要，并校验比例、尺寸、FPS、时长、参考图槽位、音频能力彼此一致。

## 共享骨架（两意图共用）

- `runner/run_all.py`：**唯一 Python 文件**，内置 UI→API 转换器 + ComfyClient + TelaClient（`tela serve` 的 HTTP 通道与 `tela render` 的命令行通道）+ 渲染 + 状态机 + 服务发现 + 环境自举 + ffmpeg 合成。
- `skills/cf-workflow-analyzer` / `skills/workflow-adapter`：分析用户导出的 API 工作流（界面格式先纠正），沿连线验证输入/输出/参数，写映射；确认不了就留空报错，不编造。
- `EXPECTED_OUTPUT.md`：**强制交付契约**（职责边界/流程/输出分级/幂等诚实边界/环境自举/目录结构）——不是可选建议。
- `DANCE_PROMPT_COMPLIANCE_AUDIT.md`：舞蹈提示词定稿前的 10 项结构自检清单；非阻断，不是 G1/G2/G3，不能替代 `task/prompt-audit.md` 的独立一致性审计；缺动作库诚实降级。
- `skills/video-reverse/SKILL.md`：动作迁移反推强制协议；参考视频复刻或换人必须先反推再写提示词，禁止凭空创作动作。
- `skills/drama-director/SKILL.md`：短剧导演规划层（AI 原生导演）；计划写完后直接读用，**不需要结构门或 approved**；一个 Job 可承载一个或多个真实镜头，装不下就拆段，不压缩。
- `USER_INPUT_GUIDE.md` + `schemas/` + `config/` + `examples/`：用户向导、契约与可运行样例；`tools/`：内置 workflow-tools 与 audio-lyric-splitter（歌词可有可无）。
- `--check` 输出 `workflow-capability.md`（比例/清晰度/帧率/参考图槽位/音频/时长/字幕/对白的可调-固定-不明状态）与输出配置摘要，供用户核对。

## 用户侧极简操作

```
python scripts/h3av.py project run <工程>            # 正式入口：构建 + 生成（推荐）
python run_all.py            # 只生成（工程目录内可直接跑，但同样受 engine-policy 约束）
python run_all.py --check    # 只校验不提交
python run_all.py --base-url http://127.0.0.1:8188   # 显式指定服务（优先级最高）
python run_all.py --engine tela                      # 兼容参数：必须与 project.json.engine 相同，否则 fail-fast
python run_all.py --segments S01,S05                 # 只跑这几段（也可用 --from-seg / --to-seg）
python run_all.py --rest-every 3 --rest-minutes 10   # 每 3 段释放显存休息 10 分钟
python run_all.py --shutdown                          # 全部目标段完成且合并产物就绪后关机（缺省关）
python run_all.py --upscale relayvsr --upscale-scale 2  # 合并后走 Tela 官方超分（默认关闭）
python scripts/h3av.py upscale --input <片> --route seedvr2-7b --execute   # 独立官方超分；不加 --execute 只 dry-run
python tools/tela_env.py ensure-ref2va --tier auto --yes                   # 官方底模缺失时按硬件档下载
```

`python run_all.py` 不是绕过引擎策略的旁路：工程里有 `engine-policy.json` 且本段引擎已退役时，Runner 自己就会拒绝启动（`E_ENGINE_RETIRED`）。

交互场景优先用**一键启动菜单**：双击 `一键启动.bat` 后逐项选择引擎 / 工程文件 / 段范围 / 段间休息 / 完成后关机 / 官方超分 / 画幅 / 清晰度；官方超分回车默认 **不超分**，选 2/3/4 才在合并后调 Tela `--upscaler`。段间休息的回车默认是**不歇**（选 2 才跟随 `project.json`），清晰度菜单的回车默认是 **0.8MP**（选 2 跟随工程配置，另有 0.4 / 0.6 / 1.0 / 1.2 / 1.5 / 2.0 / 自定义）；启动器把选择转成上表对应的 CLI 旗标传给 Runner。`--silent` 不加任何清晰度/超分旗标，沿用工程配置。

完整的运行层参数优先级与指纹规则见 `EXPECTED_OUTPUT.md`；服务发现与拉起见 `skills/python-script-generator/references/cf-server-bootstrap.md`（Tela 见同目录 `tela-engine.md` 第 7 节）。依赖自举由 Runner 完成（`.venv` 自动创建、`requirements-runner.txt` 自动安装），不改系统 Python；FFmpeg 缺失只跳过合并，分段照常交付。**只有用户要求实际提交生成任务时**才碰引擎服务。

## 硬边界

- **脚本是 AI 生成的产物模板，不是通用工具**（详见 `EXPECTED_OUTPUT.md` 职责边界节）：AI 读用户发来的工作流并把 API 图作为产物存进任务目录，构建配置 `task/build-config.json` 引用它；`task/build.py` 是从 `templates/build.py` 原样复制的模板，禁止手改，也禁止自造构建脚本。**禁止**在脚本里做运行时选工作流、`--workflow` 参数、上传提醒、内嵌 UI→API 转换——这些都是 AI 生成时该做掉的。执行期由用户决定的是跑哪份工程文件（`--config`）、是否静默（`--silent`，仅 agent 代跑）与运行层参数（段范围 / 段间休息 / 完成后关机 / 画幅 / 清晰度）；Runner 不弹交互询问这些选项。
- **一段一 API**：`scenes[].video_workflow` / `scenes[].video_map` 可覆盖顶层默认，允许单图段/双图段/参考视频段/不同 LoRA 开关段各用各的工作流；换 API 必须重写该段映射，指纹按段计算。分析 API 时必须输出 bool 开关意图与 LoRA 分类（加速类默认保留，特效类询问是否关闭），规则见 `skills/python-script-generator/references/per-segment-api.md`。
- `completed` / `submitted` / `intent` / `unknown` / `failed` 状态分明；提交前写意图、拿到 id 后写回；不确定就不重投。
- 执行完成但 outputs 空 = 诚实失败；`node_errors` 原样透出。
- **任务资料不进仓库，skill 只吸收写作经验**：临时脚本、补丁、验证脚本、诊断报告，以及用户的原始剧本、台词、字幕，一律放会话工作区；仓库内只放有测试、有文档接入、已登记 `PACKAGE_MANIFEST.json` 的正式文件；提交前逐项核对 `git status`，按显式路径添加。
- **TELA_LONG_VIDEO_POLICY：15 秒不是 Tela 的导演上限**：CF 当前打包工作流单 Job 仍按 15 秒校验；Tela single_pass 可到 651 帧（约 27.1 s），更长或显式要求时走 `windowed_long_video`。窗口数由 `tools/tela_window_plan.py` 按 `17j+5` 网格、overlap 与总帧数计算，写进段级 `window_plan.expected_windows`；AI 不手填。`windowed_long_video` 的提示词必须用 ` || ` 一窗一块，块数等于窗口数；禁止重复整段提示词。**参数链**：构建期写段级 `window_plan`；Runner 给每个 Job 追加 `--window-frames / --window-overlap / --window-blend / --window-rope` 到 `tela render`。HTTP `tela serve` 忽略请求级 `window_*`，所以 windowed 第一阶段只走 `tela_transport=cli`；server 通道只允许 single_pass，并把真实帧数写进 `tela_serve_args`。运行期**仅对 `render_strategy=windowed_long_video` 的任务**读日志 `windows=N`，必须等于预期；不一致即中止，产物移出正式路径。single_pass 任务不要求窗口日志。**显存预算只决定用哪套工作流 / 权重档，永远不作为切窗、缩时长、降分辨率的理由**；OOM 原样报给用户。权重档按架构与显存选：RTX 50 系 16GB 默认 Tela 原生 `minimax-h3-ref2va-nvfp4`（仅 Ref2VA / I2V / 单图），本 Skill 只走 Ref2VA 输入族；50 系 24GB+、40 系用官方 INT8 `minimax_h3_ref2va_pruned_int8_convrot`，8GB 官方没有 Ref2VA 才用登记过的 W6A8；12GB+ 本地 hybrid 不再自动冒充官方，缺官方底模先跑 `setup_tela.py plan`，用户确认后 `apply --confirmed`。AMD 不能跑 Tela，走 ComfyUI。降 MP 仅在用户确认后。细则见 `skills/python-script-generator/references/tela-engine.md` §9/§11 与 `TROUBLESHOOTING.md` §32–34。
- **三个秒数不同是正常口径**：提示词写的段长、预切音频长度、H3 实际出片长度（`frames/24`，帧数只能落在 17k+5 网格）天然会有 0.2–0.5 s 量级的差异。这是引擎运行时行为，**不是错误**：不裁剪视频到音频长度、不拉伸音频、不为对齐改秒数或帧数、不加“时长 = 音频”类校验脚本，也不要在交付里把它写成“已知问题/限制”。细则见 `skills/python-script-generator/references/tela-engine.md` §9.4.1。

## 用户确认门（强制）

- **素材路径不得自行猜测**：用户没明确给出图片/音频/工作流的路径时，必须询问并让用户确认；**禁止**自行到任何本地目录或历史任务里挑一张图当作「图 1」。即使用户说「只输入图 1」，也必须先复述「图 1 = 哪个具体文件」并得到确认。
- **生成前必须停一次**：提交任何脚本/ComfyUI/Tela 任务之前，必须向用户输出本次配置摘要——使用的 API 工作流文件名与工作流/模型名称（至少 UNET/LoRA/CLIP 文件名；Tela 引擎则是 Tela 模板名与 checkpoint / 量化 / LoRA 文件名、通道）、参考图路径、音频路径、分段计划、提示词产物路径——并等待用户明确确认。**用户没有明确要求运行，就不得启动脚本或提交任务。**
- **当前 API 必须显式告知**：每轮准备阶段都要说清「当前用哪份 API / 哪个工作流 / 哪些模型文件」，不能只在 project.json 里记着。
- 用户要求停止时，除了终止本地 Runner，还要调用 ComfyUI `/interrupt` 并清空队列（清队列用 `POST /queue` 且 body 为 `{"clear": true}`，`DELETE /queue` 在 ComfyUI 0.46 返回 405，不要使用）。Tela 引擎的停止契约不同：停 Runner → 删除还在排队的任务（`DELETE /v1/videos/{id}`，执行中的删不掉）→ 关启动窗口；详见 `FIXED_PIPELINE.md` P7。


