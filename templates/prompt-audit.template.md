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

> v2：不另填步骤台账。在 G1 写明实际设计母稿与写作范围；G2 按真实批次列出审过的提示词路径、具体问题、应用的原文/设计位置及修复复核；G3 对照完整当前提示词集合及整体设计，说明跨段状态、未审范围和遗留问题。未执行的独立审核如实写 NOT_RUN；集合哈希只绑定对象，不证明审核已执行。
> v1 兼容：仍使用原步骤台账合同。需要逐文件 DONE 的旧工程，按 core/quality/prompt-self-audit.md §4.1 附旧格式。
