"""ComfyUI sparse attention (``BlockSparseAttention``) acceleration decision.

ComfyUI 0.50 ships ``BlockSparseAttention`` ("Model Sparse Attention") with
``spark-attn`` (training-free, keep_percent default 20), ``sol-attn``
(training-free adaptive tau), ``sla`` / ``vsa`` (need weights trained for that
pattern) and H3-aware ``sink_conditioning`` (default ``exact_kv_and_rows``
keeps target-audio rows dense).  Older ComfyUI builds (>=0.35) have the node
with fewer methods/options; legacy builds (<0.35) do not have the node at all.

Per the upgrade policy, a capability is treated as verified/available by
default; only paths needing more than 16 GB VRAM are gated.  Live object_info
is used to degrade option names for old builds instead of inventing a second
manual capability matrix.
"""
from __future__ import annotations

NODE_CLASS = "BlockSparseAttention"
DEFAULT_SELECTION = "spark-attn"
FALLBACK_TRAINING_FREE = ("spark-attn", "sol-attn")
TRAINED_SELECTIONS = ("sla", "vsa")
DEFAULT_KEEP_PERCENT = 20.0
DEFAULT_TAU = 1.3
DEFAULT_SINK = "exact_kv_and_rows"
SINK_FALLBACKS = ("exact_kv_and_rows", "exact_kv", "text_and_audio", "off")
DEFAULTS = {
    "start_percent": 0.0,
    "end_percent": 1.0,
    "dense_blocks": "",
    "min_tokens": 12288,
    "extra_tokens": 256,
    "verbose": False,
}


def _schema_of(node_info):
    if not isinstance(node_info, dict) or not node_info:
        return None
    if isinstance(node_info.get(NODE_CLASS), dict):
        node_info = node_info[NODE_CLASS]
    inp = node_info.get("input")
    if not isinstance(inp, dict):
        return None
    required = inp.get("required") or {}
    optional = inp.get("optional") or {}
    keys = set(required) | set(optional)
    return required, optional, keys


def _selection_options(required, optional):
    spec = (required or {}).get("selection") or (optional or {}).get("selection")
    if not isinstance(spec, list) or not spec:
        return None
    head = spec[0]
    if isinstance(head, list):
        return [str(x) for x in head]
    if isinstance(head, str) and head.upper() == "COMBO":
        meta = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
        opts = meta.get("options")
        if isinstance(opts, list):
            return [str(x.get("key") if isinstance(x, dict) else x) for x in opts]
    if isinstance(head, str) and head.upper() in ("COMFY_DYNAMICCOMBO_V3", "DYNAMICCOMBO"):
        meta = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
        opts = meta.get("options")
        if isinstance(opts, list):
            return [str(x.get("key") if isinstance(x, dict) else x) for x in opts]
    return None


def _sink_options(required, optional):
    spec = (required or {}).get("sink_conditioning") or (optional or {}).get("sink_conditioning")
    if isinstance(spec, list) and spec and isinstance(spec[0], list):
        return [str(x) for x in spec[0]]
    return None


def resolve(request=None, node_info=None) -> dict:
    """Resolve a sparse-attention request into node input values.

    ``request`` may be None/False (disabled), True (enable with defaults) or a
    dict with optional ``selection``, ``keep_percent``, ``tau``, ``start_percent``,
    ``end_percent``, ``min_tokens``, ``extra_tokens``, ``dense_blocks``,
    ``sink_conditioning``, ``verbose``, ``weights_trained``.
    """
    req = request if isinstance(request, dict) else ({} if not request else {"enabled": True})
    if req.get("enabled") is False:
        return {"available": False, "allowed": False, "provider": NODE_CLASS,
                "reason": "sparse_attention disabled", "inputs": {}, "evidence": []}
    schema = _schema_of(node_info)
    if isinstance(node_info, dict) and not node_info:
        return {"available": False, "allowed": False, "provider": NODE_CLASS,
                "reason": "当前 ComfyUI 没有内置 BlockSparseAttention（需要 ComfyUI ≥0.35）",
                "inputs": {}, "evidence": []}
    options = None
    keys = None
    if schema is not None:
        required, optional, keys = schema
        options = _selection_options(required, optional)
        has_node = "model" in keys
        if not has_node:
            return {"available": False, "allowed": False, "provider": NODE_CLASS,
                    "reason": "工作流目标实例的 BlockSparseAttention 缺少 model 输入",
                    "inputs": {}, "evidence": []}
    requested = str(req.get("selection") or DEFAULT_SELECTION).strip().lower()
    if options:
        if requested not in options:
            training_free = [o for o in FALLBACK_TRAINING_FREE if o in options]
            if not training_free:
                return {"available": False, "allowed": False, "provider": NODE_CLASS,
                        "reason": f"当前 ComfyUI BlockSparseAttention 不支持 {requested!r}，"
                                  f"现有选项 {options} 不含训练无关方法",
                        "inputs": {}, "evidence": [f"object_info selection.options={options}"]}
            requested = training_free[0]
    elif options is None and isinstance(node_info, dict):
        requested = requested  # old schema may expose plain COMBO without options meta
    if requested in TRAINED_SELECTIONS and req.get("weights_trained") is False:
        return {"available": False, "allowed": False, "provider": NODE_CLASS,
                "reason": f"{requested} 需要按该稀疏模式训练的权重（例如 FastH3-VSA）；"
                          "未声明 weights_trained 前请用 spark-attn / sol-attn",
                "inputs": {}, "evidence": []}
    inputs: dict = {"selection": requested}
    if requested == "sol-attn":
        inputs["selection.tau"] = float(req.get("tau", DEFAULT_TAU))
    else:
        inputs["selection.keep_percent"] = float(req.get("keep_percent", DEFAULT_KEEP_PERCENT))
    for key in ("start_percent", "end_percent", "dense_blocks", "min_tokens", "extra_tokens", "verbose"):
        if key in req and req[key] is not None:
            inputs[key] = req[key]
        elif keys is None or key in keys:
            inputs[key] = DEFAULTS[key]
    sink = str(req.get("sink_conditioning") or DEFAULT_SINK)
    sink_opts = _sink_options(*(schema[:2])) if schema is not None else None
    if sink_opts and sink not in sink_opts:
        sink = next((s for s in SINK_FALLBACKS if s in sink_opts), sink)
    if keys is None or "sink_conditioning" in keys:
        inputs["sink_conditioning"] = sink
    evidence = [f"ComfyUI 内置 {NODE_CLASS}（Model Sparse Attention，≥0.35；0.50 起含 "
                f"spark-attn 与 H3 音频 sink_conditioning={sink}）"]
    if options:
        evidence.append(f"live object_info selection.options={options}")
    reason = ("稀疏注意力默认按已验证可用处理；MiniMax-H3 优先用训练无关的 spark-attn，"
              "sink_conditioning=exact_kv_and_rows 保留音频行 dense")
    return {"available": True, "allowed": True, "provider": NODE_CLASS,
            "selection": requested, "inputs": inputs, "reason": reason,
            "evidence": evidence, "supported_options": options}
