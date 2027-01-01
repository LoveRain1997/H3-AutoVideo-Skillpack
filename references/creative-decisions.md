# 旧工程兼容：执行机制对账（Creative Decisions，legacy）

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../REVIEW_POLICY.md)。

`task/creative_decisions.json` 是 **旧架构 legacy 兼容文件**：新工程不再创建、不要求填写，门禁校验器也不会在母稿或短剧计划已存在时把它当作现行权威。只有在旧工程（缺 `task/director-manuscript.md` 的舞蹈工程，或缺 `task/drama/drama-plan.json` 的短剧工程）已保留该文件时，才读取其中需要跨文件核验的两类执行声明：`boundaries`（独立生成单元之间的视觉继承引用）与 `workflow_capability`（引擎能力位与真实节点/槽位证据）。它不是设计母稿、不是必填问卷，也不授予生成权限：缺文件、缺其中任一段或缺 `reason` 都不阻断。

## 1. 决定写回母稿，不维护第二份设计账本

- **采用的决定写回现有母稿/正式执行文件**：镜头与剪辑设计在 `task/storyboard.json` 或 `task/drama/drama-plan.json`；参考绑定在 `task/reference-map.json` 与 Job `runtime_refs`；创作型/未知 LoRA 的授权与强度只在 `task/lora_decision.json`（由 `tools/add_lora.py` 唯一正式读取、`capability_decision.py` 核对哈希）；Provider 默认加速/兼容 LoRA 随模型 Profile 配置，不写 `lora_decision.json`，在能力决策中自动 `retain` 并由 CLI 校验；一镜到底/长镜头的生成窗口策略写在 `task/build-config.json` `scenes[].render_strategy`（及编译后的 Job）。「采用 / 不采用 / 不适用」三态中，不采用与不适用的方法不落盘、不写理由。
- **不同记录各管一件事，互不复制**：

  | 名称 | 是什么 | 落盘与真实消费者 |
  |---|---|---|
  | 设计母稿与执行合同（`task/director-manuscript.md` / `storyboard.json` / `drama-plan.json` / `reference-map.json` / `lora_decision.json`；legacy `art-direction.json` / `dance-composition.json` 仅兼容） | 创作决定与正式执行参数的唯一权威 | 落盘；导演、编译器、构建、runner 直接读取 |
  | `task.director_decisions`（CLI 输出里的 `director_decisions` 视图） | 三态聚焦提示（采用/不采用/不适用/未决）的运行时投影 | **不落盘为独立文件**：由 `tools/project_cli.py::_director_decision_focus` 即时计算，设计阶段用 `task advance --details` 或 `task next P --section capabilities` 查看，用来提醒导演思考维度，不是第二决策账本 |
  | `task/common/decisions.jsonl` | 重大方向取舍的追加日志（一条取舍一行） | 落盘但按需写；消费者只有 `director_intent._decision_summary`（给导演回放最近取舍）、`contract_service.py`（`has_major_tradeoff`）与 `check_deliverables.py`（`has_decisions`）；不存参数、不驱动编译，不逐项记录未采用技法 |
  | `task/creative_decisions.json`（本文件，legacy） | 旧工程兼容的执行机制对账声明 | 仅旧工程已存在时兼容读取；新工程不创建；且仅下方 §2 列出的代码消费者读取 |

**明确删除的镜像/影子字段**：Schema 与 `final_format.decisions_checks` 已不再声明或检查 `reference_frames`、`visual_effects`、`lora`、`summary`、`project`、`policy`，也不再读取未在 Schema 声明、且与本文「窗口策略写 build-config」相矛盾的 `hard_requirement`/`render_strategy` 影子键（原 `_one_take_checks` 自校验逻辑已删除；长镜头与一镜到底是否成立由母稿切点、`render_strategy` 编译产物、引擎上限 `engine_limits` 与 `references/generation-continuity-policy.md` 共同决定）。原 `reference_frames` 的职责归 `reference-map.json` 与 `boundaries[].transition.continuity_reference`，原 `visual_effects` 的职责归 Scene `vfx_events`/Shot 设计字段，原 `lora` 的职责归 `task/lora_decision.json`——**同一件事只写一处**。

## 2. 保留字段 → 真实代码消费者（字段级审计结果）

| 本文件字段 | 实际读取代码 | 对账作用 |
|---|---|---|
| `boundaries[].from` / `to`（段或 Job 编号）与 `transition.type`、`transition.camera_relation`、`transition.continuity_reference` | `tools/entry_preparation.py` `seam_requirement()` / `reference_errors()` | 判定接缝需要状态承接的级别与来源；核对声明的视觉继承引用与实际绑定的 `runtime_refs` / `addguide` 是否一致 |
| 同上 `boundaries` 行的 `transition`、`addguide` 子对象 | `tools/entry_preparation.py` `seam_requirement()` / `reference_errors()`（仅旧工程） | 旧舞蹈工程在缺母稿时投影相邻接缝的转场与引导参考信息；母稿存在时边界艺术意图只写在 `director-manuscript.md`，本文件不参与 |
| `boundaries[].transition.decision`、`boundaries[].addguide.decision` | `tools/final_format.py` `decisions_checks()` | 校验 `decision` 取值属于四个合法枚举，报 `E_DECISIONS_VALUE`（只核文件内显式写出的值） |
| `boundaries[]` 行顶层 `execution_status`（可选） | `tools/final_format.py` `decisions_checks()` | 已写出时校验属于 `APPLIED` / `SKIPPED` / `DEFERRED`，报 `E_DECISION_EXECUTION_STATUS`；不写仅给非阻断 NOTE `N_DECISION_STATUS_ABSENT` |
| `workflow_capability[].feature` / `available` / `evidence` | `tools/final_format.py` `decisions_checks()` + `_capability_evidence_errors()` | 对照 `templates/tela/profiles.json` 的 `upstream.supported` 能力位与证据指向的真实工作流/模板文件（sha256、节点 `mode`/`class_type` 或 Tela 槽位、`reachable`、引擎一致性）核验，失败报 `E_DECISIONS_CAPABILITY`；未登记 `feature` 只给非阻断 NOTE `N_FEATURE_UNREGISTERED` |

以下字段、命令与消费者说明仅适用于旧工程已有的 `task/creative_decisions.json` 兼容读取；新工程不创建该文件，转场/参考/能力决策落母稿、`storyboard.json`、`reference-map.json`、`lora_decision.json` 与构建/能力配置。`boundaries` 与 `workflow_capability` 的内部字段名及取值枚举以 `schemas/creative-decisions.schema.json` 为机器结构权威，本文件只解释旧工程兼容语义。

### 接缝声明要点（`boundaries[]`）

- 只记**两个独立生成的视频/Job 之间**怎么接；同一镜头内部的切镜是导演母稿里的剪辑设计，执行字段写 `storyboard.json` 的镜头起止、生成单元与 `transition_kind`，不写进这里。
- `transition.type`：`normal_reference`（默认，用上一段前部普通软参考图，不取尾帧强锁姿态）、`addguide`（ComfyUI 真实接通 `MiniMaxH3AddGuide` 引导链时才用；Tela 没有 AddGuide，写 `unsupported`）、`hard_cut` / `camera_reset` / `occlusion`（换观察方式不等于世界状态自动断开）、`none`。
- `continuity_reference` 是对执行器说的实话，写了就必须在构建输入里真有对应绑定：
  - `previous_early_frames` → `to` 段/Job 的 `runtime_refs` 中确有来自 `from` 段的参考项，否则 `entry_preparation.reference_errors` 报错；
  - `workflow_guide_video` → 本段真实接通 `addguide` 且 `video_ref` 指向 `from` 段；
  - `visual_consistency_ref` → 静态一致性参考图；`none`（全部取 `none`）→ 明确表示该接缝不继承前段画面。硬切、局部特写开场、视线引导、动作匹配、前景遮挡、甩镜、声音桥或 `camera_relation=reset` 都属于标准影视转场；`hard_cut` 本身不代表必须继承上一段身体状态，也不能用来要求独立 H3 精确复制衣摆/发丝/重心。只有真实一镜到底无缝才绑定前段媒体；软参考只作外观辅助。细节准则见 `references/generation-continuity-policy.md` §0。

### 能力位证据要求（`workflow_capability[]`）

`available: true` 必须附结构化 `evidence`（字符串 `evidence` 只作遗留说明，不作 `guide_video`/`addguide` 可用证据）：

- ComfyUI：`engine: "comfyui"`、`workflow`（相对路径）、`sha256`、`node_id`、`class_type`、`active: true`、`reachable: true`、`consumer_path`（实际消费连线）。
- Tela：`engine: "tela"`、`template`、`sha256`、`slot`、`version`、`active: true`、`reachable: true`。

机器会打开证据文件核对节点是否被禁用（`mode=4`）、槽位是否存在、文件 sha256 是否一致、证据引擎是否与工程引擎一致。能力不可用就写 `available: false`，不把「分析说支持」当作已接通。

## 3. 相邻机制指引：长镜头与窗口策略写在 `build-config.json`，不写进本文件

一镜到底和长镜头属于整片摄影与生成窗口设计，权威说明见 `references/generation-continuity-policy.md` §3–§5 与 `core/quality/whole-work-first.md`。按引擎选用执行机制，不把策略复制到 `creative_decisions.json`：

| 引擎 | 单段执行上限 | 同一不中断镜头跨窗口/跨 Job 时怎么写 |
|---|---|---|
| ComfyUI `single_pass` | 15 秒 | 普通短片段单次生成；超过 15 秒的同 Job 不中断长镜头优先同 Job `windowed_long_video`（`MiniMaxH3ContextWindows`）；确需跨 Job 才走 `addguide_chain`（前段真实视频尾部+加噪进引导链），并核对工作流真实接通；两者同段互斥 |
| ComfyUI `windowed_long_video` | 单 Job 工程上限 600 秒（默认窗口 124 帧 / 重叠 39 帧，按 `17j+5` 网格） | 同一 Job 内写 `render_strategy=windowed_long_video`，构建期由 `cf_window_plan.py` 计算 `window_plan`；AI 只写一份完整单 Shot 的带时间码提示词（`prompt_blocks=1`）；Runner 自动把 `MiniMaxH3ContextWindows` 注入 `BasicGuider.model` 前，旧版缺少可选字段时按 live `object_info` 降级；窗口边界不是剪辑点 |
| Tela `single_pass` | 普通单窗内片段（常规参考 ≤124 帧；651 帧仅为引擎单次采样边界） | 单窗内的独立镜头用 `single_pass`；预先完整规划的连续长镜头用同 Job `windowed_long_video`（生成过程内窗口连续）；需要看前段实际出片再设计后段的分阶段迭代（无导演切镜）用 `tela_extend`（`extend_from` + `render_strategy=single_pass` 媒体桥接，或 `latent_extend: true` 视频潜空间直传，见 `video.latent_extend`） |
| Tela `windowed_long_video` | 单 Job 可任意长；当前策略上限 600 秒 | 同一 Job 内写 `render_strategy=windowed_long_video`，构建期按 `17j+5` 网格分窗；AI 写一份完整单 Shot 的带时间码提示词，构建期自动编译为每窗局部提示词（preamble 共享、重叠区承接、advance 区推进，` || ` 块数由实际窗口计算）；只走 `cli` 通道，`rope=global` |

单窗时长上限只用于确认执行可行性，不按秒数机械决定是否拆镜头；约 5 秒只是质量/资源实验参考，不是固定分段规则。窗口策略写 `task/build-config.json` 的 `scenes[].render_strategy`（或对应 Job 字段），由构建与编译器派生帧数与窗口数，AI 不手算帧数。

## 4. 最小合法示例与机器检查

最小对账示例（只有实际存在的接缝或能力位声明才写；只写 `schema_version` 与 `mode` 也合法）：

```json
{
  "schema_version": 1,
  "mode": "dance",
  "boundaries": [
    {
      "from": "S01", "to": "S02",
      "transition": {
        "decision": "use",
        "type": "normal_reference",
        "camera_relation": "new_angle",
        "continuity_reference": ["previous_early_frames"]
      },
      "addguide": { "decision": "not_use" }
    }
  ]
}
```

命令（在仓库根执行，`<ROOT>` 为工程目录）：

```powershell
python tools/final_format.py <ROOT> --decisions <ROOT>/task/creative_decisions.json --project <ROOT>
```

| 报告代码 | 含义与阻断性 |
|---|---|
| `E_DECISIONS_UNREADABLE` / `E_DECISIONS_SHAPE` | 文件无法解析或顶层不是对象（阻断） |
| `E_DECISIONS_VALUE` | 显式写出的 `decision` 不在 `use` / `not_use` / `unsupported` / `needs_user_confirmation` 中（阻断） |
| `E_DECISION_EXECUTION_STATUS` | 显式写出的 `execution_status` 不在 `APPLIED` / `SKIPPED` / `DEFERRED` 中（阻断） |
| `E_DECISIONS_CAPABILITY` | 声明某能力可用，但引擎基线能力位不支持或结构化证据与真实工作流/模板不符（阻断） |
| `N_FEATURE_UNREGISTERED` / `N_DECISION_STATUS_ABSENT` | 自由扩展 feature 或缺可选 `execution_status`（NOTE，不阻断、不要求为消提示凑字段） |

已移除：八段齐全 `E_DECISIONS_MISSING`、理由长度 `E_DECISIONS_REASON`、`summary` 计数 `E_DECISIONS_SUMMARY`，以及零下游消费者的 `reference_frames`/`visual_effects`/`lora` 枚举自校验循环和读取 Schema 外影子键的 `_one_take_checks`。

## 5. 流程位置与反模式

```
整片与镜头设计（决定写回母稿、reference-map、lora_decision 与 build-config）
  → 合同检查 → 写提示词 → 按需审核 → 构建与交付
       └─（可选）若存在 task/creative_decisions.json，检查器只核对其显式声明的接缝引用与能力位证据
```

- 写 `previous_early_frames` / `workflow_guide_video` 前，确认 `runtime_refs` / `addguide` 真有对应源段绑定；否则由 `entry_preparation` 如实报错，回设计或绑定修正。
- 把 `creative_decisions.json` 当每段必填问卷、为填满它而堆 `not_use` 条目——它本就是可选对账文件，不写就是默认不声明，不需要凑表。
- 把 `reference-map.json` 的参考槽、Scene `vfx_events` 或 `task/lora_decision.json` 的强度/候选复制一份进本文件造成两处不一致——这些权威永远在各自文件里。
- 把 `normal_reference` 的前部普通参考写成「完整身体尾帧续接」，或拿 AddGuide 掩盖机位与调度设计缺失。
