"""Two-phase creative context gate regression: no circular dependency.

P0-1: --phase context must pass WITHOUT design artifacts or CONTRACT_PASS.
P0-2: skills use ONE form (the documented list); the legacy dict form and
      other legacy aliases are rejected, never silently accepted.
      execution engine/workflow/capabilities are actually verified.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "check_creative_context", REPO / "tools" / "check_creative_context.py")
GATE = importlib.util.module_from_spec(spec)
sys.modules["check_creative_context"] = GATE
spec.loader.exec_module(GATE)


def h(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(root: Path, rel: str, obj) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(obj, str):
        p.write_text(obj, encoding="utf-8")
    else:
        p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


@pytest.fixture()
def project(tmp_path):
    """Drama context with every required input registered, no design artifacts."""
    skills = []
    for name in ("drama-director", "novel-to-assets", "reference-mapper", "h3-multimodal-prompt"):
        src = REPO / "skills" / name / "SKILL.md"
        dst = write(tmp_path, f"skills/{name}/SKILL.md", src.read_text(encoding="utf-8"))
        skills.append({
            "skill_id": name, "path": f"skills/{name}/SKILL.md", "sha256": h(dst),
            "total_lines": len(dst.read_text(encoding="utf-8").splitlines()), "read": "full",
        })
    image = write(tmp_path, "reference/figure1.png", "png-bytes")
    script = write(tmp_path, "input/story.txt", "一段完整剧本")
    chars = write(tmp_path, "reference/characters.json", {"CHAR-A": "人物"})
    locs = write(tmp_path, "reference/locations.json", {"LOC-1": "场景"})
    workflow = write(tmp_path, "workflow.api.json", {"nodes": {}})
    write(tmp_path, "task/common/canon.json", {
        "schema_version": "canon/v1",
        "entries": [{"canon_id": "CAN-001", "entity_type": "character",
                     "entity_id": "CHAR-A", "claim": "角色在雨夜持有一份文件",
                     "epistemic_status": "source_fact", "confidence": "high",
                     "source_refs": [{"source_id": "SRC-001"}], "status": "active"}]})
    ctx = {
        "route": "drama", "unit": "episode-01", "task_type": "episode",
        "skills": skills,  # documented list form
        "materials": {
            "script": {"path": "input/story.txt", "sha256": h(script)},
            "characters": {"path": "reference/characters.json", "sha256": h(chars)},
            "locations": {"path": "reference/locations.json", "sha256": h(locs)},
            "images": [{"path": "reference/figure1.png", "sha256": h(image),
                        "inspected": True, "what_i_saw": "一位古装女子站在雨中废墟前，背后是灰色天空与残破旗帜，蓝色腰带、刺绣上衣与宽袖清晰可见，人物面向镜头右前方"}],
            "user_constraints": [{"text": "保留图1背景", "source": "user_message"}],
        },
        "execution": {"engine": "comfyui",
                      "workflow": {"path": "workflow.api.json", "sha256": h(workflow)},
                      "capabilities": ["video.ref2va"]},
    }
    write(tmp_path, "task/creative_context.json", ctx)
    return tmp_path, ctx


def run(root: Path, phase: str) -> tuple[bool, list[str]]:
    return GATE.check(root, phase)


def test_context_phase_passes_without_design_artifacts(project):
    root, ctx = project
    assert not (root / "task" / "drama" / "drama-plan.json").exists()
    ok, errs = run(root, "context")
    assert ok, errs


def test_design_phase_rejects_missing_design(project):
    root, ctx = project
    ok, errs = run(root, "design")
    assert not ok
    assert any("design.drama_plan" in e for e in errs)
    assert any("gate.contract" in e for e in errs)


def test_design_phase_passes_when_contract_ready(project):
    root, ctx = project
    plan = write(root, "task/drama/drama-plan.json", {"schema_version": "drama-director-plan/v1"})
    write(root, "task/contract-check.json", {"state": "CONTRACT_PASS"})
    ctx["design"] = {"drama_plan": {"path": "task/drama/drama-plan.json", "sha256": h(plan)}}
    ctx["gate"] = {"contract": {"status": "CONTRACT_PASS", "file": "task/contract-check.json"}}
    write(root, "task/creative_context.json", ctx)
    ok, errs = run(root, "design")
    assert ok, errs


def test_legacy_skills_dict_form_rejected(project):
    root, ctx = project
    ctx["skills"] = {e["skill_id"]: e for e in ctx["skills"]}
    write(root, "task/creative_context.json", ctx)
    ok, errs = run(root, "context")
    assert not ok
    assert any("字典是旧校验器形态" in e for e in errs)


def test_skill_hash_tamper_detected(project):
    root, ctx = project
    ctx["skills"][0]["sha256"] = "0" * 64
    write(root, "task/creative_context.json", ctx)
    ok, errs = run(root, "context")
    assert not ok and any("skill drama-director" in e for e in errs)


def test_execution_capability_must_be_evidenced(project):
    root, ctx = project
    ctx["execution"] = {"engine": "comfyui", "workflow": {"path": "workflow.api.json", "sha256": h(root / "workflow.api.json")}}
    write(root, "task/creative_context.json", ctx)
    ok, errs = run(root, "context")
    assert not ok and any("execution.capabilities" in e for e in errs)


def test_top_level_execution_location_is_documented(project):
    root, ctx = project
    assert "execution" in ctx  # top level is the normative location
    ok, errs = run(root, "context")
    assert ok, errs


def test_unknown_task_type_rejected(project):
    root, ctx = project
    ctx["task_type"] = "opera"  # not in the drama task_types table
    write(root, "task/creative_context.json", ctx)
    ok, errs = run(root, "context")
    assert not ok and any("task_type" in e for e in errs)


def test_knowledge_evidence_must_exist(project):
    root, ctx = project
    (root / "task" / "common" / "canon.json").unlink()
    ok, errs = run(root, "context")
    assert not ok and any("knowledge.drama" in e for e in errs)
