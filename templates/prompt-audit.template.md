# H3 Prompt Audit — G1/G2/G3 回执

审计对象：<填写提示词文件、版本、段号/job 号；例如 prompts/seg01.md–seg08.md @ v1>
审计对象 SHA256：<填入 h3av 输出或对当前提示词集计算的 SHA256；提示词一改就必须重审>
审计依据：<填写母稿、storyboard/plan、素材、本轮实际读取的 Skill 原文>
审计依据 SHA256：<h3av audit-basis 的 basis_sha256；核对实际设计、素材并完成受影响审核后登记>
设计依据 SHA256：<语义设计/素材分项哈希；仅此项变化才使旧设计审核失效>
审核规则 SHA256：<评审规则、问题与镜头透镜分项哈希；变化时必须按复核范围重审>
请求包格式 SHA256：<请求包机械格式哈希；仅此项变化可由 audit-basis --sync 自动迁移>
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

此行仅是结构示例。G2 对照请求中的 `design_slices` 同时判断导演设计质量、设计与提示词对齐、提示词生成质量；问题按 BLOCKER / MAJOR / MINOR / SUGGESTION 分级，只有 BLOCKER 或达到阻断标准的 MAJOR 才判目标 FIX/BLOCK，并写明根因层（design/alignment/prompt/reference）。每批只写一条真实艺术简评，有问题才写目标、镜头、原因与最小改法；逐目标结论以调用证据中的 `g2_targets` 为准。增量审核只写请求给出的本轮 `prompts` 与相关上下文判断，不重写未变批次评语；G3 按请求的全片接缝影响范围回应。只审文本，不访问图片或项目资料。

- 审计范围：
- 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
- 证据与定位：
- 修复与 Final Recheck：

## G3 — Whole-Work Consistency

只写全片艺术发展与关键接缝的实际判断，不重复 G2。

### 全片

- 审计范围：
- 结论：<PASS | FIX | BLOCK | REVIEW | NOT_RUN | PARTIAL | UNVERIFIED | WAIVED>
- 证据与定位：
- 修复与 Final Recheck：
- 全片表达：实际发展、声画/情绪回收、衔接及遗留艺术建议（适用时）

> v2：不另填步骤台账。在 G1 写明实际设计母稿与写作范围；G2 按真实批次列出审过的提示词路径、具体问题、应用的原文/设计位置及修复复核；G3 对照完整当前提示词集合及整体设计，说明跨段状态、未审范围和遗留问题。未实际执行的语义审核如实写 NOT_RUN；舞蹈/短剧 G2/G3 无独立路径写 NOT_RUN，已审但独立性无法验证写 UNVERIFIED；仅动作迁移/Galgame在无独立路径时可写 SELF_REVIEW；集合哈希只绑定对象，不证明审核已执行或独立性。
