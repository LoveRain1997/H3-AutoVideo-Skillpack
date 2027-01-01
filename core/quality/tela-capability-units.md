# Tela 能力位登记（tela-capability-units/v1）

## 1. 能力位的作用

`profiles.json` 的 `capability_units` 把 Tela 能力拆成独立能力位（如 `video.ref2va`、`video.fl2va`、`video.latent_extend`、`video.ref_scoping`），描述每项需要什么权重、硬件、输入槽、冲突与消费阶段。解析入口：`tools/tela_env.py resolve --task <id>`。

**默认口径：Tela 0.6.1 支持的能力默认全部可用，不记录是否跑通，不设 verified / unverified / degraded 准入门槛，也不因没有运行记录限制能力。** 唯一默认物理限制是本机显存/硬件；剩余情况只有上游明确不提供入口。

## 2. 六项登记

| 项 | 字段 | 作用 |
|---|---|---|
| 适用模式 | `task_mode` | 按任务定位能力 |
| 权重 + 量化（成对） | `weight.checkpoint` / `weight.quant` | 明确默认权重与量化 |
| 硬件前提 | `hardware.requires_cc` / `min_vram_gb` | 判断显存档与降档 |
| 输入槽 | `input_slots` | 模板提供多少图/视频/音频槽 |
| 冲突条件 | `conflicts` | 空数组合法（已确认无冲突） |
| 消费它的执行阶段 | `consumed_by` | 谁真正消费该能力 |

六项齐全即可被解析；`status` 只区分 `supported`（默认）与 `unsupported`（上游明确无此入口）。

## 3. 解析结论

```bash
python tools/tela_env.py resolve --task video.ref2va --json
```

| `next_action` | 触发条件 | 含义 |
|---|---|---|
| `UNAVAILABLE_ON_BASELINE` | `upstream.supported=false` | 上游明确没有该入口；等升级或换路线 |
| `FIX_CAPABILITY_REGISTRATION` | 六项登记不齐 | 补登记；补完后直接可用 |
| `RESOLVE_DEPENDENCIES` | 本机缺模板/权重 | 按需下载或准备依赖 |
| `READY` | 登记齐、依赖在 | 可交给执行层 |

退出码：`READY=0`，其余拒绝=1，能力位不存在=2。不存在 `VERIFY_CAPABILITY` 这一步——不要求先跑通才允许用。

## 4. 当前能力位（Tela 0.6.1）

| 能力位 | 模板/入口 | 说明 |
|---|---|---|
| `video.ref2va` | `tela-video-ref2va.json` | 多参考 + 音频生成基础路线；按显存档选量化 |
| `video.fl2va` / `i2va` / `l2va` | `tela-video-fl2va/i2va/l2va.json` | 官方 FL2VA 权重（INT8 + LightX2V 8-step 768p LoRA，或 25 步 base）；首尾帧可与 `--ref`/`--refmod`/不冲突 `--pins` 组合 |
| `video.latent_extend` | `--extend` + `--decode off` + `tela decode` | 已接入：源段以 `--decode off` 产出 `<target>.latent.safetensors` 并 `tela decode` 成 mp4，续接段 `--extend <latent>:overlap`；`--prefix-noise-aug` 调节条件与新动作 |
| `video.ref_scoping` | `--ref :w<range>` / `:prompt` | 已接入：段级 `ref_modifiers` 进入构建 Schema 与 `project.json`，Runner Tela CLI 拼 `--ref path:mods`；server 通道不支持参考修饰后缀 |
| `image.t2i` / `i2i` / `multi_ref` | `image/h3-image-t2i.json` / `h3-image-i2i.json` | H3-Image 主干；图片主干自带蒸馏，不依赖视频蒸馏 LoRA |
| `image.inpaint` | `templates/tela/image/h3-image-inpaint.json` | 已接入：资产 `canvas`/`mask`（`:invert`/`:grow`/`:feather`）/`denoise` → Tela `--canvas`/`--mask`/`--denoise`；按 RGB 亮度，忽略 alpha |
| `video.upscale` / `image.upscale` | `--upscaler` | 0.6.1 支持；超分只作用于全片合成后的母版，逐段做会造成清晰度不一致 |
| `audio.generate` / `audio.reference` | `--audio generate|forced|none|<path>` | 单值；generate 与外部参考互斥 |
| `video.shots` | `--shots <@storyboard.json>` | 已接入：`render_strategy=multi_shot` + `storyboard`（路径或内联 JSON）→ Tela CLI `--shots @file`；与逐镜 Job / windowed 不能并存于同一段 |
| `video.multi_audio` | 无入口 | 0.6.1 `--audio` 为单值，多音频轨需拆分请求或等上游升级 |
| `video.control_guides` | 无 `--guides` | `--refmod` 是概念/风格参考，不是引导视频；AddGuide 属 ComfyUI 路线 |

`image.t2i` 与 `tela-image.json` 不是一回事：后者是 Ref2VA 主干加 `frames: 1` 的借道产物；`build.py` 已直接使用 H3-Image 模板。

## 5. 三种帧条件模式

| 模式 | 模板 | 帧槽 |
|---|---|---|
| I2VA | `tela-video-i2va.json` | `first_frame` |
| L2VA | `tela-video-l2va.json` | `last_frame` |
| FL2VA | `tela-video-fl2va.json` | `first_frame` + `last_frame` |

0.6.1 起三个模板统一带 `ref_image_0..7` 与 `pins`；硬首/尾帧不占 `<Picture K>` 槽、不写进 `pins` 串；`pins` 帧号与首帧（0）或末帧（frames-1）碰撞由预检拦截。`build.py` 按 `generation_strategy.mode` 出对应模板，`run_all.py` 将 `first_frame`/`last_frame` 映射为 `--first-frame`/`--last-frame`。

官方 FL2VA 配方：`minimax_h3_fl2va_pruned_int8_convrot.safetensors` + LightX2V 8-step 768p LoRA（`lightx2v/Minimax-h3-Turbo`，`:1.0:fold`），`sampler=euler`、`steps=8`、`cfg=1.0`、`shift=6/3`、官方 9 点 `knots`；慢速高平滑档为同权重 `--lora none --sampler euler --steps 25 --shift 6/3`。首尾帧族不受「lcm 必须配 LoRA」规则约束。

## 6. 与工程级 capability-registry 的关系

工程内 `task/common/capability-registry.json` 记录该工程实际用了什么；本文登记表描述 Tela 支持什么。两者不是同一张表，不互相替代；能力位不再要求工程级运行证据才可用。

## 7. 统一入口

```bash
python scripts/h3av.py tela capabilities            # 列出全部能力位与下一步
python scripts/h3av.py tela resolve --task video.ref2va --json
python scripts/h3av.py tela doctor                  # 只读扫描目录与格式
python scripts/h3av.py tela setup plan              # 缺什么、官方下载命令（不执行）
python scripts/h3av.py tela smoke --project <工程>   # 静态审计，绝不真跑
```

`tela smoke` 不传 `--run`；`setup plan` 只打印命令，不下载。

## 8. 0.6.1 上游事实（与旧版差异）

以本机 `tela 0.6.1` 的 `render --help` 与 Tela 官方 Skill 为权威：

| 能力 | 0.6.1 | 依据 |
|---|---|---|
| `image.t2i` / `i2i` / `multi_ref` | 有 | `--image-vae`、`--frames`、可重复 `--ref` |
| `video.ref2va` / `i2va` / `l2va` / `fl2va` | 有，且首尾帧可与参考/pins 组合 | `--ref`、`--first-frame`、`--last-frame`、`--pins`；碰撞帧号快速失败 |
| `video.latent_extend` | 有 | `--extend` 支持 `.safetensors`，配 `--decode=off` + `tela decode` |
| `video.ref_scoping` | 有 | `--ref <path>[:w<range>][:prompt]`、`--prompt-refs` |
| `video.shots` | 有 | `--shots <@storyboard.json>` |
| `image.inpaint` | 有 | `--mask`、`--denoise` |
| `audio.generate` / `audio.reference` | 有 | `--audio forced|generate|none|<path>`（单值） |
| `video.multi_audio` | 没有 | `--audio` 单值 |
| `video.upscale` / `image.upscale` | 有 | `--upscaler`（0.5.19+ 起暴露） |
| `video.control_guides` | 没有 | 无 `--guides`；`--refmod` 语义不同 |

## 9. 登记漂移自检

```bash
python scripts/h3av.py tela drift --json
```

跑一次 `tela render --help`，与每位 `upstream.params` 对账：`ok` / `drift`（登记支持但参数消失）/ `contradiction`（登记不支持却挂参数）/ `absent`（一致不支持）。升级 Tela 后先跑 drift；若旧能力消失或新增参数，更新登记与知识即可。

明确不开放的能力（如 `--refmod`、`--concept`）写入 `profiles.json` 的 `excluded_capabilities`，与漏登记区分。

## 10. 导演决策与能力位对齐

新工程的实际能力选择写在能力决策与引擎工作流参数中（`capability-decisions.json` / `build-config.json`），不创建旧 `task/creative_decisions.json`。只有旧工程保留该文件时，`workflow_capability[]` 才由 `tools/final_format.py --decisions ... --project project.json` 与 `upstream.supported` 对账：`addguide` 映射 `video.control_guides`，`guide_video` 映射 `video.ref2va`。对不上报 `E_DECISIONS_CAPABILITY`。这检查的是 Provider 是否提供入口，不是本机是否跑过。
