#!/usr/bin/env python3
"""动态参数描述（parameter-catalog/v1）。

规格：《H3 生成工程系统改造方案》P1「动态参数描述、模型清单、LoRA 清单及兼容性检查」
与 §二「每个参数都应该有：参数类型和显示名称；当前值、默认值和继承来源；允许的取值
范围及选项；对应的引擎映射；可以修改的层级；是否需要重新构建工作流；是否需要重新
加载模型；是否需要重新生成视频；兼容性与验证状态。」

事实来源（一条都不猜）：
- Tela：包内单节点模板的**真实输入槽**（templates/tela/*.json）+ 本机模型清单
  （tools/model_catalog.py）+ 仓内权威文档 tela-engine.md §9；
- ComfyUI：**真实 API 工作流**里的 Loader / 采样节点（映射 = 真实节点号 + 字段名）
  + 本机 ComfyUI 模型目录。

拿不到证据的取值域就写「以官方 CLI 为准，不猜」，不编枚举。

用法：
    python tools/parameter_catalog.py --engine tela --workflow templates/tela/tela-video-ref2va.json
    python tools/parameter_catalog.py --engine comfyui --workflow workflow.api.json --json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

CATALOG_SCHEMA = "parameter-catalog/v1"

REPO = Path(__file__).resolve().parents[1]

# 四层覆盖：Run > Job > Target > 项目默认 > 引擎默认（与 tools/parameter_ledger.py 同口径）
ALL_SCOPES = ("project", "target", "job", "run")


def load_sibling(name: str):
    """按路径加载同目录的 tools/ 模块（不靠 sys.path，避免污染调用方）。"""
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_h3_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# 槽位 → 账本参数 id（与 tools/parameter_ledger.py 的 TELA_SLOT 同源，导入避免两处漂移）
LEDGER = load_sibling("parameter_ledger")
SLOT_TO_ID = {slot: pid for pid, slot in LEDGER.TELA_SLOT.items()}


def lora_stem(file: str) -> str:
    """LoRA 文件名 → 账本里的 LoRA 键。与 ledger 完全同源（同一个实现，不复制正则）。"""
    return LEDGER._lora_stem(file)


# Tela 侧已知取值域（来源：skills/python-script-generator/references/tela-engine.md §9）
KNOWN_ENUMS = {
    "audio": ["forced", "generate", "none"],
}

# LoRA 运行模式（tela-engine.md §9）
LORA_MODES = ("fold", "branch", "ref")

# 低位主干保守限制；INT8/BF16 可 fold（tela-engine.md §9）
PREQUANT_FORMATS = ("NVFP4", "INT4", "W6A8")

# Tela 槽位的显示名与「改了要做什么」
TELA_SLOT_META = {
    "checkpoint": {"label": "主干权重", "role": "model", "reload_model": True},
    "quant": {"label": "量化串", "role": "model", "reload_model": True},
    "dwd_adapter": {"label": "DWD Adapter", "role": "model", "reload_model": True},
    "lora": {"label": "LoRA 列表", "role": "lora", "reload_model": True, "managed": True},
    "spark": {"label": "Spark 开关", "role": "sampler"},
    "sampler": {"label": "采样器", "role": "sampler"},
    "steps": {"label": "采样步数", "role": "sampler"},
    "cfg": {"label": "CFG", "role": "sampler"},
    "shift": {"label": "Shift", "role": "sampler"},
    "audio": {"label": "音频模式", "role": "audio"},
    "crf": {"label": "编码 CRF", "role": "video"},
    "pix_fmt": {"label": "像素格式", "role": "video"},
    "prompt": {"label": "提示词正文", "role": "prompt"},
    "prompt_neg": {"label": "负向提示词", "role": "prompt"},
    "seed": {"label": "随机种子", "role": "prompt"},
    "frames": {"label": "帧数", "role": "video"},
    "width": {"label": "宽", "role": "video"},
    "height": {"label": "高", "role": "video"},
}

# Tela 侧运行时提交的字段：不写进工作流文件，改了不用重建工作流
# （Runner 的 tela_build 把 prompt 摘出来单独提交，其余槽位从文件里读）
RUNTIME_FIELDS = ("prompt", "prompt_neg")

# ComfyUI 侧运行时提交的字段（Runner 的 render 在提交时覆盖）
CF_RUNTIME_FIELDS = ("prompt", "seed", "positive", "negative")

# CF 节点类 → [(输入字段, 显示名, 是否决定用哪个权重, 角色)]
CF_NODE_PARAMS = {
    "UNETLoader": [("unet_name", "主模型（UNET）", True, "model"),
                   ("weight_dtype", "权重精度", False, "model")],
    "LoraLoaderModelOnly": [("lora_name", "LoRA", True, "lora"),
                            ("strength_model", "LoRA 强度(model)", False, "lora")],
    "LoraLoaderBypassModelOnly": [("lora_name", "LoRA", True, "lora"),
                            ("strength_model", "LoRA 强度(model)", False, "lora")],
    "LoraLoader": [("lora_name", "LoRA", True, "lora"),
                   ("strength_model", "LoRA 强度(model)", False, "lora"),
                   ("strength_clip", "LoRA 强度(clip)", False, "lora")],
    "Power Lora Loader (rgthree)": [("lora_name", "LoRA", True, "lora"),
                                    ("strength_model", "LoRA 强度(model)", False, "lora")],
    "CLIPLoader": [("clip_name", "文本编码器", True, "model"),
                   ("type", "编码器类型", False, "model")],
    "VAELoader": [("vae_name", "VAE", True, "model")],
    "KSamplerSelect": [("sampler_name", "采样器", False, "sampler")],
    "KSampler": [("sampler_name", "采样器", False, "sampler"),
                 ("scheduler", "调度器", False, "sampler"),
                 ("steps", "步数", False, "sampler"),
                 ("cfg", "CFG", False, "sampler"),
                 ("denoise", "去噪", False, "sampler")],
    "KSamplerAdvanced": [("sampler_name", "采样器", False, "sampler"),
                         ("scheduler", "调度器", False, "sampler"),
                         ("steps", "步数", False, "sampler"),
                         ("cfg", "CFG", False, "sampler"),
                         ("denoise", "去噪", False, "sampler")],
    "BasicScheduler": [("scheduler", "调度器", False, "sampler"),
                       ("steps", "步数", False, "sampler"),
                       ("denoise", "去噪", False, "sampler")],
    # ExtendIntermediateSigmas：H3 官方长视频图的中间 Sigma 扩展节点。
    # 字段与默认值来自 templates/dance-default-workflow/工作流-ui.json 逐节点取证
    # （#201/#204：steps=2, start_at_sigma=0.75, end_at_sigma=0, spacing=linear）。
    # 策略语义与拓扑校验见 tools/sigma_schedule.py（sampling.sigma_schedule 能力）。
    "ExtendIntermediateSigmas": [("steps", "扩展步数", False, "sampler"),
                                 ("start_at_sigma", "起始 Sigma", False, "sampler"),
                                 ("end_at_sigma", "结束 Sigma", False, "sampler"),
                                 ("spacing", "Sigma 分布", False, "sampler")],
    # ComfyUI 0.44+ 内置同 Job 窗口化节点（Runner 在 Guider.model 前自动插入）。
    "MiniMaxH3ContextWindows": [("context_length", "窗口帧数", False, "sampler"),
                                ("context_overlap", "窗口重叠帧数", False, "sampler"),
                                ("fuse_method", "窗口融合方式", False, "sampler"),
                                ("freenoise", "FreeNoise 噪声混合", False, "sampler"),
                                ("split_conds_to_windows", "条件拆到窗口", False, "sampler"),
                                ("sequential_steps", "顺序窗口步数(0.48+)", False, "sampler"),
                                ("carry_frames", "顺序窗口携带帧数(0.48+)", False, "sampler")],
    # ComfyUI 0.35+ 内置稀疏注意力模型补丁（可选加速，Runner 按需注入）。
    "BlockSparseAttention": [("selection", "稀疏方法", False, "optimization"),
                             ("selection.keep_percent", "spark-attn 保留比例", False, "optimization"),
                             ("selection.tau", "sol-attn 阈值", False, "optimization"),
                             ("start_percent", "生效起点", False, "optimization"),
                             ("end_percent", "生效终点", False, "optimization"),
                             ("dense_blocks", "稠密块", False, "optimization"),
                             ("min_tokens", "最小稀疏 token 数", False, "optimization"),
                             ("extra_tokens", "额外保留 token 数", False, "optimization"),
                             ("sink_conditioning", "sink 条件保留", False, "optimization"),
                             ("verbose", "日志", False, "optimization")],
}


def _type_of(value):
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "object"
    return "string"


def _entry(pid, label, value, *, role="", mapping=None, options=None, enum=None,
           source="engine_default", scope=ALL_SCOPES, rebuild=True, reload_model=False,
           regenerate=True, deprecated=None, note=None, addressable=False,
           verification=None) -> dict:
    return {
        "parameter_id": pid,
        "label": label,
        "engine": None,
        "role": role,
        "type": _type_of(value),
        "value": value,
        "default": value,
        "source": source,
        "options": list(options or []),
        "enum": list(enum or []),
        "range": None,
        "mapping": mapping,
        "scope": list(scope),
        "addressable": bool(addressable),
        "requires_rebuild": bool(rebuild),
        "requires_model_reload": bool(reload_model),
        "requires_regenerate": bool(regenerate),
        "compatibility": {
            "status": "deprecated" if deprecated else "ok",
            "notes": [deprecated] if deprecated else ([note] if note else []),
        },
        "verification": verification or {"status": "verified",
                                         "source": "真实模板槽位 / 真实工作流节点"},
    }


# ---------------------------------------------------------------- Tela


def tela_lora_objects(models: dict) -> list[dict]:
    """本机可用 / 已登记的 LoRA 清单（候选池：可挑、可设强度与模式）。"""
    tel = (models or {}).get("engines", {}).get("tela") or {}
    out: list[dict] = []
    seen: set[str] = set()
    for lo in tel.get("loras") or []:
        file = str(lo.get("file") or "")
        if not file or file in seen:
            continue
        seen.add(file)
        stem = lora_stem(file)
        out.append({
            "parameter_id": f"lora.{stem}",
            "file": file,
            "label": file,
            "installed": bool(lo.get("installed")),
            "registered": bool(lo.get("registered")),
            "required_mode": lo.get("required_mode"),
            "mode_options": list(LORA_MODES),
            "default_strength": 1.0,
            "strength": {"value": None, "source": None},
            "mode": {"value": None, "source": None},
            "note": lo.get("note"),
            "compatibility": {
                "status": "ok" if lo.get("required_mode") else "unverified",
                "notes": ([f"登记的适用模式：{lo.get('required_mode')}；仍须与实际主干核对（tela-engine.md §9）"] if lo.get("required_mode") else
                          ["权重清单未登记模式要求，兼容性未经核对"]),
            },
        })
    return out


def tela_parameters(template_inputs: dict, models: dict) -> list[dict]:
    """从 Tela 单节点模板的真实输入槽生成参数描述。"""
    tel = (models or {}).get("engines", {}).get("tela") or {}
    ckpts = [c["file"] for c in tel.get("checkpoints") or [] if c.get("installed")]
    ckpt_all = [c["file"] for c in tel.get("checkpoints") or []]
    quant_by_ckpt = {c["file"]: c.get("quant") for c in tel.get("checkpoints") or []}
    lora_files = [l["file"] for l in tel.get("loras") or [] if l.get("installed")]

    out: list[dict] = []
    for field, value in (template_inputs or {}).items():
        meta = TELA_SLOT_META.get(field) or {}
        pid = SLOT_TO_ID.get(field)
        managed = bool(meta.get("managed"))
        if pid is None:
            if managed:
                pid = "lora.list"
            elif field.startswith(("ref_image_", "ref_video_", "ref_audio_")):
                pid = f"engine.{field}"
            else:
                pid = f"engine.{field}"

        options: list[str] = []
        enum: list[str] = []
        note = None
        addressable = bool(pid in LEDGER.TELA_SLOT)
        if field == "checkpoint":
            options = ckpts
            note = ("可选 = 本机已装的主干；未装的登记项见模型清单"
                    if ckpts else "本机没探到已装主干，选项为空——先装权重再选")
        elif field == "quant":
            options = sorted({q for q in quant_by_ckpt.values() if q})
            note = "量化串必须与 checkpoint 成对（tela-engine.md §8）"
        elif field == "lora":
            options = lora_files
            note = ("file:strength:mode 列表；INT8/BF16 可 fold/branch/ref，低位主干限 branch/ref"
                    "（tela-engine.md §9）。逐个 LoRA 的强度与模式见 loras 段")
        elif field in KNOWN_ENUMS:
            enum = list(KNOWN_ENUMS[field])
        elif field in ("sampler", "spark", "pix_fmt"):
            note = "取值域以 Tela 官方 CLI 为准（本包未登记枚举，不猜）"
        elif field.startswith(("ref_image_", "ref_video_", "ref_audio_")):
            note = "参考输入槽位：按段给文件路径（工程里是 scenes[].ref_files / video_refs）"
        elif field in ("prompt", "prompt_neg"):
            note = "运行时提交，不写进工作流文件；正文按段给（工程里是 scenes[].prompt）"
        elif field == "seed":
            note = "按段给种子（工程里是 scenes.seed_sequence）"

        entry = _entry(
            pid, meta.get("label") or f"Tela {field}", value,
            role=meta.get("role") or ("reference" if field.startswith("ref_") else ""),
            mapping={"node": "1", "field": field},
            options=options, enum=enum,
            rebuild=field not in RUNTIME_FIELDS,
            reload_model=bool(meta.get("reload_model")),
            regenerate=True,
            deprecated=None, note=note,
            addressable=addressable,
            scope=ALL_SCOPES if addressable else ("job", "run"),
        )
        entry["engine"] = "tela"
        entry["raw_field"] = field
        entry["options_registered"] = ckpt_all if field == "checkpoint" else []
        out.append(entry)
    return out


# ---------------------------------------------------------------- ComfyUI


def cf_parameters(graph: dict, models: dict) -> list[dict]:
    """从真实 API 工作流里抽参数描述：映射就是真实节点号 + 字段名。"""
    cf = (models or {}).get("engines", {}).get("comfyui") or {}
    dirs = cf.get("dirs") or {}
    ckpts = list(dirs.get("checkpoints") or []) + list(dirs.get("diffusion_models") or [])
    loras = list(dirs.get("loras") or [])
    vaes = list(dirs.get("vae") or [])
    clips = list(dirs.get("clip") or []) + list(dirs.get("text_encoders") or [])

    nodes = graph.get("nodes") if isinstance(graph, dict) and "nodes" in graph else graph
    out: list[dict] = []
    if not isinstance(nodes, dict):
        return out
    for nid, node in nodes.items():
        if not isinstance(node, dict):
            continue
        cls = str(node.get("class_type") or "")
        fields = CF_NODE_PARAMS.get(cls)
        if not fields:
            continue
        inputs = node.get("inputs") or {}
        for field, label, is_model, role in fields:
            if field not in inputs:
                continue
            value = inputs[field]
            options: list[str] = []
            note = None
            if field == "unet_name":
                options = ckpts
                note = "可选 = 本机已装的主干文件" if ckpts else "本机没发现 ComfyUI 模型目录"
            elif field == "lora_name":
                options = loras
                note = "可选 = 本机已装的 LoRA" if loras else "本机没发现 ComfyUI 的 loras 目录"
            elif field == "vae_name":
                options = vaes
            elif field == "clip_name":
                options = clips
            elif field == "sampler_name":
                note = "取值域以 ComfyUI 的 KSampler 列表为准（本包不猜枚举）"
            entry = _entry(f"cf.node.{nid}.{field}", f"{label}（{cls}#{nid}）", value,
                           role=role,
                           mapping={"node": str(nid), "field": field},
                           options=options,
                           rebuild=field not in CF_RUNTIME_FIELDS,
                           reload_model=bool(is_model),
                           regenerate=True, note=note,
                           addressable=False,
                           verification={"status": "verified",
                                         "source": f"真实工作流节点 {cls}#{nid}.{field}"})
            entry["engine"] = "comfyui"
            entry["node_class"] = cls
            out.append(entry)
    return out


# ---------------------------------------------------------------- 组装


def build_parameter_catalog(models: dict, *, engine: str = "tela",
                            template_inputs: dict | None = None,
                            graph: dict | None = None,
                            definitions: dict | None = None) -> dict:
    """组装参数目录：标量参数 + LoRA 对象 + 模型候选 + 兼容性规则。"""
    if engine == "tela":
        params = tela_parameters(template_inputs or {}, models)
        loras = tela_lora_objects(models)
    else:
        params = cf_parameters(graph or {}, models)
        loras = []
        dirs = ((models or {}).get("engines", {}).get("comfyui") or {}).get("dirs") or {}
        for name in dirs.get("loras") or []:
            loras.append({
                "parameter_id": f"lora.{lora_stem(name)}",
                "file": name, "label": name,
                "installed": True, "registered": False,
                "required_mode": None, "mode_options": [],
                "default_strength": 1.0,
                "strength": {"value": None, "source": None},
                "mode": {"value": None, "source": None},
                "note": "ComfyUI 侧 LoRA 不分运行模式",
                "compatibility": {"status": "ok", "notes": []},
            })

    # 账本里写明映射的参数 → 该映射对应的目录条目变成「可被账本覆盖」
    if definitions:
        for pid, dfn in definitions.items():
            if not isinstance(dfn, dict):
                continue
            mapping = dfn.get("mapping")
            if not isinstance(mapping, dict):
                continue
            for e in params:
                emap = e.get("mapping") or {}
                if str(emap.get("node")) == str(mapping.get("node")) \
                        and emap.get("field") == mapping.get("field"):
                    e["addressable"] = True
                    e.setdefault("ledger_id", pid)

    tel = ((models or {}).get("engines", {}).get("tela") or {})
    ckpts = tel.get("checkpoints") or []
    model_section = {
        "checkpoints": [{
            "file": c.get("file"), "quant": c.get("quant"), "format": c.get("format"),
            "installed": bool(c.get("installed")),
            "registered": bool(c.get("registered", True)),
            "capabilities": c.get("capabilities") or {},
            "auto_select": bool(c.get("auto_select", True)),
        } for c in ckpts],
        "text_encoders": tel.get("text_encoders") or [],
        "vae": tel.get("vae") or [],
        "comfyui_dirs": ((models or {}).get("engines", {}).get("comfyui") or {}).get("dirs") or {},
    }

    return {
        "schema_version": CATALOG_SCHEMA,
        "engine": engine,
        "parameters": params,
        "project_controls": project_controls(engine),
        "loras": loras,
        "model": model_section,
        "compatibility_rules": COMPATIBILITY_RULES,
    }


# 工程策略控制项：不是引擎节点参数，不该伪装成「某个节点的某个字段」。
# 由 build-config.json 的顶层块承载；shot_execution 可以按 Job 覆盖。
PROJECT_CONTROL_DEFS = (
    {
        "control_id": "reference_assist.enabled",
        "label": "参考说明旧版开关（兼容保留，不注入正文）",
        "type": "bool",
        "default": False,
        "scope": ["project"],
        "config_path": "reference_assist.enabled",
        "engines": ["comfyui", "tela"],
        "note": "兼容旧配置；无论开关值，参考槽位照常解析，导演自行编写参考权责，不自动改写 H3 正文。",
        "doc": "skills/python-script-generator/references/build-config.md#reference_assist参考增强开关",
    },
    {
        "control_id": "shot_execution.mode",
        "label": "镜头执行（按实际引擎能力）",
        "type": "string",
        "enum": ["normal", "single_take"],
        "default": "normal",
        "scope": ["project", "job"],
        "config_path": "shot_execution.mode",
        "job_path": "scenes.overrides.<段 id>.shot_execution.mode",
        "engines": ["comfyui", "tela"],
        "note": "工程默认 normal；选中 Job 的 single_take 写入 scenes.overrides。实际时长、工作流和连续能力另行校验；导演自行编写镜头正文，不自动注入。",
        "doc": "skills/python-script-generator/references/build-config.md#shot_execution镜头执行方式",
    },
)


def project_controls(engine: str = "tela") -> list[dict]:
    """本引擎可见的工程策略控制项（Tela 不显示一镜到底）。"""
    out = []
    for d in PROJECT_CONTROL_DEFS:
        if engine not in d["engines"]:
            continue
        out.append({
            "control_id": d["control_id"],
            "label": d["label"],
            "type": d["type"],
            "enum": list(d.get("enum") or []),
            "default": d["default"],
            "value": d["default"],
            "source": "default",
            "scope": list(d["scope"]),
            "config_path": d["config_path"],
            "job_path": d.get("job_path"),
            "engines": list(d["engines"]),
            "compatibility": {"status": "ok", "notes": [d["note"]] if d.get("note") else []},
            "verification": {"status": "verified", "source": d["doc"]},
        })
    return out


# 兼容性规则：写清楚「凭什么」，出处全部指向仓内权威文档
COMPATIBILITY_RULES = [
    {
        "id": "lora_mode_on_prequant",
        "severity": "error",
        "statement": "Tela INT8/BF16 主干可 fold/branch/ref；INT4/NVFP4 等低位主干限 branch/ref。CF 以真实节点为准。",
        "source": "skills/python-script-generator/references/tela-engine.md §9",
    },
    {
        "id": "lcm_requires_lora",
        "severity": "error",
        "statement": "lcm 采样必须配 LoRA。",
        "source": "skills/python-script-generator/references/tela-engine.md §9",
    },
    {
        "id": "quant_pairs_with_checkpoint",
        "severity": "error",
        "statement": "量化串必须与主干成对，不能只改其中一个。",
        "source": "skills/python-script-generator/references/tela-engine.md §8",
    },
    {
        "id": "model_must_be_installed",
        "severity": "error",
        "statement": "主干 / LoRA 权重必须已安装在本机模型目录，否则引擎跑不起来。",
        "source": "tools/tela_env.py check（doctor 实际扫描）",
    },
]


# ---------------------------------------------------------------- 叠加生效值


def overlay_resolved(catalog: dict, resolved: dict) -> dict:
    """把账本解析出的生效值叠到目录上：当前值 + 继承来源 + 是否被覆盖。"""
    params = (resolved or {}).get("params") or {}
    by_id = {e["parameter_id"]: e for e in catalog.get("parameters") or []}
    by_map = {}
    for e in catalog.get("parameters") or []:
        mp = e.get("mapping") or {}
        if mp.get("node") is not None and mp.get("field"):
            by_map[(str(mp["node"]), str(mp["field"]))] = e

    for pid, entry in params.items():
        target = by_id.get(pid)
        if target is None:
            mp = entry.get("mapping") or {}
            if mp.get("node") is not None and mp.get("field"):
                target = by_map.get((str(mp["node"]), str(mp["field"])))
        if target is None:
            continue
        target["value"] = entry.get("value")
        target["source"] = entry.get("source") or "engine_default"
        if entry.get("note"):
            notes = target["compatibility"].setdefault("notes", [])
            if entry["note"] not in notes:
                notes.append(entry["note"])

    # LoRA 对象：强度与模式来自账本
    lora_by_stem = {lora_stem(l["file"]): l for l in catalog.get("loras") or []}
    for lora in (resolved or {}).get("loras") or []:
        stem = lora_stem(lora.get("file"))
        obj = lora_by_stem.get(stem)
        if obj is None:
            obj = {
                "parameter_id": f"lora.{stem}", "file": lora.get("file"),
                "label": lora.get("file"), "installed": True, "registered": True,
                "required_mode": lora.get("mode"), "mode_options": list(LORA_MODES),
                "default_strength": 1.0,
                "strength": {"value": None, "source": None},
                "mode": {"value": None, "source": None},
                "note": lora.get("note"),
                "compatibility": {"status": "ok", "notes": []},
            }
            catalog.setdefault("loras", []).append(obj)
            lora_by_stem[stem] = obj
        obj["strength"] = {"value": lora.get("strength"),
                           "source": lora.get("source") or "project"}
        obj["mode"] = {"value": lora.get("mode"),
                       "source": lora.get("source") or "project"}
        obj["enabled"] = bool(lora.get("enabled", True))
    return catalog


# ---------------------------------------------------------------- 校验


def _match_catalog_entry(pid, entry, catalog) -> tuple[dict | None, str]:
    """目录条目匹配：先按 parameter_id，再按引擎映射（节点号 + 字段）。"""
    params = catalog.get("parameters") or []
    for e in params:
        if e.get("parameter_id") == pid:
            return e, "id"
    mapping = entry.get("mapping") or {}
    if mapping.get("node") is not None and mapping.get("field"):
        for e in params:
            emap = e.get("mapping") or {}
            if str(emap.get("node")) == str(mapping.get("node")) \
                    and str(emap.get("field")) == str(mapping.get("field")):
                return e, "mapping"
    return None, ""


def _existing_local_weight_path(value: str) -> bool:
    """显式写出的本机权重路径存在时，按用户自定义模型放行（模型列表只作推荐）。"""
    text = str(value or "").strip()
    if not text or any(ch in text for ch in "\r\n\0"):
        return False
    if not (Path(text).is_absolute() or "/" in text or "\\" in text):
        return False
    try:
        return Path(text).expanduser().is_file()
    except OSError:
        return False


def validate_against_catalog(params: dict, catalog: dict) -> list[dict]:
    """拿账本里的参数去目录里核对：未知参数 → 警告；值越界 / 未安装 → 错误。

    模型清单只作推荐：显式指定的本机权重路径只要文件真实存在就放行，不因未登记报错。
    """
    entries = {e["parameter_id"]: e for e in (catalog.get("parameters") or [])}
    lora_objs = {lora_stem(l["file"]): l for l in (catalog.get("loras") or [])}
    issues: list[dict] = []

    for pid, entry in sorted((params or {}).items()):
        if pid.endswith(".spec") or pid == "lora.list":
            continue
        if pid.startswith("lora."):
            stem = pid.split(".", 1)[1].rsplit(".", 1)[0]
            obj = lora_objs.get(stem)
            if obj is None:
                issues.append({
                    "code": "PARAM_LORA_NOT_IN_CATALOG", "level": "warning",
                    "parameter": pid,
                    "message": f"LoRA {stem} 不在本机清单里；"
                               f"先装权重并登记到权重清单，界面才认它。",
                })
                continue
            field = pid.rsplit(".", 1)[-1]
            value = entry.get("value")
            if field == "mode" and value is not None and value not in LORA_MODES:
                issues.append({
                    "code": "PARAM_VALUE_NOT_ALLOWED", "level": "error", "parameter": pid,
                    "message": f"LoRA 模式 {value!r} 非法；只能是 {' / '.join(LORA_MODES)}。",
                })
            if field == "file" and value and obj.get("file") and value != obj.get("file"):
                issues.append({
                    "code": "PARAM_VALUE_NOT_INSTALLED", "level": "error", "parameter": pid,
                    "message": f"LoRA 文件 {value!r} 与清单里的 {obj.get('file')!r} 不一致。",
                })
            continue

        cat = entries.get(pid)
        how = "id"
        if cat is None:
            cat, how = _match_catalog_entry(pid, entry, catalog)
        if not cat:
            issues.append({
                "code": "PARAM_NOT_IN_CATALOG", "level": "warning", "parameter": pid,
                "message": f"参数 {pid} 不在 {catalog.get('engine')} 的参数目录里；"
                           f"目录来自真实模板 / 工作流，未登记的参数不会在界面上出现。",
            })
            continue
        value = entry.get("value")
        options = cat.get("options") or []
        enum = cat.get("enum") or []
        if options and isinstance(value, str) and value not in options:
            if _existing_local_weight_path(value):
                issues.append({
                    "code": "PARAM_VALUE_LOCAL_PATH_UNREGISTERED", "level": "warning",
                    "parameter": pid,
                    "message": f"参数 {pid} 使用本机自定义权重路径 {value!r}（不在推荐模型清单里）；"
                               f"文件存在，按用户指定放行。",
                })
            else:
                issues.append({
                    "code": "PARAM_VALUE_NOT_INSTALLED", "level": "error", "parameter": pid,
                    "message": f"参数 {pid} 的值 {value!r} 不在本机已装清单里"
                               f"（推荐模型：{'、'.join(options[:6])}）；"
                               f"换一个已装的值、把自定义模型放入模型目录，或给出存在的本机路径。",
                })
        if enum and value not in enum:
            issues.append({
                "code": "PARAM_VALUE_NOT_ALLOWED", "level": "error", "parameter": pid,
                "message": f"参数 {pid} 的值 {value!r} 不在允许范围 "
                           f"{' / '.join(enum)} 里。",
            })
    return issues


def summarize(cat: dict) -> str:
    lines = [f"参数描述（{cat.get('schema_version')}）· 引擎 {cat.get('engine')}"
             f"· {len(cat.get('parameters') or [])} 个参数"
             f"· {len(cat.get('loras') or [])} 个 LoRA"]
    for e in cat.get("parameters") or []:
        mp = e.get("mapping") or {}
        where = f"→ {mp.get('node')}.{mp.get('field')}" if mp else "（无映射）"
        extra = ""
        if e.get("options"):
            extra = f"｜可选 {len(e['options'])} 项"
        if e.get("enum"):
            extra = f"｜枚举 {'/'.join(e['enum'])}"
        if e["compatibility"]["status"] == "deprecated":
            extra = "｜已废弃"
        lines.append(f"  - {e['parameter_id']} = {e['value']!r}（{e['type']}）"
                     f" 来源 {e['source']} {where}{extra}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="动态参数描述（parameter-catalog/v1）")
    ap.add_argument("--engine", choices=["comfyui", "tela"], default="tela")
    ap.add_argument("--workflow", help="Tela 模板或 ComfyUI API 工作流 JSON")
    ap.add_argument("--project", help="工程目录（读模型清单用）")
    ap.add_argument("--models", help="Tela 模型目录")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    mc = load_sibling("model_catalog")
    models = mc.build_catalog(engines=(args.engine,),
                               project_dir=Path(args.project) if args.project else None,
                               models_dir=args.models)

    template_inputs, graph = {}, None
    if args.workflow:
        doc = json.loads(Path(args.workflow).read_text(encoding="utf-8"))
        if args.engine == "tela":
            node = next(iter(doc.values())) if doc else {}
            template_inputs = node.get("inputs") or {}
        else:
            graph = doc
    cat = build_parameter_catalog(models, engine=args.engine,
                                  template_inputs=template_inputs, graph=graph)
    if args.json:
        print(json.dumps(cat, ensure_ascii=False, indent=2))
    else:
        print(summarize(cat))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
