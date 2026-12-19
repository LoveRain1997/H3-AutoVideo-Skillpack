# -*- coding: utf-8 -*-
"""R08: request-boundary execution evidence for ComfyUI and Tela.

This module records what a real runner submission actually sent (not the pre-build
task/build-config.json) and binds it to local files by SHA256:

- compile-time prompt text and its SHA256
- actual request payload (ComfyUI /prompt graph or Tela HTTP body / CLI argv)
- ordered model inputs with control role (reference / first_frame / last_frame)
- preprocessing links (upload copy / staged copy / derived last frame)
- ComfyUI output chain / Tela single-node parameters and pins
- final output file hash and engine task id

Scope boundary: this proves what crossed the request boundary. It does not claim
that the model internally obeyed every reference-authority instruction.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "engine-request-evidence/v1"


def sha256_file(path) -> str | None:
    try:
        p = Path(path)
        return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
    except OSError:
        return None


def sha256_text(text) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def canonical_sha(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _rel_or_str(root: Path, value) -> str:
    if not isinstance(value, str) or not value:
        return ""
    p = Path(value)
    if not p.is_absolute():
        p = root / p
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        return str(value)


def comfy_output_chain(graph: dict, output_node_id) -> list[dict]:
    """Return the effective upstream node chain of the submitted ComfyUI API graph."""
    if not isinstance(graph, dict):
        return []
    seen = set()
    edges = []
    stack = [str(output_node_id)] if output_node_id is not None else []

    def deps_of(node: dict):
        for key, val in (node.get("inputs") or {}).items():
            if isinstance(val, list) and len(val) == 2 and isinstance(val[0], (str, int)):
                yield str(val[0]), val[1], key

    while stack:
        nid = stack.pop()
        if nid in seen:
            continue
        seen.add(nid)
        node = graph.get(nid)
        if not isinstance(node, dict):
            continue
        for src_id, src_slot, dst_input in deps_of(node):
            edges.append({"from_node": src_id, "from_slot": src_slot,
                          "to_node": nid, "to_input": dst_input})
            stack.append(src_id)
    nodes = []
    for nid in sorted(seen, key=lambda x: (len(x), x)):
        node = graph.get(nid) or {}
        nodes.append({"node_id": nid, "class_type": node.get("class_type"),
                      "input_keys": sorted((node.get("inputs") or {}).keys())})
    edges.sort(key=lambda e: (len(e["to_node"]), e["to_node"], e["to_input"]))
    return nodes + [{"edge": e} for e in edges]


def build_evidence(root, *, job_key, run_id, engine, transport, endpoint,
                   payload, prompt, prompt_id, inputs, pins=None,
                   preprocessing=None, output_chain=None, mapping=None,
                   engine_task=None) -> dict:
    root = Path(root)
    norm_inputs = []
    for i, item in enumerate(inputs or [], 1):
        if not isinstance(item, dict):
            continue
        entry = {
            "index": i,
            "label": str(item.get("label") or f"input[{i - 1}]"),
            "control": str(item.get("control") or "reference"),
            "source_file": _rel_or_str(root, item.get("source_file")),
            "submitted_file": str(item.get("submitted_file") or ""),
            "sha256": item.get("sha256") or sha256_file(item.get("source_file")),
        }
        norm_inputs.append(entry)
    return {
        "schema": SCHEMA,
        "captured_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "job_key": str(job_key),
        "run_id": str(run_id or ""),
        "engine": str(engine),
        "transport": str(transport or ""),
        "endpoint": str(endpoint or ""),
        "engine_task": engine_task,
        "prompt": {"sha256": sha256_text(prompt), "text": str(prompt or "")},
        "payload": payload,
        "payload_sha256": canonical_sha(payload),
        "pins": pins,
        "inputs": norm_inputs,
        "preprocessing": preprocessing or [],
        "output_chain": output_chain or [],
        "mapping": mapping or {},
        "result": {"prompt_id": prompt_id, "output_file": None, "output_sha256": None},
        "scope": "request_boundary_only_not_model_internal_compliance",
    }


def evidence_path(root, run_id, job_key) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(job_key)).strip("_") or "job"
    return Path(root) / "runs" / str(run_id) / "request_evidence" / f"{safe}.json"


def write_evidence(root, run_id, job_key, doc: dict) -> str:
    path = evidence_path(root, run_id, job_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path.resolve().relative_to(Path(root).resolve()).as_posix()


def finalize_evidence(root, rel_path, *, output_file, output_sha256=None) -> None:
    if not rel_path:
        return
    path = Path(root) / rel_path
    if not path.is_file():
        return
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return
    doc.setdefault("result", {})
    doc["result"]["output_file"] = _rel_or_str(Path(root), str(output_file))
    doc["result"]["output_sha256"] = output_sha256 or sha256_file(output_file)
    write_evidence(root, doc.get("run_id") or "", doc.get("job_key") or path.stem, doc)


def verify_run_evidence(root, run_id=None) -> dict:
    """Verify recorded request evidence and (when present) action references against resolution."""
    root = Path(root)
    issues = []
    files = []
    if run_id:
        files = sorted((root / "runs" / str(run_id) / "request_evidence").glob("*.json"))
    else:
        files = sorted((root / "runs").glob("*/request_evidence/*.json"))
    docs = []
    for path in files:
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            issues.append(f"{path.name}: unreadable evidence: {exc}")
            continue
        docs.append(doc)
        if doc.get("schema") != SCHEMA:
            issues.append(f"{path.name}: schema is not {SCHEMA}")
        if doc.get("payload_sha256") != canonical_sha(doc.get("payload")):
            issues.append(f"{path.name}: payload hash mismatch")
        prompt = (doc.get("prompt") or {}).get("text", "")
        if (doc.get("prompt") or {}).get("sha256") != sha256_text(prompt):
            issues.append(f"{path.name}: prompt hash mismatch")
        result = doc.get("result") or {}
        out_file = result.get("output_file")
        if out_file:
            actual = sha256_file(root / out_file)
            if not actual or actual != result.get("output_sha256"):
                issues.append(f"{path.name}: output file hash mismatch ({out_file})")
        for inp in doc.get("inputs") or []:
            if not inp.get("label") or not inp.get("control"):
                issues.append(f"{path.name}: input entry missing label/control")
            if not inp.get("sha256"):
                issues.append(f"{path.name}: input {inp.get('label')} has no SHA256")
            src = inp.get("source_file")
            if src and (root / src).is_file() and sha256_file(root / src) != inp.get("sha256"):
                issues.append(f"{path.name}: input source hash mismatch ({src})")
    # Action reference evidence must be bound to the approved SHA and never native-pinned.
    resolution = root / "reference-resolution.json"
    if resolution.is_file():
        try:
            rr = json.loads(resolution.read_text(encoding="utf-8-sig"))
        except ValueError:
            rr = {}
        for sid, block in ((rr.get("segments") or {}) if isinstance(rr, dict) else {}).items():
            side_docs = [d for d in docs if str(d.get("job_key") or "") == f"scene:{sid}"]
            if docs and not side_docs:
                continue
            for entry in ((block or {}).get("references") or []):
                if not isinstance(entry, dict):
                    continue
                roles = entry.get("roles") if isinstance(entry.get("roles"), list) else [entry.get("role")]
                if "action_storyboard" not in [str(r) for r in roles]:
                    continue
                want = entry.get("file_sha256") or sha256_file(root / str(entry.get("file") or ""))
                if not want:
                    issues.append(f"action reference {sid}/{entry.get('file')} has no file hash")
                    continue
                if not side_docs:
                    issues.append(f"action reference {sid}/{entry.get('file')} has no request evidence to bind")
                    continue
                bound = [d for d in side_docs for inp in (d.get("inputs") or [])
                         if inp.get("sha256") == want and str(inp.get("control")) == "reference"]
                if not bound:
                    issues.append(f"action reference {sid}/{entry.get('file')} sha256 {want[:12]} "
                                  "is not present as a soft reference input in request evidence")
                for d in side_docs:
                    pins = d.get("pins")
                    if not isinstance(pins, list):
                        continue
                    for inp in d.get("inputs") or []:
                        if inp.get("sha256") != want:
                            continue
                        m = re.match(r"<Picture\s+(\d+)>", str(inp.get("label") or ""))
                        if m:
                            idx = int(m.group(1)) - 1
                            if idx < len(pins) and str(pins[idx]).strip().lower() not in ("none", "", "null"):
                                issues.append(f"action reference {sid}/{entry.get('file')} is written as a "
                                              f"native pin in {d.get('job_key')}: pins[{idx}]={pins[idx]!r}")
    if not files:
        resolution = root / "reference-resolution.json"
        if resolution.is_file():
            try:
                rr = json.loads(resolution.read_text(encoding="utf-8-sig"))
            except ValueError:
                rr = {}
            for block in (rr.get("segments") or {}).values() if isinstance(rr, dict) else []:
                for entry in ((block or {}).get("references") or []):
                    if isinstance(entry, dict) and "action_storyboard" in (
                            entry.get("roles") if isinstance(entry.get("roles"), list) else [entry.get("role")]):
                        issues.append("action references exist but no request evidence was recorded; "
                                      "the request-boundary proof is missing")
                        break
    return {"ok": not issues, "evidence_count": len(docs), "issues": issues}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Verify ComfyUI/Tela request-boundary evidence")
    ap.add_argument("project")
    ap.add_argument("--run-id", default=None)
    args = ap.parse_args(argv)
    result = verify_run_evidence(args.project, args.run_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())