#!/usr/bin/env python3
"""Artifact-contract checker: does the project deliver what its route requires?

  python tools/check_deliverables.py <project-root> [--route ROUTE] [--stage STAGE]
      [--task-type TYPE] [--no-write] [--report PATH] [--json]

It executes core/quality/route-units.json (route-units/v5) with conditions
resolved through condition-migration.json and the three-valued
condition_ast.py.  New projects with task/creative_context.json
(creative-context/v2) additionally run creative_context_resolver.py and persist
gate-status/v3.  Which
artifacts are required for the current delivery scope, who produces them, how
many there must be, whether derived files are fresh, and which files are
forbidden. It verifies deterministic facts only - existence, counts, JSON
schema, references, hashes. Directing quality, semantic consistency and
provenance prose stay with the main director's self-check and independent
review. For dance/drama, build/generate scopes verify that structured independent
review evidence covers every current review target with matching basis and
dependency fingerprints; no Markdown audit report is a gate artifact and the
gate never scores art/camera wording.

States: NOT_APPLICABLE / MISSING / PRESENT / VALID / STALE / BLOCKED.
Outcome (contract-protocol.md): CONTRACT_PASS (exit 0) / CONTRACT_BLOCKED (1) /
CONTRACT_NOT_RUN (3, dependencies missing - never a pass). Usage errors exit 2.

I/O contract: with --json, stdout carries ONLY the contract-result/v1 JSON
(what h3av.py parses); per-artifact diagnostics go to stderr in every mode.
The single persisted machine record is task/gate-status.json (gate-status/v3).
"""
from __future__ import annotations

from functools import lru_cache
import subprocess
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

# Isolated mode (-I) drops the script dir from sys.path; keep local imports working.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import condition_ast as ca
import creative_context_resolver as ccr
import director_intent as director_intent_helper
import gate_status
import reading_receipt
import review_receipt as rr
import review_coverage as rc
import route_validators as rv
import drama_binding
from h3_rules import prompt_contract

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "core" / "quality" / "route-units.json"
SCOPES = {"design": "design_only", "prompts": "prompts", "build": "build",
          "preflight": "build", "final": "generate", "auto": None}

try:
    import jsonschema  # noqa: F401
    HAVE_JSONSCHEMA = True
except ImportError:
    HAVE_JSONSCHEMA = False


def sha256_of(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def prompt_set_digest(root: Path, route: str | None = None) -> str | None:
    """Hash the current prompt set (path + normalized bytes), not a version label.

    The audit receipt used to say "prompts/seg01.md @ v1"; after the prompt was
    edited the receipt still said PASS.  Binding the receipt to this digest makes
    every edit invalidate the old audit until it is re-run.
    """
    files: list[Path] = []
    pdir = root / "prompts"
    if pdir.is_dir():
        files = (sorted(pdir.glob("scene*.md")) if route == "galgame" else
                 sorted(pdir.glob("seg*.md")) + sorted(pdir.glob("job*.md")))
    if not files:
        return None
    h = hashlib.sha256()
    for p in files:
        rel = p.relative_to(root).as_posix().encode("utf-8")
        data = p.read_bytes().replace(b"\r\n", b"\n")
        h.update(rel + b"\0" + data + b"\0")
    return h.hexdigest()


def review_job_inputs(root, route):
    """Only material DICI facts, excluding timestamps and unselected candidates."""
    path = root / "task/capability-discovery.json"
    if not path.is_file() or route not in ("dance", "drama", "motion_transfer"):
        return {}
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("capability discovery outside project")
    doc = load_json(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("jobs", {}), dict):
        raise ValueError("invalid capability discovery")
    if doc.get("mode") != route:
        return {}
    keys = ("workflow", "route_mode", "seconds", "picture_budget", "picture_order",
            "picture_assets", "picture_roles", "audio_file", "audio_driver_file", "effective_parameters",
            "observed_model", "model_binding_errors", "render_strategy", "window_plan_request",
            "continuity_mode", "render_input", "runtime_requirements")
    return {"scope": "static_discovery_only", "engine": doc.get("engine"),
            "output": doc.get("render_output"), "engine_version": doc.get("engine_version"),
            "jobs": {sid: {k: job[k] for k in keys if k in job}
                     for sid, job in doc.get("jobs", {}).items()}}


def _reference_identity(root, value):
    """Normalize proven asset aliases only. Keep unknown paths and all authority fields."""
    import asset_resolver
    if isinstance(value, list):
        return [_reference_identity(root, row) for row in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key in ("file", "path", "source", "audio_file", "audio_driver_file") and isinstance(item, str) and item:
            resolved = asset_resolver.canonicalize_path(root, item)
            if resolved.get("exists") and resolved.get("canonical"):
                item = resolved["canonical"]
        result[key] = _reference_identity(root, item)
    return result


def _prompt_effects(root, execution):
    """Only bindings that affect how a prompt is realized, never confirmation or telemetry."""
    effects = {}
    for jid, job in execution.get("jobs", {}).items():
        selected = {k: job[k] for k in ("route_mode", "picture_assets", "picture_roles", "audio_file",
                    "audio_driver_file", "observed_model", "render_strategy", "continuity_mode",
                    "window_plan_request") if job.get(k) is not None}
        if job.get("picture_order"):
            selected["slots"] = [{"file": p} for p in job["picture_order"]]
        if selected:
            effects[jid] = _reference_identity(root, selected)
    return effects


def audit_basis(root: Path, route: str, *, context_result=None) -> dict:
    """Snapshot the existing design inputs, not review outputs or runtime state.

    A matching digest establishes freshness only, never that a review occurred.
    Optional design artifacts are represented even when absent; later additions
    invalidate the old audit. Generated contexts are checked by their existing
    freshness contract, not hashed as another source of director authority.
    """
    root = Path(root).resolve()
    def digest_bytes(data):
        return hashlib.sha256(data).hexdigest()
    def canonical(doc):
        return json.dumps(doc, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
    policy_paths = ("core/quality/prompt-repair.md", "core/quality/director-stand.md", "core/quality/prompt-self-audit.md",
                    "core/quality/reference-authority.md", "core/quality/review-protocol.md")
    if route == "music":
        # Music is a standalone route (no video gate contract), but reuses the
        # same audit-basis contract: own intent fingerprint + derived inherited
        # upstream dependency. Upstream change invalidates music review freshness
        # without redefining the music director's own intent_sha256.
        rows = []
        for rel in director_intent_helper.ROUTE_MASTERS["music"]:
            path = root / rel
            if not path.is_file():
                rows.append({"artifact_id": "music_plan", "path": rel, "state": "ABSENT"})
            else:
                if not path.resolve().is_relative_to(root):
                    raise ValueError(f"music audit basis escapes project: {rel}")
                data = path.read_bytes().replace(b"\r\n", b"\n")
                rows.append({"artifact_id": "music_plan", "path": rel, "state": "PRESENT",
                             "sha256": digest_bytes(data)})
        try:
            intent_resolution = director_intent_helper.resolve_for_project(root, "music")
        except director_intent_helper.DirectorIntentError as exc:
            intent_resolution = {
                "schema": "director-intent-resolution/v1", "route": "music",
                "master_path": exc.path, "declared": False, "source": "invalid",
                "strategy": "invalid", "direction": "", "style_brief_text": "",
                "review_focus": [], "intent": None,
                "intent_sha256": digest_bytes(canonical({
                    "route": "music", "invalid": exc.as_dict()})),
                "error": exc.as_dict(),
            }
        policy_hash = digest_bytes(canonical({
            rel: digest_bytes((ROOT / rel).read_bytes().replace(b"\r\n", b"\n"))
            for rel in policy_paths}))
        payload = {"route": "music", "material_state": "NOT_APPLICABLE",
                   "inputs": rows, "director_intent": intent_resolution,
                   "review_policy_sha256": policy_hash}
        return {
            **payload,
            "basis_sha256": digest_bytes(canonical(payload)),
            "basis_components": {
                "design_sha256": digest_bytes(canonical({k: v for k, v in payload.items()
                                                         if k != "review_policy_sha256"})),
                "review_policy_sha256": policy_hash,
                "review_rules_sha256": rc.review_rule_sha256(None),
                "request_format_sha256": rc.request_format_sha256(),
            },
            "director_intent_sha256": intent_resolution.get("intent_sha256"),
            "intent_dependency_sha256": intent_resolution.get("intent_dependency_sha256"),
            "director_intent": intent_resolution,
            "prompt_sha256": None,
            "review_targets": [],
            "review_receipt_path": "music-review.md",
            "material_read_plan": [],
            "adopted_motion_read_plan": [],
            "note": "Music audit-basis: own director_intent_sha256 plus "
                    "intent_dependency_sha256 (upstream route fingerprint/status when "
                    "serves is declared). Upstream changes invalidate old music review "
                    "freshness; they require re-checking compatibility, not forced regeneration.",
        }
    if route not in ("dance", "drama", "motion_transfer", "galgame"):
        raise ValueError("unknown semantic audit route")
    entries = load_json(CONTRACT)["routes"][route]["artifact_contract"]
    if route == "drama" and (root / "task/common/series-bible.json").is_file():
        entries = dict(entries, series_bible={"type": "ai_authored", "path": "task/common/series-bible.json"})
    rows = []
    execution_sources = {}
    adopted_motion_read_plan = []
    for aid, entry in sorted(entries.items()):
        if entry.get("type") != "ai_authored" or aid in ("prompts", "capability_registry") or (route == "galgame" and aid == "canon_ledger"):
            continue
        rel = entry["path"]
        path = root / rel
        if not path.resolve().is_relative_to(root):
            raise ValueError(f"audit basis escapes project: {rel}")
        if not path.exists():
            rows.append({"artifact_id": aid, "path": rel, "state": "ABSENT"})
            continue
        files = ([path] if path.is_file() else
                 sorted(p for p in path.rglob("*") if p.is_file()
                        and p.suffix.lower() in (".md", ".json", ".jsonl", ".txt", ".srt", ".csv")))
        if not files:
            rows.append({"artifact_id": aid, "path": rel, "state": "EMPTY"})
        for f in files:
            if not f.resolve().is_relative_to(root):
                raise ValueError(f"audit basis escapes project: {f}")
            data = f.read_bytes().replace(b"\r\n", b"\n")
            if aid == "creative_context":
                declaration = json.loads(data)
                # Computed resolver timestamps/locks are not creative changes.
                declaration.pop("computed", None)
                execution_sources[aid] = {"execution": declaration.pop("execution", None)}
                data = canonical(declaration)
            elif aid == "reference_map":
                mapping = json.loads(data)
                execution_sources[aid] = mapping
                data = canonical(_reference_identity(root, mapping))
            elif f.suffix.lower() == ".json":
                # JSON formatting/key order is mechanical; semantic changes still alter the hash.
                try:
                    data = canonical(json.loads(data))
                except (ValueError, TypeError):
                    pass
            rows.append({"artifact_id": aid, "path": f.relative_to(root).as_posix(),
                         "state": "PRESENT", "sha256": digest_bytes(data)})
            if route == "dance" and aid == "dance_composition":
                adopted_motion_read_plan = reading_receipt.adopted_motion_sources(json.loads(data))
    if route == "galgame":
        story = root / "task/galgame/story-master.json"
        extra = ["task/galgame/assets.json", "game/script.rpy"]
        if story.is_file():
            rel = (load_json(story).get("source") or {}).get("canon_ledger")
            if rel:
                if not isinstance(rel, str) or Path(rel).is_absolute() or ".." in Path(rel).parts:
                    raise ValueError("invalid Galgame canon ledger path")
                extra.append(rel)
        for rel in extra:
            path = root / rel
            if not path.resolve().is_relative_to(root):
                raise ValueError("Galgame review input escapes project: " + rel)
            row = {"artifact_id": "galgame_review_input", "path": rel,
                   "state": "PRESENT" if path.is_file() else "ABSENT"}
            if path.is_file():
                blob = path.read_bytes().replace(b"\r\n", b"\n")
                if path.suffix.lower() == ".json":
                    try:
                        blob = canonical(json.loads(blob))
                    except (ValueError, TypeError):
                        pass
                row["sha256"] = digest_bytes(blob)
            rows.append(row)
    cc = root / "task/creative_context.json"
    material_state = "NOT_DECLARED"
    material_read_plan = []
    if cc.is_file():
        declaration = load_json(cc)
        if declaration.get("schema_version") == "creative-context/v2":
            resolved = context_result if context_result is not None else ccr.resolve_context(
                root, cc, stage="prompts", write=False, lock=False)
            if not resolved.get("ok"):
                raise ValueError("current material evidence cannot be resolved: " +
                                 "; ".join(str(e.get("message", e.get("code"))) for e in resolved.get("errors", [])[:4]))
            declarations = {s["source_id"]: s for s in declaration.get("sources", [])}
            for source in sorted(resolved.get("sources", []), key=lambda row: str(row.get("source_id"))):
                if source.get("source_id") in declarations:
                    declared = declarations[source["source_id"]]
                    material_read_plan.append({k: source.get(k) for k in (
                        "source_id", "path", "kind", "content_class", "availability",
                        "source_sha256", "total_lines", "required_by_contract")} | {
                        "role": declared.get("role"), "review_access": "READ_ORIGINAL_TEXT"
                        if source.get("content_class") == "text" and source.get("availability") == "PRESENT"
                        else "NOT_TEXT_EVIDENCE"})
                rows.append({"artifact_id": "declared_material",
                             "source_id": source.get("source_id"), "path": source.get("path"),
                             "availability": source.get("availability"),
                             "sha256": source.get("source_sha256")})
            material_state = "RESOLVED_DECLARED_SOURCES"
        else:
            material_state = "LEGACY_DECLARATION_ONLY"
    # Bind only the explicitly adopted original entries, not unrelated library changes.
    try:
        intent_resolution = director_intent_helper.resolve_for_project(root, route)
    except director_intent_helper.DirectorIntentError as exc:
        intent_resolution = {
            "schema": "director-intent-resolution/v1",
            "route": route,
            "master_path": exc.path,
            "declared": False,
            "source": "invalid",
            "strategy": "invalid",
            "direction": "",
            "style_brief_text": "",
            "review_focus": [],
            "intent": None,
            "intent_sha256": digest_bytes(canonical({
                "route": route, "invalid": exc.as_dict()})),
            "error": exc.as_dict(),
        }
    policy_hash = digest_bytes(canonical({
        rel: digest_bytes((ROOT / rel).read_bytes().replace(b"\r\n", b"\n"))
        for rel in policy_paths}))
    payload = {"route": route, "material_state": material_state, "inputs": rows,
               "director_intent": intent_resolution,
               "review_policy_sha256": policy_hash}

    # Story and compiled game JSON bind the design basis, never the prompt bodies.
    prompt_targets = {k: v for k, v in rc.targets(root, route).items() if k.endswith(".md")}

    def _target_dependencies():
        """Per-target design dependency fingerprints for scoped review reuse.

        Mechanism changes (delivery_scope, preview policy, request serialization,
        plan timestamps/version) never enter this fingerprint.  Dance segment-local
        design lives in the storyboard and dance-composition segments; drama
        scene/job-local design lives in the drama-plan scene slice with its job,
        referenced dialogue lines and voice profiles.  Global intent/style/reference
        changes still invalidate every target.
        """
        target_paths = prompt_targets
        if route == "drama":
            ordered = sorted(target_paths, key=rc._sequence_key)
            plan_path = root / "task/drama/drama-plan.json"
            try:
                plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                plan = None
            locales = rc.drama_local_design(plan) if isinstance(plan, dict) else []
            if isinstance(plan, dict) and len(locales) == len(ordered):
                metadata = {"plan_id", "project_id", "plan_version", "status",
                            "created_at", "updated_at", "input_hashes", "review_refs"}
                global_rows = [row for row in rows if row.get("artifact_id") != "drama_plan"]
                global_plan = {key: value for key, value in plan.items()
                               if key not in {"scenes", "dialogue_lines", "voice_profiles"} | metadata}
                global_digest = digest_bytes(canonical({
                    "route": route,
                    "inputs": global_rows,
                    "plan": global_plan,
                    "director_intent": intent_resolution.get("intent_sha256"),
                }))
                result = {}
                for target, local in zip(ordered, locales):
                    result[target] = digest_bytes(canonical({
                        "global": global_digest,
                        "target": target,
                        "local": local,
                    }))
                return result
            global_digest = digest_bytes(canonical({
                "route": route, "inputs": rows,
                "director_intent": intent_resolution.get("intent_sha256"),
            }))
            return {path: global_digest for path in target_paths}
        if route != "dance":
            global_digest = digest_bytes(canonical({
                "route": route, "inputs": rows,
                "director_intent": intent_resolution.get("intent_sha256"),
            }))
            return {path: global_digest for path in target_paths}
        local_ids = ("storyboard", "dance_composition")
        global_rows = [row for row in rows
                       if row.get("artifact_id") not in set(local_ids) | {"segment_plan"}]
        global_digest = digest_bytes(canonical({
            "route": route, "inputs": global_rows,
            "director_intent": intent_resolution.get("intent_sha256"),
        }))
        local_map = rc.dance_local_design(root)
        result = {}
        for target in target_paths:
            design = local_map.get(target)
            # Missing or malformed bindings must not make an old approval reusable.
            local = design if design and "dance_composition_segment" in design else rows
            result[target] = digest_bytes(canonical({
                "global": global_digest, "target": target, "local": local,
            }))
        return result

    target_dependencies = _target_dependencies()
    import knowledge_architecture as ka
    payload["direction_scope"] = ka.direction_scope(root, route, intent_resolution.get("intent"))
    review = rc.shot_review(root, route) if route in rc.INDEPENDENT_VIDEO_ROUTES else None
    if review and review.get("singing"):
        payload["singing_source_sha256"] = review["singing"]["source_sha256"]
    if adopted_motion_read_plan:
        payload["adopted_motion_evidence"] = [{k: r[k] for k in ("chain_id", "path", "state", "entry_sha256")
                                                if k in r} for r in adopted_motion_read_plan]
    manifest_path = root / "project.manifest.json"
    if manifest_path.is_file():
        try:
            manifest_doc = load_json(manifest_path)
            if isinstance(manifest_doc, dict) and "delivery_scope" in manifest_doc:
                # delivery_scope is an execution-plane selector, not director intent:
                # prompts -> generate (or back) must not invalidate artistic review.
                execution_sources["project.manifest.json"] = {
                    "delivery_scope": manifest_doc["delivery_scope"]}
        except ValueError:
            execution_sources["project.manifest.json"] = "INVALID"
    execution = review_job_inputs(root, route)
    prompt_sha = prompt_set_digest(root, route)
    effects = _prompt_effects(root, execution)
    if effects:
        payload["prompt_effects"] = effects
    for rel in ("task/build-config.json", "task/segment-plan.json"):
        source = root / rel
        if route != "galgame" and source.is_file():
            if not source.resolve().is_relative_to(root):
                raise ValueError("execution source outside project: " + rel)
            try:
                config = load_json(source)
                if isinstance(config, dict):
                    execution_sources[rel] = {k: v for k, v in config.items()
                                              if k not in ("generated_at", "timestamp", "logs")}
            except ValueError:
                execution_sources[rel] = "INVALID"
    creative = {k: v for k, v in payload.items() if k not in ("review_policy_sha256", "prompt_effects")}
    creative["inputs"] = [row for row in rows if row["artifact_id"] != "reference_map"]
    prompt = {"text": prompt_sha, "references": [row for row in rows if row["artifact_id"] == "reference_map"],
              "effects": effects}
    return {**payload, "basis_sha256": digest_bytes(canonical(payload)),
            "basis_components": {
                "creative_basis": digest_bytes(canonical(creative)),
                "prompt_basis": digest_bytes(canonical(prompt)),
                "execution_basis": digest_bytes(canonical([execution_sources, execution, creative, prompt])),
                "design_sha256": digest_bytes(canonical({k: v for k, v in payload.items()
                                                         if k != "review_policy_sha256"})),
                "review_policy_sha256": policy_hash,
                "review_rules_sha256": rc.review_rule_sha256(route if route in rc.ART_LENS else None),
                "request_format_sha256": rc.request_format_sha256(),
            },
            "director_intent_sha256": intent_resolution["intent_sha256"],
            "director_intent": intent_resolution,
            "prompt_sha256": prompt_sha,
            "review_targets": prompt_targets,
            "target_dependencies": target_dependencies,
            "review_job_inputs": execution,
            **({f"{route}_review": review} if review is not None else {}),
            "material_read_plan": material_read_plan,
            "adopted_motion_read_plan": adopted_motion_read_plan,
            "note": "Freshness snapshot only; matching hashes do not prove review was performed. "
                    "director_intent_sha256 binds review evidence to the declared top-director intent; "
                    "changing the intent invalidates old review receipts. "
                    "For source fidelity, read the original applicable text in material_read_plan; "
                    "a path/hash or derived design is not the original, and binary evidence is not observed media."}


def load_json(p: Path):
    return json.loads(p.read_bytes().decode("utf-8"))


class Result:
    def __init__(self):
        self.items: list[dict] = []
        self.errors: list[dict] = []
        self.notes: list[dict] = []
        self.facts: list[dict] = []

    def add(self, artifact_id: str, state: str, detail: str = "", code: str = "", error: bool = False):
        self.items.append({"artifact_id": artifact_id, "state": state, "detail": detail})
        if error and state in ("MISSING", "STALE", "BLOCKED"):
            self.errors.append({"artifact_id": artifact_id, "state": state,
                                "code": code or "E_CONTRACT", "detail": detail})
        elif code:
            self.notes.append({"level": "INFO", "code": code,
                               "where": artifact_id, "message": detail})

    def fact(self, fact_id: str, value):
        self.facts.append({"fact_id": fact_id, "value": value})






def resolve_requirements(contract: dict, route: str, scope: str, ctx: dict) -> list[dict]:
    """Turn artifact_contract entries into (artifact_id, entry, requirement).

    requirement is REQUIRED / OPTIONAL / NOT_APPLICABLE / NOT_IN_SCOPE /
    UNRESOLVED.  Conditions are evaluated by the three-valued AST evaluator; an
    unknown condition is UNRESOLVED, never FALSE.
    """
    arts = contract["routes"][route].get("artifact_contract", {})
    fields = ctx.get("fields") or {}
    out = []
    for aid, entry in arts.items():
        scope_state, req = ca.requirement_state(entry, fields, scope)
        if scope_state == "NOT_IN_SCOPE":
            req = "NOT_IN_SCOPE"
        out.append((aid, entry, req))
    return out




@lru_cache(maxsize=24)
def _schema_doc(blob):
    return json.loads(blob)


@lru_cache(maxsize=24)
def _pure_schema_errors(schema_bytes, data):
    # Only self-contained JSON Schema checks. Never cache reviews, permissions or external refs.
    return tuple(jsonschema.Draft202012Validator(_schema_doc(schema_bytes)).iter_errors(json.loads(data)))


def schema_check(path: Path, schema_rel: str | None) -> tuple[str, list[dict]]:
    """Return (state, errors).  Errors carry JSON paths for repair-by-location."""
    if schema_rel is None:
        return "PRESENT", []
    if not HAVE_JSONSCHEMA:
        return "UNAVAILABLE", [{"path": "$", "message": "jsonschema not installed"}]
    try:
        schema_bytes = (ROOT / schema_rel).read_bytes()
        schema = dict(_schema_doc(schema_bytes))
        schema.pop("$id", None)
        data = path.read_bytes()
        instance = json.loads(data)
        if schema_rel == "dance-quality-system/schemas/storyboard.schema.json" \
                and isinstance(instance, dict) and instance.get("schema") == "storyboard/v1":
            return schema_check(path, "dance-quality-system/schemas/storyboard.v1.schema.json")
        cached = b'"$ref"' not in schema_bytes and b'"$dynamicRef"' not in schema_bytes and len(data) < 1024 * 1024
        if cached:
            failures = _pure_schema_errors(schema_bytes, data)
        else:
            store = {}
            for schema_file in (ROOT / "schemas").glob("*.json"):
                try:
                    schema_doc = dict(_schema_doc(schema_file.read_bytes()))
                except ValueError:
                    continue
                schema_doc.pop("$id", None)
                store[schema_file.resolve().as_uri()] = schema_doc
            resolver = jsonschema.RefResolver(base_uri=(ROOT / "schemas").as_uri() + "/", referrer=schema, store=store)
            validator = jsonschema.Draft202012Validator(schema, resolver=resolver)
            failures = validator.iter_errors(instance)
        errors = sorted(failures, key=lambda e: (list(e.absolute_path), list(e.absolute_schema_path)))
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return "UNAVAILABLE", [{"path": "$", "message": f"cannot load schema/instance: {exc}"}]
    timeline_conflicts = []
    if schema_rel == "schemas/drama-plan-v2.schema.json" and isinstance(instance, dict):
        try:
            from drama_timeline import timeline_errors
            timeline_conflicts = timeline_errors(instance)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            # A structurally broken plan can fail timeline traversal; schema
            # errors still carry the actionable locations.
            timeline_conflicts = []
    if not errors and not timeline_conflicts:
        return "VALID", []
    rows = []
    if errors:
        for err in errors:
            jp = getattr(err, "json_path", None)
            if not jp:
                jp = "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}"
                                   for p in err.absolute_path)
            actual = next(name for typ, name in ((type(None), "null"), (bool, "boolean"), (int, "integer"),
                          (float, "number"), (str, "string"), (list, "array"), (dict, "object"))
                          if isinstance(err.instance, typ))
            schema = err.schema if isinstance(err.schema, dict) else {}
            expected = schema.get("type", err.validator)
            if err.validator == "required":
                missing = next((k for k in err.validator_value if k not in err.instance and
                                err.message == f"{k!r} is a required property"), None)
                if missing:
                    jp += "." + missing
                    actual = "missing"
                    schema = schema.get("properties", {}).get(missing, {})
                    expected = schema.get("type", "required")
            rows.append({"path": jp, "message": err.message, "actual_type": actual,
                         "expected_type": expected,
                         **({"allowed_values": schema["enum"]} if "enum" in schema else {})})
    rows.extend(timeline_conflicts)
    return "INVALID", rows


def count_source_len(root: Path, spec: str) -> int | None:
    """Number of generation units declared by the design source, or None."""
    p = root / spec
    if not p.is_file():
        return None
    try:
        doc = load_json(p)
    except (OSError, ValueError):
        return None
    for key in ("segments", "jobs", "windows"):
        v = doc.get(key)
        if isinstance(v, list):
            return len(v)
    rows = prompt_contract.asset_plan_rows(doc)
    return len(rows) if rows is not None else None


# 唯一权威：core/quality/route-units.json::task_types + route-units-v5-task-type-matrix.json
# （condition-field-registry.json 的 task.task_type enum 同源）。
KNOWN_TASK_TYPES = {
    "full_music_mv", "music_only", "silent_choreography", "image_analysis_only",
    "episode", "full_source_motion_sequence", "story_arc",
}


def check_route(root: Path, contract: dict, route: str, scope: str,
                task_type: str | None, res: Result,
                final_stage: bool = False) -> dict:
    ctx: dict = {"task_type": task_type, "delivery_scope": scope}
    cc = root / "task" / "creative_context.json"
    cc_doc = None
    context_result = None
    if cc.is_file():
        try:
            cc_doc = load_json(cc)
        except (OSError, ValueError):
            res.add("creative_context", "BLOCKED", "unparsable JSON", "E_CONTEXT_PARSE", error=True)
        else:
            declared_route = cc_doc.get("route") or (cc_doc.get("task") or {}).get("route")
            if str(declared_route or "") != route:
                res.add("creative_context", "BLOCKED",
                        f"route={declared_route!r} but checking route {route!r}",
                        "E_CONTEXT_ROUTE", error=True)
            context_result = ccr.resolve_context(root, cc, stage=scope, write=False)
            ctx["context_result"] = context_result
            for err in context_result.get("errors", []):
                res.add("creative_context", "BLOCKED",
                        f"{err.get('code')}: {err.get('message')}",
                        err.get("code") or "E_CONTEXT", error=True)
            resolved_context = context_result.get("context") or {}
            v2task = resolved_context.get("task") or {}
            ctx["task_type"] = (task_type or v2task.get("task_type")
                                or cc_doc.get("task_type"))
            ctx["task_route"] = v2task.get("route") or cc_doc.get("route")
            ctx["task_unit"] = v2task.get("unit") or cc_doc.get("unit")
            ctx["source_mode"] = v2task.get("source_mode") or cc_doc.get("source_mode")
            ctx["participation"] = (resolved_context.get("participation")
                                    or cc_doc.get("participation") or {})
            resolved_sources = resolved_context.get("sources") or []
            if resolved_sources:
                ctx["has_images"] = any(s.get("kind") == "image" for s in resolved_sources)
            else:
                mats = cc_doc.get("materials") or {}
                # No schema pins this field, so both shapes are real: a registry-style
                # {"images": [...]} mapping and a flat list of {kind, path, sha256}.
                # Reading only the mapping crashed on the list form (2026-12-11).
                if isinstance(mats, list):
                    ctx["has_images"] = any(
                        isinstance(m, dict) and (
                            str(m.get("kind") or "").lower() in ("image", "images", "picture")
                            or str(m.get("path") or "").lower().endswith(
                                (".png", ".jpg", ".jpeg", ".webp")))
                        for m in mats)
                elif isinstance(mats, dict):
                    ctx["has_images"] = bool(mats.get("images"))
            # Legacy v1 contexts are resolved through the same context shape as v2,
            # so route checks below (dance music evidence, participation, assets)
            # cannot be silently skipped just because the file predates v2.
            ctx["legacy_context"] = cc_doc.get("schema_version") != "creative-context/v2"
    ctx["has_shared_core"] = (root / "task" / "common" / "reference-registry.json").is_file()
    ctx["has_images"] = ctx.get("has_images") or ctx["has_shared_core"]
    cap = root / "task" / "common" / "capability-registry.json"
    # 第三方 Provider 支持即默认可用，不要求工程写入 verified 运行记录。
    ctx["claims_verified"] = True
    if cap.is_file():
        try:
            doc = load_json(cap)
            entries = list(_iter_leaves(doc, "capabilities"))
            if entries:
                ctx["claims_verified"] = any(
                    (str((c or {}).get("status") or "supported").lower()
                     not in ("unsupported", "unavailable", "denied"))
                    for c in entries if isinstance(c, dict))
        except (OSError, ValueError):
            pass
    ctx["has_decisions"] = (root / "task" / "common" / "decisions.jsonl").is_file()
    review_block = rr.inspect_review_state(root)
    ctx["review_state"] = review_block["state"]
    for err in review_block.get("errors") or []:
        res.add("review_receipt", "BLOCKED",
                f"{err.get('code')}: {err.get('message')}",
                err.get("code") or rr.INVALID_REVIEW, error=True)
    # Only a validated structured receipt counts; legacy art-review.md is not a fallback.
    ctx["review_ran"] = review_block["state"] == "REVIEWED"

    plan_doc = None
    if route == "drama":
        plan_path = root / "task" / "drama" / "drama-plan.json"
        if plan_path.is_file():
            try:
                plan_doc = load_json(plan_path)
            except (OSError, ValueError):
                res.add("drama_plan", "BLOCKED", "unparsable JSON", "E_PLAN_PARSE", error=True)
            else:
                ctx["plan_review_refs"] = bool(plan_doc.get("review_refs"))
                jobs = [j for sc in plan_doc.get("scenes", []) for j in sc.get("jobs", [])]
                res.fact("plan_jobs", len(jobs))
    if route == "galgame":
        sm = root / "task" / "galgame" / "story-master.json"
        ctx["has_story_master"] = sm.is_file()

    manifest = {}
    mf = root / "project.manifest.json"
    if mf.is_file():
        try:
            manifest = load_json(mf)
        except (OSError, ValueError):
            pass
    series = manifest.get("series") or {}
    ctx["has_series"] = bool(series)
    ctx["galgame_delivery"] = "visual_complete" if scope in ("build", "generate") else "text_playable"

    canon_required = (root / "task" / "common" / "reference-registry.json").is_file() or \
        (root / "task" / "drama" / "canon").exists()
    tt = ctx.get("task_type")
    task_type_value = tt if tt in KNOWN_TASK_TYPES else ca.UNRESOLVED
    task_route = ctx.get("task_route") or route
    if task_route not in ("dance", "drama", "motion_transfer", "galgame"):
        task_route = ca.UNRESOLVED
    ctx["fields"] = {
        "task": {
            "route": task_route,
            "unit": ctx.get("task_unit") or ca.UNRESOLVED,
            "task_type": task_type_value,
            "source_mode": ctx.get("source_mode") if ctx.get("source_mode") is not None else ca.UNRESOLVED,
            "delivery_scope": ctx.get("delivery_scope") or scope,
        },
        "participation": ctx.get("participation") or {},
        "sources": {"has_user_reference_material": bool(ctx.get("has_images"))},
        "project": {"has_major_tradeoff": bool(ctx.get("has_decisions"))},
        "delivery": {"scope": ctx.get("galgame_delivery") or "text_playable"},
        "review": {"ran": bool(ctx.get("review_ran"))},
        "capability": {"claims_verified": bool(ctx.get("claims_verified"))},
        "shared_core": {"used": bool(ctx.get("has_shared_core"))},
        "canon": {"registration_required": bool(canon_required)},
        "drama_plan": {"review_refs": bool(ctx.get("plan_review_refs"))},
        "story_master": {"exists": bool(ctx.get("has_story_master"))},
    }
    ctx["artifact_entries"] = contract["routes"][route].get("artifact_contract", {})

    # 1. artifact presence / schema
    for aid, entry, req in resolve_requirements(contract, route, scope, ctx):
        if entry.get("producer") == "check_deliverables":
            # The checker's own output: it exists by the end of this very run,
            # so requiring it beforehand would deadlock the first audit.
            res.add(aid, "NOT_APPLICABLE", "produced by this run")
            continue
        if req == "UNRESOLVED":
            res.add(aid, "BLOCKED",
                    f"condition cannot be resolved for {entry.get('required_when') or entry.get('not_applicable_when') or 'required_scopes'}",
                    "E_CONDITION_UNRESOLVED", error=True)
            continue
        if req in ("NOT_IN_SCOPE", "NOT_APPLICABLE"):
            res.add(aid, "NOT_APPLICABLE",
                    "not required for this delivery scope" if req == "NOT_IN_SCOPE"
                    else f"condition not met: {entry.get('required_when') or entry.get('not_applicable_when')}")
            continue
        if route == "galgame" and aid == "canon_ledger":
            story = root / "task/galgame/story-master.json"
            rel = None
            if story.is_file():
                try:
                    rel = (load_json(story).get("source") or {}).get("canon_ledger")
                except (OSError, ValueError):
                    rel = None
            if not isinstance(rel, str) or not rel.strip():
                res.add(aid, "BLOCKED", "story-master.json source.canon_ledger is missing",
                        "E_ARTIFACT_MISSING", error=True)
                continue
            rel_path = Path(rel)
            if rel_path.is_absolute() or ".." in rel_path.parts:
                res.add(aid, "BLOCKED",
                        f"canon_ledger must be project-relative and stay inside project: {rel}",
                        "E_ARTIFACT_INVALID", error=True)
                continue
            ledger = root / rel_path
            if not ledger.is_file():
                res.add(aid, "MISSING",
                        f"required by scope {scope}: {rel} (from story-master.json source.canon_ledger)",
                        "E_ARTIFACT_MISSING", error=True)
                continue
            try:
                ledger_doc = load_json(ledger)
            except (OSError, ValueError):
                res.add(aid, "BLOCKED", f"canon ledger is not valid JSON: {rel}",
                        "E_SCHEMA_INVALID", error=True)
                continue
            entries_value = ledger_doc.get("entries") if isinstance(ledger_doc, dict) else None
            if (not isinstance(ledger_doc, dict) or ledger_doc.get("schema_version") != "canon/v1"
                    or not isinstance(entries_value, list) or not entries_value):
                res.add(aid, "BLOCKED",
                        f"canon ledger must be canon/v1 with non-empty entries: {rel}",
                        "E_SCHEMA_INVALID", error=True)
                continue
            res.add(aid, "VALID", f"canon/v1 entries={len(entries_value)} ({rel})")
            continue
        spec = entry.get("path", "")
        if "<JOB>" in spec:
            d = root / spec.split("<JOB>")[0].rstrip("/\\")
            files = sorted(d.glob("*.json")) if d.is_dir() else []
            exists = bool(files)
        elif "*" in spec or spec.endswith("/"):
            base = spec.rstrip("/").replace("\\", "/")
            parent = root / str(Path(base).parent)
            pat = Path(base).name
            files = sorted(parent.glob(pat)) if parent.is_dir() else []
            exists = bool(files)
            if aid == "prompts" and route == "dance":
                custom_prompts = _dance_custom_prompt_files(root)
                if custom_prompts:
                    missing_custom = [rel for rel in custom_prompts if not (root / rel).is_file()]
                    exists = not missing_custom
                    if missing_custom:
                        spec = f"显式声明的提示词文件缺失: {', '.join(missing_custom[:4])}"
        else:
            p = root / spec
            exists = p.is_file() or p.is_dir()
        if not exists:
            if req == "OPTIONAL":
                res.add(aid, "NOT_APPLICABLE", "optional artifact absent")
            else:
                res.add(aid, "MISSING", f"required by scope {scope}: {spec}",
                        "E_ARTIFACT_MISSING", error=True)
            continue
        schema = entry.get("schema")
        if schema and (root / spec).is_file() and spec.endswith(".json"):
            st, schema_errors = schema_check(root / spec, schema)
            if st == "INVALID":
                for err in schema_errors:
                    res.add(aid, "BLOCKED",
                            f"{err['path']}: {err['message']} [{schema}]",
                            "E_SCHEMA_INVALID", error=True)
                    res.items[-1]["diagnostic"] = {k: v for k, v in err.items() if k != "message"}
                continue
            if st == "UNAVAILABLE":
                res.add(aid, "BLOCKED",
                        f"schema check unavailable: {schema_errors[0]['message'] if schema_errors else schema}",
                        "E_SCHEMA_UNAVAILABLE", error=True)
                continue
            res.add(aid, "VALID", f"schema ok: {schema}" if st == "VALID" else "json ok (no schema)")
        else:
            if entry.get("body_required") and (root / spec).is_file():
                try:
                    non_empty = bool((root / spec).read_text(encoding="utf-8-sig", errors="replace").strip())
                except OSError:
                    non_empty = False
                if not non_empty:
                    res.add(aid, "BLOCKED", f"{spec} 为空：创作母稿必须非空（内容与形式完全由导演决定）",
                            "E_ARTIFACT_EMPTY", error=True)
                    continue
            res.add(aid, "PRESENT", spec)

    # Action previsualization is a shared contract across routes: validate the real
    # bound action_storyboard image and compiled input slot whenever required.
    if scope in ("build", "generate") and (root / "project.json").is_file():
        action_issues = drama_binding.action_binding_errors(root)
        for issue in action_issues:
            res.add("action_reference", "BLOCKED", issue["reason"], issue["code"], error=True)
        if not action_issues:
            res.add("action_reference", "VALID",
                    "complex action storyboard references enter actual Picture input slots (or none required)")

    # 2. count checks
    arts = contract["routes"][route].get("artifact_contract", {})
    prompts_entry = arts.get("prompts")
    if prompts_entry and scope in ("prompts", "build", "generate"):
        pdir = root / Path(prompts_entry["path"]).parent
        pat = Path(prompts_entry["path"]).name  # e.g. job*.md
        files = sorted(pdir.glob(pat)) if pdir.is_dir() else []
        src = prompts_entry.get("count_source", "")
        expected = None
        custom_files = None
        if src == "drama_plan.jobs" and plan_doc is not None:
            expected = sum(len(sc.get("jobs", [])) for sc in plan_doc.get("scenes", []))
            bound = []
            has_custom = False
            idx = 0
            for sc_row in plan_doc.get("scenes") or []:
                for job in (sc_row.get("jobs") or []):
                    if not isinstance(job, dict):
                        continue
                    idx += 1
                    default_rel = f"prompts/job{idx:02d}.md"
                    rel = job.get("prompt_path") or job.get("prompt_file") or default_rel
                    if job.get("prompt_path") or job.get("prompt_file"):
                        has_custom = True
                    bound.append(str(rel))
            if has_custom:
                custom_files = bound
        elif route == "dance" and (root / "task/storyboard.json").is_file():
            try:
                import dance_jobs
                sb_doc = load_json(root / "task/storyboard.json")
                d_jobs = dance_jobs.jobs_for_storyboard(sb_doc)
                has_custom = any(
                    j.get("prompt_file") not in (f"prompts/seg{int(j.get('segment_index') or 1):02d}.md",
                                                 f"prompts/seg{int(j.get('segment_index') or 1):02d}-j{int(j.get('job_index') or 1):02d}.md")
                    for j in d_jobs)
                if has_custom:
                    custom_files = [str(j["prompt_file"]) for j in d_jobs]
            except Exception:
                pass
        if custom_files is None and src in ("transfer_plan.segments", "story_master.asset_plan"):
            pc = prompt_contract.load_route_contract(route, contract=contract)
            expected = prompt_contract._expected_count(root, pc, None)
        elif custom_files is None and src and not src.startswith("drama_plan"):
            expected = count_source_len(root, src)
        if custom_files is not None:
            ok_custom = bool(custom_files) and all((root / rel).is_file() for rel in custom_files)
            res.fact("prompts", len([rel for rel in custom_files if (root / rel).is_file()]))
            if ok_custom:
                res.add("prompts", "VALID", f"{len(custom_files)} declared prompt file(s) present")
            else:
                res.add("prompts", "BLOCKED", "声明的 prompt_file/prompt_path 文件缺失", "E_COUNT_MISMATCH", error=True)
        elif expected is not None:
            res.fact("prompts", len(files))
            if len(files) != expected:
                res.add("prompts", "BLOCKED",
                        f"{len(files)} prompt file(s) vs {expected} declared by {src}"
                        + (" (design source unreadable/absent)" if expected == 0 and not files else ""),
                        "E_COUNT_MISMATCH", error=True)
            else:
                res.add("prompts", "VALID", f"{len(files)} prompt(s) match {src}")
        else:
            res.add("prompts", "PRESENT", f"{len(files)} file(s); count source {src!r} unreadable")

    # 2b. Prompt Artifact Contract: name, sequence, marker, body.
    # Design used to stop at "drama-plan exists" and never read the prompt files,
    # so a missing `## H3 BODY` passed design and failed Build.  The same
    # validator now runs in every scope; count stays owned by the block above
    # outside design to avoid double-reporting the same fact.
    if prompts_entry:
        for issue in prompt_contract.validate_design(
                root, route, plan=plan_doc):
            if scope != "design_only" and issue.code == "E_COUNT_MISMATCH":
                continue
            res.add("prompts",
                    "BLOCKED" if issue.severity == "ERROR" else "PRESENT",
                    issue.message, issue.code, error=issue.severity == "ERROR")

    # 3-6. route validators: selection comes from core/quality/route-validators.json
    _run_registered_validators(root, res, route, scope, ctx.get("task_type"),
                               plan_doc, series)

    # Drama sound route decisions + voice sample facts belong to the design contract,
    # shared by task next/advance, compiler prechecks and build/preflight.
    if route == "drama" and isinstance(plan_doc, dict) and not any(
            e.get("artifact_id") == "drama_plan" and e.get("code") == "E_SCHEMA_INVALID"
            for e in res.errors):
        import audio_decision
        has_declared_audio = bool(plan_doc.get("dialogue_lines") or plan_doc.get("audio_production_plan")
                                  or plan_doc.get("audio_strategy"))
        blockers = audio_decision.design_contract_issues(root, plan_doc) if has_declared_audio else []
        if not has_declared_audio:
            res.add("audio_design", "NOT_APPLICABLE", "未声明台词账本/音轨制作方案；发声与声音设计由导演母稿与原生提示词决定")
        elif blockers:
            for blocker in blockers:
                res.add("audio_design", "BLOCKED", blocker,
                        str(blocker).split(":", 1)[0], error=True)
        else:
            res.add("audio_design", "VALID",
                    "declared audio routes and bound voice sample files verified", None)

    # 3-7. final delivery: a rendered project is not delivered on text PASS alone.
    # task/reviews/receipt.json (or an explicit user skip) is the only proof that
    # someone looked at the picture; prompt/contract PASS cannot stand in for it.
    if final_stage and route != "galgame":
        # Galgame 不要求视频成片回执；其艺术自查在会话中完成，不落盘报告门禁。
        edited_hash = None
        if route in ("drama", "dance", "motion_transfer") and (root/"task/edit/edit-plan.json").exists():
            import edit_plan
            try:
                edited=edit_plan.validate(root, edit_plan.compile_plan(root))
                if review_block["state"]=="REVIEWED" and not any(
                    item["artifact_sha256"]==edited["sha256"] for item in review_block["basis"]["reviewed_artifacts"]):
                    raise ValueError("请复核 output/edited.mp4 并将其纳入成片审核回执")
                edited_hash = edited["sha256"]
                res.add("edited-film","VALID",edit_plan.OUTPUT,None)
            except (OSError,ValueError,KeyError,TypeError,IndexError,ArithmeticError,AttributeError,subprocess.SubprocessError) as exc:
                res.add("edited-film","BLOCKED",str(exc),"E_EDIT_STALE",error=True)
        review = rr.inspect_review_state(root)
        if review["state"] != "REVIEWED" and (route == "drama" or review["state"] != "USER_SKIPPED"):
            res.add("final-review", "BLOCKED",
                    "最终交付缺有效 task/reviews/receipt.json（短剧必须完成视觉验收）："
                    "文本 PASS 不是画面质量证明",
                    "E_FINAL_REVIEW_MISSING", error=True)
        else:
            res.add("final-review", "PRESENT",
                    f"review state={review['state']}", None)
        if route in ("dance", "drama", "motion_transfer"):
            import engine_request_evidence as ere
            for reason in ere.verify_run_evidence(root, final=True)["issues"]:
                res.add("request-evidence", "BLOCKED", reason, "E_REQUEST_EVIDENCE", error=True)
            edited_delivery = route in ("drama", "dance", "motion_transfer") and (root / "task/edit/edit-plan.json").exists()
            for reason in rr.delivery_review_errors(root, review, edited=edited_delivery):
                res.add("final-review", "BLOCKED", reason, "E_FINAL_REVIEW_MISSING", error=True)
        if review["state"] == "REVIEWED":
            for issue in rr.final_acceptance_errors(root, review):
                res.add("final-acceptance", "BLOCKED", issue["message"], issue["code"], error=True)
            acceptance = rr.final_acceptance_dimensions(root, review)
            ctx["final_acceptance"] = acceptance
            if not acceptance["errors"]:
                note = ("technical/storyboard checks passed and independent artistic/visual acceptance is PASS (0 blocking)"
                        if not acceptance.get("unverified_scope") else
                        "已核验范围的视觉/艺术验收为 PASS（0 blocking）；未验证范围：" +
                        "、".join(acceptance["unverified_scope"]))
                res.add("final-acceptance", "VALID", note, None)
        elif route != "drama" and review["state"] == "USER_SKIPPED":
            ctx["final_acceptance"] = rr.final_acceptance_dimensions(root, review)
            res.add("final-acceptance", "PRESENT",
                    "用户明确跳过最终审核；记录为 USER_SKIPPED，不冒充视觉/艺术验收通过", None)
        else:
            ctx["final_acceptance"] = rr.final_acceptance_dimensions(root, review)
            res.add("final-acceptance", "BLOCKED",
                    "最终验收尚未执行：缺有效评审回执，技术 PASS 不能冒充视觉/导演验收",
                    "E_FINAL_ACCEPTANCE_NOT_RUN", error=True)
        film_path = root / "review" / "film-review.json"
        if route == "drama" and not film_path.is_file():
            res.add("film-review", "BLOCKED", "请对当前短剧执行 film-review --project 并实际审片",
                    "E_FINAL_FILM_MISSING", error=True)
        if film_path.is_file():
            try:
                film_doc = load_json(film_path)
                current_intent = director_intent_helper.resolve_for_project(root, route)
            except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
                res.add("film-director-intent", "BLOCKED",
                        f"成片审片证据或当前导演意图无法核对：{exc}",
                        "E_FILM_DIRECTOR_INTENT_INVALID", error=True)
            else:
                if route == "drama":
                    from film_review import SCHEMA as film_schema
                    try:
                        delivery_hash = (edited_hash if edited_delivery else
                                         load_json(root / "task/last-run.json")["delivery"]["sha256"])
                        if (film_doc.get("schema") != film_schema or film_doc.get("errors")
                                or not delivery_hash or film_doc.get("video_sha256") != delivery_hash
                                or not (film_doc.get("visual_evidence") or {}).get("overview_1fps")):
                            raise ValueError("需重新对当前成片抽帧并核对技术错误")
                    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
                        res.add("film-review", "BLOCKED", str(exc), "E_FINAL_FILM_STALE", error=True)
                    else:
                        res.add("film-review", "VALID", "当前成片已抽帧，艺术验收另行核对")
                film_intent = film_doc.get("director_intent") if isinstance(film_doc, dict) else None
                binding = (film_doc or {}).get("director_intent_binding") or {} \
                    if isinstance(film_doc, dict) else {}
                expected = current_intent["intent_sha256"]
                if (not isinstance(film_intent, dict)
                        or film_doc.get("director_intent_sha256") != expected
                        or film_intent.get("intent_sha256") != expected):
                    res.add("film-director-intent", "BLOCKED",
                            "成片审片证据未绑定当前导演意图或已过期；"
                            "请用 film_review --project 重新生成证据",
                            "E_FILM_DIRECTOR_INTENT_STALE", error=True)
                elif binding.get("state") != "VERIFIED_AGAINST_MASTER":
                    res.add("film-director-intent", "BLOCKED",
                            "成片审片证据未对照当前母稿验证导演意图指纹；"
                            "请用 film_review --project 重新生成证据",
                            "E_FILM_DIRECTOR_INTENT_UNVERIFIED", error=True)
                else:
                    res.add("film-director-intent", "VALID",
                            f"intent_sha256={expected}", None)
        acceptance = ctx.get("final_acceptance")
        if isinstance(acceptance, dict):
            states = {row["artifact_id"]: row["state"] for row in res.items}
            acceptance["dimensions"] = {
                "engineering": "BLOCKED" if res.errors else "PASS",
                "structure": ("BLOCKED" if any(k.startswith("film-") and states.get(k) == "BLOCKED"
                                             for k in states)
                              else "VALID" if any(k.startswith("film-") for k in states)
                              else "NOT_RUN"),
                "visual": acceptance.get("visual", "not_run"),
                "artistic": acceptance.get("artistic", "NOT_RUN"),
                "blocking_open": acceptance.get("blocking_open", 0),
                "final": acceptance.get("state", "NOT_RUN"),
            }
            acceptance["dimensions"]["unverified_scope"] = acceptance.get("unverified_scope", [])
            acceptance["dimensions"]["acceptance_complete"] = acceptance.get("complete", False)
    return ctx


def _run_registered_validators(root: Path, res: Result, route: str, scope: str,
                               task_type: str | None, plan_doc, series: dict) -> None:
    stage = {"design_only": "design", "prompts": "prompts", "build": "build",
             "generate": "build"}.get(scope, scope)
    ids = {v.get("validator_id") for v in rv.select(route, stage, scope, task_type)}
    if f"{route}.entry-preparation" in ids and task_type != "image_analysis_only":
        from entry_preparation import design_errors
        for issue in design_errors(root, route, scope):
            res.add("entry_preparation", "BLOCKED", issue, "E_ENTRY_PREPARATION", error=True)
    if "dance.image-analysis-only-boundary" in ids:
        _check_image_analysis_only_boundary(root, res, scope, task_type)
    if "drama.prompt-naming" in ids:
        _check_prompt_naming(root, res)
    if "drama.job-context-freshness" in ids and plan_doc is not None:
        _check_job_context_freshness(root, res)
    if "drama.series-completion" in ids and isinstance(plan_doc, dict):
        _check_series_completion(root, res, plan_doc, series)
    if "galgame.story-master-context" in ids:
        _check_galgame_story_master(root, res)
    if "galgame.renpy-static-check" in ids:
        _check_galgame_renpy_static(root, res, scope)
    for spec in _forbidden_files(route, scope, task_type):
        if (root / spec).exists():
            res.add("forbidden", "BLOCKED",
                    f"{spec} is a retired/duplicate product and must not exist",
                    "E_FORBIDDEN_ARTIFACT", error=True)


def _check_image_analysis_only_boundary(root: Path, res: Result, scope: str,
                                        task_type: str | None) -> None:
    """image_analysis_only is a design-only task, never a video delivery."""
    if task_type != "image_analysis_only":
        return
    if scope != "design_only":
        res.add("image_analysis_scope", "BLOCKED",
                "image_analysis_only is design_only; do not extend it to prompts/build/generate",
                "IMAGE_ANALYSIS_SCOPE_VIOLATION", error=True)
    prompt_dir = root / "prompts"
    has_prompts = prompt_dir.is_dir() and any(prompt_dir.iterdir())
    has_video = (root / "task" / "h3-segments.json").is_file() or (
        (root / "segments").is_dir() and any((root / "segments").iterdir()))
    if has_prompts or has_video:
        res.add("image_analysis_scope", "BLOCKED",
                "image_analysis_only project contains video/prompt products; stop at image analysis",
                "IMAGE_ANALYSIS_SCOPE_VIOLATION", error=True)


def _check_galgame_story_master(root: Path, res: Result) -> None:
    path = root / "task" / "galgame" / "story-master.json"
    if not path.is_file():
        res.add("story_master_context", "MISSING",
                "task/galgame/story-master.json is required before galgame prompts/build",
                "GALGAME_STORY_MASTER_MISSING", error=True)
        return
    try:
        doc = load_json(path)
    except (OSError, ValueError):
        res.add("story_master_context", "BLOCKED", "unparsable story-master JSON",
                "GALGAME_STORY_MASTER_MISSING", error=True)
        return
    if not isinstance(doc, dict) or doc.get("schema_version") != "galgame-story-master/v1":
        res.add("story_master_context", "BLOCKED",
                "story-master.json is not galgame-story-master/v1",
                "GALGAME_STORY_MASTER_MISSING", error=True)


def _check_galgame_renpy_static(root: Path, res: Result, scope: str) -> None:
    """Static read of the Ren'Py project (labels, jumps, images, voice, asset ledger)."""
    try:
        import galgame_renpy as gr
        report = gr.static_check(root, filled=scope in ("build", "generate"))
    except Exception as exc:  # noqa: BLE001 - surface as gate result, never crash the checker
        res.add("galgame_renpy_static", "BLOCKED",
                f"Ren'Py 工程静态检查无法执行：{exc}",
                "GALGAME_RENPY_STATIC_FAILED", error=True)
        return
    for err in report.get("errors", []):
        res.add("galgame_renpy_static", "BLOCKED", err, "GALGAME_RENPY_STATIC_FAILED", error=True)
    if report.get("ok"):
        res.add("galgame_renpy_static", "VALID",
                f"labels={report['labels']} sprites_ok assets={report['assets']} voices={report['voices']}")
    for warn in report.get("warnings", []):
        res.add("galgame_renpy_static", "WARN", warn, "GALGAME_RENPY_STATIC_WARNING")


def _independent_prompt_review_opted_in(root: Path) -> bool:
    """Independent prompt review is opt-in only (user explicitly requested)."""
    for rel in ("project.manifest.json", "task/build-config.json"):
        p = Path(root) / rel
        if not p.is_file():
            continue
        try:
            doc = load_json(p)
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and doc.get("independent_prompt_review") is True:
            return True
    return False


def _reference_issues(plan: dict) -> list[str]:
    """Only surface reference-direction issues when reference material is declared."""
    if not isinstance(plan, dict):
        return []
    declared = bool(plan.get("fusion")
                    or plan.get("mode") in ("reference_assisted", "fusion")
                    or plan.get("by_job") or plan.get("clips"))
    return list(plan.get("issues") or []) if declared else []


def _check_prompt_audit(root: Path, res: Result, *, route: str, context_result=None) -> None:
    """Validate independent prompt-review coverage when explicitly opted in.

    Independent review is opt-in (project.manifest.json independent_prompt_review=true);
    by default the director's own creation loop is responsible and this gate is N/A.
    All underlying evidence/signature verification helpers remain importable for
    user-requested on-demand independent review.
    """
    if route not in rc.INDEPENDENT_VIDEO_ROUTES:
        res.add("prompt_audit", "NOT_APPLICABLE",
                "route policy does not require an independent prompt-review gate")
        return
    if not _independent_prompt_review_opted_in(root):
        res.add("prompt_audit", "NOT_APPLICABLE",
                "未启用独立审核（由导演创作闭环自检负责，独立评审仅在用户要求时执行）")
        return
        res.add("prompt_audit", "NOT_APPLICABLE",
                "route policy does not require an independent prompt-review gate")
        return
    try:
        basis = audit_basis(root, route, context_result=context_result)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        res.add("prompt_audit", "BLOCKED", f"audit basis unavailable: {exc}",
                "E_PROMPT_AUDIT_BASIS_UNAVAILABLE", error=True)
        return
    try:
        evidence = rc.evaluate_evidence(root, route, basis)
        combined = rc.combined_audit_status(root, route, basis, evidence)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        res.add("prompt_audit", "BLOCKED", f"review evidence unavailable: {exc}",
                "E_PROMPT_AUDIT_EVIDENCE_UNAVAILABLE", error=True)
        return
    for err in combined.get("errors") or []:
        res.add("prompt_audit", "BLOCKED", err.get("reason") or "review evidence error",
                err.get("code") or "E_PROMPT_AUDIT_EVIDENCE", error=True)
    if evidence.get("tampered"):
        res.add("prompt_audit", "BLOCKED",
                "独立审核证据被篡改或结构无效，拒绝组合进最终审核",
                "E_PROMPT_AUDIT_EVIDENCE_TAMPERED", error=True)
    missing = combined.get("missing") or []
    if missing:
        blocked = []
        for call in evidence.get("verified_calls") or []:
            response = call.get("response") or {}
            per_target = response.get("g2_targets") or {}
            if isinstance(per_target, dict):
                for path, value in per_target.items():
                    if path in missing and value in ("FIX", "BLOCK"):
                        blocked.append(f"{path}={value}")
        if not evidence.get("records"):
            code = "E_PROMPT_AUDIT_NOT_RUN"
            detail = "独立审核尚未执行（NOT_RUN），不能报告独立审核通过"
            res.fact("prompt_review_evidence", "NOT_RUN")
            res.fact("prompt_audit_independence", "NOT_RUN")
        else:
            code = "E_PROMPT_AUDIT_COVERAGE_INCOMPLETE"
            detail = "独立审核证据未覆盖全部当前目标: " + ", ".join(missing)
            if blocked:
                detail += "；存在阻断目标: " + ", ".join(sorted(set(blocked)))
            evidence_state = "UNVERIFIED" if evidence.get("unverified") and not evidence.get("coverage") else "PARTIAL"
            res.fact("prompt_review_evidence", evidence_state)
            res.fact("prompt_audit_independence", "UNVERIFIED" if evidence_state == "UNVERIFIED" else "INCOMPLETE")
            if evidence_state == "UNVERIFIED":
                code = "E_PROMPT_AUDIT_UNVERIFIED"
                detail = "独立审核证据无法验证宿主签名或信任根"
        res.add("prompt_audit", "BLOCKED", detail, code, error=True)
        return
    assurance = sorted({
        row.get("assurance") for row in evidence.get("verified_calls") or []
        if row.get("valid_targets") and row.get("assurance")
    })
    res.fact("prompt_review_evidence", "INDEPENDENT_REVIEW")
    res.fact("prompt_review_assurance", ",".join(assurance))
    res.fact("prompt_audit_independence", "INDEPENDENT_REVIEW")
    res.add("prompt_audit", "VALID",
            f"independent review covers {len(combined.get('coverage') or {})}/{len(basis.get('review_targets') or {})} "
            f"current target(s); assurance={','.join(assurance) or 'UNVERIFIED'}")


def check_compiled_inputs(root: Path, route: str, res: Result) -> None:
    """Compare authored inputs with the compiled project before preflight or delivery."""
    from h3_rules.prompt_contract import parse_prompt
    from tela_window_plan import prompt_matches_compiled
    project_doc = None
    try:
        project_doc = load_json(root / "project.json")
        scenes = project_doc["scenes"]
        fps = int((project_doc.get("output") or {}).get("fps") or 24)
        prefix = "job" if route == "drama" else "seg"
        if not isinstance(scenes, list) or not scenes:
            raise ValueError("project.json 缺少已编译的视频段")
        ids = [sc.get("id") for sc in scenes]
        if len(set(ids)) != len(ids) or not all(isinstance(sid, str) and sid.strip() for sid in ids):
            raise ValueError("project.json 的 Job 编号缺失或重复")
        expected = None
        files = [f"prompts/{prefix}{i:02d}.md" for i in range(1, len(scenes) + 1)]
        drama_pairs = {}
        drama_compile_body = None
        if route == "motion_transfer" and (root / "master/transfer-plan.json").is_file():
            plan = load_json(root / "master/transfer-plan.json")
            bindings = list(rc.transfer_prompt_bindings(plan))
            expected = [job["id"] for job, _ in bindings]
            files = [name for _, name in bindings]
        elif route == "drama" and (root / "task/drama/drama-plan.json").is_file():
            import drama_binding
            plan = load_json(root / "task/drama/drama-plan.json")
            expected = [job.get("job_id") or job.get("id")
                        for scene in plan.get("scenes") or [] for job in scene.get("jobs", [])]
            files = []
            for index, (scene_row, job) in enumerate(
                    ((s, j) for s in (plan.get("scenes") or []) for j in (s.get("jobs") or [])), 1):
                rel = drama_binding.job_prompt_rel(job, index)
                files.append(rel)
                jid = job.get("job_id") or job.get("id")
                drama_pairs[str(jid)] = (scene_row, job)
            drama_compile_body = drama_binding.compile_prompt_body
        elif route == "dance" and (root / "task/storyboard.json").is_file():
            import dance_jobs
            jobs = dance_jobs.jobs_for_storyboard(load_json(root / "task/storyboard.json"))
            expected = [j["id"] for j in jobs]
            files = [j["prompt_file"] for j in jobs]
        if expected is not None and expected != ids:
            raise ValueError(f"实际 Job 顺序与 {route} 母稿不一致，重新构建")
        root_resolved = root.resolve()
        resolved_files = {}
        for rel in files:
            rp = (root / rel).resolve()
            if not rp.is_relative_to(root_resolved) or not rp.is_file():
                raise ValueError(f"提示词文件不存在或越界：{rel}")
            resolved_files[rel] = rp
        if len(set(files)) != len(scenes):
            raise ValueError("实际 Job 与母稿绑定的提示词文件集合不一致，重新构建")
        for rel, sc in zip(files, scenes):
            body = parse_prompt(resolved_files[rel].read_text(encoding="utf-8-sig")).body
            if drama_compile_body is not None:
                pair = drama_pairs.get(str(sc.get("id")))
                if pair is not None:
                    body = drama_compile_body(body, scene=pair[0], job=pair[1], rows=None)
            if not body or not prompt_matches_compiled(body, sc, fps=fps):
                res.add("prompt_audit", "STALE", f"{rel} 与已编译 {sc.get('id')} 正文不同，重新构建",
                        "E_COMPILED_PROMPT_DRIFT", error=True)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
        res.add("prompt_audit", "BLOCKED", str(exc), "E_COMPILED_PROMPT_DRIFT", error=True)
    if route == "dance":
        import dance_singing
        import dance_reference_analysis as dra
        plan = dra.direction(root)
        ref_issues = _reference_issues(plan)
        for reason in ref_issues:
            res.add("art_direction", "BLOCKED", reason, "E_REFERENCE_DIRECTION", error=True)
        if not ref_issues and isinstance(project_doc, dict):
            for reason in dra.input_errors(root, project_doc, plan):
                res.add("art_direction", "BLOCKED", reason, "E_REFERENCE_VIDEO_INPUT", error=True)
        try:
            audio_errors = dance_singing.audio_errors(root)
        except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError) as exc:
            audio_errors = [f"不能核对原唱音轨 {exc}"]
        for reason in audio_errors:
            res.add("singing", "BLOCKED", reason, "E_SINGING_AUDIO", error=True)


def review_execution_errors(root: Path, route: str) -> list[dict]:
    """Read-only shared review gate at actual execution boundaries."""
    root = Path(root).resolve()
    if route in ("dance", "drama", "motion_transfer"):
        res = Result()
        if (root / "project.json").is_file():
            check_compiled_inputs(root, route, res)
            for issue in drama_binding.action_binding_errors(root):
                res.add("action_reference", "BLOCKED", issue["reason"], issue["code"], error=True)
        return [{"code": e["code"], "reason": e["detail"]} for e in res.errors]
    if route == "galgame":
        # Galgame self-review is a creative responsibility, not a persisted report gate.
        return []
    return [{"code": "E_PROMPT_AUDIT_ROUTE", "reason": "unknown review route " + str(route)}]


def _dance_custom_prompt_files(root: Path) -> list[str]:
    """非默认命名的显式 dance 提示词路径；全部默认命名时返回空列表。"""
    sb_path = root / "task/storyboard.json"
    if not sb_path.is_file():
        return []
    try:
        import dance_jobs
        jobs = dance_jobs.jobs_for_storyboard(load_json(sb_path))
    except Exception:
        return []
    custom = []
    for job in jobs:
        rel = str(job.get("prompt_file") or "").strip()
        sidx = int(job.get("segment_index") or 1)
        jidx = int(job.get("job_index") or 1)
        defaults = {f"prompts/seg{sidx:02d}.md", f"prompts/seg{sidx:02d}-j{jidx:02d}.md"}
        if rel and rel not in defaults:
            custom.append(rel)
    return custom


def _check_prompt_naming(root: Path, res: Result) -> None:
    declared: set[str] = set()
    try:
        plan_path = root / "task/drama/drama-plan.json"
        if plan_path.is_file():
            plan = load_json(plan_path)
            for scene in plan.get("scenes") or []:
                for job in (scene.get("jobs") or []) if isinstance(scene, dict) else []:
                    pf = (job.get("prompt_path") or job.get("prompt_file")) if isinstance(job, dict) else None
                    if pf:
                        rel = Path(str(pf)).as_posix().lstrip("./")
                        declared.add(rel)
                        declared.add(f"prompts/{Path(rel).name}")
    except (OSError, ValueError, TypeError):
        pass
    strays = []
    for p in (sorted((root / "prompts").glob("seg*.md")) if (root / "prompts").is_dir() else []):
        rel = p.relative_to(root).as_posix()
        if rel in declared or f"prompts/{p.name}" in declared:
            continue
        strays.append(p)
    if strays:
        res.add("prompts", "BLOCKED",
                f"drama default prompt naming is jobNN.md (explicit prompt_file/prompt_path allowed); "
                f"found undeclared seg*.md: {[p.name for p in strays][:6]}",
                "E_PROMPT_NAMING", error=True)


def _check_job_context_freshness(root: Path, res: Result) -> None:
    plan_sha = sha256_of(root / "task" / "drama" / "drama-plan.json")
    cdir = root / "task" / "generation" / "contexts"
    if not cdir.is_dir():
        return
    stale, fresh, nohash = [], 0, []
    for f in sorted(cdir.glob("*.json")):
        try:
            d = load_json(f)
        except (OSError, ValueError):
            continue
        hashes = d.get("input_hashes") or {}
        vals = {v for v in hashes.values() if isinstance(v, str)}
        if not vals:
            nohash.append(f.name)
        elif plan_sha in vals:
            fresh += 1
        else:
            stale.append(f.name)
    res.fact("contexts_fresh", fresh)
    if stale:
        res.add("job_contexts", "STALE",
                f"contexts do not match current drama-plan sha256: {stale[:6]}",
                "E_FRESHNESS", error=True)
    elif nohash:
        res.add("job_contexts", "PRESENT",
                f"{len(nohash)} context(s) record no input hash; rerun the compiler to bind freshness",
                "N_NO_INPUT_HASH")
    else:
        res.add("job_contexts", "VALID", f"{fresh} context(s) bound to current plan hash")


def _check_series_completion(root, res, plan, series):
    from drama_timeline import episode_jobs
    try:
        groups = episode_jobs(plan)
        if not groups and not series:
            return
        count = series.get("episode_count")
        if type(count) is not int or count < 1:
            raise ValueError("多集项目需在 project.manifest.json 声明 series.episode_count")
        first, last = series.get("episode_range", [1, count])
        if not 1 <= first <= last <= count or len(groups) != last - first + 1 or any(
                eid != f"EP{i:02d}" for i, eid in enumerate(groups, first)):
            raise ValueError("请在同一 drama-plan 中按登记范围连续编排各集 Scene")
        if series.get("episodes") and [x["episode_id"] for x in series["episodes"]] != list(groups):
            raise ValueError("登记集号与母稿不一致")
        bible = load_json(root / "task/common/series-bible.json")
        if not isinstance(bible, dict) or not bible:
            raise ValueError("缺少共享系列圣经")
        res.fact("series_episodes_declared", len(groups))
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        res.add("series", "BLOCKED", str(exc), "E_SERIES_INCOMPLETE", error=True)


def _iter_leaves(doc: dict, key: str):
    v = doc.get(key)
    if isinstance(v, list):
        for x in v:
            if isinstance(x, dict):
                yield x
    for k, vv in (doc.items() if isinstance(doc, dict) else []):
        if isinstance(vv, dict):
            yield from _iter_leaves(vv, key)


_FORBIDDEN = {
    "dance": ["task/choreography.json", "task/h3-segments.json", "task/time_contract.json",
              "task/compile_status.json", "task/workflow-analysis.json",
              "task/prompt_audit.json", "task/art-review-upgrade.json"],
    "drama": ["task/episode-status.md", "task/series-progress.md",
              "task/prompt_audit.json", "task/choreography.json"],
    "motion_transfer": ["task/video_forensics.json", "task/choreography_breakdown.json",
                        "task/segment_plan.json"],
    "galgame": ["task/character_bible.md", "task/world_scene_bible.md", "task/route_graph.md",
                "task/route_graph.json", "task/visual_asset_plan.md", "task/knowledge_trace.json"],
}


def _forbidden_files(route: str, scope: str | None = None,
                     task_type: str | None = None) -> list[str]:
    """Registry is authoritative; the literal map is a compatibility fallback
    for an old install where core/quality/route-validators.json is absent."""
    paths = rv.forbidden_paths(route, scope=scope, task_type=task_type)
    if paths:
        return paths
    return _FORBIDDEN.get(route, [])


def evaluate(root, *, route=None, stage="auto", task_type=None, scope=None, no_write=True,
             on_record=None):
    root = Path(root).resolve()
    contract = load_json(CONTRACT)
    if contract.get("schema") not in ("route-units/v5", "route-units/v4"):
        raise ValueError("unexpected contract schema")
    if not HAVE_JSONSCHEMA:
        raise ValueError("jsonschema not installed; install config/requirements-gate.txt")

    manifest = {}
    mf = root / "project.manifest.json"
    if mf.is_file():
        try:
            manifest = load_json(mf)
        except (OSError, ValueError):
            pass
    route = route or manifest.get("mode")
    if route not in ("dance", "drama", "motion_transfer", "galgame"):
        raise ValueError(f"no route: {route!r}")
    scope = scope \
        or (SCOPES.get(stage) if stage != "auto" else None) \
        or manifest.get("delivery_scope") or "generate"

    res = Result()
    ctx = check_route(root, contract, route, scope, task_type, res,
                      final_stage=(stage == "final"))

    if route == "dance":
        import dance_reference_analysis as dra
        context = (ctx.get("context_result") or {}).get("context")
        if context:
            import dance_singing
            for artifact, code, reason in dance_singing.design_inputs(root, context, ctx.get("task_type")):
                res.add(artifact, "BLOCKED", reason, code, error=True)
        plan = dra.direction(root, context=context)
        for reason in _reference_issues(plan):
            res.add("art_direction", "BLOCKED", reason, "E_REFERENCE_DIRECTION", error=True)
    if route == "motion_transfer":
        import source_timeline as st
        if scope == "design_only" and not (root / st.TRANSFER_REL).is_file():
            _, errors = st.load_shot_spec(root)
        else:
            errors = st.validate_project(root)
        for issue in errors:
            res.add("shot_spec", "BLOCKED", issue["reason"], issue["code"], error=True)
    if route in ("dance", "drama", "motion_transfer"):
        strays = sorted(p.name for p in root.glob("*.py"))
        junk = sorted([p.name for p in root.glob("*.bak")]
                      + [p.name for p in root.glob("pre-redesign*")])
        if (root / ".scaffold_backup").exists():
            junk.append(".scaffold_backup")
        if strays:
            res.add("task-root-hygiene", "BLOCKED",
                    f"任务根禁止私造脚本：{strays}", "E_TASK_ROOT_SCRIPT", error=True)
        if junk:
            res.add("task-root-hygiene", "BLOCKED",
                    f"任务根禁止备份/弃稿文件：{junk}", "E_TASK_ROOT_JUNK", error=True)

    state = "CONTRACT_BLOCKED" if res.errors else "CONTRACT_PASS"
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # A single artifact may have many independent failures. Bind each code to
    # its exact failed check instead of overwriting by artifact ID.
    error_codes = {}
    for e in res.errors:
        key = (e["artifact_id"], e["state"], e["detail"])
        error_codes.setdefault(key, []).append(e["code"])

    def check_row(item):
        key = (item["artifact_id"], item["state"], item["detail"])
        codes = error_codes.get(key, [])
        return {"check_id": item["artifact_id"], "status": item["state"],
                "detail": item["detail"], **({"diagnostic": item["diagnostic"]} if "diagnostic" in item else {}),
                **({"code": codes.pop(0)} if codes else {})}

    contract_result = {
        "schema_version": "contract-result/v1",
        "route": route, "artifact": "delivery-scope-contract",
        "artifact_sha256": sha256_of(CONTRACT),
        "state": state,
        "checks": [check_row(i) for i in res.items],
        "errors": len(res.errors),
        "notes": res.notes,
        "facts": res.facts,
        "generated_at": now,
        "statement": "Contract and configuration only. No artistic-quality judgement was performed.",
    }
    if ctx.get("final_acceptance") is not None:
        contract_result["final_acceptance"] = ctx["final_acceptance"]

    def record(stage):
        context_result = ctx.get("context_result")
        if context_result is not None:
            gs = gate_status.build(
                root, route, stage if stage != "auto" else "design", scope,
                res.items, res.errors, context_result,
                artifact_entries=ctx.get("artifact_entries") or {},
                contract_rel=str(CONTRACT))
            bad = gate_status.validate(gs)
            if bad:
                raise ValueError("generated gate-status/v3 is invalid: " + "; ".join(bad[:3]))
        else:
            gs = {
                "schema_version": "gate-status/v2",
                "route": route, "scope": scope,
                "contract": {"state": state, "checks": [
                    {"check_id": i["artifact_id"], "status": i["state"]} for i in res.items],
                    "errors": len(res.errors), "notes": res.notes},
                "final": {"state": "CONTRACT_PASS" if state == "CONTRACT_PASS" else "CONTRACT_BLOCKED",
                          "locks": {"contract_pass": state == "CONTRACT_PASS"},
                          "reasons": ["产物合同检查（存在/数量/schema/引用/新鲜度/禁用）；艺术审核与最终交付由人判定"]},
                "generated_at": now,
            }
        reading_receipt._atomic_write(root / "task/gate-status.json", gs)

    if not no_write:
        record(stage)
        if on_record is not None:
            on_record(record)
    return contract_result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--route", choices=["dance", "drama", "motion_transfer", "galgame"], default=None)
    ap.add_argument("--stage", choices=sorted(SCOPES), default="auto")
    ap.add_argument("--task-type", default=None)
    ap.add_argument("--scope", choices=sorted(set(SCOPES.values()) - {None}), default=None,
                    help="override delivery scope directly")
    ap.add_argument("--no-write", action="store_true", help="audit only, write no state files")
    ap.add_argument("--json", action="store_true",
                    help="stdout carries only contract-result/v1 JSON; diagnostics go to stderr")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    try:
        doc = evaluate(root, route=a.route, stage=a.stage, task_type=a.task_type, scope=a.scope, no_write=a.no_write)
    except (OSError, ValueError) as exc:
        print(f"CONTRACT_NOT_RUN: {exc}", file=sys.stderr)
        return 3
    for row in doc["checks"]:
        mark = "N/A" if row["status"] == "NOT_APPLICABLE" else row["status"]
        print(f"[{mark}] {row['check_id']}" + (f": {row['detail']}" if row["detail"] else ""), file=sys.stderr)
    if a.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    for row in doc["checks"]:
        if row.get("code"):
            print(f"ERROR {row['code']} {row['check_id']}: {row['detail']}", file=sys.stderr)
    if doc["errors"]:
        print(f"CONTRACT_BLOCKED: {doc['errors']} error(s)", file=sys.stderr)
        return 1
    print("CONTRACT_PASS", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
