#!/usr/bin/env python3
"""Engine-neutral image backend adapter for storyboard preview.

Backends are resolved from the existing `visual.image_generation` capability
registrations in `core/abstraction/capability-catalog.json`.  The current Qwen
implementation is one registered adapter (`gen_image.py`). Future Tela Image
H3 or independent image engines can register another `visual.image_generation`
implementation; if its script accepts `--request <json>`, this adapter invokes
it without changing storyboard_preview.py.

This module never starts a model service. A missing/unready registration or a
not-running engine is reported as a failure; callers must not fake output.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
CATALOG_PATH = REPO / "core" / "abstraction" / "capability-catalog.json"
CAPABILITY_ID = "visual.image_generation"
REQUEST_SCHEMA = "preview-image-request/v1"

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
    adapter = "qwen_comfy_cli" if path.name == "gen_image.py" else "request_json_cli"
    return {"engine": key, "requested": str(declared), "implementation_id": impl.get("id"),
            "provider": impl.get("provider"), "path": str(path), "adapter": adapter}


def render_preview(spec: dict, *, prompt_file: Path, out_dir: Path, references: list[dict],
                   seed: int, aspect_ratio: str, workflow_out: Path | None = None,
                   base: str | None = None, count: int | None = None) -> None:
    """Invoke a resolved backend without changing its tool contract.

    `qwen_comfy_cli` wraps the existing gen_image.py flags. Other registered
    backends receive one JSON request via `--request <json>` and must write the
    generated image(s) into `out_dir`; no Qwen/ComfyUI-specific flag is leaked.
    `count` > 1 requests that many candidates (distinct seeds seed..seed+count-1)
    into the same `out_dir`; selection stays an explicit caller decision.
    """
    out_dir = Path(out_dir).resolve()
    prompt_file = Path(prompt_file).resolve()
    if spec.get("adapter") == "qwen_comfy_cli":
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
    request_path = out_dir / "render-request.json"
    payload = {
        "schema": REQUEST_SCHEMA,
        "purpose": "preview_only",
        "prompt_file": str(prompt_file),
        "out_dir": str(out_dir),
        "seed": seed,
        "count": int(count) if count else 1,
        "aspect_ratio": aspect_ratio,
        "workflow_out": str(Path(workflow_out).resolve()) if workflow_out else None,
        "references": [{"slot": ref.get("slot"), "file": str(ref["file"])}
                       for ref in references],
    }
    request_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
    subprocess.run([sys.executable, spec["path"], "--request", str(request_path)], check=True)