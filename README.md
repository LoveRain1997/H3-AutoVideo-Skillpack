# H3 AutoVideo Skillpack

> AI 负责理解与生成，ComfyUI 负责执行，Runner 负责可靠调用与取回结果。

## 一句话使用教程

**一句话把素材发给 AI → AI 返回配置摘要和提示词 → 你点「启动脚本」→ 自动出片。**

```
┌─────────────────────────────────────────────────────────────┐
│ 你：                                                        │
│   做一段舞蹈 MV。图1：角色图.png；音乐：song.mp3；          │
│   工作流：我的工作流.api.json。按推荐。                     │
├─────────────────────────────────────────────────────────────┤
│ AI（标准返回）：                                            │
│   ├ 意图：舞蹈｜画幅：9:16｜1.0MP｜24fps                  │
│   ├ 当前 API：我的工作流.api.json                          │
│   │   模型：minimax_h3_...int8.safetensors（UNET）         │
│   │        DANCE-minimax-h3.safetensors（LoRA）            │
│   ├ 参考图：角色图.png（1 张）｜音频：song.mp3（11 段）     │
│   ├ 提示词产物：prompts/seg01.md … seg11.md                │
│   └ 待确认：变装段 / 对口型段                              │
│                                                             │
│   [ ▶ 点击启动脚本 ]                                        │
└─────────────────────────────────────────────────────────────┘
                              │ 点击后
                              ▼
        Runner 提交 ComfyUI → 逐段生成 → 自动合成 → output/merged.mp4
```

> 没明确说「启动」之前 AI 不会提交任务；需要改就把摘要里任一项告诉 AI。

## 它不做什么

- **不出图像分镜**：无宫格、关键帧图、视觉分镜图。短剧在角色/场景/道具图与剧情节段之后，必须先出**文字版导演镜头设计**（`task/director_plan.json`：戏剧场景 / 镜头 / 生成任务三层分开，一镜一 Job，由 `skills/drama-director` 用可检索的导演决策规则完成），再写提示词；舞蹈只做音乐分析/动作链/运镜/段计划/逐段提示词。
- **不实现执行引擎**：所有推理都交给本机 ComfyUI 的 HTTP API；互动小说启动器只提交 API 工作流并下载产物，不解析/执行 ComfyUI 图。
- **不硬编码节点 ID**：所有节点号来自当次工作流映射，换工作流要重新分析。
- **不扫局域网**：只探测本机与明确配置的服务地址。
- **互动小说不膨胀**：不做语音/BGM/好感度/背包/战斗/复杂动画，保持「读故事 + 点选分支 + 存档」的最小体验。

---

一套面向 MiniMax H3 的自动创作技能包，覆盖**四种创作模式**，由 AI 自动判断意图：

| 模式 | 你提供 | 产出 | 入口 |
|---|---|---|---|
| **舞蹈 MV**（dance） | 图片 + 音乐/歌词 + 自己的 ComfyUI 工作流 | 音乐分析 → 动作链/运镜 → 分段视频 → 合成 MV | `runner/run_all.py` |
| **短剧视频**（drama） | 小说/故事文本 + 工作流 | 角色/场景/道具图 → 剧情节段 → 导演镜头设计（一镜一 Job）→ 逐段视频 → 合成 | `runner/run_all.py` |
| **动作迁移**（motion_transfer） | 参考视频 + 角色/场景参考图 + Ref2VA 工作流 | 反推源片编舞 → ≤15s 分段定制提示词 → 换角色复刻 | `runner/run_all.py` |
| **互动小说**（galgame） | 小说/剧本（ComfyUI 生图工作流可选） | 可点击推进、带分支与存档的互动阅读游戏 | `galgame_launcher.py` |

视频三种模式共用同一条流水线：AI 判断意图、分析素材、设计分段、生成提示词与节点映射，用户只需准备素材和**自己导出的 ComfyUI API 工作流**，然后运行**一个脚本**。

**工作流永远是你自己导出的 API 参数模板**——本包不实现执行引擎、不独立运行工作流、不在脚本里硬编码节点 ID。

**互动小说模式走独立零依赖启动器**：Python 标准库本地服务 + 浏览器原生 UI，无需 Flask/Node/npm/Electron，也不写 `project.json`、不调 `run_all.py`。图片可由 ComfyUI 按玩家进度后台预生成（缺图先占位、完成后自动刷新，不打断阅读）；没有工作流时纯文字照样能玩。**只想先看 UI 效果**用 `--mock-images`，启动器会用标准库生成可辨识的占位背景/立绘（彩色渐变 + 透明人形剪影），无需 ComfyUI。详见 [GALGAME_MODE.md](GALGAME_MODE.md)。

> **DeepSeek Harness 用户**：本包可作为 DSH skill 直接安装（`install_dsh_skill.bat` / `.sh`，复制到 `~/.dsh/skills/`）；不需要 TS 插件。改造评估见 [DSH_PLUGIN_ASSESSMENT.md](DSH_PLUGIN_ASSESSMENT.md)。

---

## 目录

- [一句话使用教程](#一句话使用教程)
- [它不做什么](#它不做什么)
- [特性](#特性)
- [架构](#架构)
- [快速开始](#快速开始)
- [桌面启动器（双击运行）](#桌面启动器双击运行)
- [`project.json` 速览](#projectjson-速览)
- [命令参考](#命令参考)
- [服务发现](#服务发现)
- [输出与状态](#输出与状态)
- [目录结构](#目录结构)
- [文档索引](#文档索引)
- [常见问题](#常见问题)

---

## 特性

- **意图自动路由**：根据素材判断 舞蹈 / 短剧 / 动作迁移 / 互动小说；小说改编 + 音乐保持 短剧 主模式，用 `features.music_sync` 表达混合需求。判断不出就停下询问，不猜。
- **用户输入向导**：自动读取已上传素材与工作流参数，只问真正需要用户决定的字段，且给通俗选项、推荐值和默认值；支持「按推荐」。
- **工作流分析与适配**：沿连线验证输入/输出/参数，导出界面格式会自动转 API 格式；不确定就留空报错，不编造映射。
- **动作迁移反推协议**：参考视频先过五通道取证 + 复述确认门，动作/时间/不对称结尾全部忠于源片，≤15s 分段；不凭空创作动作。
- **互动小说零依赖运行**：Python 标准库本地服务 + 浏览器原生 UI；下一步/分支/route flags/3 存档槽/自动存档；`--mock-images` 一键生成占位图测 UI。
- **能力清单**：`--check` 生成 `workflow-capability.md`，列出画幅、清晰度、帧率、参考图槽位、音频、时长、字幕、对白的可调 / 固定 / 不支持状态。
- **断点续跑与幂等**：基于工作流哈希 + 提示词 + 素材 SHA 的指纹；`completed` 跳过、`submitted` 查 `/history` 续等、`intent`/`failed` 不盲目重投。
- **环境自举**：自动创建 `.venv`、按需安装依赖，不改系统 Python、不要管理员权限。
- **诚实失败**：`node_errors` 原样透出；CF 报完成但 `outputs` 为空视为失败；下载文件过小或非可解码视频不算成功。
- **可选歌词切分**：内置音频分析与歌词切分工具；无歌词、无音乐、无 ffmpeg 都能降级运行。

## 架构

```
视频模式（舞蹈 / 短剧 / 动作迁移）：
你的素材 ─┐
          ├─> AI（本包 skills）：判意图 → 分析素材 → 设计分段 → 写 project.json
你的工作流 ┘                                      │
                                                  v
                                          runner/run_all.py
                                                  │  HTTP /prompt + /history
                                                  v
                                      ComfyUI（唯一执行者）
                                                  │
                                                  v
                                assets/*.png → segments/Sxx.mp4 → output/merged.mp4

互动小说模式（galgame）：
你的小说/剧本 ─> AI：事实账本 → 角色/场景 → 路线图 → 节点/分支 → galgame.json
                                                        │
                                                        v
                                          galgame_launcher.py（纯标准库本地服务）
                                                          │  浏览器原生 UI
                          缺图占位 <── 后台预生成 ── ComfyUI（可选，按玩家进度）
```

## 快速开始

### 前置条件

> **完全新手？** 从零安装 ComfyUI + 插件 + 模型 + 工作流导出的完整步骤（含全部下载地址）见 **[COMFYUI_SETUP_GUIDE.md](COMFYUI_SETUP_GUIDE.md)**。跟着做一遍即可跑通随包默认工作流（`templates/minimax-h3-default-workflow/`，界面版 + API 版都自带）。

1. Python 3.9+（Runner 会自己建 `.venv`，无需管理员权限）。
2. 本机运行中的 ComfyUI，开启 HTTP API（默认 `http://127.0.0.1:8188`，用 `GET /system_stats` 能返回 JSON 即可）。**互动小说纯剧情/模拟图片模式不需要 ComfyUI。**
3. 视频模式还需要你自己的**生图工作流**和**视频工作流**（ComfyUI 中 **Export (API)** 导出的 JSON）。
   - **必须导出 API 格式，不要用普通的 Export**：API 格式顶层是节点字典 `{"1":{"class_type":...}}`；界面格式顶层是 `nodes`/`links` 数组，不能直接执行。区分方法与导出步骤见 [USAGE.md §2.1–2.2](USAGE.md)。
   - 工作流里必须有输出节点：`SaveImage` / `SaveVideo` / `VHS_VideoCombine` / `SaveAUDIO` 等。
   - 若给的是界面格式，Runner 会尝试转换，但转换后无可达输出节点仍会阻断，需回 ComfyUI 用 Export (API) 重导。
   - AI 会先问你「用哪份工作流 API」并教你导出；`examples/` 里的示例只演示格式，不能当你的执行工作流。
4. 可选：ffmpeg（在 PATH 中）。没有也能出分段视频，只是跳过合并。

### 视频模式（舞蹈 / 短剧 / 动作迁移）

1. **建任务目录**：把 `runner/run_all.py` 复制到你的任务目录，同时放入 `project.json`、`execution-policy.json`、`requirements-runner.txt`、`requirements-asr.txt`（可从 `config/` 或 `examples/drama/` 复制）。
2. **生成 `project.json`**：让 AI 按本包规则生成（推荐），或参考 `examples/drama/project.example.json` 手写。放入素材与两份工作流 JSON。
3. **先校验、再执行**：

```bash
python run_all.py --check                       # 只校验，不提交；生成 workflow-capability.md
python run_all.py                               # 全自动：资产图 → 分段视频 → 合成
python run_all.py --base-url http://127.0.0.1:8188   # 显式指定 ComfyUI 地址
python run_all.py --retry-failed                # 修复问题后重试上次失败的段
```

### 互动小说模式（galgame）

1. **生成 `galgame.json`**：把小说/剧本发给 AI，按 `skills/galgame-director` + `skills/galgame-runtime` 生成剧情节点、分支、资产计划与 `galgame.json`。
2. **先检查、再游玩**：

```bash
python galgame_launcher.py --check --project galgame.json          # 校验剧情数据
python galgame_launcher.py --project galgame.json                  # 正式启动（自动开浏览器）
python galgame_launcher.py --project galgame.json --mock-images    # 模拟图片测 UI，无需 ComfyUI
python galgame_launcher.py --project galgame.json --no-prefetch    # 只读剧情，不连生图
```

3. 接入真实生图（可选）：提供自己的 ComfyUI API 生图工作流，由 AI 分析出 `workflows/image_map.json`，启动器按玩家进度后台预生成图片。

> 视频模式详细图文步骤见 [USAGE.md](USAGE.md)；互动小说详见 [GALGAME_MODE.md](GALGAME_MODE.md)。

## 桌面启动器（双击运行）

不想写 `project.json`、只想**单个工作流直接跑一次**？用随包附带的 GUI 启动器：

| 文件 | 平台 | 用法 |
|---|---|---|
| `h3_launcher.py` | Windows / macOS 通用 | 纯标准库（tkinter + urllib），零第三方依赖 |
| `start_windows.bat` | Windows | 双击即可 |
| `start_macos.command` | macOS | 双击即可（首次需 `chmod +x start_macos.command`） |

**步骤**：双击启动器 → 选择你的 ComfyUI API 工作流 JSON → 点「载入表单」→ 修改提示词/参考图/音频/种子等输入 → 点「开始生成」。

- 表单**从工作流自动识别**（`PrimitiveStringMultiline`、`LoadImage`、`LoadAudio`、`RandomNoise`、各类 Loader 等），不需要手写映射。
- **比例/清晰度需确认**：`ResolutionSelector` 的 `aspect_ratio` / `megapixels` 是可调项（只有 `multiple` 固定）。比例候选从工作流 `object_info` 的 combo 读取；「确认比例/清晰度」按钮会弹出真实 combo 列表 + multiple=32 实测尺寸表，确认后写回表单，不显示工作流不支持的比例。
- 进度区实时显示：连接状态、`prompt_id`、等待秒数（每 15 秒刷新，含 CF 队列 running/pending）、完成耗时、产物文件名与 `/view` 链接。
- 只依赖 Python 标准库。Windows 用 `py -3` 或 `python`；macOS 用 `python3`。**推荐 python.org 官方安装包**（自带 tkinter）；Homebrew Python 可能缺 tkinter。
- 也可命令行直接运行：`python h3_launcher.py`。

> 启动器适合单次/交互式调用；批量、断点续跑、资产→分段→合成的完整流水线仍走 `run_all.py`。

## `project.json` 速览

必需字段：`image_workflow`、`video_workflow`、`image_map`、`video_map`、`assets`、`scenes`（`assets` 与 `scenes` 不能同时为空）。

| 字段 | 说明 |
|---|---|
| `mode` | 舞蹈 `dance` / 短剧 `drama` / 动作迁移 `motion_transfer`；**不接受 `hybrid`**，混合用 `features` 表达。缺省时 Runner 按素材推断 |
| `features` | `music_sync`、`dance_choreography`、`dialogue_lipsync`，布尔值 |
| `image_workflow` / `video_workflow` | 两份 API 工作流 JSON 的路径，相对任务目录解析 |
| `image_map` / `video_map` | 节点映射：`node` + `field` + `source` + 可选 `transform`；输出项 `image_output` / `video_output` 只需 `node` |
| `assets[]` | `id`、`kind`（`character`/`scene`/`prop`/`asset`）、`prompt`，可选 `file`、`refs[]`、`seed` |
| `scenes[]` | `id`、`prompt`、`seconds`（0.4 < 秒数 ≤ 15），可选 `ref_assets[]`、`ref_files[]`、`audio_file`、`file`、`seed`；动作迁移另有 `source_range`/`opening_state`/`ending_state` |
| `output` | `profile`、`aspect_ratio`、`megapixels`（或固定 `width`/`height`）、`fps`（当前固定 24）、`align` |
| `capabilities` | 工作流能力清单，由分析阶段写入；固定/不支持的字段不得映射注入 |
| `user_options` | 用户输入预检结论（来源、推荐、确认状态） |

可用的 `transform`：`none`、`seconds_to_frames_17k5`、`str`、`int`、`aspect_mp_to_width`、`aspect_mp_to_height`。

完整契约见 [schemas/project.schema.json](schemas/project.schema.json)，示例见 [examples/drama/project.example.json](examples/drama/project.example.json)；互动小说契约见 [schemas/galgame-project.schema.json](schemas/galgame-project.schema.json) 与 [examples/galgame/galgame.json](examples/galgame/galgame.json)。

## 命令参考

| 参数 | 作用 |
|---|---|
| `--check` | 只预检不提交；写 `run.log` 和 `workflow-capability.md`。不发现服务、不读写状态 |
| `--only-assets` | 只生成资产图，跳过视频段与合并 |
| `--only-videos` | 只生成视频段；要求被引用的资产图已存在；仍执行合并 |
| `--base-url URL` | 显式指定 ComfyUI 地址，优先级最高；不可达直接失败，不回退 |
| `--no-interactive` | CI 场景：发现服务失败或多服务时直接报错，不询问 |
| `--retry-failed` | 允许上次 `failed` 的段重新提交 |
| `--config FILE` | 指定项目配置文件，默认 `project.json` |

`--only-assets` 与 `--only-videos` 互斥。

互动小说启动器参数：`--check`（校验）、`--mock-images` / `--mock-force`（模拟图片）、`--no-prefetch`（不连生图）、`--base-url`、`--host` / `--port`、`--no-browser`。

## 服务发现

优先级：`--base-url` > `COMFYUI_BASE_URL` > `project.json.server` > `execution-policy.json` > 本机探测（含进程 `--port` 参数）> 交互询问。

健康检查为 `GET /system_stats`（3 秒超时）。发现多个服务且非交互时会要求用 `--base-url` 指定；选定后写回 `execution-policy.json`。

**服务没启动时不要只会提示用户手动开**：完整契约见 [`skills/python-script-generator/references/cf-server-bootstrap.md`](skills/python-script-generator/references/cf-server-bootstrap.md)（生成脚本/执行任务前必读）。三段式：① 检查在线；② 扫描本机 ComfyUI 安装目录，找到含 `main.py` 的那层，以**纯 server 模式无窗口后台拉起**（`python main.py --disable-auto-launch --port 8188`，Windows 用 `CREATE_NO_WINDOW | DETACHED_PROCESS`，禁止 VBScript），轮询 health 至多 240s；③ 仍失败才明确提示用户手动启动并给安装引导，绝不静默 fail。拉起日志写任务目录 `cf-server.log`。

停止任务时：终止本地 Runner + `POST /interrupt` + `POST /queue` body `{"clear": true}`（`DELETE /queue` 在 0.46 返回 405）。

## 输出与状态

```
project/
├── project.json                  # 配置与映射
├── run_all.py                    # 唯一脚本
├── execution-policy.json         # 服务地址与策略（运行时写回）
├── workflow-capability.md        # --check 产出：工作流能力清单
├── assets/{character,scene,prop}/*.png
├── segments/Sxx.mp4              # 分段视频
├── output/merged.mp4             # 合成视频（有 ffmpeg 时）
├── .run_state.json               # 断点状态（原子写入）
├── .venv/                        # 自举环境
└── run.log                       # 全程日志
```

状态取值：`completed`（目标文件存在且 >512B 才跳过）、`submitted`（查 `/history` 续等）、`intent`（提交意图已落盘但未拿到 id，**禁止盲目重投**）、`failed`（默认不重投，用 `--retry-failed`）、`unknown`（提交结果不确定，需人工确认）。状态文件损坏会备份为 `.run_state.corrupt.json` 并停机。

音频注入需要本机 ComfyUI 与 Runner 共享目录：在 `execution-policy.json` 中设置 `comfy_input_dir` 指向 ComfyUI 的 `input` 目录；远端 CF 无共享目录时明确报错。

## 目录结构

```
H3-AutoVideo-Skillpack/
├── SKILL.md                      # 技能包总纲：分工、意图路由、硬边界
├── EXPECTED_OUTPUT.md            # 强制交付契约
├── USER_INPUT_GUIDE.md           # 用户输入向导规则
├── README.md / USAGE.md          # 概览与教程
├── GALGAME_MODE.md               # 互动小说模式说明（含模拟图片测试）
├── galgame_launcher.py           # 互动小说启动器（纯标准库，零第三方依赖）
├── h3_launcher.py                # 桌面启动器（GUI，纯标准库）
├── start_windows.bat             # Windows 双击启动
├── start_macos.command           # macOS 双击启动
├── config/                       # 默认配置与依赖清单（含 galgame-defaults.json、shortdrama-defaults.json）
├── dance-quality-system/         # 舞蹈编排与质量评价体系（独立设计稿 v0.1，未接入现有路线）
├── schemas/                      # JSON Schema 契约（含 galgame 两个、director-plan）
├── examples/                     # drama / galgame / motion-transfer / image-only / ...
├── references/                   # 舞蹈、运镜、音乐证据、连续性、质量门、拉片规则等知识库
├── runner/run_all.py             # 视频流水线唯一脚本（内置 UI→API 转换与服务发现）
├── skills/                       # AI 子技能（含 galgame-director / galgame-runtime / drama-director）
├── tests/                        # 自动化测试（互动小说、Runner UI→API、提示词校验、drama-director）
└── tools/                        # workflow-tools、audio-lyric-splitter、提示词与导演计划校验、规则索引生成
```

## 文档索引

| 文档 | 用途 |
|---|---|
| [COMFYUI_SETUP_GUIDE.md](COMFYUI_SETUP_GUIDE.md) | **新手从零安装**：ComfyUI + 6 个插件 + H3 模型下载 + 工作流导出（含全部下载地址） |
| [USAGE.md](USAGE.md) | 手把手使用教程（推荐先读） |
| [SKILL.md](SKILL.md) | 技能包规则与意图路由 |
| [EXPECTED_OUTPUT.md](EXPECTED_OUTPUT.md) | 强制交付契约、目录与产物约定 |
| [GALGAME_MODE.md](GALGAME_MODE.md) | 互动小说模式：剧情数据、存档、后台预生成与模拟图片测试 |
| [docs/intro.mp4](docs/intro.mp4) | 项目介绍视频（47s · 晓辰中文配音 + 烧录字幕；由 [tools/intro-video-vf](tools/intro-video-vf/) 用 video-forge 渲染，`docs/subs.srt` 为字幕文件） |
| [USER_INPUT_GUIDE.md](USER_INPUT_GUIDE.md) | 用户输入预检与选项生成规则 |
| [skills/drama-director/SKILL.md](skills/drama-director/SKILL.md) | **短剧导演决策层**：剧本分析与镜头生成之间的摄影与剪辑规划（Scene / Shot / Job、镜头预算五问、导演评审 10 项）；短剧路线必读 |
| [dance-quality-system/README.md](dance-quality-system/README.md) | 舞蹈编排与质量评价体系（独立设计稿 v0.1，未接入现有路线）：六个可追溯的组件目录、合规门禁、100 分制评分 |
| [skills/python-script-generator/references/cf-server-bootstrap.md](skills/python-script-generator/references/cf-server-bootstrap.md) | **ComfyUI 服务生命周期**：三段式发现、未启动自动纯 server 拉起、停止接口；执行/停止任务前必读 |
| [skills/python-script-generator/references/per-segment-api.md](skills/python-script-generator/references/per-segment-api.md) | **每段不同 API**：段级 `video_workflow`/`video_map`、bool 开关意图识别、LoRA 加速/特效分类与关闭规则；多段项目必读 |
| [config/user-input-options.json](config/user-input-options.json) | 静态选项表 |
| [schemas/](schemas/) | 配置与分析的机器可读契约 |
| [examples/](examples/) | 各场景可运行样例 |
| [references/](references/) | 创作知识库 |

## 常见问题

**Q：`--check` 报错「映射不全」？**
`image_map` 至少要能定位 prompt 与 `image_output`，`video_map` 至少要能定位 prompt 与 `video_output`。节点号必须存在于你导出的工作流里，照 `examples/dynamic-workflow/` 的方法重新分析。

**Q：提示「工作流只有单参考槽，但本次给了 N 张参考图」？**
工作流里的 `LoadImage` 槽位不够。在 ComfyUI 里补参考图槽位并重新 Export (API)，再重新映射；Runner 不会改图。

**Q：视频段一直 `submitted`？**
正常情况 Runner 会查 `/history` 续等。若卡在 `intent` 或 `unknown`，说明提交结果不确定，请先到 ComfyUI 确认该 `prompt_id`，再人工清理 `.run_state.json`，不要直接重跑。

**Q：没有 `output/merged.mp4`？**
PATH 中没有 ffmpeg。Runner 会跳过合并但分段照常交付。装好 ffmpeg 后重跑即可。

**Q：`node_errors` 原样透出是什么意思？**
ComfyUI 拒绝了工作流，错误来自工作流本身（模型缺失、参数不匹配等）。Runner 不改写、不吞错，按原样打印前 1500 字符。

**Q：互动小说打开没有图片？**
图片由 ComfyUI 后台按进度生成，缺图时显示占位画面，完成后自动刷新；没配工作流时纯文字运行。想立刻看到带图的 UI 用 `--mock-images` 生成占位图（不是交付美术）。图片状态与指纹记录在 `.galgame_asset_state.json`。

---

遵循 [EXPECTED_OUTPUT.md](EXPECTED_OUTPUT.md) 的交付契约：**成功 = `/history` completed + 有视频产物 + 本地文件真实落盘**，三者缺一不可。
