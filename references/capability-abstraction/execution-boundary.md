# 执行边界

DICI 的目标不是让 AI 少做事，而是让 AI 只做该做的判断，把确定性工作交给脚本。

## AI 负责的权威产物

- `domain plan`：舞蹈、短剧、Galgame 的创作计划；
- `reference-map`：素材职责、参考权威、生效范围；
- `capability-requests`：需要哪些能力、多硬、吃什么、产出什么；
- 模型决策：在给定 Profile 和硬需求下选哪条模型路线；
- H3 prompts：按真实模型要求写好的可执行提示词。

AI 仍然判断怎么拍、怎么跳、人物怎么表演、镜头怎么接。脚本不替代这些判断。

## 脚本自动派生

- `capability-resolution.json`：能力请求 → 已登记实现/缺失能力；解析时读取工程锁定的引擎与 `continuity_capabilities` 事实，条件能力按引擎投影，不做引擎中立的乐观判断；
- `model-plan-resolution.json`：模型选择的解析与校验结果；
- `build-config.json`：由 `h3av config generate` 生成；存在 `capability-requests.json` 时，生成器读取 `capability-resolution.json`，`hard_blocked=true` 或引擎不一致会直接失败，并把已选实现写进 `build-config.source.json` 追溯；
- `project.json`：工程事实与资产清单；
- `workflow*.api.json` / Tela 实际参数；
- `parameter-snapshot.json`。

`build-config` 禁止手写、手改。AI 只能提供工程事实、`model-plan` 和已确认的能力请求。

## Runner 负责

- 校验输入和配置；
- 加载模型与资源；
- 逐 Job 执行；
- 模型切换；
- 合并、字幕、产物记录；
- 写执行证据。

Runner 不参与创意裁决，也不在失败时擅自缩小用户要求。

## 工作流分析的位置

`workflow-adapter` / `cf-workflow-analyzer` 是**执行适配层的工作流分析功能**，不是导演必须学习的工作流配置知识。

导演只需要说：

> 这段需要人物参考图、音频条件和视频输出。

工作流分析负责找到实际节点映射；脚本负责验证映射是否正确。找不到映射时，明确报告缺少实现能力，不让导演自己编造节点号。

## 失败时

- 硬要求无法兑现：返回 `blocked`，指出缺失能力，不生成降级成品；
- 只有派生路径：返回 `needs_derivation`，先派生再复检；
- 证据不足：返回 `unknown`，不得当成可用或不可用；
- 政策未确认：返回 `needs_confirmation`，不得静默执行；
- 偏好要求无法满足：可 `degraded`，但必须在解析结果和用户说明中写明降级点。

## 追溯链

每次执行至少保留：

```
导演意图 → capability-request → capability-resolution → 功能 Skill 产物
→ model-plan → build-config → Runner 运行参数 → 真实产物 → 审查证据
```

任何一环缺失，都不能声称“已按导演意图完成”。
