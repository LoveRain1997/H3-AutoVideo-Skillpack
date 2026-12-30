# 导演创意决策层（Creative Decisions）

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../REVIEW_POLICY.md)。

> 这些能力按需采用。导演对「采用 / 不采用 / 不适用」三态作判断，但**采用的决定写回对应设计母稿，不采用或不适用的方法不需要写进 `creative_decisions.json`**。

`task/creative_decisions.json` 是一份**可选的执行机制对账文件**（位于 `task/creative_decisions.json`），只用来记录已经采用、且下游执行器需要跨文件对账的段间承接方式、参考用途、特效实现、LoRA 与 `workflow_capability` 证据。它不是必填问卷：缺文件、缺 `boundaries` / `reference_frames` / `visual_effects` / `lora` / `summary` 等字段或缺逐条 `reason`，都不会触发阻断。`tools/final_format.py` 在文件存在时只核对 `decision`/`execution_status` 枚举、`_one_take_checks` 以及 `workflow_capability` 声明与引擎能力位/真实节点证据是否一致；`entry_preparation.py` 消费其中的 `boundaries[].transition.continuity_reference` 核对参考绑定，`dance_direction` 消费 `boundaries` 辅助段间接缝上下文。

> 自然语言到导演决策的拆解先读 `references/user-intent-to-director.md`：动作连续、镜头不断、换机位、源视频参考、生成段续接是不同判断，不能把用户说的“连贯”直接记成 `addguide`。

## 1. 三个层次，不要混

| 层次 | 问题 | 产物 |
|---|---|---|
| 采用 / 不采用 / 不适用 | 当前作品需要这个方法吗（判断归导演，不需要为未采用项留字据） | 采用的决定直接写入 `task/art-direction.json` / `storyboard.json` / `drama-plan.json` / `build-config.json` 等现有母稿字段 |
| 按需执行与对账 | 已采用的跨 Job 机制或声明的能力位，下游绑定与引擎证据是否一致 | 工作流 / 参考图 / 提示词 / `task/lora_decision.json`，以及可选的 `task/creative_decisions.json` 对账条目 |

**本文件只管「生成交接」与「执行能力」，不替代另外两样设计：**

- **创意取舍**（这支作品要什么、不要什么、为什么）写在 `task/art-direction.json`。
- **镜头设计**（景别、机位、焦点、切点、为什么此刻看这个）写在 `task/storyboard.json` 的每个镜头里。一个生成段里的镜头切换是剪辑设计，不是这里的 `boundaries[]`；这里只记两个**独立生成的视频**之间怎么接。
- **执行能力**（工作流有没有 guide 槽、LoRA 能不能用）才登记在本文件的 `workflow_capability[]` / `lora[]`。

三者互相引用，不互相复制。

**没有任何一项是「每次必做」；不需要为了证明“想过”而写记录。** 未采用线稿、LoRA、AddGuide 或关键帧不会产生无意义阻断。

## 2. 五个决策族（外加段级长镜头 A2）

### A. 段间连续性（`boundaries[]`）

每个相邻段边界一条，`transition` 与 `addguide` 各一个决策。**只允许两档生成路线，外加硬切**：

- `normal_reference`（默认）：从上一段**前部**取最多 2 张画面，与人物图、场景图一起作为普通 `<Picture N>`——这些画面要写成 `to` 段的 `runtime_refs`（`capture.mode=start` / `seconds`）才真实进入输入；不取尾帧，不指定首帧/尾帧，不要求精确姿态、支撑、机位或构图连续。段间关系由 `handoff_in/out` 与 `edit_relation` 承担；需要承接上段落幅的身体状态时，另声明 `end` 帧并把 entry_preparation 写成 inherit_state（见 `entry-preparation.md`）。
- `addguide`（ComfyUI 例外）：只有导演明确设计“同一个不中断镜头”且总时长 >15 秒才使用；拆 Job 后把前一段视频送入真实接通的 `MiniMaxH3AddGuide` 引导链。工作流未接通就写 `unsupported`，不能伪称连续。**Tela 不用 AddGuide**：Tela 没有 `--guides`，同一 Job 内的长镜头走 `windowed_long_video`，见 A2。
- `hard_cut` / `camera_reset` / `occlusion`：明确换观察方式。`hard_cut` 是剪辑方式，不自动等于世界或表演状态断开；同动作跨硬切仍按导演设计判断承接。`camera_reset` / `occlusion` 同样不 exemption 状态承接。
- `none`：不做转场设计（通常配 `not_use`）。

`camera_relation` 说明机位是否延续。`continuity_reference` 写这个段界靠什么承接；写了就必须有对应绑定，否则 check 阻断：`previous_early_frames` → `to` 段声明 `runtime_refs` 且 `source_job` 为 `from`（并写明 authority/required）；`workflow_guide_video` → 本段接通 addguide + video_ref 指向该源段；`visual_consistency_ref` → 只靠静态一致性参考图；`none`。`hard_cut` 不是自动断开；只有导演显式 `continuity_reference: ["none"]`（或明确的跳时/换场叙事）才表示该段界不承接前段画面。其余边界决定都要求本段有真实状态输入：来自作品内前序单元的 runtime_refs（不必紧邻）、绑定且实际进入本段输入的正式状态资产（`state_key`）或目标状态关键帧，或 native frame / AddGuide / extend；`camera_relation` 取任何值（含 reset）都不免除承接，改 entry_preparation.method 也不会。需求级别与载体强度见仓库根 `references/generation-continuity-policy.md` §0。

**动作连续不等于摄影机连续。** 上一段右手在胸前、下一段右手也在胸前，可以是身体状态交接；下一段从右手特写开始、沿手臂重新揭示人物，是剪辑设计（写在 `storyboard.json` 的 `cut_reason_in`）。两者可以同时成立：动作接得住，同时换机位重新构图。段内切镜不记在这里。需要剪辑设计时写进 `storyboard.json`，不要写成“必须尾帧续接”。

### A2. 段级长镜头（`render_strategy`，不是段间路线）

段间连续性回答“两段怎么接”；段级长镜头回答“这一段本身要不要在一个 Job 内不中断地生成”。两者不能互相替代。

| 引擎 | 单段执行上限 | 同一不中断镜头跨窗口/跨 Job 时怎么写 |
|---|---|---|
| ComfyUI | 15 秒 | 拆相邻 Job；确需不中断才走 `addguide_chain`（前段真实视频尾部+加噪进引导链），并核对工作流真实接通 |
| Tela `single_pass` | 27.125 秒（651 帧/24fps） | 能力范围内可单窗；需要跨 Job 时用 `tela_extend`（`extend_from` + `single_pass`，前段媒体尾部重编码为后段前缀，不是 AV latent 延续） |
| Tela `windowed_long_video` | 单 Job 可任意长；当前策略上限 600 秒 | 同一 Job 内写 `render_strategy=windowed_long_video`，构建期按 `17j+5` 网格分窗；AI 写一份完整单 Shot 的带时间码提示词，构建期自动编译为每窗局部提示词（preamble 共享、重叠区承接、advance 区推进，` || ` 块数由实际窗口计算）；只走 `cli` 通道，`rope=global` |

单窗时长上限只用于确认执行可行性，不按秒数机械决定是否拆镜头；约 5 秒只是质量/资源实验参考，不是固定分段规则。`windowed_long_video` 写在 `task/build-config.json` 的 `scenes[].render_strategy`（以及编译后的 Job），不写进 `creative_decisions.json` 的 `boundaries[]`；它没有“上一段/下一段”的语义。Tela 上“一个 47 秒不中断的舞蹈镜头”可以由导演选择同一 Job 多窗口（不是 4 个 12 秒的段，也不是 4 段 AddGuide），也可以在确需跨 Job 时选择 Extend 并核对媒体续接。

### B. 参考帧与动作起点（`reference_frames[]`）

**每段的四种权威分开：人物身份与服装、场景与视觉世界、当前动作起点、镜头与构图。** 一张图锁了人物和世界，不等于它必须是每段的开场姿态；镜头与构图只属于导演设计，不从任何参考图继承。

普通连续性只记三种用途：

| purpose | 目的 | 保留什么 |
|---|---|---|
| `continuity_visual_reference` | 上一段前部画面提供空间/陈设/光线/颜色/人物位置 | 只保留这些视觉关系；**不继承机位、景别、构图、姿态、支撑与动量** |
| `visual_consistency` | 防止人物/服装/环境漂移 | 人物与世界的视觉特征 |
| `addguide_guide` | 工作流真实引导视频（`MiniMaxH3AddGuide`） | 由工作流与引导方式决定 |

`source` 取值：`previous_segment_early_frame` / `reference_map_image` / `workflow_guide_video` / `none`。

> 普通连续性最多取上一段前部 2 张，**不取尾帧**；不要写成“完整身体续接”或“精确姿态承接”。
> `addguide` 段不要再挂同一张尾帧图（引导视频已带）；AddGuide 没接通就不能声称连续续接，按独立生成设计，用镜头语言完成转场。

### C. 视觉效果（`visual_effects[]`）

项目级评估一次，用到时细化到段/镜：`effect`（motion_blur / speed_ramp / particles / light_bloom / depth_of_field / style_grade / transition_fx / other / none）、`implementation`（`workflow_native` / `post`）、`risk`（如 `face_detail_loss`）。工作流不支持的写 `decision=unsupported` + `capability_ref`，不许在提示词里用文字硬凑。

### D. LoRA 与工作流能力（`lora[]`、`workflow_capability[]`）

- `lora`：写**导演层判断**——这个镜头需要什么视觉效果、现有人物参考+基础模型够不够、某个 LoRA 会不会破坏脸/服装/环境/动作。`use` 必须 `user_confirmed=true`，并指到 `candidate` 或 `lora_decision_ref`；真正的强度与写入仍由 `LORA_DECISION.md` 的 `task/lora_decision.json` + `tools/add_lora.py` 执行。
- `workflow_capability`：AddGuide / 引导视频 / 变速 / 粒子 / LoRA 槽位是否真的可用。`available=true` 必须带结构化 `evidence`，按引擎二选一：CF 写 `engine/workflow/sha256/node_id/class_type/active/reachable/consumer_path`；Tela 写 `engine/template/sha256/slot/version/active/reachable`。字符串证据只保留给未登记 feature 的说明，`guide_video` / `addguide` 声明可用时会被拒绝。机器会打开证据指向的工作流/模板核对：节点 `mode=4`、槽位不存在、sha 不符、或证据引擎与工程引擎不一致，都判失败。不可用就记 `available=false`，不要假设。

### E. 最终取舍

每条记录只允许四个结果：

`use` · `not_use` · `unsupported` · `needs_user_confirmation`

`not_use` 与 `use` 一样必须写 `reason`；`needs_user_confirmation` 在用户回答前不得继续编译 final 提示词。

## 3. 记录格式

```json
{
  "schema_version": 1,
  "mode": "dance",
  "project": "银饰仙姬·月下废墟",
  "policy": { "mandatory_consideration": true },
  "boundaries": [
    {
      "from": "S01", "to": "S02",
      "transition": {
        "decision": "use",
        "type": "normal_reference",
        "reason": "上一段换观察侧；S02 用 runtime_refs 取 S01 前部两张做空间和陈设参考，不接尾帧",
        "camera_relation": "new_angle",
        "continuity_reference": ["previous_early_frames"]
      },
      "addguide": {
        "decision": "not_use",
        "reason": "不是同一个不中断镜头，独立生成更干净"
      }
    }
  ],
  "reference_frames": [
    {
      "segment": "S02", "purpose": "continuity_visual_reference",
      "source": "previous_segment_early_frame", "decision": "use",
      "reason": "只继承空间、陈设、光线和人物位置；机位、景别、姿态重新设计"
    }
  ],
  "visual_effects": [
    {
      "segment": "S02", "shot": "SH03",
      "effect": "motion_blur", "decision": "use",
      "reason": "强化高速转体的方向感",
      "implementation": "workflow_native", "risk": "face_detail_loss"
    }
  ],
  "lora": [
    {
      "decision": "not_use",
      "reason": "两张人物参考已锁定脸与服装，基础模型足够；加 LoRA 反而冒着装漂移风险"
    }
  ],
  "workflow_capability": [
    { "feature": "guide_video", "available": true,
      "evidence": {"engine": "comfyui", "workflow": "workflow_first.api.json",
                   "sha256": "<64 hex>", "node_id": "154", "class_type": "VHS_LoadVideo",
                   "active": true, "reachable": true, "consumer_path": ["136"]} }
  ],
  "summary": { "use": 2, "not_use": 2, "unsupported": 0, "needs_user_confirmation": 0 }
}
```

## 4. 机器检查（`tools/final_format.py`）

```powershell
python tools/final_format.py --decisions task/creative_decisions.json --project project.json
```

会报的错：

| 代码 | 含义 |
|---|---|
| `E_DECISIONS_UNREADABLE` / `E_DECISIONS_SHAPE` | 文件读不了、不是对象 |
| `E_DECISIONS_VALUE` | 已记录的 `decision` 不在 use / not_use / unsupported / needs_user_confirmation 里 |
| `E_DECISION_EXECUTION_STATUS` | 已记录的 `execution_status` 不在 APPLIED / SKIPPED / DEFERRED 里 |
| `E_DECISIONS_CAPABILITY` | **声明某能力可用，但当前引擎基线没有这个入口或节点/槽位证据不符** |
| `N_FEATURE_UNREGISTERED` | feature 没有对应能力位，只按后期/自由实现处理（提醒，不阻断） |

（已移除八段齐全 `E_DECISIONS_MISSING`、理由 ≥4 字 `E_DECISIONS_REASON` 与 `summary` 计数一致 `E_DECISIONS_SUMMARY` 检查；`summary` 字段本身也不再必填。）

最后一项是这里最值得注意的：`workflow_capability` 以前只靠人写，写 `available: true` 没人核对。现在 `addguide` 会映射到能力位 `video.control_guides`、`guide_video` 映射到 `video.ref2va`，先拿 `templates/tela/profiles.json` 的 `upstream.supported` 对账；再按结构化证据打开真实工作流/模板核对——CF 节点必须是 `mode != 4`、class_type 对得上、sha256 一致；Tela 槽位必须真的在模板 inputs 里，证据引擎必须与工程引擎一致。只写一句“工作流分析说可以”不再算证据。

所以 **Tela 0.5.4 上写 `{"feature": "addguide", "available": true}` 会被拦下**——那个基线只有 `--refmod`（概念参考），没有 `--guides`。AddGuide 走的是 ComfyUI 的 MiniMaxH3AddGuide 节点，不是 Tela 能力位。

另有真实执行对账：`_one_take_checks` 核对硬约束一镜到底与生成单元/引擎上限自洽；`continuity_reference` 写了 `previous_early_frames` 或 `workflow_guide_video` 时，`entry_preparation.reference_errors` 核对 `runtime_refs` / `addguide` 中确有对应源段绑定。

## 5. 在流程里的位置

```
整片与镜头设计（决定写回母稿）
  → 合同检查 → 写提示词 → 按需审核 → 构建与交付
       └─（可选）若记录了 task/creative_decisions.json，检查器只核对其中显式声明的执行事实
```

- **定决策是设计动作，不是填表**：先看素材与能量弧线，再决定哪些边界值得接、哪些必须断；决定优先落在母稿和构建配置里。
- 合同检查通过后才允许写提示词；若采用了 `needs_user_confirmation` 的执行项，按确认门处理。
- 写提示词时，`addguide` 决定落实到 `project.json` 的 `addguide: true` + `video_ref`（或构建配置的对应字段），并确认 AddGuide 工作流真实接通；`visual_effects` 只写成镜头语言，不写节点名。

## 6. 反模式

- 每段都套同一个转场 / 同一组特效，只为「显得有设计」。
- 全部 `not_use` 且理由都写「不需要」——检查器能过，但艺术审核应判为未完成设计。
- 用 AddGuide 掩盖机位设计缺失，或连续超过 3 段还在续接。
- 把「前部普通参考图」写成「完整身体续接」，导致动作在段首被重置。
- 把「AddGuide 节点存在」当成「AddGuide 已接通」。
- LoRA 先加载再补理由；或把强度写进 `creative_decisions.json` 当授权（授权只在 `lora_decision.json`）。

