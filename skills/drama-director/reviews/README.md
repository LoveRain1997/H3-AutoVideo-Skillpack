# 短剧评审（drama-review/v1）

> 校验口径（2026-12-09）：脚本只约束产出格式，唯一入口 `tools/gate.py` → `tools/final_format.py`；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> 评分对象：本路线的一张完整方案或一版成片设计。**脚本只查合同，本目录只做艺术判断。**
> 合同与状态协议见 `core/quality/README.md`；findings 格式见 `core/quality/review-protocol.md`。

## 脚本已经查过什么（不要重复查）

tools/gate.py（schema / 引用 / 时间轴 / handoff 声明 / 授权哈希）

这些检查通过只说明结构没错。下面所有维度都**不能**用数量、字数、镜头条数、分支条数直接下结论。

## 维度与分值（合计 100）

| key | 分值 | 评什么 | 细则 |
|---|---:|---|---|
| `narrative_structure` | 20 | 剧情结构与节奏 | `drama-review.md` |
| `character_motivation` | 15 | 人物动机与关系 | `character-review.md` |
| `dialogue_voice` | 10 | 台词与人物声音 | `character-review.md` |
| `storyboard_narrative` | 15 | 分镜是否承担叙事 | `storyboard-review.md` |
| `continuity` | 10 | 跨镜连续性 | `continuity-review.md` |
| `audio_sync` | 10 | 音乐/对白时间对位 | `storyboard-review.md` |
| `visual_design` | 10 | 视觉设计与信息层级 | `storyboard-review.md` |
| `executability` | 10 | 能否真的拍出来/生成 | `continuity-review.md` |

## 评审纪律

1. 每条 finding 必须带 `refs`（可解析到真实编号）、`evidence`（在哪看到什么）、`reasoning`（为什么影响作品）、`recommendation`（最小修复）。
2. `critical` 一律阻断交付；同一缺陷只在一个维度扣一次；低确信度观察写 `observation`，不扣分。
3. 没有评分就写 `UNSCORED`，不得用"看起来还行"冒充通过；用户 waiver 走 `review-report/v2` 的 `waiver`。
4. 你说的是"这一版作品如何"，不是"方案写得全不全"。

