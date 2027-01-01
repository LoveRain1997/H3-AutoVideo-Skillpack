# -*- coding: utf-8 -*-
"""Deterministic artifact compiler for derived engineering outputs.

Authoritative creative sources stay untouched (dance composition/storyboard,
transfer-plan, drama-plan, story-master).  This module only compiles derived
files from them with:
- input snapshot + validation (schema/cross-reference) before any write
- in-memory/temp computation reusing the existing derivers
- input-change conflict detection before commit
- atomic per-file replace with rollback of earlier files on failure
- idempotence: identical bytes are reported as UNCHANGED, never rewritten

It never decides choreography, camera, story or aesthetic content.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

TARGET_BY_ROUTE = {"dance": "segment-plan", "motion_transfer": "segment-plan",
                   "drama": "drama-job-contexts", "galgame": "galgame-visual-plan"}


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _snapshot(paths: list[Path]) -> dict[str, str]:
    return {str(p): _sha_file(p) for p in paths if p.is_file()}


def _json_bytes(doc: dict) -> bytes:
    return (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _schema_state(root: Path, rel: str, schema_rel: str | None) -> tuple[str, list[dict]]:
    if not schema_rel:
        return "PRESENT", []
    import check_deliverables as cd
    return cd.schema_check(Path(root) / rel, schema_rel)


def _storyboard_schema(root: Path) -> str:
    """Legacy storyboard/v1 files keep their own schema; storyboard/v2 is the minimal contract."""
    try:
        doc = json.loads((root / "task/storyboard.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        doc = None
    if isinstance(doc, dict) and doc.get("schema") == "storyboard/v1":
        return "dance-quality-system/schemas/storyboard.v1.schema.json"
    return "dance-quality-system/schemas/storyboard.schema.json"


def _validate_dance(root: Path) -> tuple[str, list[dict], list[Path]]:
    issues: list[dict] = []
    sb_file = root / "task/storyboard.json"
    comp_file = root / "task/dance-composition.json"
    inputs = [sb_file, comp_file]
    schema_pairs = [(sb_file, _storyboard_schema(root))]
    if comp_file.is_file():
        schema_pairs.append((comp_file, "dance-quality-system/schemas/dance-composition.schema.json"))
    for path, schema in schema_pairs:
        if not path.is_file():
            issues.append({"code": "E_ARTIFACT_MISSING", "path": path.relative_to(root).as_posix(),
                           "reason": "missing authoritative source",
                           "repair_class": "requires_author", "validator": "artifact_compiler"})
            continue
        state, errs = _schema_state(root, path.relative_to(root).as_posix(), schema)
        if state == "UNAVAILABLE":
            return "NOT_RUN", [{"code": "E_SCHEMA_UNAVAILABLE",
                                "path": path.relative_to(root).as_posix(),
                                "reason": errs[0]["message"] if errs else "schema unavailable",
                                "repair_class": "requires_dependency",
                                "validator": "schema_check"}], inputs
        if state == "INVALID":
            for err in errs:
                issues.append({"code": "E_SCHEMA_INVALID",
                               "path": path.relative_to(root).as_posix(),
                               "location": {"json_path": err["path"]},
                               "reason": err["message"],
                               "repair_class": "requires_author", "validator": "schema_check"})
    # storyboard/v1 requires the legacy composition companion; storyboard/v2 stands alone.
    legacy_v1 = False
    try:
        sb = json.loads(sb_file.read_bytes().decode("utf-8-sig")) if sb_file.is_file() else {}
        legacy_v1 = isinstance(sb, dict) and sb.get("schema") == "storyboard/v1"
    except (OSError, ValueError):
        sb = {}
    if legacy_v1 and not comp_file.is_file() and not issues:
        issues.append({"code": "E_ARTIFACT_MISSING", "path": "task/dance-composition.json",
                       "reason": "storyboard/v1 requires task/dance-composition.json",
                       "repair_class": "requires_author", "validator": "artifact_compiler"})
    if issues:
        return "BLOCKED", issues, inputs
    comp = None
    if comp_file.is_file():
        try:
            comp = json.loads(comp_file.read_bytes().decode("utf-8-sig"))
        except (OSError, ValueError) as exc:
            return "BLOCKED", [{"code": "E_ARTIFACT_UNREADABLE", "path": "task/dance-composition.json",
                                "reason": str(exc), "repair_class": "requires_author",
                                "validator": "artifact_compiler"}], inputs
    import timeunits
    docs = [("storyboard", sb)] + ([("dance-composition", comp)] if isinstance(comp, dict) else [])
    for kind, doc in docs:
        seen: set[str] = set()
        for seg in doc.get("segments") or []:
            if not isinstance(seg, dict):
                continue
            sid = str(seg.get("id") or "")
            if sid and sid in seen:
                issues.append({"code": "E_DUPLICATE_SEGMENT_ID", "path": f"task/{kind}.json",
                               "reason": f"duplicate segment id {sid}",
                               "actual": sid, "repair_class": "requires_author",
                               "validator": "artifact_compiler"})
            seen.add(sid)
    for seg in sb.get("segments") or []:
        if not isinstance(seg, dict):
            continue
        seconds = seg.get("seconds")
        if not isinstance(seconds, (int, float)):
            ends = [s.get("end") for s in seg.get("shots") or []
                    if isinstance(s, dict) and isinstance(s.get("end"), (int, float))]
            seconds = max(ends) if ends else None
        limit_ms = timeunits.seconds_to_ms(seconds) + 10 if isinstance(seconds, (int, float)) else None
        for shot in seg.get("shots") or []:
            if not isinstance(shot, dict):
                continue
            start, end = shot.get("start"), shot.get("end")
            if isinstance(start, (int, float)) and isinstance(end, (int, float)) and end <= start:
                issues.append({"code": "E_SHOT_WINDOW_INVALID", "path": "task/storyboard.json",
                               "reason": f"{seg.get('id')}/{shot.get('id')}: end<=start",
                               "actual": f"{start}..{end}", "repair_class": "requires_author",
                               "validator": "artifact_compiler"})
            if limit_ms is not None and isinstance(end, (int, float)) \
                    and timeunits.seconds_to_ms(end) > limit_ms:
                issues.append({"code": "E_SHOT_BEYOND", "path": "task/storyboard.json",
                               "reason": f"{seg.get('id')}/{shot.get('id')}: end {end}s 超出段长 {seconds}s",
                               "actual": str(end), "expected": f"<= {seconds}",
                               "repair_class": "requires_author", "validator": "artifact_compiler"})
    try:
        import dance_jobs
        dance_jobs.jobs_for_storyboard(sb)
    except Exception as exc:
        issues.append({"code": "E_JOB_PARTITION", "path": "task/storyboard.json",
                       "reason": str(exc), "repair_class": "requires_author",
                       "validator": "artifact_compiler"})
    cuts = _cuts_source(root)
    extra = [cuts] if cuts else []
    return ("BLOCKED" if issues else "READY"), issues, inputs + extra


def _validate_transfer(root: Path) -> tuple[str, list[dict], list[Path]]:
    path = root / "master/transfer-plan.json"
    if not path.is_file():
        return "BLOCKED", [{"code": "E_ARTIFACT_MISSING", "path": "master/transfer-plan.json",
                            "reason": "missing transfer-plan.json",
                            "repair_class": "requires_author", "validator": "artifact_compiler"}], [path]
    state, errs = _schema_state(root, "master/transfer-plan.json", "schemas/transfer-plan-v1.schema.json")
    if state == "UNAVAILABLE":
        return "NOT_RUN", [{"code": "E_SCHEMA_UNAVAILABLE", "path": "master/transfer-plan.json",
                            "reason": errs[0]["message"] if errs else "schema unavailable",
                            "repair_class": "requires_dependency", "validator": "schema_check"}], [path]
    issues = [{"code": "E_SCHEMA_INVALID", "path": "master/transfer-plan.json",
               "location": {"json_path": e["path"]}, "reason": e["message"],
               "repair_class": "requires_author", "validator": "schema_check"} for e in errs]
    if issues:
        return "BLOCKED", issues, [path]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return "BLOCKED", [{"code": "E_ARTIFACT_UNREADABLE", "path": "master/transfer-plan.json",
                            "reason": str(exc), "repair_class": "requires_author",
                            "validator": "artifact_compiler"}], [path]
    seen = set()
    for seg in doc.get("segments") or []:
        if not isinstance(seg, dict):
            continue
        sid = str(seg.get("id") or "")
        if sid in seen:
            issues.append({"code": "E_DUPLICATE_SEGMENT_ID", "path": "master/transfer-plan.json",
                           "reason": f"duplicate segment id {sid}", "actual": sid,
                           "repair_class": "requires_author", "validator": "artifact_compiler"})
        seen.add(sid)
    inputs = [path, root / "task/creative_context.json", root / "task/reference-map.json"]
    import source_timeline as st
    spec, errors = st.load_shot_spec(root)
    issues.extend(errors or st.execution_issues(spec, doc))
    inputs.extend([root / st.SPEC_REL, root / "task/shot_spec.json", root / "master/motion-sequence.json",
                   root / "task/motion-reference-policy.json"])
    inputs.extend(root / seg["prompt_file"] for seg in doc["segments"] if seg.get("prompt_file")
                  and (root / seg["prompt_file"]).resolve().is_relative_to(root))
    return ("BLOCKED" if issues else "READY"), issues, inputs


def _validate_drama(root: Path) -> tuple[str, list[dict], list[Path]]:
    path = root / "task/drama/drama-plan.json"
    if not path.is_file():
        return "BLOCKED", [{"code": "E_ARTIFACT_MISSING", "path": "task/drama/drama-plan.json",
                            "reason": "missing drama-plan.json",
                            "repair_class": "requires_author", "validator": "artifact_compiler"}], [path]
    state, errs = _schema_state(root, "task/drama/drama-plan.json", "schemas/drama-plan-v2.schema.json")
    if state == "UNAVAILABLE":
        return "NOT_RUN", [{"code": "E_SCHEMA_UNAVAILABLE", "path": "task/drama/drama-plan.json",
                            "reason": errs[0]["message"] if errs else "schema unavailable",
                            "repair_class": "requires_dependency", "validator": "schema_check"}], [path]
    issues = [{"code": "E_SCHEMA_INVALID", "path": "task/drama/drama-plan.json",
               "location": {"json_path": e["path"]}, "reason": e["message"],
               "repair_class": "requires_author", "validator": "schema_check"} for e in errs]
    if issues:
        return "BLOCKED", issues, [path]
    plan = json.loads(path.read_text(encoding="utf-8-sig"))
    import audio_decision
    has_declared_audio = bool(plan.get("dialogue_lines") or plan.get("audio_production_plan")
                              or plan.get("audio_strategy"))
    blockers = audio_decision.design_contract_issues(root, plan) if has_declared_audio else []
    if blockers:
        problems = [{"code": str(b).split(":", 1)[0],
                     "path": "task/drama/drama-plan.json",
                     "reason": str(b), "repair_class": "requires_author",
                     "validator": "audio_decision"} for b in blockers]
        return "BLOCKED", problems, [path]
    inputs = [path, root / "task/creative_context.json", root / "task/common/reference-registry.json",
              root / "task/reference-map.json", root / "task/build-config.json",
              root / "task/common/capability-registry.json", root / "project.json", root / "task/approval.json"]
    for key in ("contract_ref", "canon_ref", "reference_registry_ref", "asset_registry_ref"):
        if plan.get(key):
            source = (root / plan[key]).resolve()
            if source.is_relative_to(root) and source not in inputs:
                inputs.append(source)
    return "READY", [], inputs


def _validate_galgame(root: Path) -> tuple[str, list[dict], list[Path]]:
    issues = []
    inputs = [root / "task/galgame/story-master.json", root / "task/galgame/assets.json",
              root / "game/script.rpy"]
    for path in inputs:
        if not path.is_file():
            issues.append({"code": "E_ARTIFACT_MISSING",
                           "path": path.relative_to(root).as_posix(),
                           "reason": "missing authoritative source",
                           "repair_class": "requires_author", "validator": "artifact_compiler"})
    if issues:
        return "BLOCKED", issues, inputs
    for rel, schema in (("task/galgame/story-master.json", "schemas/galgame-story-master-v1.schema.json"),
                        ("task/galgame/assets.json", "schemas/galgame-assets.schema.json")):
        state, errs = _schema_state(root, rel, schema)
        if state == "UNAVAILABLE":
            return "NOT_RUN", [{"code": "E_SCHEMA_UNAVAILABLE", "path": rel,
                                "reason": errs[0]["message"] if errs else "schema unavailable",
                                "repair_class": "requires_dependency", "validator": "schema_check"}], inputs
        if state == "INVALID":
            issues.extend({"code": "E_SCHEMA_INVALID", "path": rel,
                           "location": {"json_path": e["path"]}, "reason": e["message"],
                           "repair_class": "requires_author", "validator": "schema_check"} for e in errs)
    if not issues and not (root / "game/script.rpy").read_text(encoding="utf-8-sig", errors="replace").strip():
        issues.append({"code": "E_ARTIFACT_EMPTY", "path": "game/script.rpy",
                       "reason": "Ren'Py 剧情脚本为空", "repair_class": "requires_author",
                       "validator": "artifact_compiler"})
    return ("BLOCKED" if issues else "READY"), issues, inputs


def _cuts_source(root: Path) -> Path | None:
    from dance_singing import cuts_source
    return cuts_source(root)


def _compute_dance(root: Path, *, materialize=False) -> tuple[str, list[dict], dict]:
    import gen_build_config as gbc
    cuts_src = _cuts_source(root)
    outputs = {}
    try:
        doc, fact = gbc.derive_dance_segments(root, root / "task/storyboard.json", cuts_path=cuts_src,
                                             audio_outputs=outputs if materialize else None)
    except (gbc.GenError, OSError, ValueError) as exc:
        return "BLOCKED", [{"code": "E_DANCE_INPUT", "path": "task/storyboard.json",
                            "reason": str(exc), "validator": "artifact_compiler"}], {}
    outputs["task/segment-plan.json"] = _json_bytes(doc)
    canonical = root / "task/cuts_manifest.json"
    if cuts_src is not None and cuts_src.resolve() != canonical.resolve():
        # Preserve the bytes used by the music analysis, including its original line endings.
        outputs["task/cuts_manifest.json"] = cuts_src.read_bytes()
    return "READY", [], {**outputs, "_fact": fact}


def _compute_transfer(root: Path, *, prepare_only=False) -> tuple[str, list[dict], dict]:
    import gen_build_config as gbc
    doc, fact = gbc.derive_transfer_segments(root, root / "master/transfer-plan.json")
    outputs = {"task/segment-plan.json": _json_bytes(doc), "_fact": fact}
    if not prepare_only:
        import source_timeline
        report = source_timeline.compile_project(root, write=False)
        if not report.get("ok"):
            issues = [{"code": str(i.get("code") or "E_SOURCE_TIMELINE"),
                       "path": str(i.get("path") or "task/shot-spec.json"),
                       "reason": str(i.get("reason") or ""),
                       "repair_class": "requires_author", "validator": "source_timeline"}
                      for i in report.get("issues") or []]
            return "BLOCKED", issues, {}
        outputs["task/execution-plan.json"] = _json_bytes(report["plan"])
        outputs["task/source-plan-lock.json"] = _json_bytes(report["lock"])
    return "READY", [], outputs


def _compute_galgame(root: Path) -> tuple[str, list[dict], dict]:
    import galgame_visual_plan as gvp
    doc, issues = gvp.derive_galgame_visual_plan(root)
    if issues:
        return "BLOCKED", [{"code": "E_GALGAME_VISUAL_PLAN", "path": "task/galgame/visual-plan.json",
                            "reason": i, "repair_class": "requires_author",
                            "validator": "galgame_visual_plan"} for i in issues], {}
    return "READY", [], {"task/galgame/visual-plan.json": _json_bytes(doc)}


def _compute_drama(root: Path, *, plan_path=None, project_file=None,
                   include_prompts=False, note=lambda message: None) -> tuple[str, list[dict], dict]:
    import build_drama_job_context as bdjc
    plan_path = plan_path or root / "task/drama/drama-plan.json"
    try:
        batch = bdjc.prepare_contexts(plan_path, project_file)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        return "BLOCKED", [{"code": "E_NO_JOBS" if str(exc) == "plan has no jobs" else "E_JOB_CONTEXT_FAILED",
                            "path": "task/drama/drama-plan.json", "reason": str(exc),
                            "repair_class": "requires_author", "validator": "build_drama_job_context"}], {}
    outputs: dict = {}
    issues: list[dict] = []
    for jid in batch["jobs"]:
        rel = f"task/generation/contexts/{jid}.json"
        try:
            context = bdjc.project_job(batch, jid, note=note)
            outputs[rel] = _json_bytes(context)
        except Exception as exc:
            issues.append({"code": "E_JOB_CONTEXT_FAILED", "path": rel,
                           "reason": f"{jid}: {exc}", "repair_class": "requires_author",
                           "validator": "build_drama_job_context"})
    if include_prompts and not issues:
        import drama_binding
        try:
            changes, summary = drama_binding.prompt_changes(root, batch["plan"], batch["pictures"])
            outputs.update(changes)
            outputs["_fact"] = summary
        except (OSError, ValueError, KeyError, TypeError) as exc:
            issues.append({"code": "E_PROMPT_COMPILE", "path": "prompts", "reason": str(exc),
                           "repair_class": "requires_author", "validator": "drama_binding"})
    if issues:
        return "BLOCKED", issues, {}
    return "READY", [], outputs


VALIDATORS = {"dance": _validate_dance, "motion_transfer": _validate_transfer,
              "drama": _validate_drama, "galgame": _validate_galgame}
COMPUTERS = {"dance": _compute_dance, "motion_transfer": _compute_transfer,
             "drama": _compute_drama, "galgame": _compute_galgame}


def _atomic_commit(root: Path, outputs: dict[str, bytes]) -> tuple[list[dict], str | None]:
    """Write every temp file first, then replace; roll back earlier files on failure."""
    root = Path(root)
    staged: list[tuple[Path, Path, bytes | None]] = []
    try:
        for rel, data in outputs.items():
            target = root / rel
            if not target.resolve().is_relative_to(root.resolve()) or target.resolve() != root.resolve() / rel:
                raise ValueError(f"拒绝重定向的编译输出：{rel}")
            target.parent.mkdir(parents=True, exist_ok=True)
            previous = target.read_bytes() if target.is_file() else None
            if previous == data:
                staged.append((target, target, previous))
                continue
            fd, tmp_name = tempfile.mkstemp(prefix=".compile-", suffix=".tmp", dir=str(target.parent))
            staged.append((Path(tmp_name), target, previous))
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
        replaced: list[tuple[Path, bytes | None]] = []
        result = []
        try:
            for tmp, target, previous in staged:
                if tmp == target:
                    result.append({"path": target.relative_to(root).as_posix(), "changed": False,
                                   "sha256": _sha_bytes(target.read_bytes())})
                    continue
                os.replace(tmp, target)
                replaced.append((target, previous))
                result.append({"path": target.relative_to(root).as_posix(), "changed": True,
                               "sha256": _sha_bytes(outputs[target.relative_to(root).as_posix()])})
        except OSError as exc:
            failures = []
            for target, previous in reversed(replaced):
                try:
                    if previous is None:
                        target.unlink(missing_ok=True)
                    else:
                        target.write_bytes(previous)
                except OSError as restore_error:
                    failures.append(f"{target}: {restore_error}")
            if failures:
                raise RuntimeError(f"commit failed: {exc}; incomplete rollback: {failures}") from exc
            raise RuntimeError(f"commit failed and rolled back: {exc}") from exc
        return result, None
    finally:
        for tmp, _target, _previous in staged:
            if tmp != _target:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass


def compile_target(root: Path, route: str, target: str | None = None, *, write: bool = True,
                   include_prompts: bool = False, prepare_only: bool = False) -> dict:
    """Snapshot → validate → compute → re-check inputs → atomic commit."""
    root = Path(root).resolve()
    if route not in VALIDATORS:
        raise ValueError("unknown compile route: " + str(route))
    target = target or TARGET_BY_ROUTE[route]
    expected = TARGET_BY_ROUTE[route]
    if target != expected:
        raise ValueError(f"route {route} compiles target {expected}, got {target}")
    status, issues, inputs = VALIDATORS[route](root)
    base = {"route": route, "target": target, "inputs": [p.relative_to(root).as_posix()
                                                          for p in inputs if p.is_file()]}
    if status != "READY":
        return {**base, "status": status, "outputs": [], "issues": issues,
                "written": False}
    def snapshot():
        paths = inputs
        if include_prompts and route == "drama":
            extra = list((root / "prompts").glob("job*.md"))
            try:
                plan_doc = json.loads((root / "task/drama/drama-plan.json").read_text(encoding="utf-8-sig"))
                for scene in plan_doc.get("scenes") or []:
                    for job in (scene.get("jobs") or []) if isinstance(scene, dict) else []:
                        rel = (job.get("prompt_path") or job.get("prompt_file")) if isinstance(job, dict) else None
                        if rel and not Path(str(rel)).is_absolute():
                            extra.append(root / str(rel))
            except (OSError, ValueError, AttributeError):
                pass
            paths = [*inputs, *extra]
        return _snapshot(paths)

    before = snapshot()
    options = {"include_prompts": True} if route == "drama" and include_prompts else {}
    if route == "dance" and write:
        options["materialize"] = True
    if route == "motion_transfer" and prepare_only:
        options["prepare_only"] = True
    compute_state, compute_issues, raw = COMPUTERS[route](root, **options)
    if compute_state != "READY":
        return {**base, "status": compute_state, "outputs": [], "issues": compute_issues,
                "written": False}
    fact = raw.pop("_fact", None)
    after = snapshot()
    if before != after:
        return {**base, "status": "CONFLICT", "outputs": [], "written": False,
                "issues": [{"code": "E_INPUT_CHANGED_DURING_COMPILE",
                            "path": base["inputs"][0] if base["inputs"] else ".",
                            "reason": "authoritative inputs changed while compiling; rerun",
                            "repair_class": "deterministic_recompile",
                            "validator": "artifact_compiler"}],
                "input_hashes": after}
    if not write:
        outputs = [{"path": rel, "changed": (not (root / rel).is_file())
                    or (root / rel).read_bytes() != data,
                    "sha256": _sha_bytes(data)} for rel, data in raw.items()]
        return {**base, "status": "DRY_RUN", "outputs": outputs, "issues": [], "written": False,
                "generated_from": fact, "input_hashes": after}
    try:
        outputs, error = _atomic_commit(root, raw)
    except (OSError, ValueError, RuntimeError) as exc:
        return {**base, "status": "FAILED", "outputs": [], "written": False,
                "issues": [{"code": "E_COMPILE_COMMIT_FAILED", "path": "task",
                            "reason": str(exc), "repair_class": "deterministic_recompile",
                            "validator": "artifact_compiler"}],
                "input_hashes": after}
    changed = any(row["changed"] for row in outputs)
    return {**base, "status": "COMPILED" if changed else "UNCHANGED",
            "outputs": outputs, "issues": [], "written": True,
            "generated_from": fact, "input_hashes": after,
            "note": ("已按设计编译 Job 上下文与派生提示词执行副本（源 prompts/ 文件不被修改）。" if include_prompts and route == "drama"
                     else "只编译派生工程字段；创作母稿未被修改。重复执行同输入结果一致。")}

# Author inputs are addressed only by contract id. Never accept paths or executable edits.
_DESIGN_SCHEMAS = {"creative_context": "schemas/creative-context-v2.schema.json",
                   "music_analysis": "schemas/music-analysis.schema.json",
                   "reference_map": "schemas/reference-map.schema.json"}


def _guarded_fields(doc, prefix=()):
    """Preserve existing user decisions and reject new formal approvals in edits."""
    if isinstance(doc, list):
        for i, item in enumerate(doc):
            yield from _guarded_fields(item, prefix + (i,))
    elif isinstance(doc, dict):
        if doc.get("locked") is True or doc.get("user_locked") is True:
            yield prefix, doc
        for key, item in doc.items():
            if key == "identity_source" and item == "user_confirmed":
                yield prefix + (key,), item
            elif key in {"user_requirements", "authorization", "approval", "approved", "user_confirmed",
                       "permission", "engine_lock", "locked", "locked_fields", "receipt", "review_status",
                       "user_locked", "participation", "computed", "delivery_scope"}:
                yield prefix + (key,), item
            else:
                yield from _guarded_fields(item, prefix + (key,))


def _select_field(doc, selector, field):
    target = doc
    if selector:
        if not isinstance(selector, dict) or len(selector) != 1:
            raise ValueError("one selector required")
        key, ident = next(iter(selector.items()))
        collection = {"shot_id": "shots", "segment_id": "segments", "motion_id": "motions",
                      "scene_id": "scenes", "line_id": "dialogue_lines", "node_id": "nodes",
                      "asset_id": "assets"}.get(key)
        if not collection or not isinstance(ident, str) or not ident:
            raise ValueError("unknown or empty selector")
        def matches(node):
            if isinstance(node, list):
                for item in node:
                    yield from matches(item)
            if isinstance(node, dict):
                for name, value in node.items():
                    if name == collection and isinstance(value, list):
                        for item in value:
                            if isinstance(item, dict) and item.get("id", item.get(key)) == ident:
                                yield item
                    yield from matches(value)
        found = list(matches(doc))
        if len(found) != 1:
            raise ValueError(f"{key}={ident} matched {len(found)} objects")
        target = found[0]
    if not isinstance(field, str) or not field or any(not part.isidentifier() for part in field.split(".")):
        raise ValueError("field must be a dotted member name")
    *parts, key = field.split(".")
    for part in parts:
        target = target[part]
    if not isinstance(target, dict) or key not in target:
        raise ValueError("set requires existing field: " + field)
    return target, key


class DesignValidationError(ValueError):
    def __init__(self, issues):
        self.issues = issues
        super().__init__(f"{len(issues)} design errors: {issues[0]}")


def _normalize_design(aid, doc):
    repairs = 0
    if aid == "dance_composition":
        for segment in doc.get("segments", []):
            for motion in segment.get("motions", []):
                if motion.get("origin") == "original" and "source" not in motion:
                    motion["source"] = None
                    repairs += 1
    if aid == "drama_plan" and doc.get("schema_version") == "drama-director-plan/v2":
        from h3_rules.drama import voice_description_hash
        def fill(row, name, value):
            nonlocal repairs
            if row.get(name) is None:
                row[name] = value
                repairs += 1
        if doc.get("source_refs") is None:
            doc["source_refs"] = []
            repairs += 1
        for line in doc.get("dialogue_lines") or []:
            if not isinstance(line, dict):
                continue
            # Optional absent values are omitted; explicit null only causes schema noise.
            for key in list(line):
                if key not in ("line_id", "character_id", "text") and line[key] is None:
                    del line[key]
                    repairs += 1
        for profile in doc.get("voice_profiles") or []:
            if isinstance(profile, dict) and isinstance(profile.get("voice_description"), str):
                fill(profile, "description_hash", voice_description_hash(profile["voice_description"]))
        for scene in doc.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            shots = scene.get("shots") or []
            for job in scene.get("jobs") or []:
                if not isinstance(job, dict):
                    continue
                span = job.get("scene_time_range")
                if not isinstance(span, list) or len(span) != 2 or not all(type(v) in (float, int) for v in span):
                    continue
                start, end = span
                if start >= end:
                    continue
                fill(job, "duration_seconds", round(end-start, 6))
                if shots and all(isinstance(s, dict) and s.get("shot_id")
                                 and all(type(s.get(k)) in (int, float) for k in ("scene_start", "scene_end"))
                                 for s in shots):
                    fill(job, "shot_refs", [s["shot_id"] for s in shots if
                         s["scene_start"] < end - 1e-6 and s["scene_end"] > start + 1e-6])
    if aid in ("art_direction", "drama_plan"):
        rhythm = (doc.get("director_intent") or {}).get("rhythm") or {}
        pauses = rhythm.get("intentional_pauses")
        if isinstance(pauses, list) and pauses and all(isinstance(x, str) for x in pauses):
            rhythm["intentional_pauses"] = "\n".join(pauses)
            repairs += 1
    return repairs


def _bind_asset(root, mapping, op):
    import asset_resolver
    if set(op) != {"op", "target", "asset_id", "role"}:
        raise ValueError("bind_asset requires target, asset_id and role")
    asset, target, role = op["asset_id"], op["target"], op["role"]
    if not all(isinstance(x, str) and x for x in (asset, target, role)):
        raise ValueError("invalid binding")
    rows = [row for row in mapping.get("assets", []) if row.get("asset_id") == asset]
    segment = mapping.get("per_segment", {}).get(target)
    if len(rows) != 1 or not isinstance(segment, dict):
        raise ValueError("binding needs one declared asset and an explicit segment")
    row = rows[0]
    if role not in [row.get("role"), *(row.get("roles") or [])]:
        raise ValueError("binding conflicts with declared role")
    scope = row.get("effective_scope") or [row.get("scope")]
    if not isinstance(scope, list) or target not in scope:
        raise ValueError("bind_asset requires explicit segment authority; resolve scope first")
    registry = asset_resolver.load_registry(root)
    registered = registry.resolve_id(asset)
    if not registered or not registered.get("exists") or registry.issues:
        raise ValueError("asset registration missing, ambiguous or stale")
    if asset_resolver.path_key(registered["path"]) != asset_resolver.path_key(row["source"]):
        raise ValueError("reference source differs from registry")
    if row["label"] in segment.get("remove", []):
        raise ValueError("binding would override explicit removal")
    additions = segment.setdefault("add", [])
    if row["label"] not in additions:
        additions.append(row["label"])


def _bind_music_analysis(root, doc, old, snapshot):
    """Attach a cut fingerprint to an author submission, never migrate old analysis on advance."""
    full = doc.get("full_analysis")
    if (doc.get("analysis_scope") != "full" or doc.get("analysis_status") not in ("complete", "partial")
            or not isinstance(full, dict)):
        return 0
    path = _cuts_source(root)
    if not path:
        if doc["analysis_status"] == "complete":
            raise ValueError("music_analysis: 先按实测母带产生 task/cuts_manifest.json")
        return 0
    canonical = root / "task/cuts_manifest.json"
    if path.resolve() != path:
        raise ValueError("redirected cuts manifest")
    if path != canonical:
        snapshot[canonical] = None
    snapshot[path] = path.read_bytes()
    digest = _sha_bytes(snapshot[path])
    previous = (old or {}).get("full_analysis") or {}
    if ("cuts_manifest_sha256" in full and full["cuts_manifest_sha256"] != digest) or (
            previous.get("cuts_manifest_sha256") not in (None, digest)
            and all(full.get(k) == previous.get(k) for k in ("section_readings", "phrase_readings"))):
        raise ValueError("music_analysis: 切片已变，复核乐段与乐句时位后重新提交，不能仅刷新指纹")
    count = len(full)
    if full.get("cuts_manifest_path", "task/cuts_manifest.json") not in (
            "task/cuts_manifest.json", path.relative_to(root).as_posix()):
        raise ValueError("music_analysis: cuts_manifest_path 与当前切片不一致")
    full["cuts_manifest_path"] = canonical.relative_to(root).as_posix()
    full.setdefault("cuts_manifest_sha256", digest)
    return len(full) - count


def apply_design(root, route, request, *, write=False, normalize=False):
    """Validate one design transaction before replacing any source. No gate or review is signed."""
    import copy
    import check_deliverables as cd
    import contract_service as cs
    from creative_context_resolver import resolve_context
    root = Path(root).resolve(strict=True)
    contract = cs.load_contract()["routes"][route]
    entries = contract["artifact_contract"]
    def _authorable(key):
        entry = entries.get(key)
        if not key or not entry or not entry.get("path", "").endswith(".json"):
            return False
        if not (entry.get("schema") or key in _DESIGN_SCHEMAS):
            return False
        if entry.get("type") == "ai_authored":
            return key in set(contract["design"]) | set(_DESIGN_SCHEMAS)
        # Legacy files stay editable only where they already exist (migration/compat);
        # new projects cannot create them through the design transaction.
        return entry.get("type") == "legacy" and (root / entry["path"]).is_file()
    allowed = {key for key in set(contract["design"]) | set(_DESIGN_SCHEMAS) | set(entries)
               if _authorable(key)}
    if not isinstance(request, dict) or set(request) - {"artifacts", "operations", "expected_sha256"}:
        raise ValueError("expected artifacts, operations or expected_sha256")
    docs = copy.deepcopy(request.get("artifacts", {}))
    ops = request.get("operations", [])
    expected = request.get("expected_sha256", {})
    if not isinstance(docs, dict) or not isinstance(ops, list) or not isinstance(expected, dict):
        raise ValueError("invalid design request")
    originals, snapshot, outputs, repaired = {}, {}, {}, {}
    for source in (root / "project.manifest.json", root / "assets/manifest.json"):
        snapshot[source] = source.read_bytes() if source.exists() else None
    for aid in sorted(allowed):
        rel = entries[aid]["path"]
        path = root / rel
        if path.resolve() != path or not path.is_relative_to(root):
            raise ValueError("redirected design source: " + rel)
        snapshot[path] = path.read_bytes() if path.exists() else None
        if aid in expected and (not snapshot[path] or _sha_bytes(snapshot[path]) != expected[aid]):
            raise ValueError("stale design revision: " + aid)
        if snapshot[path] is not None:
            originals[aid] = json.loads(snapshot[path].decode("utf-8-sig"))
            if normalize and aid not in docs and aid in ("dance_composition", "art_direction", "drama_plan", "creative_context"):
                candidate = copy.deepcopy(originals[aid])
                if aid == "creative_context" or _normalize_design(aid, copy.deepcopy(candidate)):
                    docs[aid] = candidate
    if (set(docs) | set(expected)) - allowed:
        raise ValueError("undeclared or non-authorable artifact")
    annotations = None
    for op in ops:
        if route == "dance" and isinstance(op, dict) and op.get("op") == "annotate_reference":
            import dance_reference_analysis as dra
            if annotations is None:
                analysis_path = root / "task/reference-analysis.json"
                if analysis_path.resolve() != analysis_path or not analysis_path.is_file():
                    raise ValueError("需先在工程内提取 task/reference-analysis.json")
                snapshot[analysis_path] = analysis_path.read_bytes()
                analysis_before = json.loads(snapshot[analysis_path].decode("utf-8-sig"))
                annotations = copy.deepcopy(analysis_before)
            dra.annotate(annotations, op)
            continue
        if isinstance(op, dict) and op.get("op") == "bind_asset" and "reference_map" in allowed:
            if "reference_map" not in docs:
                docs["reference_map"] = copy.deepcopy(originals["reference_map"])
            _bind_asset(root, docs["reference_map"], op)
            continue
        if not isinstance(op, dict) or op.get("op") != "set" or set(op) - {"op", "target", "selector", "field", "value"}:
            raise ValueError("only structured set operations are accepted")
        aid = op["target"]
        if aid not in allowed or aid not in docs and aid not in originals:
            raise ValueError("unknown design target: " + str(aid))
        if aid not in docs:
            docs[aid] = copy.deepcopy(originals[aid])
        parent, key = _select_field(docs[aid], op.get("selector"), op["field"])
        parent[key] = op["value"]
    if annotations is not None and annotations != analysis_before:
        json.dumps(annotations, allow_nan=False)
        outputs["task/reference-analysis.json"] = _json_bytes(annotations)
    failures = []
    with tempfile.TemporaryDirectory() as td:
        for aid, doc in docs.items():
            json.dumps(doc, allow_nan=False)
            old = originals.get(aid)
            if not isinstance(doc, dict):
                raise ValueError("expected object: " + aid)
            if aid == "creative_context":
                if doc.get("task", {}).get("route") not in (None, route):
                    raise ValueError("creative context route conflicts with project")
                if doc.get("schema_version") != "creative-context/v2":
                    if old == doc:
                        continue
                    raise ValueError("legacy context: use existing project migration")
                if "computed" in doc and doc["computed"] != (old or {}).get("computed"):
                    raise ValueError("computed is resolver-owned")
                if old and "computed" in old:
                    doc["computed"] = old["computed"]
            if old is None and any(path[-1:] in (("user_confirmed",), ("identity_source",), ("approval",), ("approved",), ("receipt",))
                                   and value for path, value in _guarded_fields(doc)):
                raise ValueError("new approval requires the authorized review path")
            n = _normalize_design(aid, doc)
            if route == "dance" and aid == "music_analysis":
                n += _bind_music_analysis(root, doc, old, snapshot)
            if old is not None and dict(_guarded_fields(old)) != dict(_guarded_fields(doc)):
                raise ValueError("locked decision or computed evidence changed: " + aid)
            if n:
                repaired[aid] = n
            entry = entries[aid]
            path = Path(td) / (aid + ".json")
            path.write_bytes(_json_bytes(doc))
            if aid == "creative_context":
                result = resolve_context(root, path, stage="design", write=False)
                if not result["ok"] or result["lock"]["state"] != "LOCKED":
                    raise ValueError("context requires decision: " + str(result["errors"])[:500])
                doc = result["context"]
                prior = (old or {}).get("computed", {}).get("lock", {})
                if prior.get("state") == "LOCKED" and prior.get("input_fingerprint") == result["fingerprint"]:
                    doc["computed"]["lock"] = prior
                previous = (old or {}).get("computed", {}).get("source_integrity", [])
                latest = doc["computed"].get("source_integrity", [])
                for before, after in zip(previous, latest):
                    a, b = before.get("verification", {}), after.get("verification", {})
                    if a.get("checked_at") and {**after, "verification": {**b, "checked_at": a["checked_at"]}} == before:
                        b["checked_at"] = a["checked_at"]
                path.write_bytes(_json_bytes(doc))
            state, errors = cd.schema_check(path, entry.get("schema") or _DESIGN_SCHEMAS[aid])
            if state != "VALID":
                failures.extend(dict(artifact_id=aid, file=entry["path"], state=state, **e)
                                for e in errors or [{"message": "validation unavailable"}])
                continue
            if doc != old:
                outputs[entry["path"]] = _json_bytes(doc)
    if failures:
        raise DesignValidationError(failures)
    if any(path.resolve() != path or (path.read_bytes() if path.exists() else None) != data
           for path, data in snapshot.items()):
        raise ValueError("design changed during validation")
    if write and outputs:
        _atomic_commit(root, outputs)
    return {"changed": list(outputs), "normalized": repaired, "applied": bool(write and outputs),
            "recheck_from": "design" if outputs else None}
