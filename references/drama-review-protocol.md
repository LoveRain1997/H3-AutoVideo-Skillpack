# Drama Review Protocol —— 独立审核协议（导演设计 / H3 提示词 / 成片）

> **为什么需要这份协议**：审核 AI 若只拿到最后的 H3 提示词，它只能评文字好不好，无法判断是否偏离原剧本、人物设定或用户意图；生成模型给自己打 PASS 也不是审核。本协议规定三个审核调用各自必须看到什么、按什么口径判、结果怎么落盘。
>
> 报告结构：`schemas/drama-review.schema.json`；结构校验：`python tools/validate_drama_plan.py review-check <report.json> [--plan task/director_plan.json] [--json]`。

## 一、三个审核调用，一套创作依据

| 调用 | 输入 | 输出（verdict） | 文件 |
|---|---|---|---|
| A 创作模型 | `drama_generation_context/scene_SCxx.json`（八节完整上下文） | H3 提示词（正文不含任何规则编号） | `scenes[].prompt` |
| B 独立提示词审核 | **同一份上下文** + 最终 H3 提示词 | `APPROVE / REVISE / BLOCKED` | `task/drama_review/prompt_review.json` |
| C 成片审核 | 原始设计依据 + H3 提示词 + **实际生成视频** | `APPROVE / REVISE / BLOCKED / NOT_RUN` | `task/drama_review/final_film_review.json` |

`task/drama_review/plan_review.json` 是导演设计层（D6）的独立审阅，与 B/C 同结构。

**三个必要条件**：
1. **审核 AI 必须能追溯原始依据**——`target.generation_context` 记录它实际收到的上下文文件；没拿到依据的审核只能算文字润色检查，不能过审。
2. **审核必须是独立调用**——`reviewer.independent_of_generator=true` 且有 `call_ref`；生成模型的 `self_review` 永远不满足本门。
3. **成片审核必须用实际视频**——`video_verified=false` 或没有 `target.videos` 时，全部条目只能是 `NOT_RUN`，verdict 只能是 `NOT_RUN`。计划与提示词的自检结果不能冒充成片通过。

## 二、提示词审核的十个固定维度（prompt_review）

| # | 维度 | 审什么 |
|---|---|---|
| 1 | 戏剧推进 | 当前 Job 推动了事件，而不是填充时间 |
| 2 | 人物目标 | 行为符合人物目标、策略和关系 |
| 3 | 表演因果 | 刺激→行为→反应→状态变化成立 |
| 4 | 台词动作同步 | 台词在正确的动作时刻出现（对照 timeline sync_mode） |
| 5 | 人物空间调度 | 站位、视线、移动、空间关系正确 |
| 6 | 摄影机调度 | 起始机位、运动、触发、结束构图合理 |
| 7 | 景别与剪辑 | 景别切换与切点增加叙事价值 |
| 8 | 信息释放 | 观众获得信息的顺序正确 |
| 9 | 连续性与资产 | 身份、服装、道具、场景、轴线、参考图权责保持 |
| 10 | H3 可执行性 | 提示词把设计转成了清晰的画面行为，且正文无规则编号/报告词汇 |

**逐项输出格式**：`检查编号 / 判定（PASS | ISSUE | NOT_APPLICABLE）/ 证据（Scene|Beat|Shot|Job|事件 ID）/ 实际问题 / 影响程度 / 具体修复建议`。
**禁止**只写「整体电影感不错」「节奏很流畅」「运镜合理」。
**NOT_APPLICABLE 必须可用**：一镜到底没有传统切点、无对白 Job 不需要口型审核——判 NA 不是回避。

## 三、严重度与处置

| 等级 | 含义 | 处置 | 报告 verdict 约束 |
|---|---|---|---|
| Critical | 违反用户要求、数据冲突、关键台词丢失、人物状态断裂 | 阻断 | 存在任一 critical ISSUE → 必须 `BLOCKED` |
| Major | 明显影响剧情理解、动作逻辑或镜头执行 | 退回修改 | 存在 major 且无 critical → 至少 `REVISE` |
| Minor | 可提升表达，不影响成立 | 保留建议 | 不阻断 |
| Optional | 纯风格建议 | 不强制采纳 | 不阻断 |

**不是问题的例子**（不得扣分、不得阻断）：
- 「说话人物没有在发言期间出现在画面中」——旁白或主观镜头下合法，看 `face_visible` 设计；
- 「摄影机没有环绕人物」「运镜不够复杂」——固定机位是完整设计，不是缺失；
- 「一镜到底没有切点」「8 秒无对白」——由上下文的戏剧目的判断，不是默认缺陷。
- 真问题示例：「人物从画面左突然跳到右且无合理切点」= major 连续性问题；「说话者面部在台词期间不可见且未声明非口型设计」= 对照 `face_visible` 判断。

## 四、审核依据冲突时怎么办

按创作契约的 `constraint_priority`（用户要求 > 原文事实 > 工作流能力 > 导演设计 > 通用创作惯例）裁决；契约缺失或优先级未定义时，审核报告必须把该裁决标为 ISSUE 并写明依据不足，不得默默按惯例放行。

## 五、与 Python 的分工

- Python（`validate_drama_plan.py check/score` + `review-check`）：结构、时间窗、引用、格式、严重度与 verdict 的一致性。**Python 不判断艺术质量**——报告写得再规范，也不构成艺术合格的证明。
- 审核报告本身通过 schema 与 `review-check` 只是**格式与一致性门**：`independent_of_generator=true` 是声明字段，真正的独立性靠分开的调用与 `call_ref` 审计，Python 无法验证，用户与流水线应把 B/C 报告视为独立调用的产物来要求。
