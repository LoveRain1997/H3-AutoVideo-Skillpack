#!/usr/bin/env python3
"""DICI 能力目录发现、请求解析与技术可行性同步入口（advisory 决策评审辅助）。

职责分组：
- A 目录/请求装载与工程发现：catalog/请求装载、`discover` 汇总真实工作流与候选事实；
- B 技术可行性与同步入口：`verify` 只做纯技术可行性核验（不查决策理由、`discovery_sha256`
  或中间 JSON 是否存在），`resolve_project` 解析显式能力请求；`check_compiled` 核验编译后真实图；
- Advisory 辅助：`decision_template` / `review_errors` 仅供创作决策自评参考，不作运行硬门禁。

底层工作流图/模板/槽位技术核验（C）与执行回执生成/新鲜度核验（D）已拆分至
`capability_tech_check.py`；下方显式导入并 re-export 全部迁出名字，保持
`capability_decision.<name>` 与 `from capability_decision import <name>` 完全兼容。
本模块不做创作理由门禁、引擎切换或自动创作排名。
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
import audio_binding as ab
import capability_engine as ce
from capability_tech_check import (
    digest,
    file_hash,
    read,
    _read_json_if,
    _rel_in_root,
    _wf_disk_path,
    _workflow_graph,
    _build_module,
    _upstream,
    prompt_rewriters,
    cf_prompt_errors,
    _cf_observed_models,
    _cf_profile_errors,
    _condition_bindings,
    _execution_conditions,
    _lora_entries,
    _lora_errors,
    _continuity_contract_for,
    _explicit_continuity_requests,
    _continuity_request_errors,
    targets,
    _request_facts,
    _common_continuity,
    _basic_config_technical_errors,
    _request_is_hard_technical_block,
    _hard_request_technical_errors,
    _inventory_technical_errors,
    _rr_relative_path,
    _graph_technical_errors,
    check_compiled,
    _policy_hash,
    _static_inputs,
    _execution_copy_paths,
    _write_text_map,
    make_receipt,
    verify_receipt,
)

REQUEST = "task/capability-requests.json"
RESOLUTION = "task/capability-resolution.json"
DISCOVERY = "task/capability-discovery.json"
DECISIONS = "task/capability-decisions.json"
RECEIPT = "task/capability-execution-receipt.json"
AXES = ("workflow", "model", "sampling", "references", "audio", "continuity", "lora", "postprocess")
VIDEO_MODES = ("dance", "drama", "motion_transfer")



def managed(root):
    return any((Path(root) / p).is_file() for p in ("project.manifest.json", DISCOVERY, DECISIONS, RECEIPT))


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


def _lora_review(root, graph, engine, vm):
    """Expose active loader identities early; full weight verification stays at build.

    Provider default acceleration LoRAs are model-profile configuration, not
    creative effect choices: they are marked and need no task/lora_decision.json
    entry. All other active LoRAs must be recorded as enabled in the project's
    director decision (task/lora_decision.json); no separate user approval flag.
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
                    and str(c.get("id") or c.get("lora_file") or "") == row.entry_id
                    for c in decision.candidates)]
            result["authorization_errors"] = _lora_errors(root, entries, engine, decision_only=True)
        except Exception as exc:
            result["authorization_errors"] = [str(exc)]
    else:
        result["decision_status"] = "missing"
        result["authorization_errors"] = _lora_errors(root, entries, engine, decision_only=True)
    return result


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
    """Pure technical/engineering feasibility check (never an artistic proof gate).

    Never requires capability-requests/resolution/discovery/decisions JSONs on disk,
    never checks AI-written reason/choice/comparisons, and never compares choices to
    Python `expected` values. When task/capability-requests.json exists and is readable,
    explicit `hard` requests that the current engine/Provider officially cannot satisfy
    are reported, alongside real binding/wiring facts. Stale discovery/resolution files
    are ignored; artistic review remains available via `review_errors` / `discover`.
    """
    root = Path(root).resolve()
    errors = []
    req_path = root / REQUEST
    doc = None
    if req_path.is_file():
        try:
            raw = json.loads(req_path.read_text(encoding="utf-8-sig"))
            if isinstance(raw, list):
                raw = {"schema": "capability-request/v1", "requests": raw}
            if not isinstance(raw, dict) or not isinstance(raw.get("requests"), list):
                raise ValueError("请求文件必须是包含 requests 数组的对象（或请求数组）")
            doc = raw
        except Exception as exc:
            return [f"E_CAPABILITY_REQUEST_INVALID: task/capability-requests.json 不可读或格式错误：{exc}；"
                    "请修正 JSON 格式，或移除不需要的请求文件由导演直接设计"]

    cfg = _read_json_if(root / "task/build-config.json")
    cfg = cfg if isinstance(cfg, dict) else {}
    proj = _read_json_if(root / "project.json")
    proj = proj if isinstance(proj, dict) else {}
    errors.extend(_basic_config_technical_errors(root, cfg, proj))

    cat = None
    try:
        cat = ce.load_catalog()
    except Exception:
        cat = None

    inventory = None
    inv_exc = None
    if cat is not None:
        try:
            inventory = discover(root, cat)
        except Exception as exc:
            inv_exc = exc

    if inventory is None and inv_exc is not None:
        text = str(inv_exc)
        if "engines disagree" in text or "generation_strategy and model-plan disagree" in text:
            errors.append(f"E_CAPABILITY_MODEL_ROUTE_CONFLICT: 引擎/模型路线声明互相冲突：{text}；"
                          "请统一 generation_strategy.mode、模型方案 template_mode 与工作流绑定")

    if doc is not None:
        errors.extend(_hard_request_technical_errors(root, doc, cat, inventory))
    if inventory is not None:
        errors.extend(_inventory_technical_errors(root, inventory))
    return list(dict.fromkeys(errors))
