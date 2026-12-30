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
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "engine-request-evidence/v1"


def sha256_file(path) -> str | None:
    try:
        p = Path(path)
        if not p.is_file():
            return None
        digest = hashlib.sha256()
        with p.open("rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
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


def _upstream_ids(graph, node):
    return {row["node_id"] for row in comfy_output_chain(graph, node) if "node_id" in row}


def _picture_fields(inputs):
    return sorted((int(m[1]), value) for key, value in inputs.items()
                  if (m := re.fullmatch(r"(?:ref_images\.)?ref_image_(\d+)", key)))


def picture_budget(graph, engine, mapping, count):
    """Count only physical slots on the selected output path; never infer by loader order."""
    out = (mapping.get("video_output") or {}).get("node")
    active = _upstream_ids(graph, out) if engine == "comfyui" and out is not None else set(graph)
    slots = mapping.get("image_input_slots")
    first = mapping.get("image_input") or {}
    limits = []
    if isinstance(slots, list) and slots:
        limits.append(len({(str(s["node"]), s.get("field") or "image") for s in slots
                           if isinstance(s, dict) and str(s.get("node")) in active
                           and (s.get("field") or "image") in graph.get(str(s["node"]), {}).get("inputs", {})}))
    elif first.get("placeholder_field"):
        fields = (graph.get(str(first.get("node"))) or {}).get("inputs", {})
        prefix = first["placeholder_field"]
        start = int(first.get("start_index", 0))
        available = 0
        while "{i}" in prefix and prefix.replace("{i}", str(start+available)) in fields:
            available += 1
        limits.append(available)
    elif first.get("node") and not slots:
        limits.append(int(str(first["node"]) in active))
    for nid in active:
        node = graph.get(nid, {})
        if node.get("class_type") in ("MiniMaxH3ReferenceToVideo", "TelaVideo"):
            fields = _picture_fields(node.get("inputs", {}))
            if engine == "tela" or fields:
                limits.append(len(fields))
            elif node.get("class_type") == "MiniMaxH3ReferenceToVideo":
                limits.append(0)
    limit = min(limits) if limits else None
    return {"selected": count, "capacity": limit,
            "state": "unknown" if limit is None else "overflow" if count > limit else "fits"}


def cf_binding_errors(graph, mapping, prompt, refs):
    """Compare actual rendered CF request in model slot order, including unused wired slots."""
    out = (mapping.get("video_output") or {}).get("node")
    active = _upstream_ids(graph, out)
    errors = []
    source = mapping.get("prompt") or {}
    pid = str(source.get("node"))
    if pid not in active or graph.get(pid, {}).get("inputs", {}).get(source.get("field")) != prompt:
        errors.append("CF prompt missing, disconnected or different from reviewed body")
    seen_reference_node = False
    for nid in active:
        node = graph.get(nid, {})
        if node.get("class_type") != "MiniMaxH3ReferenceToVideo":
            continue
        seen_reference_node = True
        source_link = node.get("inputs", {}).get("prompt")
        if source_link is None:
            errors.append(f"CF node {nid}: H3 prompt path unverified")
        elif isinstance(source_link, list) and source_link and pid not in _upstream_ids(graph, source_link[0]):
            errors.append(f"CF node {nid}: mapped prompt is outside H3 prompt path")
        elif isinstance(source_link, str) and source_link != prompt:
            errors.append(f"CF node {nid}: inline prompt differs from reviewed body")
        slots = _picture_fields(node.get("inputs", {}))
        actual = []
        for index, val in slots:
            connected = isinstance(val, list) and len(val) == 2
            if connected:
                loaders = [graph[k]["inputs"].get("image") for k in _upstream_ids(graph, val[0])
                           if graph.get(k, {}).get("class_type") == "LoadImage"]
                val = loaders[0] if len(loaders) == 1 else None
            if val not in ("", None) or connected:
                actual.append(val)
        if actual != list(refs or []):
            errors.append(f"CF node {nid}: actual Picture order {actual} differs from submitted {refs}")
    if refs and not seen_reference_node:
        # Other workflows can use directly mapped image loaders without Ref2VA.
        slots = mapping.get("image_input_slots") or [mapping.get("image_input") or {}]
        if isinstance(slots, list):
            observed = [graph[str(slot["node"])]["inputs"].get(slot.get("field") or "image")
                        for slot in slots if str(slot.get("node")) in active]
            if observed != list(refs):
                errors.append("CF picture mapping unverified on output path")
    return errors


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
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp",
                                    dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
    return path.resolve().relative_to(Path(root).resolve()).as_posix()


def finalize_evidence(root, rel_path, *, output_file, output_sha256=None) -> None:
    if not rel_path:
        raise ValueError("missing evidence path")
    path = Path(root) / rel_path
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    if path.resolve() != evidence_path(root, doc["run_id"], doc["job_key"]).resolve():
        raise ValueError("request evidence identity mismatch")
    doc.setdefault("result", {})
    doc["result"]["output_file"] = _rel_or_str(Path(root), str(output_file))
    doc["result"]["output_sha256"] = output_sha256 or sha256_file(output_file)
    write_evidence(root, doc.get("run_id") or "", doc.get("job_key") or path.stem, doc)


def config_fingerprint(root, project, last_run=None):
    """Fingerprint the effective full-run configuration, never a reused Job's old run."""
    settings = (last_run or {}).get("execution", {}).get("settings", {})
    for name, setting in settings.items():
        if name in ("aspect_ratio", "megapixels") and setting.get("source") == "cli":
            output = project.get("output") or {}
            sources = {**(output.get("sources") or {}), name: "cli"}
            project = {**project, "output": {**output, name: setting["value"], "sources": sources}}
    digest = hashlib.sha256(json.dumps(project, ensure_ascii=False, sort_keys=True, default=str).encode())
    snapshot = Path(root) / "parameter-snapshot.json"
    if snapshot.is_file():
        digest.update(snapshot.read_bytes())
    return digest.hexdigest()


def verify_run_evidence(root, run_id=None, *, final=False) -> dict:
    try:
        return _verify(Path(root).resolve(), run_id, final)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        return {"ok": False, "evidence_count": 0, "issues": [f"invalid run evidence: {exc}"]}


def run_binding(root, run_id=None, *, final=False):
    """Bind a run to the current selection, independently of request or artistic review."""
    def load(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))

    last_path = root / "task/last-run.json"
    delivery = {}
    if final or (not run_id and last_path.is_file()):
        delivery = load(last_path)["delivery"]
        run_id = delivery.get("run_id")
        if not run_id:
            raise ValueError("task/last-run.json missing delivery.run_id")
    if run_id and not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", str(run_id)):
        raise ValueError("unsafe run id")
    manifest = root / "runs" / str(run_id) / "run.json"
    if final or (run_id and manifest.is_file()):
        run = load(manifest)
        rows = run["segments"]
        selected = [r["id"] for r in rows]
        if not selected or run["run_id"] != run_id or len(set(selected)) != len(selected):
            raise ValueError("run.json invalid run_id or duplicate/empty segment list")
        if selected != run["delivery"]["selected"]:
            raise ValueError("run.json selected segments mismatch")
        if delivery and (selected != delivery["selected"] or run["merged_file"] != delivery.get("file")):
            raise ValueError("last-run delivery differs from run.json")
        if final:
            project = load(root / "project.json")
            if (selected != [s["id"] for s in project["scenes"]] or delivery.get("scope") != "full"
                    or delivery.get("status") != "merged" or run["delivery"]["scope"] != "full"):
                raise ValueError("final requires current full merged run")
            if run["config_sha256"] != config_fingerprint(root, project, load(last_path)):
                raise ValueError("run configuration changed")
        if not final and (root / "project.json").is_file():
            configured = [s["id"] for s in load(root / "project.json")["scenes"]]
            if (any(sid not in configured for sid in selected)
                    or (run["delivery"]["scope"] == "full" and selected != configured)):
                raise ValueError("run selection conflicts with project scenes")
        return run_id, run, delivery
    return run_id, None, delivery


def _verify(root, run_id, final):
    run_id, run, _ = run_binding(root, run_id, final=final)
    expected = {}
    if run:
        expected = {f"scene:{row['id']}": row for row in run["segments"]}
    elif (root / "project.json").is_file():
        def load(path):
            return json.loads(path.read_text(encoding="utf-8-sig"))
        manifest = root / "runs" / str(run_id) / "run.json"
        # Without a selection manifest there is no evidence of a narrower scope.
        project = load(root / "project.json")
        required = {f"scene:{s['id']}" for s in project["scenes"]}
        if not run_id:
            raise ValueError("specify --run-id; cannot pool evidence across runs")
        recorded = {load(path)["job_key"] for path in manifest.parent.glob("request_evidence/*.json")}
        if required - recorded:
            raise ValueError(f"missing request evidence: {sorted(required - recorded)}")
    return _check_files(root, run_id, expected)


def _check_files(root, run_id, expected):
    """Verify recorded request evidence and (when present) action references against resolution."""
    root = Path(root)
    issues = []
    files = []
    bindings = {}
    if expected:
        for key, row in expected.items():
            rel = row.get("request_evidence")
            if not rel:
                issues.append(f"{key}: missing request evidence")
                continue
            path = (root / rel).resolve()
            if not path.is_relative_to(root / "runs") or path in bindings:
                raise ValueError(f"{key}: invalid or duplicate evidence path")
            bindings[path] = key
            files.append(path)
    elif run_id:
        files = sorted((root / "runs" / str(run_id) / "request_evidence").glob("*.json"))
    else:
        files = sorted((root / "runs").glob("*/request_evidence/*.json"))
    project_path = root / "project.json"
    project = json.loads(project_path.read_text(encoding="utf-8-sig")) if project_path.is_file() else {}
    scenes = {"scene:" + s["id"]: s for s in project.get("scenes", [])}
    docs = []
    for path in files:
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            issues.append(f"{path.name}: unreadable evidence: {exc}")
            continue
        if expected:
            key = bindings[path]
            row = expected[key]
            origin = doc["run_id"]
            if (not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", origin)
                    or path != evidence_path(root, origin, key) or doc["job_key"] != key
                    or (origin != run_id and not row.get("skipped"))):
                issues.append(f"{key}: evidence identity mismatch")
            result = doc["result"]
            if (not row.get("output_sha256") or result.get("output_sha256") != row["output_sha256"]
                    or not (root / row["product"]).resolve().is_relative_to(root)
                    or not result.get("output_file")
                    or (root / result["output_file"]).resolve() != (root / row["product"]).resolve()):
                issues.append(f"{key}: request result does not match run product")
        elif run_id and (doc["run_id"] != run_id or path != evidence_path(root, run_id, doc["job_key"])):
            issues.append(f"{path.name}: evidence identity mismatch")
        docs.append(doc)
        if doc.get("schema") != SCHEMA:
            issues.append(f"{path.name}: schema is not {SCHEMA}")
        if doc.get("payload_sha256") != canonical_sha(doc.get("payload")):
            issues.append(f"{path.name}: payload hash mismatch")
        prompt = (doc.get("prompt") or {}).get("text", "")
        if (doc.get("prompt") or {}).get("sha256") != sha256_text(prompt):
            issues.append(f"{path.name}: prompt hash mismatch")
        scene = scenes.get(doc.get("job_key"))
        pictures = [i for i in doc.get("inputs", []) if str(i.get("label", "")).startswith("<Picture ")]
        if scene is not None and "prompt" in scene:
            if scene["prompt"] != prompt or doc["engine"] != project.get("engine"):
                issues.append(f"{path.name}: engine or prompt differs from compiled Job")
            sent = [i["submitted_file"] for i in pictures]
            payload = doc["payload"]
            if doc["engine"] == "comfyui":
                mapping = scene.get("video_map") or project.get("video_map") or {}
                issues.extend(f"{path.name}: {e}" for e in cf_binding_errors(
                    payload.get("prompt", {}), mapping, prompt, sent))
            elif doc["engine"] == "tela":
                body = payload.get("body", payload)
                if body.get("prompt") != prompt or body.get("pins") != doc.get("pins"):
                    issues.append(f"{path.name}: Tela prompt or pins differ from payload")
                refs = body.get("refs", [])
                declared = [i for i in doc.get("inputs", []) if i["label"].startswith(("<Picture ", "<Video ", "<Audio "))]
                if len(refs) != len(declared):
                    issues.append(f"{path.name}: unaccounted Tela media input")
                if "argv" in payload:
                    argv = payload["argv"]
                    cli_refs = [argv[i+1] for i, arg in enumerate(argv) if arg == "--ref"]
                    if cli_refs != payload.get("refs") or cli_refs != refs[:len(cli_refs)] or len(cli_refs) < len(sent):
                        issues.append(f"{path.name}: Tela CLI --ref differs from request")
                    prompts = [argv[i+1] for i, arg in enumerate(argv) if arg == "--prompt"]
                    if prompts != ["@" + str(payload.get("prompt_file"))]:
                        issues.append(f"{path.name}: CLI prompt argument differs from submitted file")
                    if payload.get("prompt_file_sha256") != sha256_text(prompt):
                        issues.append(f"{path.name}: Tela CLI prompt file unverified")
                if [re.sub(r":\d+x\d+$", "", str(x)) for x in refs[:len(sent)]] != sent:
                    issues.append(f"{path.name}: Tela Picture order differs from payload")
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
        rr = json.loads(resolution.read_text(encoding="utf-8-sig"))
        if not isinstance(rr, dict) or not isinstance(rr.get("segments"), dict):
            raise ValueError("invalid reference-resolution.json")
        for sid, block in ((rr.get("segments") or {}) if isinstance(rr, dict) else {}).items():
            side_docs = [d for d in docs if str(d.get("job_key") or "") == f"scene:{sid}"]
            if expected and f"scene:{sid}" not in expected:
                continue
            ordered = (block or {}).get("references") or []
            for d in side_docs:
                pictures = [i for i in d.get("inputs", []) if str(i.get("label", "")).startswith("<Picture ")]
                if len(pictures) != len(ordered):
                    issues.append(f"{sid}: expected {len(ordered)} Pictures, received {len(pictures)}")
                for n, (entry, actual) in enumerate(zip(ordered, pictures), 1):
                    label = f"<Picture {n}>"
                    if actual["label"] != label or entry.get("picture_label", label) != label:
                        issues.append(f"{sid}: incorrect Picture label at slot {n}")
                    want = entry.get("file_sha256")
                    if not want and entry.get("file") and entry.get("type") != "runtime_ref":
                        want = sha256_file(root / entry["file"])
                    if want and actual.get("sha256") != want:
                        issues.append(f"{sid}: {label} input hash differs from approved reference")
            for entry in ordered:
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
        issues.append("no request evidence was recorded")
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