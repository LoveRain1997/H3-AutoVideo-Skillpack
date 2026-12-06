#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tela 环境探针（只读）：找到 tela、读 doctor 报告、按权重清单核对，列出缺什么与官方下载命令。

本脚本不下载、不安装、不改任何文件。下载由 AI 按 TELA_SETUP_GUIDE.md 在用户确认后执行，
装完再跑一次本探针。权重清单的唯一事实来源是 templates/tela/profiles.json。

用法:
  python tools/tela_env.py check [--profile nvfp4|int4] [--template <模板文件名>]...
                                 [--project <project.json>] [--tela-bin <路径>] [--models <目录>] [--json]

  不给 --project：按权重方案核对。--profile 缺省由显卡决定（sm_120/121 → nvfp4，否则 int4）；
  --template 缺省只核对 templates/tela/tela-video-ref2va.json 需要的那份权重，可重复给出。
  给了 --project：按构建出的 project.json 里实际用到的 Tela 模板核对（最准）。

退出码: 0 环境就绪；1 有缺失或不满足（逐条列出）；2 探针自身无法运行（找不到 tela / doctor 失败）。
  --json 下三种退出码都输出一个 JSON 对象；退出码 2 时是 {"ok": false, "probe_error": "…"}，不带缺失清单。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROFILES = REPO / "templates" / "tela" / "profiles.json"
GUIDE = "TELA_SETUP_GUIDE.md"
TELA_CLASSES = ("TelaVideo", "TelaImage")
BLACKWELL = (120, 121)
MODEL_SUBDIRS = ("diffusion_models", "loras", "text_encoders", "vae")


class ProbeError(Exception):
    """探针自身跑不起来（不是环境缺东西）。"""


def read_json(path: Path, label: str):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ProbeError(f"{label} 不存在：{path}")
    except (OSError, ValueError) as e:
        raise ProbeError(f"{label} 读取失败：{e}")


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
    """project.json 实际用到的 Tela 模板：顶层与各段覆盖的 video_workflow，有资产时加 image_workflow。"""
    names: list[str] = []

    def add(name):
        if name and name not in names:
            names.append(name)

    add(project.get("video_workflow"))
    for sc in project.get("scenes") or []:
        add(sc.get("video_workflow"))
    if project.get("assets"):
        add(project.get("image_workflow"))
    out = []
    for name in names:
        g = read_json(root / name, f"工作流 {name}")
        if not (isinstance(g, dict) and len(g) == 1
                and isinstance(next(iter(g.values())), dict)
                and next(iter(g.values())).get("class_type") in TELA_CLASSES):
            raise ProbeError(f"{name} 不是 Tela 模板（engine=tela 要求单节点 TelaVideo / TelaImage）")
        out.append((name, next(iter(g.values())).get("inputs") or {}))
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


def check(a: argparse.Namespace) -> int:
    profiles = read_json(PROFILES, "权重清单")
    base_stack = profiles.get("base_stack") or []
    lora_by_id = {k: dict(v, dir="loras") for k, v in (profiles.get("loras") or {}).items()}
    lora_by_file = {v["file"]: v for v in lora_by_id.values()}
    ckpt_items = {ck["file"]: dict(ck, dir="diffusion_models")
                  for prof in (profiles.get("profiles") or {}).values()
                  for ck in (prof.get("checkpoints") or {}).values()}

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

    # ---- 显卡与媒体工具 ----
    if not gpu.get("ok"):
        issues.append(f"CUDA 不可用：{gpu.get('name') or '未检测到显卡'}")
    if gpu.get("support") == "untested":
        notes.append(f"Tela 官方把这块显卡（sm_{cc}）标为“已构建、未经测试”")
    for tool in ("ffmpeg", "ffprobe"):
        if not media.get(tool):
            issues.append(f"PATH 里找不到 {tool}（Tela 写出视频、读取音视频都要它）")

    # ---- 需要什么 ----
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
            needs_blackwell = needs_blackwell or any(
                t in (ck + str(ins.get("quant") or "")).lower() for t in ("nvfp4", "fp4"))
        label = "project.json 实际用到的模板：" + "、".join(n for n, _ in templates)
    else:
        pname = a.profile or ("nvfp4" if cc in BLACKWELL else "int4")
        prof = (profiles.get("profiles") or {}).get(pname)
        if not prof:
            raise ProbeError(f"profiles.json 里没有权重方案 {pname!r}")
        ckpts, loras, needs_blackwell = [], [], bool(prof.get("requires_cc"))
        for t in a.template:
            spec = (profiles.get("templates") or {}).get(t)
            if not spec:
                raise ProbeError(f"profiles.json 里没有模板 {t!r}")
            ck = (prof.get("checkpoints") or {}).get(spec["checkpoint"])
            if not ck:
                raise ProbeError(f"权重方案 {pname} 没有 {spec['checkpoint']!r} 这一份权重")
            ckpts.append(ck["file"])
            # 模板清单里记的是 LoRA 的 id，下载信息按 id 取、按文件名去重
            loras += [lora_by_id[x]["file"] for x in spec.get("loras") or [] if x in lora_by_id]
        label = f"权重方案 {pname}（{prof.get('label')}）"
    if needs_blackwell and cc not in BLACKWELL:
        issues.append(f"需要 Blackwell（sm_120 / sm_121，RTX 50 系），本机是 sm_{cc}"
                      f"（{gpu.get('name')}）——改用 INT4 方案与 INT4 模板")

    # ---- 文件在场核对 ----
    have: set[str] = set()
    root = Path(models_dir) if models_dir else None
    if root is not None and root.is_dir():
        have = {p.name for d in MODEL_SUBDIRS for p in (root / d).glob("*") if p.is_file()}
    else:
        issues.append("tela 没有找到模型目录：建好 ~/.tela/models/{diffusion_models,text_encoders,vae,loras}，"
                      "或设置 TELA_MODELS（已有 ComfyUI 模型目录可以直接复用，见 " + GUIDE + "）")
    missing = []

    def want(item: dict, why: str):
        if item["file"] in have:
            return
        cmd, where = download_hint(item, models_dir or "<模型目录>")
        missing.append({"file": item["file"], "dir": item["dir"], "why": why,
                        "approx_gb": item.get("approx_gb"), "command": cmd, "where": where})

    for item in base_stack:
        want(dict(item), item.get("note") or "基础组件")
    for name in ckpts:
        want(ckpt_items.get(name) or {"file": name, "dir": "diffusion_models"}, "模板里的 checkpoint")
    for name in loras:
        want(lora_by_file.get(name) or {"file": name, "dir": "loras"}, "模板里的 LoRA")
    for m in missing:
        issues.append(f"缺 {m['file']}（放 {m['dir']}/，{m['why']}）")
    for p in (str(tela), models_dir):
        if p and not p.isascii():
            notes.append(f"路径含非 ASCII 字符：Tela 是窄字符入口，可能读不了（{p}）")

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
        "policy_hint": {"tela_bin": str(tela), "tela_models": models_dir,
                        "tela_transport": "server"},
    }
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if not issues else 1

    vram = gpu.get("vram_total_mb")
    print(f"环境状态 : {result['state']}（{'设计阶段可继续' if issues else '可执行'}）")
    print(f"tela     : {tela}")
    print(f"显卡     : {gpu.get('name') or '未检测到'}（sm_{cc}"
          + (f"，{vram / 1024:.0f} GB 显存" if isinstance(vram, (int, float)) and vram else "") + "）")
    print(f"模型目录 : {models_dir or '（未找到）'}")
    print(f"已装权重 : {'、'.join(installed) or '（无）'}")
    print(f"核对依据 : {label}")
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


def main() -> int:
    ap = argparse.ArgumentParser(description="Tela 环境探针（只读：不下载、不安装、不改文件）")
    ap.add_argument("command", nargs="?", default="check", choices=["check"])
    ap.add_argument("--profile", choices=["nvfp4", "int4"],
                    help="权重方案；缺省按显卡决定（sm_120/121 → nvfp4，否则 int4）")
    ap.add_argument("--template", action="append", default=None,
                    help="要核对的包内 Tela 模板文件名，可重复；缺省只核对视频主模板")
    ap.add_argument("--project", help="构建出的 project.json：按它实际用到的模板核对（最准）")
    ap.add_argument("--tela-bin", help="tela 可执行文件；缺省依次读 TELA_BIN、PATH")
    ap.add_argument("--models", help="传给 tela doctor 的模型目录（对应 TELA_MODELS）")
    ap.add_argument("--json", action="store_true", help="输出机器可读结果")
    a = ap.parse_args()
    a.template = a.template or ["tela-video-ref2va.json"]
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    try:
        return check(a)
    except ProbeError as e:
        if a.json:
            print(json.dumps({"ok": False, "probe_error": str(e)}, ensure_ascii=False))
        else:
            print("ERROR " + str(e))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
