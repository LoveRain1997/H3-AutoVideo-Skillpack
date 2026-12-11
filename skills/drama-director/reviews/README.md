# 短剧评审（drama-review/v1）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> 评审对象：本路线的一张完整方案或一版成片设计。**脚本只查产出格式，本目录只做艺术判断。**
> 合同与状态协议见 `core/quality/README.md`；findings 格式见 `core/quality/review-protocol.md`。

## 脚本实际查了什么（不要重复查）

`tools/gate.py` 对短剧项目只做三件事：

- 计划里引用的合同、Canon、参考登记、资产登记文件是否存在；
- 提示词的产出格式（`final_format.py`）：编号顺序与数量、时长与版本、字段族、时间码、标签角色、entry 与 outgoing 两句、图片引擎与哈希、无规划残留；
- 能力登记的状态——只提示一行，不判失败。

**不在机器检查范围内**：计划是否符合 schema、编号与引用能否解析、时间轴、`handoff_out → handoff_in` 是否衔接、剪辑关系与接缝手段是否成立。这些由导演按 `schemas/drama-plan-v2.schema.json` 写全，由本轮评审核对。

格式检查通过只说明文件能被下游读懂。下面所有维度都**不能**用数量、字数、镜头条数、分支条数直接下结论。

## 维度与分值（合计 100，只作记录）

分数用于记录这一版的大致位置，不是交付门槛，也不在不同版本之间比较（同一稿多轮评分会漂移）。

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
2. `critical` 标出最该先改的条目，不阻断交付——评审只有这一轮，是否采纳、能否进入生成由用户确认；同一缺陷只在一个维度记一次；低确信度观察写 `observation`，不扣分。
3. 没有评分就写 `UNSCORED`，不得用"看起来还行"冒充通过；用户的放弃说明走 `review-report/v2` 的 `waiver`。
4. 你说的是"这一版作品如何"，不是"方案写得全不全"。

