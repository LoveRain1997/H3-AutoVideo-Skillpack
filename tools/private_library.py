"""Private creative knowledge, local only; existing LoRA metadata is read-only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

ROUTES = ("global", "dance", "drama", "motion_transfer", "galgame", "image_only")
CATEGORIES = ("preference", "prompt", "lora", "character", "scene", "choreography", "camera", "workflow", "technical", "general")
EVIDENCE = ("user_preference", "user_reported", "observed", "proposal")


def _read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def _write(p, doc, *, new=False):
    if new:
        with p.open("x", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
            f.write("\n")
        return
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=p.parent, delete=False) as f:
        tmp = Path(f.name)
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    try:
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def _safe(path, repo):
    p = Path(path).expanduser().resolve()
    repo = Path(repo).resolve()
    if p.is_relative_to(repo) or p == Path(p.anchor) or any(x.lower() in (".git", ".ssh", ".aws") for x in p.parts):
        raise ValueError("Private library must be outside the Skillpack and credential directories")
    return p


def _child(root, name):
    p = root / name
    if not p.resolve().is_relative_to(root):
        raise ValueError("Private path escapes library: " + name)
    return p


def find_loras_dir(home):
    """Known CF settings/locations only, no recursive disk scan or engine request."""
    cfg = Path(home) / "engine-paths.json"
    saved = _read(cfg) if cfg.is_file() else {}
    candidates = [saved.get("comfyui_root") if isinstance(saved, dict) else None]
    candidates += [os.environ.get(k) for k in ("COMFYUI_MODELS_DIR", "COMFYUI_MODELS", "H3_CF_MODELS", "COMFYUI_ROOT", "COMFYUI_DIR")]
    for raw in candidates:
        if raw:
            p = Path(raw).expanduser()
            for models in (p if p.name.lower() == "models" else p / "models", p / "ComfyUI" / "models"):
                if (models / "loras").is_dir():
                    return (models / "loras").resolve()
    if not any(candidates):
        from setup_comfyui import find_comfy_root
        root = find_comfy_root(None)
        if root and (root / "models" / "loras").is_dir():
            return (root / "models" / "loras").resolve()
    return None


def _config(home, repo):
    return _child(_safe(home, repo), "profile/private-library.json")


def _state(home, repo):
    cfg = _config(home, repo)
    saved = _read(cfg) if cfg.exists() else {}
    if cfg.exists() and (not isinstance(saved, dict) or saved.get("schema") != "private-library/v1" or saved.get("read") not in ("ask", "allow", "deny") or type(saved.get("suggest")) is not bool):
        raise ValueError("Invalid private-library settings; preserve and repair " + str(cfg))
    loras = find_loras_dir(home)
    override = os.environ.get("H3_PRIVATE_ROOT")
    if override:
        root, source = _safe(override, repo), "H3_PRIVATE_ROOT"
    elif saved:
        root, source = _safe(saved["root"], repo), saved["source"]
    else:
        root, source = (_safe(loras / ".h3-private", repo), "comfyui_loras") if loras else (_safe(Path(home) / "private", repo), "user_home_fallback")
    same = bool(saved and _safe(saved["root"], repo) == root)
    state = {"schema": "private-library/v1", "root": str(root), "source": source,
             "read": saved["read"] if same else "ask", "suggest": saved["suggest"] if same else True}
    return cfg, root, state, loras, same


def status(home, repo):
    cfg, root, state, loras, same = _state(home, repo)
    ready = same and _child(root, "manifest.json").is_file() and _child(root, "experiences").is_dir()
    return {**state, "state": "READY" if ready else "NOT_INITIALIZED", "loras_dir": str(loras) if loras else None,
            "manifest": str(root / "manifest.json"), "preferred_root": str(loras / ".h3-private") if loras else None}


def initialize(home, repo):
    cfg, root, state, _, same = _state(home, repo)
    was_ready = status(home, repo)["state"] == "READY"
    manifest = _child(root, "manifest.json")
    if manifest.exists():
        old = _read(manifest)
        if not isinstance(old, dict) or old.get("version") != 1 or not isinstance(old.get("routes"), dict):
            raise ValueError("Existing private manifest is invalid; never overwrite: " + str(manifest))
    root.mkdir(parents=True, exist_ok=True)
    if not manifest.exists():
        _write(manifest, {"version": 1, "routes": {r: {"enabled": True, "lora_triggers": [], "prompt_styles": [], "identity_anchors": []} for r in ROUTES}, "safety": {"never_commit": True}}, new=True)
    for d in ("experiences", "lora-triggers", "prompt-styles", "identity"):
        _child(root, d).mkdir(exist_ok=True)
    cfg.parent.mkdir(parents=True, exist_ok=True)
    if not same:
        _write(cfg, state, new=not cfg.exists())
    return {**status(home, repo), "created": not was_ready}


def save(home, repo, *, route, category, title, evidence, body, confirmed):
    if not confirmed:
        raise ValueError("Explicit user approval required before saving experience")
    if route not in ROUTES or category not in CATEGORIES or evidence not in EVIDENCE:
        raise ValueError("Invalid experience classification")
    title, body = title.strip(), body.strip()
    if not title or len(title) > 160 or not body or len(body) > 16000:
        raise ValueError("Provide a short title and a concise experience (max 16000 chars)")
    result = initialize(home, repo)
    root = Path(result["root"])
    record = {"route": route, "category": category, "title": title, "evidence": evidence, "body": body}
    uid = hashlib.sha256(json.dumps(record, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]
    p = _child(root, "experiences/" + uid + ".json")
    if p.exists():
        old = _read(p)
        if any(old.get(k) != v for k, v in record.items()):
            raise ValueError("Experience identity collision; preserve existing file")
        return {"id": uid, "saved": False, "duplicate": True, "file": str(p)}
    _write(p, {"schema": "private-experience/v1", "id": uid, **record,
               "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, new=True)
    return {"id": uid, "saved": True, "file": str(p)}


def search(home, repo, route, terms, *, confirmed=False, limit=10):
    info = status(home, repo)
    if info["read"] == "deny" or (info["read"] == "ask" and not confirmed):
        raise ValueError("Private read not authorized for this task")
    if info["state"] != "READY":
        raise ValueError("Private library not initialized")
    root = Path(info["root"])
    manifest = _read(_child(root, "manifest.json"))
    routes = {"global", route} | ({"dance"} if route == "motion_transfer" else set())
    routes = {r for r in routes if (manifest["routes"].get(r) or {}).get("enabled", True)}
    out = []
    for p in sorted(_child(root, "experiences").glob("*.json")):
        if p.is_symlink() or not p.is_file():
            continue
        d = _read(p)
        if d.get("schema") != "private-experience/v1" or d.get("route") not in routes:
            continue
        content = " ".join(str(d.get(k, "")) for k in ("title", "body", "category")).casefold()
        if not terms or any(t.casefold() in content for t in terms):
            out.append(d)
    return sorted(out, key=lambda d: d.get("created_at", ""), reverse=True)[:max(1, min(20, limit))]


def main(argv, home, repo):
    ap = argparse.ArgumentParser(prog="h3av private")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("status")
    p = sub.add_parser("policy")
    p.add_argument("--read", choices=("ask", "allow", "deny"))
    p.add_argument("--suggest", choices=("on", "off"))
    p.add_argument("--confirmed", action="store_true")
    p = sub.add_parser("save", help="Read approved experience text from stdin; no raw chat export")
    p.add_argument("--route", choices=ROUTES, required=True)
    p.add_argument("--category", choices=CATEGORIES, required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--evidence", choices=EVIDENCE, required=True)
    p.add_argument("--confirmed", action="store_true")
    p = sub.add_parser("search")
    p.add_argument("--route", choices=ROUTES, required=True)
    p.add_argument("terms", nargs="*")
    p.add_argument("--confirmed", action="store_true")
    p.add_argument("--limit", type=int, default=10)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "init":
            out = initialize(home, repo)
        elif a.cmd == "status":
            out = status(home, repo)
        elif a.cmd == "policy":
            if not a.confirmed or not (a.read or a.suggest):
                raise ValueError("Policy change requires explicit user confirmation and a setting")
            initialize(home, repo)
            cfg, _, state, _, _ = _state(home, repo)
            if a.read:
                state["read"] = a.read
            if a.suggest:
                state["suggest"] = a.suggest == "on"
            _write(cfg, state)
            out = status(home, repo)
        elif a.cmd == "save":
            if not a.confirmed:
                raise ValueError("Explicit user approval required")
            out = save(home, repo, route=a.route, category=a.category, title=a.title, evidence=a.evidence, body=sys.stdin.read(16001), confirmed=True)
        else:
            out = search(home, repo, a.route, a.terms, confirmed=a.confirmed, limit=a.limit)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as e:
        print("PRIVATE_LIBRARY_ERROR: " + str(e), file=sys.stderr)
        return 1
