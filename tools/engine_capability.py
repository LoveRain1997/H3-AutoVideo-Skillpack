# -*- coding: utf-8 -*-
"""新工程引擎路由：Capability-aware Tela-first（engine-route/v1）。

只回答一个问题：**这个新工程该把哪个引擎写进自己的配置**。
它不生成、不提交任务、不加载权重；所有探测都是只读的。

四道能力门（缺一不可，全部通过才允许把 Tela 作为默认）：
  runtime    Tela 可执行文件存在，且版本不低于兼容下限（0.4.31）
  hardware   NVIDIA + 计算能力在官方支持范围内（sm_86/89/120/121）；
             sm_75 / sm_80 明确不支持；没有 NVIDIA（AMD/Intel/无 CUDA）不通过
  weights    Ref2VA 主链权重可解析（tools/tela_env.py resolve-ref2va）
  templates  包内 Tela 视频模板存在（tela-video-ref2va.json）

判定优先级（高 → 低）：
  1. 用户显式指定 engine / engine_policy.preference —— 永远优先，能力不足只警告不拦截
  2. 用户自带 ComfyUI API 工作流 —— ComfyUI
  3. 四道门全过 —— Tela
  4. ComfyUI 可用 —— ComfyUI（并在原因里写清哪道门没过）
  5. 都不可用 —— ask：不擅自生成

「权重缺失不静默回退」在这里的含义：能力门在**路由阶段**一次性判定并写进工程配置；
之后生成阶段如果权重消失，Runner 报错，不会偷偷换引擎出片。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCHEMA = "engine-route/v1"
ENGINES = ("comfyui", "tela")
VIDEO_MODES = ("dance", "drama", "motion_transfer")
TELA_MIN_VERSION = (0, 4, 31)
# Tela 官方 README：RTX 30/40/50（sm_86/89/120/121）；sm_75 Turing 与 sm_80 A100/H100 明确排除。
TELA_OK_CC = frozenset((86, 89, 120, 121))
TELA_BAD_CC = frozenset((75, 80))
VIDEO_TEMPLATE = "tela-video-ref2va.json"


def _run(cmd: list[str], timeout: int = 20) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def parse_version(text: str) -> tuple[int, int, int] | None:
    for token in text.replace("v", " ").split():
        parts = token.split(".")
        if len(parts) >= 2 and all(p.isdigit() for p in parts[:2]):
            nums = [int(p) for p in parts[:3] if p.isdigit()]
            while len(nums) < 3:
                nums.append(0)
            return tuple(nums[:3])  # type: ignore[return-value]
    return None


def probe_runtime(tela_bin: str | None = None) -> dict:
    """Tela 可执行文件与版本。不启动服务、不加载权重。"""
    if os.environ.get("H3AV_DISABLE_TELA_PROBE"):
        return {"installed": False, "ready": False,
                "reason": "H3AV_DISABLE_TELA_PROBE=1（探测被显式关闭）"}
    path = tela_bin or os.environ.get("TELA_BIN") or shutil.which("tela") or ""
    if not path:
        return {"installed": False, "ready": False, "reason": "PATH 与 TELA_BIN 都没有 tela"}
    if not Path(path).expanduser().is_file():
        return {"installed": False, "ready": False, "path": path,
                "reason": f"TELA_BIN 指向的文件不存在：{path}"}
    code, out = _run([path, "--version"], timeout=15)
    ver = parse_version(out)
    if ver is None:
        return {"installed": True, "ready": False, "path": path,
                "reason": f"tela --version 没有返回可解析版本（退出码 {code}）"}
    ready = ver >= TELA_MIN_VERSION
    return {"installed": True, "ready": ready, "path": path,
            "version": ".".join(str(x) for x in ver),
            "reason": "" if ready else
            f"Tela {ver} 低于兼容下限 {TELA_MIN_VERSION}，先用 TELA_SETUP_GUIDE 升级"}


def probe_hardware() -> dict:
    """本机能否跑 Tela。读 nvidia-smi 的名字与计算能力；没有 NVIDIA 即不通过。"""
    code, out = _run(["nvidia-smi", "--query-gpu=name,compute_cap",
                      "--format=csv,noheader"], timeout=15)
    line = (out or "").strip().splitlines()[0] if (out or "").strip() else ""
    if code != 0 or not line:
        vendor = _other_vendor()
        return {"state": "unsupported", "vendor": vendor, "cc": None,
                "name": vendor,
                "reason": ("未检测到 NVIDIA GPU：Tela 只支持 CUDA，"
                           "AMD / Intel / 无独显不能用 Tela")}
    name, _, cc_raw = line.partition(",")
    try:
        cc = int(round(float(cc_raw.strip()) * 10))
    except ValueError:
        cc = None
    if cc is None:
        return {"state": "untested", "vendor": "nvidia", "name": name.strip(), "cc": None,
                "reason": f"读不到计算能力（{line}），不能作为默认可运行环境"}
    if cc in TELA_BAD_CC:
        return {"state": "unsupported", "vendor": "nvidia", "name": name.strip(), "cc": cc,
                "reason": f"{name.strip()}（sm_{cc}）不在 Tela 支持范围（官方排除 sm_75 / sm_80）"}
    if cc not in TELA_OK_CC:
        return {"state": "untested", "vendor": "nvidia", "name": name.strip(), "cc": cc,
                "reason": f"{name.strip()}（sm_{cc}）未被 Tela 官方测过，不能作为默认"}
    return {"state": "supported", "vendor": "nvidia", "name": name.strip(), "cc": cc,
            "reason": ""}


def _other_vendor() -> str:
    if os.name == "nt":
        code, out = _run(["wmic", "path", "win32_VideoController", "get", "name"], timeout=15)
        text = (out or "").lower()
        if "amd" in text or "radeon" in text:
            return "amd"
        if "intel" in text:
            return "intel"
    return "none"


def probe_weights(repo: Path = REPO, tela_bin: str | None = None,
                  ensure_missing: bool = False) -> dict:
    """Ref2VA 主链权重是否可解析。复用 tela_env 的解析器，不重复实现选模规则。

    探测永远只读。`ensure_missing` 仅为兼容旧调用保留：即使传 True 也不下载，
    只返回“需要用户确认”的失败原因；下载必须走
    `setup_tela.py plan` → 用户确认 → `apply --confirmed`。
    """
    probe = repo / "tools" / "tela_env.py"
    if not probe.is_file():
        return {"ok": False, "reason": "找不到 tools/tela_env.py，无法确认权重"}
    if os.environ.get("H3AV_DISABLE_TELA_PROBE"):
        return {"ok": False, "reason": "探测被显式关闭"}
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")

    def _resolve() -> dict:
        cmd = [sys.executable, str(probe), "resolve-ref2va", "--json"]
        if tela_bin:
            cmd += ["--tela-bin", str(tela_bin)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=env, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"ok": False, "reason": f"权重探针运行失败：{exc}"}
        text = (r.stdout or "").strip()
        a, b = text.find("{"), text.rfind("}")
        if a < 0 or b <= a:
            return {"ok": False, "reason": "权重探针没有返回 JSON"}
        try:
            doc = json.loads(text[a:b + 1])
        except ValueError as exc:
            return {"ok": False, "reason": f"权重探针 JSON 非法：{exc}"}
        return {"ok": bool(doc.get("ok")), "checkpoint": doc.get("checkpoint") or "",
                "quant": doc.get("quant") or "",
                "reason": "" if doc.get("ok") else str(doc.get("error") or "权重不可用")}

    doc = _resolve()
    if doc.get("ok") or not ensure_missing:
        return doc
    return {"ok": False,
            "reason": "官方底模缺失：先运行 `python tools/setup_tela.py plan` 列缺，"
                      "用户确认后再 `apply --plan <plan.json> --confirmed`；探测阶段不下载"}


def probe_templates(repo: Path = REPO, mode: str = "dance") -> dict:
    """包内 Tela 视频模板是否存在。模板缺失时不能把 Tela 作为默认。"""
    if mode not in VIDEO_MODES:
        return {"ok": False, "reason": f"{mode} 不走视频引擎路由"}
    path = repo / "templates" / "tela" / VIDEO_TEMPLATE
    return {"ok": path.is_file(),
            "reason": "" if path.is_file() else f"缺少模板 templates/tela/{VIDEO_TEMPLATE}"}


def collect_facts(repo: Path = REPO, mode: str = "dance",
                  tela_bin: str | None = None,
                  ensure_missing: bool = False) -> dict:
    runtime = probe_runtime(tela_bin)
    # 硬件总要探：Tela 没装时也要能说清「这台是 AMD，装了也用不了」。
    hardware = probe_hardware()
    return {
        "schema": "engine-facts/v1",
        "mode": mode,
        "probe_disabled": bool(os.environ.get("H3AV_DISABLE_TELA_PROBE")),
        "tela": {"runtime": runtime,
                 "hardware": hardware,
                 "weights": probe_weights(repo, tela_bin,
                                          ensure_missing=ensure_missing)
                 if runtime.get("installed") else
                 {"ok": False, "reason": "Tela 未安装，未探测权重"},
                 "templates": probe_templates(repo, mode)},
        # ComfyUI 的可用性按「有没有可用的 API 工作流」判断：包内自带 dance/drama
        # 默认工作流，所以新工程默认视为可用；用户自制工作流时同样可用。
        "comfyui": {"available": True, "reason": "包内自带默认 API 工作流 / 用户自备工作流"},
    }


def evaluate_gates(facts: dict) -> dict:
    tela = facts.get("tela") or {}
    runtime = tela.get("runtime") or {}
    hardware = tela.get("hardware") or {}
    weights = tela.get("weights") or {}
    templates = tela.get("templates") or {}
    gates = {
        "runtime": {"ok": bool(runtime.get("ready")), "reason": runtime.get("reason") or "",
                    "detail": runtime.get("version") or runtime.get("path") or ""},
        "hardware": {"ok": hardware.get("state") == "supported",
                     "reason": hardware.get("reason") or "",
                     "detail": f"{hardware.get('name') or ''} sm_{hardware.get('cc')}"
                               if hardware.get("cc") else str(hardware.get("name") or "")},
        "weights": {"ok": bool(weights.get("ok")), "reason": weights.get("reason") or "",
                    "detail": weights.get("checkpoint") or ""},
        "templates": {"ok": bool(templates.get("ok")), "reason": templates.get("reason") or "",
                      "detail": VIDEO_TEMPLATE if templates.get("ok") else ""},
    }
    return {"gates": gates, "tela_ready": all(g["ok"] for g in gates.values())}


def decide(cfg: dict, facts: dict) -> dict:
    """按优先级给出引擎结论。纯函数，便于单测；不读环境、不探测。

    显式 Tela 的硬规则：能验证且四门未全过 → 不给引擎并带 error，由调用方失败；
    探测被显式关闭（H3AV_DISABLE_TELA_PROBE）时无法验证，按声明放行并留 warning。
    已有工程的 engine 属于历史声明：保留，不重路由，能力不足只警告。
    """
    mode = str(cfg.get("mode") or (facts or {}).get("mode") or "dance")
    declared = str(cfg.get("engine") or "").strip().lower()
    explicit = cfg.get("engine_policy") if isinstance(cfg.get("engine_policy"), dict) else {}
    pref = str(explicit.get("preference") or "").strip().lower()
    existing = str(cfg.get("existing_engine") or "").strip().lower()
    user_workflow = bool(cfg.get("user_supplied_workflow")
                         or explicit.get("comfyui_workflow_supplied"))
    probe_disabled = bool((facts or {}).get("probe_disabled"))
    gate_doc = evaluate_gates(facts or {})
    gates = gate_doc["gates"]
    failed = [k for k, v in gates.items() if not v["ok"]]
    reasons = [f"{k}: {v['reason'] or '未通过'}" for k, v in gates.items() if not v["ok"]]
    comfy = (facts or {}).get("comfyui") or {"available": True}

    def out(engine, source, why, warnings=None, ask=False, error=""):
        return {"schema": SCHEMA, "mode": mode, "engine": engine, "source": source,
                "ask_user": ask, "error": error, "reasons": why, "warnings": warnings or [],
                "gates": gates, "tela_ready": gate_doc["tela_ready"]}

    chosen = declared if declared in ENGINES else (pref if pref in ENGINES else "")
    if user_workflow and (chosen or existing) == "tela":
        return out("", "workflow_conflict", ["自带 ComfyUI 工作流要求 comfyui"],
                   error="自带 ComfyUI 工作流与 Tela 选择冲突。保留已有引擎锁，使用 ComfyUI 工程接入该工作流。")
    if chosen:
        if chosen == "tela" and not gate_doc["tela_ready"]:
            if probe_disabled:
                return out("tela", "explicit",
                           [f"用户显式指定 {chosen}（探测被关闭，未验证能力）"],
                           ["H3AV_DISABLE_TELA_PROBE=1：按声明放行，能力未验证"])
            return out("", "explicit_unavailable",
                       [f"用户显式指定 {chosen}，但当前机器不满足 Tela 能力门"] + reasons,
                       ask=True,
                       error="显式指定 Tela 但不可用（硬件/权重/版本/模板缺失或不兼容）："
                             + "；".join(reasons)
                             + "。请运行 `python tools/setup_tela.py plan` 查看缺什么并让用户确认下载，"
                               "或修复 Tela、改用 ComfyUI")
        return out(chosen, "explicit", [f"用户显式指定 {chosen}"])

    if existing in ENGINES:
        warnings = []
        if existing == "tela" and not gate_doc["tela_ready"] and not probe_disabled:
            warnings.append("已有工程声明 tela，但当前能力门未全过：" + "；".join(reasons))
        return out(existing, "existing_project",
                   [f"已有工程声明 engine={existing}：保留，不重新路由"], warnings)

    if user_workflow:
        return out("comfyui", "user_workflow",
                   ["用户自带 ComfyUI API 工作流：按要求走 ComfyUI"])

    if mode not in VIDEO_MODES:
        # 纯设计 / 纯图片任务不触发引擎探测（Galgame 有独立链路）。
        return out("", "not_applicable", [f"{mode} 不触发视频引擎路由"], ask=True)

    pkg_default = str((facts or {}).get("package_default_engine") or "").strip().lower()
    if pkg_default == "comfyui" and comfy.get("available", True):
        return out("comfyui", "package_default",
                   ["包默认视频引擎为 ComfyUI（config/project-defaults.json: default_engine）"])

    if gate_doc["tela_ready"]:
        return out("tela", "capability_tela_first",
                   ["四道能力门全过：runtime / hardware / weights / templates"])

    if comfy.get("available", True):
        return out("comfyui", "capability_fallback",
                   ["Tela 能力门未通过，改用 ComfyUI"] + reasons)
    return out("", "no_engine", ["Tela 与 ComfyUI 都不可用"] + reasons, ask=True,
               error="Tela 与 ComfyUI 都不可用：" + "；".join(reasons))



def route_new_project(cfg: dict, repo: Path = REPO, *, facts: dict | None = None,
                      ensure_missing: bool | None = None) -> dict:
    """探测 + 判定。`facts` 仅在测试/离线审计时注入，生产路径走真实探测。

    探测永不下载。`ensure_missing` 仅保留参数兼容，传 True 也只报告缺权重与
    `setup_tela.py plan` 入口；建工程 / 构建 / 重检都不得静默拉几十 GB。
    """
    mode = str(cfg.get("mode") or "dance")
    if facts is None and mode not in VIDEO_MODES:
        # 纯设计 / 图片 / Galgame 不产出视频：不跑显卡与权重探针。
        facts = {"schema": "engine-facts/v1", "mode": mode, "tela": {},
                 "comfyui": {"available": True}}
    if ensure_missing is None:
        ensure_missing = False
    facts = facts if facts is not None else collect_facts(
        repo, mode, cfg.get("tela_bin") or None,
        ensure_missing=ensure_missing)
    doc = decide(cfg, facts)
    doc["generated_by"] = "tools/engine_capability.py"
    return doc


def describe(doc: dict) -> list[str]:
    """给 CLI / NEXT_STEPS 用的中文摘要。"""
    lines = [f"引擎路由：{doc.get('engine') or '待用户确认'}"
             f"（来源 {doc.get('source')}）"]
    for r in doc.get("reasons") or []:
        lines.append(f"  - {r}")
    for w in doc.get("warnings") or []:
        lines.append(f"  ! {w}")
    if doc.get("ask_user"):
        lines.append("  → 需要用户指定引擎：不擅自生成")
    return lines


def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="新工程引擎路由（能力门控 Tela-first）")
    ap.add_argument("--mode", default="dance", choices=list(VIDEO_MODES) + ["galgame", "image_only", "design_only"])
    ap.add_argument("--engine", choices=["auto", "comfyui", "tela"], default="auto")
    ap.add_argument("--repo", default=str(REPO))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    cfg = {"mode": a.mode, "engine": a.engine}
    doc = route_new_project(cfg, Path(a.repo))
    if a.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        print("\n".join(describe(doc)))
    return 0 if doc.get("engine") else 3


if __name__ == "__main__":
    raise SystemExit(main())
