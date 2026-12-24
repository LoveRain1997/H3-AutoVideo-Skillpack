# H3 AutoVideo 项目入口

**开发仓库前必须先遵守 [PROJECT_PRINCIPLES.md](PROJECT_PRINCIPLES.md)（项目设计纲领）**：任何开发、修复、重构、文档整理和功能扩展都先按其中的 AI/脚本职责边界、最小产物原则与“开发前自检”执行；本文件补充入口与操作标准，不重复维护设计哲学。创作任务按根 [SKILL.md](SKILL.md) 执行，不需要加载该纲领。

**图片权限** 以根 [SKILL.md](SKILL.md) 的「图片权限」为唯一权威；本地生图、读图授权与例外边界不在其他入口重复维护。

处理 H3 创作、改编、提示词或生成任务时，先打开 [唯一根 Skill](SKILL.md)，确定交付目标和路线；不要仅凭技能名称或历史对话直接写提示词。开发和测试仓库代码时先遵循 [PROJECT_PRINCIPLES.md](PROJECT_PRINCIPLES.md)，再按改动范围工作。

对已有视频工程，先用 `python scripts/h3av.py inspect --project P` 确认路线、工程配置与阶段。P 代表用户的工程根目录。遵守用户限定的交付范围，查看、设计、写提示词和执行生成分别处理。

1. 日常推进优先 `python scripts/h3av.py task advance P [--until STAGE] [--file 设计输入.json] --json`；停止结果中的 `task` 已包含目标、必要上下文、所需产物与命令，按 `stop_reason` 处理即可，不再重复查询 `task next`。首次或恢复需要只读检查时，用 `task next P --json --brief` 读取首屏 agent_head，再按 section_queries 取 recovery 和 sources，再按需取 repair/capabilities/review；核对 recovery_context 中当前工程要求及素材权责，补读缺失范围与实际母稿；再使用 stage_context 中当前专业原文，按 continue_command 补齐未完成核心资料；先读 focus_sources 对应适用专业规则，再按实际需要读取其他详情；原文使用 reading page --text --max-lines 60 并按游标续读，不以 head_limit 截取代替完整适用条款。`reading open --stage` 默认返回正文并登记来源。不要用 --metadata-only 或回执替代阅读。将用户要求、素材职责和选定技法落实到设计和每段提示词。
2. 在设计、提示词、构建和执行边界交给同一 CLI 的 `task advance` 自动检查产物；只有独立诊断才手动用 `check --project P --stage 阶段`。遇到阻断，按 `task` / `repair_context` 修复对应来源。舞蹈/短剧 G1 主窗口自审，G2/G3 按 `core/quality/prompt-self-audit.md` 与 `core/quality/review-protocol.md` 交宿主独立子代理或独立会话，缺独立能力时记 `NOT_RUN`（已审但独立性无法验证记 `UNVERIFIED`），不得放行。短剧真实分镜预演只适用于 `AGENT_ROUTE_GUIDE.md` 规定的执行范围（`generate` 短剧构建后、视频生成前），按 `IMAGE_GEN.md` 经已注册图片引擎适配层自动完成全部计划镜头真实预演、纯图拼版、机器检查与 `task/storyboard-preview.json` 自动登记（无需 `approve` 或人工确认等待）；`design_only` / `prompts` 不强制且不启动引擎，用户明确要求图片预览时按授权范围执行。推进流程会自动准备静帧文本包与只读预览计划（`storyboard.auto`），不会自动生成图片。其他路线按根 Skill 的审核合同。不得为执行 Skill 寻找其他 AI、CLI、模型缓存或凭据。运行时软参考截图由时间轴和 Python/FFmpeg 生成，属于既有软参考机制，按 `FIXED_PIPELINE.md` 处理；短剧生成前的真实分镜预演属于另一项产物合同，按 `IMAGE_GEN.md` 做机器检查与自动登记，两类图片用途不同、规则各自适用。
3. 用户只要求查看时使用 `inspect`。需要静态执行前检查时使用 `run --project P --preflight-only`。仅在用户授权生成时进入 `project run P`。具体分支和可调整的参数见 [使用教程](USAGE.md)。

## 开发与入库标准

> 设计哲学与根因判断以 [PROJECT_PRINCIPLES.md](PROJECT_PRINCIPLES.md) 为最高原则；以下为具体操作与入库标准。

- 创作任务不修改 Skill、测试、执行回执或校验器来绕过失败。仓库开发先核对工作树及上游，保留用户与其他任务的改动。不要把本地路径、工程素材、凭据、临时脚本或执行日志加入分发。
- 每个作品一个主责导演，以 `core/quality/route-units.json` 的 director 为准。专业能力写回所属母稿。新增 Skill 需说明独立交付物、触发条件、消费者及复用现有模块不足的原因。保持 DICI、阅读来源、真实执行入口和安装清单一致。
- 确定性工程操作优先扩展现有 h3av 命令、编译器或 Schema。批处理应支持只读预览、局部恢复、结构化失败和重复执行，自动处理安全派生，遇到意图或授权缺口停止。不要让 AI 手填可推导字段、计算哈希、伪造审查或重复维护工程副本。
- 每条规则只有一处权威。删除已由程序接管的旧操作。运行资料写触发、输入、选择依据、动作和失败去向，开发记录与基准放 reports 或版本历史。按需专业知识保留原文和出处，入口按命中范围引用。艺术建议解释机制与取舍，安全、用户锁定、权限、真实证据及不兼容条件才设硬约束。
- 入库前检查新增依赖、默认阅读成本、旧工程、安装同步与真实消费者。验收说明应指出减少的手工操作、剩余授权点、测试与未验证项。不可删失败用例、弱化审核或用无依据的例外换取通过。
- 新分发文件先纳入 Git 跟踪，再运行 `python scripts/h3av.py manifest`。提交前执行 `python scripts/h3av.py knowledge check --repo`、`python scripts/h3av.py manifest --check`、`python -X utf8 -B -m unittest discover -s tests`、`python scripts/h3av.py test` 和 `git diff --check`。CI 复核入库合同。发布结论区分静态检查、集成回归和真实模型验收。

## 执行成本入库要求

优先复用 `task advance`、`project apply` 与现有编译器。设计资料可集中提交，工程字段由程序派生，专用临时脚本只用于确无现成能力的分析或开发。日常推进以 `task advance` 为唯一主入口：CLI 自动完成确定性提交、派生、阶段检查、上下文准备、短剧音频合同/方向只读探测（`audio_direction.auto`）、能力事实刷新与决策成立后的配置生成，以及短剧 generate 的分镜静帧包与只读预览计划（`storyboard.auto`），直到创作、独立审核或用户授权节点才停止；结果中的 `task` 直接可用，不再要求额外 `task next`。阶段入口应返回停止原因、受影响范围和下一步，详细输出按需取。局部修改先用 `check --changed`，再做必要的阶段校验。知识按来源指纹和会话已读范围复用，不能用登记替代阅读。

新增脚本、子进程、工程产物或重复校验时，说明消费者和无法复用的原因。默认保留母稿、正式合同与不可重建证据；可重建内容按需派生。不引入通用执行缓存，先消除重复工作。不得缓存授权或语义结论替代复核。用 `metrics --repo` 与 `metrics --project P` 对照调用、输出和代码成本，并覆盖失败、重复执行、旧工程与回滚。

1. 每项事实只有一个权威来源，派生结果不回写创作母稿。
2. 先删除无消费者的流程，再考虑优化。
3. 复用已有命令和合同，新增抽象须证明有独立职责。
4. CLI 只解析参数与展示，内部函数直接传结构化结果。
5. 跨解释器、工具隔离及真实执行才保留必要进程边界。
6. 查询只读，推进显式写入，同一阶段不重复编译。
7. 同轮输入未变才共享相同检查，写入后重验受影响项。
8. 脚本派生工程字段，AI 负责创作、取舍与语义审核。
9. 哈希只证明内容绑定，迁移和自审不得冒充独立调用。
10. 对照旧工程输出、返回码、文件变化与调用次数，失败仍须可定位和恢复。
