"""Deterministic Job compilation helpers. No creative selection or engine fallback."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path


class EffectiveJobError(ValueError):
    pass


def merge_profile_parameters(cfg, resolution):
    """Fill the real ledger layers from a Tela profile; retain explicit overrides.

    Shared catalog sampler values are Tela parameters. CF must use the actual API
    graph and explicit mappings, never translate Tela sampler names or quant strings.
    """
    if resolution.get("engine") != "tela":
        return
    ledger = cfg.setdefault("parameters", {})
    if not isinstance(ledger, dict):
        raise EffectiveJobError("parameters must be an object")
    if "defaults" in ledger:
        raise EffectiveJobError("obsolete parameters.defaults: migrate to parameters.project")
    ledger.setdefault("schema_version", "parameter-ledger/v1")

    def fill(layer, profile):
        if not isinstance(layer, dict):
            raise EffectiveJobError("parameter layer must be an object")
        model = dict(profile.get("model") or {})
        # A standard model is not a DWD model; never inherit a previous adapter.
        model.setdefault("dwd_adapter", "")
        for section, incoming in (("model", model), ("sampler", profile.get("sampler") or {})):
            if not incoming:
                continue
            target = layer.setdefault(section, {})
            if not isinstance(target, dict):
                raise EffectiveJobError(f"{section} layer must be an object")
            for key, value in incoming.items():
                alias = "name" if section == "sampler" and key == "sampler" else key
                if value is not None and f"{section}.{alias}" not in layer and alias not in target:
                    target.setdefault(key, deepcopy(value))
        if isinstance(profile.get("loras"), list):
            layer.setdefault("loras", deepcopy(profile["loras"]))

    fill(ledger.setdefault("project", {}), resolution.get("project_default") or {})
    jobs = ledger.setdefault("jobs", {})
    if not isinstance(jobs, dict):
        raise EffectiveJobError("parameters.jobs must be an object")
    for jid, profile in (resolution.get("jobs") or {}).items():
        fill(jobs.setdefault(jid, {}), profile)


def tela_mode_allowed(checkpoint, quant, mode):
    """Follow the upstream INT8/BF16 vs low-bit distinction, not VAE quantization."""
    name = str(checkpoint or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
    dit = " ".join(part.split("=", 1)[1].strip().lower() for part in str(quant or "").split(",")
                   if "=" in part and part.split("=", 1)[0].strip().lower() == "dit")
    marker = name + " " + dit
    low = any(t in marker for t in ("nvfp4", "int4", "fp4", "w4a", "w6a", "w4a16", "awq", "gptq"))
    if low:
        return mode in ("branch", "ref")
    if any(t in marker for t in ("int8", "bf16", "fp8")):
        # FP8 is not established by this rule as fold-capable.
        return mode in (("branch", "ref") if "fp8" in marker else ("fold", "branch", "ref"))
    return mode is None or mode in ("fold", "branch", "ref")


def apply_patch(graph, patch):
    """Same sorted node/field patch semantics as the Runner, on a private copy."""
    actual = deepcopy(graph)
    for pid, row in sorted(patch.items()):
        mapping = row["mapping"]
        node, field = str(mapping["node"]), mapping["field"]
        inputs = (actual.get(node) or {}).get("inputs")
        if not isinstance(inputs, dict) or field not in inputs:
            raise EffectiveJobError(f"{pid}: missing actual input {node}.{field}")
        inputs[field] = deepcopy(row["value"])
    return actual


def compile_job(ledger_module, ledger, engine, jid, graph, *, strict=False):
    """Resolve against this Job's graph, never a graph belonging to another Job."""
    if not isinstance(graph, dict) or not graph:
        raise EffectiveJobError(f"{jid}: missing Job workflow graph")
    resolved = ledger_module.resolve(ledger, engine, job_id=jid, graph=graph)
    issues = ledger_module.verify(resolved, graph, engine)
    errors = [f"{i['code']}: {i['message']}" for i in issues if i["level"] == "error"]
    patch, owners = {}, {}
    for pid, row in sorted((resolved.get("params") or {}).items()):
        mapping = row.get("mapping")
        source = row.get("source")
        if not mapping:
            semantic = pid.startswith(("model.", "sampler.", "sigma.", "lora."))
            tela_lora = engine == "tela" and pid.startswith("lora.") and "lora.list" in resolved["params"]
            if strict and semantic and source != "engine_default" and not tela_lora:
                errors.append(f"PARAM_UNBOUND_EXECUTION_VALUE: {pid}")
            continue
        key = (str(mapping.get("node")), mapping.get("field"))
        entry = {"value": deepcopy(row.get("value")), "mapping": deepcopy(mapping), "source": source}
        if key in owners:
            previous = owners[key]
            old = patch[previous]
            if old["value"] != entry["value"]:
                if old["source"] == "engine_default" and source != "engine_default":
                    del patch[previous]
                elif source == "engine_default" and old["source"] != "engine_default":
                    continue
                else:
                    errors.append(f"PARAM_MAPPING_CONFLICT: {previous} and {pid} target {key}")
                    continue
            else:
                if old["source"] != "engine_default" or source == "engine_default":
                    continue
                del patch[previous]
        owners[key] = pid
        patch[pid] = entry
    if errors:
        raise EffectiveJobError(f"{jid}: " + "; ".join(errors))
    actual = apply_patch(graph, patch)
    return {"resolved": resolved, "issues": issues, "parameters": patch, "graph": actual}


def effective_fingerprint(patch):
    return hashlib.sha256(json.dumps(patch, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def tela_profile_errors(profile, graph):
    """Registered model identity and DWD basis must survive compilation."""
    if not profile:
        return []
    inputs = (graph.get("1") or {}).get("inputs") or {}
    model, sampler = profile.get("model") or {}, profile.get("sampler") or {}
    errors = []
    def norm_quant(value):
        return sorted(x.strip() for x in str(value or "").split(",") if x.strip())
    for key in ("checkpoint", "quant", "dwd_adapter"):
        expected = model.get(key) if key != "dwd_adapter" else model.get(key) or ""
        if expected is None:
            continue
        actual = inputs.get(key) or ""
        same = norm_quant(actual) == norm_quant(expected) if key == "quant" else actual == expected
        if not same:
            errors.append(f"E_MODEL_PROFILE_BINDING: {key} expected {expected!r}, actual {actual!r}")
    if model.get("dwd_adapter"):
        for field in ("sampler", "steps"):
            if sampler.get(field) is not None and inputs.get(field) != sampler[field]:
                errors.append(f"E_DWD_SAMPLER_BINDING: {field} expected {sampler[field]!r}, actual {inputs.get(field)!r}")
    # An explicitly registered Pika curve is part of its model bundle. Spark
    # is separately tunable; it does not change the identity of the bundle.
    if sampler.get("knots"):
        for field in ("sampler", "steps", "cfg", "shift", "knots"):
            if sampler.get(field) is not None and inputs.get(field) != sampler[field]:
                errors.append(f"E_TELA_RECIPE_BINDING: {field} expected {sampler[field]!r}, actual {inputs.get(field)!r}")
        actual_loras = {}
        raw = inputs.get("lora") or []
        for spec in ([raw] if isinstance(raw, str) else raw):
            if isinstance(spec, str) and spec.count(":") >= 2:
                name, strength, mode = spec.rsplit(":", 2)
                try:
                    actual_loras[name] = (float(strength), mode)
                except ValueError:
                    continue
        for row in profile.get("loras") or []:
            if row.get("enabled", True) and actual_loras.get(row["file"]) != (float(row.get("strength", 1)), row.get("mode")):
                errors.append(f"E_TELA_RECIPE_LORA_BINDING: {row['file']} differs from selected recipe")
    elif model.get("dwd_adapter") and inputs.get("knots"):
        errors.append("E_DWD_SAMPLER_BINDING: explicit knots from another recipe cannot survive a DWD profile selection")
    return errors
