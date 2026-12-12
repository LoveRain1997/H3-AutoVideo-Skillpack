# 能力盘点与接口归属审计（DICI v1 基线）

本文件记录 0.27.1 的 DICI 全仓盘点结果。数字来自 `python tools/capability_engine.py audit`，不是人工估算。

## 1. 总量

| 项 | 数量 |
|---|---|
| 能力（capability ID） | 37 |
| 已登记实现 | 41 |
| 已登记 Skill | 19 / 19 |
| 已登记脚本 | 13 / 88 个 `tools/**/*.py`（根目录 76 + 子目录 12） |
| 多实现能力 | 4 |

`implementations=41` 中有 40 个是 `tools/`、`templates/`、`runner/` 或 Skill 实现，另有根目录 `galgame_launcher.py` 作为 Galgame 运行时实现；后者不属于 `tools/**`，因此不计入“已登记脚本 13/88”。

多实现能力：`execution.capability_evidence`、`execution.workflow_analysis`、`visual.asset_inventory`、`visual.opening_hero_keyframe`。它们不是重复，而是“Skill 设计”与“脚本执行/知识文档”分层。

## 2. 19 个 Skill 的归属

| 层 | Skill | 能力归属 |
|---|---|---|
| 路由 | intent-router / creative-orchestrator | `project.intent_route` / `project.route_domains` |
| 故事 | story-developer | `creative.story_development` |
| 领域导演 | dance-director / drama-director / galgame-director | `creative.director_plan_*` 及领域内专项 |
| 功能 | dance-choreography / h3-camera-director / music-analysis | `creative.dance_choreography` / `creative.camera_design` / `creative.music_analysis` |
| 功能 | novel-to-assets / asset-art-director | `creative.story_to_assets` / `visual.*` |
| 功能 | reference-mapper / h3-multimodal-prompt | `reference.*` / `review.h3_prompt` |
| 适配 | python-script-generator / workflow-adapter / cf-workflow-analyzer | `model.route_selection` / `execution.*` |
| 运行时 | galgame-runtime | `execution.galgame_runtime`（不是 `execution.video_generation`） |

## 3. 脚本归属结论

- **已登记为能力实现（13 个 tools 脚本 + 根目录 Galgame 运行时）**：model_plan、gen_build_config、engine_capability_snapshot、director_capability_match、analyze_workflow、gen_image、asset_audit、film_review、check_deliverables、tela_upscale、runner/run_all、templates/build，以及 `galgame_launcher.py`。
- **不登记为能力（75）**：工程登记、备份、任务控制、引擎安装/扫描、参数账本、迁移、LoRA 工具、工作流清洗、验证器等内部工具。它们是执行基础设施，不应被导演当作创作能力调用。
- 这不是覆盖率失败。DICI 的职责是登记“导演可请求的能力”，不是把每个 Python 文件包装成能力。

## 4. 已发现的边界与缺口

| 缺口 | 当前事实 | 处理 |
|---|---|---|
| 开场特写无真实端到端 | `visual.opening_hero_keyframe` 有 Skill/知识/解析，但没有“生成图 → FL2VA/I2VA 首帧 → 看片”完整证据 | 状态保持 `source_verified`，不写 `visual_verified`；下一轮做真实样片 |
| 首帧执行只有源码级证据 | `video.condition.first_frame` 构建期接线与测试已过，真实首帧画面未验收 | `evidence=source_verified`；不得声称观众效果已验证 |
| pi-H3 1.5 | 缺官方 FL2VA INT8 基座与 1.5 Adapter | 保持 `documented`，不登记为 ready 实现 |
| 模型选择仍由 AI 决策 | `model.route_selection` 由脚本校验，不是脚本替导演选路线 | 保留 AI 的模型决策权；脚本只验证硬需求与 Profile 事实 |
| `build-config` 未完全由 DICI 派生 | 仍由 `h3av config generate` 从工程事实生成 | DICI 先给 `capability-resolution`，再由既有生成器编译；不合并两套职责 |
| 跨业务真实验证只有开场示例 | 业务发现矩阵已覆盖 story / dance / drama / motion_transfer / galgame / image_only / creative_os / opening_hero 的能力解析，但舞蹈/短剧/Galgame 尚未各跑一条真实生成请求 | 发现链路已锁进 `tests/test_capability_business_discovery.py`；真实生成仍属 P3 验证项 |

## 5. 接口归属规则

1. **领域计划**归领域导演，不进 DICI 目录。
2. **能力语义**归 DICI，功能 Skill 不各自发明状态字段。
3. **执行事实**归 `compiled-execution-context`，DICI 不重算工作流接线。
4. **模型路线**归 `model-plan`，DICI 只引用 `model.route_selection` 能力。
5. **执行配置**归脚本，`build-config` 禁止手写。
6. **运行生命周期**归 `execution-evidence` / `gate-status`，不写进能力目录。

## 6. 复现

```bash
python tools/capability_engine.py audit --json
python tools/capability_engine.py check --strict
python tools/capability_engine.py resolve --request core/abstraction/examples/opening-hero-capability-request.json --strict
python -m pytest tests/test_capability_business_discovery.py tests/test_capability_engine.py -q
```
