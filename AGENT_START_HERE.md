# H3 AutoVideo 兼容入口

舞蹈、短剧的每个生成起点须先作首帧准备决策，见 [首帧准备合同](references/entry-preparation.md)。缺项由现有 design check 点名；不强制每段重新构图或生图；全片开场可重点设计，后续优先承接。后续非继承策略须记录跨段权衡 `boundary_tradeoff`，不得使动作或剧情割裂。


首次进入请读根 [SKILL.md](SKILL.md)。已经读取根 Skill 时直接按当前任务继续。已有视频工程从 `python scripts/h3av.py inspect --project P` 恢复。仅查看在此结束。

新视频工程或恢复创作优先执行 `python scripts/h3av.py task advance P [--until STAGE] [--file 设计输入.json] --json`：停止结果中的 `task` 已带当前目标、必要来源上下文、所需产物和下一步命令，按 `stop_reason` 处理。只读恢复或补读长文时执行 `python scripts/h3av.py task next P --json --brief`，先看 agent_head 的动作和交付物，按 section_queries 获取 recovery 和 sources，再按需取其他分区，原文用 reading page --text --max-lines 60 按游标续读；`reading open --stage` 默认同时返回正文及登记来源。专业详情用 reading plan/page 按需查。资料读取不能替代阶段产物、授权和独立审核。

私人库初始化、经验检索和保存授权见 [私人资料层](PRIVATE_LAYER.md)。

业务选择与交付范围见 [路线表](AGENT_ROUTE_GUIDE.md)。实际运行分支与可改参数见 [使用教程](USAGE.md)。

维护仓库代码、文档或 Skill 时，先读 [AGENTS.md](AGENTS.md) 与 [项目设计纲领](PROJECT_PRINCIPLES.md)（纯创作不需要加载）。
