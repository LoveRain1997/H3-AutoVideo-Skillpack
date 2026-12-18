"""Private CF workflow discovery and explicit project-local intake; no registry."""
from __future__ import annotations

import hashlib
import itertools
import json
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
MAX_SCAN = 512
MAX_LIST = 20


def inspect(home, repo, *, name=None, output_node=None, confirmed=False, engine="comfyui",
            project=None, source_sha256=None):
    import private_library as pl
    if engine != "comfyui":
        return {"state": "engine_mismatch", "engine": engine, "candidates": []}
    info = pl.status(home, repo)
    if info["read"] == "deny" or (info["read"] == "ask" and not confirmed):
        return {"state": "read_not_authorized", "candidates": []}
    if info["state"] != "READY":
        return {"state": "not_initialized", "candidates": []}
    root = pl._child(pl._safe(info["root"], repo), "workflows/comfyui")
    # Resolve once, then use the same containment boundary for every source.
    root = root.resolve()
    if (project is None) != (source_sha256 is None):
        raise ValueError("Project intake requires both --project and --source-sha256")
    if name is None:
        if output_node is not None or project is not None:
            raise ValueError("Choose a workflow name before inspection or intake")
        if not root.is_dir():
            return {"state": "no_directory", "candidates": [], "directory": "workflows/comfyui"}
        candidates = []
        scanned = 0
        truncated = False
        for path in itertools.islice(root.iterdir(), MAX_SCAN + 1):
            if scanned >= MAX_SCAN or len(candidates) >= MAX_LIST:
                truncated = True
                break
            scanned += 1
            if path.suffix.lower() == ".json" and not path.is_symlink() and path.is_file():
                candidates.append({"name": path.name, "bytes": path.stat().st_size,
                                   "state": "not_inspected"})
        return {"state": "listed", "candidates": sorted(candidates, key=lambda x: x["name"]),
                "scan_truncated": truncated, "directory": "workflows/comfyui"}
    rel = name.replace("\\", "/")
    if not rel or ":" in rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
        raise ValueError("Workflow name must be relative to workflows/comfyui")
    path = pl._child(root, rel)
    if path.is_symlink() or not path.is_file() or path.suffix.lower() != ".json":
        raise ValueError("Choose an existing local workflow JSON, not a symlink")
    with path.open("rb") as fh:
        raw = fh.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Private workflow exceeds the 8 MiB inspection limit")
    digest = hashlib.sha256(raw).hexdigest()
    if source_sha256 is not None and source_sha256 != digest:
        raise ValueError("Workflow changed since inspection; inspect again")
    from analyze_workflow import analyze_candidate, write_intake
    report, encoded = analyze_candidate(path, output_node, raw=raw)
    graph = json.loads(encoded)
    if any(node.get("class_type") in ("TelaVideo", "TelaImage") for node in graph.values()):
        raise ValueError("Tela nodes cannot enter a private ComfyUI candidate")
    selected = report["outputs"]["video"]["node_id"]
    result = {"state": "candidate_only", "name": rel, "source_sha256": digest,
              "api_sha256": report["workflow"]["sha256"], "output_node": selected,
              "analysis": report, "platform_verified": False, "job_fit": "not_resolved",
              "authorization": "not_granted", "visual_evidence": "unknown"}
    # Reuse DICI topology analysis; don't expose arbitrary node inputs in the projection.
    try:
        from capability_decision import _graph_options
        facts = _graph_options(graph, "comfyui", report["video_map_draft"])
        sampling = facts["sampling"]
        branches = []
        for row in sampling.get("candidates", []):
            weights = []
            for nid, node in (row.get("model_path") or {}).items():
                values = {k: v for k, v in (node.get("inputs") or {}).items()
                          if k in ("unet_name", "ckpt_name", "model_name", "lora_name", "strength_model")}
                if values:
                    weights.append({"node": nid, "class_type": node.get("class_type"), "inputs": values})
            branches.append({"id": row["id"], "state": row.get("state"), "weights": weights,
                             "scheduler_nodes": {nid: {k: v for k, v in ins.items()
                                 if k in ("scheduler", "steps", "denoise", "interpolation", "start", "end", "factor")}
                                 for nid, ins in (row.get("nodes") or {}).items()},
                             "unresolved_switches": row.get("unresolved_switches", [])})
        result["topology"] = {"scope": "whole_graph; verify selected output and actual branch before adoption",
                              "features": facts["features"], "sampling": {"selected": sampling.get("selected"), "candidates": branches,
                                "control_coupling": sampling.get("control_coupling", [])},
                              "condition_bindings": facts["condition_bindings"],
                              "continuity": facts["continuity"],
                              "runtime_requirements": facts["runtime_requirements"]}
    except (ValueError, KeyError, TypeError, AttributeError, ImportError) as exc:
        result["topology"] = {"state": "unknown", "reason": type(exc).__name__}
    if project is not None:
        from reading_receipt import locked_platform, require_scope
        project = pl._safe(project, repo)
        if not project.is_dir() or project.is_relative_to(root) or root.is_relative_to(project):
            raise ValueError("Intake requires a separate existing project directory")
        require_scope(project, "build")
        if locked_platform(project)["engine"] != "comfyui":
            raise ValueError("Intake requires a confirmed ComfyUI project lock")
        if output_node is None or output_node != selected:
            raise ValueError("Pin the inspected output node explicitly for intake")
        tag = hashlib.sha256((digest + ":" + selected).encode()).hexdigest()[:16]
        directory = pl._child(project, "task/private-workflow-intake/" + tag)
        write_intake(report, encoded, directory)
        result.update(state="intake_candidate", intake=directory.relative_to(project).as_posix())
    result["next"] = ("Review actual graph, all warnings, draft mapping, output isolation and LoRA authorizations; "
                      "bind the selected API candidate in the existing project config, then rediscover/resolve/platform/build. "
                      "This is not a registered active profile or permission to submit.")
    return result
