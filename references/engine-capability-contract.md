# 引擎能力合同：连续性与参数（Capability Contract）

> 定稿于《H3 生成工程系统改造方案》P0 落地。本文件是**人读合同**；机器读版本在
> `schemas/continuity-capability.schema.json` 与 `schemas/parameter-ledger.schema.json`，
> 计算脚本是 `tools/continuity_capability.py` 与 `tools/parameter_ledger.py`。

一句话：**连续性不是「上一段接下一段」这种模糊说法。它先分五个互相独立的引擎状态能力，
再分四种执行连续性机制（Tela 同 Job 窗口化、ComfyUI 同 Job 窗口化、Tela Extend、ComfyUI AddGuide）；参数不是散落在
脚本里的字面量，而是一本四层覆盖、每条都落在真实工作流上的账本。**

---

## 1. 连续性：五个能力标识

| 能力标识 | 含义 | 谁提供（按引擎） |
|---|---|---|
| `image_keyframe` | 图片首帧 / 末帧 / 指定帧锚定；原生时间码关键帧必须另有输入槽证据 | CF：工作流里真的有首尾帧或原生时间码条件输入时；Tela：`first_frame` / `last_frame` 槽，或 Ref2VA 的 `pins` / `keyframe_until` 时间码钉帧 |
| `frame_reference_chain` | 显式截取上一生成结果的一帧，作为下一段普通图片参考；自动末帧链禁用 | CF：`ref_image_<n>` 图片槽 + `runtime_refs` 声明；Tela：`ref_image_0..N` 槽 + `runtime_refs` 声明 |
| `window_latent_carry` | 单次长任务**内部**携带重叠窗口状态 | CF：Runner 自动注入 `MiniMaxH3ContextWindows`（ComfyUI ≥0.44，0.50.0 已验证；旧版缺可选字段时按 live `object_info` 降级）；Tela：`--window-frames` / `--window-blend` |
| `native_av_latent_continuation` | **跨 Job** 携带同步视频与音频 latent | **本包明确不做**（定稿：跨段一致靠参考图继承，不靠 latent 续接；CF 的 Continuation 插件不接，Tela CLI 无跨 Run 接口） |
| `audio_continuation` | 音频衔接方式单独声明 | CF：`LoadAudio` 等音频输入；Tela：`audio` 参数 + `ref_audio_0` |

### 1.1 硬规则：弱能力不能顶替强能力

`native_av_latent_continuation` **不能**由 `frame_reference_chain` / `window_latent_carry` /
`image_keyframe` 代替。这三者的语义分别是「显式截帧当普通图片」「单次任务内重叠窗口」「首尾帧锚定」，
都不携带上一段的同步音频与 latent 状态。规格原文：把 Tela 的末帧 PNG 方案宣称为 CF 原生
尾部续接的等价替代是错误的——它可以是一种明确标记的降级连接方式，但不能在不告知用户
的情况下自动代替原生续接。

**本包的选择（定稿）**：不做自动末帧链，也不把末帧图片续接当默认连续性方案；但允许在
`reference-map.per_segment[sid].runtime_refs` 里**显式**声明从更早段截 `start` / `end` / `seconds`
的一帧，作为本段普通 `<Picture N>` 参考。它不携带 latent，不保证精确姿态复现，换机位时
`inherit_camera` 应为 false。跨段的人物/服装/场景一致性优先由**参考图继承**解决：同一组
参考图在每一段都做全参考（Ref2VA），下游段默认继承上游段的参考清单，上游换图只影响配置。
继承不读任何视频，也不产生段间 Job 依赖 —— 详见
`generation-continuity-policy.md §参考继承` 与 `task/reference-map.json` 的 `per_segment`。

落地方式：

- 构建期：工程在 `build-config.json` 的 `continuity.request` 里声明需要的连续性能力；
  当前引擎 / 工作流给不了 → **构建失败**，错误信息写明「缺什么」以及「哪些弱能力不能顶替」。
- 运行期：`project.json` 的 `continuity_capabilities` 存着逐条能力事实（可用性 / 是否允许 /
  证据 / 原因），任何界面或报告都读它来回答「这段的连续性到底靠什么实现」。

### 1.2 「引擎具备」不等于「合同允许」

能力事实有两个维度：

- `available`：引擎 / 这份工作流**真的**具备。ComfyUI 看真实节点类名与输入键，以及
  Runner 对内置节点（`MiniMaxH3ContextWindows` 等）的自动注入路径；`native_av_latent_continuation`
  还要求该节点**真的接到输出链**；Tela 只看包内单节点模板里**真实存在**的输入槽
  （Runner 认这个键 ≠ 模板有这个槽）。**没有证据就是不可用**，不许拿近似节点名冒充。
  升级到 ComfyUI 0.50.0 后新能力默认按已验证可用处理（`tools/compat.py` 的
  `comfyui_status()`）；唯一硬约束是超过 16 GB 显存的路径才走降档/窗口化。
- `allowed`：本 Skill 的执行合同**允许**用。典型例子：`frame_reference_chain` 引擎层面
  能做，但只有 `runtime_refs` 显式声明 `source_job` / `capture` 时才允许；程序不自动抽取末帧作参考。`native_av_latent_continuation`
  在本包是 `allowed=false`：即使某个用户工作流真的接通了 Continuation 节点，能力探测
  也只能报 `available=true / allowed=false`，不能自动派生或宣称可用（见 `generation-continuity-policy.md`）。

每条能力另带 `evidence_level`，写清「凭什么说它可用」，六档：

| evidence_level | 含义 | 能算 available 吗 |
|---|---|---|
| `runner_injects_builtin_node` | Runner 提交前把内置节点（如 `MiniMaxH3ContextWindows`）自动插入采样链前，且 live `object_info` 有该节点 schema | 能 |
| `wired_in_graph` | 真实节点接了线，且下游能走到输出节点 | 能 |
| `node_present_unwired` | 节点在，但没有下游连线/被 bypass | 不能 |
| `template_slot` | 模板里真有这个输入槽 | 能 |
| `runner_accepts_only` | 只有 Runner 认这个输入键，模板没预置槽 | 不能 |
| `interface_only` | 只有 CLI / 接口参数层面的支持 | 不能（只说明上游能做） |
| `absent` | 找不到任何证据 | 不能 |

### 1.3 当前事实（按本包默认工作流 / 模板实测）

| 能力 | ComfyUI 默认工作流 | Tela 单节点模板 |
|---|---|---|
| `image_keyframe` | 不可用（工作流里没有首 / 尾帧条件输入） | 可用（Ref2VA `pins` / `keyframe_until` 原生时间码钉帧；`first_frame` / `last_frame` 另见 FL2VA 模板）；普通多参考图仍只是软约束 |
| `frame_reference_chain` | 引擎具备 / 合同不允许 | 引擎具备 / 合同不允许 |
| `window_latent_carry` | 可用（Runner 在 `BasicGuider.model` 前自动注入 `MiniMaxH3ContextWindows`，支持同 Job 窗口化；旧版 ComfyUI 按 live `object_info` 降级可选字段） | 引擎具备 / 合同允许（**仅限同一个 Tela 长视频任务内部的窗口携带**，不是跨 Run / 跨 Job 的 AV latent continuation） |
| `native_av_latent_continuation` | **不可用**（明确不做） | **不可用**（明确不做） |
| `audio_continuation` | 可用 | 可用 |

Tela Ref2VA 的两点钉帧已在 2026-12-12 真实运行（`--pins 0,32`，首末帧分别命中两张参考图）；证据和边界见 `references/continuity-evidence.md`。`pins` 只负责把参考图钉在真实输出帧，不负责中段身体状态、换人时机或长镜头窗口携带。

### 1.4 四种执行连续性机制（与上表五项能力分开）

`schemas/build-config.schema.json`、`core/abstraction/capability-catalog.json` 与
`tools/capability_engine.py` 还登记执行机制能力标识。它们是引擎执行适配器，不是
新的 latent 能力：

| 能力标识 | 真实技术性质 | 作用域 / 条件 |
|---|---|---|
| `video.continuity.long_shot` → `windowed_long_video`（Tela） | 同一 Tela Job / 单次长任务内部按窗口网格生成，窗口间通过 `window_latent_carry` 携带重叠状态 | 仅 Tela CLI；统一长镜头能力的同 Job 机制；窗口边界不是剪辑点，不新增 Shot；窗口数由 `tools/tela_window_plan.py` 按实际帧数计算；当前策略工程上限 600 秒 |
| `video.continuity.long_shot` → `windowed_long_video`（ComfyUI） | 同一 ComfyUI Job 内部使用 `MiniMaxH3ContextWindows` 按 `17j+5` 网格分窗，窗口间由内置上下文窗口节点携带重叠状态；Runner 自动把节点插到 `BasicGuider.model` 前 | ComfyUI ≥0.44（0.50.0 已验证）；同一 Job 普通单窗 15 秒，`windowed_long_video` 工程上限 600 秒；旧版节点缺可选字段（`sequential_steps` / `carry_frames`）时按 live `object_info` 自动降级；窗口边界不是剪辑点、不新增 Shot；窗口数由 `tools/cf_window_plan.py` 计算；`sparse_attention`（`BlockSparseAttention`，默认 spark-attn / keep_percent 20）可按工程或段配置开启，节点缺失或字段不支持时按 live schema 降级 |
| `video.continuity.long_shot` → `tela_extend`（含 `video.latent_extend` 潜空间直传变体） | Tela CLI 跨 Job **媒体条件后续生成**（用于无切镜的分阶段生成反馈迭代或基于已有媒体继续发展）：默认读取前段真实交付媒体尾部重编码为后段前缀，处理重叠与音频前缀；配 `latent_extend: true` 时源段 `--decode off` 产 `.latent.safetensors` 并 `tela decode`，后段 `--extend <latent>:overlap` 直接消费视频潜空间（`video.latent_extend`，Tela 0.6+） | 仅相邻 Tela CLI 24fps Job 且共享同一无切镜 `shot_id`；后段 `extend_from=A` + `render_strategy=single_pass`；需前段真实产物（潜空间模式还需 `.latent.safetensors` 文件）与指纹绑定；当前 `extend_plan` 不与首尾帧/Pins/分窗混用；不等于跨 Job 同步音视频 AV latent 整体延续 |
| `video.continuity.long_shot` → `addguide_chain` | ComfyUI 跨 Job **媒体条件后续生成**：前段真实视频尾部 22 帧 + `ImageAddNoise` 进入 `MiniMaxH3AddGuide`，走实际 BasicGuider/采样器 | 仅 ComfyUI 且工作流真实接通未旁路；用于同一无切镜镜头（共享 `shot_id`、`video_ref` 指向工程内前段 `segments/<id>.mp4`）的跨任务续接，**不设总时长 >15s 门槛**；不是单张尾帧软参考，也不是严格无缝或跨任务同步 AV latent 延续；同一 Job 内 `addguide` 与 `windowed_long_video` 互斥 |

四种都必须保留为不同 Adapter，不得互相顶替或合并成一个 `continuity` 布尔值：

- `windowed_long_video` 只在**同一个 Job 内**工作；它不能把上一 Job 的 latent/音频带进下一 Job。
- `tela_extend` 与 `addguide_chain` 是**跨 Job 媒体桥接**：前者由 Tela CLI 原生 `--extend`
  重新编码媒体，后者把前段视频送入 ComfyUI 条件链；二者都不等于上表的
  `native_av_latent_continuation`。音频仍需各自绑定并按实际交付边界核对。
- 普通短片段上限只说明 `single_pass` 执行可行性，**不是按秒数机械拆镜头的艺术规则**，也不提供单窗长视频。导演先决定镜头是否必须不中断，再按 Provider 能力选择同一 Job 窗口化、跨 Job Extend/AddGuide，或用真正的 Shot/剪辑切点表达。
- `tools/continuity_capability.py` 继续负责上表五项能力的探测与真实接线证据，并用 `compute_execution_mechanisms()` 单独输出 `single_pass` / `windowed_long_video` / `tela_extend` / `addguide_chain` 四种执行机制事实（含真实 `MiniMaxH3AddGuide` 接线证据、ComfyUI 自动注入内置窗口节点证据与 Tela CLI 限制），不把 `window_latent_carry` 的可用性误报成跨 Job 连续性。
- `tools/generation_strategy.py::compile_generation_intents()` 读取导演连续性意图与上述真实能力事实，生成 `generation-compilation/v1` 候选：`single_pass`、`windowed_long_video`、`tela_extend`、`addguide_chain`；自动计算窗口/Extend/AddGuide 参数，不可用时写明原因。ComfyUI 单 Job 超过 15 秒时推荐 `windowed_long_video`，整段只写一份完整提示词（`prompt_blocks=1`）。可通过 `python scripts/h3av.py capability compile-plan --project P` 查看，AI 不需要手填 Tela 底层帧参数。

**DICI 的接缝**：`tools/capability_engine.py` 解析 `video.condition.*` / `video.h3.i2va|l2va|fl2va` 时读取本表的 `available/allowed` 事实（工程 `project.json.continuity_capabilities`；引擎缺失时回退 `task/build-config.json.engine`）。同一张硬首帧请求，ComfyUI 默认工作流返回 `engine_capability_unavailable:image_keyframe` → `blocked`，Tela 返回可用；没有引擎事实或连续性事实时返回 `unknown`（`engine_unverified` / `engine_capability_unverified`），不做引擎中立的乐观判断。DICI 不重算接线。

自己算一遍：

```powershell
python tools/continuity_capability.py --engine comfyui --workflow templates/dance-default-workflow/工作流-ui.json
python tools/continuity_capability.py --engine tela --workflow templates/tela/tela-video-ref2va.json
python tools/continuity_capability.py --project <工程目录>     # 读 project.json 里的连续性请求
```

---

## 2. 参数：四层覆盖的账本

`build-config.json` 里的 `parameters` 是参数账本（`parameter-ledger/v1`）。优先级：

```
Run 覆盖  >  Job 覆盖  >  Target 覆盖  >  项目默认  >  引擎默认
```

| 层 | 写在哪儿 | 典型用途 |
|---|---|---|
| 项目默认 | `parameters.project` | 全片默认 checkpoint / LoRA / 采样配方 |
| Target 覆盖 | `parameters.targets.<engine>` | ComfyUI 与 Tela 各自的模型、工作流与专属参数 |
| Job 覆盖 | `parameters.jobs.<段 id>` | S09 换另一套 LoRA、S12 换模型、S15 换采样参数 |
| Run 覆盖 | `parameters.runs.<run id>` | 本次试片改 Seed / CFG |
| 引擎默认 | 从真实工作流 / 模板读出 | 模板里已经写好的现成值 |

### 2.1 模型与 LoRA 是对象

不是一个文件名文本框：

```json
{
  "parameters": {
    "schema_version": "parameter-ledger/v1",
    "project": {
      "model": {
        "checkpoint": "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors",
        "quant": "dit=int8,vae-video-dec=int8"
      },
      "loras": [
        {"file": "pika_h3_flex_ref2va_v1_bf16.safetensors", "strength": 1.0, "mode": "branch"}
      ]
    }
  }
}
```

- LoRA 模式合法值只有 `fold` / `branch` / `ref`；Tela 的 `lora` 槽是
  `file:strength:mode` 列表，账本负责拼好；显式写 `"loras": []` 表示**清除预置 LoRA**
  （写 `none`），不会因为「选了新的」就以为「原来的已经没了」。
- 预量化权重（INT8 / INT4 / NVFP4 等）上的 LoRA 必须带 `branch` 或 `ref`
  （`skills/python-script-generator/references/tela-engine.md` §9）；`lcm` 采样必须配 LoRA。
  这两条在构建期就会拦下。

### 2.2 映射必须落在真实工作流上

参数要么在 `definitions` 里写明 `mapping`（节点号 + 字段），要么由引擎规则给出映射
（Tela 单节点模板的槽位是确定的）。构建期逐条核对：节点不存在、字段不存在 → **构建失败**。
这正是为了防止「参数写了但根本没生效」这种隐藏设置。

段级（Job 层）参数落到**该段自己的工作流副本**，互不影响：S09 换 LoRA 不会把 S08 的
模型也换掉。Runner 提交前会把 `project.json` 里该段的 `parameters` 写进它的工作流副本，
映射对不上就报错。

### 2.3 实际生效参数快照

构建期解析完四层覆盖后写出 `parameter-snapshot.json`：每个参数的值、来源层、引擎映射、
兼容性问题与整份生效参数的 sha256；`project.json` 里另存一份摘要
（`parameter_snapshot`）。界面上的「本次生成实际生效参数」页直接读它，不用反推。

```powershell
python tools/parameter_ledger.py --config task/build-config.json --engine tela --job S09
python tools/parameter_ledger.py --config task/build-config.json --engine tela --json
```

---

## 3. Run：改配置不覆盖历史

- Run 标识 = `引擎-配置指纹`（`project.json` 全量 + 参数账本快照）。同一份配置重复跑是
  同一个 Run（可续跑）；改任何一处参数就是新 Run。
- 每次 Run 的产物在 `runs/<run_id>/`（段产物与合并产物各一份；同盘时是硬链接，不占第二份空间）。
- **改了有效配置不再跳过旧视频**：段指纹变了就重新生成，旧产物**归档**到它自己那个 Run
  的目录，不删除、也不覆盖。不再要求用户手动删旧视频。
- CF 与 Tela 的 Run 标识带引擎前缀，两边的产物各归各的目录。

---

## 4. 与既有合同的关系

| 文件 | 管什么 | 与本文件的关系 |
|---|---|---|
| `references/generation-continuity-policy.md` | 导演怎么设计接缝（普通连续性 vs AddGuide） | 本文件管「引擎到底能不能做到」；两者互补 |
| `references/segment-continuity-and-handoff.md` | 段级交接语义（设计声明与真实媒体绑定分开） | 交接语义与能力事实分开 |
| `skills/python-script-generator/references/tela-engine.md` | Tela 通道、预检清单、LoRA 模式规则 | 参数账本引用它的 §9 规则，不另立一套 |
| `skills/python-script-generator/references/engine-upgrade-runbook.md` | 引擎升级后的复核步骤 | 升级后要重算本文件的能力事实 |
