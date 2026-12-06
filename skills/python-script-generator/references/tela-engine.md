# tela-engine —— Runner 的 Tela 引擎胶水层

> **什么时候读**：任务的执行引擎是 Tela（`task/build-config.json` 的 `engine: "tela"`），要写构建配置、改 Tela 模板参数、排查 Tela 路线的报错时。
> **不用读**：只用 ComfyUI 的任务；只做提示词 / 设计、不出片的任务。
> **配套**：安装、权重、环境探针见 `TELA_SETUP_GUIDE.md`；构建配置的通用契约见 `build-config.md`（本文只写 Tela 特有的部分）。
> **事实来源**：Tela 的行为取自其仓库 `sfumato-ai/tela`（v0.4.26）的源码与官方文档；本包的行为以 `runner/run_all.py`、`templates/build.py` 的实现和 `tests/test_runner_tela.py` 为准。

## 1. 定位

- Tela 路线下 AI **不分析用户的工作流**，改用包内的 Tela 模板（`templates/tela/`）。除这一点外，整条流水线与 ComfyUI 路线相同：
  段计划、提示词、参考图权责、`task/build-config.json`、`task/build.py`、Runner 的状态机 / 续跑 / 合成、一键启动，全部原样复用。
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
| `templates/tela/tela-video-ref2va.json` | `TelaVideo` | 多参考图视频（Ref2VA）、动作引导、末帧续接、首帧图生视频 | NVFP4 ref2va + `dit=nvfp4a8,vae-video-dec=int8` + Pika 6 步 LoRA（`:branch`）+ `lcm` + `spark on` + `audio generate`，8 个图片槽 |
| `templates/tela/tela-video-fl2va.json` | `TelaVideo` | 首帧 / 首尾帧视频（FL2VA） | NVFP4 fl2va + LightX2V 8 步 LoRA（`:branch`）+ `euler` + `shift 6/3` + knots，`first_frame` / `last_frame` |
| `templates/tela/tela-image.json` | `TelaImage` | 静态图（`frames=1`，走 Ref2VA 权重） | NVFP4 ref2va + Pika LoRA + `image_vae auto`，4 个图片槽 |

权重清单（哪个方案要哪些文件、放哪个子目录、官方下载命令）只在 `templates/tela/profiles.json` 一处维护。

## 3. 构建配置怎么写

三份示例：`examples/build-config.tela-{dance,drama,motion-transfer}.example.json`，与对应的 ComfyUI 示例同素材同段规则。Tela 特有的写法只有下面几条。

**顶层**：`"engine": "tela"`、`"server": "http://127.0.0.1:8765"`（Tela 的缺省端口）、`image_workflow` 留空（Tela 路线不走资产生图）。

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

**映射**（`video_map`；`node` 一律是模板的节点号）：

| 映射键 | 写法 | 落到 Tela 的哪里 |
|---|---|---|
| `prompt` | `{"node": "1", "field": "prompt"}` | `prompt` |
| `seed` | `{"node": "1", "field": "seed"}` | `seed` |
| `seconds` | `{"node": "1", "field": "frames", "source": "seconds", "transform": "seconds_to_frames_17k5"}` | `frames`。必须带这个 transform：Tela 的视频帧数是 17k+5 网格 |
| `width` / `height` | `{"node": "1", "field": "width"}` / `height` | `width` / `height`，由 `output` 的画幅、清晰度与 `align` 算出 |
| `image_input` | `{"node": "1", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"}` | `ref_image_0`、`ref_image_1`… 多槽逐位注入 |
| `audio_input` | `{"node": "1", "field": "ref_audio_0", "source": "audio"}` | 外部音频 → `ref_audio_0`（提示词里是 `<Audio 1>`） |
| `video_input`（动作引导） | `{"node": "1", "field": "ref_video_0", "source": "source_video"}` | 引导视频 → `ref_video_0`（提示词里是 `<Video 1>`） |
| `video_input`（续接） | `{"node": "1", "field": "chain_last_frame", "source": "source_video"}` | 上一段产物 → 取末帧，作为最后一张 `<Picture N>` |
| `video_output` | `{"node": "1"}` | 产物挂在这个节点下 |

**`output`**：`align` 写 `32`（Tela 的宽高必须是 32 的倍数；ComfyUI 模板是 16）。`fps` 固定 24。

**`capabilities`**：照模板的能力如实写——参考图槽数等于模板里 `ref_image_N` 的个数，`fps` 固定 24，段长上限一般取 15 秒（362 帧）。

**`execution_policy`**：`tela_transport`（`server` 缺省 / `cli`）、`tela_bin`、`tela_models`、`tela_workdir`，后三个按 `python tools/tela_env.py check` 的输出填，留空则读环境变量 `TELA_BIN` / `TELA_MODELS` 与 `PATH`。只给启动器读的还有 `tela_autostart`、`tela_serve_args`（见 §7）。`interactive_fallback` 固定为 `false`：Tela 路线连不上服务就直接报错，不做交互询问。

## 4. 输入族与提示词里的编号

Runner 按固定顺序把输入交给 Tela，提示词里的编号以这个顺序为准：

1. **`<Picture 1..k>`**：本段的参考图（`ref_files` / `ref_assets`），按 `ref_image_0`、`ref_image_1`… 的槽序。
2. **`<Picture k+1>`**（仅续接段）：上一段视频的**末帧**。Runner 用 ffmpeg 取最后一帧，按官方"首帧当参考图、带画布尺寸送入"的 I2V 配方追加 `:宽x高` 后缀，排在角色参考图之后。
3. **`<Video 1>`**（仅动作引导段）：引导视频（`video_ref` / `source_video` → `ref_video_0`）。每个请求最多一个。
4. **`<Audio 1>`**（仅有外部音频的段）：`audio_file` → `ref_audio_0`。

每次提交前 `run.log` 会写一行 `Tela 输入：<Picture 1>=a.png，<Picture 2>=b.png，<Picture 3>=S01.mp4 末帧，<Audio 1>=s02.mp3`。**提示词里的图槽编号与它对不上是最常见的错误**，提交前以这一行为准核对。

约束（构建期与运行期都会拦）：

- 一段的 `video_input` 只能指向 `ref_video_0` 或 `chain_last_frame` 之一；段上有 `video_ref` 而模板没接住、或反过来，都报错。
- 续接段只能接在**排在它前面**的段上。
- 续接段用不了 `pins`：Tela 要求每张参考图一个帧号，末帧也算一张参考图。
- `first_frame` / `last_frame`（FL2VA 模板）不能与参考图、引导视频、`pins` 同用；来源可以是图片，也可以是上一段视频（同样取末帧）。

`tools/validate_prompts.py` 按 `project.json` 的 `engine` 切换规则：Tela 的续接段算图槽时多算一张末帧；`<Video 1>` 只允许出现在 Tela 的动作引导段；动作引导段的 `video_ref` 不占"续接段比例"的预算。ComfyUI 任务的校验规则一字未改。

## 5. 三条路线的写法

| 路线 | 模板 | 输入 | 与 ComfyUI 版示例的差别 |
|---|---|---|---|
| 舞蹈 | `tela-video-ref2va.json` | 角色参考图 + 每段音频（`copy task/*.mp3 → segments/audio`）+ 续接段 `video_ref: segments/{prev_id}.mp4` | 续接从 AddGuide 引导链换成"末帧作为最后一张参考图"；续接段提示词里用 `<Picture N>`（N = 参考图数 + 1）指上一段的结束姿态 |
| 短剧 | `tela-video-ref2va.json` | 参考图（多槽） | 对白与口型由模型生成的音轨承担（`audio: generate`）；要走资产生图请用 ComfyUI 出图后再切回 Tela 出视频 |
| 动作迁移 | `tela-video-ref2va.json` + 一份 `set_inputs` 把 `audio` 改成 `forced` 的副本 | 角色图 → `<Picture N>`，引导视频 → `<Video 1>` | ① 引导视频必须**恰好 24 fps**；② `audio=forced` 用的是引导视频自己的音轨，所以引导视频要带音轨，没有就把模板 `audio` 改回 `generate`；③ Tela 没有起点偏移——引导视频比本段长时只按它**开头**的帧做动作，所以每段的 `video_ref` 要是按 `source_range` **提前剪好**的那一段（`reference/motion_S01.mp4` 这种），`source_start` / `source_range` 只留作台账 |

## 6. 模板参数怎么变成 Tela 请求

Runner 把填好值的节点转成请求时空值（`""`、`null`、`steps=0`）不下发，交给 Tela 用缺省；布尔值写成 `on` / `off`。

| 模板键 | HTTP（`tela serve`） | 命令行（`tela render`） |
|---|---|---|
| `prompt` | `prompt`（正文原样） | `--prompt @<工作目录>/prompts/<标签>.txt`（不受命令行长度与编码影响） |
| `prompt_neg`、`cfg`、`sampler`、`steps`、`seed`、`size`、`width`、`height`、`frames`、`crf`、`pix_fmt`、`preset`、`first_frame`、`last_frame`、`image_vae`、`ref_mask`、`ref_cache`、`remake`、`pins`、`keyframe_until`、`vram_budget`、`window_*` | 同名 JSON 字段 | `--<键名，下划线换连字符> <值>` |
| 其余标量键（`shift`、`knots`、`spark`…）与任何列表值 | `options` 数组里的 `键=值` | 同上，列表逐项重复 |
| `audio` | `audio`：**只收模式词** `forced` / `generate` / `none` | `--audio <模式词或音频文件>` |
| `lora`（列表） | `options` 里的 `lora=<spec>`，逐条 | `--lora <spec>`，逐条 |
| `quant`（`a=b,c=d`） | `quant` 字符串原样 | `--quant a --quant c`，逐项 |
| `checkpoint` | `model`（视频与图片接口都靠它选权重；**不传就会用 `tela serve` 自己的缺省权重**，不是模板声明的那份） | `--checkpoint` |
| `ref_image_N`、`chain_last_frame`、`ref_video_0`、`ref_audio_0` | `refs` 数组（路径字符串，可带 `:宽x高` / `:Xmp` 后缀），顺序见 §4；**音频文件也必须放进 `refs`** | `--ref <路径>` 逐个；音频文件走 `--audio <文件>` |

显式给了 `checkpoint` 就要 `spark on`（Tela 的规则），两份视频模板已带。Tela 不认的参考输入扩展名（图片 `png jpg jpeg webp bmp`、视频 `mp4 mov mkv webm avi`、音频 `wav mp3 flac ogg m4a` 之外）在提交前就会被拦下。

## 7. 通道、服务发现、工作目录、启动器

**通道**由 `execution-policy.json.tela_transport` 决定，缺省 `server`：

- `server`：Runner 调 `tela serve` 的 HTTP 接口——`POST /v1/videos` 拿到任务号，每 `poll_s`（缺省 2 秒）`GET /v1/videos/{id}` 看状态与进度，`completed` 后 `GET …/content` 下载，随即 `DELETE /v1/videos/{id}` 清掉服务端临时文件。静态图走同步接口 `/v1/images/edits`（有参考图）或 `/v1/images/generations`。
- `cli`：每段起一个 `tela render` 子进程，stderr 逐行转进 `run.log`（前缀 `tela| `）；超时或被清理时连进程树一起收掉（Tela 自己还会再拉 ffmpeg）。

**服务地址**（`server` 通道）：`--base-url` > `TELA_BASE_URL` > `project.json.server` > `execution-policy.json.base_url` > `http://127.0.0.1:8765`。**可执行文件**：`tela_bin` > `TELA_BIN` > `PATH`。`project.json` 的 `timeout_s` / `poll_s` 对两条通道都生效（缺省 3600 秒 / 2 秒）。

**工作目录**（Tela 是窄字符入口，送给它的路径必须是纯 ASCII）：`tela_workdir` > 任务目录下的 `.tela-work/` > 系统临时目录下的 `h3-tela-work/`；路径含非 ASCII 字符时先试 Windows 8.3 短路径，仍不行就报错要求设置 `tela_workdir`。ASCII 路径的输入原样交给 Tela，非 ASCII 的复制进 `.tela-work/in/`。目录里的 `in/`、`chain/`、`prompts/`、`out/` 都是缓存，随时可以删。

**启动器**（`templates/start_gen.ps1` 的 Tela 分支，`一键启动.bat` 不变）：

1. 引擎在启动时定一次：`--engine`（命令行）> `--config` 指定的工程文件 / `project.json` 的 `engine` > 交互问一次（`Engine: [1] ComfyUI (CF)   [2] Tela`，回车 = 默认；`--silent` / `--no-interactive` 不问）。选定的引擎以 `--engine <engine>` 交给 Runner，启动器是引擎的唯一决定方。
2. `tela_transport=cli` → 直接跑 Runner，不起服务。
3. `server` 通道：按上面的地址顺序取地址，**拉起自己的** `tela serve --listen <host:port> [--models <tela_models>] [<tela_serve_args>]`，日志落任务目录的 `tela-server.log`，打印 `tela serve pid=…` → 轮询 `/health` → `SERVER READY after ~Ns` → 跑 Runner（`--base-url <地址>` 加上透传的参数）→ `runner exit=N` → 收掉自己拉起的服务。
   与 ComfyUI 分支同一纪律：**不做在线复用**，服务生命周期绑定启动窗口；`tela_autostart: false` 表示只连接、不代为拉起。服务起不来（最常见是端口已被另一个 `tela serve` 占用）会尽快报 `SERVER FAILED` 并指向 `tela-server.log`。

## 8. 失败、续跑与停止

**启动时先核对权重**（不静默换模型）：`server` 通道查 `GET /v1/models` 里有没有模板点名的 checkpoint（LoRA 无法经 HTTP 核对，只提示）；`cli` 通道读 `tela doctor --json`，核对 CUDA、显卡架构（NVFP4 要 `sm_120` / `sm_121`）、模型目录、checkpoint 与 LoRA 文件、ffmpeg / ffprobe。缺什么列什么，并指向 `TELA_SETUP_GUIDE.md`。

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
- `video_input` 指向 `ref_video_0` 或 `chain_last_frame`，且与本段有没有 `video_ref` 一致；续接依赖的段排在前面。
- 首尾帧不与参考图 / 引导视频 / `pins` 同用；`pins` 的帧号数等于参考图数（含续接末帧）。
- 模板有 `checkpoint`；`audio` 是 `forced` / `generate` / `none`；配了音频文件就不能是 `none`；`forced` 必须有引导视频或外部音频。
- 预量化权重（NVFP4 / INT4）上的 LoRA 必须带 `:branch` 或 `:ref`；`lcm` 采样必须配 LoRA。
- 参考输入的扩展名在 Tela 认的清单里。
- 引导视频恰好 24 fps（不满足报错）；比本段长只告警（Tela 只按开头的帧做动作）；`audio=forced` 时引导视频必须带音轨。

预检**不覆盖**的：权重是否已安装、显卡架构是否匹配（这两项在 Runner 启动时核对，见 §8）；LoRA 是否在 Tela 支持的格式内、显存是否够——只有真跑一段才知道。

## 10. 与 ComfyUI 路线的差异

| | ComfyUI 路线 | Tela 路线 |
|---|---|---|
| 工作流 | 用户自带的 API 工作流，AI 分析后写映射 | 包内单节点模板，`skillpack://` 引用，`set_inputs` 改参数 |
| P2 工作流分析、`task/api-analysis.md` | 必做 | 不做（没有工作流可分析） |
| 端口 | 8188 | 8765 |
| 环境探针 | `tools/setup_comfyui.py plan` | `tools/tela_env.py check`（只读） |
| 任务内模型路径 | 需要 `extra_model_paths.yaml` | 不需要（`tela_models` / `TELA_MODELS`） |
| 服务日志 | `cf-server.log` | `tela-server.log` |
| 外部音频 | 复制进 ComfyUI 的 input 目录（`comfy_input_dir`） | 路径直接交给 Tela（非 ASCII 时暂存） |
| 续接 | AddGuide 引导链（工作流里自带） | 上一段末帧作为最后一张参考图 |
| 动作引导 | `ref_videos` 槽；`source_start` / `source_range` 生效 | `ref_video_0`；必须 24 fps；没有起点偏移，需提前剪好 |
| 宽高对齐 / 帧网格 | 由工作流决定 | 32 的倍数 / 17k+5 |
| 模型在场核对 | `object_info` 逐类比对 | `/v1/models` 或 `tela doctor --json` |
| 停止 | `/interrupt` + 清空队列 | 删除排队任务 + 关启动窗口 |
| 生图 | Qwen2.1 工作流、资产生图均可 | 仅 `tela-image.json` 的 H3 静态图；Galgame 生图与 `tools/gen_image.py` 仍只走 ComfyUI |

## 11. 不做的事与已知限制

- 不用 Tela 的 `--shots` 批量分镜、RefMod、Viggle 预设、`tela quantize`；不改 Tela 仓库。
- 不做自动下载 / 安装：权重清单给用户过目并取得确认后，由 AI 按 `TELA_SETUP_GUIDE.md` 执行官方命令。
- 引导视频没有起点偏移；`pins` 不能用于多参考图的续接；每请求最多一个引导视频。
- 仓库里**不出现任何本机路径**：`tela_bin`、`tela_models` 这类值只存在于任务目录的 `execution-policy.json`。
- Tela 仓库 `comfyui/` 下有一组替 `tela serve` 转发请求的轻量 ComfyUI 节点（`TelaVideoRender` / `TelaImageRender`，输出 `video_path`）。它不是本包的 Tela 路线，未经本包测试；要用的话按 ComfyUI 路线的"用户自带工作流"处理。

## 12. 验证状态

| 项目 | 状态 |
|---|---|
| 请求构造（两种通道、参考顺序、空槽剔除、量化串、LoRA、checkpoint→model）、假 `tela serve` 与假 `tela` 命令行下的端到端（提交、轮询、进度、续跑不重复提交、失败与 `--retry-failed`、任务丢失重投、超时取回与取消、静态图）、静态预检、三份示例经构建模板落盘 | 自动化测试覆盖：`tests/test_runner_tela.py`、`tests/test_build_template.py`、`tests/tela_support.py` |
| 启动器 Tela 分支（真跑 PowerShell：地址优先级、参数引号、透传、退出码、收进程、cli 通道、`tela_autostart`、服务秒退、找不到 tela、引擎选择与中文 JSON 读取） | `tests/test_launcher_tela.py`（仅 Windows） |
| 环境探针 `tools/tela_env.py` | `tests/test_tela_env.py` |
| 模板里的采样配方 | 取自 Tela 官方文档，**已经真机渲染验证**（2026-12-06，RTX 5080 16GB · tela v0.4.27）：NVFP4 ref2va 模板缺省配方直跑通过 |
| 真机冒烟（静态图、单图视频、带音频、续接、中文路径暂存、`nvfp4` 与 `nvfp4a8` 对比） | **静态图 / 单图视频 / 带音频 / 续接已通过**（0.29MP / 39 帧：三段 416×736 @24fps 全含 aac 音轨、续接末帧进 `<Picture 2>`、TelaImage 出 0.96MP PNG；实测 nvfp4 装载 2.9 s、50/50 层驻留 11.4 GB、文本编码器 mmap 流式、每段 ~19 s）。**中文路径暂存与 `nvfp4` / `nvfp4a8` 量化对比仍未实测**。另见 `TELA_SETUP_GUIDE.md` §10 两条实机新坑：serve 缺省 checkpoint 指向社区权重需 `--checkpoint` 覆盖；8765 可能落在 Hyper-V 保留端口段（WSA 10013），换段外端口 |
