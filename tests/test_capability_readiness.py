"""B1 / B1.1 Capability Readiness Gate: structured h3_mode + provider -> registry lookup.

Rules pinned here (user decisions, 2026-12-08):
  - the required capability id is derived only from job.h3_mode (video.h3.<mode>)
  - provider comes from execution.engine; the plan must be approved
  - `verified` is a label, not proof: non-empty evidence + verified_at + model_id are
    required, and path-like evidence must exist on disk
  - the registry is validated against the core schema (no third-party dependency),
    and capability_id + provider pairs must be unique
  - the compiler gate is ON by default; the explicit bypass is flagged, not silent
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.drama_support import sample_plan, write_contract, write_plan  # noqa: E402


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"_cap_{name}", REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GATE = _load("check_capability_readiness")
BUILD = _load("build_drama_job_context")
CONS = _load("check_drama_consistency")

EXAMPLE = json.loads((REPO / "examples/drama/capability-registry.json").read_text(encoding="utf-8"))


def record(status: str = "verified", provider: str = "tela", max_duration=None,
           cap_id: str = "video.h3.ref2va", evidence=("runs/S01.mp4",), verified_at="2026-12-08",
           model_id="h3") -> dict:
    return {"capability_id": cap_id, "provider": provider, "model_id": model_id, "version": None,
            "limits": {"max_duration_seconds": max_duration},
            "evidence": list(evidence), "verified_at": verified_at, "status": status}


def registry(*caps: dict) -> dict:
    return {"schema_version": "capability-registry/v1", "capabilities": list(caps)}


def project(tmp_path: Path, reg: dict | None, engine: str | None = "tela",
            declared: list | None = None, status: str = "approved",
            with_evidence_files: bool = True) -> Path:
    root = tmp_path / "proj"
    root.mkdir(parents=True)
    plan = sample_plan()
    plan["status"] = status
    write_plan(root, plan)
    write_contract(root)
    (root / "task/common").mkdir(parents=True, exist_ok=True)
    if reg is not None:
        (root / "task/common/capability-registry.json").write_text(
            json.dumps(reg, ensure_ascii=False), encoding="utf-8")
        if with_evidence_files:
            for cap in reg["capabilities"]:
                for ev in cap.get("evidence") or []:
                    if GATE._looks_like_path(ev):
                        f = root / ev
                        f.parent.mkdir(parents=True, exist_ok=True)
                        f.write_text("run", encoding="utf-8")
    if engine:
        ctx = {"execution": {"engine": engine}}
        if declared is not None:
            ctx["execution"]["capabilities"] = declared
        (root / "task/creative_context.json").write_text(json.dumps(ctx), encoding="utf-8")
    return root


def check(root: Path) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = GATE.main([str(root), "--json"])
    return rc, json.loads(buf.getvalue())


def codes(report: dict) -> list[str]:
    return [c for _, c, _ in report["errors"] + report["warnings"]]


# ------------------------------------------------------------------ shipped example

def test_shipped_example_is_schema_valid_unverified_record():
    cap = EXAMPLE["capabilities"][0]
    assert cap["capability_id"] == "video.h3.ref2va" and cap["provider"] == "tela"
    assert cap["status"] == "unverified" and cap["evidence"] == []
    assert GATE.validate_schema(EXAMPLE, GATE.load_json(GATE.SCHEMA_PATH)) == []
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(EXAMPLE, GATE.load_json(GATE.SCHEMA_PATH))


def test_built_in_validator_agrees_with_jsonschema_on_invalid_docs():
    schema = GATE.load_json(GATE.SCHEMA_PATH)
    bad = [
        registry({**record(), "unexpected": 1}),                 # additionalProperties
        registry(record(status="proven")),                      # enum
        registry(record(evidence=[1])),                         # items type
        {"schema_version": "capability-registry/v2", "capabilities": []},  # const
        {"schema_version": "capability-registry/v1"},            # required
        registry({"capability_id": "", "provider": "tela", "status": "unverified"}),  # minLength
    ]
    jsonschema = pytest.importorskip("jsonschema")
    for doc in bad:
        own = GATE.validate_schema(doc, schema)
        assert own, doc
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(doc, schema)


def test_shipped_example_blocks_compilation(tmp_path: Path):
    rc, report = check(project(tmp_path, EXAMPLE))
    assert rc == 1 and "E_CAPABILITY_UNVERIFIED" in codes(report)
    assert "W_CAPABILITY_KNOWN_LIMIT" in codes(report)


# ------------------------------------------------------------------ verified needs evidence

def test_verified_with_evidence_passes(tmp_path: Path):
    rc, report = check(project(tmp_path, registry(record(max_duration=15))))
    assert rc == 0 and not [c for c in codes(report) if c.startswith("E_")]


@pytest.mark.parametrize("kwargs,create_files", [
    ({"evidence": ()}, True), ({"verified_at": None}, True), ({"model_id": None}, True),
    ({"evidence": ("runs/missing.mp4",)}, False),
])
def test_verified_without_real_evidence_is_rejected(tmp_path: Path, kwargs: dict, create_files: bool):
    rc, report = check(project(tmp_path, registry(record(**kwargs)), with_evidence_files=create_files))
    assert rc == 1 and "E_CAPABILITY_EVIDENCE_MISSING" in codes(report)


def test_degraded_and_unavailable_block(tmp_path: Path):
    for status in ("degraded", "unavailable"):
        rc, report = check(project(tmp_path / status, registry(record(status))))
        assert rc == 1 and "E_CAPABILITY_UNVERIFIED" in codes(report)


# ------------------------------------------------------------------ registry integrity

def test_missing_registry_and_missing_record(tmp_path: Path):
    rc, report = check(project(tmp_path / "a", None))
    assert rc == 1 and "E_REGISTRY_SCHEMA" in codes(report) and "E_CAPABILITY_MISSING" in codes(report)
    rc, report = check(project(tmp_path / "b", registry(record(cap_id="video.h3.i2va"))))
    assert rc == 1 and "E_CAPABILITY_MISSING" in codes(report)


def test_schema_invalid_record_blocks(tmp_path: Path):
    bad = registry({**record(), "confidence": "C1"})  # C-levels never live in the registry
    rc, report = check(project(tmp_path, bad))
    assert rc == 1 and "E_REGISTRY_SCHEMA" in codes(report)


def test_duplicate_capability_provider_blocks(tmp_path: Path):
    dup = registry(record(), record(provider="Tela", max_duration=3))
    rc, report = check(project(tmp_path, dup))
    assert rc == 1 and "E_REGISTRY_DUPLICATE" in codes(report)


# ------------------------------------------------------------------ plan / provider

def test_unapproved_plan_blocks(tmp_path: Path):
    rc, report = check(project(tmp_path, registry(record()), status="draft"))
    assert rc == 1 and "E_CAPABILITY_PLAN_NOT_APPROVED" in codes(report)


def test_provider_mismatch_blocks(tmp_path: Path):
    rc, report = check(project(tmp_path, registry(record(provider="comfyui")), engine="tela"))
    assert rc == 1 and "E_CAPABILITY_PROVIDER_MISMATCH" in codes(report)


def test_engine_unknown_blocks(tmp_path: Path):
    rc, report = check(project(tmp_path, registry(record()), engine=None))
    assert rc == 1 and "E_CAPABILITY_ENGINE_UNKNOWN" in codes(report)


def test_duration_over_verified_limit_blocks(tmp_path: Path):
    rc, report = check(project(tmp_path, registry(record(max_duration=10))))  # S01 is 12.4s
    assert rc == 1 and "E_CAPABILITY_DURATION_EXCEEDED" in codes(report)


def test_declared_capability_without_record_only_warns(tmp_path: Path):
    rc, report = check(project(tmp_path, registry(record()), declared=["video.ref2va"]))
    assert rc == 0 and "W_CAPABILITY_DECLARED_UNREGISTERED" in codes(report)


def test_required_id_comes_from_mode_only():
    assert GATE.required_capability_id("Ref2VA") == "video.h3.ref2va"
    assert GATE.required_capability_id("FL2VA") == "video.h3.fl2va"


# ------------------------------------------------------------------ compiler gate is default-on

def test_build_context_gate_default_on_and_bypass_is_flagged(tmp_path: Path):
    root = project(tmp_path, EXAMPLE)
    plan = root / "task/drama/drama-plan.json"
    ctx_dir = root / "task/drama/contexts"

    assert BUILD.main([str(plan), "--job", "S01"]) == 3  # unverified: no flag needed to block
    assert BUILD.main([str(plan), "--job", "S01", "--out", str(ctx_dir / "S01.json"),
                       "--no-capability-gate"]) == 0
    ctx = json.loads((ctx_dir / "S01.json").read_text(encoding="utf-8"))
    assert ctx["capability"] == {"required_capability_id": "video.h3.ref2va",
                                 "provider": "tela", "gate": "bypassed"}
    buf, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        rc = CONS.main(["--root", str(root), "--plan", "task/drama/drama-plan.json",
                        "--context-dir", "task/drama/contexts", "--json"])
    assert rc == 1 and json.loads(buf.getvalue())["counts"]["CAPABILITY_BYPASSED"] == 1

    (root / "runs").mkdir()
    (root / "runs/S01.mp4").write_text("real run", encoding="utf-8")
    (root / "task/common/capability-registry.json").write_text(
        json.dumps(registry(record(max_duration=15))), encoding="utf-8")
    assert BUILD.main([str(plan), "--job", "S01", "--out", str(ctx_dir / "S01.json")]) == 0
    ctx = json.loads((ctx_dir / "S01.json").read_text(encoding="utf-8"))
    assert ctx["capability"]["gate"] == "passed"
    assert ctx["h3_limits"] == {"max_duration_seconds": 15}


def test_build_context_gate_rejects_draft_plan_even_when_verified(tmp_path: Path):
    root = project(tmp_path, registry(record()), status="draft")
    buf, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        rc = BUILD.main([str(root / "task/drama/drama-plan.json"), "--job", "S01"])
    assert rc == 3 and "E_CAPABILITY_PLAN_NOT_APPROVED" in err.getvalue()
