# H3 AutoVideo 项目入口

**开发仓库前必须先遵守 [PROJECT_PRINCIPLES.md](PROJECT_PRINCIPLES.md)（项目设计纲领）**：任何开发、修复、重构、文档整理和功能扩展都先按其中的 AI/脚本职责边界、最小产物原则与“开发前自检”执行；本文件只维护仓库开发与入库规范，不重复创作流程。

**入口职责**　创作路线、阶段推进、知识阅读、图片权限和审核合同分别以 [SKILL.md](SKILL.md)、[知识使用协议](references/agent-knowledge-use-protocol.md)、[IMAGE_GEN.md](IMAGE_GEN.md)、[审核政策](REVIEW_POLICY.md) 与 [路线表](AGENT_ROUTE_GUIDE.md) 为准。操作命令沿用 `inspect --project P`、`task advance P --json`、`run --project P --preflight-only`、`project run P`。阶段资料按需读取，正常推进无需登记阅读回执。

## 开发模式与创作模式权限边界

| 维度 | 创作模式（使用 Skillpack 创作作品） | 开发模式（维护本仓库） |
|---|---|---|
| 入口与上下文 | 根 `SKILL.md` + 当前路线命中的专业资料；不默认加载 `PROJECT_PRINCIPLES.md` | `AGENTS.md` + `PROJECT_PRINCIPLES.md` + 相关源码、Schema 与测试 |
| 允许修改与调用 | 导演母稿 `task/director-manuscript.md`（自然语言，唯一艺术权威）、路线创作执行数据、原生提示词 `prompts/*.md`、按需资产声明与参考绑定；调用公共 CLI（日常 `task advance`） | 公共 Python、Schema、校验器、构建器、模板与规范文档；修复须先迁消费者、补测试，不在项目侧打补丁 |
| 始终禁止 | 禁止修改公共 Python、公共 Schema、校验器或测试来换取 PASS；禁止手工伪造执行回执、审核回执、阅读回执或手填哈希冒充真实证据；正常创作新增临时 Python 代码行数为 0；未经授权禁止 commit/push 公共仓库，禁止把绕过阻断的临时改动直接推为公共更新 | 禁止删除失败用例、弱化审核或用无依据例外换通过；禁止把本机路径、用户素材、凭据、运行日志纳入分发；保留工作树中用户与其他任务未提交的改动 |
| 发现公共缺陷时 | 停止绕过，向开发任务报告可复现步骤、最小输入、当前影响（受阻命令/环节与表现）与建议修复方向，由开发任务修复公共代码后再继续 | 核实源码与调用链，定位根因修复公共模块并补回归测试 |

两种模式下均不执行 `git commit` / `git push` 或回退他人改动，除非用户明确授权。

## 开发与入库标准

> 设计哲学与根因判断以 [PROJECT_PRINCIPLES.md](PROJECT_PRINCIPLES.md) 为最高原则；以下为具体操作与入库标准。

- 开发模式与创作模式的权限边界见上表；创作任务不得通过改公共代码、Schema、测试、执行回执或校验器绕过失败。仓库开发先核对工作树及上游，保留用户与其他任务的改动。不要把本地路径、工程素材、凭据、临时脚本或执行日志加入分发。
- 每个作品一个主责导演，以 `core/quality/route-units.json` 的 director 为准。专业能力写回所属母稿。新增 Skill 需说明独立交付物、触发条件、消费者及复用现有模块不足的原因。保持 DICI、阅读来源、真实执行入口和安装清单一致。
- 确定性工程操作优先扩展现有 h3av 命令、编译器或 Schema。批处理应支持只读预览、局部恢复、结构化失败和重复执行，自动处理安全派生，遇到意图或授权缺口停止。不要让 AI 手填可推导字段、计算哈希、伪造审查或重复维护工程副本。正常创作项目的临时 Python 与新增代码行数指标为 0（见 [项目设计纲领](PROJECT_PRINCIPLES.md) §3.2）；若创作链反复需要临时脚本或手填机械字段，回到公共 CLI/编译器补根因能力，不在项目侧堆补丁。创作认知十原则的唯一完整表述见 [项目设计纲领](PROJECT_PRINCIPLES.md) §3.1；架构最高裁决口径见同文件 §3.3，知识治理与语义检索原则见 §4.1，Provider 官方能力适配口径见 §6.2。
- 每条规则只有一处权威。删除已由程序接管的旧操作。运行资料写触发、输入、选择依据、动作和失败去向，开发记录与基准放 reports 或版本历史。按需专业知识保留原文和出处，入口按命中范围引用。艺术建议解释机制与取舍，安全、用户锁定、权限、真实证据及不兼容条件才设硬约束。
- 入库前检查新增依赖、默认阅读成本、旧工程、安装同步与真实消费者。验收说明应指出减少的手工操作、剩余授权点、测试与未验证项。不可删失败用例、弱化审核或用无依据的例外换取通过。
- 新分发文件先纳入 Git 跟踪，再运行 `python scripts/h3av.py manifest`。提交前执行 `python scripts/h3av.py knowledge check --repo`、`python scripts/h3av.py manifest --check`、`python -X utf8 -B -m unittest discover -s tests`、`python scripts/h3av.py test`、`python tools/doc_drift.py` 和 `git diff --check`。完整 unittest 需要 Pillow、PyYAML、pypinyin（依赖清单见 `config/requirements-test.txt` 与 `config/requirements-gate.txt`）；缺依赖会让相关用例报错或退化为弱校验，不能算通过。CI 复核入库合同。发布结论区分静态检查、集成回归和真实模型验收。

## 执行成本入库要求

优先复用 `task advance`、`project apply` 与现有编译器。设计资料可集中提交，工程字段由程序派生，专用临时脚本只用于确无现成能力的分析或开发。日常推进以 `task advance` 为唯一主入口：CLI 自动完成确定性提交、派生、阶段检查（从上次有效的 gate 停点按变更范围续查）、上下文准备、短剧音频合同/方向只读探测（`audio_direction.auto`，在 design / prompts 阶段或显式 `--details` / `--section capabilities` 时提供）、能力事实刷新与决策成立后的配置生成，以及按需正式视觉资产需求提示（默认不生图，仅显式 `lineart_keyframes` / 通用资产请求的 `keyframe` / `action_previsualization.required` 触发；统一经通用 `assets needs → produce → fulfill` 生产登记绑定），直到创作、按需独立审核（仅用户要求或明确开启时）或用户授权节点才停止；结果中的 `task` 直接可用，不再要求额外 `task next`。导演执行映射用 `task reconcile [--write]` 单独诊断。阶段入口应返回停止原因、受影响范围和下一步，详细输出按需取。局部修改先用 `check --changed`，再做必要的阶段校验。知识按来源指纹和会话已读范围复用，不能用登记替代阅读。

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
