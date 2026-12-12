# Capability abstraction

DICI（Director Intent & Capability Interface）的规则文档。

- `capability-taxonomy.md`：六类能力与命名规则。
- `skill-contract.md`：功能 Skill 的六问契约与接入方式。
- `director-interface.md`：导演如何写能力请求，硬要求与降级边界。
- `execution-boundary.md`：AI、脚本、Runner 各做什么。
- `status-semantics.md`：四维能力状态与执行生命周期的区分。
- `capability-audit.md`：0.27.0 全仓能力盘点、19 Skill / 76 工具归属与缺口。

实现入口：

- `core/abstraction/capability-catalog.json`
- `core/schemas/capability-request.schema.json`
- `core/schemas/capability-resolution.schema.json`
- `tools/capability_engine.py`
- `python scripts/h3av.py capability ...`

DICI 不取代 `core/`、领域计划、`model-plan` 或 `build-config`；它把“导演要什么能力”与“底层怎么实现”分开。
