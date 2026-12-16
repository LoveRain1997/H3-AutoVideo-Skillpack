# 能力盘点与接口归属审计（DICI v1）

本文件是**带采集条件的审计快照**，不是实时统计。数字来自 `python tools/capability_engine.py audit --json` 与 `python tools/capability_engine.py check --strict`，不是人工估算。

**当前刷新（2026-12-15）**

- 采集时间：2026-12-15（本轮架构升级实施）
- Git commit：`15e7ecf`（工作区另有本轮未提交的升级改动）
- 命令：`python tools/capability_engine.py audit --json`、`python tools/capability_engine.py check --strict`
- 统计：43 capabilities / 47 implementations / 20 registered skills（磁盘 20）/ 14 registered tools（磁盘 95）
- 相对 0.27.4 基线的变化：新增 `sampling.sigma_schedule` 能力及实现（状态 `needs_derivation`，非 ready；见 `tools/sigma_schedule.py` 与报告）；Skill 元数据从 19 增至 20。

> 下方 §1 及之后保留 **0.27.4 历史基线**（42 / 46 / 19 of 19），用于纵向对照；不得把历史数字当成当前统计引用。再次刷新时重新运行上述命令并更新本节。

## 1. 历史基线：0.27.4 总量

| 项 | 数量 |
|---|---|
| 能力（capability ID） | 42 |
| 已登记实现 | 46 |
| 已登记 Skill | 19 / 19 |
| 已登记脚本 | 13 / 88 个 `tools/**/*.py`（根目录 76 + 子目录 12） |
| 多实现能力 | 4 |

`implementations=46` 覆盖 `tools/`、`templates/`、`runner/`、Skill 实现与根目录 `galgame_launcher.py`；脚本覆盖率仍按“导演可请求的能力”统计，不等于全部 Python 文件都该登记。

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
| Tela pi-H3 1.5 | 缺官方 FL2VA INT8 基座与 1.5 Adapter | 保持 `documented`，不登记为 ready 实现 |
| 模型路线决策权 | `model.route_selection` 的决策在 AI 导演，脚本只校验/编译 `model-plan`；目录已按此改语义 | 保留 AI 决策权，禁止把“选路线”写成脚本职责 |
| `build-config` 与 DICI 的接缝 | `h3av config generate` 已读取 `capability-resolution.json`：`hard_blocked` 或引擎不一致直接失败，已选实现写入 `build-config.source.json` | 生成器仍从工程事实编译，不重算能力选择 |
| 引擎差异未进抽象层 | `video.condition.*` 解析时读 `engine_lock` 与 `continuity_capabilities`；CF 缺 `image_keyframe` 会 `blocked`，无引擎事实或无连续性事实时返回 `unknown`（`engine_unverified` / `engine_capability_unverified`） | 复用 `engine-capability-contract` 的事实，不另立引擎能力账本 |
| 效果兑现只有技术审查 | `review.final_film` 存在，但只查切点、联系表、字幕行宽/CPS 等技术事实；没有“观众效果是否达到”的语义验收能力 | 语义验收归导演/用户与真实看片，仍属 P3；不新增一个空壳能力冒充已兑现 |
| 跨业务真实验证只有开场示例 | 业务发现矩阵已覆盖 story / dance / drama / motion_transfer / galgame / image_only / creative_os / opening_hero 的能力解析，但舞蹈/短剧/Galgame 尚未各跑一条真实生成请求 | 发现链路已锁进 `tests/test_capability_business_discovery.py`；真实生成仍属 P3 验证项 |

## 5. 接口归属规则

1. **领域计划**归领域导演，不进 DICI 目录。
2. **能力语义**归 DICI，功能 Skill 不各自发明状态字段。
3. **执行事实**归 `compiled-execution-context`，DICI 不重算工作流接线；解析条件能力时只读取 `continuity_capabilities` 的 `available/allowed` 事实做引擎投影。
4. **模型路线**归 `model-plan`；选择权在 AI 导演，DICI 只引用 `model.route_selection` 做校验/编译。
5. **执行配置**归脚本，`build-config` 禁止手写。
6. **运行生命周期**归 `execution-evidence` / `gate-status`，不写进能力目录。

## 6. 复现

```bash
python tools/capability_engine.py audit --json
python tools/capability_engine.py check --strict
python tools/capability_engine.py resolve --request core/abstraction/examples/opening-hero-capability-request.json
python -m pytest tests/test_capability_business_discovery.py tests/test_capability_engine.py -q
```

示例请求不带工程根时，`video.condition.first_frame` 会返回 `unknown`（`engine_unverified`），这是预期：没有引擎事实就不能声称条件能力已满足。
