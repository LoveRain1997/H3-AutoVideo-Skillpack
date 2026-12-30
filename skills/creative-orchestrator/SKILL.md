---
name: creative-orchestrator
description: Route multi-domain work through existing shared Core facts and domain directors. Manage actual artifacts, approvals and stale dependencies without replacing director decisions.
---

# 跨领域创作总控

## 阶段执行卡

1. 仅在用户明确项目化管理或多领域协作有实际需要时启用 Core；简单舞蹈、短剧、动作迁移、图片、Galgame 继续走直连路线。单输入创意、文案或素材先由 intent-router 的单输入创作升级入口判断主路线、跨领域需求与授权边界，不因文案提到音乐/图片/镜头就自动创建 Core；故事未成立且需要叙事开发时先走 story-developer，不建空壳 Core。
2. 从最终交付物确定 primary_domain 与实际 supporting_domains，按现有路由和可用能力交给对应领域导演；未实现 game/audio/edit 等能力如实说明，不以规划中的 Skill 冒充实现。
3. 用现有 init_creative_project 工具先 dry-run，避免覆盖已有 task 文件；接收上游提案中的用户事实、跨领域需求、待授权项与未决问题，写入共享用户合同、Canon、参考权责、资产登记和既有母稿；各保留唯一权威，不复制第二账本或新建 `creative-brief-v2`。
4. 由各领域导演生成领域计划；总控只协调依赖、实际产物、审批范围与生命周期。DICI 负责功能能力解析，不接管艺术创作。各专业仍用自己的交付合同及 h3av 检查。
5. 上游真实版本或哈希变化使相应下游 stale，先修复必要依赖再执行。用户许可、技术就绪和艺术评审分开；NOT_RUN 不得解释为 PASS。审核发现问题派回对应领域，避免无限评审。
6. 仅以 execution_refs 关联视频 project.json 或 Galgame 工程（task/galgame/assets.json 与 game/*.rpy）；不修改其运行时合同（Ren'Py 原生工程），不增数据库、向量服务、GUI 或新流程控制层。宿主安装和环境处理走现有 h3av。

跨媒介交付时，标题、预告、简介、发布帖、口播和交付说明按[写作指引](../../references/writing-anti-ai-slop.md) §2 分开写。引用作品中能核实的内容，保留用户指定的语域、字数、剧透边界和署名。仅交用户要的版本。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/domain-routing.md](references/domain-routing.md) | 总控职责、层级与主/协作领域路由 |
| [references/core-lifecycle.md](references/core-lifecycle.md) | Core 初始化、权威、状态、新鲜度、评审边界 |

先读核心执行卡，再读实际任务适用原文。`reading plan --skill creative-orchestrator` 查询清单，`reading page --skill creative-orchestrator --path PATH --outline` 定位并按行续读；无需视频工程。 未建工程时可直接打开上表文件。核心卡不是完整专业知识；当前视频路线按阶段登记来源、按需读取适用原文。

