# ComfyUI 安装与验证（图片 / ComfyUI 路线）

> **先确认引擎**：本文件只管 ComfyUI 路线。用户要用 **Tela 引擎**出视频时不要引导他装 ComfyUI——看 `TELA_SETUP_GUIDE.md`（Tela 不需要 ComfyUI、插件和工作流）。怎么判定见 `USER_INPUT_GUIDE.md §0.6`。
> 随包默认工作流（按路线分）：**舞蹈** `templates/dance-default-workflow/`、**短剧** `templates/drama-default-workflow/`（均含 Ref2VA + VHS_VideoCombine，随包提供 UI 图，API 图按工程派生）。两条路线默认 UNET 均为 CF 主力模型 **Singularity V3**：16GB 档用 `Minimax-h3_Singularity_ref2va_v3_pruned_int8.safetensors`（约 21GB）；显存 **>16GB（24GB+）** 改用 `Minimax-h3_Singularity_ref2va_v3_int8.safetensors`（约 34GB）。
> 模型来源：https://huggingface.co/DataifyResearch/Minimax-h3_Singularity_V3 （社区 Ref2VA 融合微调，按 MiniMax H3 社区许可协议使用）

## 先跑诊断，再交给安装器

可自动化的部分（ComfyUI 便携包、已登记插件、权重）都在 `tools/setup_comfyui.py`，由 CLI 路由：

```bash
python scripts/h3av.py doctor --capability image           # 本机现状（只读）
python scripts/h3av.py setup --capability image            # 生成计划（只读，不下载）
python scripts/h3av.py setup --capability image --apply    # 用户明确同意后才执行
```

等价于 `python tools/setup_comfyui.py plan …` / `apply --plan … --confirmed`。AI 使用约定：先 `plan`，把缺失项与总大小给用户看并明确问「是否安装这些（约 XX GB）？」——没得到明确同意不下载、不加 `--confirmed`。计划里带 `plan_sha256`，`apply` 时用 `--plan-sha256 <指纹>` 核对。国内网络不可达时显式加 `--network cn`（只换下载来源，模型版本与哈希不变）。安装目标默认 `~/ComfyUI_windows_portable`，不写死盘符；要换目录在 plan/apply 加 `--root`。安装器不启动服务、不改系统环境、不写注册表。

## 已有 ComfyUI，先查工作流用到的插件

```bash
python tools/setup_comfyui.py plan --preset plugins --root "<ComfyUI 根目录>" --workflow "工作流.json" --out plugins-plan.json
```

- 可重复传 `--workflow`；`--root` 填便携版外层目录或含 `main.py` 的根目录。
- UI 图检查编辑器节点、旁路节点和嵌套子图；只看实际提交节点时传 API JSON。未传工作流时列出四个已登记插件。
- 「待安装」列出节点、仓库地址和相对 ComfyUI 根目录的安装路径；「目录异常」先查空目录、重复目录或缺失 `__init__.py`；「文件存在」还需核实节点是否加载。脚本不自动运行插件安装脚本或 pip。
- 确认范围后才用预览输出的 apply 命令；改目录需重新生成计划。缺节点时看 `node_hints`，未知来源不自动下载。

只登记四个默认插件（不要为视频工程装外部提示词改写/增强插件）：

| 插件 | 节点 | 仓库 |
|---|---|---|
| ComfyUI-VideoHelperSuite | `VHS_LoadVideo` / `VHS_VideoCombine` | Kosinkadink/ComfyUI-VideoHelperSuite |
| ComfyUI-Easy-Use | `easy showAnything` | yolain/ComfyUI-Easy-Use |
| ComfyUI-KJNodes | `ModelPreviewOverrideKJ` / `GetImageRangeFromBatch` / `MiniMaxH3MemoryEfficientSageAttentionPatch` | kijai/ComfyUI-KJNodes |
| rgthree-comfy | `Fast Groups Bypasser` / `Power Lora Loader` / `Seed` / `Image Comparer` | rgthree/rgthree-comfy |

`MiniMaxH3ReferenceToVideo` / `MiniMaxH3AddGuide` / `TrimAudioDuration` / `VAEDecodeAudio` / `ComfySwitchNode` / `ResolutionSelector` / `ManualSigmas` / `BasicScheduler` / `BasicGuider` / `ComfyMathExpression` / `ImageAddNoise` / `TextGenerate` 是 ComfyUI 核心内置（`comfy_extras/`），不要为此多装插件。`taeh3.safetensors` 是 TAE 快速 VAE，放 `models/vae_approx/`，不是插件资源。

## 安装器不代做的部分（人工）

1. ComfyUI 本体与 `.venv`（便携版的 `standalone-env` 不能替代）；`.venv` 内与 CUDA 匹配的 torch。
2. 模型目录的选择：16GB 档用 `..._v3_pruned_int8.safetensors`（放进 `models/diffusion_models/`），>16GB 用 `..._v3_int8.safetensors`；CLIP `qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors`（`models/text_encoders/`）；**视频与音频两个 VAE 都要下**（`models/vae/`，缺音频 VAE 会无声）；LoRA `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors`（`models/loras/`）。下载地址用 `plan` 输出为准；国内可把 `huggingface.co` 换 `hf-mirror.com`。切换权重档后必须同步改工作流 `UNETLoader.unet_name`。
3. 共享已有模型：复制 `extra_model_paths.yaml.example` 为 `extra_model_paths.yaml` 填模型根目录（`templates/extra_model_paths.yaml` 可参考）。
4. **工作流必须是 API 格式**：本包不执行 UI 格式。可从随包 UI 底料按 `skills/python-script-generator/references/workflow-to-api.md` 现场派生 `workflow.api.json`，或在 ComfyUI 里 **Workflow → Export (API)**（不是普通 Export）。
5. 收尾验证：`python scripts/h3av.py doctor --capability image`（或 `python run_all.py --check --config project.json`）。

## 常见问题

先跑 `python scripts/h3av.py doctor --all`：缺目录、缺权重、指纹不符、服务/端口状态都会给确定性结论，再按现象查 `TROUBLESHOOTING.md`。
