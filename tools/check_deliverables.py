#!/usr/bin/env python3
"""Artifact-contract checker: does the project deliver what its route requires?

  python tools/check_deliverables.py <project-root> [--route ROUTE] [--stage STAGE]
      [--task-type TYPE] [--no-write] [--report PATH] [--json]

It executes core/quality/route-units.json (route-units/v5) with conditions
resolved through condition-migration.json and the three-valued
condition_ast.py.  New projects with task/creative_context.json
(creative-context/v2) additionally run creative_context_resolver.py and persist
gate-status/v3; legacy projects keep gate-status/v2 until migrated.  Which
artifacts are required for the current delivery scope, who produces them, how
many there must be, whether derived files are fresh, and which files are
forbidden. It verifies deterministic facts only - existence, counts, JSON
schema, references, hashes. Directing quality, semantic consistency and
provenance prose stay with the AI audit and the independent review.  For
dance/drama/motion_transfer, `task/prompt-audit.md` is checked structurally:
G1/G2/G3 headings, audit target/basis, and PASS verdicts; the gate never scores
the audit or scans art/camera keywords.

States: NOT_APPLICABLE / MISSING / PRESENT / VALID / STALE / BLOCKED.
Outcome (contract-protocol.md): CONTRACT_PASS (exit 0) / CONTRACT_BLOCKED (1) /
CONTRACT_NOT_RUN (3, dependencies missing - never a pass). Usage errors exit 2.

I/O contract: with --json, stdout carries ONLY the contract-result/v1 JSON
(what h3av.py parses); per-artifact diagnostics go to stderr in every mode.
The single persisted machine record is task/gate-status.json; v2 contexts write
gate-status/v3, legacy v1 contexts keep gate-status/v2.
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
import storyboard_preview as sp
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
                # delivery_scope is an execution-plane selector, not director intent:
                # prompts -> generate (or back) must not invalidate artistic review.
                declaration_task = declaration.get("task")
                if isinstance(declaration_task, dict) and "delivery_scope" in declaration_task:
                    declaration_task = dict(declaration_task)
                    execution_sources[aid]["delivery_scope"] = declaration_task.pop("delivery_scope", None)
                    declaration["task"] = declaration_task
                elif "delivery_scope" in declaration:
                    execution_sources[aid]["delivery_scope"] = declaration.pop("delivery_scope", None)
                data = canonical(declaration)
            elif aid == "reference_map":
                mapping = json.loads(data)
                execution_sources[aid] = mapping
                data = canonical(_reference_identity(root, mapping))
            elif aid == "art_direction" and f.suffix.lower() == ".json":
                try:
                    ad = json.loads(data)
                    if isinstance(ad, dict):
                        # Previsualization policy / keyframe upgrade requests are
                        # production choices, not prompt-art authority.
                        ad.pop("previsualization", None)
                    data = canonical(ad)
                except (ValueError, TypeError):
                    pass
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
        extra = ["task/galgame/assets.json", "galgame.json"]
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

    def _target_dependencies():
        """Per-target design dependency fingerprints for scoped review reuse.

        Mechanism changes (delivery_scope, preview policy, request serialization)
        never enter this fingerprint.  Dance segment-local design lives in the
        storyboard and dance-composition segments; global intent/style/reference
        changes still invalidate every target.
        """
        target_paths = rc.targets(root, route)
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
        local_maps = {}
        for aid, rel in (("storyboard", "task/storyboard.json"),
                         ("dance_composition", "task/dance-composition.json")):
            path = root / rel
            doc = {}
            if path.is_file():
                try:
                    doc = json.loads(path.read_text(encoding="utf-8-sig"))
                except (OSError, ValueError):
                    doc = {}
            segments = doc.get("segments") if isinstance(doc, dict) else None
            local_maps[aid] = {index: segment for index, segment in enumerate(segments or [], 1)
                               if isinstance(segment, dict)}
        result = {}
        for target in target_paths:
            match = re.fullmatch(r"seg(\d+)\.md", Path(target).name)
            index = int(match.group(1)) if match else None
            local = {aid: digest_bytes(canonical(mapping[index])) if index in mapping else None
                     for aid, mapping in local_maps.items()}
            result[target] = digest_bytes(canonical({
                "global": global_digest, "index": index, "local": local,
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
            "review_targets": rc.targets(root, route),
            "target_dependencies": target_dependencies,
            "review_job_inputs": execution,
            **({f"{route}_review": review} if review is not None else {}),
            "review_receipt_path": "task/art-review.md" if route == "galgame" else "task/prompt-audit.md",
            "material_read_plan": material_read_plan,
            "adopted_motion_read_plan": adopted_motion_read_plan,
            "note": "Freshness snapshot only; matching hashes do not prove G1/G2/G3 were performed. "
                    "director_intent_sha256 binds the review to the declared top-director intent; "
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


def glob_count(d: Path, pattern: str) -> list[Path]:
    if "*" not in pattern:
        return [d] if d.exists() else []
    return sorted(d.parent.glob(d.name)) if d.name.endswith("*") else []


def artifact_path(root: Path, spec: str) -> Path:
    return root / spec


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


def eval_condition(cond: str, ctx: dict) -> bool:
    """Legacy boolean wrapper.  Unknown/invalid conditions return False.

    Production code must use resolve_requirements(), which preserves
    UNRESOLVED.  This wrapper exists only for older imports.
    """
    node = ca.LEGACY_TO_AST.get(str(cond).strip())
    if node is None:
        return False
    return ca.evaluate(node, ctx.get("fields") or {}) == ca.TRUE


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
        cached = b'"$ref"' not in schema_bytes and b'"$dynamicRef"' not in schema_bytes and len(data) < 1024 * 1024
        instance = json.loads(data) if not cached or schema_rel == "schemas/drama-plan-v2.schema.json" else None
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
    if not errors and schema_rel == "schemas/drama-plan-v2.schema.json":
        from drama_timeline import timeline_errors
        conflicts = timeline_errors(instance)
        if conflicts:
            return "INVALID", conflicts
    if not errors:
        return "VALID", []
    rows = []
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
        rows.append({"path": jp, "message": err.message, "actual_type": actual, "expected_type": expected,
                     **({"allowed_values": schema["enum"]} if "enum" in schema else {})})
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
    if isinstance(doc.get("asset_plan"), dict):
        for key in ("assets", "items", "scenes"):
            v = doc["asset_plan"].get(key)
            if isinstance(v, list):
                return len(v)
    return None


# 唯一权威：core/quality/route-units.json::task_types + route-units-v5-task-type-matrix.json
# （condition-field-registry.json 的 task.task_type enum 同源）。
KNOWN_TASK_TYPES = {
    "full_music_mv", "music_only", "silent_choreography", "image_analysis_only",
    "episode", "full_source_motion_sequence", "story_arc",
}


def check_route(root: Path, contract: dict, route: str, scope: str,
                task_type: str | None, res: Result,
                final_stage: bool = False, reading_issues=None) -> dict:
    ctx: dict = {"task_type": task_type}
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
            if cc_doc.get("schema_version") == "creative-context/v2":
                context_result = ccr.resolve_context(root, cc, stage=scope, write=False)
                ctx["context_result"] = context_result
                for err in context_result.get("errors", []):
                    res.add("creative_context", "BLOCKED",
                            f"{err.get('code')}: {err.get('message')}",
                            err.get("code") or "E_CONTEXT", error=True)
                v2task = (context_result.get("context") or {}).get("task") or {}
                ctx["task_type"] = task_type or v2task.get("task_type")
                ctx["task_route"] = v2task.get("route")
                ctx["task_unit"] = v2task.get("unit")
                ctx["source_mode"] = v2task.get("source_mode")
                ctx["delivery_scope"] = v2task.get("delivery_scope")
                ctx["participation"] = (context_result.get("context") or {}).get("participation") or {}
                ctx["has_images"] = any(
                    s.get("kind") == "image" for s in context_result.get("sources", []))
            else:
                ctx["task_type"] = task_type or cc_doc.get("task_type")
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
                ctx["task_route"] = cc_doc.get("route")
                ctx["task_unit"] = cc_doc.get("unit")
                ctx["source_mode"] = cc_doc.get("source_mode")
                ctx["delivery_scope"] = cc_doc.get("delivery_scope") or scope
                ctx["participation"] = cc_doc.get("participation") or {}
    ctx["has_shared_core"] = (root / "task" / "common" / "reference-registry.json").is_file()
    ctx["has_images"] = ctx.get("has_images") or ctx["has_shared_core"]
    cap = root / "task" / "common" / "capability-registry.json"
    if cap.is_file():
        try:
            doc = load_json(cap)
            ctx["claims_verified"] = any(
                (c.get("status") == "verified" or c.get("verified") is True)
                for c in _iter_leaves(doc, "capabilities"))
        except (OSError, ValueError):
            pass
    ctx["has_decisions"] = (root / "task" / "common" / "decisions.jsonl").is_file()
    review_block = rr.inspect_review_state(root)
    ctx["review_state"] = review_block["state"]
    for err in review_block.get("errors") or []:
        res.add("review_receipt", "BLOCKED",
                f"{err.get('code')}: {err.get('message')}",
                err.get("code") or rr.INVALID_REVIEW, error=True)
    # A validated receipt is authoritative.  Historical projects without a
    # receipt keep the old art-review.md fallback; once a receipt exists but is
    # invalid, the fallback is not allowed to turn it green.
    has_receipt = (root / rr.RECEIPT_REL).is_file()
    ctx["review_ran"] = review_block["state"] == "REVIEWED" or (
        not has_receipt and (root / "task" / "art-review.md").is_file())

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
    # A series root is a container, not an episode: it declares episodes under its own
    # directories and never carries task/drama/drama-plan.json itself. Auditing it against
    # the single-episode artifact list guarantees a false CONTRACT_BLOCKED, which is the
    # same class of mistake as letting a series pass on a single episode's evidence.
    series_root = bool(series.get("episodes"))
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
        if series_root:
            res.add(aid, "NOT_APPLICABLE",
                    "series root: episode products live under series.episodes[*].path")
            continue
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
        if aid == "prompt_audit":
            _check_prompt_audit(root / spec, res, root=root, route=route,
                                context_result=context_result, reading_issues=reading_issues)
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
            res.add(aid, "PRESENT", spec)

    if route == "galgame" and scope in ("build", "generate") and not series_root:
        for issue in review_execution_errors(root, route):
            res.add("art_review", "BLOCKED", issue["reason"], issue["code"], error=True)

    declared_scope = ctx.get("delivery_scope") or scope
    preview_required = scope == "generate" or (scope == "build" and declared_scope == "generate")
    if sp.preview_enforced(root, route) and scope in ("build", "generate") and preview_required and not series_root:
        preview_issues = sp.approved_errors(root)
        for issue in preview_issues:
            res.add("storyboard_preview", "BLOCKED", issue["reason"], issue["code"], error=True)
        if not preview_issues:
            res.add("storyboard_preview", "VALID", "machine-checked real-image storyboard preview is registered for current project.json")
    # Action previsualization is a shared contract across routes: validate whenever the
    # project declares required action input, independent of the route's preview policy.
    if scope in ("build", "generate") and not series_root and (root / "project.json").is_file():
        action_issues = sp.action_binding_errors(root)
        for issue in action_issues:
            res.add("action_reference", "BLOCKED", issue["reason"], issue["code"], error=True)
        if not action_issues:
            res.add("action_reference", "VALID",
                    "complex action storyboard references enter actual Picture input slots (or none required)")

    # 2. count checks
    arts = contract["routes"][route].get("artifact_contract", {})
    prompts_entry = arts.get("prompts")
    if prompts_entry and scope in ("prompts", "build", "generate") and not series_root:
        pdir = root / Path(prompts_entry["path"]).parent
        pat = Path(prompts_entry["path"]).name  # e.g. job*.md
        files = sorted(pdir.glob(pat)) if pdir.is_dir() else []
        src = prompts_entry.get("count_source", "")
        expected = None
        if src == "drama_plan.jobs" and plan_doc is not None:
            expected = sum(len(sc.get("jobs", [])) for sc in plan_doc.get("scenes", []))
        elif src and not src.startswith("drama_plan"):
            expected = count_source_len(root, src)
        if expected is not None:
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
    if prompts_entry and not series_root:
        for issue in prompt_contract.validate_design(
                root, route, plan=plan_doc):
            if scope != "design_only" and issue.code == "E_COUNT_MISMATCH":
                continue
            res.add("prompts",
                    "BLOCKED" if issue.severity == "ERROR" else "PRESENT",
                    issue.message, issue.code, error=issue.severity == "ERROR")

    # 3-6. route validators: selection comes from core/quality/route-validators.json
    _run_registered_validators(root, res, route, scope, ctx.get("task_type"),
                               plan_doc, manifest, series, series_root)

    # 3-7. final delivery: a rendered project is not delivered on text PASS alone.
    # task/reviews/receipt.json (or an explicit user skip) is the only proof that
    # someone looked at the picture; prompt/contract PASS cannot stand in for it.
    if final_stage and route != "galgame":
        # Galgame 的最终审核由 G10（task/art-review.md）承担，不要求视频成片回执。
        if route == "drama" and (root/"task/edit/edit-plan.json").exists():
            import edit_plan
            try:
                edited=edit_plan.validate(root, edit_plan.compile_plan(root))
                if review_block["state"]=="REVIEWED" and not any(
                    item["artifact_sha256"]==edited["sha256"] for item in review_block["basis"]["reviewed_artifacts"]):
                    raise ValueError("请复核 output/edited.mp4 并将其纳入成片审核回执")
                res.add("edited-film","VALID",edit_plan.OUTPUT,None)
            except (OSError,ValueError,KeyError,TypeError,IndexError,ArithmeticError,AttributeError,subprocess.SubprocessError) as exc:
                res.add("edited-film","BLOCKED",str(exc),"E_EDIT_STALE",error=True)
        review = rr.inspect_review_state(root)
        if review["state"] not in ("REVIEWED", "USER_SKIPPED"):
            res.add("final-review", "BLOCKED",
                    "最终交付缺 task/reviews/receipt.json（或用户明确 skip.json）："
                    "文本 PASS 不是画面质量证明",
                    "E_FINAL_REVIEW_MISSING", error=True)
        else:
            res.add("final-review", "PRESENT",
                    f"review state={review['state']}", None)
        if route in ("dance", "drama", "motion_transfer") and not series_root:
            import engine_request_evidence as ere
            for reason in ere.verify_run_evidence(root, final=True)["issues"]:
                res.add("request-evidence", "BLOCKED", reason, "E_REQUEST_EVIDENCE", error=True)
            edited_delivery = route == "drama" and (root / "task/edit/edit-plan.json").exists()
            for reason in rr.delivery_review_errors(root, review, edited=edited_delivery):
                res.add("final-review", "BLOCKED", reason, "E_FINAL_REVIEW_MISSING", error=True)
        if review["state"] == "REVIEWED":
            for issue in rr.final_acceptance_errors(root, review):
                res.add("final-acceptance", "BLOCKED", issue["message"], issue["code"], error=True)
            acceptance = rr.final_acceptance_dimensions(root, review)
            ctx["final_acceptance"] = acceptance
            if not acceptance["errors"]:
                res.add("final-acceptance", "VALID",
                        "technical/storyboard checks passed and independent artistic/visual acceptance is PASS (0 blocking)",
                        None)
        elif review["state"] == "USER_SKIPPED":
            ctx["final_acceptance"] = rr.final_acceptance_dimensions(root, review)
            res.add("final-acceptance", "PRESENT",
                    "用户明确跳过最终审核；记录为 USER_SKIPPED，不冒充视觉/艺术验收通过", None)
        else:
            ctx["final_acceptance"] = rr.final_acceptance_dimensions(root, review)
            res.add("final-acceptance", "BLOCKED",
                    "最终验收尚未执行：缺有效评审回执，技术 PASS 不能冒充视觉/导演验收",
                    "E_FINAL_ACCEPTANCE_NOT_RUN", error=True)
        film_path = root / "review" / "film-review.json"
        if film_path.is_file():
            try:
                film_doc = load_json(film_path)
                current_intent = director_intent_helper.resolve_for_project(root, route)
            except (OSError, ValueError) as exc:
                res.add("film-director-intent", "BLOCKED",
                        f"成片审片证据或当前导演意图无法核对：{exc}",
                        "E_FILM_DIRECTOR_INTENT_INVALID", error=True)
            else:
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
                "storyboard": states.get("storyboard_preview", "NOT_APPLICABLE"),
                "structure": ("BLOCKED" if any(k.startswith("film-") and states.get(k) == "BLOCKED"
                                             for k in states)
                              else "VALID" if any(k.startswith("film-") for k in states)
                              else "NOT_RUN"),
                "visual": acceptance.get("visual", "not_run"),
                "artistic": acceptance.get("artistic", "NOT_RUN"),
                "blocking_open": acceptance.get("blocking_open", 0),
                "final": acceptance.get("state", "NOT_RUN"),
            }
    return ctx


def _run_registered_validators(root: Path, res: Result, route: str, scope: str,
                               task_type: str | None, plan_doc, manifest: dict,
                               series: dict, series_root: bool) -> None:
    stage = {"design_only": "design", "prompts": "prompts", "build": "build",
             "generate": "build"}.get(scope, scope)
    ids = {v.get("validator_id") for v in rv.select(route, stage, scope, task_type)}
    if f"{route}.entry-preparation" in ids and not series_root and task_type != "image_analysis_only":
        from entry_preparation import design_errors
        for issue in design_errors(root, route, scope):
            res.add("entry_preparation", "BLOCKED", issue, "E_ENTRY_PREPARATION", error=True)
    if "dance.image-analysis-only-boundary" in ids:
        _check_image_analysis_only_boundary(root, res, scope, task_type)
    if "drama.prompt-naming" in ids:
        _check_prompt_naming(root, res)
    if "drama.job-context-freshness" in ids and plan_doc is not None:
        _check_job_context_freshness(root, res)
    if "drama.series-completion" in ids and series:
        _check_series_completion(root, res, manifest, series, series_root)
    if "galgame.story-master-context" in ids:
        _check_galgame_story_master(root, res)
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


def _check_prompt_audit(path: Path, res: Result, root: Path | None = None,
                        route: str | None = None, context_result=None, reading_issues=None) -> None:
    """Structural check for the G1/G2/G3 receipt, not an art judgment.

    The receipt is a markdown file because the audit is prose.  The gate can
    only verify that the three audit chapters exist, the target/basis are
    stated, and each verdict is PASS.  It never scores the audit or scans
    camera words.

    结构和当前提示词集合摘要不能证明审核实际发生。v2 另核对阶段来源，
    不要求自填 DONE 台账。
    语义审核范围、问题、修复和证据由实际审核记录承担；自审不等于独立批准。
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        res.add("prompt_audit", "BLOCKED", f"cannot read {path.name}: {exc}",
                "E_PROMPT_AUDIT_UNREADABLE", error=True)
        return
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    header = text.split("## G2", 1)[0]

    headings = {
        "G1": r"(?m)^##\s+G1\s*[-—–]\s*Design Readiness\s*$",
        "G2": r"(?m)^##\s+G2\s*[-—–]\s*Batch Prompt Integrity\s*$",
        "G3": r"(?m)^##\s+G3\s*[-—–]\s*Whole-Work Consistency\s*$",
    }
    sections = rc.sections(text, headings)
    for label, pattern in headings.items():
        if not re.search(pattern, text):
            title = {"G1": "Design Readiness", "G2": "Batch Prompt Integrity",
                     "G3": "Whole-Work Consistency"}[label]
            res.add("prompt_audit", "BLOCKED",
                    f"missing heading for {label}: expected '## {label} — {title}'",
                    f"E_PROMPT_AUDIT_{label}_MISSING", error=True)

    def is_placeholder(value: str | None) -> bool:
        if value is None:
            return False
        s = value.strip().strip("*` ").strip()
        return bool(s) and s.startswith("<") and s.endswith(">")

    audit_fields = prompt_contract.parse_audit_fields(header)

    def field_value(name: str) -> str | None:
        return audit_fields.get(name)

    def verdict(label: str) -> str | None:
        return audit_fields.get(label)

    basis = basis_error = None
    if root is not None and route in ("dance", "drama", "motion_transfer"):
        try:
            basis = audit_basis(root, route, context_result=context_result)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            basis_error = str(exc)
    evidence_state = None
    if root is not None and route in rc.INDEPENDENT_VIDEO_ROUTES and basis is not None:
        try:
            evidence_state = rc.evaluate_evidence(root, route, basis)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            evidence_state = None
    historical_bases = evidence_state.get("historical_bases") if evidence_state else None
    for issue in rc.video_section_errors(sections, root or path.parent.parent, route,
                                         basis_sha256=field_value("审计依据 SHA256"),
                                         historical_bases=historical_bases):
        res.add("prompt_audit", "BLOCKED", issue["reason"], issue["code"], error=True)

    for name in ("审计对象", "审计依据"):
        value = field_value(name)
        if is_placeholder(value):
            res.add("prompt_audit", "BLOCKED",
                    f"{name} is still a template placeholder; replace it with the actual audit basis",
                    "E_PROMPT_AUDIT_FIELD_PLACEHOLDER", error=True)
        elif not value:
            res.add("prompt_audit", "BLOCKED",
                    f"missing or empty {name}",
                    "E_PROMPT_AUDIT_FIELD_MISSING", error=True)

    digest = basis["prompt_sha256"] if basis is not None else prompt_set_digest(path.parent.parent, route)
    recorded_digest = field_value("审计对象 SHA256")
    if digest:
        if is_placeholder(recorded_digest):
            res.add("prompt_audit", "BLOCKED",
                    "审计对象 SHA256 还是模板占位符；用 h3av 输出或实际哈希替换",
                    "E_PROMPT_AUDIT_DIGEST_PLACEHOLDER", error=True)
        elif not recorded_digest:
            res.add("prompt_audit", "BLOCKED",
                    "missing 审计对象 SHA256; the receipt must be bound to the current prompt set",
                    "E_PROMPT_AUDIT_DIGEST_MISSING", error=True)
        elif recorded_digest.strip().strip("*` ").lower() != digest:
            res.add("prompt_audit", "BLOCKED",
                    "审计对象 SHA256 does not match the current prompts; the audit is stale",
                    "E_PROMPT_AUDIT_DIGEST_MISMATCH", error=True)

    if basis_error is not None:
        res.add("prompt_audit", "BLOCKED", f"audit basis unavailable: {basis_error}",
                "E_PROMPT_AUDIT_BASIS_UNAVAILABLE", error=True)
    if basis is not None:
        recorded_basis = field_value("审计依据 SHA256")
        if not recorded_basis or is_placeholder(recorded_basis):
            res.add("prompt_audit", "STALE",
                    "missing 审计依据 SHA256; run audit-basis and review the actual design inputs before recording PASS",
                    "E_PROMPT_AUDIT_BASIS_MISSING", error=True)
        elif recorded_basis.strip().strip("*` ").lower() != basis["basis_sha256"]:
            complete_evidence = False
            if evidence_state and not evidence_state.get("tampered"):
                complete_evidence = bool(rc.combined_audit_status(
                    root, route, basis, evidence_state).get("complete"))
            if not complete_evidence:
                res.add("prompt_audit", "STALE",
                        "审计依据 SHA256 differs from current design/material evidence; review affected G1/G2/G3 again",
                        "E_PROMPT_AUDIT_BASIS_MISMATCH", error=True)

    mode = field_value("审计方式")
    independent_modes = {"HOST_SUBAGENT", "HOST_SESSION", "HOST_INDEPENDENT",
                         "EXTERNAL_EXPLICIT"}
    modes = independent_modes | {"SELF_REVIEW"}
    if not mode or mode.strip().strip("*` ") not in modes:
        res.add("prompt_audit", "BLOCKED", "unrecognized audit mode; record actual review actor",
                "E_PROMPT_AUDIT_MODE_UNKNOWN", error=True)
    else:
        # Legacy receipts never acquire an independent-review claim by absence.
        actual_mode = mode.strip().strip("*` ") if mode else "LEGACY_UNCLASSIFIED"
        res.fact("prompt_audit_mode", actual_mode)
        call = field_value("评审调用")
        recorded_req_hash = field_value("评审请求 SHA256")
        if actual_mode in independent_modes:
            if not call or is_placeholder(call) or call.strip().upper() in {"NOT_RUN", "NO_CALL_RECORDED", "UNVERIFIED", "SELF_REVIEW", "N/A"} or not recorded_req_hash or is_placeholder(recorded_req_hash):
                res.fact("prompt_review_evidence", "NOT_RUN" if not call or call == "NOT_RUN" else "UNVERIFIED")
                if route in rc.INDEPENDENT_VIDEO_ROUTES:
                    res.add("prompt_audit", "BLOCKED",
                            "缺少评审调用和 task/prompt-review-request.md 的评审请求 SHA256；"
                            "无法调用独立审查者时 G2/G3 记 NOT_RUN，已审但独立性无法验证记 UNVERIFIED",
                            "E_PROMPT_AUDIT_REQUEST_REQUIRED", error=True)
                else:
                    res.add("prompt_audit", "PRESENT",
                            "独立方式缺少评审调用/请求哈希，独立性未验证（NOT_ATTESTED）",
                            "N_PROMPT_AUDIT_INDEPENDENCE_UNVERIFIED")
            else:
                import review_receipt
                packet = ccr.safe_read(root, "task/prompt-review-request.md") if root else {}
                ledger_used = bool(evidence_state and evidence_state.get("records"))
                if ledger_used and basis is not None:
                    combined = rc.combined_audit_status(root, route, basis, evidence_state)
                    for err in combined.get("errors") or []:
                        res.add("prompt_audit", "BLOCKED", err["reason"], err["code"], error=True)
                    if evidence_state.get("tampered"):
                        res.add("prompt_audit", "BLOCKED",
                                "独立审核证据被篡改或结构无效，拒绝组合进最终审核",
                                "E_PROMPT_AUDIT_EVIDENCE_TAMPERED", error=True)
                    packet_ok = False
                    try:
                        packet_doc = json.loads(packet["data"].decode("utf-8-sig")) if packet.get("ok") else {}
                        packet_ok = packet_doc.get("call_id") == call
                    except (TypeError, ValueError, UnicodeDecodeError, AttributeError):
                        packet_ok = False
                    latest = next((row for row in evidence_state.get("verified_calls") or []
                                   if row.get("call_id") == call), None)
                    receipt_ok = False
                    if packet_ok and latest is not None and not evidence_state.get("tampered"):
                        g2_header = (verdict("G2") or "").strip("*` ").upper()
                        g3_header = (verdict("G3") or "").strip("*` ").upper()
                        g3_expected = (latest["response"].get("g3") or "").strip() + "\n\n" + review_receipt.RECHECK
                        batches = []
                        for line in sections.get("G2", "").splitlines():
                            if line.startswith("审核批次："):
                                try:
                                    batches.append(json.loads(line.split("：", 1)[1]))
                                except (ValueError, IndexError):
                                    pass
                        expected_batches = []
                        for call_row in evidence_state.get("verified_calls") or []:
                            valid = list(call_row.get("valid_targets") or [])
                            if not valid:
                                continue
                            req = call_row.get("request") or {}
                            req_targets = req.get("review_targets") or {}
                            resp = call_row.get("response") or {}
                            batch_status = ("PASS" if isinstance(resp.get("g2_targets"), dict)
                                            and all(resp["g2_targets"].get(p) == "PASS" for p in valid)
                                            else resp.get("g2_status"))
                            expected_batches.append({
                                "call_id": call_row.get("call_id"),
                                "files": {p: req_targets[p] for p in valid},
                                "status": batch_status,
                                "basis_sha256": req.get("basis_sha256"),
                                "review_mode": req.get("review_mode"),
                            })
                        if latest is not None and not any(
                                row.get("call_id") == latest.get("call_id") for row in expected_batches):
                            req = latest.get("request") or {}
                            req_targets = req.get("review_targets") or {}
                            expected_batches.append({
                                "call_id": latest.get("call_id"),
                                "files": {p: req_targets[p] for p in
                                          (latest["response"].get("g2_coverage") or [])},
                                "status": latest["response"].get("g2_status"),
                                "basis_sha256": basis.get("basis_sha256"),
                                "review_mode": req.get("review_mode"),
                            })
                        batch_keys = ("call_id", "files", "status", "basis_sha256", "review_mode")
                        actual_batches = sorted(
                            (json.dumps({k: row.get(k) for k in batch_keys}, ensure_ascii=False,
                                        sort_keys=True) for row in batches if isinstance(row, dict)))
                        wanted_batches = sorted(
                            json.dumps(row, ensure_ascii=False, sort_keys=True) for row in expected_batches)
                        prose_ok = actual_batches == wanted_batches
                        for call_row in evidence_state.get("verified_calls") or []:
                            if not call_row.get("valid_targets"):
                                continue
                            signed_g2 = call_row["response"].get("g2", "").strip()
                            if not signed_g2 or signed_g2 not in sections.get("G2", ""):
                                prose_ok = False
                                break
                        res.fact("prompt_review_assurance", latest.get("assurance"))
                        receipt_ok = (
                            packet_doc == latest["request"]
                            and latest["response"].get("review_mode") == actual_mode
                            and latest["response"].get("g2_status") == g2_header
                            and latest["response"].get("g3_status") == g3_header
                            and sections.get("G3", "") == g3_expected
                            and prose_ok)
                    if not receipt_ok and latest is not None and not evidence_state.get("tampered"):
                        res.add("prompt_audit", "BLOCKED",
                                "当前回执未保留最新审核证据的原始评语/批次/结论（疑似篡改或未同步），拒绝放行",
                                "E_PROMPT_AUDIT_EVIDENCE_TAMPERED", error=True)
                    verified = bool(receipt_ok and combined.get("complete")
                                    and not evidence_state.get("tampered"))
                else:
                    verified = packet.get("ok") and review_receipt.verified_audit(
                        packet["data"], sections, call, field_value("宿主签名"), verdict("G2"), verdict("G3"), actual_mode)
                res.fact("prompt_audit_independence", "INDEPENDENT_REVIEW" if verified else "RECORDED_NOT_ATTESTED")
                res.fact("prompt_review_evidence", "INDEPENDENT_REVIEW" if verified else "UNVERIFIED")
                if not verified and route in rc.INDEPENDENT_VIDEO_ROUTES:
                    res.add("prompt_audit", "BLOCKED",
                            "UNVERIFIED：宿主无法证明当前请求与独立审核返回内容。保留草稿，不能手填调用或更新哈希放行。",
                            "E_PROMPT_AUDIT_UNVERIFIED", error=True)
        if route in rc.INDEPENDENT_VIDEO_ROUTES and actual_mode not in independent_modes:
            res.fact("prompt_review_evidence", "SELF_REVIEW")
            res.add("prompt_audit", "BLOCKED",
                    "舞蹈/短剧 G2/G3 须由宿主原生独立子代理或独立会话复核；无法调用时 G2/G3 记 NOT_RUN"
                    "（已审但独立性无法验证记 UNVERIFIED），不得降级 SELF_REVIEW 或写 PASS",
                    "E_PROMPT_AUDIT_INDEPENDENT_REQUIRED", error=True)
        elif route not in rc.INDEPENDENT_VIDEO_ROUTES and actual_mode == "SELF_REVIEW":
            res.fact("prompt_audit_independence", "SELF_REVIEW")
            res.fact("prompt_review_evidence", "SELF_REVIEW")
            res.add("prompt_audit", "PRESENT",
                    "SELF_REVIEW: semantic review is not verified independent approval",
                    "N_PROMPT_AUDIT_INDEPENDENCE_UNVERIFIED")

    allowed = {"PASS", "FIX", "BLOCK", "REVIEW", "NOT_RUN", "PARTIAL",
               "UNVERIFIED", "WAIVED"}
    for label in ("G1", "G2", "G3"):
        raw = verdict(label)
        if is_placeholder(raw):
            res.add("prompt_audit", "BLOCKED",
                    f"{label} verdict is still a template placeholder; choose a real audit status",
                    f"E_PROMPT_AUDIT_{label}_PLACEHOLDER", error=True)
            continue
        value = raw.strip("*` ").upper() if raw else None
        if value is None:
            res.add("prompt_audit", "BLOCKED",
                    f"missing {label} verdict (write '{label} 结论：PASS' or a non-PASS status)",
                    f"E_PROMPT_AUDIT_{label}_VERDICT_MISSING", error=True)
        elif value not in allowed:
            res.add("prompt_audit", "BLOCKED",
                    f"{label} verdict {value!r} is not a recognized audit status",
                    f"E_PROMPT_AUDIT_{label}_VERDICT_UNKNOWN", error=True)
        elif value != "PASS":
            res.add("prompt_audit", "BLOCKED",
                    f"{label} verdict is {value}; only PASS may enter final delivery "
                    "(NOT_RUN/PARTIAL/UNVERIFIED/WAIVED are honest draft states, not PASS)",
                    f"E_PROMPT_AUDIT_{label}_NOT_PASS", error=True)

    if root is not None and (field_value("评审调用") or field_value("评审请求 SHA256")):
        recorded_request = field_value("评审请求 SHA256")
        request = ccr.safe_read(root, "task/prompt-review-request.md")
        if (not recorded_request or not request.get("ok") or
                hashlib.sha256(request["data"]).hexdigest() != recorded_request.strip().lower()):
            res.add("prompt_audit", "STALE",
                    "prompt review request missing or changed; run `h3av audit-basis --sync` for a "
                    "verified mechanical request-pointer migration, otherwise rebuild the request and re-review affected scope",
                    "E_PROMPT_AUDIT_REQUEST_MISMATCH", error=True)
        elif route in rc.INDEPENDENT_VIDEO_ROUTES and basis is not None:
            try:
                rc.verify_packet(request["data"], basis, route, root, evidence=evidence_state)
            except (ValueError, TypeError, KeyError) as exc:
                res.add("prompt_audit", "STALE", f"{exc}。重新生成 prompt-review-request.md 并交独立复核",
                        "E_PROMPT_AUDIT_REQUEST_STALE", error=True)

    if "Final Recheck" not in text:
        res.add("prompt_audit", "PRESENT",
                "no Final Recheck section; PASS must still be justified by audit evidence",
                "N_PROMPT_AUDIT_NO_RECHECK")

    if root is not None and route:
        if reading_issues is None:
            reading_issues = reading_receipt.verify_receipt(root, route, stage="prompts")
        for issue in reading_issues:
            res.add("prompt_audit", "BLOCKED", issue["reason"], issue["code"], error=True)


def review_execution_errors(root: Path, route: str, *, reading_issues=None) -> list[dict]:
    """Read-only shared review gate at actual execution boundaries."""
    root = Path(root).resolve()
    if route in ("dance", "drama", "motion_transfer"):
        res = Result()
        path = root / "task/prompt-audit.md"
        if not path.resolve().is_relative_to(root):
            return [{"code": "E_PROMPT_AUDIT_PATH", "reason": "audit receipt escapes project"}]
        _check_prompt_audit(path, res, root=root, route=route, reading_issues=reading_issues)
        if sp.preview_enforced(root, route):
            for issue in sp.approved_errors(root):
                res.add("storyboard_preview", "BLOCKED", issue["reason"], issue["code"], error=True)
        if (root / "project.json").is_file():
            from h3_rules.prompt_contract import parse_prompt
            from tela_window_plan import prompt_matches_compiled
            try:
                project_doc = load_json(root / "project.json")
                scenes = project_doc["scenes"]
                fps = int((project_doc.get("output") or {}).get("fps") or 24)
                prefix = "job" if route == "drama" else "seg"
                if len(scenes) != len(rc.targets(root, route)):
                    res.add("prompt_audit", "STALE", "实际 Job 数与审核范围不同，重新构建",
                            "E_COMPILED_PROMPT_DRIFT", error=True)
                for index, sc in enumerate(scenes, 1):
                    rel = f"prompts/{prefix}{index:02d}.md"
                    body = parse_prompt((root / rel).read_text(encoding="utf-8-sig")).body
                    if not body or not prompt_matches_compiled(body, sc, fps=fps):
                        res.add("prompt_audit", "STALE", f"{rel} 与已编译 {sc.get('id')} 正文不同，重新构建",
                                "E_COMPILED_PROMPT_DRIFT", error=True)
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                res.add("prompt_audit", "BLOCKED", str(exc), "E_COMPILED_PROMPT_DRIFT", error=True)
            if route == "dance":
                import dance_singing
                try:
                    audio_errors = dance_singing.audio_errors(root)
                except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError) as exc:
                    audio_errors = [f"不能核对原唱音轨 {exc}"]
                for reason in audio_errors:
                    res.add("singing", "BLOCKED", reason, "E_SINGING_AUDIO", error=True)
            for issue in sp.action_binding_errors(root):
                res.add("action_reference", "BLOCKED", issue["reason"], issue["code"], error=True)
        return [{"code": e["code"], "reason": e["detail"]} for e in res.errors]
    if route == "galgame":
        try:
            basis = audit_basis(root, route)
            path = root / "task/art-review.md"
            if not path.resolve().is_relative_to(root):
                raise ValueError("G10 receipt escapes project")
            if not (root / "galgame.json").is_file() or not (root / "task/galgame/story-master.json").is_file():
                raise ValueError("G10 production review requires actual galgame.json and story-master")
            return rc.galgame_errors(path.read_text(encoding="utf-8-sig"), basis)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            return [{"code": "E_PROMPT_AUDIT_G10_UNAVAILABLE", "reason": str(exc)}]
    return [{"code": "E_PROMPT_AUDIT_ROUTE", "reason": "unknown review route " + str(route)}]


def _check_prompt_naming(root: Path, res: Result) -> None:
    strays = sorted((root / "prompts").glob("seg*.md")) if (root / "prompts").is_dir() else []
    if strays:
        res.add("prompts", "BLOCKED",
                f"drama delivery must use jobNN.md; found {len(strays)} seg*.md",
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


def _check_series_completion(root: Path, res: Result, manifest: dict,
                             series: dict, series_root: bool) -> None:
    count = series.get("episode_count")
    rng = series.get("episode_range") or ([1, count] if count else None)
    eps = series.get("episodes") or []
    declared = {e.get("episode_id"): e for e in eps if isinstance(e, dict)}
    res.fact("series_episodes_declared", len(declared))
    if series_root and not declared:
        res.add("series", "BLOCKED",
                "series declares no episodes; an empty container is not a delivery",
                "E_SERIES_EMPTY", error=True)
    if manifest.get("status") == "completed" and rng:
        want = {f"EP{i:02d}" for i in range(rng[0], rng[1] + 1)}
        missing = sorted(want - set(declared))
        if missing:
            res.add("series", "BLOCKED",
                    f"manifest marked completed but episodes not delivered: {missing}",
                    "E_SERIES_INCOMPLETE", error=True)
    for eid, e in sorted(declared.items()):
        if e.get("status") not in ("prompts_ready", "completed"):
            continue
        ep_root = root / e["path"] if e.get("path") else root
        ok_plan = (ep_root / "task" / "drama" / "drama-plan.json").is_file() or \
                  (ep_root / "task" / "drama" / f"drama-plan-{eid.lower()}.json").is_file()
        ok_prompts = any((ep_root / "prompts").glob("job*.md")) if (ep_root / "prompts").is_dir() else \
            any(p.is_dir() and any(p.glob("job*.md")) for p in ep_root.glob("prompts*"))
        if not ok_plan or not ok_prompts:
            res.add(f"series:{eid}", "BLOCKED",
                    f"declared {e.get('status')} but plan={ok_plan} prompts={ok_prompts} under {e.get('path') or '.'}",
                    "E_SERIES_EPISODE", error=True)
        else:
            res.add(f"series:{eid}", "VALID", "plan + prompts present")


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
             reading_issues=None, on_record=None):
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
                      final_stage=(stage == "final"), reading_issues=reading_issues)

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
            reading_receipt._atomic_write(root / "task/gate-status.json", gs)
        else:
            # Legacy v1 context: keep the v2 record until the project migrates
            # to creative-context/v2.  New projects never take this branch.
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
