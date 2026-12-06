# 模型路径启动前门禁 —— 修复报告

日期：2026-12-06
基线：`main`（efe1c14 之后的未提交工作区）

## 问题

任务根 `extra_model_paths.yaml` 未经验证就传给 `main.py --extra-model-paths-config`：
未替换占位符、YAML 语法错误、base_path 不存在或类别映射缺失，都会让服务带空模型列表启动，
直到 POST /prompt 才以 `value_not_in_list` (HTTP 400) 暴露（2026-12-06 实测两次）。

## 修复（三层门禁）

1. **构建期**：`templates/build.py` 把 `tools/validate_extra_model_paths.py` 复制到任务 `tools/`；
   构建末尾跑 `--lint-only`（只查占位符，无需 PyYAML）。
2. **启动期**：`templates/start_gen.ps1` ComfyUI 分支在启动 `main.py` 前，用发现的 `$cfPy`
   （ComfyUI 同一 Python，自带 PyYAML）跑完整验证：
   - 未替换占位符（EDIT-ME / `<...>` / TODO / `${}` / `{{}}`，跳过注释）
   - YAML `safe_load` 语法错误（带行列号）
   - `local.base_path`：空 / 相对路径 / 不存在
   - 12 类目录映射完整性 + 目录存在性（相对 base_path、路径格式）
   - 失败 → 打印 `[CODE] message | 修复: ...` 与路径行列号，`exit 1`，不创建服务进程
   - 验证器随任务复制，任务脱离 Skillpack 仓库仍可运行；Tela 分支不触发
3. **服务后**：保留 `/object_info` 核对实际注册模型名（磁盘存在 ≠ 服务已加载）。

稳定退出码：`0` 通过 / `1` 验证失败 / `2` 工具环境失败（PyYAML 缺失、文件不可读）。
工具版本 `1.0.0`，`--json` 输出机器可读结果，错误码：PLACEHOLDER / YAML_SYNTAX /
MISSING_FILE / SCHEMA / EMPTY_BASE_PATH / RELATIVE_BASE_PATH / BASE_PATH_MISSING /
MISSING_MAPPING / EMPTY_MAPPING / MAPPING_NOT_RELATIVE / MAPPING_DIR_MISSING。

同时修复 `verify_task_scaffold.py` 无条件要求 `task/director_plan.json` 的问题——现在只有
`project.json.mode == "drama"` 时才要求，Dance / Motion Transfer 不再误伤。

## 实测验证

| 项 | 结果 |
|---|---|
| 原始模板（含占位符 + 冒号断句） | FAILED，exit 1，输出占位符行列 + YAML 语法行列 |
| 本机实配（h3_dance_duo_v3/extra_model_paths.yaml） | OK，exit 0 |
| `h3_dance_duo_v4` 构建（复制门禁 + lint-only） | BUILD OK，门禁副本 8049 字节 |
| 门禁回归 12 项（CF Python） | OK（12 tests） |
| `check_composition.py catalogs` | VERIFIED：7 目录 / 678 编号 |
| dance-quality-system 111 项 | OK（skipped=3） |
| Tela 19 项（修编码后） | OK（25.9s）—— 修复：bytes 捕获子进程输出 + mbcs 解码 + stdin bytes 编码 |
| 全量 320 项（CF Python） | OK |
| 全量 320 项（agent Python，无 PyYAML） | 门禁 YAML 用例 skip，其余通过（预期行为） |

## 故障分类

- 本次属于 **工程模板缺陷 + 执行环境门禁缺失**（非提示词问题、非用户环境问题）。
- PyYAML 只在 ComfyUI Python 中可用是 **设计约束**，不是缺陷：验证器必须由 `$cfPy` 调用。

## 未做（按指令）

- 未下载模型、未安装插件、未启动真实生成任务。
- `reports/model-path-test-results.json` 由测试输出生成（见同目录）。

## 修改文件

`tools/validate_extra_model_paths.py`（新增）、`tests/test_validate_extra_model_paths.py`（新增）、
`templates/build.py`、`templates/start_gen.ps1`、`tools/verify_task_scaffold.py`、
`PROJECT_SCAFFOLD.md`、`EXPECTED_OUTPUT.md`、`FIXED_PIPELINE.md`、`TROUBLESHOOTING.md`、
`COMFYUI_SETUP_GUIDE.md`、`tests/test_launcher_tela.py`（编码修复）、`PACKAGE_MANIFEST.json`。
