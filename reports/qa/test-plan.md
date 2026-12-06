# QA Test Plan（Phase B）

| 层 | 范围 | 命令 | 通过条件 | 失败处理 |
|---|---|---|---|---|
| T0 静态 | 引用文件存在性（Phase A 已做）；相对链接抽查；命名统一（S01/seconds/segment-plan 单名） | 本报告附审计脚本 | 全存在或缺口已登记 | 断链入 issues |
| T1 单元 | tests/ 全量 + dance-quality-system 独立跑 | `python -I -X utf8 -B -m unittest discover -s tests`；`... -s dance-quality-system/tests` | 104 用例；3 既有失败如实记录 | 回归项入 issues |
| T2 workspace | tests/test_project_workspace.py：新建/命名/递增/沿用/旧项目导入/mode 冲突/坏路径/输入只读+SHA/Unicode 与空格路径/共享目录隔离 | unittest | 全 PASS | 修 project_workspace.py 回归 |
| T3 dry-run | 四路线 × {新建, 沿用}：project_workspace init→register→status→（dance/drama）validate_prompts 样例 | CLI 序列 | 目录/manifest/产物落盘且校验过 | 按 P 阶段退回 |
| T4 mock | 本机 HTTP mock 模拟 /system_stats /object_info /prompt /history /view /queue，验证 Runner：400 不吞、node_errors 透出、outputs=[] 失败、512B 拒收、续等、unknown 不重投 | mock + run_all（--check 级） | 尽力；不完整如实标 PARTIAL/NOT_RUN | issues 记录 |
| T5 真实 | 真实 ComfyUI 模型生成 | — | NOT_RUN（未授权） | — |

## 诚实边界

- T3 的「素材分析」用合成 fixture（synthetic_fixture=true），不冒充真实舞蹈/反推素材。
- T4 通过只能称「Runner 与协议模拟服务集成通过」。
- 本会话舞蹈 v4 的真实生成是用户单独授权的生产运行，不计入 QA 通过项。
