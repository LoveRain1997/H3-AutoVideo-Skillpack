# H3 AutoVideo 项目入口

处理 H3 创作、改编、提示词或生成任务时，先打开 [唯一根 Skill](SKILL.md)，确定交付目标和路线；不要仅凭技能名称或历史对话直接写提示词。开发和测试仓库代码时直接按改动范围工作。

对已有视频工程，先用 `python scripts/h3av.py inspect --project P` 确认路线、工程配置与阶段。P 代表用户的工程根目录。遵守用户限定的交付范围，查看、设计、写提示词和执行生成分别处理。

1. 创作或恢复任务先 `python scripts/h3av.py task next P --json`。先读取首屏 agent_head，输出截断用其 section_queries 单独取 recovery/sources/repair/capabilities/review；再核对 recovery_context 中当前工程要求及素材权责，补读缺失范围与实际母稿；再使用 stage_context 中当前专业原文，按 continue_command 补齐未完成核心资料；先读 focus_sources 对应适用专业规则，再按实际需要读取其他详情；原文使用 reading page --text --max-lines 60 并按游标续读，不以 head_limit 截取代替完整适用条款。`reading open --stage` 默认返回正文并登记来源。不要用 --metadata-only 或回执替代阅读。将用户要求、素材职责和选定技法落实到设计和每段提示词。
2. 在设计、提示词、构建和执行前，用同一 CLI 的 `check --project P --stage 阶段` 核对产物。遇到阻断，按反馈修复对应来源。当前 AI 亲自完成实际 G1/G2/G3 语义审查，已有宿主原生独立能力才按需复核；无独立能力直接自审并如实标记。不得为执行 Skill 寻找其他 AI、CLI、模型缓存或凭据。 生成参考截图只由时间轴和 Python/FFmpeg 处理：预选最多9个源 Job 本地时间点，合成一个软参考，不要求 AI 打开任何截图、宫格或执行图像识别，不自动锁定下一段。
3. 用户只要求查看时使用 `inspect`。需要静态执行前检查时使用 `run --project P --preflight-only`。仅在用户授权生成时进入 `project run P`。具体分支和可调整的参数见 [使用教程](USAGE.md)。
