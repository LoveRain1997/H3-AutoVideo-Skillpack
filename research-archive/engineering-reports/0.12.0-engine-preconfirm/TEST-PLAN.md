# 0.12.0 引擎路由与 Tela 长视频测试计划

## 原则

- 不启动模型，不连 ComfyUI/Tela，不做真实生成。
- 脚本只验合同与文档边界，不判断出片艺术质量。
- 分层执行：T0 秒级、T1 影响面分钟级、T2 全量只在推送/发版/跨合同变更时跑一次。
- 不用全量 pytest 代替针对性单测，也不为“看着绿”重复跑同一组。

## T0 快速自检（改一行后，约 30–60 秒）

```powershell
python -m py_compile templates\build.py runner\run_all.py tools\engine_lock.py tools\tela_window_plan.py tools\project_cli.py
python -m pytest -q tests\test_engine_preconfirm.py
```

覆盖：

- 能力快照、锁定/legacy 状态、三源一致性；
- build 缺引擎、CF >15s、Tela 30s 窗口数；
- prompt block 与 expected_windows 不匹配；
- Runner 覆盖参数拒绝、legacy 确认；
- server 通道拒绝 windowed。

T0 不通过不进入 T1。

## T1 影响面测试（按改动选，约 1–3 分钟）

| 改动 | 必跑测试 |
|---|---|
| 引擎锁定 / engine_lock / build 引擎必填 | `tests\test_engine_preconfirm.py`、`tests\test_build_template.py`、`tests\test_engine_route.py` |
| Tela 窗口规划 / 单次能力点 | `tests\test_tela_single_pass.py`、`tests\test_tela_env.py`、`tests\test_continuity_capability.py` |
| Runner 引擎校验 / 窗口参数 / 日志裁决 | `tests\test_runner_tela.py`、`tests\test_runner_runtime.py`、`tests\test_engine_preconfirm.py` |
| 启动器 start_gen.ps1 | `tests\test_launcher_tela.py`、`tests\test_entry_consistency.py` |
| project CLI 创建/切换/刷新 | `tests\test_entry_consistency.py`、`tests\test_engine_route.py`、`tests\test_project_cli.py` |
| Schema / 文档口径 | `tests\test_build_template.py`、`tests\test_engine_preconfirm.py`、`tests\test_entry_consistency.py` |
| Galgame Tela 客户端窗口默认 | `tests\test_galgame_tela_client.py` |
| 版本 / manifest | `tests\test_portable_core.py`、`tests\test_compat.py` |

命令模板：

```powershell
python -m pytest -q tests\test_engine_preconfirm.py tests\test_build_template.py tests\test_engine_route.py
python -m pytest -q tests\test_tela_single_pass.py tests\test_tela_env.py tests\test_continuity_capability.py
python -m pytest -q tests\test_runner_tela.py tests\test_runner_runtime.py
python -m pytest -q tests\test_launcher_tela.py tests\test_entry_consistency.py
```

跨两组以上时才合并 T1；不要把所有测试都当 T1。

## T2 全量回归（约 3–4 分钟）

只在这些时点跑：

1. 准备 `git push` 前；
2. 修改 `schemas/`、`core/quality/` 合同或 `PACKAGE_MANIFEST.json`；
3. 同时改 build + Runner + 启动器三个以上入口；
4. 发版前。

```powershell
python -m pytest -q
python scripts\h3av.py manifest
python -m pytest -q tests\test_portable_core.py
```

`h3av.py manifest` 只重算已有条目的哈希并同步版本；新增文件必须先登记进 `PACKAGE_MANIFEST.json`，否则清单不会自动收录。

## 本次实际执行顺序

1. 改代码后：T0（`test_engine_preconfirm`）。
2. 改 build/Runner/启动器：T1 定向组合 269 项。
3. 文档与清单完成后：T2 全量一次。
4. manifest 重算后：只复跑 `test_portable_core.py` 与失败项，不重复全量。

## 手工 / 真实环境项（本次不执行）

| 项 | 状态 | 说明 |
|---|---|---|
| 真实 15 秒 CF 样片 | NOT_RUN | 用户明确不启动模型 |
| 真实 30 秒 Tela single_pass / windowed 样片 | NOT_RUN | 需 Tela + 权重 + GPU |
| 真实 60 秒 Tela windowed 接缝检查 | NOT_RUN | 需看接缝与音画同步，离线合同不能代替 |
| ComfyUI / Tela 连接 | NOT_CONNECTED | 本次只做离线合同 |
| 模型生成 | NOT_RUN | 未授权 |

## 验收口径

| 层 | 判定 |
|---|---|
| T0 引擎合同 | PASS 才继续 |
| T1 定向 | PASS 才进入清单/报告 |
| T2 全量 | PASS 才 commit / push |
| 真实样片 | NOT_RUN，不得写成 PASS |
| 模型行为 | NOT_RUN，不得写成 PASS |
