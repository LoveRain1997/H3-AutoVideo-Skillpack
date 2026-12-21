# H3 AutoVideo 项目入口

**图片权限**　所有生图、重绘和分镜预演只走本机 ComfyUI 或本机 Tela 的已支持路线。禁止在线生图、宿主自带云生图工具、远程 API、代理转发及云端回退。本地不可用就保留提示词和待执行状态，不上传素材。默认由用户查看本地图并反馈；AI 不打开、预览、反推或识别图片，也不委派其他模型看图。仅用户明确要求 AI 查看时，主窗口按指定图片和目的读取。提供路径、授权生成、要求自检或授权一次读图均不代表授权其他读图。脚本本地校验格式、哈希、拼版和授权生成的素材输入照常执行。提示词独立审核始终只读文字。

处理 H3 创作、改编、提示词或生成任务时，先打开 [唯一根 Skill](SKILL.md)，确定交付目标和路线；不要仅凭技能名称或历史对话直接写提示词。开发和测试仓库代码时直接按改动范围工作。

对已有视频工程，先用 `python scripts/h3av.py inspect --project P` 确认路线、工程配置与阶段。P 代表用户的工程根目录。遵守用户限定的交付范围，查看、设计、写提示词和执行生成分别处理。

1. 创作或恢复任务先 `python scripts/h3av.py task next P --json --brief`。先读取首屏 agent_head，按 section_queries 取 recovery 和 sources，再按需取 repair/capabilities/review；再核对 recovery_context 中当前工程要求及素材权责，补读缺失范围与实际母稿；再使用 stage_context 中当前专业原文，按 continue_command 补齐未完成核心资料；先读 focus_sources 对应适用专业规则，再按实际需要读取其他详情；原文使用 reading page --text --max-lines 60 并按游标续读，不以 head_limit 截取代替完整适用条款。`reading open --stage` 默认返回正文并登记来源。不要用 --metadata-only 或回执替代阅读。将用户要求、素材职责和选定技法落实到设计和每段提示词。
2. 在设计、提示词、构建和执行前，用同一 CLI 的 `check --project P --stage 阶段` 核对产物。遇到阻断，按反馈修复对应来源。舞蹈/短剧 G1 主窗口自审，G2/G3 按 `core/quality/prompt-self-audit.md` 与 `core/quality/review-protocol.md` 交宿主独立子代理或独立会话，缺独立能力时记 `NOT_RUN`（已审但独立性无法验证记 `UNVERIFIED`），不得放行。短剧真实分镜预演只适用于 `AGENT_ROUTE_GUIDE.md` 规定的执行范围（`generate` 短剧构建后、视频生成前），按 `IMAGE_GEN.md` 经已注册图片引擎适配层完成全部计划镜头真实预演、纯图宫格与 `approve` 签发 `task/storyboard-preview.json`；`design_only` / `prompts` 不强制且不启动引擎，用户明确要求图片预览时按授权范围执行。其他路线按根 Skill 的审核合同。不得为执行 Skill 寻找其他 AI、CLI、模型缓存或凭据。运行时软参考截图由时间轴和 Python/FFmpeg 生成，属于既有软参考机制，按 `FIXED_PIPELINE.md` 处理；短剧生成前的真实分镜预演属于另一项产物合同，按 `IMAGE_GEN.md` 做视觉确认，两类图片用途不同、规则各自适用。
3. 用户只要求查看时使用 `inspect`。需要静态执行前检查时使用 `run --project P --preflight-only`。仅在用户授权生成时进入 `project run P`。具体分支和可调整的参数见 [使用教程](USAGE.md)。

## 开发与入库标准

- 创作任务不修改 Skill、测试、执行回执或校验器来绕过失败。仓库开发先核对工作树及上游，保留用户与其他任务的改动。不要把本地路径、工程素材、凭据、临时脚本或执行日志加入分发。
- 每个作品一个主责导演，以 `core/quality/route-units.json` 的 director 为准。专业能力写回所属母稿。新增 Skill 需说明独立交付物、触发条件、消费者及复用现有模块不足的原因。保持 DICI、阅读来源、真实执行入口和安装清单一致。
- 确定性工程操作优先扩展现有 h3av 命令、编译器或 Schema。批处理应支持只读预览、局部恢复、结构化失败和重复执行，自动处理安全派生，遇到意图或授权缺口停止。不要让 AI 手填可推导字段、计算哈希、伪造审查或重复维护工程副本。
- 每条规则只有一处权威。删除已由程序接管的旧操作。运行资料写触发、输入、选择依据、动作和失败去向，开发记录与基准放 reports 或版本历史。按需专业知识保留原文和出处，入口按命中范围引用。艺术建议解释机制与取舍，安全、用户锁定、权限、真实证据及不兼容条件才设硬约束。
- 入库前检查新增依赖、默认阅读成本、旧工程、安装同步与真实消费者。验收说明应指出减少的手工操作、剩余授权点、测试与未验证项。不可删失败用例、弱化审核或用无依据的例外换取通过。
- 新分发文件先纳入 Git 跟踪，再运行 `python scripts/h3av.py manifest`。提交前执行 `python scripts/h3av.py knowledge check --repo`、`python scripts/h3av.py manifest --check`、`python -X utf8 -B -m unittest discover -s tests`、`python scripts/h3av.py test` 和 `git diff --check`。CI 复核入库合同。发布结论区分静态检查、集成回归和真实模型验收。

## 执行成本入库要求

优先复用 `task advance`、`project apply` 与现有编译器。设计资料可集中提交，工程字段由程序派生，专用临时脚本只用于确无现成能力的分析或开发。阶段入口应返回停止原因、受影响范围和下一步，详细输出按需取。局部修改先用 `check --changed`，再做必要的阶段校验。知识按来源指纹和会话已读范围复用，不能用登记替代阅读。

新增脚本、子进程、工程产物或重复校验时，说明消费者和无法复用的原因。默认保留母稿、正式合同与不可重建证据；可重建内容按需派生。验证缓存须覆盖实际输入、实现及依赖，无法证明有效就重验。不得缓存授权或语义结论替代复核。用 `metrics --repo` 与 `metrics --project P` 对照调用、输出和代码成本，并覆盖失败、重复执行、旧工程与回滚。
