# 主导演自检与独立审核配合说明

本文件解释主 AI 自检（G1 语义）以及它和独立审核（G2/G3 语义）的衔接。艺术标准唯一来源是 [art-director-review.md](art-director-review.md) 与 [art-review-data.json](art-review-data.json)；请求组装、覆盖判断与阻断边界以 [review-protocol.md](review-protocol.md) 和 [REVIEW_POLICY.md](../../REVIEW_POLICY.md) 为准。

## G1：主导演自检（会话内）

主 AI 在完成设计或提示词后，在自己的上下文中对照：

- 用户约束、参考权责、素材来源；
- 当前路线的结构化导演设计权威与 `design_slices`；
- 实际提示词正文、参考引用、跨段承接和引擎能力。

检查是否出现事实错配、遗漏关键设计、动作/表演不可执行、声画错位或授权冲突。发现的问题直接回到所属创作层修复；不把 G1 写成 `task/prompt-audit.md` 或伪造签名。G1 不替代独立审核，也不以“我检查过”作为机器通过证据。

## G2 / G3：独立审核（同一独立审核者一次完成）

- **G2**：对当前必须审的目标做艺术质量与设计对齐判断，逐目标返回 `PASS | FIX | BLOCK`，并给出具体位置、问题和最小修改方向。
- **G3**：对整体艺术发展、跨目标连续性与关键接缝做一次总评；首审覆盖全片，增量复审只覆盖本轮真实受影响范围与交接。
- G2/G3 可以由同一次独立审核返回；只有 `BLOCKER` 或达到阻断标准的 `MAJOR` 阻断应修复的目标，`MINOR`/`SUGGESTION` 不阻断。
- 不强迫固定镜头数、风格、动作或模板；允许结论“整体已经成立，无需修改”。

## 请求与结果

- 请求动态组装：`python scripts/h3av.py review audit --project P --route R --native CREATOR_SESSION`；第一次给齐完整创作上下文，后续按依赖只给受影响目标与必要上下文。
- 审核者返回结构化字段：`g2_status`、`g3_status`、`g2_coverage`、可选 `g2_targets`、`g2`、`g3` 与六栏艺术正文；结果写入 `task/reviews/prompt-review-calls/` 的结构化证据记录，不在项目里生成审核报告 Markdown。
- 只有路径、哈希或口头覆盖声明不能证明实际艺术判断；证据记录只保存可复核的调用事实与返回内容，不把技术 PASS 当作艺术 PASS。
- 无法独立审核时记为 `NOT_RUN` 或 `UNVERIFIED`；不得用自审冒充独立评审，也不得凭旧证据覆盖新变化。
- 发现阻断问题后，只修改受影响的设计/提示词/参考，并从结构化覆盖状态判断新一轮需要复审的目标；不重跑无关内容。

## 与最终成片验收的区别

G1/G2/G3 针对创作设计与提示词；它们不等于对实际成片的视觉验收。成片后的切点、身份、连续性、声音、字幕与完成度由 `h3av film-review` 抽帧/联系表/字幕带加实际观看确认，最终结论写入 `task/reviews/receipt.json` 的 `acceptance`。短剧须通过，其他路线可由用户明确 `skip.json` 跳过。详见 `REVIEW_POLICY.md`。