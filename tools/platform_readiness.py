"""Read-only platform evidence for DICI; not a new registry or a render guarantee."""
from __future__ import annotations

import json
import os
from pathlib import Path
import urllib.request
from urllib.parse import urlsplit

from effective_job import tela_mode_allowed


MEDIA_LOADERS = {"LoadImage", "LoadImageMask", "LoadAudio", "LoadVideo", "VHS_LoadVideo", "VHS_LoadVideoPath"}
MEDIA_FIELDS = {"image", "audio", "video", "file", "filename", "path"}
# Runtime media/output mappings and custom widgets are not exact static combos.
# Restrict COMBO failures to generation-critical static fields.
CF_STATIC_COMBOS = {"unet_name", "ckpt_name", "checkpoint", "model_name", "lora_name", "clip_name",
                    "clip_name1", "clip_name2", "vae_name", "adapter_name", "dwd_adapter",
                    "weight_dtype", "sampler_name", "scheduler"}


def requirements_for_graph(graph, engine):
    """Submission-graph dependencies, including inactive branches, not visual reachability."""
    if engine == "tela":
        nodes = [n for n in graph.values() if n.get("class_type") in ("TelaVideo", "TelaImage")]
        if len(nodes) != 1:
            return {"engine": engine, "error": "expected one TelaVideo/TelaImage node"}
        ins = nodes[0].get("inputs") or {}
        return {"engine": engine, "checkpoint": ins.get("checkpoint"), "quant": ins.get("quant"),
                "dwd_adapter": ins.get("dwd_adapter"), "lora": ins.get("lora") or [],
                "sampler": ins.get("sampler"), "steps": ins.get("steps"),
                "cfg": ins.get("cfg"), "shift": ins.get("shift"),
                "knots": ins.get("knots"), "spark": ins.get("spark")}
    if engine != "comfyui":
        raise ValueError(f"unknown engine {engine}")
    nodes = []
    for nid, n in sorted(graph.items()):
        kind = n.get("class_type")
        inputs = {k: v for k, v in (n.get("inputs") or {}).items()
                  if isinstance(v, (str, bool, int, float)) and k in CF_STATIC_COMBOS and
                  not (kind in MEDIA_LOADERS and k in MEDIA_FIELDS)}
        # Do not expose prompt text or file output paths in a platform report.
        for k in ("prompt", "text", "prompt_neg", "filename_prefix"):
            inputs.pop(k, None)
        nodes.append({"node": nid, "class_type": kind, "inputs": inputs})
    return {"engine": engine, "nodes": nodes}


def result(blockers, unknowns, **extra):
    return {"state": "blocked" if blockers else "unknown" if unknowns else "preflight_pass",
            "blockers": blockers, "unknowns": unknowns, **extra}


def combo_options(spec):
    if not isinstance(spec, list) or not spec:
        return None
    if isinstance(spec[0], list):
        return spec[0]
    if spec[0] == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict):
        options = spec[1].get("options")
        return options if isinstance(options, list) else None
    return None


def assess_cf(req, facts):
    from setup_comfyui import PLUGINS, plugin_for_node
    blocks, unknown, hints = [], [], []
    info = facts.get("object_info")
    if not isinstance(info, dict) or not info:
        return result([], ["CF_OBJECT_INFO_UNAVAILABLE"])
    if not facts.get("devices"):
        unknown.append("CF_DEVICE_INFORMATION_UNAVAILABLE")
    for row in req.get("nodes") or []:
        kind, nid = row["class_type"], row["node"]
        if kind not in info:
            blocks.append(f"CF_NODE_NOT_EXPOSED:{nid}:{kind}")
            plugin = plugin_for_node(kind)
            hint = {"node": nid, "class_type": kind}
            if plugin:
                hint.update(plugin=plugin, url=PLUGINS[plugin], target="custom_nodes/" + plugin,
                            action="检查安装目录、插件依赖和启动日志，重启后复核 /object_info")
            else:
                hint["action"] = "检查 ComfyUI 版本、节点原始来源和启动日志，未匹配到已登记插件"
            hints.append(hint)
            continue
        meta = info[kind]
        if not isinstance(meta, dict) or not isinstance(meta.get("input"), dict):
            unknown.append(f"CF_INPUT_SCHEMA_UNKNOWN:{nid}:{kind}")
            continue
        groups = meta["input"]
        fields = {**(groups.get("required") or {}), **(groups.get("optional") or {})}
        for field, value in row["inputs"].items():
            spec = fields.get(field)
            options = combo_options(spec)
            if spec is None or (isinstance(spec, list) and spec and spec[0] == "COMBO" and options is None):
                unknown.append(f"CF_INPUT_OPTIONS_UNKNOWN:{nid}:{kind}.{field}")
            if options is not None and value not in options:
                blocks.append(f"CF_COMBO_VALUE_UNAVAILABLE:{nid}:{kind}.{field}={value!r}")
    return result(blocks, unknown, **({"node_hints": hints} if hints else {}))


def assess_tela(req, facts):
    blocks, unknown = [], []
    if req.get("error"):
        blocks.append(str(req["error"]))
    if not facts.get("observed"):
        return result(blocks, ["TELA_DOCTOR_UNAVAILABLE"])
    runtime = facts.get("runtime") or {}
    if not runtime.get("version"):
        unknown.append("TELA_VERSION_UNVERIFIED")
    elif not runtime.get("ready"):
        blocks.append("TELA_VERSION_BELOW_PACKAGE_MINIMUM")
    gpu = facts.get("gpu_state")
    if gpu == "untested":
        unknown.append("TELA_GPU_UNTESTED_BY_PACKAGE")
    elif gpu in ("unsupported", "unavailable"):
        blocks.append("TELA_GPU_UNSUPPORTED_BY_PACKAGE")
    elif gpu != "supported":
        unknown.append("TELA_GPU_UNKNOWN")
    for name in ("ffmpeg", "ffprobe"):
        if not (facts.get("media") or {}).get(name):
            blocks.append(f"TELA_MEDIA_TOOL_MISSING:{name}")
    files = facts.get("files")
    checkpoint = req.get("checkpoint")
    if not checkpoint:
        blocks.append("TELA_CHECKPOINT_UNDECLARED")
    needed = [("diffusion_models", checkpoint)] if checkpoint else []
    import tela_env as env
    base = facts.get("base_stack") or []
    if env.fp16_video_decoder(req.get("quant")):
        import engine_capability as ec
        version = ec.parse_version(str(runtime.get("version") or ""))
        if version is None:
            unknown.append("TELA_FP16_DECODER_VERSION_UNKNOWN")
        elif version < (0, 5, 22):
            blocks.append("TELA_FP16_DECODER_REQUIRES_0.5.22")
        try:
            base = env.video_decoder_stack(base, facts.get("optional") or [], [req["quant"]])
        except env.ProbeError:
            unknown.append("TELA_FP16_DECODER_PROFILE_UNKNOWN")
    for row in base:
        if row.get("file") and row.get("dir"):
            needed.append((row["dir"], row["file"]))
    specs = req.get("lora") or []
    for spec in (specs if isinstance(specs, list) else [specs]):
        if not isinstance(spec, str):
            unknown.append("TELA_LORA_FORMAT_UNKNOWN")
            continue
        name = spec.rsplit(":", 2)[0] if spec.count(":") >= 2 else spec
        if name and name.lower() != "none":
            needed.append(("loras", name))
            mode = spec.rsplit(":", 2)[-1] if spec.count(":") >= 2 else None
            if not tela_mode_allowed(checkpoint, req.get("quant"), mode):
                blocks.append(f"TELA_LORA_MODE_INCOMPATIBLE:{name}:{mode}")
    if files is None:
        unknown.append("TELA_MODEL_ROOTS_UNVERIFIED")
    else:
        for folder, name in sorted(set(needed)):
            if name not in files.get(folder, []):
                blocks.append(f"TELA_WEIGHT_MISSING:{folder}/{name}")
        adapter = req.get("dwd_adapter")
        if adapter and adapter not in facts.get("adapters", []):
            blocks.append(f"TELA_DWD_ADAPTER_MISSING:{adapter}")
    row = (facts.get("weight_catalog") or {}).get(checkpoint) or {}
    quant = str(req.get("quant") or "")
    formats = (facts.get("quant_formats") or {}).get(quant, [])
    if checkpoint:
        if not row.get("format") or not formats:
            unknown.append("TELA_CHECKPOINT_QUANT_PAIR_UNVERIFIED")
        elif row["format"] not in formats:
            blocks.append(f"TELA_CHECKPOINT_QUANT_MISMATCH:{checkpoint}:{quant}")
    cc = (facts.get("gpu") or {}).get("cc")
    required_cc = row.get("requires_cc") or []
    # NVFP4 requires Blackwell even when the file is absent from the registration table.
    if not required_cc and "nvfp4" in (str(checkpoint) + " " + quant).lower():
        required_cc = [120, 121]
    if required_cc and cc is None:
        unknown.append("TELA_WEIGHT_GPU_REQUIREMENT_UNVERIFIED")
    elif required_cc and cc not in required_cc:
        blocks.append(f"TELA_WEIGHT_GPU_INCOMPATIBLE:{checkpoint}:sm_{cc}")
    if not (facts.get("gpu") or {}).get("vram_total_mb"):
        unknown.append("TELA_VRAM_UNKNOWN")
    if facts.get("server_identity_unverified"):
        unknown.append("TELA_SERVE_IDENTITY_UNVERIFIED")
    return result(blocks, unknown)


def _get_json(base, path, timeout=15):
    request = urllib.request.Request(base.rstrip("/") + path, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def probe_cf(base, getter=_get_json):
    """Only GET on the selected endpoint; never queue work or scan for another server."""
    out = {"endpoint": base, "errors": []}
    for route in ("/object_info", "/system_stats"):
        try:
            doc = getter(base, route)
            if not isinstance(doc, dict):
                raise ValueError("expected a JSON object")
            if route == "/object_info":
                out["object_info"] = doc
            else:
                out["devices"] = doc.get("devices") or []
                out["system"] = {k: (doc.get("system") or {}).get(k) for k in
                                 ("os", "comfyui_version", "pytorch_version", "ram_total")}
        except Exception as exc:
            out["errors"].append(f"{route}: {type(exc).__name__}")
    return out


def probe_tela(policy, quant_values):
    import engine_capability as ec
    import tela_env as env
    if os.environ.get("H3AV_DISABLE_TELA_PROBE"):
        return {"observed": False, "errors": ["TELA_PROBE_DISABLED"]}
    runtime = ec.probe_runtime(policy.get("tela_bin"))
    out = {"runtime": runtime, "observed": False, "errors": []}
    if not runtime.get("installed") or not runtime.get("path"):
        out["errors"].append(runtime.get("reason") or "TELA_EXECUTABLE_UNAVAILABLE")
        return out
    try:
        doctor = env.run_doctor(runtime["path"], policy.get("tela_models") or os.environ.get("TELA_MODELS"))
        profiles = env.read_json(env.PROFILES, "Tela profiles")
        gpu = doctor.get("gpu") or {}
        roots = [r for r in env.model_roots(doctor.get("models") or {}) if r.is_dir()]
        files = env.files_by_dir(roots) if roots else None
        adapters = set((files or {}).get("loras", []))
        for root in roots:
            adapters.update(p.name for p in root.iterdir() if p.is_file())
        out.update(observed=True, gpu=gpu, gpu_state=env.gpu_support_state(gpu),
                   media=doctor.get("media") or {}, files={k: sorted(v) for k, v in files.items()} if files is not None else None,
                   adapters=sorted(adapters), base_stack=profiles.get("base_stack") or [],
                   optional=profiles.get("optional") or [],
                   weight_catalog={name: {**row, "format": env.normalize_format(row.get("format")) if row.get("format") else None}
                                   for name, row in env.load_inventory(profiles).items()},
                   quant_formats={q: sorted(env.quant_formats(profiles, q)) for q in quant_values if q},
                   preferred_format_by_tier=(profiles.get("resolver") or {}).get("format_by_vram_tier") or {},
                   vram_guidance=env.recommend_vram(profiles, gpu.get("vram_total_mb")))
    except Exception as exc:
        out["errors"].append(f"TELA_PROBE_FAILED:{type(exc).__name__}")
    return out


def profile_requirements(profile):
    adapter = profile.get("adapter") or {}
    loras = [f"{l['file']}:{l.get('strength', 1)}:{l.get('mode', 'fold')}" for l in profile.get("loras") or []
             if l.get("file") and l.get("enabled", True)]
    return {"engine": "tela", "checkpoint": profile.get("checkpoint"), "quant": profile.get("quant"),
            "lora": loras, "dwd_adapter": adapter.get("file") if adapter.get("type") == "dwd_adapter" else None,
            **{k: v for k, v in (profile.get("sampler") or {}).items()
               if k in ("sampler", "steps", "cfg", "shift", "knots", "spark")}}


def report(inventory, facts):
    engine = inventory["engine"]
    assess = assess_cf if engine == "comfyui" else assess_tela
    jobs = {}
    for jid, job in inventory["jobs"].items():
        selected = assess(job["runtime_requirements"], facts)
        static_errors = job.get("model_binding_errors") or []
        if static_errors:
            selected.update(result(selected["blockers"] + static_errors, selected["unknowns"]))
        jobs[jid] = {"workflow": job["workflow"], "selected": selected,
                     "requirements": job["runtime_requirements"]}
    alternatives = {name: assess(wf["runtime_requirements"], facts) for name, wf in inventory["workflows"].items()}
    profiles = {}
    for p in inventory.get("models") or []:
        # CF requires graph binding: Tela file/quant definitions are not CF mappings.
        observed = assess_tela(profile_requirements(p), facts) if engine == "tela" else result([], ["CF_PROFILE_REQUIRES_MATCHING_API_GRAPH"])
        static = p.get("rejections") or []
        blocks = observed["blockers"] + [i["code"] for i in static if i.get("code") not in ("E_MODEL_UNVERIFIED", "E_MODEL_ENGINE_UNKNOWN")]
        unknown = observed["unknowns"] + [i["code"] for i in static if i.get("code") in ("E_MODEL_UNVERIFIED", "E_MODEL_ENGINE_UNKNOWN")]
        joint = result(blocks, unknown)
        # Separate an executable environment from the package's trial-only evidence.
        trial = bool(static) and all(i.get("code") == "E_MODEL_UNVERIFIED" for i in static)
        selection = ("blocked" if blocks else
                     "trial_confirmation_required" if trial and observed["state"] == "preflight_pass" else
                     "eligible_for_director_selection" if joint["state"] == "preflight_pass" else "unknown")
        vram_tier = (facts.get("vram_guidance") or {}).get("tier")
        preferred = (facts.get("preferred_format_by_tier") or {}).get(vram_tier)
        weight = (facts.get("weight_catalog") or {}).get(p.get("checkpoint")) or {}
        profiles[p["id"]] = {"mode": p.get("mode"), "platform": observed, "joint_status": joint,
                             "static_rejections": static, "selection": selection,
                             "hardware_tier_preference": bool(preferred and weight.get("format") == preferred),
                             "constraints": p.get("constraints") or {}}
    for jid, job in inventory["jobs"].items():
        choices = {}
        for pid, row in profiles.items():
            same_route = row["mode"] == job.get("route_mode")
            selection = row["selection"]
            entry = {"state": row["joint_status"]["state"], "route_matches_current": same_route,
                     "selection": selection if same_route or selection == "blocked" else "route_change_requires_new_resolution",
                     "hardware_tier_preference": row["hardware_tier_preference"],
                     "job_fit": "not_resolved_for_alternative; check actual hard conditions and authorization",
                     "blockers": row["joint_status"]["blockers"], "unknowns": row["joint_status"]["unknowns"]}
            if same_route and selection in ("eligible_for_director_selection", "trial_confirmation_required"):
                entry["model_plan_selection"] = {"profile_id": pid}
                entry["requires_trial_confirmation"] = selection == "trial_confirmation_required"
            choices[pid] = entry
        jobs[jid]["model_candidate_review"] = choices
    public = {k: v for k, v in facts.items() if k in ("endpoint", "errors", "devices", "system", "runtime", "gpu", "gpu_state", "vram_guidance")}
    return {"schema": "capability-platform-report/v1", "engine": engine, "platform": public, "jobs": jobs,
            "workflow_candidates": alternatives, "model_candidates": profiles,
            "limits": ["preflight_pass is not a GPU render or performance guarantee", "candidates are not interchangeable without binding and resolution",
                       "CF checks submitted graph classes and critical static model/sampling combos, not every custom validation rule", "free VRAM is transient; no automatic precision or engine change"]}


def inspect_project(root, inventory, base_url=None):
    root = Path(root)
    cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8-sig"))
    path = root / "execution-policy.json"
    policy = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    policy.update(cfg.get("execution_policy") or {})
    if inventory["engine"] == "comfyui":
        base = base_url or os.environ.get("COMFYUI_BASE_URL") or cfg.get("server") or policy.get("base_url") or "http://127.0.0.1:8188"
        facts = probe_cf(base)
    else:
        if base_url:
            raise ValueError("--base-url is CF-only; Tela evidence uses the local executable/doctor")
        transport = str(policy.get("tela_transport") or "cli").lower()
        endpoint = os.environ.get("TELA_BASE_URL") or cfg.get("tela_server") or policy.get("tela_base_url") or cfg.get("server") or policy.get("base_url")
        if transport == "server" and endpoint and urlsplit(endpoint).hostname not in ("localhost", "127.0.0.1", "::1"):
            return report(inventory, {"observed": False, "endpoint": endpoint, "errors": ["TELA_REMOTE_SERVER_LOCAL_DOCTOR_NOT_EVIDENCE"]})
        quants = {j["runtime_requirements"].get("quant") for j in inventory["jobs"].values()}
        quants.update(w["runtime_requirements"].get("quant") for w in inventory["workflows"].values())
        quants.update(p.get("quant") for p in inventory.get("models") or [])
        facts = probe_tela(policy, quants)
        if transport == "server":
            facts["server_identity_unverified"] = True
            facts["endpoint"] = endpoint or "http://127.0.0.1:8791"
    return report(inventory, facts)
