"""Portable installation defaults; never overwrite explicit host configuration."""
from pathlib import Path
import os

def apply_defaults(root: Path, env=None):
    env = os.environ if env is None else env
    root = Path(root).resolve()
    if root.name.lower() != "skillpack":
        return env
    base = root.parent
    # Require a portable runtime marker, not merely an arbitrary directory name.
    if not (base / "runtime").is_dir():
        return env
    models = base / "models"
    if models.is_dir():
        if not any(env.get(k) for k in ("COMFYUI_MODELS_DIR", "COMFYUI_MODELS", "H3_CF_MODELS")):
            env["COMFYUI_MODELS_DIR"] = str(models)
        env.setdefault("TELA_MODELS", str(models))
    cf = base / "ComfyUI"
    if (cf / "main.py").is_file():
        env.setdefault("COMFYUI_ROOT", str(cf))
    return env
