# -*- coding: utf-8 -*-
"""引擎能力烟雾矩阵：一条命令把「图片 + 视频各种组合」在最小质量下真跑一遍。

用途：换引擎版本（Tela 0.4.x → 0.5.x）、改模板、改 Runner 之后，确认能力没被悄悄打回。
只跑最小质量（0.1 MP / 1 秒 / 2 步），一个完整的矩阵通常 1–3 分钟。

用法（在任意工程目录里，读该目录的 execution-policy.json / project.tela.json）：

    python tools/engine_smoke_matrix.py --project <工程目录>                # 只做静态审计
    python tools/engine_smoke_matrix.py --project <工程目录> --run          # 真跑（服务不在就先起）

输出：`<工程目录>/.engine-smoke/<时间戳>/` 下的 scratch 工程、产物、`report.md`、`report.json`。
Tela 侧覆盖：文生图、单图改、双图改；单图视频、双图视频、3 图视频、1 条 guide、
显式 concat、guide + 独立音频、续接末帧、guide + generate 音轨；
另跑两条反例：多条参考默认被拦、参考视频 >12 s 被拦。
ComfyUI 侧只做静态审计（数槽位/加载节点）——没有 VHS 接线的工程本来就没法真跑动作迁移。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MP = 0.1
SECONDS = 1.0
FRAMES = 22          # 17k+5 网格里最小的一段（0.92 s）
STEPS = 2            # lcm 最少步数


def log(msg):
    print(f"[matrix] {msg}", flush=True)


# ---------------------------------------------------------------- 静态审计
def _image_backend(checkpoint) -> str:
    """图片工作流到底走的哪套权重：H3-Image 主干，还是 Ref2VA 借道。

    这个区分是 P1 的验收点：`tela-image.json` 是 Ref2VA 主干加 frames=1，
    用它出的图不能算 H3-Image 能力的验证证据。
    """
    name = str(checkpoint or "").lower()
    if not name:
        return "unknown"
    if "h3_image" in name or "h3-image" in name:
        return "h3-image"
    if "ref2va" in name or "fl2va" in name:
        return "ref2va-borrowed"
    return "other"


def audit_project(project_dir: Path, want: str | None = None) -> dict:
    """不联网：读 project.tela.json / project.json 的工作流，数能力。want=comfyui 时看 CF 视图。"""
    out = {"engine": None, "workflow": None, "image_slots": 0, "video_slots": 0,
           "audio_slots": 0, "image_backend": None, "loaders": [], "notes": []}
    tela = project_dir / "project.tela.json"
    proj = project_dir / "project.json"
    cfg = {}
    wf_path = None
    if tela.is_file() and want != "comfyui":
        cfg = json.loads(tela.read_text(encoding="utf-8"))
        out["engine"] = "tela"
        wf_path = project_dir / str(cfg.get("video_workflow") or "")
    elif proj.is_file():
        cfg = json.loads(proj.read_text(encoding="utf-8"))
        out["engine"] = str(cfg.get("engine") or "comfyui")
        wf_path = project_dir / str(cfg.get("video_workflow") or "")
    if not wf_path or not wf_path.is_file():
        out["notes"].append("找不到工作流文件")
        return out
    out["workflow"] = wf_path.name
    wf = json.loads(wf_path.read_text(encoding="utf-8"))
    for nid, node in wf.items():
        cls = str(node.get("class_type") or "")
        ins = node.get("inputs") or {}
        if cls == "TelaVideo":
            out["image_slots"] = sum(1 for k in ins if k.startswith("ref_image_"))
            out["video_slots"] = sum(1 for k in ins if k.startswith("ref_video_"))
            out["audio_slots"] = sum(1 for k in ins if k.startswith("ref_audio_"))
        elif cls == "TelaImage":
            out["image_slots"] = sum(1 for k in ins if k.startswith("ref_image_"))
            out["image_backend"] = _image_backend(ins.get("checkpoint"))
        if "LoadVideo" in cls or cls.startswith("VHS_"):
            out["loaders"].append(f"{nid}:{cls}")
        if cls == "MiniMaxH3ReferenceToVideo":
            out["image_slots"] = sum(1 for k in ins if k.startswith("ref_images."))
            out["video_slots"] = sum(1 for k in ins if k.startswith("ref_videos."))
            out["audio_slots"] = sum(1 for k in ins
                                     if k.startswith(("ref_video_audios.", "ref_audios.")))
            out["notes"].append(
                "CF 的 ref_videos 是 autogrow：没连线的槽不会出现在 inputs 里，"
                "数出来的是「已接几条」，不是上限 3 条")
    if out["engine"] == "comfyui" and out["video_slots"] == 0:
        out["notes"].append("CF 没有接 ref_videos：动作迁移/舞蹈复刻做不了，只能图 + 提示词 + 续接")
    if out["engine"] == "tela" and out["video_slots"]:
        out["notes"].append(
            "Runner 默认只送 1 条参考视频（≤12 s）：多条直接报错；显式 guide_mode=concat "
            "且合计 ≤12 s 才拼；模板槽数 ≠ 可送条数")
    return out


# ---------------------------------------------------------------- 双引擎对照
# 说明：这里产出的是「引擎能力点」，不是「业务线覆盖点」。
# 退役门禁要的 business_regression 是 dance/drama/... 这类业务证据，
# 只能由真实业务回归产出；本文件只给退役决策提供能力差异背景，不冒充业务通过。
ENGINE_ORDER = ("tela", "comfyui")
RUNNABLE = {"tela": True, "comfyui": False}


def _capability_points(audit: dict) -> dict:
    return {
        "image_slots": audit.get("image_slots") or 0,
        "video_slots": audit.get("video_slots") or 0,
        "audio_slots": audit.get("audio_slots") or 0,
        "image_backend": audit.get("image_backend"),
        "loaders": len(audit.get("loaders") or []),
        "workflow": audit.get("workflow"),
    }


def audit_engines(project_dir: Path, engines: list[str]) -> dict:
    """逐引擎静态审计。ComfyUI 侧明确标注 run=false：没有 VHS 接线就无法真跑。"""
    per: dict[str, dict] = {}
    cases: list[dict] = []
    for engine in engines:
        audit = audit_project(project_dir, engine)
        per[engine] = audit
        present = bool(audit.get("workflow"))
        # audit_project 在没有该引擎视图时会回落读 project.json，
        # 此时 audit["engine"] 不等于请求的引擎：这必须显式暴露，不能伪装成视图存在。
        view_present = (audit.get("engine") == engine)
        cap = _capability_points(audit)
        runnable = RUNNABLE.get(engine, False)
        case = {
            "name": f"engine:{engine}",
            "engine": engine,
            "view_present": view_present,
            "ok": present and view_present,
            "run": False if not runnable else None,
            "reason": ("ComfyUI 侧只做静态审计：没有 VHS 接线的工程无法真跑动作迁移"
                       if not runnable else "静态审计完成；真跑需显式 --run"),
            **cap,
        }
        if not view_present:
            case["reason"] = (f"工程没有 {engine} 视图；先派生："
                              f"python tools/engine_views.py derive <工程> --to {engine}")
        elif not present:
            case["reason"] = "找不到工作流文件"
        cases.append(case)
    return {
        "schema": "matrix-result/v1",
        "project": str(project_dir),
        "engines": list(engines),
        "per_engine": per,
        "cases": cases,
        "dual_engine": {
            "engines": list(engines),
            "views_present": [e for e in engines if per[e].get("engine") == e],
            "video_capable": [e for e in engines if (per[e].get("video_slots") or 0) > 0],
            "image_capable": [e for e in engines if (per[e].get("workflow") or "").lower().find("image") >= 0
                              or (per[e].get("image_slots") or 0) > 0],
            "h3_image_cases": [e for e in engines
                               if per[e].get("image_backend") == "h3-image"],
            "borrowed_image_cases": [e for e in engines
                                     if per[e].get("image_backend") == "ref2va-borrowed"],
            "note": "能力点只说明「这个引擎视图能接多少槽」，不说明业务是否回归通过；"
                    "image_backend=h3-image 才算真正走 H3-Image 权重，ref2va-borrowed 是借道，不能当 H3-Image 证据",
        },
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def emit_matrix_result(doc: dict, json_out: str | None) -> None:
    payload = json.dumps(doc, ensure_ascii=False, indent=2)
    if json_out:
        out = Path(json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload + "\n", encoding="utf-8")
        log(f"matrix-result/v1 -> {out}")
    print(payload)


# ---------------------------------------------------------------- 起服务
def _healthy(base: str) -> dict | None:
    try:
        with urllib.request.urlopen(base + "/health", timeout=3) as r:
            return json.loads(r.read().decode())
    except Exception:
        return None


def start_serve(project_dir: Path, base: str) -> subprocess.Popen | None:
    pol = json.loads((project_dir / "execution-policy.json").read_text(encoding="utf-8"))
    tela_bin = pol.get("tela_bin")
    models = pol.get("tela_models")
    if not tela_bin or not Path(tela_bin).is_file():
        log("没找到 tela_bin，跳过自动起服务")
        return None
    tpl = json.loads((REPO / "templates" / "tela" / "tela-video-ref2va.json").read_text(encoding="utf-8"))
    ins = tpl["1"]["inputs"]
    host_port = base.split("://", 1)[-1]
    args = [tela_bin, "serve", "--listen", host_port, "--checkpoint", str(ins["checkpoint"])]
    if models:
        args += ["--models", models]
    for part in str(ins.get("quant") or "").split(","):
        if part.strip():
            args += ["--quant", part.strip()]
    text_q = pol.get("tela_text_quant")
    if text_q:
        args += ["--quant", f"text={text_q}"]
    if pol.get("tela_vram_budget"):
        args += ["--vram-budget", str(pol["tela_vram_budget"])]
    # TELA_SINGLE_PASS_POLICY：冒烟也走单窗，别让测试用分窗掩盖段内跳变
    if "--window-frames" not in args:
        args += ["--window-frames", "384", "--window-rope", "global"]
    log("启动 tela serve：" + " ".join(args[:4]) + " …")
    p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(60):
        time.sleep(1)
        if _healthy(base):
            log("服务 ready")
            return p
    log("服务 60 秒内没 ready，按失败处理")
    return p


# ---------------------------------------------------------------- scratch 工程
def build_scratch(project_dir: Path, out: Path, base: str) -> dict:
    pol = json.loads((project_dir / "execution-policy.json").read_text(encoding="utf-8"))
    shutil.copy2(REPO / "runner" / "run_all.py", out / "run_all.py")
    (out / "reference").mkdir(parents=True, exist_ok=True)

    def ff(*args):
        subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)

    ff("-f", "lavfi", "-i", "testsrc2=size=256x448:rate=24", "-frames:v", "1", str(out / "reference/a.png"))
    ff("-f", "lavfi", "-i", "smptebars=size=256x448:rate=24", "-frames:v", "1", str(out / "reference/b.png"))
    ff("-f", "lavfi", "-i", "testsrc2=size=256x448:rate=24", "-f", "lavfi",
       "-i", "sine=frequency=440:sample_rate=48000", "-t", "3", "-ac", "2",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out / "reference/motion_a.mp4"))
    ff("-f", "lavfi", "-i", "smptebars=size=256x448:rate=24", "-f", "lavfi",
       "-i", "sine=frequency=880:sample_rate=48000", "-t", "3", "-ac", "2",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out / "reference/motion_b.mp4"))
    ff("-f", "lavfi", "-i", "testsrc2=size=256x448:rate=24", "-t", "13",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out / "reference/motion_long.mp4"))
    ff("-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000", "-t", "3", "-ac", "2",
       str(out / "reference/tone.wav"))

    def template(kind: str, audio: str, name: str):
        src = REPO / "templates" / "tela" / ("tela-image.json" if kind == "image" else "tela-video-ref2va.json")
        g = json.loads(src.read_text(encoding="utf-8"))
        ins = g["1"]["inputs"]
        ins["audio"] = audio
        ins["steps"] = STEPS
        if kind == "image":
            ins["frames"] = 1
        else:
            ins["frames"] = FRAMES
        (out / name).write_text(json.dumps(g, ensure_ascii=False, indent=2), encoding="utf-8")

    template("video", "none", "wf_none.api.json")
    template("video", "generate", "wf_gen.api.json")
    template("video", "forced", "wf_forced.api.json")
    template("image", "none", "wf_image.api.json")

    vmap = {
        "prompt": {"node": "1", "field": "prompt", "source": "prompt"},
        "seed": {"node": "1", "field": "seed", "source": "seed"},
        "seconds": {"node": "1", "field": "frames", "source": "seconds", "transform": "seconds_to_frames_17k5"},
        "width": {"node": "1", "field": "width"},
        "height": {"node": "1", "field": "height"},
        "image_input": {"node": "1", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"},
        "video_input": {"node": "1", "field": "ref_video_0", "placeholder_field": "ref_video_{i}",
                        "source": "video_refs"},
        "audio_input": {"node": "1", "field": "ref_audio_0", "source": "audio"},
        "video_output": {"node": "1"},
    }
    imap = {"prompt": {"node": "1", "field": "prompt", "source": "prompt"},
            "seed": {"node": "1", "field": "seed", "source": "seed"},
            "width": {"node": "1", "field": "width"},
            "height": {"node": "1", "field": "height"},
            "image_input": {"node": "1", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"},
            "image_output": {"node": "1"}}

    def prompt(tag, npic=1, nvid=0):
        ret = [f"<Subject 1> identity from <Picture 1>."]
        ret += [f"<Video {i}> body motion from <Video {i}>." for i in range(1, nvid + 1)]
        return (f"subject_definitions:\n<Subject 1> the person in <Picture 1>.\n\nsummary:\n{tag}\n\n"
                "retention_analysis:\n" + "\n".join(ret) + "\n\ndetailed_description:\n"
                f"[Shot 1] vertical shot, {tag}.\n\noverall_soundscape: room tone.\n\n"
                "non_diegetic_music: none.")

    def scene(sid, tag, npic=1, nvid=0, wf="wf_none.api.json", refs=("reference/a.png",),
              guides=None, audio=None, video_map=None, gmode=None):
        sc = {"id": sid, "prompt": prompt(tag, npic=npic, nvid=nvid),
              "seconds": SECONDS, "ref_files": list(refs), "video_workflow": wf,
              "file": f"segments/{sid}.mp4"}
        if guides:
            sc["video_refs"] = guides
        if audio:
            sc["audio_file"] = audio
        if gmode:
            sc["guide_mode"] = gmode
        return sc

    cases = [
        ("A1", {"id": "A1", "kind": "image", "prompt": "a red apple on a table", "file": "assets/A1.png"}),
        ("A2", {"id": "A2", "kind": "image", "refs": ["reference/a.png"],
                "prompt": "the person in <Picture 1>, portrait", "file": "assets/A2.png"}),
        ("A3", {"id": "A3", "kind": "image", "refs": ["reference/a.png", "reference/b.png"],
                "prompt": "two looks of <Picture 1> and <Picture 2>", "file": "assets/A3.png"}),
    ]
    scenes = [
        scene("V1", "one image to video"),
        scene("V2", "two references", npic=2, refs=("reference/a.png", "reference/b.png")),
        scene("V3", "one guide", nvid=1, guides=["reference/motion_a.mp4"]),
        # 两条参考只有在显式 concat 且合计 ≤12 s 时才允许（默认会被预检拦下）
        scene("V4", "two guides explicit concat", nvid=2,
              guides=["reference/motion_a.mp4", "reference/motion_b.mp4"], gmode="concat"),
        scene("V5", "three image slots", npic=3,
              refs=("reference/a.png", "reference/b.png", "reference/a.png")),
        scene("V6", "one guide plus standalone audio", nvid=1,
              guides=["reference/motion_a.mp4"], audio="reference/tone.wav", wf="wf_forced.api.json"),
        scene("V7", "ordinary continuity from early frames", npic=3,
              refs=("reference/a.png", "reference/b.png", "reference/c.png")),
        scene("V8", "one guide with generated audio", nvid=1,
              guides=["reference/motion_a.mp4"], wf="wf_gen.api.json"),
    ]
    project = {
        "engine": "tela", "mode": "dance",
        "image_workflow": "wf_image.api.json", "video_workflow": "wf_none.api.json",
        "image_map": imap, "video_map": vmap,
        "defaults": {"fps": 24, "seed": 336},
        "output": {"aspect_ratio": "9:16", "megapixels": MP, "fps": 24, "align": 32},
        "capabilities": {"image_slots": 8, "guide_videos": 4, "audio_input": "supported",
                         "megapixels": {"status": "adjustable",
                                        "range": {"min": 0.1, "max": 1.0, "step": 0.01}},
                         "fps": {"status": "fixed", "values": [24]},
                         "duration": {"status": "adjustable", "max_seconds": 15}},
        "assets": [c for _, c in cases],
        "scenes": scenes,
        "merged_file": "output/merged.mp4",
    }
    (out / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    # 反例工程：这些段必须被拦下，不能出片
    neg = dict(project)
    neg["scenes"] = [
        scene("N1", "two guides without mode", nvid=2,
              guides=["reference/motion_a.mp4", "reference/motion_b.mp4"]),
        scene("N2", "one guide longer than 12s", nvid=1,
              guides=["reference/motion_long.mp4"]),
    ]
    (out / "project_neg.json").write_text(json.dumps(neg, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    (out / "execution-policy.json").write_text(json.dumps({
        "tela_base_url": base, "tela_transport": "server",
        "tela_bin": pol.get("tela_bin"), "tela_models": pol.get("tela_models"),
        "tela_vram_budget": pol.get("tela_vram_budget"),
        "tela_text_quant": pol.get("tela_text_quant"), "auto_discovery": False,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"assets": [c["id"] for _, c in cases], "scenes": [s["id"] for s in scenes]}


# ---------------------------------------------------------------- 跑 + 核验
def probe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,width,height,nb_frames", "-of", "json", str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return {}
    try:
        streams = json.loads(r.stdout).get("streams") or []
    except Exception:
        return {}
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    return {"w": v.get("width"), "h": v.get("height"), "frames": v.get("nb_frames"),
            "audio": any(s.get("codec_type") == "audio" for s in streams)}


def run_negatives(out: Path) -> dict:
    """反例必须「非 0 退出 + 命中预期报错」才算过；都不需要真出片。"""
    cases = {}
    for cid, needle in (("N1", "单条参考只允许 1 条"),
                        ("N2", "超过单条 12s 上限")):
        t0 = time.time()
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", "run_all.py",
                            "--config", "project_neg.json", "--only-videos",
                            "--from-seg", cid, "--to-seg", cid, "--force-rerun", "--silent"],
                           cwd=str(out), capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        text = (r.stdout or "") + "\n" + (r.stderr or "")
        ok = r.returncode != 0 and needle in text
        log(f"negatives {cid}: exit={r.returncode} {time.time() - t0:.1f}s ok={ok}")
        cases[cid] = {"ok": ok, "bytes": 0, "error": "" if ok else text[-1200:]}
    return {"ok": all(c["ok"] for c in cases.values()), "cases": cases}


def run_matrix(out: Path) -> dict:
    results = {}
    for stage, args, expect in (
            ("assets", ["--only-assets"], [f"assets/A{i}.png" for i in (1, 2, 3)]),
            ("videos", ["--only-videos"], [f"segments/V{i}.mp4" for i in range(1, 9)])):
        t0 = time.time()
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", "run_all.py", *args, "--no-rest"],
                           cwd=str(out), capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        ok = r.returncode == 0
        log(f"{stage}: exit={r.returncode} {time.time() - t0:.1f}s")
        if not ok:
            tail = "\n".join((r.stdout or "").splitlines()[-14:]) + "\n" + (r.stderr or "")[-800:]
            results[stage] = {"ok": False, "error": tail, "cases": {}}
            continue
        cases = {}
        for rel in expect:
            p = out / rel
            meta = probe(p) if p.is_file() else {}
            good = bool(meta) and meta.get("w") == 224 and meta.get("h") == 416
            if stage == "videos":
                good = good and str(meta.get("frames")) == str(FRAMES)
            cases[Path(rel).stem] = {"ok": good, "bytes": p.stat().st_size if p.is_file() else 0, **meta}
        results[stage] = {"ok": all(c["ok"] for c in cases.values()), "cases": cases}
    results["negatives"] = run_negatives(out)
    return results


def write_report(root: Path, audit: dict, run: dict, elapsed: float):
    lines = ["# 引擎能力烟雾矩阵", "",
             f"- 耗时：{elapsed:.1f}s；最小质量：{MP} MP / {SECONDS}s / {FRAMES} 帧 / {STEPS} 步",
             "",
             "## 静态审计", "",
             f"- 引擎：{audit.get('engine')}；工作流：{audit.get('workflow')}",
             f"- 图片槽：{audit.get('image_slots')}；视频槽：{audit.get('video_slots')}；音频槽：{audit.get('audio_slots')}",
             f"- 视频加载节点：{', '.join(audit.get('loaders') or []) or '无'}",
             ""]
    lines += [f"- ⚠️ {n}" for n in audit.get("notes") or []]
    if run:
        lines += ["", "## 真跑结果", "", "| 组 | 用例 | 结果 | 画布 | 帧数 | 音轨 |", "|---|---|---|---|---|---|"]
        for stage, res in run.items():
            if stage == "negatives":
                continue
            for cid, c in (res.get("cases") or {}).items():
                lines.append(f"| {stage} | {cid} | {'✅' if c['ok'] else '❌'} | "
                             f"{c.get('w')}×{c.get('h')} | {c.get('frames')} | "
                             f"{'有' if c.get('audio') else '无'} |")
            if not res.get("ok"):
                lines += ["", f"**{stage} 失败输出**：", "", "```", str(res.get("error"))[:2000], "```"]
        neg = run.get("negatives") or {}
        if neg:
            lines += ["", "## 反例（应被拦下）", "", "| 用例 | 结果 |", "|---|---|"]
            for cid, c in (neg.get("cases") or {}).items():
                lines.append(f"| {cid} | {'✅ 已拦' if c['ok'] else '❌ 没拦住'} |")
            if not neg.get("ok"):
                lines += ["", "**反例失败输出**：", "", "```", str(neg.get("error") or neg)[:2000], "```"]
    (root / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (root / "report.json").write_text(json.dumps({"audit": audit, "run": run}, ensure_ascii=False,
                                                 indent=2), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, help="工程目录（读 execution-policy.json / project*.json）")
    ap.add_argument("--run", action="store_true", help="真跑矩阵（否则只做静态审计）")
    ap.add_argument("--engine", choices=("tela", "comfyui"), help="静态审计看哪个引擎的视图")
    ap.add_argument("--engines", help="逗号分隔的引擎列表（如 tela,comfyui）；给出时输出 matrix-result/v1 双引擎对照")
    ap.add_argument("--json-out", help="把 matrix-result/v1 写到该路径")
    ap.add_argument("--base-url", help="覆盖 execution-policy 的 tela_base_url")
    args = ap.parse_args()

    project = Path(args.project).resolve()

    if args.engines:
        engines = [e.strip().lower() for e in args.engines.split(",") if e.strip()]
        bad = [e for e in engines if e not in ENGINE_ORDER]
        if bad:
            ap.error(f"未知引擎：{','.join(bad)}；只能是 {','.join(ENGINE_ORDER)}")
        doc = audit_engines(project, engines)
        doc["run"] = False
        doc["run_note"] = "本次未执行真跑（未传 --run），也未启动任何服务或模型"
        emit_matrix_result(doc, args.json_out)
        return 0 if all(c["ok"] for c in doc["cases"]) else 1

    audit = audit_project(project, args.engine)
    log(f"审计：{json.dumps(audit, ensure_ascii=False)}")
    if not args.run:
        print(json.dumps(audit, ensure_ascii=False, indent=2))
        return 0

    pol = json.loads((project / "execution-policy.json").read_text(encoding="utf-8"))
    base = (args.base_url or pol.get("tela_base_url") or "http://127.0.0.1:8791").rstrip("/")
    out = project / ".engine-smoke" / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=False)
    built = build_scratch(project, out, base)
    log("scratch：" + str(out))
    started = None
    if not _healthy(base):
        started = start_serve(project, base)
    t0 = time.time()
    run = {}
    try:
        run = run_matrix(out)
    finally:
        elapsed = time.time() - t0
        write_report(out, audit, run, elapsed)
        if started and started.poll() is None:
            # tela 可能拉起子进程，按进程树收：Windows 用 taskkill /T，其它平台 terminate
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(started.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                started.kill()
    ok = all(v.get("ok") for v in run.values())
    log(("矩阵通过 ✅ " if ok else "矩阵有失败 ❌ ")
        + f"报告：{out / 'report.md'}（scratch 与产物都在这里，可删）")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
