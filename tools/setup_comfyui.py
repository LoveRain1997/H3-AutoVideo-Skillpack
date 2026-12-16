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
import hashlib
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
    "comfyui-easy-use": "https://github.com/yolain/ComfyUI-Easy-Use.git",
    "comfyui-kjnodes": "https://github.com/kijai/ComfyUI-KJNodes.git",
    "rgthree-comfy": "https://github.com/rgthree/rgthree-comfy.git",
}

DEFAULT_PLUGINS = frozenset(PLUGINS)
# Additional dependencies are opt-in via actual workflow nodes only.
PLUGINS.update({
    "comfyui-minimax-h3-audio-T8": "https://github.com/T8mars/comfyui-minimax-h3-audio-T8.git",
    "comfyui-minimax-h3-prompt-enhancer-T8": "https://github.com/T8mars/comfyui-minimax-h3-prompt-enhancer-T8.git",
    "ComfyMath": "https://github.com/evanspearman/ComfyMath.git",
    "ComfyUI_Comfyroll_CustomNodes": "https://github.com/Suzie1/ComfyUI_Comfyroll_CustomNodes.git",
})

PLUGIN_NODES = {
    "comfyui-minimax-h3-audio-T8": {
        "MiniMaxH3AudioConditioningT8", "MiniMaxH3AVDecodeT8", "MiniMaxH3DualClockSamplerT8",
        "MiniMaxH3SemanticBridgeApplyT8", "MiniMaxH3SemanticBridgeConfigT8", "SolAttnMiniMax",
        "MiniMaxH3LearnedLatentUpscaleT8Advanced", "MiniMaxH3ChunkFeedForwardT8Advanced",
        "MiniMaxH3LearnedTwoPassParityPlanT8Advanced", "MiniMaxH3TwoPassLatentReconcileT8Advanced",
        "MiniMaxH3TwoPassDetailMixerT8Advanced"},
    "comfyui-minimax-h3-prompt-enhancer-T8": {
        "MiniMaxH3PromptEnhancerT8", "T8PerformanceDirectorConfig", "T8ColorStyleConfig"},
    "ComfyMath": {"CM_FloatToInt"},
    "ComfyUI_Comfyroll_CustomNodes": {"CR Prompt Text"},
    "comfyui-videohelpersuite": {"VHS_LoadVideo", "VHS_LoadVideoPath", "VHS_VideoCombine"},
    "comfyui-easy-use": {"easy showAnything", "easy cleanGpuUsed"},
    "comfyui-kjnodes": {"ModelPreviewOverrideKJ", "GetImageRangeFromBatch",
                         "MiniMaxH3MemoryEfficientSageAttentionPatch"},
    "rgthree-comfy": {"Fast Groups Bypasser (rgthree)", "Power Lora Loader (rgthree)",
                      "Seed (rgthree)", "Image Comparer (rgthree)"},
}


def plugin_for_node(kind):
    return next((name for name, nodes in PLUGIN_NODES.items() if kind in nodes), None)


def workflow_nodes(paths):
    """Inspect UI files including editor nodes, or the actual API graph."""
    kinds = set()
    for path in paths:
        doc = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(doc, dict):
            raise ValueError(f"{path} 需要 ComfyUI UI 或 API JSON")
        if isinstance(doc.get("nodes"), list):
            nodes = list(doc["nodes"])
            for group in (doc.get("definitions") or {}).get("subgraphs", []):
                nodes.extend(group["nodes"])
            field = "type"
        else:
            nodes = list(doc.get("prompt", doc).values())
            field = "class_type"
        if not nodes or any(not isinstance(n, dict) or not isinstance(n.get(field), str)
                            or not n[field].strip() for n in nodes):
            raise ValueError(f"{path} 没有有效的 ComfyUI 节点，请检查工作流格式")
        kinds.update(n[field] for n in nodes)
    return kinds


def plugin_inventory(root, kinds=None):
    folder = root / "custom_nodes" if root else None
    entries = list(folder.iterdir()) if folder and folder.is_dir() else []
    rows = []
    for name, url in PLUGINS.items():
        matches = sorted(PLUGIN_NODES[name] & kinds) if kinds is not None else []
        if (kinds is None and name not in DEFAULT_PLUGINS) or (kinds is not None and not matches):
            continue
        paths = [p for p in entries if p.name.casefold() == name.casefold()]
        path = paths[0] if paths else None
        state = "missing"
        if path:
            state = "files_found" if len(paths) == 1 and (path / "__init__.py").is_file() else "inspect"
        rows.append({"name": name, "url": url, "nodes": matches, "state": state,
                     "target": "custom_nodes/" + (path.name if path else name),
                     "requirements": str(path / "requirements.txt")
                     if path and (path / "requirements.txt").is_file() else None})
    return rows


# 7zr 是 7-Zip 官方的独立解压器（约 600KB），不写注册表、不需要安装。
SEVENZR_URL = "https://www.7-zip.org/a/7zr.exe"
DEPENDENCY_HINTS = {
    "git": {
        "url": "https://git-scm.com/download/win",
        "hint": "插件通过 git clone 安装；没有 git 时只能手动装插件。",
    },
    "ffmpeg": {
        "url": "https://www.gyan.dev/ffmpeg/builds/",
        "hint": "用于分段合并与音视频探测；缺失时仍能出分段，但没有成片。",
    },
    "7z": {
        "url": SEVENZR_URL,
        "hint": "解压 ComfyUI 便携包；Windows 下可由 apply 自动下载 7zr.exe。",
    },
    "aria2": {
        "url": "https://aria2.github.io/",
        "hint": "可选；没有时回退到 Python 断点续传。",
    },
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
    def locate(base):
        base = Path(base).expanduser().resolve()
        for p in (base, base / "ComfyUI", base / "ComfyUI_windows_portable" / "ComfyUI"):
            if (p / "main.py").is_file():
                return p
        return None

    if explicit:
        return locate(explicit)
    env = os.environ.get("COMFYUI_DIR")
    if env and (found := locate(env)):
        return found
    for cand in _desktop_candidates():
        if found := locate(cand):
            return found
    if os.name == "nt":
        for drv in "CDEFG":
            for name in ("ComfyUI", "ComfyUI_windows_portable", "ComfyUI_windows_portable_nvidia"):
                if found := locate(Path(f"{drv}:/") / name):
                    return found
    return locate(Path.home() / "ComfyUI") or locate(Path.home() / "ComfyUI_windows_portable")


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


def model_present(root: Path | None, subdir: str, filename: str,
                  expected_bytes: int = 0) -> Path | None:
    """预期体积已知时，部分下载不算已安装；未知时只排除空文件。"""
    floor = max(1024 * 1024, int(expected_bytes * 0.95)) if expected_bytes else 1024 * 1024
    for mr in model_roots(root):
        for cand in (mr / subdir / filename, mr / subdir / "h3" / filename):
            if cand.is_file() and cand.stat().st_size >= floor:
                return cand
    return None


def _data_home() -> Path:
    return Path(os.environ.get("H3AV_HOME") or (Path.home() / ".h3-autovideo"))


def bundled_7zr() -> Path:
    return _data_home() / "bin" / ("7zr.exe" if os.name == "nt" else "7zr")


def find_7z() -> str | None:
    """优先系统 7z/7zr，其次 H3AV_HOME/bin 下的 7zr。"""
    for name in ("7z", "7zr"):
        hit = shutil.which(name)
        if hit:
            return hit
    local = bundled_7zr()
    return str(local) if local.is_file() else None


def _cmd_version(argv: list[str]) -> tuple[bool, str]:
    exe = shutil.which(argv[0])
    if not exe:
        return False, ""
    try:
        r = subprocess.run([exe, *argv[1:]], capture_output=True, text=True,
                           timeout=15, errors="ignore")
    except Exception:
        return False, ""
    text = (r.stdout or r.stderr or "").strip().splitlines()
    version = text[0].strip() if text else ""
    return r.returncode == 0, version[:160]


def probe_dependencies(*, need_git=True, need_archive=True) -> dict:
    """检查脚本真正依赖的外部程序。只读，不安装任何东西。"""
    py_ok = sys.version_info[:2] >= (3, 9)
    git_ok, git_ver = _cmd_version(["git", "--version"])
    seven = find_7z()
    ffmpeg_ok, ffmpeg_ver = _cmd_version(["ffmpeg", "-version"])
    probe_ok, probe_ver = _cmd_version(["ffprobe", "-version"])
    aria_ok, aria_ver = _cmd_version(["aria2c", "--version"])
    items = [
        {
            "id": "python", "label": "Python 3.9+", "required": True,
            "present": py_ok, "version": sys.version.split()[0],
            "hint": "脚本本身运行在 Python 3.9+；建议 3.13。",
        },
        {
            "id": "git", "label": "Git", "required": need_git,
            "present": git_ok, "version": git_ver,
            **DEPENDENCY_HINTS["git"],
        },
        {
            "id": "7z", "label": "7-Zip / 7zr", "required": need_archive,
            "present": bool(seven), "version": seven or "",
            **DEPENDENCY_HINTS["7z"],
            "auto_install": True,
        },
        {
            "id": "ffmpeg", "label": "FFmpeg", "required": False,
            "present": ffmpeg_ok, "version": ffmpeg_ver,
            **DEPENDENCY_HINTS["ffmpeg"],
        },
        {
            "id": "ffprobe", "label": "FFprobe", "required": False,
            "present": probe_ok, "version": probe_ver,
            "url": DEPENDENCY_HINTS["ffmpeg"]["url"], "hint": "用于音视频轨道和时长检查，随 FFmpeg 安装。",
        },
        {
            "id": "aria2", "label": "aria2c（可选）", "required": False,
            "present": aria_ok, "version": aria_ver,
            **DEPENDENCY_HINTS["aria2"],
        },
    ]
    return {
        "items": items,
        "blocking": [x["id"] for x in items if x["required"] and not x["present"]
                     and not x.get("auto_install")],
        "auto_installable": [x["id"] for x in items if x["required"] and not x["present"]
                             and x.get("auto_install")],
    }


def _install_target(install_root: str | None) -> Path:
    if install_root:
        return Path(install_root).expanduser().resolve()
    # 不写死盘符；默认放在用户目录，plan 会明确打印，用户可用 --root 改。
    return Path.home() / "ComfyUI_windows_portable"


def build_plan(root: Path | None, gpu: str, use_hf: bool, preset: str = "all",
               install_root: str | None = None, unet: str = "both", *, kinds=None) -> dict:
    missing = {"comfy": None, "plugins": [], "models": []}
    if preset == "plugins" and not root:
        raise ValueError("仅安装插件需要已有 ComfyUI，请用 --root 指向含 main.py 的目录或便携版外层目录")
    plugins = plugin_inventory(root, kinds)
    missing["plugins"] = [row for row in plugins if row["state"] == "missing"]
    deps = probe_dependencies(need_git=bool(missing["plugins"]), need_archive=root is None)
    skip_unet = {"unet"} if unet == "dance" else ({"unet_dance"} if unet == "drama" else set())

    if root is None:
        target = _install_target(install_root)
        missing["comfy"] = {
            "gpu": gpu,
            "url": CF_PACKAGES[gpu],
            "archive": Path(CF_PACKAGES[gpu]).name,
            "target": str(target),
            "size_hint": "~7-10 GB (compressed)",
            "note": "apply 会下载并解压到 target；解压后自动定位 main.py。",
        }

    presets = ({"h3", "qwen-image"} if preset == "all"
               else {preset} if preset in ("h3", "qwen-image") else set())
    for mid, fn, sub, kind, url, size, pre in MODELS:
        if pre not in presets or mid in skip_unet:
            continue
        if model_present(root, sub, fn, size) is None:
            missing["models"].append({
                "id": mid, "file": fn, "target": f"models/{sub}/{fn}",
                "url": mirror(url, use_hf), "bytes": size, "preset": pre,
                "note": "taeh3.safetensors is a TAE fast VAE in models/vae_approx/, not a plugin resource",
            })

    total = sum(m["bytes"] for m in missing["models"])
    return {
        "version": 2,
        "root": str(root) if root else None,
        "install_root": str(_install_target(install_root)) if root is None else str(root),
        "gpu": gpu,
        "mirror_hf": use_hf,
        "preset": preset,
        "unet": unet,
        "dependencies": deps,
        "plugins": plugins,
        "workflow_scoped": kinds is not None,
        "unmapped_nodes": sorted(k for k in kinds or () if not plugin_for_node(k)),
        "missing": missing,
        "total_model_bytes": total,
        "requires_confirmation": True,
        "warning": ("仅安装计划内缺失插件，须用户确认" if preset == "plugins" else
                    "apply 按计划安装引擎、插件或模型，须用户确认"),
    }



def print_plan(p: dict, output=None) -> None:
    m = p["missing"]
    deps = p.get("dependencies", {})
    print("=== ComfyUI setup plan ===")
    print(f"root: {p['root'] or '<not found - fresh install>'}")
    print(f"preset: {p.get('preset', 'all')}  unet: {p.get('unet', 'both')}")
    if p.get("install_root") and not p["root"]:
        print(f"install target: {p['install_root']}")
    print(f"\n[dependencies]")
    for x in deps.get("items", []):
        mark = "OK " if x.get("present") else ("AUTO" if x.get("auto_install") else "MISS")
        print(f"  [{mark}] {x['id']}: {x.get('version') or x.get('hint', '')}")
        if not x.get("present") and x.get("url"):
            print(f"         -> {x['url']}")
    if m["comfy"]:
        print(f"\n[ComfyUI] NOT INSTALLED - gpu={m['comfy']['gpu']}")
        print(f"  {m['comfy']['url']}  ({m['comfy']['size_hint']})")
        print(f"  target: {m['comfy']['target']}")
    print(f"\n[插件] 缺少 {len(m['plugins'])} 个，仅检查文件，节点加载状态须用 capability platform 核对")
    if p.get("workflow_scoped"):
        print("  按工作流匹配已登记插件，UI 包含编辑器和旁路节点。未匹配节点不会自动猜测来源。")
        if p["unmapped_nodes"]:
            print(f"  另有 {len(p['unmapped_nodes'])} 种节点未映射到插件（含核心节点，不代表缺失），详见计划 unmapped_nodes")
    for x in p["plugins"]:
        mark = {"files_found": "文件存在", "missing": "待安装", "inspect": "目录异常，需人工核对"}[x["state"]]
        print(f"  [{mark}] {x['name']}  {', '.join(x['nodes'])}")
        print(f"      -> {x['target']}  <- {x['url']}")
        if x["requirements"]:
            print(f"      Python 依赖清单（未自动安装） {x['requirements']}")
    if p["preset"] == "plugins":
        print("\n仅插件模式，未检查模型，不下载模型或引擎。")
    else:
        print(f"\n[models missing: {len(m['models'])}]  total ~{p['total_model_bytes']/1e9:.1f} GB")
    for x in m["models"]:
        print(f"  - {x['id']}: {x['file']}")
        print(f"      -> {x['target']}")
        print(f"      <- {x['url']}")
    if not (m["comfy"] or m["plugins"] or m["models"]):
        print("\n没有待下载项目，请检查上方异常和节点加载状态。")
        return
    pin = p.get("plan_sha256", plan_fingerprint(p))
    print(f"\nPlan fingerprint (approve this exact value): sha256={pin}")
    if not output:
        print("预览未保存。需要安装时请加 --out plan.json 重新生成计划并确认。")
        return
    print("用户确认后才可执行")
    print(f'  python tools/setup_comfyui.py apply --plan "{output}" --confirmed --plan-sha256 {pin}')



def download(url: str, dest: Path, expected_bytes: int = 0) -> bool:
    """断点续传下载；完成后按 expected_bytes 做完整性下限校验。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "Mozilla/5.0 (H3-AutoVideo setup)"}
    token = os.environ.get("CIVITAI_TOKEN")
    if token and "civitai.com" in url:
        headers["Authorization"] = f"Bearer {token}"

    if shutil.which("aria2c"):
        cmd = ["aria2c", "-c", "-x", "4", "-s", "4",
               "--auto-file-renaming=false", "--allow-overwrite=true",
               "--header", f"User-Agent: {headers['User-Agent']}"]
        if "Authorization" in headers:
            cmd += ["--header", f"Authorization: {headers['Authorization']}"]
        cmd += ["-d", str(dest.parent), "-o", dest.name, url]
        r = subprocess.run(cmd)
        ok = r.returncode == 0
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
            ok = True
        except Exception as ex:
            print(f"  download failed: {ex}", file=sys.stderr)
            return False

    if not ok:
        print(f"  download failed: aria2c exit={r.returncode}", file=sys.stderr)
        return False
    if not dest.is_file():
        print(f"  download failed: {dest} not created", file=sys.stderr)
        return False
    size = dest.stat().st_size
    floor = max(1024 * 1024, int(expected_bytes * 0.95)) if expected_bytes else 1024
    if size < floor:
        print(f"  download incomplete: {size} bytes < {floor} expected floor", file=sys.stderr)
        return False
    return True


def ensure_7zr() -> str | None:
    """没有 7z 时下载官方 7zr 到 H3AV_HOME/bin；不写注册表。"""
    hit = find_7z()
    if hit:
        return hit
    if os.name != "nt":
        print("  no 7z/7zr; install p7zip or extract manually", file=sys.stderr)
        return None
    dest = bundled_7zr()
    print(f"  [dep] download 7zr -> {dest}")
    if not download(SEVENZR_URL, dest, 300_000):
        return None
    return str(dest)


def extract_archive(archive: Path, dest: Path) -> bool:
    seven = ensure_7zr()
    if not seven:
        return False
    dest.mkdir(parents=True, exist_ok=True)
    print(f"  [extract] {archive.name} -> {dest}")
    r = subprocess.run([seven, "x", str(archive), f"-o{dest}", "-y"])
    return r.returncode == 0


def find_root_under(base: Path) -> Path | None:
    """解压后定位真正的 ComfyUI 根（含 main.py），兼容多一层目录。"""
    if (base / "main.py").is_file():
        return base
    for cand in (base / "ComfyUI", base / "ComfyUI_windows_portable", base / "ComfyUI_windows_portable" / "ComfyUI"):
        if (cand / "main.py").is_file():
            return cand
    for main in base.rglob("main.py"):
        if main.parent.name.lower() == "comfyui" or (main.parent / "custom_nodes").is_dir():
            return main.parent
    return None


def apply_plan(p: dict, root: Path | None, install_root: str | None = None) -> int:
    if p.get("preset") == "plugins" and (not root or p["missing"]["models"] or p["missing"]["comfy"]):
        print("插件计划不能安装引擎或模型，请重新生成。", file=sys.stderr)
        return 2
    print("[APPLY] Installing. User confirmation flag verified.")
    deps = p.get("dependencies", {})
    blocking = [x for x in deps.get("items", [])
                if x.get("required") and not x.get("present") and not x.get("auto_install")]
    if blocking:
        for x in blocking:
            print(f"  MISSING required dependency: {x['id']} ({x.get('hint', '')})")
            if x.get("url"):
                print(f"    install: {x['url']}")
        print("  Resolve the dependencies above, then re-run plan/apply.", file=sys.stderr)
        return 1

    if p["missing"]["comfy"]:
        c = p["missing"]["comfy"]
        target = Path(install_root or c["target"]).expanduser()
        archive = target.parent / c["archive"]
        print(f"  [comfy] download {c['url']}")
        print(f"          -> {archive}")
        if not download(c["url"], archive):
            return 1
        if not extract_archive(archive, target):
            print("  ComfyUI extraction failed; install 7-Zip and retry.", file=sys.stderr)
            return 1
        found = find_root_under(target)
        if not found:
            print(f"  ComfyUI extracted but main.py not found under {target}", file=sys.stderr)
            return 1
        root = found
        print(f"  ComfyUI root: {root}")
        # Preserve the approved plugin and model scope after extraction.
    if root is None:
        print("  No ComfyUI root yet. Pass --root <install dir> to apply.", file=sys.stderr)
        return 1

    cn = root / "custom_nodes"
    if p["missing"]["plugins"]:
        cn.mkdir(parents=True, exist_ok=True)
    failed = ["plugin:" + x["name"] for x in p.get("plugins", []) if x["state"] == "inspect"]
    for x in p["missing"]["plugins"]:
        target = cn / x["name"]
        if target.exists():
            if not (target / "__init__.py").is_file():
                failed.append(f"plugin:{x['name']}")
            print(f"  [plugin] {target} 已存在，保留原文件")
            continue
        print(f"  [plugin] {x['name']}")
        r = subprocess.run(["git", "clone", "--depth", "1", x["url"], str(target)])
        if r.returncode != 0 or not (target / "__init__.py").is_file():
            print("    clone failed - install manually via ComfyUI Manager", file=sys.stderr)
            failed.append(f"plugin:{x['name']}")

    for x in p["missing"]["models"]:
        dest = root / x["target"]
        if dest.is_file() and dest.stat().st_size >= x["bytes"] * 0.95:
            print(f"  [model] {x['id']} already complete, skip")
            continue
        print(f"  [model] {x['id']} -> {dest}")
        if not download(x["url"], dest, x.get("bytes", 0)):
            failed.append(f"model:{x['id']}")
    if failed:
        print(f"\n[APPLY] incomplete items: {', '.join(failed)}; re-run apply to resume.",
              file=sys.stderr)
        return 1
    print("\n[APPLY] 文件已就位。检查插件 requirements.txt，重启 ComfyUI 后使用 capability platform --project P 复核节点。")
    return 0


def plan_fingerprint(p: dict) -> str:
    """计划指纹：排除 plan_sha256 自身，按稳定 JSON 计算。"""
    body = {k: v for k, v in p.items() if k != "plan_sha256"}
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def with_plan_fingerprint(p: dict) -> dict:
    out = dict(p)
    out["plan_sha256"] = plan_fingerprint(out)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    pp = sub.add_parser("plan", help="Scan and show what is missing (read-only)")
    pp.add_argument("--root", help="ComfyUI 根目录、便携版外层目录或新安装目标")
    pp.add_argument("--gpu", default="nvidia", choices=list(CF_PACKAGES))
    pp.add_argument("--mirror-hf", action="store_true", help="Use hf-mirror.com for HuggingFace files")
    pp.add_argument("--preset", default="all", choices=["all", "h3", "qwen-image", "plugins"],
                    help="capability set: h3 video, qwen-image (IMAGE_GEN), plugins (existing ComfyUI only), or all")
    pp.add_argument("--unet", default="both", choices=["both", "drama", "dance"],
                    help="h3 底模二选一：drama=短剧 Cobijada，dance=舞蹈 b25-49；默认两个都列")
    pp.add_argument("--workflow", action="append", help="按实际 UI/API JSON 筛选插件，可重复指定。模型由 --preset 决定")
    pp.add_argument("--out", help="Write plan JSON to this file")

    pa = sub.add_parser("apply", help="Execute a confirmed plan")
    pa.add_argument("--plan", required=True, help="Path to plan JSON from `plan`")
    pa.add_argument("--root", help="核对已批准的安装目录，变更路径请重新生成计划")
    pa.add_argument("--confirmed", action="store_true",
                    help="MANDATORY: user has seen the plan and explicitly approved it")
    pa.add_argument("--plan-sha256", default="",
                    help="用户批准的计划指纹；必须与 plan 内容一致")

    a = ap.parse_args()
    if a.cmd == "plan":
        root = find_comfy_root(a.root)
        install_root = a.root if (a.root and root is None) else None
        try:
            kinds = workflow_nodes(a.workflow) if a.workflow else None
            p = with_plan_fingerprint(build_plan(root, a.gpu, a.mirror_hf, a.preset,
                                                 install_root=install_root, unet=a.unet, kinds=kinds))
        except (OSError, ValueError, KeyError, AttributeError, TypeError) as exc:
            ap.error(f"无法生成安装计划，请核对路径与工作流格式。{exc}")
        if a.out:
            output = Path(a.out).resolve()
            if any(output == Path(path).resolve() for path in a.workflow or []):
                ap.error("安装计划不能覆盖输入工作流，请改用其他 --out 路径")
            try:
                output.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError as exc:
                ap.error(f"无法保存计划，请核对 --out 路径。{exc}")
        print_plan(p, a.out)
        if a.out:
            print(f"\nplan written to {a.out}")
        return 0

    if not a.confirmed:
        print("REFUSED: apply requires --confirmed. Show the plan to the user and get explicit approval first.",
              file=sys.stderr)
        return 2
    try:
        p = json.loads(Path(a.plan).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        ap.error(f"无法读取安装计划，请重新生成。{exc}")
    if not isinstance(p, dict) or not isinstance(p.get("missing"), dict) or not p.get("install_root"):
        ap.error("安装计划格式不完整，请重新生成")
    missing = p["missing"]
    if ("comfy" not in missing or not isinstance(missing.get("plugins"), list)
            or not isinstance(missing.get("models"), list)
            or any(not isinstance(x, dict) or not isinstance(x.get("name"), str)
                   or x["name"] not in PLUGINS or PLUGINS[x["name"]] != x.get("url")
                   for x in missing["plugins"])):
        ap.error("插件清单不完整或来源不匹配，请重新生成计划")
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
    root = Path(p["root"]) if p.get("root") else None
    if root and not (root / "main.py").is_file():
        ap.error("原 ComfyUI 路径已失效，请重新生成计划")
    if a.root:
        actual = find_comfy_root(a.root) if root else Path(a.root).expanduser().resolve()
        if actual != Path(p["install_root"]).resolve():
            ap.error("安装路径与已确认计划不一致，请使用新路径重新生成计划")
    return apply_plan(p, root, install_root=a.root)


if __name__ == "__main__":
    raise SystemExit(main())
