#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tela 环境探针（只读）：找到 tela、读 doctor 报告、按权重清单核对，列出缺什么与官方下载命令。

`check` / `resolve-ref2va` 只读，不下载、不安装、不改任何文件；`ensure-ref2va` 是唯一例外，
只在显式 `--yes` 时把官方底模下载到 Tela 模型目录，默认 dry-run。装完再跑一次探针。
权重清单的唯一事实来源是 templates/tela/profiles.json。

用法:
  python tools/tela_env.py check [--profile int8|w6a8|int4|nvfp4|nvfp4_hybrid] [--template <模板文件名>]...
                                 [--project <project.json>] [--tela-bin <路径>] [--models <目录>] [--json]

  不给 --project：按权重方案核对。--profile 缺省 int8（官方 INT8 Ref2VA；8 GB 显存档由 vram_guidance 指到
  w6a8）；16GB 档由 resolve-ref2va 选 Tela 原生的 minimax-h3-ref2va-nvfp4；ComfyUI 打包的 b25-49 NVFP4
  不被 Tela 接受，不参与自动选模；INT4 专用权重必须显式指定；
  --template 缺省只核对 templates/tela/tela-video-ref2va.json 需要的那份权重，可重复给出。
  给了 --project：按构建出的 project.json 里实际用到的 Tela 模板核对（最准）。

退出码: 0 环境就绪；1 有缺失或不满足（逐条列出）；2 探针自身无法运行（找不到 tela / doctor 失败）。
  --json 下三种退出码都输出一个 JSON 对象；退出码 2 时是 {"ok": false, "probe_error": "…"}，不带缺失清单。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

def _profiles_path() -> Path:
    """权重清单的唯一事实来源，按“任务内副本 → 仓库 → H3_SKILLPACK_ROOT”找。

    本探针会被复制进任务目录（build.py），此时 <task>/tools/tela_env.py 的上一级
    是任务根而不是仓库根。任务内副本 <task>/tela/profiles.json 让任务脱离仓库也能
    起服；找不到才回落到仓库或显式指定的 skillpack 根。"""
    here = Path(__file__).resolve()
    env = os.environ.get("H3_TELA_PROFILES")
    if env and Path(env).is_file():
        return Path(env)
    cands = [here.parents[1] / "tela" / "profiles.json",
             here.parents[1] / "templates" / "tela" / "profiles.json"]
    root = os.environ.get("H3_SKILLPACK_ROOT")
    if root:
        cands.append(Path(root) / "templates" / "tela" / "profiles.json")
    for c in cands:
        if c.is_file():
            return c
    return cands[1]


PROFILES = _profiles_path()
GUIDE = "TELA_SETUP_GUIDE.md"
TELA_CLASSES = ("TelaVideo", "TelaImage")
BLACKWELL = (120, 121)
MODEL_SUBDIRS = ("diffusion_models", "loras", "text_encoders", "vae")
# doctor 的 format 标签 → profiles.runtime_compatibility 的键。只认明确列出的标签，
# 其余一律归 UNKNOWN 并 fail closed：doctor 的 format 由文件名规则推出，不是张量验证。
FORMAT_ALIASES = {"NVFP4": "NVFP4", "INT4": "INT4", "INT8": "INT8",
                  "BF16": "BF16", "W6A8": "W6A8"}


class ProbeError(Exception):
    """探针自身跑不起来（不是环境缺东西）。"""


def read_json(path: Path, label: str):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ProbeError(f"{label} 不存在：{path}")
    except (OSError, ValueError) as e:
        raise ProbeError(f"{label} 读取失败：{e}")


BUILD_DIR_RE = re.compile(r"^tela-v(\d+)\.(\d+)\.(\d+)$")


def newer_build_note(tela: str) -> str:
    """TELA_BIN 指向旧二进制、而同目录 build/ 下已有更新时的提醒。

    版本取自目录名（build/tela-vX.Y.Z/bin/tela[.exe]），不额外跑子进程；
    只提示、不改环境：探测到的版本才是实际会跑的版本，装新包不等于用上新包。"""
    p = Path(tela).resolve()
    if p.parent.name != "bin":
        return ""
    m = BUILD_DIR_RE.match(p.parent.parent.name)
    build = p.parent.parent.parent
    if not m or build.name != "build" or not build.is_dir():
        return ""
    cur = tuple(int(x) for x in m.groups())
    best = None
    for d in build.iterdir():
        dm = BUILD_DIR_RE.match(d.name)
        if not dm:
            continue
        v = tuple(int(x) for x in dm.groups())
        exe = d / "bin" / ("tela.exe" if os.name == "nt" else "tela")
        if exe.is_file() and v > cur and (best is None or v > best[0]):
            best = (v, d.name, exe)
    if not best:
        return ""
    cur_s = ".".join(map(str, cur))
    new_s = ".".join(map(str, best[0]))
    return (f"tela 当前用的是 {cur_s}（{p}），但 {build} 下已有更新的 {best[1]}（{new_s}）。"
            f"要用新版请改 TELA_BIN，或在命令里传 --tela-bin \"{best[2]}\"；"
            f"否则生成仍跑 {cur_s}")


def _compat_module():
    """同目录的 compat.py（构建时随探针一起复制进工程）；缺了就不展示兼容性，不报错。"""
    path = Path(__file__).resolve().parent / "compat.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_h3_compat", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_doctor(tela: str, models: str | None) -> dict:
    """tela doctor --json 的报告。CUDA 初始化可能较慢，给 5 分钟。"""
    cmd = [tela, "doctor", "--json"] + (["--models", models] if models else [])
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ProbeError(f"运行 tela doctor 失败（{tela}）：{e}")
    text = (r.stdout or "") if "{" in (r.stdout or "") else (r.stderr or "")
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        tail = (r.stderr or r.stdout or "").strip()[-600:]
        raise ProbeError(f"tela doctor 没有返回 JSON（退出码 {r.returncode}）：{tail}")
    try:
        return json.loads(text[a:b + 1])
    except ValueError as e:
        raise ProbeError(f"tela doctor 的输出不是合法 JSON：{e}")


def templates_of(project: dict, root: Path) -> list[tuple[str, dict]]:
    """Read the actual per-Job effective template, including compiled parameters."""
    out, seen, cache = [], set(), {}
    def add(name, params=None, jid=None):
        if not name:
            return
        if name not in cache:
            graph = read_json(root / name, f"工作流 {name}")
            if not (isinstance(graph, dict) and len(graph) == 1
                    and isinstance(next(iter(graph.values())), dict)
                    and next(iter(graph.values())).get("class_type") in TELA_CLASSES):
                raise ProbeError(f"{name} 不是 Tela 模板（engine=tela 要求单节点 TelaVideo / TelaImage）")
            cache[name] = graph
        graph = json.loads(json.dumps(cache[name]))
        for pid, row in sorted((params or {}).items()):
            mapping = row.get("mapping") or {}
            ins = (graph.get(str(mapping.get("node"))) or {}).get("inputs")
            field = mapping.get("field")
            if not isinstance(ins, dict) or field not in ins:
                raise ProbeError(f"{jid}/{pid}: 参数映射没有真实槽 {mapping}")
            ins[field] = row.get("value")
        ins = next(iter(graph.values())).get("inputs") or {}
        key = (name, json.dumps(ins, sort_keys=True, ensure_ascii=False))
        if key in seen:
            return
        seen.add(key)
        out.append((f"{name}#{jid}" if params and jid else name, ins))

    scenes = project.get("scenes") or []
    if scenes:
        for sc in scenes:
            add(sc.get("video_workflow") or project.get("video_workflow"), sc.get("parameters"), sc.get("id"))
    else:
        add(project.get("video_workflow"))
    if project.get("assets"):
        add(project.get("image_workflow"))
    return out


def download_hint(item: dict, models_dir: str) -> tuple[str, str]:
    """官方下载命令 + 落位说明。仓库内路径的第一段就是模型目录的子目录名时可以直接落到位；
    DiT 在仓库里放在 dit/，要先下到别处再移进 diffusion_models/。"""
    repo, path, target = item.get("repo"), item.get("path_in_repo"), item["dir"]
    if not repo:
        return (f"huggingface-cli download <仓库> {item['file']} --local-dir <下载目录>",
                f"仓库地址见 {GUIDE}；把文件放到 {target}/")
    if not path:
        return (f"huggingface-cli download {repo} {item['file']} --local-dir <下载目录>",
                f"仓库 {repo}；仓库内路径以仓库页面为准；把文件放到 {target}/")
    if path.split("/")[0] == target:
        return (f"huggingface-cli download {repo} {path} --local-dir \"{models_dir}\"",
                f"直接落到位：{target}/{item['file']}")
    return (f"huggingface-cli download {repo} {path} --local-dir <下载目录>",
            f"下好后把 {item['file']} 移到模型目录的 {target}/（官方做法）")


def normalize_format(raw) -> str:
    """doctor 的 format 标签归一化；不认识的一律 UNKNOWN（fail closed）。"""
    label = "".join(ch for ch in str(raw or "").upper() if ch.isalnum())
    return FORMAT_ALIASES.get(label, "UNKNOWN")


def model_roots(models: dict) -> list[Path]:
    """tela 实际搜索的模型根集合（doctor.models.roots 里存在的 + models.dir），去重保序。"""
    roots: list[Path] = []
    seen: set[str] = set()
    cands = [str(r.get("path") or "") for r in (models.get("roots") or [])
             if isinstance(r, dict) and r.get("exists")]
    cands.append(str(models.get("dir") or ""))
    for c in cands:
        if not c:
            continue
        key = os.path.normcase(os.path.abspath(c))
        if key in seen:
            continue
        seen.add(key)
        roots.append(Path(c))
    return roots


def files_by_dir(roots: list[Path]) -> dict[str, set[str]]:
    """按模型子目录分组的实际文件名。跨目录合并会把放错目录的权重当成已安装。"""
    out: dict[str, set[str]] = {d: set() for d in MODEL_SUBDIRS}
    for root in roots:
        if not root.is_dir():
            continue
        for d in MODEL_SUBDIRS:
            sub = root / d
            if not sub.is_dir():
                continue
            out[d].update(p.name for p in sub.iterdir() if p.is_file())
    return out


def load_inventory(profiles: dict) -> dict[str, dict]:
    """文件名 → 权重条目（profiles.*.checkpoints 与 local_inventory 合并）。"""
    inv: dict[str, dict] = {}
    for prof_name, prof in (profiles.get("profiles") or {}).items():
        if not isinstance(prof, dict):
            continue
        for key, ck in (prof.get("checkpoints") or {}).items():
            if not isinstance(ck, dict) or not ck.get("file"):
                continue
            entry = dict(ck)
            entry.setdefault("format", None)
            entry.setdefault("quant", prof.get("quant"))
            entry.setdefault("capabilities", {})
            entry.setdefault("requires_cc", prof.get("requires_cc"))
            entry.setdefault("auto_select", True)
            entry.setdefault("prefer_for_cc", prof.get("prefer_for_cc"))
            entry["_origin"] = f"profiles.{prof_name}.{key}"
            inv[ck["file"]] = entry
    for name, ck in (profiles.get("local_inventory") or {}).items():
        if str(name).startswith("_") or not isinstance(ck, dict):
            continue
        entry = dict(ck)
        entry.setdefault("file", name)
        entry["_origin"] = "local_inventory"
        inv[name] = entry
    return inv


def fp16_video_decoder(quant):
    return "vae-video-dec=fp16" in [x.strip() for x in str(quant or "").split(",")]


def video_decoder_stack(base, optional, quants):
    """Use the union of the actual Job decoders, retaining all other dependencies."""
    selected = {fp16_video_decoder(q) for q in quants}
    if True not in selected:
        return base
    fp16 = next((row for row in optional if row.get("id") == "video_vae_fp16"), None)
    if not fp16 or not fp16.get("file") or fp16.get("dir") != "vae":
        raise ProbeError("profiles.json 缺少 video_vae_fp16 权重定义")
    return [row for row in base if False in selected or row.get("id") != "video_vae"] + [fp16]


def quant_formats(profiles: dict, quant: str | None) -> set[str]:
    """请求量化串 → 它可能属于的格式集合（runtime_compatibility 反查）。

    同一套量化配方可以被多个权重格式共用：w6a8 这类 6bit 权重在 Tela 里没有独立量化项，
    只能请求 dit=int8，所以 INT8 与 W6A8 会共用同一个配方串。返回集合而不是单个格式，
    免得把这种「共享配方」误判成 checkpoint 与 quant 不成对。
    """
    # Compare only registered recipes. FP16 changes the decoder file, not the DiT format.
    def recipe(value):
        return sorted("vae-video-dec=int8" if x.strip() == "vae-video-dec=fp16" else x.strip()
                      for x in str(value or "").split(",") if x.strip())
    q = recipe(quant)
    if not q:
        return set()
    out: set[str] = set()
    for fmt, rule in (profiles.get("runtime_compatibility") or {}).items():
        if str(fmt).startswith("_") or not isinstance(rule, dict):
            continue
        if recipe(rule.get("quant")) == q:
            out.add(normalize_format(fmt))
    return out




def resolve_ref2va(a: argparse.Namespace) -> int:
    """从 tela doctor 的实际扫描结果里选一个可自动使用的 Ref2VA 视频权重。

    绝不省略 --checkpoint：没有合格候选就退出非零，让 tela serve 无从回退到发行包
    presets/default.txt。“文件存在 / doctor 识别 / 与当前运行时兼容”是三件事，
    这里只认第三件。
    """
    profiles = read_json(PROFILES, "权重清单")
    tela = a.tela_bin or os.environ.get("TELA_BIN") or shutil.which("tela")
    if not tela:
        raise ProbeError(f"找不到 tela 可执行文件（--tela-bin、环境变量 TELA_BIN、PATH 都没有）。"
                         f"安装步骤见 {GUIDE}")
    rep = run_doctor(tela, a.models)
    gpu, models = rep.get("gpu") or {}, rep.get("models") or {}
    cc = gpu.get("cc")
    gpu_state = gpu_support_state(gpu)
    if gpu_state != "supported":
        out = {"ok": False, "error": "gpu not supported by tela",
               "gpu": {"name": gpu.get("name"), "cc": cc, "support": gpu.get("support")},
               "next": gpu_support_message(gpu, gpu_state)}
        if getattr(a, "json", False):
            print(json.dumps(out, ensure_ascii=True, indent=2))
        else:
            print("RESOLVE FAILED: " + out["error"])
            print("  " + out["next"])
        return 1
    inv = load_inventory(profiles)
    compat = profiles.get("runtime_compatibility") or {}
    res = profiles.get("resolver") or {}
    priority = [normalize_format(x) for x in (res.get("priority") or [])]
    never_auto = {normalize_format(x) for x in (res.get("never_auto_select") or [])}
    never_auto_files = {str(x) for x in (res.get("never_auto_files") or [])}
    require = res.get("require") or {"video": True}
    need_audio = bool(getattr(a, "need_audio", True))
    rec = recommend_vram(profiles, gpu.get("vram_total_mb"))
    # 官方底模对齐：official_defaults.ref2va.allow_fallback=false 时，自动解析只认
    # official=true 的权重；本地 hybrid / 社区融合权重必须由用户显式 --checkpoint 指定。
    # 以前这里只写声明、不执行，才会出现「声明官方、实际跑 hybrid」。
    official_only = not bool((profiles.get("official_defaults") or {})
                             .get("ref2va", {}).get("allow_fallback", True))

    doctor_cks = models.get("checkpoints") or []
    installed = [c.get("name") for c in doctor_cks if isinstance(c, dict) and c.get("name")]
    rejected: list[dict] = []
    cands: list[dict] = []

    def reject(name: str, reason: str) -> None:
        rejected.append({"name": name, "reason": reason})

    for ck in doctor_cks:
        if not isinstance(ck, dict):
            continue
        name = str(ck.get("name") or "")
        if not name:
            continue
        doc_fmt_raw = ck.get("format")
        doc_fmt = normalize_format(doc_fmt_raw)
        entry = inv.get(name)
        if not entry:
            reject(name, "未登记：profiles.json 没有这份文件的能力/格式声明，不能作为自动推荐/自动选模候选；"
                         "用户显式指定且本机文件存在时仍可直接使用")
            continue
        declared = normalize_format(entry.get("format")) if entry.get("format") else ""
        fmt = declared or doc_fmt
        rule = compat.get(fmt) or compat.get("UNKNOWN") or {}
        # doctor 的 format 由文件名规则推出。标签与登记不一致时以登记为准；
        # 若该格式不可自动选用，直接拒绝——不能把 doctor 的文本标签当成可用证明。
        if declared and doc_fmt and declared != doc_fmt and not rule.get("auto_select"):
            reject(name, f"doctor 标为 {doc_fmt_raw}，登记为 {entry.get('format')}；"
                         f"该格式未通过运行时兼容验证（auto_select=false）")
            continue
        caps = entry.get("capabilities") or {}
        if require.get("video") and not caps.get("video"):
            reject(name, "缺少 video 能力，不能用于 Ref2VA 视频生成")
            continue
        if need_audio and not caps.get("audio"):
            reject(name, "缺少 audio 能力，当前模板 audio=generate 需要出声")
            continue
        if not entry.get("auto_select"):
            reject(name, "条目 auto_select=false（未验证或仅限其它用途）")
            continue
        if official_only and not entry.get("official"):
            # 8GB 档官方没有发布 Ref2VA 权重，保留登记过的 W6A8 兼容档；
            # 其余本地 hybrid / 社区权重一律不冒充官方底模。
            if not (rec.get("tier") == "8gb" and fmt == "W6A8"):
                reject(name, "官方底模对齐已开启（allow_fallback=false）；"
                             "本地 hybrid / 社区权重不参与自动解析，"
                             "请先运行 tela setup ensure --yes，或显式指定 --checkpoint")
                continue
        if not rule.get("auto_select"):
            reject(name, f"格式 {fmt} 未列入可自动选用（fail closed）")
            continue
        if fmt == "NVFP4" and rec.get("tier") != "16gb" and getattr(a, "profile", None) != "nvfp4":
            reject(name, f"NVFP4 只在 16GB 档自动选用；当前是 {rec.get('tier')} 档，"
                         "要跑请显式 --profile nvfp4")
            continue
        req_cc = entry.get("requires_cc") or rule.get("requires_cc")
        if req_cc and cc not in req_cc:
            reject(name, f"需要 compute capability {req_cc}，本机是 sm_{cc}")
            continue
        if fmt in never_auto:
            reject(name, f"格式 {fmt} 不在自动选用范围（按模式拆分权重，默认只用融合主干；要跑请显式 --profile int4）")
            continue
        if name in never_auto_files:
            reject(name, f"权重 {name} 是按模式拆分的专用模型，不在自动选用范围（默认只用融合主干；要跑请显式 --profile nvfp4 / --profile int4）")
            continue
        quant = entry.get("quant") or rule.get("quant")
        if not quant:
            reject(name, f"格式 {fmt} 没有可请求的量化配方")
            continue
        cands.append({"name": name, "format": fmt, "quant": quant,
                      "capabilities": caps, "origin": entry.get("_origin"),
                      "source": entry.get("source"),
                      "official": bool(entry.get("official")),
                      "lora": entry.get("lora"),
                      "lora_mode": entry.get("lora_mode"),
                      "sha256": entry.get("sha256"),
                      "validated_tela_version": entry.get("validated_tela_version"),
                      "validated_gpu_cc": entry.get("validated_gpu_cc"),
                      "prefer": 1 if (entry.get("prefer_for_cc") and cc in entry["prefer_for_cc"]) else 0,
                      "order": priority.index(fmt) if fmt in priority else len(priority)})

    # 排序：先官方权重，再按 format_by_vram_tier 给当前显存档的首选格式（8gb→W6A8、16gb→NVFP4），
    # 再看当前显存档位有没有指定格式（8GB → W6A8），再按 profiles.resolver.priority，
    # 同格式内按文件名。显存档位只用来提前某个格式，不改变候选是否合格——缺了就回落。
    tier_raw = (res.get("format_by_vram_tier") or {}).get(rec.get("tier"))
    tier_pref = normalize_format(tier_raw) if tier_raw else None
    cands.sort(key=lambda x: (0 if x.get("official") else 1,
                              0 if x.get("prefer") else 1,
                              0 if tier_pref and x["format"] == tier_pref else 1,
                              x["order"], x["name"]))
    models_dir = str(models.get("dir") or "")
    if not cands:
        out = {"ok": False, "error": "no compatible Ref2VA checkpoint",
               "installed_checkpoints": installed,
               "rejected_checkpoints": rejected,
               "gpu": {"name": gpu.get("name"), "cc": cc},
               "models_dir": models_dir,
               "next": "没有可自动选用的 Ref2VA 权重。按 rejected_checkpoints 的 reason 处理后重试；"
                       f"安装步骤见 {GUIDE}。绝不允许省略 --checkpoint 让 tela serve 回退到发行包 preset。"}
        if a.json:
            print(json.dumps(out, ensure_ascii=True, indent=2))
        else:
            print("RESOLVE FAILED: " + out["error"])
            print("  已识别：" + ("、".join(installed) or "（无）"))
            for r in rejected:
                print(f"  - 拒绝 {r['name']}：{r['reason']}")
            print("  " + out["next"])
        return 1

    best = cands[0]
    provenance = {"source": best.get("source"), "sha256": best.get("sha256"),
                  "validated_tela_version": best.get("validated_tela_version"),
                  "validated_gpu_cc": best.get("validated_gpu_cc")}
    provenance_warnings = []
    if str(best.get("source") or "").lower() == "local" and not provenance["validated_tela_version"]:
        provenance_warnings.append(
            f"{best['name']} 是本地权重，没有上游来源 / SHA256 / 实测版本记录；"
            "换机器或换 Tela 版本后先核对文件哈希并跑 engine_smoke_matrix 再批量生成")
    out = {"ok": True, "checkpoint": best["name"], "quant": best["quant"],
           "format": best["format"], "capabilities": best["capabilities"],
           "official": bool(best.get("official")),
           "lora": best.get("lora"), "lora_mode": best.get("lora_mode"),
           "vram_budget": rec.get("vram_budget"), "vram_tier": rec.get("tier"),
           "vram_preferred_format": tier_pref or None,
           "tela_text_quant": rec.get("tela_text_quant"),
           "vram_detected": bool(gpu.get("vram_total_mb") and float(gpu["vram_total_mb"]) > 0),
           "models_dir": models_dir, "source": "tela doctor",
           "origin": best["origin"], "gpu": {"name": gpu.get("name"), "cc": cc},
           "provenance": provenance, "provenance_warnings": provenance_warnings,
           "rejected_checkpoints": rejected}
    if a.json:
        print(json.dumps(out, ensure_ascii=True, indent=2))
    else:
        print(f"checkpoint : {best['name']}")
        print(f"quant      : {best['quant']}")
        print(f"format     : {best['format']}（{best['origin']}）")
        print(f"模型目录   : {models_dir}")
        cap = best["capabilities"]
        print("能力       : " + ("、".join(k for k in ("image", "video", "audio") if cap.get(k)) or "（未声明）"))
        for r in rejected:
            print(f"  跳过 {r['name']}：{r['reason']}")
        for w in provenance_warnings:
            print("  注意：" + w)
    return 0


# ---------------------------------------------------------------- 能力位解析（P0-1）
RESOLVE_SCHEMA = "tela-resolve-result/v1"
SIX_ITEMS = ("task_mode", "weight", "hardware", "input_slots", "conflicts", "consumed_by")


def registration_gaps(unit: dict) -> list[dict]:
    """六项登记的完整性检查。

    conflicts 为空数组合法：它表示「已确认无冲突」。consumed_by 为空不合法：
    注册了却没人消费，就是死配置。
    """
    gaps: list[dict] = []
    for key in SIX_ITEMS:
        if key not in unit:
            gaps.append({"item": key, "reason": "字段缺失"})
    w = unit.get("weight")
    if isinstance(w, dict):
        ck, q = w.get("checkpoint"), w.get("quant")
        if bool(ck) != bool(q):
            gaps.append({"item": "weight",
                         "reason": "checkpoint 与 quant 必须成对登记，不能只写一半"})
        elif not ck:
            gaps.append({"item": "weight", "reason": "权重与量化都未登记"})
    elif "weight" in unit:
        gaps.append({"item": "weight", "reason": "权重与量化都未登记"})
    hw = unit.get("hardware")
    if isinstance(hw, dict) and hw.get("min_vram_gb") in (None, ""):
        gaps.append({"item": "hardware", "reason": "最低显存未登记"})
    slots = unit.get("input_slots")
    if isinstance(slots, dict) and not any(isinstance(v, int) and v > 0 for v in slots.values()):
        gaps.append({"item": "input_slots", "reason": "没有任何输入槽"})
    if "consumed_by" in unit and not unit.get("consumed_by"):
        gaps.append({"item": "consumed_by",
                     "reason": "没有真实消费该能力的执行阶段（注册了没人用）"})
    return gaps


def _emit_resolve(out: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(out, ensure_ascii=True, indent=2))
        return
    print(f"能力位     : {out.get('task')}（{out.get('status')}）")
    print(f"结论       : {'可执行' if out.get('ok') else '拒绝'}")
    if out.get("selected_model"):
        print(f"权重       : {out['selected_model']}")
        print(f"量化       : {out.get('quant')}")
    for m in out.get("missing") or []:
        print(f"  缺 {m.get('item')}：{m.get('reason')}")
    if out.get("known_tasks"):
        print("已登记能力 : " + "、".join(out["known_tasks"]))
    if out.get("next_action"):
        print(f"下一步     : {out['next_action']}")
    if out.get("next_action_detail"):
        print(f"             {out['next_action_detail']}")


def resolve_task(a: argparse.Namespace) -> int:
    """按能力位解析。三种结论分开报，绝不合并成一句 ok：

    - 登记不全 → FIX_CAPABILITY_REGISTRATION
    - 登记齐但没验证 → VERIFY_CAPABILITY
    - 已验证但本机缺模板/权重 → RESOLVE_DEPENDENCIES
    - 全齐 → READY

    只读 profiles.json 与文件系统；不启动 tela、不跑 doctor、不碰模型。
    """
    profiles = read_json(PROFILES, "权重清单")
    units = (profiles.get("capability_units") or {}).get("units") or {}
    task = (getattr(a, "task", None) or "").strip()
    as_json = bool(getattr(a, "json", False))
    base = {"schema": RESOLVE_SCHEMA, "task": task, "registry": str(PROFILES)}

    if not task or task not in units:
        out = dict(base, ok=False, status="unknown", selected_model=None, quant=None,
                   known_tasks=sorted(units),
                   missing=[{"item": "task_mode",
                             "reason": f"未登记的能力位：{task or '(空)'}"}],
                   next_action="FIX_CAPABILITY_REGISTRATION",
                   next_action_detail="可用的能力位见 known_tasks；新增能力必须补齐六项登记")
        _emit_resolve(out, as_json)
        return 2

    unit = units[task]
    status = str(unit.get("status") or "unverified")
    blockers = [{"item": "declared_blocker", "reason": b}
                for b in (unit.get("blocked_by") or [])]
    requirements = {k: unit.get(k) for k in SIX_ITEMS}
    requirements["workflow"] = unit.get("workflow")
    requirements["notes"] = unit.get("note")

    gaps = registration_gaps(unit)
    upstream = unit.get("upstream") or {}
    if upstream.get("supported") is False:
        # 基线里根本没有这个入口：补登记不会让它可用，必须单独报，别混进"登记不全"。
        out = dict(base, ok=False, status=status, selected_model=None, quant=None,
                   requirements=requirements,
                   missing=[{"item": "upstream",
                             "reason": upstream.get("evidence") or
                                       f"当前基线 {upstream.get('version')} 没有该能力入口"}],
                   next_action="UNAVAILABLE_ON_BASELINE",
                   next_action_detail="当前 tela 基线没有这条能力的入口；等基线升级，或改走其它通道")
        _emit_resolve(out, as_json)
        return 1

    if gaps:
        out = dict(base, ok=False, status=status, selected_model=None, quant=None,
                   requirements=requirements, missing=gaps + blockers,
                   next_action="FIX_CAPABILITY_REGISTRATION",
                   next_action_detail="先补齐六项登记；缺项的能力位不允许被任何解析选中")
        _emit_resolve(out, as_json)
        return 1

    if status != "verified":
        if status == "degraded":
            # degraded = 有真跑记录但已知受限。再让它"去验证"是错的，
            # 它需要的是把限制处理掉或显式接受限制。
            out = dict(base, ok=False, status=status, selected_model=None, quant=None,
                       requirements=requirements, missing=blockers,
                       next_action="RESOLVE_DEPENDENCIES",
                       next_action_detail="有真跑记录但存在已知限制（见 blocked_by）；"
                                          "可用，但不得被自动选用，须由导演显式指定")
        else:
            out = dict(base, ok=False, status=status, selected_model=None, quant=None,
                       requirements=requirements, missing=blockers,
                       next_action="VERIFY_CAPABILITY",
                       next_action_detail="六项登记已齐，但没有真跑记录；未验证能力不得被自动选用")
        _emit_resolve(out, as_json)
        return 1

    # 已验证：检查执行前置（模板、权重在场）。没给 --models 就不猜本机目录。
    missing: list[dict] = []
    wf = unit.get("workflow")
    if not wf:
        missing.append({"item": "workflow", "reason": "未登记模板路径"})
    else:
        wf_path = Path(__file__).resolve().parents[1] / wf
        if not wf_path.is_file():
            missing.append({"item": "workflow", "reason": f"模板不存在：{wf}"})

    weight = unit.get("weight") or {}
    ckpt = weight.get("checkpoint")
    models = getattr(a, "models", None)
    if ckpt and models:
        have = files_by_dir(model_roots({"dir": models}))
        if not any(ckpt in files for files in have.values()):
            missing.append({"item": "weight",
                            "reason": f"模型目录里没有 {ckpt}；按需下载，不自动拉取"})

    if missing:
        out = dict(base, ok=False, status=status, selected_model=None,
                   quant=weight.get("quant"), requirements=requirements, missing=missing,
                   next_action="RESOLVE_DEPENDENCIES",
                   next_action_detail="能力已验证，但本机缺模板或权重；补齐后重跑 resolve")
        _emit_resolve(out, as_json)
        return 1

    out = dict(base, ok=True, status=status, selected_model=ckpt,
               quant=weight.get("quant"), format=weight.get("format"),
               requirements=requirements, missing=[], next_action="READY",
               next_action_detail="能力已验证且依赖齐备，可交给执行层")
    _emit_resolve(out, as_json)
    return 0


def capabilities_summary(profiles: dict) -> dict:
    """能力位总览。登记完整性由 registration_gaps 判定，不另立一套口径。"""
    units = (profiles.get("capability_units") or {}).get("units") or {}
    rows = []
    for task in sorted(units):
        u = units[task]
        gaps = registration_gaps(u)
        status = str(u.get("status") or "unverified")
        upstream = u.get("upstream") or {}
        if upstream.get("supported") is False:
            nxt = "UNAVAILABLE_ON_BASELINE"
        elif gaps:
            nxt = "FIX_CAPABILITY_REGISTRATION"
        elif status == "degraded":
            nxt = "RESOLVE_DEPENDENCIES"
        elif status != "verified":
            nxt = "VERIFY_CAPABILITY"
        else:
            nxt = "RESOLVE_DEPENDENCIES"
        rows.append({
            "task": task,
            "status": status,
            "registration": "incomplete" if gaps else "complete",
            "next_action": nxt,
            "registration_gaps": [g["item"] for g in gaps],
            "gaps": gaps,
            "upstream_supported": upstream.get("supported"),
            "consumed_by": u.get("consumed_by"),
            "workflow": u.get("workflow"),
        })
    summary: dict[str, int] = {}
    for r in rows:
        summary[r["status"]] = summary.get(r["status"], 0) + 1
    return {"schema": "tela-capabilities/v1", "registry": str(PROFILES),
            "count": len(rows), "summary": summary, "units": rows}


def cmd_capabilities(a: argparse.Namespace) -> int:
    doc = capabilities_summary(read_json(PROFILES, "权重清单"))
    if getattr(a, "json", False):
        print(json.dumps(doc, ensure_ascii=True, indent=2))
        return 0
    print(f"能力位 {doc['count']} 个：" + "、".join(f"{k}={v}" for k, v in doc["summary"].items()))
    for r in doc["units"]:
        if r["registration"] == "complete":
            mark = "OK"
        else:
            # 打印原因而不是只列字段名：「字段没填」和「填了 null（确实没人消费）」
            # 是两件事，前者是欠账，后者是链路没接通。
            mark = " | ".join(f"{g['item']}：{g.get('reason', '')}" for g in r.get("gaps") or [])
            mark = "待补齐 " + mark
        print(f"  {r['task']:<22} {r['status']:<11} {r['next_action']:<28} {mark}")
    return 0


def cmd_doctor(a: argparse.Namespace) -> int:
    """转发 tela doctor 的只读扫描结果。不启动服务、不加载权重。"""
    tela = getattr(a, "tela_bin", None) or os.environ.get("TELA_BIN") or shutil.which("tela")
    if not tela:
        raise ProbeError(f"找不到 tela 可执行文件（--tela-bin、环境变量 TELA_BIN、PATH 都没有）。"
                         f"安装步骤见 {GUIDE}")
    rep = run_doctor(tela, getattr(a, "models", None))
    if getattr(a, "json", False):
        print(json.dumps({"schema": "tela-doctor/v1", "tela": str(tela),
                          "report": rep}, ensure_ascii=True, indent=2))
        return 0
    gpu = rep.get("gpu") or {}
    print(f"tela     : {tela}")
    print(f"显卡     : {gpu.get('name') or '未检测到'}（sm_{gpu.get('cc')}）")
    cks = (rep.get("models") or {}).get("checkpoints") or []
    print("已识别权重 : " + ("、".join(str(c.get("name")) for c in cks if isinstance(c, dict)) or "（无）"))
    return 0


# Tela README 明确只支持 RTX 30/40/50（sm_86 / sm_89 / sm_120 / sm_121）；
# sm_75（Turing / RTX 20）与 sm_80（A100/H100）明确不支持。
TELA_UNSUPPORTED_CC = frozenset((75, 80))

def gpu_support_state(gpu: dict) -> str:
    """supported / untested / unsupported / unavailable。

    doctor 只给 supported/untested，没有单独的 unsupported；sm_75/sm_80 由本包按官方
    README 明确拒绝。缺字段的旧版 doctor 按 CUDA 可用处理，不凭空放行新架构。
    """
    if not gpu.get("ok"):
        return "unavailable"
    support = str(gpu.get("support") or "").strip().lower()
    cc = gpu.get("cc")
    if support in ("unsupported", "not_supported") or cc in TELA_UNSUPPORTED_CC:
        return "unsupported"
    if support == "untested":
        return "untested"
    return "supported"


def gpu_support_message(gpu: dict, state: str) -> str:
    cc = gpu.get("cc")
    name = gpu.get("name") or "未识别显卡"
    arch = f"sm_{cc}" if cc is not None else "未知架构"
    if state == "unsupported":
        return (f"Tela 不支持 {name}（{arch}）：官方只支持 RTX 30/40/50 与指定数据中心卡，"
                f"sm_75 / sm_80 明确排除。CUDA 可用不等于 Tela 能跑；换卡或改用 ComfyUI")
    if state == "untested":
        return (f"Tela 把 {name}（{arch}）标为未测试：不能作为默认可运行环境；"
                f"要跑需显式选权重并自担风险，先跑 tools/engine_smoke_matrix.py")
    if state == "unavailable":
        return f"CUDA 不可用：{name}"
    return ""


def host_ram_gb() -> float:
    """物理内存 GB；读不到返回 0。文本编码器是 mmap 流式加载的，主机内存比显存更容易先见底。"""
    try:
        if os.name == "nt":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return round(st.ullTotalPhys / (1024 ** 3), 1)
            return 0.0
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / (1024 ** 3), 1)
    except Exception:
        return 0.0


def recommend_vram(profiles: dict, vram_total_mb, ram_gb=None) -> dict:
    """按物理显存给推荐 --vram-budget 档位。

    这是**起点**，不是保证值：真机以 tela doctor 的 streaming plan 与首段实测 peak VRAM
    为准；低显存档要靠预算 + streaming，不能只看权重文件大小。

    text_quant 由 base_stack 里实际安装的文本编码器格式决定：当前默认
    `qwen3vl_32b_..._heretic_int8_convrot` 是 int8 权重，必须请求 text=int8。
    不再按主机内存自动降 int4——int4 需要与 int8 不同的 w4 权重文件，目录里没有时
    降级只会在加载阶段失败。主机内存不足 48 GB 是真实的 int8 风险，如出现应显式
    更换为匹配的 int4 编码器，而不是把 int8 文件当 int4 读。"""
    g = profiles.get("vram_guidance") or {}
    try:
        mb = float(vram_total_mb or 0)
    except (TypeError, ValueError):
        mb = 0.0
    if mb <= 0:
        # No reliable VRAM reading: report unknown rather than guessing a tier.
        # The launcher must show "显存未知" and let the user choose a budget.
        out = {"tier": "unknown", "vram_detected": False,
               "note": "未检测到可靠显存，需用户显式指定预算；不按 16GB 猜测"}
        return out
    elif mb < 11000:
        tier = "8gb"
    elif mb < 15000:
        tier = "12gb"
    elif mb < 20000:
        tier = "16gb"
    elif mb < 30000:
        tier = "24gb"
    else:
        tier = "32gb+"
    out = dict(g.get(tier) or {})
    out["tier"] = tier
    if out.get("budget"):
        out["vram_budget"] = out["budget"]
    if out.get("text_quant"):
        out["tela_text_quant"] = out["text_quant"]
    ram = host_ram_gb() if ram_gb is None else float(ram_gb or 0)
    if ram:
        out["host_ram_gb"] = ram
    return out


def find_tool_outside_path(name: str, extra_dirs: list[str] | None = None) -> str | None:
    """PATH 里找不到时，再看持久化的 PATH 与常见落点。

    当前进程可能比 PATH 的修改更早启动：工具其实装了，只是这个进程看不见。
    直接报“找不到”会让人去重复下载一份。
    """
    exe = name + (".exe" if os.name == "nt" else "")
    dirs: list[str] = list(extra_dirs or [])
    if os.name == "nt":
        try:
            import winreg
            for hive, sub in ((winreg.HKEY_CURRENT_USER, r"Environment"),
                              (winreg.HKEY_LOCAL_MACHINE,
                               r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
                try:
                    with winreg.OpenKey(hive, sub) as k:
                        dirs.extend(str(winreg.QueryValueEx(k, "Path")[0] or "").split(";"))
                except OSError:
                    pass
        except Exception:
            pass
        dirs.extend([str(Path.home() / "scoop" / "shims"), r"C:\ffmpeg\bin"])
    for d in dirs:
        d = os.path.expandvars((d or "").strip())
        if not d:
            continue
        p = Path(d) / exe
        if p.is_file():
            return str(p)
    return None


def check(a: argparse.Namespace) -> int:
    profiles = read_json(PROFILES, "权重清单")
    base_stack = profiles.get("base_stack") or []
    lora_by_id = {k: dict(v, dir="loras") for k, v in (profiles.get("loras") or {}).items()}
    lora_by_file = {v["file"]: v for v in lora_by_id.values()}
    ckpt_items = {ck["file"]: dict(ck, dir="diffusion_models")
                  for prof in (profiles.get("profiles") or {}).values()
                  for ck in (prof.get("checkpoints") or {}).values()}
    # 本地发现但无官方来源的权重也要能核对在场，否则模板指向它时会退化成没有下载线索的空条目。
    for name, ck in (profiles.get("local_inventory") or {}).items():
        if str(name).startswith("_") or not isinstance(ck, dict):
            continue
        ckpt_items.setdefault(name, dict(ck, dir="diffusion_models", file=name))

    tela = a.tela_bin or os.environ.get("TELA_BIN") or shutil.which("tela")
    if not tela:
        raise ProbeError(f"找不到 tela 可执行文件（--tela-bin、环境变量 TELA_BIN、PATH 都没有）。"
                         f"安装步骤见 {GUIDE}；装好后让 PATH 能找到 tela，或设置 TELA_BIN")

    rep = run_doctor(tela, a.models)
    gpu, models, media = rep.get("gpu") or {}, rep.get("models") or {}, rep.get("media") or {}
    cc = gpu.get("cc")
    models_dir = str(models.get("dir") or "")
    issues: list[str] = []
    notes: list[str] = []
    compat = _compat_module()
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", str(rep.get("version") or ""))
    version = tuple(map(int, match.groups())) if match else ()
    tela_compat = compat.tela_status(version, tela) if compat else None
    if tela_compat:
        if tela_compat["blocking"]:
            issues.extend(tela_compat["notes"])
        else:
            notes.extend(tela_compat["notes"])

    # ---- 显卡与媒体工具 ----
    gpu_state = gpu_support_state(gpu)
    if gpu_state == "unavailable":
        issues.append(gpu_support_message(gpu, gpu_state))
    elif gpu_state in ("unsupported", "untested"):
        issues.append(gpu_support_message(gpu, gpu_state))
        if gpu_state == "untested":
            notes.append(f"Tela 官方把这块显卡（sm_{cc}）标为“已构建、未经测试”")
    for tool in ("ffmpeg", "ffprobe"):
        if media.get(tool):
            continue
        elsewhere = find_tool_outside_path(tool)
        if elsewhere:
            issues.append(f"{tool} 已装在 {elsewhere}，但当前进程 PATH 里没有它"
                          f"（重开终端或刷新环境即可；不要重复下载）")
        else:
            issues.append(f"PATH 里找不到 {tool}（Tela 写出视频、读取音视频都要它）")

    # ---- 需要什么 ----
    adapters = []
    if a.project:
        ppath = Path(a.project).resolve()
        templates = templates_of(read_json(ppath, "project.json"), ppath.parent)
        ckpts, loras, needs_blackwell = [], [], False
        for _, ins in templates:
            ck = str(ins.get("checkpoint") or "")
            if ck and ck not in ckpts:
                ckpts.append(ck)
            specs = ins.get("lora") or []
            for spec in (specs if isinstance(specs, list) else [specs]):
                name = str(spec).split(":")[0]
                if name and name != "none" and name not in loras:
                    loras.append(name)
            dwd = str(ins.get("dwd_adapter") or "")
            if dwd and dwd not in adapters:
                adapters.append(dwd)
            needs_blackwell = needs_blackwell or any(
                t in (ck + str(ins.get("quant") or "")).lower() for t in ("nvfp4", "fp4"))
        label = "project.json 实际用到的模板：" + "、".join(n for n, _ in templates)
        # 启动器解析出的有效 checkpoint 覆盖模板推导，但 LoRA/显卡需求沿用模板。
        if getattr(a, "checkpoint", None):
            ckpts = [str(a.checkpoint)]
            label += f"；checkpoint 显式覆盖为 {a.checkpoint}"
    else:
        pname = a.profile or "int8"
        prof = (profiles.get("profiles") or {}).get(pname)
        if not prof:
            raise ProbeError(f"profiles.json 里没有权重方案 {pname!r}")
        ckpts, loras, needs_blackwell = [], [], bool(prof.get("requires_cc"))
        for t in a.template:
            spec = (profiles.get("templates") or {}).get(t)
            if not spec:
                raise ProbeError(f"profiles.json 里没有模板 {t!r}")
            ck = (prof.get("checkpoints") or {}).get(spec["checkpoint"])
            if not ck and spec["checkpoint"] == "ref2va_official":
                # int4 / 部分 nvfp4 方案没有单独的官方 Ref2VA 条目，退回该方案的
                # 通用 ref2va 权重；int8 默认仍命中 ref2va_official。
                ck = (prof.get("checkpoints") or {}).get("ref2va")
            if not ck:
                raise ProbeError(f"权重方案 {pname} 没有 {spec['checkpoint']!r} 这一份权重")
            ckpts.append(ck["file"])
            # 模板清单里记的是 LoRA 的 id，下载信息按 id 取、按文件名去重
            loras += [lora_by_id[x]["file"] for x in spec.get("loras") or [] if x in lora_by_id]
        label = f"权重方案 {pname}（{prof.get('label')}）"
        if getattr(a, "checkpoint", None):
            ckpts = [str(a.checkpoint)]
            needs_blackwell = "nvfp4" in (str(a.checkpoint) + str(getattr(a, "quant", "") or "")).lower()
            label = f"显式 checkpoint {a.checkpoint}"
    quants = [ins.get("quant") for _, ins in templates] if a.project else [getattr(a, "quant", None)]
    if any(fp16_video_decoder(q) for q in quants):
        if version < (0, 5, 22):
            issues.append("vae-video-dec=fp16 需要可确认的 Tela 0.5.22+")
        base_stack = video_decoder_stack(base_stack, profiles.get("optional", []), quants)
    if needs_blackwell and cc not in BLACKWELL:
        issues.append(f"需要 Blackwell（sm_120 / sm_121，RTX 50 系），本机是 sm_{cc}"
                      f"（{gpu.get('name')}）——改用 INT4 方案与 INT4 模板")
    # checkpoint 与请求量化必须成对：INT8 权重配 INT4 量化这类错配在提交前拦下。
    # 配方可以共享（6bit 权重与 INT8 都请求 dit=int8），所以按集合比对而不是单值。
    if getattr(a, "quant", None):
        want_fmts = quant_formats(profiles, a.quant)
        if not want_fmts:
            issues.append(f"请求量化 {a.quant} 不在 runtime_compatibility 里，无法确认与权重自洽")
        for name in ckpts:
            declared = normalize_format((ckpt_items.get(name) or {}).get("format")) \
                if (ckpt_items.get(name) or {}).get("format") else None
            if want_fmts and declared and declared not in want_fmts:
                issues.append(f"量化与权重格式不一致：{name} 是 {declared}，"
                              f"但请求量化 {a.quant} 属于 {'/'.join(sorted(want_fmts))}；"
                              f"checkpoint 与 quant 必须成对统一")

    # ---- 文件在场核对（按子目录分开，防放错目录被当成已安装） ----
    roots = model_roots(models)
    have = files_by_dir(roots)
    if not any(r.is_dir() for r in roots):
        issues.append("tela 没有找到模型目录：建好 ~/.tela/models/{diffusion_models,text_encoders,vae,loras}，"
                      "或设置 TELA_MODELS（已有 ComfyUI 模型目录可以直接复用，见 " + GUIDE + "）")
    missing = []

    def want(item: dict, why: str):
        where_dir = item.get("dir") or "diffusion_models"
        name = str(item.get("file") or "").strip()
        if name in have.get(where_dir, set()):
            return
        # 用户显式指定、且本机真实存在的权重路径：不要求先登记进推荐清单。
        if name and (Path(name).is_absolute() or "/" in name or "\\" in name):
            try:
                if Path(name).expanduser().is_file():
                    return
            except OSError:
                pass
        cmd, where = download_hint(item, models_dir or "<模型目录>")
        missing.append({"file": item["file"], "dir": where_dir, "why": why,
                        "approx_gb": item.get("approx_gb"), "command": cmd, "where": where})

    for item in base_stack:
        want(dict(item), item.get("note") or "基础组件")
    for name in ckpts:
        want(ckpt_items.get(name) or {"file": name, "dir": "diffusion_models"}, "模板里的 checkpoint")
    for name in loras:
        want(lora_by_file.get(name) or {"file": name, "dir": "loras"}, "模板里的 LoRA")
    for name in adapters:
        if not any((root / name).is_file() or (root / "loras" / name).is_file() for root in roots):
            want({"file": name, "dir": "loras"}, "逐 Job DWD Adapter（不是普通风格 LoRA；模型根目录或 loras）")
    for m in missing:
        issues.append(f"缺 {m['file']}（放 {m['dir']}/，{m['why']}）")
    for p in (str(tela), models_dir):
        if p and not p.isascii():
            notes.append(f"路径含非 ASCII 字符：Tela 是窄字符入口，可能读不了（{p}）")
    note = newer_build_note(str(tela))
    if note:
        notes.append(note)

    total = sum(m["approx_gb"] or 0 for m in missing)
    installed = sorted(c.get("name") for c in (models.get("checkpoints") or []))
    # Non-blocking state machine (user rule 2026-12-07):
    # NOT_CHECKED -> SETUP_REQUIRED -> READY; EXECUTION_BLOCKED only when a
    # real generation attempt is made with missing capabilities.
    state = "READY" if not issues else "SETUP_REQUIRED"
    result = {
        "ok": not issues, "state": state, "tela": str(tela),
        "state_guidance": (
            "环境就绪，可进入生成阶段。" if not issues else
            "尚未就绪：不影响剧本分析、舞蹈设计、镜头规划与 H3 提示词编写；"
            "真正提交视频生成前仍需核对模型与环境。未自动下载任何文件。"),
        "gpu": {"name": gpu.get("name"), "cc": cc, "vram_total_mb": gpu.get("vram_total_mb")},
        "models_dir": models_dir, "checked_against": label,
        "installed_checkpoints": installed,
        "missing": missing, "issues": issues, "notes": notes,
        "tela_compatibility": tela_compat,
        "recommended_profile": recommend_vram(profiles, gpu.get("vram_total_mb")),
        "policy_hint": {"tela_bin": str(tela), "tela_models": models_dir,
                        "tela_transport": "cli",
                        # 窗口帧数由项目构建期按真实段长写入；这里不预置 384。
                        "tela_serve_args": "",
                        "tela_spectral": "auto",
                        "tela_step_cache": "auto",
                        "tela_video_codec": "auto",
                        "tela_video_preset": "p4",
                        "tela_vram_budget": recommend_vram(profiles, gpu.get("vram_total_mb")).get("vram_budget"),
                        "tela_text_quant": recommend_vram(profiles, gpu.get("vram_total_mb")).get("tela_text_quant")},
    }
    if a.json:
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return 0 if not issues else 1

    vram = gpu.get("vram_total_mb")
    print(f"环境状态 : {result['state']}（{'设计阶段可继续' if issues else '可执行'}）")
    print(f"tela     : {tela}")
    if tela_compat:
        state = {"below_min": "低于最低支持", "newer_untested": "高于验证基线，未验证",
                 "cli_adapted": "CLI 已适配，出片待验证", "tested": "已验证基线", "supported": "支持范围内",
                 "unknown": "版本未识别"}.get(tela_compat["state"], tela_compat["state"])
        print(f"兼容性   : Tela {tela_compat['version']}（{state}；"
              f"最低版本 {tela_compat['min']}，出片验证基线 {tela_compat['tested']}）")
    print(f"显卡     : {gpu.get('name') or '未检测到'}（sm_{cc}"
          + (f"，{vram / 1024:.0f} GB 显存" if isinstance(vram, (int, float)) and vram else "") + "）")
    print(f"模型目录 : {models_dir or '（未找到）'}")
    print(f"已装权重 : {'、'.join(installed) or '（无）'}")
    print(f"核对依据 : {label}")
    rec = result.get("recommended_profile") or {}
    if rec.get("vram_budget"):
        print(f"推荐预算 : {rec['vram_budget']}（{rec.get('tier')} 档，{rec.get('profile') or '按 doctor'}；"
              f"首轮 {rec.get('first_run') or '低分辨率试片'}）")
    if rec.get("tela_text_quant"):
        print(f"文本编码 : text={rec['tela_text_quant']}（{rec.get('tier')} 档推荐，"
              f"写 execution-policy.json 的 tela_text_quant）")
    for n in notes:
        print(f"注意     : {n}")
    if missing:
        size = f"，约 {total:.2f} GB（只计官方给出体积的项）" if total else ""
        print(f"\n缺失 {len(missing)} 项{size}：")
        for m in missing:
            gb = f"约 {m['approx_gb']} GB，" if m.get("approx_gb") else ""
            print(f"  - {m['file']}  →  {m['dir']}/（{gb}{m['why']}）")
        print("\n官方下载命令——先把这份清单给用户过目并取得确认，再执行；网络不通时按用户环境换镜像端点：")
        for m in missing:
            print(f"  {m['command']}")
            if "<下载目录>" in m["command"]:
                print(f"      # {m['where']}")
        print(f"\n下载步骤与镜像说明见 {GUIDE}；装完重新运行本探针。")
    else:
        print("\n权重齐全。")
    if issues:
        print("\n提示：上述缺失不影响当前的设计、提示词与任务文件；"
              "只在真正进入视频生成阶段时才阻断。未经明确同意不会下载。")
        print(f"\n未通过 {len(issues)} 项：")
        for i in issues:
            print(f"  - {i}")
        return 1
    print(f"\nTela 环境就绪。写进 build-config 的 execution_policy："
          f"tela_bin=\"{tela}\"、tela_models=\"{models_dir}\"；"
          f"通道缺省 server（任务目录的一键启动会代为拉起 tela serve），"
          f"不想跑常驻服务就写 tela_transport=\"cli\"。")
    return 0


def help_params(text: str) -> set[str]:
    """从 render --help 里抽出所有 --flag。只认短横线写法，不猜同义词。"""
    return set(re.findall(r"(?<![\w-])--[a-z0-9][a-z0-9-]*", text or ""))


# 这些参数是通用管道项或进程参数，不指向某项“能力”，登记里不要求出现。
# 只把真正改变“能做什么”的开关留给 unregistered 清单，否则噪声会淹掉真缺口。
GENERIC_PARAMS = frozenset((
    "--help", "--version", "--prompt", "--prompt-neg", "--seed", "--size", "--width",
    "--height", "--frames", "--steps", "--cfg", "--shift", "--knots", "--sampler",
    "--checkpoint", "--quant", "--lora", "--preset", "--name", "--crf", "--pix-fmt",
    "--ref", "--output", "-o",
    # 进程 / 传输 / 落盘
    "--listen", "--port", "--request", "--json", "--device", "--dtype", "--format",
    "--in", "--out", "--key", "--retention", "--description", "--models",
    # 显存与调度
    "--vram-budget", "--qkv-chunk", "--preload-codecs", "--cuda-graph", "--act-scales",
    "--hadamard", "--diff-diffusion", "--facefix",
    # Tela 0.5.23+ 推理/导出优化（性能项，不改变能力位）
    "--spectral", "--step-cache", "--video-codec", "--video-preset",
    "--prefix-noise-aug", "--allow-local-paths", "--allow-legacy-render",
    "--start-free", "--idle-unload-seconds",
    # 分窗：只认 serve 启动参数，不是能力位
    "--window-frames", "--window-overlap", "--window-rope", "--window-blend",
    # Tela 0.6.x：本包管道已在用/已显式开放的参数（管道项，不单独占能力位）
    "--extend", "--pins", "--spark", "--dwd-adapter", "--keyframe-until", "--ref-cache",
    "--remake", "--refmod", "--prompt-refs", "--decode", "--residency", "--one-shot",
    "--reset", "--ram-budget", "--spill-dir", "--text-encoder",
))


def cmd_drift(a: argparse.Namespace) -> int:
    """用当前二进制的 render --help 反查登记，找出“登记说有、实际没有”和“实际有、没人登记”。

    只读：跑一次 --help，不加载权重、不起服务。测试可用 --help-text 注入固定文本。
    """
    text = getattr(a, "help_text", None)
    source = "injected"
    if not text:
        binp = getattr(a, "tela_bin", None) or os.environ.get("TELA_BIN") or "tela"
        if not (Path(binp).is_file() or shutil.which(binp)):
            out = {"ok": False, "schema": "tela-capability-drift/v1",
                   "probe_error": f"找不到 tela：{binp}"}
            print(json.dumps(out, ensure_ascii=True, indent=2) if a.json else "ERROR 找不到 tela")
            return 2
        r = subprocess.run([binp, "render", "--help"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
        text = (r.stdout or "") + (r.stderr or "")
        source = "tela render --help"
    avail = help_params(text)
    if not avail:
        out = {"ok": False, "schema": "tela-capability-drift/v1",
               "probe_error": f"{source} 里没解析出任何 --flag"}
        print(json.dumps(out, ensure_ascii=True, indent=2) if a.json else "ERROR 没解析出参数")
        return 2

    profiles_doc = read_json(PROFILES, "权重清单")
    units = (profiles_doc.get("capability_units") or {}).get("units") or {}
    registered = set()
    rows, bad = [], 0
    for task in sorted(units):
        up = units[task].get("upstream") or {}
        params = [str(p) for p in (up.get("params") or [])]
        registered.update(params)
        missing = [p for p in params if p not in avail]
        supported = up.get("supported")
        if supported is False and params:
            verdict = "contradiction"      # 说基线没入口，却挂了参数
        elif supported is True and missing:
            verdict = "drift"              # 说基线有，参数却不在 help 里
        elif supported is False and not params:
            verdict = "absent"             # 缺得一致，正常
        else:
            verdict = "ok"
        if verdict in ("drift", "contradiction"):
            bad += 1
        rows.append({"task": task, "supported": supported, "params": params,
                     "missing": missing, "verdict": verdict})

    # 明确不开放的参数是决定，不是漏登记：单列出来，不再混进 unregistered。
    excluded = {}
    for name, item in ((profiles_doc.get("excluded_capabilities") or {}).get("items") or {}).items():
        param = str(item.get("param") or "")
        if param:
            excluded[param] = name
    unregistered = sorted(avail - registered - GENERIC_PARAMS - set(excluded))
    excluded_seen = sorted(p for p in excluded if p in avail)
    out = {"ok": bad == 0, "schema": "tela-capability-drift/v1", "source": source,
           "params_seen": len(avail), "drifting": bad, "units": rows,
           "unregistered_params": unregistered,
           "excluded_params": {p: excluded[p] for p in excluded_seen}}
    if a.json:
        print(json.dumps(out, ensure_ascii=True, indent=2))
    else:
        print(f"上游参数 {len(avail)} 个（来源：{source}）")
        for row in rows:
            if row["verdict"] != "ok":
                print(f"  {row['task']:<22} {row['verdict']:<14} "
                      f"缺 {','.join(row['missing']) or '-'}")
        if excluded_seen:
            print("  明确不开放：" + "、".join(f"{p}({excluded[p]})" for p in excluded_seen))
        if unregistered:
            print("  未登记的上游参数：" + "、".join(unregistered))
        print("结论：" + ("无漂移" if bad == 0 else f"{bad} 位与上游不一致"))
    return 0 if bad == 0 else 1


def _pick_official_tier(profiles: dict, gpu: dict, requested: str) -> tuple[str, dict]:
    tiers = ((profiles.get("official_defaults") or {}).get("ref2va") or {}).get("tiers") or {}
    if not tiers:
        raise ProbeError("profiles.json 的 official_defaults.ref2va.tiers 缺失")
    if requested != "auto":
        key = "int8_21gb" if requested == "int8" else "nvfp4_16gb"
        if key not in tiers:
            raise ProbeError(f"没有官方档位 {key}")
        return key, tiers[key]
    cc = int(gpu.get("cc") or 0)
    vram_gb = float(gpu.get("vram_total_mb") or 0) / 1024.0
    if 0 < vram_gb < 12:
        # 官方 Ref2VA 没有 8GB 档（INT8 约 21GB / NVFP4 12.8GB）；auto 不能盲目拉 21GB。
        # 8GB 机器继续用 profiles 里登记的 W6A8 兼容档，或用户显式 --tier int8 覆盖。
        raise ProbeError(f"官方 Ref2VA 没有 {vram_gb:.0f}GB 档；"
                         "8GB 机器请用 W6A8 兼容档，需要强制下载官方 INT8 时显式 --tier int8")
    key = "nvfp4_16gb" if cc in (120, 121) and 0 < vram_gb <= 20 else "int8_21gb"
    return key, tiers[key]


def ensure_ref2va(a: argparse.Namespace) -> int:
    """确保当前硬件档有官方 Ref2VA 底模；缺了就下载官方仓库，不静默用 hybrid。

    默认 dry-run；`--yes` 才下载。启动器/一键脚本会显式传 --yes。
    """
    profiles = read_json(PROFILES, "权重清单")
    tela = a.tela_bin or os.environ.get("TELA_BIN") or shutil.which("tela")
    if not tela:
        raise ProbeError("找不到 tela 可执行文件；无法判断硬件档位")
    rep = run_doctor(tela, a.models)
    gpu, models = rep.get("gpu") or {}, rep.get("models") or {}
    try:
        tier, item = _pick_official_tier(profiles, gpu, a.tier)
    except ProbeError as exc:
        if a.tier == "auto" and "没有" in str(exc) and "档" in str(exc):
            # 8GB 档没有官方 Ref2VA；这不是错误，启动器应继续 resolve W6A8。
            out = {"ok": True, "tier": "none", "installed": False,
                   "action": "no-official-tier", "reason": str(exc)}
            if a.json:
                print(json.dumps(out, ensure_ascii=True, indent=2))
            else:
                print(str(exc))
            return 0
        raise
    file_name = item["checkpoint"]
    installed = files_by_dir(model_roots(models)).get("diffusion_models", set())
    models_dir = Path(a.models or models.get("dir") or "")
    # Tela 只从 diffusion_models/ 找 DiT；官方 NVFP4 在仓库里放在 dit/，
    # 下载后必须落到 Tela 的目录布局，不能留在 models/dit/。
    target = models_dir / "diffusion_models" / file_name
    source_path = item.get("path_in_repo") or ("diffusion_models/" + file_name)
    download_path = models_dir / source_path
    size_now = target.stat().st_size if target.is_file() else 0
    out = {
        "ok": True, "tier": tier, "checkpoint": file_name,
        "format": item.get("format"), "official": bool(item.get("official")),
        # 空文件 / 中断的部分文件不能算已安装；否则启动器会跳过下载。
        "installed": file_name in installed and size_now > 1024,
        "models_dir": str(models_dir),
        "target": str(target), "action": "already-installed",
    }
    if out["installed"]:
        if a.json:
            print(json.dumps(out, ensure_ascii=True, indent=2))
        else:
            print(f"官方底模已就位：{file_name}（{tier}）")
        return 0

    repo, path = item.get("repo"), item.get("path_in_repo")
    if not repo or not path:
        raise ProbeError(f"{file_name} 没有登记官方仓库/仓库内路径，无法自动下载")
    if not models_dir.is_dir():
        raise ProbeError(f"模型目录不存在：{models_dir}；先设置 --models 或 TELA_MODELS")
    hf = shutil.which("huggingface-cli") or shutil.which("hf")
    if not hf:
        raise ProbeError("找不到 huggingface-cli / hf；请先安装 huggingface_hub")
    need_gb = float(item.get("approx_gb") or 0) * 1.15
    free_gb = shutil.disk_usage(models_dir).free / (1024 ** 3)
    if need_gb and free_gb < need_gb:
        raise ProbeError(f"磁盘空间不足：需要约 {need_gb:.1f} GB，{models_dir} 只剩 {free_gb:.1f} GB")
    cmd = [hf, "download", repo, path, "--local-dir", str(models_dir)]
    out["command"] = cmd
    out["approx_gb"] = item.get("approx_gb")
    if a.dry_run:
        out["action"] = "dry-run"
        print(json.dumps(out, ensure_ascii=True, indent=2) if a.json else " ".join(cmd))
        return 0
    if not a.yes:
        out["action"] = "needs-confirmation"
        if a.json:
            print(json.dumps(out, ensure_ascii=True, indent=2))
        else:
            print("将执行：" + " ".join(cmd))
            print("加 --yes 才会真正下载。")
        return 2
    print(f"下载官方底模 {file_name}（约 {item.get('approx_gb')} GB，{tier}）...")
    try:
        proc = subprocess.run(cmd, capture_output=a.json, text=True, timeout=7200)
    except subprocess.TimeoutExpired as exc:
        raise ProbeError(f"官方底模下载超时：{file_name}") from exc
    if proc.returncode != 0:
        tail = "\n".join(((proc.stdout or "") + "\n" + (proc.stderr or "")).strip().splitlines()[-20:])
        raise ProbeError(f"官方底模下载失败（退出码 {proc.returncode}）：{tail}")
    if target.is_file() and target.stat().st_size <= 1024:
        target.unlink()
    if not target.is_file():
        # HF 某些版本下载到 models_dir/<仓库内路径>，做一次兜底查找并归位。
        found = download_path if download_path.is_file() and download_path.stat().st_size > 1024 else next(
            (p for p in models_dir.rglob(file_name) if p.is_file() and p.stat().st_size > 1024), None)
        if not found:
            raise ProbeError(f"下载命令成功，但没找到完整的 {file_name}；检查 --local-dir 与仓库路径")
        target.parent.mkdir(parents=True, exist_ok=True)
        if found.resolve() != target.resolve():
            shutil.move(str(found), str(target))
    if target.stat().st_size <= 1024:
        raise ProbeError(f"下载命令成功，但 {file_name} 仍是空/部分文件（{target.stat().st_size} bytes）")
    out.update({"action": "downloaded", "target": str(target),
                "bytes": target.stat().st_size})
    if a.json:
        print(json.dumps(out, ensure_ascii=True, indent=2))
    else:
        print(f"完成：{target}（{out['bytes']} bytes）")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Tela 环境探针（check 只读；ensure-ref2va 可下载官方底模）")
    ap.add_argument("command", nargs="?", default="check",
                    choices=["check", "resolve-ref2va", "resolve", "capabilities", "doctor",
                             "drift", "ensure-ref2va"])
    ap.add_argument("--help-text",
                    help="drift：用这段文本代替 tela render --help（测试注入，不触引擎）")
    ap.add_argument("--task",
                    help="resolve：能力位 id（video.ref2va / image.t2i / …）；"
                         "见 profiles.json 的 capability_units.units")
    ap.add_argument("--need-audio", dest="need_audio", action="store_true", default=True,
                    help="resolve-ref2va：候选必须具备 audio 能力（模板 audio=generate，默认开）")
    ap.add_argument("--no-audio", dest="need_audio", action="store_false",
                    help="resolve-ref2va：不要求 audio 能力（模板 audio=none 时用）")
    ap.add_argument("--profile", choices=["int8", "w6a8", "int4", "nvfp4", "nvfp4_hybrid"],
                    help="权重方案；缺省 int8 融合主干（8GB 显存档由 vram_guidance 指到 w6a8）；"
                         "nvfp4 是备选，仅 Blackwell sm_120/sm_121 且需显式指定，默认不使用")
    ap.add_argument("--template", action="append", default=None,
                    help="要核对的包内 Tela 模板文件名，可重复；缺省只核对视频主模板")
    ap.add_argument("--project", help="构建出的 project.json：按它实际用到的模板核对（最准）")
    ap.add_argument("--tela-bin", help="tela 可执行文件；缺省依次读 TELA_BIN、PATH")
    ap.add_argument("--models", help="传给 tela doctor 的模型目录（对应 TELA_MODELS）")
    ap.add_argument("--checkpoint",
                    help="check：直接核对这一份 checkpoint（启动器解析出的有效权重），覆盖模板推导")
    ap.add_argument("--quant",
                    help="check：与 checkpoint 配套的 DiT 量化；会反查格式并与权重比对")
    ap.add_argument("--tier", choices=["auto", "int8", "nvfp4"], default="auto",
                    help="ensure-ref2va：官方底模档位；auto 按显卡与显存选择")
    ap.add_argument("--yes", action="store_true",
                    help="ensure-ref2va：确认下载官方底模（缺省只打印命令）")
    ap.add_argument("--dry-run", action="store_true",
                    help="ensure-ref2va：只打印下载命令，不写文件")
    ap.add_argument("--json", action="store_true", help="输出机器可读结果")
    a = ap.parse_args()
    a.template = a.template or ["tela-video-ref2va.json"]
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        if a.command == "resolve-ref2va":
            return resolve_ref2va(a)
        if a.command == "resolve":
            return resolve_task(a)
        if a.command == "capabilities":
            return cmd_capabilities(a)
        if a.command == "doctor":
            return cmd_doctor(a)
        if a.command == "drift":
            return cmd_drift(a)
        if a.command == "ensure-ref2va":
            return ensure_ref2va(a)
        return check(a)
    except ProbeError as e:
        if a.json:
            print(json.dumps({"ok": False, "probe_error": str(e)}, ensure_ascii=True))
        else:
            print("ERROR " + str(e))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

