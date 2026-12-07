"""Shared helpers for the Creative OS core tests.

Loads the core validator tools by file path (tools/ is not a package) and
provides builders for minimal-but-valid Core documents used as fixtures.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
SCHEMAS = REPO / "core" / "schemas"


def _load(name: str):
    if f"_tool_{name}" in sys.modules:
        return sys.modules[f"_tool_{name}"]
    spec = importlib.util.spec_from_file_location(f"_tool_{name}", TOOLS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"_tool_{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


validate_project_state = _load("validate_project_state")
validate_asset_registry = _load("validate_asset_registry")
init_creative_project = _load("init_creative_project")


def run_tool(mod, *argv: str) -> tuple[int, str, str]:
    """Run a validator tool's main() in-process; returns (exit_code, stdout, stderr)."""
    import contextlib
    import io
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = mod.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def codes(report_json: dict, family: str) -> list[dict]:
    return [e for e in report_json.get("errors", []) if e["code"].startswith(family)]


# ---------------------------------------------------------------- document builders

def empty_source_manifest() -> dict:
    return {"schema_version": "source-manifest/v1", "sources": []}


def empty_canon() -> dict:
    return {"schema_version": "canon/v1", "entries": []}


def empty_reference_registry() -> dict:
    return {"schema_version": "reference-registry/v1", "references": []}


def empty_asset_registry() -> dict:
    return {"schema_version": "asset-registry/v1", "assets": []}


def sample_source_manifest() -> dict:
    return {
        "schema_version": "source-manifest/v1",
        "sources": [
            {"source_id": "SRC-001", "kind": "novel", "path": "input/story.txt",
             "origin": "user_supplied", "authority": "primary_source",
             "scope": ["plot", "dialogue", "character_facts"]},
            {"source_id": "SRC-002", "kind": "image", "path": "reference/figure1.png",
             "origin": "user_supplied", "authority": "reference"},
        ],
    }


def sample_reference_registry() -> dict:
    full_authority = {dim: "authoritative" for dim in [
        "identity", "face", "hair", "costume", "body_proportion", "environment",
        "lighting", "color_palette", "composition"]}
    full_authority.update({"pose": "reference_only", "action": "reference_only",
                           "props": "reference_only", "camera": "reference_only",
                           "style": "reference_only", "text_overlay": "not_provided"})
    return {
        "schema_version": "reference-registry/v1",
        "references": [
            {"reference_id": "REF-001", "source_id": "SRC-002", "media_type": "image",
             "path": "reference/figure1.png", "role": "world_master",
             "subjects": ["CHAR-A"], "authority": full_authority,
             "scope": ["all_segments"], "retention": "full_preservation",
             "approval_status": "user_confirmed"},
        ],
    }


def sample_canon() -> dict:
    return {
        "schema_version": "canon/v1",
        "entries": [
            {"canon_id": "CAN-001", "entity_type": "character", "entity_id": "CHAR-A",
             "claim": "角色A不知道信件已被替换", "epistemic_status": "source_fact",
             "source_refs": [{"source_id": "SRC-001", "locator": "第3章第4段"}],
             "confidence": "high", "valid_scope": "whole_project",
             "supersedes": [], "status": "active"},
            {"canon_id": "CAN-002", "entity_type": "event", "entity_id": "EV-01",
             "claim": "信件在第二场被替换", "epistemic_status": "safe_inference",
             "confidence": "medium", "valid_scope": "whole_project",
             "supersedes": [], "status": "active"},
        ],
    }


def write_asset_file(root: Path, rel: str, content: bytes = b"png-bytes") -> str:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def sample_asset_registry(root: Path) -> dict:
    sha = write_asset_file(root, "assets/characters/char-a/base.png")
    write_asset_file(root, "assets/characters/char-a/smile.png")
    return {
        "schema_version": "asset-registry/v1",
        "assets": [
            {"asset_id": "AST-CHAR-A-BASE", "asset_type": "character_anchor",
             "owner_id": "CHAR-A", "canonical": True, "canonical_asset_id": None,
             "variant_of": None, "state_key": "base",
             "path": "assets/characters/char-a/base.png", "sha256": sha,
             "refs": ["REF-001"],
             "generation": {"provider": None, "model": None, "workflow_hash": None, "seed": None},
             "approval": {"status": "approved", "approved_by": "user", "approved_at": None},
             "immutable_dimensions": ["identity", "face", "hair", "costume"],
             "mutable_dimensions": ["expression", "pose"], "status": "active"},
            {"asset_id": "AST-CHAR-A-SMILE", "asset_type": "expression",
             "owner_id": "CHAR-A", "canonical": False,
             "canonical_asset_id": "AST-CHAR-A-BASE", "variant_of": "AST-CHAR-A-BASE",
             "state_key": "smiling", "path": "assets/characters/char-a/smile.png",
             "refs": ["REF-001"], "approval": {"status": "draft"},
             "immutable_dimensions": ["identity"], "mutable_dimensions": ["expression"],
             "status": "active"},
        ],
    }


def sample_project_index(root_rel: dict | None = None, **overrides) -> dict:
    doc = {
        "schema_version": "creative-project/v1",
        "project_id": "PRJ-20261207-001",
        "title": "Test project",
        "primary_domain": "drama",
        "supporting_domains": ["asset", "audio"],
        "task_type": "short_drama_episode",
        "status": "planning",
        "authorities": {
            "user_contract": "task/common/user-contract.json",
            "source_manifest": "task/common/source-manifest.json",
            "canon": "task/common/canon.json",
            "reference_registry": "task/common/reference-registry.json",
            "asset_registry": "task/common/asset-registry.json",
        },
        "artifacts": {
            "decisions": "task/common/decisions.jsonl",
            "reviews_dir": "task/reviews",
            "feedback_dir": "task/feedback",
        },
        "domain_plans": {},
        "execution_refs": {"video_project": None, "galgame_project": None},
        "created_at": "2026-12-07T10:00:00+08:00",
        "updated_at": "2026-12-07T10:00:00+08:00",
    }
    if root_rel:
        doc["authorities"].update(root_rel)
    doc.update(overrides)
    return doc


def scaffold_project(root: Path, *, with_samples: bool = True) -> Path:
    """Create a full valid project skeleton under root; returns the task dir."""
    task = root / "task"
    (task / "common").mkdir(parents=True, exist_ok=True)
    (task / "reviews").mkdir(exist_ok=True)
    (task / "feedback").mkdir(exist_ok=True)
    (task / "common" / "decisions.jsonl").write_text("", encoding="utf-8")
    docs = {
        "source-manifest.json": sample_source_manifest() if with_samples else empty_source_manifest(),
        "canon.json": sample_canon() if with_samples else empty_canon(),
        "reference-registry.json": sample_reference_registry() if with_samples else empty_reference_registry(),
        "asset-registry.json": sample_asset_registry(root) if with_samples else empty_asset_registry(),
    }
    for name, doc in docs.items():
        (task / "common" / name).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "input").mkdir(parents=True, exist_ok=True)
    (root / "input" / "story.txt").write_text("第一章\n测试原文\n", encoding="utf-8")
    (root / "reference").mkdir(parents=True, exist_ok=True)
    (root / "reference" / "figure1.png").write_bytes(b"png-bytes")
    (task / "common" / "user-contract.json").write_text(json.dumps({
        "schema_version": "user-contract/v1",
        "project_id": "PRJ-20261207-001",
        "goal": {"summary": "测试项目", "deliverables": ["director_plan"]},
        "verbatim_requests": [{"id": "VR-01", "text": "图1背景必须保留", "source": "user_message"}],
        "constraints": [{"id": "HC-01", "kind": "hard", "statement": "图1完整控制人物和场景",
                          "scope": ["identity", "costume", "environment", "lighting"],
                          "applies_to": ["all_scenes"],
                          "failure_condition": "生成结果改写图1背景或服装"}],
        "creative_freedom": ["允许导演自主设计分镜和表演"],
        "adaptation_policy": "light",
        "approval_gates": ["canonical_anchor_change", "paid_generation"],
        "contract_version": 1,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    index = sample_project_index()
    (task / "creative_project.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    return task
