# 从零安装 ComfyUI + MiniMax H3（新手完整引导）

> 适用：完全没接触过 ComfyUI 的新手。跟着做一遍就能跑通本包自带的默认工作流。
> **触发时机**：AI 检测到本机没有 ComfyUI、没有必需插件/模型，或用户说"我不会装/第一次用"时，必须主动引用本文件，按步骤引导，不要只丢一句"请自行安装"。
> **先确认引擎**：本文件只管 ComfyUI 路线。用户要用 **Tela 引擎**出视频时不要引导他装 ComfyUI——看 `TELA_SETUP_GUIDE.md`（Tela 不需要 ComfyUI、插件和工作流）。怎么判定见 `USER_INPUT_GUIDE.md §0.6`。
> 随包默认工作流（按路线分）：**舞蹈** `templates/dance-default-workflow/`、**短剧** `templates/drama-default-workflow/`（均含 Ref2VA + VHS_VideoCombine，随包提供 UI 图，API 图按工程派生）。两条路线默认 UNET 均为 CF 主力模型 **Singularity V3**：16GB 档用 `Minimax-h3_Singularity_ref2va_v3_pruned_int8.safetensors`（约 21GB）；显存 **>16GB（24GB+）** 改用 `Minimax-h3_Singularity_ref2va_v3_int8.safetensors`（约 34GB）。
>
> 模型来源：https://huggingface.co/DataifyResearch/Minimax-h3_Singularity_V3 （社区 Ref2VA 融合微调，按 MiniMax H3 社区许可协议使用）

---

## 已有 ComfyUI，先查工作流用到的插件

```powershell
python tools/setup_comfyui.py plan --preset plugins --root "D:\ComfyUI_windows_portable" --workflow "templates/drama-default-workflow/工作流-ui.json" --out "plugins-plan.json"
```

- 将目录换成本机便携版外层目录或包含 `main.py` 的根目录。可重复传入 `--workflow`。预览只读取文件和工具版本，`--out` 保存计划。仅插件模式找不到 ComfyUI 时停止，不下载引擎和模型。
- UI 图检查编辑器节点、旁路节点和嵌套子图。只看实际提交节点时传 API JSON。未传工作流时列出四个已登记插件。未映射列表包括内置节点，勿按名称猜测下载地址。
- 「待安装」列出节点、仓库地址和相对 ComfyUI 根目录的安装路径。「目录异常」请先检查空目录、重复目录或缺失的 `__init__.py`，脚本保留现有文件。「文件存在」还需核实节点是否加载。脚本不自动运行插件的安装脚本或 pip。
- 确认安装范围后才使用预览输出的 apply 命令。改安装目录需重新生成计划。插件有 `requirements.txt` 时先检查其依赖和 ComfyUI 使用的 Python 环境。服务重启后，已有工程用 `python scripts/h3av.py capability platform --project P` 复核。缺节点时查看 `node_hints`，未知来源不会自动下载安装。

## 自动安装（推荐新手：AI 检测 + 你确认后自动装）

不想手动一步步来？让 AI 用随包工具做：

1. **检测**（只读，不下载）：`python tools/setup_comfyui.py plan --preset h3 --mirror-hf --out plan.json`
   - 扫描本机 ComfyUI 根目录、插件、`extra_model_paths.yaml` 指向的共享模型目录
   - 同时检查 Python 3.9+、Git、7-Zip、FFmpeg、FFprobe、aria2c，并列出每个缺失项的官方安装地址
   - `--unet` 选择 CF 主力模型 Singularity V3 权重：默认 `both`（或 `drama` / `dance` / `pruned`）装 16GB 档 `..._v3_pruned_int8.safetensors`；**显存 >16GB** 时传 `--unet full` 改列 `..._v3_int8.safetensors`（约 34GB）
   - 输出缺什么 + 每项的确切下载地址 + 总大小；新装时给出 ComfyUI 便携包直链与安装目标
2. **你确认**：AI 把 plan 给你过目，明确问"是否安装这些（约 XX GB）？"——**你没明确说"装"之前，AI 不会下载任何东西**。
3. **执行**（需确认标记）：先核对 plan 打印的 `plan_sha256`，再运行 `python tools/setup_comfyui.py apply --plan plan.json --confirmed --plan-sha256 <指纹>`
   - `--confirmed` 是设计级硬门：没有它工具直接拒绝（AI 不得自己加这个标记，必须你确认后）
   - **会真正下载并解压 ComfyUI 便携包**：下载到安装目标的上级目录，用 7-Zip 解压，再自动定位 `main.py`
   - 本机没有 7-Zip 时，Windows 下自动下载官方独立解压器 `7zr.exe` 到 `H3AV_HOME/bin`（默认 `~/.h3-autovideo/bin`），不写注册表、不改系统环境
   - 支持 aria2c 断点续传；没有 aria2c 时回退 Python Range 续传；加 `--mirror-hf` 时 HuggingFace 文件走 `hf-mirror.com`
   - 每个模型下载后按预期大小做完整性下限校验；中断后重跑 `apply` 会从断点继续
   - 不自动启动 ComfyUI、不改系统环境

> 安装目标默认是 `~/ComfyUI_windows_portable`（不写死盘符）。想装到 D 盘或指定目录，在 plan 和 apply 都加 `--root D:\ComfyUI_windows_portable`；plan 会把它作为 `install_root` 写进计划，apply 按同一路径解压。仅需克隆缺失插件时要求 Git；FFmpeg 缺失只警告，分段仍能出，但成片合并会失败。


## 第 0 步：判断你该装哪个版本

| 情况 | 选 |
|---|---|
| 第一次用、不想折腾环境 | **ComfyUI Desktop**（官方桌面版，exe 安装，图形化管理模型） |
| 想要最新功能、熟悉命令行 | **Portable 便携版**（解压即用，自带 Python） |

下面以 **Portable 便携版** 为主（本包 Runner 按端口 8188 连接，两个版本都可以）。

## 第 1 步：安装 ComfyUI（约 10 分钟）

1. **下载**：打开 GitHub 官方 Releases 页 **https://github.com/Comfy-Org/ComfyUI/releases/latest** ，按显卡下载对应安装包。当前最新版 **v0.47.0** 的五个包直链（从该页面 Assets 区下载）：

   | 显卡 | 文件 | 直链 |
   |---|---|---|
   | NVIDIA 新卡（RTX 系列） | `ComfyUI_windows_portable_nvidia.7z` | https://github.com/Comfy-Org/ComfyUI/releases/download/v0.47.0/ComfyUI_windows_portable_nvidia.7z |
   | NVIDIA 老卡（10 系及更早/旧驱动） | `ComfyUI_windows_portable_nvidia_cu126.7z` | https://github.com/Comfy-Org/ComfyUI/releases/download/v0.47.0/ComfyUI_windows_portable_nvidia_cu126.7z |
   | NVIDIA ARM64（Windows on ARM） | `ComfyUI_windows_portable_nvidia_arm64.7z` | https://github.com/Comfy-Org/ComfyUI/releases/download/v0.47.0/ComfyUI_windows_portable_nvidia_arm64.7z |
   | AMD | `ComfyUI_windows_portable_amd.7z` | https://github.com/Comfy-Org/ComfyUI/releases/download/v0.47.0/ComfyUI_windows_portable_amd.7z |
   | Intel | `ComfyUI_windows_portable_intel.7z` | https://github.com/Comfy-Org/ComfyUI/releases/download/v0.47.0/ComfyUI_windows_portable_intel.7z |

   版本会更新：始终以 `/releases/latest` 页面为准，上表 v0.47.0 直链仅作示例。中文安装文档：https://docs.comfy.org/zh/installation/comfyui_portable_windows
2. **解压**：用 7-Zip 解压到**纯英文、无空格**路径，例如 `D:\ComfyUI_windows_portable`。**不要**解压到桌面、C 盘、中文目录；**不要只复制里面的 `ComfyUI` 子目录**（会丢 `python_embeded`）。
3. **启动**：双击根目录 `run_nvidia_gpu.bat`（AMD/Intel 用对应脚本）。看到 `To see the GUI go to: http://127.0.0.1:8188` 即成功，浏览器打开该地址。
   - 使用期间**不要关掉命令行窗口**，关了服务就停。
4. **验证**：浏览器访问 `http://127.0.0.1:8188/system_stats` 能返回 JSON 即 OK。

> Desktop 版：下载 exe 安装 → 自定义路径（非 C 盘 SSD）→ 打开点 Get Started 初始化 → 新建实例。模型目录在设置里搜 "model paths" 确认。

## 第 2 步：装必需插件（约 15 分钟）

ComfyUI 有自带的 **ComfyUI Manager**（菜单里）。两种方式任选：

- **推荐**：Manager → Install Custom Nodes → 搜下面插件名 → Install → 重启 ComfyUI
- **手动**：进 `ComfyUI/custom_nodes/` 目录，`git clone` 下面地址 → 重启

| 插件 | 提供的工作流节点 | 仓库地址 |
|---|---|---|
| ComfyUI-VideoHelperSuite | `VHS_LoadVideo` / `VHS_VideoCombine` | https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git |
| ComfyUI-Easy-Use | `easy showAnything` | https://github.com/yolain/ComfyUI-Easy-Use.git |
| ComfyUI-KJNodes | `ModelPreviewOverrideKJ` / `GetImageRangeFromBatch` / `MiniMaxH3MemoryEfficientSageAttentionPatch` | https://github.com/kijai/ComfyUI-KJNodes.git |
| rgthree-comfy | `Fast Groups Bypasser (rgthree)` / `Power Lora Loader (rgthree)` / `Seed (rgthree)` / `Image Comparer (rgthree)` | https://github.com/rgthree/rgthree-comfy.git |

只登记上面四个默认插件。不要为视频工程安装或调用外部提示词改写、增强或优化插件。遇到此类工作流，使用已审核的提示词直通版本。

以下节点全部是 **ComfyUI 核心内置**（`comfy_extras/`），**不要**为此多装插件：
`MiniMaxH3ReferenceToVideo` / `MiniMaxH3AddGuide`（`nodes_minimax_h3.py`）、`TrimAudioDuration` / `VAEDecodeAudio`（`nodes_audio.py`）、`ComfySwitchNode`（`nodes_logic.py`）、`ResolutionSelector`（`nodes_resolution.py`）、`ManualSigmas` / `BasicScheduler` / `BasicGuider`（`nodes_custom_sampler.py`）、`ComfyMathExpression`（`nodes_math.py`）、`ImageAddNoise`（`nodes_images.py`）、`TextGenerate`（`nodes_replacements.py`）。

> 默认工作流无需 T8mars 的音频或提示词增强插件及 ComfyMath。节点依赖以实际注册与工作流调用为准，加载失败先核对核心版本。

⚠️ `taeh3.safetensors` 是 **TAE 快速 VAE**，放 `models/vae_approx/`（本机实测路径），**不是插件资源**；T8mars 插件只带了它的预览脚本，不影响工作流执行。

## 第 3 步：下载模型（大头，约 52GB）

**国内加速**：把链接里的 `huggingface.co` 换成 `hf-mirror.com`；或用命令行先设 `set HF_ENDPOINT=https://hf-mirror.com`。

**CF 主力 UNET 按显存档选择**（只装其中一份，模板 `UNETLoader.unet_name` 同步改成对应文件名）：

| 显存档 | UNET 文件 | 大小 | 放到哪个目录 | 下载地址 |
|---|---|---|---|---|
| **≤16GB（含 16GB）** | `Minimax-h3_Singularity_ref2va_v3_pruned_int8.safetensors`（默认） | 约 21GB | `models/diffusion_models/` | https://huggingface.co/DataifyResearch/Minimax-h3_Singularity_V3/resolve/main/Minimax-h3_Singularity_ref2va_v3_pruned_int8.safetensors |
| **>16GB（24GB+）** | `Minimax-h3_Singularity_ref2va_v3_int8.safetensors` | 约 34GB | `models/diffusion_models/` | https://huggingface.co/DataifyResearch/Minimax-h3_Singularity_V3/resolve/main/Minimax-h3_Singularity_ref2va_v3_int8.safetensors |

| 模型 | 放到哪个目录 | 下载地址 |
|---|---|---|
| CLIP `qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors`（约25GB） | `models/text_encoders/` | https://huggingface.co/OTMFLY/Qwen3-VL-32B-Ultra-Heretic-MiniMax-H3-ComfyUI-INT8-ConvRot |
| 视频 VAE `minimax_h3_video_vae_fp16.safetensors`（4.9GB） | `models/vae/` | https://hf-mirror.com/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors |
| 音频 VAE `minimax_h3_audio_vae_fp32.safetensors`（605MB） | `models/vae/` | https://hf-mirror.com/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors |
| LoRA `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors`（1.96GB，加速用） | `models/loras/` | https://huggingface.co/lightx2v/Minimax-h3-Turbo/blob/main/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors |

**两个 VAE 都必须下**——视频 VAE 出画面、音频 VAE 出声音，少了音频 VAE 会得到无声视频。

命令行一键下 VAE（在 ComfyUI 根目录执行）：
```bash
set HF_ENDPOINT=https://hf-mirror.com
pip install -U huggingface_hub
hf download Comfy-Org/MiniMax-H3 vae/minimax_h3_video_vae_fp16.safetensors vae/minimax_h3_audio_vae_fp32.safetensors --local-dir ComfyUI/models
```
大文件用支持断点续传的工具（IDM / aria2 / 浏览器恢复下载），断了不用重来。

**共享已有模型**（本机已有模型但 ComfyUI 找不到时）：复制 `extra_model_paths.yaml.example` 为 `extra_model_paths.yaml`，填入模型根目录。本包任务目录里也有 `templates/extra_model_paths.yaml` 可参考。

## 第 4 步：导出你自己的工作流 API（关键！）

**本包不执行界面格式工作流，必须用 API 格式**。两种办法：

1. **从随包底料现场派生**：界面版工作流是唯一权威（`templates/drama-default-workflow/工作流-ui.json`）；本包不维护 API 副本。AI 按 `skills/python-script-generator/references/workflow-to-api.md` 分析底料、按本次任务需要的链路上开关后，现场转换成任务目录的 `workflow.api.json`；需要续接链、更多图片槽或开关 LoRA 时同样在转换前按需定制。
2. **导出你自己的**：在 ComfyUI 里调好工作流 → 菜单 **Workflow → Export (API)** → 保存为 `xxx.api.json`。
   - ⚠️ **不要点普通的 "Export"**（那是界面格式，顶层是 `nodes`/`links` 数组，Runner 不能直接执行）
   - API 格式顶层是节点字典 `{"1":{"class_type":...}}`
   - 界面格式发给 AI 也能用（Runner 内置转换器会转），但推荐直接给 API 格式

## 第 5 步：验证全链路

```bash
# 1. ComfyUI 在线
curl http://127.0.0.1:8188/system_stats

# 2. 工作流校验（不提交任务）
python run_all.py --check --config project.json
```
`--check` 会在终端打印输出配置摘要（画幅/清晰度/最终宽高/帧率），不写管理文档；完整能力事实用 `h3av capability context --project P` 查看。全绿就可以把素材放进任务目录，按 README 的一句话流程出片了。

## 常见问题

- **工作流节点报红/缺失**：插件没装全或 ComfyUI 版本太旧 → 回第 2 步
- **加载模型报 not found**：文件放错目录或文件名不对 → 对照第 3 步表格
- **显存不够 / 选错权重**：CF 主力 Singularity V3 16GB 档用 `Minimax-h3_Singularity_ref2va_v3_pruned_int8.safetensors`（约21GB）；显存 >16GB 用 `Minimax-h3_Singularity_ref2va_v3_int8.safetensors`（约34GB）。切换后必须同步改工作流 `UNETLoader.unet_name`，不能保留旧文件名。
- **下载慢/断线**：换 `hf-mirror.com` 镜像 + 断点续传工具
- **更多 H3 教程**：https://comfyui-wiki.com/zh/tutorial/advanced/video/minimax/minimax-h3
