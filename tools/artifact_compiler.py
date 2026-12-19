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
    return _sha_bytes(path.read_bytes().replace(b"\r\n", b"\n"))


def _snapshot(paths: list[Path]) -> dict[str, str]:
    return {str(p): _sha_file(p) for p in paths if p.is_file()}


def _json_bytes(doc: dict) -> bytes:
    return (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _schema_state(root: Path, rel: str, schema_rel: str | None) -> tuple[str, list[dict]]:
    if not schema_rel:
        return "PRESENT", []
    import check_deliverables as cd
    return cd.schema_check(Path(root) / rel, schema_rel)


def _validate_dance(root: Path) -> tuple[str, list[dict], list[Path]]:
    issues: list[dict] = []
    inputs = [root / "task/storyboard.json", root / "task/dance-composition.json"]
    for path, schema in ((inputs[0], "dance-quality-system/schemas/storyboard.schema.json"),
                         (inputs[1], "dance-quality-system/schemas/dance-composition.schema.json")):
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
    if issues:
        return "BLOCKED", issues, inputs
    try:
        sb = json.loads(inputs[0].read_text(encoding="utf-8"))
        comp = json.loads(inputs[1].read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return "BLOCKED", [{"code": "E_ARTIFACT_UNREADABLE", "path": "task/storyboard.json",
                            "reason": str(exc), "repair_class": "requires_author",
                            "validator": "artifact_compiler"}], inputs
    import timeunits
    for kind, doc in (("storyboard", sb), ("dance-composition", comp)):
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
    extra = [root / "task/cuts_manifest.json"]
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
    return ("BLOCKED" if issues else "READY"), issues, [
        path, root / "task/creative_context.json", root / "task/reference-map.json"]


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
    return "READY", [], [path, root / "task/creative_context.json",
                         root / "task/common/reference-registry.json"]


def _validate_galgame(root: Path) -> tuple[str, list[dict], list[Path]]:
    issues = []
    inputs = [root / "task/galgame/story-master.json", root / "galgame.json"]
    for path in inputs:
        if not path.is_file():
            issues.append({"code": "E_ARTIFACT_MISSING",
                           "path": path.relative_to(root).as_posix(),
                           "reason": "missing authoritative source",
                           "repair_class": "requires_author", "validator": "artifact_compiler"})
    if issues:
        return "BLOCKED", issues, inputs
    state, errs = _schema_state(root, "task/galgame/story-master.json",
                                "schemas/galgame-story-master-v1.schema.json")
    if state == "UNAVAILABLE":
        return "NOT_RUN", [{"code": "E_SCHEMA_UNAVAILABLE", "path": "task/galgame/story-master.json",
                            "reason": errs[0]["message"] if errs else "schema unavailable",
                            "repair_class": "requires_dependency", "validator": "schema_check"}], inputs
    if state == "INVALID":
        issues = [{"code": "E_SCHEMA_INVALID", "path": "task/galgame/story-master.json",
                   "location": {"json_path": e["path"]}, "reason": e["message"],
                   "repair_class": "requires_author", "validator": "schema_check"} for e in errs]
    return ("BLOCKED" if issues else "READY"), issues, inputs


def _compute_dance(root: Path) -> tuple[str, list[dict], dict]:
    import gen_build_config as gbc
    doc, fact = gbc.derive_dance_segments(root, root / "task/storyboard.json")
    return "READY", [], {"task/segment-plan.json": _json_bytes(doc), "_fact": fact}


def _compute_transfer(root: Path) -> tuple[str, list[dict], dict]:
    import gen_build_config as gbc
    doc, fact = gbc.derive_transfer_segments(root, root / "master/transfer-plan.json")
    return "READY", [], {"task/segment-plan.json": _json_bytes(doc), "_fact": fact}


def _compute_galgame(root: Path) -> tuple[str, list[dict], dict]:
    import galgame_visual_plan as gvp
    doc, issues = gvp.derive_galgame_visual_plan(root)
    if issues:
        return "BLOCKED", [{"code": "E_GALGAME_VISUAL_PLAN", "path": "task/galgame/visual-plan.json",
                            "reason": i, "repair_class": "requires_author",
                            "validator": "galgame_visual_plan"} for i in issues], {}
    return "READY", [], {"task/galgame/visual-plan.json": _json_bytes(doc)}


def _compute_drama(root: Path) -> tuple[str, list[dict], dict]:
    import build_drama_job_context as bdjc
    plan_path = root / "task/drama/drama-plan.json"
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return "BLOCKED", [{"code": "E_ARTIFACT_UNREADABLE", "path": "task/drama/drama-plan.json",
                            "reason": str(exc), "repair_class": "requires_author",
                            "validator": "artifact_compiler"}], {}
    job_ids = [str(j.get("job_id")) for sc in plan.get("scenes") or []
               for j in sc.get("jobs") or [] if isinstance(j, dict) and j.get("job_id")]
    if not job_ids:
        return "BLOCKED", [{"code": "E_NO_JOBS", "path": "task/drama/drama-plan.json",
                            "reason": "drama-plan has no jobs",
                            "repair_class": "requires_author", "validator": "artifact_compiler"}], {}
    outputs: dict = {}
    issues: list[dict] = []
    import contextlib
    import io
    with tempfile.TemporaryDirectory(prefix="h3av-compile-") as tmp:
        for jid in job_ids:
            out = Path(tmp) / f"{jid}.json"
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    code = bdjc.main([str(plan_path), "--job", jid, "--out", str(out)])
            except SystemExit as exc:
                code = int(exc.code or 0)
            except Exception as exc:  # compiler errors become structured issues
                issues.append({"code": "E_JOB_CONTEXT_FAILED", "path": f"task/generation/contexts/{jid}.json",
                               "reason": f"{jid}: {exc}", "repair_class": "requires_author",
                               "validator": "build_drama_job_context"})
                continue
            if code != 0 or not out.is_file():
                issues.append({"code": "E_JOB_CONTEXT_FAILED",
                               "path": f"task/generation/contexts/{jid}.json",
                               "reason": f"{jid}: compiler returned {code}",
                               "repair_class": "requires_author",
                               "validator": "build_drama_job_context"})
                continue
            outputs[f"task/generation/contexts/{jid}.json"] = out.read_bytes()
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
            target.parent.mkdir(parents=True, exist_ok=True)
            previous = target.read_bytes() if target.is_file() else None
            if previous == data:
                staged.append((target, target, previous))
                continue
            fd, tmp_name = tempfile.mkstemp(prefix=".compile-", suffix=".tmp", dir=str(target.parent))
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            staged.append((Path(tmp_name), target, previous))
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
            for target, previous in reversed(replaced):
                try:
                    if previous is None:
                        target.unlink(missing_ok=True)
                    else:
                        target.write_bytes(previous)
                except OSError:
                    pass
            raise RuntimeError(f"commit failed and rolled back: {exc}") from exc
        return result, None
    finally:
        for tmp, _target, _previous in staged:
            if tmp != _target:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass


def compile_target(root: Path, route: str, target: str | None = None, *, write: bool = True) -> dict:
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
    before = _snapshot(inputs)
    compute_state, compute_issues, raw = COMPUTERS[route](root)
    if compute_state != "READY":
        return {**base, "status": compute_state, "outputs": [], "issues": compute_issues,
                "written": False}
    fact = raw.pop("_fact", None)
    after = _snapshot(inputs)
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
    except (OSError, RuntimeError) as exc:
        return {**base, "status": "FAILED", "outputs": [], "written": False,
                "issues": [{"code": "E_COMPILE_COMMIT_FAILED", "path": "task",
                            "reason": str(exc), "repair_class": "deterministic_recompile",
                            "validator": "artifact_compiler"}],
                "input_hashes": after}
    changed = any(row["changed"] for row in outputs)
    return {**base, "status": "COMPILED" if changed else "UNCHANGED",
            "outputs": outputs, "issues": [], "written": True,
            "generated_from": fact, "input_hashes": after,
            "note": "只编译派生工程字段；创作母稿未被修改。重复执行同输入结果一致。"}