---
name: python-script-generator
description: Use the fixed H3 CLI, config generator, build template and Runner. Compile verified job facts and capability decisions into actual engine-specific workflows without inventing mappings or switching engines.
---

# 统一构建与执行

## 阶段执行卡

仅适用于交付范围包含构建或执行的 H3 视频工程；纯设计、提示词、Galgame 不进入此流程。

1. 使用工程实际引擎锁、Job 模式、导演能力请求/解析、model-plan、逐 Job 决策及参考映射。不能为执行而擅自修改艺术设计、换引擎、降级模型或忽略授权。先按当前能力决策 CLI 检查实际选择、依赖和比较结果。
2. CF 读取真实 API 工作流，沿有效输出链分析节点、参数、参考槽及共享控制；通过现有 workflow-adapter 产生必要派生，验证悬空引用、依赖与真实连接。不得凭节点名、旧示例编号猜映射，不在 Runner 运行时偷偷修图。Tela 使用已选模式对应的包内模板和原生参数，不要求用户提供 CF 工作流。
3. 交付工程事实（段清单、prompt、实际参考图/音频、模型计划、能力决策、CF 分析映射）；用 `python scripts/h3av.py config generate P --write` 生成 task/build-config.json 与来源证据。禁止手写配置、project.json 或修改 task/build.py / run_all.py；参数修改走现有 CLI。
4. 使用统一 h3av build/check 编译实际图和逐 Job 参数，核对执行回执、素材哈希、参数/采样/LoRA/模型耦合及锁定引擎，必要时重新生成配置或回到导演决策。不要仅凭有文件或格式 PASS 声称已可运行。
5. 实际运行前按当前平台做 readiness/preflight：CF 节点与 COMBO、服务与权重；Tela 本机运行时、模型/Adapter/LoRA、GPU、量化及媒体工具。未知如实保留，不自动下载、安装或转另一引擎。用户授权后用 h3av run / 现有项目启动入口调用唯一 Runner。
6. Runner 负责逐 Job 提交、输入注入、状态、重试/恢复、合并和真实输出；失败不得静默重投或用图片冒充视频。遵循当前参数中心、执行策略与回执，服务生命周期按平台文档，不新写 HTTP、轮询、批处理或 GUI。

## 必要技术参考

CF：cf-server-bootstrap.md、per-segment-api.md、workflow-to-api.md、reference-strategy.md 按实际需要。Tela：tela-engine.md。两者共用 build-config.md、现有 model-selection-policy / generation-strategy-guide 及 generation-continuity-policy。详细原文里的历史备选模板和旧 Runner 参数优先级不是允许已锁工程切引擎的授权；现行项目锁与 DICI 合同为权威。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/execution-contract.md](references/execution-contract.md) | 唯一 Runner、工程事实、引擎服务、配置生成工作流 |
| [references/runner-and-build.md](references/runner-and-build.md) | 输入映射、连续性、参数、状态恢复、构建模板 |

先读核心执行卡，再读实际任务适用原文。已有视频工程用 `reading plan --project P --stage build` 和 `reading page --project P --stage build --path PATH --outline` 查原文。 未建工程时可直接打开上表文件。核心卡不是完整专业知识；v2 按需读取、阶段绑定原文身份，v1 视频路线仍保留原文全文覆盖。与现行根入口和真实合同冲突的旧示例不具新权威。

## 能力接口（DICI）与脚本边界

- **AI 负责**：`domain plan`、`reference-map`、`task/capability-requests.json`、模型决策（`task/model-plan.json`）、H3 prompts。
- **脚本负责**：`task/capability-resolution.json`（`h3av capability resolve`）、`build-config.json`（`h3av config generate`）、`project.json`、工作流实际参数与参数快照。
- **Runner 负责**：校验、加载、逐 Job 执行、模型切换、合并与运行证据。

`task/capability-resolution.json` 的硬要求必须全部 `satisfied`；`blocked` / `unknown` / `needs_confirmation` 不得进入编译。`config generate` 强制读取该文件：存在请求却没有 resolution、`hard_blocked` 或引擎不一致都直接失败，并把已选实现写入 `build-config.source.json`。脚本不判断怎么拍、怎么跳、人物怎么表演，也不替导演改写能力请求。找不到工作流映射时报告缺失实现，不让导演编造节点号。


