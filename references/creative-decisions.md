# 导演创意决策层（Creative Decisions）

> 校验口径（2026-12-09）：脚本只约束产出格式，唯一入口 `tools/gate.py` → `tools/final_format.py`；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> 用户定稿（2026-12-07）：**这些能力不必每次使用，但必须进入导演的创意决策过程。可以判断不使用，但不能完全没有考虑。**

这份文档定义「强制考虑、按需执行」的落地合同：一份 `task/creative_decisions.json`，由导演在 写完分镜 之后、合同检查 之前填写，机器检查器 `tools/final_format.py` 负责判它有没有真的想过。

## 1. 三个层次，不要混

| 层次 | 问题 | 产物 |
|---|---|---|
| 强制考虑 | 导演是否评估过：这段需不需要？适不适合当前素材？ | `task/creative_decisions.json` 的一条记录（含 `not_use`） |
| 按需执行 | 有明确艺术/技术收益才落地：改工作流、加参考帧、写特效词、加载 LoRA | 工作流 / 参考图 / 提示词 / `task/lora_decision.json` |

**本文件只管「生成交接」与「执行能力」，不替代另外两样设计：**

- **创意取舍**（这支作品要什么、不要什么、为什么）写在 `task/art-direction.json`。
- **镜头设计**（景别、机位、焦点、切点、为什么此刻看这个）写在 `task/storyboard.json` 的每个镜头里。一个生成段里的镜头切换是剪辑设计，不是这里的 `boundaries[]`；这里只记两个**独立生成的视频**之间怎么接。
- **执行能力**（工作流有没有 guide 槽、LoRA 能不能用）才登记在本文件的 `workflow_capability[]` / `lora[]`。

三者互相引用，不互相复制。

**没有任何一项是「每次必做」；唯一必做的是留下判断。** 缺一条记录 = 没考虑过，检查器直接报错。

## 2. 五个决策族

### A. 段间连续性（`boundaries[]`）

每个相邻段边界一条，`transition` 与 `addguide` 各一个决策：

- `full_body_handoff`：完整身体续接，保姿态、支撑脚、动量、方向。
- `local_detail_match`：局部细节接力（手/腕/发丝/衣摆），必须写 `detail_target`。
- `camera_reset` / `occlusion` / `hard_cut`：明确换观察方式，不假装连续。
- `none`：不做转场设计（通常配 `not_use`）。

`camera_relation` 说明机位是否延续；`continuity_reference` 说明到底拿什么过去。

`full_body_handoff` 与 `local_detail_match` 是**生成交接**的两种承诺，和镜头设计是两回事：上一段右手在胸前、下一段右手也在胸前，是身体状态交接；下一段从右手特写开始、沿手臂重新揭示人物，是剪辑设计（写在 `storyboard.json` 的 `cut_reason_in`）。两者可以同时成立：身体接得住，同时重新构图。段内切镜不记在这里。

### B. 参考帧与动作起点（`reference_frames[]`）

**每段的四种权威分开：人物身份与服装、场景与视觉世界、当前动作起点、镜头与构图。** 一张图锁了人物和世界，不等于它必须是每段的开场姿态；镜头与构图只属于导演设计，不从任何参考图继承。

**尾帧参考与尾帧续接不是同一件事**，四种用途分开记：

| purpose | 目的 | 保留什么 |
|---|---|---|
| `full_body_continuation` | 动作真正延续 | 姿态、支撑脚、动量、方向 |
| `local_detail_relay` | 用手/发丝/衣角连接两段 | 局部位置与运动方向 |
| `motion_start_anchor` | 下一生成段的开场身体状态 | 支撑、重心、姿态、运动方向与局部动量；**不继承机位、景别、构图** |
| `visual_consistency` | 防止人物/服装/环境漂移 | 人物与世界的视觉特征 |
| `addguide_guide` | 工作流真实引导帧（`MiniMaxH3AddGuide`） | 由工作流与引导方式决定 |

`source` 取值：`previous_tail_frame` / `previous_near_tail_frame` / `adjacent_keyframes_composite` / `reference_map_image` / `workflow_guide_video` / `none`。

> 独立生成时拿上一段尾帧当 Ref2VA 参考图，**不能**写成完整身体续接；AddGuide 段也不要再挂尾帧图（引导帧已带）。
> `motion_start_anchor` 只能用**上一段真实生成的最后一帧**（`previous_tail_frame`）。没有真实尾帧、也没有有效视频引导时，不得只凭文字声称已连续续接——按独立生成设计，用镜头语言完成转场。

### C. 视觉效果（`visual_effects[]`）

项目级评估一次，用到时细化到段/镜：`effect`（motion_blur / speed_ramp / particles / light_bloom / depth_of_field / style_grade / transition_fx / other / none）、`implementation`（`workflow_native` / `post`）、`risk`（如 `face_detail_loss`）。工作流不支持的写 `decision=unsupported` + `capability_ref`，不许在提示词里用文字硬凑。

### D. LoRA 与工作流能力（`lora[]`、`workflow_capability[]`）

- `lora`：写**导演层判断**——这个镜头需要什么视觉效果、现有人物参考+基础模型够不够、某个 LoRA 会不会破坏脸/服装/环境/动作。`use` 必须 `user_confirmed=true`，并指到 `candidate` 或 `lora_decision_ref`；真正的强度与写入仍由 `LORA_DECISION.md` 的 `task/lora_decision.json` + `tools/add_lora.py` 执行。
- `workflow_capability`：AddGuide / 引导视频 / 变速 / 粒子 / LoRA 槽位是否真的可用，`evidence` 指到工作流分析结果。不可用就记 `available=false`，不要假设。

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
        "type": "local_detail_match",
        "reason": "上一段以手腕收在胸前收尾，下一段从同一手腕方向展开",
        "camera_relation": "new_angle",
        "continuity_reference": ["previous_near_tail_frame", "visual_consistency_ref"]
      },
      "addguide": {
        "decision": "not_use",
        "reason": "下一段换观察侧和景别，独立生成更干净"
      }
    }
  ],
  "reference_frames": [
    {
      "segment": "S02", "purpose": "local_detail_relay",
      "source": "previous_near_tail_frame", "decision": "use",
      "reason": "手腕动量需要接住，但身体姿态要重新建立",
      "detail_target": "right wrist and sleeve hem"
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
    { "feature": "addguide", "available": true, "evidence": "workflow-analysis.json#nodes/MiniMaxH3AddGuide" }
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
| `FAMILY-MISSING` | 五个决策族有一个整族缺失（等于没想过） |
| `POLICY` | 没声明「考虑强制、执行按需」 |
| `COVERAGE` | 有相邻段没有边界记录 |
| `ADDGUIDE-CONSECUTIVE` | 连续使用 AddGuide 的边界较多——记录给艺术评审判断是否各有必要，脚本不阻断 |
| `SUMMARY` | 汇总计数与正文不一致 |

以及逐条：结果值非法、`reason` 缺失或占位、`use` 无参考/无能力依据、`full_body_handoff` 没有对应参考帧记录、`local_detail_relay` 没写 `detail_target`、LoRA `use` 未经确认。

## 5. 在流程里的位置

```
写分镜 → 【定创意决策：写 task/creative_decisions.json】
            → 合同检查（含本文件的检查）→ 写提示词 → 艺术审核 → 格式审计
```

- **定创意决策是设计动作，不是填表**：先看素材与能量弧线，再决定哪些边界值得接、哪些必须断。
- 合同检查通过后才允许写提示词；`needs_user_confirmation` 项未闭环时，艺术审核不得给放行。
- 写提示词时，`addguide` 决策落实到 `project.json` 的 `video_ref`；`visual_effects` 只写成镜头语言，不写节点名。

## 6. 反模式

- 每段都套同一个转场 / 同一组特效，只为「显得有设计」。
- 全部 `not_use` 且理由都写「不需要」——检查器能过，但艺术审核应判为未完成设计。
- 用 AddGuide 掩盖机位设计缺失，或连续超过 3 段还在续接。
- 把「尾帧图片参考」写成「完整身体续接」，导致动作在段首被重置。
- LoRA 先加载再补理由；或把强度写进 `creative_decisions.json` 当授权（授权只在 `lora_decision.json`）。

