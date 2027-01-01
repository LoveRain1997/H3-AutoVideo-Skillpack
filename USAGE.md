# H3 AutoVideo Skillpack 使用教程

## 只读排查和审核依据

`python scripts/h3av.py check --project P --stage all --json` 汇总声明范围内的静态诊断，相同问题列出受影响阶段，不写门禁状态、不启动生成。先用 `project apply` 提交创作字段，按 `task advance` 的停止原因处理。段计划由编译器派生，确认引擎只写工程配置，保留旧创作文件中的引擎声明用于冲突检查。

视频的 `audit-basis` 在 `basis_components` 中给出创作、提示词、执行三种实时指纹。先确认每个 Job 的实际参考槽、模型和窗口安排再送审。执行精度或窗口对提示词的约束改变时复核，路径等价规范化、锁定状态和帧数取整只复验工程。舞蹈及短剧的独立调用证据要求见 [审核协议](core/quality/review-protocol.md)。无可信宿主保留草稿，不能只补回执。


## Windows 桌面工作台 0.3

短剧工程在「提示词 → 整集节奏风格」中预览、保存或撤销整集偏好。需已有 task/drama/drama-plan.json，选择写入 episode_engine.rhythm_preference（也支持直接输入自定义/混合策略文本）。未指定时由总导演结合作品决定，程序不自动选择审美；可在顶层 director_intent 或 episode_engine.style_brief 记录混合要求，例如“正剧表演，短剧推进”。已有剧本与提示词不会自动改写，保存后按新风格复核设计、重新生成 Job 上下文、审核并构建。

如果本机已有 `dist\H3Studio.exe`，双击可浏览已登记工程。也可以点「打开工程」选择含 `project.json` 的目录，或从终端运行 `.\dist\H3Studio.exe --project "D:\视频工程"`。原有 `H3AutoVideo.exe` 仍是命令行启动器。

- 在工程库按名称、路径或引擎搜索。选择分段后，可查看参数目录、来源和已编译的提示词。
- 点击画幅和像素预算，再点「预览变更」。顶部显示运行预览，估算宽高复用 Runner 的计算。右侧分段参数保留原工程数据。工作流另有尺寸控制、超分或覆盖时，估算值可能与最终成片不同。点「还原」或刷新重新读取原配置。
- 在「分段参数」中点击绿色名称修改当前 Job。模型有目录选项时可从下拉框选择，已安装、登记并启用的 LoRA 可调强度。在「提示词」中点「编辑提示词源文件」，保留 Markdown 标题和 H3 BODY。源文件须能从构建计划唯一定位到工程 prompts 下。仅有编译结果时可浏览提示词。
- 点「校验修改」后才能「保存源文件」。参数写入 task/build-config.json 的当前段，提示词写入对应 Markdown。保存后可在同一弹窗点「撤销保存」，关闭弹窗后不提供历史撤销。原文件副本保存在工程 task/.studio-undo 下，可能包含完整提示词，分享工程时请留意。遇到版本冲突请取消并重新打开。
- 保存后按原流程重新检查并构建，已编译工程和视频保持原样。源文件校验不代表模型兼容、LoRA 授权或执行前检查通过。画幅和像素预算仍仅预览。
- 「素材」按需加载工程内参考图缩略图和音频路径。界面使用 Slint 软件渲染，按需调用本地 Python CLI，不启动模型、引擎或常驻 Python 服务。
- 顶部「检查与任务」可运行环境诊断（doctor --strict）、核对已落盘参数（inspect），或单独运行构建前、执行前检查（build / run --preflight-only）。检查可能更新工程门禁记录，不编译、不提交生成。阻断时查看报告中的文件、原因和修复动作。静态检查不能验证实时引擎、显存或画质。
- 「任务与日志」默认显示最新任务，可切换任务 ID。「刷新」读取当前状态和最近日志（最多 80 行、64 KiB），再次点击「任务与日志」重新获取列表。只对当前工程内进程仍存活、状态允许的任务提供控制，确认时重新核对快照。暂停在段边界生效，继续可能立即占用 GPU，停止超过 30 秒可能终止进程树。请求发出后请刷新核对，直到 Runner 确认。此界面不创建或重跑任务。
- 从源码构建需要 Windows x64、Rust MSVC、Visual Studio C++ 生成工具、Windows SDK 和可运行 Skillpack 的 Python。运行 `powershell.exe -NoProfile -File apps\studio\build.ps1`。首次构建需要下载锁定的 Rust 依赖。EXE 只在本机 dist 生成，仍需仓库和 Python。可用环境变量 `H3_SKILLPACK_ROOT` 指定仓库，`H3_STUDIO_PYTHON` 指定解释器完整路径。

## 按目标选择入口

下面命令在 Skillpack 根目录执行，`P` 代表工程路径。带空格的路径加双引号。

| 目标 | 命令 | 结束位置 |
|---|---|---|
| 查看工程 | `python scripts/h3av.py inspect --project P` | 显示路线、阶段、配置、上次能力解析、工作流和输出来源 |
| 比较其他配置 | `python scripts/h3av.py inspect --project P --config project.test.json` | 只读所选配置 |
| 参数中心 | `python scripts/h3av.py params show --project P --job S01` | 当前配置、已编译值、来源、可改层与影响 |
| 查看原始目录 | `python scripts/h3av.py params list --project P` | 参数目录 |
| 查某段的生效值 | `python scripts/h3av.py config show P --job S01` | 显示分层配置 |
| 试构建 | `python scripts/h3av.py project run P --dry-run` | 到构建试跑为止 |
| 只构建 | `python scripts/h3av.py project run P --build-only` | 写入编译产物 |
| 执行前核对 | `python scripts/h3av.py run --project P --preflight-only` | 验证能力、阅读、交付和格式，止于 Runner 启动前 |
| 运行已编译工程 | `python scripts/h3av.py project run P --generate-only` | 实际执行 |
| 构建后运行 | `python scripts/h3av.py project run P` | 实际执行 |

### 先试改，再决定是否保存

以下示例在 Skillpack 根目录运行。将 P 换为工程路径，S02 换为已有段编号。先用参数中心确认该工作流的可写键，例如 `sampler.steps`。

```powershell
python scripts/h3av.py inspect --project "P" --run-arg=--segments=S02 --run-arg=--megapixels=1.2
python scripts/h3av.py params show --project "P" --job S02 --parameter sampler.steps
python scripts/h3av.py config set "P" sampler.steps 14 --layer job --job S02 --preview
```

这三条命令都只读。第一条按 Runner 的实际优先级计算本次范围、输出、休息、关机和超分。第二条核对指定段的工作流和已编译覆盖。第三条在内存中修改账本，列出前后值及来源。去掉 `--preview` 才会写入构建配置，再用 `project run "P" --build-only` 编译，重新查看已编译值。批量试改可将 `--job S02` 换为 `--from S02 --to S05`。工程策略控制项按单段或工程级修改。

`params show` 可加 `--json`。没有账本映射的节点标记只读。指定 `--run` 仅预览该运行编号的账本覆盖。正式运行时，`task/last-run.json` 的 execution 记录实际选择的段、工作流、配置和参数来源。生成完成状态另看任务结果。

启动菜单改动只用于本次。工程已声明清晰度和段间休息时，回车沿用工程值。完成后关机需在交互菜单明确选择。长期修改先查参数目录，再用 `config set P 参数名 值 --layer job --job S01` 写入并重新构建。看日志中的实际配置、输出来源、逐段工作流，核对是否有启动覆盖。新模板在工程内支持 `一键启动.bat --preview`，旧工程先用仓库的 inspect。


> **本文面向人类读者**（从零跑通一条视频的操作教程）。AI 执行任务时不需要通读本文件：按 `SKILL.md` 的读法索引与 `AGENT_START_HERE.md`，只读当前任务真正需要的文件。

本教程面向第一次使用的用户，从零跑通一条视频。先读 [README.md](README.md) 了解整体定位；遇到问题直接看[第 9 节排错](#9-排错)。

---

## 0. 先理解这件事的分工

刚开始最容易误解的一点：**这个包不会替你执行工作流**。

| 角色 | 负责什么 |
|---|---|
| **你** | 提供素材（图片、音乐、歌词）；用 ComfyUI 时还要提供你自己导出的两份 API 工作流（用 Tela 时不需要工作流） |
| **AI**（本包的 skills） | 判断意图、分析素材、设计分段、写提示词；先写 `task/model-plan.json` 选模型路线，再写 `task/build-config.json` 的引擎映射；`project.json` 由构建模板生成 |
| **Runner**（`run_all.py`） | 自动建环境、找到引擎服务、提交任务、等结果、下载产物、合成视频 |
| **ComfyUI** 或 **Tela** | 执行者，真正跑模型出图/出视频（二选一，见 1.5） |

所以流程是：**素材 + 工作流 → AI 选模型路线并生成配置 → 你跑一个脚本 → 拿到视频**。

> 本教程的 1–9 节主线是 ComfyUI 路线。视频也可以改用 **Tela 引擎**（不需要工作流）：看 1.5 与 [TELA_SETUP_GUIDE.md](TELA_SETUP_GUIDE.md)，后面的建目录、生成配置、校验、运行、续跑步骤都一样。

---

## 1. 环境准备

### 1.1 Python

需要 **Python 3.9+**。正式生成通过统一执行入口在任务目录准备 `.venv` 并安装实际所需门禁、Runner 与可选 ASR 依赖，**不会改系统 Python，也不需要管理员权限**。

统一入口检查实际生成解释器；首次正式执行可能创建 `.venv`，依赖已满足则不安装。日志留在 `.pip_gate.log` / `.pip_runner.log` / `.pip_ASR.log`。只读预检不修改环境；显式 `H3AV_PYTHON` 由用户管理。

### 1.1.1 接入外部 ComfyUI 视频工作流

### 接入外部 ComfyUI 视频工作流

```powershell
python scripts/h3av.py workflow "用户工作流.json" --intake "工作流核对"
python tools/setup_comfyui.py plan --preset plugins --workflow "工作流核对/workflow.api.json"
```

1. 使用空闲的新目录。优先导入 ComfyUI 开发者模式导出的 API。UI 文件会先转换，原件不变。多个保存节点时加 `--output-node 节点ID`，选择范围只用于分析，提交前仍需隔离非目标保存节点。文件可能包含本机路径、示例提示词或凭据，先清理凭据，接入产物仅保存在本机。
2. 阅读 `workflow-analysis.json` 的 warnings 和 review_required。退出 0 只表示报告生成成功。blocked 表示有待处理问题，degraded 表示仍需核实。检查实际连线、有效开关、每条 LoRA 路径、目标输出、素材空槽和权重来源。对照 `workflow.api.json` 确认平台节点定义。插件检查只按已登记的类名建议来源，未知类不自动下载。
3. 由 workflow-adapter 将 video_map_draft 核实为工程映射。多图按业务职责填 image_input_slots 和文件名 match。检查所有条件分支是否收到相同绑定，尤其是多路采样。原工作流自算帧数时仅注入秒数，分清首轮分辨率、隐空间放大和最终超分。
4. 仅使用审核后的提示词直通生成。遇到 T8 等提示词优化插件时停止接入，不安装、不调用、不提交含此类节点的图。保留用户原件。
5. 先在内存用不同占位值逐个验证映射。再按正常工程流程进行 capability discover、resolve、decisions-check、platform、build 和 run --preflight-only。静态报告不替代任何授权、执行回执或实际成片验收。

已有 ComfyUI 只想补工作流插件时，用 `python tools/setup_comfyui.py plan --preset plugins --workflow "工作流.json"` 预览。可加 `--root` 指定便携版目录。具体操作见 [按工作流检查插件](COMFYUI_SETUP_GUIDE.md#已有-comfyui先查工作流用到的插件)。

### 1.2 ComfyUI

用你惯用的方式启动 ComfyUI。默认地址 `http://127.0.0.1:8188`。验证方式：

```bash
curl http://127.0.0.1:8188/system_stats
```

能返回 JSON 就说明 API 可用。

如果你的 ComfyUI 用了别的端口（例如 `--port 18999`），Runner 会尝试从本机进程命令行里识别 `--port` 参数；更省事的做法是直接显式指定：

```bash
python run_all.py --base-url http://127.0.0.1:18999
```

### 1.3 ffmpeg（可选）

用于把分段视频合成 `output/merged.mp4`。安装后确保在 PATH 中：

```bash
ffmpeg -version
```

Tela 合并时查看日志中的「视频流未重编码」或「重编码，CRF 16」。单段带 AAC 的兼容 MP4 直接复制文件。多段 H.264、yuv420p、恒定整数帧率、时间基和编码参数一致且音轨布局相同时，优先复制视频流，多段音频单独拼接并编码为 AAC，纯静音片段补静音。混合音轨、不同帧率或复制校验失败时统一重编码。分辨率冲突仍会停止。字幕烧录和超分会另行处理画面。ComfyUI 合并仍用 CRF 20。

找不到 ffmpeg 时只交付分段，合并文件记录为空，不自动关机。如需后续超分或字幕处理，会提示合并未完成并停止。

### 1.4 音频注入的额外要求

如果 `scenes[].audio_file` 不为空，Runner 会把音频复制到 ComfyUI 的 `input` 目录再注入工作流。因此你必须在 `execution-policy.json` 里配置共享目录：

```json
{
  "base_url": "http://127.0.0.1:8188",
  "auto_discovery": true,
  "interactive_fallback": true,
  "extra_candidates": [],
  "comfy_input_dir": "<这台机器上 ComfyUI 的 input 目录，从运行中的服务确认>",
  "note": "仅在有音频注入时必填；路径因安装方式而异（Desktop 版通常是 %LOCALAPPDATA%/Comfy-Desktop/ComfyUI-Shared/input，便携版是安装目录下的 input），禁止照抄任何示例值"
}
```

远端 ComfyUI 没有共享目录时，Runner 会明确报错——这是设计上的诚实边界，不会假装成功。

### 1.5 改用 Tela 引擎（可选）

Tela 是 MiniMax-H3 的另一个执行引擎：一个可执行文件加量化权重，不经过 ComfyUI，**你不需要准备任何工作流**。适合不想搭工作流、或想用它的量化权重的人。只覆盖舞蹈 / 短剧 / 动作迁移三条视频路线；生图仍走 ComfyUI。

1. **装引擎、下权重**：按 [TELA_SETUP_GUIDE.md](TELA_SETUP_GUIDE.md) 操作。让 AI 代劳时，它先跑只读探针列出缺什么，**你同意后才开始下载**（50 系 16GB 默认 Tela 原生 `minimax-h3-ref2va-nvfp4`（仅 Ref2VA），40 系 / AMD / 24GB+ 用 INT8 融合主干 `…_b25-49-int8`，8 GB 显存用 `…_w6a8`；文本编码器默认 heretic int8，必须 `text=int8`）。
2. **确认环境**：`python tools/tela_env.py check` 退出码为 0（在 Skillpack 仓库根目录运行）。
3. **任务里怎么配**：工程创建时已写 `"engine": "tela"`；写段清单、提示词、音频和 `reference-map.json` 后，运行 `python scripts/h3av.py config generate <工程目录> --write`，生成器会从包内 Tela 能力定义与模板写入 `workflows` / `video_map`，并从探针结果或现有配置保留 `tela_bin` / `tela_models`。不再复制任何 `examples/build-config.*` 配置；测试夹具也不会进入正常流程。规则见 [tela-engine.md](skills/python-script-generator/references/tela-engine.md)。
4. 双击任务目录的 `一键启动.bat`，选择工程配置。启动器显示锁定引擎和工程参数。段范围菜单输入 0 可退出。Tela 通道由 `execution-policy.json` 的 `tela_transport` 决定，`cli` 直接调用命令行，`server` 连接或启动服务。
5. **不需要 1.4 的音频目录配置**，也不需要任务里的 `extra_model_paths.yaml`：Tela 直接读你给路径的文件。

---

## 2. 准备两份 API 工作流

这是整个流程里最容易出错的一步。

### 2.1 先分清你手上的是哪一种 JSON（最重要）

**这一步搞错，后面全白做。** ComfyUI 能导出两种文件，只有第二种能被 Runner 执行：

| | 界面工作流（普通 Export） | API 工作流（Export **(API)**） |
|---|---|---|
| 用途 | 在画布里打开继续编辑连线 | 直接提交给 ComfyUI 执行出片 |
| 内容 | 顶层是 `{"nodes":[...], "links":[...]}`，带坐标和连线 | 顶层就是节点字典 `{"1":{"class_type":...,"inputs":{...}}}` |
| 能否直接跑 | 不能 | 能 |
| 常见文件名 | `workflow.json` | `xxx.api.json` |

**三秒判断**：记事本打开 JSON，看到 `"nodes"` / `"links"` → 界面格式；看到 `"1": {"class_type": ...}` → API 格式。

### 2.2 导出 API 的步骤

1. 在 ComfyUI 里搭好工作流，先跑一次确认出片，画布里要有保存/输出节点（`SaveImage` / `SaveVideo` / `VHS_VideoCombine` 等）。
2. 菜单 **Workflow → Export (API)**（部分版本在 File 菜单，或需先在设置里开启 **Dev Mode** 才显示该选项）；**不要选普通的 Export**——那是界面格式。
3. 命名并保存：生图工作流 → `image.api.json`，视频工作流 → `video.api.json`。
4. 若导出后提示缺输出节点：回画布补上保存节点重新导出，不要指望 Runner 猜。

拿到界面格式也不必慌：Runner 内置 UI→API 转换器会尝试纠正，但**转换后若无可达输出节点会直接失败**，仍需按上面第 2 步重新导出。包内有独立转换器 `tools/workflow-tools/ui_to_api.py` 可先离线检查。

> **转换器 widget 顺序**　ComfyUI UI 节点的 `widgets_values` 与 inputs 的 widget 槽位可能包含隐藏或已连线的占位。遇到 HTTP 400 的 `value_not_in_list`，按节点输入定义核对转换后的 COMBO 值。
> **强制**：转换后、提交前必须用 `/object_info` 逐节点校验所有 COMBO 值在合法 options 内；不合法就按 UI 原值或 object_info 默认值修正 API 产物。Runner 的 `validate_combos()` 已在提交前做此拦截（报错会指名节点/字段/合法值），但 AI 生成产物时就该先用 object_info 校验一遍，别等运行时才发现。

> AI 会先问你「用哪份工作流 API」，并把上面这套区分和导出方法讲清楚；请把导出的 API 文件随素材一起提供，不要用包内 `examples/` 的示例当执行工作流。

### 2.3 必须有输出节点

导出的 API JSON 里必须至少有一个保存节点，否则任务跑完也拿不到文件。Runner 认识这些输出类：

`SaveImage`、`SaveVideo`、`VHS_VideoCombine`、`SaveAUDIO`、`SaveWEBM`、`SaveAnimatedWEBP`、`SaveAnimatedPNG`

> 真实案例：有用户从 UI 导出的工作流里有 `VHS_VideoCombine`，但 API 导出把它丢了，结果只剩悬空的 `VAEDecode`。这种情况要回 ComfyUI 补上 `CreateVideo` + `SaveVideo` 后重新导出，而不是指望 Runner 偷偷改图。参见 `examples/dynamic-workflow/README.md`。

### 2.4 记下节点号

打开导出的 JSON，记下这几类节点的 ID：

- 提示词输入节点（例如 `PrimitiveStringMultiline`）
- 种子节点（例如 `RandomNoise`）
- 时长节点（例如 `PrimitiveFloat`）
- 参考图节点（`LoadImage`）
- 音频节点（`LoadAudio`，如果有）
- 输出节点（`SaveImage` / `SaveVideo`）

这些 ID 会写进 `project.json` 的 `image_map` / `video_map`。**节点 ID 只在当次导出的工作流里有效**，换工作流必须重新映射。

如果你觉得手工找节点太麻烦，可以让 AI 按 `skills/cf-workflow-analyzer/` 的规则分析工作流，产出 `workflow-analysis.json` 和 `workflow-capability.md`。参考 `examples/dynamic-workflow/workflow-analysis.json`。

---

## 3. 建立任务目录

新工程由 `python scripts/h3av.py project create <目录> --template <route>` 建立最小骨架，只包含必要配置、提示词与素材登记；不复制公共 Python 脚本副本：

```
my-video/
├── project.manifest.json         # 项目身份 / 素材登记 / 用户确认
├── task/build-config.json        # 构建配置（由 config generate 生成/核对）
├── prompts/                      # 实际 H3 提示词
├── task/                         # 路线创作 JSON 与配置
├── reference/ 或 inputs/         # 实际参考素材
├── project.json / workflow*.api.json / execution-policy.json  # h3av build 产物
└── segments/ output/ runs/       # h3av run 产物
```

> **重要**：共享 Runner 是 `runner/run_all.py`，通过 `--project-root <工程>`（或 `H3AV_PROJECT_ROOT`）显式定位工程，所有素材、工作流、日志、状态与输出都写入该工程；不需要也不允许把 `run_all.py` 复制到工程目录。命令统一用 `h3av build --project <工程>` / `h3av run --project <工程>` 或脚本显式传入 `--project-root`。

---

### 3.5 确认比例与清晰度（必读，来自 9:16 写真舞蹈 MV 实战）

**清晰度默认不需要用户或 AI 填 MP**：新工程 `output.megapixels` 写 `"auto"`（或不写），Runner 会按引擎（Tela / ComfyUI 各自策略）+ 硬件档位（当前 16GB 档）+ 每个实际生成任务时长自动计算。启动前只需确认**画幅比例**；只有用户明确要固定值时才指定 MP。规则：

1. **候选只能来自本次工作流**：读 `object_info` 里 `ResolutionSelector` 的 `aspect_ratio` combo；工作流不支持的比例不展示。`megapixels` 是数值范围（如 0.1–16），`multiple` 才是工作流固定值。
2. **用本表把 MP 翻译成尺寸**（`multiple=32` 实测，16:9；9:16 时宽高互换）。不要让用户直接猜像素：

| megapixels | 16:9 输出 | 9:16 输出（宽高互换） |
|---|---|---|
| 0.2 | 608 × 352 | 352 × 608 |
| 0.3 | 736 × 416 | 416 × 736 |
| 0.4 | 864 × 480 | 480 × 864 |
| 0.5 | 960 × 544 | 544 × 960 |
| 0.6 | 1056 × 608 | 608 × 1056 |
| 0.7 | 1152 × 640 | 640 × 1152 |
| 0.8 | 1216 × 672 | 672 × 1216 |
| 0.9 | 1280 × 736 | 736 × 1280 |
| 0.98 | 1344 × 768 | 768 × 1344 |
| 1.0 | 1376 × 768 | 768 × 1376 |
| 1.2 | 1504 × 832 | 832 × 1504 |
| 1.5 | 1664 × 928 | 928 × 1664 |
| 1.8 | 1824 × 1024 | 1024 × 1824 |
| 2.0 | 1920 × 1088 | 1088 × 1920 |

3. **选择依据**：提示词/发布渠道写 9:16 → 推荐 `9:16 (Portrait Widescreen)`；清晰度默认智能，仅当用户明确要固定时才按「预览/均衡/高清」档从本表选值。用户答「按推荐」即用推荐项，不再追问。
4. **比例+MP（或 `auto`）作为一组**写入 `project.json.output`，Runner 会把它纳入指纹；改动后触发重跑，不会拿旧分辨率产物冒充。

### 3.6 智能清晰度与分段分辨率

清晰度是工程执行参数，不是导演设计参数。默认启用智能清晰度：由 Python 根据生成引擎、硬件环境和实际生成任务，从该引擎的 Provider Profile 读取策略并自动选择分辨率；支持全局固定清晰度及单段覆盖；测试模式使用统一低清晰度策略。AI 不填 MP、不算分辨率，全部入口共用 `tools/resolution_policy.py` 一个解析器。

| 用法 | 写法 |
|---|---|
| 智能清晰度（默认） | 不写 / `output.megapixels: "auto"` |
| 全局固定清晰度 | `--megapixels 1.0` 或 `output.megapixels: 1.0` |
| 本次单段覆盖 | `--segment-mp S03=1.5 --segment-mp S08=0.8` |
| 工程单段持久化 | 构建配置 `scenes.overrides.S03.megapixels: 1.5` |
| 测试模式 | `--test-mode` |

- 优先级：测试模式 > 本次单段覆盖 > 本次全局固定 > 工程单段 > 工程固定 > 工作流固定尺寸 > 引擎智能策略。
- 只有智能清晰度会在明确资源不足时自动降档，且只改分辨率（Prompt/Seed/FPS/时长/参考/采样不变）；固定值、测试模式、工作流固定尺寸遇到 OOM 原样失败。
- 旧工程已明确保存数字 `output.megapixels` 的保持原行为；要切回智能模式用 `--megapixels auto` 或 `config set output.megapixels auto`。
- 不同段可用不同 MP；最终拼接自动统一画幅/宽高/FPS/编码。
- 查看当前推荐档位用 `h3av inspect` / Studio（动态读取 Provider Profile）；策略数值只在 Tela 与 ComfyUI 各自的 Provider Profile 维护，Markdown 不复制。
- 示例：`python scripts/h3av.py run --project P -- --megapixels 1.0 --segment-mp S03=1.5`，低成本试跑加 `--test-mode`。

### 实战经验（写真舞蹈 MV 十段）

- **音频注入**：本机 CF 的 `LoadAudio` 文件也可经 `POST /upload/image` 上传（multipart、overwrite=true），上传后文件名出现在 `object_info/LoadAudio` 的 combo 里——不需要共享 input 目录也能跑（远端 CF 同样适用）。
- **多参考图**：H3 节点 `ref_images.ref_image_N` 是 COMFY_AUTOGROW_V3（max 9）。工作流导出件常只有 `ref_image_0`；需要第二张图时按 prefix 加 `ref_images.ref_image_1` 指向另一个 `LoadImage` 节点即可。第一段双图（蹲姿主参考+站立比例），后续段只传站立图——这种"只有一张图时传哪张"的细节必须写进分段计划，不能全段统一。
- **进度可见**：长任务（345 帧×10 段）会跑十几分钟以上，启动窗口必须每 15 秒打印一次进度与 CF 队列状态，不能静默等待；命令行与一键启动都要有。
- **启动器**：Windows 双击工程根/工程内的 `一键启动.bat`（调 `templates/start_gen.ps1`），不要用 VBScript 隐藏窗口——用户需要看到进度与日志。

---

## 4. 生成模型方案与构建配置

### 4.1 推荐方式：让 AI 生成

把本包作为 skill 提供给 AI，让它按 `SKILL.md`、`USER_INPUT_GUIDE.md` 和 `core/quality/route-units.json` 的规则先生成 `task/model-plan.json` 与 `task/build-config.json`，再由共享 CLI 构建 `project.json`。AI 会：

1. 自动读取你上传的素材和工作流 JSON，不重复问你能自动获取的信息；
2. 判断意图（dance / drama），写进 `mode`；
3. 按发布用途推荐画幅、清晰度、FPS、时长，并标注每个建议的来源；
4. 分析工作流，写出 `image_map` / `video_map`；
5. 输出配置前展示设置摘要供你确认。

你可以直接回复「按推荐」或「全部自动」接受建议。

### 4.2 手写方式

从 `examples/drama/project.example.json` 复制一份改。最小可用结构：

```json
{
  "mode": "drama",
  "image_workflow": "image.api.json",
  "video_workflow": "video.api.json",
  "image_map": {
    "prompt": {"node": "1", "field": "text"},
    "seed": {"node": "2", "field": "noise_seed"},
    "image_output": {"node": "9"}
  },
  "video_map": {
    "prompt": {"node": "1", "field": "text"},
    "seed": {"node": "2", "field": "noise_seed"},
    "seconds": {"node": "3", "field": "value", "transform": "seconds_to_frames_17k5"},
    "video_output": {"node": "8"}
  },
  "defaults": {"seed": 336, "fps": 24},
  "output": {"aspect_ratio": "16:9", "megapixels": 0.4, "fps": 24},
  "assets": [
    {"id": "char_lin", "kind": "character", "prompt": "a woman, full body",
     "refs": ["reference.png"]}
  ],
  "scenes": [
    {"id": "S01", "prompt": "she opens the door", "seconds": 10,
     "ref_assets": ["char_lin"]}
  ],
  "merged_file": "output/merged.mp4"
}
```

### 4.3 关键字段说明

**`mode`（意图）**

| 值 | 含义 | 走的路径 |
|---|---|---|
| `dance` | 图片 + 音乐/歌词，强调舞蹈、卡点、编舞、运镜 | 音乐分析 → 编舞 → 运镜 → 段计划 → 逐段提示词 |
| `drama` | 小说/故事文本，强调角色、场景、道具 | 小说 → 角色/场景/道具图 + 剧情节段 |
| 省略 | Runner 按素材推断：有 `audio_file`/`music`/`lyrics_file` → `dance`；有 character/scene/prop 资产 → `drama` | 都判断不出就报错 |

**不要写 `mode: "hybrid"`**。小说改编 + 音乐的正确写法是：

```json
{"mode": "drama", "features": {"music_sync": true}}
```

`features` 的三个开关：`music_sync`、`dance_choreography`、`dialogue_lipsync`（都是布尔值）。

**`assets[]`**

- `id`：唯一标识，供 `scenes[].ref_assets` 引用
- `kind`：`character` / `scene` / `prop` / `asset`
- `prompt`：生成这张资产图的提示词，不能为空
- `refs[]`：参考图路径（相对任务目录），必须真实存在
- `file`：输出路径，缺省 `assets/{kind}/{id}.png`

**`scenes[]`**

- `id`：段号，例如 `S01`；产物固定为 `segments/S01.mp4`
- `prompt`：该段视频提示词，不能为空
- `seconds`：0.4 < 秒数 ≤ 15（超过会预检失败）
- `ref_assets[]`：引用资产 id；`ref_files[]`：额外参考图路径
- `audio_file`：该段要用的音频（需要 `comfy_input_dir`）

**`image_map` / `video_map`**

映射项的格式：`{"node": "节点号", "field": "字段名", "source": "来源键", "transform": "转换"}`

- `node` 和 `field` 必需；`source` 缺省为映射项的键名
- 输出项 `image_output` / `video_output` 只需要 `node`
- 常用 `transform`：`seconds_to_frames_17k5`（秒→帧）、`aspect_mp_to_width`、`aspect_mp_to_height`、`str`、`int`
- 多参考槽用 `placeholder_field`，例如 `ref_image_{i}`，Runner 会逐槽注入
- 不确定就留空——预检会明确报错，Runner 不会瞎猜

**`output`**

`aspect_ratio` + `megapixels` 是一组，推导出宽高并对齐；不能同时写「9:16」又写死「832×480」。新工程 `megapixels` 推荐写 `"auto"`（智能清晰度，见 §3.6）；写数字则全部任务固定该 MP。`fps` 当前固定 24。

> 注意：`timeout_s` / `poll_s` 现在从配置生效。Tela 缺省不设等待上限（`timeout_s` 留空/0 即无上限），显式写正数才设上限；ComfyUI 缺省仍为 3600 秒，`poll_s` 缺省 2 秒。

---

## 5. 先校验（`--check`）

正式跑之前**强烈建议先校验**：

```bash
cd my-video
python run_all.py --check
```

`--check` 会：

- 校验 `project.json` 结构、映射完整性、素材是否存在、段时长范围；
- 在终端打印输出配置摘要（画幅/清晰度/最终宽高/帧率）；需要完整能力清单时运行 `h3av capability context --project P`，不自动生成管理文档；
- 写 `run.log`；
- **不发现 ComfyUI 服务、不提交任务、不写状态文件**。

核对输出配置摘要：如果某项显示「固定」或「不支持」，就不要在 `project.json` 里把它当可调参数映射。

预检失败会一次性列出所有问题（最多显示前 12 项），例如：

```
预检失败（3 项）：
  - S01: 参考图不存在：reference.png
  - S02: seconds=40 超过普通短片段单窗上限，已切换/要求 windowed_long_video 连续窗口生成（不提供单窗长视频）
  - char_lin: prompt 为空
```

改完再 `--check`，直到通过。

---

## 6. 正式运行

```bash
python run_all.py
```

首次运行大致会经历：

1. 合同通过后由统一执行入口准备并验证生成解释器；
2. 发现 ComfyUI 服务（CLI > 环境变量 > 配置 > 本机探测 > 询问）；
3. 生成资产图到 `assets/{character,scene,prop}/`；
4. 逐段生成视频到 `segments/Sxx.mp4`；
5. 有 ffmpeg 则合成 `output/merged.mp4`。

全程日志写入 `run.log`，每条带 `[HH:MM:SS]` 前缀。

### 6.1 常用变体

```bash
# 只生成资产图（先看看角色/场景图对不对）
python run_all.py --only-assets

# 资产图已就绪，只生成视频段（仍会尝试合并）
python run_all.py --only-videos

# 显式指定 ComfyUI 地址
python run_all.py --base-url http://127.0.0.1:8188

# CI / 无人值守：发现服务失败就报错，不等待输入
python run_all.py --no-interactive

# 修复问题后重试上次失败的段（一键启动.bat 每次启动已自动恢复，无需手动加此参数）
python run_all.py --retry-failed

# 用别的项目配置
python run_all.py --config project-drama.json

# 只跑某几段
python run_all.py --segments S01,S05

# 每 3 段释放显存休息 10 分钟
python run_all.py --rest-every 3 --rest-minutes 10

# 全部目标段完成且合并产物就绪后关机（缺省关）
python run_all.py --shutdown
```

`--only-assets` 与 `--only-videos` 不能同时给。运行层参数（段范围 / 休息 / 关机 / 画幅 / 清晰度）的优先级是 **启动参数 > `project.json` 的 `runtime` 块 > 包默认值**；段范围只决定提交哪几段，不改段上的提示词 / 参考图 / 音频 / 时长。

### 6.2 环境变量

```bash
COMFYUI_BASE_URL=http://127.0.0.1:8188 python run_all.py --no-interactive
```

`COMFYUI_BASE_URL` 优先级低于 `--base-url`，高于配置文件；不可达时会继续尝试其他来源。Tela 路线对应的环境变量是 `TELA_BASE_URL`（服务地址）、`TELA_BIN`（可执行文件）、`TELA_MODELS`（模型目录）；Tela 路线不做服务探测与交互询问，连不上直接报错。

### 6.3 看参数、改配置（命令行）

工程里有哪些参数、本机装了哪些模型、怎么改某个参数——都在命令行里做，**界面（以后做的 Qt）也调的是这些命令**，所以不装界面也能完整操作。在 Skillpack 仓库根目录运行：

```bash
# 登记这个工程（登记信息写在用户数据目录，不进工程目录）
python scripts/h3av.py project add E:/work/proj
python scripts/h3av.py project show E:/work/proj

# 这个引擎到底有哪些参数（来自真实模板槽位 / 真实工作流节点）
python scripts/h3av.py params list --project E:/work/proj
# 本机装了哪些模型与 LoRA
python scripts/h3av.py models list --engine tela
# 账本与目录对不对得上（退出码非 0 = 有错）
python scripts/h3av.py params check --project E:/work/proj

# 改参数：四层覆盖（Run > Job > Target > 项目默认 > 引擎默认）
python scripts/h3av.py config set E:/work/proj sampler.cfg 1.2 --layer project
python scripts/h3av.py config set E:/work/proj sampler.cfg 0.9 --layer job --job S09
# 看当前生效值与来源
python scripts/h3av.py config show E:/work/proj --job S09
```

改完重新构建即可生效（`python scripts/h3av.py build --project <工程>`），构建期会拿参数目录反查一遍：参数不存在只警告；模型值不在推荐/已装清单里且找不到本机文件才构建失败，自定义模型只要把文件放到模型目录或给出存在的本机路径就能直接使用。每条命令都支持 `--json`，方便脚本或界面直接读。完整说明见 [references/parameter-catalog.md](references/parameter-catalog.md)。

---

## 7. 断点续跑

Runner 把每个资产图、每个视频段的提交意图和结果记录在 `.run_state.json`，用「指纹」判断是否同一任务。指纹包含：工作流哈希 + 映射哈希 + 提示词 + seed + 分辨率配置 + 参考图 SHA + 音频 SHA。

| 状态 | 行为 |
|---|---|
| `completed` | 目标文件存在且 >512 字节才跳过；否则重新提交 |
| `submitted` | 有 `prompt_id` 就查 `/history` 续等，不重复提交 |
| `intent` | 提交意图已落盘但没拿到 `prompt_id` → **禁止重投**，报错要求人工确认 |
| `failed` | 交互重跑与**一键启动脚本**（每次启动自动注入 `--retry-failed`）自动重试；只有直接调用 Runner 的静默代跑才需手动带 `--retry-failed` |
| `unknown` | 提交结果不确定 → 报错要求人工确认 |

处理方式：

- 卡在 `intent` 或 `unknown`：去 ComfyUI 确认对应 `prompt_id` 是否真的提交了，再人工编辑 `.run_state.json` 清理该条目。
- 状态文件损坏：Runner 会备份成 `.run_state.corrupt.json` 并停机，防止重复提交。
- 改了提示词、seed、比例、MP 或参考图：指纹变化，该段会重新生成——这是预期行为。

---

## 8. 典型场景

### 8.1 舞蹈视频（图片 + 音乐）

1. 准备一张角色参考图和一段音乐；
2. `mode` 设为 `dance`（或省略让 Runner 从 `audio_file` 推断）；
3. 让 AI 走 `music-analysis` → `dance-director` → `h3-camera-director` → `video-segment-planner`，产出带 beats / 字位的段计划；
4. 新工程用 `task advance . --json` 进入设计。需要原文时用 `task next . --section sources --json` 或 `reading page`。
5. 在 `video_map` 里把 `audio_input` 映射到工作流的 `LoadAudio.audio`；
6. 配好 `comfy_input_dir`，运行 `python run_all.py`。

有歌词时可用 `tools/audio-lyric-splitter/` 做歌词切分；歌词未校对会标为草稿，不会当正式依据。

### 8.2 短剧视频（小说改编）

1. 提供小说文本；AI 走 `novel-to-assets`，产出角色/场景/道具资产与剧情节段（只定「演什么」，不出图像分镜）；
2. `mode` 设为 `drama`；
3. AI 走 `drama-director`：导演命题 → 故事/观众建模 → 表演/调度/摄影协同设计 → Scene→Shot→Job 编排（Scene 权威七轨时间轴，含声音事件），产出 `task/drama/drama-plan.json`（每个短剧 Job 对应一个 Shot，同一长镜可跨 Job。时长与切镜取舍见[短剧导演](skills/drama-director/SKILL.md)）。**计划写完跑 `python scripts/h3av.py check --project . --stage design`，提示词全部写完跑 `--stage prompts`**：BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，PASS 才算阶段完成；创作与评审不设批准前置；
4. 逐 Job 落笔，独立文字评审按[审核政策](REVIEW_POLICY.md)按需调用。
5. 满意后 `python run_all.py --only-videos` 生成分段。

### 8.3 小说 + 音乐

`mode` 保持 `drama`，加 `"features": {"music_sync": true}`。音乐不会把显式 drama 改成 dance。

### 8.4 多参考图

参考 `examples/multi-reference/reference-map.example.json`，用 `reference-map` 描述每个角色的参考图，`video_map` 里用 `placeholder_field` 逐个注入槽位。参考图数量不能超过工作流实际槽位数。

---

## 9. 排错

| 报错 / 现象 | 原因 | 处理 |
|---|---|---|
| `文件不存在：...project.json` | 未传项目根，或项目尚未构建 | 用 `h3av build --project <工程>` 构建，并用 `--project-root <工程>` 调用共享 Runner |
| `映射不全：video_map.prompt / video_map.video_output` | 节点映射缺失 | 重新分析工作流，补齐 `node` 和 `field` |
| `映射字段不存在` 并列出实际字段 | `field` 写错 | 按列出的实际字段名改 |
| `工作流只有单参考槽（5.image），但本次给了 2 张参考图` | 槽位不够 | 在 ComfyUI 里补 `LoadImage` 槽位后重新 Export (API) |
| `CF 拒绝工作流（node_errors 原样透出）` | 工作流自身问题（缺模型、参数不匹配） | 按原样打印的错误去 ComfyUI 里修 |
| `CF 报完成但 outputs 为空` | 输出节点悬空 | 检查工作流是否真的有 `SaveVideo` 等输出节点 |
| `history outputs 无可用产物` | 产物类型不匹配 | 视频段只接受 videos：工作流末端必须是 `SaveVideo`（VHS_VideoCombine 的 gifs 键不被接受） |
| `未发现 ComfyUI 服务` | 服务没起或端口不对 | 启动 ComfyUI，或用 `--base-url` 显式指定 |
| `发现多个服务` | 本机多个 ComfyUI | 用 `--base-url` 指定其一 |
| `处于 unknown，禁止盲目重投` | 提交结果不确定 | 查 `/history` 确认 `prompt_id`，人工清理状态 |
| `上次失败（...）` | 上次 `failed` | 交互重跑自动重试；agent 代跑加 `--retry-failed` |
| `comfy_input_dir 未配置或无效` | 有音频但没配共享目录 | 按 [1.4 节](#14-音频注入的额外要求)配置 |
| 没有 `output/merged.mp4` | PATH 里没有 ffmpeg | 安装 ffmpeg 后重跑；分段视频不受影响 |
| `下载文件不是可解码视频` | ffprobe 校验失败 | 检查工作流的输出格式，Runner 拒绝写坏文件 |

**成功判定**：`/history` 报 completed + 有视频产物 + 本地文件真实落盘，三者缺一不可。

---

## 10. 更多资料

- [README.md](README.md) — 项目概览与命令速查
- [TELA_SETUP_GUIDE.md](TELA_SETUP_GUIDE.md) — Tela 引擎：安装、权重与验证引导
- [skills/python-script-generator/references/tela-engine.md](skills/python-script-generator/references/tela-engine.md) — Tela 路线的模板、映射与通道规则
- [机器产物合同](core/quality/route-units.json) — 实际产物与阶段依赖（唯一机器权威）
- [项目产物说明](core/quality/deliverables.md) — 产物职责阅读说明
- [SKILL.md](SKILL.md) — AI 侧规则与意图路由
- [USER_INPUT_GUIDE.md](USER_INPUT_GUIDE.md) — 用户输入向导
- [schemas/project.schema.json](schemas/project.schema.json) — 完整配置合同
- [examples/](examples/) — 各场景样例
- [references/](references/) — 舞蹈编排、运镜、音乐证据、连续性、质量门等知识库

### 当前视频执行范围

`design_only` / `prompts` 不允许构建或启动生成；`build` 允许构建（含 dry-run），不允许生成或生成预检；`generate` 允许进入执行预检，仍需实际平台核对与用户授权。前台 project run、后台 task start/rerun、build/run 和直接调用工程内构建器/Runner 均校验当前声明。实际重跑在归档或删除旧产物前检查范围、引擎许可及编译前置条件；独立 reset 仍为显式归档/删除操作。dry-run 重跑只报告计划。预检不代表后续构建或生成必定成功。

## 升级已有工程（v0.30.0）

1. 检查活动任务，按实际状态停止或完成；备份旧工程、配置、成片及用户修改。升级不自动迁移或删除这些文件。
2. 更新完整源仓库。用 `install --target` 装过标准卡片的宿主按 HOST_ADAPTERS.md 核对冲突并重装，重启后用 skill-source 核对实际来源。
3. 用 `python scripts/h3av.py task next P --json --brief` 查实际下一步。按分区命令获取 recovery 和 sources，先核对 recovery_context 原样工程要求、素材职责、历史决定及实际母稿位置；required_reads 必须补读，历史记录不等于当前验证或新的授权。用户新增的已确认硬要求更新原有 creative_context.user_requirements，不另建恢复文件。缺少或冲突的 delivery_scope 先按用户目标协调声明。只有从未选择引擎的新工程才可首次选引擎；已有工程保持原选择。
4. 旧 engine-lock/v1 不支持原位自动转换；无法恢复当前有效锁时另建同引擎工程，复用经过核对的创作材料。不得手填虚假确认、跳过门禁或强行改引擎。
5. 纯设计/提示词可止于对应交付；实际执行需重新检查受影响的设计与提示词摘要、能力发现/解析/决策、平台及编译回执。实际执行始终使用 Skillpack 当前共享脚本（显式 `--project-root`）；生成前重新确认实际执行授权。旧输出保留不清除。

开发者验证使用 `python scripts/h3av.py test`；离线冒烟不等于真实生成或独立审核通过。

## 写词前核对、变更同步和完整交付

先在工程草案确定引擎和工作流，再用 `python scripts/h3av.py capability render-plan --project P` 查看 output_contract 与实际分窗建议。画幅若不匹配先处理，未确认时不批量写词。以下命令均接在 `python scripts/h3av.py` 后。

| 场景 | 操作 |
|---|---|
| 调整画幅和像素预算 | `config set P output.aspect_ratio 9:16 --preview` 或 `config set P output.megapixels 1.0 --preview`（`auto` = 智能清晰度）。确认后去掉 --preview，写 task/build-config.json 的工程 output。显式宽高或质量档冲突时先解决冲突。用 config get 查源值，重新构建后 inspect 核对执行值；只对本次生效可用 `--segment-mp S03=1.5` / `--test-mode`。 |
| E_ASSET_REF_NOT_FOUND | `assets add P --file 图片路径 --id AST-A`，工程有 task/build-config.json 即可登记。用 assets list 核对去重后实际 ID、路径，统一 task/reference-map.json 和 task/capability-requests.json 的 asset_id。 |
| E_CAPABILITY_DISCOVERY_STALE | 首次可用 `capability context --project P --decision-template` 获取所有 Job、决策轴和待比较项；模板只预填 discovery 已证明的引擎/工作流/参考/音频事实与未修改的 Provider 默认加速 LoRA（自动 retain）；创作型 LoRA、连续性、后期等创意轴保持空白，命令不写文件、不替代判断。`capability sync --project P --decisions-from <填好的模板.json>` 一步校验并写入决策，摘要须与本次发现一致，核对不过则拒绝写入。`capability sync --project P` 重算发现和解析，保留原决策。若不再匹配，重新比较受影响的 Job，在 task/capability-decisions.json 记录真实选择和 discovery_sha256。决策有效后可加 --generate-config 生成配置并复验。 |
| E_PROMPT_AUDIT_BASIS_MISMATCH | `audit-basis --project P --sync` 按已有批次刷新摘要并备份。变化批次和受影响的总体结论转 NOT_RUN，按原文复审。新增或删除文件需要先人工调整批次范围。 |

参考图最小结构示例。label 与槽位对应，路径、内容职责和实际素材必须匹配。

```json
{
  "references": [{"file":"assets/images/a.png","role":"identity_costume","slot":"Picture 1"}],
  "assets": [{"label":"<Picture 1>","asset_id":"AST-A","source":"assets/images/a.png","controls":["身份"],"preserve":["面部特征"],"forbid":["原机位"],"scope":"S01"}],
  "per_segment": {"S01":{"inherit_from":null,"add":["<Picture 1>"]}}
}
```

授权局部运行时使用 `run --project P -- --silent --segments S01`。新版 Runner 只将局部合并写入 output/partial/范围标识/preview.mp4。先查 task/last-run.json 的 delivery，部分运行不可作为全片。全片交付需在授权范围内清除段选择，复核全部 Job 指纹，复用有效产物并重新合成。全范围运行可以生成尚未提交的新段。默认续跑会先核对已完成文件与适用的生成帧预算，遇到旧片来源变化、提交未找回等冲突时保留现场。先核对队列、归档和本次授权范围，再用 `--segments` 指定要重跑的段。同配置也要重拍时加 `--force-rerun`。新片下载并通过适用的帧预算检查后才替换旧片。生成帧包含待裁余量，交付时长需另验合片。最后执行 `check --project P --stage final`。旧工程先同步执行副本。

### 恢复阅读和生成证据

阶段来源指纹仍有效时，`task next P --json` 可返回 `RESUME`。新会话缺正文时用 `task next P --json --section sources`，继续按游标读完适用原文。高速摄影专项仅在选择 `L2.high_speed_camera` 后进入优先阅读。舞蹈特效单独选择 `L2.dance_vfx`。

舞蹈切片按母带内容、时间窗、编码参数及切片摘要复用。旧切片保留在原目录，打包只取本轮清单。编舞和分镜按段 ID 匹配。旧工程的手工覆盖与历史自动值无法区分时，检查 `task/build-config.json` 中的 `scenes.overrides.<段ID>.audio_file`，删除该字段可恢复自动派生。新配置会在现有 `build-config.source.json` 记录自动值。

用 `python tools/engine_request_evidence.py P --run-id RUN_ID` 核对指定运行。局部预览只核对选中段。舞蹈、短剧和动作迁移的最终验收要求全段请求证据、输出摘要和当前合并交付记录。剪辑短剧复核剪辑成片，其他路线复核实际交付文件。旧运行缺少 `delivery.run_id` 时保留原产物，按新版 Runner 重新生成完整运行清单。缺少真实提交证据的段需获得授权后重跑，不得补造回执。

## 短剧声音

不再默认沿用 `native_av`。在 `task/drama/drama-plan.json` 顶层写 `audio_production_plan`：先为每个发声角色建立唯一 Voice Profile 与 `production_route`（`index_tts` / `h3_native` / `h3_voice_reference` / `audio_lock`），再为每个台词事件声明 `production_route`、`timing_policy`、`continuity_scope`；同一作品允许多种路线混合。未声明声音设计时 `audio direct` / `audio produce` / build 返回 `NEEDS_AUDIO_DESIGN` 或阻断，不再静默落入原生。旧计划仍可显式写 `audio_strategy`（`native_av` / `dialogue_drive` / `voice_reference`），但不再有默认值。`h3_voice_reference` 与 `audio_lock` 默认 `UNVERIFIED`，须在 `audio_production_plan.capabilities` 写入真实最小化实测证据后才执行；音色参考不等于逐字音频锁定。Tela 支持 `--audio generate/none/forced/voice.wav`、`--ref voice.wav` 与多路音频参考；Skill 只自动执行已验证路线。以下 P 代表工程目录，ID 替换成实际计划值。

### 分镜定稿前

先写角色音色和台词草案。以下命令可分阶段使用，还不需要切 Job。direct 读取工程引擎锁，只报告建议。bind 会原子更新计划中指定角色或台词的资产 ID，仅用于下方 register 已确认的素材。换绑须追加 `--replace 旧ID`，旧样本仍保留。换声后需重新核验相关台词。

```powershell
python scripts/h3av.py audio direct --project P
python scripts/h3av.py audio bind --project P --voice VOICE-001 --id voice-A
python scripts/h3av.py audio bind --project P --line LINE-001 --id speech-1
python scripts/h3av.py audio timing --project P
```

timing 与混音共用 48 kHz 解码。NEEDS_RECORDING 缺配音，NEEDS_EVENT 已有实测时长但未排入场景。delta_seconds 正值表示超时，负值表示剩余时长。OVERFLOW 需要导演调整，FITS 仅表示能放入事件区间。命令执行成功仍需看 needs_revision，工具不会改写分镜。原生声画无需外部台词测量。

### 资产制作与交付

业务按[能力目录](core/abstraction/capability-catalog.json)声明原创音乐、独立配音、音效或本地混音（audio.audio_processing）。执行前按所需特性解析本地实现，指定 `--backend` 时锁定实现。安装不全、声线未授权、特性不支持均停止，不改用云端或视频原生对白。目录只说明适配范围，运行条件看 doctor，候选仍需试听选用。

独立配音默认保留 IndexTTS。指定 `--backend qwen --require-feature voice_clone` 使用 services/tts-qwen 与 models/Qwen3-TTS/Qwen3-TTS-12Hz-1.7B-Base。批量制作使用 `audio produce --voice-backend qwen` 选择未锁定的独立配音实现，原有 `index_tts` 路线不变。声线复用只使用已授权的样本（建议 5–15 秒、最长 25 秒的清晰干声，单声道 WAV）；克隆音色只锁定声学身份，正式台词不写情绪指令。Qwen 配音可加 `--seed` 固定随机种子、`--temperature 0.1–1.5` 调节采样温度，两者都进入候选指纹，换种子可生成同设置的不同候选。另可先设计声线或选用本地预置说话人，以下命令只预览试音请求。经授权执行后先试听，再按角色和实际文件指纹登记 voice_sample。候选不能直接作为正式台词交付。

~~~text
h3av audio render --project P --capability audio.voice_generation --require-feature voice_design --character CHAR-A --sample-text 早上好 --language zh --prompt 温和清楚
h3av audio render --project P --capability audio.voice_generation --speaker serena --character CHAR-A --sample-text 早上好 --language zh
~~~

用 h3av capability list --id analysis.audio_analysis --id video.video_generation 查询业务接口对应的实现。目录声明不代表本机已验证，动作提取和迁移的设计能力也不证明已执行模型。

1. 运行 `python scripts/h3av.py audio doctor`。在用户目录 .h3-autovideo/audio-paths.json 设置 audio_root（包含 services/tts-index、services/sfx-moss 和 models/MOSS-SoundEffect-v2.0）、ace_root（含 bin/acemusic.exe 和 models），可用 H3_AUDIO_ROOT、H3_ACE_ROOT 覆盖。默认 doctor 只读：每个后端分别报告配置、文件（PRESENT/MISSING）、运行环境、CLI、服务、模型、推理（NOT_RUN）与 GPU 资源八个维度，不启动服务或模型；`--deep` 额外读取已安装 ACE CLI 帮助（仍不启动服务）。ACE 服务状态只用 `ps --json`，探测失败为 UNKNOWN。已有音频可以直接登记，剪辑需要 FFmpeg 和 FFprobe。
2. 从已有试音视频截取无背景音乐、无其他说话人的片段。试听确认后，用实际 SHA256 和确认记录登记。将 voice_profiles[].reference_audio_id 指向 voice-A。台词的 voice_profile_id 指向同角色 voice_id。

```powershell
python scripts/h3av.py audio extract --project P --file trial.mp4 --start 0 --end 4
python scripts/h3av.py audio register --project P --kind voice_sample --character CHAR-A --id voice-A --file audition.wav --sha256 HASH --approval "确认记录"
python scripts/h3av.py audio render --project P --capability audio.voice_generation --line LINE-001
python scripts/h3av.py audio render --project P --capability audio.sfx_generation --seconds 3 --prompt "木门轻响，室内短混响"
python scripts/h3av.py audio render --project P --capability audio.music_generation --seconds 30 --prompt "低声部弦乐，缓慢，纯器乐"
```

3. render 默认预览（只读：不申请 GPU 租约、不启动或关闭服务、不改变缓存 key）。仅经授权后追加 `--execute` 生成候选；`render` / `produce` / `retake` / `score` 可加 `--min-free-mb`、`--gpu-policy auto|wait|fail_fast|parallel`、`--gpu-wait-seconds`（也可用 H3AV_RESOURCE_POLICY / H3AV_GPU_WAIT_S）。资源协调与视频 Runner 共用同一租约；不自动降分辨率、缩短时长、换模型或结束外部进程；回执记录 resource/service 证据。IndexTTS 使用 checkpoints 下的 2.5，MOSS 制作音效和环境声，ACE 独立版制作音乐。逐条试听，使用返回的实际文件路径。已确认的台词登记为 dialogue，把 dialogue_lines[].audio_asset_id 设为对应 ID。台词超出事件长度时调整表演或导演时间轴。sound_events 绑定 sfx，ambience_beds 绑定 ambience，diegetic_music 和 non_diegetic_score 绑定 music，均使用 audio_asset_id，可调 gain_db。音效和音乐按事件区间截取，不自动循环。

```powershell
python scripts/h3av.py audio register --project P --kind dialogue --line LINE-001 --id speech-1 --file line.wav --sha256 HASH --approval "确认记录"
python scripts/h3av.py audio register --project P --kind sfx --id door --file door.wav --sha256 HASH --approval "确认记录"
python scripts/h3av.py audio plan --project P
python scripts/h3av.py audio compose --project P
```

4. 在能力发现与构建前完成 compose。audio/mixes 下保留 48 kHz 对白、按 Job 切片和终混。只向有对白的 Job 绑定对白切片。修改声音或时间轴后重新规划、合成和构建。对白驱动模式下，静默段也要移除旧 audio_file 覆盖。工程内的 IndexTTS 候选按生成时的台词、表演和音色核验，缺少台词摘要的旧候选需重新制作或作为外部录音单独试听确认。
5. 画面完成后，若已确认整条替换原声，执行 `python scripts/h3av.py audio mux --project P --segments --replace-audio`，按导演帧界裁掉各段余帧并重编码。也可把 --segments 换为 --video final.mp4 复用已精剪且等长的视频流。分段终混会核对已编译的对白文件哈希，无法证明画面已经按该版本重拍。先确认各段版本，未绑定的原声音效会丢失。产出独立候选，需复核口型、跨段接缝、音效落点、音乐与人声平衡及削波后再交付。

### 音频工具集（修复 / 转写 / 分轨 / 换声 / 扒谱）

与图片生成、Qwen 配音同级的通用音频能力，条目在[能力目录](core/abstraction/capability-catalog.json)的 `audio.*`（`audio.speech_restoration`、`audio.transcription`、`audio.source_separation`、`audio.voice_conversion`、`audio.score_transcription`）。本地引擎为 audio.cpp 0.9.9（DLL 与 CUDA 库在 audio_root/runtime/audio-cpp，权重在 audio_root/models/audio-cpp/&lt;tool&gt;/，工作进程 venv 为 audio_root/services/audio-cpp/.venv 并复用 services/tts-qwen 的 torch；Bandit 用 PyTorch），不调用云端服务。`python scripts/h3av.py audio doctor` 会连同 LAYOUT 检查这些路径。

以下命令默认只预览（不加载模型、不占 GPU、不写产物）；确认后加 `--execute` 才执行。产物落在工程 `audio/workshop/<tool>/<key>/`，`result.json` 为回执，状态 CANDIDATE：试听核对后再用 `audio register` 登记；相同输入与参数直接复用缓存。

```powershell
# 语音修复：降噪 / 人声提取 / 高频修复（48 kHz 单声道）
python scripts/h3av.py audio repair --project P --input noisy.wav --op denoise --execute
python scripts/h3av.py audio repair --project P --input rough.wav --op isolate --execute
python scripts/h3av.py audio repair --project P --input dull.wav --op restore --execute
# 转写与说话人分段：产出 transcript.json（turns 含 start_ms/end_ms/speaker/text）与 transcript.srt
python scripts/h3av.py audio transcribe --project P --input dialogue.wav --execute
# 音轨分离：film=对白/音乐/音效三轨（Bandit，产物转 48 kHz 立体声 PCM16）；song=人声/鼓/贝斯/吉他/钢琴/其他六轨（RoFormer，44.1 kHz 立体声）
python scripts/h3av.py audio separate --project P --input mix.wav --stems film --execute
python scripts/h3av.py audio separate --project P --input song.wav --stems song --execute
# 换声：Seed-VC，v2_vc / v1_whisper_bigvgan_vc / v1_xlsr_hift_vc 为说话换声，v1_svc 为歌声换声；输出保留模型原生采样率（v2_vc 22050 Hz，v1_svc 44100 Hz）
python scripts/h3av.py audio convert-voice --project P --input line.wav --reference ref.wav --route v2_vc --execute
# 扒谱：SheetSage2，输入 5–240 秒，产出 score.abc（ABC 参考谱）
python scripts/h3av.py audio sheet --project P --input song.wav --execute
```

# Galgame 台词配音批处理：按 Ren'Py 脚本（默认 game/script.rpy）的 voice 语句与 task/galgame/voice-map.json 合成（默认只预览，产物落脚本指定路径）
python scripts/h3av.py audio galgame-voice --project P
python scripts/h3av.py audio galgame-voice --project P --execute
```

Galgame 配音的 `voice-map.json` 格式、`voice "..."` 原生播放、`--script/--node` 选择与候选产物保护规则见 [GALGAME_MODE 角色配音](GALGAME_MODE.md#角色配音voice-语句与官方批处理)。

使用边界：修复、转写、分轨、换声、扒谱的结果都是候选，不自动覆盖已授权资产，也不自动进入终混；修复与换声后的文件须用实际 SHA256 重新登记。歌曲人声/鼓双轨默认仍走本地 demucs，六轨 RoFormer 仅在需要贝斯/吉他/钢琴等其他乐器轨时补充；Seed-VC 只换音色、保留歌词与旋律（`--route v1_svc` 用于歌唱或哼唱转音色），不生成新歌词。用户提供或 Suno/ACE 已生成的歌曲要改歌词时，本地没有逐字改词模型：先分离（或 demucs）出人声与伴奏，再用新歌词在 Suno 平台或 ACE `audio render` / `audio retake` 重新演唱生成，需要与原唱统一音色时最后用 Seed-VC `v1_svc` 换声。`--min-free-mb`、`--gpu-policy`、`--gpu-wait-seconds` 与其它音频任务一致，与视频 Runner 共用同一 GPU 租约。

### 短剧自动混音与跨场续播

在 `audio_direction.non_diegetic_score`、`diegetic_music[]`、`ambience_beds[]` 和 `scene_timeline.sound_events[]` 的对应对象上设置。以下为配乐对象示例，时间单位为秒。

```json
{"audio_asset_id":"score-A","entry":0,"exit":8,"gain_db":-6,"duck_under_dialogue":true,"continue_from_previous":true,"fade_out_seconds":0.4}
```

- 画外配乐默认跟随对白波形自动降低，画内音乐默认保持原动态。用 `duck_under_dialogue` 分别开关。无外部对白时不启用避让，环境声和动作音效不送入侧链。
- 同场跨 Job 只排一次。跨场要续播时，上一场同层同资产须恰有一条播到场尾，下一场从零秒开始并明确设置 `continue_from_previous: true`。默认从头播放。可在上一场提前引入下一场的声音，或在下一场保留上一场的余音。素材不够不自动循环，检查 warnings 和实际听感。
- 用 `fade_in_seconds`、`fade_out_seconds` 设置淡入淡出。已有 continuity 为 fade_in 或 fade_out 时默认对应 0.25 秒，最长为事件时长，可显式设 0 关闭。两段渐变合计不能超过事件时长。
- 升级后对外部混音工程重新运行 `audio compose`，再刷新构建。旧混音保留。对白切片内容一致时可刷新原自动路径。查看 mix.json 中的 source_start（采样点）、ducking_active、pcm16_peaks 和 warnings。峰值上限为 PCM 满幅的 0.89，约 −1 dBFS。交付前复听接缝、对白清晰度和配乐恢复，另查 AAC 编码后的真峰值与整体响度。

### 整集声音调度

先用 `python scripts/h3av.py audio produce --project P` 预览。读取导演计划、`audio_production_plan` 与已审资产，不生成。只有逐事件路线为 `index_tts` 且未绑定的台词才自动排入；`h3_native` 台词不进入外部对白队列。非对白事件仅在明确写入 `production_prompt` 且声明外部路线时制作候选；环境/音效/配乐独立决定路线，不与对白绑定单一全局策略。替换整轨前需补齐要保留的现场声，未绑定事件不会自动进入终混。缺少角色试音时先登记并绑定。计划尚未定镜时可先只做对白。`audio_plan` 含 `NEEDS_AUDIO_DESIGN` / `BLOCKED` 时先修复决策，不生成、不静默降级。

- `--backend index` 只处理对白，`--backend moss --backend ace` 只处理音效、环境和音乐。省略则按 IndexTTS、MOSS、ACE 顺序串行。前两者每批各加载一次，ACE 逐条调用。每批等待前一进程退出。可用 `--min-free-mb 12000` 设置启动前可用显存下限，数值仅为示例。默认只记录显存，不保证不会 OOM。
- 非对白事件用 production_prompt 明确委托外部制作，production_seed 默认 0。续播使用相邻同层同标识，从上一场末尾延续至本场。MOSS 超过 30 秒、ACE 超过 600 秒需另行安排，不自动截短。
- 核对队列并获授权后才追加 `--execute`。选中范围有 BLOCKED 时不会启动。检查 logs/audio-*.log，修复后重跑相同命令。已完成候选按输入、安装指纹和文件哈希复用。SHARED 表示共享同一请求，BOUND 表示已绑定，BIND_EXISTING 提示手动绑定已有素材。
- UNREVIEWED 需试听后再 register 和绑定。对白使用 bind --line，其他素材在事件填写 audio_asset_id，续播各场使用同一 ID。之后执行 audio timing 和 audio compose。重试不会自动批准或覆盖原计划。

## 短剧剪辑 edit

原始工程完成全段合并后，按审片结论选择保留的画面。在 task/edit/edit-plan.json 写入下例，按项目替换 ID 和帧号。没有此文件时沿用原交付流程。

```json
{
  "audio": "native",
  "cuts": [
    {"cut_id":"C1","source_job":"S01","in_frame":6,"out_frame":90},
    {"cut_id":"C2","source_job":"S02","in_frame":0,"out_frame":48}
  ],
  "unused":{"S03":"反应重复，保留原始素材"},
  "subtitles":[{"cut_id":"C1","in_frame":12,"out_frame":64,"text":"你听见了吗？"}]
}
```

零基帧号，含入点不含出点。cuts 顺序就是成片顺序。允许同一素材取多次，每次独立 cut_id。unused 逐项说明没有采用的 Job。字幕仅保留创作数据，按所指素材帧号映射，默认不渲染也不封装。一个字幕不得跨出该剪辑片段。

- native 同步裁切片段原声，检查实际口型和字尾。silent 明确去掉原声。
- 外部对白/混合外部路线必须选 scene，先 audio compose。按导演事件和选段重新混音。跨 Job 连续区间先合并再判断是否截断台词。整段删除会一起移除对应声音，重放会重复对应声音。当前 compose 不能把同一 Job 的 `h3_native` 对白混入强制音轨，遇到混合会明确阻断，按 Scene/Job 拆分后再编译。
- 声桥或重放例外可指定顶层 `"cue_frames":{"SC01/D01":[24],"SC01/SND-02":[]}`，键取 mix.json 的 scene/event。数组为成片起始帧，整条事件按指定位置播放，空数组明确移除。核对说话人的口型、音乐接缝、字幕和画外声。原生音轨不支持按角色独立重排。

```powershell
python scripts/h3av.py edit check --project P
python scripts/h3av.py edit render --project P
python scripts/h3av.py edit verify --project P
```

check 读取素材和计划，不渲染。render 仅在授权后执行，重编码 H.264 CRF16，写 output/edited.mp4，保留原合并版。再次运行会替换上一次由工具生成且未修改的候选。verify 写 task/edit/edit-verify.json，测量帧数、音画长度、字幕轨、响度与真峰值、切点亮度变化和相邻音量。技术测量不代表观感合格。复看剪辑版并将其纳入现有审核回执，再执行 check --stage final。

可选顶层 takes 按 Job 选用另一条本地候选，例如 `{"S01":{"file":"segments/alt.mp4","sha256":"实际文件摘要","reason":"保留未被遮挡的反应"}}`。对白驱动的候选还需按真实生成记录填写 drive_sha256。哈希只确认文件，不能证明口型合格。每个 cut 可选 brightness（−1 到 1，默认 0），按实际曝光调整，不自动拉平明暗对比。

## 独立字幕交付

短剧生成、剪辑、调色和超分默认只产出干净母版。旧 features.subtitles=true 不再触发短剧字幕。共享构建器与 Runner 由 Skillpack 统一维护，工程内不再保留脚本副本。旧版内嵌字幕剪辑需从原始素材重做干净剪辑并 verify。旧烧录文件只能从未烧录素材重做。模型偶发画字须看片确认。

1. 定剪、变速和最终画幅确定后再校时。以实际发声确认字头字尾，用剧本核对专名、断句和标点。逐镜检查换行、阅读速度、脸部和平台界面遮挡。先确认字体授权、字形覆盖、描边和安全区。带样式交付优先审定 ASS，按输出画布设置 PlayResX/Y，避免后续裁切。
2. 在单独的交付目录复制母版为 film.mp4，再任选下列操作。不要把同名外挂放在干净母版旁，播放器可能自动加载。输出文件禁止覆盖。输入支持 UTF-8 SRT/ASS，旧中文编码可指定 --encoding gb18030。

```powershell
python scripts/h3av.py subtitle sidecar --video film.mp4 --file approved.srt --out film.srt
python scripts/h3av.py subtitle soft --video film.mp4 --file approved.srt --out film.soft.mp4
python scripts/h3av.py subtitle burn --video film.mp4 --file approved.ass --out film.burn.mp4
```

3. 外挂同目录同名，自动加载取决于播放器，必要时手动选择。SRT 优先文字兼容，ASS 的字体样式取决于渲染器。soft 将文字转为 MP4 mov_text，音视频流复制，复杂排版可能丢失。burn 用 libass 合成像素，H.264 CRF16 重编码视频并复制音频，可用 --fonts 指定字体目录。烧录版不要同时加载外挂。三种模式都要求输入母版没有字幕轨。
4. 使用已验证的 EDL 可执行 `python scripts/h3av.py subtitle sidecar --project P --out film.srt`，读取显式填写的 subtitles，不从台词自动猜时间。只改字幕不会使剪辑母版失效。交付前用目标设备检查开头、切点、末尾、字幕开关和中文缺字。技术成功不代表排版已审。

依据：[FFmpeg subtitles/libass](https://ffmpeg.org/ffmpeg-filters.html#subtitles-1)、[FFmpeg 流复制](https://ffmpeg.org/ffmpeg.html#Streamcopy)、[VLC 字幕说明](https://docs.videolan.me/vlc-user/desktop/3.0/en/basic/subtitles.html)。

## 音乐创作（Music Director）

所有音乐任务统一从 `skills/music-director/SKILL.md` 进入：它是专业音乐创作层（作词 · 作曲 · 编曲 · 演唱 · 制作 · 配乐），模型（当前 ACE Music）只是适配层，换模型不改创作知识。音乐是独立业务路线，**不写 `project.json`、不建视频工程**；独立歌曲可在任意工作目录完成。

| 用户需求 | 交付物 | 启动模型 |
|---|---|---|
| 原创歌词 / 歌词改写 / 原曲填词 / 多语填词 | 歌词（或节奏适配歌词） | 否 |
| 音乐创作设计 | 完整音乐设计（意图、曲式、编曲、演唱、制作方向） | 否 |
| Suno 提示词 / ACE 提示词 | 对应平台 Style + 歌词 / Caption + Lyrics + 必要参数 | 否 |
| 原创歌曲生成 / 短剧配乐 / Galgame BGM / 角色主题 | 音乐候选或配乐资产 + 创作记录 | 用户授权后（走适配层） |
| 已有音乐分析 | BPM、节拍、结构、歌词时间轴 | 仅调用 `music-analysis`，不重新生成 |
| 已有母带交接 | 音频登记与业务适配（舞蹈/短剧/Galgame） | 不重新生成 |

- 配乐模式（舞蹈/短剧/Galgame/动作迁移）：总导演定情绪节奏与用途，音乐导演在意图内做专业实现；不擅改上游情绪节奏或角色设定。上游意图与继承用 `director-intent/v1` 的 `serves` 字段声明（可用 `intent_sha256` 固定上游指纹；上游变化返回 `stale_pin` 只提示复核、不强制重新生成；授权的艺术反差写 `relationship` + `authorization`）。视频/Galgame 路线需要原创音乐或配乐时，可由 `task next` 的 `director_opportunities.cross_domain`（`creative.music_direction`）发现音乐导演；`knowledge browse --route dance|drama|galgame` 的 `cross_route_libraries` 与 `knowledge search --library music` 允许跨路线按需检索，不改变主路线。
- 纯歌词、纯设计、纯提示词交付即止：不启动模型、不初始化或探测音频服务、不建视频工程。

```powershell
# 无需视频工程的专业原文导航与读取
python scripts/h3av.py reading plan --skill music-director
python scripts/h3av.py reading plan --route music
python scripts/h3av.py reading page --skill music-director --path skills/music-director/references/songwriting.md --start 1 --end 40 --text
python scripts/h3av.py knowledge browse --route music
python scripts/h3av.py knowledge search --library music "押韵" --limit 5
python scripts/h3av.py knowledge search --library music "loop point" --limit 5

# 音乐导演意图（独立音乐工作区写 music-plan.json；视频/Galgame 工程内写 task/music/music-plan.json）
python tools/director_intent.py --project P --route music --json
```

`music-plan.json` 可直接嵌入 `director_intent`（`schema: director-intent/v1`，`task_type: music` 或 `music/<subtype>`），也兼容直接声明的 `creative_goal/style/genre/bpm/mood/...` 字段；无声明时解析为 `declared: false`，不补默认风格。配乐时在 `director_intent.serves` 写 `{"route": "drama", "scope": "第三场至结尾配乐"}`（可附 `intent_sha256` 固定上游指纹）；`--route music` 解析结果的 `inherited` 给出上游意图与 `pinned / stale_pin / upstream_undeclared` 状态，并输出审核依赖指纹 `intent_dependency_sha256`（上游意图变化会使旧音乐审核失效并提示复核，不改音乐自身 `intent_sha256`，也不强制重新生成）。音乐审核依据用 `python scripts/h3av.py audit-basis --project <工程> --route music --json`。未建 `music-plan.json` 时可直接在设计文本中写意图。

音乐自检继承 L0–L3：L0 事实由脚本核对（字符限制、文件、时长、格式、授权、音频绑定）；L1 专业 / L2 风格 / L3 专项由 AI 按 `skills/music-director/references/review-and-audit.md` 动态自检；实际听感由用户或具备音频理解能力的评审确认，未执行时标 `UNVERIFIED`。**提示词里写了什么不算生成事实**：设计意图 / 模型输入 / 生成事实分开记录，BPM、时长、响度、歌词是否唱全以实测为准。

## ACE 写歌与配乐（适配层执行）

需要音频时才走本层：先读 `skills/music-director/SKILL.md` 定意图与设计，再按 [ACE 适配卡](references/ace-music.md) 翻译成 ACE 实际接收的字段（caption + UTF-8 歌词 + 时长 + seed；明确决定 BPM/调性/拍号/语言时可加 `--control-file` 走 ACE plan，其余结构化能力以 `audio ace-capabilities` 的安装版探测为准）。P 可为空工作目录。预览结果的 `music_request` 可核对描述、歌词、时长与种子。预览命令如下，仅授权生成后追加 --execute。首次启动可能长时间预热。纯音乐省略 --lyrics-file，演唱可选 --lyrics 或 --lyrics-file。单次 0 到 600 秒之间，最长 600 秒。

```powershell
python scripts/h3av.py audio render --project P --backend ace --prompt "Mandarin dance pop, bright female lead, steady kick, rising chorus" --lyrics-file lyrics.txt --seconds 30 --seed 7
python scripts/h3av.py audio render --project P --backend ace --prompt "Instrumental chamber score, felt piano, cello, restrained late swell" --seconds 15
python scripts/h3av.py audio ace-capabilities
python scripts/h3av.py audio render --project P --backend ace --prompt "Mandopop ballad, 104 BPM" --lyrics-file lyrics.txt --seconds 200 --seed 7 --control-file music-plan.json
python scripts/h3av.py audio retake --project P --song <ACE 曲库歌曲> --at 120 --seed 8
python scripts/h3av.py audio score --project P --song <ACE 曲库歌曲> --format abc
```

`--control-file` 读取 JSON 顶层的 `music_control`（`tempo.target_bpm` / `tonality.target` / `meter.target` / `language`，可带 `priority: required|preferred`；可选 `score.source`（工程内 `.abc`）/ `write_score` / `score_output.format` / `reference_audio`（工程内参考音频 + `preserve` / `allow_changes` 意图）/ `whole_song` / `plan_caption`（`text` 固定或替换模型 plan 描述，`use_in_prompt` 同时替换 plan 之后的用户提示词）），适配器只把明确给出的控制写成 ACE plan 文件或对应输入随候选保存；未给出时不补默认值，不带该参数时与原 Caption + Lyrics 路线和缓存身份完全一致。`audio ace-capabilities` 只读已安装 CLI 的帮助信息、`ps --json` 状态与模型目录（不启动服务、不下载）；SheetSage2 的唯一事实源、派生投影与 Cover 放行/拒绝边界统一见 `references/ace-music.md` §F01，本处不再重复定义：`optional_components.sheet_sage2` 是磁盘组件事实权威，`runtime.sheetsage2_available` 是运行服务是否可用的权威，`runtime.sheetsage2_installed` / `sheetsage2_model_status` / `cover.dependencies` 只是派生摘要；服务明确报告缺失或服务未运行且磁盘组件缺失时 `prepare` 直接拒绝，`INSTALLED_UNVERIFIED` 只表示磁盘完整待服务确认，不静默降级；不支持的接口直接报错。`score_output` 与输入乐谱同时存在时回执与评审会记录 `matches_input_score` / `provenance`：字节完全相同只说明输出是输入乐谱的副本，不代表模型独立生成。控制是否被音频遵循须生成后实测，单次对照只记 `CONTROL_OBSERVED`（见 `references/ace-music.md`）。

`audio retake` 用于 ACE 曲库歌曲的“保留前 `--at` 秒、重生成后段”，不是任意局部区间编辑；默认只预览，`--execute` 才执行，`--parent-candidate` 记录来源候选，新结果写入新候选不覆盖原文件。`audio score` 导出 ACE 曲库歌曲的乐谱（abc/midi/musicxml），默认只预览，产物在 `audio/scores/`，属于曲库侧转录而非候选音频的转录。

生成后的候选评审、试听反馈与四层对账（均不启动模型/服务，不改写旧回执顶层字段；详细字段见 `references/ace-music.md` 候选评审章节）：

```powershell
python scripts/h3av.py audio music-analyze --project P --candidate KEY
python scripts/h3av.py audio music-review --project P --candidate KEY [--ack-intent]
python scripts/h3av.py audio music-feedback --project P --candidate KEY --start 42 --end 63 --note "副歌旋律满意，但演唱力度不足" --reviewer user --capability audio_capable
python scripts/h3av.py audio music-decision --project P --candidate KEY --decision adopt --reason "整体符合创作目标"
python scripts/h3av.py audio music-decision --project P --candidate KEY --decision retake --reason "桥段与尾声重做" --at 60
python scripts/h3av.py audio music-compare --project P --candidates A B C
```

`audio music-analyze` 复用现有分析脚本与 ffmpeg ebur128，把结果绑定到候选音频 SHA256（分析写 `analysis.json`，回执记哈希）；BPM 是估算值，记录方法与候选值。若当前 Python 缺少 numpy/scipy，可用 `H3AV_ANALYSIS_PYTHON` 指向已安装依赖的 Python（不自动安装）。`music-review` 分开呈现创作目标 / 实际提交 / 模型内部计划（由运行日志捕获 `model-plan.json` 并登记回执；未捕获为 `captured:false`，未登记回执标 `receipt_registered:false`）/ 生成事实四层，并提示导演意图变更后的复核；`music-feedback` 的时间区间反馈绑定当前音频与 `--capability`，只有 `audio_capable` 条目算已试听证据，其余保持 `UNVERIFIED`；`music-decision` 只记录决定（`ADOPTED`/`KEPT`/`RETAKE_REQUESTED`/`REJECTED`），不新增门禁，retake 明确“保留前缀、重生成后段、不是任意区间精确编辑”；`music-compare` 只整理数值事实与差异，旋律/演唱/编曲标“待试听”，不给艺术评分。项目容差只读 `acceptance_criteria.tempo.max_abs_percent`（未声明则无全局 BPM 阈值，`required` 控制项保持 `UNVERIFIED`）；音频变化后旧分析/反馈/决策变 `STALE`，不继承为当前证据。

试听确认后才登记，选一个目标执行。候选文件放在 audio/candidates 下，生成请求保存在 music-request.json。只交付歌曲可以直接交付选定 FLAC 和歌词。更换 seed 生成新候选，不覆盖旧候选。

```powershell
python scripts/h3av.py audio register --project P --kind music --id theme --file FILE --sha256 HASH --approval "实际确认记录"
python scripts/h3av.py audio music-source --project P --id theme --target dance
python scripts/h3av.py audio music-source --project P --id theme --target drama
python scripts/h3av.py audio music-source --project P --id theme --target game
```

舞蹈在 `lyric_cut_plan` 返回可复用的切片预览参数。用运行分析的 Python 调用，替换引擎锁和已校准的 SRT 两处占位。确认切点后去掉 `--plan` 实切。无歌词按乐句规划。舞蹈输出真实母带路径与绑定源 SHA 的分析文件（复用现有音乐分析器），交给现有全曲分析和编舞（实测 BPM/拍点，不拿标称 BPM 切段；BPM 估算保留倍速/半速候选）。短剧返回可填入 audio_direction 的配乐对象，按现有声音时间轴混音并核对对白避让与跨场续播（素材不足时拒绝续播而非自动循环），不默认所有短剧都要配乐，也不把音乐情绪自动转成视觉打光/场景/天气。游戏生成节点可用的 WAV 相对路径；节点切换/读档行为之外，还要检查循环接缝的客观 PCM 连续性（首尾振幅不连续不等于无缝循环，听感仍须试听）。动作迁移没有独立 `music-source` 目标：默认保留源视频原声；确需替换音乐时用现有 `audio mux --video ... --replace-audio` 并核对视频流与动作时间轴未变，动作节奏匹配需业务实测。以上操作不自动提交视频任务。短剧按需在音乐对象设置 production_prompt 与可选 production_lyrics，音效保持原生优先。已有母带直接登记交接，不重新生成。外部 ACE 服务由用户掌控，不擅自停止（当前只停本次自启且原本未运行的服务）；本机显存与 Tela 争用时先等待或提示。

## 批量设计与阶段推进

- 短剧先在 `task next P --brief --json` 的 audio_direction 和 storyboard 中安排整场声源、听者反应及视点，再切 Job。参考登记用 references 的 id、file、role、scopes 对应 Job.reference_ids。无机器范围时，唯一匹配的文件与角色按导演选择派生；歧义用 assets[].effective_scope 明确 Job 列表，不从描述猜测。
- reading open / verify 仅供追踪来源版本，无需补登记。知识选择、用户素材和引用仍按当前设计核验。
- 需要独立意见时使用 `review audit --project P --native CREATOR_SESSION`。用 `review status --project P` 查看范围。HOST_RECORDED 仅说明宿主转交过记录。
- 可选签名模式由宿主全程设置 `H3AV_REVIEW_POLICY=signed`，用 `review host --signed` 诊断。缺少机器信任根时，仅由管理员从真实独立审核宿主取得 32 字节 Ed25519 公钥的十六进制文本，并经独立渠道核对原始公钥 SHA256。管理员在提升权限的终端执行 `python scripts/h3av.py review host --install-public-key FILE --fingerprint SHA256`。不可使用工程或创作者自产密钥。READY 只表示验签配置有效。正常审核使用宿主原生独立子代理/会话执行 `review audit --project P --native CREATOR_SESSION`；宿主按 tools/review_receipt.py 的 review_message 返回 host_signature 时验签，无可信签名按未验证处理。不启动外部 AI CLI。

以下命令接在 `python scripts/h3av.py` 之后，P 是工程根目录。已有工程先 inspect。日常推进用 `task advance P [--until STAGE] [--file changes.json] --json`，CLI 会继续执行确定性步骤并返回 `stop_reason` 与可直接使用的 `task` 上下文；只有只读恢复或补读长文时才用 `task next P --json --brief` 并按返回的分区命令补齐依据。`reading plan --project P --stage design --brief` 仅列核心、焦点来源及版本差异。已知标题可用 `reading page --project P --stage design --path PATH --section 阶段执行卡 --text`，按游标续读。相同指纹只表示内容未变。

- 一次设计用 `{"artifacts":{"storyboard":完整母稿对象,"dance_composition":完整母稿对象}}` 的结构。键是当前路线的合同 ID，用 `inspect --project P --contracts` 查询。舞蹈还可提交 creative_context、reference_map、music_analysis 与 art_direction。允许部分提交。提供创作内容及真实素材事实，省略 computed。
- 局部变更示例为 `{"operations":[{"op":"set","target":"storyboard","selector":{"shot_id":"SEG01-SH01"},"field":"music_event","value":"重拍落在回身时"}]}`。set 只改已有字段，选择器用唯一的 shot_id、segment_id、motion_id 或 scene_id。按需附 expected_sha256 对象对照原文件字节指纹。bind_asset 使用 target 段号、asset_id、role，仅限已登记、明确授权该段且角色用途相符的图。
- `project apply P --file changes.json --plan` 预览，去掉 --plan 提交。只接受合同内的设计源，按 Schema 预校验，失败回滚。提交不代表阶段通过。文件名用 `-` 可从标准输入传入，无需在工程保留变更单。
- `task advance P --until design --file changes.json --json` 合并提交、派生与检查，已有母稿可省略 --file。停止时直接处理 task 中的下一步。默认给出来源路径与知识章节定位，正文用 `advance --details` 按需展开（短剧导演章节也可用 `task next --section capabilities` 查看）；音频探测在设计/prompts 阶段或显式请求时提供，预演与能力决策在相关阶段保留自动探测。局部返修从上次 gate 停点按变更范围续查，设计输入变化时从设计重新检查。
- `task advance P --until prompts --json` 受工程交付上限约束，进入提示词阶段前才编译相应派生产物。遇到写词需求时停下。generate 工程获准构建后可加 `--until preflight --prepare` 复用工程准备入口。此命令不启动生成。
- `check --project P --changed --parallel` 对照上次门禁检查局部变化，正式交付仍执行完整门禁。性能摘要见 `metrics --project P`，开发侧静态清单见 `metrics --repo`。
