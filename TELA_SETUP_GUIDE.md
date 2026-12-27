# Tela 引擎：安装、权重与验证引导

> 适用：决定用 **Tela 引擎**跑本包舞蹈 / 短剧 / 动作迁移三条视频路线的用户。
> **触发时机**：任务选定执行引擎为 Tela 之后、写任何提示词之前；或用户说"tela 怎么装 / 第一次用 Tela"时。AI 必须按本文引导，不要只丢一句"请自行安装"。
> 用 ComfyUI 的用户看 `COMFYUI_SETUP_GUIDE.md`，与本文无关。
>
> **来源约定**：标「官方」的内容取自 Tela 仓库 `sfumato-ai/tela` 的 `README.md` 与 `docs/cli.md`（基础说明 v0.5.18，视频解码更新至 v0.5.22；本包出片验证基线 0.5.4）；标「本包做法」的是本包自己的规定。
> Tela 的安装、用法与权重下载是本包里的**知识**，由 AI 按用户各自的环境来设置——本文不包含任何一台机器的路径。Tela 程序本体按官方 Releases 安装；权重由 `python tools/setup_tela.py plan` 只读列缺、用户确认后 `apply --confirmed` 下载，不静默安装。

## 0. Tela 是什么，本包怎么用它

- Tela 是 Sfumato 为 MiniMax-H3 写的原生推理引擎：一个可执行文件，自带量化后的 DiT 权重加载、采样与视频编码。子命令只有四个（官方）：
  `tela render`（一次性渲染）、`tela serve`（常驻 HTTP 服务）、`tela doctor`（环境体检）、`tela quantize`（自己做量化）。
- 它**不经过 ComfyUI**：不需要 ComfyUI、不需要 Python 环境、不装插件；要的只是 NVIDIA 显卡驱动、`ffmpeg` 与 `ffprobe`。
- 本包的用法（本包做法）：执行入口仍然只有 `runner/run_all.py` 一个。Tela 路线下 AI 不分析用户的工作流，改为选用包内的 Tela 模板
  （`templates/tela/`），其余流程（段计划、提示词、参考图权责、构建配置、状态机、续跑、合成）与 ComfyUI 路线完全相同。细节见
  `skills/python-script-generator/references/tela-engine.md`。
- **Tela 侧有两条生图链路**：视频工程走 `runner/`（图片模板 `templates/tela/image/h3-image-t2i.json` / `h3-image-i2i.json`，节点类型 `TelaImage`），Galgame 走它自己的单文件启动器（`TelaImageClient`，`tela render` cli 通道，引擎由 `galgame.json` 的 `image_generation.engine` 决定）。`tools/gen_image.py`（Qwen2.1）仍只走 ComfyUI —— 它不在 H3-Image 链路上。这两条链路是可用能力，不是默认路线：图片默认仍走 ComfyUI + Qwen2.1，只有用户明确要求同源或指定 Tela 出图时才用它们，口径以仓库根 `IMAGE_GEN.md 引擎` 为准。
- **引擎锁定一次，不在运行中切换**（本包做法）：引擎在 P1 能力确认后写入 `project.json.engine`，这是唯一运行权威；启动器只传递该引擎，命令行 `--engine` 必须与它相同，否则 Runner fail-fast。若本机也装有 Tela，为已锁定的 ComfyUI 工程登记 `project.tela.json` 视图仅作结构对照/历史迁移观察，不会让启动器自动切引擎；缺二进制、缺权重或 OOM 都原样失败，不自动回退。要换引擎请新建项目并重做能力确认。
- Tela 引擎本身不会自动下载模型；本包的 `tools/setup_tela.py` 只读列缺，用户确认后 `apply --confirmed` 才下载权重（见 §4、第 9 节）。

## 1. 先判断：这台机器该用哪套权重

Tela 的 DiT 主干按架构与显存档分两套默认（用户 2026-12-09 定）：

| 显卡 | 架构 | 默认方案 | 本包写法 |
|---|---|---|---|
| RTX 50 系 16GB 档（5080 / 5070 Ti 等） | `sm_120` / `sm_121`（Blackwell） | **Tela 原生 NVFP4 Ref2VA（12.83GiB）**；未装则先 `setup_tela.py plan` 列缺、确认后 `apply --confirmed` 补官方 NVFP4，不静默回落本地 hybrid | `minimax-h3-ref2va-nvfp4` + `dit=nvfp4a8,vae-video-dec=int8` |
| RTX 50 系 24GB+ 档、RTX 30 / 40 系 | `sm_86` / `sm_89` / `sm_120` / `sm_121` | 官方 INT8 Ref2VA（默认） | `minimax_h3_ref2va_pruned_int8_convrot` + `dit=int8` |

**AMD / 非 NVIDIA 不属于 Tela 适用范围**：Tela 的官方 fatbin 只覆盖 NVIDIA `sm_86` / `sm_89` / `sm_120` / `sm_121`；**`sm_75`（Turing / RTX 20）与 `sm_80`（A100/H100）被官方明确排除**，AMD 上 `tela serve` 跑不起来。AMD / sm_75 / sm_80 机器出片走 ComfyUI，权重同样选 INT8；不要照本表给这些机器配 Tela 权重。`tela doctor` 对非 `sm_86/89/120/121` 只会标 `untested`，本包探针与 Runner 会把它当作“不能作为默认可运行环境”（`untested` 不等同于 supported）。

- `dit` 量化只有 `bf16` / `int8` / `w4a4` / `w4a8` / `nvfp4` / `nvfp4a8` 几档；官方 INT8 Ref2VA 对 `sm_86` / `sm_89` / `sm_120` / `sm_121` 都适用。**NVFP4 只有 RTX 50 系（sm_120 / sm_121）支持**；RTX 40 系与更老的 NVIDIA 卡用官方 INT8。
- **16GB 档的 NVFP4 默认是 Tela 原生的 `minimax-h3-ref2va-nvfp4.safetensors`（12.83GB，`sfumato-ai/MiniMax-H3-NVFP4`）**。它是 Ref2VA 专用权重：覆盖 Ref2VA 多参考视频、I2V、`--frames 1` 静态图；本 Skill 只走 Ref2VA 路径。
- **ComfyUI 打包的 b25-49 融合 NVFP4 已退出 Tela 自动选模**：`minimax_h3_hybrid_fl2va_ref2va_b25-49_nvfp4.safetensors` 的 `comfy_quant` 标记是 `nvfp4`，`weight_scale` 为 CUTLASS 128x4 swizzled 布局；Tela 的 H3 loader 只接受线性 ModelOpt scale，会在加载时直接报 `unsupported ComfyUI NVFP4 checkpoint`。它仍在 `profiles.nvfp4_hybrid` 里保留来源信息，但 `auto_select=false`。
- **官方 INT8 是 12GB+ / 40 系 / 24GB+ 的 Ref2VA 默认权重**（`minimax_h3_ref2va_pruned_int8_convrot.safetensors`，约 21GB）；50 系 16GB 档默认官方 `minimax-h3-ref2va-nvfp4`。Ref2VA 段用 `tela-video-ref2va` 模板：提示词的 `<Picture>` / `<Video>` / `<Audio>` 标签注入 `ref_image_*` / `ref_video_*` / `ref_audio_0` 槽。需要首尾帧锚定时，Profile 选 FL2VA，走 `tela-video-fl2va` 的 `first_frame` / `last_frame`，不要把所有段强行塞进 Ref2VA（见 §3 模板表与 `tela-engine.md`）。
- `resolver.format_by_vram_tier` 现在是 `8gb → W6A8`、`16gb → NVFP4`；`never_auto_files` 排除模式专用权重与 Ref2VA INT4，`ref2va-nvfp4` 只作为 16GB 档的 Ref2VA 默认。**12GB 及以上只认官方 INT8/NVFP4**：`allow_fallback=false` 会真正拦掉本地 INT8 融合主干，只装 hybrid 时解析直接失败并提示先跑 `setup_tela.py plan`。“工程里同时出现两份 NVFP4”会被拦，因为一个 `tela serve` 只能装一份权重。
- 官方说明 `tela doctor` 会给出 6–24 GB 显存的驻留方案；显存紧张时可用 `--vram-budget`（如 `6gb`）设上限。显存具体能跑多长、多大的段以 `tela doctor` 的报告和实测为准，本包不替它下结论。
- 不知道显卡架构也没关系：第 5 步的 `tela doctor` 会报出来；**只有 `support=supported` 才自动选方案**，`untested` 会要求显式确认，`sm_75/80` 直接判为不支持。

**按显存取预算（起点，不是保证）**：探针 `check` 会按 `tela doctor` 报的 `vram_total_mb` 给推荐档，写进 `execution-policy.json` 的 `tela_vram_budget`；启动器以 `TELA_VRAM_BUDGET` 传给 serve（环境变量可覆盖，`--vram-budget` 只在 render 时直接生效）。

| 物理显存 | 建议预算 | 方案 | 首轮试片 |
|---|---|---|---|
| 8 GB | `6gb` | W6A8 兼容档（官方无 8GB Ref2VA 权重；`dit=int8` 激活） | 0.3–0.5MP；single_pass ≤651 帧，实际受 OOM 限制 |
| 12 GB | `8gb` | 官方 INT8 `minimax_h3_ref2va_pruned_int8_convrot`；显存告急时显式 `--profile int4`（不自动回落） | 0.4–0.6MP；single_pass ≤651 帧，实际受 OOM 限制 |
| 16 GB | `16gb` | 50 系默认官方 Tela 原生 NVFP4 `minimax-h3-ref2va-nvfp4`（仅 Ref2VA）；40 系 / 未装 NVFP4 时用官方 INT8 | 1.0MP；single_pass ≤651 帧，实测 328 帧通过 |
| 24 GB | `16gb` | 官方 INT8；要用 NVFP4 需显式 `--profile nvfp4` 且确认模式 | 0.6–1.0MP；更长优先窗口化 |
| 32 GB+ | `auto` | 官方 INT8；要用 NVFP4 需显式指定 | 0.8–1.3MP；长视频优先窗口化 |

**Tela 长视频采用窗口化执行合同（`TELA_LONG_VIDEO_POLICY`），不再把 15 秒 / 384 帧当全局上限**：

- CF 当前打包工作流的单 Job 仍是 15 秒；Tela single_pass 可到 **651 帧（约 27.1 s）**，这是上游 Spark 的能力点，不是每张卡 / 每种分辨率 / 每套权重都能跑到。更长或显式要求时走 `windowed_long_video`。
- 窗口帧数必须符合 `17j+5` 网格（最小 39，常见 90 / 107 / 124 / 141）；`window_plan.expected_windows` 由 `tools/tela_window_plan.py` 按总帧数、窗口与 overlap 计算，AI 不手填。窗口提示词用 ` || ` 一窗一块，块数必须等于窗口数。
- 参数分两条通道：`server` 只把真实帧数写进 `execution-policy.json` 的 `tela_serve_args`（`tela serve` 的启动参数）；`cli` 由 Runner 把每个 Job 的 `--window-frames / --window-overlap / --window-blend / --window-rope` 追加到 `tela render`。HTTP 请求级 `window_*` 会被 serve 忽略，所以 **windowed 第一阶段只走 cli**。
- `pin` / `pin:carry` 支持全部 sampler；`warmup:4:5` / `average` 只支持 0-history sampler。`rope=global` 保留跨窗口全局时间坐标，同一连续动作默认用它；`local` 只用于每窗独立重置的明确设计。
- **显存预算只决定用哪套工作流 / 权重档**，永远不作为切窗、缩时长、降分辨率的理由。OOM 让任务明确失败，把原样错误报给用户；换挡顺序 w6a8 → int4（显式 `--profile int4`）→ NVFP4（显式 `--profile nvfp4`），降 MP 要用户确认。
- **运行期还要验日志**：Runner 读窗口日志的 `windows=N`，必须等于构建期 `expected_windows`。不一致立即中止，并把该段产物改名为 `*.badwindows.mp4`，禁止进入合成；`windowed` 任务日志没有窗口记录 = UNVERIFIED，不静默放行。外接服务请把 `execution-policy.json` 的 `tela_server_log` 指到它的日志。
- 实测依据（历史数据，当时用旧 INT8 混合主干；现默认官方 INT8/NVFP4）：RTX 5080 16 GB、1.0MP / 736×1344 / 328 帧（13.38 秒）——单窗峰值 14.99 GB、单段 5 分 03 秒；默认预算 `12gb` 时同一段被切成 6 窗（90 帧/窗、重叠 12 帧、`blend=pin`），耗时反而更长（6 分 08 秒），且每个窗口重读整段提示词，段内姿态会跳（见 `TROUBLESHOOTING.md` §28）。651 帧尚未在本机实测；过不去就报 OOM，不许偷偷改窗口计划。


文本编码器（Qwen3-VL）默认是 `qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors`（约 24.56GB，Tela int8 格式）。启动器按 `execution-policy.json` 的 `tela_text_encoder`（或环境变量 `TELA_TEXT_ENCODER`）显式传 `--text-encoder`；没有配置时，只有该文件确实在 `text_encoders/` 才用它，否则交回 Tela 的 `text=auto` 并提示“可能与 skill 默认不同”。Tela 的 Qwen3-VL 加载器只支持 `int8` / `int4`，**这份文件必须请求 `text=int8`**；`text=int4` 需要另一份 w4 格式的编码器，目录里没有时不要降级，否则会在加载阶段失败。`text=int8` 约 36GB 权重走 mmap，主机内存不足 48GB 会先撞内存墙；这是真实风险，应显式更换匹配的 int4 编码器，而不是把 int8 文件当 int4 读。显存档位表不再因主机内存自动改 `text_quant`。

**本包两份模板各自要哪份权重**（清单的唯一事实来源：`templates/tela/profiles.json`）：

| 模板 | 用途 | DiT 权重 | LoRA |
|---|---|---|---|
| `tela-video-ref2va.json` | 多参考图视频（Ref2VA）、动作引导、普通连续性参考 | 模板底料 `…int8`（官方）；50 系 16GB 构建时由 resolver 覆盖为官方 `minimax-h3-ref2va-nvfp4`；8 GB 显存用 W6A8 兼容档；模式专用 INT4 需改模板 | `pika_h3_flex_ref2va_v1_bf16.safetensors` |
| `tela-image.json` | 静态图（`frames=1`，走 Ref2VA 权重） | 模板底料 `…-int8`（图片能力由条目声明）；16GB 档可用 `minimax-h3-ref2va-nvfp4` | `pika_h3_flex_ref2va_v1_bf16.safetensors` |

**视频模板不止 Ref2VA**：模板由 `task/model-plan.json` 的 Profile 决定，不是所有段都走
`tela-video-ref2va`：

| 模板 | 用途 | 关键输入 |
|---|---|---|
| `tela-video-ref2va.json` | 多参考图视频（人物/服装/场景/道具）、动作引导 | `ref_image_0..7`、`ref_video_0` |
| `tela-video-fl2va.json` | 首帧 + 尾帧，或 pi-H3 1.5 DWD / Video VAE Adapter | `first_frame`、`last_frame`、`dwd_adapter` |
| `tela-video-i2va.json` | 单起始画面 | `first_frame` |
| `tela-video-l2va.json` | 只有结束画面 | `last_frame` |

Ref2VA 路线可以**一份 Ref2VA 权重 + 基础组件 + 一个 LoRA** 跑；FL2VA / pi-H3 需要各自的
FL2VA 底模、Adapter / 采样配方，不能拿 Ref2VA 模板冒充首尾帧能力。具体选择规则见
`references/model-selection-policy.md` 和 `references/model-profiles/catalog.json`。

**本机已有的权重不会被盲目采用。** 自动选择只看 `tela doctor` 的实际扫描结果，并要同时满足：格式在 `profiles.json` 的兼容表里、`capabilities.video`（模板 `audio=generate` 时还要 `audio`）为真、GPU 架构匹配。三个名字容易混：

| 文件 | 实际能力 | 能否自动选作 Ref2VA 视频 |
|---|---|---|
| `minimax-h3-ref2va-nvfp4.safetensors` | Tela 原生 NVFP4（12.83GB） | 能：50 系 16GB 档默认，配 `dit=nvfp4a8,vae-video-dec=int8`；只覆盖 Ref2VA / I2V / 单图 |
| `minimax_h3_hybrid_fl2va_ref2va_b25-49_nvfp4.safetensors` | ComfyUI NVFP4 融合主干（jfar-z，12.53GB） | **不能**：`comfy_quant` 为 nvfp4、scale 是 CUTLASS 128x4 swizzled；Tela 只接受线性 ModelOpt scale，加载直接报错 |
| `minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors` | INT8 融合主干 | 能：旧工程兼容；12GB+ 不再自动选，需显式 `--checkpoint`（AMD 不走 Tela） |
| `minimax_h3_hybrid_fl2va_ref2va_b25-49_w6a8.safetensors` | W6A8（6bit 融合主干） | 能：8GB 显存档的登记兼容档，`doctor` 标成 `BF16` 只是文件名回落，登记格式优先 |
| `minimax_h3_image_pruned_bf16.safetensors` | 仅静态图 | **不能**：缺 `video` 能力 |
| `minimax-h3-ref2va-int4.safetensors` | INT4（Ref2VA 专用） | **不能自动选**：只能显式 `--profile int4` 或手动改模板 |

自动选模默认只认官方 Ref2VA（官方 INT8 / 16GB 档官方 NVFP4）；8GB 档保留登记过的 W6A8 兼容档，其余本地 hybrid 不再冒充官方。Ref2VA INT4 被 `never_auto_files` / `never_auto_select` 排除，需要时显式指定。只装了模式专用权重而没有兼容 Ref2VA 主干时，解析器直接报“无兼容 Ref2VA checkpoint”，不会替用户猜模式。

## 2. 第 1 步：安装 tela

**前提**（官方）：NVIDIA 驱动支持 CUDA 12.8+；`ffmpeg` 与 `ffprobe` 在 `PATH` 上。

**方式 A：官方预编译包**（官方）——到 Tela 仓库的 GitHub Releases 下载 `tela-windows-x86_64.zip`（Windows）或 `tela-linux-x86_64.tar.gz`（Linux）。
预编译包是覆盖 `sm_86`、`sm_89`、`sm_120` 的多架构 fatbin。解压后让 `tela` 能被找到：Linux 的做法是把包解到 `~/.local` 并把 `~/.local/bin` 加进 `PATH`；
Windows 把 `tela.exe` 所在目录加进 `PATH`，或者直接把 `tela.exe` 的完整路径记下来交给本包（§6 的 `tela_bin`）。发行包内的目录结构以 Releases 页面为准。

**方式 B：从源码编译**（官方；需要 CUDA Toolkit 12.8+、CMake 3.28+、Ninja，以及 Linux 上的 `g++-13` / `g++-15` 或 Windows 上的 MSVC 2022）：

```bash
git clone https://github.com/sfumato-ai/tela.git && cd tela
cmake -S native -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_CUDA_ARCHITECTURES=native
cmake --install build --prefix ~/.local
tela doctor
```

Windows 要在「x64 Native Tools Command Prompt for VS 2022」里执行同样的命令。

**0.5.22（ABI v5）** 已核对 Windows 发行包版本、CLI 帮助和参数登记。见 [官方发布包](https://github.com/sfumato-ai/tela/releases/tag/v0.5.22) 和 [上游解码参数](https://github.com/sfumato-ai/tela/blob/v0.5.22/docs/cli.md)。新版实际出片待验证。更新用户级 `TELA_BIN` 后重启终端或宿主，再核对工程 `execution-policy.json` 中优先级更高的 `tela_bin`。旧工程自带的 Runner 和探针需要按当前合同重新构建才能使用新版检查。

默认沿用 `vae-video-dec=int8`。需要测试原生 FP16 视频解码时，在 0.5.22+ 的实际 Job 中指定 `vae-video-dec=fp16`，保留原 DiT 量化及其余采样设置。需备好 `vae/minimax_h3_video_vae_fp16.safetensors`，混用两种解码时两份权重都要保留。模型档案已绑定完整 quant 时须同步选择匹配的档案并重新解析。服务端版本以目标服务为准，客户端本地有权重不能证明远端已安装。

**升级到新版**（官方发版节奏很快，0.4.x 一天几版）：下载新的 `tela-windows-x86_64.zip` → 用 `SHA256SUMS.txt` 核对哈希 → 解压成 `build/tela-v<版本>`（不要覆盖旧目录，旧版留着回滚）→ `tela.exe --version` 确认。本包已实测 0.5.4（`abi v4`）：`serve` 8 秒 ready，`--quant` / `--checkpoint` / `--vram-budget` 写法不变，图片接口（`/v1/images/generations`、`/v1/images/edits`）与视频接口（`/v1/videos`）都照旧可用。**0.4.36 起单请求可带多条 guide（`<Video 1..K>`）**，但 Runner 的策略是「默认只送 1 条」：配多条直接报错，只有显式 `guide_mode=concat`（合计 ≤12 s）才拼成一条，显式 `slots` 才分槽。单条参考超过 12 s 直接报错，不自动截断。`tela` 只会暴露 `render` / `refmod` / `serve` / `doctor` / `quantize` 五个子命令（0.5.x 起没有 `image`，出图就是 `render -o x.png`）。

**本包怎么找可执行文件**（本包做法，固定顺序）：`execution-policy.json` 的 `tela_bin` → 环境变量 `TELA_BIN` → `PATH`。不需要修改任何脚本。

## 3. 第 2 步：模型目录

Tela 找模型目录的顺序（官方）：`--models <目录>` → `$TELA_MODELS` → `~/.tela/models` → `~/ComfyUI/models`。目录下固定四个子目录：

```text
<模型目录>/
├── diffusion_models/     # DiT 主干权重（.safetensors）
├── text_encoders/        # 文本 / 图像编码器
├── vae/                  # 视频 VAE、音频 VAE、（可选）静态图 VAE
└── loras/                # LoRA
```

- **新用户**：建 `%USERPROFILE%\.tela\models`（Windows）或 `~/.tela/models`（Linux / macOS），再建上面四个子目录。
- **已有 ComfyUI 模型目录的用户**：Tela 只认 `diffusion_models/` 这一个子目录名，所以要让模型目录直接指向 ComfyUI 的 `models` 目录。官方做法是软链接（`ln -s ~/ComfyUI/models ~/.tela/models`）；
  ComfyUI Desktop 的模型目录不在 `~/ComfyUI` 下时，设置 `TELA_MODELS` 或把目录写进本包的 `tela_models`（§6）即可，不必移动任何文件。
  Windows 上也可以用目录联接（`mklink /J "%USERPROFILE%\.tela\models" "<ComfyUI 的 models 目录>"`，不需要管理员权限）——这一条是本包补充的做法，不是官方文档原文。
- 两种引擎共用一个模型目录时，Tela 的权重清单接口会把目录里所有名字含 h3 / minimax 的文件都列出来，包括 ComfyUI 格式的那部分；本包 Runner 只核对模板点名的那一个文件，不受影响。
- **路径尽量纯 ASCII**：Tela 在 Windows 上是窄字符入口，含中文的路径可能读不了（本包把送给 Tela 的输入文件先暂存到纯 ASCII 目录，但模型目录与可执行文件本身请尽量避开中文与空格）。

## 4. 第 3 步：下载权重

下载命令是官方原文，用 `huggingface-cli`（新版 huggingface_hub 里同一命令叫 `hf download`，参数相同）。Windows 用户可以在 Git Bash 里执行，或者按仓库页面逐个下载后按 §3 的目录放好。
**下载之前必须经用户确认**（见第 9 节）；`tools/tela_env.py check` 的输出里每一项都带对应的下载命令，直接用它生成的清单，不要手抄。

**本包引导脚本**（同一份 `profiles.json`，不手写第二份文件名）：

```bash
python tools/setup_tela.py plan --models <模型根目录> --tier auto --out tela-plan.json
# 只读：列出基础组件、当前档位官方 Ref2VA、Pika LoRA 的仓库/直链/目标目录/体积
python tools/setup_tela.py apply --plan tela-plan.json --confirmed --plan-sha256 <plan 打印的指纹>
# 只有用户看过 plan 并明确同意后才下载；无 --confirmed 直接拒绝
```

启动器（`start_gen.ps1`）的 Tela 分支也只做同样两段：先 `resolve-ref2va` 只读解析；缺权重时调 `setup_tela.py plan` 打印清单，交互模式询问 `y/N`，只有输入 `y` 才 `apply --confirmed`；`--silent` 不下载。ComfyUI 分支不触发任何 Tela 权重下载。

- `--tier auto`：已有官方 NVFP4 就选 NVFP4，否则官方 INT8；`--tier int8|nvfp4` 可显式指定。
- `--preset video|image|all`：`image` 额外列静态图 VAE。
- 直链由 `repo` + `path_in_repo` 拼成 `https://huggingface.co/<repo>/resolve/main/<path>`；`--mirror-hf` 换成 `hf-mirror.com`。
- Pika LoRA 官方只登记仓库、没有给仓库内路径，plan 会标 `manual` 并给仓库地址，**不猜路径、不自动换文件名**；下载前按仓库页面核对。
- 下载支持 aria2c 断点续传；没有 aria2c 时回退 Python Range 续传；按 `approx_gb` 做 90% 体积下限校验。
- 脚本不安装 Tela 程序本体，也不改系统环境；程序本体仍按 §2 的官方 Releases 安装。


**基础组件**（必需；文本编码器与 VAE 来自两个仓库）：

```bash
export TELA_MODELS="${TELA_MODELS:-$HOME/.tela/models}"
# 文本编码器：Tela 只支持 int8/int4；这份是 INT8-ConvRot，请求必须 text=int8
huggingface-cli download OTMFLY/Qwen3-VL-32B-Ultra-Heretic-MiniMax-H3-ComfyUI-INT8-ConvRot \
  text_encoders/qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors \
  --local-dir "$TELA_MODELS"
# 视频 / 音频 VAE
huggingface-cli download Comfy-Org/MiniMax-H3 \
  vae/minimax_h3_video_vae_int8_convrot.safetensors \
  vae/minimax_h3_audio_vae_fp32.safetensors \
  --local-dir "$TELA_MODELS"
```

**DiT 主干**——按 §1 选一套。注意官方把 DiT 放在仓库的 `dit/` 下，要先下到临时目录再移进 `diffusion_models/`：

```bash
# 50 系 16GB 档默认：Tela 原生 NVFP4，仅 Ref2VA（约 12.83 GB）
huggingface-cli download sfumato-ai/MiniMax-H3-NVFP4 \
  dit/minimax-h3-ref2va-nvfp4.safetensors \
  --local-dir /tmp/h3-dl
mv /tmp/h3-dl/dit/minimax-h3-ref2va-nvfp4.safetensors "$TELA_MODELS/diffusion_models/"

# 12GB+ / 40 系 / 24GB+ 通用默认：官方 INT8 Ref2VA（约 21 GB）
huggingface-cli download Comfy-Org/MiniMax-H3 \
  diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors \
  --local-dir /tmp/h3-dl
mv /tmp/h3-dl/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors "$TELA_MODELS/diffusion_models/"

# 8GB 显存档（官方没有 8GB Ref2VA）：W6A8 兼容档，约 16 GB
# minimax_h3_hybrid_fl2va_ref2va_b25-49_w6a8.safetensors

# INT4（通用备用）。只需要 ref2va 这一份，约 11.77 GB
huggingface-cli download sfumato-ai/MiniMax-H3-INT4 \
  dit/minimax-h3-ref2va-int4.safetensors \
  --local-dir /tmp/h3-dl
mv /tmp/h3-dl/dit/minimax-h3-*.safetensors "$TELA_MODELS/diffusion_models/"
```

**LoRA**：

```bash
# FL2VA 8 步 turbo（只有用首尾帧模板才需要）；仓库内路径以 Comfy-Org/MiniMax-H3 页面为准
huggingface-cli download Comfy-Org/MiniMax-H3 \
  loras/minimax_h3_fl2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors \
  --local-dir "$TELA_MODELS"
# Ref2VA 6 步蒸馏 LoRA：pika_h3_flex_ref2va_v1_bf16.safetensors，仓库 Pika-Labs/Pika-H3-Flex，放进 loras/
```

Tela 官方文档没有给出 Pika LoRA 的下载命令，只给出了仓库名 `Pika-Labs/Pika-H3-Flex` 与文件名 `pika_h3_flex_ref2va_v1_bf16.safetensors`；仓库内的路径以仓库页面为准。

**可选**：2D 静态图 VAE（官方：`ostris_h3_image_vae_fp16.safetensors`，1.11 GB，静态图首选；没有则回退到官方的 `minimax_h3_image_vae_fp16.safetensors`，再回退到 3D 视频 VAE）。只出视频可以不下。

```bash
huggingface-cli download ostris/ostris_h3_image_vae \
  ostris_h3_image_vae_fp16.safetensors \
  --local-dir "$TELA_MODELS/vae"
```

**可选：独立超分权重**（只有用 `h3av upscale` / Runner 的 `--upscale` / `post.upscale` 时才需要；不超分可以不下）。目录布局与仓库内路径一致，可以直接 `--local-dir "$TELA_MODELS"`：

```bash
# SeedVR2 3B INT8-ConvRot（4K 常用；约 3.2 GB）+ 配套 EMA VAE（约 0.47 GB）
# 必须用 Comfy-Org 这份转换版：带 positive_conditioning / negative_conditioning 张量，Tela 才认。
huggingface-cli download Comfy-Org/SeedVR2 \
  diffusion_models/seedvr2_3b_int8_convrot.safetensors \
  vae/seedvr2_ema_vae_fp16.safetensors \
  --local-dir "$TELA_MODELS"

# RelayVSR x2（快；只支持固定 x2 / x4，x4 文件名按仓库页核对）
huggingface-cli download Comfy-Org/RelayVSR \
  diffusion_models/relayvsr_x2_lightx2v_int8_convrot.safetensors \
  vae/relayvsr_flash_vae_x2_fp32.safetensors \
  --local-dir "$TELA_MODELS"
```

- 社区里的 `seedvr2_ema_3b_fp16.safetensors`（如 numz/SeedVR2_comfyUI）**不行**：缺 `positive_conditioning` / `negative_conditioning`，Tela 会报 `unrecognized --upscaler checkpoint`。
- SeedVR2-7B 的权重文件名 Tela 认 `seedvr2_7b_int8_convrot.safetensors`，16GB 卡未验证，来源以仓库页为准。
- 这份权重不在 `tela_env.py check` 的清单里（该清单只覆盖生成通道），超分前用 `h3av upscale`（默认 dry-run）看 Tela 能否认到权重。

**网络不通时**（本包补充，非 Tela 官方内容）：HuggingFace 可换镜像端点——命令前先 `set HF_ENDPOINT=https://hf-mirror.com`（Windows）或 `export HF_ENDPOINT=https://hf-mirror.com`；镜像上没有的仓库按用户所在网络环境另找来源，找不到就如实告诉用户，不要换成名字相近的别的权重。

## 5. 第 4 步：验证

先跑官方体检（官方：检查显卡、`sm_arch`、显存驻留方案、模型路径、缓存与 `ffmpeg`）：

```bash
tela doctor
```

再跑本包的只读探针（本包做法；**不下载、不安装、不改任何文件**）：

```bash
python tools/tela_env.py check                  # 按显卡自动选权重方案，核对视频主模板需要的那份权重
python tools/tela_env.py check --profile int4   # 显卡不是 Blackwell 时
python tools/tela_env.py check --template tela-video-ref2va.json --template tela-image.json   # 按实际使用的模板逐个核对
python tools/tela_env.py check --project <任务目录>/project.json                           # 构建之后：按实际用到的模板核对，最准
python tools/tela_env.py resolve-ref2va --json   # 启动器用它挑权重：返回 checkpoint + 配套 quant，或逐条列出拒绝原因
```

`resolve-ref2va` 是启动器的自动选项来源：只在 `tela doctor` 认到的权重里挑，名称按完整文件名精确对应，格式必须在 `profiles.json` 的兼容表内，能力要满足视频（模板带 `audio=generate` 时还要音频）。没有合格候选时退出码 `1`，不起来服务。

退出码：`0` 环境就绪；`1` 有缺失或不满足，逐条列出，每项附带下载命令与落位说明；`2` 探针自身跑不起来（找不到 tela、`doctor` 失败）。
探针**不能**确认的事：LoRA 是否在 Tela 支持的格式内、显存是否够跑目标段长——这两项只有真跑一段才知道。

**Tela 模型四道硬门（缺模型必须在用户双击启动前暴露，不能靠启动后才报错）**：

1. **AI 生成执行配置之前**：按本次选用的模板跑 `python tools/tela_env.py check --models <models根目录> --template <本次模板>`；退出码非 0 就停止生成任务脚本，只向用户展示缺失清单与下载命令，**未经用户同意不下载**。
2. **构建阶段**：`engine=tela` 时 `templates/build.py` 自动跑 `tela_env.py check --project project.json`，models 目录以**本次构建即将写入的** `execution-policy.json.tela_models` 为准（缺了才回落旧 policy / `TELA_MODELS`）。任一失败即终止构建，不产出一份看似完整但无法运行的任务。
3. **服务启动前（启动器）**：先解析有效 checkpoint + quant，再跑同一份 `check` 预检（ComfyUI 工程切到 Tela 时不把 ComfyUI 工作流塞给它），随后做端口预检；全过才起 `tela serve`。
4. **服务启动后**：Runner 的 `check_models()` 再核对一次权重、LoRA 与模型目录——按 `diffusion_models/`、`loras/` 等子目录分别核对，放错目录算缺；checkpoint 与 quant 也必须成对。

四道门分别对应"生成前 / 构建时 / 起服前 / 启动后"；磁盘存在 ≠ 服务已注册，后两道不可省。ComfyUI 母板工作流不能交给 Tela 直接执行——Tela 只接受恰好一个 `TelaVideo` / `TelaImage` 节点的参数模板；段落计划、H3 提示词、参考图、音频、续接、状态机与合成在两条引擎路线间共用，母板节点拓扑与第三方插件不迁移。

## 6. 第 5 步：把结果写进构建配置

探针通过后，把它打印的 `policy_hint` 写进 `task/build-config.json` 的 `execution_policy`（本包做法）：

| 键 | 含义 | 什么时候写 |
|---|---|---|
| `tela_bin` | tela 可执行文件 | 不在 `PATH` 上时写探针给出的路径 |
| `tela_models` | 模型目录 | 模型目录不在 `~/.tela/models` 时写 |
| `tela_transport` | `server`（缺省）或 `cli` | 缺省不写；不想跑常驻服务时写 `cli` |
| `tela_workdir` | Tela 工作目录 | 仅当任务目录与系统临时目录都含非 ASCII 字符时才需要 |
| `tela_base_url` | Tela 服务地址（缺省 `http://127.0.0.1:8791`） | 要换端口、或与 ComfyUI 同时跑时写；**不要拿 `base_url` 冒充 Tela 地址** |

同一个任务目录里不要写别人的路径：构建配置属于任务资料，随任务目录走，不进本仓库。

**显卡不是 Blackwell 时**，除了换权重，还要把模板的权重名与量化改掉（在 `workflows[]` 的 `set_inputs` 里，构建时落进模板副本，原模板不动）：

```json
"set_inputs": {"1": {"checkpoint": "minimax-h3-ref2va-int4.safetensors", "quant": "dit=w4a8,vae-video-dec=int8"}}
```

## 7. 两种通道：`tela serve` 与 `tela render`

| | `tela_transport: server`（缺省） | `tela_transport: cli` |
|---|---|---|
| 怎么跑 | Runner 向常驻的 `tela serve` 发 HTTP 请求 | 每段起一个 `tela render` 子进程 |
| 权重与编码器缓存 | 常驻（官方：`tela serve` 让 DiT、编解码器与 Qwen3-VL 前缀缓存保持热态） | 每段重新加载 |
| 谁来启动服务 | 任务目录的 `一键启动.bat`：拉起自己的 `tela serve`，等 `/health` 就绪后跑 Runner，结束时收掉自己拉起的进程。与 ComfyUI 分支同一纪律：**不做在线复用**，服务生命周期绑定启动窗口（关窗 / Ctrl+C 即全停） | 不需要服务进程 |
| 中断后 | 服务端还在跑的任务可以直接续等取回，不重复提交 | 交互重跑自动重试该段；一键启动脚本每次都会自动带 `--retry-failed`（直接调 Runner 的静默代跑才需手动加） |
| 适合 | 多段任务（推荐） | 单段试片、不便常驻服务的机器 |

用户双击的入口不变：**任务根目录的 `一键启动.bat` → `start_gen.ps1` → 引擎服务 + Runner**。引擎不再在启动时询问：`project.json.engine` 是唯一运行权威，启动器只传递它；命令行 `--engine` 必须与它相同，否则 Runner fail-fast。`--silent` 只跳过运行菜单，不改变引擎选择。
服务地址按 Runner 单独运行时的同一顺序取：`--base-url` > `TELA_BASE_URL` > `project.tela_server` > `execution-policy.tela_base_url` > `http://127.0.0.1:8791`。`project.server` / `policy.base_url` 只对**原生旧 Tela 工程**作为迁移期 fallback；ComfyUI 工程切过来时一律忽略（那是 ComfyUI 的 8188）。

`execution-policy.json` 里还有两个只给启动器用的键：`tela_autostart`（写 `false` 表示只连接、不代为拉起——给你自己在别处开着 `tela serve` 时用）与 `tela_serve_args`（追加给 `tela serve` 的参数）。

**checkpoint 不用手写**：构建期已把 `tela_checkpoint` + `tela_quant` 写进工程，启动器会显式传给 `tela serve`；工程没有记录（例如已登记 Tela 视图的旧迁移工程）时，启动器调 `tools/tela_env.py resolve-ref2va` 自动解析一份兼容权重，解析不到就停并列出 `setup_tela.py plan` 清单，确认后才下载——**绝不回退发行包 preset**。

`tela_serve_args` 仍可写 `--checkpoint` 做显式覆盖，但必须与工程记录一致，否则启动前直接报错。`tela_models` 必须指向整个 models 根目录（不是 `diffusion_models` 子目录）：

```json
{
  "tela_models": "<你的模型根目录，例如 Windows: D:\\ComfyUI\\models / macOS: /Users/你/ComfyUI/models>",
  "tela_base_url": "http://127.0.0.1:8791"
}
```

路径按你自己的安装位置写；不确定就跑 `python tools/engine_scan.py` 让扫描器找候选路径，
或用 CLI 记录（结果存到 `H3AV_HOME/engine-paths.json`，不写进工程）：`python scripts/h3av.py engines set --tela-bin <路径>`。

**同一时间只应有一个 `tela serve`**：权重常驻显存，再起一个只会端口冲突。启动器起服前已做端口预检：目标端口被占用或落在 Windows 保留段时，自动往上找空闲端口、把新地址写回来源配置（`project.tela_server` / `policy.tela_base_url`）并继续启动；`tela_autostart: false` 时只提示不代拉。

### Tela 0.5.23+ 性能优化（Runner 自动裁决）

`execution-policy.json` 默认写 `tela_spectral: auto`、`tela_step_cache: auto`、`tela_video_codec: auto`、`tela_video_preset: p4`；Runner 提交每个 Job 前按 Tela 版本与镜头形态裁决，显式模板参数优先，不兼容时自动跳过，不会把参数硬塞给旧版或不支持的镜头。任一项可写 `off` 关闭。

- **Spectral Tracing**（0.5.23+，`auto` 用 0.5.24+ 的 `speed`）：只支持单阶段、确定性/已支持的采样器，且 Tela 不允许与 `--window-frames` 同用。`cli` 单窗任务会自动省略 `--window-frames` 后启用；`serve` 启动参数含 `--window-frames` 时自动跳过。不可与 remake / extend / guidance / slg / canvas / mask / facefix / controlnet 等组合。
- **LiteCa step cache**（0.5.24+，`--step-cache liteca`）：仅 10 步以上的确定性单阶段 ODE（`euler`、`piflow`、`res_multistep`、`dpmpp_2m`）启用；`lcm` 等随机采样器、6 步蒸馏、分窗、extend、DWD、keyframe 自动跳过。与 Spectral 不同时叠加。
- **NVENC 导出**（0.5.24+）：`tela_video_codec: auto` 交给 Tela 探测 `h264_nvenc`，失败自动回退 `libx264`；`tela_video_preset: p4`。显式模板写了 `video_codec` / `video_preset` 时不覆盖。
- **prefix noise augment**（0.5.26+）：默认关闭；只有显式把 `tela_prefix_noise_aug` 设为大于 0 且窗口混合为 `pin` 时才下发。
- 版本基准：本包已用本地从源码编译的 **0.5.26**（ABI v5，RTX 5080/sm_120）跑通 Runner 的 `cli` 单次 Spectral、`serve` LiteCa 25 步与 NVENC 导出；`tools/compat.py` 的 `TELA_TESTED` 同步为 `(0, 5, 26)`。

## 8. 环境变量

| 变量 | 谁读 | 含义 |
|---|---|---|
| `TELA_MODELS` | Tela | 模型目录（官方；优先级见 §3） |
| `TELA_BIN` | 本包 Runner / 启动器 / 探针 | tela 可执行文件 |
| `TELA_BASE_URL` | 本包 Runner | `tela serve` 的地址（缺省 `http://127.0.0.1:8791`） |
| `NO_COLOR` | Tela | 置任意非空值关闭彩色与图形预览（官方）；本包的 cli 通道自动设它，保证日志是纯文本 |

Tela 还支持 `TELA_CACHE`、`TELA_VRAM_BUDGET`、`TELA_CRF` 等运行期变量，清单见 Tela 的 `docs/cli.md`「Environment Variables」；本包不依赖它们。

## 9. AI 引导流程（非阻塞状态机）

环境状态是分阶段的，**设计阶段不因缺模型停工**：

1. `NOT_CHECKED`：只做剧本分析、舞蹈设计、镜头规划、H3 提示词时**不检测、不打扰**。
2. `SETUP_REQUIRED`：用户已选 Tela，可跑一次 `tools/tela_env.py check`（只读，输出 `state` 与缺失清单）；只提醒缺什么，**继续完成设计与提示词**，不要求立即安装。把 `policy_hint` 写进 build-config 的 `execution_policy`（缺项留空）。
3. `READY`：权重、显卡、服务通过检查，才标记可生成。
4. `EXECUTION_BLOCKED`：**只有用户明确进入实际出片**、且仍缺关键文件或能力时才阻断启动——此时才展示清单与下载命令，未经明确同意不下载、不替换权重，已生成的提示词/段计划/任务文件全部保留。

前期提示文案（选 Tela 但环境未就绪时）：

> 已选择 Tela 引擎，环境尚未就绪。这不影响本次的剧本分析、舞蹈设计、镜头规划和 H3 提示词编写。真正提交视频生成前，需要核对 Tela 程序、显卡兼容性和本任务模板所需的模型权重。现在先继续完成创作设计，不会自动下载模型或更换引擎。

出片前发现缺权重时：

> Tela 尚不能开始生成。本任务需要 `<权重名>`，当前模型目录没有找到。这不影响已经生成的提示词、段计划和任务文件，它们都会保留。建议先检查 `TELA_MODELS` 指向的目录是否正确；确认仍缺失后，再展示官方下载位置、预估体积与安装命令。未经你的明确同意，不会下载或替换权重。

**试片**：`READY` 后先用 `variants` 只跑一段，确认显存够、画面与提示词编号对得上，再跑全片。

红线不变：下载与安装必须先出清单、经用户明确同意；AI 不得自行决定下载内容。区别在于**什么时候问**——出片前，不是设计阶段。

### 启动器 checkpoint 解析链（绝不回退 preset）

`tela serve` 有一个必须防的坑：`--preset` 与 `--checkpoint` 都省略时会自动解析发行包的 `presets/default.txt`，而那份默认值指向社区权重，缺文件就拒启。启动器按下面顺序解析有效配置，任何一步都不允许空手起服：

1. `execution-policy.json.tela_serve_args` 里显式写的 `--checkpoint`；
2. `project.json` / `project.tela.json` 的 `tela_checkpoint`（构建器按模板与 `set_inputs` 推导，同时写 `tela_quant`）；
3. 都没有时调用 `python tools/tela_env.py resolve-ref2va --json`，从 `tela doctor` 的实际扫描结果里选一份**与当前运行时兼容**的 Ref2VA 权重；
4. 仍无合格候选就停止，并列出每份权重被拒的原因。

显式 `--checkpoint` 与工程记录不一致时直接报错——不允许 server 加载 A、Runner 请求 B。`tela_autostart=false`（连外部已起的服务）时跳过本地解析，权重由外部服务负责。

`checkpoint` 与 `quant` 必须成对：INT8 权重配 INT4 量化这类错配，`tools/tela_env.py check --quant` 与 Runner 的 `check_models()` 都会在提交前拦下。

### 三个状态不能混为一谈

“文件在磁盘上”“`tela doctor` 认出它”“本包确认它与当前运行时兼容”是三件事。只有第三件才允许自动选用：

- 未在 `profiles.json`（含 `local_inventory`）登记的权重，不进入自动推荐 / 自动选模候选；**模型清单只作推荐，不是白名单**——用户显式指定自己的模型（`custom_model` / 工程 `tela_checkpoint`）时，只要文件实际存在就可用，不因未登记报错；`model-catalog` 会把这类文件标成 `registered=false`；
- `profiles.json` 的 `runtime_compatibility` 是格式 → 请求量化的唯一映射；`auto_select=false` 的格式 fail closed；
- **W6A8 特别说明**：`tela doctor` 的 `format` 由文件名规则推出，`w6a8` 不命中任何分支会被标成 `BF16`。这只是标签回落，格式以 `profiles.json` 登记为准；该档只在 8GB 显存档自动选用，12GB+ 不进入候选。

### 多引擎视图：结构对照，不是运行中切换

构建时若检测到本机装了 Tela（`TELA_BIN` 或 `PATH` 里的 `tela`），对已锁定的 ComfyUI 工程只登记 Tela 视图，便于对照与历史迁移：

- `project.tela.json`：完整、自洽的 Tela 视图（engine=tela、Tela 模板映射、`tela_checkpoint` / `tela_quant` / `tela_server`）；
- `tela/workflow_tela_ref2va.api.json` 与（有资产生图时）`tela/workflow_tela_image.api.json`；
- 主 `project.json` 只记录指针：`tela_enabled`、`tela_project`、`tela_checkpoint`、`tela_quant`。

**运行时仍只认 `project.json.engine`**：启动器不切换引擎，也不会因为存在 `project.tela.json` 就自动改用 Tela；`--engine` 与 `project.json.engine` 不一致直接 fail-fast。本机没装 Tela 时不探测、不产出，也不会让 ComfyUI 构建失败。设 `H3AV_DISABLE_TELA_PROBE=1` 可显式关闭探测。

**历史迁移工具（不是正常生产链的切换入口）**：

```bash
python tools/make_tela_view.py <任务目录>          # 仅在明确迁移任务中补 project.tela.json + 模板副本
python tools/make_tela_view.py <任务目录> --force  # 已存在视图时重建
```

它只搬结构，不读不写提示词。旧工程的 `video_map` 常常只有 `prompt / seed / seconds / video_output`，参考图靠 LoadImage 遍历序——Tela 不接受这种隐式槽，工具会补齐 `image_input`、`width`、`height`；段里有 `video_ref` 而没有外部动作视频时，旧迁移工具可能补 `chain_last_frame`，但**新工程不要再用它**：改用 `reference-map.per_segment[sid].runtime_refs` 显式截取上一段 `start/end/seconds` 的一帧，作为普通 `ref_image_N` 参考，或改用 FL2VA 首/尾帧。要正式换引擎，按新项目重做 P1 能力确认，不在已锁定工程中切换。

### Tela 地址与 ComfyUI 地址分离

ComfyUI 用 `base_url`（通常 8188），Tela 用 `tela_base_url`（缺省 `http://127.0.0.1:8791`）；工程级可用 `project.json.tela_server`。**ComfyUI 工程切到 Tela 时，绝不继承它的 `base_url` / `server`**（否则会和正在跑的 ComfyUI 抢 8188）。

优先级（低→高）：缺省 8791 < 仅原生旧 Tela 工程的 `policy.base_url` / `project.server` < `policy.tela_base_url` < `project.tela_server` < `TELA_BASE_URL` < `--base-url`。启动器与 Runner 用同一套顺序；启动器如接受 `--base-url`，会同时用于 `tela serve --listen` 和 Runner。

起服前先查端口：被占用或落在 Windows 保留段时，自动向上扫 40 个端口取第一个空闲的，写回来源配置（工程级写 `project*.json` 的 `tela_server`，否则写 `execution-policy.json` 的 `tela_base_url`），并把同一地址同时用于 `tela serve --listen` 与 Runner；来源是 `TELA_BASE_URL` / `--base-url` 时只本次生效、不改文件。`tela_autostart=false` 只提示不代拉。

**端口上已经有一个可用的 `tela serve`**（`/health` 有响应，例如你自己开的、或上一轮窗口还在）：启动器直接复用，不再拉第二个进程——权重常驻显存，16GB 卡上双实例会 OOM。复用的是那个进程已装载的 checkpoint / 量化，与本次不同就先关掉它。服务日志按端口区分：`tela-server.log` 对应 8791，其余端口写 `tela-server-<port>.log`，避免换端口后被旧实例的文件锁挡住。

Tela 视图（`project.tela.json`）自带 `capabilities`：8 个参考图槽、音频输入支持、FPS 固定 24、single_pass 651 帧（约 27.1s）、`windowed_long_video=true`、字幕支持（由 Runner 在合并后烧录，不是 TelaVideo 节点原生能力）、清晰度 `range.min=0.1` 且 `recommended_max=1.0MP`。1.0MP 是 16GB 档建议值，不是引擎硬上限；1.2MP 允许执行，只提示显存风险。这样能力清单不会一整列「无法从工作流确认」，`--megapixels` 也有明确范围可校验。

### 启动失败要看日志里的那一行

启动器在起服前会跑一次 `tools/tela_env.py check`（模型 / GPU / 目录 / 量化），不通过就停。服务启动失败时，控制台会打印 `tela-server.log` 里的首个 `tela:` / `error` 行，并按类型给对策（checkpoint 缺失、端口绑定失败、量化不匹配），不再只给一句“端口是否被占用”的泛化提示。

## 10. 常见问题

| 现象 | 原因 | 对策 |
|---|---|---|
| 探针退出码 `2`，提示找不到 tela | 没装、不在 `PATH`、或 `TELA_BIN` 没设 | 回到第 2 步；或把 `tela.exe` 完整路径写进 `execution_policy.tela_bin` |
| `tela doctor` 报 CUDA 不可用 | 驱动不支持 CUDA 12.8+，或没有 NVIDIA 显卡 | 升级驱动；Tela 只支持 NVIDIA |
| 探针提示"需要 Blackwell（sm_120 / sm_121）" | 模板被改成了只支持 Blackwell 的量化 | 改回官方 INT8 Ref2VA，或按 §6 改模板的 `checkpoint` 与 `quant` |
| `tela serve` 启动即退出，日志报 `checkpoint not found: …Singularity…` | 发行包自带的 `presets/default.txt` 把缺省 checkpoint 写成了一份社区权重；preset 在 `--preset` 与 `--checkpoint` **都省略**时自动解析，缺文件就拒启 | 正常情况启动器会显式注入 checkpoint，缺工程记录时自动解析；若仍出现，说明解析也没找到合格候选——看控制台列出的 `rejected_checkpoints` 原因，或重新构建工程 |
| serve 日志报 `bind(…:8791) failed: WSA error 10013` | 该端口落在 Windows/Hyper-V 的保留端口段（实机见过 8686–8785 整段保留） | 启动器已自动处理：查 `netsh interface ipv4 show excludedportrange protocol=tcp`，遇保留段向上换一个空闲端口并写回配置；手动排查时同样换段外端口写进 `tela_base_url` |
| 启动器报 `Tela 服务启动失败` | 端口被占用、缺权重、显卡架构不符 | 控制台已打印日志首行与占用 PID/进程名；按提示换端口或补权重，不必再猜 |
| 解析时某个权重被跳过 | 该权重的格式或能力没通过 `profiles.json` 的兼容规则 | 看 `rejected_checkpoints` 的 `reason`；未登记或能力不符的权重不会自动选用，image-only 权重不进入视频候选 |
| 报“量化与权重格式不一致” | checkpoint 是 INT8，但 quant 还是别的档位（如 `dit=w4a8`） | 按 `profiles.json` 的 `runtime_compatibility` 把两者改成同一套，不能只改一个 |
| Runner 报"tela serve 不可达" | 服务没起，且启动器没有代为拉起（`tela_autostart: false` 或直接运行 Runner） | 用 `一键启动.bat` 启动；或把 `tela_transport` 设成 `cli` |
| Runner 报"tela serve 没有安装模板需要的权重" | 模型目录缺模板点名的那份 DiT | 按报错里的文件名补下（§4），或把 `tela_models` 指向正确的目录 |
| 中文文件名的参考图报错 | Tela 是窄字符入口 | Runner 会自动把非 ASCII 路径暂存到纯 ASCII 目录；若任务目录与临时目录都含中文，设 `tela_workdir` |
| 引导视频被拒 | Tela 要求引导视频恰好 24 fps | 先用 ffmpeg 转成 24 fps；细节见 `tela-engine.md` |
| 提示词里的 `<Picture N>` 对不上图 | `runtime_refs` 显式截帧也占一张 Picture，排在普通参考图之后；看 `run.log` 里每段提交前的 `Tela 输入：` 一行，以它为准 |
| 超分报 `unrecognized --upscaler checkpoint` | 权重不是 Tela 认的转换版：SeedVR2 必须带 `positive_conditioning` / `negative_conditioning` 张量，社区 fp16 重存版没有 | 删掉错误文件，按 §4「可选：独立超分权重」放 Comfy-Org 的 `seedvr2_3b_int8_convrot.safetensors` |
| 超分整片报 `tela: bad allocation` | 独立超分会把整段输出帧缓存在主机内存（4K 实测约 200 MB/帧，150 帧≈30 GB 工作集）；显存不是这里的瓶颈 | 不要加 `--no-segment`；`run_upscale` 估算超总物理内存 50% 会自动按关键帧分段放大，也可用 `--segment-seconds N` 手调段长 |

## 11. 许可证

- **tela 软件**（官方 `LICENSE`，Sfumato Source-Available Community License v1.0）：个人非商业使用、经认证的学术或非营利机构的非商业研究/教学、以及年营收**且**累计外部融资各自低于 100 万美元的法人实体，可免费使用、修改与分发；
  达到该门槛的法人实体在生产或商业运营中使用须另行购买商业许可。再分发须保留许可证与版权声明。
- **模型权重**（官方许可证第 5 节）：MiniMax-H3、Qwen3-VL、BigVGAN、Ostris VAE 与社区 LoRA 等权重不受 tela 许可证约束，各自适用其原始许可证。下载与商用前请自行核对各权重仓库页面的条款，本包不代为判断。

## 12. 本包 Tela 通道的验证状态

如实说明，未验证的不写成已验证：

| 项目 | 状态 |
|---|---|
| Runner 的 Tela 通道（HTTP 与 CLI 两种）、构建模板、校验器、启动器分支 | 代码路径已实现；当前自动化覆盖见 `tests/test_build_template_precheck.py`、`tests/test_tela_optimizations.py`、`tests/test_render_resources.py`、`tests/test_production_flow.py`、`tests/test_runtime_admission.py`；完整回归按 `AGENTS.md` 入库命令执行 |
| 启动链修复（2026-12-07）：checkpoint 解析链、失败暴露日志首行、`tela_base_url` 与 ComfyUI `base_url` 分离、端口预检、preflight 接入、`profiles.json` 能力目录、目录按类型核对、双引擎视图 | `resolve-ref2va` 在 RTX 5080 · tela v0.4.31 上实测选中 NVFP4 并拒绝 W6A8 / image-only；真机冒烟见下表 |
| 服务就绪 | 检查 `/health` 和权重装载状态。LoRA 由请求体传入，服务启动日志里的 `LoRAs none` 不代表 Job 未使用 LoRA。就绪不证明实际出片。 |
| 模板里的采样配方（checkpoint / 量化 / LoRA / 步数） | 取自 Tela 官方文档的配方，**已经真机渲染验证**（见下） |
| 真机冒烟（静态图、单图视频、带音频、续接） | **已完成（2026-12-06，RTX 5080 16GB · tela v0.4.27）**：0.29MP / 39 帧四项全过——静态图（TelaImage 0.96MP PNG）、单图视频、外部音频（`ref_audio_0` + `audio=generate`，产物含 aac 音轨）、续接（上一段末帧进 `<Picture 2>`）；产物 ffprobe 复核 416×736 @24fps、帧数落在 17k+5 网格。实测：nvfp4 权重装载 2.9 s（50/50 层驻留 11.4 GB）、文本编码器 25.6 GB mmap 流式、每段渲染约 19 s（DiT ~10 s）。中文路径暂存与 `nvfp4` / `nvfp4a8` 量化对比仍未实测 |
| 经 ComfyUI 的旁路（Tela 仓库 `comfyui/` 下的轻量节点 `TelaVideoRender` / `TelaImageRender`） | 存在，但不是本包的 Tela 路线，**未经本包测试**。它们只是替一个已在运行的 `tela serve` 转发请求，输出是 `video_path` 而不是 `VIDEO`；要用的话按 ComfyUI 路线的"用户自带工作流"处理 |

