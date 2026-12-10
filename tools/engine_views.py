#!/usr/bin/env python3
"""引擎视图管理（engine-views/v1）。

创作源只有一份；ComfyUI 与 Tela 都是它派生出来的执行视图。本模块只做
工程级、确定性的视图登记、派生、校验和切换，不重写任何创作内容。

边界：
- `project.json` 与 `project.tela.json` 是真实执行配置，本模块不修改它们的
  创作字段；派生 Tela 视图复用 `tools/make_tela_view.py` 的既有实现。
- `engine-views.json` 只记录 active_engine、视图路径、源指纹与投影指纹。
- 源指纹变了但视图还是旧的 => `stale`，切换时拒绝或重新派生，绝不静默。
- 原生 Tela 工程没有登记 ComfyUI 工作流模板时，不把 Tela JSON 机械逆向成
  节点图；直接报 `COMFYUI_VIEW_MISSING`。

用法：
    python tools/engine_views.py list <project>
    python tools/engine_views.py validate <project> --engine tela
    python tools/engine_views.py derive <project> --to tela
    python tools/engine_views.py switch <project> --to tela
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "engine-views/v1"
INDEX_NAME = "engine-views.json"
ENGINES = ("comfyui", "tela")
VIEW_CONFIG = {"comfyui": "project.json", "tela": "project.tela.json"}
MAX_FULL_HASH_BYTES = 64 * 1024 * 1024
SOURCE_ROOTS = ("task", "prompts", "reference", "assets")


class EngineViewError(ValueError):
    """视图缺失、过期或校验失败。"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json_atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _file_digest(path: Path) -> dict:
    """大文件只哈希首尾，避免为指纹把几十 GB 参考视频读一遍。"""
    size = path.stat().st_size
    if size <= MAX_FULL_HASH_BYTES:
        digest = _sha256_file(path)
    else:
        h = hashlib.sha256()
        with path.open("rb") as f:
            h.update(f.read(1 << 20))
            f.seek(max(0, size - (1 << 20)))
            h.update(f.read(1 << 20))
        h.update(str(size).encode("ascii"))
        digest = h.hexdigest()
    return {"bytes": size, "sha256": digest}


def _iter_source_files(project: Path):
    for name in SOURCE_ROOTS:
        root = project / name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(project).as_posix()
            parts = set(path.parts)
            if "__pycache__" in parts or ".git" in parts:
                continue
            if path.name.endswith((".pyc", ".log", ".tmp")):
                continue
            # task/build.py 是执行代码，不是创作源；task 下的 JSON / markdown 才是。
            if rel == "task/build.py":
                continue
            yield path
    for name in ("reference-map.json",):
        path = project / name
        if path.is_file():
            yield path


def source_fingerprint(project: Path) -> str:
    """创作源指纹：task 配置、提示词、参考素材、素材清单。"""
    rows = []
    for path in _iter_source_files(project):
        try:
            rel = path.relative_to(project).as_posix()
            rows.append({"path": rel, **_file_digest(path)})
        except OSError:
            continue
    rows.sort(key=lambda x: x["path"])
    return "sha256:" + _sha256_bytes(
        json.dumps(rows, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def _workflow_paths(config: dict) -> list[str]:
    out = set()
    for key in ("video_workflow", "image_workflow"):
        value = config.get(key)
        if isinstance(value, str) and value.strip():
            out.add(value.strip())
    for item in config.get("workflows") or []:
        if isinstance(item, dict) and isinstance(item.get("file"), str):
            out.add(item["file"])
    for scene in config.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        for key in ("video_workflow", "image_workflow"):
            value = scene.get(key)
            if isinstance(value, str) and value.strip():
                out.add(value.strip())
    return sorted(out)


def _safe_project_path(project: Path, rel: str) -> Path:
    path = (project / rel).resolve()
    try:
        path.relative_to(project.resolve())
    except ValueError as ex:
        raise EngineViewError(f"视图路径越出工程目录：{rel}") from ex
    return path


def _projection_fingerprint(project: Path, config_rel: str) -> str:
    config_path = _safe_project_path(project, config_rel)
    config = read_json(config_path)
    if not isinstance(config, dict):
        return "sha256:" + _sha256_bytes(b"invalid-config")
    rows = [{"path": config_rel, **_file_digest(config_path)}]
    for rel in _workflow_paths(config):
        try:
            path = _safe_project_path(project, rel)
        except EngineViewError:
            rows.append({"path": rel, "missing": True})
            continue
        if path.is_file():
            rows.append({"path": rel, **_file_digest(path)})
        else:
            rows.append({"path": rel, "missing": True})
    rows.sort(key=lambda x: x["path"])
    return "sha256:" + _sha256_bytes(
        json.dumps(rows, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def _default_config(engine: str) -> str:
    return VIEW_CONFIG[engine]


def _active_from_project(project: Path) -> str:
    """没有 engine-views.json 时，从现有配置推断当前执行引擎。"""
    project_json = read_json(project / "project.json") or {}
    engine = str(project_json.get("engine") or "").strip().lower()
    if engine in ENGINES:
        return engine
    cfg = read_json(project / "task" / "build-config.json") or {}
    engine = str(cfg.get("engine") or "").strip().lower()
    return engine if engine in ENGINES else "comfyui"


def load_index(project: Path) -> dict:
    data = read_json(project / INDEX_NAME)
    if not isinstance(data, dict):
        data = {}
    views = data.get("views") if isinstance(data.get("views"), dict) else {}
    active = str(data.get("active_engine") or "").strip().lower()
    if active not in ENGINES:
        active = _active_from_project(project)
    return {
        "schema_version": SCHEMA_VERSION,
        "active_engine": active,
        "source_fingerprint": data.get("source_fingerprint") or source_fingerprint(project),
        "views": views,
    }


def _compute_view(project: Path, engine: str, stored: dict | None) -> dict:
    config_rel = str((stored or {}).get("config") or _default_config(engine))
    config_path = project / config_rel
    current_source = source_fingerprint(project)
    row = {
        "engine": engine,
        "config": config_rel,
        "workflow": "",
        "status": "missing",
        "source_fingerprint": current_source,
        "projection_fingerprint": None,
        "checked_at": now(),
    }
    if not config_path.is_file():
        row["reason"] = f"{config_rel} 不存在"
        return row
    config = read_json(config_path)
    if not isinstance(config, dict):
        row["status"] = "invalid"
        row["reason"] = f"{config_rel} 不是合法 JSON 对象"
        return row
    declared = str(config.get("engine") or "").strip().lower()
    if declared and declared != engine:
        row["status"] = "mismatch"
        row["reason"] = f"{config_rel} 声明的是 {declared}，不是 {engine}"
        return row
    row["workflow"] = str(config.get("video_workflow") or "")
    row["projection_fingerprint"] = _projection_fingerprint(project, config_rel)
    old_source = (stored or {}).get("source_fingerprint")
    if not old_source:
        # 首次登记：视图已存在但还没有指纹基线，先按当前源建立基线。
        row["status"] = "ready"
    elif old_source == current_source:
        row["status"] = "ready"
    else:
        row["status"] = "stale"
        row["reason"] = "创作源已变化，需要重新派生或重建"
    return row


def inspect(project: Path) -> dict:
    """只读检查两份视图；不写 engine-views.json。"""
    index = load_index(project)
    views = {}
    for engine in ENGINES:
        views[engine] = _compute_view(project, engine, index["views"].get(engine))
    index["views"] = views
    index["source_fingerprint"] = source_fingerprint(project)
    return index


def refresh(project: Path, *, active_engine: str | None = None,
            reset_fingerprints: tuple[str, ...] = ()) -> dict:
    """计算并落盘 engine-views.json（不改任何 project*.json）。"""
    index = inspect(project)
    if active_engine in ENGINES:
        index["active_engine"] = active_engine
    if reset_fingerprints:
        for engine in reset_fingerprints:
            if engine not in ENGINES:
                continue
            view = index["views"].get(engine) or {}
            if view.get("status") in ("ready", "stale"):
                view["status"] = "ready"
                view.pop("reason", None)
                view["source_fingerprint"] = index["source_fingerprint"]
                view["projection_fingerprint"] = _projection_fingerprint(
                    project, str(view.get("config") or _default_config(engine)))
                index["views"][engine] = view
    write_json_atomic(project / INDEX_NAME, index)
    return index


def _run_make_tela(project: Path, repo: Path, *, force: bool,
                   checkpoint: str = "", quant: str = "") -> None:
    tool = repo / "tools" / "make_tela_view.py"
    if not tool.is_file():
        raise EngineViewError(f"缺少 Tela 视图生成器：{tool}")
    cmd = [sys.executable, "-X", "utf8", str(tool), str(project),
           "--skillpack-root", str(repo)]
    if force:
        cmd.append("--force")
    if checkpoint:
        if not quant:
            raise EngineViewError("给了 checkpoint 就必须同时给 quant")
        cmd += ["--checkpoint", checkpoint, "--quant", quant]
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run(cmd, cwd=str(project), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)
    if proc.returncode != 0:
        detail = ((proc.stdout or "") + (proc.stderr or "")).strip()
        raise EngineViewError(
            "Tela 视图派生失败：\n" + (detail[-3000:] or f"退出码 {proc.returncode}"))


def derive(project: Path, target: str, repo: Path, *, force: bool = False,
           checkpoint: str = "", quant: str = "") -> dict:
    """生成/刷新目标视图，不改变 active_engine。"""
    target = str(target or "").strip().lower()
    if target not in ENGINES:
        raise EngineViewError(f"未知引擎 {target!r}；只能选 comfyui / tela")
    current = inspect(project)
    view = current["views"].get(target) or {}
    if target == "comfyui":
        if view.get("status") == "missing":
            raise EngineViewError(
                "当前工程没有 ComfyUI 视图。Tela 原生工程没有登记 ComfyUI 工作流模板，"
                "不能把 Tela 单节点 JSON 机械逆向成 ComfyUI 节点图；"
                "请先补一份 ComfyUI 工作流并重新构建。")
        if view.get("status") == "mismatch":
            raise EngineViewError(
                f"没有可用的 ComfyUI 视图：{view.get('reason') or '引擎声明不符'}。"
                "Tela 单节点配置不能机械逆向成 ComfyUI 节点图；"
                "请先补一份 ComfyUI 工作流并重新构建。")
        if view.get("status") == "stale":
            raise EngineViewError(
                "ComfyUI 视图已过期（创作源变了）。先运行 task/build.py 重建，"
                "不要用旧节点图继续生成。")
    else:
        must_make = force or view.get("status") in ("missing", "stale", "invalid")
        if must_make:
            _run_make_tela(project, repo, force=force or view.get("status") != "missing",
                           checkpoint=checkpoint, quant=quant)
            current = refresh(project, reset_fingerprints=(target,))
            view = current["views"].get(target) or {}
        if view.get("status") != "ready":
            raise EngineViewError(
                f"Tela 视图仍不可用：{view.get('reason') or view.get('status')}")
    return refresh(project, active_engine=current.get("active_engine"))


def _load_continuity():
    path = Path(__file__).with_name("continuity_capability.py")
    spec = importlib.util.spec_from_file_location("_h3av_continuity_for_views", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def validate(project: Path, engine: str) -> dict:
    """校验目标视图：配置、工作流、引擎声明与连续性请求。"""
    engine = str(engine or "").strip().lower()
    if engine not in ENGINES:
        raise EngineViewError(f"未知引擎 {engine!r}；只能选 comfyui / tela")
    index = inspect(project)
    view = index["views"].get(engine) or {}
    issues: list[dict] = []
    warnings: list[dict] = []

    def issue(code: str, message: str, level: str = "error"):
        (issues if level == "error" else warnings).append(
            {"code": code, "level": level, "message": message})

    if view.get("status") == "missing":
        issue("ENGINE_VIEW_MISSING", view.get("reason") or f"{engine} 视图不存在")
    elif view.get("status") == "mismatch":
        issue("ENGINE_MISMATCH", view.get("reason") or "视图的引擎声明不符")
    elif view.get("status") == "invalid":
        issue("ENGINE_VIEW_INVALID", view.get("reason") or "视图不是合法 JSON")
    elif view.get("status") == "stale":
        issue("ENGINE_VIEW_STALE", view.get("reason") or "视图已过期")
    if view.get("status") in ("missing", "invalid", "mismatch"):
        return {"ok": False, "engine": engine, "view": view,
                "issues": issues, "warnings": warnings}

    config_rel = view.get("config") or _default_config(engine)
    config_path = project / config_rel
    config = read_json(config_path)
    if not isinstance(config, dict):
        issue("ENGINE_CONFIG_INVALID", f"{config_rel} 不是合法 JSON 对象")
        return {"ok": False, "engine": engine, "view": view,
                "issues": issues, "warnings": warnings}
    declared = str(config.get("engine") or "").strip().lower()
    if declared and declared != engine:
        issue("ENGINE_MISMATCH",
              f"{config_rel} 声明的引擎是 {declared}，不是 {engine}")
    elif not declared and engine == "comfyui":
        # 旧工程的 project.json 没有 engine 字段，实际由 build-config / 默认值
        # 推断为 ComfyUI。切回 ComfyUI 时必须允许，否则引擎只能单向切走。
        warnings.append({
            "code": "ENGINE_DECLARED_EMPTY",
            "level": "warning",
            "message": f"{config_rel} 没有声明 engine，按 ComfyUI 视图处理",
        })
    if not str(config.get("video_workflow") or "").strip():
        issue("VIDEO_WORKFLOW_MISSING", f"{config_rel} 没有 video_workflow")

    graphs: dict[str, dict] = {}
    for rel in _workflow_paths(config):
        try:
            path = _safe_project_path(project, rel)
        except EngineViewError as ex:
            issue("WORKFLOW_PATH_ESCAPE", str(ex))
            continue
        if not path.is_file():
            issue("WORKFLOW_FILE_MISSING", f"工作流不存在：{rel}")
            continue
        graph = read_json(path)
        if not isinstance(graph, dict):
            issue("WORKFLOW_INVALID", f"工作流不是合法 JSON 对象：{rel}")
            continue
        graphs[rel] = graph
        if engine == "tela" and not isinstance(graph.get("1"), dict):
            issue("TELA_TEMPLATE_INVALID", f"Tela 模板缺少节点 1：{rel}")

    if engine == "tela":
        for key in ("tela_checkpoint", "tela_quant"):
            if not str(config.get(key) or "").strip():
                issue("TELA_WEIGHTS_MISSING", f"{config_rel} 缺少 {key}")
    else:
        if not graphs:
            issue("COMFYUI_GRAPH_MISSING", "没有可解析的 ComfyUI 工作流")

    requested = ((config.get("continuity") or {}).get("request") or [])
    contract = {}
    if requested:
        cc = _load_continuity()
        wf_rel = str(config.get("video_workflow") or "")
        graph = graphs.get(wf_rel) or {}
        if engine == "tela":
            node = (graph.get("1") or {}).get("inputs") or {}
            template_inputs = node if isinstance(node, dict) else {}
            contract = cc.compute_capabilities("tela", graph=graph,
                                               template_inputs=template_inputs,
                                               workflow_label=wf_rel or None)
        else:
            contract = cc.compute_capabilities("comfyui", graph=graph,
                                               workflow_label=wf_rel or None)
        for notice in cc.check_request(requested, contract):
            if notice.get("level") == "error":
                issue(str(notice.get("code") or "CONTINUITY_ERROR"),
                      str(notice.get("message") or "连续性请求不满足"))
            elif notice.get("level") == "warning":
                warnings.append(notice)

    return {
        "ok": not issues,
        "engine": engine,
        "config": config_rel,
        "workflow": view.get("workflow") or "",
        "view": view,
        "capabilities": (contract.get("capabilities") if contract else None),
        "issues": issues,
        "warnings": warnings,
    }


def switch(project: Path, target: str, repo: Path, *, force: bool = False,
           checkpoint: str = "", quant: str = "") -> dict:
    """派生 + 校验 + 更新 active_engine；失败时保持原 active_engine。"""
    target = str(target or "").strip().lower()
    index = derive(project, target, repo, force=force,
                   checkpoint=checkpoint, quant=quant)
    report = validate(project, target)
    if not report.get("ok"):
        lines = "\n".join(f"  [{i['code']}] {i['message']}"
                          for i in report.get("issues") or [])
        raise EngineViewError(f"切换到 {target} 失败，原执行引擎未改：\n{lines}")
    index = refresh(project, active_engine=target)
    report["active_engine"] = index["active_engine"]
    return report


def summarize(index: dict) -> list[str]:
    lines = [f"当前执行引擎：{index.get('active_engine')}",
             f"创作源指纹：{str(index.get('source_fingerprint') or '')[:19]}…"]
    for engine in ENGINES:
        view = (index.get("views") or {}).get(engine) or {}
        status = view.get("status") or "missing"
        mark = {"ready": "就绪", "stale": "过期", "missing": "缺失",
                "invalid": "损坏", "mismatch": "引擎不符"}.get(status, status)
        line = f"  - {engine}：{mark}"
        if view.get("config"):
            line += f"｜{view['config']}"
        if view.get("workflow"):
            line += f"｜{view['workflow']}"
        lines.append(line)
        if view.get("reason"):
            lines.append(f"      {view['reason']}")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="引擎视图管理（engine-views/v1）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, help_text in (("list", "列出视图"), ("inspect", "只读检查视图")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("project")
        p.add_argument("--json", action="store_true")
    pv = sub.add_parser("validate", help="校验一个引擎视图")
    pv.add_argument("project")
    pv.add_argument("--engine", required=True, choices=ENGINES)
    pv.add_argument("--json", action="store_true")
    pd = sub.add_parser("derive", help="派生目标视图，不改当前引擎")
    pd.add_argument("project")
    pd.add_argument("--to", required=True, choices=ENGINES)
    pd.add_argument("--skillpack-root", default="")
    pd.add_argument("--force", action="store_true")
    pd.add_argument("--checkpoint", default="")
    pd.add_argument("--quant", default="")
    pd.add_argument("--json", action="store_true")
    ps = sub.add_parser("switch", help="派生 + 校验 + 切换当前引擎")
    ps.add_argument("project")
    ps.add_argument("--to", required=True, choices=ENGINES)
    ps.add_argument("--skillpack-root", default="")
    ps.add_argument("--force", action="store_true")
    ps.add_argument("--checkpoint", default="")
    ps.add_argument("--quant", default="")
    ps.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    project = Path(args.project).expanduser().resolve()
    repo = (Path(args.skillpack_root).expanduser().resolve()
            if getattr(args, "skillpack_root", "") else Path(__file__).resolve().parents[1])
    try:
        if args.cmd in ("list", "inspect"):
            index = inspect(project)
            if args.json:
                print(json.dumps(index, ensure_ascii=False, indent=2))
            else:
                print("\n".join(summarize(index)))
            return 0
        if args.cmd == "validate":
            report = validate(project, args.engine)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print(f"{'OK' if report['ok'] else 'FAIL'} {args.engine}｜{report.get('config')}")
                for item in report.get("issues") or []:
                    print(f"  [error] {item['code']} {item['message']}")
                for item in report.get("warnings") or []:
                    print(f"  [warn] {item['code']} {item['message']}")
            return 0 if report["ok"] else 2
        if args.cmd == "derive":
            index = derive(project, args.to, repo, force=args.force,
                           checkpoint=args.checkpoint, quant=args.quant)
            if args.json:
                print(json.dumps(index, ensure_ascii=False, indent=2))
            else:
                print("\n".join(summarize(index)))
            return 0
        report = switch(project, args.to, repo, force=args.force,
                        checkpoint=args.checkpoint, quant=args.quant)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"OK 当前执行引擎：{report['active_engine']}")
            for item in report.get("warnings") or []:
                print(f"  [warn] {item['code']} {item['message']}")
        return 0
    except (EngineViewError, OSError, ValueError) as ex:
        print(f"FAIL {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
