# -*- coding: utf-8 -*-
"""Local, read-only checks for one artifact, one prompt file, or changed artifacts.

Rules are reused from the existing checkers (``contract_service`` →
``check_deliverables.schema_check`` / ``check_composition.py`` /
``h3_rules.prompt_contract``).  Local results never write
``task/gate-status.json`` and never sign a stage-level PASS.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

import contract_service as cs


def _sha(path: Path) -> str:
    # gate_status._sha_file fingerprints exact bytes, including Windows newlines.
    import gate_status
    digest = gate_status._sha_file(path)
    if digest is None:
        raise OSError(f"could not fingerprint {path}")
    return digest


def _baseline(root: Path) -> tuple[dict[str, str], str]:
    """Artifact hashes recorded by the last gate-status run (any version)."""
    path = root / "task" / "gate-status.json"
    if not path.is_file():
        return {}, "MISSING"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, "UNREADABLE"
    out: dict[str, str] = {}
    if isinstance(doc, dict) and doc.get("schema_version") == "gate-status/v3":
        for row in (doc.get("contract") or {}).get("evidence") or []:
            if isinstance(row, dict) and row.get("path"):
                out[str(row["path"])] = str(row.get("artifact_sha256") or "")
        return out, "gate-status/v3"
    if isinstance(doc, dict) and isinstance(doc.get("contract"), dict):
        for row in doc["contract"].get("checks") or []:
            if isinstance(row, dict) and row.get("check_id"):
                out[str(row["check_id"])] = ""
        return out, "gate-status-legacy"
    return out, "UNKNOWN"


def _expand(root: Path, spec: str) -> list[Path]:
    if not spec:
        return []
    if "*" in spec:
        return sorted(p for p in root.glob(spec) if p.is_file())
    if "<JOB>" in spec:
        folder = root / spec.split("<JOB>")[0].rstrip("/\\")
        return sorted(folder.glob("*.json")) if folder.is_dir() else []
    p = root / spec
    if p.is_file():
        return [p]
    if p.is_dir():
        return sorted(x for x in p.rglob("*") if x.is_file())
    return []


def check_artifact(root: Path, route: str, artifact_id: str) -> dict:
    return cs.validate_artifact(root, route, artifact_id)


def check_file(root: Path, route: str, file_arg: str) -> dict:
    root = Path(root).resolve()
    target = Path(file_arg)
    if not target.is_absolute():
        target = (root / file_arg)
    target = target.resolve()
    if not target.is_file():
        return {"scope": "file", "file": file_arg, "state": "MISSING",
                "issues": [{"code": "E_FILE_MISSING", "path": file_arg,
                            "reason": "file does not exist",
                            "repair_class": "requires_author", "validator": "local_check"}],
                "full_gate": False}
    return cs.validate_prompt_file(root, route, target)


def check_changed(root: Path, route: str, *, stage: str | None = None,
                  parallel: bool = False) -> dict:
    """Check only artifacts whose current hash differs from the last gate baseline.

    Without a baseline every present artifact in the delivery scope is treated
    as changed (nothing is silently skipped), and the result says so.
    File checks are independent; ``parallel`` optionally schedules them together.
    """
    root = Path(root).resolve()
    contract = cs.load_contract()
    entries = contract["routes"][route].get("artifact_contract", {})
    evidence, baseline_kind = _baseline(root)
    scope = cs.detect_scope(root, default="prompts")
    changed: list[dict] = []
    tasks: list[tuple[str, callable]] = []
    meta: dict[str, dict] = {}
    checked_paths: set[str] = set()
    for aid, entry in entries.items():
        spec = entry.get("path") or ""
        files = _expand(root, spec)
        if not files:
            continue
        for f in files:
            rel = f.relative_to(root).as_posix()
            if rel in checked_paths or rel == "task/gate-status.json":
                continue  # the gate baseline cannot be its own changed artifact
            checked_paths.add(rel)
            digest = _sha(f)
            recorded = evidence.get(rel)
            is_changed = baseline_kind == "MISSING" or recorded != digest
            if not is_changed and baseline_kind == "gate-status-legacy":
                is_changed = True  # legacy rows have no hashes; verify conservatively
            if not is_changed:
                continue
            changed.append({"artifact_id": aid, "path": rel, "sha256": digest,
                            "baseline": recorded})
            if aid == "prompts" and f.suffix == ".md":
                tasks.append((rel, (lambda p=f, a=aid: {**cs.validate_prompt_file(root, route, p),
                                                        "artifact_id": a})))
            elif entry.get("schema") and f.suffix == ".json":
                tasks.append((rel, (lambda a=aid, p=f: {**cs.validate_artifact(root, route, a, path=p),
                                                   "artifact_id": a})))
            elif entry.get("schema") is None and f.suffix == ".json":
                meta[rel] = {"artifact_id": aid, "path": rel, "state": "PRESENT",
                             "issues": [], "full_gate": False,
                             "note": "no local schema/cross-reference validator for this artifact"}
    for rel, digest in evidence.items():
        if not digest or rel in checked_paths or rel == "task/gate-status.json":
            continue
        item = (root / rel).resolve()
        if item.is_relative_to(root) and not item.is_file():
            changed.append({"path": rel, "sha256": None, "baseline": digest})
            meta[rel] = {"path": rel, "state": "MISSING", "full_gate": False,
                         "issues": [{"code": "E_ARTIFACT_MISSING", "path": rel,
                                     "reason": "previously checked file removed; verify current scope"}]}
    results: list[dict] = []
    if tasks:
        import scheduler
        outcome = scheduler.run(tasks, parallel=parallel)
        for name, _fn in tasks:
            row = outcome[name]
            if row["ok"]:
                results.append(row["value"])
            else:
                results.append({"path": name, "state": "NOT_RUN", "full_gate": False,
                                "issues": [{"code": "E_LOCAL_CHECK_ERROR", "path": name,
                                            "reason": str(row["error"]),
                                            "repair_class": "requires_dependency",
                                            "validator": "local_check"}]})
    results.extend(meta.values())
    issues = [issue for row in results for issue in row.get("issues", [])]
    state = "PASS" if results and not issues else ("BLOCKED" if issues else "NO_CHANGES")
    if any(row.get("state") == "NOT_RUN" for row in results):
        state = "NOT_RUN"
    return {"scope": "changed", "route": route, "stage": stage,
            "baseline": baseline_kind, "declared_scope": scope,
            "parallel": bool(parallel),
            "changed": changed, "results": results,
            "state": state, "issues": issues, "full_gate": False,
            "note": "局部增量检查不写 gate-status.json，不签发全局 PASS；最终必须运行完整 check。"}