# 评审协议（Review Protocol）

> 适用全部路线。产物结构：`core/schemas/review-report.schema.json`（`review-report/v2`）。

## 1. 独立性

评审与创作必须是**不同会话**，且评审在看作品前不得先读创作者的自评（`review_session.saw_self_review: true` 会降级独立性）。

| 字段 | 作用 |
|---|---|
| `reviewer_type` | `self_review` 永远不满足独立评审门；`automated` 只能做合同检查，不能打分 |
| `review_session.creator_session` / `reviewer_session` | 两个 id 相同即自评 |
| `review_session.independence_level` | `separate_context` > `separate_session_same_context` > `limited` > `self_review` |
| `review_session.reviewed_hashes` | 作品改动后旧评审自动失效（哈希不符即 stale） |

评审由 Skill / 编排器**自动启动**（release candidate 时），不向用户要评审人、不要求用户维护第二个会话；用户可显式 waiver。

## 2. findings：有证据、有定位、有修复

```json
{
  "finding_id": "F-001",
  "severity": "major",
  "dimension": "continuity",
  "refs": ["SEG03", "SHOT-08"],
  "evidence": "实际发现的问题",
  "reasoning": "为什么影响作品",
  "recommendation": "最小修复建议",
  "certainty": "high"
}
```

- `refs` 必须是**可解析的产物 id**（段 / 镜头 / 动作 / 节点 / 事件），不接受"第 3 段感觉不对"这类自由文本当唯一定位。
- `certainty` 区分"确定是缺陷"与"这是口味差异"；`low` 不得单独构成 BLOCKER。
- 严重度别名（路线检查器旧词 → 统一词）：`BLOCKER→critical`、`MAJOR→major`、`MINOR→minor`、`OPPORTUNITY→observation`。

## 3. 状态由 findings 推导

| 条件 | status |
|---|---|
| 有 `critical` finding | `REVISE` |
| 产物无法读取 / 无法评审 | `BLOCKED` |
| 未评审 | `NOT_RUN` |
| 评了但没打分 | `UNSCORED` |
| 无阻断问题 + 评分达标 | `APPROVE` |
| 用户显式 waiver（附 waiver 记录） | `WAIVED` |

**只有 `APPROVE` 满足评审门。** `WAIVED` 不等于通过；`NOT_RUN` / `UNSCORED` 永远不能被下游读成 PASS。

## 4. 评分

- 路线自己定维度与分值，`score.rubric_version` 必须写明；跨 rubric 版本的分数不可比。
- 交付线放 `core/quality/quality-bar.json`，不硬编码在各路线脚本里。
- 中间迭代允许 `scored: false`；**缺分只能是 UNSCORED，不得伪装成达标**。
- 总分与扣分、证据必须自洽（dance 的 `check` 已按此校验：算术、引用、结论）。

## 5. 评审不得做的事

- 不得用数量、标签、格式完整度当结论（GQ1）。
- 不得替用户决定"要不要这个创作方向"；可以建议，不能代替。
- 不得修改作品；只写 findings 与建议，返修由创作者执行。
- 不得在无 `refs` 的情况下给阻断级结论。
- 不得重新解码、重测音频或重新数拍：拍点/切点/时长是已落盘的事实（`time_contract.json`、`cuts_manifest.json`），评审只做数值对位；只有 manifest 与作品数值直接矛盾时，才定点复核那一秒。
- 不得因为"可以多派几个子评审"就按维度拆分会重复测量同一事实的支线；音频、时长、视觉对位都并入主评审的同一份报告。
