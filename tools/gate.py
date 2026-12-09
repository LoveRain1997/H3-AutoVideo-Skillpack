#!/usr/bin/env python3
"""Two-point gate: can we start (contract), and is the output shaped right (format).

  python tools/gate.py <project-root> [--report task/gate-report.md]

Checks, in order:
  authority   declared authority docs exist and parse
  capability  one summary line per required H3 mode (never one failure per Job)
  delivery    cuts manifest / prompts present when the route expects them
  final-format tools/final_format.py (naming, count, duration, version, field
              family, timecode, labels, residue, entry/exit, image provenance)
  stamp       record plan hash + state in task/gate-status.json

States: PASS (everything required ran and passed) / BLOCKED (a decidable
error) / INCOMPLETE (a required deliverable is missing — never reported as
PASS). ADVISORY lines (unverified capability) are facts, not gates.

Scripts decide only what is decidable from files. Whether a shot is good, whether
lighting matches, whether a line earns its place is the independent review's job.

Exit 0 = PASS, 1 = BLOCKED, 2 = INCOMPLETE or usage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sha(p: Path):
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return None


def load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


class Gate:
    def __init__(self, root: Path):
        self.root, self.results, self.details = root, [], []

    def log(self, status, check, detail=""):
        self.results.append((status, check))
        print(f"[{status}] {check}" + (f": {detail}" if detail and status != "OK" else ""))
        if detail and status in ("FAIL", "INCOMPLETE"):
            self.details.append(f"    {check}: {detail}")


def check_authority(g: Gate) -> None:
    plan_p = g.root / "task" / "drama" / "drama-plan.json"
    if not plan_p.is_file():
        g.log("SKIP", "authority", "no drama plan (non-drama project)")
        return
    plan = load(plan_p)
    if plan is None:
        g.log("FAIL", "authority", "drama-plan.json unreadable")
        return
    missing = [f"{k}={plan.get(k)}" for k in
               ("contract_ref", "canon_ref", "reference_registry_ref", "asset_registry_ref")
               if plan.get(k) and not (g.root / plan[k]).is_file()]
    if missing:
        g.log("FAIL", "authority", "missing: " + ", ".join(missing))
    elif not plan.get("asset_registry_ref"):
        g.log("SKIP", "authority", "plan declares no asset_registry_ref")
    else:
        g.log("OK", "authority")


def check_capability(g: Gate) -> None:
    plan_p = g.root / "task" / "drama" / "drama-plan.json"
    if not plan_p.is_file():
        g.log("SKIP", "capability", "no drama plan")
        return
    plan = load(plan_p) or {}
    reg = load(g.root / "task" / "common" / "capability-registry.json") or {}
    caps = reg.get("capabilities")
    # The registry ships as a list (capability-registry/v1) while older files
    # used a dict keyed by capability id: read both, never treat a real
    # registry as "missing" because of its shape.
    if isinstance(caps, list):
        caps = {str(c.get("capability_id") or ""): c for c in caps if isinstance(c, dict)}
    if not isinstance(caps, dict) or not caps:
        g.log("SKIP", "capability", "no capability registry")
        return
    jobs = [j for sc in plan.get("scenes", []) for j in sc.get("jobs", [])]
    used = {str(j.get("h3_mode") or "").upper() for j in jobs}
    blocked = []
    for cap_id, doc in caps.items():
        if not isinstance(doc, dict):
            continue
        mode = cap_id.rsplit(".", 1)[-1].upper()
        if used and mode not in used:
            continue
        if str(doc.get("status")) != "verified":
            n = sum(1 for j in jobs if mode in str(j.get("h3_mode") or "").upper()) or len(jobs)
            blocked.append(f"{cap_id}={doc.get('status')} → {n}/{len(jobs)} jobs 无法编译（一次真实生成后可解锁）")
    if blocked:
        # 能力状态是事实，不是产出格式问题：只提示，不判 FAIL（脚本只约束格式）。
        g.log("ADVISORY", "capability", " | ".join(blocked))
    else:
        g.log("OK", "capability", "all required modes verified")


def _prompt_files(root: Path) -> list[Path]:
    files = []
    for d in (root / "prompts", root / "task" / "prompts"):
        if d.is_dir():
            files += [p for p in d.glob("*.md")]
    return sorted(files)


def check_delivery(g: Gate) -> None:
    plan_p = g.root / "task" / "drama" / "drama-plan.json"
    prompts = _prompt_files(g.root)
    if prompts or (g.root / "task" / "cuts_manifest.json").is_file():
        g.log("OK", "delivery", f"{len(prompts)} prompt file(s)")
    elif plan_p.is_file():
        # A plan with no prompt files is not a pass: nothing has been delivered.
        g.log("INCOMPLETE", "delivery", "plan exists but no prompts/job*.md or prompts/seg*.md yet")
    else:
        g.log("SKIP", "delivery", "no cuts manifest and no prompts yet")


def check_format(g: Gate) -> None:
    tool = ROOT / "tools" / "final_format.py"
    proc = subprocess.run([sys.executable, "-I", "-X", "utf8", str(tool), str(g.root)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    for ln in ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines():
        print("    " + ln)
    text = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode == 0:
        g.log("OK", "final-format")
    elif "E_DELIVERY_MISSING" in text:
        # Plan on disk, no prompt files: nothing has been delivered yet.
        g.log("INCOMPLETE", "final-format", "no prompt files for the existing plan")
    else:
        g.log("FAIL", "final-format", f"exit {proc.returncode}")


def state_of(g: Gate) -> str:
    """PASS / BLOCKED / INCOMPLETE — SKIP never upgrades a missing deliverable."""
    if any(s == "FAIL" for s, _ in g.results):
        return "BLOCKED"
    if any(s == "INCOMPLETE" for s, _ in g.results):
        return "INCOMPLETE"
    return "PASS"


def stamp(g: Gate) -> None:
    plan_p = g.root / "task" / "drama" / "drama-plan.json"
    payload = {"schema_version": "gate-status/v2", "state": state_of(g),
               "plan_sha256": sha(plan_p) if plan_p.is_file() else None,
               "checks": {c: s for s, c in g.results},
               "generated_at": datetime.now().astimezone().isoformat(timespec="seconds")}
    out = g.root / "task" / "gate-status.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    g.log("STAMP", "gate-status", payload["state"])


def run(root: Path, report: Path | None = None):
    g = Gate(root)
    print(f"GATE root={root}")
    check_authority(g)
    check_capability(g)
    check_delivery(g)
    check_format(g)
    stamp(g)
    state = state_of(g)
    if report:
        p = report if report.is_absolute() else root / report
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(f"[{s}] {c}" for s, c in g.results) + "\n" + "\n".join(g.details) + "\n",
                     encoding="utf-8")
    print(f"GATE {state}")
    return state, "\n".join(f"[{s}] {c}" for s, c in g.results)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--report", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    state, _ = run(root, Path(a.report) if a.report else None)
    return {"PASS": 0, "BLOCKED": 1}.get(state, 2)


if __name__ == "__main__":
    sys.exit(main())
