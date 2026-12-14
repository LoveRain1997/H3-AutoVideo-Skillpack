# 本机引擎事实（仓库未收录）

只登记“在这台机器上实测过、仓库文档没有”的事实。每条带日期；模型路线的取舍与状态以仓库 `references/model-profiles/catalog.json` 为准，这里不重复。

## 音轨直驱节点（2026-12-14 实机）

- 节点 `VRGDG_MiniMaxH3AudioDrive`，分类 `VRGDG/Video/Conditioning`，shim 在 `E:\comfycache\ComfyUI\ComfyUI\custom_nodes\comfyui-vrgdg-audio-drive-shim\__init__.py`。
- 接线：`136.LATENT → av_latent`，`first_output → SamplerCustomAdvanced.latent_image`，`audio_vae → 同一个 audio VAE`；音频分支打 `noise_mask=0`，采样期不重绘，AUDIO 原样透传给 mux。
- 未验证：把它接到 `MiniMaxH3ImageToVideo`（pi-H3 路线）上做直驱，没有实机证据，不要声称可用。

## Tela 音频与步数（2026-12-14 核对 0.5.4）

- `tela h3 --audio forced|generate|none|<path>`；`forced` = 把输入音轨逐字原样拷贝，只接一条干净音轨，多条被拒。包内模板默认 `generate`（模型自己重唱），是“音轨被重绘、口型乱”的根因。
- Pika flex 的 6 步是蒸馏训练档，加步数不加细节；要提画质必须摘掉 Pika：`none + res_multistep`，预算 14 步、质量 20 步，Ref2VA 的 shift 是 `12/3`（模板里的 6/3 是 FL2VA 值）。Pika 强度必须 1.0，且不得再叠 turbo / Lightning。
- 模板与 Pika 权重的仓库信息见仓库 `TELA_SETUP_GUIDE.md`。

## pi-H3（本机）

- 1.0 的 2 步 / 4 步 Adapter 在 `models\loras`，Tela 0.5.4 已真跑过；1.5 的 Adapter 与官方 FL2VA INT8 基座 `minimax_h3_fl2va_pruned_int8_convrot.safetensors` 都没有 → 1.5 在本机只能算 `documented`。
- 边界：`multi_reference_images=unsupported`、不能窗口化、音轨直驱未验证；因此它接不了“多参考 + 直驱 + 一镜到底”的活，能力归属见仓库 `core/abstraction/capability-catalog.json`。
- 参照工作流：`github.com/pixelaigc/ComfyUI-MiniMax-H3-pi-H3-Workflow`；节点与权重：`github.com/Lakonik/ComfyUI-piFlow`、`huggingface.co/Lakonik/pi-H3`。