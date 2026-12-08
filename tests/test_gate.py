"""tools/gate.py - the single post-writing command for every route.

Pins: route detection, the step plan per route (every underlying tool exists), the
drama chain (design validator -> stamp -> capability -> all Job contexts -> consistency),
stamp behaviour on creative_context.json, and fail-closed delivery checks.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.test_capability_readiness import project, record, registry  # noqa: E402


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"_gate_{name}", REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GATE = _load("gate")


def _run(root: Path, *extra: str) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = GATE.main([str(root), *extra])
    return rc, buf.getvalue()


def _units():
    return json.loads((REPO / "core/quality/route-units.json").read_text(encoding="utf-8"))


def test_every_route_plan_only_references_existing_tools_and_registered_design(tmp_path: Path):
    units = _units()
    root = tmp_path / "proj"
    root.mkdir()
    for c in units["plan_contracts"].values():  # touch every design file so no step is skipped
        if c.get("path") and c["path"] != "reverse-engineering/":
            (root / c["path"]).parent.mkdir(parents=True, exist_ok=True)
            (root / c["path"]).touch()
    for route in ("dance", "drama", "motion_transfer", "galgame"):
        steps = GATE.plan(root, route, units["routes"][route], units["plan_contracts"])
        names = [s["check"] for s in steps]
        assert names[0] == "input-context" and names[-1] in ("drama-prompt-audit", "h3-contract-audit", "delivery-files")
        for key in units["routes"][route]["design"]:
            if units["plan_contracts"][key].get("validator"):
                assert f"design:{key}" in names, route
        for s in steps:
            if "argv" in s:
                assert Path(s["argv"][5]).is_file(), s["argv"]
    mv = [s for s in GATE.plan(root, "motion_transfer", units["routes"]["motion_transfer"], units["plan_contracts"])
          if s["check"] == "design:transfer_plan"][0]["argv"]
    assert "master/motion-sequence.json" in mv and mv[-2:] == ["--gate-status", "task/gate-status.json"]
    assert mv.count("master/transfer-plan.json") == 1
    sb = [s for s in GATE.plan(root, "dance", units["routes"]["dance"], units["plan_contracts"])
          if s["check"] == "design:storyboard"][0]["argv"]
    assert "task/dance-composition.json" in sb and sb[sb.index("--storyboard") + 1] == "task/storyboard.json"


def test_route_detection(tmp_path: Path):
    (tmp_path / "task").mkdir()
    assert GATE.detect_route(tmp_path) is None
    (tmp_path / "task/build-config.json").write_text('{"mode": "dance"}', encoding="utf-8")
    assert GATE.detect_route(tmp_path) == "dance"
    (tmp_path / "task/creative_context.json").write_text('{"route": "drama"}', encoding="utf-8")
    assert GATE.detect_route(tmp_path) == "drama"
    rc, out = _run(tmp_path / "nope")
    assert rc == 2


def _drama(tmp_path: Path, reg: dict) -> Path:
    root = project(tmp_path, reg)  # approved plan + contract + registry + execution.engine
    ctx_path = root / "task/creative_context.json"
    ctx = json.loads(ctx_path.read_text(encoding="utf-8"))
    ctx["route"] = "drama"
    ctx_path.write_text(json.dumps(ctx), encoding="utf-8")
    # make the approved fixture plan satisfy the approval contract (review refs + contract hash)
    plan_path = root / "task/drama/drama-plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["review_refs"] = ["task/reviews/r1.json"]
    plan["input_hashes"] = {"contract": GATE.sha256_file(root / "task/common/user-contract.json")}
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return root


def test_drama_chain_and_stamp(tmp_path: Path):
    root = _drama(tmp_path, registry(record(max_duration=15)))
    rc, out = _run(root)
    assert rc == 1  # no creative_context route / master / prompts yet -> fail closed
    assert "[OK] design:drama_plan" in out
    assert "[OK] capability-registry" in out and "[OK] job-contexts" in out and "[OK] context-consistency" in out
    assert sorted(p.name for p in (root / "task/generation/contexts").glob("*.json")) == ["S01.json", "S02.json"]
    assert "[FAIL] delivery-files" in out and "[FAIL] whole-work-first" in out
    # stamp recorded the real hash and the contract state without the model doing it by hand
    ctx = json.loads((root / "task/creative_context.json").read_text(encoding="utf-8"))
    assert ctx["design"]["drama_plan"]["path"] == "task/drama/drama-plan.json"
    assert len(ctx["design"]["drama_plan"]["sha256"]) == 64
    assert ctx["gate"]["contract"]["status"] == "CONTRACT_PASS"
    assert (root / "task/contract-check.json").is_file()
    assert "[STAMP] design.drama_plan" in out and "[STAMP] gate.contract" in out
    rc, out = _run(root)  # second run: stamp is a no-op
    assert "[OK] stamp" in out


def test_unverified_registry_is_reported_once_with_its_code(tmp_path: Path):
    root = _drama(tmp_path, registry(record(status="unverified")))
    rc, out = _run(root)
    assert rc == 1 and "[FAIL] capability-registry" in out and "E_CAPABILITY_UNVERIFIED" in out
    assert "[FAIL] job-contexts" in out


def test_report_file_holds_the_complete_output(tmp_path: Path):
    root = _drama(tmp_path, registry(record(status="unverified")))
    rc, out = _run(root, "--report", "task/gate-report.md")
    assert rc == 1
    report = (root / "task/gate-report.md").read_text(encoding="utf-8")
    assert "GATE FAIL route=drama" in report and "[FAIL] capability-registry" in report
    assert "E_CAPABILITY_UNVERIFIED" in report


def test_no_stamp_leaves_manifest_untouched(tmp_path: Path):
    root = _drama(tmp_path, registry(record()))
    before = (root / "task/creative_context.json").read_text(encoding="utf-8")
    _run(root, "--no-stamp")
    assert (root / "task/creative_context.json").read_text(encoding="utf-8") == before
    assert not (root / "task/contract-check.json").exists()
