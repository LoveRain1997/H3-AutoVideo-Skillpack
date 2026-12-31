#!/usr/bin/env python3
"""Tela + MiniMax H3 权重引导脚本（plan 只读，apply 需要用户确认）。

与 `setup_comfyui.py` 同一套纪律：
  plan  扫描模型目录，列出缺什么、官方仓库/文件/直链/体积；不下载、不安装。
  apply --plan plan.json --confirmed
        只有用户看过 plan 并明确同意后才下载；缺省拒绝。
  doctor 只读复核已安装权重。

权重清单唯一事实来源是 `templates/tela/profiles.json`，本脚本不手写第二份文件名。
数字签名/哈希未由官方提供时不伪造，只按官方 approx_gb 做体积下限校验。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROFILES = REPO / "templates" / "tela" / "profiles.json"
DATA_HOME = Path(os.environ.get("H3AV_HOME") or (Path.home() / ".h3-autovideo"))


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _cmd_version(argv: list[str]) -> tuple[bool, str]:
    exe = argv[0]
    if not (os.path.isabs(exe) and Path(exe).is_file()):
        exe = shutil.which(exe) or ""
    if not exe:
        return False, ""
    try:
        r = subprocess.run([exe, *argv[1:]], capture_output=True, text=True,
                           timeout=15, errors="ignore")
    except Exception:
        return False, ""
    lines = (r.stdout or r.stderr or "").strip().splitlines()
    return r.returncode == 0, (lines[0].strip()[:160] if lines else "")


def tela_binary() -> str:
    """与启动器同一优先级：TELA_BIN > PATH。"""
    return os.environ.get("TELA_BIN") or shutil.which("tela") or "tela"


def find_models_root(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("TELA_MODELS")
    if env:
        return Path(env).expanduser()
    for cand in (Path.home() / ".tela" / "models", Path.home() / "ComfyUI" / "models"):
        if cand.is_dir():
            return cand
    return Path.home() / ".tela" / "models"


def model_present(models_root: Path, item: dict) -> Path | None:
    sub = item.get("dir") or ""
    name = item["file"]
    approx = item.get("approx_gb") or 0
    floor = max(1024, int(approx * 1e9 * 0.9)) if approx else 1024
    for cand in (models_root / sub / name, models_root / sub / "h3" / name):
        if cand.is_file() and cand.stat().st_size >= floor:
            return cand
    return None


def download_url(repo: str, path_in_repo: str, use_hf_mirror: bool) -> str:
    base = "https://hf-mirror.com" if use_hf_mirror else "https://huggingface.co"
    return f"{base}/{repo}/resolve/main/{path_in_repo}"


def _tier(profiles: dict, requested: str, models_root: Path) -> str:
    if requested in ("int8", "nvfp4"):
        return "int8_21gb" if requested == "int8" else "nvfp4_16gb"
    # auto：已有 NVFP4 就用 NVFP4，否则官方 INT8；不读本机 hybrid 作为官方默认。
    nv = profiles["official_defaults"]["ref2va"]["tiers"]["nvfp4_16gb"]
    return "nvfp4_16gb" if (models_root / "diffusion_models" / nv["checkpoint"]).is_file() else "int8_21gb"


def _items(profiles: dict, tier: str, preset: str) -> list[dict]:
    out: list[dict] = []
    for item in profiles.get("base_stack", []):
        out.append(dict(item, required=bool(item.get("required", True)), group="base"))
    ref = profiles["official_defaults"]["ref2va"]["tiers"][tier]
    out.append({
        "id": "ref2va_checkpoint", "dir": "diffusion_models", "file": ref["checkpoint"],
        "repo": ref.get("repo"), "path_in_repo": ref.get("path_in_repo"),
        "approx_gb": ref.get("approx_gb"), "required": True, "group": "ref2va",
        "note": f"官方 Ref2VA 主权重（{tier}）；量化 {ref.get('quant')}",
    })
    lora = profiles.get("loras", {}).get("pika_ref2va")
    if lora:
        out.append({
            "id": "pika_ref2va_lora", "dir": "loras", "file": lora["file"],
            "repo": lora.get("repo"), "path_in_repo": lora.get("path_in_repo"),
            "approx_gb": lora.get("approx_gb"), "required": True, "group": "lora",
            "note": lora.get("note") or "Ref2VA 蒸馏 LoRA；仓库内路径以仓库页面为准",
        })
    fl = profiles.get("official_defaults", {}).get("fl2va")
    if fl and preset in ("video", "all"):
        ft = fl.get("tiers", {}).get("int8_21gb") or {}
        if ft.get("checkpoint"):
            out.append({
                "id": "fl2va_checkpoint", "dir": "diffusion_models", "file": ft["checkpoint"],
                "repo": ft.get("repo"), "path_in_repo": ft.get("path_in_repo"),
                "approx_gb": ft.get("approx_gb"), "required": False, "group": "fl2va",
                "note": f"官方 FL2VA 首尾帧主权重（int8_21gb）；量化 {ft.get('quant')}",
            })
        fl_lora = profiles.get("loras", {}).get("lightx2v_fl2va_8step")
        if fl_lora and fl_lora.get("repo") and fl_lora.get("path_in_repo"):
            out.append({
                "id": "lightx2v_fl2va_8step_lora", "dir": "loras", "file": fl_lora["file"],
                "repo": fl_lora.get("repo"), "path_in_repo": fl_lora.get("path_in_repo"),
                "approx_gb": fl_lora.get("approx_gb"), "required": False, "group": "fl2va",
                "note": fl_lora.get("note") or "FL2VA 8-step Turbo LoRA",
            })
    if preset in ("image", "all"):
        for item in profiles.get("optional", []):
            if preset == "image" and item.get("id") == "video_vae_fp16":
                continue
            out.append(dict(item, required=False, group="optional"))
    return out


def build_plan(models_root: Path, tier: str, preset: str, use_hf_mirror: bool) -> dict:
    profiles = read_json(PROFILES)
    chosen = _tier(profiles, tier, models_root)
    missing = []
    for item in _items(profiles, chosen, preset):
        if model_present(models_root, item):
            continue
        repo, path = item.get("repo"), item.get("path_in_repo")
        direct = download_url(repo, path, use_hf_mirror) if repo and path else ""
        source = (f"https://hf-mirror.com/{repo}" if use_hf_mirror else f"https://huggingface.co/{repo}") if repo else ""
        missing.append({
            "id": item["id"], "file": item["file"], "dir": item["dir"],
            "target": str(models_root / item["dir"] / item["file"]),
            "repo": repo, "path_in_repo": path, "url": direct, "source_url": source,
            "approx_gb": item.get("approx_gb"),
            "required": bool(item.get("required", True)),
            "group": item.get("group", ""),
            "manual": not bool(direct),
            "note": item.get("note", ""),
        })
    total = sum((x.get("approx_gb") or 0) for x in missing)
    tela_ok, tela_ver = _cmd_version([tela_binary(), "--version"])
    hf_ok, hf_ver = _cmd_version(["hf", "--help"])
    if not hf_ok:
        hf_ok, hf_ver = _cmd_version(["huggingface-cli", "--version"])
    return {
        "schema": "tela-setup-plan/v1",
        "models_root": str(models_root),
        "tier": chosen,
        "preset": preset,
        "mirror_hf": use_hf_mirror,
        "dependencies": {
            "python": {"present": sys.version_info[:2] >= (3, 9),
                        "version": sys.version.split()[0], "required": True},
            "tela": {"present": tela_ok, "version": tela_ver, "required": True,
                     "url": "https://github.com/sfumato-ai/tela/releases"},
            "hf": {"present": hf_ok, "version": hf_ver, "required": False,
                   "hint": "没有 hf/huggingface-cli 时 apply 直接用 HTTPS 断点续传。"},
        },
        "missing": missing,
        "total_gb": round(total, 2),
        "requires_confirmation": True,
        "warning": "apply 会下载官方权重；必须带 --confirmed，且只能由用户确认后执行",
    }


def print_plan(p: dict) -> None:
    print("=== Tela setup plan ===")
    print(f"models root: {p['models_root']}")
    print(f"tier: {p['tier']}  preset: {p['preset']}")
    deps = p["dependencies"]
    for k, v in deps.items():
        mark = "OK " if v.get("present") else "MISS"
        print(f"  [{mark}] {k}: {v.get('version') or v.get('hint', '')}")
    print(f"\n[weights missing: {len(p['missing'])}]  total ~{p['total_gb']:.2f} GB")
    for x in p["missing"]:
        print(f"  - {x['id']}: {x['file']}")
        print(f"      -> {x['target']}")
        if x["url"]:
            print(f"      <- {x['url']}")
        else:
            print(f"      <- 仓库 {x['repo']}（官方未给仓库内路径，需按仓库页面手动下载）")
            if x.get("source_url"):
                print(f"         {x['source_url']}")
    if not p["missing"]:
        print("\nAll present. Nothing to install.")
    print(f"\nPlan fingerprint (approve this exact value): sha256={p.get('plan_sha256', plan_fingerprint(p))}")
    print("\nTo execute, the user must APPROVE this plan, then run:")
    print(f"  python tools/setup_tela.py apply --plan plan.json --confirmed --plan-sha256 {p.get('plan_sha256', plan_fingerprint(p))}")


def download(url: str, dest: Path, approx_gb: float | None = None) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "Mozilla/5.0 (H3-AutoVideo tela setup)"}
    if shutil.which("aria2c"):
        cmd = ["aria2c", "-c", "-x", "4", "-s", "4", "--auto-file-renaming=false",
               "--allow-overwrite=true", "-d", str(dest.parent), "-o", dest.name, url]
        r = subprocess.run(cmd)
        if r.returncode != 0:
            print(f"  download failed: aria2c exit={r.returncode}", file=sys.stderr)
            return False
    else:
        req = urllib.request.Request(url, headers=headers)
        if dest.exists():
            req.add_header("Range", f"bytes={dest.stat().st_size}-")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp, open(
                    dest, "ab" if dest.exists() and resp.status == 206 else "wb") as f:
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
        except Exception as ex:
            print(f"  download failed: {ex}", file=sys.stderr)
            return False
    if not dest.is_file():
        return False
    floor = max(1024, int((approx_gb or 0) * 1e9 * 0.9))
    if dest.stat().st_size < floor:
        print(f"  download incomplete: {dest.stat().st_size} bytes < {floor}", file=sys.stderr)
        return False
    return True


def apply_plan(p: dict, models_root: Path | None = None) -> int:
    print("[APPLY] Installing Tela weights. User confirmation flag verified.")
    root = models_root or Path(p["models_root"])
    deps = p.get("dependencies", {})
    for k in ("python", "tela"):
        if deps.get(k, {}).get("required") and not deps.get(k, {}).get("present"):
            print(f"  MISSING required dependency: {k}", file=sys.stderr)
            if deps[k].get("url"):
                print(f"    install: {deps[k]['url']}", file=sys.stderr)
            return 1
    manual = [x for x in p["missing"] if not x.get("url")]
    if manual:
        print("  MANUAL download required before apply can finish:", file=sys.stderr)
        for x in manual:
            print(f"    - {x['file']}  <- {x.get('repo')}  {x.get('source_url') or ''}",
                  file=sys.stderr)
        print("  These files have no verified in-repo path; download them by hand, then re-run apply.",
              file=sys.stderr)
        return 2
    root.mkdir(parents=True, exist_ok=True)
    failed = []
    for x in p["missing"]:
        dest = root / x["dir"] / x["file"]
        approx = x.get("approx_gb") or 0
        floor = max(1024, int(approx * 1e9 * 0.9)) if approx else 1024
        if dest.is_file() and dest.stat().st_size >= floor:
            print(f"  [weight] {x['id']} already present, skip")
            continue
        if not x.get("url"):
            print(f"  [weight] {x['id']} has no direct URL; download from {x['repo']} manually",
                  file=sys.stderr)
            failed.append(x["id"])
            continue
        print(f"  [weight] {x['id']} -> {dest}")
        if not download(x["url"], dest, x.get("approx_gb")):
            failed.append(x["id"])
    if failed:
        print(f"\n[APPLY] incomplete weights: {', '.join(failed)}; re-run apply to resume.",
              file=sys.stderr)
        return 1
    print("\n[APPLY] done. Run `python tools/tela_env.py check --models <models root>`.")
    return 0


def plan_fingerprint(p: dict) -> str:
    """计划指纹：排除 plan_sha256 自身，按稳定 JSON 计算，绑定用户批准的内容。"""
    body = {k: v for k, v in p.items() if k != "plan_sha256"}
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def with_plan_fingerprint(p: dict) -> dict:
    out = dict(p)
    out["plan_sha256"] = plan_fingerprint(out)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("plan", help="扫描并打印缺失权重（只读）")
    pp.add_argument("--models", help="Tela 模型根目录；缺省读 TELA_MODELS 或 ~/.tela/models")
    pp.add_argument("--tier", choices=("auto", "int8", "nvfp4"), default="auto")
    pp.add_argument("--preset", choices=("video", "image", "all"), default="video")
    pp.add_argument("--mirror-hf", action="store_true")
    pp.add_argument("--out", help="写入 plan JSON")
    pp.add_argument("--json", action="store_true", help="只输出 plan JSON")
    pa = sub.add_parser("apply", help="执行已确认的 plan")
    pa.add_argument("--plan", required=True)
    pa.add_argument("--models", help="覆盖模型根目录")
    pa.add_argument("--confirmed", action="store_true",
                    help="MANDATORY: 用户已看过 plan 并明确同意")
    pa.add_argument("--plan-sha256", default="",
                    help="用户批准的计划指纹；必须与 plan 内容一致")
    a = ap.parse_args()
    if a.cmd == "plan":
        p = with_plan_fingerprint(build_plan(find_models_root(a.models), a.tier,
                                             a.preset, a.mirror_hf))
        if a.json:
            print(json.dumps(p, ensure_ascii=False, indent=2))
        else:
            print_plan(p)
        if a.out:
            Path(a.out).write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
            if not a.json:
                print(f"\nplan written to {a.out}")
        return 0
    if not a.confirmed:
        print("REFUSED: apply requires --confirmed. Show the plan to the user and get explicit approval first.",
              file=sys.stderr)
        return 2
    p = read_json(Path(a.plan))
    if not p.get("requires_confirmation"):
        print("REFUSED: invalid plan (missing requires_confirmation).", file=sys.stderr)
        return 2
    fingerprint = plan_fingerprint(p)
    if p.get("plan_sha256") and p["plan_sha256"] != fingerprint:
        print("REFUSED: plan 内容与 plan_sha256 不一致，计划在批准后被修改；请重新生成并重新确认。",
              file=sys.stderr)
        return 2
    if a.plan_sha256 and a.plan_sha256 != fingerprint:
        print(f"REFUSED: --plan-sha256 与当前 plan 不一致（当前 {fingerprint}）。",
              file=sys.stderr)
        return 2
    print(f"[PLAN] sha256={fingerprint}")
    return apply_plan(p, Path(a.models).expanduser() if a.models else None)


if __name__ == "__main__":
    raise SystemExit(main())
