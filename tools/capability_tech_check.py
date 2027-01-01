#!/usr/bin/env python3
"""工作流图/槽位底层技术核验与执行回执核验模块（纯技术检查，不做创作决策）。

职责分组：
- 纯底层工具：JSON 读取、文件/结构哈希、工程内相对路径与工作流图文件装载；
- C 底层技术核验：ComfyUI/Tela 工作流 JSON 节点、`class_type`、上游可达性、接线、
  `mode`、图片/音频槽位、`prompt_rewriters`、LoRA 加载器、连续性与执行条件绑定核验；
- D 执行回执：`make_receipt` 生成真实执行输入哈希清单，`verify_receipt` 核对文件新鲜度
  并复跑图级技术检查（不要求能力决策中间 JSON，也不以 `_policy_hash` 做运行门禁）。

本模块自包含底层实现，绝不 import `capability_decision`；公开名字由 `capability_decision`
显式 re-export 以保持原有调用与补丁兼容。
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
import capability_engine as ce
import continuity_capability as cc
import graph_facts as gf
import tela_window_plan as tw
RECEIPT = "task/capability-execution-receipt.json"



# --- 纯底层 JSON/哈希/路径与工作流装载工具 --------------------------------------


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


def _read_json_if(path):
    try:
        p = Path(path)
        if not p.is_file():
            return None
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return None


def _rel_in_root(root, value):
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.startswith("skillpack://"):
        return None
    p = Path(raw)
    p = (p if p.is_absolute() else Path(root) / p).resolve()
    try:
        return p.relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return None


def _wf_disk_path(root, wf):
    raw = str(wf or "").strip()
    if raw.startswith("skillpack://"):
        return REPO / raw[len("skillpack://"):]
    p = Path(raw)
    if p.is_absolute():
        return p
    candidate = Path(root) / p
    if candidate.is_file():
        return candidate
    repo_candidate = REPO / p
    return repo_candidate if repo_candidate.is_file() else candidate


def _workflow_graph(root, wf, graphs=None, writes=None):
    """Resolve effective graph: pending build writes > in-memory graphs > disk."""
    if not wf:
        return None
    root = Path(root).resolve()
    raw = str(wf)
    target = Path(raw).resolve() if Path(raw).is_absolute() else (root / raw).resolve()
    for key, value in (writes or {}).items():
        kpath = Path(key)
        same = (kpath.resolve() == target) if kpath.is_absolute() else (str(key) == raw)
        if same:
            if isinstance(value, dict):
                return copy.deepcopy(value)
            try:
                loaded = json.loads(value.decode("utf-8") if isinstance(value, bytes) else value)
                return loaded if isinstance(loaded, dict) else None
            except (ValueError, TypeError):
                return None
    rel_key = _rel_in_root(root, raw)
    for key in (wf, raw, rel_key):
        if key and key in (graphs or {}) and isinstance(graphs[key], dict):
            return copy.deepcopy(graphs[key])
    path = _wf_disk_path(root, wf)
    try:
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8-sig"))
            return loaded if isinstance(loaded, dict) else None
    except (OSError, ValueError):
        pass
    return None


def _build_module():
    spec = importlib.util.spec_from_file_location("_h3_decision_build", REPO / "templates/build.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


# --- 底层图节点、槽位映射、模型路线、连续性与 LoRA 技术核验 ------------------------------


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


def _continuity_contract_for(engine, graph, wf_label, transport="cli"):
    t_inputs = None
    if engine == "tela" and isinstance(graph, dict):
        t_nodes = [n for n in graph.values()
                   if isinstance(n, dict) and n.get("class_type") == "TelaVideo"]
        t_inputs = (t_nodes[0].get("inputs") or {}) if len(t_nodes) == 1 else (
            (graph.get("1") or {}).get("inputs") or {})
    return cc.compute_capabilities(engine, graph=graph if engine == "comfyui" else None,
                                   template_inputs=t_inputs,
                                   workflow_label=wf_label or None, transport=transport)


def _explicit_continuity_requests(cfg, proj):
    requested = []
    for source in ((cfg or {}).get("continuity"), (proj or {}).get("continuity")):
        if isinstance(source, dict):
            for item in source.get("request") or []:
                if isinstance(item, str) and item.strip() and item.strip() not in requested:
                    requested.append(item.strip())
    return requested


def _continuity_request_errors(engine, requested, contract):
    if not requested or engine not in ("comfyui", "tela") or not isinstance(contract, dict):
        return []
    errors = []
    for n in cc.check_request(requested, contract):
        if n.get("level") == "error":
            errors.append(f"{n.get('code', 'CONTINUITY_CAPABILITY_UNAVAILABLE')}: "
                          f"{n.get('message') or n}（请修改 continuity.request，或更换支持该能力的引擎/工作流；系统不会静默替换）")
    return errors


# --- 配置、硬能力请求、Inventory 与编译图技术核验 ---------------------------------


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


def _request_facts(workflow, audio_file=None, execution_conditions=None):
    facts = {**workflow["continuity"], **workflow.get("condition_bindings", {}),
             **(execution_conditions or {})}
    if "audio_reference_binding" in facts and not audio_file:
        facts["audio_reference_binding"] = {"available": False, "allowed": False,
                                            "reason": "Job has no audio_file"}
    return facts


def _common_continuity(rows):
    keys = set.intersection(*(set(r) for r in rows)) if rows else set()
    def combine(values):
        return False if False in values else True if all(v is True for v in values) else None
    return {"capabilities": {k: {**{field: combine([r[k].get(field) for r in rows])
                                  for field in ("available", "allowed")},
                                  "reason": "; ".join(dict.fromkeys(str(r[k].get("reason") or "") for r in rows))}
                             for k in sorted(keys)}}


def _basic_config_technical_errors(root, cfg, proj):
    """Lightweight engine/config facts that do not depend on discovery or decision files."""
    root = Path(root)
    errors = []
    cfg_engine = str(cfg.get("engine") or "").strip().lower()
    proj_engine = str(proj.get("engine") or "").strip().lower()
    engine = cfg_engine or proj_engine
    if engine and engine not in ("comfyui", "tela"):
        errors.append(f"E_CAPABILITY_ENGINE_INVALID: 未知执行引擎 {engine!r}（仅支持 comfyui / tela）")
    lock = cfg.get("engine_lock") if isinstance(cfg.get("engine_lock"), dict) else {}
    lock_engine = str(lock.get("engine") or "").strip().lower()
    if cfg_engine and lock_engine and lock_engine != cfg_engine:
        errors.append(f"E_CAPABILITY_ENGINE_CONFLICT: task/build-config.json 的 engine={cfg_engine} "
                      f"与 engine_lock.engine={lock_engine} 不一致；请确认并重新锁定引擎")

    transport = str((cfg.get("execution_policy") or {}).get("tela_transport") or "cli").strip().lower()
    fps = int((cfg.get("output") or proj.get("output") or {}).get("fps") or 24)
    scenes = None
    if cfg_engine or proj_engine:
        build = _build_module()
        try:
            sources = build.load_scene_sources(cfg, root)
            scenes = build.assemble_scenes(cfg, root, source_items=sources)
        except Exception:
            sc_cfg = cfg.get("scenes") if isinstance(cfg.get("scenes"), dict) else {}
            if isinstance(sc_cfg.get("list"), list):
                scenes = [dict(x) for x in sc_cfg["list"] if isinstance(x, dict)]
    for sc in scenes or []:
        sid = str(sc.get("id") or "scene")
        strategy = str(sc.get("render_strategy") or "").strip().lower()
        if sc.get("addguide") is True and engine == "tela":
            errors.append(f"{sid}: Tela 不支持 MiniMaxH3AddGuide（addguide=true）；请改用 windowed_long_video 或普通参考图")
        if sc.get("extend_from") and engine == "comfyui":
            errors.append(f"{sid}: extend_from 仅支持 Tela CLI 续接，ComfyUI 不支持 Tela Extend；"
                          "ComfyUI 同镜头长镜头请用 windowed_long_video，或拆 Job 后显式接通 addguide")
        if engine == "tela" and sc.get("extend_from") and scenes and len(scenes) == len({str(s.get('id')) for s in scenes}):
            try:
                tw.extend_plan(scenes, sc, fps, transport)
            except Exception as exc:
                errors.append(f"{sid}: invalid same-shot Tela Extend binding（Tela Extend 绑定无效）：{exc}；"
                              "请检查 extend_from 是否指向紧邻同一 shot_id 的上一 Job、是否 CLI 24fps，并移除首尾帧/pins/分窗/其他视频参考冲突")
        if engine == "tela" and strategy == "single_pass" and not sc.get("extend_from"):
            try:
                seconds = float(sc.get("seconds") or 0)
                total = tw.frames_from_seconds(seconds, fps) if seconds > 0 else 0
                if total > tw.SINGLE_PASS_MAX_FRAMES:
                    errors.append(f"{sid}: single_pass 需要 {total} 帧，超过引擎单次采样硬上限 "
                                  f"{tw.SINGLE_PASS_MAX_FRAMES} 帧；请改用 windowed_long_video 或拆分镜头")
            except (TypeError, ValueError):
                pass

    requested = _explicit_continuity_requests(cfg, proj)
    if requested and engine in ("comfyui", "tela"):
        contract = None
        wf_label = (scenes[0].get("video_workflow") if scenes and scenes[0].get("video_workflow")
                    else cfg.get("video_workflow") or proj.get("video_workflow"))
        graph = _workflow_graph(root, wf_label) if wf_label else None
        if graph is not None:
            contract = _continuity_contract_for(engine, graph, str(wf_label or ""), transport)
        elif not cfg and isinstance(proj.get("continuity_capabilities"), dict):
            contract = proj["continuity_capabilities"]
        errors.extend(_continuity_request_errors(engine, requested, contract))
    return errors


def _request_is_hard_technical_block(row):
    outcome = row.get("outcome")
    missing = list(row.get("missing") or [])
    if outcome == "blocked":
        return True
    if outcome == "unknown" and "capability_not_in_catalog" in missing:
        return True
    # needs_confirmation is an approval/authorization gate, not engine impossibility;
    # degraded is an explicit/allowed fallback and is not hard engine unsupportability.
    return False


def _hard_request_technical_errors(root, doc, cat, inventory):
    errors = []
    requests = [r for r in (doc.get("requests") or []) if isinstance(r, dict)]
    hard = [r for r in requests if str(r.get("necessity") or "preferred") == "hard"]
    if not hard:
        return errors
    engine = ((inventory or {}).get("engine")
              or str((_read_json_if(Path(root) / "task/build-config.json") or {}).get("engine") or "").strip().lower()
              or None)
    if engine not in ("comfyui", "tela"):
        engine = None
    jobs = (inventory or {}).get("jobs") or {}
    workflows = (inventory or {}).get("workflows") or {}
    for req in hard:
        rid = str(req.get("request_id") or req.get("capability_id") or "request")
        cid = str(req.get("capability_id") or "").strip()
        if not cid:
            errors.append(f"{rid}: E_CAPABILITY_REQUEST_INVALID: 硬能力请求缺少 capability_id；请填写有效能力标识或删除该请求")
            continue
        scope = None
        cont_facts = None
        if inventory is not None and jobs:
            try:
                scope = list(targets(req, doc, jobs))
            except Exception:
                errors.append(f"{rid}: E_CAPABILITY_REQUEST_SCOPE: 硬能力请求 {cid} 的 scope 未匹配到任何实际 Job；"
                              "请检查 scope.job_id / segment_id 是否对应当前分镜/计划")
                continue
            if not scope:
                errors.append(f"{rid}: E_CAPABILITY_REQUEST_SCOPE: 硬能力请求 {cid} 的作用域为空，无法绑定到实际生成 Job；"
                              "请检查 scope 或请求适用条件")
                continue
            fact_rows = []
            for jid in scope:
                job = jobs[jid]
                wf_info = job.get("effective_workflow") or workflows.get(job.get("workflow")) or {}
                if wf_info:
                    fact_rows.append(_request_facts(wf_info, job.get("audio_file"), job.get("execution_conditions")))
            if fact_rows:
                cont_facts = _common_continuity(fact_rows)
        if cat is None:
            continue
        try:
            resolved = ce.resolve({"schema": "capability-request/v1", "requests": [req]},
                                  cat, root=root, engine=engine, continuity=cont_facts)
            row = (resolved.get("requests") or [{}])[0]
        except Exception as exc:
            errors.append(f"{rid}: E_CAPABILITY_REQUEST_INVALID: 硬能力请求参数无法解析：{exc}")
            continue
        if _request_is_hard_technical_block(row):
            missing = "、".join(str(m) for m in (row.get("missing") or [])) or "无兼容实现"
            notes = "；".join(str(n) for n in (row.get("notes") or []) if str(n).strip())
            errors.append(
                f"{rid}: E_CAPABILITY_HARD_UNSUPPORTED: 硬能力请求 {cid} 在当前引擎（{engine or '未锁定'}）/Provider 下不可满足"
                f"（原因：{missing}）。{notes} "
                "请将该需求改为 necessity='preferred'（允许替代/降级），或由导演更换支持该能力的路线；仅靠填写 decisions JSON 不能放行")
        if cid in ("video.h3.i2va", "video.h3.l2va", "video.h3.fl2va", "video.h3.ref2va") and scope and jobs:
            wanted_mode = cid.rsplit(".", 1)[-1]
            for jid in scope:
                actual = jobs[jid].get("route_mode")
                if actual and actual != wanted_mode:
                    errors.append(f"{jid}: E_CAPABILITY_MODEL_ROUTE_CONFLICT: 硬能力请求 {rid} 要求 {cid}，"
                                  f"但当前工作流/模型绑定路线为 {actual}；请调整模型方案与工作流路线，或修正请求的能力标识")
    return errors


def _inventory_technical_errors(root, inventory):
    errors, audio_diags = [], []
    engine = str(inventory.get("engine") or "").strip().lower()
    fps = int((inventory.get("fps") or 24) or 24)
    jobs = inventory.get("jobs") or {}
    for jid, job in jobs.items():
        conds = job.get("execution_conditions") or {}
        ri = job.get("render_input") or {}
        ext_from = ri.get("extend_from") or job.get("extend_from")
        ext = conds.get("extend_job_binding") or {}
        if ext_from and (engine != "tela" or ext.get("available") is not True):
            reason = ext.get("reason") if engine == "tela" else f"extend_from 不支持引擎 {engine}"
            errors.append(f"{jid}: invalid same-shot Tela Extend binding（Tela Extend 绑定无效）：{reason or '未通过续接绑定校验'}；"
                          "请检查 extend_from 是否指向紧邻同一 shot_id 的上一 Job、是否 CLI 24fps，并移除首尾帧/pins/分窗/其他视频参考冲突")

        addguide = ri.get("addguide", job.get("addguide")) is True
        strategy = str(job.get("render_strategy") or "").strip().lower()
        if addguide or strategy == "addguide_chain":
            ag = conds.get("addguide_job_binding") or {}
            if engine != "comfyui" or ag.get("available") is not True:
                reason = ag.get("reason") if engine == "comfyui" else f"AddGuide 仅 ComfyUI 支持（当前引擎 {engine}）"
                errors.append(f"{jid}: AddGuide 技术接线不可用：{reason or '未通过 AddGuide 绑定校验'}；"
                              "请确认 MiniMaxH3AddGuide 已接入 BasicGuider/采样链、video_input 指向视频加载器，"
                              "且 video_ref 指向紧邻同 shot_id 前段 segments/<前段ID>.mp4")

        if strategy == "windowed_long_video":
            win = conds.get("windowed_job_binding") or {}
            if engine not in ("tela", "comfyui") or win.get("available") is not True:
                errors.append(f"{jid}: windowed_long_video 执行接线不可用：{win.get('reason') or '当前图未满足窗口化条件'}；"
                              "请检查窗口计划参数、提示词块数与 Guider.model 条件链")

        if engine == "tela" and strategy == "single_pass" and not ext_from:
            seconds = float((job.get("seconds") if job.get("seconds") is not None else
                             (job.get("render_input") or {}).get("seconds") or 0) or 0)
            try:
                total = tw.frames_from_seconds(seconds, fps) if seconds > 0 else 0
                if total > tw.SINGLE_PASS_MAX_FRAMES:
                    errors.append(f"{jid}: single_pass 需要 {total} 帧，超过引擎单次采样硬上限 {tw.SINGLE_PASS_MAX_FRAMES} 帧；"
                                  "请显式改用 windowed_long_video 或拆镜")
            except (TypeError, ValueError):
                pass

        for err in job.get("model_binding_errors") or []:
            decoded = ab.decode_diagnostic(err)
            if decoded is not None:
                audio_diags.append(decoded)
            elif err:
                errors.append(f"{jid}: {err}")

        lora_review = job.get("lora_review") or {}
        for err in lora_review.get("authorization_errors") or []:
            errors.append(f"{jid}: {err}（请在 task/lora_decision.json 中确认 LoRA 权重与强度，或移除未授权 LoRA）")

        strategy_cfg = job.get("strategy") if isinstance(job.get("strategy"), dict) else {}
        declared_mode = (strategy_cfg.get("mode") or job.get("h3_mode")
                         or (job.get("strategy") if isinstance(job.get("strategy"), str) else None))
        route_mode = job.get("route_mode")
        if declared_mode and route_mode and declared_mode != route_mode:
            errors.append(f"{jid}: E_CAPABILITY_MODEL_ROUTE_CONFLICT: 声明模式 {declared_mode} 与实际绑定路线 {route_mode} 冲突；"
                          "请统一 generation_strategy.mode 与模型/工作流绑定")

        seam = job.get("continuity_review") or {}
        cond_reasons = [f.get("reason") for f in conds.values() if isinstance(f, dict) and f.get("reason")]
        shared_failure = set(cond_reasons) if len(cond_reasons) == 3 and len(set(cond_reasons)) == 1 else set()
        for prob in seam.get("problems") or []:
            if prob and prob not in shared_failure:
                errors.append(f"{jid}: 连续性接线问题：{prob}（请检查参考图/首尾帧/pins 或锚定路线在工作流中的真实接线）")
    errors.extend(ab.format_aggregated(audio_diags))
    return errors


def _rr_relative_path(project):
    rr = (project or {}).get("reference_resolution")
    if isinstance(rr, dict):
        value = rr.get("file")
        return str(value).strip() if isinstance(value, str) and value.strip() else None
    if isinstance(rr, str) and rr.strip():
        return rr.strip()
    return None


def _graph_technical_errors(root, project, *, graphs=None, writes=None, cfg=None):
    """Real graph/prompt/input-slot/model/audio/LoRA/execution-binding checks, no receipts."""
    import effective_job as ej
    root = Path(root).resolve()
    cfg = cfg if isinstance(cfg, dict) else (_read_json_if(root / "task/build-config.json") or {})
    build = _build_module()
    errors, audio_diags = [], []
    engine = str(project.get("engine") or cfg.get("engine") or "").strip().lower()
    if not engine:
        return ["project 未声明 engine，无法核验工作流绑定（请重新构建）"]
    if engine not in ("comfyui", "tela"):
        return [f"project.engine={engine!r} 非法（仅支持 comfyui / tela）"]
    cfg_engine = str(cfg.get("engine") or "").strip().lower()
    if cfg_engine and cfg_engine != engine:
        errors.append(f"E_CAPABILITY_ENGINE_CHANGED: project.engine={engine} 与 task/build-config.json engine={cfg_engine} 不一致；请重新构建")
    scenes_list = [sc for sc in (project.get("scenes") or []) if isinstance(sc, dict)]
    eff_cfg = {**cfg, "engine": engine, "output": project.get("output") or cfg.get("output") or {}}
    transport = str((eff_cfg.get("execution_policy") or {}).get("tela_transport") or "cli").strip().lower()
    fps = int((eff_cfg.get("output") or {}).get("fps") or 24)
    for idx, sc in enumerate(scenes_list):
        jid = str(sc.get("id") or f"scene-{idx+1}")
        wf = sc.get("video_workflow") or project.get("video_workflow")
        if not wf:
            errors.append(f"{jid}: 缺少 video_workflow，无法核验执行工作流")
            continue
        graph = _workflow_graph(root, wf, graphs=graphs, writes=writes)
        if not isinstance(graph, dict) or not graph:
            errors.append(f"{jid}: E_CAPABILITY_COMPILED_WORKFLOW_MISSING: 工作流 {wf} 不存在或不是有效 JSON 图；请检查 video_workflow 路径")
            continue
        vm = ab.merge_video_map(project.get("video_map"), sc.get("video_map"))
        try:
            graph = ej.apply_patch(graph, sc.get("parameters") or {})
            map_errs = []
            if vm:
                build.check_map_against_graph(vm, graph, f"{jid}.video_map", map_errs)
            for e in map_errs:
                errors.append(f"{jid}: 工作流输入槽映射不匹配：{e}（请修正 video_map 的 node/field 或重选工作流）")
            audio_ctx = ab.resolve_audio_context(sc, vm, graph, engine)
            audio_diags.extend(audio_ctx.diagnostics("compiled_validation", jid))
            from engine_request_evidence import picture_budget
            actual_budget = picture_budget(graph, engine, vm,
                                           len(sc.get("ref_files") or []) + len(sc.get("ref_assets") or []))
            if actual_budget.get("state") == "overflow":
                errors.append(f"{jid}: E_PICTURE_CAPACITY 参考图数量超过所选模型/工作流槽位容量；"
                              "请减少 ref_files/ref_assets 或更换支持多图的工作流路线")
            if engine == "comfyui":
                errors.extend(f"{jid}: {e}" for e in cf_prompt_errors(graph))
            if engine == "tela":
                errors.extend(f"{jid}: {e}" for e in ej.tela_profile_errors(None, graph))
                declared_mode = ((sc.get("generation_strategy") or {}).get("mode")
                                 if isinstance(sc.get("generation_strategy"), dict) else None) or sc.get("h3_mode")
                actual_mode = build._tela_graph_mode(graph)
                if declared_mode and actual_mode and declared_mode != actual_mode:
                    errors.append(f"{jid}: E_CAPABILITY_MODEL_ROUTE_CONFLICT: 声明 h3_mode={declared_mode} "
                                  f"与实际工作流路线 {actual_mode} 不一致；请统一 generation_strategy.mode 与 video_workflow 模板")
            conditions = _execution_conditions(graph, engine, vm, sc, scenes_list, eff_cfg, build,
                                               compiled=True, output=eff_cfg.get("output") or {})
            ext = conditions["extend_job_binding"]
            if sc.get("extend_from") and (engine != "tela" or ext.get("available") is not True):
                reason = ext.get("reason") if engine == "tela" else f"extend_from 仅支持 Tela CLI（当前引擎 {engine}）"
                errors.append(f"{jid}: invalid same-shot Tela Extend binding（Tela Extend 绑定无效）：{reason}；"
                              "请检查 extend_from 是否指向紧邻同一 shot_id 的上一 Job，并移除首尾帧/pins/分窗/其他视频参考冲突")
            ag = conditions["addguide_job_binding"]
            if sc.get("addguide") is True or str(sc.get("render_strategy") or "").strip().lower() == "addguide_chain":
                if engine != "comfyui" or ag.get("available") is not True:
                    reason = ag.get("reason") if engine == "comfyui" else f"AddGuide 仅 ComfyUI 支持（当前引擎 {engine}）"
                    errors.append(f"{jid}: AddGuide 技术接线不可用：{reason or '未通过 AddGuide 接线检查'}；"
                                  "请确认 MiniMaxH3AddGuide 已接入 BasicGuider/采样输出链、video_input 映射到视频加载节点，"
                                  "且 video_ref='segments/<前段ID>.mp4' 对应同 shot_id 紧邻前段")
            win = conditions["windowed_job_binding"]
            if str(sc.get("render_strategy") or "").strip().lower() == "windowed_long_video":
                if engine not in ("tela", "comfyui") or win.get("available") is not True:
                    errors.append(f"{jid}: windowed_long_video 执行接线不可用：{win.get('reason') or '当前工作流/窗口参数不满足条件'}；"
                                  "请检查窗口计划参数与 Guider.model 接线")
            if engine == "tela" and str(sc.get("render_strategy") or "single_pass").strip().lower() == "single_pass" and not sc.get("extend_from"):
                seconds = float(sc.get("seconds") or 0)
                total = tw.frames_from_seconds(seconds, fps) if seconds > 0 else 0
                if total > tw.SINGLE_PASS_MAX_FRAMES:
                    errors.append(f"{jid}: single_pass 需要 {total} 帧，超过引擎单次采样硬上限 {tw.SINGLE_PASS_MAX_FRAMES} 帧；"
                                  "请改用 windowed_long_video 或拆镜")
            errors.extend(f"{jid}: {x}" for x in _lora_errors(root, _lora_entries(graph, engine, vm), engine))
        except Exception as exc:
            errors.append(f"{jid}: 编译图技术校验失败：{exc}")

    requested = _explicit_continuity_requests(cfg, project)
    if requested:
        first_wf = (scenes_list[0].get("video_workflow") if scenes_list else None) or project.get("video_workflow")
        first_graph = _workflow_graph(root, first_wf, graphs=graphs, writes=writes) if first_wf else None
        if first_graph is not None:
            contract = _continuity_contract_for(engine, first_graph, str(first_wf or ""), transport)
            errors.extend(_continuity_request_errors(engine, requested, contract))

    try:
        import drama_state as ds
        seam_requirements = ds.load_requirements(root)
    except Exception:
        seam_requirements = {}
    if seam_requirements:
        rr_name = _rr_relative_path(project) or "reference-resolution.json"
        rr_target = (root / rr_name).resolve()
        rr_doc = None
        for k, v in (writes or {}).items():
            if Path(k).resolve() == rr_target:
                try:
                    rr_doc = json.loads(v) if isinstance(v, (str, bytes)) else v
                except (ValueError, TypeError):
                    rr_doc = None
                break
        if rr_doc is None:
            rr_doc = _read_json_if(rr_target) or {}
        by_id = {str(sc.get("id")): sc for sc in scenes_list}
        for sid, requirement in seam_requirements.items():
            sc = by_id.get(str(sid))
            if sc is None or not isinstance(requirement, dict):
                continue
            seg = (rr_doc.get("segments") or {}).get(str(sid)) or {}
            try:
                evidence = ds.seam_evidence(requirement, sc, seg.get("references") or [],
                                            seg.get("frame_conditions") or [], engine, compiled=True)
                errors.extend(f"{sid}: 编译后连续性接线问题：{p}（请检查参考图/pins/锚点帧是否已写入工程与参考清单）"
                              for p in (evidence.get("problems") or []))
            except Exception as exc:
                errors.append(f"{sid}: 连续性绑定无法核验：{exc}")
    errors.extend(ab.format_aggregated(audio_diags))
    return list(dict.fromkeys(errors))


def check_compiled(root, project, graphs, writes):
    """Re-check real compiled graph bindings before any write; never requires decision JSONs."""
    return _graph_technical_errors(root, project, graphs=graphs, writes=writes)


# --- 执行回执生成与技术新鲜度核验 ----------------------------------------------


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
    """Shared builder/Runner scripts come from Skillpack; receipt never gates on policy hashes."""
    return []


def _write_text_map(writes):
    out = {}
    for k, v in (writes or {}).items():
        if isinstance(v, str):
            text = v
        elif isinstance(v, bytes):
            text = v.decode("utf-8")
        elif isinstance(v, dict):
            text = json.dumps(v, ensure_ascii=False, indent=2) + "\n"
        else:
            continue
        out[Path(k).resolve()] = text
    return out


def make_receipt(root, writes, graphs, copies=()):
    """Record real execution inputs only; decision/discovery JSONs are optional and never required."""
    root = Path(root).resolve()
    write_texts = _write_text_map(writes)
    paths = set()
    for name in ("project.json", "task/build-config.json", "execution-policy.json", "reference-resolution.json"):
        rel = _rel_in_root(root, name)
        if rel:
            paths.add(rel)
    for wf in (graphs or {}):
        rel = _rel_in_root(root, str(wf))
        if rel:
            paths.add(rel)
    variants = []
    for key in (writes or {}):
        p = Path(key)
        rp = p.resolve() if p.is_absolute() else (root / p).resolve()
        if rp.parent == root and rp.name.startswith("project") and rp.name != "project.manifest.json" and rp.suffix == ".json":
            rel = _rel_in_root(root, rp.relative_to(root).as_posix())
            if rel:
                variants.append(rp)
                paths.add(rel)
    rr_key = (root / "reference-resolution.json").resolve()
    rr_doc = None
    if rr_key in write_texts:
        try:
            rr_doc = json.loads(write_texts[rr_key])
        except ValueError:
            rr_doc = None
    if rr_doc is None:
        rr_doc = _read_json_if(rr_key)

    for folder in ("prompts", "task/prompts"):
        pdir = root / folder
        if pdir.is_dir():
            for p in pdir.rglob("*.md"):
                if p.name.lower() == "prompts-master.md":
                    continue
                rel = _rel_in_root(root, p.relative_to(root).as_posix())
                if rel:
                    paths.add(rel)
    for abs_p in write_texts:
        if abs_p.is_relative_to(root) and abs_p.suffix == ".md":
            rel_p = abs_p.relative_to(root)
            if rel_p.parts and rel_p.parts[0] in ("prompts", "task"):
                rel = _rel_in_root(root, rel_p.as_posix())
                if rel:
                    paths.add(rel)

    project_docs = []
    for vp in set(variants + [root / "project.json"]):
        vd = json.loads(write_texts[vp]) if vp in write_texts else _read_json_if(vp)
        if isinstance(vd, dict):
            project_docs.append(vd)
    for doc in project_docs:
        workflows = [doc.get("video_workflow")] + [sc.get("video_workflow") for sc in doc.get("scenes") or [] if isinstance(sc, dict)]
        if doc.get("image_workflow") and (doc.get("assets") or True):
            workflows.append(doc.get("image_workflow"))
        for wf in workflows:
            rel = _rel_in_root(root, wf)
            if rel:
                paths.add(rel)
        rr_rel = _rel_in_root(root, _rr_relative_path(doc)) if _rr_relative_path(doc) else None
        if rr_rel:
            paths.add(rr_rel)
        for key in ("prompt_file",):
            rel = _rel_in_root(root, doc.get(key))
            if rel:
                paths.add(rel)
        for sc in doc.get("scenes") or []:
            if isinstance(sc, dict):
                rel = _rel_in_root(root, sc.get("prompt_file"))
                if rel:
                    paths.add(rel)
        for path in _static_inputs(doc, root, rr_doc):
            if path.is_relative_to(root):
                rel = _rel_in_root(root, path.relative_to(root).as_posix())
                if rel:
                    paths.add(rel)

    copy_sources = {Path(dst).resolve(): Path(src).resolve() for src, dst in copies}
    hashes = {}
    for name in sorted(paths):
        p = (root / name).resolve()
        if not p.is_relative_to(root):
            continue
        if p in write_texts:
            value = hashlib.sha256(write_texts[p].encode("utf-8")).hexdigest()
        else:
            src = copy_sources.get(p, p)
            value = file_hash(src) if Path(src).is_file() else None
        if value:
            hashes[name] = value
    return {"schema": "capability-execution-receipt/v1", "files": hashes, "policy_sha256": _policy_hash()}


def verify_receipt(root, config="project.json"):
    """Verify real execution input freshness and graph-level technical integrity only.

    Does not require or hash REQUEST/RESOLUTION/DISCOVERY/DECISIONS, and does not gate
    on `_policy_hash()` (artistic review rule hash).
    """
    root = Path(root).resolve()
    doc = _read_json_if(root / RECEIPT)
    if not isinstance(doc, dict) or doc.get("schema") != "capability-execution-receipt/v1" or not isinstance(doc.get("files"), dict):
        return ["E_CAPABILITY_EXECUTION_RECEIPT: 缺少有效执行输入回执 task/capability-execution-receipt.json；请先运行 h3av build 生成编译产物与回执"]
    files = doc["files"]
    rel = _rel_in_root(root, config)
    if not rel:
        return [f"E_CAPABILITY_EXECUTION_RECEIPT: 配置路径越界或无效：{config}"]
    project = _read_json_if(root / rel)
    if not isinstance(project, dict):
        return [f"E_CAPABILITY_EXECUTION_RECEIPT: 编译配置 {rel} 不存在或不是有效 JSON；请重新运行 h3av build"]

    must_record = {rel}
    if (root / "project.json").is_file() or "project.json" in files:
        must_record.add("project.json")
    for optional_cfg in ("task/build-config.json", "execution-policy.json"):
        if (root / optional_cfg).is_file() or optional_cfg in files:
            must_record.add(optional_cfg)
    workflows = [project.get("video_workflow")] + [
        sc.get("video_workflow") for sc in project.get("scenes") or [] if isinstance(sc, dict)]
    if project.get("image_workflow"):
        workflows.append(project.get("image_workflow"))
    for wf in workflows:
        r = _rel_in_root(root, wf)
        if r:
            must_record.add(r)
    rr_rel = _rel_in_root(root, _rr_relative_path(project)) if _rr_relative_path(project) else None
    if rr_rel:
        must_record.add(rr_rel)

    rr_doc = _read_json_if(root / rr_rel) if rr_rel else None
    optional_recorded = set()
    for name in files:
        if name.startswith("prompts/") or name.startswith("task/prompts/"):
            if name.endswith(".md"):
                optional_recorded.add(name)
    for folder in ("prompts", "task/prompts"):
        pdir = root / folder
        if pdir.is_dir():
            for p in pdir.rglob("*.md"):
                if p.name.lower() == "prompts-master.md":
                    continue
                r = _rel_in_root(root, p.relative_to(root).as_posix())
                if r:
                    optional_recorded.add(r)
    for pf in [project.get("prompt_file")] + [
            sc.get("prompt_file") for sc in project.get("scenes") or [] if isinstance(sc, dict)]:
        r = _rel_in_root(root, pf)
        if r and (r in files or (root / r).is_file()):
            optional_recorded.add(r)
    for p in _static_inputs(project, root, rr_doc):
        if p.is_relative_to(root) and p.is_file():
            r = _rel_in_root(root, p.relative_to(root).as_posix())
            if r:
                optional_recorded.add(r)

    errors = []

    def check_hash(name):
        want = files.get(name)
        path = root / name
        if not want:
            errors.append(f"E_CAPABILITY_EXECUTION_RECEIPT: 回执缺少真实执行输入 {name} 的哈希记录；请重新运行 h3av build")
        elif not path.is_file():
            errors.append(f"E_CAPABILITY_EXECUTION_RECEIPT: 执行输入文件缺失：{name}；请恢复该文件或重新构建")
        elif file_hash(path) != want:
            errors.append(f"E_CAPABILITY_EXECUTION_RECEIPT: 执行输入已变更：{name}（与构建回执不一致）；请重新运行 h3av build")

    for name in sorted(must_record):
        check_hash(name)
    for name in sorted(optional_recorded - must_record):
        if name in files and (name.endswith(".md") or (root / name).is_file()):
            check_hash(name)

    errors.extend(_graph_technical_errors(root, project, cfg=_read_json_if(root / "task/build-config.json") or {}))
    return list(dict.fromkeys(errors))
