# QA Final Report — 全流程固化与端到端测试（e2e-20261206）

- 基线 HEAD：`d9f8922`；审计分支 `qa/workspace-e2e-20261206`（本地提交：8cad42d Phase A、c149728 Phase B+C、本次 Phase D/F）
- 执行日期：2026-12-06 · 执行者：lead agent（真实运行证据均来自本会话实际命令）

## 指标总览

| 项 | 值 |
|---|---|
| 仓库既有测试 | 104 用例（3 个既有失败：build template ×2 + dance-gate ×1，属此前已提交代码） |
| 新增测试 | 33（T2 workspace 18 + T4 mock 集成 15） |
| 本轮实际执行 | 137 用例（tests 全量）+ dance-quality-system 107 用例（独立设计稿，1 失败如实记录） |
| T0 静态审计 | PASS（缺口全部登记，未静默修补） |
| T1 单元回归 | PASS（3 个既有失败如实保留，未降标准） |
| T2 Workspace 生命周期 | PASS（18/18：新建/命名/递增/沿用/旧项目导入/mode 冲突/坏路径/SHA 登记/Unicode 路径） |
| T3 四路线 dry-run | PASS（5 模式 × 新建 + 沿用推进；媒体分析用合成 fixture，真实媒体范围 PARTIAL） |
| T4 Mock 集成 | PASS（15/15：400 不吞、node_errors 透出、outputs=[] 拒绝、512B 拒收、不可解码拒收、严格 pid、无 prompt_id 拒绝） |
| T5 真实 ComfyUI | NOT_RUN（未授权；本会话舞蹈 v4 六段生成属用户单独授权的生产运行，不计入 QA 通过项） |
| 发现问题 | P1×7 / P2×10 / P3×5（见 issues.md） |

## Workspace 生命周期固化（Phase C 交付）

- `schemas/project-manifest.schema.json` + `examples/workspace/project-manifest.example.json`
- `tools/project_workspace.py`：init（命名 `YYYYMMDD_<mode>_<slug>_vNN`、同名递增、骨架裁剪）/ identify（manifest 沿用、旧项目分类、无 manifest 不覆盖）/ register（SHA-256、只读快照、去重）/ status / confirm
- `tests/test_project_workspace.py`：18 场景回归
- 共享输入目录纪律已入 design 文档；comfy_input_dir 实例耦合规则见 baseline 实测证据

## 四路线端到端覆盖

| 路线 | 新建 | 沿用 | 备注 |
|---|---|---|---|
| dance | T3 目录/manifest ✓ | T3 状态推进 ✓ | 真实出片属生产运行（用户授权）：六段全部 video+audio ✓ |
| drama | T3 ✓ | T3 ✓ | validators（prompts/drama_plan）既有测试覆盖 |
| motion_transfer | T3 ✓ | T3 ✓ | 反推质量无真实基准素材，标 PARTIAL |
| galgame | T3 ✓ | T3 ✓ | 未做浏览器 UI 实测（NOT_RUN，需人工） |
| image_only | T3 ✓ | T3 ✓ | — |

## 明确未完成 / 阻塞

1. T4 的「重复提交防护、unknown 状态」未单独建 mock 用例（源码级审查确认 fail-closed；strict-pid 测试已覆盖主要风险）——建议补 2 个场景
2. 相对链接全量扫描未做（Phase A 做了引用文件存在性）；GALGAME_MODE 章节乱序等 P3 未修
3. 文档冲突 22 项的修订未实施（在审计分支只做了登记；修订应随 Phase C 的 PROJECT_WORKSPACE.md 固化一起上 main）
4. dance-quality-system 1 个失败属独立设计稿，未并入主线流程

## 结论

「workspace 先行 + 共享输入只作交接」的机制已实现并回归；四条路线的目录/manifest 生命周期机器可测；Runner 协议行为经 mock 集成验证与源码一致。真实模型生成不在本 QA 范围内，模型输出质量未验证。
