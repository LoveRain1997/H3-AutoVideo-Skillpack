"""扫描本机出片工具：ComfyUI 与 Tela 的程序、模型、LoRA。

普通用户不应该手填路径。这个模块只做三件事：
1. 按「用户上次选的路径 → 环境变量 → 常见安装位置」顺序找；
2. 找到什么就返回什么，找不到返回 found=false 和候选位置，不抛异常；
3. 把用户选择的路径存到 `H3AV_HOME/engine-paths.json`，后续扫描优先用。

输出 schema `engine-scan/v1`，CLI、一键启动与测试直接消费这份 JSON。

用法：
    python tools/engine_scan.py scan [--project <工程目录>] [--json]
    python tools/engine_scan.py set --comfyui-root D:/ComfyUI --tela-bin D:/Tela/tela.exe
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

SCHEMA = "engine-scan/v1"
CONFIG_SCHEMA = "engine-paths/v1"
GUIDES = {
    "comfyui": REPO / "COMFYUI_SETUP_GUIDE.md",
    "tela": REPO / "TELA_SETUP_GUIDE.md",
}
COMFY_RUNTIME_URL = "http://127.0.0.1:8188/system_stats"
TELA_RUNTIME_URL = "http://127.0.0.1:8791/health"

SKIP_DIRS = {
    "windows", "winnt", "$recycle.bin", "system volume information",
    "programdata", "appdata", "node_modules", ".git", ".svn", ".hg",
    "venv", ".venv", "__pycache__", "site-packages", "recovery",
}


def home_dir() -> Path:
    return Path(os.environ.get("H3AV_HOME") or (Path.home() / ".h3-autovideo"))


def config_file() -> Path:
    return home_dir() / "engine-paths.json"


def _norm(path) -> str:
    if not path:
        return ""
    try:
        return os.path.normcase(os.path.abspath(str(Path(path).expanduser())))
    except (OSError, ValueError):
        return ""


def _dedupe(paths) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for path in paths:
        text = str(path or "").strip()
        if not text:
            continue
        key = _norm(text)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(str(Path(text).expanduser()))
    return out


def load_config() -> dict:
    try:
        data = json.loads(config_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {
        "schema": CONFIG_SCHEMA,
        "comfyui_root": str(data.get("comfyui_root") or ""),
        "tela_bin": str(data.get("tela_bin") or ""),
        "tela_models": str(data.get("tela_models") or ""),
        "updated_at": str(data.get("updated_at") or ""),
    }


def save_config(**changes) -> dict:
    data = load_config()
    for key in ("comfyui_root", "tela_bin", "tela_models"):
        if key in changes and changes[key] is not None:
            data[key] = str(changes[key] or "").strip()
    data["schema"] = CONFIG_SCHEMA
    data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    config_file().parent.mkdir(parents=True, exist_ok=True)
    config_file().write_text(json.dumps(data, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    return data


def _drive_roots() -> list[Path]:
    if os.name != "nt":
        return [Path("/")]
    roots = []
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        path = Path(f"{letter}:/")
        try:
            if path.is_dir():
                roots.append(path)
        except OSError:
            continue
    return roots


def _walk_dirs(roots, *, names: tuple[str, ...] = (), contains: tuple[str, ...] = (),
               max_depth: int = 3, budget: int = 2500):
    """有界目录扫描：只返回名字命中项，不做无界 rglob。"""
    queue = [(Path(root), 0) for root in roots]
    seen = 0
    while queue and seen < budget:
        current, depth = queue.pop(0)
        try:
            children = sorted(current.iterdir(), key=lambda p: p.name.lower())
        except (OSError, PermissionError):
            continue
        for child in children:
            if child.is_symlink():
                continue
            try:
                if not child.is_dir():
                    continue
            except OSError:
                continue
            low = child.name.lower()
            if low in SKIP_DIRS:
                continue
            seen += 1
            if low in names or (contains and any(token in low for token in contains)):
                yield child
            if depth + 1 < max_depth:
                queue.append((child, depth + 1))
            if seen >= budget:
                return


def _user_dirs() -> list[Path]:
    home = Path.home()
    return [home, home / "Desktop", home / "Documents", home / "Downloads",
            home / "AppData" / "Local", home / "AppData" / "Local" / "Programs"]


def _env_paths(*keys: str) -> list[str]:
    return [os.environ[key] for key in keys if os.environ.get(key)]


def _looks_like_comfy_root(path: Path) -> bool:
    try:
        if not path.is_dir():
            return False
    except OSError:
        return False
    return ((path / "models").is_dir() or (path / "main.py").is_file()
            or (path / "ComfyUI").is_dir() or path.name.lower() == "models")


def _comfy_candidates(project_dir: Path | None = None) -> list[str]:
    configured = load_config().get("comfyui_root") or ""
    explicit = [configured]
    explicit += _env_paths("COMFYUI_ROOT", "COMFYUI_MODELS_DIR", "COMFYUI_MODELS",
                           "H3_CF_MODELS")
    fixed = []
    user_name = os.environ.get("USERNAME") or Path.home().name
    for base in _drive_roots():
        fixed += [base / "ComfyUI", base / "ComfyUI_windows_portable",
                  base / "ComfyUI-Easy-Install", base / "ComfyExe",
                  base / "AI" / "ComfyUI", base / "tools" / "ComfyUI",
                  base / "Users" / user_name / "Documents" / "ComfyUI",
                  base / "Users" / user_name / "Desktop" / "ComfyUI"]
    fixed += [Path.home() / "ComfyUI", Path.home() / "ComfyUI_windows_portable",
              Path.home() / "Desktop" / "ComfyUI", Path.home() / "Documents" / "ComfyUI"]
    found = list(_walk_dirs(_drive_roots() + _user_dirs(), contains=("comfyui",),
                            max_depth=3, budget=1800))
    candidates = _dedupe([*explicit,
                          *[str(p) for p in fixed if _looks_like_comfy_root(p)],
                          *[str(p) for p in found if _looks_like_comfy_root(p)]])
    configured_valid = configured and _looks_like_comfy_root(Path(configured))
    rest = [p for p in candidates if not (configured_valid and _norm(p) == _norm(configured))]
    rest.sort(key=_comfy_score, reverse=True)
    return _dedupe(([configured] if configured_valid else []) + rest)


def _comfy_score(path: str | Path) -> int:
    """同一台机器可能有多个 ComfyUI 目录：优先选模型真正装了的那个。"""
    models = _comfy_models_dir(Path(path))
    if not models:
        return 0
    score = 0
    for sub in ("loras", "diffusion_models", "checkpoints", "vae",
                "text_encoders", "clip", "style_models"):
        try:
            with os.scandir(models / sub) as it:
                score += sum(1 for item in it if item.is_file())
        except OSError:
            continue
    return score


def _comfy_models_dir(root: Path) -> Path | None:
    if root.name.lower() == "models" and root.is_dir():
        return root
    models = root / "models"
    if models.is_dir():
        return models
    return None


def _scan_comfy(models_dir: Path | None, project_dir: Path | None,
                roots_hint: list[str]) -> dict:
    try:
        catalog = __import__("model_catalog")
        extra = [str(models_dir)] if models_dir else []
        roots, type_paths, _other = catalog.comfyui_paths(
            project_dir=project_dir or (models_dir.parent if models_dir else None),
            extra=extra)
        # project_dir 可能是工程目录；若是 ComfyUI 根，再加它自己的 models
        if models_dir and all(_norm(models_dir) != _norm(r) for r in roots):
            roots.insert(0, models_dir)
        data = catalog.comfyui_models(roots, type_paths)
    except Exception as ex:                       # 扫描失败也要返回可读结果
        return {"found": bool(models_dir), "models_found": bool(models_dir),
                "models_dir": str(models_dir) if models_dir else "",
                "roots": [str(models_dir)] if models_dir else [],
                "counts": {}, "loras": [], "checkpoints": [],
                "error": f"读取 ComfyUI 模型目录失败：{ex}"}

    dirs = data.get("dirs") or {}
    counts = {key: len(value or []) for key, value in dirs.items()}
    return {
        "found": bool(models_dir),
        "models_found": bool(models_dir),
        "models_dir": str(models_dir) if models_dir else "",
        "roots": data.get("roots") or [],
        "dirs": {k: v for k, v in dirs.items() if v},
        "counts": counts,
        "loras": list(dirs.get("loras") or []),
        "checkpoints": list(dirs.get("checkpoints") or [])
                       + list(dirs.get("diffusion_models") or []),
    }


def _tela_bin_candidates() -> list[str]:
    explicit = [load_config().get("tela_bin") or ""]
    explicit += _env_paths("TELA_BIN")
    which = shutil.which("tela") or shutil.which("tela.exe")
    fixed = []
    if os.name == "nt":
        for base in _drive_roots():
            fixed += [base / "Tela" / "tela.exe", base / "tela" / "tela.exe",
                      base / "AI" / "Tela" / "tela.exe"]
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        fixed += [local / "Programs" / "tela" / "tela.exe",
                  local / "Tela" / "tela.exe",
                  Path.home() / "Tela" / "tela.exe"]
    found = list(_walk_dirs(_drive_roots() + _user_dirs(),
                            names=("tela.exe", "tela"), max_depth=3, budget=1800))
    out = [*explicit, which or "", *[str(p) for p in fixed if p.is_file()],
           *[str(p) for p in found if p.is_file()]]
    return _dedupe(out)


def _tela_models_candidates(binary: str = "") -> list[str]:
    explicit = [load_config().get("tela_models") or ""]
    explicit += _env_paths("TELA_MODELS")
    fixed = []
    if binary:
        b = Path(binary).expanduser()
        fixed += [b.parent / "models", b.parent.parent / "models"]
    if os.name == "nt":
        for base in _drive_roots():
            fixed += [base / "Tela" / "models", base / "tela" / "models"]
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        fixed += [local / "Tela" / "models", Path.home() / "Tela" / "models"]
    return _dedupe([*explicit, *[str(p) for p in fixed if p.is_dir()]])


def _scan_tela(binary: str, models_dir: Path | None) -> dict:
    out = {
        "found": bool(binary), "binary": binary,
        "models_found": bool(models_dir and models_dir.is_dir()),
        "models_dir": str(models_dir) if models_dir else "",
        "counts": {}, "loras": [], "checkpoints": [],
        "registered_loras": [], "error": "",
    }
    try:
        env = __import__("tela_env")
        profiles = env.read_json(env.PROFILES, "权重清单")
        inventory = env.load_inventory(profiles)
        out["registered_loras"] = sorted(
            str(item.get("file") or "")
            for item in (profiles.get("loras") or {}).values()
            if isinstance(item, dict) and item.get("file"))
    except Exception as ex:
        out["error"] = f"读取 Tela 权重清单失败：{ex}"
        return out

    files = {d: set() for d in env.MODEL_SUBDIRS}
    if models_dir and models_dir.is_dir():
        files = env.files_by_dir([models_dir])
    for sub in env.MODEL_SUBDIRS:
        out["installed_" + sub] = sorted(files.get(sub) or [])
    out["counts"] = {sub: len(files.get(sub) or []) for sub in env.MODEL_SUBDIRS}
    out["loras"] = sorted(files.get("loras") or [])
    out["checkpoints"] = sorted(files.get("diffusion_models") or [])
    out["registered_checkpoints"] = sorted(inventory)
    return out


def _probe(url: str, candidates=None) -> dict:
    urls = list(candidates or [url])
    last_err = ""
    for target in urls:
        try:
            with urllib.request.urlopen(target, timeout=2.0) as resp:
                return {"url": url, "reachable": 200 <= resp.status < 400,
                        "status": resp.status, "error": ""}
        except urllib.error.HTTPError as ex:
            last_err = str(ex)
            if ex.code not in (404, 405):
                break
        except (urllib.error.URLError, OSError, ValueError) as ex:
            last_err = str(ex)
            break
    return {"url": url, "reachable": False, "status": 0, "error": last_err[:200]}


def scan(project_dir: Path | str | None = None, *, probe_runtime: bool = True) -> dict:
    """返回一份普通用户能读、程序也能读的扫描结果。永不因“没找到”抛异常。"""
    project = Path(project_dir).resolve() if project_dir else None
    comfy_candidates = _comfy_candidates(project)
    comfy_root = Path(comfy_candidates[0]) if comfy_candidates else None
    models_dir = _comfy_models_dir(comfy_root) if comfy_root else None
    comfy = _scan_comfy(models_dir, project, comfy_candidates)
    comfy["candidates"] = comfy_candidates[:20]
    comfy["help"] = str(GUIDES["comfyui"])
    if comfy.get("found"):
        comfy["message"] = f"找到 ComfyUI：{comfy_root}"
    else:
        comfy["message"] = "没找到 ComfyUI。点“选择 ComfyUI 文件夹”指到安装目录。"

    tela_bins = _tela_bin_candidates()
    tela_bin = tela_bins[0] if tela_bins else ""
    tela_models_dirs = _tela_models_candidates(tela_bin)
    if not tela_models_dirs and comfy.get("models_dir"):
        tela_models_dirs = [comfy["models_dir"]]
    tela_models = Path(tela_models_dirs[0]) if tela_models_dirs else None
    tela = _scan_tela(tela_bin, tela_models)
    tela["candidates"] = tela_bins[:20]
    tela["models_candidates"] = tela_models_dirs[:20]
    tela["help"] = str(GUIDES["tela"])
    if tela.get("found"):
        tela["message"] = f"找到 Tela：{tela_bin}"
    else:
        tela["message"] = "没找到 Tela 程序。点“选择 Tela 程序”指到 tela.exe。"

    if probe_runtime:
        import cf_http
        cf_runtime = cf_http.url_candidates("http://127.0.0.1:8188", "/system_stats")
        comfy["runtime"] = _probe(COMFY_RUNTIME_URL, candidates=cf_runtime)
        tela["runtime"] = _probe(TELA_RUNTIME_URL)

    return {
        "schema": SCHEMA,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "config": str(config_file()),
        "paths": load_config(),
        "comfyui": comfy,
        "tela": tela,
    }


def summarize(result: dict) -> list[str]:
    comfy = (result or {}).get("comfyui") or {}
    tela = (result or {}).get("tela") or {}
    lines = ["本机出片工具"]
    if comfy.get("found"):
        counts = comfy.get("counts") or {}
        lines.append(f"ComfyUI：{comfy.get('models_dir') or '已找到'}｜"
                     f"LoRA {counts.get('loras', 0)} 个｜"
                     f"主干 {len(comfy.get('checkpoints') or [])} 个")
        runtime = comfy.get("runtime") or {}
        if runtime:
            lines.append("  服务：" + ("已启动" if runtime.get("reachable")
                                      else "没启动（生成前会自动启动）"))
    else:
        lines.append("ComfyUI：没找到｜" + str(comfy.get("message") or ""))
    if tela.get("found"):
        counts = tela.get("counts") or {}
        lines.append(f"Tela：{tela.get('binary')}｜LoRA {counts.get('loras', 0)} 个")
        runtime = tela.get("runtime") or {}
        if runtime:
            lines.append("  服务：" + ("已启动" if runtime.get("reachable")
                                      else "没启动（生成前会自动启动）"))
    else:
        lines.append("Tela：没找到｜" + str(tela.get("message") or ""))
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="扫描 ComfyUI / Tela 的安装位置、模型和 LoRA")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help="扫描并输出 engine-scan/v1 JSON")
    sc.add_argument("--project", help="工程目录（读它的 extra_model_paths.yaml）")
    sc.add_argument("--no-runtime", action="store_true", help="不探测 8188 / 8791 服务")
    sc.add_argument("--json", action="store_true")
    st = sub.add_parser("set", help="保存用户选择的路径")
    st.add_argument("--comfyui-root", help="ComfyUI 安装目录（含 models）")
    st.add_argument("--tela-bin", help="tela 可执行文件")
    st.add_argument("--tela-models", help="Tela 模型目录")
    st.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "set":
        data = save_config(comfyui_root=a.comfyui_root, tela_bin=a.tela_bin,
                           tela_models=a.tela_models)
        if a.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            print(f"已保存到 {config_file()}")
            for key in ("comfyui_root", "tela_bin", "tela_models"):
                print(f"  {key} = {data.get(key) or '（未设置）'}")
        return 0
    result = scan(a.project, probe_runtime=not a.no_runtime)
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("\n".join(summarize(result)))
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
