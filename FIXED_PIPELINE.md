# FIXED_PIPELINE —— 执行顺序与操作边界

本文件只描述视频工程从理解需求到实际出片的**执行顺序与操作边界**；不定义产物合同、审核政策、目录结构或知识加载规则。产物以 [route-units.json](core/quality/route-units.json) 为准，审核以 [REVIEW_POLICY.md](REVIEW_POLICY.md) 与 [review-protocol.md](core/quality/review-protocol.md) 为准，工程结构见 [PROJECT_SCAFFOLD.md](PROJECT_SCAFFOLD.md)，生命周期见 [PROJECT_WORKSPACE.md](PROJECT_WORKSPACE.md)。

## 总原则

- **先理解再创作**：先确认用户目标、素材、范围与授权；信息不足先问，不扫描磁盘、不翻历史工程猜素材。
- **创作与工程分工**：AI 负责导演、编舞、剧本、表演、分镜、提示词与艺术判断；CLI/Python 负责时间码、切片、工作流构建、文件哈希、调度、恢复与合并。
- **按范围执行**：用户只要设计、提示词或技术检查时，不启动构建/引擎；实际生成必须获得明确授权。
- **根因修复**：提示词、设计、参考权责、引擎能力问题分别在所属层修复；不通过改校验器或伪造回执绕过失败。

## 执行顺序

1. **Intake**：识别业务路线与交付范围，确认素材路径、结构参数（视点、参考权责、画幅、单段上限等）和必要授权；用现有路线 Skill 与 `task advance` 推进（`task next` 只读查询当前阶段来源）。
2. **Design**：在主责导演 Skill 下完成该路线需要结构化设计（导演构思、编舞、分镜、剧情、动作迁移计划等）与参考映射；按需获取专业知识，不要求通读无关知识库。
3. **Prompts**：基于设计权威编写实际模型提示词 `prompts/*.md`；需要多段连续性时按引擎真实能力规划分窗与接缝。
4. **Build**：通过现有 `h3av build --project P` 由 Skillpack 共享构建模块生成或更新 `project.json`、工作流配置与执行策略；禁止项目内脚本副本和手工编辑 `project.json`。
5. **Preflight**：用 `h3av check` / `h3av run --preflight-only` 检查当前阶段合同、参考绑定、能力与运行条件；阻断项按其位置修复。
6. **Generate**：仅在用户明确授权后执行 `h3av run --project P`（或试片等价命令）。跨轮次长任务使用现成 CLI 的独立进程/断点续跑能力；运行中先读 `run.pid`、`run.log`、状态与输出，禁止重复提交。
7. **Finish**：按引擎约定停止服务、收尾与合并；检查实际产物与失败段恢复情况。技术通过、艺术验收与实际成片观看分别报告，不互相替代。

## 关键边界

- 引擎在进入可执行设计前由能力事实与用户约束确定并锁定；普通生成优先使用能力匹配的默认路径，跨 Job 同步音画延续、多节点后处理等按引擎真实能力选择，不静默切换引擎。
- 修改提示词、参考或分段后通过共享构建重新生成执行配置；已完成段与状态复用按现有恢复合同执行，不建立新旧两套骨架或兼容回退。
- 运行参数的优先级、Tela 窗口合同与服务收尾规则以 `USAGE.md`、`skills/python-script-generator/references/tela-engine.md` 和现有 Runner/CLI 实现为准。
- 不把单次排查经验升格为固定艺术规则；不新增重复产物、项目级报告或替代执行入口。