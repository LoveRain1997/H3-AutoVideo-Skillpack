#!/usr/bin/env python3
"""Read-only project diagnosis for build/preflight blockers.

Collects the same deterministic facts the gates already use into one compact
report: root causes and affected scope, source-vs-derived config drift, dual-track
audio wiring, model route evidence, and stale receipts.  It never writes files,
never authorizes generation and never invents artistic judgments.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
from h3_rules import prompt_contract  # noqa: E402


def _read(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def _file_sha(path: Path):
    if not path.is_file():
        return None
    import hashlib
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _canonical_map(value):
    """Normalize map specs so int/string node ids compare consistently."""
    if isinstance(value, list):
        return [_canonical_map(v) for v in value]
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k == "node" and isinstance(v, int):
                v = str(v)
            out[k] = _canonical_map(v)
        return out
    return value


def _schema_validate(root: Path, filename: str, doc):
    schema_path = REPO / "schemas" / filename
    if doc is None or not schema_path.is_file():
        return []
    schema = _read(schema_path)
    try:
        import jsonschema
        # Resolve same-directory $refs (capability/continuity/etc.) against the
        # schema directory just like gen_build_config does at build time.
        resolver = jsonschema.RefResolver(base_uri=schema_path.parent.as_uri() + "/",
                                          referrer=schema)
        jsonschema.validate(doc, schema, resolver=resolver)
        return []
    except Exception as exc:
        if exc.__class__.__name__ == "ValidationError":
            path = "/".join(str(x) for x in getattr(exc, "absolute_path", [])) or "/"
            return [f"{path}: {getattr(exc, 'message', str(exc))}"]
        return [f"schema check unavailable: {exc}"]


def _workflow_graph(root: Path, project: dict | None, build_cfg: dict | None):
    names = []
    for doc in (project or {}, build_cfg or {}):
        name = doc.get("video_workflow")
        if isinstance(name, str) and name and name not in names:
            names.append(name)
    for name in ("workflow.api.json",):
        if name not in names:
            names.append(name)
    for name in names:
        doc = _read(root / name)
        if isinstance(doc, dict):
            return name, doc
    return None, None


def _upstream_set(graph: dict, node_id: str):
    from capability_decision import _upstream
    seen, unknown = _upstream(graph, str(node_id))
    return set(seen) | {str(node_id)}, unknown


def _audio_wiring_errors(graph: dict, video_map: dict, label: str) -> list[str]:
    """Check wiring through the same AudioBindingContext used by DICI/build/runner."""
    if not isinstance(video_map, dict) or not isinstance(graph, dict):
        return []
    if not video_map.get("audio_input") and not video_map.get("audio_driver_input"):
        return []
    import audio_binding as ab
    scene = {"audio_file": "declared",
             "audio_driver_file": "declared" if video_map.get("audio_driver_input") else None}
    ctx = ab.resolve_audio_context(scene, video_map, graph, "tela" if any(
        n.get("class_type") == "TelaVideo" for n in graph.values()) else "comfyui")
    return ab.format_aggregated(ctx.diagnostics("diagnose", label))


def _config_section(root: Path, build_cfg: dict | None, project: dict | None):
    section = {
        "authority": {
            "workflow_nodes": "workflow.api.json / actual API graph",
            "user_bindings": "task/build-config.json",
            "asset_ids": "assets/manifest.json",
            "model_route": "task/model-plan.json",
            "compiled": "project.json (derived; never edit to override source facts)",
        },
        "drift": [],
        "dual_track": [],
        "schema_errors": [],
    }
    if not isinstance(build_cfg, dict):
        section["schema_errors"].append("task/build-config.json missing or unreadable")
        return section
    section["schema_errors"].extend(
        f"build-config: {x}" for x in _schema_validate(root, "build-config.schema.json", build_cfg))
    if project is not None:
        section["schema_errors"].extend(
            f"project: {x}" for x in _schema_validate(root, "project.schema.json", project))
    if not isinstance(project, dict):
        return section
    top_keys = ("audio_input", "audio_driver_input", "image_input_slots", "video_output", "prompt")
    b_vm = build_cfg.get("video_map") or {}
    p_vm = project.get("video_map") or {}
    for key in top_keys:
        if key in b_vm or key in p_vm:
            if _canonical_map(b_vm.get(key)) != _canonical_map(p_vm.get(key)):
                section["drift"].append({
                    "field": f"video_map.{key}",
                    "source": b_vm.get(key),
                    "derived": p_vm.get(key),
                })
    # Scene overrides are authoritative for their Job; compiled project scene map must follow.
    overrides = ((build_cfg.get("scenes") or {}).get("overrides") or {})
    project_scenes = {str(sc.get("id")): sc for sc in project.get("scenes") or [] if isinstance(sc, dict)}
    for jid, ov in overrides.items():
        if not isinstance(ov, dict) or jid not in project_scenes:
            continue
        p_sc = project_scenes[jid]
        b_sc = ov.get("video_map") or {}
        if not b_sc or not isinstance(p_sc.get("video_map"), dict):
            continue
        p_sc_vm = p_sc.get("video_map") or {}
        for key in top_keys:
            if key in b_sc or key in p_sc_vm:
                if _canonical_map(b_sc.get(key)) != _canonical_map(p_sc_vm.get(key)):
                    section["drift"].append({
                        "field": f"scenes.{jid}.video_map.{key}",
                        "source": b_sc.get(key),
                        "derived": p_sc_vm.get(key),
                    })
    return section


def _receipts_section(root: Path, route: str):
    out = {"prompt_review": {}, "reading_receipt": {}, "capability_decisions": {}}
    basis = None
    try:
        import check_deliverables as cd
        import review_coverage as rc
        basis = cd.audit_basis(root, route)
        evidence = rc.evaluate_evidence(root, route, basis)
        combined = rc.combined_audit_status(root, route, basis, evidence)
        if evidence.get("tampered"):
            state = "TAMPERED"
        elif combined.get("errors"):
            state = "BLOCKED"
        elif combined.get("complete"):
            state = "CURRENT"
        elif evidence.get("records"):
            state = "STALE"
        else:
            state = "MISSING"
        out["prompt_review"] = {
            "state": state,
            "covered_targets": sorted((combined.get("coverage") or {}).keys()),
            "missing_targets": combined.get("missing") or [],
            "assurance": combined.get("assurance") or [],
            "current_basis_sha256": basis.get("basis_sha256"),
            "current_prompt_sha256": basis.get("prompt_sha256"),
            "note": "Structured independent review evidence only; main-window self-check is not machine-signed.",
        }
    except Exception as exc:
        out["prompt_review"] = {"state": "ERROR", "detail": str(exc)}
    rr = _read(root / "task/reading-receipt.json")
    if isinstance(rr, dict):
        try:
            import reading_receipt as rrm
            current = rrm.contract_sha256()
            state = "CURRENT" if rr.get("contract_sha256") == current else "STALE"
            out["reading_receipt"] = {"state": state, "recorded": rr.get("contract_sha256"),
                                      "current": current}
        except Exception as exc:
            out["reading_receipt"] = {"state": "ERROR", "detail": str(exc)}
    else:
        out["reading_receipt"] = {"state": "MISSING"}
    try:
        import capability_decision as cd
        issues = cd.verify(root)
        out["capability_decisions"] = {"state": "PASS" if not issues else "BLOCKED",
                                       "count": len(issues), "issues": issues[:10]}
    except Exception as exc:
        out["capability_decisions"] = {"state": "ERROR", "detail": str(exc)}
    return out


def _model_route_section(root: Path, build_cfg: dict | None):
    import model_plan as mp
    plan_path = root / "task/model-plan.json"
    if not plan_path.is_file():
        return {"state": "implicit_workflow_native", "issues": []}, []
    plan = _read(plan_path)
    if not isinstance(plan, dict):
        return {"state": "INVALID", "issues": [{"code": "E_MODEL_PLAN_INVALID", "message": "unreadable"}]}, \
               [{"code": "E_MODEL_PLAN_INVALID", "reason": "task/model-plan.json unreadable"}]
    engine = (build_cfg or {}).get("engine")
    try:
        catalog = mp.load_catalog(REPO)
        issues = mp.check_plan(plan, catalog, engine=engine)
        resolution = mp.resolve_plan(plan, catalog, engine=engine) if not issues else None
        return {"state": "PASS" if not issues else "BLOCKED", "issues": issues,
                "routes": {jid: (row.get("model_route") or "registered_profile")
                           for jid, row in ((resolution or {}).get("jobs") or {}).items()}}, issues
    except Exception as exc:
        return {"state": "BLOCKED", "issues": [{"code": "E_MODEL_PLAN_INVALID", "message": str(exc)}]}, \
               [{"code": "E_MODEL_PLAN_INVALID", "reason": str(exc)}]


def diagnose(project, stage: str = "build") -> dict:
    root = Path(project).expanduser().resolve()
    build_cfg = _read(root / "task/build-config.json")
    project_doc = _read(root / "project.json")
    route = str((build_cfg or {}).get("mode") or (project_doc or {}).get("mode") or "dance")
    root_causes = []
    repair_actions = []

    # 1. DICI discovery/resolution root causes (read-only, live facts).
    capability = {"state": "NOT_RUN"}
    try:
        import capability_decision as cd
        import capability_engine as ce
        catalog = ce.load_catalog()
        inventory = cd.discover(root, catalog)
        req_path = root / "task/capability-requests.json"
        doc = ce.load_requests(req_path) if req_path.is_file() else None
        if doc is not None:
            resolved = cd.resolve_project(root, doc, catalog, inventory)
            capability = {
                "state": "PASS" if not resolved["summary"].get("hard_blocked") else "BLOCKED",
                "summary": resolved["summary"],
                "diagnosis": resolved.get("diagnosis") or [],
            }
            for cause in resolved.get("diagnosis") or []:
                root_causes.append({
                    "section": "capability",
                    "code": cause.get("code"),
                    "affected": len(cause.get("affected_request_ids") or []),
                    "reason": cause.get("reason"),
                    "repair_target": cause.get("repair_target"),
                    "action": cause.get("action"),
                })
            import audio_binding as _ab
            binding_issues = []
            audio_diags = []
            for jid, job in inventory.get("jobs", {}).items():
                for err in job.get("model_binding_errors") or []:
                    diag = _ab.decode_diagnostic(err)
                    if diag is not None:
                        audio_diags.append(diag)
                    else:
                        binding_issues.append({"job_id": jid, "error": err})
            if audio_diags:
                aggregated = _ab.aggregate_diagnostics(audio_diags)
                capability["audio_diagnostics"] = aggregated
                for diag in aggregated:
                    root_causes.append({
                        "section": "capability", "code": diag["code"],
                        "affected": diag.get("affected_count", 1),
                        "reason": json.dumps(diag, ensure_ascii=False, sort_keys=True),
                        "repair_target": "workflow graph audio wiring / effective scene video_map",
                        "action": diag.get("reason") or "按统一 AudioBindingContext 修复真实工作流接线；交付音轨接 CreateVideo.audio，驱动音轨接 H3 ref_audios。",
                    })
            if binding_issues:
                capability["model_binding_errors"] = binding_issues
                for item in binding_issues[:8]:
                    root_causes.append({
                        "section": "capability",
                        "code": item["error"].split(":", 1)[0],
                        "affected": 1,
                        "reason": f"{item['job_id']}: {item['error']}",
                        "repair_target": "workflow graph 或 model-plan.json",
                        "action": "按真实工作流节点修正模型/绑定声明；禁止自动替换模型。",
                    })
        else:
            capability = {"state": "NO_REQUESTS"}
    except Exception as exc:
        msg = str(exc)
        capability = {"state": "BLOCKED", "error": msg}
        if "model-plan" in msg or "MODEL_PLAN" in msg:
            code, target, action = ("E_MODEL_PLAN_BLOCKED", "task/model-plan.json + Model Plan / DICI",
                                    "修正 model-plan 路线、checkpoint/loader 或 reason；不要绕过模型白名单式报错。")
        elif "engine" in msg.lower():
            code, target, action = ("E_ENGINE_DISCOVERY_BLOCKED", "project.json / build-config.json engine",
                                    "确认锁定引擎与 build-config.engine 一致。")
        else:
            code, target, action = ("E_DISCOVERY_BLOCKED", "task/build-config.json + workflow",
                                    "按错误信息修复输入或工作流接线后重新运行 diagnose。")
        root_causes.append({"section": "capability", "code": code, "affected": 1, "reason": msg,
                            "repair_target": target, "action": action})

    # 2. Source vs derived config, dual-track wiring, schemas.
    config = _config_section(root, build_cfg, project_doc)
    wf_name, graph = _workflow_graph(root, project_doc, build_cfg)
    dual_track_errors = []
    if graph is not None and isinstance(build_cfg, dict):
        dual_track_errors.extend(_audio_wiring_errors(
            graph, (project_doc or {}).get("video_map") or {}, "project.video_map"))
        if (build_cfg.get("video_map") or {}) != ((project_doc or {}).get("video_map") or {}):
            dual_track_errors.extend(_audio_wiring_errors(
                graph, build_cfg.get("video_map") or {}, "build-config.video_map"))
    config["dual_track"] = dual_track_errors
    existing_audio_codes = {r.get("code") for r in root_causes if r.get("section") == "capability"}
    for msg in dual_track_errors:
        code = str(msg).split(" ", 1)[0]
        if code in existing_audio_codes:
            continue
        root_causes.append({"section": "config", "code": "DUAL_TRACK_AUDIO_WIRING", "affected": 1,
                            "reason": msg, "repair_target": "task/build-config.json video_map + workflow.api.json",
                            "action": "audio_input 接成片 CreateVideo.audio，audio_driver_input 接 H3 ref_audio；重跑 config generate/build，不改派生 project.json 反向覆盖源配置。"})
    for item in config["drift"][:8]:
        root_causes.append({"section": "config", "code": "DERIVED_CONFIG_DRIFT", "affected": 1,
                            "reason": f"{item['field']} source={item['source']!r} derived={item['derived']!r}",
                            "repair_target": "重新编译 project.json（不要反向手改派生配置）",
                            "action": "确认 task/build-config.json 与 workflow 为权威源后运行 h3av config generate --write / h3av build。"})
    for err in config["schema_errors"][:6]:
        root_causes.append({"section": "config", "code": "SCHEMA_MISMATCH", "affected": 1,
                            "reason": err, "repair_target": "Schema 与 config 合同",
                            "action": "按错误字段修复源配置；不要绕过 Schema。"})

    # 3. Model route.
    model_route, model_issues = _model_route_section(root, build_cfg)
    for issue in model_issues[:8]:
        root_causes.append({"section": "model", "code": issue.get("code"), "affected": 1,
                            "reason": issue.get("message"),
                            "repair_target": "task/model-plan.json",
                            "action": "修正模型路线声明；workflow_native/custom_model 由真实工作流节点验证，不要求登记官方 profile。"})

    # 4. Receipts and audit staleness.
    receipts = _receipts_section(root, route)
    pa = receipts.get("prompt_review") or {}
    if pa.get("state") not in ("CURRENT", "MISSING"):
        root_causes.append({"section": "receipts", "code": "PROMPT_REVIEW_STALE", "affected": 1,
                            "reason": f"independent prompt review state={pa.get('state')}; "
                                      f"missing={len(pa.get('missing_targets') or [])}",
                            "repair_target": "task/reviews/prompt-review-calls/",
                            "action": "运行 h3av review audit --project P --route R --native SESSION 重新获取独立审核；"
                                      "提示词或设计变化后只复审真实受影响目标，不伪造 PASS。"})
    if receipts.get("reading_receipt", {}).get("state") == "STALE":
        root_causes.append({"section": "receipts", "code": "READING_RECEIPT_STALE", "affected": 1,
                            "reason": "task/reading-receipt.json contract_sha256 与当前 Skill 合同不一致",
                            "repair_target": "task/reading-receipt.json",
                            "action": "运行 reading open --project P --stage intake --reset，再按阶段重新登记。"})
    cap_receipt = receipts.get("capability_decisions") or {}
    if cap_receipt.get("state") == "BLOCKED":
        # The live capability diagnosis above is the root-cause source; keep the
        # raw receipt check for stale hashes only so 89 rows are not repeated here.
        detail = (cap_receipt.get("issues") or ["capability decisions stale"])[0]
        root_causes.append({"section": "receipts", "code": "CAPABILITY_DECISIONS_STALE", "affected": 1,
                            "reason": str(detail),
                            "repair_target": "task/capability-discovery.json + task/capability-decisions.json",
                            "action": "运行 capability sync --project P --generate-config；只对真正变更的 Job 重做决策并更新 discovery_sha256。"})

    # Deterministic repair commands (no execution here).
    cmds = []
    if any(r["code"] == "READING_RECEIPT_STALE" for r in root_causes):
        cmds.append(f'python scripts/h3av.py reading open --project "{root}" --stage intake --reset')
    if any(r["section"] == "model" for r in root_causes):
        cmds.append(f'python scripts/h3av.py model-plan check --project "{root}"')
    if any(r["section"] == "capability" for r in root_causes):
        cmds.append(f'python scripts/h3av.py capability sync --project "{root}" --generate-config')
    if any(r["section"] == "config" for r in root_causes):
        cmds.append(f'python scripts/h3av.py config generate "{root}" --write')
    if any(r["code"] == "PROMPT_AUDIT_STALE" for r in root_causes):
        cmds.append(f'python scripts/h3av.py audit-basis --project "{root}" --route {route} --sync')
        cmds.append(f'python dance-quality-system/build_review_request.py --route {route} --project "{root}" --prompt-audit --write')
    repair_actions = list(dict.fromkeys(cmds))

    return {
        "schema": "project-diagnosis/v1",
        "project": str(root),
        "stage": stage,
        "route": route,
        "status": "PASS" if not root_causes else "BLOCKED",
        "root_causes": root_causes,
        "capability": capability,
        "config": config,
        "workflow": wf_name,
        "model_route": model_route,
        "receipts": receipts,
        "repair_actions": repair_actions,
        "note": "只读诊断，不写文件、不签发 PASS、不启动生成。",
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Read-only project diagnosis")
    parser.add_argument("project")
    parser.add_argument("--stage", default="build")
    args = parser.parse_args()
    print(json.dumps(diagnose(args.project, args.stage), ensure_ascii=False, indent=2))