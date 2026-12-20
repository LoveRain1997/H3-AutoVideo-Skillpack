# H3 Prompt Audit — G1/G2/G3 回执

审计对象：<填写提示词文件、版本、段号/job 号；例如 prompts/seg01.md–seg08.md @ v1>
审计对象 SHA256：<填入 h3av 输出或对当前提示词集计算的 SHA256；提示词一改就必须重审>
审计依据：<填写母稿、storyboard/plan、素材、本轮实际读取的 Skill 原文>
审计依据 SHA256：<h3av audit-basis 的 basis_sha256；核对实际设计、素材并完成受影响审核后登记>
审计方式：<HOST_SUBAGENT | HOST_SESSION | HOST_INDEPENDENT(兼容) | EXTERNAL_EXPLICIT | SELF_REVIEW>
评审调用：<实际子代理/独立会话标识或外部调用回执证据；未实际调用写 NO_CALL_RECORDED，不得填结论枚举>
评审请求 SHA256：<task/prompt-review-request.md 原始字节 SHA256>
G1 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
G2 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
G3 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>

> `G1 结论` / `G2 结论` / `G3 结论` 只能写 `PASS`、`FIX`、`BLOCK`、`REVIEW`、`NOT_RUN`、`PARTIAL`、`UNVERIFIED`、`WAIVED`。未完成时如实写未完成状态，不得写 `PASS`。`评审调用` 是调用证据栏，不是结论栏：填实际子代理/独立会话标识或外部调用回执；未实际调用写 `NO_CALL_RECORDED`（独立审查路由仍会被门禁拦下），不要填 `NOT_RUN` 等结论枚举。G1/G2/G3 的结论按各自枚举独立填写；未完成写 `NOT_RUN` / `UNVERIFIED`，不得写 `PASS`。模板里的尖括号是占位符，必须逐项替换；保留 `<...>` 会被结构门禁拒绝。G1 是主窗口写作前的设计就绪声明；舞蹈/短剧 G2/G3 必须交宿主原生独立子代理或独立会话（无法调用时 G2/G3 结论写 NOT_RUN，已审但独立性无法验证写 UNVERIFIED），仅动作迁移/Galgame无独立路径时可写 SELF_REVIEW，不冒充独立评审。请求哈希绑定 `task/prompt-review-request.md`，不是艺术评审的 `task/review-request.md`。任一 `BLOCK`/`FIX` 必须在本文件留下修复位置与 Final Recheck；未解决不得写 PASS。

## G1 — Design Readiness

舞蹈/短剧依 audit-basis 的路线复核范围登记一行 分类复核：{"L0":"<实际证据>","L1":"<实际证据>","L2":"<实际证据>","L3":"<实际证据>"}。

### 全片设计

- 审计范围：导演设计、时间轴、人物/表演/镜头/空间状态、本轮写作范围
- 证据重读：作品命题、代表舞句/戏剧块和实际艺术取舍（适用时）
- 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
- 证据与定位：
- 未就绪项与处理：

## G2 — Batch Prompt Integrity

### <批次 / 段号>

审核批次：{"files":{"prompts/seg01.md":"<实际本批文件SHA256>"},"basis_sha256":"<本轮实际依据SHA256>","status":"<实际批次状态>"}

此行仅是结构示例，按 audit-basis 的真实待审范围与完成情况替换；只有实际复核通过才写 PASS，不能照抄待审清单。每批一行及真实审核正文。舞蹈/短剧在批次下按实际镜头各写一行 镜头复核：{"job_id":"<真实段/Job ID>","shot_id":"<真实镜头 ID>","L0":"<实际证据>","L1":"<实际证据>","L2":"<实际证据>","L3":"<实际证据>"}。舞蹈使用 storyboard shots[].id，不使用构图库 shot_id。

- 审计范围：
- 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
- 证据与定位：
- 修复与 Final Recheck：

## G3 — Whole-Work Consistency

舞蹈/短剧同 G1 记一行分类复核，但依据为全片实际复核。

### 全片

- 审计范围：
- 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
- 证据与定位：
- 修复与 Final Recheck：
- 全片表达：实际发展、声画/情绪回收、衔接及遗留艺术建议（适用时）

> v2：不另填步骤台账。在 G1 写明实际设计母稿与写作范围；G2 按真实批次列出审过的提示词路径、具体问题、应用的原文/设计位置及修复复核；G3 对照完整当前提示词集合及整体设计，说明跨段状态、未审范围和遗留问题。未实际执行的语义审核如实写 NOT_RUN；舞蹈/短剧 G2/G3 无独立路径写 NOT_RUN，已审但独立性无法验证写 UNVERIFIED；仅动作迁移/Galgame在无独立路径时可写 SELF_REVIEW；集合哈希只绑定对象，不证明审核已执行或独立性。
