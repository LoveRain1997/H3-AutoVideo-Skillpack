#!/usr/bin/env python3
"""全参数账本（parameter-ledger/v1）。

规格来源：《H3 生成工程系统改造方案》§二「建立完整的参数账本」——
build-config.json 只是构建输入，不是完整参数账本；本模块补上这一层。

四层覆盖，优先级 **Run > Job > Target > 项目默认 > 引擎默认**：

    parameters.project              项目默认（全片默认 checkpoint / LoRA）
    parameters.targets.<engine>    Target 覆盖（ComfyUI / Tela 各自的模型与专属参数）
    parameters.jobs.<段 id>         Job 覆盖（S09 换另一套 LoRA、S12 换模型）
    parameters.runs.<run id>        Run 覆盖（本次试片改 Seed / CFG）
    引擎默认                        从真实工作流 / 真实模板读出的现成值

三条硬规矩：

1. **模型与 LoRA 是对象**，不是一个文件名文本框。LoRA 带 file / strength / mode /
   enabled；mode 的合法值只有 fold / branch / ref。
2. **映射必须落到真实输入**。参数要么声明 mapping（节点号 + 字段），要么由引擎
   规则给出映射（Tela 单节点模板）；构建期逐条核对节点与字段在工作流里真的存在。
   节点号不存在 → 直接报错，不猜、不放过。
3. **Tela LoRA 模式与主干量化相容**：INT8/BF16 可 fold/branch/ref；INT4/NVFP4 等低位主干限 branch/ref（见 tela-engine.md §9）。Ref2VA 的 lcm 需 LoRA；标准 FL2VA 例外。CF 由真实节点决定，不套 Tela 规则。

用法：
    python tools/parameter_ledger.py --config task/build-config.json --engine tela [--job S09]
    python tools/parameter_ledger.py --config task/build-config.json --engine tela --json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from effective_job import tela_mode_allowed

LEDGER_SCHEMA = "parameter-ledger/v1"

# 覆盖层由低到高；后者覆盖前者
LAYER_ORDER = ("engine_default", "project", "target", "job", "run")

MODEL_KEYS = ("checkpoint", "quant", "text_encoder", "video_vae", "audio_vae", "image_vae",
              "dwd_adapter")
LORA_MODES = ("fold", "branch", "ref")
# Public compatibility API retained for model_catalog.is_prequant. Classification
# alone is NOT a LoRA compatibility rule; use tela_mode_allowed for that.
PREQUANT_TOKENS = ("int4", "int8", "nvfp4", "fp8", "fp4", "w4a16", "w6a8", "awq", "gptq")


TELA_NODE = "1"
TELA_SLOT = {
    "model.checkpoint": "checkpoint",
    "model.quant": "quant",
    "model.dwd_adapter": "dwd_adapter",
    "sampler.spark": "spark",
    "sampler.name": "sampler",
    "sampler.steps": "steps",
    "sampler.cfg": "cfg",
    "sampler.shift": "shift",
    "sampler.knots": "knots",
    "audio.mode": "audio",
    "video.crf": "crf",
    "video.pix_fmt": "pix_fmt",
    "video.frames": "frames",
    "video.width": "width",
    "video.height": "height",
}


# ---------------------------------------------------------------- 图读写


def _node_container(graph: dict):
    """返回 (取节点, 写节点) 两个函数，兼容 API 图与 Tela 单节点模板。"""
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if isinstance(nodes, dict):
        def get(node):
            n = nodes.get(str(node))
            return n if isinstance(n, dict) else None

        def put(node, inputs):
            n = get(node)
            if n is not None:
                n["inputs"] = inputs
        return get, put
    if isinstance(graph, dict):
        def get(node):
            n = graph.get(str(node))
            return n if isinstance(n, dict) else None

        def put(node, inputs):
            n = get(node)
            if n is not None:
                n["inputs"] = inputs
        return get, put
    return (lambda node: None), (lambda node, inputs: None)


def node_inputs(graph: dict, node) -> dict | None:
    get, _ = _node_container(graph)
    n = get(node)
    if not isinstance(n, dict):
        return None
    ins = n.get("inputs")
    return ins if isinstance(ins, dict) else None


def set_node_input(graph: dict, node, field: str, value) -> bool:
    get, put = _node_container(graph)
    n = get(node)
    if not isinstance(n, dict):
        return False
    ins = n.get("inputs")
    if not isinstance(ins, dict):
        ins = {}
        n["inputs"] = ins
    ins[field] = value
    put(node, ins)
    return True


# ---------------------------------------------------------------- 展开与合并


def _lora_stem(file: str) -> str:
    stem = Path(str(file)).stem
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", stem)


def expand_layer(layer: dict, source: str) -> dict:
    """把一层声明展开成 {param_id: {value, mapping, note, source}}。"""
    out: dict[str, dict] = {}
    if not isinstance(layer, dict):
        return out
    def put(pid, entry):
        if pid in out and out[pid] != entry:
            raise ValueError(f"{source}: conflicting aliases for {pid}")
        out[pid] = entry
    for key, raw in layer.items():
        if key == "model" and isinstance(raw, dict):
            for mk, mv in raw.items():
                if mk not in MODEL_KEYS:
                    continue
                val, mapping, note = _value_and_meta(mv)
                put(f"model.{mk}", {"value": val, "mapping": mapping, "note": note, "source": source})
            continue
        if key == "sampler" and isinstance(raw, dict):
            # model-plan 的解析结果把 sampler 写成嵌套对象；账本的参数 ID 是
            # sampler.name / sampler.steps / sampler.cfg / sampler.shift。
            # 不展开就会把整个 sampler 当成一个无映射对象，Job 采样参数静默失效。
            for sk, sv in raw.items():
                if sk not in ("sampler", "name", "steps", "cfg", "shift", "knots", "spark"):
                    continue
                val, mapping, note = _value_and_meta(sv)
                pid = "sampler.name" if sk in ("sampler", "name") else f"sampler.{sk}"
                put(pid, {"value": val, "mapping": mapping, "note": note, "source": source})
            continue
        if key == "loras" and isinstance(raw, list):
            continue                      # LoRA 单独合并（按文件 stem 逐个字段）
        val, mapping, note = _value_and_meta(raw)
        put(str(key), {"value": val, "mapping": mapping, "note": note, "source": source})
    return out


def _value_and_meta(raw):
    if isinstance(raw, dict) and "value" in raw:
        mapping = raw.get("mapping") if isinstance(raw.get("mapping"), dict) else None
        return raw.get("value"), mapping, raw.get("note")
    return raw, None, None


def _parse_lora_spec(spec) -> dict:
    """file:strength:mode（Tela 的 lora 槽格式）→ LoRA 对象。"""
    parts = str(spec or "").split(":")
    out = {"file": parts[0].strip(), "strength": None, "mode": None}
    if len(parts) > 1 and parts[1] != "":
        try:
            out["strength"] = float(parts[1])
        except ValueError:
            out["strength"] = None
    if len(parts) > 2 and parts[2]:
        out["mode"] = parts[2].strip()
    return out


def _merge_loras(layers: list[tuple[str, dict]], base_specs=None) -> list[dict]:
    """按文件 stem 逐字段合并 LoRA。

    合并规则（一条都不含糊）：
    - 引擎默认（模板 lora 槽）里的预置 LoRA 是基础集合；
    - 某一层写了 `loras` 列表 → **该层替换**它下面的集合（同 stem 的字段仍按层合并）；
    - 显式空列表 = 清空（连预置一起清）；
    - 没有任何层写 `loras` → 预置原样保留（加一个 parameters 段不会把预置 LoRA 抹掉）；
    - `enabled: false` → 这个 LoRA 不下发到引擎。
    """
    merged: dict[str, dict] = {}
    order: list[str] = []
    cleared = False
    declared = False
    base: dict[str, dict] = {}
    base_order: list[str] = []
    for spec in base_specs or []:
        item = _parse_lora_spec(spec)
        if not item["file"]:
            continue
        stem = _lora_stem(item["file"])
        base[stem] = {"file": item["file"], "strength": item["strength"],
                      "mode": item["mode"], "enabled": True, "note": None,
                      "source": "engine_default"}
        base_order.append(stem)
    for source, layer in layers:
        if not isinstance(layer, dict) or "loras" not in layer:
            continue
        raw = layer.get("loras")
        if raw is None or (isinstance(raw, list) and not raw):
            merged, order, cleared, declared = {}, [], True, True
            continue
        if not isinstance(raw, list):
            continue
        cleared = False
        declared = True
        # 该层替换下面的集合；同 stem 的字段沿用下层（没写就继承预置的值）
        prev = dict(base)
        prev.update(merged)
        merged, order = {}, []
        for item in raw:
            if not isinstance(item, dict) or not item.get("file"):
                continue
            stem = _lora_stem(item["file"])
            old = prev.get(stem) or {}
            if stem not in merged:
                merged[stem] = {"file": item.get("file"), "strength": None,
                                "mode": None, "enabled": True, "note": None}
                order.append(stem)
            cur = merged[stem]
            for k in ("file", "strength", "mode", "enabled", "note"):
                if k in item:
                    cur[k] = item[k]
                elif old.get(k) is not None:
                    cur[k] = old.get(k)
            cur.setdefault("enabled", True)
            cur["source"] = source
    if cleared:
        return []
    if declared:
        return [merged[s] for s in order]
    # 没有任何层声明 LoRA → 引擎默认的预置原样保留
    return [base[s] for s in base_order]


# ---------------------------------------------------------------- 引擎默认


def engine_defaults(engine: str, graph: dict | None,
                    definitions: dict | None = None) -> dict:
    """从真实工作流 / 模板读出引擎默认参数（读不到就不给，不猜）。"""
    out: dict[str, dict] = {}
    graph = graph if isinstance(graph, dict) else {}
    definitions = definitions if isinstance(definitions, dict) else {}
    if engine == "tela":
        ins = node_inputs(graph, TELA_NODE) or {}
        for pid, slot in TELA_SLOT.items():
            if slot in ins:
                out[pid] = {"value": ins[slot], "mapping": {"node": TELA_NODE, "field": slot},
                            "note": None, "source": "engine_default"}
        if "lora" in ins:
            out["lora.list"] = {"value": list(ins.get("lora") or []),
                                "mapping": {"node": TELA_NODE, "field": "lora"},
                                "note": None, "source": "engine_default"}
        return out
    # ComfyUI：默认值的唯一可信来源是 definitions 里声明的映射指向的真实输入
    for pid, dfn in definitions.items():
        mapping = dfn.get("mapping") if isinstance(dfn, dict) else None
        if not isinstance(mapping, dict):
            continue
        if (dfn.get("engine") or "") not in ("", engine):
            continue          # 这个参数是别的引擎的参数（节点号不通用）
        node, field = mapping.get("node"), mapping.get("field")
        if node is None or not field:
            continue
        ins = node_inputs(graph, node)
        if ins is not None and field in ins:
            out[pid] = {"value": ins[field], "mapping": {"node": str(node), "field": field},
                        "note": None, "source": "engine_default"}
    return out


# ---------------------------------------------------------------- 解析


def resolve(ledger: dict, engine: str, *, job_id: str | None = None,
            run_id: str | None = None, graph: dict | None = None,
            definitions: dict | None = None) -> dict:
    """按优先级解析出这次实际生效的参数。"""
    ledger = ledger if isinstance(ledger, dict) else {}
    definitions = definitions if isinstance(definitions, dict) else ledger.get("definitions") or {}
    layers: list[tuple[str, dict]] = []

    targets = ledger.get("targets") if isinstance(ledger.get("targets"), dict) else {}
    jobs = ledger.get("jobs") if isinstance(ledger.get("jobs"), dict) else {}
    runs = ledger.get("runs") if isinstance(ledger.get("runs"), dict) else {}

    if isinstance(ledger.get("project"), dict):
        layers.append(("project", ledger["project"]))
    tgt = targets.get(engine)
    if isinstance(tgt, dict):
        layers.append(("target", tgt))
    if job_id and isinstance(jobs.get(job_id), dict):
        layers.append(("job", jobs[job_id]))
    if run_id and isinstance(runs.get(run_id), dict):
        layers.append(("run", runs[run_id]))

    params: dict[str, dict] = {}
    defaults = engine_defaults(engine, graph, definitions)
    for pid, entry in defaults.items():
        params[pid] = dict(entry)
    for source, layer in layers:
        for pid, entry in expand_layer(layer, source).items():
            params[pid] = entry

    # model.* 已按统一层级展开；不能二次用嵌套对象覆盖平铺参数或抹掉 mapping。
    model = {mk: params[f"model.{mk}"]["value"] for mk in MODEL_KEYS if f"model.{mk}" in params}

    base_specs = list((defaults.get("lora.list") or {}).get("value") or [])
    loras = _merge_loras(layers, base_specs)
    # 层里显式写的 lora.<stem>.<字段> → 覆盖合并后的 LoRA 对象，
    # 否则引擎槽（lora.list）仍用旧值，界面改了等于没改。
    for lora in loras:
        stem = _lora_stem(lora.get("file"))
        for suffix, key in (("file", "file"), ("strength", "strength"),
                            ("mode", "mode"), ("enabled", "enabled")):
            flat = params.get(f"lora.{stem}.{suffix}")
            if flat and flat.get("source") in ("project", "target", "job", "run"):
                lora[key] = flat.get("value")
    for lora in loras:
        stem = _lora_stem(lora["file"])
        src = lora.get("source") or "project"
        for suffix, key in (("file", "file"), ("strength", "strength"),
                            ("mode", "mode"), ("enabled", "enabled")):
            pid = f"lora.{stem}.{suffix}"
            if pid in params:
                # 层里显式写过这个字段（如 jobs.S09.lora.x.strength）→ 以层为准，
                # 不要被合并后的 LoRA 对象盖回去。
                continue
            if lora.get(key) is not None:
                params[pid] = {
                    "value": lora[key], "mapping": None, "note": lora.get("note"),
                    "source": src}
        params.setdefault(f"lora.{stem}.spec", {
            "value": compose_lora_spec(lora), "mapping": None,
            "note": lora.get("note"), "source": src})

    # 引擎映射：Tela 单节点模板的槽位映射是确定的；其余靠 definitions / 值里的 mapping
    for pid, entry in params.items():
        if entry.get("mapping") is None and pid in TELA_SLOT and engine == "tela":
            entry["mapping"] = {"node": TELA_NODE, "field": TELA_SLOT[pid]}
        dfn = definitions.get(pid)
        if entry.get("mapping") is None and isinstance(dfn, dict) \
                and isinstance(dfn.get("mapping"), dict) \
                and (dfn.get("engine") or "") in ("", engine):
            # 定义里写了 engine 的参数只属于那个引擎：CF 的节点号在 Tela 模板里不存在。
            entry["mapping"] = dict(dfn["mapping"])

    if engine == "tela":
        enabled = [l for l in loras if l.get("enabled", True)]
        if not enabled and "lora" not in (node_inputs(graph or {}, TELA_NODE) or {}):
            params.pop("lora.list", None)
        else:
            params["lora.list"] = {
                "value": [compose_lora_spec(l) for l in enabled] if enabled else [],
                "mapping": {"node": TELA_NODE, "field": "lora"},
                "note": "Tela 的 lora 槽是 file:strength:mode 列表；空列表表示清除预置 LoRA",
                "source": "derived",
            }

    return {
        "params": params,
        "model": model,
        "loras": loras,
        "layers": [s for s, _ in layers],
    }


def compose_lora_spec(lora: dict) -> str:
    """Tela 的 LoRA 槽格式：file:strength:mode（strength / mode 缺省不写）。"""
    file = str(lora.get("file") or "")
    strength = lora.get("strength")
    mode = lora.get("mode")
    parts = [file]
    if strength is not None:
        parts.append(f"{float(strength):g}")
    if mode:
        parts.append(str(mode))
    return ":".join(parts)


# ---------------------------------------------------------------- 校验


def verify(resolved: dict, graph: dict | None, engine: str) -> list[dict]:
    """核对生效参数能不能真的落到引擎上；返回问题清单。"""
    issues: list[dict] = []
    params = resolved.get("params") or {}

    for pid, entry in sorted(params.items()):
        mapping = entry.get("mapping")
        if not mapping:
            if pid.startswith("lora.") and pid.rsplit(".", 1)[-1] in (
                    "file", "mode", "enabled", "spec"):
                # LoRA 是一个受管对象的字段，不是独立参数：它整体通过映射或
                # Tela 的 lora 列表生效，单独看「没有映射」不算问题。
                continue
            issues.append({
                "code": "PARAM_NO_MAPPING", "level": "warning", "parameter": pid,
                "message": f"参数 {pid} 没有声明引擎映射，对生成不产生任何影响；"
                           f"要么写明 mapping（节点号 + 字段），要么删掉它。",
            })
            continue
        node = str(mapping.get("node"))
        field = mapping.get("field")
        if field is None:
            continue
        ins = node_inputs(graph or {}, node)
        if ins is None:
            issues.append({
                "code": "PARAM_MAPPING_NODE_MISSING", "level": "error", "parameter": pid,
                "message": f"参数 {pid} 映射到节点 {node}，但工作流里没有这个节点；"
                           f"节点号必须来自真实工作流，不能猜。",
            })
        elif field not in ins:
            issues.append({
                "code": "PARAM_MAPPING_FIELD_MISSING", "level": "error", "parameter": pid,
                "message": f"参数 {pid} 映射到节点 {node} 的输入 {field}，"
                           f"但该节点没有这个输入；字段名必须来自真实工作流。",
            })

    loras = resolved.get("loras") or []
    model = resolved.get("model") or {}
    quant = str(model.get("quant") or "")
    checkpoint = str(model.get("checkpoint") or "")
    for lora in loras:
        if not lora.get("enabled", True):
            continue
        mode = lora.get("mode")
        if mode is not None and mode not in LORA_MODES:
            issues.append({
                "code": "PARAM_LORA_MODE_INVALID", "level": "error",
                "parameter": f"lora.{_lora_stem(lora.get('file'))}.mode",
                "message": f"LoRA {lora.get('file')} 的模式 {mode!r} 非法；"
                           f"只能是 {' / '.join(LORA_MODES)}。",
            })
            continue
        if engine == "tela" and not tela_mode_allowed(checkpoint, quant, mode):
            issues.append({
                "code": "PARAM_LORA_MODE_REQUIRED", "level": "error",
                "parameter": f"lora.{_lora_stem(lora.get('file'))}.mode",
                "message": f"LoRA {lora.get('file')} 的模式 {mode!r} 与 Tela 主干 {checkpoint!r} / {quant!r} 不兼容；"
                           "INT8/BF16 可 fold/branch/ref，低位主干限 branch/ref（tela-engine.md §9）。",
            })
    sampler = str(params.get("sampler.name", {}).get("value") or "")
    # 标准 FL2VA 的 6 步 lcm 不需要蒸馏 LoRA；只有 Ref2VA / 单帧路线才把
    # 「lcm 必须配 LoRA」当硬纪律。不能一刀切套到所有视频模板上。
    graph = graph if isinstance(graph, dict) else {}
    is_fl2va = False
    for node in graph.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if isinstance(inputs, dict) and "first_frame" in inputs and "last_frame" in inputs:
            is_fl2va = True
            break
    if engine == "tela" and sampler.lower() == "lcm" and not is_fl2va \
            and not [x for x in loras if x.get("enabled", True)]:
        issues.append({
            "code": "PARAM_SAMPLER_REQUIRES_LORA", "level": "error", "parameter": "sampler.name",
            "message": "lcm 采样必须配 LoRA（tela-engine.md §9）；当前没有启用的 LoRA。"
                       "标准 FL2VA 模板例外：它自带 6 步 lcm 路径，不需要蒸馏 LoRA。",
        })
    return issues


# ---------------------------------------------------------------- 落到图上


def apply_to_graph(resolved: dict, graph: dict, engine: str) -> list[str]:
    """把生效参数写进真实工作流（只写映射明确的），返回实际改动的字段列表。"""
    changed: list[str] = []
    params = resolved.get("params") or {}
    if engine == "tela":
        lora_list = params.get("lora.list")
        if lora_list and lora_list.get("value") is not None:
            mapping = lora_list.get("mapping") or {}
            node, field = str(mapping.get("node", TELA_NODE)), mapping.get("field", "lora")
            if set_node_input(graph, node, field, list(lora_list["value"])):
                changed.append(f"{node}.{field}")
    for pid, entry in sorted(params.items()):
        if pid.endswith(".spec") or pid == "lora.list":
            continue
        mapping = entry.get("mapping")
        if not mapping:
            continue
        node, field = mapping.get("node"), mapping.get("field")
        if node is None or not field:
            continue
        if set_node_input(graph, str(node), field, entry.get("value")):
            changed.append(f"{node}.{field}")
    return changed


# ---------------------------------------------------------------- 快照


def snapshot(resolved: dict, engine: str, *, job_id: str | None = None,
             run_id: str | None = None, issues: list[dict] | None = None,
             changed: list[str] | None = None) -> dict:
    params = resolved.get("params") or {}
    effective = {pid: entry.get("value") for pid, entry in sorted(params.items())}
    digest = hashlib.sha256(
        json.dumps(effective, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:16]
    return {
        "schema_version": LEDGER_SCHEMA,
        "engine": engine,
        "job_id": job_id,
        "run_id": run_id,
        "layers_applied": resolved.get("layers") or [],
        "params": {pid: {"value": e.get("value"), "source": e.get("source"),
                         "mapping": e.get("mapping"), "note": e.get("note")}
                   for pid, e in sorted(params.items())},
        "model": resolved.get("model") or {},
        "loras": resolved.get("loras") or [],
        "applied_fields": sorted(set(changed or [])),
        "issues": issues or [],
        "effective_sha256": digest,
    }


def summarize(snap: dict) -> str:
    lines = [f"参数账本快照（{snap.get('schema_version')}）· 引擎 {snap.get('engine')}"
             f"· 覆盖层 {' > '.join(snap.get('layers_applied') or []) or '（仅引擎默认）'}"]
    if snap.get("job_id"):
        lines.append(f"Job：{snap['job_id']}")
    if snap.get("run_id"):
        lines.append(f"Run：{snap['run_id']}")
    model = snap.get("model") or {}
    if model:
        lines.append("模型：" + "、".join(f"{k}={v}" for k, v in sorted(model.items())))
    for lora in snap.get("loras") or []:
        lines.append(f"LoRA：{lora.get('file')}（强度 {lora.get('strength')}，"
                     f"模式 {lora.get('mode')}，{'启用' if lora.get('enabled', True) else '停用'}）")
    lines.append("参数：")
    for pid, e in (snap.get("params") or {}).items():
        mp = e.get("mapping")
        where = f"→ {mp.get('node')}.{mp.get('field')}" if isinstance(mp, dict) else "（无映射）"
        lines.append(f"  - {pid} = {e.get('value')!r}  来源 {e.get('source')}  {where}")
    for i in snap.get("issues") or []:
        lines.append(f"  [{i['level']}] {i['code']}: {i['message']}")
    lines.append(f"生效指纹：{snap.get('effective_sha256')}")
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI


def _load_config(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _load_graph(project_dir: Path, cfg: dict) -> dict:
    """按配置里的工作流找一份真实图来核对映射。"""
    base = Path(project_dir)
    for wf in cfg.get("workflows") or []:
        if not isinstance(wf, dict):
            continue
        f = wf.get("file")
        if not f:
            continue
        p = base / f
        if p.is_file():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
    pj = base / "project.json"
    if pj.is_file():
        try:
            project = json.loads(pj.read_text(encoding="utf-8"))
        except Exception:
            return {}
        wf = project.get("video_workflow") or ""
        if wf and (base / wf).is_file():
            try:
                return json.loads((base / wf).read_text(encoding="utf-8"))
            except Exception:
                return {}
    return {}


def main() -> int:
    ap = argparse.ArgumentParser(description="全参数账本（parameter-ledger/v1）")
    ap.add_argument("--config", default="task/build-config.json")
    ap.add_argument("--project", default=".", help="工程目录（找工作流真实节点用）")
    ap.add_argument("--engine", default=None)
    ap.add_argument("--job", default=None, help="段 id（Job 覆盖层）")
    ap.add_argument("--run", default=None, help="run id（Run 覆盖层）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    cfg_path = Path(args.config)
    if not cfg_path.is_file():
        print(f"配置不存在：{cfg_path}", file=sys.stderr)
        return 2
    cfg = _load_config(cfg_path)
    ledger = cfg.get("parameters")
    if not isinstance(ledger, dict):
        print("配置里没有 parameters 块（parameter-ledger/v1）", file=sys.stderr)
        return 2
    engine = args.engine or str(cfg.get("engine") or "comfyui")
    graph = _load_graph(Path(args.project), cfg)
    resolved = resolve(ledger, engine, job_id=args.job, run_id=args.run, graph=graph)
    issues = verify(resolved, graph, engine)
    snap = snapshot(resolved, engine, job_id=args.job, run_id=args.run, issues=issues)
    if args.json:
        print(json.dumps(snap, ensure_ascii=False, indent=2))
    else:
        print(summarize(snap))
    return 2 if any(i["level"] == "error" for i in issues) else 0


if __name__ == "__main__":
    raise SystemExit(main())
