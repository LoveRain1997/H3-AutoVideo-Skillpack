# 动作迁移评审（action-transfer-review/v1）

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../../../REVIEW_POLICY.md)。

> 评分对象：本路线的一张完整方案或一版成片设计。**脚本只查合同，本目录只做艺术判断。**
> 合同与状态协议见 `core/quality/README.md`；findings 格式见 `core/quality/review-protocol.md`。

## 脚本已经查过什么（不要重复查）

tools/gate.py + final_format.py（资产批准 / 文件 / 哈希 / 引用完整性）

这些检查通过只说明结构没错。下面所有维度都**不能**用数量、字数、镜头条数、分支条数直接下结论。

## 维度与分值（合计 100）

| key | 分值 | 评什么 | 细则 |
|---|---:|---|---|
| `source_fidelity` | 25 | 对原动作的忠实度 | `source-fidelity-review.md` |
| `motion_mechanics` | 25 | 身体机制是否成立 | `motion-mechanics-review.md` |
| `transfer_identity` | 15 | 换成目标人物后是否自然 | `transfer-quality-review.md` |
| `camera_service` | 10 | 镜头是否有效呈现迁移 | `transfer-quality-review.md` |
| `continuity` | 10 | 帧间与段间连续 | `transfer-quality-review.md` |
| `executability` | 15 | 能否被 H3 生成 | `motion-mechanics-review.md` |

## 评审纪律

1. 每条 finding 必须带 `refs`（可解析到真实编号）、`evidence`（在哪看到什么）、`reasoning`（为什么影响作品）、`recommendation`（最小修复）。
2. 处置按 `REVIEW_POLICY.md` 与 `core/quality/review-protocol.md`：只有 `BLOCKER` 或达到阻断标准的 `MAJOR` 阻断交付，`MINOR/SUGGESTION` 只提建议；同一缺陷只记录一次；低确信度观察写 `observation`。
3. 没有评分就写 `UNSCORED`，不得用"看起来还行"冒充通过；用户 waiver 走 `review-report/v2` 的 `waiver`。
4. 你说的是"这一版作品如何"，不是"方案写得全不全"。

