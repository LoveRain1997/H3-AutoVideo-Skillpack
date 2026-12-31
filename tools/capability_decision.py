#!/usr/bin/env python3
"""Project-scoped DICI discovery, review and build/run integrity gate.

This is static feasibility evidence, not a visual quality score or runtime probe.
No engine switch, automatic creative ranking, or implicit user authorization.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
import audio_binding as ab
import graph_facts as gf
REQUEST = "task/capability-requests.json"
RESOLUTION = "task/capability-resolution.json"
DISCOVERY = "task/capability-discovery.json"
DECISIONS = "task/capability-decisions.json"
RECEIPT = "task/capability-execution-receipt.json"
AXES = ("workflow", "model", "sampling", "references", "audio", "continuity", "lora", "postprocess")
VIDEO_MODES = ("dance", "drama", "motion_transfer")


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def file_hash(path):
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read(path):
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict):
        raise ValueError(f"{path}: expected an object")
    return doc


def managed(root):
    return any((Path(root) / p).is_file() for p in ("project.manifest.json", DISCOVERY, DECISIONS, RECEIPT))


def _build_module():
    spec = importlib.util.spec_from_file_location("_h3_decision_build", REPO / "templates/build.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def targets(req, doc, jobs):
    scope = req.get("scope") or {}
    job = scope.get("job_id") or scope.get("segment_id") or doc.get("job_id")
    if scope.get("job_id") and scope.get("segment_id") and scope["job_id"] != scope["segment_id"]:
        raise ValueError("conflicting job_id/segment_id")
    if doc.get("job_id") and job != doc["job_id"]:
        raise ValueError("request scope conflicts with document job_id")
    scene = scope.get("scene_id")
    if scope.get("shot_id") and not job:
        raise ValueError("shot scope requires its owning job_id")
    found = [jid for jid, row in jobs.items()
             if (not job or jid == job) and (not scene or row.get("scene_id") == scene)]
    if not found:
        raise ValueError(f"unknown/empty request scope: {scope or job}")
    return found


def _scene_values(cfg, item, idx, items, build):
    sc = cfg["scenes"]
    jid = item["id"]
    variables = {**item, "id": jid, "index": idx, "nn": f"{idx:02d}",
                 "prev_id": items[idx - 2]["id"] if idx > 1 else ""}
    blocks = [item if sc.get("from") == "list" else {}, sc.get("defaults") or {}]
    blocks += [r.get("set") or {} for r in sc.get("when") or [] if build.rule_matches(r, item)]
    blocks += [sc.get("derive") or {}, (sc.get("overrides") or {}).get(jid) or {}]
    values = {"video_workflow": cfg.get("video_workflow")}
    errors = []
    for block in blocks:
        for key in ("video_workflow", "video_map", "ref_files", "ref_assets", "audio_file", "audio_driver_file", "video_ref", "video_refs", "addguide", "extend_from", "shot_id", "shots", "generation_strategy", "render_strategy", "window_plan", "continuity_contract"):
            if key in block:
                values[key] = build.resolve(block[key], variables, jid, errors)
    if errors or not isinstance(values["video_workflow"], str) or not values["video_workflow"]:
        raise ValueError(f"{jid}: workflow selection unknown: {errors}")
    return values


def _upstream(graph, start, assignments=None):
    """Compatibility wrapper; shared implementation lives in graph_facts."""
    return gf.upstream(graph, start, assignments)


def prompt_rewriters(graph):
    for nid, node in graph.items():
        name = "".join(c for c in str(node.get("class_type", "")).lower() if c.isalnum())
        if ("prompt" in name and any(part in name for part in ("enhanc", "rewrit", "optimiz", "optimis", "expand", "improv"))
                or any(x in name for x in ("提示词增强", "提示词优化", "提示词改写", "提示词扩写"))
                or name in ("t8performancedirectorconfig", "t8colorstyleconfig")):
            yield nid


def cf_prompt_errors(graph):
    nodes = sorted(prompt_rewriters(graph))
    return ([f"E_CF_PROMPT_REWRITE: {nodes} 请派生直通工作流，将已审核文本直接绑定到 H3 条件节点"]
            if nodes else [])


def _cf_observed_models(graph, video_map):
    """Read actual checkpoint/loader identity from the selected CF output path."""
    output = str((video_map.get("video_output") or {}).get("node") or "")
    roots = [output] if output in graph else [i for i, n in graph.items()
             if n.get("class_type") in ("SaveVideo", "VHS_VideoCombine")]
    active, unknown = set(), []
    for nid in roots:
        seen, unresolved = _upstream(graph, nid)
        active.update(seen)
        unknown.extend(unresolved)
    if not active or unknown:
        return None
    def name(value):
        return str(value).replace("\\", "/").rsplit("/", 1)[-1]
    checkpoints, adapters, loaders = set(), set(), set()
    for nid in active:
        node = graph[nid]
        kind = str(node.get("class_type") or "")
        low = kind.lower()
        for field, value in (node.get("inputs") or {}).items():
            if not isinstance(value, str):
                continue
            if ("loader" in low and "lora" not in low and
                    (field in ("unet_name", "ckpt_name", "checkpoint", "model_name") or "checkpoint" in field)):
                checkpoints.add(name(value))
                loaders.add(kind)
            if "adapter" in field.lower() or "dwd" in low:
                adapters.add(name(value))
    return {"checkpoints": sorted(checkpoints), "adapters": sorted(adapters),
            "loaders": sorted(loaders)}


def _cf_profile_errors(profile, graph, video_map):
    """Prove model identity on the selected CF output path.

    registered_profile: checkpoint/adapter must match the registered profile.
    custom_model: user-declared checkpoint/loader must exist on the real path.
    workflow_native: declared checkpoint (if any) must match the real path, and a
      real checkpoint must be observable on the output path.  None of these routes
      may silently substitute another checkpoint.
    """
    if not profile:
        return []
    route = str(profile.get("model_route") or "registered_profile")
    observed = _cf_observed_models(graph, video_map)
    if observed is None:
        return ["E_CF_PROFILE_BINDING_UNVERIFIED: no uniquely selected output path"]
    def name(value):
        return str(value).replace("\\", "/").rsplit("/", 1)[-1]
    model = profile.get("model") or {}
    checkpoints = set(observed["checkpoints"])
    adapters = set(observed["adapters"])
    loaders = set(observed["loaders"])
    errors = []
    expected_ckpt = name(model.get("checkpoint")) if model.get("checkpoint") else ""
    expected_loader = str(model.get("loader") or "").strip()
    if route == "registered_profile":
        if expected_ckpt and expected_ckpt not in checkpoints:
            errors.append("E_CF_PROFILE_CHECKPOINT_MISMATCH: use a matching graph or workflow_native; no automatic checkpoint replacement")
        if model.get("dwd_adapter") and name(model["dwd_adapter"]) not in adapters:
            errors.append("E_CF_PROFILE_DWD_BINDING_UNVERIFIED: actual adapter not proved on output path")
    elif route == "custom_model":
        if not expected_ckpt:
            errors.append("E_CUSTOM_MODEL_CHECKPOINT_MISSING: custom_model requires checkpoint")
        elif expected_ckpt not in checkpoints:
            errors.append(f"E_CUSTOM_MODEL_CHECKPOINT_MISMATCH: declared {expected_ckpt!r} not on selected output path; no automatic replacement")
        if expected_loader and expected_loader not in loaders:
            errors.append(f"E_CUSTOM_MODEL_LOADER_MISMATCH: declared loader {expected_loader!r} not on selected output path")
        if model.get("dwd_adapter") and name(model["dwd_adapter"]) not in adapters:
            errors.append("E_CUSTOM_MODEL_ADAPTER_MISMATCH: declared adapter not on selected output path")
    elif route == "workflow_native":
        if expected_ckpt and expected_ckpt not in checkpoints:
            errors.append(f"E_WORKFLOW_NATIVE_CHECKPOINT_MISMATCH: workflow has {sorted(checkpoints)}, declared {expected_ckpt!r}")
        if not checkpoints:
            errors.append("E_WORKFLOW_NATIVE_MODEL_BINDING_MISSING: no checkpoint loader on selected output path")
        if expected_loader and expected_loader not in loaders:
            errors.append(f"E_WORKFLOW_NATIVE_LOADER_MISMATCH: declared loader {expected_loader!r} not on selected output path")
    else:
        errors.append(f"E_MODEL_ROUTE_UNKNOWN: {route}")
    return errors


def _condition_bindings(graph, engine, video_map, *, audio_driver=False):
    """Distinct static input bindings, not runtime or visual proof."""
    def fact(available, reason, evidence=()):
        return {"available": available, "allowed": available,
                "reason": reason, "evidence": list(evidence)}
    keys = ("first_frame", "last_frame", "timed_keyframe", "audio_reference")
    result = {key + "_binding": fact(None, "binding not proved") for key in keys}

    def mapped(key, expected_source=None):
        spec = video_map.get(key)
        if not isinstance(spec, dict):
            return None
        nid, field = str(spec.get("node") or ""), spec.get("field")
        if not isinstance(field, str) or field not in (graph.get(nid, {}).get("inputs") or {}):
            return None
        if expected_source and spec.get("source", key) != expected_source:
            return None
        return nid, field

    if engine == "tela":
        nodes = [nid for nid, node in graph.items() if node.get("class_type") == "TelaVideo"]
        if len(nodes) != 1:
            return result
        nid = nodes[0]
        ins = graph[nid].get("inputs") or {}
        for key in ("first_frame", "last_frame"):
            ok = mapped(key, key) == (nid, key)
            result[key + "_binding"] = fact(ok, "exact native frame slot and mapping" if ok
                                            else "native frame slot or mapping missing", [f"{nid}:{key}"] if ok else [])
        ok = mapped("pins", "pins") == (nid, "pins") and "ref_image_0" in ins
        result["timed_keyframe_binding"] = fact(ok, "Ref2VA pins mapping and reference slot" if ok
                                                  else "native timed pins binding missing",
                                                  [f"{nid}:pins", f"{nid}:ref_image_0"] if ok else [])
        ctx = ab.resolve_audio_context(
            {"audio_file": "declared", "audio_driver_file": "declared" if audio_driver else None},
            video_map, graph, engine)
        for key, fact in (("audio_reference_binding", ctx.reference_fact),
                          ("audio_delivery_binding", ctx.delivery_fact)):
            result[key] = fact
        return result

    output = str((video_map.get("video_output") or {}).get("node") or "")
    if output not in graph or graph[output].get("class_type") not in ("SaveVideo", "VHS_VideoCombine"):
        return result
    active, unknown = _upstream(graph, output)
    if unknown:
        return {key: fact(None, "unresolved switch on selected video output path", unknown)
                for key in result}
    samplers = [nid for nid in active if graph[nid].get("class_type") in
                ("SamplerCustomAdvanced", "SamplerCustom", "KSampler", "KSamplerAdvanced")]
    if not samplers:
        return result
    conditioning = set()
    for nid in samplers:
        upstream, switches = _upstream(graph, nid)
        if switches:
            return result
        conditioning.update(upstream)
    h3 = [nid for nid in conditioning if str(graph[nid].get("class_type") or "").startswith("MiniMaxH3")]
    if not h3:
        return result

    def reaches_field(binding, fields):
        if not binding:
            return []
        source, source_field = binding
        if source not in conditioning:
            return []
        evidence = []
        for nid in h3:
            for field, value in (graph[nid].get("inputs") or {}).items():
                if not fields(field):
                    continue
                if isinstance(value, list) and len(value) == 2 and str(value[0]) in graph:
                    upstream, switches = _upstream(graph, str(value[0]))
                    if not switches and source in upstream:
                        evidence.append(f"{source}:{source_field} -> {nid}:{field}")
        return evidence

    for key in ("first_frame", "last_frame"):
        binding = mapped(key, key)
        # CF uses mapped file loaders, not arbitrary filename injection into an IMAGE tensor slot.
        if binding and not (graph[binding[0]].get("class_type") == "LoadImage" and binding[1] == "image"):
            binding = None
        evidence = reaches_field(binding, lambda f: f == key)
        result[key + "_binding"] = fact(True if evidence else None,
            "mapped native condition on selected sampling path" if evidence else
            "no proved native frame mapping; custom paths require specialized evidence", evidence)
    result["timed_keyframe_binding"] = fact(None, "no proved CF native timecode compilation path")
    # Unified audio contract: delivery and driver roles come from one resolver
    # shared by Discovery, Build, compiled check and Runner.
    scene_for_audio = {"audio_file": "declared", "audio_driver_file": "declared" if audio_driver else None}
    ctx = ab.resolve_audio_context(scene_for_audio, video_map, graph, engine)
    result["audio_reference_binding"] = ctx.reference_fact
    result["audio_delivery_binding"] = ctx.delivery_fact
    return result


def _execution_conditions(graph, engine, vm, scene, scenes, cfg, build, *, compiled=False, output=None):
    """Reuse the actual build contracts; a configured graph is not a selected Job."""
    def fact(value, reason, **detail):
        return {"available": value, "allowed": value, "reason": reason, **detail}
    result = {
        "addguide_job_binding": fact(False, "requires an explicitly selected CF AddGuide Job"),
        "extend_job_binding": fact(False, "requires explicit same-shot Tela CLI extend_from"),
        "windowed_job_binding": fact(False, "requires an explicitly selected windowed_long_video Job with actual overlapping windows"),
    }
    if scene is None:
        return {key: fact(None, "authoritative scene/prompt assembly not available") for key in result}
    if engine == "comfyui" and scene.get("addguide") is True:
        sid = str(scene["id"])
        problems = build.addguide_policy_errors(scene, scenes, "capability")
        ids = [str(x["id"]) for x in scenes]
        index = ids.index(sid)
        ref = str(scene.get("video_ref") or "").replace("\\", "/")
        if not index or ref != f"segments/{ids[index-1]}.mp4":
            problems.append("AddGuide must consume the immediately preceding Job output")
        problems.extend(build.addguide_wiring_errors(graph, sid))
        out = str((vm.get("video_output") or {}).get("node") or "")
        active, unresolved = _upstream(graph, out)
        samplers = [n for n in active if graph[n].get("class_type") in
                    ("SamplerCustomAdvanced", "SamplerCustom", "KSampler", "KSamplerAdvanced")]
        selected = set()
        for sampler in samplers:
            upstream, unknown = _upstream(graph, sampler)
            selected.update(upstream)
            unresolved.extend(unknown)
        guides = [n for n in selected if graph[n].get("class_type") == "MiniMaxH3AddGuide"]
        for node in selected:
            inputs = graph[node].get("inputs") or {}
            model = inputs.get("model")
            if isinstance(model, list) and graph.get(str(model[0]), {}).get("class_type") == "ComfyMathExpression":
                problems.append(f"{node}: frame count wired as MODEL")
        mapping = vm.get("video_input") or {}
        source = str(mapping.get("node") or "")
        field = mapping.get("field")
        loader = graph.get(source) or {}
        if (out not in graph or graph[out].get("class_type") not in ("SaveVideo", "VHS_VideoCombine")
                or unresolved or not guides):
            problems.append("selected video output/sampling path does not prove active AddGuide")
        if (not str(loader.get("class_type") or "").startswith("VHS_LoadVideo")
                or field != "video" or field not in (loader.get("inputs") or {})):
            problems.append("video_input must map the actual video file loader used by AddGuide")
        else:
            for guide in guides:
                link = (graph[guide].get("inputs") or {}).get("image")
                upstream, unknown = _upstream(graph, link[0]) if isinstance(link, list) and len(link) == 2 else ([], [])
                if unknown or source not in upstream:
                    problems.append(f"{guide}: mapped previous video is not the selected guide image source")
        result["addguide_job_binding"] = fact(not problems,
            "; ".join(problems) if problems else "same shot, preceding Job output and selected guide chain",
            source_job=ids[index-1] if index else None, shot_id=scene.get("shot_id"), video_ref=ref)
    if engine == "tela":
        import tela_window_plan as tw
        try:
            resolved_output = output if output is not None else build.resolve_output(
                cfg.get("output") or {}, cfg.get("capabilities") or {})
            fps = int(resolved_output.get("fps") or 24)
            if "extend_from" in scene:
                try:
                    nodes = [n["inputs"] for n in graph.values() if n.get("class_type") == "TelaVideo"]
                    if len(nodes) != 1 or (not scene.get("audio_file") and nodes[0].get("audio") != "generate"):
                        raise ValueError("Extend requires one TelaVideo with generated or external audio")
                    if cfg.get("source_video"):
                        raise ValueError("Extend conflicts with source_video")
                    bridge = tw.extend_plan(scenes, scene, fps, (cfg.get("execution_policy") or {}).get("tela_transport", "cli"))
                    result["extend_job_binding"] = fact(True, "media tail; CLI version and streams verified at runtime", **bridge)
                except ValueError as exc:
                    result["extend_job_binding"] = fact(False, str(exc))
            st = tw.strategy_for(tw.frames_from_seconds(scene["seconds"], fps),
                                 scene.get("render_strategy"), scene.get("window_plan"))
            if st == "windowed_long_video":
                sc = copy.deepcopy(scene)
                if not compiled:
                    build.apply_window_plans(cfg, {"engine": engine, "output": resolved_output,
                                                   "scenes": [sc]}, [])
                wp = sc.get("window_plan") or {}
                nodes = [n for n in graph.values() if n.get("class_type") == "TelaVideo"]
                problems = []
                if len(nodes) != 1:
                    problems.append("expected a single actual TelaVideo node")
                sampler = str((nodes[0].get("inputs") or {}).get("sampler") or "") if len(nodes) == 1 else ""
                if not sampler:
                    problems.append("effective Tela sampler unknown")
                transport = str((cfg.get("execution_policy") or {}).get("tela_transport") or "cli").lower()
                problems.extend(tw.validate_plan(wp, prompt=sc.get("prompt") or "", sampler=sampler,
                                                  engine=engine, transport=transport, strategy=st))
                if wp.get("total_frames") != tw.frames_from_seconds(sc["seconds"], fps):
                    problems.append("window total_frames differs from actual Job duration")
                if not isinstance(wp.get("expected_windows"), int) or wp["expected_windows"] < 2:
                    problems.append("windowed continuation requires at least two actual windows")
                result["windowed_job_binding"] = fact(not problems,
                    "; ".join(problems) if problems else "actual CLI window plan and prompt blocks",
                    window_plan=wp, transport=transport, sampler=sampler)
        except Exception as exc:
            result["windowed_job_binding"] = fact(None, f"window plan not proved: {exc}")
    if engine == "comfyui":
        import cf_window_plan as cw
        try:
            resolved_output = output if output is not None else build.resolve_output(
                cfg.get("output") or {}, cfg.get("capabilities") or {})
            fps = int(resolved_output.get("fps") or 24)
            st = str(scene.get("render_strategy") or "").strip().lower()
            if st == "windowed_long_video":
                sc = copy.deepcopy(scene)
                if not compiled:
                    build.apply_window_plans(cfg, {"engine": engine, "output": resolved_output,
                                                   "scenes": [sc]}, [])
                wp = sc.get("window_plan") or {}
                problems = cw.validate_plan(wp, engine=engine, seconds=float(sc.get("seconds") or 0),
                                            fps=fps, strategy=st)
                if wp.get("total_frames") != cw.frames_from_seconds(scene["seconds"], fps):
                    problems.append("window total_frames differs from actual Job duration")
                if not isinstance(wp.get("expected_windows"), int) or wp["expected_windows"] < 2:
                    problems.append("windowed continuation requires at least two actual windows")
                guider = next((n for n in (graph or {}).values()
                               if "guider" in str((n or {}).get("class_type") or "").lower()
                               and isinstance(((n or {}).get("inputs") or {}).get("model"), list)),
                              None)
                if guider is None:
                    problems.append("workflow has no BasicGuider/Guider model input for MiniMaxH3ContextWindows injection")
                result["windowed_job_binding"] = fact(
                    not problems,
                    "; ".join(problems) if problems else
                    "actual ComfyUI same-Job window plan; Runner injects MiniMaxH3ContextWindows before BasicGuider.model",
                    window_plan=wp,
                    node_class=cw.NODE_CLASS,
                    sequential_fields=("sequential_steps" in wp or "carry_frames" in wp),
                )
        except Exception as exc:
            result["windowed_job_binding"] = fact(None, f"window plan not proved: {exc}")
    return result


def _lora_review(root, graph, engine, vm):
    """Expose active loader identities early; full weight verification stays at build.

    Provider default acceleration LoRAs are model-profile configuration, not
    creative effect choices: they are marked and need no lora_decision.json
    approval. All other active LoRAs still require explicit user confirmation.
    """
    import lora_decision as ld
    try:
        entries = _lora_entries(graph, engine, vm)
    except Exception as exc:
        return {"state": "unknown", "reason": str(exc), "active": [],
                "provider_defaults": [], "approval_required": [],
                "authorization_errors": [f"E_LORA_PATH_UNVERIFIED: {exc}"]}
    active_rows = []
    for name, strength, clip in entries:
        is_default = ld.is_provider_default_acceleration(name, strength, clip, engine)
        active_rows.append({"file": name, "model_strength": strength, "clip_strength": clip,
                            "provider_default_acceleration": is_default})
    result = {"state": "observed", "active": active_rows,
              "provider_defaults": [row["file"] for row in active_rows if row["provider_default_acceleration"]],
              "approval_required": [row["file"] for row in active_rows if not row["provider_default_acceleration"]],
              "weight_identity_verification": "deferred_to_existing_build_check"}
    # Read only the project decision, not every installed LoRA or its weights.
    path = root / "task/lora_decision.json"
    if path.is_file():
        try:
            decision = ld.load_decision(path)
            result["decision_status"] = decision.status
            result["approved_entries"] = [
                row.as_dict() for row in decision.requests()
                if decision.approved and any(
                    isinstance(c, dict) and c.get("decision") == "enable"
                    and c.get("user_confirmed") is True
                    and str(c.get("id") or c.get("lora_file") or "") == row.entry_id
                    for c in decision.candidates)]
            result["authorization_errors"] = _lora_errors(root, entries, engine, decision_only=True)
        except Exception as exc:
            result["authorization_errors"] = [str(exc)]
    else:
        result["decision_status"] = "missing"
        result["authorization_errors"] = _lora_errors(root, entries, engine, decision_only=True)
    return result


def _request_facts(workflow, audio_file=None, execution_conditions=None):
    facts = {**workflow["continuity"], **workflow.get("condition_bindings", {}),
             **(execution_conditions or {})}
    if "audio_reference_binding" in facts and not audio_file:
        facts["audio_reference_binding"] = {"available": False, "allowed": False,
                                            "reason": "Job has no audio_file"}
    return facts


def _graph_options(graph, engine, video_map, sampler_target=None, *, audio_driver=False, audio_context=None):
    import sigma_schedule as ss
    import continuity_capability as cc
    import engine_capability_snapshot as ecs
    from platform_readiness import requirements_for_graph
    runtime_requirements = requirements_for_graph(graph, engine)
    if engine == "tela":
        nodes = [n for n in graph.values() if n.get("class_type") == "TelaVideo"]
        if len(nodes) != 1:
            return {"graph_sha256": digest(graph), "sampling": {"selected": None, "candidates": []},
                    "continuity": {}, "features": [], "model_nodes": {}, "runtime_requirements": runtime_requirements,
                    "reason": "not a single TelaVideo graph"}
        inputs = nodes[0].get("inputs") or {}
        sampling = {"selected": "native", "candidates": [{"id": "native", "state": "observed",
                     "parameters": {k: inputs[k] for k in ("sampler", "steps", "cfg", "shift", "knots") if k in inputs}}]}
        facts = ecs._tela_facts(graph, "target", read(REPO / "templates/tela/profiles.json"), video_map)
        continuity = cc.compute_capabilities(engine, template_inputs=inputs)
    else:
        facts = ecs._cf_feature_facts(graph, "target", video_map)
        continuity = cc.compute_capabilities(engine, graph=graph)
        try:
            chains = ss.discover(graph, target_sampler=sampler_target)
            ss.check_topology(chains)
            main = ss.select_main_chain(chains, target_sampler=sampler_target)
            current = ss.current_switch_value(graph, main)
            coupling = ss.detect_control_coupling(graph, chains)
            options = []
            for name, branch, ids in [("direct", False, [main["direct_scheduler_id"]]),
                                      ("extended", True, [main["extend_scheduler_id"], main["extend_id"]])]:
                assignments = {main["switch_id"]: branch}
                if main.get("control_id"):
                    assignments[main["control_id"]] = branch
                upstream, unknown = _upstream(graph, main["sampler_id"], assignments)
                options.append({"id": name, "state": "observed_active" if current is branch else "requires_derivation",
                                "nodes": {i: copy.deepcopy(graph[i].get("inputs") or {}) for i in ids},
                                "model_path": {i: graph[i] for i in upstream
                                               if any(k in str(graph[i].get("class_type", "")).lower()
                                                      for k in ("loader", "lora", "sampler", "switch", "scheduler"))},
                                "unresolved_switches": unknown, "visual_evidence": "unknown"})
            sampling = {"selected": ("extended" if current else "direct") if current is not None else None,
                        "graph_signature": ss.graph_signature(graph), "sampler_id": main["sampler_id"],
                        "control_coupling": coupling, "candidates": options}
        except ss.SigmaError as exc:
            special = any(n.get("class_type") == "ExtendIntermediateSigmas" for n in graph.values())
            sampling = {"selected": None if special or sampler_target else "workflow_native",
                        "candidates": [], "reason": str(exc)}
    model_nodes = {nid: {"class_type": n.get("class_type"), "inputs": n.get("inputs") or {}}
                   for nid, n in graph.items() if any(token in str(n.get("class_type", "")).lower()
                   for token in ("loader", "lora", "sampler", "scheduler", "switch", "telavideo", "checkpoint"))}
    ctx = audio_context if audio_context is not None else ab.resolve_audio_context(
        {"audio_file": "declared", "audio_driver_file": "declared" if audio_driver else None},
        video_map, graph, engine)
    condition_bindings = _condition_bindings(graph, engine, video_map, audio_driver=audio_driver)
    condition_bindings["audio_reference_binding"] = ctx.reference_fact
    condition_bindings["audio_delivery_binding"] = ctx.delivery_fact
    return {"graph_sha256": digest(graph), "sampling": sampling, "continuity": continuity.get("capabilities") or {},
            "condition_bindings": condition_bindings,
            "features": facts, "model_nodes": model_nodes, "runtime_requirements": runtime_requirements}


def discover(root, catalog=None):
    import capability_engine as ce
    import gen_build_config as gen
    import model_plan as mp
    import parameter_ledger as pl
    import effective_job as ej
    root = Path(root).resolve()
    catalog = catalog if catalog is not None else ce.load_catalog()
    cfg = read(root / "task/build-config.json")
    engine = cfg.get("engine")
    if cfg.get("mode") not in VIDEO_MODES or engine not in ("comfyui", "tela"):
        raise ValueError("video discovery requires an explicit mode and locked engine")
    if (root / "project.json").is_file():
        other = read(root / "project.json").get("engine")
        if other and other != engine:
            raise ValueError("project and build-config engines disagree")
    cfg = copy.deepcopy(cfg)
    cfg["skillpack_root"] = str(REPO)
    segments, src, source = gen.collect_segments(root, cfg)
    if src != "list":
        cfg["scenes"]["file"] = source["file"]
    gen.refresh_segment_overrides(root, cfg, segments, src)
    if engine == "tela":
        gen.apply_tela(cfg, gen.tela_facts(), {})
    build = _build_module()
    model_cat = mp.load_catalog(REPO)
    model_doc = read(root / "task/model-plan.json") if (root / "task/model-plan.json").is_file() else None
    model_res = mp.resolve_plan(model_doc, model_cat, engine=engine,
                                scene_ids=[s["id"] for s in segments]) if model_doc else None
    if model_res:
        cfg = mp.apply_to_build_config(cfg, model_res)
    # A regenerated board can precede the on-disk segment plan. Never mix revisions.
    items = segments if source.pop("_derived_doc", None) is not None else build.load_scene_sources(cfg, root)
    # Use the same assembly as build; an incomplete draft can still be inspected.
    try:
        actual_scenes = build.assemble_scenes(cfg, root, source_items=items)
        assembly_error = None
    except build.BuildError as exc:
        actual_scenes = []
        assembly_error = str(exc)
    scene_values = [_scene_values(cfg, item, idx, items, build) for idx, item in enumerate(items, 1)]
    graphs, _, _ = build.prepare_workflows(cfg, root, scenes=actual_scenes or scene_values)
    actual_by_id = {sc["id"]: sc for sc in actual_scenes}
    seam_requirements, ref_preview, ref_errors = {}, {}, []
    refdoc = build.load_reference_map(root) or {}
    if cfg.get("mode") == "drama":
        import drama_state as ds
        import drama_binding
        seam_requirements = ds.load_requirements(root)
        refdoc = drama_binding.scoped(refdoc, drama_binding.read_plan(root))
    if refdoc:
        # During design there may be no prompt files. Still project the same per-Job
        # inheritance and limits, without inventing a prompt or an execution receipt.
        draft = actual_scenes or [{**item, **_scene_values(cfg, item, i, items, build)}
                                  for i, item in enumerate(items, 1)]
        ref_preview, ref_errors = build.resolve_reference_plan(
            {**refdoc, "_video_map": cfg.get("video_map") or {}}, draft, engine,
            graphs[cfg["video_workflow"]], root, preview=True)
    candidate_models = []
    for p in model_cat.get("profiles") or []:
        if ((p.get("engine_support") or {}).get(engine) or {}).get("status") == "unavailable":
            continue
        candidate_models.append({"id": p["id"], "mode": p.get("template_mode"), "checkpoint": p.get("checkpoint"),
                                 "quant": p.get("quant"), "sampler": {k: p.get(k) for k in ("sampler", "steps", "cfg", "shift")},
                                 "loras": p.get("loras"), "adapter": p.get("adapter"),
                                 "engine_support": (p.get("engine_support") or {}).get(engine),
                                 "capabilities": p.get("capabilities"),
                                 "rejections": mp.profile_problems(p, engine)})
    sigma = (cfg.get("sampling") or {}).get("sigma_schedule") or {}
    wf_options = {name: _graph_options(graph, engine, cfg.get("video_map") or {},
                                      sigma.get("target_sampler") if name == cfg.get("video_workflow") else None)
                  for name, graph in graphs.items()}
    segment_by_id = {s["id"]: s for s in segments}
    jobs = {}
    gen.apply_output_defaults(cfg, {}, [])
    format_contract = gen.output_contract(cfg)
    render_output = build.resolve_output(cfg.get("output") or {}, cfg.get("capabilities") or {})
    native_modes = bool(model_res) or any((v.get("generation_strategy") or item.get("generation_strategy") or {}).get("mode")
                                            for item, v in zip(items, scene_values))
    for idx, item in enumerate(items, 1):
        jid = item["id"]
        if jid in jobs or jid not in segment_by_id:
            raise ValueError(f"duplicate or unknown job: {jid}")
        values = scene_values[idx - 1]
        actual_scene = actual_by_id.get(jid) or {}
        audio_scene = {**values, "id": jid}
        for key in ("audio_file", "audio_driver_file"):
            if actual_scene.get(key):
                audio_scene[key] = actual_scene[key]
        wf = values["video_workflow"]
        if wf not in wf_options:
            raise ValueError(f"{jid}: selected workflow {wf!r} is not in prepared graphs")
        model = copy.deepcopy(((model_res.get("jobs") or {}).get(jid) or model_res["project_default"]) if model_res else None)
        if model and model.get("workflow") and model["workflow"] != wf:
            raise ValueError(f"{jid}: model-plan workflow must match actual scenes workflow")
        has_audio_driver = bool(audio_scene.get("audio_driver_file") or segment_by_id[jid].get("audio_driver_file"))
        strategy = values.get("generation_strategy") or item.get("generation_strategy") or {}
        declared_mode = strategy.get("mode") if isinstance(strategy, dict) else None
        planned_mode = model.get("template_mode") if model else None
        if declared_mode and planned_mode and declared_mode != planned_mode:
            raise ValueError(f"{jid}: generation_strategy and model-plan disagree")
        route_mode = planned_mode or declared_mode
        if engine == "tela":
            route_mode = route_mode or ("ref2va" if native_modes else build._tela_graph_mode(graphs[wf]))
            if route_mode not in build.TELA_VIDEO_MODES:
                raise ValueError(f"{jid}: unknown Tela generation route")
            if native_modes:
                name = f"tela/workflow_tela_{route_mode}.api.json"
                graph = build.tela_mode_graph(route_mode, graphs[cfg["video_workflow"]], graphs, cfg, REPO)
                graphs[name] = graph
                wf_options[name] = _graph_options(graph, engine, build.tela_video_map_for({}, cfg.get("video_map") or {}, mode=route_mode))
                wf = name
        elif not route_mode and any(n.get("class_type") == "MiniMaxH3ReferenceToVideo" for n in graphs[wf].values()):
            route_mode = "ref2va"
        job_vm = ab.merge_video_map(cfg.get("video_map"), values.get("video_map"))
        if engine == "tela" and native_modes:
            job_vm = build.tela_video_map_for({}, job_vm, mode=route_mode)
        effective = _graph_options(graphs[wf], engine, job_vm, wf_options[wf]["sampling"].get("sampler_id"),
                                   audio_driver=has_audio_driver)
        job_patch = {}
        binding_errors = []
        actual_graph = graphs[wf]
        if isinstance(cfg.get("parameters"), dict):
            compiled = ej.compile_job(pl, cfg["parameters"], engine, jid, graphs[wf], strict=True)
            job_patch = compiled["parameters"]
            actual_graph = compiled["graph"]
        if engine == "tela":
            binding_errors = ej.tela_profile_errors(model, actual_graph)
        audio_ctx = ab.resolve_audio_context(audio_scene, job_vm, actual_graph, engine)
        effective = _graph_options(actual_graph, engine, job_vm, effective["sampling"].get("sampler_id"),
                                   audio_context=audio_ctx)
        for diag in audio_ctx.diagnostics("discovery", jid):
            binding_errors.append(ab.encode_diagnostic(diag))
        if engine == "comfyui" and model:
            binding_errors.extend(_cf_profile_errors(model, actual_graph, job_vm))
        observed_model = (ej.tela_model(actual_graph) if engine == "tela"
                          else _cf_observed_models(actual_graph, job_vm))
        if model and observed_model is not None:
            model["observed_model"] = observed_model
        if engine == "comfyui":
            binding_errors.extend(cf_prompt_errors(actual_graph))
        execution_conditions = _execution_conditions(actual_graph, engine, job_vm, actual_by_id.get(jid),
                                                     actual_scenes, cfg, build)
        if assembly_error:
            for fact in execution_conditions.values():
                fact["reason"] = assembly_error
        drive = segment_by_id[jid].get("dialogue_drive")
        if drive:
            fact = _condition_bindings(actual_graph, engine, job_vm,
                                       audio_driver=has_audio_driver)["audio_reference_binding"]
            if any(n.get("class_type")=="TelaVideo" and n.get("inputs",{}).get("audio")=="none"
                   for n in actual_graph.values()):
                binding_errors.append("dialogue_drive conflicts with audio=none")
            if (not fact["available"] or not actual_by_id.get(jid)
                    or actual_by_id[jid].get("audio_file") != drive["file"]):
                binding_errors.append("dialogue_drive: missing effective Tela audio slot or approved slice")
        from engine_request_evidence import picture_budget
        binding_errors.extend(ref_errors)
        images = [e for e in ref_preview.get("slots", {}).get(jid, [])
                  if Path(e["file"]).suffix.lower() not in build.NON_IMAGE_REF_EXTS]
        scene = actual_by_id.get(jid) or values
        bound_files = list(scene.get("ref_files") or [])
        for image in images:
            if image["file"] not in bound_files:
                bound_files.append(image["file"])
        count = len(bound_files) + len(scene.get("ref_assets") or [])
        budget = picture_budget(actual_graph, engine, job_vm, count)
        if budget["state"] == "overflow":
            from expand_workflow_image_slots import expansion_advice
            # Capacity short of the need is met by widening the workflow where the
            # engine allows it; dropping a continuity input to fit is never the remedy.
            binding_errors.append(f"{jid}: {count} Pictures exceed workflow capacity {budget['capacity']} — "
                                  + expansion_advice(actual_graph, engine, count, budget["capacity"]))
        if cfg.get("mode") == "drama" and ref_preview:
            if images and jid in actual_by_id and jid in refdoc.get("_drama_visible",{}):
                binding_errors.extend(drama_binding.picture_errors(actual_by_id[jid].get("prompt",""),len(images),images))
        seam = None
        if jid in seam_requirements:
            scene = actual_by_id.get(jid) or {}
            references = (ref_preview.get("slots") or {}).get(jid) or []
            frames = (ref_preview.get("frame_conditions") or {}).get(jid) or []
            seam = ds.seam_evidence(seam_requirements[jid], scene, references, frames, engine)
            seam["problems"].extend(ref_errors)
            if assembly_error:
                seam["problems"].append(assembly_error)
            if "video.condition.runtime_ref" in seam["required_capabilities"]:
                cfact = (effective.get("continuity") or {}).get("frame_reference_chain") or {}
                if cfact.get("available") is not True or cfact.get("allowed") is not True:
                    seam["problems"].append("selected workflow does not prove a runtime image reference path")
            if "video.condition.timed_keyframe" in seam["required_capabilities"]:
                if (effective.get("condition_bindings") or {}).get("timed_keyframe_binding", {}).get("available") is not True:
                    seam["problems"].append("selected workflow lacks a real timed pin binding")
            if seam["requirement"]["anchor"].get("method") == "native_start" and route_mode != "ref2va":
                seam["problems"].append("runtime native_start requires Ref2VA, not a first/last-frame route")
        lora_review = _lora_review(root, actual_graph, engine, job_vm)
        selected = effective["sampling"]["selected"]
        if sigma and (engine != "comfyui" or selected != sigma.get("profile")):
            raise ValueError(f"{jid}: sigma declaration does not match the active workflow; derive and rediscover")
        jobs[jid] = {"scene_id": segment_by_id[jid].get("scene_id"), "seconds": segment_by_id[jid]["seconds"],
                     "picture_budget": budget,
                     "picture_order": bound_files,
                     "picture_assets": scene.get("ref_assets") or [],
                     "picture_roles": [{k: e[k] for k in ("asset_id", "file", "file_sha256", "role",
                                         "controls", "forbid", "status", "source_job") if k in e} for e in images],
                     "workflow": wf, "model": model, "observed_model": observed_model, "route_mode": route_mode,
                     "effective_parameters": job_patch, "effective_workflow": effective,
                     "runtime_requirements": effective["runtime_requirements"],
                     "execution_conditions": execution_conditions, "continuity_review": seam, "lora_review": lora_review,
                     "model_binding_errors": binding_errors, "audio_context": audio_ctx.to_dict(),
                     "expected": {"workflow": wf,
                     "model": mp.model_choice(model), "sampling": selected,
                     "audio_context": audio_ctx.to_dict()},
                     **({"dialogue_drive":drive} if drive else {}),
                     **({"audio_strategy": segment_by_id[jid]["audio_strategy"]}
                        if "audio_strategy" in segment_by_id[jid] else {}),
                     "audio_file": audio_scene.get("audio_file"),
                     "audio_driver_file": audio_scene.get("audio_driver_file"),
                     "ref_files": values.get("ref_files") or segment_by_id[jid].get("ref_files") or [],
                     "strategy": values.get("generation_strategy") or item.get("generation_strategy"),
                     "render_strategy": values.get("render_strategy", item.get("render_strategy")),
                     "continuity_mode": item.get("continuity_mode"),
                     "render_input": {k: v for k, v in (actual_by_id.get(jid) or {**item, **values}).items()
                                      if k in ("video_ref", "video_refs", "ref_assets", "addguide", "extend_from", "audio_file", "audio_driver_file", "shot_id", "shots")},
                     "window_plan_request": values.get("window_plan", item.get("window_plan"))}
    if not jobs or set(jobs) != set(segment_by_id):
        raise ValueError("job inventory differs from the authoritative segment plan")
    from generation_strategy import compare_job, director_routes, compile_generation_intents
    for job in jobs.values():
        job["strategy_review"] = compare_job(job, candidate_models, cfg["mode"])
    transport = (cfg.get("execution_policy") or {}).get("tela_transport", "cli")
    fps = int(render_output.get("fps") or 24)
    director_routes(jobs, engine, transport, fps)
    # 统一生成意图编译：读取导演连续性意图 + 真实工作流/引擎能力，生成
    # single_pass / windowed / extend / addguide 候选；不执行模型，不改写配置。
    try:
        compile_scenes = []
        compile_graphs = {}
        for idx, item in enumerate(items, 1):
            jid = item["id"]
            actual = actual_by_id.get(jid) or {}
            merged = {**item, **(scene_values[idx - 1] or {}), **actual}
            merged["id"] = jid
            merged["seconds"] = actual.get("seconds", item.get("seconds"))
            compile_scenes.append(merged)
            wf = jobs[jid].get("workflow")
            if wf in graphs:
                compile_graphs[jid] = graphs[wf]
        if cfg.get("mode") == "dance" and (root / "task/storyboard.json").is_file():
            import generation_units as gu
            import dance_jobs as dj
            board = read(root / "task/storyboard.json")
            shot_map = gu.compile_dance_board(board, dj.jobs_for_storyboard(board))
        elif cfg.get("mode") == "drama" and (root / "task/drama/drama-plan.json").is_file():
            import drama_timeline as dt
            shot_map = dt.compile_generation_units(read(root / "task/drama/drama-plan.json"))
        else:
            shot_map = None
        compile_contracts = {
            jid: {"schema_version": "continuity-capability/v1", "engine": engine,
                  "workflow": job.get("workflow"),
                  "capabilities": (job.get("effective_workflow") or {}).get("continuity") or {}}
            for jid, job in jobs.items()
        }
        compiled = compile_generation_intents(
            compile_scenes, engine=engine, transport=transport, fps=fps, mode=cfg["mode"],
            contract=compile_contracts, graphs=compile_graphs, shot_map=shot_map)
        for jid in jobs:
            jobs[jid]["generation_compilation"] = compiled["jobs"].get(jid)
    except Exception as exc:  # discovery must not pretend a compile succeeded
        for jid in jobs:
            jobs[jid]["generation_compilation_error"] = f"{type(exc).__name__}: {exc}"
    return {"schema": "capability-discovery/v1", "engine": engine, "mode": cfg["mode"],
            "output_contract": format_contract, "render_output": render_output, "has_source_video": bool(cfg.get("source_video")),
            "transport": transport,
            "engine_version": (cfg.get("engine_lock") or {}).get("engine_version"),
            "source": source, "catalog_sha256": digest(catalog), "model_catalog_sha256": digest(model_cat),
            "strategy_knowledge_sha256": file_hash(REPO / "references/generation-strategy-guide.md"),
            "request_sha256": file_hash(root / REQUEST), "model_plan_sha256": file_hash(root / "task/model-plan.json"),
            "lora_decision_sha256": file_hash(root / "task/lora_decision.json"),
            "drama_state_plan_sha256": file_hash(root / "task/drama/drama-plan.json") if cfg.get("mode") == "drama" else None,
            "reference_map_sha256": file_hash(root / "task/reference-map.json"),
            "motion_policy_sha256": file_hash(root / "task/motion-reference-policy.json"),
            "asset_manifest_sha256": file_hash(root / "assets/manifest.json"),
            "authorization_sha256": file_hash(root / "task/capability-authorizations.json"),
            "video_map": cfg.get("video_map"), "sigma_declaration": sigma, "parameters": cfg.get("parameters") or {},
            "features": cfg.get("features") or {}, "models": candidate_models, "workflows": wf_options,
            "implementations": catalog.get("implementations") or [], "jobs": jobs,
            "required_axes": list(AXES), "verification": "static_candidates_not_runtime_or_visual_evidence"}


def _common_continuity(rows):
    keys = set.intersection(*(set(r) for r in rows)) if rows else set()
    def combine(values):
        return False if False in values else True if all(v is True for v in values) else None
    return {"capabilities": {k: {**{field: combine([r[k].get(field) for r in rows])
                                  for field in ("available", "allowed")},
                                  "reason": "; ".join(dict.fromkeys(str(r[k].get("reason") or "") for r in rows))}
                             for k in sorted(keys)}}


def _repair_target(code, capability_id):
    if code.startswith("asset_ref_"):
        return {
            "target": "assets/manifest.json + capability-requests inputs.asset_id",
            "action": "按注册表精确 asset_id 修复引用；大小写不匹配时使用提示的 exact ID，再重新 capability sync。",
        }
    if "engine_capability" in code or code.startswith("engine_"):
        return {
            "target": "actual workflow binding / locked engine evidence",
            "action": "核对真实工作流接线与条件下能力，不要切换锁定引擎或伪造能力证据；如为双音轨，确认 audio_driver_input 进入 H3 ref_audio 且 audio_input 进入成片输出。",
        }
    if code.startswith("model.") or code.startswith("model_") or "model_route" in capability_id:
        return {
            "target": "task/model-plan.json + Model Plan / DICI model_route",
            "action": "检查 route_selection、checkpoint/loader 与真实工作流节点；不要替换成未声明的官方 checkpoint。",
        }
    if "implementation" in code or "policy" in code or "authoriz" in code:
        return {
            "target": "capability implementation / authorization",
            "action": "核对候选实现状态与用户授权，只修复缺失证据或选择实际可用实现。",
        }
    return {
        "target": f"request capability {capability_id}",
        "action": "按 missing 字段定位真实输入或工作流证据后重新 resolve；不要逐条重复推导同一根因。",
    }


def _diagnose_resolution(rows, catalog, scopes, *, combination_state=None):
    """Group repeated failures into root causes and mark dependent fallout.

    The resolver still keeps its precise per-request outcome.  This layer only
    adds a compact causal view so one broken shared fact does not read like
    N independent problems and does not force the AI to inspect every row.
    """
    implementations = {i.get("id"): i for i in catalog.get("implementations") or [] if isinstance(i, dict)}
    dependents: dict[str, set[str]] = {}
    for impl in implementations.values():
        cap_id = str(impl.get("capability_id") or "")
        for needed in impl.get("requires_capabilities") or []:
            dependents.setdefault(str(needed), set()).add(cap_id)

    def job_overlap(a, b):
        return bool(set(scopes.get(a) or []) & set(scopes.get(b) or []))

    root_groups: dict[str, dict] = {}
    direct_roots: list[dict] = []
    for row in rows:
        if row["outcome"] == "satisfied":
            continue
        tokens = [str(x) for x in row.get("missing") or [] if str(x).strip()]
        if not tokens:
            tokens = [f"{row['capability_id']}:{row['outcome']}"]
        row["diagnosis_state"] = "UNKNOWN" if row["outcome"] in ("unknown", "needs_confirmation") else "ROOT_BLOCKED"
        row["root_codes"] = tokens
        for token in tokens:
            group = root_groups.setdefault(token, {
                "code": token,
                "capability_ids": set(),
                "root_request_ids": set(),
                "dependent_request_ids": set(),
                "notes": set(),
            })
            group["capability_ids"].add(row["capability_id"])
            group["root_request_ids"].add(row["request_id"])
            group["notes"].update(str(n) for n in row.get("notes") or [] if str(n).strip())
        if row.get("necessity") == "hard":
            direct_roots.append(row)

    # If the selected implementation of another satisfied request depends on a
    # hard-blocked capability, mark it as dependency-blocked rather than a new root.
    for root in direct_roots:
        cap = root["capability_id"]
        affected_caps = dependents.get(cap) or set()
        if not affected_caps:
            continue
        for row in rows:
            if row["request_id"] == root["request_id"] or row["capability_id"] not in affected_caps:
                continue
            if not job_overlap(root["request_id"], row["request_id"]):
                continue
            selected = (row.get("selected") or {})
            impl = implementations.get(selected.get("implementation_id"))
            needs = set((impl or {}).get("requires_capabilities") or [])
            if needs and cap not in needs:
                continue
            root_request = root["request_id"]
            if row["outcome"] == "satisfied":
                row["diagnosis_state"] = "DEPENDENCY_BLOCKED"
                row["root_codes"] = sorted(set(row.get("root_codes") or []) | {
                    str(x) for x in root.get("missing") or [str(cap)]
                })
            for token in root.get("missing") or [f"{cap}:{root['outcome']}"]:
                group = root_groups.get(str(token))
                if group:
                    group["dependent_request_ids"].add(row["request_id"])

    # Global combination is infeasible because at least one hard request has no
    # candidate.  Individually satisfied hard requests remain satisfied, but
    # the diagnosis marks them as dependent on that blocked root.
    hard_root_tokens = sorted({
        token
        for row in rows
        if row.get("necessity") == "hard" and row["outcome"] != "satisfied"
        for token in (row.get("root_codes") or [])
    })
    if combination_state == "infeasible" and hard_root_tokens:
        for row in rows:
            if row.get("necessity") != "hard" or row["outcome"] != "satisfied":
                continue
            row["diagnosis_state"] = "DEPENDENCY_BLOCKED"
            row["root_codes"] = hard_root_tokens
            for token in hard_root_tokens:
                root_groups[token]["dependent_request_ids"].add(row["request_id"])

    diagnosis = []
    for token in sorted(root_groups):
        group = root_groups[token]
        cap_id = sorted(group["capability_ids"])[0]
        repair = _repair_target(token, cap_id)
        affected = sorted(group["root_request_ids"] | group["dependent_request_ids"])
        reason = "; ".join(sorted(group["notes"]))[:500] or token
        diagnosis.append({
            "code": token,
            "capability_id": cap_id,
            "reason": reason,
            "root_request_ids": sorted(group["root_request_ids"]),
            "dependent_request_ids": sorted(group["dependent_request_ids"]),
            "affected_request_ids": affected,
            "repair_target": repair["target"],
            "action": repair["action"],
        })
    return diagnosis


def resolve_project(root, doc, catalog, inventory=None):
    import capability_engine as ce
    inventory = inventory if inventory is not None else discover(root, catalog)
    jobs = inventory["jobs"]
    ids = [r.get("request_id") for r in doc["requests"]]
    if any(not isinstance(i, str) or not i.strip() for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("project requests need unique explicit request_id values")
    rows, scopes, warnings = [], {}, []
    for req in doc["requests"]:
        scope = targets(req, doc, jobs)
        scopes[req["request_id"]] = set(scope)
        facts = _common_continuity([_request_facts(jobs[j].get("effective_workflow") or
                                   inventory["workflows"][jobs[j]["workflow"]], jobs[j].get("audio_file"),
                                   jobs[j].get("execution_conditions"))
                                   for j in scope])
        result = ce.resolve({**doc, "requests": [req]}, catalog, root=root, engine=inventory["engine"], continuity=facts)
        item = result["requests"][0]
        item["notes"].append("job_scope:" + ",".join(scope))
        rows.append(item)
        warnings.extend(result["warnings"])
    impls = {i["id"]: i for i in catalog["implementations"]}
    from capability_combinations import resolve_rows
    rows, combination_state, states = resolve_rows(
        rows, doc["requests"], scopes, impls, lambda req, impl: ce._authorized(root, req, impl))
    diagnosis = _diagnose_resolution(rows, catalog, scopes, combination_state=combination_state)
    warnings.append(f"combination_search:{combination_state}:states={states}")
    summary = {k: sum(r["outcome"] == k for r in rows) for k in ("satisfied", "degraded", "blocked", "unknown", "needs_confirmation")}
    summary["hard_blocked"] = any(r["necessity"] == "hard" and r["outcome"] != "satisfied" for r in rows)
    summary["root_blocked"] = sum(r.get("diagnosis_state") in ("ROOT_BLOCKED", "UNKNOWN") for r in rows)
    summary["dependency_blocked"] = sum(r.get("diagnosis_state") == "DEPENDENCY_BLOCKED" for r in rows)
    return {"schema": "capability-resolution/v1", "catalog_version": str(catalog["version"]), "engine": inventory["engine"],
            "project_id": doc.get("project_id"), "job_id": doc.get("job_id"), "requests": rows,
            "summary": summary, "diagnosis": diagnosis, "warnings": list(dict.fromkeys(warnings))}


def _derived_axis(job, axis):
    """Prefill only facts already proved by discovery; creative axes stay blank.

    Model, sampling and LoRA are adaptation decisions for the current work, even
    when the locked template exposes only one practical value. Discovery may
    report what is currently wired, but it must not pre-answer the director's
    choice or make a single-candidate default look like a completed comparison.
    """
    expected = job.get("expected") or {}
    if axis in ("model", "sampling"):
        return None, ""
    if axis in expected and expected.get(axis) is not None:
        return expected[axis], (
            f"discovery expected.{axis}={expected[axis]} 已由锁定引擎、工作流或原生采样确定；"
            "无创作变更时保留，有变更时改写并说明。"
        )
    if axis == "references" and "ref_files" in job:
        refs = job.get("ref_files") or []
        if refs:
            return "use", f"job 已声明 {len(refs)} 个参考文件；沿用这些参考输入。"
        return "not_applicable", "job 未声明参考文件（ref_files=[]）；无静态参考需要处理。"
    if axis == "audio" and ("audio_file" in job or "audio_strategy" in job):
        audio_file = job.get("audio_file")
        if audio_file:
            return "use", f"job 已声明外部音频 {audio_file}；保留并绑定该音频输入。"
        strategy = job.get("audio_strategy") or "未声明"
        return "not_applicable", (
            f"job 无外部 audio_file（audio_strategy={strategy}）；不绑定外部音频，"
            "声音按现有路线生成或留空。"
        )
    if axis == "lora" and isinstance(job.get("lora_review"), dict):
        lora = job["lora_review"]
        active = lora.get("active") or []
        defaults = [row for row in active if isinstance(row, dict)
                    and row.get("provider_default_acceleration") is True]
        if (active and len(defaults) == len(active)
                and not lora.get("authorization_errors")):
            files = ", ".join(str(row.get("file")) for row in defaults)
            return "retain", (
                f"Provider 模型配置的默认蒸馏加速 LoRA（{files}）随锁定 Profile 自动选定，"
                "不是创作型 LoRA，无需 task/lora_decision.json 的用户逐次审批；"
                "保留该配置，权重存在性、兼容性与采样参数由 CLI/预检校验。"
            )
        # Any effect/custom/unknown LoRA still needs explicit user authorization
        # in task/lora_decision.json and an explicit director disposition.
        return None, ""
    if axis == "continuity" and "continuity_mode" in job:
        seam = job.get("continuity_review") or {}
        comparisons = (job.get("strategy_review") or {}).get("required_comparisons") or {}
        active_condition = any(
            isinstance(v, dict) and v.get("available") is True
            for v in (job.get("execution_conditions") or {}).values()
        )
        if not seam and not comparisons.get("continuity") and not active_condition:
            return "not_applicable", (
                f"continuity_mode={job.get('continuity_mode')} 且 discovery 无跨 Job 承接"
                "或窗口条件；无需额外连续能力。"
            )
        if seam and not seam.get("problems") and not comparisons.get("continuity") and not active_condition:
            requirement = seam.get("requirement") or {}
            anchor = (requirement.get("anchor") or {}).get("method") or "declared"
            source = requirement.get("source_job")
            return "use", (
                f"discovery 已证明 {source or '上游'} 的 {anchor} 跨段承接；"
                "沿用导演声明的状态参考，无需额外连续能力。"
            )
    return None, ""


def decision_template(inventory):
    """Prefill discovery-proved axes; leave creative choices blank for AI review."""
    jobs = {}
    multi_job = len(inventory["jobs"]) > 1
    for jid, job in inventory["jobs"].items():
        required = (job.get("strategy_review") or {}).get("required_comparisons") or {}
        axes = jobs[jid] = {}
        for axis in AXES:
            choice, reason = _derived_axis(job, axis)
            if axis == "postprocess" and choice is None and multi_job:
                choice = "use"
                reason = (f"工程含 {len(inventory['jobs'])} 个生成 Job，按既有 Runner 合同合并为最终成片"
                          "（post.merge）；无额外字幕/转场需求时沿用默认交付后处理。")
            axes[axis] = {"choice": choice, "reason": reason}
            if required.get(axis):
                axes[axis]["comparisons"] = dict.fromkeys(required[axis], "")
    return {"schema": "capability-decisions/v1", "discovery_sha256": digest(inventory), "jobs": jobs}


def review_errors(inventory, decisions, doc, resolved):
    errors = []
    audio_diags = []
    if decisions.get("schema") != "capability-decisions/v1" or decisions.get("discovery_sha256") != digest(inventory):
        errors.append("E_CAPABILITY_DECISION_STALE: review current discovery and resolution, update actual decisions and discovery_sha256 together, then capability decisions-check; do not refresh hash alone")
    jobs = inventory["jobs"]
    reviews = decisions.get("jobs") or {}
    if not isinstance(reviews, dict) or set(reviews) != set(jobs):
        return errors + ["E_CAPABILITY_JOB_COVERAGE: decisions must cover exactly every current Job"]
    selected = {r["request_id"]: r for r in resolved["requests"]}
    unsatisfied_requests = []
    unsatisfied_caps = set()
    coverage = {jid: set() for jid in jobs}
    for req in doc["requests"]:
        row = selected[req["request_id"]]
        req = {**req, "capability_id": row.get("capability_id", req["capability_id"])}
        scope = targets(req, doc, jobs)
        if row["outcome"] == "satisfied":
            for jid in scope:
                coverage[jid].add(req["capability_id"])
        # Continuity facts are project-level: a requested continuity capability
        # covers every Job even where the intersection says this Job has no
        # individual binding (the chain head never extends from a predecessor).
        if req["capability_id"].startswith("video.continuity."):
            for jid in scope:
                coverage[jid].add(req["capability_id"])
        if req["necessity"] == "hard" and row["outcome"] != "satisfied" or row["outcome"] == "needs_confirmation":
            unsatisfied_requests.append(req)
            unsatisfied_caps.add(req["capability_id"])
        elif req["necessity"] == "preferred" and row["outcome"] != "satisfied":
            fallback = req.get("fallback") or {}
            if not fallback.get("allow_degraded") or not str(fallback.get("note") or "").strip():
                errors.append(f"E_CAPABILITY_PREFERRED_UNREVIEWED: {req['request_id']}")
    if unsatisfied_requests:
        diagnosis = resolved.get("diagnosis") or []
        roots = [d for d in diagnosis if d.get("root_request_ids") or d.get("dependent_request_ids")]
        if roots:
            parts = []
            for root in roots[:8]:
                affected = root.get("affected_request_ids") or []
                parts.append(f"{root['code']} ({len(affected)} affected; repair: {root['repair_target']})")
            more = f"；另有 {len(roots) - 8} 个根因" if len(roots) > 8 else ""
            errors.append(
                f"E_CAPABILITY_UNSATISFIED: {len(unsatisfied_requests)} hard request(s) blocked; "
                f"root causes: {' | '.join(parts)}{more}")
        else:
            for req in unsatisfied_requests:
                row = selected[req["request_id"]]
                errors.append(f"E_CAPABILITY_UNSATISFIED: {req['request_id']} {row['outcome']}")
    for jid, job in jobs.items():
        required = {"model.route_selection", "execution.video_generation"}
        if (job.get("render_input") or {}).get("extend_from"):
            route = job["strategy_review"]["director_route"]
            if (not route.get("extend_candidate") or route.get("source_job") != job["render_input"]["extend_from"]
                    or not job["execution_conditions"]["extend_job_binding"]["available"]):
                errors.append(f"{jid}: invalid same-shot Tela Extend binding")
        for binding in ("extend_job_binding", "addguide_job_binding", "windowed_job_binding"):
            if (job.get("execution_conditions") or {}).get(binding, {}).get("available") is True:
                if "video.continuity.long_shot" not in coverage[jid]:
                    errors.append(f"{jid}: E_CONTINUITY_REQUEST_MISSING: video.continuity.long_shot")
                break
        lora = job.get("lora_review") or {}
        errors.extend(f"{jid}: {e}" for e in lora.get("authorization_errors") or [])
        if lora.get("state") != "observed" and not lora.get("authorization_errors"):
            errors.append(f"{jid}: E_LORA_PATH_UNVERIFIED: actual LoRA path not proved")
        if inventory["engine"] == "comfyui":
            required.add("execution.workflow_analysis")
        missing_required = required - coverage[jid]
        missing_route = sum(c.startswith("video.h3.") for c in coverage[jid]) != 1
        # A missing route/execution capability already reported as a root cause
        # must not fan out into one coverage error per Job.
        if missing_required and not (missing_required <= unsatisfied_caps):
            errors.append(f"{jid}: E_CAPABILITY_ROUTE_COVERAGE: require model, execution, workflow (CF) and one hard H3 route")
        elif missing_route and not any(c.startswith("video.h3.") for c in unsatisfied_caps):
            errors.append(f"{jid}: E_CAPABILITY_ROUTE_COVERAGE: require model, execution, workflow (CF) and one hard H3 route")
        seam = job.get("continuity_review") or {}
        errors.extend(f"{jid}: E_CONTINUITY_BINDING: {e}" for e in seam.get("problems") or [])
        missing_seam_caps = set(seam.get("required_capabilities") or []) - coverage[jid]
        if missing_seam_caps:
            errors.append(f"{jid}: E_CONTINUITY_CAPABILITY_COVERAGE: {sorted(missing_seam_caps)}")
        model = job.get("model") or {}
        for err in job.get("model_binding_errors") or []:
            diag = ab.decode_diagnostic(err)
            if diag is not None:
                audio_diags.append(diag)
            else:
                errors.append(f"{jid}: {err}")
        route = next((c.rsplit(".", 1)[-1] for c in coverage[jid] if c.startswith("video.h3.")), None)
        planned_mode = (model.get("template_mode")
                        if model and model.get("model_route", "registered_profile") == "registered_profile"
                        else None)
        if route and ((job.get("route_mode") and route != job["route_mode"]) or
                      (planned_mode and route != planned_mode)):
            errors.append(f"{jid}: E_CAPABILITY_MODEL_ROUTE_CONFLICT")
        axes = reviews[jid]
        if not isinstance(axes, dict) or set(axes) != set(AXES):
            errors.append(f"{jid}: E_CAPABILITY_AXIS_COVERAGE: review every axis")
            continue
        from generation_strategy import comparison_errors
        errors.extend(f"{jid}/{e}" for e in comparison_errors(job.get("strategy_review") or {}, axes))
        for axis in AXES:
            entry = axes[axis]
            if not isinstance(entry, dict) or not str(entry.get("reason") or "").strip():
                errors.append(f"{jid}/{axis}: E_CAPABILITY_REASON_MISSING")
                continue
            choice = entry.get("choice")
            if axis in job["expected"]:
                if job["expected"][axis] is None or choice != job["expected"][axis]:
                    errors.append(f"{jid}/{axis}: E_CAPABILITY_SELECTION_MISMATCH")
            elif choice not in ("use", "retain", "not_applicable"):
                errors.append(f"{jid}/{axis}: E_CAPABILITY_DISPOSITION_MISSING")
            elif choice == "not_applicable" and ((axis == "audio" and job.get("audio_file")) or
                                                  (axis == "references" and job.get("ref_files")) or
                                                  (axis == "lora" and lora.get("active")) or
                                                  (axis == "continuity" and (job.get("continuity_review") or
                                                      job["strategy_review"]["required_comparisons"].get("continuity") or any(
                                                      f.get("available") is True for f in
                                                      (job.get("execution_conditions") or {}).values())))):
                errors.append(f"{jid}/{axis}: E_CAPABILITY_REQUIRED_INPUT_IGNORED")
    errors.extend(ab.format_aggregated(audio_diags))
    return errors


def verify(root):
    import capability_engine as ce
    root = Path(root).resolve()
    try:
        import jsonschema
        for path in (REQUEST, RESOLUTION, DISCOVERY, DECISIONS):
            if not (root / path).is_file():
                raise ValueError(f"E_CAPABILITY_ARTIFACT_MISSING: {path}")
        doc = ce.load_requests(root / REQUEST)
        jsonschema.validate(doc, read(ce.REQUEST_SCHEMA))
        cat = ce.load_catalog()
        inventory = discover(root, cat)
        if read(root / DISCOVERY) != inventory:
            raise ValueError("E_CAPABILITY_DISCOVERY_STALE: run capability discover, then capability resolve --strict, review changed candidates and update decisions, then capability decisions-check")
        result = resolve_project(root, doc, cat, inventory)
        if read(root / RESOLUTION) != result:
            raise ValueError("E_CAPABILITY_RESOLUTION_STALE: resolve the current requests again")
        policy_errors = []
        if inventory.get("mode") == "motion_transfer":
            gen = sys.modules.get("gen_build_config")
            if gen is None:
                spec = importlib.util.spec_from_file_location(
                    "_h3_policy_gen", REPO / "tools/gen_build_config.py")
                gen = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(gen)
            _, policy_errors = gen.motion_policy_errors(root, required=True)
        return policy_errors + review_errors(inventory, read(root / DECISIONS), doc, result)
    except Exception as exc:
        return [f"CAPABILITY_DECISION_BLOCKED: {exc}"]


def _lora_entries(graph, engine, video_map):
    """Known active loader formats; unknown active loader formats cannot be approved by guessing."""
    if engine == "tela":
        nodes = [n for n in graph.values() if n.get("class_type") == "TelaVideo"]
        if len(nodes) != 1:
            raise ValueError("unknown Tela video node")
        raw = (nodes[0].get("inputs") or {}).get("lora")
        if raw is None:
            return []
        raw = [raw] if isinstance(raw, str) else raw
        if not isinstance(raw, list):
            raise ValueError("unsupported Tela LoRA payload; expected string or list")
        entries = []
        for value in raw:
            if not isinstance(value, str):
                raise ValueError("unsupported Tela LoRA payload")
            if not value.strip() or value.strip().lower() == "none":
                continue
            parts = value.rsplit(":", 2)
            if len(parts) != 3 or not parts[0].strip() or parts[2] not in ("fold", "branch", "ref"):
                raise ValueError(f"unresolved Tela LoRA strength/mode: {value}")
            strength = float(parts[1])
            if not math.isfinite(strength):
                raise ValueError(f"nonfinite Tela LoRA strength: {value}")
            if strength != 0:
                entries.append((parts[0], strength, None))
        return entries
    out = (video_map.get("video_output") or {}).get("node")
    if out is not None:
        if str(out) not in graph:
            raise ValueError("mapped video output is missing")
        roots = [str(out)]
    else:
        roots = [i for i, n in graph.items()
                 if n.get("class_type") in ("SaveVideo", "VHS_VideoCombine")]
        if len(roots) != 1:
            raise ValueError("no uniquely identified video output")
    active, unresolved = set(), []
    for nid in roots:
        seen, unknown = _upstream(graph, nid)
        active.update(seen)
        unresolved.extend(unknown)
    if unresolved:
        raise ValueError(f"unresolved switch on LoRA output path: {unresolved}")
    entries = []
    for nid in sorted(active):
        node = graph[nid]
        kind = str(node.get("class_type") or "")
        if "lora" not in kind.lower() or "loader" not in kind.lower():
            continue
        ins = node.get("inputs") or {}
        if kind not in ("LoraLoaderModelOnly", "LoraLoaderBypassModelOnly", "LoraLoader"):
            raise ValueError(f"unsupported active LoRA loader {kind}; specialized binding proof required")
        strength = ins.get("strength_model")
        clip = ins.get("strength_clip") if kind == "LoraLoader" else None
        if (not isinstance(strength, (int, float)) or isinstance(strength, bool)
                or not math.isfinite(strength) or not isinstance(ins.get("lora_name"), str)
                or not ins["lora_name"].strip()):
            raise ValueError(f"unresolved active LoRA at {nid}")
        if kind == "LoraLoader" and (not isinstance(clip, (int, float))
                                      or isinstance(clip, bool) or not math.isfinite(clip)):
            raise ValueError(f"unresolved LoRA CLIP strength at {nid}")
        if strength != 0 or (clip is not None and clip != 0):
            entries.append((ins["lora_name"], float(strength), clip))
    return entries


def _lora_errors(root, entries, engine, *, decision_only=False):
    # Provider default acceleration LoRAs and model compatibility adapters are
    # Provider model-profile configuration, not creative/effect choices. They
    # match the Provider config unchanged and skip the user approval gate; when
    # known engine LoRA dirs exist, full build checks still verify weight presence.
    # Every other active LoRA needs an explicit user-confirmed entry in
    # task/lora_decision.json.
    import lora_decision as ld
    provider_defaults, needed = [], []
    for entry in entries:
        name, strength, clip = entry
        if ld.is_provider_default_acceleration(name, strength, clip, engine):
            provider_defaults.append(entry)
        else:
            needed.append(entry)
    errors = (ld.provider_default_weight_errors(provider_defaults, engine)
              if provider_defaults and not decision_only else [])
    if not needed:
        return errors
    try:
        decision = ld.load_decision(Path(root) / "task/lora_decision.json")
        if decision_only:
            # No weight I/O during discovery. Reuse the exact matching below,
            # but do not accept any unconfirmed row as approved.
            if not decision.approved:
                return errors + ["E_LORA_NOT_APPROVED: decision status is not approved"]
            approved = [row for row in decision.requests() if any(
                isinstance(c, dict) and c.get("decision") == "enable"
                and c.get("user_confirmed") is True
                and str(c.get("id") or c.get("lora_file") or "") == row.entry_id
                and c.get("lora_file") == row.lora_file
                and c.get("final_strength") == row.model_strength
                and c.get("final_clip_strength") == row.clip_strength
                for c in decision.candidates)]
        else:
            issues = ld.validate(decision, require_files=True)
            if issues:
                return errors + [f"{i.code}: {i.message}" for i in issues]
            approved = decision.requests()
        for name, strength, clip in needed:
            def matches(row):
                if str(row.lora_file).replace("\\", "/") != name.replace("\\", "/"):
                    return False
                if not math.isclose(float(row.model_strength), strength, rel_tol=0, abs_tol=1e-8):
                    return False
                return clip is None or math.isclose(float(row.clip_strength if row.clip_strength is not None else row.model_strength),
                                                     float(clip), rel_tol=0, abs_tol=1e-8)
            if not any(matches(row) for row in approved):
                errors.append(f"E_LORA_NOT_APPROVED: actual loader {name} strength={strength} clip={clip}")
        return errors
    except Exception as exc:
        return errors + [f"E_LORA_NOT_APPROVED: {exc}"]


def check_compiled(root, project, graphs, writes):
    """Re-check the selected path after actual model/ledger/graph derivation, before any write."""
    import capability_engine as ce
    import continuity_capability as cc
    import sigma_schedule as ss
    import effective_job as ej
    inventory = read(Path(root) / DISCOVERY)
    doc = ce.load_requests(Path(root) / REQUEST)
    engine = inventory["engine"]
    if project.get("engine") != engine:
        return ["E_CAPABILITY_ENGINE_CHANGED"]
    scenes = {str(sc.get("id")): sc for sc in project.get("scenes") or []}
    if set(scenes) != set(inventory["jobs"]):
        return ["E_CAPABILITY_COMPILED_JOB_MISMATCH"]
    errors = []
    audio_diags = []
    cfg = read(Path(root) / "task/build-config.json")
    build = _build_module()
    for jid, sc in scenes.items():
        expected = inventory["jobs"][jid]
        drive = expected.get("dialogue_drive")
        if drive and (sc.get("audio_file") != drive["file"] or file_hash(Path(root)/drive["file"]) != drive["sha256"]):
            errors.append(f"{jid}: E_DIALOGUE_DRIVE_STALE")
        wf = sc.get("video_workflow") or project.get("video_workflow")
        vm = ab.merge_video_map(project.get("video_map"), sc.get("video_map"))
        if wf not in graphs:
            errors.append(f"{jid}: E_CAPABILITY_COMPILED_WORKFLOW_MISSING: {wf}")
            continue
        try:
            graph = copy.deepcopy(graphs[wf])
            path = Path(root) / wf
            if path in writes:
                graph = json.loads(writes[path])
            # Compare the exact Job patch selected during discovery, then inspect the real graph.
            if (sc.get("parameters") or {}) != (expected.get("effective_parameters") or {}):
                errors.append(f"{jid}: E_CAPABILITY_EFFECTIVE_PARAMETERS_CHANGED")
            graph = ej.apply_patch(graph, sc.get("parameters") or {})
            audio_ctx = ab.resolve_audio_context(sc, vm, graph, engine)
            exp_ctx = (expected.get("expected") or {}).get("audio_context") or expected.get("audio_context")
            job_audio_diags = audio_ctx.diagnostics("compiled_validation", jid, expected=exp_ctx)
            audio_diags.extend(job_audio_diags)
            if exp_ctx:
                audio_diff = ab.diff_context(exp_ctx, audio_ctx.to_dict())
                if audio_diff and not job_audio_diags:
                    errors.append(f"{jid}: E_AUDIO_CONTEXT_CHANGED " + json.dumps(
                        {"stage": "compiled_validation", "scene": jid, "root_cause": "audio_context_mismatch",
                         "differences": audio_diff}, ensure_ascii=False, sort_keys=True))
            from engine_request_evidence import picture_budget
            actual_budget = picture_budget(graph, engine, vm, len(sc.get("ref_files") or []) +
                                           len(sc.get("ref_assets") or []))
            if actual_budget["state"] == "overflow":
                errors.append(f"{jid}: E_PICTURE_CAPACITY {actual_budget}")
            if "picture_order" in expected and (
                    expected["picture_order"] != (sc.get("ref_files") or [])
                    or expected.get("picture_assets", []) != (sc.get("ref_assets") or [])):
                errors.append(f"{jid}: E_PICTURE_ORDER_CHANGED review reference-map and rediscover")
            if expected.get("picture_budget") and expected["picture_budget"] != actual_budget:
                errors.append(f"{jid}: E_PICTURE_BUDGET_CHANGED rediscover before build")
            if engine == "comfyui" and wf != expected["workflow"]:
                errors.append(f"{jid}: E_CAPABILITY_COMPILED_WORKFLOW_CHANGED")
            target = inventory["workflows"][expected["workflow"]]["sampling"].get("sampler_id")
            observed = _graph_options(graph, engine, vm, target, audio_context=audio_ctx)
            if observed["sampling"]["selected"] != expected["expected"]["sampling"]:
                errors.append(f"{jid}: E_CAPABILITY_COMPILED_SAMPLING_CHANGED")
            if engine == "comfyui":
                errors.extend(f"{jid}: {e}" for e in cf_prompt_errors(graph))
                errors.extend(f"{jid}: {e}" for e in _cf_profile_errors(expected.get("model"), graph, vm))
            if engine == "tela":
                errors.extend(f"{jid}: {e}" for e in ej.tela_profile_errors(expected.get("model"), graph))
                actual_mode = _build_module()._tela_graph_mode(graph)
                if expected.get("route_mode") != actual_mode:
                    errors.append(f"{jid}: E_CAPABILITY_COMPILED_MODEL_ROUTE_CHANGED")
            execution_conditions = _execution_conditions(graph, engine, vm, sc, list(scenes.values()),
                                                         cfg, build, compiled=True, output=project.get("output") or {})
            ext = execution_conditions["extend_job_binding"]
            if sc.get("extend_from") != (expected.get("render_input") or {}).get("extend_from") or (
                    sc.get("extend_from") and not ext["available"]):
                errors.append(f"{jid}: Tela Extend binding changed")
            for flag, binding in (("windowed_long_video", "windowed_job_binding"),
                                  ("addguide_chain", "addguide_job_binding")):
                if sc.get("render_strategy") == flag and execution_conditions[binding]["available"] is not True:
                    errors.append(f"{jid}: {binding}: {execution_conditions[binding]['reason']}")
            seam = expected.get("continuity_review")
            if seam:
                import drama_state as ds
                rrpath = Path(root) / "reference-resolution.json"
                rr = json.loads(writes[rrpath]) if rrpath in writes else {}
                seg = (rr.get("segments") or {}).get(jid) or {}
                compiled_seam = ds.seam_evidence(seam["requirement"], sc, seg.get("references") or [],
                                                 seg.get("frame_conditions") or [], engine, compiled=True)
                errors.extend(f"{jid}: E_CONTINUITY_COMPILED_BINDING: {e}" for e in compiled_seam["problems"])
                if compiled_seam["required_capabilities"] != seam["required_capabilities"]:
                    errors.append(f"{jid}: E_CONTINUITY_COMPILED_CAPABILITY_CHANGED")
            for key, fact in (expected.get("execution_conditions") or {}).items():
                if fact.get("available") is True and execution_conditions.get(key) != fact:
                    errors.append(f"{jid}: E_CAPABILITY_EXECUTION_CONDITION_CHANGED: {key}")
            for req in doc["requests"]:
                if req["necessity"] == "hard" and jid in targets(req, doc, inventory["jobs"]):
                    problems, unknowns, _, _ = ce._check_engine_requirements(
                        req, engine, {"capabilities": _request_facts(observed, sc.get("audio_file"), execution_conditions)})
                    messages = problems + unknowns
                    if job_audio_diags:
                        messages = [x for x in messages
                                    if "video.condition.audio_reference" not in x
                                    and "audio_reference_binding" not in x]
                    errors.extend(f"{jid}/{req['request_id']}: {x}" for x in messages)
            errors.extend(f"{jid}: {x}" for x in _lora_errors(root, _lora_entries(graph, engine, vm), engine))
        except Exception as exc:
            errors.append(f"{jid}: E_CAPABILITY_COMPILED_UNVERIFIED: {exc}")
    errors.extend(ab.format_aggregated(audio_diags))
    return errors


def _policy_hash():
    paths = ("tools/drama_binding.py", "tools/audio_production.py", "tools/audio_batch.py", "tools/drama_state.py", "tools/drama_timeline.py", "schemas/drama-plan-v2.schema.json", "schemas/reference-map.schema.json", "schemas/build-config.schema.json", "tools/capability_decision.py", "tools/graph_facts.py", "tools/audio_binding.py", "tools/generation_strategy.py", "references/generation-strategy-guide.md", "tools/capability_combinations.py", "tools/platform_readiness.py", "tools/setup_comfyui.py", "tools/model_catalog.py", "tools/effective_job.py", "tools/parameter_ledger.py", "tools/tela_env.py", "tools/capability_engine.py", "tools/model_plan.py",
             "tools/sigma_schedule.py", "tools/continuity_capability.py", "tools/engine_capability_snapshot.py",
            "tools/tela_window_plan.py", "tools/lora_decision.py", "templates/tela/profiles.json",
            "config/project-defaults.json", "tools/effective_job.py",
            "tools/gen_build_config.py", "templates/build.py", "runner/run_all.py", "tools/engine_request_evidence.py",
             "core/abstraction/capability-catalog.json", "references/model-profiles/catalog.json")
    return digest({p: file_hash(REPO / p) for p in paths})


def _static_inputs(project, root, resolution=None):
    """Explicit static media, excluding outputs even if a previous run created them."""
    paths, outputs = set(), set()
    def add(target, value):
        if isinstance(value, str) and value.strip():
            target.add((root / value).resolve())
        elif isinstance(value, list):
            for entry in value:
                add(target, entry)
    add(paths, project.get("source_video"))
    for asset in project.get("assets") or []:
        add(paths, asset.get("refs"))
        add(outputs, asset.get("file") or f"assets/{asset.get('kind', 'asset')}/{asset['id']}.png")
    for sc in project.get("scenes") or []:
        add(outputs, sc.get("file"))
        for key in ("ref_files", "audio_file", "audio_driver_file", "first_frame", "last_frame", "video_ref", "video_refs"):
            add(paths, sc.get(key))
    rr = root / "reference-resolution.json"
    if project.get("reference_resolution") and (resolution is not None or rr.is_file()):
        for row in (resolution if resolution is not None else read(rr)).get("segments", {}).values():
            for entry in row.get("references", []):
                if entry.get("type")=="generated_video_frame" and entry.get("status")=="pending":
                    target = (root/entry["file"]).resolve()
                    if target.is_relative_to((root/"runtime_refs").resolve()) and not target.exists():
                        paths.discard(target)
    return sorted(paths - outputs)


def _execution_copy_paths(root):
    """共享构建器与 Runner 直接由 Skillpack 提供，不在工程内保留可漂移副本。

    两者的字节哈希已包含在 ``_policy_hash`` 中；回执通过 policy 指纹绑定实际执行的
    共享脚本版本，不再要求或读取工程本地副本。
    """
    return []


def make_receipt(root, writes, graphs, copies=()):
    root = Path(root).resolve()
    paths = [REQUEST, RESOLUTION, DISCOVERY, DECISIONS, "task/build-config.json",
             "task/model-plan.json", "task/lora_decision.json", "reference-map.json", "task/reference-map.json",
             "assets/manifest.json", "reference-resolution.json", "task/drama/drama-plan.json", "project.json", "execution-policy.json", "task/capability-authorizations.json", "parameter-snapshot.json", "model-plan-resolution.json"]
    paths += _execution_copy_paths(root)
    source = read(root / DISCOVERY).get("source") or {}
    if source.get("file"):
        paths.append(source["file"])
    paths += [p.relative_to(root).as_posix() for p in (root / "prompts").rglob("*.md")]
    paths += list(graphs)
    variants = [p for p in writes if p.parent == root and p.name.startswith("project") and p.name != "project.manifest.json" and p.suffix == ".json"]
    paths += [p.relative_to(root).as_posix() for p in variants]
    # Copies happen before writes, so bind the source bytes for not-yet-copied media.
    copy_sources = {Path(dst).resolve(): Path(src) for src, dst in copies}
    for variant in set(variants + [root / "project.json"]):
        project = json.loads(writes[variant]) if variant in writes else read(variant)
        current_rr = writes.get(root / "reference-resolution.json")
        for path in _static_inputs(project, root, json.loads(current_rr) if current_rr else None):
            if path.is_relative_to(root) and (path.is_file() or path in copy_sources):
                paths.append(path.relative_to(root).as_posix())
    hashes = {}
    for name in sorted(set(paths)):
        path = root / name
        if not path.resolve().is_relative_to(root):
            raise ValueError(f"receipt path is outside project: {name}")
        hashes[name] = (hashlib.sha256(writes[path].encode("utf-8")).hexdigest() if path in writes
                        else file_hash(copy_sources.get(path.resolve(), path)))
    return {"schema": "capability-execution-receipt/v1", "files": hashes, "policy_sha256": _policy_hash()}


def verify_receipt(root, config="project.json"):
    root = Path(root).resolve()
    try:
        doc = read(root / RECEIPT)
        files = doc["files"]
        if doc.get("schema") != "capability-execution-receipt/v1" or doc.get("policy_sha256") != _policy_hash():
            raise ValueError("receipt policy/catalog changed; rebuild")
        rel = (root / config).resolve().relative_to(root).as_posix()
        project = read(root / rel)
        required_paths = [REQUEST, RESOLUTION, DISCOVERY, DECISIONS, "task/build-config.json", rel, "execution-policy.json"]
        required_paths += _execution_copy_paths(root)
        rr = project.get("reference_resolution") or {}
        if rr.get("file"):
            required_paths.append(rr["file"])
        workflows = [project.get("video_workflow")] + [sc.get("video_workflow") for sc in project.get("scenes") or []]
        if project.get("assets"):
            workflows.append(project.get("image_workflow"))
        for wf in workflows:
            if wf:
                required_paths.append((root / wf).resolve().relative_to(root).as_posix())
        required_paths.extend(p.relative_to(root).as_posix() for p in _static_inputs(project, root)
                              if p.is_relative_to(root) and p.is_file())
        for required in required_paths:
            if not files.get(required):
                raise ValueError(f"receipt missing {required}")
        for name, want in files.items():
            path = root / name
            if not path.resolve().is_relative_to(root) or file_hash(path) != want:
                raise ValueError(f"receipt input/output changed: {name}; rediscover or rebuild")
        return []
    except Exception as exc:
        return [f"E_CAPABILITY_EXECUTION_RECEIPT: {exc}"]
