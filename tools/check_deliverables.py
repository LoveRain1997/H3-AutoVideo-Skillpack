#!/usr/bin/env python3
"""Artifact-contract checker: does the project deliver what its route requires?

  python tools/check_deliverables.py <project-root> [--route ROUTE] [--stage STAGE]
      [--task-type TYPE] [--no-write] [--report PATH] [--json]

It executes core/quality/route-units.json (route-units/v4): which artifacts are
required for the current delivery scope, who produces them, how many there must
be, whether derived files are fresh, and which files are forbidden. It verifies
deterministic facts only - existence, counts, JSON schema, references, hashes.
Directing quality, semantic consistency and provenance prose stay with the AI
audit and the independent review.

States: NOT_APPLICABLE / MISSING / PRESENT / VALID / STALE / BLOCKED / PENDING.
Outcome (contract-protocol.md): CONTRACT_PASS (exit 0) / CONTRACT_BLOCKED (1) /
CONTRACT_NOT_RUN (3, dependencies missing - never a pass). Usage errors exit 2.

I/O contract: with --json, stdout carries ONLY the contract-result/v1 JSON
(what h3av.py parses); per-artifact diagnostics go to stderr in every mode.
The single persisted machine record is task/gate-status.json (gate-status/v2);
the check itself is not duplicated into extra files - repair feedback returns
to the caller as tool output.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "core" / "quality" / "route-units.json"
SCOPES = {"design": "design_only", "prompts": "prompts", "build": "build",
          "preflight": "build", "auto": None}

try:
    import jsonschema  # noqa: F401
    HAVE_JSONSCHEMA = True
except ImportError:
    HAVE_JSONSCHEMA = False


def sha256_of(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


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
    """Turn artifact_contract entries into (artifact_id, entry, requirement)."""
    arts = contract["routes"][route].get("artifact_contract", {})
    out = []
    for aid, entry in arts.items():
        scopes = entry.get("required_scopes")
        if scopes and scope not in scopes:
            out.append((aid, entry, "NOT_IN_SCOPE"))
            continue
        req = "REQUIRED"
        na = entry.get("not_applicable_when")
        if na and ctx.get("task_type") == na.split("==")[-1].strip():
            req = "NOT_APPLICABLE"
        when = entry.get("required_when")
        if req == "REQUIRED" and when and not eval_condition(when, ctx):
            req = "NOT_APPLICABLE"
        out.append((aid, entry, req))
    return out


def eval_condition(cond: str, ctx: dict) -> bool:
    c = cond.strip()
    tt = ctx.get("task_type")
    m = re.match(r"^task_type in \[(.+)\]$", c)
    if m:
        allowed = [x.strip().strip("'\"") for x in m.group(1).split(",")]
        return tt in allowed
    if c.startswith("存在用户参考素材"):
        return bool(ctx.get("has_images"))
    if c.startswith("使用共享 Core"):
        return bool(ctx.get("has_shared_core"))
    if c.startswith("声称 verified"):
        return bool(ctx.get("claims_verified"))
    if c.startswith("发生重大取舍"):
        return bool(ctx.get("has_decisions"))
    if c.startswith("评审已执行"):
        return bool(ctx.get("review_ran"))
    if c.startswith("drama_plan 声明 review_refs"):
        return bool(ctx.get("plan_review_refs"))
    if c.startswith("story_master 存在"):
        return bool(ctx.get("has_story_master"))
    if c.startswith("交付范围 visual_complete"):
        return ctx.get("galgame_delivery") == "visual_complete"
    if c.startswith("项目声明 series"):
        return bool(ctx.get("has_series"))
    return False


def schema_check(path: Path, schema_rel: str | None) -> str:
    """VALID when schema passes; PRESENT when no schema or jsonschema missing."""
    if schema_rel is None or not HAVE_JSONSCHEMA:
        return "PRESENT"
    schema = load_json(ROOT / schema_rel)
    try:
        jsonschema.Draft202012Validator(schema).validate(load_json(path))
        return "VALID"
    except Exception:
        return "INVALID"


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


def check_route(root: Path, contract: dict, route: str, scope: str,
                task_type: str | None, res: Result) -> dict:
    ctx: dict = {"task_type": task_type}
    cc = root / "task" / "creative_context.json"
    cc_doc = None
    if cc.is_file():
        try:
            cc_doc = load_json(cc)
        except (OSError, ValueError):
            res.add("creative_context", "BLOCKED", "unparsable JSON", "E_CONTEXT_PARSE", error=True)
        else:
            if str(cc_doc.get("route") or "") != route:
                res.add("creative_context", "BLOCKED",
                        f"route={cc_doc.get('route')!r} but checking route {route!r}",
                        "E_CONTEXT_ROUTE", error=True)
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
    ctx["review_ran"] = (root / "task" / "art-review.md").is_file() or (root / "task" / "reviews").is_dir()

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
        if req in ("NOT_IN_SCOPE", "NOT_APPLICABLE"):
            res.add(aid, "NOT_APPLICABLE",
                    "not required for this delivery scope" if req == "NOT_IN_SCOPE"
                    else f"condition not met: {entry.get('required_when') or entry.get('not_applicable_when')}")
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
            res.add(aid, "MISSING", f"required by scope {scope}: {spec}",
                    "E_ARTIFACT_MISSING", error=True)
            continue
        schema = entry.get("schema")
        if schema and (root / spec).is_file() and spec.endswith(".json"):
            st = schema_check(root / spec, schema)
            if st == "INVALID":
                res.add(aid, "BLOCKED", f"schema violations against {schema}",
                        "E_SCHEMA_INVALID", error=True)
                continue
            res.add(aid, "VALID", f"schema ok: {schema}" if st == "VALID" else "json ok (no jsonschema)")
        else:
            res.add(aid, "PRESENT", spec)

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

    # 3. drama: prompt naming must be jobNN, never segNN
    if route == "drama" and scope in ("prompts", "build", "generate"):
        strays = sorted((root / "prompts").glob("seg*.md")) if (root / "prompts").is_dir() else []
        if strays:
            res.add("prompts", "BLOCKED",
                    f"drama delivery must use jobNN.md; found {len(strays)} seg*.md",
                    "E_PROMPT_NAMING", error=True)

    # 4. freshness: derived contexts must record the current plan hash
    if route == "drama" and plan_doc is not None and scope in ("prompts", "build", "generate"):
        plan_sha = sha256_of(root / "task" / "drama" / "drama-plan.json")
        cdir = root / "task" / "generation" / "contexts"
        if cdir.is_dir():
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

    # 5. series completion
    if route == "drama" and series:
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

    # 6. forbidden files
    for spec in _forbidden_files(route):
        p = root / spec
        if p.exists():
            res.add("forbidden", "BLOCKED", f"{spec} is a retired/duplicate product and must not exist",
                    "E_FORBIDDEN_ARTIFACT", error=True)
    return ctx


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


def _forbidden_files(route: str) -> list[str]:
    return _FORBIDDEN.get(route, [])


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
        contract = load_json(CONTRACT)
    except (OSError, ValueError) as exc:
        print(f"CONTRACT_NOT_RUN: cannot read contract: {exc}", file=sys.stderr)
        return 3
    if str(contract.get("schema")) != "route-units/v4":
        print(f"CONTRACT_NOT_RUN: unexpected contract schema {contract.get('schema')!r}", file=sys.stderr)
        return 3
    if not HAVE_JSONSCHEMA:
        print("CONTRACT_NOT_RUN: jsonschema not installed; schema checks cannot run", file=sys.stderr)
        return 3

    manifest = {}
    mf = root / "project.manifest.json"
    if mf.is_file():
        try:
            manifest = load_json(mf)
        except (OSError, ValueError):
            pass
    route = a.route or manifest.get("mode")
    if route not in ("dance", "drama", "motion_transfer", "galgame"):
        print(f"CONTRACT_NOT_RUN: no route (pass --route or set manifest.mode); got {route!r}",
              file=sys.stderr)
        return 3
    scope = a.scope \
        or (SCOPES.get(a.stage) if a.stage != "auto" else None) \
        or manifest.get("delivery_scope") or "generate"

    res = Result()
    ctx = check_route(root, contract, route, scope, a.task_type, res)

    state = "CONTRACT_BLOCKED" if res.errors else "CONTRACT_PASS"
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for item in res.items:
        art_id, st, detail = item["artifact_id"], item["state"], item["detail"]
        mark = {"MISSING": "MISSING", "STALE": "STALE", "BLOCKED": "BLOCKED",
                "VALID": "VALID", "PRESENT": "PRESENT", "NOT_APPLICABLE": "N/A"}.get(st, st)
        print(f"[{mark}] {art_id}" + (f": {detail}" if detail else ""), file=sys.stderr)

    error_codes = {e["artifact_id"]: e["code"] for e in res.errors}
    contract_result = {
        "schema_version": "contract-result/v1",
        "route": route, "artifact": "delivery-scope-contract",
        "artifact_sha256": sha256_of(CONTRACT),
        "state": state,
        "checks": [{"check_id": i["artifact_id"], "status": i["state"],
                    "detail": i["detail"],
                    **({"code": error_codes[i["artifact_id"]]}
                       if i["artifact_id"] in error_codes else {})}
                   for i in res.items],
        "errors": len(res.errors),
        "notes": res.notes,
        "facts": res.facts,
        "generated_at": now,
        "statement": "Contract and configuration only. No artistic-quality judgement was performed.",
    }

    if a.json:
        print(json.dumps(contract_result, ensure_ascii=False, indent=2))

    if not a.no_write:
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
        (root / "task" / "gate-status.json").write_text(
            json.dumps(gs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if res.errors:
        for e in res.errors:
            print(f"ERROR {e['code']} {e['artifact_id']}: {e['detail']}", file=sys.stderr)
        print(f"CONTRACT_BLOCKED: {len(res.errors)} error(s)", file=sys.stderr)
        return 1
    print("CONTRACT_PASS", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
