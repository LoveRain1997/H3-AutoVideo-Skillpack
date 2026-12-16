# H3 Prompt Audit — G1/G2/G3 回执

审计对象：<填写提示词文件、版本、段号/job 号；例如 prompts/seg01.md–seg08.md @ v1>
审计对象 SHA256：<填入 h3av 输出或对当前提示词集计算的 SHA256；提示词一改就必须重审>
审计依据：<填写母稿、storyboard/plan、素材、本轮实际读取的 Skill 原文>
G1 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
G2 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
G3 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>

> `G1 结论` / `G2 结论` / `G3 结论` 只能写 `PASS`、`FIX`、`BLOCK`、`REVIEW`、`NOT_RUN`、`PARTIAL`、`UNVERIFIED`、`WAIVED`。未完成时如实写未完成状态，不得写 `PASS`。模板里的尖括号是占位符，必须逐项替换；保留 `<...>` 会被结构门禁拒绝。G1 是主窗口写作前的设计就绪声明；G2/G3 由独立审计 AI 判定。任一 `BLOCK`/`FIX` 必须在本文件留下修复位置与 Final Recheck；未解决不得写 PASS。

## G1 — Design Readiness

### 全片设计

- 审计范围：导演设计、时间轴、人物/表演/镜头/空间状态、本轮写作范围
- 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
- 证据与定位：
- 未就绪项与处理：

## G2 — Batch Prompt Integrity

### <批次 / 段号>

- 审计范围：
- 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
- 证据与定位：
- 修复与 Final Recheck：

## G3 — Whole-Work Consistency

### 全片

- 审计范围：
- 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
- 证据与定位：
- 修复与 Final Recheck：

## 步骤台账

> 阶段模式按实际应用步骤记录 DONE 和依据，至少一条 DONE 引用当前提示词文件，如 `prompts/job01.md#S01` 或 `prompts/seg01.md#S01`。由独立审核核对设计、素材与正文，原有全套提示词摘要和 G1/G2/G3 仍须完成。
> v1 兼容模式下，工程清单中 require_prompt_ledger 为 true 时，按当前路线的必读清单逐文件登记 DONE。依据写出具体约束及其在设计或提示词中的位置。缺项、空台账或把必读文件写成 N_A / SKIPPED 都会阻断交付。

> 这一节不是自我评价，是**逐项登记**：本轮哪些步骤做了、哪些跳过了、依据在哪。
> 状态只写 `DONE` / `SKIPPED` / `N_A`；`DONE` 必须给可核对依据（文件:行、回执字段、产物路径）；
> `SKIPPED` 必须写理由码，`NOT_YET_RUN` 不得配 `PASS` 交付。
> v1 机器会用 `task/reading-receipt.json` 核对：台账写 `DONE` 但回执没有全文覆盖的必读文件，
> 判 `E_AUDIT_LEDGER_DONE_UNVERIFIED`。必读清单见 `core/quality/route-reading-contract.json`。

| 步骤 | 状态 | 依据 | 跳过理由码 |
|---|---|---|---|
| <必读文件相对路径，如 skills/h3-multimodal-prompt/SKILL.md> | <DONE / SKIPPED / N_A> | <文件:行 / 回执字段 fields[] / 产物路径> | <ROUTE_NOT_APPLICABLE / USER_CONFIRMED_OUT_OF_SCOPE / BLOCKED_UPSTREAM / SUPERSEDED_BY_LATER_STEP / NOT_YET_RUN> |
| <如 音乐拍点分析 / 参考权责登记 / G2 独立审计> | <DONE / SKIPPED / N_A> | <对应产物或回执> | <> |

