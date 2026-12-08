"""B1 Capability Readiness Gate: structured h3_mode + provider -> registry lookup.

Rules pinned here (user decision, 2026-12-08):
  - the required capability id is derived only from job.h3_mode (video.h3.<mode>)
  - provider comes from execution.engine; status must be verified to pass
  - unverified / missing / provider mismatch all block; nothing upgrades a status
  - the shipped example registry validates against the core schema
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.drama_support import sample_plan, write_plan  # noqa: E402


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"_cap_{name}", REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GATE = _load("check_capability_readiness")
BUILD = _load("build_drama_job_context")

EXAMPLE = json.loads((REPO / "examples/drama/capability-registry.json").read_text(encoding="utf-8"))


def record(status: str = "unverified", provider: str = "tela", max_duration=None,
           cap_id: str = "video.h3.ref2va") -> dict:
    return {"capability_id": cap_id, "provider": provider, "model_id": None, "version": None,
            "limits": {"max_duration_seconds": max_duration}, "evidence": [], "status": status}


def registry(*caps: dict) -> dict:
    return {"schema_version": "capability-registry/v1", "capabilities": list(caps)}


def project(tmp_path: Path, reg: dict | None, engine: str | None = "tela",
            declared: list | None = None) -> Path:
    root = tmp_path / "proj"
    root.mkdir(parents=True)
    write_plan(root, sample_plan())
    (root / "task/common").mkdir(parents=True, exist_ok=True)
    if reg is not None:
        (root / "task/common/capability-registry.json").write_text(
            json.dumps(reg, ensure_ascii=False), encoding="utf-8")
    if engine:
        ctx = {"execution": {"engine": engine}}
        if declared is not None:
            ctx["execution"]["capabilities"] = declared
        (root / "task/creative_context.json").write_text(json.dumps(ctx), encoding="utf-8")
    return root


def codes(root: Path, *extra: str) -> tuple[int, list[str]]:
    rc = GATE.main([str(root), "--json", *extra])
    out = json.loads(_capture_json(root, *extra))
    return rc, [c for _, c, _ in out["errors"] + out["warnings"]]


def _capture_json(root: Path, *extra: str) -> str:
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        GATE.main([str(root), "--json", *extra])
    return buf.getvalue()


def test_shipped_example_is_schema_valid_unverified_record():
    cap = EXAMPLE["capabilities"][0]
    assert EXAMPLE["schema_version"] == "capability-registry/v1"
    assert cap["capability_id"] == "video.h3.ref2va" and cap["provider"] == "tela"
    assert cap["status"] == "unverified" and cap["evidence"] == []
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((REPO / "core/schemas/capability-registry.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(EXAMPLE, schema)


def test_shipped_example_blocks_compilation(tmp_path: Path):
    root = project(tmp_path, EXAMPLE)
    rc, found = codes(root)
    assert rc == 1 and "E_CAPABILITY_UNVERIFIED" in found
    assert "W_CAPABILITY_KNOWN_LIMIT" in found


def test_verified_same_provider_passes(tmp_path: Path):
    root = project(tmp_path, registry(record("verified", "tela", 15)))
    rc, found = codes(root)
    assert rc == 0 and not [c for c in found if c.startswith("E_")]


def test_degraded_and_unavailable_block(tmp_path: Path):
    for status in ("degraded", "unavailable"):
        root = project(tmp_path / status, registry(record(status)))
        rc, found = codes(root)
        assert rc == 1 and "E_CAPABILITY_UNVERIFIED" in found


def test_missing_registry_and_missing_record(tmp_path: Path):
    rc, found = codes(project(tmp_path / "a", None))
    assert rc == 1 and "E_REGISTRY_SCHEMA" in found and "E_CAPABILITY_MISSING" in found
    rc, found = codes(project(tmp_path / "b", registry(record("verified", cap_id="video.h3.i2va"))))
    assert rc == 1 and "E_CAPABILITY_MISSING" in found


def test_provider_mismatch_blocks(tmp_path: Path):
    root = project(tmp_path, registry(record("verified", provider="comfyui")), engine="tela")
    rc, found = codes(root)
    assert rc == 1 and "E_CAPABILITY_PROVIDER_MISMATCH" in found


def test_engine_unknown_blocks(tmp_path: Path):
    root = project(tmp_path, registry(record("verified")), engine=None)
    rc, found = codes(root)
    assert rc == 1 and "E_CAPABILITY_ENGINE_UNKNOWN" in found


def test_duration_over_verified_limit_blocks(tmp_path: Path):
    root = project(tmp_path, registry(record("verified", "tela", 10)))  # S01 is 12.4s
    rc, found = codes(root)
    assert rc == 1 and "E_CAPABILITY_DURATION_EXCEEDED" in found


def test_declared_capability_without_record_only_warns(tmp_path: Path):
    root = project(tmp_path, registry(record("verified")), declared=["video.ref2va"])
    rc, found = codes(root)
    assert rc == 0 and "W_CAPABILITY_DECLARED_UNREGISTERED" in found


def test_required_id_comes_from_mode_only():
    assert GATE.required_capability_id("Ref2VA") == "video.h3.ref2va"
    assert GATE.required_capability_id("FL2VA") == "video.h3.fl2va"


def test_build_context_gate_blocks_then_allows(tmp_path: Path):
    root = project(tmp_path, EXAMPLE)
    plan = root / "task/drama/drama-plan.json"
    assert BUILD.main([str(plan), "--job", "S01", "--capability-gate"]) == 3
    assert BUILD.main([str(plan), "--job", "S01"]) == 0  # without the flag: permissive, unchanged
    (root / "task/common/capability-registry.json").write_text(
        json.dumps(registry(record("verified", "tela", 15))), encoding="utf-8")
    assert BUILD.main([str(plan), "--job", "S01", "--capability-gate"]) == 0
