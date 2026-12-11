#!/usr/bin/env python3
"""h3av.py — H3-AutoVideo-Skillpack 唯一公开入口（统一调度 + 阶段门禁）。

AI / Skill 只认识这个 CLI，不直接调用 gate.py / final_format.py /
verify_task_scaffold.py / check_deliverables.py 等内部模块。内部模块保持独立
维护与测试，全部由本入口调度。

子命令
  inspect  读取项目、业务路线、当前阶段、产物状态（只读，不写任何文件）
  check    执行当前阶段全部适用的确定性门禁（产物合同 + 格式 + 骨架）
  build    通过 prompts 阶段门禁后，调用 task/build.py 编译机器派生产物
  run      通过 preflight 门禁后，调用 runner/run_all.py 实际执行

边界（与 EXPECTED_OUTPUT.md / REVIEW_POLICY.md 一致）：脚本只做确定性合同
与配置检查，不判断艺术质量；创作与导演决策仍由 AI 完成。

输出：人读块（H3AV GATE RESULT，每条 ERROR 带 Path/Reason/Action）+
--json 机器对象（status/issues/next_action）。AI 的修复闭环是：读错误 →
修复指定文件 → 重跑同一命令 → PASS 才算阶段完成。

退出码（沿用 contract-protocol 三态）：PASS=0 / BLOCKED=1 / NOT_RUN=3 /
用法错误=2。NOT_RUN 永远不是 PASS。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "runner" / "run_all.py"

ROUTES = ("dance", "drama", "motion_transfer", "galgame")
STAGES = ("design", "prompts", "build", "preflight")

# 各路线的设计权威产物与提示词形态（探测用；权威定义在 route-units/v4）
PLAN_CANDIDATES = {
    "dance": ["task/segment-plan.json"],
    "drama": ["task/drama/drama-plan.json"],
    "motion_transfer": ["master/transfer-plan.json"],
    "galgame": ["task/galgame/story-master.json"],
}
PROMPT_PATTERN = {
    "dance": "prompts/seg*.md",
    "drama": "prompts/job*.md",
    "motion_transfer": "prompts/seg*.md",
}

# 每个错误码的修复动作（AI 修复闭环的指令部分）
ACTIONS = {
    "E_ARTIFACT_MISSING": ("CREATE_MISSING_ARTIFACT", "按 Reason 中的路径补齐该产物"),
    "E_COUNT_MISMATCH": ("ALIGN_PROMPT_COUNT", "按计划声明的数量补齐或删除提示词文件"),
    "E_PROMPT_NAMING": ("RENAME_PROMPTS", "重命名为 jobNN.md（drama 路线禁止 segNN.md）"),
    "E_FRESHNESS": ("RECOMPILE_CONTEXTS", "重新编译派生上下文，绑定当前 plan 哈希"),
    "E_FORBIDDEN_ARTIFACT": ("REMOVE_OR_REQUEST_APPROVAL", "删除该文件，或请求用户批准纳入产物合同"),
    "E_SCHEMA_INVALID": ("FIX_SCHEMA_FIELDS", "按 schema 修正字段后重跑"),
    "E_SERIES_INCOMPLETE": ("DELIVER_EPISODES", "补齐登记范围内缺失的集，或修正 manifest.status"),
    "E_SERIES_EPISODE": ("DELIVER_EPISODE", "补齐该集 plan+prompts，或把 episodes[].status 改回 planned"),
    "E_CONTEXT_ROUTE": ("ALIGN_ROUTE", "task/creative_context.json 的 route 与当前路线不一致，修正后重跑"),
    "E_CONTEXT_PARSE": ("FIX_JSON", "修复该 JSON 的语法错误"),
    "E_PLAN_PARSE": ("FIX_JSON", "修复该 JSON 的语法错误"),
    "E_DURATION_LIMIT": ("FIX_JOB_DURATION", "把 Job 时长改回 H3 单窗 4-15s 区间"),
}
DEFAULT_ACTION = ("FIX_AND_RERUN", "按 Reason 修复后重跑本命令")

NEXT_REPAIR = "REPAIR_AND_RERUN"
NEXT_PROCEED = "PROCEED_TO_NEXT_STAGE"
NEXT_DEPS = "RESOLVE_DEPENDENCIES"

_PATH_RE = re.compile(r"(?:task|prompts|master|workflows|project|schemas)[\w/\\.*<>\[\]-]*")


def load_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def run_tool(*args: str, capture: bool = True, cwd: Path | None = None):
    """capture 时返回 (code, stdout, stderr)——JSON 解析只信 stdout。"""
    cmd = [sys.executable, "-I", "-X", "utf8", *[str(a) for a in args]]
    if capture:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", cwd=str(cwd) if cwd else None)
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None)
    return proc.returncode, "", ""


def detect_route(root: Path) -> tuple[str | None, str]:
    """返回 (route, 来源说明)。优先级：manifest.mode > project.json.mode > creative_context.route"""
    mf = root / "project.manifest.json"
    if mf.is_file():
        try:
            m = load_json(mf)
            if str(m.get("mode") or "") in ROUTES:
                return m["mode"], "project.manifest.json.mode"
        except (OSError, ValueError):
            pass
    pj = root / "project.json"
    if pj.is_file():
        try:
            m = load_json(pj)
            if str(m.get("mode") or "") in ROUTES:
                return m["mode"], "project.json.mode"
        except (OSError, ValueError):
            pass
    cc = root / "task" / "creative_context.json"
    if cc.is_file():
        try:
            m = load_json(cc)
            if str(m.get("route") or "") in ROUTES:
                return m["route"], "task/creative_context.json.route"
        except (OSError, ValueError):
            pass
    return None, "未声明"


def detect_stage(root: Path, route: str) -> tuple[str, str]:
    """按产物存在链推断建议阶段：design → prompts → build → preflight。"""
    plan = next((spec for spec in PLAN_CANDIDATES.get(route, []) if (root / spec).is_file()), None)
    if plan is None:
        return "design", "设计权威产物尚未产出"
    if route == "galgame":
        if (root / "galgame.json").is_file():
            return "preflight", "galgame.json 已产出（骨架检查不适用于 galgame）"
        return "prompts", "story-master 已产出，galgame.json 待编译"
    pat = PROMPT_PATTERN.get(route, "prompts/*.md")
    prompts = sorted((root / "prompts").glob(Path(pat).name)) if (root / "prompts").is_dir() else []
    if not prompts:
        return "prompts", f"plan 在位（{plan}）但无提示词文件"
    if not (root / "project.json").is_file():
        return "prompts", "提示词在位，工程未编译（下一步是 h3av build）"
    return "preflight", "工程已编译，进入执行前检查"


def extract_path(detail: str, fallback: str) -> str:
    m = _PATH_RE.search(detail or "")
    return (m.group(0).rstrip(".,;:") if m else fallback)


def issue_of(code: str, where: str, detail: str) -> dict:
    act, hint = ACTIONS.get(code, DEFAULT_ACTION)
    path = where if code == "E_SCHEMA_INVALID" else extract_path(detail, where)
    return {"code": code, "path": path,
            "reason": detail, "action": f"{act} — {hint}"}


def contract_check(root: Path, route: str, stage: str, no_write: bool):
    """返回 (状态, issues, advisories, raw_json)。状态 ∈ PASS/BLOCKED/NOT_RUN。"""
    args = [ROOT / "tools" / "check_deliverables.py", root, "--route", route, "--stage", stage, "--json"]
    if no_write:
        args.append("--no-write")
    code, out, err = run_tool(*args)
    if code == 3:
        tail = [ln for ln in (out + err).splitlines() if ln.strip()][-1:] or ["contract layer not runnable"]
        return "NOT_RUN", [], [], {"detail": tail[0]}
    try:
        doc = json.loads(out)
    except ValueError:
        return "NOT_RUN", [], [], {"detail": "contract layer emitted unparsable output"}
    issues = [issue_of(e.get("code", "E_CONTRACT"), e.get("check_id", e.get("artifact_id", "?")),
                       e.get("detail", ""))
              for e in doc.get("checks", []) if e.get("status") in ("MISSING", "STALE", "BLOCKED")]
    if not issues and doc.get("state") == "CONTRACT_BLOCKED":
        issues = [issue_of("E_CONTRACT", route, "contract blocked without detail")]
    advisories = [f"{n.get('code', 'N_?')} {n.get('where', '')}: {n.get('message', '')}".strip()
                  for n in doc.get("notes", [])]
    return ("PASS" if doc.get("state") == "CONTRACT_PASS" else "BLOCKED"), issues, advisories, doc


_FAIL_RE = re.compile(r"\[FAIL\]\s+(\S+)\s+\(([A-Z0-9_]+)\):\s*(.+)")


def format_check(root: Path) -> tuple[str, list[dict], list[str]]:
    """H3 格式层（final_format.py）。只在有提示词的阶段运行。"""
    code, out, err = run_tool(ROOT / "tools" / "final_format.py", root)
    issues = []
    for ln in (out + err).splitlines():
        m = _FAIL_RE.search(ln)
        if m:
            issues.append(issue_of(m.group(2), m.group(1), f"{m.group(1)}: {m.group(3)}"))
    if code != 0 and not issues:
        issues.append(issue_of("E_FORMAT", "prompts", "final_format reported failures without codes"))
    lines = [ln.strip() for ln in (out + err).splitlines() if "FINAL-FORMAT" in ln]
    return ("PASS" if code == 0 else "BLOCKED"), issues, lines


def scaffold_check(root: Path) -> tuple[str, list[dict], list[str]]:
    """工程骨架层（verify_task_scaffold.py）。只在工程已编译后适用。"""
    if not (root / "task" / "build.py").is_file() and not (root / "run_all.py").is_file():
        return "SKIPPED", [], ["scaffold check skipped: 工程尚未编译（无 task/build.py 与 run_all.py）"]
    code, out, err = run_tool(ROOT / "tools" / "verify_task_scaffold.py", root)
    issues = []
    for ln in out.splitlines():
        if ln.startswith("❌"):
            issues.append(issue_of("E_SCAFFOLD", "task-scaffold", ln[1:].strip()))
    return ("PASS" if code == 0 else "BLOCKED"), issues, \
        [ln.strip() for ln in out.splitlines() if ln.startswith(("🔧", "✅"))]


def emit(status: str, route: str | None, stage: str, issues: list[dict],
         advisories: list[str], extra_lines: list[str], as_json: bool,
         next_action: str, next_stage: str | None) -> int:
    if as_json:
        doc = {"status": status, "route": route, "stage": stage,
               "issues": issues, "advisories": advisories,
               "next_action": next_action}
        if next_stage:
            doc["next_stage"] = next_stage
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return {"PASS": 0, "BLOCKED": 1, "NOT_RUN": 3}[status]
    print("H3AV GATE RESULT")
    print(f"Status: {status}")
    print(f"Route: {route or '(未声明)'}")
    print(f"Stage: {stage}")
    if extra_lines:
        print()
        for ln in extra_lines:
            print(ln)
    if issues:
        print()
        for i in issues:
            print(f"ERROR {i['code']}")
            print(f"Path: {i['path']}")
            print(f"Reason: {i['reason']}")
            print(f"Action: {i['action']}")
            print()
    if advisories:
        for a in advisories:
            print(f"ADVISORY {a}")
        print()
    if next_stage:
        print(f"NEXT_STAGE: {next_stage}")
    print(f"NEXT_ACTION: {next_action}")
    return {"PASS": 0, "BLOCKED": 1, "NOT_RUN": 3}[status]


# ---------------------------------------------------------------- commands

def cmd_inspect(a) -> int:
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    route, src = detect_route(root)
    stage, why = (detect_stage(root, route) + ("",))[:2] if route else (None, "")
    lines = [f"Project: {root}", f"Route: {route or '(未声明)'} (source: {src})"]
    if route:
        lines.append(f"Stage: {stage} (suggested — {why})")
        plan = next((s for s in PLAN_CANDIDATES.get(route, []) if (root / s).is_file()), None)
        lines.append(f"Plan: {plan or '缺失'}")
        if route in PROMPT_PATTERN:
            pat = PROMPT_PATTERN[route]
            n = len(sorted((root / "prompts").glob(Path(pat).name))) if (root / "prompts").is_dir() else 0
            lines.append(f"Prompts: {n} file(s) matching {pat}")
        lines.append(f"project.json: {'present' if (root/'project.json').is_file() else 'absent'}")
        lines.append(f"run_all.py: {'present' if (root/'run_all.py').is_file() else 'absent'}")
        gs = root / "task" / "gate-status.json"
        if gs.is_file():
            try:
                g = load_json(gs)
                lines.append(f"Last gate-status: {g.get('final', {}).get('state')} @ {g.get('generated_at')}")
            except (OSError, ValueError):
                lines.append("Last gate-status: unparsable")
        lines.append("")
        lines.append(f"NEXT_ACTION: RUN_CHECK — python tools/h3av.py check --project \"{root}\""
                     + (f" --stage {stage}" if stage else ""))
    else:
        lines += ["", "NEXT_ACTION: DECLARE_ROUTE — 先在 manifest/project.json 声明 mode，或用 check --route 指定"]
    if a.json:
        print(json.dumps({"route": route, "route_source": src, "suggested_stage": stage,
                          "stage_reason": why, "project": str(root)}, ensure_ascii=False, indent=2))
    else:
        print("H3AV INSPECT")
        for ln in lines:
            print(ln)
    return 0


def cmd_check(a) -> int:
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    route, _ = detect_route(root)
    route = a.route or route
    if not route:
        return emit("NOT_RUN", None, a.stage or "-", [], [], ["无法确定路线：请在 manifest/project.json 声明 mode，或用 --route 指定"],
                    a.json, NEXT_DEPS, None)
    stage = a.stage or detect_stage(root, route)[0]

    status, issues, advisories, extra = contract_check(root, route, stage, a.no_write)
    extra_lines: list[str] = []
    if isinstance(extra, dict) and extra.get("detail"):
        extra_lines.append(f"contract layer: {extra['detail']}")

    # 格式层：有提示词的阶段才适用
    if stage in ("prompts", "build", "preflight"):
        fs, fi, flines = format_check(root)
        issues += fi
        extra_lines += flines
        if fs == "BLOCKED":
            status = "BLOCKED" if status in ("PASS", "BLOCKED") else status

    # 骨架层：仅 preflight 且工程已编译
    if stage == "preflight":
        ss, si, slines = scaffold_check(root)
        if ss != "SKIPPED":
            issues += si
            extra_lines += slines
            if ss == "BLOCKED":
                status = "BLOCKED"

    next_action = (NEXT_REPAIR if issues else NEXT_PROCEED)
    if status == "NOT_RUN":
        next_action = NEXT_DEPS
    next_stage = None
    if status == "PASS":
        idx = STAGES.index(stage)
        next_stage = STAGES[idx + 1] if idx + 1 < len(STAGES) else "run"
    return emit(status, route, stage, issues, advisories, extra_lines, a.json, next_action, next_stage)


def cmd_build(a) -> int:
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    route, _ = detect_route(root)
    route = a.route or route
    if not route:
        return emit("NOT_RUN", None, "build", [], [], ["无法确定路线"], a.json, NEXT_DEPS, None)
    if route == "galgame":
        return emit("NOT_RUN", route, "build", [], [],
                    ["galgame 路线不出视频工程，不使用 build/run；产物为 galgame.json + galgame_launcher.py"],
                    a.json, NEXT_DEPS, None)
    # 前置门禁：prompts 阶段合同必须 PASS，fail-closed
    status, issues, advisories, _ = contract_check(root, route, "prompts", False)
    if status != "PASS":
        return emit(status if status != "PASS" else "BLOCKED", route, "build", issues, advisories,
                    ["BUILD_REFUSED: prompts 阶段门禁未通过，拒绝编译"], a.json, NEXT_REPAIR, None)
    build_py = root / "task" / "build.py"
    if not build_py.is_file():
        return emit("BLOCKED", route, "build",
                    [issue_of("E_ARTIFACT_MISSING", "task/build.py",
                              "task/build.py 不存在（由模板 templates/build.py 落成工程，不由 AI 现写）")],
                    advisories, [], a.json, NEXT_REPAIR, None)
    if a.json:
        print(json.dumps({"status": "PASS", "route": route, "stage": "build",
                          "issues": [], "next_action": "BUILDING"}, ensure_ascii=False))
    code, _ = run_tool(build_py, *a.extra, capture=False, cwd=root)
    return code


def cmd_run(a) -> int:
    root = Path(a.project).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    route, _ = detect_route(root)
    route = a.route or route
    if not route:
        return emit("NOT_RUN", None, "preflight", [], [], ["无法确定路线"], a.json, NEXT_DEPS, None)
    if route == "galgame":
        return emit("NOT_RUN", route, "preflight", [], [],
                    ["galgame 路线不使用 run；启动 galgame_launcher.py 即可"], a.json, NEXT_DEPS, None)
    # 执行层前置门禁：即使 AI 跳过了设计阶段检查，这里也不放行
    status, issues, advisories, _ = contract_check(root, route, "preflight", False)
    extra: list[str] = []
    fs, fi, flines = format_check(root)
    issues += fi
    extra += flines
    ss, si, slines = scaffold_check(root)
    if ss != "SKIPPED":
        issues += si
        extra += slines
    if status != "PASS" or issues:
        return emit("BLOCKED", route, "preflight", issues, advisories,
                    extra + (["RUN_REFUSED: 执行前门禁未通过"] if not a.json else []), a.json, NEXT_REPAIR, None)
    if not RUNNER.is_file():
        return emit("NOT_RUN", route, "preflight", [], [], ["runner/run_all.py 缺失"], a.json, NEXT_DEPS, None)
    if a.json:
        print(json.dumps({"status": "PASS", "route": route, "stage": "preflight",
                          "issues": [], "next_action": "RUNNING"}, ensure_ascii=False))
    code, _ = run_tool(RUNNER, *a.extra, capture=False, cwd=root)
    return code


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="H3-AutoVideo-Skillpack 唯一公开入口")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--project", default=".", help="项目根目录")
        p.add_argument("--json", action="store_true", help="stdout 仅输出机器对象")

    pi = sub.add_parser("inspect", help="读取项目、路线、阶段与产物状态（只读）")
    common(pi)
    pi.add_argument("--route", choices=ROUTES, default=None)
    pi.set_defaults(fn=cmd_inspect)

    pc = sub.add_parser("check", help="执行当前阶段全部适用的确定性门禁")
    common(pc)
    pc.add_argument("--route", choices=ROUTES, default=None)
    pc.add_argument("--stage", choices=STAGES, default=None,
                    help="缺省时按产物存在链自动识别")
    pc.add_argument("--no-write", action="store_true", help="audit only，不写 gate-status.json")
    pc.set_defaults(fn=cmd_check)

    pb = sub.add_parser("build", help="通过 prompts 门禁后编译工程（调用 task/build.py）")
    common(pb)
    pb.add_argument("--route", choices=ROUTES, default=None)
    pb.add_argument("extra", nargs=argparse.REMAINDER, help="透传给 task/build.py 的参数")
    pb.set_defaults(fn=cmd_build)

    pr = sub.add_parser("run", help="通过 preflight 门禁后执行生成（调用 runner/run_all.py）")
    common(pr)
    pr.add_argument("--route", choices=ROUTES, default=None)
    pr.add_argument("extra", nargs=argparse.REMAINDER, help="透传给 run_all.py 的参数（如 --silent）")
    pr.set_defaults(fn=cmd_run)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
