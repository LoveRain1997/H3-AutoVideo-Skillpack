#!/usr/bin/env python3
"""Formal visual asset generation uses the registered local ComfyUI image adapter only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
CATALOG_PATH = REPO / "core" / "abstraction" / "capability-catalog.json"
CAPABILITY_ID = "visual.image_generation"
REQUEST_SCHEMA = "preview-image-request/v1"

# Files whose content defines what the local implementation does with a request.
IDENTITY_FILES = {
    "adapter_cli": "tools/gen_image.py",
    "workflow_template": "templates/qwen21-image/qwen21-图生图-ui.json",
    "ui_to_api": "tools/workflow-tools/ui_to_api.py",
    "asset_canvas": "tools/asset_canvas.py",
}
# Facts that shape an output but cannot be verified from repository files; reported, never filled in.
EVIDENCE_MISSING = ("model_weights", "comfyui_version", "output_resolution")

ALIASES = {
    "qwen": "qwen",
    "qwen2.1": "qwen",
    "qwen21": "qwen",
    "qwen-2.1": "qwen",
    "comfyui": "qwen",   # current Qwen workflow executes through ComfyUI
    "default": "qwen",
}


def catalog_implementations() -> list[dict]:
    try:
        doc = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read capability catalog: {exc}") from exc
    rows = doc.get("implementations") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        raise ValueError("capability catalog has no implementations list")
    return [row for row in rows if isinstance(row, dict)
            and row.get("capability_id") == CAPABILITY_ID]


def _normalized_engine(value: str | None) -> str:
    raw = str(value or "qwen").strip().lower()
    return ALIASES.get(raw, raw)


def _matches(impl: dict, key: str) -> bool:
    engines = [str(e).strip().lower() for e in (impl.get("engines") or [])]
    if key == "qwen":
        return ("comfyui" in engines or "qwen" in str(impl.get("id", "")).lower()
                or "qwen" in str(impl.get("provider", "")).lower())
    if key in engines:
        return True
    haystack = f"{impl.get('id', '')} {impl.get('provider', '')}".lower()
    return key in haystack


def resolve_backend(project: dict | None = None, requested: str | None = None) -> dict:
    """Resolve and verify a registered image implementation for preview rendering."""
    if requested:
        declared = requested
    else:
        engines = (project or {}).get("engines") if isinstance(project, dict) else {}
        declared = ((engines or {}).get("image_source_engine")
                    if isinstance(engines, dict) else None)
        if not declared or str(declared).strip().lower() in ("unknown", "none"):
            declared = (project or {}).get("image_engine") if isinstance(project, dict) else None
        if not declared or str(declared).strip().lower() in ("unknown", "none"):
            declared = "qwen"
    key = _normalized_engine(declared)
    implementations = catalog_implementations()
    matches = [impl for impl in implementations if _matches(impl, key)]
    if not matches:
        registered = ", ".join(str(impl.get("id")) for impl in implementations) or "none"
        raise ValueError(
            f"image backend {declared!r} is not registered for {CAPABILITY_ID} "
            f"(registered: {registered}); register the image implementation in "
            "core/abstraction/capability-catalog.json before rendering previews")
    ready = []
    blocked = []
    for impl in matches:
        status = impl.get("status") or {}
        if status.get("executable") == "ready" and status.get("policy") == "allowed":
            ready.append(impl)
        else:
            blocked.append(str(impl.get("id")))
    if not ready:
        raise ValueError(f"registered image backend {declared!r} is not ready/allowed: {blocked}")
    impl = sorted(ready, key=lambda row: row.get("priority", 10**6))[0]
    rel = impl.get("path")
    if not isinstance(rel, str) or not rel:
        raise ValueError(f"image implementation {impl.get('id')} has no executable path")
    path = (REPO / rel).resolve()
    try:
        path.relative_to(REPO.resolve())
    except ValueError as exc:
        raise ValueError(f"image implementation path escapes repository: {rel}") from exc
    if not path.is_file():
        raise ValueError(f"registered image implementation file is missing: {rel}")
    if key != "qwen" or path != (REPO / "tools/gen_image.py").resolve():
        raise ValueError("E_IMAGE_LOCAL_ONLY 未核对的图片后端不可执行")
    adapter = "qwen_comfy_cli"
    return {"engine": key, "requested": str(declared), "implementation_id": impl.get("id"),
            "provider": impl.get("provider"), "path": str(path), "adapter": adapter}


def require_authorized_local_image(project: dict | None = None, *, authorized: bool,
                                   requested: str | None = None) -> dict:
    """Execution-layer gate: explicit authorization plus a verified local backend.

    Every image-generation entry that is not already covered by an explicit
    per-invocation CLI flag must call this first. There is no remote/cloud
    fallback: missing authorization or an unavailable/unverified local engine
    raises before any subprocess is started.
    """
    if authorized is not True:
        raise ValueError("E_IMAGE_AUTHORIZATION_REQUIRED: local image generation requires "
                         "explicit user authorization (--authorized); stopped before any engine call")
    try:
        return resolve_backend(project, requested)
    except ValueError as exc:
        raise ValueError(f"E_IMAGE_LOCAL_ONLY: {exc}") from exc


def describe_reference_capabilities(spec: dict) -> dict:
    """Image inputs the resolved implementation accepts.

    The capacity has one source, ``gen_image.MAX_REFS``: every image handed to the backend
    (reference, native frame, stand-in, upstream still) occupies one of these slots.
    """
    tools_dir = str(REPO / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import gen_image
    return {"reference_inputs": {"capacity": int(gen_image.MAX_REFS), "ordered": True,
                                 "supports_multi_image": True},
            "execution": {"max_concurrency": 1},      # one local GPU model run at a time
            "capacity_source": "tools/gen_image.py:MAX_REFS"}


def _file_identity(rel: str) -> dict | None:
    try:
        return {"path": rel, "sha256": hashlib.sha256((REPO / rel).read_bytes()).hexdigest()}
    except OSError:
        return None


def implementation_identity(spec: dict) -> dict:
    """What can be verified about the implementation that will run, and what cannot.

    File hashes are real evidence. Model weights, the ComfyUI build and the real output
    resolution are unknown to this repository and are listed under evidence_missing instead
    of being replaced by placeholders.
    """
    return {"implementation_id": spec.get("implementation_id"), "adapter": spec.get("adapter"),
            "files": {name: _file_identity(rel) for name, rel in IDENTITY_FILES.items()},
            "evidence_missing": list(EVIDENCE_MISSING)}


def render_preview(spec: dict, *, prompt_file: Path, out_dir: Path, references: list[dict],
                   seed: int, aspect_ratio: str, workflow_out: Path | None = None,
                   base: str | None = None, count: int | None = None) -> None:
    """Run only the shipped local adapter, never a caller-provided executable."""
    from local_image import local_url
    if base:
        base = local_url(base)
    trusted = REPO / "tools/gen_image.py"
    if spec.get("adapter") != "qwen_comfy_cli" or Path(spec["path"]).resolve() != trusted.resolve():
        raise ValueError("E_IMAGE_LOCAL_ONLY 禁止外部图片适配器")
    out_dir = Path(out_dir).resolve()
    prompt_file = Path(prompt_file).resolve()
    args = [sys.executable, spec["path"], "--prompt-file", str(prompt_file),
            "--out-dir", str(out_dir), "--seed", str(seed),
            "--canvas-empty", "--aspect-ratio", aspect_ratio]
    if base:
        args += ["--base", base]
    if count and int(count) > 1:
        args += ["--count", str(int(count))]
    if workflow_out is not None:
        args += ["--workflow-out", str(Path(workflow_out).resolve())]
    for ref in references:
        args += ["--image", str(ref["file"])]
    subprocess.run(args, check=True)
    return
