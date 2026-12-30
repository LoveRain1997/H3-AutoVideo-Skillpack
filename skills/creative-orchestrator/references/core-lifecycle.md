# 跨领域创作总控 — core-lifecycle

> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。适用任务才读取，不将原文的示例或历史做法视为新门禁。

## 2. 项目生命周期（共享 Core）

新建项目（或用户明确要求项目化管理）时：

```bash
# 1) 初始化骨架（--dry-run 先看计划；task/ 已有文件会拒绝，不覆盖）
python tools/init_creative_project.py --root <项目根> \
    --domain <primary> --supporting-domains <逗号分隔> --title "<标题>" [--dry-run]
```

`creative_project.json`、合同、Canon 与参考权责按各自 schema 直接写；阶段交付边界经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查（格式 PASS 不等于阶段 PASS）。

**状态机**：`intake → planning → awaiting_approval → approved → executing → reviewing → completed`；异常出口 `blocked` / `cancelled`。`awaiting_approval` 与 `blocked` 状态下**不得提交任何生成请求**。

**你的专属写权**（Core 其他文件由对应角色维护；DICI 目录由能力实现方登记，不由总控手改）：

- `creative_project.json`：状态、领域、路径注册（domain_plans 只登记路径，不复制正文）。
- `user-contract.json`：与用户逐条确认后填写——原话进 `verbatim_requests`，硬约束与质量目标分开，`approval_gates` 明确列出需要用户点头的高影响动作。
- `task/common/decisions.jsonl`：重大取舍逐条追加（决策 ID、候选、理由、影响面）；低风险简单选择可直接定但留一句理由，**候选数量不是固定配额**。

**审批门（沉默不算同意）**：`canonical_anchor_change`（更换 canonical 锚点）、`lora_enable`、`paid_generation`、`provider_fallback`（静默换 Provider）。命中门控的动作必须显式问、明确答复后才执行。

**执行前检查**（提交任何生成请求前）：用户是否明确授权本次生成（不是 `status=approved`）；引擎与能力是否满足本次实际运行（输入槽、权重、参数、硬件，按执行层事实核对，不依赖能力登记许可证）；该动作不在 `approval_gates` 内或已获用户批准。

**产物新鲜度**：合同 `contract_version` 递增或上游输入哈希变化 → 下游产物置 `stale`；stale 产物不得继续编译，不得静默使用。

## 3. 评审与迭代闭环

- 每个领域计划走统一评审合同（`core/schemas/review-report.schema.json`）：findings 带 `severity/dimension/evidence_location/impact/repair_scope`。
- 总控把 findings 派回对应领域导演修订；**修订有边界**（建议 2–3 轮），仍有重大问题升级 `needs_human_decision`，不无限自我循环。
- `NOT_RUN` 永不解释为 PASS；无实际视频时成片评估必须写 `NOT_RUN`。

## 4. 边界（本 Skill 不做的事）

- 不写领域计划正文（Beat/Shot/Job/编舞/关卡），不改写领域导演的创作决策；**不在故事未成立时建 Core**，故事开发归 `story-developer`，不归总控。
- 不引入数据库、向量库、Embedding、Reranker——Core 就是项目工作区里的 JSON/JSONL。
- 不改 Runner `project.json` 执行合同与 Galgame 工程（Ren'Py 原生 `game/*.rpy` + `task/galgame/assets.json`）；只在 `execution_refs` 引用它们。
- 不把既有单领域任务强行拖进 Core：舞蹈 PIPELINE-G、既有短剧/动作迁移/Galgame 直连路线原样可用；Core 路线是**新增的项目化管理选项**，两条路都合法。
- 宿主环境问题（安装/模型/知识登记）走 `scripts/h3av.py`，不在本 Skill 重造 setup 命令。

