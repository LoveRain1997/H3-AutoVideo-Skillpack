# 0.10.1 测试计划（C3/C4）

目标：默认不跑全量；只有推送、发版、跨模块合同变更才跑 T2。所有层都不启动
模型、不连接 ComfyUI / Tela。

## T0：改一行就能跑（秒级）

```powershell
python -m py_compile tools\review_receipt.py tools\execution_evidence.py tools\check_deliverables.py tools\migrate_contract_artifacts.py
python -m pytest -q tests\test_review_receipt.py tests\test_execution_evidence.py
```

覆盖：receipt/skip schema、显式错误码、稳定 artifact_id、READY 与 run_id 绑定。

## T1：受影响面（十秒级）

```powershell
python -m pytest -q tests\test_route_validators.py tests\test_check_deliverables_series.py tests\test_delivery_and_gate.py
python -m pytest -q tests\test_contract_migration.py tests\test_contract_versions.py
```

覆盖：两个新 validator、checker 对无效 receipt 的 BLOCKED、route-units v5、
music-analysis v2、迁移器分类与 CLI。

## T2：推送/发版前一次（约 4-5 分钟）

```powershell
python -m pytest -q
```

只在以下情况运行：准备 commit + push、改 VERSION / PACKAGE_MANIFEST、跨模块
合同变更、发布候选。基线：C2 为 `1216 passed / 46 skipped / 25 subtests passed`；
C3/C4 结果以本次 `C3-验收结果.json` 为准。

## 静态包验收（只在改包结构/清单时）

```powershell
python reports\0.10.0-C0-rev1\verify_c0.py
```

该脚本会重写 `reports/0.10.0-C0-rev1/C0-验收结果.json`，运行后如需保持历史
结果，用 `git checkout -- reports/0.10.0-C0-rev1/C0-验收结果.json` 还原。

## 不跑什么

- 不跑任何模型、不启动 Tela serve、不连 ComfyUI 8188。
- 不执行真实生成、不下载权重。
- 不把 `test_launcher_tela` 之类的环境用例当作 C3 合同回归。
