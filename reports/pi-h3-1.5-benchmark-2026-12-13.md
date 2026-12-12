# pi-H3 1.5 工作流对标与 0.25.1 收口

日期：2026-12-13
对标对象：`ComfyUI-MiniMax-H3-pi-H3-Workflow`
仓库：`H3-AutoVideo-Skillpack`

## 1. 对标结论

上游工作流的核心事实：

- 1.5 与 1.0 的 DWD Adapter 不通用。1.5 使用
  `pi_h3_1_5_2step_dwd_adapter_int8_convrot` / `pi_h3_1_5_4step_dwd_adapter_int8_convrot`；
  1.0 legacy 使用不带 `1_5` 的 `pi_h3_2step...` / `pi_h3_4step...`。
- 1.5 的官方基座是 `minimax_h3_fl2va_pruned_int8_convrot.safetensors`，不是
  `minimax_h3_hybrid_fl2va_ref2va_b25-49-int8`。
- 1.5 的 piFlow 调度参数是 `max_raw_t=1.0`、`final_step_size_scale=0.5`，
  `shift=12/3`；4 步或 2 步。
- 稀疏注意力用 Spark，不用 Sol-Attn；上游 README 明确 Sol-Attn 会降质量。
- DWD 走专用输出头解码，不跑完整 Video VAE。
- 首帧 / 尾帧可同时输入，但上游仍建议严格首尾帧优先标准 FL2VA，不把 DWD 当质量保证。

此前 0.25.0 把 1.0 的 `pi_h3_4step_dwd_adapter_int8_convrot` 记在
`pih3-1.5-dwd-4step` 名下，并把 hybrid INT8 当作 1.5 基座，这是证据错记。
0.25.1 已拆开 1.0 / 1.5 的 Profile、Adapter 文件名与基座。

## 2. 多 Job 执行层的四个缺口

0.25.0 原样跑同一个 Runner 连续切三套模型时不成立，根因不是 AI 选模，而是执行层：

1. `model_plan` 输出嵌套 `sampler`，参数账本只认 `sampler.name` 等扁平 ID，
   Job 采样参数静默回落到模板默认值。
2. `model_plan` 把 `loras: []` 当空值过滤，参数账本看不到“显式清空”，
   Job 继续继承项目默认 Pika LoRA。
3. 原生 `engine=tela` 只读一份顶层模板，段级 `generation_strategy.mode=fl2va`
   不会切到 FL2VA 模板。
4. Runner 不把 `scene.first_frame` / `last_frame` 写进 Tela 模板，
   FL2VA 实际按纯提示词生成。

附带问题：

- `lora.list=["none"]` 被预检当 LoRA 文件名校验。
- “6 步 lcm 必须配蒸馏 LoRA”一刀切套到 FL2VA，标准 FL2VA 6-step lcm 本可无 LoRA。
- 多 checkpoint 守卫在 `project["model_plan"]` 赋值之前执行，必然误拦。

## 3. 0.25.1 改动

- `tools/parameter_ledger.py`：展开嵌套 `sampler`；空 LoRA 下发 `[]`；
  `lcm` 必须配 LoRA 的检查跳过标准 FL2VA 模板。
- `tools/model_plan.py`：`loras: []` 保留为显式空列表；LoRA 以对象写入账本，
  不再拍平成字符串。
- `templates/build.py`：原生 Tela 按 Job 生成
  `tela/workflow_tela_<mode>.api.json`，写段级 `video_workflow` / `video_map`；
  multi-checkpoint 守卫改看 `task/model-plan.json` 是否存在。
- `runner/run_all.py`：把首帧 / 尾帧注入 Tela 模板并纳入段指纹；
  预检识别 `none` 为空、FL2VA lcm 不再误杀。
- Tela FL2VA / I2VA / L2VA 模板补 `lora: []` 输入槽。
- 模型目录：`pih3-1.5-*` 改官方 FL2VA INT8 基座与 1.5 Adapter，状态 `documented`；
  新增 `pih3-1.0-dwd-4step`，保留本机已实测的 legacy 4-step 证据；
  新增 `pih3-1.5-dwd-2step` 目录条目。

## 4. 真实验证

原生 Tela 3-Job 工程，去掉手写模板与扁平采样参数后重新构建：

- 自动生成 `tela/workflow_tela_ref2va.api.json`、`tela/workflow_tela_fl2va.api.json`。
- S01：Ref2VA checkpoint + Pika `:fold`，lcm 6 / shift 6/3。
- S02：FL2VA checkpoint，lcm 6 / shift 12/3，`lora.list=[]`。
- S03：legacy 1.0 4-step，`pi_h3_4step_dwd_adapter_int8_convrot`，
  piflow 4 / shift 12/3，`lora.list=[]`。

S02 真实出片：

- `keyframe_ms=85.0`，证明首尾帧已接线。
- 90 帧 / 3.75 秒 / 256×256。
- 首帧沈清鸾，末帧萧景珩。

S03 legacy 1.0 4-step 真实出片：

- `adapter_overlay applied 73 weight overrides`。
- `dwd_head loaded SolH3DWDHead layers=8`。
- `keyframe_ms=90.6`。
- 90 帧 / 3.75 秒；首帧沈清鸾，末帧萧景珩。

收口后同一轮 `run_all.py --silent --force-rerun` 连跑 3 Job 复核：

- S01：`minimax_h3_ref2va_pruned_int8_convrot` + Pika `fold`，6 步 / 6:3。
- S02：hybrid FL2VA，6 步 / 12:3，`keyframe_ms=90.9`，`LoRAs none`。
- S03：legacy 1.0 4-step，`adapter_overlay 73`、`SolH3DWDHead layers=8`，
  `keyframe_ms=84.3`，`LoRAs none`。
- 合并 270 帧 / 11.29 秒 / 256×256；三 Job 在同一 Runner 内连续切换成功。

## 5. 未完成 / 不能声称

- 真 1.5 Adapter 与官方 FL2VA INT8 基座本机未安装，`pih3-1.5-*` 只到
  `documented`，没有 1.5 的 Tela 真机出片。
- 1.5 的 `max_raw_t=1.0` / `final_step_size_scale=0.5` 已记录为上游调度事实，
  Tela 侧仍由 `sampler=piflow / steps / shift` 落到自身调度器，未做逐参数映射验证。
- 256×256 只验证路由、身份与首尾帧关系，不作画质验收；S03 低清首帧仍有竖向接缝。
- 高分辨率成片、1.5 4-step / 2-step、1.5 与标准 FL2VA 的画质对比仍未跑。

## 6. 提交判断

可以提交代码、模板、目录与本文档；提交信息必须明确：

- 执行层多 Job 切换已修并真实复跑；
- 1.5 只是目录与上游事实对齐，不是 runtime_verified；
- 之前 S03 的 4-step 证据属于 1.0 legacy，不再记在 1.5 名下。
