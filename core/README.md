# Creative OS Core（共享项目与证据核心）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

共享 Core 是所有领域（舞蹈 / 短剧 / Galgame / 游戏 / 资产 / 音频 / 剪辑）共同的项目状态与证据层。它**只做索引与权威管理，不替代任何领域计划正文，也不改变 Runner / Galgame 的运行合同**。

## 目录

```text
core/
  README.md                      # 本文件
  abstraction/                   # DICI 能力抽象接口（不是领域计划）
    README.md
    capability-catalog.json
    examples/
  schemas/                       # 数据合同（JSON Schema draft-07）
    creative-project.schema.json   # 项目根索引 creative-project/v1
    user-contract.schema.json      # 用户合同 user-contract/v1
    source-manifest.schema.json    # 来源清单 source-manifest/v1
    canon.schema.json              # 事实账本 canon/v1
    reference-registry.schema.json # 参考权责 reference-registry/v1
    asset-registry.schema.json     # 资产注册 asset-registry/v1
    decision.schema.json           # 决策日志 decision/v1（JSONL 逐条）
    artifact.schema.json           # 产物清单 artifact/v1
    review-report.schema.json      # 统一评审 review-report/v2
    execution-record.schema.json   # 执行记录 execution-record/v1
    capability-registry.schema.json# 能力注册 capability-registry/v1
    capability-request.schema.json # DICI 能力请求 capability-request/v1
    capability-resolution.schema.json # DICI 解析结果 capability-resolution/v1
    capability-catalog.schema.json # DICI 能力目录 capability-catalog/v1
    skill-interface.schema.json    # 功能 Skill 契约 skill-interface/v1
    capability-evidence.schema.json# 能力证据 capability-evidence/v1
```

## 核心概念

- **creative_project.json**（项目根索引）：只存路径与状态，不复制领域计划正文。`primary_domain` 唯一，`supporting_domains` 多个；路径一律相对项目根，禁止绝对路径。
- **user-contract**：用户需求权威。`hard` 约束不可被任何 Agent 降级；`quality_goal` 可取舍但必须记录 Decision；偏好冲突必须向用户说明；合同改动 `contract_version += 1` 且下游产物变 `stale`。
- **canon**：事实账本。`source_fact/user_fact/verified_observation` 必须有来源；`safe_inference` 保持推断标记；`creative_proposal` 不得伪装原著；被纠正的条目置 `superseded` 保留历史。
- **reference-registry**：逐维参考权责（identity/face/hair/costume/…/text_overlay 各自声明 `authoritative/reference_only/inspiration_only/forbidden/not_provided`）。冲突按维度解决：用户逐维指定 > 媒体被指定的维度权威 > 已批准 Canon > 领域导演创作。`authoritative` 维度禁止被 Prompt 措辞覆盖。
- **asset-registry**：canonical 与 variant 分离；canonical 文件禁止原位覆盖；哈希与路径不匹配即 `stale`，不得静默继续。
- **review-report**：`reviewer_type=self_review` 不满足独立评审门；`NOT_RUN` 永不解释为 PASS。
- **execution-record / capability-registry**：只有 `verified` 能力可自动执行；`unknown` 状态先查询原任务，禁止盲目重复提交；429 按用户策略停止，不静默换 Provider。
- **DICI（`core/abstraction/`）**：导演与功能 Skill 之间的能力语义层。它只登记“要什么能力、哪个实现能做、缺什么”，不写领域计划正文、不写 `build-config`、不替代 `model-plan` 或 Runner 合同。状态按 `references/capability-abstraction/status-semantics.md` 的四维表达，执行生命周期仍留在 `execution-record`。

## 工具

```bash
# 初始化项目骨架（--dry-run 只报告；已存在 task/ 则拒绝）
python tools/init_creative_project.py --root task/my-project \
    --domain drama --supporting-domains asset,audio --title "Episode 01" [--dry-run]
```

`creative_project.json` 与资产注册按对应 schema 直接写；阶段交付边界经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查（格式 PASS 不等于阶段 PASS）；不要调用不存在的 `final_format.py check` 或 `gate.py check`，也不要绕过 h3av 直接调内部模块。

错误码族：`E_SCHEMA_*`（结构）、`E_ID_*`（重复 ID）、`E_REF_*`（路径/引用不存在）、`E_HASH_*`（哈希不符）、`E_TIME_*`（时间字段）、`E_FILE_*`/`E_CYCLE_*`（资产文件/变体环）；`N_*` 与 `W_*` 为不阻断的提示。

## 边界（不允许发生的事）

- Core 不把舞蹈、短剧、Galgame、游戏塞进同一领域 Schema；领域计划由各领域 Skill 自己定义。
- Core 不引入数据库、向量库、Embedding、Reranker；第一版就是项目工作区里的 JSON/JSONL 文件。
- Core 不替代 `project.json`（Runner）、`galgame.json`（VN）、舞蹈现有产物；只通过 `execution_refs` 引用它们。
- DICI 不取代 Core、领域计划、`model-plan`、`build-config` 或 `compiled-execution-context`；它只做能力语义的统一入口和缺口报告。
- Python 校验器只做确定性检查，不做审美裁判。

