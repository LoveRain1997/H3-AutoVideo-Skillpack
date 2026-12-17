# H3 AutoVideo 兼容入口

舞蹈、短剧的每个生成起点须先作首帧准备决策，见 [首帧准备合同](references/entry-preparation.md)。缺项由现有 design check 点名；不强制每段重新构图或生图；全片开场可重点设计，后续优先承接。后续非继承策略须记录跨段权衡 `boundary_tradeoff`，不得使动作或剧情割裂。


首次进入请读根 [SKILL.md](SKILL.md)。已经读取根 Skill 时直接按当前任务继续。已有视频工程从 `python scripts/h3av.py inspect --project P` 恢复。仅查看在此结束。

新视频工程或恢复创作执行 `python scripts/h3av.py task next P --json`，先看 agent_head 的动作、必读原文与 section_queries，再获取当前阶段核心原文；截断时单独查分区，原文用 reading page --text --max-lines 60 按游标续读；`reading open --stage` 默认同时返回正文及登记来源。专业详情用 reading plan/page 按需查。旧全文回执已退役，按根 Skill 重登记。资料读取不能替代阶段产物、授权和独立审核。

私人库初始化、经验检索和保存授权见 [私人资料层](PRIVATE_LAYER.md)。

此前本文件的一至六节、业务触发条件和规则对照保存在 [分路线细则](AGENT_ROUTE_GUIDE.md)。查阅旧章节时使用原章节名。实际运行分支与可改参数见 [使用教程](USAGE.md)。
