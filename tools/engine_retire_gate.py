# -*- coding: utf-8 -*-
"""引擎退役门禁：把「ComfyUI 是否可以从执行引擎降为只读兼容层」变成可判定、可复核的机械结论。

这条门禁只回答一个问题：三项证据是否齐备、未过期、且全部通过。
它不评价生成质量，不推断业务好坏，不启动任何模型。三态退出码沿用 contract-protocol：
PASS=0 / BLOCKED=1 / NOT_RUN=3 / 用法错误=2；NOT_RUN 永远不是 PASS。

三项证据（缺一项即 RETIRE_NOT_RUN，不允许推进）：
  business_regression  所有业务覆盖点在新引擎下回归通过（读外部矩阵结果，不自己跑）
  legacy_import        旧引擎工程能派生为目标引擎视图并通过校验（在副本上做，不污染源工程）
  backup_restore       工程可备份、可还原，且还原后每个文件校验和与清单一致

用法：
    python tools/engine_retire_gate.py status  --project <工程> [--json]
    python tools/engine_retire_gate.py evidence --project <工程> --kind business_regression \
        --matrix <matrix-result.json> [--matrix ...] [--require dance:full_mv,drama:single]
    python tools/engine_retire_gate.py evidence --project <工程> --kind legacy_import \
        --source <旧工程目录> [--from comfyui] [--to tela]
    python tools/engine_retire_gate.py evidence --project <工程> --kind backup_restore [--archive <zip>]
    python tools/engine_retire_gate.py check   --project <工程> [--to converge|retired] [--json] [--no-write]
    python tools/engine_retire_gate.py stage   --project <工程> --to converge|retired [--confirmed] [--json]
    python tools/engine_retire_gate.py stage   --project <工程> --to parallel --rollback --reason "..."

退出码：
  0 RETIRE_PASS        1 RETIRE_BLOCKED        3 RETIRE_NOT_RUN        2 用法错误
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

POLICY_NAME = "engine-policy.json"
EVID_DIR = Path("task") / "engine-retirement"
STATUS_NAME = "gate-status.json"
SCHEMA_RESULT = "engine-retirement-result/v1"
SCHEMA_EVIDENCE = "engine-retirement-evidence/v1"

STAGES = ("parallel", "converge", "retired")
ORDER = {s: i for i, s in enumerate(STAGES)}

# 业务覆盖点 = core/quality/engine-retirement.md §3 的「路线 × 交付形态」，7 个。
# 该文件是唯一权威：drama 必须同时覆盖单集与系列（系列缺集、虚报完成这类问题一旦
# 在退役后才暴露，就没有旧引擎兜底了）。
# 《Tela能力迁移-开发思路》P3 的四条业务线是迁移目标，不是退役门禁的全部覆盖点；
# 拿粗口径替换细口径就是放松门禁 —— 2026-12-11 曾据此误收窄到 4 项，已纠正。
DEFAULT_REQUIRED = (
    "dance:full_mv",
    "drama:single",
    "drama:series",
    "motion_transfer:full",
    "galgame:full",
    "image_only:image",
    "design_only:design",
)

EVIDENCE_KINDS = ("business_regression", "legacy_import", "backup_restore")

# 证据项 → (错误码, 修复动作)
FAIL_CODES = {
    "business_regression": ("E_RETIRE_BUSINESS_INCOMPLETE",
                            "补齐未通过或未覆盖的业务线，重新生成矩阵结果后再次采集"),
    "legacy_import": ("E_RETIRE_LEGACY_BROKEN",
                      "修复旧工程派生失败项（工作流/配置/连续性），重新采集"),
    "backup_restore": ("E_RETIRE_BACKUP_BROKEN",
                       "修复备份或还原差异，确认每个文件校验和一致后重新采集"),
}
MISSING_CODES = {
    "business_regression": ("E_RETIRE_EVIDENCE_MISSING", "先采集 business_regression 证据"),
    "legacy_import": ("E_RETIRE_EVIDENCE_MISSING", "先采集 legacy_import 证据"),
    "backup_restore": ("E_RETIRE_EVIDENCE_MISSING", "先采集 backup_restore 证据"),
}

NEXT_PROCEED = "PROCEED_TO_RETIRE"
NEXT_REPAIR = "REPAIR_AND_RERUN"
NEXT_DEPS = "RESOLVE_DEPENDENCIES"

EXIT = {"RETIRE_PASS": 0, "RETIRE_BLOCKED": 1, "RETIRE_NOT_RUN": 3}


class GateError(RuntimeError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def log(msg: str) -> None:
    print(f"[retire] {msg}", file=sys.stderr, flush=True)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json_atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_gate_metadata(rel: str) -> bool:
    """门禁自己写入的元数据：不能作为「业务内容可还原」的证明输入。"""
    r = str(rel).replace("\\", "/").lstrip("./")
    return r.startswith(EVID_DIR.as_posix() + "/")


# ---------------------------------------------------------------- 策略读写
def policy_path(project: Path) -> Path:
    return project / POLICY_NAME


def load_policy(project: Path) -> dict:
    # 没有 engine-policy.json 时的解读：parallel + tela。
    # 迁移完成后 Tela 是主引擎，缺省必须指向它，否则「CF 退役」只在一个工程里成立，
    # 新工程/无策略工程仍被当成 CF 工程。stage 仍是 parallel（不拦执行），
    # 旧 CF 工程要在自己的 engine-policy.json 里显式写 default_engine=comfyui。
    doc = read_json(policy_path(project))
    if not isinstance(doc, dict):
        return {"schema": "engine-policy/v1", "stage": "parallel",
                "default_engine": "tela", "history": []}
    doc.setdefault("schema", "engine-policy/v1")
    doc.setdefault("stage", "parallel")
    doc.setdefault("default_engine", "tela")
    doc.setdefault("history", [])
    return doc


def save_policy(project: Path, doc: dict) -> None:
    doc["updated_at"] = now()
    write_json_atomic(policy_path(project), doc)


# ---------------------------------------------------------------- 证据
def evidence_path(project: Path, kind: str) -> Path:
    return project / EVID_DIR / f"evidence-{kind}.json"


def _rel_or_abs(path: Path, project: Path) -> str:
    """工程内文件存相对路径（工程搬家后证据仍可复核），工程外存绝对路径。"""
    p = path.resolve()
    try:
        return p.relative_to(project.resolve()).as_posix()
    except ValueError:
        return str(p)


def _resolve_input(raw: str, project: Path) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (project / p)


def _inputs_digest(inputs: list[Path], project: Path) -> list[dict]:
    rows = []
    for p in inputs:
        p = p.resolve()
        rows.append({"path": _rel_or_abs(p, project),
                     "sha256": sha256_file(p) if p.is_file() else None,
                     "exists": p.is_file()})
    return rows


def save_evidence(project: Path, kind: str, passed: bool, coverage: list[str],
                  detail: dict, inputs: list[Path]) -> dict:
    doc = {
        "schema": SCHEMA_EVIDENCE,
        "kind": kind,
        "generated_at": now(),
        "passed": bool(passed),
        "coverage": coverage,
        "inputs": _inputs_digest(inputs, project),
        "detail": detail,
    }
    write_json_atomic(evidence_path(project, kind), doc)
    return doc


def _input_drift(doc: dict, project: Path) -> list[str]:
    """证据的输入在采集之后被改动 → 证据过期，不能再用。"""
    drift = []
    for row in doc.get("inputs") or []:
        p = _resolve_input(str(row.get("path") or ""), project)
        want = row.get("sha256")
        if not p.is_file():
            drift.append(f"输入已不存在：{row.get('path')}")
        elif want and sha256_file(p) != want:
            drift.append(f"输入在采集后被改动：{row.get('path')}")
    return drift


# ---------------------------------------------------------------- 证据采集
def collect_business_regression(project: Path, matrices: list[Path],
                                required: tuple[str, ...]) -> dict:
    """只读外部矩阵结果；门禁自己绝不启动模型。

    判定只认两类明确信号，宁缺毋滥：
    - `ok` 必须**显式为 true**。缺字段不等于通过——默认通过就是假绿口子，
      一份只写了用例名、没写结论的清单不能拿来退役引擎。
    - `run` 显式为 false（或 `ran` 为 false）视为没有真跑，同样不算通过。
      「槽位存在」不能冒充「业务跑通」。
    """
    covered: set[str] = set()
    failed: list[str] = []
    unverified: list[str] = []
    seen: list[str] = []
    for path in matrices:
        doc = read_json(path)
        if not isinstance(doc, dict):
            raise GateError(f"矩阵结果不是合法 JSON 对象：{path}")
        seen.append(str(path.resolve()))
        for case in doc.get("cases") or doc.get("coverage") or []:
            name = case.get("name") if isinstance(case, dict) else str(case)
            if not name:
                continue
            if not isinstance(case, dict):
                # 纯字符串条目没有结论，只能算「提到过」，不能算通过
                unverified.append(str(name))
                covered.add(str(name))
                continue
            ran = case.get("run", case.get("ran", True))
            ok = case.get("ok")
            covered.add(str(name))
            if ok is False:
                failed.append(str(name))
            elif ok is not True:
                unverified.append(str(name))
            elif ran is False:
                unverified.append(str(name))
    missing = [r for r in required if r not in covered]
    passed = not failed and not unverified and not missing
    detail = {
        "matrix_files": seen,
        "required": list(required),
        "covered": sorted(covered),
        "missing": missing,
        "failed": sorted(set(failed)),
        "unverified": sorted(set(unverified)),
        "rule": "ok 必须显式 true；run=false 或缺少 ok 一律不算通过",
    }
    return save_evidence(project, "business_regression", passed, sorted(covered),
                         detail, matrices)


def collect_legacy_import(project: Path, source: Path, from_engine: str,
                          to_engine: str) -> dict:
    """在源工程的副本上做派生与校验：不污染源工程，也不启动引擎。"""
    if not source.is_dir():
        raise GateError(f"旧工程目录不存在：{source}")
    import engine_views  # 延迟导入，便于单测替换

    tmp_root = Path(tempfile.mkdtemp(prefix="h3av-legacy-import-"))
    dst = tmp_root / "proj"
    try:
        shutil.copytree(
            source, dst,
            ignore=shutil.ignore_patterns(".git", ".engine-smoke", "__pycache__",
                                          "*.tmp", "output", "segments", "assets"),
        )
        detail: dict = {"source": str(source.resolve()), "from": from_engine, "to": to_engine}
        try:
            derive = engine_views.derive(dst, to_engine, REPO, force=True)
            detail["derive"] = {"ok": True, "detail": _brief(derive)}
        except Exception as exc:  # noqa: BLE001 — 派生失败本身就是证据
            detail["derive"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            return save_evidence(project, "legacy_import", False, [], detail,
                                 [source / "project.json"])

        val = engine_views.validate(dst, to_engine)
        ok = bool(val.get("ok"))
        detail["validate"] = {"ok": ok,
                              "issues": (val.get("issues") or [])[:20],
                              "warnings": (val.get("warnings") or [])[:10]}
        passed = detail["derive"]["ok"] and ok
        return save_evidence(project, "legacy_import", passed, [],
                             detail, [source / "project.json"])
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def collect_backup_restore(project: Path, archive: Path | None) -> dict:
    """备份 → 还原 → 逐文件校验和比对。全程只有 zip 与磁盘 I/O。"""
    import project_backup

    tmp_root = Path(tempfile.mkdtemp(prefix="h3av-backup-restore-"))
    try:
        if archive is None:
            out = tmp_root / "backup.zip"
            rep = project_backup.backup(project, out=str(out))
            archive = Path((rep or {}).get("backup") or out)
        archive = archive.resolve()
        if not archive.is_file():
            raise GateError(f"备份文件不存在：{archive}")

        info = project_backup.inspect(archive)
        manifest = (info or {}).get("manifest") or {}
        files = manifest.get("files") or []
        if not files:
            raise GateError("备份清单为空，无法证明可还原")

        target = tmp_root / "restored"
        res = project_backup.restore(archive, target, force=True)
        mismatched: list[str] = []
        missing: list[str] = []
        for row in files:
            rel = row.get("path")
            want = row.get("sha256")
            p = target / str(rel)
            if not p.is_file():
                missing.append(str(rel))
            elif want and sha256_file(p) != want:
                mismatched.append(str(rel))
        passed = bool(res.get("ok")) and not mismatched and not missing
        detail = {
            "archive": str(archive),
            "manifest_files": len(files),
            "restored": res.get("restored"),
            "missing": missing[:50],
            "mismatched": mismatched[:50],
            "excluded_from_inputs": [],
        }
        # 证据绑定「被备份的业务源文件」，不是临时 zip：zip 会被清理，
        # 而源文件才是「这份工程可以被完整还原」这句话真正的主语。
        # 同时必须排除门禁自己的元数据目录（证据与 gate-status 由本工具写入），
        # 否则每写一次状态就会让这份证据自证过期——自指死锁。
        source_inputs = []
        for row in files:
            rel = str(row.get("path") or "")
            if _is_gate_metadata(rel):
                detail["excluded_from_inputs"].append(rel)
                continue
            source_inputs.append(project / rel)
        if not source_inputs:
            raise GateError("备份里没有可证明业务内容的文件（只剩门禁元数据）")
        return save_evidence(project, "backup_restore", passed, [], detail, source_inputs)
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def _brief(obj) -> dict:
    if not isinstance(obj, dict):
        return {"value": str(obj)[:400]}
    keep = {}
    for k, v in obj.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            keep[k] = v
        elif isinstance(v, list):
            keep[k] = f"[{len(v)} items]"
        elif isinstance(v, dict):
            keep[k] = "{…}"
    return keep


# ---------------------------------------------------------------- 判定
def next_stage_of(stage: str) -> str | None:
    i = ORDER.get(stage, 0)
    return STAGES[i + 1] if i + 1 < len(STAGES) else None


def evaluate(project: Path, target: str, required: tuple[str, ...] = DEFAULT_REQUIRED) -> dict:
    policy = load_policy(project)
    checks = []
    missing: list[str] = []
    notes: list[dict] = []

    for kind in EVIDENCE_KINDS:
        path = evidence_path(project, kind)
        code_fail, _ = FAIL_CODES[kind]
        code_missing, _ = MISSING_CODES[kind]
        doc = read_json(path)

        if not isinstance(doc, dict):
            missing.append(kind)
            checks.append({"check_id": kind, "status": "NOT_RUN", "code": code_missing,
                           "detail": f"缺少证据文件：{path.relative_to(project).as_posix()}",
                           "evidence": path.relative_to(project).as_posix()})
            continue

        drift = _input_drift(doc, project)
        coverage = list(doc.get("coverage") or [])
        if drift:
            checks.append({"check_id": kind, "status": "FAIL", "code": "E_RETIRE_EVIDENCE_STALE",
                           "detail": "；".join(drift[:5]),
                           "evidence": path.relative_to(project).as_posix(),
                           "covered": coverage})
            continue

        if not doc.get("passed"):
            detail = doc.get("detail") or {}
            reason = ""
            if kind == "business_regression":
                miss = detail.get("missing") or []
                fail = detail.get("failed") or []
                unv = detail.get("unverified") or []
                bits = []
                if miss:
                    bits.append("未覆盖：" + "、".join(miss))
                if fail:
                    bits.append("未通过：" + "、".join(fail))
                if unv:
                    bits.append("无有效结论（未真跑或未给 ok）：" + "、".join(unv))
                reason = "；".join(bits)
            checks.append({"check_id": kind, "status": "FAIL", "code": code_fail,
                           "detail": reason or "证据为失败结论",
                           "evidence": path.relative_to(project).as_posix(),
                           "covered": coverage})
            continue

        if kind == "business_regression":
            uncovered = [r for r in required if r not in coverage]
            if uncovered:
                checks.append({"check_id": kind, "status": "FAIL",
                               "code": "E_RETIRE_BUSINESS_INCOMPLETE",
                               "detail": "业务覆盖点不足：" + "、".join(uncovered),
                               "evidence": path.relative_to(project).as_posix(),
                               "covered": coverage})
                continue

        checks.append({"check_id": kind, "status": "PASS",
                       "evidence": path.relative_to(project).as_posix(),
                       "covered": coverage})

    if missing:
        state = "RETIRE_NOT_RUN"
        action = NEXT_DEPS
    elif any(c["status"] == "FAIL" for c in checks):
        state = "RETIRE_BLOCKED"
        action = NEXT_REPAIR
    else:
        state = "RETIRE_PASS"
        action = NEXT_PROCEED

    if policy.get("stage") == target:
        notes.append({"code": "N_ALREADY_AT_STAGE", "message": f"策略已处于 {target} 阶段"})

    return {
        "schema_version": SCHEMA_RESULT,
        "project": str(project),
        "policy_stage": policy.get("stage"),
        "target_stage": target,
        "state": state,
        "checks": checks,
        "missing_evidence": missing,
        "next_action": action,
        "notes": notes,
        "generated_by": "tools/engine_retire_gate.py",
        "generated_at": now(),
        "statement": "引擎退役结论只由三项证据决定；缺证据不等于通过，本工具不评价生成质量。",
    }


# ---------------------------------------------------------------- 执行层守卫
def project_engine(project: Path) -> str:
    """工程当前用于执行生成的引擎。与 engine_views 的判定保持一致。"""
    pj = read_json(project / "project.json") or {}
    engine = str(pj.get("engine") or "").strip().lower()
    if engine in ("comfyui", "tela"):
        return engine
    return "comfyui"


def enforce(project: Path, *, allow_legacy: bool = False) -> dict:
    """执行许可守卫：engine-policy 说这个引擎现在还能不能干活。

    这是「退役」产生实际约束的地方。没有它，retired 只是文档状态，
    build/run 照样能起 ComfyUI，等于没退役。
    """
    engine = project_engine(project)
    if not policy_path(project).is_file():
        # 没有策略文件的历史工程按 parallel 处理：不改变既有行为。
        return {"allowed": True, "stage": "parallel", "engine": engine,
                "code": "", "reason": "未声明 engine-policy，按 parallel 放行", "action": ""}

    policy = load_policy(project)
    stage = policy.get("stage") or "parallel"
    default = policy.get("default_engine") or "tela"
    retired = policy.get("retired_engines") or []

    if stage == "parallel":
        return {"allowed": True, "stage": stage, "engine": engine,
                "code": "", "reason": "parallel 阶段两个引擎都可执行", "action": ""}

    if stage == "converge":
        if engine == default:
            return {"allowed": True, "stage": stage, "engine": engine,
                    "code": "", "reason": f"{engine} 是默认引擎", "action": ""}
        if allow_legacy:
            return {"allowed": True, "stage": stage, "engine": engine,
                    "code": "N_LEGACY_ENGINE_ALLOWED",
                    "reason": f"{engine} 已不接新活，本次按显式放行继续旧工程", "action": ""}
        return {"allowed": False, "stage": stage, "engine": engine,
                "code": "E_ENGINE_NOT_PRIMARY",
                "reason": f"工程处于 converge 阶段，执行引擎 {engine} 不再接新活（默认 {default}）",
                "action": (f"改用默认引擎 {default}；仅当确需继续既有旧工程时加 --allow-legacy-engine；"
                           "或回退策略 engines retire stage --to parallel --rollback --reason ...")}

    # retired：退役引擎没有任何执行后门，只有回退策略才能恢复
    if engine in retired:
        return {"allowed": False, "stage": stage, "engine": engine,
                "code": "E_ENGINE_RETIRED",
                "reason": f"执行引擎 {engine} 已退役（retired_engines），不再执行任何生成",
                "action": ("改用默认引擎；确需恢复执行入口，执行 "
                           "engines retire stage --to converge --rollback --reason ...")}
    return {"allowed": True, "stage": stage, "engine": engine,
            "code": "", "reason": f"{engine} 未退役", "action": ""}


# ---------------------------------------------------------------- 命令
def cmd_status(a) -> int:
    project = Path(a.project).resolve()
    policy = load_policy(project)
    nxt = next_stage_of(policy.get("stage") or "parallel")
    doc = {"schema": "engine-retirement-status/v1", "project": str(project),
           "policy": policy, "next_stage": nxt,
           "evidence": {k: (evidence_path(project, k).is_file()) for k in EVIDENCE_KINDS}}
    if a.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        print(f"策略阶段：{policy.get('stage')}；默认引擎：{policy.get('default_engine')}")
        print(f"下一阶段：{nxt or '（已到终点）'}")
        for k in EVIDENCE_KINDS:
            mark = "有" if doc["evidence"][k] else "缺"
            print(f"  - {k}: {mark}")
    return 0


def cmd_evidence(a) -> int:
    project = Path(a.project).resolve()
    if not project.is_dir():
        raise GateError(f"不是目录：{project}")
    if a.kind == "business_regression":
        if not a.matrix:
            raise GateError("business_regression 需要至少一个 --matrix <结果.json>")
        required = tuple(x.strip() for x in (a.require or "").split(",") if x.strip()) \
            or DEFAULT_REQUIRED
        doc = collect_business_regression(project, [Path(m) for m in a.matrix], required)
    elif a.kind == "legacy_import":
        if not a.source:
            raise GateError("legacy_import 需要 --source <旧工程目录>")
        doc = collect_legacy_import(project, Path(a.source).resolve(),
                                    a.from_engine, a.to_engine)
    else:
        doc = collect_backup_restore(project, Path(a.archive).resolve() if a.archive else None)

    if a.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        print(f"证据 {a.kind}：{'PASS' if doc['passed'] else 'FAIL'} -> "
              f"{(project / EVID_DIR / f'evidence-{a.kind}.json').as_posix()}")
        if not doc["passed"]:
            print(json.dumps(doc.get("detail"), ensure_ascii=False, indent=2)[:2000])
    return 0 if doc["passed"] else 1


def cmd_check(a) -> int:
    project = Path(a.project).resolve()
    policy = load_policy(project)
    target = a.to or next_stage_of(policy.get("stage") or "parallel")
    if target is None:
        target = "retired"
    if target not in ("converge", "retired"):
        raise GateError(f"--to 只能是 converge / retired，收到 {target!r}")

    doc = evaluate(project, target)
    if not a.no_write:
        write_json_atomic(project / EVID_DIR / STATUS_NAME, doc)

    if a.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        log(f"{doc['state']}（{policy.get('stage')} -> {target}）NEXT_ACTION={doc['next_action']}")
        for c in doc["checks"]:
            mark = {"PASS": "PASS", "FAIL": "FAIL", "NOT_RUN": "NOT-RUN"}[c["status"]]
            line = f"  {mark:8} {c['check_id']}"
            if c.get("code"):
                line += f"  {c['code']}"
            if c.get("detail"):
                line += f"  — {c['detail']}"
            log(line)
        print(doc["state"])
    return EXIT[doc["state"]]


def cmd_stage(a) -> int:
    project = Path(a.project).resolve()
    policy = load_policy(project)
    current = policy.get("stage") or "parallel"
    target = a.to

    if target not in STAGES:
        raise GateError(f"--to 只能是 {STAGES}，收到 {target!r}")

    if a.rollback:
        if ORDER[target] >= ORDER[current]:
            raise GateError(f"回退只能向更低阶段：当前 {current}，请求 {target}")
        if not a.reason:
            raise GateError("回退必须给出 --reason")
        entry = {"at": now(), "from": current, "to": target, "by": "rollback",
                 "reason": a.reason, "evidence_state": "ROLLBACK"}
        policy["stage"] = target
        policy.pop("retired_engines", None)
        policy.setdefault("history", []).append(entry)
        if not a.no_write:
            save_policy(project, policy)
        out = {"ok": True, "from": current, "to": target, "by": "rollback"}
        print(json.dumps(out, ensure_ascii=False, indent=2) if a.json else
              f"已回退：{current} -> {target}（{a.reason}）")
        return 0

    # 前进：只能逐级，且必须门禁 PASS
    expected = next_stage_of(current)
    if expected is None:
        raise GateError(f"已处于终点阶段 {current}，没有更高阶段可推进")
    if ORDER[target] > ORDER[expected]:
        raise GateError(
            f"不允许越级：当前 {current}，只能推进到 {expected}，收到 {target}；"
            "分级推进是为了让每一级的证据各自独立成立")

    doc = evaluate(project, target)
    if not a.no_write:
        write_json_atomic(project / EVID_DIR / STATUS_NAME, doc)

    if doc["state"] != "RETIRE_PASS":
        if a.json:
            print(json.dumps(doc, ensure_ascii=False, indent=2))
        else:
            log(f"拒绝推进：{doc['state']}，NEXT_ACTION={doc['next_action']}")
            for c in doc["checks"]:
                if c["status"] != "PASS":
                    log(f"  {c['check_id']}: {c.get('code')} {c.get('detail', '')}")
            print(doc["state"])
        return EXIT[doc["state"]]

    if not a.confirmed:
        raise GateError("推进阶段会改变执行入口，必须显式 --confirmed")

    retired_engines = None
    if target == "retired":
        keep = policy.get("default_engine") or "tela"
        retire = getattr(a, "retire", None) or ("comfyui" if keep == "tela" else "tela")
        if retire == keep:
            raise GateError(
                f"不能退役默认引擎 {keep}：退役后工程没有可执行引擎。"
                f"要退役 {retire}，先把 engine-policy.json 的 default_engine 设为另一个引擎")
        retired_engines = [retire]

    entry = {"at": now(), "from": current, "to": target, "by": "gate",
             "evidence_state": doc["state"]}
    policy["stage"] = target
    if retired_engines:
        policy["retired_engines"] = retired_engines
    policy.setdefault("history", []).append(entry)
    if not a.no_write:
        save_policy(project, policy)
    out = {"ok": True, "from": current, "to": target, "state": doc["state"],
           "retired_engines": policy.get("retired_engines")}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"已推进：{current} -> {target}（证据 {doc['state']}）；退役引擎：{retired_engines or '无'}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="引擎退役门禁：三项证据齐备才允许降级执行引擎")
    sub = ap.add_subparsers(dest="command", required=True)

    s = sub.add_parser("status")
    s.add_argument("--project", required=True)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)

    e = sub.add_parser("evidence")
    e.add_argument("--project", required=True)
    e.add_argument("--kind", required=True, choices=EVIDENCE_KINDS)
    e.add_argument("--matrix", action="append", help="business_regression：矩阵结果 JSON，可多次")
    e.add_argument("--require", help="business_regression：要求的覆盖点，逗号分隔")
    e.add_argument("--source", help="legacy_import：旧工程目录")
    e.add_argument("--from", dest="from_engine", default="comfyui", choices=("comfyui", "tela"))
    e.add_argument("--to", dest="to_engine", default="tela", choices=("comfyui", "tela"))
    e.add_argument("--archive", help="backup_restore：已有备份 zip；省略则现场备份")
    e.add_argument("--json", action="store_true")
    e.set_defaults(func=cmd_evidence)

    c = sub.add_parser("check")
    c.add_argument("--project", required=True)
    c.add_argument("--to", choices=("converge", "retired"))
    c.add_argument("--no-write", action="store_true")
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_check)

    g = sub.add_parser("stage")
    g.add_argument("--project", required=True)
    g.add_argument("--to", required=True, choices=STAGES)
    g.add_argument("--retire", choices=("comfyui", "tela"),
                   help="retired 阶段要退役的引擎；默认取与 default_engine 相反的那个")
    g.add_argument("--rollback", action="store_true")
    g.add_argument("--reason")
    g.add_argument("--confirmed", action="store_true")
    g.add_argument("--no-write", action="store_true")
    g.add_argument("--json", action="store_true")
    g.set_defaults(func=cmd_stage)

    a = ap.parse_args(argv)
    try:
        return a.func(a)
    except GateError as exc:
        print(f"用法错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
