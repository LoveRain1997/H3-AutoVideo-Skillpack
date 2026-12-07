"""Creative OS Core - schema conformance: sample documents validate against the
JSON Schema contracts (draft-07). Skipped when jsonschema is unavailable."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.creative_os_support import (  # noqa: E402
    SCHEMAS, sample_asset_registry, sample_canon, sample_project_index,
    sample_reference_registry, sample_source_manifest,
)

jsonschema = pytest.importorskip("jsonschema")


def validate(name: str, doc: dict) -> None:
    schema = json.loads((SCHEMAS / name).read_text(encoding="utf-8"))
    jsonschema.validate(doc, schema)


def test_all_schema_files_are_valid_draft07():
    for path in sorted(SCHEMAS.glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        validator_cls = jsonschema.validators.validator_for(schema)
        validator_cls.check_schema(schema)


def test_creative_project_example():
    validate("creative-project.schema.json", sample_project_index())


def test_user_contract_example():
    doc = {
        "schema_version": "user-contract/v1",
        "project_id": "PRJ-20261207-001",
        "goal": {"summary": "制作一集电影感短剧", "use_case": "短视频平台",
                 "deliverables": ["director_plan", "h3_prompts", "rendered_video"]},
        "verbatim_requests": [{"id": "VR-01", "text": "图1背景必须保留", "source": "user_message"}],
        "constraints": [{"id": "HC-01", "kind": "hard", "statement": "图1完整控制人物和场景",
                          "scope": ["identity", "costume", "environment", "lighting"],
                          "applies_to": ["all_scenes"],
                          "failure_condition": "生成结果改写图1背景或服装"}],
        "quality_goals": [{"id": "QG-01", "statement": "镜头具有明确叙事动机", "priority": "high"}],
        "preferences": [{"id": "P-01", "category": "camera_style",
                          "value": "近距离、流畅、有动机的运镜", "strength": "preferred"}],
        "creative_freedom": ["允许导演自主设计分镜和表演"],
        "adaptation_policy": "light",
        "approval_gates": ["canonical_anchor_change", "lora_enable", "paid_generation"],
        "accepted_tradeoffs": [],
        "open_questions": [],
        "contract_version": 1,
    }
    validate("user-contract.schema.json", doc)


def test_source_manifest_example():
    validate("source-manifest.schema.json", sample_source_manifest())


def test_canon_example():
    validate("canon.schema.json", sample_canon())


def test_reference_registry_example():
    validate("reference-registry.schema.json", sample_reference_registry())


def test_asset_registry_example(tmp_path):
    validate("asset-registry.schema.json", sample_asset_registry(tmp_path))


def test_decision_example():
    validate("decision.schema.json", {
        "decision_id": "DEC-001", "domain": "drama",
        "question": "观众先看到信件还是先看到角色的反应？",
        "options_considered": ["先给信件特写", "先给角色反应", "同框延迟揭示"],
        "chosen": "同框延迟揭示",
        "reason_summary": "先让观众感到角色反应异常，再给证据以形成重新理解",
        "tradeoffs": ["镜头需要更准确的焦点安排"],
        "evidence_refs": ["CAN-001", "REF-001"],
        "affected_artifacts": ["task/drama/drama-plan.json"],
        "approved_by": "director_agent", "status": "accepted",
        "created_at": "2026-12-07T10:00:00+08:00",
    })


def test_artifact_example():
    validate("artifact.schema.json", {
        "artifact_id": "ART-DRAMA-PLAN-001", "kind": "domain_plan", "domain": "drama",
        "path": "task/drama/drama-plan.json", "version": 1, "status": "approved",
        "depends_on": ["ART-CONTRACT-001"],
        "input_hashes": {"user_contract": "a" * 64},
        "created_by": "drama-director", "created_at": "2026-12-07T10:00:00+08:00",
    })


def test_review_report_example():
    validate("review-report.schema.json", {
        "schema_version": "review-report/v2", "review_id": "REV-001",
        "artifact_ref": "task/drama/drama-plan.json", "artifact_hash": "b" * 64,
        "review_type": "plan", "reviewer_type": "independent_agent",
        "status": "REVISE",
        "findings": [{"finding_id": "F-001", "severity": "major",
                       "dimension": "audience_information",
                       "refs": ["SC01-SH03"],
                       "evidence_location": "SC01-SH03@00:04.2",
                       "impact": "关键证据在预期揭示之前已经出现",
                       "repair_scope": "修改 SC01-SH02/SH03 的构图和焦点顺序",
                       "recommendation": "先保持证据在画外，直到角色反应后再进入画面",
                       "certainty": "high"}],
        "independence_basis": "critique_context_reloaded_from_original_sources",
        "review_session": {"creator_session": "sess-creator", "reviewer_session": "sess-reviewer",
                           "saw_self_review": False, "independence_level": "separate_context"},
        "reviewed_version": 1, "created_at": "2026-12-07T10:00:00+08:00",
    })


def test_execution_record_example():
    validate("execution-record.schema.json", {
        "schema_version": "execution-record/v1", "execution_id": "EXE-001",
        "artifact_ref": "ART-PROMPT-001", "provider": "comfyui",
        "capability_id": "video.h3.ref2va", "model_id": "m", "workflow_hash": "c" * 64,
        "input_hash": "d" * 64, "prompt_hash": "e" * 64, "seed": 123456,
        "attempt": 1, "remote_job_id": None, "status": "planned",
        "output_paths": [], "error": None,
        "created_at": "2026-12-07T10:00:00+08:00",
        "updated_at": "2026-12-07T10:00:00+08:00",
    })


def test_capability_registry_example():
    validate("capability-registry.schema.json", {
        "schema_version": "capability-registry/v1",
        "capabilities": [{"capability_id": "video.h3.ref2va", "provider": "local_comfyui",
                           "model_id": "m", "version": "1",
                           "input_types": ["text", "image"],
                           "reference_support": ["picture", "subject"],
                           "limits": {"max_duration_seconds": 15},
                           "workflow": {"path": "workflows/video.api.json", "sha256": "f" * 64},
                           "verified_at": "2026-12-07T10:00:00+08:00",
                           "evidence": ["实际运行记录"], "known_limits": [],
                           "status": "verified"}],
    })
