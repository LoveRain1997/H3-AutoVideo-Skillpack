# H3 AutoVideo 兼容入口

首次进入先读根 [SKILL.md](SKILL.md)，由它识别创作任务与业务路线。维护仓库代码、文档或 Skill 时先读 [AGENTS.md](AGENTS.md) 与 [项目设计纲领](PROJECT_PRINCIPLES.md)；纯创作任务不需要加载开发纲领。创作模式只改导演母稿、创作数据与原生提示词并调用公共 CLI，禁止改公共 Python/Schema/校验器/测试换取 PASS 或伪造回执（完整权限边界表见 `AGENTS.md`）；发现公共缺陷时报告可复现步骤与影响，交开发任务修复。

已有工程用 `python scripts/h3av.py inspect --project P` 查看；推进用 `python scripts/h3av.py task advance P --json`，只读查询阶段与来源用 `task next P --json --brief`，按返回的 `task`、`section_queries` 与当前阶段来源继续。生成起点的首帧准备与跨段承接按 [首帧准备合同](references/entry-preparation.md) 和当前任务来源执行。

业务选择与交付范围见 [路线表](AGENT_ROUTE_GUIDE.md)。运行、恢复、配置与排障见 [使用教程](USAGE.md)、[工作区生命周期](PROJECT_WORKSPACE.md) 和 [排障手册](TROUBLESHOOTING.md)。私人资料层见 [私人资料层](PRIVATE_LAYER.md)。