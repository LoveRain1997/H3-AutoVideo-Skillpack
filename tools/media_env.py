#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""media_env.py —— 图片/视频引擎统一探针（只读，不下载、不改任何文件）

目的：让 AI 与用户都不再靠猜。一条命令回答三件事：
  1) 这台机器现在能用哪个引擎出图、哪个引擎出视频；
  2) 缺什么（torch / 权重 / 端口 / 服务）；
  3) 缺的东西用哪条命令补。

用法:
  python tools/media_env.py doctor [--json] [--comfy <ComfyUI 根>] [--tela-bin <exe>] [--models <dir>]

退出码: 0 至少一个引擎 ready；1 有引擎缺依赖；2 探针自身跑不起来。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request

IMAGE_STACK = ("qwen_image_2.1_turbo_int8_convrot",)
# P1：H3-Image 独立链。图片不再只有 ComfyUI + qwen2.1 一条路，
# 所以检查必须按任务问「这条链在不在」，而不是按引擎名硬判。
IMAGE_STACK_TELA = ("minimax_h3_image_pruned_bf16",)
IMAGE_AUX = ("qwen3vl_8b_int8_convrot", "qwen_image_2.1_vae_bf16", "一致性无偏移")
VIDEO_STACK = ("minimax_h3_hybrid_fl2va_ref2va", "minimax_h3_video_vae_int8_convrot", "qwen3vl_32b_minimax_h3")

# 任务 → 需要哪条栈、哪个模板。模板缺失与权重缺失是两种不同的阻塞，分开报。
# wired=False 表示“文件和权重齐了也跑不起来”：执行链路还没有这条分支。
# 不写这一项等于用“模板存在”冒充“任务可用”，环境一变就会误报 ready。
TASK_SPECS = {
    "image.t2i": {"engine": "tela+h3-image", "stack": "image_tela_ok",
                  "template": "templates/tela/image/h3-image-t2i.json",
                  "wired": False,
                  "unwired_reason": "runner 没有 image 任务分支；build 只认 tela-image.json"},
    "image.i2i": {"engine": "tela+h3-image", "stack": "image_tela_ok",
                  "template": "templates/tela/image/h3-image-i2i.json",
                  "wired": False,
                  "unwired_reason": "runner 没有 image 任务分支；build 只认 tela-image.json"},
    "image.t2i.comfyui": {"engine": "comfyui+qwen2.1", "stack": "image_comfy_ok",
                          "template": None},
    "video.ref2va": {"engine": "tela+h3-ref2va", "stack": "video_stack_ok",
                     "template": "templates/tela/tela-video-ref2va.json",
                     "wired": True},
}


# 端口探测超时。Windows 上连本机死端口不会立刻 RST，要等满超时才返回：
# 1s 超时 = 每次探测固定烧 1s，doctor 探两个端口就白等 2s（测试里被放大成几十秒）。
# 真服务 accept 是毫秒级，100ms 足够；慢机器可用 H3_PROBE_TIMEOUT_S 调大。
PROBE_TIMEOUT_S = min(max(float(os.environ.get("H3_PROBE_TIMEOUT_S") or 0.1), 0.01), 5.0)


def port_open(host: str, port: int, timeout: float | None = None) -> bool:
    with socket.socket() as s:
        s.settimeout(PROBE_TIMEOUT_S if timeout is None else timeout)
        return s.connect_ex((host, port)) == 0


def http_json(url: str, timeout: float = 3.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        return {"__error__": str(exc)}


def find_comfy(explicit: str | None) -> dict:
    cands = [explicit, os.environ.get("COMFYUI_DIR")]
    # 常见布局：<root>/ComfyUI 或 <root> 自身就是 ComfyUI
    roots = [c for c in cands if c]
    root = None
    for c in roots:
        for probe in (c, os.path.join(c, "ComfyUI")):
            if os.path.isfile(os.path.join(probe, "main.py")):
                root = probe
                break
    if not root:
        return {"present": False, "reason": "找不到 main.py（设置 COMFYUI_DIR 或 --comfy）",
                "fix": "export COMFYUI_DIR=<ComfyUI 根目录>"}
    venv_py = os.path.join(root, ".venv", "Scripts", "python.exe")
    if not os.path.exists(venv_py):
        venv_py = os.path.join(root, ".venv", "bin", "python")
    info = {"present": True, "root": root, "venv_python": venv_py if os.path.exists(venv_py) else None}
    if not info["venv_python"]:
        info["reason"] = "缺少 .venv（同目录的 standalone-env 常无 torch，不能替代）"
        info["fix"] = "按 COMFYUI_SETUP_GUIDE.md 建 .venv 后重跑 doctor"
        return info
    try:
        out = subprocess.run([venv_py, "-c", "import torch;print(torch.__version__)"],
                             capture_output=True, text=True, timeout=30)
        info["torch"] = (out.stdout or "").strip() or None
        if out.returncode != 0:
            info["reason"] = "该 venv 里 import torch 失败"
            info["fix"] = "在 .venv 内安装匹配 CUDA 的 torch"
    except Exception as exc:  # noqa: BLE001
        info["reason"] = f"torch 探测失败：{exc}"
    info["api_8188"] = port_open("127.0.0.1", 8188)
    info["service_cmd"] = f'"{venv_py}" main.py --listen 127.0.0.1 --port 8188 --high-ram --disable-fast-disk --extra-model-paths-config extra_model_paths.yaml'
    return info


def find_tela(explicit: str | None) -> dict:
    exe = explicit or os.environ.get("TELA_BIN")
    if not exe or not os.path.exists(exe):
        found = shutil.which("tela")
        if not found:
            return {"present": False, "reason": "找不到 tela.exe（设置 TELA_BIN）",
                    "fix": "export TELA_BIN=<tela 可执行文件>"}
        exe = found
    info = {"present": True, "bin": exe}
    try:
        out = subprocess.run([exe, "doctor", "--json"], capture_output=True, text=True, timeout=90)
        info["doctor_ok"] = out.returncode == 0
        info["doctor"] = (out.stdout or "").strip()[:4000] or None
    except Exception as exc:  # noqa: BLE001
        info["doctor_ok"] = False
        info["reason"] = f"doctor 失败：{exc}"
    info["api_8765"] = port_open("127.0.0.1", 8765)
    info["service_cmd"] = f'{exe} serve --models "%TELA_MODELS%" --checkpoint minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors --quant "dit=int8,vae-video-dec=int8" --port 8765 --listen 127.0.0.1:8765'
    return info


def scan_models(models_dir: str | None) -> dict:
    d = models_dir or os.environ.get("TELA_MODELS")
    if not d or not os.path.isdir(d):
        return {"present": False, "reason": "模型根不存在（TELA_MODELS / --models）"}
    hits = {}
    for sub in ("diffusion_models", "checkpoints", "text_encoders", "vae", "loras"):
        p = os.path.join(d, sub)
        if os.path.isdir(p):
            hits[sub] = sorted(os.listdir(p))
    names = {n.lower() for files in hits.values() for n in files}

    def stack_ok(reqs) -> bool:
        return all(any(k.lower() in n for n in names) for k in reqs)

    return {
        "present": True,
        "root": d,
        "image_stack_ok": stack_ok(IMAGE_STACK),
        "image_comfy_ok": stack_ok(IMAGE_STACK),
        "image_tela_ok": stack_ok(IMAGE_STACK_TELA),
        "image_aux_ok": [k for k in IMAGE_AUX if not any(k.lower() in n for n in names)],
        "video_stack_ok": stack_ok(VIDEO_STACK),
        "counts": {k: len(v) for k, v in hits.items()},
    }


def serve(comfy: dict, tela: dict) -> int:
    """按 doctor 的结论拉起可用引擎；前台阻塞，Ctrl+C 一起停。"""
    procs = []
    if comfy.get("present") and comfy.get("venv_python") and comfy.get("torch"):
        cwd = comfy["root"]
        args = [comfy["venv_python"], "main.py", "--listen", "127.0.0.1", "--port", "8188",
                "--high-ram", "--disable-fast-disk",
                "--extra-model-paths-config", "extra_model_paths.yaml"]
        procs.append(("image", subprocess.Popen(args, cwd=cwd)))
    if tela.get("present") and tela.get("doctor_ok"):
        models = os.environ.get("TELA_MODELS") or ""
        args = [tela["bin"], "serve", "--port", "8765", "--listen", "127.0.0.1:8765",
                "--checkpoint", "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors", "--quant", "dit=int8,vae-video-dec=int8",
                "--allow-local-paths"]
        if models:
            args += ["--models", models]
        procs.append(("video", subprocess.Popen(args)))
    if not procs:
        print("没有可用引擎：先跑 doctor 并按 reason 修", file=sys.stderr)
        return 2
    try:
        for name, _ in procs:
            print(f"[serve] {name} 引擎已启动，等待就绪…")
        for _ in range(90):
            ok_i = port_open("127.0.0.1", 8188)
            ok_v = port_open("127.0.0.1", 8765)
            if ok_i or ok_v:
                print(f"[serve] 就绪：图={'up' if ok_i else 'down'} 视={'up' if ok_v else 'down'}")
                break
            import time
            time.sleep(1)
        print("[serve] 跑完后 Ctrl+C 停止（本进程会转发终止信号）")
        for _, p in procs:
            p.wait()
    except KeyboardInterrupt:
        for _, p in procs:
            p.terminate()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["doctor", "serve"])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--comfy")
    ap.add_argument("--tela-bin")
    ap.add_argument("--models")
    ap.add_argument("--task", action="append",
                    help="按任务检查（image.t2i / image.i2i / video.ref2va / "
                         "image.t2i.comfyui），可重复或逗号分隔")
    a = ap.parse_args()

    comfy = find_comfy(a.comfy)
    tela = find_tela(a.tela_bin)
    models = scan_models(a.models)

    if a.command == "serve":
        return serve(comfy, tela)

    image_ready = bool(comfy.get("present") and comfy.get("torch") and models.get("image_stack_ok"))
    video_ready = bool(tela.get("present") and tela.get("doctor_ok") and models.get("video_stack_ok"))

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def task_state(task: str) -> dict:
        """任务级就绪：问「这个任务要哪条链」，不问「图片归哪个引擎」。

        模板缺失与权重缺失分开列，因为修法不同：一个是补文件，一个是换机器或装权重。
        """
        spec = TASK_SPECS.get(task)
        if spec is None:
            return {"task": task, "ready": False, "known_tasks": sorted(TASK_SPECS),
                    "blocked_by": [f"未知任务：{task}"]}
        blocked = []
        if spec.get("wired") is False:
            # 放最前：这一条不修，后面权重和模板齐了也白搭
            blocked.append("执行链路未接通：" + str(spec.get("unwired_reason") or "runner 没有该任务分支"))
        if not models.get(spec["stack"]):
            blocked.append(f"权重栈缺失（{spec['stack']}）："
                           f"跑 python tools/tela_env.py setup plan 看官方下载命令")
        if spec["template"] and not os.path.isfile(os.path.join(repo, spec["template"])):
            blocked.append(f"模板缺失：{spec['template']}")
        if spec["engine"].startswith("tela"):
            if not tela.get("present"):
                blocked.append("tela 可执行文件未找到（TELA_BIN / --tela-bin）")
            elif not tela.get("doctor_ok"):
                # doctor 返回非 0 不等于跑不起来：它可能只是报告了环境告警。
                why = tela.get("reason") or "doctor 有告警（跑 tela doctor 看完整清单）"
                blocked.append(f"tela doctor 未通过：{why}")
        elif not (comfy.get("present") and comfy.get("torch")):
            blocked.append("ComfyUI 或 torch 缺失")
        return {"task": task, "engine": spec["engine"], "ready": not blocked,
                "template": spec["template"], "blocked_by": blocked}

    tasks = []
    for raw in (a.task or []):
        tasks += [t.strip() for t in raw.split(",") if t.strip()]

    report = {
        "schema": "media-env/v1",
        "engines": {
            "image": {"engine": "comfyui+qwen2.1", "ready": image_ready, "detail": comfy,
                      "blocked_by": [] if image_ready else ["engine 或 torch 或 权重缺失"]},
            "image_h3": {"engine": "tela+h3-image", "ready": bool(models.get("image_tela_ok")),
                         "blocked_by": [] if models.get("image_tela_ok")
                         else ["H3-Image 权重缺失（minimax_h3_image_pruned_bf16）"]},
            "video": {"engine": "tela+h3-ref2va", "ready": video_ready,
                      "service_up": bool(tela.get("api_8765")), "detail": tela,
                      "blocked_by": [] if video_ready else ["engine 或 权重缺失"]},
        },
        "models": models,
        "policy": {
            "image_engine": "按任务解析：image.t2i / image.i2i 走 tela+h3-image；"
                            "image.t2i.comfyui 走 comfyui+qwen2.1",
            "video_engine": "tela+h3-ref2va",
            "cross_engine": "图片与视频天然不同引擎；同集内禁止第二个图引擎，除非在 reference-registry.engine_policy 显式声明",
        },
    }
    if tasks:
        report["tasks"] = {t: task_state(t) for t in tasks}

    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for t in tasks:
            st = task_state(t)
            print(f"任务 {t:<20} {'READY' if st['ready'] else 'BLOCKED'}（{st.get('engine') or '-'}）")
            for b in st.get("blocked_by") or []:
                print(f"  - {b}")
        if tasks:
            print("")
        print(f"图片引擎 comfyui+qwen2.1 : {'READY' if image_ready else 'BLOCKED'}")
        if not image_ready:
            for k in ("reason", "fix"):
                if comfy.get(k):
                    print(f"  - {k}: {comfy[k]}")
        print(f"视频引擎 tela+h3-ref2va  : {'READY' if video_ready else 'BLOCKED'}"
              f"（服务{'在跑' if tela.get('api_8765') else '未起'}）")
        if not video_ready:
            for k in ("reason",):
                if tela.get(k):
                    print(f"  - {k}: {tela[k]}")
        if models.get("present"):
            print(f"模型根 {models['root']}：图权(comfy) {'齐' if models.get('image_stack_ok') else '缺'}"
                  f" / 图权(h3) {'齐' if models.get('image_tela_ok') else '缺'}"
                  f" / 视权 {'齐' if models.get('video_stack_ok') else '缺'}")
            if models.get("image_aux_ok"):
                print("  图缺辅助件: " + ", ".join(models["image_aux_ok"]))
        else:
            print("模型根: 未找到（设置 TELA_MODELS 或 --models）")
        print("起服务:")
        if comfy.get("service_cmd"):
            print("  图: " + comfy["service_cmd"])
        if tela.get("service_cmd"):
            print("  视: " + tela["service_cmd"])

    if tasks:
        # 指定了任务就以任务为准：任一任务不就绪即退出 1，
        # 不能被另一条链的 READY 掩盖。
        return 0 if all(report["tasks"][t]["ready"] for t in tasks) else 1
    return 0 if (image_ready or video_ready) else 1


if __name__ == "__main__":
    sys.exit(main())

