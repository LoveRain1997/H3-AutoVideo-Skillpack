#!/usr/bin/env python3
"""Workflow Profile 只读校验器（workflow-profile/v1）。

纯静态：只读文件、算哈希、校验 schema/ID 引用/证据门槛/职责边界。
**不启动 ComfyUI / Tela、不提交生成、不占 GPU。**

校验层：
  schema      Profile/Strategy 合同符合各自 schema
  artifact    source/executable 文件存在；sha256 与磁盘一致（PENDING_* 如实报未定）
  reference   model profile / DICI capability / recipe / strategy ID 真实存在
  signature   通用图签名算法版本与占位符状态（canonical_workflow_graph v1 未落地→报未定）
  evidence    证据等级分层；静态通过不得冒充 runtime/visual；candidate 不得当 active 用
  boundary    Windowed 不建独立 Profile；AddGuide 是 Strategy+Recipe；Capability/Profile 不混

用法：
  python tools/workflow_profile.py list
  python tools/workflow_profile.py check [--strict]
  python tools/workflow_profile.py show --id cf.h3.ref2va.standard
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROFILE_DIR = REPO / "profiles" / "workflows"
STRATEGY_DIR = REPO / "profiles" / "strategies"
PROFILE_SCHEMA = REPO / "core" / "schemas" / "workflow-profile.schema.json"
CATALOG = REPO / "core" / "abstraction" / "capability-catalog.json"
MODELS = REPO / "references" / "model-profiles" / "catalog.json"
RECIPES = REPO / "skills" / "python-script-generator" / "references" / "workflow-recipes.md"

LEVELS = ("documented", "static_verified", "build_verified",
          "runtime_verified", "visual_verified", "unknown")
STRATEGY_SCHEMA = REPO / "core" / "schemas" / "execution-strategy.schema.json"


def known_strategy_ids() -> set[str]:
    """策略文件是事实源，不再硬编码 STRATEGY_LEVELS 常量。"""
    return {_load(p).get("id") for p in STRATEGY_DIR.glob("*.json")
            if _load(p).get("id")}


PENDING = re.compile(r"^PENDING")


class ProfileError(ValueError):
    pass


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def list_profiles() -> dict:
    profiles = [_load(p) for p in sorted(PROFILE_DIR.glob("*.json"))]
    strategies = [_load(p) for p in sorted(STRATEGY_DIR.glob("*.json"))]
    return {"profiles": profiles, "strategies": strategies}


def _known_ids() -> tuple[set[str], set[str], set[str]]:
    caps = {c["id"] for cat in _load(CATALOG).get("categories", [])
            for c in cat.get("capabilities", [])}
    models: set[str] = set()

    def walk(o):
        if isinstance(o, dict):
            v = o.get("id")
            if isinstance(v, str) and v:
                models.add(v)
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(_load(MODELS))
    recipes = set(re.findall(r"^### (R-\d+)：", RECIPES.read_text(encoding="utf-8"),
                             re.MULTILINE))
    return caps, models, recipes


def _check_evidence(ev: dict, label: str, errors: list[str], warnings: list[str]) -> None:
    for stage in ("static_analysis", "build", "runtime", "visual"):
        level = (ev.get(stage) or {}).get("level")
        if level not in LEVELS:
            errors.append(f"[evidence] {label}.{stage} 非法等级 {level!r}")
    # 分层不可越级：没有 build/runtime 证据却写 visual_verified
    if ev.get("visual", {}).get("level") == "visual_verified":
        if ev.get("runtime", {}).get("level") not in ("runtime_verified", "visual_verified"):
            errors.append(f"[evidence] {label} visual_verified 必须有 runtime_verified 前置")


def _downstream_of(graph: dict, nid: str) -> set[str]:
    """返回直接下游节点（任意输入槽引用了 nid 的节点）。"""
    out: set[str] = set()
    for oid, on in graph.items():
        for ref in (on.get("inputs") or {}).values():
            if isinstance(ref, list) and len(ref) >= 2 and str(ref[0]) == nid:
                out.add(oid)
    return out


def _chain_reachable(graph: dict, start: str, steps: list[str]) -> bool:
    """从 start 沿连线方向能否依次找到 steps 中的类（每步允许跨多层中间节点）。"""
    frontier = {start}
    for cls in steps:
        seen: set[str] = set()
        hit: set[str] = set()
        while frontier:
            nxt: set[str] = set()
            for src in frontier:
                for oid in _downstream_of(graph, src):
                    if oid in seen:
                        continue
                    seen.add(oid)
                    if graph[oid].get("class_type") == cls:
                        hit.add(oid)
                    else:
                        nxt.add(oid)
            frontier = nxt
        if not hit:
            return False
        frontier = hit
    return True


def _resolve_structural_path(graph: dict, candidates: list[str],
                             spath: str) -> list[str] | None:
    """用结构路径筛选候选节点（格式 `ClassA>ClassB>...`，沿连线**下游**方向）。

    路径是**筛选条件**，不改变定位目标：返回仍满足该下游类链的候选子集，
    因此解析结果始终是声明 `node_type` 的节点本身，不会漂移到路径终点。
    空路径或没有任何候选满足 → None（无法解析）。
    """
    steps = [s.strip() for s in spath.split(">") if s.strip()]
    if not steps:
        return None
    survivors = [c for c in candidates if _chain_reachable(graph, c, steps)]
    return sorted(survivors) if survivors else None


def _verify_binding_locator(pid: str, label: str, artifacts: dict,
                            binding: dict) -> tuple[list[str], list[str]]:
    """完整核验结构定位：真实文件 → 真实节点 → 真实字段 → 唯一性。

    失败信息带 Profile、IO 项、artifact 与具体原因，不只报 invalid binding。
    widget 未展开导致字段无法静态核验时降级为警告，不冒充已验证。
    """
    errors: list[str] = []
    warnings: list[str] = []
    ref = binding.get("artifact_ref")
    art = artifacts.get(ref)
    if (not art or not art.get("file")
            or art["file"].startswith("UPSTREAM_NOT_BUNDLED")
            or PENDING.match(art.get("sha256") or "")):
        return ([f"[binding] {label} artifact_ref={ref} 无真实产物可定位；"
                 "结构定位必须指向已存在且哈希已固定的产物"], warnings)
    try:
        from sigma_schedule import load_workflow  # noqa: PLC0415
        graph, _fmt = load_workflow(REPO / art["file"])
    except Exception as exc:  # noqa: BLE001
        return ([f"[binding] {label} 无法读取产物图核验定位：{exc}"], warnings)

    node_type = binding["locator"].get("node_type")
    field = binding["locator"].get("field")
    candidates = [nid for nid, n in graph.items()
                  if n.get("class_type") == node_type]
    if not candidates:
        return ([f"[binding] {label} artifact={ref} 图中不存在节点类型 {node_type}"],
                warnings)

    nid = binding["locator"].get("node_id")
    spath = binding["locator"].get("structural_path")
    if nid is not None:
        nid = str(nid)
        if nid not in graph:
            return ([f"[binding] {label} locator.node_id={nid} 不存在于 "
                     f"artifact={ref} 图中"], warnings)
        if graph[nid].get("class_type") != node_type:
            return ([f"[binding] {label} locator.node_id={nid} 实际类型 "
                     f"{graph[nid].get('class_type')} 与声明的 {node_type} 不符"],
                    warnings)
        candidates = [nid]
    if spath:
        resolved = _resolve_structural_path(graph, candidates, spath)
        if resolved is None:
            return ([f"[binding] {label} structural_path={spath!r} 无法解析"
                     f"（路径中断或格式错误）"], warnings)
        candidates = resolved

    if len(candidates) > 1:
        return ([f"[binding] {label} {node_type} 在 artifact={ref} 图中有 "
                 f"{len(candidates)} 个候选（{', '.join(sorted(candidates))}）；"
                 "结构定位歧义，必须带 node_id 或可解析的 structural_path"], warnings)
    node = graph[candidates[0]]
    inputs = node.get("inputs") or {}
    if field not in inputs:
        if "^widgets" in inputs:
            warnings.append(f"[binding] {label} 字段 {field!r} 无法在当前视图核验"
                            f"（节点 {candidates[0]} 的 widget 未展开）；不视为已验证")
            return errors, warnings
        return ([f"[binding] {label} 定位到的节点 {candidates[0]}（{node_type}）"
                 f"不存在输入字段 {field!r}"], warnings)
    return errors, warnings


def schema_errors(profile: dict) -> list[str]:
    """Schema 合法性；不合法时后续分段校验没有意义。"""
    pid = profile.get("id", "?")
    try:
        import jsonschema
        jsonschema.validate(profile, _load(PROFILE_SCHEMA))
    except Exception as exc:  # noqa: BLE001
        return [f"[schema] {pid}: {exc}"]
    return []


def artifact_errors(profile: dict, *, strict: bool = False
                    ) -> tuple[list[str], list[str]]:
    """产物真实性：文件存在 + 声明哈希与磁盘一致；PENDING 占位如实报。"""
    errors: list[str] = []
    warnings: list[str] = []
    pid = profile.get("id", "?")
    for kind in ("source", "executable"):
        art = (profile.get("artifacts") or {}).get(kind)
        if not art:
            if kind == "executable":
                warnings.append(f"[artifact] {pid} 无 executable 产物：源文件需派生后才可校验，"
                                "不得声称可执行图已验证")
            continue
        rel = art.get("file") or ""
        if rel.startswith("UPSTREAM_NOT_BUNDLED/"):
            msg = (f"[artifact] {pid}.{kind} 上游原件未随包：{rel}；"
                   "取得原件并派生后才能声明签名或验证结论")
            if profile.get("lifecycle") == "active" or strict:
                errors.append(msg)
            else:
                warnings.append(msg)
            continue
        p = REPO / rel
        if not p.is_file():
            errors.append(f"[artifact] {pid}.{kind} 文件不存在：{rel}")
            continue
        claim = art.get("sha256")
        if not claim or PENDING.match(claim):
            (errors if strict else warnings).append(
                f"[artifact] {pid}.{kind}.sha256 未定（PENDING）；文件存在但哈希未固定")
        elif claim != _sha(p):
            errors.append(f"[artifact] {pid}.{kind}.sha256 与磁盘不一致：{rel}")
    return errors, warnings


def signature_errors(profile: dict, *, strict: bool = False
                     ) -> tuple[list[str], list[str]]:
    """通用图签名状态：算法必须是 canonical_workflow_graph；PENDING 不算固定。"""
    errors: list[str] = []
    warnings: list[str] = []
    pid = profile.get("id", "?")
    sig = profile.get("signature") or {}
    if sig.get("algorithm") != "canonical_workflow_graph":
        errors.append(f"[signature] {pid} 算法必须是 canonical_workflow_graph")
    if PENDING.match(sig.get("value") or ""):
        (errors if strict else warnings).append(
            f"[signature] {pid} 通用图签名未定；canonical_workflow_graph 未定前"
            "不得据此校验工作流变更")
    # active Profile 必须有有效图签名：签名 PENDING = 图身份未固定，
    # 不得进入 Resolver 自动选择（candidate 草案可保留 PENDING）
    if profile.get("lifecycle") == "active" and PENDING.match(sig.get("value") or ""):
        errors.append(f"[signature] {pid} lifecycle=active 但图签名 PENDING；"
                      "active 前必须固定 canonical_workflow_graph 签名")
    return errors, warnings


def reference_errors(profile: dict, *, known_ids=None) -> list[str]:
    """引用完整性：Profile 引用的 Model/能力/Recipe/Strategy 必须真实存在。"""
    pid = profile.get("id", "?")
    caps, models, recipes = known_ids or _known_ids()
    errors: list[str] = []
    for mid in profile.get("model_compatibility", {}).get("profiles", []):
        if mid not in models:
            errors.append(f"[reference] {pid} Model Profile 不存在：{mid}")
    for cr in profile.get("capability_realization", []):
        if cr.get("capability_id") not in caps:
            errors.append(f"[reference] {pid} DICI 能力不存在：{cr.get('capability_id')}")
    for rid in profile.get("compatibility", {}).get("recipe_refs", []):
        if rid not in recipes:
            errors.append(f"[reference] {pid} Recipe 不存在：{rid}")
    strategies = known_strategy_ids()
    for sid in profile.get("compatibility", {}).get("execution_strategies", []):
        if sid not in strategies:
            errors.append(f"[reference] {pid} Strategy 非法或未在策略文件中定义：{sid}")
    return errors


def binding_errors(profile: dict) -> tuple[list[str], list[str]]:
    """Binding 交叉验证：必须指向真实产物，定位必须落到真实节点与字段。"""
    pid = profile.get("id", "?")
    errors: list[str] = []
    warnings: list[str] = []
    artifacts = profile.get("artifacts") or {}
    for io in ("inputs", "outputs"):
        for item in ((profile.get("interface") or {}).get(io) or []):
            b = item.get("binding")
            if not b:
                continue
            label = f"{pid}.{item.get('id', '?')}"
            if "node_id" in b:
                # 旧式精确绑定（schema 强制 expected_artifact_sha256 非空 64 hex）
                want = b.get("expected_artifact_sha256") or ""
                src_sha = (artifacts.get("source") or {}).get("sha256") or ""
                if not want:
                    errors.append(f"[binding] {label} expected_artifact_sha256 缺失；"
                                  "node_id 绑定必须受产物哈希约束")
                elif not src_sha:
                    errors.append(f"[binding] {label} 无法核验：source 产物哈希未定")
                elif want != src_sha:
                    errors.append(f"[binding] {label} expected_artifact_sha256 "
                                  f"与 source 产物哈希不符")
            elif b.get("locator"):
                be, bw = _verify_binding_locator(pid, label, artifacts, b)
                errors += be
                warnings += bw
    return errors, warnings


def lifecycle_evidence_errors(profile: dict) -> list[str]:
    """active 的执行证据门槛：build/runtime 必须是已知等级，不得停在 unknown。"""
    if profile.get("lifecycle") != "active":
        return []
    pid = profile.get("id", "?")
    ev = profile.get("evidence") or {}
    if any((ev.get(s) or {}).get("level") == "unknown"
           for s in ("build", "runtime")):
        return [f"[evidence] {pid} lifecycle=active 但 build/runtime 证据未定"]
    return []


def check_profile(profile: dict, *, strict: bool = False) -> tuple[list[str], list[str]]:
    """校验单个 Profile，返回 (errors, warnings)。strict 把 PENDING 视为 error。"""
    errors = schema_errors(profile)
    if errors:
        return errors, []
    warnings: list[str] = []
    pid = profile.get("id", "?")
    caps, models, recipes = _known_ids()

    e, w = artifact_errors(profile, strict=strict)
    errors += e
    warnings += w

    e, w = signature_errors(profile, strict=strict)
    errors += e
    warnings += w

    errors += reference_errors(profile, known_ids=(caps, models, recipes))

    _check_evidence(profile.get("evidence") or {}, pid, errors, warnings)

    e, w = binding_errors(profile)
    errors += e
    warnings += w

    # 职责边界
    if "windowed" in pid.lower():
        errors.append(f"[boundary] {pid} Windowed 是 Execution Strategy，不应是 Profile；"
                      "除非有独立拓扑/接口证据")
    if "addguide" in pid.lower():
        errors.append(f"[boundary] {pid} AddGuide 是 Strategy + Recipe，不应是独立 Profile；"
                      "除非形成独立可执行图")

    errors += lifecycle_evidence_errors(profile)
    return errors, warnings


def execution_eligibility(profile: dict) -> list[str]:
    """执行资格（Resolver 准入）：Profile 能否被自动选择并真正执行。

    与 check_profile 同源——复用同一批分段校验函数，只取与执行资格相关的部分：
    Schema、产物真实性、图签名状态、Binding 可定位、active 证据门槛。
    不做全库引用扫描（Model/Recipe/Capability 存在性由 Resolver 自己的硬条件与
    引用校验负责），避免重复扫描与耦合。

    返回空列表 = 具备执行资格；非空 = 逐条拒绝原因（调用方必须显式拒绝该候选，
    不得静默改选其他 Profile）。
    """
    errors = schema_errors(profile)
    if errors:
        return errors
    active = profile.get("lifecycle") == "active"
    # 产物：执行资格要求文件存在且声明哈希与磁盘一致；active 不接受 PENDING 占位
    e, _ = artifact_errors(profile, strict=active)
    errors += e
    e, w = signature_errors(profile, strict=active)
    errors += e
    if not active:
        # candidate 的 PENDING 签名只是草案事实；只有 active 才构成不准入
        errors += [x for x in w if "lifecycle=active" in x]
    e, _ = binding_errors(profile)
    errors += e
    errors += lifecycle_evidence_errors(profile)
    return errors


def check_all(*, strict: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    for p in sorted(PROFILE_DIR.glob("*.json")):
        e, w = check_profile(_load(p), strict=strict)
        errors += e
        warnings += w
    schema = _load(STRATEGY_SCHEMA)
    import jsonschema
    caps, models, recipes = _known_ids()
    # ID 唯一性：两份策略文件声明同一 ID = 身份冲突，必须报错（P1）
    all_ids: list[str] = []
    for p in sorted(STRATEGY_DIR.glob("*.json")):
        s = _load(p)
        errs = list(jsonschema.Draft202012Validator(schema).iter_errors(s))
        for e in errs:
            errors.append(f"[schema] {p.name}: {e.message}")
        sid = s.get("id")
        if not sid:
            errors.append(f"[reference] {p.name} Strategy ID 缺失")
        else:
            all_ids.append(sid)
            # 文件名必须与 id 一致：Resolver 按 {id}.json 查找，不一致 = 静默找不到
            if p.stem != sid:
                errors.append(f"[reference] {p.name} 文件名与策略 id 不一致："
                              f"{p.stem} != {sid}")
        # 引用一致性：requirements 中引用的实体必须真实存在
        req = s.get("requirements") or {}
        for mid in req.get("workflow_profile") or []:
            if not (PROFILE_DIR / f"{mid}.json").is_file():
                errors.append(f"[reference] {p.name} 引用 Profile 不存在：{mid}")
        for rid in req.get("recipes") or []:
            if rid not in recipes:
                errors.append(f"[reference] {p.name} 引用 Recipe 不存在：{rid}")
        for eng in req.get("engine") or []:
            if eng not in ("comfyui", "tela"):
                errors.append(f"[reference] {p.name} 引用引擎非法：{eng}")
    dupes = {i for i in all_ids if all_ids.count(i) > 1}
    for d in sorted(dupes):
        errors.append(f"[reference] Strategy ID 重复定义：{d}"
                      f"（{all_ids.count(d)} 份文件声明同一 ID）")
    # lifecycle 不是 active 的策略不能自动执行（Resolver 负责阻断，这里只提示）
    for p in sorted(STRATEGY_DIR.glob("*.json")):
        s = _load(p)
        if s.get("lifecycle") != "active":
            warnings.append(f"[lifecycle] {s.get('id')} 非 active，Resolver 将拒绝自动选择")
    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Workflow Profile 只读校验")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(func=lambda a: _print_list())
    chk = sub.add_parser("check")
    chk.add_argument("--strict", action="store_true")
    chk.set_defaults(func=lambda a: _print_check(strict=a.strict))
    sh = sub.add_parser("show")
    sh.add_argument("--id", required=True)
    sh.set_defaults(func=lambda a: _show(a.id))
    args = ap.parse_args(argv)
    return args.func(args)


def _print_list() -> int:
    d = list_profiles()
    for kind in ("profiles", "strategies"):
        print(f"{kind} ({len(d[kind])}):")
        for x in d[kind]:
            print(f"  {x.get('id')}  rev={x.get('revision', '-')}  "
                  f"lifecycle={x.get('lifecycle', '-')}")
    return 0


def _print_check(strict: bool) -> int:
    errors, warnings = check_all(strict=strict)
    print(json.dumps({"ok": not errors, "errors": errors, "warnings": warnings,
                      "strict": strict}, ensure_ascii=False, indent=1))
    return 1 if errors else 0


def _show(pid: str) -> int:
    for p in sorted(PROFILE_DIR.glob("*.json")):
        d = _load(p)
        if d.get("id") == pid:
            print(json.dumps(d, ensure_ascii=False, indent=1))
            return 0
    for p in sorted(STRATEGY_DIR.glob("*.json")):
        d = _load(p)
        if d.get("id") == pid:
            print(json.dumps(d, ensure_ascii=False, indent=1))
            return 0
    print(f"not found: {pid}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
