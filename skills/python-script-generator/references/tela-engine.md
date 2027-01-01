# tela-engine —— Runner 的 Tela 引擎胶水层

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../../../REVIEW_POLICY.md)。

> **什么时候读**：任务的执行引擎是 Tela（`task/build-config.json` 的 `engine: "tela"`），要写构建配置、改 Tela 模板参数、排查 Tela 路线的报错时。
> **不用读**：只用 ComfyUI 的任务；只做提示词 / 设计、不出片的任务。
> **配套**：安装、权重、环境探针见 `TELA_SETUP_GUIDE.md`；构建配置的通用合同见 `build-config.md`（本文只写 Tela 特有的部分）。
> **事实来源**：模型原生提示词语法、权重与采样配方、CLI 参数组合、量化/显存优化以 Tela 官方 Skill（`D:\Users\Administrator\StudioProjects\tela\skills\tela`，当前文档 0.6.0；本机二进制 `tela 0.6.1 (abi v5)`）为引擎知识权威；本包行为以 `runner/run_all.py`、`templates/build.py` 实现为准。**默认口径：Tela 支持的第三方能力全部可用，不记录是否跑通，不设 verified/unverified 准入门槛；唯一默认物理限制是本机显存/硬件与上游明确不提供的入口。** 本文记录模板、映射、消费者与能力边界，不复制整套 Tela 参数表。

准备视频工程时，先确认实际 CLI 或服务端版本。只有显式选择 FP16 视频解码才要求 Tela 0.5.22+ 和对应 VAE。按 `TELA_SETUP_GUIDE.md` 核对每个 Job 的 quant、模型档案及权重，不因升级改动默认配方。CLI 能识别参数不能证明生成效果。`tools/compat.py` 登记了 0.6.0 / 0.6.1 的能力门槛（Latent Extend、`--prefix-noise-aug`、`--residency/--one-shot`、`:w<spec>/:prompt/--prompt-refs`、首尾帧与参考组合、`--shots`、Inpaint `--canvas/--mask/--denoise`）。按 Upstream Capability Parity：Tela 官方正式支持且属于本包能力范围的入口已补齐 Schema、模板、构建与 Runner 消费（Latent Extend、参考作用域、`--shots` storyboard、Inpaint、首尾帧+参考+pins、FL2VA 25-step Profile、prefix-noise-aug）；ComfyUI 对应实现独立标记，不因 Tela 支持而假设 ComfyUI 同名支持。

## 1. 定位

- Tela 路线下 AI **不分析用户的工作流**，改用包内的 Tela 模板（`templates/tela/`）。除这一点外，整条流水线与 ComfyUI 路线相同：
  段计划、提示词、参考图权责、`task/build-config.json` 与共享构建器 `templates/build.py`、共享 Runner `runner/run_all.py` 的状态机 / 续跑 / 合成、启动入口复用同一执行链（不复制脚本进工程）。
- 执行入口仍然只有 `runner/run_all.py`（单文件、标准库）。Tela 的调用逻辑在它内部的 `TelaClient`（HTTP）与 `TelaCliClient`（命令行）两个类里，方法面与 `ComfyClient` 相同，所以提交、轮询、落盘、状态机这些环节不知道引擎是谁。
- 一句话：**同一份段计划与提示词，换引擎只改 `engine`、模板、映射三处。**

## 2. 模板格式

Tela 模板是一个与 ComfyUI API 格式**同构**的单节点图：

```json
{"1": {"class_type": "TelaVideo", "inputs": {"checkpoint": "…", "prompt": "", "seed": 0, "frames": 73, "width": 832, "height": 480, "ref_image_0": "", "…": "…"}}}
```

- `class_type` 只能是 `TelaVideo`（出视频）或 `TelaImage`（出静态图）；整张图**恰好一个节点**，否则 Runner 直接失败并提示改用 `templates/tela/`。
- `inputs` 的键就是 **Tela 自己的参数名**（下划线写法，如 `prompt_neg`、`keyframe_until`），值照 Tela 文档填。没有列进模板的 Tela 参数也可以直接加键（例如 `steps`、`knots`、`vram_budget`）。
- 节点号任意，三份模板与示例都用 `"1"`；`expect_output` 就写这个节点号。
- 包内模板（不要改原件，改参数用 `set_inputs` 落到任务目录的副本上）：

| 模板 | class | 用途 | 默认配方 |
|---|---|---|---|
| `templates/tela/tela-video-ref2va.json` | `TelaVideo` | 多参考图视频（Ref2VA）、动作引导、普通连续性参考 | 官方 Ref2VA 采样：`lcm` + `steps=6` + `cfg=1.0` + `shift=12/3`（官方 Pika H3 Flex 表）+ 官方 Pika knots；Pika 6 步 LoRA `:fold`（INT8/BF16）或 `:branch`（NVFP4/INT4）；底模由 `resolve-ref2va` 按硬件档注入官方 INT8 或官方 NVFP4，`spark on`，`audio generate`，8 个图片槽 |
| `templates/tela/tela-video-fl2va.json` | `TelaVideo` | 首尾帧严格锚定（FL2VA）；0.6.1 起可与参考图、不冲突 `pins` 组合 | 官方 0.6.1 i2v 配方：官方 `minimax_h3_fl2va_pruned_int8_convrot.safetensors` + LightX2V 8-step Turbo LoRA `:fold`，`euler` / `shift=6/3` / 官方 9 点 knots，`spark on`，`audio generate`；首/尾帧 + 8 图片槽 + `pins`。慢速高平滑档：同权重 `--lora none --sampler euler --steps 25 --shift 6/3` |
| `templates/tela/tela-video-i2va.json` / `tela-video-l2va.json` | `TelaVideo` | 单首帧 / 单尾帧锚定 | 同 FL2VA 官方 8-step 配方；单帧槽 + 8 图片槽 + `pins` |
| `templates/tela/tela-image.json` | `TelaImage` | 静态图（`frames=1`，走 Ref2VA 权重） | 官方 INT8 Ref2VA + Pika LoRA `:fold` + `image_vae auto`，4 个图片槽 |
| `templates/tela/image/h3-image-inpaint.json` | `TelaImage` | 局部重绘（`canvas`/`mask`/`denoise`） | H3-Image 资产主干 + `canvas`、`mask`（`:invert`/`:grow`/`:feather`）、`denoise 0.85`、4 个可选参考槽 |

权重清单（哪个方案要哪些文件、放哪个子目录、官方下载命令）只在 `templates/tela/profiles.json` 一处维护。

## 3. 构建配置怎么写

Tela 的 `workflows` / `video_map` / `capabilities` / `max_segment_seconds` 不再由 AI 手写：运行
`python scripts/h3av.py config generate <工程> --write`。生成器从
`templates/tela/profiles.json` 的 `single_pass_policy`（651 帧、27.125 s、fps 24、windowed 600 s 工程防呆上界（单 Job 本身可任意长））
与 `templates/tela/tela-video-ref2va.json` 的真实节点生成，并在 `task/build-config.source.json` 记录来源。
Tela 特有的写法只有下面几条。

**顶层**：`"engine": "tela"`、`"tela_server": "http://127.0.0.1:8791"`（Tela 的缺省端口；`"server"` 在迁移期作为同义兼容名可读）、`image_workflow` 留空（Tela 路线不走资产生图）。不要写 ComfyUI 的 `base_url` / 8188 —— 两条引擎的地址字段是分开的。

**workflows[]**：`source` 用 `skillpack://` 直接引用包内模板，配置里因此不带任何机器路径：

```json
{"file": "workflow_first.api.json", "source": "skillpack://templates/tela/tela-video-ref2va.json",
 "aliases": ["workflow.api.json"], "expect_output": "1"}
```

要一份参数不同的模板就再声明一项，用 `set_inputs` 改（节点号写模板的节点号）：

```json
{"file": "workflow_guide.api.json", "source": "skillpack://templates/tela/tela-video-ref2va.json",
 "set_inputs": {"1": {"audio": "forced"}}, "expect_output": "1"}
```

显卡不是 Blackwell 时把权重与量化一起改掉：`"set_inputs": {"1": {"checkpoint": "minimax-h3-ref2va-int4.safetensors", "quant": "dit=w4a8,vae-video-dec=int8"}}`。

**默认权重**：官方 Ref2VA 全保真基线是 `minimax_h3_ref2va_pruned_int8_convrot.safetensors`（约 21 GB，`dit=int8,vae-video-dec=int8`），已登记官方仓库 `Comfy-Org/MiniMax-H3`；缺这份文件时先运行 `python tools/setup_tela.py plan --tier int8` 列缺，用户确认后再 `apply --plan <plan.json> --confirmed`；启动器交互模式也只列缺并询问 y/N。**RTX 50 系 16GB 档默认 Tela 原生 NVFP4 `minimax-h3-ref2va-nvfp4.safetensors`**（12.83 GB，官方 `sfumato-ai/MiniMax-H3-NVFP4`，`dit=nvfp4a8,vae-video-dec=int8`），它**只覆盖 Ref2VA / I2V / 单张图**，不覆盖 FL2VA；要跑首帧 / 首尾帧必须显式换 `minimax-h3-fl2va-nvfp4` 或回落 INT8。**24GB+ / 40 系 / sm_86 默认官方 INT8** `minimax_h3_ref2va_pruned_int8_convrot`；本地 INT8 融合主干 `minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors` 只作旧工程兼容，不再冒充官方默认。**AMD 不在此列**：INT8 是权重文件格式，不是执行后端；Tela 的官方 fatbin 只覆盖 NVIDIA sm_86/89/120/121，AMD 上根本没有可跑的 kernel，因此 AMD 机器不得把 Tela 当默认或可运行路径（见本节末「硬件边界」与 `tools/engine_capability.py` 的路由：hardware 门不过直接落 ComfyUI）。**ComfyUI 打包的 b25-49 融合 NVFP4 已退出自动选模**：`minimax_h3_hybrid_fl2va_ref2va_b25-49_nvfp4.safetensors` 的 `comfy_quant` 标记为 `nvfp4`、scale 是 CUTLASS 128x4 swizzled 布局，Tela 的 H3 loader 只接受线性 ModelOpt scale，加载时报 `unsupported ComfyUI NVFP4 checkpoint`；它只作为历史来源留在 `profiles.nvfp4_hybrid`，`auto_select=false`。**实际默认由 `tools/tela_env.py resolve-ref2va` 按架构与显存档选**：8GB 档官方没有发布 Ref2VA 权重，选登记过的 W6A8 兼容档（`minimax_h3_hybrid_fl2va_ref2va_b25-49_w6a8.safetensors`，6bit 权重，Tela 没有 `w6a8` 量化项，服务请求仍是 `dit=int8`）；16GB 档且为 50 系（sm_120 / sm_121）选官方 `minimax-h3-ref2va-nvfp4`；其余受支持的 NVIDIA 卡选官方 INT8。**12GB 及以上只认官方 INT8/NVFP4**：`official_defaults.ref2va.allow_fallback=false` 现在会真正拦掉本地 INT8 融合主干，只装 hybrid 时 `resolve-ref2va` 直接失败并提示先跑 `setup_tela.py plan`，不再“声明官方、实际跑 hybrid”。RTX 50 系 16GB 用 INT8 融合主干跑 328 帧的单窗已实测峰值 14.99GB；Tela 原生 NVFP4 的峰值尚未实测。这套规则写在 `profiles.json`：`resolver.format_by_vram_tier` 是 `8gb → W6A8`、`16gb → NVFP4`，`never_auto_files` 排除模式专用权重；`ref2va-nvfp4` 不在排除表，但只按 16GB 档和 Ref2VA 能力选。模板里**只改 checkpoint 不改 quant** 会在提交前被成对校验拦下。

**模型清单只作推荐**：`profiles.json`（含 `local_inventory`）的登记只决定自动推荐 / 自动选模候选，不是白名单。用户自带模型只要实际位于 `diffusion_models/`（或在配置中给出真实存在的本机路径），即可通过 `custom_model` / `tela_checkpoint` 显式选用；未登记但本机扫描到的文件在 `model-catalog` 里标 `registered=false`，构建期不得因此报 `PARAM_VALUE_NOT_INSTALLED`。显式选自定义模型时仍须自己保证 `checkpoint` 与 `quant` 成对、架构与 Tela 运行时兼容；未登记模型不参与自动推荐。

**模型方案先于模板（2026-12-12）**：不要先选 `tela-video-ref2va` 再倒推能力。先按
`references/model-selection-policy.md` 为每个 Job 写 `model-plan.json`，再由 Profile 决定模板：

| Profile / 需要 | Tela 模板 | 关键输入 |
|---|---|---|
| Ref2VA 多参考（人物 / 服装 / 场景 / 道具） | `tela-video-ref2va` | `ref_image_0..7`、`ref_video_0`、`ref_audio_0` |
| FL2VA 首帧 + 尾帧，严格起止姿态 | `tela-video-fl2va` | `first_frame`、`last_frame`；可加 `ref_image_0..7`（`<Picture 1..>`）与不冲突 `pins` |
| I2V 单起始画面 | `tela-video-i2va` | `first_frame`（可加 `ref_image_*`） |
| 只有结束画面 | `tela-video-l2va` | `last_frame`（可加 `ref_image_*`） |
| pi-H3 1.5 DWD 4-step | `tela-video-fl2va` + `dwd_adapter` + `sampler=piflow` | `first_frame` / `last_frame`；官方 FL2VA INT8 基座 + `pi_h3_1_5_4step_*`；不支持多参考 |
| pi-H3 1.0 DWD 4-step（legacy） | `tela-video-fl2va` + `dwd_adapter` + `sampler=piflow` | `first_frame` / `last_frame`；hybrid INT8 基座 + `pi_h3_4step_*`；本机已实测 |
| pi-H3 1.5 / 1.0 DWD 2-step | 同上 | 1.5 与 1.0 的 2-step Adapter 不通用；1.5 本机未装，1.0 已实测 |
| pi-H3 1.5 Video VAE Adapter | `tela-video-fl2va` + 普通 `lora` | 保留完整 Video VAE 解码 |

模板只是 Model Profile 的执行落点；不允许 Profile 选了 FL2VA / pi-H3，构建或迁移又偷偷回退到
Ref2VA 模板。多参考与首尾帧是两种条件能力，不能互相冒充。提示词里的 `<Picture N>` / `<Video N>` /
`<Audio N>` 标签决定注入哪些槽，槽位由 `video_map.image_input` 与模板实际槽位共同定位。

**pi-H3 1.5 与 1.0 不能混名**：上游 `ComfyUI-MiniMax-H3-pi-H3-Workflow` 的 1.5 工作流使用
`minimax_h3_fl2va_pruned_int8_convrot` 基座与 `pi_h3_1_5_{2,4}step_dwd_adapter_int8_convrot`；
1.0 legacy 使用 `pi_h3_{2,4}step_dwd_adapter_int8_convrot`。1.5 的 piFlow 调度参数是
`max_raw_t=1.0`、`final_step_size_scale=0.5`，Tela 侧由 `sampler=piflow / steps / shift=12/3`
落到自己的调度器；不要把 1.0 Adapter 文件名记成 1.5 的 runtime 证据。

**NVFP4 条目分两类，别混**：`profiles.nvfp4` 的 `minimax-h3-ref2va-nvfp4`（Tela 原生，16GB 档自动选中，仅 Ref2VA）与 `minimax-h3-fl2va-nvfp4`（Tela 原生，仅 FL2VA，`never_auto_files` 排除，需显式指定）是**按模式拆开的 Tela 原生权重**；`profiles.nvfp4_hybrid` 的 `minimax_h3_hybrid_fl2va_ref2va_b25-49_nvfp4.safetensors` 是 ComfyUI 打包融合权重，**Tela 不能加载，`auto_select=false`，仅留作来源记录**。INT4 同理：ref2va / fl2va 两份互不通用，`never_auto_select` 排除，只能显式 `--profile int4`。只装了 `fl2va-nvfp4` 或 INT4 时，`resolve-ref2va` 直接报无兼容 Ref2VA checkpoint，不会悄悄按模式拼权重。Runner 对“拿 ref2va-nvfp4 跑 first_frame/last_frame”或反向误配只在日志里“提醒（不阻断）”，任务照跑（用户 2026-12-09 定）；“工程里同时出现两份模式专用 NVFP4”仍会拦，因为一个 serve 只装一份权重。**硬件边界**：NVFP4 只有 RTX 50 系（sm_120 / sm_121）能跑——NVFP4 是 Blackwell 引入的格式，真 kernel 需要 Blackwell 的 FP4 tensor core（NVIDIA 技术博客 https://developer.nvidia.com/blog/introducing-nvfp4-for-efficient-and-accurate-low-precision-inference/ ；平台表把 NVFP4 标为 `SM100+`，https://nvidia.github.io/TensorRT-Edge-LLM/0.6.0/developer_guide/getting-started/supported-models.html ）；RTX 40 系（sm_89，Ada 只有 FP8 tensor core）、更老的 NVIDIA 卡和 AMD（无 CUDA compute capability）一律用普通 INT8 融合主干。AMD 上 `tela doctor` 给不出 cc，NVFP4 候选直接被 `requires_cc` 拒绝；Tela 官方 fatbin 也只覆盖 NVIDIA sm_86 / sm_89 / sm_120。非 Blackwell 机器显式 `check --profile nvfp4` 会被探针直接拦下。**Tela 官方只支持 sm_86 / sm_89 / sm_120 / sm_121；sm_75（Turing / RTX 20）与 sm_80（A100/H100）明确不支持**，`doctor` 会把它们标成 `untested`，本包按官方 README 额外对 `sm_75/80` 判死；`untested` 不会自动选模，也不能靠“CUDA 可用”冒充 READY。

**ComfyUI 打包 NVFP4 的兼容边界（结论：Tela 不可用）**：该文件面向 ComfyUI 打包；Tela 加载器不接受其量化布局，直接拒绝：`blocks.0.attn.qkv_proj.comfy_quant` 使用 `{"format":"nvfp4"}` 标记与 CUTLASS 128x4 swizzled `weight_scale`，而 Tela 的 H3 loader 只接受 `tela quantize --format nvfp4` 导出的线性 ModelOpt scale（`F8_E4M3 [rows, cols/16]` + `weight_scale_2`）。`--quant dit=nvfp4a8` 只选计算精度，不改 checkpoint 布局；checkpoint/quant 成对校验通过也救不了，根因在文件格式。要用 NVFP4 就走 Tela 原生 `minimax-h3-ref2va-nvfp4`；想从这个文件转，只能用 `tela quantize --format nvfp4 --in <int8>` 重新导出（二次量化，画质不等同，需重测峰值），不要反 swizzle 删 marker。历史来源：`https://huggingface.co/jfar-z/MiniMax-H3-FL2VA-Ref2VA-Hybrid-NVFP4`（12,528,636,800 bytes，sha256 `ddd194e1675d53e51f96c3e0c9cda75b0108ad2b62a035eab9be06214236e7d7`），仅用于 ComfyUI。

**映射**（`video_map`；`node` 一律是模板的节点号）：

| 映射键 | 写法 | 落到 Tela 的哪里 |
|---|---|---|
| `prompt` | `{"node": "1", "field": "prompt"}` | `prompt` |
| `seed` | `{"node": "1", "field": "seed"}` | `seed` |
| `seconds` | `{"node": "1", "field": "frames", "source": "seconds", "transform": "seconds_to_frames_17k5"}` | `frames`。必须带这个 transform：Tela 的视频帧数是 17k+5 网格 |
| `width` / `height` | `{"node": "1", "field": "width"}` / `height` | `width` / `height`，由 `output` 的画幅、清晰度与 `align` 算出 |
| `image_input` | `{"node": "1", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"}` | `ref_image_0`、`ref_image_1`… 多槽逐位注入（Ref2VA 与 FL2VA/I2VA/L2VA 模板都有 8 图槽） |
| `audio_input` | `{"node": "1", "field": "ref_audio_0", "source": "audio"}` | 外部交付音频 → 强制音轨语义（仅显式 `dialogue_drive` / `audio_lock`；不能当音色参考） |
| `voice_references`（场景字段，非 `video_map`） | Runner 自动把 `voice_references[].file` 写入 `voice_reference_files`；提示词里对应 `<Audio 1..N>` | **默认正式对白音色身份参考**：`--ref voice.wav` + 显式 `--audio generate`；只锁声线，不复制台词/情绪；与 `audio_file` 互斥 |
| `video_input`（动作引导 / 普通参考视频） | `{"node": "1", "field": "ref_video_0", "source": "source_video"}` | 引导视频 → `ref_video_0`（提示词里是 `<Video 1>`）；普通连续性不要用它接上一段产物 |
| `video_output` | `{"node": "1"}` | 产物挂在这个节点下 |

**`output`**：`align` 写 `32`（Tela 的宽高必须是 32 的倍数；ComfyUI 模板是 16）。`fps` 固定 24。

**`capabilities`**：照模板如实写——参考图槽数等于 `ref_image_N` 的个数，`fps` 固定 24；单次能力点写 `max_seconds=27.1 / single_pass_frames=651`（均为引擎边界事实；Skillpack 普通短片段只到 124 帧，超过统一走长镜头窗口化），长视频写 `windowed_long_video=true`。

**`execution_policy`**：`tela_transport`（`cli` 缺省 / `server`）、`tela_bin`、`tela_models`、`tela_workdir`、`tela_base_url`、`tela_vram_budget`，按 `python tools/tela_env.py check` 的输出填（`check` 会按 `vram_total_mb` 给推荐预算：8/12/16/24/32GB → 6/8/12/16/auto），留空则读环境变量 `TELA_BIN` / `TELA_MODELS` / `TELA_VRAM_BUDGET` 与 `PATH`。启动器把 `tela_vram_budget` 以 `TELA_VRAM_BUDGET` 传给 serve，低显存档靠它做 streaming。只给启动器读的还有 `tela_autostart`、`tela_serve_args`（见 §7）。`interactive_fallback` 固定为 `false`：Tela 路线连不上服务就直接报错，不做交互询问。

**checkpoint 与 quant 由构建器落盘**：`build.py` 从所有 Tela 工作流节点提取 `tela_checkpoint` 与 `tela_quant` 写进 `project.json`。同一工程出现多份不同 checkpoint / DiT 量化时：有 `task/model-plan.json` 说明每个 Job 为什么切换，构建给 notes；没有 model-plan 仍给警告并要求补理由，不允许无理由混用。启动器按每段解析结果显式起服或按 Job 重载，因此配置里**不需要**再手写 `--checkpoint`。

**双引擎产物**：`engine=comfyui` 的工程若在构建时探测到 Tela，会额外写出 `project.tela.json` + `tela/workflow_tela_{ref2va,image}.api.json`，并在主 `project.json` 里只留 `tela_enabled` / `tela_project` / `tela_checkpoint` / `tela_quant` 四个指针；`execution-policy.json` 同时补 `tela_base_url`、`tela_transport`、`tela_bin`、`tela_models`、`tela_project`。探测受 `H3AV_DISABLE_TELA_PROBE=1` 抑制，没装 Tela 时不吭声、不影响 ComfyUI 构建。

**把既有工程迁到 Tela（不重建）**：`python tools/make_tela_view.py <任务目录>`。它只做结构搬运——读 `project.json` 的映射与段结构，生成 `project.tela.json` 与模板副本，**不读、不写、不打印任何提示词**，也不生成合并提示词文件。权重不给 `--checkpoint/--quant` 时调 `resolve-ref2va` 自动选；已存在的视图要重建得加 `--force`。

迁移要处理两类老结构：旧工程的 `video_map` 往往只有 `prompt / seed / seconds / video_output`（参考图靠 LoadImage 遍历序灌槽），Tela 的槽位是模板固定的，所以工具按模板补齐 `image_input`、`width`、`height`；段里有 `video_ref` 而没有 `source_video` 时，工具不会自动补视频映射，构建会拦下并要求迁移。需要上一段身体状态时，用 `runtime_refs` 显式截帧作普通参考；单一任务长镜头用 `windowed_long_video`，跨 Job 确需同一不中断镜头时用 Tela Extend（媒体尾部桥接或 `latent_extend` 潜空间续接）或另选 ComfyUI AddGuide；`latent_extend` 在 Tela 内直接续接 latent 并单次解码，仍不是跨引擎或带音频同步的通用 latent 协议。

**引擎策略 `engine_policy`**：`build.py` 每次构建都写进 `project.json`，五个键——`preference`（`tela` / `comfyui`）、`fallback`（固定 `none`）、`allow_automatic_fallback`（固定 `false`）、`allow_hybrid_pipeline`、`preserve_legacy_engine`。引擎在建工程、导演设计之前确认并写 `engine_lock`；`project.json.engine` 是唯一运行权威，构建与 Runner 都不接受 `auto`，也不按本机安装重新选择。`project create --engine auto` 只在创建时过一次四道能力门（runtime / hardware / weights / templates），落盘仍是具体引擎；显式 `tela` 在创建时同样要过门，不可用直接失败，只有 `H3AV_DISABLE_TELA_PROBE=1` 时按默认支持放行并留 warning。已有工程 `build-config.json` 没写 engine 时只保留 `project.json.engine`（`existing_project`）；两边都没有就构建失败。启动器只传 `project.json.engine`；命令行 `--engine` 必须与它相同，否则 fail-fast。运行中缺二进制、缺权重、OOM 一律原样失败，**不允许自动回退或按段混引擎**。`project engine refresh` 对已锁定工程只报告，不回写；`switch` 对已锁定工程拒绝。要换引擎只能新建项目。`allow_hybrid_pipeline` 只表示同一工程内可以登记多引擎视图做对照，不表示运行中可以切换。

**`video-job-spec.json`（引擎中立任务规格）**：与 `project.json` 同批产出，描述"要什么"而不是"哪个节点"——输出规格、`requires`（`ref_image` / `ref_video` / `addguide` / `audio`）、每段 id/秒数/参考图/种子/产出路径、以及两个引擎各自的 config 与 workflow 指针。**不含提示词正文**，只有 `prompt_chars`，规格文件可以外发而不泄内容。

**迁移分级 `tools/tela_migrate.py`**：读一份工作流（API 或 UI 格式都行）判 M0–M4——M1 单 H3 节点直接迁、M2 多 H3 节点拆段、M3 H3+插帧/控姿/超分走 Hybrid、M4 核心非 H3 留 ComfyUI。判定只看 `class_type` 与权重文件名：说明文字里提到 MOSS 不算混用，`VAELoader`/`CLIPLoader` 借别家包不算混用，`CheckpointLoaderSimple` 里的 `MOSS_8G.safetensors` 才算。`--project <目录>` 直接读工程的 `video_workflow`。

## 4. 输入族与提示词里的编号

Runner 按固定顺序把输入交给 Tela，提示词里的编号以这个顺序为准：

> **新工程约束（先读）**：独立生成段之间按 `references/generation-continuity-policy.md` 使用标准影视转场（硬切景别反差、局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、声音桥等），下一段自足建立第一帧；不要写“继承上一段支撑脚/重心/衣摆/发丝”。需要外观/动作相位辅助时，用 `runtime_refs` 显式截 `start` / `end` / `seconds` 作为普通 `<Picture N>` 软参考；它不保证支撑脚、手位、重心或衣摆/发丝运动精确复现。单一任务内的不中断长镜头统一用 `render_strategy=windowed_long_video` 连续窗口生成（普通短片段 124 帧以内才使用 `single_pass`；超过即按 `17j+5` 连续分窗），跨 Job 确需同一不中断镜头时可选择 Tela Extend（媒体尾部桥接或 `latent_extend` 潜空间续接 + `tela decode`），或另选 ComfyUI `MiniMaxH3AddGuide` 视频条件链；Tela `latent_extend` 是 Tela 内 latent 续接，不等同跨引擎或跨 Job 同步 AV 协议。Tela 没有 AddGuide，不得用末帧图片冒充；windowed 也不是跨 Job latent 延续。

1. **`<Picture 1..k>`**：本段的参考图（`ref_files` / `ref_assets`），按 `ref_image_0`、`ref_image_1`… 的槽序；显式 `runtime_refs` 截帧同样作为普通参考图参与此排序。
2. **`<Video 1..K>`**（仅动作引导/翻拍直传段）：引导视频（`video_ref` / `source_video` / `video_refs` → `ref_video_0..K`）。**默认只送 1 条**：`guide_mode` 缺省 `single`，配了多条 `video_refs` 直接报错（选一条或拆段）。每条须为工程内独立切片，**单条 2–10 秒、24 fps**（翻拍与动作迁移同一上限）。要拼必须在段上显式 `guide_mode: "concat"`，且合计 ≤10 s 才拼成 `guides/<段号>_guide.mp4`（统一画布、24fps），提示词里的 `<Video 2..N>` 归一到 `<Video 1>`——多条 guide 各自进 conditioning + VAE，实测很容易爆显存。只有显式写 `guide_mode: "slots"` 才分槽直送（0.4.36+，模板 `ref_video_0..3` 共 4 槽），每条也受 10 秒上限；超过槽数或显存不够时直接报错，不靠拼接掩盖。
3. **`<Audio 1..N>`**（可选，且必须区分两种语义）：
   - **音色参考**（`voice_references[]` → Runner 注入 `voice_reference_files`）：按顺序成为 `<Audio 1..N>`，用 `--ref voice.wav` 且**显式 `--audio generate`**；仅锁角色声学身份，不复制原台词/情绪，不得与 `audio_file` 同段并用。Tela 单音频且未显式 `--audio generate` 时会走 forced 语义，因此 Runner 会强制写入 generate。
   - **交付音轨**（`audio_file` → `ref_audio_0`）：强制/预切音轨语义，提示词里也可写 `<Audio 1>`，但这是 `fully_copy` 的整轨，不是音色参考；多 guide + `audio=forced` 必须给独立交付音频。
   - 每段只能选一种：音色参考由 H3 原生生成对白；外部交付音轨不由 H3 表演。

每次提交前 `run.log` 会写一行 `Tela 输入：<Picture 1>=a.png，<Picture 2>=b.png，<Audio 1>=s02.mp3`。**提示词里的图槽编号与它对不上是最常见的错误**，提交前以这一行为准核对。`runtime_refs` 显式截帧按普通条目打印来源段与时间点。

约束（构建期与运行期都会拦）：

- 新工程一段的 `video_input` 只能指向 `ref_video_0`。段上有 `video_ref` 而模板没接住、或反过来，都报错。显式 `runtime_refs` 截帧走 `image_input`，不占 `video_input`。
- 显式 `runtime_refs` 要求 `source_job` 已生成。
- 每段走 Model Profile 选定的模板槽：Ref2VA 用 `ref_image_*`，FL2VA / I2VA / L2VA 用 `first_frame` / `last_frame`；提示词的 `<Picture N>` 只能引用模板实际接住的槽，图片直接送入，引导视频走 `ref_video_*`，交付音轨走 `ref_audio_0`（`fully_copy`），音色参考走 `voice_references`（独立 `--ref` + `--audio generate`，只锁身份）。
- **参考修饰后缀（Tela 0.6.x，仅 cli 通道）**：段级 `ref_modifiers` 是字符串数组，已进入构建 Schema（`schemas/build-config.schema.json`）与 `project.json`，按参考图顺序一一对应（空位写 `""`）；每项可写 `WxH` / `Xmp` / `match` / `max` / `w0` / `w0-2` / `w0,2` / `prompt`，多个用 `:` 连接（如 `"0.92mp:prompt"`、`"w1"`）。后缀不改变 `<Picture K>` 编号；音频参考不接受 `:w<spec>` / `:prompt` / `:match` / `:max`；`prompt`（纯提示参考）不能与 `pins` 钉住的槽同用；`w<spec>` 只在分窗（windowed）任务里有实际作用域。server 通道不支持参考修饰后缀，写了会直接报错。
- **首尾帧组合（Tela 0.6.1）**：`first_frame` / `last_frame` 可与 `ref_image_0..7`、不冲突 `pins` 同段；首尾帧不占 `<Picture K>` 编号，`pins` 帧号不得与 0 或 frames-1 碰撞。
- **Latent Extend**：段上写 `"extend_from": "<紧邻源段>"` + `"latent_extend": true`，可选 `prefix_noise_aug`（0..0.5，也可配 pins 使用）；Runner 让源段 `--decode off` 产出 `<target>.latent.safetensors` 并 `tela decode` 成交付 mp4，续接段 `--extend <latent>:overlap` 跳过 VAE encode。仅 Tela CLI。
- **多镜 storyboard**：段上 `"render_strategy": "multi_shot"` + `"storyboard": "路径或内联 JSON"`，Runner 校验 1–64 个 shot、每 shot 必填 prompt，写 `task/storyboards/<段>.json` 并提交 `tela render --shots @file`；不与 `windowed_long_video` / Extend 并存。仅 Tela CLI。
- **Inpaint 图像资产**：`image_map` 含 `canvas` / `mask` / `denoise` 时构建选 `templates/tela/image/h3-image-inpaint.json`；资产写 `canvas`、`mask`（可带 `:invert`/`:grow`/`:feather`）、`denoise` 0..1。Runner 校验必填成套与文件存在，转 `--canvas` / `--mask` / `--denoise`；mask 按 RGB 亮度、忽略 alpha。

`tools/final_format.py` 按 `project.json` 的 `engine` 切换规则：`<Video 1>` 只允许出现在 Tela 的动作引导段；动作引导段的 `video_ref` 不占“续接段比例”的预算。ComfyUI 任务的校验规则一致。

## 5. 三条路线的写法

| 路线 | 模板 | 输入 | 与 ComfyUI 版示例的差别 |
|---|---|---|---|
| 舞蹈 | `tela-video-ref2va.json`（多参考）或 `tela-video-fl2va.json`（明确起止姿态） | 角色参考图 + 每段音频（`copy task/*.mp3 → segments/audio`） | **不提供 AddGuide**；段间身体状态用 `runtime_refs` 显式截帧作普通参考；单一任务长镜头用 `windowed_long_video`，跨 Job 确需同一不中断镜头时用 Tela Extend（媒体桥接或 `latent_extend` 潜空间续接）或另选 ComfyUI AddGuide；Tela `latent_extend` 在 Tela 内直接续接 latent 并单次解码，不冒充跨引擎同步 AV latent 协议 |
| 短剧 | `tela-video-ref2va.json`（多参考）或 `tela-video-fl2va.json`（严格首尾帧） / `i2va` / `l2va`（单帧起点或终点） | 参考图多槽，或 `first_frame` / `last_frame` | 对白与口型由模型生成的音轨承担（`audio: generate`）；首尾帧需求不能套 Ref2VA；要走资产生图请用 ComfyUI 出图后再切回 Tela 出视频 |
| 动作迁移 | `tela-video-ref2va.json` + 一份 `set_inputs` 把 `audio` 改成 `forced` 的副本 | 角色图 → `<Picture N>`，引导视频 → `<Video 1>` | ① 引导视频必须**恰好 24 fps**；② `audio=forced` 用的是引导视频自己的音轨，所以引导视频要带音轨，没有就把模板 `audio` 改回 `generate`；③ Tela 没有起点偏移——引导视频比本段长时只按它**开头**的帧做动作，所以每段的 `video_ref` 要是按 `source_range` **提前剪好**的那一段（`reference/motion_S01.mp4` 这种），`source_start` / `source_range` 只留作台账；Runner 的 `prepare_guide` 在 Tela 路径固定 `skip_s=0`，不会再按 `source_start` 对该切片二次 `-ss`（否则长片第二段会切出空片或错帧） |

## 6. 模板参数怎么变成 Tela 请求

Runner 把填好值的节点转成请求时空值（`""`、`null`、`steps=0`）不下发，交给 Tela 用缺省；布尔值写成 `on` / `off`。

| 模板键 | HTTP（`tela serve`） | 命令行（`tela render`） |
|---|---|---|
| `prompt` | `prompt`（正文原样） | `--prompt @<工作目录>/prompts/<标签>.txt`（不受命令行长度与编码影响） |
| `prompt_neg`、`cfg`、`sampler`、`steps`、`seed`、`size`、`width`、`height`、`frames`、`crf`、`pix_fmt`、`preset`、`first_frame`、`last_frame`、`image_vae`、`ref_mask`、`ref_cache`、`remake`、`pins`、`keyframe_until`、`vram_budget` | 同名 JSON 字段 | `--<键名，下划线换连字符> <值>` |
| `steps` 与显式 `knots` 同时声明 | 仅下发 `options` 中的 `knots=…` | 仅下发 `--knots`，防止后到的 `--steps` 清空曲线 |
| `window_frames` / `window_overlap` / `window_rope` / `window_blend` | **HTTP 请求级不许出现**：serve 只认启动参数，请求里传了会被静默忽略；windowed 只走 cli | **cli 合法**：Runner 按段级 `window_plan` 给每个 Job 追加 `--window-frames / --window-overlap / --window-blend / --window-rope`；`windowed` 在 server 通道直接拒绝 |
| 其余标量键（`shift`、`knots`、`spark`…）与任何列表值 | `options` 数组里的 `键=值` | 同上，列表逐项重复 |
| `dwd_adapter`、`remake`、`ref_cache`、`spark` | 同名 JSON 字段 / `options`（按键分派） | `--dwd-adapter` / `--remake` / `--ref-cache` / `--spark` |
| `audio` | `audio`：**只收模式词** `forced` / `generate` / `none` | `--audio <模式词>`（另有 `--audio <音频文件>` 时表示输入/时间窗锁定，**不是**音色参考） |
| `lora`（列表） | `options` 里的 `lora=<spec>`，逐条 | `--lora <spec>`，逐条 |
| `quant`（`a=b,c=d`） | `quant` 字符串原样 | `--quant a --quant c`，逐项 |
| `checkpoint` | `model`（视频与图片接口都靠它选权重；**不传就会用 `tela serve` 自己的缺省权重**，不是模板声明的那份） | `--checkpoint` |
| `ref_image_N`、`ref_video_0` | `refs` 数组（路径字符串，可带 `:宽x高` / `:Xmp` 后缀），顺序见 §4；`voice_references` 也追加进 `refs` 并排在图片/视频之后 | `--ref <路径>` 逐个（含音色参考音频）；交付音轨 `audio_file` 走 `--audio <文件>`，`voice_references` 不可走 `--audio <文件>` |

两份视频模板均默认 `spark on`。Tela 0.5.22 支持显式 `--spark off`，详见 [上游参数说明](https://github.com/sfumato-ai/tela/blob/v0.5.22/docs/cli.md#L1125)。Tela 不认的参考输入扩展名（图片 `png jpg jpeg webp bmp`、视频 `mp4 mov mkv webm avi`、音频 `wav mp3 flac ogg m4a` 之外）在提交前就会被拦下。

## 7. 通道、服务发现、工作目录、启动器

**通道**由 `execution-policy.json.tela_transport` 决定，缺省 `server`：

- `server`：Runner 调 `tela serve` 的 HTTP 接口——`POST /v1/videos` 拿到任务号，每 `poll_s`（缺省 2 秒）`GET /v1/videos/{id}` 看状态与进度，`completed` 后 `GET …/content` 下载，随即 `DELETE /v1/videos/{id}` 清掉服务端临时文件。静态图走同步接口 `/v1/images/edits`（有参考图）或 `/v1/images/generations`。
- `cli`：每段起一个 `tela render` 子进程，stderr 逐行转进 `run.log`（前缀 `tela| `）；超时或被清理时连进程树一起收掉（Tela 自己还会再拉 ffmpeg）。

**0.5.x 接口变化（2026-12-10 核对 0.5.4）**：

> **版本门槛**：最低 **0.4.31**，验证基线 **0.6.1**（0.5.22 及更早仍按能力位运行，低于门槛的优化项由版本号自动跳过）；高于 0.6.1 默认按上游支持可用，缺新能力按特性下限提示。**0.4.36+** 才有单请求多 guide 槽，**0.5.0+** 才有 `serve --api-key` 与文本量化 `auto|nvfp4|nvfp4a8`；**0.6.0+** 才有 Latent Extend（`.safetensors` 续接 + `--decode=off` + `tela decode`）、`--prefix-noise-aug`、`--residency keep|park`、`--one-shot`、`--ram-budget`、`:w<spec>` / `:prompt` / `--prompt-refs`；**0.6.1+** 才有首尾帧与 `--ref` / `--refmod` / 不冲突 `--pins` 组合。`python scripts/h3av.py compat` 会按本机 `TELA_BIN` 打印实际判定；`tools/tela_env.py check` 也会带一行「兼容性」。低于 0.4.31 由探针和 Runner 直接阻断，不静默降级。

- `/v1/videos` 的异步任务流（202 → 轮询 `status`/`progress` → `/content` → `DELETE`）是本包唯一使用的视频任务通道。
- **鉴权**：`serve --api-key` / `TELA_API_KEY` 会拦下 `/v1/*`、`/free`、`/render`。Runner 读取同一个 `TELA_API_KEY` 并给所有 Tela 请求带 `Authorization: Bearer …`；启动器拉起的 serve 继承环境变量，因此两端一致。用户手动起服并设了 key 时，Runner 所在进程也要有同名环境变量。
- `--quant text` 合法值为 `auto|int8|int4|w4a8|w4a16|nvfp4|nvfp4a8|bf16`（0.6.1）。`execution-policy.json.tela_text_quant` 写哪个值，启动器就把它拼进 `tela serve --quant text=…`；留空则让 Tela 用 `text=auto` 按已装权重自动选。CLI 通道的 `render` 请求不带 `text=` 时同样走 Tela 的 `auto`，要固定文本精度就在 `tela_serve_args` 或模板 `quant` 里显式写。
- 采样器扩到 10 个（`lcm` / `euler` / `piflow` / `res_2s` / `euler_ancestral` / `res_multistep` / `dpmpp_2m` / `dpmpp_2m_sde` / `er_sde` / `dpmpp_3m_sde`）。模板默认 `lcm` 不变；带历史槽的采样器分窗时必须用 `pin` / `pin:carry`，`warmup` / `average` 只适用于 0-history sampler。
- 新增 serve/render 参数：`--gpu-limit`、`--preload-codecs`、`--window-blend auto|average|pin[:carry]|warmup[:steps[:carry]]`。`server` 通道把窗口参数交给 `tela serve` 启动层；`cli` 通道由 Runner 按段级 `window_plan` 给每个 Job 追加 `--window-frames / --window-overlap / --window-blend / --window-rope` 到 `tela render`。`windowed_long_video` 默认 `124` 帧 / overlap `22` / `warmup:4:5`（有 guide 时 `average`），`rope=global`；窗口数由构建期计算，不手填。
- **0.5.23+ 性能优化**：`execution-policy.json` 新增 `tela_spectral` / `tela_step_cache` / `tela_video_codec` / `tela_video_preset` / `tela_prefix_noise_aug`，Runner 提交前经 `tools/tela_optimizations.py` 按版本与镜头形态裁决，显式模板参数优先。`spectral`（0.5.23+，auto 用 0.5.24+ speed）不与 `--window-frames` 共存：`cli` 单次任务自动省略窗口参数后启用，`serve` 启动带窗口参数时跳过；`step_cache liteca`（0.5.24+）只给 10 步以上确定性单阶段 ODE；`video_codec auto` + `video_preset p4`（0.5.24+）由 Tela 探测 NVENC 并回退 libx264；`prefix_noise_aug` 仅 0.5.26+ 且显式配置并配合 pin 窗口时使用。HTTP 通道会把本地参考文件转 data URI，并移除被 serve 拒绝的 `quant` 与 `--allow-local-paths` 依赖。
- 独立超分通道（`-i clip.mp4 --upscaler RelayVSR|SeedVR2|SeedVR2-7B`）与生成解耦。0.5.19+ 才暴露 `--upscaler`；本包在 `tools/tela_upscale.py` 接通，`h3av upscale` 默认 dry-run，`--execute` 才执行；Runner 用 `--upscale` / `execution-policy.json.upscale` 接线，**默认关闭**。命令行会带 `--models <tela_models>`，与 serve/render 共用同一个模型根；非 ASCII 输入/输出自动复制到纯 ASCII 工作目录并在结束后清理。只在全片合并后超分，不逐段超分；不调用任何本地第三方 CLI。通用修饰符 `vae` / `quant` / `seed` 三条路线都可用，路线专属项才按 `relayvsr` / `seedvr2` 区分。**分段放大（2026-12）**：Tela 独立超分会把整段输出帧缓存在主机内存里，估算超过总物理内存一半时 `run_upscale` 自动按关键帧无损流拷贝切段（`--segment-seconds N` 可按秒数强制切），逐段调用同一条 Tela 命令后 concat 视频并回填原音频、核对帧数；关键帧过稀导致单段仍超硬上限（80%）时退到精确帧边界重编码切段；`--no-segment` 可关闭自动分段。
- 独立超分的权重与实测口径（2026-12-18，RTX 5080 16GB · Tela 0.5.22 · SeedVR2 3B INT8 @2162×3848）：
  - 权重：Tela 只认带 `positive_conditioning` / `negative_conditioning` 的转换版 checkpoint——`Comfy-Org/SeedVR2` 的 `diffusion_models/seedvr2_3b_int8_convrot.safetensors` + `vae/seedvr2_ema_vae_fp16.safetensors`（可用）；社区 fp16 重存版缺这两个张量，报 `unrecognized --upscaler checkpoint`。`relayvsr` 只认 x2 / x4 固定倍率（`relayvsr_x2_lightx2v_int8_convrot.safetensors` + `vae/relayvsr_flash_vae_x2_fp32.safetensors`）；`seedvr2` / `seedvr2-7b` 支持任意 x1.0–x4.0（4K 竖屏 832×1480 走 x2.6 → 2162×3848，输出宽高取偶）。取法见仓库 `TELA_SETUP_GUIDE.md` §4「可选：独立超分权重」，`tela_env.py check` 不查这类权重。
  - 显存：4K SeedVR2 3B INT8 峰值 10.76 GiB（16GB 卡够用），GPU 利用率 99%；分段放大不改变单帧显存峰值，显存吃紧靠 `TELA_VRAM_BUDGET` / 降倍率或分块。
  - 耗时：约 4.3 s/帧（150 帧 ≈ 648 s，其中 enc 151 s / dit 50 s / vae 435 s，VAE 解码占大头）。
  - 主机内存：Tela 独立超分把整段输出帧缓存在内存里，实测约 200 MB/帧（150 帧 4K 工作集峰值 ≈ 30 GB）；整片直接跑会 `bad allocation`，靠上面的自动分段解决（估算系数按 8 倍 RGB24 单帧、按总物理内存取预算）。
- `tela doctor --json` 顶层（`gpu` / `models` / `media` / `host`）未变，`models.checkpoints[]` 多了 `capabilities` / `family` / `format` / `bytes` / `source`，现有解析按 `name` / `format` 读取，兼容。
- **同机多版本**：`TELA_BIN` 指哪个二进制就跑哪个。`tools/tela_env.py check` 会在 `build/` 下有更新版本时打印「注意：当前用的是 X，但已有 Y」，但不会自动切换；换版本改 `TELA_BIN` 或传 `--tela-bin`。

**服务地址**（`server` 通道）：Tela 用独立字段，不和 ComfyUI 的 `base_url`（通常 8188）混用。优先级（低→高）：缺省 `http://127.0.0.1:8791` < 仅原生旧 Tela 工程的 `execution-policy.json.base_url` / `project.json.server` < `execution-policy.json.tela_base_url` < `project.json.tela_server` < `TELA_BASE_URL` < `--base-url`。**ComfyUI 工程切到 Tela 时忽略它的 `base_url` / `server`**（否则会和正在跑的 ComfyUI 抢 8188）。**端口冲突自愈**：启动器起服前查端口，被占用或落在 Windows 保留段（`netsh … show excludedportrange`，bind 报 WSA 10013）时向上一路找空闲端口，写回来源配置（工程级写 `project*.json.tela_server`，否则写 `execution-policy.json.tela_base_url`），同一地址同时给 `tela serve --listen` 与 Runner；来源是 `TELA_BASE_URL` / `--base-url` 则只本次生效。`tela_autostart: false` 时只提示、不代拉。**可执行文件**：`tela_bin` > `TELA_BIN` > `PATH`。`project.json` 的 `timeout_s` / `poll_s` 对两条通道都生效（Tela 缺省不设等待上限，显式写正数才设上限；`poll_s` 缺省 2 秒）。

**工作目录**（Tela 是窄字符入口，送给它的路径必须是纯 ASCII）：`tela_workdir` > 任务目录下的 `.tela-work/` > 系统临时目录下的 `h3-tela-work/`；路径含非 ASCII 字符时先试 Windows 8.3 短路径，仍不行就报错要求设置 `tela_workdir`。ASCII 路径的输入原样交给 Tela，非 ASCII 的复制进 `.tela-work/in/`。目录里的 `in/`、`chain/`、`prompts/`、`out/` 都是缓存，随时可以删。

**启动器**（`templates/start_gen.ps1` 的 Tela 分支，`一键启动.bat` 不变）：

1. 引擎在启动时定一次：`--engine`（命令行）> `--config` 指定的工程文件 / `project.json` 的 `engine` > 交互问一次（`引擎：[1] ComfyUI   [2] Tela`，回车 = 默认；`--silent` / `--no-interactive` 不问）。选定的引擎以 `--engine <engine>` 交给 Runner，启动器是引擎的唯一决定方。
2. **双引擎视图**：`project.json` 有 `tela_project`（构建时探测到 Tela 会自动写 `project.tela.json`）时，Tela 分支改用它，并以 `--config <该文件>` 交给 Runner；ComfyUI 工程不会被当成 Tela 工程跑。
3. **checkpoint 解析**（绝不回退发行包 `presets/default.txt`）：`tela_serve_args` 显式 `--checkpoint` > `tela_checkpoint` > `python tools/tela_env.py resolve-ref2va --json` 只读解析 > 停止。解析失败时运行 `python tools/setup_tela.py plan` 列缺；只有用户明确确认后才 `apply --plan <plan.json> --confirmed`，再重新解析。显式值与工程记录冲突直接报错；没有合格候选就退出并列出拒绝原因。`tela_autostart=false` 时不强制本地解析。**构建期只读**：`build` / 旧工程重检不会触发任何下载；启动器只读解析，缺权重时列清单并交互询问，静默模式不下载。
4. **启动前预检**：调 `tools/tela_env.py check`（模型 / GPU / 目录 / 量化，只读），不通过就停；随后查端口，被占用就报占用 PID 并退出，不创建 `tela serve`。
5. `tela_transport=cli` → 直接跑 Runner，不起服务（仍做一次 check）。
6. `server` 通道：**拉起自己的** `tela serve --listen <host:port> --checkpoint <解析结果> --quant <配套量化> [--models <tela_models>] [<tela_serve_args>]`，日志落任务目录的 `tela-server.log`，打印 `tela serve 进程 pid=…` → 轮询 `/health` → `服务就绪（约 Ns）` → 跑 Runner（`--base-url <地址>` 加上透传的参数）→ `Runner 退出码=N` → 收掉自己拉起的服务。
   与 ComfyUI 分支同一纪律：**不做在线复用**，服务生命周期绑定启动窗口；`tela_autostart: false` 表示只连接、不代为拉起。服务起不来时，控制台打印日志里的首个 `tela:` / `error` 行，并按类型（checkpoint 缺失 / 端口绑定 / 量化不匹配）给对策，不再只提示“查端口”。

## 8. 失败、续跑与停止

**启动时先核对权重**（不静默换模型）：`server` 通道查 `GET /v1/models` 里有没有模板点名的 checkpoint（LoRA 无法经 HTTP 核对，只提示）；`cli` 通道读 `tela doctor --json`，核对 CUDA、显卡架构、模型目录、checkpoint 与 LoRA 文件、ffmpeg / ffprobe。缺什么列什么，并指向 `TELA_SETUP_GUIDE.md`。

两条通道都额外做两件事：**checkpoint 与 quant 必须成对**（INT8 权重配 INT4 量化这类错配在提交前拦下）；**文件按子目录精确核对**——`diffusion_models/`、`loras/`、`text_encoders/`、`vae/` 分开查，放错目录不算已安装；`doctor` 给出多个 `models.roots` 时按全部生效根查找。

**失败语义**（诚实失败，不重复烧显卡）：

| 情况 | 落的状态 | 下一次运行 |
|---|---|---|
| 渲染失败（任务 `failed`、`tela render` 退出码非 0、退出码 0 但没有有效产物、产物过小） | `failed` | 视为确定性问题，**不自动重投**；改完加 `--retry-failed` |
| 提交失败（HTTP 400、启动 `tela` 失败、`tela render` 超时被终止） | `failed`（提交前失败） | 自动重试 |
| 服务端已经没有这个任务（`tela serve` 重启过或任务被清理） | `failed` + `lost` | 自动重新提交（产物从未落盘，不会重复出片） |
| 等待超时 | `failed` | 启动时查一次服务端：任务还在排队 / 执行 / 已完成 → 直接续等取回，**不重新提交**；已经不在 → 自动重新提交 |
| 等待超时时的取消尝试 | — | 还在排队 → 已从 tela 队列删除（之后 `--retry-failed` 重跑）；执行中 → Tela 拒绝删除（HTTP 409），如实提示"等它结束后重跑脚本会直接取回结果" |
| `cli` 通道渲染中进程被中断 | `failed` | 一次性进程没有服务端任务可取回，`--retry-failed` 重跑该段 |
| 同步图片任务在取回结果前中断 | `failed` | `--retry-failed` 重跑 |

产物只在通过媒体校验后才落为正式的 `segments/SNN.mp4`，所以**落盘即完成判据**；与 ComfyUI 路线相同。

**停止**（用户要求停止时）：停 Runner → 对还在排队的任务 `DELETE /v1/videos/{id}`（执行中的删不掉，等它结束）→ 启动器拉起的 `tela serve` 随启动窗口关闭一起结束；`tela serve` 是别处起的就由用户自己收。ComfyUI 的 `POST /interrupt` + `POST /queue {"clear":true}` 对 Tela **不适用**。

## 9. 预检清单（构建期与运行期各跑一遍，不发请求）

`task/build.py` 把 Runner 的 Tela 静态预检提前到构建期，全部通过才写文件；Runner 在 `--check` 与正式提交前再跑同一套。逐项：

- 模板恰好是一个 `TelaVideo` / `TelaImage` 节点；`engine` 与模板类型相符（ComfyUI 工作流不能用于 Tela，反之亦然）。
- 视频帧数在 17k+5 网格上且 ≥5；图片模板 `frames=1`。
- `width`、`height` 是 32 的正倍数。
- 参考图数量不超过模板接住的槽数（多出的会被静默丢弃，所以直接报错）。
- `video_input` 指向 `ref_video_0`，且与本段有没有 `video_ref` 一致；需要上一段身体状态时在 `reference-map.per_segment.runtime_refs` 显式截帧，或改用 FL2VA 首尾帧。
- 首尾帧可与参考图、引导视频、不冲突的 `pins` 组合（Tela 0.6.1）；`pins` 的帧号数等于参考图数，且不得与首帧（帧号 `0`）或末帧（帧号 `frames-1`）碰撞。
- 模板有 `checkpoint`；`audio` 是 `forced` / `generate` / `none`；配了音频文件就不能是 `none`；`forced` 必须有引导视频或外部音频。
- 预量化权重上的 LoRA 模式按权重族分开：INT8/BF16 用 `:fold`（官方默认）或 `:branch` / `:ref`；INT4/NVFP4 只能用 `:branch` / `:ref`。`lcm` 采样必须配 LoRA（Ref2VA 主干）；首尾帧族（FL2VA/I2VA/L2VA）走官方 euler 8 步（带 LightX2V LoRA）或 25 步 base（无 LoRA），不受这条 `lcm` 规则约束。
- 窗口零历史采样器集合以 Tela 0.6.1 为准：`lcm` / `euler` / `euler_ancestral` 可配 `average` / `warmup`；其余（含 `res_multistep`、`dpmpp_*`、`er_sde`）只能用 `pin` / `pin:carry`。0.6.x 已不存在的 `heun` / `dpm2` / `ddim` 不再列入。
- 参考输入的扩展名在 Tela 认的清单里。
- 引导视频恰好 24 fps（不满足报错）；比本段长只告警（Tela 只按开头的帧做动作）；`audio=forced` 时引导视频必须带音轨。
- **窗口计划**：构建期给每段写 `render_strategy` 与 `window_plan`。Tela 引擎单次采样上限仍是 651 帧，但 **Skillpack 不支持单窗长视频**：只有普通短片段（124 帧以内，即一个默认窗口）才允许 `single_pass`；超过这个范围的同一不中断长镜头统一进入 `windowed_long_video` 连续窗口生成（单 Job 内窗口化），跨 Job 则走 `tela_extend`。显存估算或历史 OOM 只给出风险提示/`action=review_memory`，不自动拆窗。窗口帧数必须落在 `17j+5` 网格（最小 39，常见 90 / 107 / 124 / 141），`expected_windows` 由 `tools/tela_window_plan.py` 计算并与 ` || ` 提示词块数完全一致；不一致直接构建失败。`server` 只允许 `single_pass`，`windowed` 第一阶段只走 `cli`；HTTP 请求级 `window_*` 会被静默忽略。生成窗口不是导演镜头：执行层分窗不要求导演重写镜头结构。
- **段长上限**：CF 当前打包工作流单 Job >15 秒报错，需 AddGuide 或新建 Tela 项目；Tela 普通短片段 124 帧以内使用 `single_pass`，超过即由 `windowed_long_video` 连续窗口承接，整条长镜头不靠单窗直出，也不靠缩时长凑。

**不要把 15 秒写进 Tela 的 `max_segment_seconds`。** 旧 ComfyUI 模板的 15 被复制进 Tela 工程时，构建会以 `templates/tela/profiles.json` 的 600 秒为唯一事实源覆盖它；651 帧只是引擎单次采样边界，不是单窗长视频的依据：普通短片段超过 124 帧即不允许走 `single_pass`，自动改走 `windowed_long_video`；超过 124 帧的显式 `single_pass` 且不是 Extend 子任务会被构建期拒绝。

**整首一镜到底配方参考（171.16 s 为 16 GB RTX 5080 历史耗时参考）**：

- 1 个 Job、`render_strategy=windowed_long_video`，不拆外部段文件；
- 总帧数 `ceil(171.16 × 24)` 对齐 17j+5 = **4119 帧**；
- 窗口 `frames=362`、`overlap=22`、`blend=warmup:4:5`、`rope=global`；
- 计算得 **13 个内部窗口**，提示词必须是 13 个 `||` 块；
- 实际命令：`--frames 4119 --window-frames 362 --window-overlap 22 --window-blend warmup:4:5 --window-rope global`；
- 显卡余量：328 帧 int8 实测峰值 14.99 GB，362 帧更接近上限；启动前必须没有另一个 Tela 渲染占显存。

需要更长时按同一公式改 `frames`/`overlap` 并重算窗口数，单 Job 工程防呆上界 600 秒；只有超过 600 秒或需要跨引擎音画延续时，才考虑多 Job。

预检**不覆盖**的：权重是否已安装、显卡架构是否匹配（这两项在 Runner 启动时核对，见 §8）；LoRA 是否在 Tela 支持的格式内、显存是否够——按实际显存与显存档位选择窗口/分辨率。

### 9.4.1 时长口径：三个秒数本来就不一样，这是正常的

同一段视频会出现三个不同的秒数，**必须按差异对待，不准当成错误去“修”**：

| 秒数 | 来源 | 例（S01） |
|---|---|---|
| 提示词里写的段长 | 分镜/提示词作者定的节拍切点 | 13.38 s |
| 音频切片长度 | 预切音频文件本身 | 13.38 s（同一段，可能差几十毫秒由编码头决定） |
| H3 实际出片长度 | `frames / 24`，帧数只能是 **17k+5**（5 / 22 / 39 / 56 … 328） | 328 帧 = 13.6667 s |

- 差异量级由网格决定：24 fps 下一格是 1 帧 ≈ 0.0417 s，段末最多差半格到一格，常见 0.2–0.5 s；段越长绝对差越大。这是 Tela/H3 的运行时行为，不是提示词写错、不是音频切错、也不是构建失败。
- **Native Duration First（设计时间 / 生成事实 / 交付时间分离）**：`gen_build_config` 写入 `postprocess` 的 `target_seconds` 是设计目标，`generation_*` 是请求网格估算；默认 `trim_to_target=false` 时不生成 `trim_frames`/`delivered_seconds`。单段生成文件保持原样供审计/续跑；Runner 探测真实媒体事实，按实际时长合成、分集并写入 `run.json`。只有显式 `trim_to_target=true` 才走旧裁切预算（例如目标 9.66s → 生成 243 帧/10.125s → 交付 232 帧/9.667s），并保持逐段累计边界取整以配合同一交付时钟。固定帧率存在帧级量化误差，不承诺任意小数秒绝对精确，也不把网格帧数当作 H3 原始输出的硬性条件。
- **不设时长相等断言**：`final_format.py` / 构建门禁不要求生成时长等于音频或预设帧数；默认交付审查针对实际媒体文件，跨段参考帧取实际可用尾帧。舞蹈路线以 Job 级音频对齐/局部重定时后的校准结果和原音母带为准；其他路线按各自业务逻辑验收。
- 交付与说明里**不要**把这个差异写成“已知问题”或“限制”；它由 `postprocess` 显式记录并处理。

## 9.5 参考工作流库（参数吸收）

别的工程里已经调通的工作流是最可靠的参数来源。本包把一份 UI 格式工作流目录只读提取成
`references/reference-workflows.json`（机读目录；生成机路径不入库，重跑时用 `--root` 指定），
生成器是 `tools/absorb_reference_workflows.py`：

```
python tools/absorb_reference_workflows.py --root <工作流目录> \
    --out skills/python-script-generator/references/reference-workflows.json
```

每条记录含：族（h3 / mixed / moss / krea / upscale）、底模、CLIP、VAE、LoRA 与强度、
采样器 / 步数 / SigmaShift、画幅与帧数、参考槽数量（图 / 视频 / 音）、视频加载参数、
非基础节点（插帧、超分、控姿…）与迁移建议（`direct` / `hybrid` / `cf_only`）。

**关键吸收点：动作迁移的“加载器参数”在 Tela 侧没有对应字段，只能由 Runner 预归一。**
`VHS_LoadVideo` 的每个参数都能在 Runner 里找到等价的预处理：

| VHS_LoadVideo | Tela 侧等价（`prepare_guide`） |
|---|---|
| `force_rate=24` | `fps=24` 重采样 |
| `custom_width` / `custom_height` | `width` / `height`（取本段输出画布，scale+pad 不拉伸） |
| `frame_load_cap`（帧数 = 秒数×24） | `frames=本段帧数`（17k+5 网格），多段在**拼完之后**统一裁，不是逐段裁 |
| `skip_first_frames` | 段级 `source_start`（秒）→ `ffmpeg -ss` |
| `select_every_nth` | 段级 `frame_step` → `select=not(mod(n,N))` |
| 视频自带音轨 → `ref_video_audios` | 拼接时保留音轨（全有或全无），模板 `audio=forced` 吃它 |
| `ref_videos.ref_video_0..2` 多槽 | 段级 `video_refs` 默认拒绝多段；显式 `guide_mode: "concat"` 且合计 ≤10 s 才拼成一条 guide（`slots` 才分槽）；单条参考视频 ≤10 s |

注意参考库里 H3 一族普遍是 **8 步 + `pika_h3_flex_turbo_8step_hd_ref2va`**，Tela 实测走 6 步
（`steps=6 shift=6/3`，官方 Pika knots）且是 INT8 混合主干；步数与权重族不同，动作跟随效果不能直接按参考库的数字推断。

## 10. 与 ComfyUI 路线的差异

| | ComfyUI 路线 | Tela 路线 |
|---|---|---|
| 工作流 | 用户自带的 API 工作流，AI 分析后写映射 | 包内单节点模板，`skillpack://` 引用，`set_inputs` 改参数 |
| P2 工作流分析、`task/api-analysis.md` | 必做 | 不做（没有工作流可分析） |
| 端口 | 8188 | 8791（被占/落保留段自动换端口并写回来源；端口上已有可用 serve 则复用，不起第二个） |
| 环境探针 | `tools/setup_comfyui.py plan` | `tools/tela_env.py check`（只读）+ `tools/setup_tela.py plan`（权重清单/直链） |
| 任务内模型路径 | 需要 `extra_model_paths.yaml` | 不需要（`tela_models` / `TELA_MODELS`） |
| 服务日志 | `cf-server.log` | `tela-server.log`（8791）/ `tela-server-<port>.log`（换端口后，避免与旧实例抢文件锁） |
| 外部音频 | 复制进 ComfyUI 的 input 目录（`comfy_input_dir`） | 路径直接交给 Tela（非 ASCII 时暂存） |
| 续接 | AddGuide 引导链（需真实接通） | **不提供 AddGuide**（ComfyUI 专属）。可选 `runtime_refs` 截帧、windowed 窗口化、媒体 Extend 或 `latent_extend` 潜空间续接（Tela 内 `--decode off` + `tela decode`） |
| 动作引导 | `ref_videos.ref_video_0..2`（IMAGE 帧序列，节点最多 3 条，24 fps / 2–10 s，靠 `VHS_LoadVideo` 喂；Runner 用 `video_input_slots` 写 `video` 与 `force_rate/custom_width/custom_height/frame_load_cap`，`guide_link` 只接本段实际送的那 1 条） | `ref_video_0..3`（0.4.36+ 支持多条，但默认只送 1 条；`guide_mode: slots` 才分槽）；必须 24 fps；单条 ≤10 s |
| 多机位 / 多段动作参考 | 默认拒绝多段；显式 `guide_mode: "concat"` 且合计 ≤10 s 才拼成 1 条喂第 1 个槽（`guide_mode: slots` 才每条一个加载节点 + 一个 `ref_video_k` 槽，上限 3，各自可带音轨 `ref_video_audio_k`） | 显式拼接：`guides/<段号>_guide.mp4`（统一画布、24fps、合计 ≤10 s；音轨一并拼接，全有或全无），提示词 `<Video 2..N>` 归一到 `<Video 1>` |
| 能力声明（`capabilities`） | 从用户工作流的节点取值，常为「无法从工作流确认」 | 视图自带模板能力：8 图槽、4 条引导视频槽（Runner 默认只送 1 条）、音频输入支持、FPS 固定 24、引擎单次采样上限 651 帧（仅作边界）、普通短片段 ≤124 帧、windowed 长镜头连续生成、字幕支持（Runner 合并后烧录）、MP 可调 0.1–1.0 |
| 宽高对齐 / 帧网格 | 由工作流决定 | 32 的倍数 / 17k+5 |
| 模型在场核对 | `object_info` 逐类比对 | `/v1/models` 或 `tela doctor --json` |
| 停止 | `/interrupt` + 清空队列 | 删除排队任务 + 关启动窗口 |
| 生图 | Qwen2.1 工作流、资产生图均可 | H3-Image 独立模板：视频工程走 `TelaImage` 节点（`image/h3-image-t2i.json` / `h3-image-i2i.json` / `h3-image-inpaint.json`，i2i 的 ref 槽可选，不给 ref 就是 t2i；inpaint 用 canvas/mask/denoise）；Galgame 走启动器自带的 `TelaImageClient`（`tela render` cli，引擎由 `image_generation.engine` 决定）。`tools/gen_image.py`（Qwen2.1）仍只走 ComfyUI |
| 引擎选择 | `project.json` 的 `engine` | P1 能力确认后锁定 `project.json.engine`（`engine_policy.preference` 仅作记录）；运行中缺二进制/权重/OOM 直接失败，不自动回退，要换引擎新建项目 |
| 任务规格 | `project.json`（含节点号） | 另出 `video-job-spec.json`：引擎中立的 job 列表，不含提示词正文 |
| 迁移判断 | 无 | `tools/tela_migrate.py` 判 M0–M4，决定直接迁 / 拆段 / Hybrid / 留 CF |

## 11. 不做的事与已知限制

- 不调用 Tela `quantize` 做二次量化、不改 Tela 仓库；Tela `--shots` / RefMod / Inpaint / Latent Extend 已按本包接线使用（见 §3、§4），不能因曾标为未接入而继续绕过或伪造替代。
- **Tela 0.6.x 能力使用**：Latent Extend 使用 `--extend <latent.safetensors>` + `--decode off` + `tela decode` 做 latent 无损续接，必要时用 `--prefix-noise-aug` 平衡续接条件与新动作；`--residency` / `--one-shot` / `--ram-budget` 写入模板键、`tela_serve_args` 或环境变量由 Provider/CLI 管理；参考修饰后缀（`ref_modifiers`：`:w<range>` / `:prompt` / `:match` / `:max`）走 cli 通道；`--shots` storyboard 走 `render_strategy=multi_shot` + `storyboard`；Inpaint 走 `h3-image-inpaint` + `canvas/mask/denoise`。官方支持即默认可用，显存不足时按档位选择量化/窗口/替代方案，不降级全局能力声明。
- **FL2VA 官方权重**：官方 FL2VA INT8 权重 `minimax_h3_fl2va_pruned_int8_convrot.safetensors`（`Comfy-Org/MiniMax-H3`）与 LightX2V 8-step 768p LoRA `minimax_h3_fl2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors`（`lightx2v/Minimax-h3-Turbo`；`Comfy-Org/MiniMax-H3` 里的同名文件不带 `768p` 后缀，不要混用）按需安装在 `diffusion_models/` 与 `loras/`；缺权重时由 `tela_env.py check` / `setup_tela.py plan` 列出，按需下载，不静默回退 hybrid。
- 官方底模必须经 `plan` + 用户确认后下载：`python tools/setup_tela.py plan --tier auto|int8|nvfp4` 只读列缺（含 `base` + `ref2va` + Pika LoRA，以及 `group=fl2va` 的 FL2VA 主权重与 LightX2V 8-step LoRA），用户确认后 `apply --plan <plan.json> --confirmed`；已有官方权重不重复下载。启动器在工程未记录 checkpoint 时先 `resolve-ref2va` 只读解析，缺权重才列清单并询问；静默模式不下载。
- 基础组件 / LoRA / 可选图像 VAE 的完整权重清单由 `python tools/setup_tela.py plan --models <根目录>` 生成（同一份 `profiles.json`，官方 repo + path 拼直链）；用户确认后 `apply --plan plan.json --confirmed` 才下载。Pika LoRA 官方未给仓库内路径时只给仓库地址并标 manual，不猜路径。
- 引导视频没有起点偏移；`pins` 不能用于多参考图的续接；**参考视频单条硬上限 10 秒、24 fps**（翻拍直传与动作迁移统一；超过直接报错、不自动截断；段长不足 10 s 时按 5+17k 网格裁到段长），默认只允许 1 条，只有显式 `guide_mode: "concat"`（合计 ≤10 s）或 `"slots"` 才动多段（要服务端 ≥0.4.36，且多条会吃显存）。
- 舞蹈/动作迁移两个引擎都支持，**默认都只送 1 条参考视频**（多条直接报错；显式 concat 才拼、且合计 ≤10 秒；多条 guide 各自进 conditioning + VAE，实测容易爆显存）。ComfyUI 的 `ref_videos` 节点上限 3 条、Tela 0.4.36+ 可 4 条，只有显式 `guide_mode: "slots"` 才用多槽。判断某份 CF 工作流能不能做，看 `h3av capability context --project P` 的实际能力解析或工作流里的 `ref_videos` 已接槽数，别按 `inputs` 里有没有 `ref_videos` 键来猜——autogrow 槽没连线时根本不出现在 `inputs` 里。CF 的空 guide 槽必须摘链，否则 `video=""` 会报 `could not be loaded with cv`。
- 舞蹈分两类：**音乐驱动 MV**（图 + 提示词 + 每段音频 + 续接）与 ComfyUI 同规则可用；**动作迁移 / 编舞复刻**在 CF 侧走 `video_input_slots`（每槽一个 `VHS_LoadVideo`）→ `ref_videos.ref_video_k`，在 Tela 侧走段级 `video_input` 映射到 `ref_video_0`（多段由版本决定直送/拼接）。视图生成只按字段语义归一（`ref_video*` → `ref_video_0`），节点号一律归到模板的 `1`，不照搬 ComfyUI 的 193/265/301。
- Tela 没有 ComfyUI 的多节点特效链（多 LoRA 串联、任意后处理、字幕烧录）：换引擎时按能力清单降级，别硬套。
- **Tela 长视频是窗口化执行合同（`TELA_LONG_VIDEO_POLICY`），不是“永久禁止分窗”**：长镜头统一走 `windowed_long_video` 连续窗口生成，不再把 651 帧以内的整条长镜头作为单次直出路线。窗口帧数落在 `17j+5` 网格（最小 39，常见 90 / 107 / 124 / 141），`expected_windows` 由 `tools/tela_window_plan.py` 按总帧数、窗口与 overlap 计算。R3 起 AI 只写完整单 Shot 的带时间码正文（`At MM:SS.mmm` / `From ... to ...`，覆盖到目标时长并写清窗口尺度动作）；构建期 `compile_window_prompts()` 自动生成每窗局部提示词，preamble 共享、重叠区承接、advance 区推进新动作，再以 ` || ` 写入 `project.json`。手工 ` || ` 分块仍兼容；块数不等于窗口数或相邻块相同直接失败。`windowed` 第一阶段只允许 `tela_transport=cli`；`server` 的请求级窗口参数会被忽略，只能把真实帧数写进 `tela_serve_args`。
  为什么强调 `rope=global`：窗口化时 `rope=local` 会让每个窗口从 0 起算，晚窗口把开场描述当成自己的开头——实测 13.4 s 段 6 窗时 9 s 后又回跪。全局时间轴可避免这种重读；提示词仍要按窗口分开，不能整段重复。
  显存参考：16 GB RTX 5080 / INT8 混合主干 / 1.0MP / 736×1344 / 328 帧约 15 GB 峰值；更长片段按显存档位与窗口策略执行，显存不足时按真实 OOM 报错处理。
  **清晰度默认由智能清晰度策略管理，策略数值只在 `templates/tela/profiles.json` 的 `adaptive_resolution` 维护**：硬约束只有宽高为 32 倍数、帧数在 `17k+5` 网格、模板槽位；推荐值不是 Tela 引擎硬上限，超过推荐值的固定清晰度允许执行，构建期只打印显存风险 warning。
- **显存预算只决定用哪套工作流 / 权重档**（16GB 档的 Tela 原生 ref2va-NVFP4 与 8GB 档的 W6A8 由档位自动选；12GB+ 只认官方 INT8/NVFP4，本地 hybrid 不再自动冒充官方；`fl2va-nvfp4` 与 INT4 只能显式 `--profile` 指定），永远不作为切窗、缩时长、降分辨率的理由。OOM 是真实失败：Runner 打印【显存不足 · 真实失败】与换挡顺序；只有智能清晰度允许按策略有限降档，固定值 / 测试模式 / 工作流固定尺寸不自动降档。
- **运行期验证只信日志，不信配置**：Runner 读窗口日志的 `windows=N`，必须等于构建期 `expected_windows`；不一致立即中止，并把该段产物改名 `*.badwindows.mp4`（禁止进入合成）。`windowed` 任务拿不到窗口统计 → 中止并报错，不静默放行；cli 通道同样扫 `tela render` 的 stderr 判定。
- 仓库里**不出现任何本机路径**：`tela_bin`、`tela_models` 这类值只存在于任务目录的 `execution-policy.json`。
- Tela 仓库 `comfyui/` 下有一组替 `tela serve` 转发请求的轻量 ComfyUI 节点（`TelaVideoRender` / `TelaImageRender`，输出 `video_path`）。它不是本包的 Tela 路线，未经本包测试；要用的话按 ComfyUI 路线的"用户自带工作流"处理。

## 12. 能力使用口径

**升级 / 改模板 / 改 Runner 之后怎么回归**：`references/engine-upgrade-runbook.md`（下载→校验→解压→起服→静态审计→最小质量矩阵→落地→回滚）；矩阵工具 `tools/engine_smoke_matrix.py` 只用于升级回归与性能观察，不作为能力可用前提。

| 项目 | 口径 |
|---|---|
| 模板采样配方 | 以 Tela 官方文档与 0.6.1 模板参数为准（INT8 混合主干为当前默认；FL2VA 走官方 FL2VA INT8 + LightX2V 8-step 或 25 步 base） |
| Tela 0.6.1 能力 | 默认全部可用：首尾帧 + 参考/不冲突 pins、Latent Extend、参考作用域、`--shots` storyboard、Inpaint、FL2VA 25-step Profile、`--residency`、`--one-shot`、`--ram-budget`、`--prefix-noise-aug` |
| 明确不支持 | 多音频轨（`--audio` 单值）、`--guides`（AddGuide 属 ComfyUI 路线） |
| 版本 | 最低兼容 0.4.31；当前能力对照基线 0.6.1；低于最低支持才阻断，其余默认支持 |
| 显存 | 唯一默认物理限制；按显存档位选择量化、窗口化、拆分 Job 或降档 |
| 状态记录 | 能力目录/能力位/模板不再记录是否跑通，不设 verified/unverified/degraded 门槛 |
