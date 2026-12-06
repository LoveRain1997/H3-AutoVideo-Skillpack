#!/usr/bin/env python3
"""ComfyUI + MiniMax H3 auto installer with a hard confirmation gate.

Two phases, never combined without explicit user approval:

  python tools/setup_comfyui.py plan [--root DIR]
      Scan the machine and print WHAT IS MISSING + exact download URLs.
      Read-only. Does not download, install, or start anything.

  python tools/setup_comfyui.py apply --plan plan.json --confirmed
      Execute the plan. The --confirmed flag is MANDATORY and means the
      user has seen the plan and approved it. Without it the command
      refuses to run (design-level guard: no silent auto-install).

AI usage contract (see COMFYUI_SETUP_GUIDE.md):
  1. On missing environment -> run `plan`, show the plan to the user.
  2. Ask the user explicitly: "install these? (total ~XX GB)".
  3. ONLY after a clear YES -> run `apply --confirmed`.
  4. Never run apply just because the plan was generated.

Pure stdlib. No auto-start of ComfyUI. No system-wide changes.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

# Canonical catalog (verified 2026-12-05). URLs may be replaced by mirrors
# via --mirror hf (hf-mirror.com) for the HuggingFace-hosted files.
CF_RELEASE = "https://github.com/Comfy-Org/ComfyUI/releases/latest"
CF_VERSION = "v0.47.0"
CF_PACKAGES = {
    "nvidia": f"https://github.com/Comfy-Org/ComfyUI/releases/download/{CF_VERSION}/ComfyUI_windows_portable_nvidia.7z",
    "nvidia_cu126": f"https://github.com/Comfy-Org/ComfyUI/releases/download/{CF_VERSION}/ComfyUI_windows_portable_nvidia_cu126.7z",
    "nvidia_arm64": f"https://github.com/Comfy-Org/ComfyUI/releases/download/{CF_VERSION}/ComfyUI_windows_portable_nvidia_arm64.7z",
    "amd": f"https://github.com/Comfy-Org/ComfyUI/releases/download/{CF_VERSION}/ComfyUI_windows_portable_amd.7z",
    "intel": f"https://github.com/Comfy-Org/ComfyUI/releases/download/{CF_VERSION}/ComfyUI_windows_portable_intel.7z",
}

# Only nodes NOT provided by ComfyUI core (comfy_extras/) belong here.
# Verified 2026-12-05 by per-node registration check against the bundled
# workflow: MiniMaxH3* / TrimAudioDuration / ComfySwitchNode / ResolutionSelector /
# ManualSigmas / ComfyMathExpression / TextGenerate are all CORE - do not add
# T8mars audio/prompt-enhancer or ComfyMath plugins (they only reference those
# names in tests/tools, which caused a previous misclassification).
PLUGINS = {
    "comfyui-videohelpersuite": "https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git",
    "comfyui-easy-use": "https://github.com/kcnick328/ComfyUI-Easy-Use.git",
    "comfyui-kjnodes": "https://github.com/kijai/ComfyUI-KJNodes.git",
    "rgthree-comfy": "https://github.com/rgthree/rgthree-comfy.git",
}

# (id, filename, subdir under models/, url_kind, url, approx_bytes, preset)
# preset: which capability set needs it - "h3" (video), "qwen-image", or "all".
MODELS = [
    ("unet", "Cobijada_H3_Hybrid_Uncensored_pruned_hybrid_int8_convrot_pruned.safetensors",
     "diffusion_models", "hf",
     "https://huggingface.co/Winnougan/Cobijada_Minimax-H3_Hybrid_Pruned_ComfyUI/resolve/main/Cobijada_H3_Hybrid_Uncensored_pruned_hybrid_int8_convrot_pruned.safetensors",
     21_000_000_000, "h3"),
    # dance default workflow UNET (Civitai model 2941735, file 3330613)
    ("unet_dance", "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors",
     "diffusion_models", "direct",
     "https://civitai.com/api/download/models/3330613",
     20_000_000_000, "h3"),
    ("clip", "qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors",
     "text_encoders", "hf",
     "https://huggingface.co/OTMFLY/Qwen3-VL-32B-Ultra-Heretic-MiniMax-H3-ComfyUI-INT8-ConvRot/resolve/main/qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors",
     25_000_000_000, "h3"),
    ("vae_video", "minimax_h3_video_vae_fp16.safetensors", "vae", "hf",
     "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors",
     5_200_000_000, "h3"),
    ("vae_audio", "minimax_h3_audio_vae_fp32.safetensors", "vae", "hf",
     "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors",
     605_000_000, "h3"),
    ("lora_turbo", "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors", "loras", "hf",
     "https://huggingface.co/lightx2v/Minimax-h3-Turbo/resolve/main/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors",
     1_960_000_000, "h3"),
    # Qwen Image 2.1 (image gen, IMAGE_GEN.md) - repo Comfy-Org/Qwen-Image-2.1
    ("qwen_unet", "qwen_image_2.1_turbo_int8_convrot.safetensors", "diffusion_models", "hf",
     "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors",
     7_300_000_000, "qwen-image"),
    ("qwen_clip", "qwen3vl_8b_int8_convrot.safetensors", "text_encoders", "hf",
     "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3vl_8b_int8_convrot.safetensors",
     9_400_000_000, "qwen-image"),
    ("qwen_clip_pe", "qwen3.5_9b_qwen_image_2.1_pe_t2i.int8_convrot.safetensors", "text_encoders", "hf",
     "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3.5_9b_qwen_image_2.1_pe_t2i.int8_convrot.safetensors",
     9_000_000_000, "qwen-image"),
    ("qwen_vae", "qwen_image_2.1_vae_bf16.safetensors", "vae", "hf",
     "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/vae/qwen_image_2.1_vae_bf16.safetensors",
     700_000_000, "qwen-image"),
    ("qwen_lora_consistency", "Qwen2.1 一致性无偏移_GH_V1.0.safetensors", "loras", "hf",
     "https://huggingface.co/GooHAI/Qwen-image-2.1_loras/resolve/main/Qwen2.1%20%E4%B8%80%E8%87%B4%E6%80%A7%E6%97%A0%E5%81%8F%E7%A7%BB_GH_V1.0.safetensors",
     600_000_000, "qwen-image"),
]


def mirror(url: str, use_hf: bool) -> str:
    return url.replace("https://huggingface.co", "https://hf-mirror.com") if use_hf else url


def _desktop_candidates() -> list[Path]:
    """ComfyUI Desktop official locations (docs.comfy.org):
    %APPDATA%/ComfyUI/config.json `basePath` = install root chosen in the app;
    builds under %LOCALAPPDATA%/Comfy-Desktop/ComfyUI-Installs (legacy
    %USERPROFILE%/ComfyUI-Installs). Returns candidate roots to probe."""
    out: list[Path] = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        cfg = Path(appdata) / "ComfyUI" / "config.json"
        if cfg.is_file():
            try:
                bp = json.loads(cfg.read_text(encoding="utf-8", errors="ignore")).get("basePath")
                if bp:
                    out.append(Path(bp))
            except Exception:
                pass
    bases = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        bases.append(Path(local) / "Comfy-Desktop" / "ComfyUI-Installs")
    bases.append(Path.home() / "ComfyUI-Installs")
    for b in bases:
        if b.is_dir():
            out.extend(p for p in sorted(b.iterdir()) if p.is_dir())
    return out


def find_comfy_root(explicit: str | None) -> Path | None:
    """Standard order: explicit > COMFYUI_DIR > Desktop config/installs > generic
    drive-root conventions. Never user- or machine-specific paths (shipped package)."""
    def has_main(p: Path) -> bool:
        return (p / "main.py").is_file()

    if explicit:
        p = Path(explicit)
        return p if has_main(p) else None
    env = os.environ.get("COMFYUI_DIR")
    if env and has_main(Path(env)):
        return Path(env)
    for cand in _desktop_candidates():
        for p in (cand, cand / "ComfyUI"):
            if has_main(p):
                return p
    for drv in ("C", "D", "E", "F", "G"):
        for cand in (f"{drv}:\\ComfyUI", f"{drv}:\\ComfyUI_windows_portable",
                     f"{drv}:\\ComfyUI_windows_portable_nvidia"):
            if has_main(Path(cand)):
                return Path(cand)
    home = Path.home() / "ComfyUI"
    return home if has_main(home) else None


def model_roots(root: Path | None) -> list[Path]:
    """ComfyUI root models dir + extra_model_paths.yaml roots + Desktop shared dir."""
    roots: list[Path] = []
    if root is None:
        return roots
    roots.append(root / "models")
    cfg = root / "extra_model_paths.yaml"
    if cfg.is_file():
        try:
            text = cfg.read_text(encoding="utf-8", errors="ignore")
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("base_path:"):
                    base = s.split(":", 1)[1].strip().strip('"\'')
                    if base:
                        p = Path(base)
                        roots.append(p / "models" if p.name != "models" else p)
        except Exception:
            pass
    # ComfyUI Desktop shared models (official default) + generic Documents layout
    local = os.environ.get("LOCALAPPDATA")
    for shared in (Path(local) / "Comfy-Desktop" / "ComfyUI-Shared" / "models" if local else None,
                   Path.home() / "ComfyUI-Shared" / "models",
                   Path.home() / "Documents" / "ComfyUI" / "models"):
        if shared and shared.is_dir():
            roots.append(shared)
    return roots


def model_present(root: Path | None, subdir: str, filename: str) -> Path | None:
    for mr in model_roots(root):
        for cand in (mr / subdir / filename, mr / subdir / "h3" / filename):
            if cand.is_file() and cand.stat().st_size > 1024 * 1024:
                return cand
    return None


def build_plan(root: Path | None, gpu: str, use_hf: bool, preset: str = "all") -> dict:
    missing = {"comfy": None, "plugins": [], "models": []}

    if root is None:
        missing["comfy"] = {"gpu": gpu, "url": CF_PACKAGES[gpu], "size_hint": "~7-10 GB (compressed)"}
    else:
        cn = root / "custom_nodes"
        for name, url in PLUGINS.items():
            if not any(cn.iterdir()) if cn.is_dir() else True:
                missing["plugins"].append({"name": name, "url": url})
                continue
            if not any(p.name.lower() == name.lower() for p in cn.iterdir()):
                missing["plugins"].append({"name": name, "url": url})

    presets = ({"h3", "qwen-image"} if preset == "all"
               else {preset} if preset in ("h3", "qwen-image") else set())
    for mid, fn, sub, kind, url, size, pre in MODELS:
        if pre not in presets:
            continue
        if model_present(root, sub, fn) is None:
            missing["models"].append({
                "id": mid, "file": fn, "target": f"models/{sub}/{fn}",
                "url": mirror(url, use_hf), "bytes": size, "preset": pre,
                "note": "taeh3.safetensors is a TAE fast VAE in models/vae_approx/, not a plugin resource",
            })

    total = sum(m["bytes"] for m in missing["models"])
    return {
        "version": 1,
        "root": str(root) if root else None,
        "gpu": gpu,
        "mirror_hf": use_hf,
        "preset": preset,
        "missing": missing,
        "total_model_bytes": total,
        "requires_confirmation": True,
        "warning": "apply is a destructive/expensive operation; requires explicit --confirmed after user approval",
    }


def print_plan(p: dict) -> None:
    m = p["missing"]
    print("=== ComfyUI setup plan ===")
    print(f"root: {p['root'] or '<not found - fresh install>'}")
    if m["comfy"]:
        print(f"\n[ComfyUI] NOT INSTALLED - gpu={m['comfy']['gpu']}")
        print(f"  {m['comfy']['url']}  ({m['comfy']['size_hint']})")
    print(f"\n[plugins missing: {len(m['plugins'])}]")
    for x in m["plugins"]:
        print(f"  - {x['name']}: {x['url']}")
    print(f"\n[models missing: {len(m['models'])}]  total ~{p['total_model_bytes']/1e9:.1f} GB")
    for x in m["models"]:
        print(f"  - {x['id']}: {x['file']}")
        print(f"      -> {x['target']}")
        print(f"      <- {x['url']}")
    if not (m["comfy"] or m["plugins"] or m["models"]):
        print("\nAll present. Nothing to install.")
    print("\nTo execute, the user must APPROVE this plan, then run:")
    print("  python tools/setup_comfyui.py apply --plan plan.json --confirmed")


def download(url: str, dest: Path) -> bool:
    """Download with aria2c (resume) if available, else urllib with Range resume."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if shutil.which("aria2c"):
        r = subprocess.run(["aria2c", "-c", "-x", "4", "-s", "4", "-d", str(dest.parent),
                            "-o", dest.name, url])
        return r.returncode == 0
    # urllib resume: send Range if partial file exists
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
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
        return dest.stat().st_size > 1024 * 1024
    except Exception as ex:
        print(f"  download failed: {ex}", file=sys.stderr)
        return False


def apply_plan(p: dict, root: Path | None) -> int:
    print("[APPLY] Installing. User confirmation flag verified.")
    if p["missing"]["comfy"]:
        print("  ComfyUI portable package must be downloaded and extracted manually "
              "(7z extraction is OS-specific). URL:")
        print("  " + p["missing"]["comfy"]["url"])
        print("  Extract to a short ASCII path, e.g. D:\\ComfyUI_windows_portable")
        print("  Then re-run `plan --root <that path>` to continue with plugins/models.")
    if root is None:
        print("  No ComfyUI root yet. Install it first, then re-run plan.")
        return 1
    cn = root / "custom_nodes"
    cn.mkdir(parents=True, exist_ok=True)
    for x in p["missing"]["plugins"]:
        target = cn / x["name"]
        print(f"  [plugin] {x['name']}")
        r = subprocess.run(["git", "clone", x["url"], str(target)])
        if r.returncode != 0:
            print("    clone failed - install manually via ComfyUI Manager", file=sys.stderr)
    for x in p["missing"]["models"]:
        dest = root / x["target"]
        print(f"  [model] {x['id']} -> {dest}")
        download(x["url"], dest)
    print("\n[APPLY] done. Start ComfyUI manually and run `python run_all.py --check`.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    pp = sub.add_parser("plan", help="Scan and show what is missing (read-only)")
    pp.add_argument("--root", help="ComfyUI root (folder containing main.py)")
    pp.add_argument("--gpu", default="nvidia", choices=list(CF_PACKAGES))
    pp.add_argument("--mirror-hf", action="store_true", help="Use hf-mirror.com for HuggingFace files")
    pp.add_argument("--preset", default="all", choices=["all", "h3", "qwen-image"],
                    help="capability set: h3 video, qwen-image (IMAGE_GEN), or all")
    pp.add_argument("--out", help="Write plan JSON to this file")

    pa = sub.add_parser("apply", help="Execute a confirmed plan")
    pa.add_argument("--plan", required=True, help="Path to plan JSON from `plan`")
    pa.add_argument("--confirmed", action="store_true",
                    help="MANDATORY: user has seen the plan and explicitly approved it")

    a = ap.parse_args()
    if a.cmd == "plan":
        root = find_comfy_root(a.root)
        p = build_plan(root, a.gpu, a.mirror_hf, a.preset)
        print_plan(p)
        if a.out:
            Path(a.out).write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"\nplan written to {a.out}")
        return 0

    if not a.confirmed:
        print("REFUSED: apply requires --confirmed. Show the plan to the user and get explicit approval first.",
              file=sys.stderr)
        return 2
    p = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    if not p.get("requires_confirmation"):
        print("REFUSED: invalid plan (missing requires_confirmation).", file=sys.stderr)
        return 2
    return apply_plan(p, Path(p["root"]) if p["root"] else None)


if __name__ == "__main__":
    raise SystemExit(main())
