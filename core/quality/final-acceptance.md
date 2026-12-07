# 最终验收（Final Acceptance）

> 最终验收不是一个分数，也不是一个 PASS，而是三把锁同时成立，且用户确认创作方向。

## 1. 三把锁

| 锁 | 由谁 | 条件 |
|---|---|---|
| `contract_pass` | 合同脚本 | `CONTRACT_PASS`（不是 NOT_RUN，不是 BLOCKED） |
| `no_blocker` | 独立评审 | `REVIEW_APPROVED`（不是 WAIVED、不是 UNSCORED、不是 REPAIR） |
| `score_at_or_above_threshold` | 独立评审 | `score.value / score.scale * 100 ≥` 路线交付线（dance = 80） |

三把锁全绿 → `FINAL_ACCEPTED`。任一不绿 → `NOT_ACCEPTED`，并写明缺哪把锁。

## 2. 用户确认

- `FINAL_ACCEPTED` 只在**创作冻结 / 最终交付**节点成立，`requires_user_confirmation: true`。
- 中间迭代可以随时 `CONTRACT_PASS` + `REVIEW_REPAIR`，这是正常工作状态，不是失败。
- 用户可显式 waiver 评审：结果是 `REVIEW_WAIVED` → `NOT_ACCEPTED`，交付物标注"未经独立评审"。**用户跳过的是评审，不是验收。**

## 3. 不许出现的四种偷换

| 偷换 | 为什么错 |
|---|---|
| `CONTRACT_PASS` = 作品通过 | 合同只说结构合法 |
| `NOT_RUN` = 没问题 | 没查过不等于没问题 |
| `UNSCORED` = 默认及格 | 缺分就是缺分 |
| `WAIVED` = 用户认可质量 | 用户认可的是风险 |

## 4. 路线交付线

见 `core/quality/quality-bar.json`。改交付线必须改 rubric 版本并声明旧分不可比。
