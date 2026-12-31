# Tela 兼容路线与能力组合

> 口径：Tela 0.6.1 支持的能力默认全部可用，不记录是否跑通；唯一默认物理限制是本机显存/硬件与上游明确不提供的入口。

## 1. 0.6.1 关键能力

- **首尾帧 + 参考**：`--first-frame` / `--last-frame` 可与 `--ref` 图片/视频、`--refmod`、`--remake` 及不冲突的 `--pins` 组合；只有 pins 帧号与首帧 `0` 或末帧 `frames-1` 碰撞才快速失败。硬首尾帧不占 `<Picture K>` 编号，参考图从 `<Picture 1>` 起算。
- **Latent Extend**：`--extend` 接受 `tela_av_latent_v1` `.safetensors`，配合 `--decode=off` 与 `tela decode` 做无重编码续接；`--prefix-noise-aug` 调节续接条件与新动作。
- **参考作用域**：`--ref <path>[:w<range>]` 限窗、`:prompt` 纯提示参考（只进 Qwen3-VL，不占 VAE/DiT 行）、`:match` / `:max` 面积约束；`:w` 不能用于音频，`:prompt` 与 pins 槽互斥。
- **资源与执行**：`--residency keep|park`、`--one-shot`、`--ram-budget`、`TELA_HOST_PIN_LIMIT_MB` 由 Provider/CLI 管理，不增加导演负担。
- **FL2VA 配方**：官方 `minimax_h3_fl2va_pruned_int8_convrot.safetensors` + LightX2V 8-step 768p LoRA（`lightx2v/Minimax-h3-Turbo`），`euler` / `shift 6:3` / 9 点 knots；慢速档同权重 25 步 base euler 无 LoRA。
- **图像**：H3-Image 主干（`minimax_h3_image_pruned_bf16` + `MiniMaxH3ImageVAE`）自带蒸馏，不依赖视频蒸馏 LoRA；`image_map` 有 `image_input` 时使用 `h3-image-i2i.json`。

## 2. 明确不提供的能力（0.6.1 help 核对）

| 能力 | 原因 | 替代 |
|---|---|---|
| 多音频轨（`video.multi_audio`） | `--audio` 为单值 `forced|generate|none|<path>` | 拆分请求或多 Job |
| Tela AddGuide（`video.control_guides`） | 无 `--guides`；`--refmod` 是概念/风格参考 | 用 ComfyUI `MiniMaxH3AddGuide` 或 Tela windowed long video / Latent Extend |

## 3. 双引擎共存

图片与视频可共用一个 `tela serve`，按请求 `model` 切 H3-Image / 视频主干；ComfyUI 与 Tela 各自独立声明能力，不取交集，也不用一个引擎的限制去否定另一个引擎的路线。

## 4. 版本与显存

- Tela 最低兼容 `0.4.31`，当前能力对照基线 `0.6.1`；低于最低支持才阻断，其余版本默认可用，缺功能按特性下限提示。
- 显存是唯一默认物理限制：按显存档选择量化、窗口化、拆分 Job 或降档；不因“没在本机跑过”禁用能力。
