#!/usr/bin/env python3
"""Validator for the shared creative project state (Creative OS Core).

Checks the project index ``creative-project/v1`` plus every authority document
it references (user contract, source manifest, canon, reference registry):

  python tools/validate_project_state.py check <creative_project.json> [--json]

Error families:
  E_SCHEMA_*  structural/enum/type violations in the index or an authority doc
  E_ID_*      duplicate identifiers inside one document
  E_REF_*     registered path does not exist, or a cross-document id does not resolve
  E_HASH_*    declared sha256 does not match the file on disk
  E_AUTH_*    epistemic/authority violations (fact without evidence, etc.)
  E_TIME_*    invalid or inconsistent timestamps
  W_*         warnings (do not block)
  N_*         notes: facts for the reviewer, no verdict

Exit codes: 0 = pass, 1 = errors found, 2 = usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = "creative-project/v1"
DOMAINS = ["dance", "drama", "galgame", "game", "asset", "audio", "editing",
           "video_analysis", "motion_transfer"]
STATUSES = ["intake", "planning", "awaiting_approval", "approved", "executing",
            "reviewing", "completed", "blocked", "cancelled"]
CONTRACT_KINDS = ["hard", "quality_goal"]
EPISTEMIC = ["source_fact", "user_fact", "verified_observation", "safe_inference",
             "creative_proposal", "unknown"]
FACTUAL = {"source_fact", "user_fact", "verified_observation"}
AUTHORITY_LEVELS = ["authoritative", "reference_only", "inspiration_only",
                    "forbidden", "not_provided"]
AUTHORITY_DIMS = ["identity", "face", "hair", "costume", "body_proportion", "pose",
                  "action", "environment", "lighting", "color_palette", "props",
                  "camera", "composition", "style", "text_overlay"]
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?$")


class Report:
    def __init__(self) -> None:
        self.errors: list[dict] = []
        self.warnings: list[dict] = []
        self.notes: list[dict] = []

    def error(self, code: str, path: str, message: str) -> None:
        self.errors.append({"code": code, "path": path, "message": message})

    def warn(self, code: str, path: str, message: str) -> None:
        self.warnings.append({"code": code, "path": path, "message": message})

    def note(self, code: str, path: str, message: str) -> None:
        """A fact for the reviewer; not a defect and not a deduction."""
        self.notes.append({"code": code, "path": path, "message": message})


def load_json(path: Path, report: Report, where: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        report.error("E_REF_MISSING_FILE", where, f"file not found: {path}")
    except json.JSONDecodeError as exc:
        report.error("E_SCHEMA_JSON", where, f"{path}: invalid JSON ({exc})")
    return None


def check_iso(value, report: Report, where: str) -> datetime | None:
    if not isinstance(value, str) or not ISO.match(value):
        report.error("E_TIME_FORMAT", where, f"not an ISO-8601 datetime: {value!r}")
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        report.error("E_TIME_FORMAT", where, f"unparseable datetime: {value!r}")
        return None


def check_rel_path(value, report: Report, where: str, base: Path, must_be_dir=False) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not value.strip():
        report.error("E_SCHEMA_PATH", where, "path must be a non-empty string or null")
        return
    p = Path(value)
    if p.is_absolute() or ".." in p.parts:
        report.error("E_SCHEMA_PATH", where,
                     f"path must be relative to the project root, got {value!r}")
        return
    resolved = (base / p)
    if not resolved.exists():
        report.error("E_REF_MISSING_FILE", where, f"registered path does not exist: {value}")
    elif must_be_dir and not resolved.is_dir():
        report.error("E_REF_NOT_DIR", where, f"registered path is not a directory: {value}")
    elif not must_be_dir and resolved.is_dir():
        report.error("E_REF_NOT_FILE", where, f"registered path is a directory, not a file: {value}")


def check_source_manifest(data, report: Report, where: str, base: Path) -> dict:
    """Returns {source_id: path} for cross-document resolution."""
    ids: dict[str, str] = {}
    for i, src in enumerate(data.get("sources", [])):
        loc = f"{where}.sources[{i}]"
        sid = src.get("source_id")
        if sid in ids:
            report.error("E_ID_DUPLICATE", loc, f"duplicate source_id {sid!r}")
        ids[sid] = src.get("path")
        sha = src.get("sha256")
        if sha is not None and not re.fullmatch(r"[0-9a-f]{64}", sha):
            report.error("E_SCHEMA_HASH", loc, f"sha256 must be 64 lowercase hex chars, got {sha!r}")
        elif sha is not None and src.get("path"):
            f = base / src["path"]
            if f.is_file():
                actual = hashlib.sha256(f.read_bytes()).hexdigest()
                if actual != sha:
                    report.error("E_HASH_MISMATCH", loc,
                                 f"declared sha256 does not match file content: {src['path']}")
    return ids


def check_canon(data, report: Report, where: str, source_ids: dict) -> None:
    canon_ids: set[str] = set()
    entries = data.get("entries", [])
    for i, entry in enumerate(entries):
        loc = f"{where}.entries[{i}]"
        cid = entry.get("canon_id")
        if cid in canon_ids:
            report.error("E_ID_DUPLICATE", loc, f"duplicate canon_id {cid!r}")
        canon_ids.add(cid)
        status = entry.get("epistemic_status")
        if status not in EPISTEMIC:
            report.error("E_SCHEMA_ENUM", loc, f"unknown epistemic_status {status!r}")
        if status in FACTUAL and not entry.get("source_refs"):
            report.error("E_AUTH_FACT_WITHOUT_EVIDENCE", loc,
                         f"{status} claim requires source_refs (fact without evidence)")
        if status == "safe_inference" and entry.get("confidence") == "high" \
                and not entry.get("source_refs"):
            report.note("N_INFERENCE_UNBACKED", loc,
                        "high-confidence inference without any source ref; keep it flagged, not factual")
        for j, ref in enumerate(entry.get("source_refs", [])):
            sid = ref.get("source_id")
            if sid not in source_ids:
                report.error("E_REF_UNRESOLVED", f"{loc}.source_refs[{j}]",
                             f"canon cites unknown source_id {sid!r}")
    for i, entry in enumerate(entries):
        for sup in entry.get("supersedes", []):
            if sup not in canon_ids:
                report.error("E_REF_UNRESOLVED", f"{where}.entries[{i}].supersedes",
                             f"supersedes unknown canon_id {sup!r}")


def check_reference_registry(data, report: Report, where: str, source_ids: dict) -> None:
    seen: set[str] = set()
    for i, ref in enumerate(data.get("references", [])):
        loc = f"{where}.references[{i}]"
        rid = ref.get("reference_id")
        if rid in seen:
            report.error("E_ID_DUPLICATE", loc, f"duplicate reference_id {rid!r}")
        seen.add(rid)
        if ref.get("source_id") not in source_ids:
            report.error("E_REF_UNRESOLVED", loc,
                         f"reference cites unknown source_id {ref.get('source_id')!r}")
        auth = ref.get("authority")
        if not isinstance(auth, dict):
            report.error("E_SCHEMA_MISSING", f"{loc}.authority", "authority object required")
            continue
        for dim in AUTHORITY_DIMS:
            if dim not in auth:
                report.error("E_SCHEMA_MISSING", f"{loc}.authority.{dim}",
                             f"authority dimension {dim!r} must be declared explicitly")
            elif auth[dim] not in AUTHORITY_LEVELS:
                report.error("E_SCHEMA_ENUM", f"{loc}.authority.{dim}",
                             f"invalid authority level {auth[dim]!r}")


def check_user_contract(data, report: Report, where: str) -> None:
    for field, prefix in (("verbatim_requests", "VR"), ("constraints", "HC"),
                          ("quality_goals", "QG"), ("preferences", "P")):
        seen: set[str] = set()
        for i, item in enumerate(data.get(field, [])):
            loc = f"{where}.{field}[{i}]"
            iid = item.get("id")
            if iid in seen:
                report.error("E_ID_DUPLICATE", loc, f"duplicate id {iid!r} in {field}")
            seen.add(iid)
            if field == "constraints":
                kind = item.get("kind")
                if kind not in CONTRACT_KINDS:
                    report.error("E_SCHEMA_ENUM", loc, f"constraint kind must be hard|quality_goal, got {kind!r}")
                if kind == "hard" and not item.get("failure_condition"):
                    report.warn("W_HARD_NO_FAILURE_CONDITION", loc,
                                "hard constraint without a failure_condition is hard to verify")
    if not isinstance(data.get("contract_version"), int) or data.get("contract_version", 0) < 1:
        report.error("E_SCHEMA_VERSION", f"{where}.contract_version", "contract_version must be an integer >= 1")


def check_canon_agreement(base: Path, authority_rel, report: Report) -> None:
    """creative_project 的 authorities.canon 必须与 story-master 的 source.canon_ledger 指同一份文件。

    story-master 是 galgame 账本的定位权威；这里不替它做定位，只核两个索引有没有分叉。
    分叉意味着导演与评审各读一版事实，比任何缺文件都危险，所以直接阻断。
    """
    master = base / "task" / "galgame" / "story-master.json"
    if not master.is_file() or not isinstance(authority_rel, str) or not authority_rel.strip():
        return
    try:
        doc = json.loads(master.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return  # story-master 读不出由 validate_galgame_story_master 报
    ledger = ((doc.get("source") or {}).get("canon_ledger") if isinstance(doc, dict) else None)
    if not isinstance(ledger, str) or not ledger.strip():
        return
    try:
        a = (base / authority_rel).resolve()
        b = (base / ledger).resolve()
    except (OSError, ValueError):
        return
    if a != b:
        report.error("E_CANON_AUTHORITY_DIVERGES", "authorities.canon",
                     f"creative_project 登记 {authority_rel!r}，story-master 登记 {ledger!r}："
                     "两个索引指向不同账本，必须合成一份")


def check_index(data, report: Report, base: Path) -> None:
    if data.get("schema_version") != SCHEMA_VERSION:
        report.error("E_SCHEMA_VERSION", "schema_version",
                     f"expected {SCHEMA_VERSION!r}, got {data.get('schema_version')!r}")
    for field in ("project_id", "title", "task_type"):
        if not isinstance(data.get(field), str) or not data.get(field, "").strip():
            report.error("E_SCHEMA_REQUIRED", field, f"{field} must be a non-empty string")
    primary = data.get("primary_domain")
    if primary not in DOMAINS:
        report.error("E_SCHEMA_ENUM", "primary_domain", f"unknown domain {primary!r}")
    supporting = data.get("supporting_domains")
    if not isinstance(supporting, list):
        report.error("E_SCHEMA_TYPE", "supporting_domains", "must be an array")
        supporting = []
    if primary in supporting:
        report.error("E_SCHEMA_DOMAIN", "supporting_domains",
                     f"supporting_domains must not contain the primary_domain {primary!r}")
    if len(supporting) != len(set(supporting)):
        report.error("E_SCHEMA_DOMAIN", "supporting_domains", "supporting_domains contains duplicates")
    for d in supporting:
        if d not in DOMAINS:
            report.error("E_SCHEMA_ENUM", "supporting_domains", f"unknown domain {d!r}")
    if data.get("status") not in STATUSES:
        report.error("E_SCHEMA_ENUM", "status", f"unknown status {data.get('status')!r}")

    created = check_iso(data.get("created_at"), report, "created_at")
    updated = check_iso(data.get("updated_at"), report, "updated_at")
    if created and updated and updated < created:
        report.error("E_TIME_ORDER", "updated_at", "updated_at is earlier than created_at")

    authorities = data.get("authorities", {})
    source_ids: dict[str, str] = {}
    for name in ("user_contract", "source_manifest", "canon", "reference_registry", "asset_registry"):
        check_rel_path(authorities.get(name), report, f"authorities.{name}", base)
    artifacts = data.get("artifacts", {})
    check_rel_path(artifacts.get("decisions"), report, "artifacts.decisions", base)
    check_rel_path(artifacts.get("reviews_dir"), report, "artifacts.reviews_dir", base, must_be_dir=True)
    check_rel_path(artifacts.get("feedback_dir"), report, "artifacts.feedback_dir", base, must_be_dir=True)
    for domain, path in (data.get("domain_plans") or {}).items():
        if domain not in DOMAINS:
            report.error("E_SCHEMA_ENUM", f"domain_plans.{domain}", f"unknown domain {domain!r}")
        check_rel_path(path, report, f"domain_plans.{domain}", base)
    exec_refs = data.get("execution_refs", {})
    check_rel_path(exec_refs.get("video_project"), report, "execution_refs.video_project", base)
    check_rel_path(exec_refs.get("galgame_project"), report, "execution_refs.galgame_project", base)

    # Authority documents: validate the ones that exist.
    contract_rel = authorities.get("user_contract")
    if isinstance(contract_rel, str):
        doc = load_json(base / contract_rel, report, "authorities.user_contract")
        if isinstance(doc, dict):
            check_user_contract(doc, report, "authorities.user_contract")
    manifest_rel = authorities.get("source_manifest")
    if isinstance(manifest_rel, str):
        doc = load_json(base / manifest_rel, report, "authorities.source_manifest")
        if isinstance(doc, dict):
            source_ids = check_source_manifest(doc, report, "authorities.source_manifest", base)
    canon_rel = authorities.get("canon")
    if isinstance(canon_rel, str):
        doc = load_json(base / canon_rel, report, "authorities.canon")
        if isinstance(doc, dict):
            check_canon(doc, report, "authorities.canon", source_ids)
    # 同一份事实只许有一个家：creative_project 与 story-master 若都登记账本，必须指同一文件
    check_canon_agreement(base, canon_rel, report)
    refs_rel = authorities.get("reference_registry")
    if isinstance(refs_rel, str):
        doc = load_json(base / refs_rel, report, "authorities.reference_registry")
        if isinstance(doc, dict):
            check_reference_registry(doc, report, "authorities.reference_registry", source_ids)

    # Warn on plans registered while facts/authorities are not grounded yet.
    if (data.get("domain_plans") or {}) and authorities.get("canon") is None:
        report.note("N_PLAN_WITHOUT_CANON", "authorities.canon",
                    "domain plans are registered but canon is null; plans cannot be grounded without facts")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_check = sub.add_parser("check", help="validate a creative project index")
    p_check.add_argument("index", help="path to creative_project.json")
    p_check.add_argument("--json", action="store_true", dest="as_json",
                         help="emit the report as JSON")
    args = parser.parse_args(argv)

    index_path = Path(args.index).resolve()
    base = index_path.parent.parent  # <root>/task/creative_project.json -> <root>
    report = Report()
    data = load_json(index_path, report, "index")
    if isinstance(data, dict):
        check_index(data, report, base)

    if args.as_json:
        out = {
            "status": "PASS" if not report.errors else "FAIL",
            "errors": report.errors,
            "warnings": report.warnings,
            "notes": report.notes,
            "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for e in report.errors:
            print(f"ERROR  {e['code']:<28} {e['path']}: {e['message']}")
        for w in report.warnings:
            print(f"WARN   {w['code']:<28} {w['path']}: {w['message']}")
        for n in report.notes:
            print(f"NOTE   {n['code']:<28} {n['path']}: {n['message']}")
        if not report.errors:
            print(f"OK - project state valid"
                  + (f" ({len(report.warnings)} warning(s))" if report.warnings else ""))
    return 0 if not report.errors else 1


if __name__ == "__main__":
    sys.exit(main())
