#!/usr/bin/env python3
"""Route-level standard self-check for drama / motion transfer / galgame.

Runs one known-good and one known-bad case per route against the real
validators, plus a "fact is a note, not an error" case. This is a contract
check: it never scores the work.

usage:
    python tools/selfcheck_routes.py
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "tests" / "fixtures" / "route-standard" / "pilot"
ASSET_REG = PILOT / "task" / "common" / "asset-registry.json"
REF_REG = PILOT / "task" / "common" / "reference-registry.json"
PROJECT = PILOT / "task" / "creative_project.json"
DRAMA = ROOT / "examples" / "drama" / "director-plan-v1.example.json"


def run(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, *cmd], cwd=ROOT, capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


def write_tmp(doc, suffix) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="route-selfcheck-"))
    path = tmp / suffix
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def case(name: str, cmd: list[str], expect: str) -> tuple[str, bool, str]:
    code, out = run(cmd)
    if expect == "pass":
        ok = code == 0 and ("OK" in out or "PASS" in out) and "ERROR" not in out and "WARN" not in out
    elif expect == "fail":
        ok = code == 1 and "ERROR" in out
    elif expect == "note":
        ok = code == 0 and "NOTE" in out
    else:
        ok = False
    first = next((l.strip() for l in out.splitlines() if l.strip()), "")
    return name, ok, f"exit={code} | {first[:90]}"


def main() -> int:
    cases: list[tuple[str, bool, str]] = []

    # R1 短剧：标准方案应通过，且只出 NOTE 不出 warning
    cases.append(case("drama/pass", ["tools/validate_drama_director_plan.py", "check", str(DRAMA)], "pass"))

    # R2 短剧：把首个 Job 时长改成 0，结构性矛盾必须报错
    drama = json.loads(DRAMA.read_text(encoding="utf-8"))
    bad = copy.deepcopy(drama)
    bad["scenes"][0]["jobs"][0]["duration_seconds"] = 0
    bad_path = write_tmp(bad, "drama-defect.json")
    cases.append(case("drama/zero-duration", ["tools/validate_drama_director_plan.py", "check", str(bad_path)], "fail"))

    # R3 galgame：项目索引 + 权威文档 + 资产全部对齐
    cases.append(case("galgame/pass", ["tools/validate_project_state.py", "check", str(PROJECT)], "pass"))

    # R4 动作迁移：资产登记通过（含 refs 解析与哈希）
    cases.append(case(
        "action-transfer/pass",
        ["tools/validate_asset_registry.py", "check", str(ASSET_REG),
         "--reference-registry", str(REF_REG), "--root", str(PILOT)], "pass"))

    # R5 动作迁移：哈希被篡改 → 确定性错误
    reg = json.loads(ASSET_REG.read_text(encoding="utf-8"))
    bad_reg = copy.deepcopy(reg)
    bad_reg["assets"][0]["sha256"] = "0" * 64
    bad_reg_path = write_tmp(bad_reg, "asset-registry.json")
    cases.append(case(
        "action-transfer/hash-mismatch",
        ["tools/validate_asset_registry.py", "check", str(bad_reg_path),
         "--reference-registry", str(REF_REG), "--root", str(PILOT)], "fail"))

    # R6 动作迁移：变体指向不存在的父资产 → 引用错误
    bad_var = copy.deepcopy(reg)
    bad_var["assets"].append({
        "asset_id": "AST-CHAR-001-V2", "canonical": False, "canonical_asset_id": None,
        "variant_of": "AST-NOT-EXIST", "path": "assets/char_ref_red.png", "sha256": None,
        "refs": []})
    bad_var_path = write_tmp(bad_var, "asset-registry.json")
    cases.append(case(
        "action-transfer/broken-variant",
        ["tools/validate_asset_registry.py", "check", str(bad_var_path),
         "--reference-registry", str(REF_REG), "--root", str(PILOT)], "fail"))

    # R7 原则：stale 资产是事实，不是错误（exit 0 + NOTE）
    stale = copy.deepcopy(reg)
    stale["assets"][0]["status"] = "stale"
    stale_path = write_tmp(stale, "asset-registry.json")
    cases.append(case(
        "action-transfer/stale-is-a-note",
        ["tools/validate_asset_registry.py", "check", str(stale_path),
         "--reference-registry", str(REF_REG), "--root", str(PILOT)], "note"))

    width = max(len(c[0]) for c in cases)
    for name, ok, detail in cases:
        print(f"[{'PASS' if ok else 'FAIL'}] {name.ljust(width)}  {detail}")
    passed = sum(1 for c in cases if c[1])
    print(f"\nROUTE STANDARD SELFCHECK: {'PASS' if passed == len(cases) else 'FAIL'} ({passed}/{len(cases)})")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
