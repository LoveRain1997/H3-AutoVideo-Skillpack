#!/usr/bin/env python3
"""Project gate - ONE command after the model has written everything for a route.

  python tools/gate.py <project-root> [--report task/gate-report.md]

The Skill tells the model what to write. When the writing is done, this is the only
script it runs. The gate detects the route from task/creative_context.json (fallback:
task/build-config.json -> mode), then runs, in one pass and without stopping at the
first failure, every existing check that applies to that route:

  1. input completeness     tools/check_creative_context.py --phase context
  2. design contracts       each validator registered in core/quality/route-units.json
                            (dance_composition / storyboard / drama_plan / motion_sequence /
                            transfer_plan / story_master)
  3. stamp                  fills design.<key>.sha256 and gate.contract in
                            task/creative_context.json from the real results, so the model
                            never computes hashes or transcribes gate states by hand
                            (--no-stamp to leave the manifest untouched)
  4. design manifest        tools/check_creative_context.py --phase design
  5. route specifics        drama: capability registry -> all Job contexts -> consistency
                            dance: prompt batch / knowledge trace / creative decisions
                            galgame: launcher --check, project state
  6. whole-work-first       master before segmented prompts
  7. delivery               delivery glob has files; H3 audits (drama prompt audit,
                            validate_prompts, craft, contracts) where H3 prompts exist

Report: one `[OK|FAIL|SKIP|STAMP] <check>` line each, then the failing tools' own
report lines (their error codes are the vocabulary - nothing is re-implemented here;
the console shows the last 60 lines per tool, --report writes the complete report),
then `GATE PASS|FAIL route=<route>`. Exit 0 = pass, 1 = something failed, 2 = usage.

What the gate does NOT do: judge art, assign scores, upgrade a capability status, or
run anything that needs the engine. Environment checks belong to execution
(`runner/run_all.py --check` runs before every render).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROUTES = REPO / "core/quality/route-units.json"
OUTPUT: list[str] = []


def _print(text: str = "") -> None:
    OUTPUT.append(text)
    print(text)


def _py() -> list[str]:
    return [sys.executable, "-I", "-X", "utf8", "-B"]


def _tool(rel: str) -> str:
    return str(REPO / rel)


def load_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def detect_route(root: Path) -> str | None:
    ctx = load_json(root / "task/creative_context.json")
    if isinstance(ctx, dict) and ctx.get("route"):
        return str(ctx["route"])
    cfg = load_json(root / "task/build-config.json")
    if isinstance(cfg, dict) and cfg.get("mode"):
        return str(cfg["mode"])
    return None


def _skip_reason(output: str) -> str | None:
    low = output.lower()
    if "pyyaml" in low and ("import" in low or "install" in low):
        return "需要 ComfyUI 自带的 Python（PyYAML）"
    if "h3_audit_case_dir" in low:
        return "外部只读案例未配置"
    return None


class Gate:
    def __init__(self, root: Path, verbose: bool = False) -> None:
        self.root = root
        self.verbose = verbose
        self.results: list[tuple[str, str]] = []  # (status, check)

    def log(self, status: str, check: str, detail: str = "") -> None:
        self.results.append((status, check))
        _print(f"[{status}] {check}" + (f": {detail}" if detail and status in ("SKIP", "STAMP") else ""))

    def run_tool(self, check: str, argv: list[str], cwd: Path | None = None,
                 optional_files: list[Path] | None = None) -> bool:
        for f in optional_files or []:
            if not f.exists():
                self.log("SKIP", check, f"{f.name} 不存在")
                return True
        try:
            proc = subprocess.run(argv, cwd=str(cwd or self.root), capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=900)
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.log("FAIL", check, f"cannot run ({exc})")
            return False
        out = ((proc.stdout or "") + (proc.stderr or "")).strip()
        if proc.returncode == 0:
            self.log("OK", check)
            if self.verbose and out:
                for ln in out.splitlines():
                    _print("    " + ln)
            return True
        reason = _skip_reason(out)
        if reason:
            self.log("SKIP", check, reason)
            return True
        self.log("FAIL", check, f"exit {proc.returncode}")
        keep = [ln for ln in out.splitlines()
                if ln.strip() and not ln.startswith(("....", "PASSED", "collected"))]
        for ln in keep[-60:]:
            _print("    " + ln)
        if len(keep) > 60:
            _print(f"    … 另有 {len(keep) - 60} 行，完整报告见 --report 文件")
        return False


# ----------------------------------------------------------------------------- plan

def plan(root: Path, route: str, spec: dict, contracts: dict) -> list[dict]:
    """Steps for the route: check, argv, kind, optional_files."""
    rel, py = _tool, _py()
    steps: list[dict] = [{"check": "input-context",
                          "argv": [*py, rel("tools/check_creative_context.py"), str(root), "--phase", "context"]}]

    composition = (contracts.get("dance_composition") or {}).get("path", "task/dance-composition.json")
    for key in spec.get("design") or []:
        c = contracts.get(key) or {}
        if not c.get("validator") or not c.get("path") or not (root / c["path"]).exists():
            continue  # a missing design file is reported by the design-manifest step
        parts = shlex.split(c["validator"])
        script, args = parts[0], parts[1:]
        if "--storyboard" in args and key == "storyboard":
            argv = [*py, rel(script), "contract", composition, "--storyboard", c["path"]]
        else:
            # transfer_plan's validator takes the motion sequence as its positional argument
            positional = (contracts.get("motion_sequence") or {}).get("path") if key == "transfer_plan" else c["path"]
            argv = [*py, rel(script), *args, *([positional] if positional != "reverse-engineering/" else [])]
        if script.endswith(("check_composition.py", "validate_galgame_story_master.py", "validate_motion_transfer.py")):
            argv += ["--gate-status", "task/gate-status.json"]
        steps.append({"check": f"design:{key}", "argv": argv, "kind": "design", "key": key, "path": c["path"]})

    steps.append({"check": "stamp", "kind": "stamp"})
    steps.append({"check": "design-manifest",
                  "argv": [*py, rel("tools/check_creative_context.py"), str(root), "--phase", "design"]})

    if route == "drama":
        plan_rel = "task/drama/drama-plan.json"
        steps += [
            {"check": "capability-registry", "argv": [*py, rel("tools/check_capability_readiness.py"), str(root)],
             "optional_files": [root / plan_rel]},
            {"check": "job-contexts", "argv": [*py, rel("tools/build_drama_job_context.py"), plan_rel, "--all-jobs"],
             "optional_files": [root / plan_rel]},
            {"check": "context-consistency",
             "argv": [*py, rel("tools/check_drama_consistency.py"), "--root", str(root), "--plan", plan_rel,
                      "--context-dir", "task/generation/contexts"],
             "optional_files": [root / plan_rel]},
        ]
    elif route == "dance":
        steps += [
            {"check": "prompt-batch", "argv": [*py, rel("tools/check_prompt_batch.py"), str(root)]},
            {"check": "knowledge-trace",
             "argv": [*py, rel("tools/validate_knowledge_trace.py"), "--trace", "task/knowledge_trace.json",
                      "--composition", composition],
             "optional_files": [root / "task/knowledge_trace.json", root / composition]},
            {"check": "creative-decisions",
             "argv": [*py, rel("tools/check_creative_decisions.py"), "--decisions", "task/creative_decisions.json",
                      *(["--project", "project.json"] if (root / "project.json").is_file() else [])],
             "optional_files": [root / "task/creative_decisions.json"]},
        ]
    elif route == "galgame":
        steps += [
            {"check": "launcher-check", "argv": [*py, rel("galgame_launcher.py"), "--check", "--project", "galgame.json"],
             "optional_files": [root / "galgame.json"]},
            {"check": "project-state", "argv": [*py, rel("tools/validate_project_state.py"), "check", "task/creative_project.json"],
             "optional_files": [root / "task/creative_project.json"]},
        ]

    if route in ("drama", "dance", "galgame"):
        steps.append({"check": "image-engine",
                      "argv": [*py, rel("tools/image_engine_guard.py"), str(root)],
                      "optional_files": [root / "task" / "common" / "reference-registry.json"]})
    steps.append({"check": "whole-work-first", "argv": [*py, rel("tools/check_whole_work_first.py"), str(root)]})
    steps.append({"check": "delivery-files", "kind": "delivery", "glob": spec.get("delivery") or ""})
    if route != "galgame":  # galgame prompts are image prompts, not H3 video prompts
        steps += [
            {"check": "h3-prompt-validation", "argv": [*py, rel("tools/validate_prompts.py"), "project.json"],
             "optional_files": [root / "project.json"]},
            {"check": "h3-craft-audit", "argv": [*py, rel("tools/audit_h3_prompt_craft.py"), str(root)]},
            {"check": "h3-contract-audit", "argv": [*py, rel("tools/audit_h3_contracts.py"), str(root)]},
        ]
        if route == "drama":
            steps.append({"check": "drama-prompt-audit", "argv": [*py, rel("tools/audit_drama_prompts.py"), "--root", str(root)]})
    return steps


# ----------------------------------------------------------------------------- stamp

def stamp(gate: Gate, route: str, spec: dict, contracts: dict) -> None:
    """Record real results in task/creative_context.json so the model never hand-writes hashes."""
    ctx = load_json(gate.root / "task/creative_context.json")
    if not isinstance(ctx, dict):
        gate.log("SKIP", "stamp", "creative_context.json 不可读")
        return
    design = ctx.setdefault("design", {})
    changed = False
    for key in spec.get("design") or []:
        c = contracts.get(key) or {}
        p = gate.root / c["path"] if c.get("path") and c["path"] != "reverse-engineering/" else None
        if p is None or not p.is_file():
            continue
        entry = design.setdefault(key, {})
        digest = sha256_file(p)
        if entry.get("sha256") != digest or not entry.get("path"):
            entry["path"], entry["sha256"] = c["path"], digest
            changed = True
            gate.log("STAMP", f"design.{key}", f"sha256 {digest[:12]}…")
    design_results = [s for s, k in gate.results if k.startswith("design:")]
    state = "CONTRACT_PASS" if design_results and all(s == "OK" for s in design_results) else "CONTRACT_BLOCKED"
    gate_file = next((Path(r) for r in ("task/gate-status.json", "task/contract-check.json")
                      if (gate.root / r).is_file()), None)
    if gate_file is None:
        gate_file = Path("task/contract-check.json")
        payload = {"schema_version": "contract-check/v1", "state": state, "route": route,
                   "checks": {k: s for s, k in gate.results if k.startswith("design:")},
                   "generated_at": datetime.now().astimezone().isoformat(timespec="seconds")}
        out = gate.root / gate_file
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    declared = (ctx.get("gate") or {}).get("contract") or {}
    if declared.get("file") != gate_file.as_posix() or declared.get("status") != state:
        ctx.setdefault("gate", {})["contract"] = {"status": state, "file": gate_file.as_posix()}
        changed = True
        gate.log("STAMP", "gate.contract", f"{state} -> {gate_file.as_posix()}")
    if changed:
        (gate.root / "task/creative_context.json").write_text(
            json.dumps(ctx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        gate.log("OK", "stamp", "已是最新")


# ----------------------------------------------------------------------------- main

def run(root: Path, verbose: bool = False, do_stamp: bool = True, report: Path | None = None) -> tuple[bool, str]:
    OUTPUT.clear()
    route = detect_route(root)
    units = load_json(ROUTES) or {}
    spec = (units.get("routes") or {}).get(route) if route else None
    if route is None or not spec:
        _print(f"GATE FAIL route={route or '?'}: 无法识别路线，或路线不在 core/quality/route-units.json")
        _write_report(report, root)
        return False, route or "?"
    contracts = units.get("plan_contracts") or {}
    gate = Gate(root, verbose)
    _print(f"GATE route={route} root={root}")
    for step in plan(root, route, spec, contracts):
        kind = step.get("kind")
        if kind == "stamp":
            stamp(gate, route, spec, contracts) if do_stamp else gate.log("SKIP", "stamp", "--no-stamp")
        elif kind == "delivery":
            files = [f for f in root.glob(step["glob"]) if f.is_file() and f.stat().st_size > 0] if step["glob"] else []
            gate.log("OK" if files else "FAIL", "delivery-files", f"{step['glob']} -> {len(files)} 个文件")
        else:
            gate.run_tool(step["check"], step["argv"], optional_files=step.get("optional_files"))
    failed = [k for s, k in gate.results if s == "FAIL"]
    _print(f"GATE {'FAIL' if failed else 'PASS'} route={route}" + (f" failed={failed}" if failed else ""))
    _write_report(report, root)
    return not failed, route


def _write_report(report: Path | None, root: Path) -> None:
    if report is not None:
        path = report if report.is_absolute() else root / report
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(OUTPUT) + "\n", encoding="utf-8")
        print(f"完整报告：{path}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("root", nargs="?", default=".", help="project root (contains task/)")
    ap.add_argument("--no-stamp", action="store_true", help="do not update creative_context.json hashes / gate state")
    ap.add_argument("--report", default=None, help="write the complete report to this file (relative to root)")
    ap.add_argument("--verbose", action="store_true", help="also print passing tools' output")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"GATE FAIL: not a directory: {root}", file=sys.stderr)
        return 2
    ok, _ = run(root, args.verbose, not args.no_stamp, Path(args.report) if args.report else None)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
