---
name: h3-autovideo-skillpack
description: 统一创作 Skillpack（舞蹈 MV + 短剧视频 + Galgame 视觉小说，AI 自动判断意图）。视频模式由用户提供素材；执行引擎二选一——ComfyUI（用户自带 API 工作流，AI 分析/设计/映射）或 Tela（包内单节点参数模板，Runner 直连引擎）；单文件 Runner 调用 HTTP API 产成分段与合成视频；Galgame 使用独立零依赖 Python 标准库启动器 + 浏览器原生 UI，可选 ComfyUI 后台图片预生成。不出图像分镜（短剧必出文字版导演镜头设计）、不实现执行引擎、不硬编码节点 ID。
---

# H3 AutoVideo Skillpack（舞蹈 + 短剧 + Galgame 统一包）

> **AI 必读入口：`AGENT_START_HERE.md`。** 任何任务先读它，再由 intent-router 分流到对应任务路线（G0–G8 仅适用于舞蹈创作）；本文件只是能力总览。违反首读顺序 = 本次任务不合格。

## 仓库根解析协议（SKILLPACK_ROOT）

安装到 DSH 的 skill 只有 `SKILL.md`，其引用的 `references/`、`schemas/`、`tools/`、`runner/` 仍在源仓库。解析顺序固定：

1. **本会话工作区**若就是源仓库（存在 `AGENT_START_HERE.md` + `runner/run_all.py`）→ 直接用工作区根，不需标记文件。
2. 否则读取 `<DSH skills 根>/h3-autovideo-skillpack/SKILLPACK_ROOT`（安装脚本写入的一行绝对路径）= 仓库根 `ROOT`。
3. 所有相对引用按 `ROOT/<path>` 解析，例如 `ROOT/references/source-library/...`、`ROOT/tools/validate_prompts.py`、`ROOT/skills/<name>/SKILL.md`。
4. 标记文件缺失或路径失效 → 明确告知用户"知识库不可达，请重新运行安装脚本或提供仓库路径"，**不得凭记忆补写知识内容**。

**核心分工**：AI 负责理解与生成；执行引擎（ComfyUI 或 Tela）负责执行；Runner 负责可靠调用与取回结果。
ComfyUI 路线下，工作流永远是**用户自带的 API 参数模板**；Tela 路线下用的是包内单节点参数模板（`templates/tela/`），因为 Tela 是独立引擎、不经过 ComfyUI。两条路线本包都不实现执行引擎、不独立运行工作流。

## 两种执行引擎（视频，二选一）

| | ComfyUI | Tela |
|---|---|---|
| 是什么 | 节点式生成平台，用户自带 API 工作流 | MiniMax-H3 的原生推理引擎，一个可执行文件 |
| 工作流 | 用户提供，AI 分析后写映射 | 不需要；用包内模板 `templates/tela/`，`skillpack://` 引用、`set_inputs` 改参数 |
| 安装引导 | `COMFYUI_SETUP_GUIDE.md`（可经确认后自动安装） | `TELA_SETUP_GUIDE.md`（只读探针 `tools/tela_env.py check` 出清单，用户确认后手动下载，不自动安装） |
| 规则 | `skills/workflow-adapter`、`references/workflow-to-api.md` | `skills/python-script-generator/references/tela-engine.md` |
| 覆盖范围 | 视频、资产生图、Qwen2.1 生图 | 仅 Runner 的舞蹈 / 短剧 / 动作迁移三条视频路线 |

怎么选：用户指定 > 本机只装了一种就用那种 > 都没有或都有时列出准备成本让用户选（`FIXED_PIPELINE.md` P0 第 6 项）。段计划、提示词、参考图权责、`task/build-config.json`、Runner、一键启动在两种引擎下相同；换引擎只改 `engine`、模板、映射三处。

## 新手环境引导（缺失时强制触发）

用户是第一次用、不会装 ComfyUI、或本机缺 H3 插件/模型时，按 `COMFYUI_SETUP_GUIDE.md` 完整引导（安装 → 插件 → 模型 → 工作流导出 → 验证，含全部下载地址）；随包默认工作流在 `templates/drama-default-workflow/`。用 Tela 引擎而本机没有 `tela` 或缺权重时，按 `TELA_SETUP_GUIDE.md` 引导（先跑只读探针 `python tools/tela_env.py check`，缺失清单经用户明确同意后才下载）。**禁止**只说"请自行安装"。服务生命周期另见 `skills/python-script-generator/references/cf-server-bootstrap.md`（Tela 部分见同目录 `tela-engine.md` 第 7 节）。

## 用户私有资料层（可选，P0 每次询问）

用户可能有自己的 LoRA 触发器、私有提示词写法、私人锚点图，需在生成深层 H3 提示词前学习，但**不得进入本公开仓库**。协议见 `PRIVATE_LAYER.md`，建立模板见 `templates/private-layer/`。默认不启用；每次任务开场询问，用户确认并给路径后才按方向加载。

## 知识使用红线（2026-12-03 用户实锤：跨段重复动作）

- **每条动作必须有出处**：在 `references/source-library/dance-motion-chain-h3-Rev1.14.md` 定位到条目编号 + 「来源」行，并写入 `task/knowledge_trace.json`。写不出处方的自创动作词（side-step groove / shoulder-shimmy 等）不得进 H3 正文。
- **动链层全片零重复**：用 `task/choreography.json` 的 `used_chains` 台账登记，下一段选链前先查。持续律动（A1）单独标 `floor_layer`，不计入去重。
- **加强 skill 引用、减少自我发挥**：编排顺序、候选比较、门禁退回、参考图权责一律按 `AGENT_START_HERE.md` 与各 skill 执行，不得凭记忆自创流程。
- **短剧镜头决策必须有出处**：每个镜头的戏剧动机与运镜动机写入 `task/director_plan.json`；用到的导演规则以 `rule_id` 记录（索引 `skills/drama-director/references/rule-index.json`，原文在 `references/source-library/lapian-research/`）。规则原文与编号不进 H3 正文。

## 工作流 API 确认（条件门，仅在真正执行生成时才触发）

**先判断意图，再决定是否要工作流**——工作流 API 不是全局前置门槛：

| 用户实际需求 | 是否需要 ComfyUI 工作流 |
|---|---|
| 图片分析（`image_only`）、视频反推/动作迁移（`motion_transfer` 的取证与设计阶段） | 不需要（只有最终出片才需要视频 API） |
| 只要 H3 提示词、编舞/运镜/分段设计 | 不需要 |
| 生成角色/场景图片 | 需要对应**生图**工作流 |
| 真正生成视频（提交 Runner） | 需要**视频**工作流 |
| Galgame 纯文本运行 | 不需要 |

只有当用户要求**实际执行**对应生成任务时，才索取其自带的工作流 API JSON（不许拿包内示例或记忆中的工作流冒充）。详细询问文案、两种 JSON 的区分方法与导出步骤见 `USER_INPUT_GUIDE.md §0.5`。**执行引擎是 Tela 时不向用户索取任何工作流**：视频用包内模板，映射写法见 `skills/python-script-generator/references/tela-engine.md`；生图仍然走 ComfyUI。

- 用户给的若是**界面格式**（顶层有 `nodes`/`links`）：如实告知，用 `tools/workflow-tools/ui_to_api.py` 转换并核实输出节点；无可达输出节点即阻断，让用户回 ComfyUI 用 **Export (API)** 重导。
- 只有 API 格式的映射才能写进 `project.json`；换工作流/重导出后必须重新 `--check`，不复用旧节点映射。

## 意图自动判断（AI 第一步必做）

| 用户信号 | 意图 | 走的路径 |
|---|---|---|
| 小说/故事文本；强调角色、场景、道具；没有音乐诉求 | **drama** | `novel-to-assets`：小说→角色/场景/道具+剧情节段 → 图工作流出资产 → `drama-director`：戏剧节拍/调度/片型/镜头设计/时间预算 → `task/director_plan.json`（一镜一 Job，不出图像分镜）→ 逐 Job 提示词 → 视频工作流出段 |
| 图片 + 音乐/歌词；强调舞蹈、卡点、编舞、运镜 | **dance** | `music-analysis` + `dance-director` + `h3-camera-director` + `video-segment-planner` → 逐段提示词 → 视频工作流 |
| 小说改编 + 音乐/歌词 | **drama 主模式 + 功能开关** | `mode=drama`、`features.music_sync=true`（必要时 `dance_choreography=true`）；段计划带 beats/歌词卡点；镜头设计同样先走 `drama-director`，不出图像分镜。音乐不得把显式 drama 改成 dance |
| **用户给参考视频 + 要反推/动作迁移/复刻/换人/只换角色不改动作** | **`motion_transfer`** | `skills/video-reverse`：五通道取证 → 复述确认门 → 片型分流 → ≤15s 分段 → 每段定制 H3（Ref2VA 含 `ref_videos` 槽）→ 视频工作流 → 合成 |
| 小说/故事文本 + 想要可点击推进、有选择分支和存档的互动阅读体验 | **`galgame`** | `skills/galgame-director` + `skills/galgame-runtime`：原文事实账本 → 角色/场景设定 → 路线图 → 节点对话/分支 → 资产计划 → `galgame.json` + `galgame_launcher.py`；零依赖本地 UI，可选 ComfyUI 后台预生成图片 |
| 两者都判断不出 | 停下询问用户 | **不许猜** |

视频意图把判断结果写进 `project.json` 的 `"mode": "dance" | "drama" | "motion_transfer"`（**hybrid 不是第三种 mode**，混合用 features 表达）；Runner 只在 mode 缺失时按素材特征兜底推断。**Galgame 意图使用独立 `galgame.json`，不伪造 `project.json`、不调用 `run_all.py`**。

## 5. Galgame 专用流程

互动文字/视觉小说走 `skills/galgame-director/SKILL.md` + `skills/galgame-runtime/SKILL.md`：先生成 Canon Ledger（原文事实账本）、角色/场景设定、路线图、节点台词与分支、视觉资产计划，再生成 `galgame.json`。默认只提供下一步、分支选择、route flags、3 个手动存档槽与自动存档；UI 用 Python 标准库本地服务 + 浏览器原生 HTML/CSS/JS，无第三方依赖。

- **零依赖启动**：`python galgame_launcher.py --project galgame.json`；检查用 `--check`。
- **模拟图片测试**：`python galgame_launcher.py --project galgame.json --mock-images`（加 `--mock-force` 覆盖）。用标准库 `zlib/struct` 手写占位 PNG（可辨识渐变背景 + 透明立绘），无需 ComfyUI 即可打开 UI 测试对话框、分支、存档全流程；菜单显示「模拟图片测试模式」。详见 `GALGAME_MODE.md §10`。
- **真实生图**（可选）：AI 分析用户自带 ComfyUI API 生图工作流，产出 `image_map.json`；启动器按玩家进度后台预生成，缺图先占位、完成后自动刷新，不弹窗打断阅读。没有工作流时纯文字/已有图片照样能玩。

## 用户输入易用性（强制）

生成 `project.json`、提示词或执行脚本前，必须先完成用户输入预检（完整规则见 `USER_INPUT_GUIDE.md`，静态选项见 `config/user-input-options.json`）：

1. **按需索取工作流 API**（条件门，见 §0.5）：仅当用户要实际生成图片/视频时索取对应工作流；分析类/只要提示词/视频反推设计阶段/Galgame 纯文本不索取。索取时教会用户区分界面工作流与 API 工作流、如何用 Export (API) 导出；再自动读取已上传的素材元数据，不要求用户重复填写可自动获取的信息。
2. 将设置分为：AI 自动确定、工作流固定、需要用户选择、可选高级设置。
3. 任何需要用户选择的字段，必须提供通俗选项、明确推荐、默认值和选择影响；禁止裸问技术参数。
4. 比例和分辨率先按发布用途提出推荐，再从本次工作流实际可用值中生成选项；用户不直接猜像素。
5. 工作流固定或不支持的参数应显示固定/不可用，不得列为可选，也不得静默忽略用户选择。
6. 舞蹈模式与短剧模式必须分别使用对应的输入选项；短剧混合音乐时保持 drama 主模式，音乐同步作为 feature。
7. 用户可回复「按推荐」或「全部自动」接受建议；AI 不得重复询问已经明确或已自动确定的字段。
8. 输出执行配置前，必须展示设置摘要，并校验比例、尺寸、FPS、时长、参考图槽位、音频能力彼此一致。
9. 所有建议值必须标识其来源：包内默认、工作流允许值、素材推断或创作建议；不得把建议冒充实际支持。

## 共享骨架（两意图共用）

1. `skills/cf-workflow-analyzer` / `skills/workflow-adapter`：分析用户导出的 API 工作流（界面格式先纠正），沿连线验证输入/输出/参数，写映射；确认不了就留空报错，不编造。
2. `runner/run_all.py`：**唯一 Python 文件**，内置 UI→API 转换器 + ComfyClient + TelaClient（`tela serve` 的 HTTP 通道与 `tela render` 的命令行通道）+ 渲染 + 状态机 + 服务发现 + 环境自举 + ffmpeg 合成。
3. `EXPECTED_OUTPUT.md`：**强制交付契约**（职责边界/流程/输出分级/幂等诚实边界/环境自举/目录结构）——不是可选建议。
4. `DANCE_PROMPT_COMPLIANCE_AUDIT.md`：**舞蹈提示词定稿前强制审核**（动作库链/三层结构/十要素/时间窗容量/动作运镜 1:1 共享时间码/转场钩子/参考图职责/帧数诚实/官方字段，10 项全过才可定稿；缺动作库诚实降级）。审核层是知识库与最终提示词之间缺失的中间设计层。
4b. `skills/video-reverse/SKILL.md`：**动作迁移反推强制协议**（反推七铁律/五通道取证/能力门控/事实三态/复述确认门/片型分流/≤15s 分段/参考权责分离）。凡涉及参考视频复刻或换人，必须先反推再写提示词，禁止凭空创作动作。
4c. `skills/drama-director/SKILL.md`：**短剧摄影与剪辑规划强制层**（SD1 戏剧节拍 → SD2 空间与人物调度 → SD3 片型 → SD4 镜头设计 → SD5 时间预算与分段 → SD6 评审）。`mode=drama` 没有 `task/director_plan.json` 且导演评审未全过，不得写最终提示词；一个 Job 只承载一个真实镜头，装不下就拆段，不压缩。
5. `USER_INPUT_GUIDE.md` + `schemas/` + `config/` + `examples/`：用户向导、契约与可运行样例；`tools/`：内置 workflow-tools 与 audio-lyric-splitter（歌词可有可无）。
6. `--check` 输出 `workflow-capability.md`（工作流能力清单：比例/清晰度/帧率/参考图槽位/音频/时长/字幕/对白的可调-固定-不明状态）与输出配置摘要（比例/MP/最终宽高/FPS/来源），供用户核对。

## 用户侧极简操作

```
python run_all.py            # 无交互任务执行：资产图 → 分段视频 → 合成视频
python run_all.py --check    # 只校验不提交
python run_all.py --base-url http://127.0.0.1:8188   # 显式指定服务（优先级最高）
python run_all.py --engine tela                      # 显式指定引擎（缺省读 project.json 的 engine，再缺省 comfyui）
python run_all.py --segments S01,S05                 # 只跑这几段（也可用 --from-seg / --to-seg）
python run_all.py --rest-every 3 --rest-minutes 10   # 每 3 段释放显存休息 10 分钟
python run_all.py --shutdown                          # 全部目标段完成且合并产物就绪后关机（缺省关）
```

服务发现（ComfyUI）：CLI > `COMFYUI_BASE_URL` > `execution-policy.json` > 本机探测 > 交互询问。**仅当用户要求实际提交生成任务时**：服务没启动才按三段式自动拉起——完整契约见 `skills/python-script-generator/references/cf-server-bootstrap.md`（真正执行 ComfyUI 任务前必读；工作流分析/提示词设计阶段不读不启动）：检查在线 → 扫本机 `main.py` 目录并以纯 server 模式拉起（`--disable-auto-launch`，禁止 VBScript）→ 仍失败才提示用户手动启动；日志落任务目录 `cf-server.log`。
服务发现（Tela）：通道由 `execution-policy.json.tela_transport` 决定（`server` 缺省 / `cli`）；地址 `--base-url` > `TELA_BASE_URL` > `project.json.server` > `execution-policy.json` > `http://127.0.0.1:8765`；可执行文件 `tela_bin` > `TELA_BIN` > `PATH`；连不上直接报错、不做交互询问。服务由任务目录的一键启动脚本代为拉起，日志落 `tela-server.log`。详见 `skills/python-script-generator/references/tela-engine.md`。
依赖自举：`.venv` 自动创建、`requirements-runner.txt` 自动安装、`requirements-asr.txt` 按需安装；不改系统 Python。
FFmpeg 缺失只跳过合并，分段照常交付。

## 硬边界

- **脚本是 AI 生成的产物模板，不是通用工具**（详见 `EXPECTED_OUTPUT.md` 职责边界节）：AI 读用户发来的工作流并把 API 图作为产物存进任务目录，构建配置 `task/build-config.json` 引用它；`task/build.py` 是从 `templates/build.py` 原样复制的模板，禁止手改，也禁止自造构建脚本。**禁止**在脚本里做运行时选工作流、`--workflow` 参数、上传提醒、内嵌 UI→API 转换——这些都是 AI 生成时该做掉的。执行期由用户决定的是跑哪份工程文件（`--config`）、是否静默（`--silent`，仅 agent 代跑）与运行层参数（段范围 / 段间休息 / 完成后关机 / 画幅 / 清晰度）；Runner 不弹交互询问这些选项。
- **一段一 API**：`scenes[].video_workflow` / `scenes[].video_map` 可覆盖顶层默认，允许单图段/双图段/参考视频段/不同 LoRA 开关段各用各的工作流；换 API 必须重写该段映射，指纹按段计算。分析 API 时必须输出 bool 开关意图与 LoRA 分类（加速类默认保留，特效类询问是否关闭），规则见 `skills/python-script-generator/references/per-segment-api.md`。
- `completed` / `submitted` / `intent` / `unknown` / `failed` 状态分明；提交前写意图、拿到 id 后写回；不确定就不重投。
- 执行完成但 outputs 空 = 诚实失败；`node_errors` 原样透出。
- **任务资料不进仓库，skill 只吸收写作经验**：临时脚本、补丁、验证脚本、诊断报告，以及用户的原始剧本、台词、字幕，一律放会话工作区；仓库内只放有测试、有文档接入、已登记 `PACKAGE_MANIFEST.json` 的正式文件；提交前逐项核对 `git status`，按显式路径添加。

## 用户确认门（2026-12-04 用户实锤，强制）

- **素材路径不得自行猜测**：用户没明确给出图片/音频/工作流的路径时，必须询问并让用户确认；**禁止**自行到任何本地目录或历史任务里挑一张图当作「图 1」。即使用户说「只输入图 1」，也必须先复述「图 1 = 哪个具体文件」并得到确认。
- **生成前必须停一次**：提交任何脚本/ComfyUI/Tela 任务之前，必须向用户输出本次配置摘要——使用的 API 工作流文件名与工作流/模型名称（至少 UNET/LoRA/CLIP 文件名；Tela 引擎则是 Tela 模板名与 checkpoint / 量化 / LoRA 文件名、通道）、参考图路径、音频路径、分段计划、提示词产物路径——并等待用户明确确认。**用户没有明确要求运行，就不得启动脚本或提交任务。**
- **当前 API 必须显式告知**：每轮准备阶段都要说清「当前用哪份 API / 哪个工作流 / 哪些模型文件」，不能只在 project.json 里记着。
- 用户要求停止时，除了终止本地 Runner，还要调用 ComfyUI `/interrupt` 并清空队列，避免后台继续烧显存。清队列的正确接口是 `POST /queue` 且 body 为 `{"clear": true}`；`DELETE /queue` 在 ComfyUI 0.46 返回 405，不要使用。Tela 引擎的停止契约不同：停 Runner → 删除还在排队的任务（`DELETE /v1/videos/{id}`，执行中的删不掉）→ 关启动窗口；详见 `FIXED_PIPELINE.md` P7。
