# Tela 能力位登记（tela-capability-units/v1）

## 1. 为什么要有能力位

`profiles.json` 原来用 `capabilities: {image, video, audio}` 三个粗布尔描述一份权重。这三个布尔回答不了真实问题：一份权重能出静态图，不等于它能吃图片参考；能跑 Ref2VA，不等于它能跑首尾帧。

所以能力被拆成 17 个位（0.6.1 新增 `video.latent_extend` 与 `video.ref_scoping`，均为 `unverified`：上游支持但 Runner 链路未接），每个位独立登记、独立验证。登记表在 `templates/tela/profiles.json` 的 `capability_units` 段，解析入口是 `tools/tela_env.py resolve --task <id>`。

## 2. 六项登记

一个能力位要能被自动选用，必须同时给出六项；缺任一项就只能是 `unverified`，不得被任何解析选中。

| 项 | 字段 | 缺了会怎样 |
|---|---|---|
| 适用模式 | `task_mode` | 无法按任务定位能力 |
| 权重 + 量化（成对） | `weight.checkpoint` / `weight.quant` | 只写一半等于不知道请求什么量化 |
| 硬件前提 | `hardware.requires_cc` / `min_vram_gb` | 无法判断本机能否跑 |
| 输入槽 | `input_slots` | 不知道需要几个图/视频/音频槽 |
| 冲突条件 | `conflicts` | 空数组合法（已确认无冲突）；字段缺失不合法 |
| 消费它的执行阶段 | `consumed_by` | 注册了没人用，就是死配置 |

`conflicts` 允许为空数组，因为它表示「已经确认过没有冲突」。一个从来不填的字段和一个确认过为空的字段，意义完全不同。

## 3. status 只认证据

| 值 | 含义 |
|---|---|
| `unverified` | 未验证，或链路未接通。默认值 |
| `verified` | 六项齐全且有真跑记录（`evidence` 非空） |
| `degraded` | 可跑，但有已知限制 |
| `unavailable` | 当前运行时不可用 |

只有 `verified` 允许被自动选用。登记不等于验证过；槽位存在不等于业务可用。

## 4. 解析的四种结论

```bash
python tools/tela_env.py resolve --task video.ref2va --json
```

| `next_action` | 触发条件 | 含义 |
|---|---|---|
| `UNAVAILABLE_ON_BASELINE` | `upstream.supported` 为 false | 当前基线没有入口，补登记不会让它可用 |
| `FIX_CAPABILITY_REGISTRATION` | 六项缺任意一项 | 先补登记，不是去装权重 |
| `VERIFY_CAPABILITY` | 六项齐，但 status 不是 verified | 缺证据，不是缺代码 |
| `RESOLVE_DEPENDENCIES` | 已验证，但本机缺模板或权重 | 按需下载，不自动拉取 |
| `READY` | 全部就位 | 可以交给执行层 |

这五种必须分开报。把它们合并成一句 `ok: false`，人就分不清该去改登记、补证据、装文件，还是这条能力在当前基线上根本不存在。`UNAVAILABLE_ON_BASELINE` 排在最前：它一旦成立，后面四项再怎么补都没用。

退出码：`READY=0`，其余拒绝=1，能力位不存在=2。

## 5. 当前登记状态（P1/P2 模板落地 + 图片链路真跑后）

status 分布：`verified` 1（`image.t2i`）、`degraded` 1（`video.fl2va`）、其余 `unverified`。卡点已从「模板未建」变成「消费者未接」或「未真跑」。这张表是当前事实，不是 P0-1 时的快照：

| 能力位 | 模板 | 消费者 | 还缺什么 |
|---|---|---|---|
| `video.ref2va` | `tela-video-ref2va.json` | `build.py` 按 `task_mode`/`generation_strategy.mode`（默认 ref2va）出模板 → `run_all.py` | 真跑记录（drama 单集已跑，登记仍按「无证据不升级」保守留 unverified） |
| `audio.generate` / `audio.reference` | 随 ref2va | `run_all.py` | 真跑记录 |
| `image.t2i` | `image/h3-image-t2i.json` | `build.py` 按 `image_map` 有无参考槽选模板 → `run_all.py --only-assets`（cli：`tela render --frames 1`；serve：`/v1/images/generations`） | **无**（已真跑，status=verified） |
| `image.i2i` | `image/h3-image-i2i.json` | 同上（`image_map` 有 `image_input` 时选它，serve 走 `/v1/images/edits`） | 一份带参考图的真实工程 |
| `video.i2va` / `l2va` / `fl2va` | `tela-video-i2va.json` 等三个 | `build.py` 按 `generation_strategy.mode` 出对应模板 → `run_all.py` 把 `first_frame`/`last_frame` 映射到 `--first-frame`/`--last-frame` | 官方 0.6.1 配方的真机出片记录（权重与 LoRA 已在本机落盘） |
| `video.multi_audio` / `video.upscale` / `image.upscale` / `video.control_guides` | 无 | 无 | 0.5.4 基线无入口，补登记也不会可用 |
| `video.multi_ref` / `audio.*` 外的其余位 | 见 `profiles.json` | — | 按上表逐位判断 |

三点必须分清：

- `image.t2i` 走的是 **H3-Image 主干**（`minimax_h3_image_pruned_bf16` + `MiniMaxH3ImageVAE`），与 `tela-image.json` 不是一回事。后者是 Ref2VA 主干加 `frames: 1` 的借道产物，用它跑出来的图片不能当作 H3-Image 能力的验证；`build.py` 已不再引用它。
- 图片链路的两条实测：serve 通道 3.7 s / 0.38 MP（矩阵 A）；cli 通道 1.00 MP / 66.0 s、产物 1,016,541 B PNG（2026-12-11，`--only-assets`）。两条都**不挂 LoRA**，因为图片主干自带蒸馏——视频那条「6 步 lcm 必须配蒸馏 LoRA」的纪律只对视频主干成立。
- `video.fl2va` 已从 `unverified` 升为 `degraded`：**0.5.4 基线**实测首尾帧单独可用（73 帧两轮出片），但当时与 `--ref` 图片/视频/pins 同用被 CLI 拒绝（`cannot be combined with --ref images or video`）。**2026-12-31 对 0.6.1 的核对**：本机 `tela 0.6.1 (abi v5)` 的 `render --help` 已包含 `--first-frame/--last-frame` 与 `--ref`、`--refmod`、`--pins` 等参数；Tela 官方 Skill 0.6.0 `tasks/minimax-h3/i2v.md` 写明首尾帧可与非冲突 `--ref` 图片/视频、`--refmod`、`--remake`、不冲突的 `--pins` 组合。模板已按官方 0.6.1 i2v 配方改为官方 FL2VA INT8 权重 + LightX2V 8-step 768p LoRA（euler / shift 6:3 / 9 点 knots），并带 `ref_image_0..7`、`pins`、`keyframe_until` 槽；两份权重已在本机落盘并经 `tela doctor` 识别。旧“互相排斥”只保留为 **0.5.4 历史实测事实**，不再是 0.6.1 的普遍硬约束；组合效果仍缺 0.6.1 真跑证据，因此登记保持 `degraded` 而不是 `verified`。

## 6. 与工程级 capability-registry 的关系

工程内的 `task/common/capability-registry.json`（`capability-registry/v1`）记录的是**某个工程实际用过什么**，由交付合同消费；本文这份登记记录的是**这台机器理论上支持什么**，由解析层消费。

两者不是同一张表，不能互相替代，也不需要同步：前者是证据，后者是能力声明。

## 7. 统一入口

入口收在 `scripts/h3av.py`，不需要记第二条路径：

```bash
python scripts/h3av.py tela capabilities            # 列出全部能力位与下一步
python scripts/h3av.py tela resolve --task video.ref2va --json
python scripts/h3av.py tela doctor                  # 只读扫描目录与格式
python scripts/h3av.py tela setup plan              # 缺什么、官方下载命令（不执行）
python scripts/h3av.py tela smoke --project <工程>   # 静态审计，绝不真跑
```

`tela smoke` 不会传 `--run`；`setup plan` 只打印命令，不下载。这两条是硬约束，不是默认值。

## 8. 0.5.4 上游事实（历史核对基线，不代表 0.6.1）

以下结论来自 `tela 0.5.4 (abi v4)` 的 `render --help`，不是从 0.5.19+ 源码推断的。0.6.1 的完整参数与能力语义以 Tela 官方 Skill（`D:\Users\Administrator\StudioProjects\tela\skills\tela`，0.6.0 文档）和本机 `tela render --help` 为准；本仓库 `tools/compat.py` 的验证基线已改为 `0.6.1`，2026-12-31 官方 FL2VA INT8 权重与 LightX2V 8-step LoRA 已落盘并经 `tela doctor` 识别；0.6.1 仍未做 GPU 真跑，不能把 0.5.4 或旧文档的结论冒充 0.6.1 实测。

| 能力 | 0.5.4 | 依据 |
|---|---|---|
| `image.t2i` / `image.i2i` / `image.multi_ref` | 有 | `--image-vae auto\|off\|<path>`、`--frames <n>`、可重复 `--ref` |
| `video.ref2va` / `i2va` / `l2va` | 有 | 可重复 `--ref`、`--first-frame`、`--last-frame` |
| `video.fl2va` | 有，但只能单独用（0.5.4 历史） | 实测：首尾帧两轮出片；0.5.4 上与非首尾帧 `--ref`/pins 组合被 CLI 拒绝；0.6.1 官方 i2v.md 已放开组合，本包模板/预检已跟上但未真跑 |
| `video.shots` | 有 | `--shots <@storyboard.json>` |
| `image.inpaint` | 有 | `--mask <path>[:invert\|:grow\|:feather]`、`--denoise` |
| `audio.generate` / `audio.reference` | 有 | `--audio forced\|generate\|none\|<path>`（单值） |
| `video.multi_audio` | **没有** | `--audio` 只接受单值 |
| `video.upscale` / `image.upscale` | 0.5.4 没有；0.5.19+ 有 | `--upscaler RelayVSR\|SeedVR2\|SeedVR2-7B`；本包 `tools/tela_upscale.py` 已接通，默认 dry-run |
| `video.control_guides` | **没有** | 无 `--guides`；`--refmod` 是概念参考，语义不同 |

登记里每一格的 `upstream.supported` 就是按这张表写的。**上游支持不等于本仓库可用**：还要有模板、有消费者、有真跑记录，三者缺一仍然是 `unverified`。

## 9. 三种帧条件模式（P2）

`first_frame` / `last_frame` 本来就是 `TELA_JSON_FIELDS` 里的一等请求字段，缺的只是模板槽。所以按模式拆了三个模板，各自放自己的帧槽，0.6.1 起再统一带 `ref_image_0..7` 与 `pins`：

| 模式 | 模板 | 帧槽 |
|---|---|---|
| I2VA | `tela-video-i2va.json` | `first_frame` |
| L2VA | `tela-video-l2va.json` | `last_frame` |
| FL2VA | `tela-video-fl2va.json` | `first_frame` + `last_frame` |

三条早期（P2）刻意留空的位置在 0.6.1 改造后已经填上，保留这段是为了说明它们当初为什么留空、现在依据什么改：

1. **`ref_image_0..7` 槽。** 0.6.1 起首尾帧可与 `--ref` 图片/视频及 `--refmod` 组合；模板提供参考槽，pins 帧号与首帧(0)/末帧(frames-1)碰撞由 runner 预检拦截。
2. **`lora` 写官方 8-step 配方。** 官方 FL2VA 权重 `minimax_h3_fl2va_pruned_int8_convrot.safetensors` + LightX2V 8-step 768p LoRA `:1.0:fold`（`lightx2v/Minimax-h3-Turbo`），`sampler=euler`、`steps=8`、`cfg=1.0`、`shift=6/3`、官方 9 点 `knots`。慢速高平滑档为同一权重 `--lora none --sampler euler --steps 25 --shift 6/3`。首尾帧族不受「lcm 采样必须配 LoRA」规则约束。
3. **`sampler` / 帧数 73（17×4+5）/ 宽高 832×480。** 帧数与宽高是网格与分辨率约束；采样器按官方配方改为 `euler`，不再是 6 步 lcm 时代的 `lcm`。

模板就位之外，分流已接通：`build.py` 按 `generation_strategy.mode`（或 Job 的 `h3_mode`）产出对应模板，`run_all.py` 把 `first_frame`/`last_frame` 映射到 `--first-frame`/`--last-frame`；`_tela_native_pins` 对四个视频模式都会把 `native_keyframe` 的 `time_position` 编译成 `pins`（硬首/尾帧不占 Picture 槽、不写进 pins 串），构建期也不再拦截“原生开场首帧 + 其他参考图”。三位仍是 `unverified`（`video.fl2va` 为 `degraded`），卡的不是代码路径或权重，而是**没有 0.6.1 官方配方的真跑记录**。

## 10. 登记漂移自检

```bash
python scripts/h3av.py tela drift          # 人读
python scripts/h3av.py tela drift --json   # 机器读
```

它跑一次 `tela render --help`，把 `--flag` 抽出来，和每位登记的 `upstream.params` 对账，给四种结论：

| 结论 | 含义 |
|---|---|
| `ok` | 登记的参数在 help 里都在 |
| `drift` | 登记说基线支持，但参数没出现——升级后能力没了 |
| `contradiction` | 登记说基线不支持，却挂了参数——自相矛盾 |
| `absent` | 基线没有、登记也没挂参数——一致 |

另外列出**上游有、没人登记**的参数。0.5.4 下共 14 个，其中两个现在有了明确结论：

- `--refmod`：概念 / 风格参考，用来生成新的参考图，和"参考图槽"不是一件事
- `--concept`：概念输入

这两个不登记成第 16、17 位，而是写进 `profiles.json` 的 `excluded_capabilities`（**明确不开放**，不是漏登记）。理由分两层：

1. 加位会改动 15 位这个基准——测试断言、文档表、`resolve` 的 known_tasks 全部跟着动，属于单独拍板项。
2. 更要紧的是边界要求：RefMod 必须有独立资产登记（内容哈希 / 身份权限 / 生效范围），且不得被 `<Picture N>` 编号系统当成普通参考图。在这套登记建起来之前，开放它就是把"参考图错位"这种最难查的问题引进业务流程。

所以 `tela drift` 现在把这类参数单列成"明确不开放"，不再混进 `unregistered_params`：`excluded` 是决定，`unregistered` 是欠账，两者混在一起会让欠账看起来比实际少。

其余 12 个（`--pins`、`--keyframe-until`、`--ref-cache`、`--ref-mask`、`--ref-tokens`、`--ref-vlm-drop`、`--preview`、`--remake`、`--canvas`、`--dwd-adapter`、`--capture-hessians`、`--hessians`）是渲染调优与落盘开关，不是能力位。

**用法**：tela 升级后先跑 drift。它一旦报 `drift`，说明旧结论过期了，必须先改登记再谈能力可用。

## 11. 导演决策与能力位对齐

`task/creative_decisions.json` 的 `workflow_capability[]` 以前只靠人写，没有代码读它——声明 `addguide available: true` 也不会有人拦。现在接了这条线：

```powershell
python tools/final_format.py --decisions task/creative_decisions.json --project project.json
```

`addguide` 映射到能力位 `video.control_guides`，`guide_video` 映射到 `video.ref2va`，再拿本文件的 `upstream.supported` 对账。对不上就报 `E_DECISIONS_CAPABILITY`。

在 0.5.4 上的直接后果：**导演写“用 AddGuide”会被拦**，因为那个基线只有 `--refmod`，没有 `--guides`。AddGuide 是 ComfyUI 的 MiniMaxH3AddGuide 节点，不是 Tela 能力位。这不是 bug，是两条引擎的能力边界终于被写进了检查器。

没有对应能力位的 feature（`speed_ramp`、`particles`、`lora_slots`）只出 `N_FEATURE_UNREGISTERED` 提醒，按后期或自由实现处理，不阻断。



