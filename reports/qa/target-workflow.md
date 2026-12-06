# QA Target Workflow（Phase B）

统一生命周期 P0–P9（所有模式）+ 四路线专属阶段。单一权威：本文件为 QA 期间的目标设计；固化落点为 PROJECT_WORKSPACE.md（Phase C 实现）。

## 公共生命周期

| 阶段 | 名称 | 动作 | 产物 | 校验 | 用户确认 | ComfyUI |
|---|---|---|---|---|---|---|
| P0 | Workspace Open | 意图初判（不可靠必问）→ 新建/沿用判定（W0–W3）→ 命名 → manifest 落盘 | project.manifest.json | project_workspace 校验 + 用户路径确认 | 是（W3 摘要） | 否 |
| P1 | Input Intake | 输入登记（存在性/元数据/SHA-256/权责） | manifest.source_inputs[] | register 命令哈希校验 | 权责歧义问 | 否 |
| P2 | Route Resolve | intent-router 五分流 | 意图判定（写 manifest.mode 复核） | 与 manifest.mode 一致，不一致阻断 | 不能确定必问 | 否 |
| P3 | Material Analysis | reference-map + 素材分析 | task/reference-map.json 等 | 各 schema | 歧义图问 | 否 |
| P4 | Route Planning | 各路线专属（G5/SD2–SD6/MT-4/GA-1） | 路线产物 | 各路线校验 | 计划确认 | 否 |
| P5 | Artifact Compile | H3 提示词编译 | prompts/segNN.md | validate_prompts + AUDIT/导演评审前置 | 是（可读摘要） | 否 |
| P6 | Quality Gate | 全产物对照 schema/validator | 校验输出 | 全过才进 P7 | 否 | 否 |
| P7 | User Review | 摘要+产物路径+待裁决 | 确认记录入 manifest | — | **是（生成授权唯一门）** | 否 |
| P8 | Execution | 工作流条件门→build→Runner | segments/output/run.log | Runner 内置 | 是（执行摘要确认后） | 是 |
| P9 | Delivery & Resume | 写回 manifest 状态/哈希/日志位置 | manifest.artifacts[] | 文件存在+哈希 | 否 | 否 |

禁令：P0 完成前禁止分析媒体/写提示词/跑工具；共享输入目录（ComfyUI input/ 等）不承载项目文件。

## 项目布局矩阵（新建/沿用/导入）

| 场景 | 判定 | 动作 | 阻断条件 |
|---|---|---|---|
| 用户指定空目录 | 新建 | 命名校验→manifest→骨架 | 路径存在同名项目 |
| 用户指定已有 manifest 项目 | 沿用 | 读 manifest→核对 mode/status→补缺失阶段 | mode 冲突阻断 |
| 目录有 project.json/run_all.py 无 manifest | 旧版视频工程 | 清点→摘要→问：导入兼容 or 新建 | 不覆盖，等确认 |
| 目录仅 prompts/ | 旧版最小骨架 | 同上 | 同上 |
| 目录有 galgame.json | Galgame 项目 | 沿用 galgame 约定 | 不生成 Runner project.json |
| 无目录 | 提候选（H3_AUTOVIDEO_PROJECTS_ROOT 或工作区隔离根） | 等确认后建 | 未确认不建 |
| 同名递增 | base 存在 → vNN+1 | 不覆盖 | — |
| 路径不存在/不可写/指向文件 | 报错退出 | — | 明确错误信息 |

命名：`YYYYMMDD_<mode>_<slug>_vNN`；mode ∈ dance/drama/motion_transfer/galgame/image_only；slug 小写 ASCII。

## 测试计划（T0–T5）

| 层 | 内容 | 状态目标 |
|---|---|---|
| T0 | 静态审计：引用存在性（已完成 Phase A）+ 相对链接 + 命名统一 | PASS（存量问题入 issues） |
| T1 | 既有 104 测试全跑 | PASS（3 既有失败如实记录） |
| T2 | tests/test_project_workspace.py 全场景 | PASS |
| T3 | 四路线 × 新建/沿用 dry-run：真实落盘 + validator | PASS（媒体分析范围 PARTIAL 如实标注） |
| T4 | Mock ComfyUI：/system_stats /object_info /prompt /history /view /queue | 尽力；不足标 NOT_RUN/PARTIAL |
| T5 | 真实 ComfyUI | NOT_RUN（未授权；本会话舞蹈生成属用户单独授权的生产运行，不入 QA 结论） |
