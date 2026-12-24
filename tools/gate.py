#!/usr/bin/env python3
"""INTERNAL module - AI and Skills must call scripts/h3av.py instead.

Compatibility wrapper kept for existing workflows and humans:
  python tools/gate.py <project-root>                 # format only (unchanged)
  python tools/gate.py <project-root> --stage design|prompts|build|preflight|auto

Default (no --stage): runs tools/final_format.py and reports the positions of
JSON / field / timecode / label / naming problems. This is NOT a production
gate: it reads no contract, capability registry, plan approval or review status
and writes no state file.

--stage: routes to tools/check_deliverables.py, which executes
core/quality/route-units.json for the current delivery scope (artifact
presence, counts, schema, references, freshness, forbidden files) and writes
task/gate-status.json unless --no-write. See REVIEW_POLICY.md "产物合同层".

Unified public entry with stage gating and repair feedback:
  python scripts/h3av.py inspect|check|build|run --project <root> [--stage S] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

STAGES = ("design", "prompts", "build", "preflight", "auto")


import hashlib
import importlib
import re

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))
from contract_service import detect_route_source as gate_detect_route
from reading_receipt import detect_task_type as gate_detect_task_type


def load_tool(name):
    if not (REPO / "tools" / f"{name}.py").is_file():
        return None
    return importlib.import_module(name)


GATE_REQUIREMENTS = REPO / "config" / "requirements-gate.txt"
GATE_DEPS = (("jsonschema", "jsonschema"),)


def gate_deps_state() -> dict:
    missing = []
    for module, package in GATE_DEPS:
        try:
            importlib.import_module(module)
        except (ImportError, OSError):
            missing.append(package)
    return {
        "ok": not missing,
        "missing": missing,
        "requirements": str(GATE_REQUIREMENTS),
        "install": f"python -m pip install -r {GATE_REQUIREMENTS}",
    }

def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


GATE_ROUTES = ("dance", "drama", "motion_transfer", "galgame")
GATE_STAGES = ("design", "prompts", "build", "preflight", "final")
GATE_RUNNER = REPO / "runner" / "run_all.py"

# 各路线的设计权威产物与提示词形态（探测用；权威定义在 route-units/v5）
GATE_PLAN_CANDIDATES = {
    "dance": ["task/storyboard.json", "task/segment-plan.json"],
    "drama": ["task/drama/drama-plan.json"],
    "motion_transfer": ["master/transfer-plan.json"],
    "galgame": ["task/galgame/story-master.json"],
}
GATE_PROMPT_PATTERN = {
    "dance": "prompts/seg*.md",
    "drama": "prompts/job*.md",
    "motion_transfer": "prompts/seg*.md",
    "galgame": "prompts/scene*.md",
}

# 每个错误码的修复动作（AI 修复闭环的指令部分）
GATE_ACTIONS = {
    "E_ARTIFACT_MISSING": ("CREATE_MISSING_ARTIFACT", "按 Reason 中的路径补齐该产物"),
    "E_COUNT_MISMATCH": ("ALIGN_PROMPT_COUNT", "按计划声明的数量补齐或删除提示词文件"),
    "E_PROMPT_NAMING": ("RENAME_PROMPTS", "重命名为 jobNN.md（drama 路线禁止 segNN.md）"),
    "E_FRESHNESS": ("RECOMPILE_CONTEXTS", "重新编译派生上下文，绑定当前 plan 哈希"),
    "E_FORBIDDEN_ARTIFACT": ("REMOVE_OR_REQUEST_APPROVAL", "删除该文件，或请求用户批准纳入产物合同"),
    "E_SCHEMA_INVALID": ("FIX_SCHEMA_FIELDS", "按 schema 修正字段后重跑"),
    "E_SCHEMA_UNAVAILABLE": ("INSTALL_GATE_DEPS", "安装 config/requirements-gate.txt 后重跑"),
    "E_SERIES_INCOMPLETE": ("DELIVER_EPISODES", "补齐登记范围内缺失的集，或修正 manifest.status"),
    "E_SERIES_EPISODE": ("DELIVER_EPISODE", "补齐该集 plan+prompts，或把 episodes[].status 改回 planned"),
    "E_CONTEXT_ROUTE": ("ALIGN_ROUTE", "task/creative_context.json 的 route 与当前路线不一致，修正后重跑"),
    "E_CONTEXT_PARSE": ("FIX_JSON", "修复该 JSON 的语法错误"),
    "E_PLAN_PARSE": ("FIX_JSON", "修复该 JSON 的语法错误"),
    "E_DURATION_LIMIT": ("FIX_JOB_DURATION", "按已锁定引擎的单窗上限调整 Job 时长；Tela 超过 single_pass 时声明 windowed_long_video"),
    "E_SHOT_DESIGN_MISSING": ("WRITE_STORYBOARD", "先写 task/storyboard.json（Shot Timeline），再写提示词；Segment 是生成窗口，不是镜头"),
    "E_SHOT_COUNT": ("ALIGN_SHOT_COUNT", "按 storyboard 该段的 shots 数量补/删 [Shot N]，或修正 storyboard"),
    "E_SHOT_FIRST_TS": ("FIX_SHOT_SYNTAX", "[Shot 1] 不写时间码；后续镜头用 'At MM:SS.mmm' 写切点"),
    "E_SHOT_SYNTAX": ("FIX_SHOT_SYNTAX", "首个镜头写 [Shot 1]，后续镜头写 [Shot N] At MM:SS.mmm"),
    "E_SHOT_SEQUENCE": ("FIX_SHOT_SYNTAX", "镜头编号从 1 连续递增"),
    "E_SHOT_ORDER": ("FIX_SHOT_SYNTAX", "切点时间码必须严格递增"),
    "E_SHOT_BEYOND": ("FIX_SHOT_SYNTAX", "切点必须落在本段时长内"),
}
GATE_DEFAULT_ACTION = ("FIX_AND_RERUN", "按 Reason 修复后重跑本命令")

GATE_ACTIONS.setdefault(
    "E_GATE_DEPS_MISSING",
    ("INSTALL_GATE_DEPS", "按 Reason 里的命令装齐 gate 依赖后重跑"),
)

NEXT_REPAIR = "REPAIR_AND_RERUN"
NEXT_PROCEED = "PROCEED_TO_NEXT_STAGE"
NEXT_DEPS = "RESOLVE_DEPENDENCIES"
# 空目录不是"缺依赖"：机器要看到的是"这里还没有工程"，否则它会去装依赖而不是建工程。
NEXT_PROJECT = "CREATE_PROJECT"

# 判定一个目录是不是工程：只看工程骨架标志，不看是否合法（合法性交给后面的合同层）。
GATE_PROJECT_MARKERS = ("project.json", "manifest.json", "task", "prompts", "master")


def gate_looks_like_project(root: Path) -> bool:
    return any((root / marker).exists() for marker in GATE_PROJECT_MARKERS)

_GATE_PATH_RE = re.compile(r"(?:task|prompts|master|workflows|project|schemas)[\w/\\.*<>\[\]-]*")

def gate_detect_stage(root: Path, route: str) -> tuple[str, str]:
    """按产物存在链推断建议阶段：design → prompts → preflight。"""
    plan = next((spec for spec in GATE_PLAN_CANDIDATES.get(route, []) if (root / spec).is_file()), None)
    if route == "dance" and plan == "task/storyboard.json" and not all(
            (root / "task" / f).is_file() for f in ("art-direction.json", "dance-composition.json")):
        return "design", "整舞设计母稿尚未齐备"
    if plan is None:
        return "design", "设计权威产物尚未产出"
    if route == "galgame":
        if (root / "galgame.json").is_file():
            return "final", "galgame.json 已产出，按实际交付范围复核节点、素材和 G10"
        return "prompts", "story-master 已产出，galgame.json 待编译"
    pat = GATE_PROMPT_PATTERN.get(route, "prompts/*.md")
    prompts = sorted((root / "prompts").glob(Path(pat).name)) if (root / "prompts").is_dir() else []
    if not prompts:
        return "prompts", f"plan 在位（{plan}）但无提示词文件"
    if not (root / "project.json").is_file():
        return "prompts", "提示词在位，工程未编译（下一步是 h3av build）"
    return "preflight", "工程已编译，进入执行前检查"


def _gate_extract_path(detail: str, fallback: str) -> str:
    m = _GATE_PATH_RE.search(detail or "")
    return (m.group(0).rstrip(".,;:") if m else fallback)


GATE_REPAIR_CLASS = {
    "E_SHOT_FIRST_TS": "semantic_preserving",
    "E_SHOT_ORDER": "requires_author",
    "E_FRESHNESS": "deterministic_recompile",
    "E_PROMPT_NAMING": "deterministic_rename",
    "E_PROMPT_SEQUENCE": "deterministic_rename",
    "E_READING_STAGE_STALE": "deterministic_register",
    "E_READING_STAGE_MISSING": "deterministic_register",
    "E_READING_RECEIPT_MISSING": "deterministic_register",
    "E_READING_RECEIPT_STALE": "deterministic_register",
    "E_READING_RECEIPT_TASK_TYPE": "deterministic_reset",
    "E_READING_RECEIPT_ROUTE": "deterministic_reset",
    "E_PROMPT_AUDIT_COVERAGE_STALE": "requires_review",
    "E_PROMPT_AUDIT_BATCH_BASIS_STALE": "requires_review",
    "E_PROMPT_AUDIT_BASIS_MISMATCH": "requires_review",
}


def _gate_issue_of(code: str, where: str, detail: str) -> dict:
    act, hint = GATE_ACTIONS.get(code, GATE_DEFAULT_ACTION)
    if code == "E_SCHEMA_INVALID" and detail.lstrip().startswith("$"):
        path = detail.split(":", 1)[0].strip()
    elif code == "E_SCHEMA_INVALID":
        path = where
    else:
        path = _gate_extract_path(detail, where)
    return {"code": code, "path": path,
            "reason": detail, "action": f"{act} — {hint}",
            "action_code": act,
            "repair_class": GATE_REPAIR_CLASS.get(code, "requires_author"),
            "validator": "h3av_gate"}


def _gate_not_run(code, where, detail):
    return {"code": code, "path": str(where), "reason": detail,
            "action": "RESTORE_CHECK_AND_RERUN — restore the actual checker/input; do not edit a verdict or hash to bypass it"}


def _gate_contract_issues(doc, route):
    """Attach registered artifact paths, retaining original check IDs and field pointers."""
    entries = json.loads((REPO / "core/quality/route-units.json").read_text(
        encoding="utf-8"))["routes"][route]["artifact_contract"]
    issues = []
    for row in doc["checks"]:
        if row.get("status") not in ("MISSING", "STALE", "BLOCKED", "FAIL", "NOT_RUN"):
            continue
        aid = row["check_id"]
        entry = entries.get(aid, {})
        detail = row.get("detail", "")
        issue = _gate_issue_of(row.get("code", "E_CONTRACT"), aid, detail)
        issue["artifact_id"] = aid
        if entry.get("path"):
            issue["artifact_path"] = entry["path"]
            if issue["code"] == "E_SCHEMA_INVALID" and detail.lstrip().startswith("$"):
                diagnostic = row.get("diagnostic", {})
                issue.update({k: v for k, v in diagnostic.items() if k != "path"})
                issue["field_path"] = diagnostic.get("path", issue["path"])
                issue["location"] = {"json_path": issue["field_path"]}
                issue["path"] = entry["path"]
        if entry.get("schema"):
            issue["schema_path"] = entry["schema"]
        if entry.get("producer"):
            issue["producer"] = entry["producer"]
        issues.append(issue)
    return issues


def _gate_contract_check(root, route, stage, no_write, *, task_type=None, reading_issues=(), on_record=None):
    try:
        import check_deliverables
        doc = check_deliverables.evaluate(root, route=route, stage=stage, task_type=task_type, no_write=no_write,
                                          reading_issues=reading_issues, on_record=on_record)
        issues = _gate_contract_issues(doc, route)
        if not doc["checks"] or any(row["status"] == "NOT_RUN" for row in doc["checks"]):
            raise ValueError("contract checker did not complete")
        status = {"CONTRACT_PASS": "PASS", "CONTRACT_BLOCKED": "BLOCKED"}[doc["state"]]
        if status == "BLOCKED" and not issues:
            issues.append(_gate_issue_of("E_CONTRACT", route, "contract blocked without detail"))
        if status == "PASS" and (issues or doc["errors"]):
            raise ValueError("inconsistent contract result")
    except (Exception, SystemExit) as exc:
        detail = str(exc)
        return "NOT_RUN", [_gate_not_run("E_CONTRACT_NOT_RUN", "tools/check_deliverables.py", detail)], [], {"detail": detail}
    advisories = [f"{n.get('code', 'N_?')} {n.get('where', '')}: {n.get('message', '')}".strip()
                  for n in doc.get("notes", [])]
    # Knowledge policy / shot-level authorization: factual contract checks only.
    try:
        import knowledge_architecture as ka
        k_issues = ka.check_project(root, route)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        k_issues = [{"code": "E_KNOWLEDGE_CHECK_ERROR", "path": "core/quality/route-reading-contract.json",
                     "reason": f"knowledge check failed: {exc}",
                     "action": "修复知识注册表/策略数据后重跑 check。",
                     "repair_class": "requires_dependency", "validator": "knowledge_architecture"}]
    if k_issues:
        issues.extend(k_issues)
        if status == "PASS":
            status = "BLOCKED"
    return status, issues, advisories, doc


def _gate_format_check(root):
    issues, lines = [], []
    incomplete = False
    decisions = root / "task/creative_decisions.json"
    for name, path in [("FINAL-FORMAT", None), ("CREATIVE-DECISIONS", decisions)]:
        if path and not path.is_file():
            continue
        try:
            import final_format
            result = final_format.collect(root, decisions=path, project=root)
            errors = result["errors"]
            for row in errors:
                issues.append(_gate_issue_of(row["code"], row["check"], f"{row['check']}: {row['detail']}"))
            lines.append(f"{name} FAIL: {len(errors)} error(s)" if errors else f"{name} OK")
        except (Exception, SystemExit) as exc:
            incomplete = True
            issues.append(_gate_not_run("E_FORMAT_NOT_RUN", "tools/final_format.py", f"{name}: {exc}"))
    return ("NOT_RUN" if incomplete else "BLOCKED" if issues else "PASS"), issues, lines


def _gate_scaffold_check(root: Path):
    """工程骨架层（verify_task_scaffold.py）。只在工程已编译后适用。"""
    if not (root / "project.json").is_file():
        return "BLOCKED", [_gate_issue_of("E_SCAFFOLD", "task-scaffold",
                "preflight requires compiled project.json")], []
    try:
        import verify_task_scaffold
        result = verify_task_scaffold.check_scaffold(root, REPO)
        issues = [_gate_issue_of("E_SCAFFOLD", "task-scaffold", msg) for msg in result["problems"]]
        return ("BLOCKED" if issues else "PASS"), issues, ([] if issues else ["✅ 任务骨架完整（PROJECT_SCAFFOLD §2/§4）"])
    except (Exception, SystemExit) as exc:
        return "NOT_RUN", [_gate_not_run("E_SCAFFOLD_NOT_RUN", "tools/verify_task_scaffold.py", str(exc))], []


def _gate_reading_check(root: Path, route: str, stage: str, task_type=None) -> list[dict]:
    """Verify source identity, not comprehension or artistic application.

    Checks accumulated stage sources; no whole-file receipt mode.
    Every independent check recomputes current hashes.
    """
    if route not in ("dance", "drama", "motion_transfer"):
        return []
    mod = load_tool("reading_receipt")
    if mod is None:
        return [{
            "code": "E_READING_MODULE_MISSING",
            "path": "tools/reading_receipt.py",
            "reason": "reading receipt 模块缺失，无法证明必读文件已登记",
            "action": "RESTORE_MODULE — 恢复 tools/reading_receipt.py 后重跑",
        }]
    return mod.verify_receipt(root, route, task_type, stage=stage)


_READING_STAGE_ORDER = ("intake", "design", "prompts", "capability", "build", "preflight")


def _reading_issues_through(issues: list[dict], stage: str) -> list[dict]:
    """Slice one cumulative verify_receipt result for an earlier stage.

    Non-stage errors (missing/unparseable receipt) apply to every stage.
    """
    limit = _READING_STAGE_ORDER.index(stage) if stage in _READING_STAGE_ORDER else len(_READING_STAGE_ORDER)
    return [issue for issue in issues
            if issue.get("stage") not in _READING_STAGE_ORDER
            or _READING_STAGE_ORDER.index(issue["stage"]) <= limit]


def result(status, route, stage, issues, advisories, hints, next_action, next_stage):
    doc = dict(status=status, route=route, stage=stage, issues=issues, advisories=advisories,
               next_action=next_action)
    if hints:
        doc["hints"] = list(hints)
    if next_stage:
        doc["next_stage"] = next_stage
    return doc


def check_all(root, route):
    """Read-only diagnostics for the declared delivery, never an execution authorization."""
    import reading_receipt as reading
    if not route:
        return check_stage(root, "design")
    try:
        scope = reading.query_scope(reading.delivery_scope(root), require_declared=True)
    except ValueError as exc:
        return result("BLOCKED", route, "all", [_gate_issue_of(
            "E_DELIVERY_SCOPE_CONFLICT", "project.manifest.json", str(exc))], [], [], NEXT_REPAIR, None)
    stages = ["design"]
    if scope != "design_only":
        stages.append("prompts")
    if scope in ("build", "generate"):
        if route != "galgame":
            stages.append("capability")
        stages.append("build")
    if scope == "generate":
        if route != "galgame":
            stages.append("preflight")
        stages.append("final")
    task_type = gate_detect_task_type(root, route) if route != "galgame" else None
    states, issues, notes = {}, {}, []
    reading_target = {"design_only": "design", "prompts": "prompts",
                      "build": "build"}.get(scope, "preflight")
    # 一次累计核对供本命令内各阶段切片复用，避免 design/prompts/capability/build/preflight 各算一遍哈希。
    reading_all = _gate_reading_check(root, route, reading_target, task_type)
    pair = None
    for stage in stages:
        if stage == "capability":
            failures = _reading_issues_through(reading_all, "capability") + capability_gate(root)
            report = dict(status="BLOCKED" if failures else "PASS", issues=failures, advisories=[])
        elif stage in ("build", "preflight") and "preflight" in stages:
            if pair is None:
                pair = build_and_preflight(root, route, True, task_type, reading_all=reading_all)
            report = next(pair)
        else:
            reading_issues = None
            if stage in ("design", "prompts"):
                reading_issues = _reading_issues_through(reading_all, stage)
            report = check_stage(root, stage, route=route, task_type=task_type,
                                 no_write=True, reading_issues=reading_issues)
        states[stage] = report["status"]
        notes.extend(report["advisories"])
        for issue in report["issues"]:
            key = tuple(issue.get(k) for k in ("code", "path", "field_path", "reason"))
            affected = issues.setdefault(key, dict(issue, stages=[]))["stages"]
            if stage not in affected:
                affected.append(stage)
    status = next((s for s in ("NOT_RUN", "BLOCKED") if s in states.values()), "PASS")
    return dict(result(status, route, "all", list(issues.values()), list(dict.fromkeys(notes)),
                       ["只读诊断，不签发执行授权"], NEXT_REPAIR if status != "PASS" else NEXT_PROCEED, None),
                stages=states, scope=scope)


def check_stage(root, stage=None, *, route=None, no_write=True, task_type=None, reading_issues=None):
    root = Path(root).resolve()
    route = route or gate_detect_route(root)[0]
    if not route:
        # 没有工程骨架 ≠ 缺依赖。先分辨这两件事，否则 agent 会去装依赖而不是建工程。
        if not gate_looks_like_project(root):
            return result(
                "NOT_RUN", None, stage or "-", [], [],
                [f'还没有工程：python tools/project_cli.py project create "{root}" --template <dance|drama|motion_transfer>'],
                NEXT_PROJECT, None)
        return result("NOT_RUN", None, stage or "-",
                          [], [], ["无法确定路线：请在 manifest/project.json 声明 mode，或用 --route 指定"],
                          NEXT_DEPS, None)
    stage = stage or gate_detect_stage(root, route)[0]

    return _evaluate_stage(root, route, stage, no_write, task_type, reading_issues=reading_issues)


def build_and_preflight(root, route, no_write, task_type, *, reading_all=None):
    """Consume in order without intervening edits. Only the build contract is shared."""
    records = []
    # 一次累计核对同时派生 build 视图，避免同一流程重复校验和哈希。
    if reading_all is None:
        reading_all = _gate_reading_check(root, route, "preflight", task_type)
    reading = _reading_issues_through(reading_all, "build")
    contract = _gate_contract_check(root, route, "build", no_write, task_type=task_type,
                                    reading_issues=reading, on_record=records.append)
    build = _evaluate_stage(root, route, "build", no_write, task_type, contract, reading)
    yield build
    if not no_write and build["status"] != "PASS":
        return
    try:
        for record in records:
            record("preflight")
    except Exception as exc:
        contract = ("NOT_RUN", [_gate_not_run("E_CONTRACT_NOT_RUN", "tools/check_deliverables.py",
                                              str(exc))], [], {"detail": str(exc)})
    yield _evaluate_stage(root, route, "preflight", no_write, task_type, contract, reading_all)


def _evaluate_stage(root, route, stage, no_write, task_type, contract=None, reading_issues=None):
    if reading_issues is None and stage in ("design", "prompts", "build", "preflight"):
        reading_issues = _gate_reading_check(root, route, stage, task_type)
    status, issues, advisories, extra = contract or _gate_contract_check(
        root, route, stage, no_write, task_type=task_type, reading_issues=reading_issues)
    issues = list(issues)
    extra_lines: list = []
    if route == "drama" and stage in ("design", "prompts", "final"):
        from drama_timeline import project_review_targets, review_notes
        targets = project_review_targets(root)
        if targets:
            advisories.extend(review_notes(targets))
    if route in ("dance", "drama") and stage in ("design", "prompts"):
        from review_receipt import host_readiness, review_policy
        if review_policy() == "signed":
            host = host_readiness()
            if host["state"] != "READY":
                advisories.append(f"独立审核 {host['state']}：{host['next']}。可继续草稿，验证前停止构建与预演。")
        else:
            advisories.append("独立审核策略 native：证据等级为 HOST_RECORDED（宿主转交记录，未签名），"
                              "内容哈希只防误改，不证明创作者/评审会话身份；需要签名级独立审核时设 "
                              "H3AV_REVIEW_POLICY=signed 并配置宿主公钥。")
    if isinstance(extra, dict) and extra.get("detail"):
        extra_lines.append(f"contract layer: {extra['detail']}")
    if route in ("dance", "drama", "motion_transfer"):
        if stage in ("preflight", "final") and (root / ".run_state.json").is_file():
            # 上游重跑后，下游在再次运行前不会自己发现已过期；按运行记录核对。
            from run_dependencies import describe, load_state_checked, stale_units
            state_doc, state_error = load_state_checked(root)
            known_units = None
            try:
                bc = read_json(root / "task/build-config.json") or {}
                raw_scenes = bc.get("scenes") or {}
                if isinstance(raw_scenes, dict):
                    known_units = {str(k) for k in raw_scenes}
                elif isinstance(raw_scenes, list):
                    known_units = {str(s.get("id")) for s in raw_scenes if isinstance(s, dict) and s.get("id")}
            except (OSError, ValueError, TypeError):
                known_units = None
            if state_error:
                if stage == "final":
                    issues = list(issues) + [_gate_issue_of("E_DEPENDENCY_STATE_CORRUPT", ".run_state.json",
                        state_error + "；不能把损坏的依赖记录当作没有依赖，先修复或重新完整运行再交付。")]
                    status = "BLOCKED"
                else:
                    advisories.append(state_error + "；依赖是否过期无法验证，交付前须修复或完整重跑。")
            else:
                stale = stale_units(state_doc, root, known_units)
                if stale:
                    names = "、".join(describe(stale))
                    if stage == "final":
                        issues = list(issues) + [_gate_issue_of("E_DEPENDENCY_STALE", ".run_state.json",
                            "这些段仍是用旧上游产物生成的，不能与新画面一起交付：" + names
                            + "。先运行它们或全段运行，再合成。")]
                        status = "BLOCKED"
                    else:
                        advisories.append("上游已变化，下列段需要重新生成（纳入运行范围才会更新）：" + names)
        if stage == "final":
            delivery = (read_json(root / "task/last-run.json") or {}).get("delivery") or {}
            if delivery.get("scope") == "partial":
                issues = list(issues) + [_gate_issue_of("E_PARTIAL_DELIVERY", "task/last-run.json",
                    "最近只运行部分段，旧合并文件不能证明全片已更新。清除段范围后全段复核并合成。")]
                status = "BLOCKED"
            elif delivery:
                product = root / (delivery.get("file") or "")
                if (delivery.get("status") != "merged" or not product.is_file()
                        or not product.resolve().is_relative_to(root) or sha256(product) != delivery.get("sha256")):
                    issues = list(issues) + [_gate_issue_of("E_DELIVERY_STALE", "task/last-run.json",
                        "最近运行尚未合成、文件缺失或摘要不符，请核对运行状态并完成全段合成。")]
                    status = "BLOCKED"
            if route == "dance" and delivery.get("scope") != "partial":
                import dance_singing
                cfg = read_json(root / "project.json") or {}
                movie = root / (delivery.get("file") or cfg.get("merged_file") or "output/merged.mp4")
                if movie.is_file() and movie.resolve().is_relative_to(root.resolve()):
                    try:
                        dance_singing.check_music_duration(cfg, movie)
                    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                        issues = list(issues) + [_gate_issue_of("E_MUSIC_DURATION", str(movie), str(exc))]
                        status = "BLOCKED"
        if stage in ("design", "prompts") and (root / "task/build-config.json").is_file():
            import gen_build_config as gen
            cfg = read_json(root / "task/build-config.json") or {}
            try:
                gen.apply_output_defaults(cfg, {}, [])
                output = gen.output_contract(cfg)
                extra_lines.append("写词前输出核对 " + json.dumps(output, ensure_ascii=False))
            except (ValueError, gen.GenError) as exc:
                issues = list(issues) + [_gate_issue_of("E_OUTPUT_CONTRACT", "task/build-config.json", str(exc))]
                status = "BLOCKED"
    if stage in ("design", "prompts", "build", "preflight"):
        if reading_issues:
            issues = list(issues) + reading_issues
            status = "BLOCKED" if status in ("PASS", "BLOCKED") else status
    if status == "NOT_RUN" and not gate_deps_state()["ok"]:
        deps = gate_deps_state()
        extra_lines.append(f"install gate deps: {deps['install']}")
        issues = list(issues) + [_gate_issue_of(
            "E_GATE_DEPS_MISSING", "gate-deps",
            f"缺门禁依赖 {', '.join(deps['missing'])}，合同层无法运行：{deps['install']}")]

    if route != "galgame" and stage in ("prompts", "build", "preflight", "final"):
        fs, fi, flines = _gate_format_check(root)
        issues += fi
        extra_lines += flines
        if fs == "NOT_RUN":
            status = "NOT_RUN"
        elif fs == "BLOCKED" and status == "PASS":
            status = "BLOCKED"

    if stage == "preflight":
        ss, si, slines = _gate_scaffold_check(root)
        if ss != "SKIPPED":
            issues += si
            extra_lines += slines
            if ss == "NOT_RUN":
                status = "NOT_RUN"
            elif ss == "BLOCKED" and status == "PASS":
                status = "BLOCKED"

    if route != "galgame" and stage == "build":
        extra_lines.append(
            "覆盖范围：check --stage build 只核对构建产物合同/哈希，不等于编译图拓扑已通过；"
            "真实图接线与双音轨绑定由 `h3av build` 的 check_compiled 及 Runner preflight 校验。"
            "执行 build 前先跑 `h3av diagnose --project <工程> --stage build`。")
    next_action = NEXT_PROCEED if status == "PASS" and not issues else NEXT_REPAIR
    if status == "NOT_RUN":
        next_action = NEXT_DEPS
    next_stage = None
    if status == "PASS" and stage != "final":
        if route == "galgame":
            next_stage = {"design": "prompts", "prompts": "build", "build": "final", "preflight": "final"}[stage]
        else:
            idx = GATE_STAGES.index(stage)
            next_stage = GATE_STAGES[idx + 1] if idx + 1 < len(GATE_STAGES) else "run"
    return result(status, route, stage, issues, advisories, extra_lines,
                      next_action, next_stage)


def engine_policy_guard(root: Path) -> dict:
    """执行许可：engine-policy 说这个引擎此刻还能不能干活。

    没有这一层，converge/retired 只是文档状态，build/run 照样能起旧引擎。
    """
    mod = load_tool("engine_retire_gate")
    if mod is None:
        # 门禁模块缺失：未声明额外退役策略的工程按 parallel 走；
        # 但工程已经写了 engine-policy.json 时不能盲跑——读不懂策略就等于不能证明许可。
        if (root / "engine-policy.json").is_file():
            return {"allowed": False, "code": "E_ENGINE_POLICY_INVALID",
                    "reason": "工程声明了 engine-policy.json，但 engine_retire_gate 不可用，无法确认许可",
                    "action": "恢复 tools/engine_retire_gate.py 并重新核对策略"}
        return {"allowed": True, "code": "N_GUARD_UNAVAILABLE",
                "reason": "未声明 engine-policy，按 parallel 放行", "action": ""}
    return mod.enforce(root)


def forwarded_args(args):
    # argparse.REMAINDER retains the option separator.
    return args[1:] if args[:1] == ["--"] else args


def _execution_scope_issues(root: Path, required: str) -> list[dict]:
    try:
        import reading_receipt as reading
        reading.require_scope(root, required)
        return []
    except Exception as exc:
        return [{"code": "E_DELIVERY_SCOPE_BLOCKED", "path": "project.manifest.json",
                 "reason": str(exc),
                 "action": "Confirm the intended delivery scope and reconcile existing declarations; "
                           "scope alone is not execution authorization."}]


def _run_preflight_child(cmd, *, cwd, env, timeout):
    """Run a preflight child with captured output, timeout and process-tree cleanup."""
    kwargs = dict(cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                  text=True, encoding="utf-8", errors="replace")
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    import runtime_paths
    proc = subprocess.Popen(cmd, **kwargs)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        runtime_paths.terminate_process_tree(proc)
        try:
            proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
        raise
    return proc.returncode, out or "", err or ""


def capability_gate(root: Path, *, runtime: bool = False, config: str = "project.json") -> list[dict]:
    """Fail closed at the official video execution boundary; never rewrite a decision."""
    try:
        import capability_decision as cd
        errors = cd.verify_receipt(root, config) if runtime else cd.verify(root)
    except Exception as exc:
        errors = [f"capability gate unavailable: {exc}"]
    return [_gate_issue_of("E_CAPABILITY_DECISION_BLOCKED", "task/capability-decisions.json", message)
            for message in errors]


def build_project(root, *, route=None, extra=(), preflight_only=False, timeout=None, notify=None):
    root = Path(root).resolve()
    route = route or gate_detect_route(root)[0]
    if not route:
        return result("NOT_RUN", None, "build", [], [], ["无法确定路线"], NEXT_DEPS, None)
    if route == "galgame":
        return result("NOT_RUN", route, "build", [], [],
                          ["galgame 路线不出视频工程，不使用 build/run；产物为 galgame.json + galgame_launcher.py"],
                          NEXT_DEPS, None)
    scope_issues = _execution_scope_issues(root, "build")
    if scope_issues:
        return result("BLOCKED", route, "build", scope_issues, [], [], NEXT_REPAIR, None)
    guard = engine_policy_guard(root)
    if not guard["allowed"]:
        return result("BLOCKED", route, "build",
                          [{"code": guard["code"], "path": "engine-policy.json",
                            "reason": guard["reason"], "action": guard["action"]}],
                          [], [f"BUILD_REFUSED: {guard['reason']}"], NEXT_REPAIR, None)
    cap_issues = capability_gate(root) if route in ("dance", "drama", "motion_transfer") else []
    if cap_issues:
        return result("BLOCKED", route, "build", cap_issues + _gate_reading_check(root, route, "build"), [],
                          ["BUILD_REFUSED: DICI 硬要求未满足，拒绝编译"], NEXT_REPAIR, None)
    reading_issues = _gate_reading_check(root, route, "build")
    if reading_issues:
        return result("BLOCKED", route, "build", reading_issues, [],
                          ["BUILD_REFUSED: 阶段来源缺失或过期，拒绝编译"], NEXT_REPAIR, None)
    status, issues, advisories, _ = _gate_contract_check(
        root, route, "prompts", bool(preflight_only
                                    or "--dry-run" in forwarded_args(extra)))
    if status != "PASS":
        return result(status if status != "PASS" else "BLOCKED", route, "build",
                          issues, advisories,
                          ["BUILD_REFUSED: prompts 阶段门禁未通过，拒绝编译"], NEXT_REPAIR, None)
    build_py = REPO / "templates" / "build.py"
    if not build_py.is_file():
        return result("BLOCKED", route, "build",
                          [_gate_issue_of("E_ARTIFACT_MISSING", "templates/build.py",
                                          "Skillpack 共享构建器 templates/build.py 缺失")],
                          advisories, [], NEXT_REPAIR, None)
    if preflight_only:
        return result("PASS", route, "build", [], advisories,
                          ["仅验证编译条件"], NEXT_PROCEED, None)
    # Build must consume the current authoritative snapshot. Refresh derived build-config fields
    # (segment timing/postprocess trim budgets/audio cuts/prompt paths) before task/build.py runs,
    # so a storyboard or cuts_manifest update cannot leave stale trim plans or execution receipts.
    if route in ("dance", "drama", "motion_transfer") and (root / "task/build-config.json").is_file():
        import gen_build_config as gen
        try:
            gen.generate(root, write=True)
        except (gen.GenError, OSError, ValueError, KeyError, TypeError) as exc:
            return result("BLOCKED", route, "build",
                          [_gate_issue_of("E_BUILD_CONFIG_REFRESH", "task/build-config.json",
                                          f"无法从当前权威快照刷新构建配置：{exc}")],
                          advisories, ["BUILD_REFUSED: 构建配置派生失败，拒绝用旧配置编译"],
                          NEXT_REPAIR, None)
    if notify:
        notify("BUILDING", route, [])
    build_args = forwarded_args(extra)
    cmd = [sys.executable, "-I", "-X", "utf8", str(build_py),
           "--project-root", str(root), *build_args]
    env = {**os.environ, "H3_SKILLPACK_ROOT": str(REPO), "H3AV_PROJECT_ROOT": str(root)}
    try:
        if timeout is None:
            code = subprocess.run(cmd, cwd=root, env=env).returncode
            detail = ""
        else:
            code, out, err = _run_preflight_child(cmd, cwd=root, env=env, timeout=timeout)
            detail = (out + err)[-1600:]
    except (OSError, subprocess.TimeoutExpired) as exc:
        code, detail = 1, str(exc)
    if code:
        issue = _gate_issue_of("E_BUILD_FAILED", "templates/build.py", detail or f"exit {code}")
        return dict(result("BLOCKED", route, "build", [issue], advisories, [], NEXT_REPAIR, None), exit_code=code)
    if code == 0 and route in ("dance", "drama", "motion_transfer") and "--dry-run" not in build_args:
        issues = capability_gate(root, runtime=True)
        if issues:
            return result("BLOCKED", route, "build", issues, [],
                              ["BUILD_REFUSED: missing or stale execution receipt; update copied build.py"], NEXT_REPAIR, None)
    return result("PASS", route, "build", [], advisories, [], NEXT_PROCEED, None)


def _spawn_detached_runner(root, cmd, env):
    """以系统级 detached 进程启动 Runner，返回 pid；日志写工程根 run.log。

    不依赖 agent 工具是否支持后台任务，也不受当前会话轮次结束影响。
    """
    root = Path(root).resolve()
    log = root / "run.log"
    kwargs = dict(cwd=str(root), env=env, stdin=subprocess.DEVNULL, close_fds=True)
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True
    handle = open(log, "ab")
    try:
        kwargs["stdout"] = handle
        kwargs["stderr"] = subprocess.STDOUT
        proc = subprocess.Popen(cmd, **kwargs)
    finally:
        handle.close()
    try:
        (root / "run.pid").write_text(str(proc.pid), encoding="ascii")
    except OSError:
        pass
    return proc.pid


def run_project(root, *, route=None, extra=(), preflight_only=False, prepare_only=False,
                timeout=None, notify=None, human=False, detach=False):
    root = Path(root).resolve()
    route = route or gate_detect_route(root)[0]
    if not route:
        return result("NOT_RUN", None, "preflight", [], [], ["无法确定路线"], NEXT_DEPS, None)
    if route == "galgame":
        return result("NOT_RUN", route, "preflight", [], [],
                          ["galgame 路线不使用 run；启动 galgame_launcher.py 即可"], NEXT_DEPS, None)
    scope_issues = _execution_scope_issues(root, "generate")
    if scope_issues:
        return result("BLOCKED", route, "preflight", scope_issues, [], [], NEXT_REPAIR, None)
    guard = engine_policy_guard(root)
    if not guard["allowed"]:
        return result("BLOCKED", route, "preflight",
                          [{"code": guard["code"], "path": "engine-policy.json",
                            "reason": guard["reason"], "action": guard["action"]}],
                          [], [f"RUN_REFUSED: {guard['reason']}"], NEXT_REPAIR, None)
    import describe_generation
    runner_args = forwarded_args(extra)
    detach = bool(detach or "--detach" in runner_args)
    runner_args = [x for x in runner_args if x != "--detach"]
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--config")
    selected, _ = parser.parse_known_args(runner_args)
    config = selected.config or describe_generation.default_config(root)
    if not selected.config and config != "project.json":
        runner_args = [*runner_args, "--config", config]
    if config != "project.json":
        view = describe_generation.read_json(root / config)
        if not isinstance(view, dict) or not view or view.get("mode", route) != route:
            return result("BLOCKED", route, "preflight",
                              [_gate_issue_of("E_CONFIG_VIEW", config, "所选配置不可读或业务路线不一致")],
                              [], [], NEXT_REPAIR, None)
    cap_issues = capability_gate(root, runtime=True, config=config) if route in ("dance", "drama", "motion_transfer") else []
    if cap_issues:
        return result("BLOCKED", route, "preflight", cap_issues + _gate_reading_check(root, route, "preflight"), [],
                          ["RUN_REFUSED: DICI 硬要求未满足，拒绝执行"], NEXT_REPAIR, None)
    reading_issues = _gate_reading_check(root, route, "preflight")
    if reading_issues:
        return result("BLOCKED", route, "preflight", reading_issues, [],
                          ["RUN_REFUSED: 阶段来源缺失或过期，拒绝执行"], NEXT_REPAIR, None)
    readonly = bool(preflight_only or "--check" in runner_args)
    status, issues, advisories, _ = _gate_contract_check(root, route, "preflight", readonly or prepare_only)
    extra: list = []
    fs, fi, flines = _gate_format_check(root)
    issues += fi
    extra += flines
    ss, si, slines = _gate_scaffold_check(root)
    if ss != "SKIPPED":
        issues += si
        extra += slines
    if status != "PASS" or fs != "PASS" or ss == "BLOCKED" or issues:
        state = "NOT_RUN" if "NOT_RUN" in (status, fs, ss) else "BLOCKED"
        return result(state, route, "preflight", issues, advisories,
                          extra + (["RUN_REFUSED: 执行前门禁未通过"] if human else []),
                          NEXT_REPAIR, None)
    shared_runner = REPO / "runner" / "run_all.py"
    if not shared_runner.is_file():
        return result("BLOCKED", route, "preflight",
                          [_gate_issue_of("E_PROJECT_RUNNER_MISSING", "runner/run_all.py",
                                          "Skillpack 共享 Runner runner/run_all.py 缺失")],
                          [], ["RUN_REFUSED: 恢复 runner/run_all.py 后重试"], NEXT_REPAIR, None)
    try:
        _, _, plan = describe_generation.resolve_launch(root, config, runner_args)
    except ValueError as exc:
        return result("BLOCKED", route, "preflight",
                          [_gate_issue_of("E_LAUNCH_ARGUMENT", config, str(exc))],
                          [], [], NEXT_REPAIR, None)
    summary = [f"执行配置 {config}", *describe_generation.launch_summary(plan)]
    if (root / "task/capability-requests.json").is_file():
        report = describe_generation.read_json(root / "task/capability-resolution.json")
        for item in report.get("requests", []):
            implementation = (item.get("selected") or {}).get("implementation_id") or "未选定"
            summary.append(f"{item['capability_id']} → {implementation} · {item['outcome']}")
    import runtime_paths
    try:
        env_state = runtime_paths.execution_environment(root, prepare=not readonly, root=REPO)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        return result("NOT_RUN", route, "preflight", [], advisories, [str(exc)], NEXT_DEPS, None)
    if not env_state["ok"]:
        return result("NOT_RUN", route, "preflight", [], advisories,
                          ["E_EXECUTION_ENVIRONMENT: " + env_state["detail"]], NEXT_DEPS, None)
    summary += ["生成解释器：" + subprocess.list2cmdline(env_state["python"])]
    if preflight_only or prepare_only:
        # Preflight PASS 必须覆盖真实启动条件：调用工程内 Runner 的 --check
        # （含模型路径、参考槽位绑定、双音轨与 Dry Compile），但不启动服务、不提交任务。
        # 显式内部标记声明入口所有权：Runner 仍执行自身运行时合同与 Dry Compile，
        # 但不再反向回调 h3av 公共 CLI。
        check_env = {**os.environ, "H3_SKILLPACK_ROOT": str(REPO), "H3AV_PROJECT_ROOT": str(root),
                     "H3AV_DRY_COMPILE": "1"}
        check_args = list(runner_args)
        if "--_h3av-preflighted" not in check_args:
            check_args = ["--_h3av-preflighted", *check_args]
        if "--check" not in check_args:
            check_args = ["--check", *check_args]
        check_cmd = [*env_state["python"], "-I", "-X", "utf8", str(shared_runner),
                     "--project-root", str(root), *check_args]
        timeout = min(timeout, runtime_paths.preflight_timeout()) if timeout else runtime_paths.preflight_timeout()
        try:
            proc_rc, proc_stdout, proc_stderr = _run_preflight_child(
                check_cmd, cwd=root, env=check_env, timeout=timeout)
        except subprocess.TimeoutExpired:
            return result("BLOCKED", route, "preflight", [{
                "code": "E_PREFLIGHT_TIMEOUT", "path": "run_all.py --check",
                "reason": f"Runner --check 超过 {timeout:g}s 未结束；已终止子进程树",
                "action": "查看日志定位卡点后重跑预检"}], [], [], "NEXT_REPAIR", None)
        combined = ((proc_stdout or "") + "\n" + (proc_stderr or "")).strip().splitlines()
        if proc_rc != 0:
            tail = [ln for ln in combined if ln.strip()][-12:]
            return result("BLOCKED", route, "preflight", [{
                "code": "E_PREFLIGHT_RUNNER_CHECK", "path": "run_all.py --check",
                "reason": "\n".join(tail), "action": "按 Dry Compile / 预检错误修复后重跑"}],
                [], [], "NEXT_REPAIR", None)
        dry_lines = [ln for ln in combined if "Dry Compile OK" in ln]
        return result("PASS", route, "preflight", [], advisories,
                          summary + dry_lines + [
                              "已完成离线预检与 Dry Compile；未启动引擎、未验证实时服务/显存，未提交任务"],
                          NEXT_PROCEED, None)
    if notify:
        notify("RUNNING", route, summary)
    cmd = [*env_state["python"], "-I", "-X", "utf8", str(shared_runner),
           "--project-root", str(root), *runner_args]
    own_engine = (os.environ.get("H3AV_TASK_OWN_ENGINE") == "1"
                  and (REPO / "templates" / "start_gen.ps1").is_file()
                  and not any(str(x) == "--base-url" or str(x).startswith("--base-url=")
                              for x in runner_args))
    shell = None
    if own_engine:
        # Detached Agent task: the worker owns a private engine process tree inside
        # its own detached session, so AI query timeouts never stop ComfyUI/Tela.
        import shutil
        shell = shutil.which("powershell") or shutil.which("pwsh")
        if shell:
            launch = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass",
                      "-File", str(REPO / "templates" / "start_gen.ps1"),
                      "--project-root", str(root), *runner_args]
            if detach and "--detach" not in launch:
                launch.append("--detach")
            cmd = launch
    env = {**os.environ, "H3_SKILLPACK_ROOT": str(REPO), "H3AV_PROJECT_ROOT": str(root)}
    if detach and not readonly:
        if own_engine and shell:
            code = subprocess.run(cmd, cwd=root, env=env).returncode
            if code:
                return dict(result("BLOCKED", route, "preflight", [], advisories,
                                   [f"detached 启动器退出码 {code}"], NEXT_REPAIR, None), exit_code=code)
            return dict(result("PASS", route, "preflight", [], advisories,
                               summary + [f"已后台启动（启动器 detached）；日志：{root / 'run.log'}"],
                               NEXT_PROCEED, None), exit_code=0)
        pid = _spawn_detached_runner(root, cmd, env)
        return dict(result("PASS", route, "preflight", [], advisories,
                           summary + [f"已后台启动 pid={pid}；日志：{root / 'run.log'}"],
                           NEXT_PROCEED, None), exit_code=0)
    code = subprocess.run(cmd, cwd=root, env=env).returncode
    return dict(result("BLOCKED" if code else "PASS", route, "preflight", [], advisories,
                       [], NEXT_REPAIR if code else NEXT_PROCEED, None), exit_code=code)


def run_format(root, report=None):
    import final_format
    rows = final_format.collect(root)
    out = "\n".join(f"[{s}] {n}" + (f": {d}" if d else "") for n,s,d in rows["checks"])
    state = "FORMAT_ISSUES" if rows["errors"] else "FORMAT_OK"
    for line in out.splitlines():
        print("    " + line)
    print(f"FORMAT {state}")
    if report:
        (root / report).parent.mkdir(parents=True, exist_ok=True)
        (root / report).write_text(out + "\n", encoding="utf-8")
    return state, out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--report", default=None)
    ap.add_argument("--stage", choices=STAGES, default=None,
                    help="run the artifact-contract layer for this delivery stage")
    ap.add_argument("--no-write", action="store_true",
                    help="(with --stage) audit only, write no state files")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    if a.stage is not None:
        extra = []
        if a.no_write:
            extra.append("--no-write")
        if a.json:
            extra.append("--json")
        import check_deliverables
        return check_deliverables.main([str(root), "--stage", a.stage, *extra])
    state, _ = run_format(root, Path(a.report) if a.report else None)
    if a.json:
        print(json.dumps({"state": state}, ensure_ascii=False))
    return 0 if state == "FORMAT_OK" else 1


if __name__ == "__main__":
    sys.exit(main())
