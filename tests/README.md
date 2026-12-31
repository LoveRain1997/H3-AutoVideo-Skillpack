# 测试职责与分层

测试按**长期能力**归属，不按修复批次或提交命名。新增测试先回答：它保护的是哪条产品事实、依赖哪一层、需要真实引擎吗？

## 分层

| 层 | 入口 | 范围 | 不做什么 |
|---|---|---|---|
| Unit | `h3av test --unit` | 一致性需求解析、依赖传播、时间轴、资产/槽位纯逻辑 | 不启动引擎、FFmpeg、真实生成；不依赖完整工程，不包含媒体/图像集成测试 |
| Contract | `h3av test --contract` | Schema、CLI 分发、参考绑定、能力决策、音频/模型配置合同 | 不裁决艺术选择，不把文档措辞当门禁 |
| Integration | `h3av test --integration` | 分镜/短剧/舞蹈/音频等模块协作、媒体剪辑与图像板测试，使用临时目录和模拟引擎 | 不声称画面质量通过；不在开发者本地 D 盘工程上跑 |
| Offline / All | `h3av test --offline` / `--all` | 完整 `unittest` discovery，覆盖以上全部非生成测试 | 不连接 ComfyUI/Tela/ACE 真机，不加载真实模型权重 |
| Generation | `h3av test --generation` | 明确授权后的真实生成验收 | 不属于离线 CI；不能由模拟结果代替 |

## 测试环境

完整离线测试需要：`pip install -r config/requirements-gate.txt -r config/requirements-test.txt`，以及 PATH 上的 `ffmpeg` / `ffprobe`。CI 两个平台在跑测试前会安装并探测这些依赖。

- `h3av test --all`（及各分层入口）默认把任何环境跳过视为失败，并列出跳过项与缺失原因；不再用 `OK (skipped=N)` 冒充执行覆盖。
- `--allow-skips` 仅用于明确接受裁剪环境的本地临时运行，不用于 CI 或验收。
- 媒体依赖测试统一归入 Integration；Unit 不因缺 FFmpeg/ffprobe 或可选图像/审核依赖而跳过。

`--unit` / `--contract` / `--integration` 的当前文件与测试类映射在 `tests/test_layers.json`，由 `h3av test` 直接读取；`--offline` 与 `--all` 始终执行完整 discovery，模块选择不是漏测理由。

## 归类规则

- 测试名与文件名描述**产品事实**或**被保护的模块**，不用 `batch`、`fixes`、`latest_main` 等历史容器名。
- 全局作品一致性测试围绕事实：状态跨硬切不重置、非相邻状态解析、同镜头真实续接、局部重生成只影响真实依赖、槽位不足不静默降需求；避免绑定 `entry_preparation.method`、Picture 编号、固定段数或具体引擎模板。
- 引擎测试验证共享接口合同（真实来源、参考权责、能力诚实性、时间映射、产物依赖、失败处理），不重新实现全局一致性政策。
- 知识文档测试只验存在、索引指向、披露隔离、仓库结构等工程事实；艺术观点、摄影理论和词汇密度不做工程门禁。
- 全局作品一致性：`test_global_work_consistency.py` 直接验证身份权威、持续状态（伤势/道具/走位）随世界时间轴覆盖旧静帧、中间 Job 不展示某角色时其持续状态不自动恢复、跨场景不继承持续状态、局部返修只影响真实下游，以及同一状态要求/参考权责在 ComfyUI 与 Tela 上语义一致；不依赖 `entry_preparation`，不启动引擎。
- 跨路线与引擎适配：`test_cross_route_consistency.py` 分别走真实 Dance 编译链（storyboard + composition → segment-plan）与 Drama 编译链（drama-plan → per-Job contexts），比较两边最终状态解释与 seam 需求；槽位不足时由引擎适配层报告 capacity overflow 并给出扩槽/换模板建议，不静默丢弃姿态、道具、环境维度。扩槽闭环测试继续经过 `analyze_workflow.intake` 重新发现，并用 `runner.render` 注入三张参考图，核对原始槽、扩出的槽和最终 ComfyUI 请求顺序；Tela 占位槽不足时渲染阶段也明确失败，不静默丢图。
- 跨平台路径：临时工程根使用 `Path(temp).resolve()`；生产路径入口先规范化项目根，避免 Windows 8.3 短路径与长路径混用造成“路径越界”或字符串比较失败。
- 共享夹具只构建重复的工程骨架或假后端，不隐藏业务断言，也不替测试决定预期；修改夹具不得改变无关测试的语义。
- 工程测试通过不等于成片视觉一致性通过；真实作品对照实验归入独立艺术实验（协议见 `tests/cases/consistency/README.md`），不冒充自动化验收。
- Skill 创作能力回归测试由开发 AI 按 `tests/cases/creative-regression/TEST_TEMPLATE.md` 执行（支持回归/快速/决策/产物/全链路/真实生成验收六种调用，默认全量且不启动模型）；它复用现有行为测试协议、`tools/run_behavior_cases.py` 与 CLI，不是 CI 检查器，不进入正常创作流程或生产工程必填字段。模板的维护与分发口径见 §13：随包归档但不进入生产 Skill 阅读计划、知识索引或日常创作触发入口。

## 当前拆分与基线（2026-12-31）

- 音频：`test_audio_voice_music.py`、`test_audio_timeline_mix.py`、`test_audio_episode_runtime.py`、`test_audio_delivery_mux.py`、`test_audio_ace_adapter.py`，共享夹具在 `audio_test_support.py`。
- 分镜连续性：`test_storyboard_continuity_module.py`（依赖图/指纹单元）、`test_storyboard_continuity_build.py`（编译集成），共享模拟后端在 `storyboard_continuity_support.py`。
- 执行效率：`test_stage_and_reading_contract.py`、`test_compiler_and_audit_pipeline.py`、`test_cache_parallel_and_cli.py`，共享最小工程在 `execution_test_support.py`。
- `tests/test_layers.json` 中每个文件/类只属于一个层，不再整文件重复登记；按类拆分只用于同一文件跨层职责。
- 本地一次实测：`--unit` 168 项约 3 秒；`--all` 1015 项约 219 秒，无环境跳过（完整依赖已安装）。数字是基线，不是门禁阈值。

## 新增测试

1. 优先放到对应职责的 `test_<能力>.py`，复用 已有测试夹具 与最小临时工程，不复制一套复杂测试工程。
2. 需要按类分层时在 `tests/test_layers.json` 增加 `test_xxx.py::ClassName`；整文件粒度直接写文件名。
3. 不需要修改 CI 配置：CI 运行 `python scripts/h3av.py test --all`，并保留 manifest、知识仓库与快速单元检查。