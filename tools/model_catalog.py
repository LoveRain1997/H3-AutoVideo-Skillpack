#!/usr/bin/env python3
"""模型 / LoRA 清单（model-catalog/v1）。

规格：《H3 生成工程系统改造方案》P1「动态参数描述、模型清单、LoRA 清单及兼容性检查」。

事实来源（一条都不猜）：
- Tela：`tools/tela_env.py` 的 doctor 实际扫描 + `templates/tela/profiles.json` 的权重登记；
- ComfyUI：本机模型目录里的真实文件（checkpoints / diffusion_models / loras / vae / clip）。

每一项都带：**装没装**、量化家族、能力（image / video / audio）、能不能自动选、
LoRA 需要哪种模式。清单是「参数描述」的数据源——界面下拉里的选项只能来自这里。

用法：
    python tools/model_catalog.py --engine tela --json
    python tools/model_catalog.py --engine comfyui --models-root D:/ComfyUI/models
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

CATALOG_SCHEMA = "model-catalog/v1"

REPO = Path(__file__).resolve().parents[1]

# 预量化分类不等于 LoRA 模式限制；模式由账本的 tela_mode_allowed 决定。
PREQUANT_FORMATS = {"NVFP4", "INT4", "INT8", "W6A8"}

CF_SUBDIRS = ("checkpoints", "diffusion_models", "unet", "loras", "vae", "clip",
              "text_encoders", "style_models")

# 权重文件扩展名：模型目录里混着预览图、说明 json、metadata，不算模型资产
WEIGHT_EXTS = (".safetensors", ".ckpt", ".pt", ".bin")


def _is_weight(name: str) -> bool:
    return str(name).lower().endswith(WEIGHT_EXTS)


def load_sibling(name: str):
    """按路径加载同目录的 tools/ 模块（不靠 sys.path，避免污染调用方）。"""
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_h3_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# 量化家族判定与 LoRA 模式集合与账本同源（同一份实现，不两处各写一遍）
LEDGER = load_sibling("parameter_ledger")
PREQUANT_TOKENS = LEDGER.PREQUANT_TOKENS
LORA_MODES = LEDGER.LORA_MODES


def _files_in(root: Path, subdir: str) -> dict[str, int]:
    """子目录里的真实文件：文件名 → 字节数（找不到目录就空，不报错）。"""
    out: dict[str, int] = {}
    sub = root / subdir
    if not sub.is_dir():
        return out
    for p in sub.iterdir():
        if p.is_file():
            try:
                out[p.name] = p.stat().st_size
            except OSError:
                out[p.name] = 0
    return out


def _files_at(dir_path: Path) -> dict[str, int]:
    """目录里的真实文件（目录本身就是模型目录时用）。"""
    out: dict[str, int] = {}
    if not dir_path.is_dir():
        return out
    for p in dir_path.iterdir():
        if p.is_file():
            try:
                out[p.name] = p.stat().st_size
            except OSError:
                out[p.name] = 0
    return out


# ---------------------------------------------------------------- ComfyUI

# ComfyUI 的 extra_model_paths.yaml 里，模型类型 → 我们清单里的子目录名
CF_TYPES = {
    "checkpoints": "checkpoints",
    "diffusion_models": "diffusion_models",
    "unet": "diffusion_models",
    "loras": "loras",
    "vae": "vae",
    "clip": "text_encoders",
    "text_encoders": "text_encoders",
    "style_models": "styles",
}


def _parse_extra_model_paths(text: str) -> dict:
    """不依赖 PyYAML 的极简解析：extra_model_paths.yaml 只有两级 `key: value`。

    没装 PyYAML 时不能静默返回空——那会让模型清单少一个来源，看上去像「本机
    没有模型」。这里按缩进认层级，值去引号、去行内注释，认不出的行直接跳过。
    """
    data: dict = {}
    cur: dict | None = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        key, sep, val = line.strip().partition(":")
        if not sep:
            continue
        key = key.strip().strip("'\"")
        val = val.strip().strip("'\"")
        if not key:
            continue
        if not val:
            cur = data.setdefault(key, {})
        elif cur is not None and indent > 0:
            cur[key] = val
    return data


def comfyui_paths(project_dir: Path | None = None, extra=()) -> tuple[list[Path], dict, list[str]]:
    """CF 的模型来源。

    返回 (模型根列表, 按类型的目录列表, 其它类型的目录)。模型根 = 根目录 +
    标准子目录；按类型的目录来自 ComfyUI 的 extra_model_paths.yaml（那里面
    每个模型类型各写一个路径，相对 base_path）——两种来源都算，不猜。
    """
    roots: list[Path] = []
    type_paths: dict[str, list[Path]] = {}
    other: list[str] = []
    seen: set[str] = set()

    def add_root(p):
        if not p:
            return
        path = Path(str(p)).expanduser()
        key = os.path.normcase(os.path.abspath(str(path)))
        if key in seen:
            return
        seen.add(key)
        roots.append(path)

    def add_type(kind: str, p):
        if not p:
            return
        path = Path(str(p)).expanduser()
        lst = type_paths.setdefault(kind, [])
        key = os.path.normcase(os.path.abspath(str(path)))
        if any(os.path.normcase(os.path.abspath(str(x))) == key for x in lst):
            return
        lst.append(path)

    for p in extra or ():
        add_root(p)
    for env_key in ("COMFYUI_MODELS_DIR", "COMFYUI_MODELS", "H3_CF_MODELS"):
        if os.environ.get(env_key):
            add_root(os.environ[env_key])
    if os.environ.get("COMFYUI_ROOT"):
        add_root(Path(os.environ["COMFYUI_ROOT"]) / "models")
    if project_dir:
        yml = Path(project_dir) / "extra_model_paths.yaml"
        if yml.is_file():
            text = yml.read_text(encoding="utf-8")
            data = None
            try:                              # 装了 PyYAML 就用它，解析失败再降级
                import yaml
                data = yaml.safe_load(text) or {}
            except Exception:
                data = None
            if not isinstance(data, dict):
                data = _parse_extra_model_paths(text)
            sections = [s for s in (data or {}).values() if isinstance(s, dict)]
            for section in sections:
                base = str(section.get("base_path") or "")
                for key, value in section.items():
                    if key == "base_path" or not isinstance(value, str) or not value:
                        continue
                    p = Path(value)
                    if not p.is_absolute():
                        p = (Path(base) / p) if base else p
                    if key in CF_TYPES:
                        add_type(CF_TYPES[key], p)
                    else:
                        other.append(str(p))
    return roots, type_paths, other


def comfyui_models(roots, type_paths=None) -> dict:
    """CF 侧模型清单：每个子目录里的真实文件。"""
    out: dict = {"roots": [str(r) for r in roots], "dirs": {}, "present": False,
                 "type_paths": {k: [str(p) for p in v]
                                for k, v in (type_paths or {}).items()}}
    for r in roots:
        if Path(r).is_dir():
            out["present"] = True
    for sub in CF_SUBDIRS:
        files: dict[str, int] = {}
        for r in roots:
            for name, size in _files_in(Path(r), sub).items():
                if _is_weight(name):
                    files.setdefault(name, size)
        for d in (type_paths or {}).get(sub) or []:
            for name, size in _files_at(Path(d)).items():
                if _is_weight(name):
                    files.setdefault(name, size)
        out["dirs"][sub] = sorted(files.keys())
        out.setdefault("sizes", {})[sub] = files
    return out


# ---------------------------------------------------------------- Tela


def tela_models(models_dir: str | None = None, tela_bin: str | None = None) -> dict:
    """Tela 侧清单：doctor 实际扫描 + profiles.json 的权重登记。"""
    env = load_sibling("tela_env")
    profiles_error = None
    try:
        profiles = env.read_json(env.PROFILES, "权重清单")
    except Exception as ex:                       # 权重清单缺失 → 只报告本机实际文件
        profiles = {}
        profiles_error = str(ex)[:300]
    inventory = env.load_inventory(profiles)

    out: dict = {
        "roots": [],
        "doctor": False,
        "doctor_error": None,
        "profiles_error": profiles_error,
        "checkpoints": [],
        "loras": [],
        "text_encoders": [],
        "vae": [],
        "installed": {"diffusion_models": [], "loras": [], "text_encoders": [], "vae": []},
    }

    tele = tela_bin or os.environ.get("TELA_BIN") or shutil.which("tela")
    models = models_dir or os.environ.get("TELA_MODELS")
    doctor_models: dict = {}
    if tele:
        try:
            doctor = env.run_doctor(tele, models)
            doctor_models = doctor.get("models") or {}
            out["doctor"] = True
        except Exception as ex:            # 探针失败只降级事实，不编造
            out["doctor_error"] = str(ex)[:300]
    roots = env.model_roots(doctor_models) if doctor_models else []
    out["roots"] = [str(r) for r in roots]
    files = env.files_by_dir(roots) if roots else {d: set() for d in env.MODEL_SUBDIRS}
    for sub, names in files.items():
        out["installed"].setdefault(sub, sorted(names))

    # 主干权重：登记的每一条（标装没装）+ 本机实际扫到但未登记的（用户自定义模型）
    registered_ckpts = set()
    for name, entry in sorted(inventory.items()):
        registered_ckpts.add(name)
        fmt = env.normalize_format(entry.get("format"))
        out["checkpoints"].append({
            "file": name,
            "format": fmt,
            "quant": entry.get("quant"),
            "capabilities": entry.get("capabilities") or {},
            "auto_select": bool(entry.get("auto_select", True)),
            "requires_cc": entry.get("requires_cc"),
            "installed": name in files.get("diffusion_models", set()),
            "registered": True,
            "origin": entry.get("_origin"),
            "note": entry.get("note") or entry.get("covers"),
        })
    for name in sorted(files.get("diffusion_models", set())):
        if name in registered_ckpts or not _is_weight(name):
            continue
        out["checkpoints"].append({
            "file": name,
            "format": None,
            "quant": None,
            "capabilities": {},
            "auto_select": False,
            "requires_cc": None,
            "installed": True,
            "registered": False,
            "origin": "local_scan",
            "note": "本机已装、权重清单未登记：列表只作推荐，用户显式指定时可选用；不参与自动选模",
        })

    # LoRA：登记的 + 装了但没登记的（后者标出来，别让界面只显示一半）
    registered = {}
    for lid, item in (profiles.get("loras") or {}).items():
        if not isinstance(item, dict):
            continue
        file = item.get("file")
        if not file:
            continue
        registered[file] = item
        out["loras"].append({
            "file": file,
            "id": lid,
            "repo": item.get("repo"),
            "note": item.get("note"),
            "required_mode": None,  # depends on the selected checkpoint, not LoRA filename
            "registered": True,
            "installed": file in files.get("loras", set()),
        })
    for name in sorted(files.get("loras", set())):
        if name in registered or not _is_weight(name):
            continue
        out["loras"].append({
            "file": name, "id": None, "repo": None,
            "note": "本机已装但权重清单未登记——模式与兼容性未经核对",
            "required_mode": None, "registered": False, "installed": True,
        })

    # 文本编码器 / VAE：登记 + 已装
    for item in (profiles.get("base_stack") or []) + (profiles.get("optional") or []):
        if not isinstance(item, dict) or not item.get("file"):
            continue
        row = {
            "file": item["file"],
            "id": item.get("id"),
            "dir": item.get("dir"),
            "required": bool(item.get("required")),
            "note": item.get("note"),
            "installed": item["file"] in files.get(item.get("dir") or "", set()),
        }
        if item.get("dir") == "text_encoders":
            out["text_encoders"].append(row)
        elif item.get("dir") == "vae":
            out["vae"].append(row)

    # 当前 LoRA 模式要求（哪个 profile 用哪种模式）
    out["lora_modes"] = {name: prof.get("lora_mode")
                          for name, prof in (profiles.get("profiles") or {}).items()
                          if isinstance(prof, dict)}
    return out


# ---------------------------------------------------------------- 兼容性检查


def is_prequant(quant: str | None) -> bool:
    """量化串是不是预量化家族（INT8 / INT4 / NVFP4 / W6A8 …）。"""
    text = str(quant or "").lower()
    return any(tok in text for tok in PREQUANT_TOKENS)


def find_checkpoint(cat: dict, file: str) -> dict | None:
    """在清单里按文件名找主干条目。"""
    for ck in ((cat.get("engines") or {}).get("tela") or {}).get("checkpoints") or []:
        if ck.get("file") == file:
            return ck
    return None


def check_compatibility(checkpoint: str | None, quant: str | None,
                        loras: list[dict] | None = None,
                        *, sampler: str | None = None,
                        catalog: dict | None = None, engine: str = "tela") -> list[dict]:
    """模型 / LoRA 组合的兼容性检查。

    出处只有一处：skills/python-script-generator/references/tela-engine.md §8 §9。
    拿不到证据的检查不做（例如本机没探到模型目录时，不说「没装」，说「没探到」）。
    """
    issues: list[dict] = []
    loras = loras or []
    if engine != "tela":
        return []  # CF must be validated against actual node schemas, not Tela modes.

    if checkpoint:
        ck = find_checkpoint(catalog or {}, checkpoint) if catalog else None
        observed = ((catalog or {}).get("engines") or {}).get("tela") or {}
        scanned = bool(observed.get("doctor")) and any(Path(p).is_dir() for p in observed.get("roots") or [])
        if ck is not None and not ck.get("installed") and scanned:
            issues.append({
                "code": "MODEL_NOT_INSTALLED", "level": "error", "parameter": "model.checkpoint",
                "message": f"主干 {checkpoint} 未安装到本机模型目录；先装权重再跑。",
            })
        if ck is not None and ck.get("quant") and quant and ck["quant"] != quant:
            issues.append({
                "code": "QUANT_NOT_REGISTERED_PAIR", "level": "warning",
                "parameter": "model.quant",
                "message": f"主干 {checkpoint} 登记的量化是 {ck['quant']!r}，"
                           f"当前用的是 {quant!r}；量化必须与主干成对（tela-engine.md §8）。",
            })

    for lo in loras:
        if not lo.get("enabled", True):
            continue
        file = str(lo.get("file") or "")
        mode = lo.get("mode")
        if mode is not None and mode not in LORA_MODES:
            issues.append({
                "code": "LORA_MODE_INVALID", "level": "error",
                "parameter": f"lora.{LEDGER._lora_stem(file)}.mode",
                "message": f"LoRA {file} 的模式 {mode!r} 非法；只能是 {' / '.join(LORA_MODES)}。",
            })
            continue
        if not LEDGER.tela_mode_allowed(checkpoint, quant, mode):
            issues.append({
                "code": "LORA_MODE_REQUIRES_PREDQUANT", "level": "error",
                "parameter": f"lora.{LEDGER._lora_stem(file)}.mode",
                "message": f"LoRA {file} 的模式 {mode!r} 与主干 {checkpoint!r} / {quant!r} 不兼容；"
                           "INT8/BF16 可 fold/branch/ref，低位主干限 branch/ref（tela-engine.md §9）。",
            })

    if str(sampler or "").lower() == "lcm" and not [x for x in loras
                                                    if x.get("enabled", True)]:
        issues.append({
            "code": "SAMPLER_REQUIRES_LORA", "level": "error", "parameter": "sampler.name",
            "message": "lcm 采样必须配 LoRA（tela-engine.md §9）；当前没有启用的 LoRA。",
        })
    return issues


# ---------------------------------------------------------------- 汇总


def build_catalog(repo: Path | None = None, *, engines=("comfyui", "tela"),
                  project_dir: Path | None = None, models_dir: str | None = None,
                  cf_roots=()) -> dict:
    repo = Path(repo or REPO)
    cat: dict = {"schema_version": CATALOG_SCHEMA, "engines": {}}
    if "comfyui" in engines:
        roots, type_paths, other = comfyui_paths(project_dir, cf_roots)
        cat["engines"]["comfyui"] = comfyui_models(roots, type_paths)
        cat["engines"]["comfyui"]["other_paths"] = other
    if "tela" in engines:
        cat["engines"]["tela"] = tela_models(models_dir)
    return cat


def summarize(cat: dict) -> str:
    lines = [f"模型清单（{cat.get('schema_version')}）"]
    for engine, data in (cat.get("engines") or {}).items():
        lines.append(f"· {engine}")
        if engine == "comfyui":
            lines.append(f"    模型根：{'、'.join(data.get('roots') or []) or '（未发现）'}")
            for sub, names in (data.get("dirs") or {}).items():
                if names:
                    lines.append(f"    {sub}：{len(names)} 个（{'、'.join(names[:4])}"
                                 f"{'…' if len(names) > 4 else ''}）")
        else:
            lines.append(f"    模型根：{'、'.join(data.get('roots') or []) or '（未探到）'}"
                         + (f"（doctor 失败：{data.get('doctor_error')}）"
                            if data.get("doctor_error") else ""))
            for ck in data.get("checkpoints") or []:
                mark = "已装" if ck.get("installed") else "未装"
                reg = "已登记" if ck.get("registered", True) else "未登记（本地自定义）"
                lines.append(f"    主干 {ck['file']}｜{ck.get('format')}｜{mark}｜{reg}"
                             f"｜auto_select={ck.get('auto_select')}")
            for lo in data.get("loras") or []:
                mark = "已装" if lo.get("installed") else "未装"
                reg = "已登记" if lo.get("registered") else "未登记"
                lines.append(f"    LoRA {lo['file']}｜{mark}｜{reg}"
                             f"｜模式要求 {lo.get('required_mode') or '（未定）'}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="模型 / LoRA 清单（model-catalog/v1）")
    ap.add_argument("--engine", action="append", choices=["comfyui", "tela"],
                    help="要盘点的引擎（可重复；缺省两个都盘）")
    ap.add_argument("--models-root", action="append", default=[],
                    help="CF 的模型根（可重复）")
    ap.add_argument("--models", help="Tela 的模型目录（缺省读 TELA_MODELS）")
    ap.add_argument("--project", help="工程目录（用于读 extra_model_paths.yaml）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    engines = tuple(args.engine) if args.engine else ("comfyui", "tela")
    cat = build_catalog(engines=engines,
                        project_dir=Path(args.project) if args.project else None,
                        models_dir=args.models, cf_roots=args.models_root)
    if args.json:
        print(json.dumps(cat, ensure_ascii=False, indent=2))
    else:
        print(summarize(cat))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
