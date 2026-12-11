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
ENGINES = ("tela", "comfyui")
POLICY_SCHEMA_FILE = REPO / "core" / "schemas" / "engine-policy.schema.json"


def policy_path(project: Path) -> Path:
    return project / POLICY_NAME


def validate_policy(doc) -> list[str]:
    """严格校验策略合同。返回错误清单；空清单才是可用策略。

    为什么不能只靠 JSON Schema：schema 只能表达 `retired_engines` 存在，
    表达不了「必须恰好一个、且不能是默认引擎」。退役合法性的判断必须在这里做死，
    否则 retired 写成空列表时执行守卫会找不到要退役的引擎，等于放行。
    """
    if not isinstance(doc, dict):
        return [f"{POLICY_NAME} 顶层不是 JSON 对象"]
    errs: list[str] = []
    if doc.get("schema") != "engine-policy/v1":
        errs.append(f"schema 必须是 engine-policy/v1，收到 {doc.get('schema')!r}")
    stage = doc.get("stage")
    if stage not in STAGES:
        errs.append(f"stage 必须是 {list(STAGES)} 之一，收到 {stage!r}")
    default = doc.get("default_engine")
    if default not in ENGINES:
        errs.append(f"default_engine 必须是 {list(ENGINES)} 之一，收到 {default!r}")
    retired = doc.get("retired_engines", [])
    if not isinstance(retired, list) or any(x not in ENGINES for x in retired):
        errs.append(f"retired_engines 必须是 {list(ENGINES)} 的子集，收到 {retired!r}")
        retired = []
    elif len(set(retired)) != len(retired):
        errs.append(f"retired_engines 不能有重复项：{retired!r}")
    if stage == "retired":
        if len(retired) != 1:
            errs.append("retired 阶段 retired_engines 必须恰好包含一个引擎")
        elif default in retired:
            errs.append("retired 阶段不能把 default_engine 同时列为退役引擎（会让工程失去执行能力）")
    elif retired:
        errs.append(f"只有 retired 阶段才能声明 retired_engines，当前 stage={stage!r}")
    # 结构化合同之外再跑一遍 JSON Schema，兜住多余字段与类型错误
    schema_path = POLICY_SCHEMA_FILE
    if schema_path.is_file():
        try:
            import jsonschema
            jsonschema.validate(doc, read_json(schema_path) or {})
        except ImportError:
            pass
        except Exception as exc:  # noqa: BLE001 — schema 违规就是策略不可用
            errs.append(f"不满足 engine-policy.schema.json：{exc}")
    return errs


def read_policy(project: Path) -> dict:
    """读取策略并区分三种情况：文件不存在 / 内容损坏 / 合同合法。

    「缺失兼容、损坏拒绝」：没有策略文件的历史工程按 parallel 放行；
    文件存在但解析失败或合同不合法时，绝不降级成 parallel —— 那等于把
    损坏的策略当成「什么都能干」。
    """
    path = policy_path(project)
    if not path.exists():
        return {"present": False, "doc": {"schema": "engine-policy/v1", "stage": "parallel",
                                          "default_engine": "tela", "history": []},
                "errors": [], "ok": True}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"present": True, "doc": {}, "ok": False,
                "errors": [f"{POLICY_NAME} 无法解析：{type(exc).__name__}: {exc}"]}
    errs = validate_policy(doc)
    return {"present": True, "doc": doc if isinstance(doc, dict) else {},
            "errors": errs, "ok": not errs}


def load_policy(project: Path) -> dict:
    """命令层用的便捷读取：策略不合法时返回带 _invalid 标记的空壳，绝不冒充 parallel。"""
    r = read_policy(project)
    doc = dict(r["doc"])
    if not r["ok"]:
        doc["_invalid"] = list(r["errors"])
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
        if p.is_dir():
            digest, n = _tree_digest(p)
            rows.append({"path": _rel_or_abs(p, project), "tree_sha256": digest,
                         "files": n, "exists": True})
            continue
        rows.append({"path": _rel_or_abs(p, project),
                     "sha256": sha256_file(p) if p.is_file() else None,
                     "exists": p.is_file()})
    return rows


TREE_SKIP_DIRS = {".git", ".engine-smoke", "__pycache__", ".venv", "node_modules",
                  "output", "segments", "assets", "runs", ".tela-work"}


def _tree_digest(root: Path) -> tuple[str, int]:
    """目录级指纹：按相对路径排序后逐文件哈希再汇总。

    证据要绑定「整份旧工程」，只绑 project.json 时，工作流或素材映射改了
    证据仍然显示有效 —— 那就是一份过期却仍 PASS 的假证据。
    """
    h = hashlib.sha256()
    n = 0
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(root).parts
        if set(rel_parts[:-1]) & TREE_SKIP_DIRS:
            continue
        # 门禁自己的输出不是输入：证据/状态文件写在工程里，若计入指纹，
        # 采集完就会把自己判成「输入被改动」，永远 stale。
        if "engine-retirement" in rel_parts or p.name in (STATUS_NAME, POLICY_NAME):
            continue
        # 说明：engine-policy.json 描述的是生命周期阶段，不是派生所依赖的
        # 工作流/配置；把它计入指纹会让「推进阶段」本身把证据判过期。
        if p.suffix in (".tmp", ".pyc", ".log"):
            continue
        rel = p.relative_to(root).as_posix()
        h.update(rel.encode("utf-8") + b"\0")
        h.update(sha256_file(p).encode("ascii") + b"\n")
        n += 1
    return h.hexdigest(), n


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
        tree = row.get("tree_sha256")
        if tree:
            if not p.is_dir():
                drift.append(f"输入目录已不存在：{row.get('path')}")
                continue
            got, _n = _tree_digest(p)
            if got != tree:
                drift.append(f"输入目录在采集后被改动：{row.get('path')}")
            continue
        if not p.is_file():
            drift.append(f"输入已不存在：{row.get('path')}")
        elif want and sha256_file(p) != want:
            drift.append(f"输入在采集后被改动：{row.get('path')}")
    return drift


# ---------------------------------------------------------------- 证据采集
def _case_artifacts(case: dict, matrix: Path, project: Path) -> list[Path]:
    """矩阵用例声明的真实产物。

    相对路径先按工程目录解析（最常见：矩阵在工程外、产物在工程里），
    不存在再退回矩阵文件同目录；两条都不存在时保留矩阵相对路径，
    由调用方报「产物缺失」。
    """
    out: list[Path] = []
    for raw in case.get("artifacts") or []:
        if not isinstance(raw, str) or not raw.strip():
            continue
        p = Path(raw).expanduser()
        if p.is_absolute():
            out.append(p)
            continue
        in_project = project / p
        in_matrix = matrix.parent / p
        out.append(in_project if in_project.is_file() or not in_matrix.is_file() else in_matrix)
    return out


def _case_scope(case: dict) -> dict:
    """把「实际执行范围」与「验收授权」从用例里读出来。

    部分覆盖（如 Dance 14/19）必须能被机器读到：既不能被当成全集 PASS，
    也不能被判成执行失败。只有显式 accepted 才算验收过。
    """
    raw = case.get("scope") if isinstance(case.get("scope"), dict) else {}
    cov = case.get("coverage") if isinstance(case.get("coverage"), dict) else {}
    merged = {**cov, **raw}
    done = merged.get("segments_done", merged.get("done"))
    total = merged.get("segments_total", merged.get("total"))
    try:
        done_i = int(done) if done is not None else None
        total_i = int(total) if total is not None else None
    except (TypeError, ValueError):
        return {"error": "coverage.segments_done/total 必须是整数"}
    if done_i is None or total_i is None:
        return {}
    acc = merged.get("acceptance") if isinstance(merged.get("acceptance"), dict) else {}
    return {"segments_done": done_i, "segments_total": total_i,
            "executed": merged.get("executed") or merged.get("range") or "",
            "partial": 0 < done_i < total_i,
            "accepted": acc.get("accepted") is True,
            "accepted_by": acc.get("by") or "",
            "accepted_at": acc.get("at") or "",
            "acceptance_note": acc.get("note") or ""}


def collect_business_regression(project: Path, matrices: list[Path],
                                required: tuple[str, ...]) -> dict:
    """只读外部矩阵结果；门禁自己绝不启动模型。

    判定只认三类明确信号，宁缺毋滥：
    - `ok` 必须**显式为 true**。缺字段不等于通过——默认通过就是假绿口子。
    - `run` 显式为 false（或 `ran` 为 false）视为没有真跑。
    - 用例声明了 `artifacts` 时，产物必须真实存在；证据要指向能打开的东西，
      而不是一份曾经写过的 JSON。
    - 用例声明了部分覆盖（done<total）时，必须带 `scope.acceptance.accepted=true`；
      已批准的部分覆盖算证据，但会记成 partial，永远不升级成全集。
    """
    covered: set[str] = set()
    failed: list[str] = []
    unverified: list[str] = []
    reasons: dict[str, str] = {}
    seen: list[str] = []
    scopes: dict[str, dict] = {}
    inputs: list[Path] = list(matrices)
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
                reasons[str(name)] = "只有名字，没有结论"
                covered.add(str(name))
                continue
            ran = case.get("run", case.get("ran", True))
            ok = case.get("ok")
            covered.add(str(name))
            scope = _case_scope(case)
            entry = dict(scope)
            entry["execution_kind"] = case.get("execution_kind") or "engine_run"
            entry["engine"] = case.get("engine") or ""
            entry["engine_version"] = case.get("engine_version") or ""
            scopes[str(name)] = entry
            if ok is False:
                failed.append(str(name))
                reasons[str(name)] = case.get("note") or "矩阵标记 ok=false"
                continue
            if ok is not True:
                unverified.append(str(name))
                reasons[str(name)] = "缺少显式 ok=true"
                continue
            if ran is False:
                unverified.append(str(name))
                reasons[str(name)] = "run=false，未真跑"
                continue
            if scope.get("error"):
                unverified.append(str(name))
                reasons[str(name)] = scope["error"]
                continue
            if scope.get("partial") and not scope.get("accepted"):
                unverified.append(str(name))
                reasons[str(name)] = (f"部分覆盖 {scope['segments_done']}/{scope['segments_total']} "
                                      "未给出 scope.acceptance.accepted")
                continue
            arts = _case_artifacts(case, path, project)
            gone = [str(p) for p in arts if not p.is_file()]
            if gone:
                unverified.append(str(name))
                reasons[str(name)] = "产物缺失：" + "、".join(gone[:3])
                continue
            inputs.extend(arts)
    missing = [r for r in required if r not in covered]
    passed = not failed and not unverified and not missing
    detail = {
        "matrix_files": seen,
        "required": list(required),
        "covered": sorted(covered),
        "missing": missing,
        "failed": sorted(set(failed)),
        "unverified": sorted(set(unverified)),
        "reasons": reasons,
        "scopes": scopes,
        "rule": ("ok 必须显式 true；run=false 或缺 ok 不算通过；声明 artifacts 时产物必须存在；"
                 "部分覆盖必须带 scope.acceptance.accepted，且只记 partial 不记全集"),
    }
    return save_evidence(project, "business_regression", passed, sorted(covered),
                         detail, inputs)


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
        digest, n_files = _tree_digest(source)
        detail["source_tree"] = {"sha256": digest, "files": n_files,
                                 "excludes": sorted(TREE_SKIP_DIRS)}
        try:
            derive = engine_views.derive(dst, to_engine, REPO, force=True)
            detail["derive"] = {"ok": True, "detail": _brief(derive)}
        except Exception as exc:  # noqa: BLE001 — 派生失败本身就是证据
            detail["derive"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            # 证据绑定整份旧工程（目录级指纹），不是单个 project.json：
            # 工作流/引用映射改了，旧证据必须失效。
            return save_evidence(project, "legacy_import", False, [], detail, [source])

        val = engine_views.validate(dst, to_engine)
        ok = bool(val.get("ok"))
        detail["validate"] = {"ok": ok,
                              "issues": (val.get("issues") or [])[:20],
                              "warnings": (val.get("warnings") or [])[:10]}
        passed = detail["derive"]["ok"] and ok
        return save_evidence(project, "legacy_import", passed, [], detail, [source])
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
    pol = read_policy(project)
    policy = pol["doc"]
    checks = []
    missing: list[str] = []
    notes: list[dict] = []

    # 策略本身也是证据：一份读不出来的策略不能参与「是否可退役」的结论。
    if pol["present"] and not pol["ok"]:
        checks.append({"check_id": "engine_policy", "status": "FAIL",
                       "code": "E_ENGINE_POLICY_INVALID",
                       "detail": "；".join(pol["errors"][:5]),
                       "evidence": POLICY_NAME})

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

    # 部分覆盖如实记录：这是本轮真实执行的范围，不是全集。
    biz = read_json(evidence_path(project, "business_regression")) or {}
    scopes = ((biz.get("detail") or {}).get("scopes") or {}) if isinstance(biz, dict) else {}
    for name, sc in sorted(scopes.items()):
        if sc.get("partial"):
            notes.append({"code": "N_PARTIAL_SCOPE",
                          "message": (f"{name} 本次只执行 {sc['segments_done']}/{sc['segments_total']}，"
                                      f"范围 {sc.get('executed') or '未注明'}，"
                                      f"验收人 {sc.get('accepted_by') or '未注明'}；"
                                      "该证据不代表全集通过")})

    if any(c["status"] == "FAIL" and c["check_id"] == "engine_policy" for c in checks):
        # 策略本身不可用时，缺证据不再是「还没开始」，而是「结论不可信」。
        state = "RETIRE_BLOCKED"
        action = NEXT_REPAIR
    elif missing:
        state = "RETIRE_NOT_RUN"
        action = NEXT_DEPS
    elif any(c["status"] == "FAIL" for c in checks):
        state = "RETIRE_BLOCKED"
        action = NEXT_REPAIR
    else:
        state = "RETIRE_PASS"
        action = NEXT_PROCEED

    if pol["ok"] and policy.get("stage") == target:
        notes.append({"code": "N_ALREADY_AT_STAGE", "message": f"策略已处于 {target} 阶段"})

    return {
        "schema_version": SCHEMA_RESULT,
        "project": str(project),
        "policy_stage": policy.get("stage") if pol["ok"] else "invalid",
        "policy_valid": pol["ok"],
        "policy_errors": list(pol["errors"]),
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
    """工程当前用于执行生成的引擎。与 engine_views 的判定保持一致。

    顺序：project.json（build 写出的执行配置）→ task/build-config.json（编译源）
    → comfyui（历史缺省）。判不出来时按 comfyui 处理：在 retired 策略下这是
    保守方向（宁可拒绝也不放行一个来历不明的引擎）。
    """
    pj = read_json(project / "project.json") or {}
    engine = str(pj.get("engine") or "").strip().lower()
    if engine in ENGINES:
        return engine
    cfg = read_json(project / "task" / "build-config.json") or {}
    engine = str(cfg.get("engine") or "").strip().lower()
    if engine in ENGINES:
        return engine
    return "comfyui"


def enforce(project: Path, *, allow_legacy: bool = False,
            engine: str | None = None) -> dict:
    """执行许可守卫：engine-policy 说这个引擎现在还能不能干活。

    这是「退役」产生实际约束的地方。没有它，retired 只是文档状态，
    build/run 照样能起 ComfyUI，等于没退役。

    `engine` 允许调用方传入本次真正要跑的引擎（run_all.py --engine 覆盖时
    工程声明与本次执行可能不同）；不传则看工程配置。

    判定顺序（不允许任何一条短路成放行）：
      1. 没有 engine-policy.json        → 历史工程按 parallel 放行（兼容）
      2. 有文件但解析失败/合同不合法    → 拒绝，E_ENGINE_POLICY_INVALID
      3. stage=parallel                 → 放行
      4. stage=converge                 → 只放行 default_engine（--allow-legacy-engine 例外）
      5. stage=retired                  → 退役引擎拒绝，其余放行
    """
    engine = (engine or "").strip().lower()
    if engine not in ENGINES:
        engine = project_engine(project)
    pol = read_policy(project)
    if not pol["present"]:
        # 没有策略文件的历史工程按 parallel 处理：不改变既有行为。
        return {"allowed": True, "stage": "parallel", "engine": engine,
                "code": "", "reason": "未声明 engine-policy，按 parallel 放行",
                "action": "", "policy_errors": []}

    if not pol["ok"]:
        return {"allowed": False, "stage": "invalid", "engine": engine,
                "code": "E_ENGINE_POLICY_INVALID",
                "reason": "engine-policy.json 存在但不可用：" + "；".join(pol["errors"][:4]),
                "action": ("修好或删除 engine-policy.json；损坏的策略不会被当成 parallel 放行。"
                           "若策略已不可信，可用 engines retire stage --to parallel --rollback "
                           "--reason ... 重建一份 parallel 策略"),
                "policy_errors": list(pol["errors"])}

    policy = pol["doc"]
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
    pol = read_policy(project)
    policy = load_policy(project)
    nxt = next_stage_of(policy.get("stage") or "parallel") if pol["ok"] else None
    doc = {"schema": "engine-retirement-status/v1", "project": str(project),
           "policy": policy, "policy_present": pol["present"], "policy_valid": pol["ok"],
           "policy_errors": list(pol["errors"]),
           "next_stage": nxt,
           "evidence": {k: (evidence_path(project, k).is_file()) for k in EVIDENCE_KINDS}}
    if a.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        if not pol["present"]:
            print("策略：未声明 engine-policy.json（按 parallel / 默认 tela 解读）")
        elif pol["ok"]:
            print(f"策略阶段：{policy.get('stage')}；默认引擎：{policy.get('default_engine')}")
        else:
            print("策略：INVALID（执行入口会拒绝，不会当成 parallel）")
            for e in pol["errors"]:
                print(f"  - {e}")
        print(f"下一阶段：{nxt or '（不可推进）'}")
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
    pol = read_policy(project)
    policy = load_policy(project)
    current = policy.get("stage") or "parallel"
    target = a.to

    if target not in STAGES:
        raise GateError(f"--to 只能是 {STAGES}，收到 {target!r}")

    if not pol["ok"]:
        # 策略损坏时唯一允许的动作是「回退重建」：这是修复通道，不是放宽门槛。
        if not a.rollback:
            raise GateError("engine-policy.json 不可用，拒绝推进：" + "；".join(pol["errors"][:4]) +
                            "；可执行 stage --to parallel --rollback --reason ... 重建")
        if not a.reason:
            raise GateError("回退必须给出 --reason")
        fresh = {"schema": "engine-policy/v1", "stage": target,
                 "default_engine": policy.get("default_engine") or "tela",
                 "history": [{"at": now(), "from": "invalid", "to": target,
                              "by": "rollback-rebuild", "reason": a.reason,
                              "invalid_errors": pol["errors"][:6]}]}
        if not a.no_write:
            save_policy(project, fresh)
        print(json.dumps({"ok": True, "from": "invalid", "to": target}, ensure_ascii=False,
                         indent=2) if a.json else
              f"已用回退重建策略：invalid -> {target}（{a.reason}）")
        return 0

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
