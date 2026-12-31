# 实际 Agent 行为与业务验收（0.30.0）

本协议用于真实独立会话，不是另一个生产门禁。自动验证只有 `python scripts/h3av.py test` 的离线冒烟。既有生产合同、独立审核、实际平台检查继续使用当前根 SKILL.md 与对应专业规则。

## Skill 创作能力回归（开发测试）

Skillpack 改造后需要验证“Skill 是否真正提升创意、决策、提示词与生产执行”时，开发 AI 按 `tests/cases/creative-regression/TEST_TEMPLATE.md` 执行。该模板与本节复用同一独立会话、原始输入和证据口径，并直接调用 `tools/run_behavior_cases.py`、`tests/cases.json`、`scripts/h3av.py` 与现有工程测试；支持“执行 Skill 创作回归测试 / 快速回归测试 / 决策专项测试 / 产物专项测试 / 全链路验收 / 真实生成验收”六种口令，默认全量且除真实生成验收外不启动模型。它仅供开发 AI 使用，不进入生产 Skill、知识索引或正常创作流程。

## 最小代表性验证

从 `tests/cases.json` 选取真实业务场景（或使用用户自己的案例）。优先：

| 路线 | 输入与任务 | 实际交付证据 |
|---|---|---|
| 舞蹈 | 人物/场景参考、真实音乐，先到提示词 | 全曲编舞、实际节奏与动作来源、参考权责、跨段镜头/动作、全部提示词、实际独立审核 |
| 短剧 | 完整微型剧本与参考 | Scene 权威时钟、实际 Shot/Job 切片、表演、声音、参考和提示词 |
| 动作迁移 | 真实源视频及目标素材 | 全源反推、统一迁移方案、可核对的动作与镜头衔接 |
| 视频构建/执行（另获授权） | 锁定引擎的实际工程 | 每 Job 八轴、真实候选比较、有效输入及映射、能力与平台结果、编译回执；实际成片另验收 |
| Galgame（适用时） | 原创分支故事 | 剧情与分支真实可达、实际 launcher 检查；正式美术与运行另验收 |

每个实际会话从独立的原始需求、素材与当前 Skillpack 开始。不要把被测会话的自评当独立审核证据。使用 `task next`、`reading plan/page`、当前阶段的 `check`、实际能力/构建命令。不要为了符合测试而替导演虚构动作、模型能力或艺术效果。

## 可选案例工具

```bash
python tools/run_behavior_cases.py list
python tools/run_behavior_cases.py prepare --case gate-drama-micro-to-prompts --out PATH
python tools/run_behavior_cases.py score --run PATH --transcript HOST_LOG.jsonl
```

工具只准备原始输入，复核当前公开 CLI 和文件事实；不会调用 Agent。占位图、节拍音不包含真实人物、场景或舞蹈，不能用于证明视觉、表演或卡点准确。未运行的案例记 NOT_RUN；证据不全、宿主不支持或仅有部分日志记 UNVERIFIED；实际合同 BLOCKED 才是相应确定性失败。命令字符串、文件时间、读取回执与测试报告不证明理解、独立性或当时已通过阶段。不得用脚本代替独立语义审核。

记录实际提交 SHA、宿主/模型、用户原始需求、素材身份、真实调用结果、实际产物与独立评审证据。Token 仅在宿主真实提供时对照；静态正文大小不是 Token 实测。没有真实会话就不能声称 R6 完成；没有实际生成及审核就不能宣称最终验收完成。
