"""Creative context gates - TWO PHASES (no circular dependency).

Usage:
  python tools/check_creative_context.py <project-root> [--phase context|design] [--json]

  --phase context (CONTEXT_READY)
      BEFORE any design work: route skills fully read (hash + line count),
      materials really inspected/listened, user constraints and execution
      capability registered. MUST NOT require design artifacts to exist.

  --phase design (DESIGN_CONTRACT_PASS)
      AFTER the whole unit is designed: repeats the context evidence checks and
      additionally verifies design artifacts, their manifest hashes and the
      CONTRACT_PASS gate.

Trustworthy evidence only: a claimed sha256 must match the file on disk; skills
must be read=full; images need inspected + what_i_saw; audio needs listened +
what_i_heard. Scripts check structure/config ONLY - artistic quality is not
decided here.

The legacy single-phase behaviour (design artifacts required on every call) is
gone: that created a cycle where the design gate blocked its own prerequisites.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

REGISTRY_REL = "core/quality/route-units.json"
MIN_NOTE = 30


def load_registry(root: Path) -> dict:
    candidates = [Path(__file__).resolve().parent.parent / REGISTRY_REL, root / REGISTRY_REL]
    for path in candidates:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise SystemExit(f"缺 {REGISTRY_REL}：路线单位表不在，无法判定必备项")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def lines(path: Path) -> int:
    try:
        return len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
    except OSError:
        return -1


def _check_hash(root: Path, rel: str | None, want: str | None, label: str, errs: list[str]) -> Path | None:
    if not rel:
        errs.append(f"{label}: 缺 path")
        return None
    path = Path(rel)
    if not path.is_absolute():
        path = root / path
    if not path.is_file():
        errs.append(f"{label}: 文件不存在 {rel}")
        return None
    if want and sha256(path) != want:
        errs.append(f"{label}: 哈希与磁盘不一致（文件被改过或记录是编的）")
    return path


def _index_skills(raw, errs: list[str]) -> dict:
    """The ONE accepted form is the documented YAML list of skill entries.
    The old checker's dict form is gone; a dict here is a stale manifest."""
    if raw is None:
        return {}
    if not isinstance(raw, list):
        errs.append("skills: 必须是列表（每项含 skill_id/path/sha256/total_lines/read）；"
                    "字典是旧校验器形态，已退役")
        return {}
    out: dict = {}
    for i, entry in enumerate(raw):
        if not isinstance(entry, dict):
            errs.append(f"skills[{i}]: 不是对象")
            continue
        key = entry.get("skill_id")
        if not key:
            errs.append(f"skills[{i}]: 缺 skill_id（name/id 是旧字段名，已退役）")
            continue
        if key in out:
            errs.append(f"skills[{i}]: 重复 skill_id {key!r}")
        out[str(key)] = entry
    return out


def _check_context(ctx: dict, route: str, spec: dict, registry_meta: dict, root: Path, errs: list[str]) -> None:
    skills = _index_skills(ctx.get("skills"), errs)
    for name in spec.get("skills") or []:
        entry = skills.get(name)
        if not isinstance(entry, dict):
            errs.append(f"skill {name}: 未记录")
            continue
        path = _check_hash(root, entry.get("path"), entry.get("sha256"), f"skill {name}", errs)
        if path is None:
            continue
        if entry.get("read") != "full":
            errs.append(f"skill {name}: read 不是 full（只读摘要/开头不算）")
        want_lines = entry.get("total_lines")
        if not isinstance(want_lines, int) or lines(path) != want_lines:
            errs.append(f"skill {name}: total_lines 与磁盘行数不符（{want_lines} vs {lines(path)}）")

    assets = ctx.get("materials") or {}
    images = assets.get("images") or []
    if not images:
        errs.append("assets.images: 一张图都没记录")
    for i, img in enumerate(images, 1):
        rel = img.get("path") if isinstance(img, dict) else None
        path = _check_hash(root, rel, img.get("sha256") if isinstance(img, dict) else None,
                           f"image {rel or i}", errs)
        if path is None:
            continue
        if img.get("inspected") is not True:
            errs.append(f"image {rel}: inspected != true")
        if len(str(img.get("what_i_saw") or "").strip()) < MIN_NOTE:
            errs.append(f"image {rel}: what_i_saw 太短，等于没看（要写清图里实际有什么）")

    # route-units/v2: always-required materials + task_type-conditional ones.
    # A silent choreography is a legal task; requiring audio/lyrics for it would
    # block a lawful design before it starts.
    material_spec = spec.get("materials") or {}
    if not isinstance(material_spec, dict):
        errs.append(f"materials: route {route!r} 的路线表缺 always/conditional 结构")
        material_spec = {}
    task_type = ctx.get("task_type")
    known_types = (registry_meta.get("task_types") or {}).get(route) or []
    if task_type and known_types and task_type not in known_types:
        errs.append(f"task_type={task_type!r} 不在 route {route!r} 的类型表 {known_types}")
    conditional_table = material_spec.get("conditional") or {}
    conditional = conditional_table.get(task_type)
    # An empty conditional table means this route has no task-type-specific
    # materials; only always-applies materials are required.
    if task_type and conditional_table and conditional is None:
        errs.append(f"task_type={task_type!r} 在 route-units.json 中没有对应的 conditional 物料表")
        conditional = []
    specs = list(material_spec.get("always") or []) + list(conditional or [])

    audio = assets.get("audio") or {}
    if "audio" in specs:
        if not audio:
            errs.append("assets.audio: 未记录")
        else:
            if audio.get("path"):
                _check_hash(root, audio["path"], audio.get("sha256"), "audio", errs)
            if audio.get("listened") is not True:
                errs.append("audio: listened != true")
            if len(str(audio.get("what_i_heard") or "").strip()) < MIN_NOTE:
                errs.append("audio: what_i_heard 太短，等于没听")

    for key in specs:
        if key in ("images", "audio", "user_constraints", "execution"):
            continue
        entry = assets.get(key)
        if isinstance(entry, list):
            if not entry:
                errs.append(f"materials.{key}: 未记录")
            for j, item in enumerate(entry, 1):
                if isinstance(item, dict) and item.get("path"):
                    _check_hash(root, item["path"], item.get("sha256"), f"{key}[{j}]", errs)
                elif isinstance(item, dict) and item.get("observed") is not True:
                    # source videos must be inspected individually, not merely registered
                    errs.append(f"materials.{key}[{j}]: 缺 path 且没有 observed 记录")
                else:
                    errs.append(f"materials.{key}[{j}]: 缺 path")
            continue
        if not entry:
            errs.append(f"materials.{key}: 未记录")
        elif not isinstance(entry, dict) or not entry.get("path"):
            errs.append(f"materials.{key}: 缺 path")
        else:
            _check_hash(root, entry["path"], entry.get("sha256"), key, errs)

    # P1: knowledge injection must leave evidence, not just a registered file.
    # Scripts check presence/non-emptiness/validator existence; whether the
    # library entry was understood is an AI review question.
    knowledge = registry_meta.get("knowledge_evidence") or {}
    evidence = knowledge.get(route)
    if evidence:
        ev_rel = evidence.get("trace")
        ev_paths = []
        if ev_rel:
            base = Path(ev_rel)
            p = base if base.is_absolute() else root / base
            if p.is_dir():
                ev_paths = [f for f in p.iterdir() if f.is_file()]
                if not ev_paths:
                    errs.append(f"knowledge.{route}: {ev_rel} 目录为空，没有逐项证据")
            elif p.is_file():
                ev_paths = [p]
            else:
                errs.append(f"knowledge.{route}: 缺 {ev_rel}（专业知识注入证据）")
        for f in ev_paths[:1]:
            try:
                if len(f.read_text(encoding="utf-8", errors="ignore").strip()) < MIN_NOTE:
                    errs.append(f"knowledge.{route}: {f.name} 内容过短，等于没注入")
            except OSError:
                errs.append(f"knowledge.{route}: {f.name} 读不出")
        validator = evidence.get("validator")
        if validator and not (Path(__file__).resolve().parent.parent / validator).exists():
            errs.append(f"knowledge.{route}: 登记的校验器 {validator} 不存在")
        # declared knowledge entries in the manifest must point at real files
        declared = assets.get("knowledge") or []
        if isinstance(declared, dict):
            declared = list(declared.values())
        for i, item in enumerate(declared, 1):
            if isinstance(item, dict) and item.get("path"):
                _check_hash(root, item["path"], item.get("sha256"), f"knowledge[{i}]", errs)
            elif not isinstance(item, dict) or not item.get("text"):
                errs.append(f"knowledge[{i}]: 既无 path 也无 text")

    constraints = assets.get("user_constraints") or []
    if not constraints:
        errs.append("user_constraints: 未记录用户明确约束")
    for item in constraints:
        if not isinstance(item, dict) or not item.get("text"):
            errs.append("user_constraints: 有空条目")

    # execution has ONE location: top level. It is listed in route materials
    # only to mark it required for that task type.
    execution = ctx.get("execution") or {}
    needs_execution = "execution" in specs
    if needs_execution or execution:
        if not isinstance(execution, dict) or not execution.get("engine"):
            errs.append("execution: 缺 engine（真实执行引擎必须在设计前确定）")
        else:
            workflow = execution.get("workflow")
            if workflow:
                _check_hash(root, workflow.get("path") if isinstance(workflow, dict) else None,
                            workflow.get("sha256") if isinstance(workflow, dict) else None,
                            "execution.workflow", errs)
            elif execution.get("engine") not in ("none", "not_required"):
                errs.append("execution: 缺 workflow 或 capability 证据")
            caps = execution.get("capabilities") or []
            if not caps:
                errs.append("execution.capabilities: 未记录实际能力（营销页/模型名不算证据）")


def _check_design(ctx: dict, spec: dict, registry_meta: dict, root: Path, errs: list[str]) -> None:
    design = ctx.get("design") or {}
    plans = registry_meta.get("plan_contracts") or {}
    for key in spec.get("design") or []:
        entry = design.get(key) or {}
        default = (plans.get(key) or {}).get("path")
        rel = entry.get("path") or default
        if not rel:
            errs.append(f"design.{key}: 未生成（也没有默认路径）")
            continue
        if entry.get("path") and default:
            declared = Path(entry["path"])
            if not declared.is_absolute():
                declared = root / declared
            if declared.resolve() != (root / default).resolve():
                errs.append(f"design.{key}: 路径 {entry['path']!r} 与路线表默认 {default!r} 不一致")
        path = _check_hash(root, rel, entry.get("sha256"), f"design.{key}", errs)
        if path is not None and entry.get("path") is None:
            errs.append(f"design.{key}: 只找到默认路径文件，manifest 里未记录（请补 path 与 sha256）")
        contract = plans.get(key) or {}
        if contract.get("validator"):
            rel_validator = contract["validator"].split()[0]
            if not (Path(__file__).resolve().parent.parent / rel_validator).exists():
                errs.append(f"design.{key}: 路线表登记的校验器 {rel_validator} 不存在")

    gate = (ctx.get("gate") or {}).get("contract") or {}
    if gate.get("status") != "CONTRACT_PASS":
        errs.append(f"gate.contract: status={gate.get('status')!r}，必须是 CONTRACT_PASS")
    gate_file = gate.get("file")
    if gate_file:
        gp = Path(gate_file)
        if not gp.is_absolute():
            gp = root / gp
        if not gp.is_file():
            errs.append(f"gate.contract.file: {gate_file} 不存在")
        else:
            try:
                payload = json.loads(gp.read_text(encoding="utf-8")) or {}
            except Exception as exc:  # noqa: BLE001
                payload = {}
                errs.append(f"gate.contract.file: 读不出（{exc}）")
            state = payload.get("state") or (payload.get("contract") or {}).get("state")
            if state is None:
                errs.append(f"gate.contract.file: {gate_file} 里没有 state/contract.state，不能当合同通过证据")
            elif state != "CONTRACT_PASS":
                errs.append(f"gate.contract.file: state={state!r}，与 manifest 声明的 CONTRACT_PASS 不符")


def check(root: Path, phase: str = "context") -> tuple[bool, list[str]]:
    if phase not in ("context", "design"):
        raise SystemExit(f"未知阶段 {phase!r}：只接受 context 或 design")
    errs: list[str] = []
    ctx_path = root / "task" / "creative_context.json"
    if not ctx_path.is_file():
        return False, ["缺 task/creative_context.json：输入完整性没有记录，视为未注入"]
    try:
        ctx = json.loads(ctx_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return False, [f"creative_context.json 不是合法 JSON: {exc}"]
    route = ctx.get("route")
    try:
        registry_meta = load_registry(root)
    except SystemExit as exc:
        return False, [str(exc)]
    registry = registry_meta.get("routes") or {}
    if route not in registry:
        return False, [f"route={route!r} 不在 route-units.json（dance/drama/motion_transfer/galgame）"]
    spec = registry[route]

    _check_context(ctx, route, spec, registry_meta, root, errs)
    if phase == "design":
        _check_design(ctx, spec, registry_meta, root, errs)
    return (not errs), errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Creative context gates (two phases)")
    ap.add_argument("root", help="项目根目录")
    ap.add_argument("--phase", choices=("context", "design"), default="context",
                    help="context=设计前输入门；design=整体设计后合同门")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args(argv)

    root = Path(args.root).expanduser().resolve()
    ok, errs = check(root, args.phase)
    label = "CONTEXT-READY" if args.phase == "context" else "DESIGN-CONTRACT-PASS"
    if args.as_json:
        print(json.dumps({"phase": args.phase, "status": "PASS" if ok else "FAIL",
                          "errors": errs,
                          "checked_at": datetime.now().astimezone().isoformat(timespec="seconds")},
                         ensure_ascii=False, indent=2))
    elif ok:
        print(f"{label} OK " + ("可以进入整体设计" if args.phase == "context"
                                else "可以编译母稿并拆分执行任务"))
    else:
        print(f"{label} FAIL")
        for e in errs:
            print("  - " + e)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
