# Galgame 评审（galgame-review/v1）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> 评分对象：本路线的一张完整方案或一版成片设计。**脚本只查客观合同；AI 同时审艺术、方案合理性、角色/世界状态一致性及可执行性。** 共同审核台与现行 review-protocol.md 优先；下列分值仅旧版可选评估参考，不增加评分门禁。
> 合同与状态协议见 `core/quality/README.md`；findings 格式见 `core/quality/review-protocol.md`。

## 脚本已经查过什么（不要重复查）

tools/final_format.py（节点 ID / 引用 / 分支图可达 / 变量 / 结局 / 文件）

这些检查通过只说明结构没错。下面所有维度都**不能**用数量、字数、镜头条数、分支条数直接下结论。

## 维度与分值（合计 100）

| key | 分值 | 评什么 | 细则 |
|---|---:|---|---|
| `narrative` | 25 | 故事与情绪曲线 | `narrative-review.md` |
| `branching` | 20 | 选择是否有意义 | `branching-review.md` |
| `character_voice` | 15 | 人物与台词一致 | `character-review.md` |
| `visual_consistency` | 15 | 立绘/CG 与场景一致 | `visual-consistency-review.md` |
| `ui_ux` | 10 | 玩家体验与节奏 | `narrative-review.md` |
| `executability` | 15 | 运行时可达与存档协议 | `branching-review.md` |

## 评审纪律

1. 每条 finding 必须带 `refs`（可解析到真实编号）、`evidence`（在哪看到什么）、`reasoning`（为什么影响作品）、`recommendation`（最小修复）。
2. `critical` 一律阻断交付；同一缺陷只在一个维度扣一次；低确信度观察写 `observation`，不扣分。
3. 没有评分就写 `UNSCORED`，不得用"看起来还行"冒充通过；用户 waiver 走 `review-report/v2` 的 `waiver`。
4. 你说的是"这一版作品如何"，不是"方案写得全不全"。

