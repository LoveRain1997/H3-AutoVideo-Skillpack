# PROJECT_SCAFFOLD —— 项目骨架与文件命名（固化，禁止即兴发挥）

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](REVIEW_POLICY.md)。

> 每个任务的标准目录结构、文件名、脚本模板全部在此固化。P1 建目录时**一次性**按本骨架建全；此后任何阶段不得发明新文件名/新目录。教训：`_boot_server.py` 事件、构建脚本叫 `build_v3.py` 还是 `build.py` 摇摆、日志名随口起——全是随机性浪费。

## 0. 只要提示词时的最小骨架（不进入执行路线也用固定命名）

只要提示词、编舞设计或反推报告的任务不生成 `project.json`、不复制 Runner 与启动脚本，但**任务目录名与提示词文件名从第一个产物起就按本骨架**，进入执行路线时只补文件、不改名、不迁移：

```
<任务目录名>/
├── prompts/
│   ├── seg01.md … segNN.md    # dance / motion_transfer：一个段一个文件
│   └── job01.md … jobNN.md    # drama：一个 Job 一个文件
├── reference/                 # 已确定的参考图可先放入，保留原文件名
└── task/
    ├── drama/drama-plan.json # drama 必交
    ├── reference-map.json     # 参考图权责
    └── knowledge_trace.json   # 舞蹈的知识溯源
```

- **提示词文件名只有一个权威：`task/build-config.json` 的 `scenes.prompt_file`**。`project create` 已按路线写好：dance / motion_transfer 用 `prompts/seg{nn}.md`，drama 用 `prompts/job{nn}.md`。不要再按本文件的示例反向猜路线。
- `segNN.md` / `jobNN.md` 都必须含 `## H3 BODY (English only)` 分隔标记：标记之前是中文设计说明，不进提示词；标记之后才是英文正文。
- 不要按集、按幕合并成 `EP01.md` 之类的文件；进入执行路线时按第 2 节补齐其余文件。

**哪些路线根本不建 `project.json` 目录树**（只有视频生成执行路线才建，见第 2 节）：

| 路线 | 建不建 `project.json` 目录树 | 用什么 |
|---|---|---|
| `image_only`（只做图片分析） | 不建 | 只出分析报告 |
| `galgame` | 不建 | `galgame.json` + `galgame_launcher.py` |
| 只要提示词 / 编舞设计 / 反推报告 | 不建（但任务目录名与提示词文件名从第一个产物起就按本节最小骨架） | 进入执行路线时只补文件、不迁移 |

教训：三集提示词先落在自由命名的 `h3-drama-office/`，按集合并、没有分隔标记；进入执行路线后只能另建任务目录并把 13 段全部重新拆分，旧目录成了弃稿。

## 1. 任务目录名

格式：`<主题>_<变体>` 全小写下划线，如 `h3_dance_duo_v3`。不论哪条路线，第一个产物落盘前定名，定名后不再改；重开版本递增 `_vN`，禁止覆盖旧任务目录。

## 2. 固定目录树（P1 一次建全）

```
<task>/
├── reference/                 # 参考图（保留用户原文件名，禁止重命名）
├── segments/
│   ├── audio/                 # 音频切片 s01.mp3 … sNN.mp3（build.py 从 task/ 拷入）
│   └── S01.mp4 … SNN.mp4      # 段产物（Runner 写，禁止手放）
├── prompts/
│   ├── seg01.md … segNN.md    # dance / motion_transfer：每段提示词
│   └── job01.md … jobNN.md    # drama：每个 Job 提示词
├── task/
│   ├── cuts_manifest.json     # 切段清单（id/start_s/end_s/file/section/lead/outfit）
│   ├── generate_design.py     # 可选：任务特定的分段设计稿生成器，不是模板（内容因任务而异）
│   ├── build.py               # 构建模板：从 templates/build.py 原样复制，禁止手改
│   ├── build-config.json      # 构建配置：AI 只写这一个文件（schema 见 schemas/build-config.schema.json）
│   ├── api-analysis.md        # 工作流分析（P2 产物；engine=tela 时没有这一步，不建）
│   ├── reference-map.json     # 参考图权责（reference-mapper 产物；设计源文件）
│   ├── knowledge_trace.json   # 知识溯源（舞蹈路线设计阶段产物）
│   └── drama/drama-plan.json  # 短剧导演规划（drama 必交：导演命题/故事模型/Scene 权威七轨时间轴（含声音事件），Job 默认一镜、可承载多镜；设计源文件，不是 build.py 产物）
├── workflow_first.api.json    # 首段 API（build.py 产物，禁止手编）
├── workflow_cont.api.json     # 续接 API（单链任务可省）
├── workflow.api.json          # = first 的兼容别名（build.py 产物）
├── project.json               # Runner 工程（build.py 产物，改任何东西都走 build.py 重跑）
├── execution-policy.json      # comfy_input_dir 等（build.py 产物）
├── run_all.py                 # Runner，从 skill 的 runner/run_all.py 原样复制（禁止手改）
├── start_gen.ps1              # 一键启动逻辑（从 templates/ 复制）
├── extra_model_paths.yaml     # 任务内模型搜索路径（从 templates/ 复制，指向本机模型实际目录；仅 ComfyUI 引擎需要）
├── requirements-runner.txt    # 可选：Runner 额外依赖；缺省即跳过（run_all.py 只用标准库）
├── 一键启动.bat               # 用户双击入口（从 templates/ 复制，内容纯 ASCII）
├── run.log                    # Runner 追加日志（固定名，禁止新造日志名）
├── cf-server.log              # ComfyUI 服务日志（固定名）
├── tela-server.log            # Tela 服务日志（engine=tela 且 tela_transport=server 时由启动器写，固定名）
├── .tela-work/                # Tela 工作目录：输入暂存、提示词文件、产物落地（Runner 自动建，全是缓存，可随时删）
├── .run_state.json            # Runner 状态机（自动生成，清理时删除即可重跑）
└── 全部提示词合并.md          # 交付用合并文件（固定名，段间 --- 分隔）
```

## 3. 固定命名规则

| 对象 | 规则 | 例 |
|---|---|---|
| 段 ID | `S` + 两位序号 | S01、S11 |
| 段提示词（dance / motion_transfer） | `seg` + 两位序号 + `.md` | seg01.md |
| Job 提示词（drama） | `job` + 两位序号 + `.md` | job01.md |
| 音频切片 | 小写 `s` + 两位序号 + `.mp3` | s01.mp3 |
| 段视频产物 | 段 ID + `.mp4` | S01.mp4 |
| 图槽 | `reference/` 下原文件名 | 璃月夜色中的双姝 cosplay.png |
| 戏剧场景 / 镜头 ID | `SC` + 两位序号；镜头在场景 id 后加 `-SH` + 两位序号（仅存在于 `task/drama/drama-plan.json`） | SC01、SC02-SH03 |
| Runner 日志 | `run.log`（追加） | — |
| 服务日志 | `cf-server.log`（ComfyUI，覆盖）/ `tela-server.log`（Tela，覆盖） | — |
| Runner 状态 | `.run_state.json` | — |

- **video_map 字段名固定**：`prompt/seconds/audio_input/video_output/video_input`，与 Runner 合同一致，不得改名。Tela 模板下 `video_input` 只指向 `ref_video_0`（动作引导 / 普通参考视频）；自动 `chain_last_frame`（末帧续接）已废弃。需要上一段身体状态时，用 `runtime_refs` 显式截 `start` / `end` / `seconds` 作普通参考；单一任务内的长镜头用 `windowed_long_video`，跨 Job 同步音画延续才用 ComfyUI AddGuide。见 `skills/python-script-generator/references/tela-engine.md`。

- **video_map 字段名固定**：`prompt/seconds/audio_input/video_output/video_input`，与 Runner 合同一致，不得改名。
- **project.json 铁律**：它是产物不是源文件。改提示词→改 `scenes.prompt_file` 指向的文件（dance/motion=`prompts/seg{nn}.md`，drama=`prompts/job{nn}.md`）；改分段→改 `cuts_manifest.json`；改图槽/音频→改 `task/build-config.json`；然后重跑 `python task/build.py`。禁止直接编辑 project.json。
- **短剧的段就是 Job**：`task/drama/drama-plan.json` 的 `jobs[].job_id` 即段 ID（S01…），`jobs[].duration_seconds` 即段秒数。改镜头或分段 → 改 `drama-plan.json`，再重跑 `task/build.py`。
- **禁止再造一次性脚本**（`_boot_server.py` 教训）：启动一律用一键脚本；agent 代跑等价命令见 `cf-server-bootstrap.md`。

## 4. 一键启动脚本（服务生命周期绑定窗口）

来源：本包 `templates/`（`start_gen.ps1`、`一键启动.bat`），已验证可直接复制。唯一允许的本地化修改：`execution-policy.json` 里的 `comfy_input_dir`（脚本内默认任务目录下的 `input|output`，执行策略/环境变量可覆盖；**留空 = 工程目录下的 `input`**，与 Runner 的缺省一致；显式写就必须等于运行实例真实读取的 input 目录，从运行中的服务确认，禁止照抄示例值）。

- **不设单独停止脚本**（用户明确要求，2026-12-04）：用户双击时，服务与 Runner 都绑在启动窗口上——**关窗或 Ctrl+C 即全部停止**。
- **Agent 代跑跨轮次长任务由 CLI 自动处理**：`h3av project run <项目>` / `h3av run --project <项目>` 在非交互（agent/管道/无 TTY）环境默认以系统级 detached 进程运行并立即返回（`--detach` 强制后台，`--wait` 强制前台），日志 `run.log`、pid `run.pid`；启动器 `一键启动.bat --detach --silent [--config ...] [--segments ...]` 行为等价。该进程不挂在工具会话/任务树上，轮次结束或工具超时都不会回收；下一轮用 `run.pid`、`run.log` 尾部与 `/queue` 查进度，不重复启动。禁止用工具自带的 `run_in_background` 等会话绑定后台机制跑跨轮次生成。
- `一键启动.bat`（入口壳，内容纯 ASCII；用 `%*` 把参数原样交给 ps1，ps1 再用 `$args` 交给 Runner，例如 `一键启动.bat --config project_s01_preview.json` 跑试片变体）→ `start_gen.ps1` 严格照搬 `cf-server-bootstrap.md` 三段式的输出风格：清代理 → 用 `-NoNewWindow` 把**纯 server 模式**（`main.py --disable-auto-launch --high-ram --disable-fast-disk`，即"纯服务模式"，不弹 UI）挂到当前控制台拉起，打印 `ComfyUI 进程 pid=...`，日志→`cf-server.log` → 轮询 `/system_stats`，打印 `服务就绪（约 Ns）` → 前台跑 `run_all.py`（实时打印时间戳进度，已完段自动跳过）→ 结束打印 `Runner 退出码=N` 并 `taskkill /T` 收掉自己拉起的服务。不要自创"在线复用/倒计时/finally"等变体（用户明确嫌弃）。
- 关窗/Ctrl+C 即全停；唯一例外：服务是别人拉起的时候，才手动走停止约定（`POST /interrupt` + `POST /queue {"clear":true}`）。
- **引擎在 P1 确认并锁定，不交给启动器重选**：`project.json.engine` 是唯一运行权威。`templates/start_gen.ps1` 只把它传给 Runner；命令行 `--engine` 仅作兼容，且必须与 `project.json.engine` 相同，否则 Runner fail-fast。新工程缺 `engine` 时，构建直接失败；先回 P1 做能力确认并写 `engine_lock`。改过 `templates/start_gen.ps1` 必须跑 `python -m unittest discover -s tests -p "test_launcher_tela.py"`。
- **模型搜索路径必须任务内自带**（教训：2026-12-04 ComfyUI 全局 `extra_model_paths.yaml` 指向空目录，导致 POST /prompt 400 `value_not_in_list`，所有模型列表为空）：复制 `templates/extra_model_paths.yaml` 到任务根，按本机实际模型目录改 `base_path`，启动参数加 `--extra-model-paths-config <任务内yaml>`。**禁止依赖全局配置**。**映射要覆盖工作流用到的每一类模型目录**：按工作流里实际出现的加载节点逐个核对（含预览用的 `vae_approx`），缺一类那一类就会 `value_not_in_list`（教训：模板没映射 `vae_approx`，`taeh3.safetensors` 找不到）。
- **模型路径启动前硬门禁**（2026-12-06 事故转化）：`extra_model_paths.yaml` 未经验证进入 `main.py` 会让服务带空模型列表启动，故障到 POST /prompt 才暴露。三层门禁：① 构建期 `task/build.py` 复制 `tools/validate_extra_model_paths.py` 到任务 `tools/`，并跑 `--lint-only` 查未替换占位符；② 启动期 `start_gen.ps1` 在 ComfyUI 分支用发现到的 `$cfPy`（与 ComfyUI 同一 Python，自带 PyYAML）跑完整验证，检查占位符、YAML 语法（含行列号）、`base_path` 绝对路径与存在性、12 类目录映射完整性；任一失败即 `exit 1`，不创建服务进程；③ 服务 `/health` 后按 `/object_info` 核对实际注册的模型名（磁盘存在 ≠ 服务已加载）。验证器随任务复制，任务脱离 Skillpack 仓库仍可运行；Tela 分支不触发该检查。
- 禁止 VBScript；禁止把用户双击入口改成隐藏窗口/独立进程（那会导致用户看不到状态、也无法关窗全停）。唯一的独立进程路径是 agent 显式传 `--detach`：它仍写 `run.log` 便于查进度，且不改变双击入口的窗口绑定行为。
- **Tela 引擎（`project.json` 的 `engine: "tela"`、`tela_project` 指向的 `project.tela.json`）走同一对脚本**，启动器自动分支：不需要 ComfyUI、venv 与 `extra_model_paths.yaml`。缺省 `tela_transport=cli`，一图一段一进程，不需要 `tela serve`；`server` 通道按「`--base-url` > `TELA_BASE_URL` > `project.tela_server` > `policy.tela_base_url` > `127.0.0.1:8791`（旧 Tela 工程的 `server` / `base_url` 仅作迁移 fallback）」取地址，**起服前依次**：解析 checkpoint + quant（`tela_serve_args` 显式 > 工程记录 > `tools/tela_env.py resolve-ref2va` > 停止，绝不落发行包 preset）→ `tela_env.py check` 预检 → 端口占用检查，全过才拉起自己的 `tela serve --checkpoint … --quant …`（`tela_bin` > `TELA_BIN` > `PATH`；有 `tela_models` 就带 `--models`，再追加 `tela_serve_args`），日志→`tela-server.log`，打印 `tela serve 进程 pid=...` → 轮询 `/health` → `服务就绪` → 跑 Runner → `Runner 退出码=N` 并收掉自己拉起的服务；起不来时打印日志首个错误行并给对应处置。`tela_autostart: false` 表示只连接、不代为拉起。**windowed_long_video 只支持 cli**：server 的请求级窗口参数会被忽略。与 ComfyUI 分支同一纪律：**不做在线复用**，同一时间只应有一个 `tela serve`。
- **骨架一致性可脚本校验**：`python tools/verify_task_scaffold.py <任务目录> --fix`——三件套与 Runner 是否与模板逐字节一致、build 产物是否齐、提示词分隔标记与段对齐、模型路径是否任务内自带（Tela 任务不查 `extra_model_paths.yaml`）、任务根有无私造脚本；`--fix` 把可复制项从仓库补齐，其余违规人工处理。构建后与提交前各跑一次。
- **Tela 侧随任务走的两份文件**：`tools/tela_env.py`（探针）与 `tela/profiles.json`（权重能力目录）。构建时自动复制，`verify_task_scaffold.py --fix` 也会补；缺了探针启动器只能回落到仓库，换机就失效。
- **既有工程迁到 Tela 不重建**：`python tools/make_tela_view.py <任务目录> [--force]` 生成 `project.tela.json` 与模板副本，只搬结构、不读写提示词。

## 5. 回复输出模板（减少输出随机性）

- 每轮涉及生成时，末尾固定附「当前 API 与模型」块：工作流文件名 + UNET/LoRA/CLIP/VAE 文件名。Tela 引擎换成：Tela 模板文件名 + checkpoint / 量化 / LoRA 文件名 + 通道（server / cli）。
- 检查/汇报用固定表头：✅ 符合项 / ❌ 问题 / ⚠️ 建议，问题带段号与引用原文。
- 进度播报只看两处：`run.log` 尾部、`/queue` 的 running/pending 计数。Tela 引擎没有 `/queue`，看 `run.log` 里的 `tela进度` 行与 `tela-server.log`。

## 6. 构建配置（build-config）

- `task/build.py` 是模板（`templates/build.py` 原样复制，禁止手改，禁止自造构建脚本）；`task/build-config.json` 由 `python scripts/h3av.py config generate <工程> --write` 从段清单、提示词、音频、reference-map 与引擎能力事实生成，默认只检查。生成器缺事实会报错，不猜素材名/段数/时长/映射。
- 合同与字段说明：`skills/python-script-generator/references/build-config.md`；schema：`schemas/build-config.schema.json`（程序合同，不是复制模板）。测试夹具在 `tests/fixtures/build-config/`，不是工程模板。Tela 版由生成器从 `templates/tela/profiles.json` 与按 `generation_strategy.mode` 选中的 `templates/tela/tela-video-{ref2va|i2va|l2va|fl2va}.json` 生成 `skillpack://` 引用，不在配置里写机器路径；规则见 `skills/python-script-generator/references/tela-engine.md`。
- 模板产出 `workflow*.api.json`、`project.json`、`execution-policy.json`、`全部提示词合并.md` 与 `variants` 声明的 `project_<name>.json`；把 Runner 的提交前预检提前到构建期，末尾调用 `tools/final_format.py` 做输出格式检查（不再调用不存在的 `tools/gate.py check`）。
- 模板不做工作流拓扑编辑、不改提示词、不碰 `run_all.py`。需要新增节点的定制（如续接链）由 AI 直接编辑 API 文件后落盘。
- 只跑某几段：配置里写 `variants`，启动时 `一键启动.bat --config project_<name>.json`；或直接给运行参数 `--segments S01,S05` / `--from-seg S01 --to-seg S05`。Runner 不询问运行选项。

