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
IMAGE_AUX = ("qwen3vl_8b_int8_convrot", "qwen_image_2.1_vae_bf16", "一致性无偏移")
VIDEO_STACK = ("minimax_h3_hybrid_fl2va_ref2va", "minimax_h3_video_vae_int8_convrot", "qwen3vl_32b_minimax_h3")


def port_open(host: str, port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1.0)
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
    info["service_cmd"] = f'"{venv_py}" main.py --listen 127.0.0.1 --port 8188 --extra-model-paths-config extra_model_paths.yaml'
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
    return {
        "present": True,
        "root": d,
        "image_stack_ok": all(any(k in n for n in names) for k in IMAGE_STACK),
        "image_aux_ok": [k for k in IMAGE_AUX if not any(k in n for n in names)],
        "video_stack_ok": all(any(k in n for n in names) for k in VIDEO_STACK),
        "counts": {k: len(v) for k, v in hits.items()},
    }


def serve(comfy: dict, tela: dict) -> int:
    """按 doctor 的结论拉起可用引擎；前台阻塞，Ctrl+C 一起停。"""
    procs = []
    if comfy.get("present") and comfy.get("venv_python") and comfy.get("torch"):
        cwd = comfy["root"]
        args = [comfy["venv_python"], "main.py", "--listen", "127.0.0.1", "--port", "8188",
                "--extra-model-paths-config", "extra_model_paths.yaml"]
        procs.append(("image", subprocess.Popen(args, cwd=cwd)))
    if tela.get("present") and tela.get("doctor_ok"):
        models = os.environ.get("TELA_MODELS") or ""
        args = [tela["bin"], "serve", "--port", "8765", "--listen", "127.0.0.1:8765",
                "--checkpoint", "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors", "--quant", "dit=int8,vae-video-dec=int8"]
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
    a = ap.parse_args()

    comfy = find_comfy(a.comfy)
    tela = find_tela(a.tela_bin)
    models = scan_models(a.models)

    if a.command == "serve":
        return serve(comfy, tela)

    image_ready = bool(comfy.get("present") and comfy.get("torch") and models.get("image_stack_ok"))
    video_ready = bool(tela.get("present") and tela.get("doctor_ok") and models.get("video_stack_ok"))

    report = {
        "schema": "media-env/v1",
        "engines": {
            "image": {"engine": "comfyui+qwen2.1", "ready": image_ready, "detail": comfy,
                      "blocked_by": [] if image_ready else ["engine 或 torch 或 权重缺失"]},
            "video": {"engine": "tela+h3-ref2va", "ready": video_ready,
                      "service_up": bool(tela.get("api_8765")), "detail": tela,
                      "blocked_by": [] if video_ready else ["engine 或 权重缺失"]},
        },
        "models": models,
        "policy": {
            "image_engine": "comfyui+qwen2.1",
            "video_engine": "tela+h3-ref2va",
            "cross_engine": "图片与视频天然不同引擎；同集内禁止第二个图引擎，除非在 reference-registry.engine_policy 显式声明",
        },
    }

    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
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
            print(f"模型根 {models['root']}：图权 {'齐' if models.get('image_stack_ok') else '缺'}"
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

    return 0 if (image_ready or video_ready) else 1


if __name__ == "__main__":
    sys.exit(main())

