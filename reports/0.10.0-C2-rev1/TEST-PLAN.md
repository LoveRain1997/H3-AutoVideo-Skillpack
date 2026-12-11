# 0.10.0-C2 测试矩阵（分层执行）

目标：每次修改只跑影响面，**T2 全量只在推送/发版/跨模块合同变更时跑一次**。

## T0 快速自检（20–40 秒）

```powershell
python -m py_compile tools\gate_status.py tools\review_receipt.py tools\execution_evidence.py tools\route_validators.py tools\check_deliverables.py
python -m pytest -q tests\test_gate_status_v3.py
```

适用：改一行逻辑、补一个字段、调错误消息。T0 不通过不进入 T1。

## T1 影响面测试（1–2 分钟）

按改动模块选择，不叠加无关测试：

| 改动 | 必跑测试 |
|---|---|
| review receipt / skip receipt | `tests/test_review_receipt.py`、`tests/test_gate_status_v3.py` |
| execution evidence | `tests/test_execution_evidence.py`、`tests/test_gate_status_v3.py` |
| route validators 调度 | `tests/test_route_validators.py`、`tests/test_check_deliverables_series.py`、`tests/test_delivery_and_gate.py` |
| checker 条件/产物循环 | `tests/test_check_deliverables_series.py`、`tests/test_delivery_and_gate.py`、`tests/test_quality_protocol.py` |
| h3av / inspect 入口 | `tests/test_h3av_ui.py`、`tests/test_launcher_runtime.py` |
| 版本号 / manifest | `tests/test_portable_core.py`、`tests/test_compat.py` |
| Schema 本身 | `reports\0.10.0-C0-rev1\verify_c0.py`（288 项，约 1 秒） |

命令模板：

```powershell
python -m pytest -q tests\test_review_receipt.py tests\test_gate_status_v3.py
python -m pytest -q tests\test_execution_evidence.py tests\test_gate_status_v3.py
python -m pytest -q tests\test_route_validators.py tests\test_check_deliverables_series.py tests\test_delivery_and_gate.py
```

## T2 全量回归（约 4 分钟）

只在这些时点跑：

1. 准备 `git push` 前；
2. 修改 `schemas/`、`core/quality/` 合同或 manifest；
3. 同时改 checker + gate-status + resolver 三个以上模块；
4. 发版前。

```powershell
python -m pytest -q
python reports\0.10.0-C0-rev1\verify_c0.py
```

## C2 增量验收顺序

1. review receipt：T0 → T1（review 两文件）→ 记录用例。
2. execution evidence：T0 → T1（execution 两文件）→ 记录用例。
3. route validators：T0 → T1（三文件）→ 记录用例。
4. 三者接线完成后：T1 合并跑一次 → push 前 T2 一次。

## 禁止事项

- 不启动模型、不连 ComfyUI/Tela、不执行真实生成。
- 不用全量 pytest 代替针对性单测；全量只做最终闸门。
- 不为“看着绿”重复跑同一组测试。
