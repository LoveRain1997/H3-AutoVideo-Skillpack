# 审核执行协议

本文件定义审核如何组装请求、记录证据、评估覆盖以及被 CLI 使用；政策与阻断边界见 [REVIEW_POLICY.md](../../REVIEW_POLICY.md)。本协议不建立额外的审核层或新的报告文件。

## 1. 职责与语义

- **G1（主导演自检）**：主 AI 在自己的上下文中对照导演构思、参考权责和实际提示词完成。它是创作责任，不是可签名或机器证明的产物；不强制单独调用、不落盘报告。
- **G2（提示词质量与对齐）**：独立审核者判断提示词是否准确转译导演意图、动作/表演/镜头/声音设计，是否存在阻塞问题。
- **G3（跨目标连续性）**：独立审核者判断相邻单元及受影响交接处的承接、节奏、动作/状态连续性与设计一致性。

G2/G3 可以在一次独立审核中同时返回；第一次是完整范围审核，之后按真实语义依赖只审受影响目标。不再理解为三次必须分开的审核流程。

## 2. 动态请求

审核请求由 CLI 从当前权威数据组装，不保存到项目：

- 独立提示词审核：`python scripts/h3av.py review audit --project P --route R --native CREATOR_SESSION`
- 仅查看覆盖状态：`python scripts/h3av.py review status --project P --route R`
- 如需查看/调试请求正文：`python dance-quality-system/build_review_request.py --project P --route R --prompt-audit`
- 如用户明确需要人工投喂文字包：同命令去掉 `--prompt-audit`，输出到 stdout，不写 `task/review-request.md` / `task/prompt-review-request.md`。

请求包含当前导演意图、设计权威、当前提示词正文/摘要、参考权责、必要源事实、当前必须审的目标（`review_targets`）与上下文目标，以及基准哈希（`basis_sha256`、`prompt_sha256`）。提示词内容与源素材边界沿用现有合同；外部请求默认只附哈希，不擅自发送原始素材文本。

## 3. 结构化证据

独立审核结果由现有命令写入：

`task/reviews/prompt-review-calls/<call_id>.json`

记录包含审核请求、请求摘要、响应（至少 `g2_status`、`g3_status`、`g2_coverage`、`g2`、`g3`，可含 `g2_targets`）、响应摘要、可选宿主签名和真实宿主调用信息。该目录是独立审核证据权威；不另外写 `task/prompt-audit.md`、`task/art-review.md` 或替代报告 JSON。

响应规则：

- `g2_status` / `g3_status` 只能取 `PASS` / `FIX` / `BLOCK` / `REVIEW` / `PARTIAL` / `UNVERIFIED`（或对应增量批次的明确状态）；`PASS` 必须与 `g2_coverage` 实际覆盖的请求目标一致。
- `g2_targets` 可给出逐目标 `PASS` / `FIX` / `BLOCK`；逐目标结论与总状态冲突时，记录无效，不产生覆盖。
- 审核者必须给出具体艺术理由与问题位置；不给分。只有 `BLOCKER` 或达到阻断标准的 `MAJOR` 阻断目标，`MINOR`/`SUGGESTION` 不阻断。
- `NOT_RUN` / `UNVERIFIED` / `PARTIAL` 如实保留，不得补写为 `PASS`。

`review_receipt.py` / `review_coverage.py` 校验证据结构与请求摘要；被审内容变化会令旧证据失去当前覆盖，但历史证据保留用于追溯。宿主原生命令只负责把请求交给独立子代理/会话并收回单行 JSON，不替审核者判断内容。

### 宿主桥接生命周期

一次独立审核请求只对应一个 `call_id`，生命周期必须闭合：

1. CLI 在一次命令内组装唯一请求并生成唯一 `call_id`，输出 `AWAIT_HOST_REVIEW`；宿主必须把同一 `request` 原样交给独立子代理/会话，并在同一进程的标准输入回传单行 JSON。
2. 审核结果必须原样带回相同 `call_id`。缺失或不匹配的响应一律拒绝登记，不得把旧响应交给新请求，也不得为复用旧响应而改写 `call_id`。
3. 等待超时或宿主桥接失败即结束本次请求，按失败记录；需要重审时重新发起完整请求并生成新的 `call_id`，不自动重派、不沿用旧响应。
4. 等待期间及登记前重新核对 `basis_sha256`、`prompt_sha256` 和依赖输入；设计或提示词已变化时，本次结果不登记为当前覆盖。

## 4. 当前覆盖与增量范围

对每个项目、路线和交付范围：

1. `check_deliverables.audit_basis` 生成当前审计基准（导演意图、设计/提示词内容、目标依赖指纹）。
2. `review_coverage.evaluate_evidence` 只接受能对应当前基准且通过校验的独立证据；响应中的有效目标按依赖关系形成当前覆盖。
3. `review_coverage.review_scope` 返回 `COVERED`、`REVIEW_REQUIRED`（full 或 incremental）；增量模式列出必须审目标、上下文目标和受影响的交接，不重复审未受影响内容。
4. 修改提示词、导演设计、参考绑定或依赖后，仅失去受影响目标及其下游覆盖；摘要、时间、日志、构建派生输出变化不触发新审核。

适用范围：

- 舞蹈/短剧进入 `build`/`generate` 时，必须有完整当前覆盖；`prompts`/`design_only` 只做技术与创作职责检查，不因未完成完整生产审核链被阻断。
- `motion_transfer` 与 `galgame` 保留主导演自检与按需独立审核能力；不默认要求 `task/art-review.md` 或 `task/prompt-audit.md` 作为机器门禁。
- 最终成片交付遵循 `task/reviews/receipt.json` 的 `acceptance`（短剧须通过，其他路线可由用户明确 `skip.json` 跳过）；提示词审核证据不等于成片验收。

## 5. 审核入口与命令

- `h3av review status`：只读查看当前审查范围、覆盖目标、缺失目标、证据完整性。
- `h3av review audit --native`：动态组装请求 → 宿主转交独立子代理/会话 → 收回 JSON → 写入结构化证据并返回新的覆盖状态。失败、回驳或未覆盖时返回非零状态，不生成通过结论。
- `h3av review write`：登记最终成片回执（`reviewer`、被审产物摘要、`acceptance` 三字段）。审核请求可选，不再默认要求 `task/review-request.md`。
- `h3av review skip`：仅在用户明确要求跳过成片审核时登记 `task/reviews/skip.json`。
- `h3av film-review`：实际出片后的技术抽帧、联系表、字幕带与意图对照；不是独立提示词审核的替代品。

## 6. 责任边界

- CLI/Python 负责：组装请求、校验证据结构、计算目标/依赖/哈希、汇总覆盖与阻断、写结构化状态。
- 主 AI 负责：G1 自检、按问题修复、在授权范围内推进。
- 独立审核者负责：艺术与语义判断、区分阻断与建议、给出具体修改方向。不得把脚本确定性检查当成艺术判断，也不得以自评冒充独立审核。