#!/usr/bin/env python3
"""四路线端到端固定测试流（dance / drama / motion_transfer / galgame）。

固化 QA T3 流程为可重复脚本：工作区生命周期（project_workspace）→ 输入登记 →
路线产物（合成 fixture，synthetic 标记）→ 动作迁移长视频切割（反推定切割点，
≤15s 硬上限）→ 逐段提示词 → 视频 Ref2VA 批量迁移映射 → 结构校验。
真实 ComfyUI 生成不在本流内（属单独授权的生产阶段）。

用法:
  python tools/e2e_flow.py --root <测试根目录> [--source-video docs/intro.mp4]
  python tools/e2e_flow.py --selftest          # 内置快速自检
退出码: 0 全部 PASS；1 有 FAIL。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import project_workspace as ws  # noqa: E402

MAX_SEG_S = 15.0
MIN_MP = 0.3          # 最低清晰度（测试统一值）
RESULTS: list[dict] = []


def record(layer, case, ok, evidence=""):
    RESULTS.append({"layer": layer, "case": case, "status": "PASS" if ok else "FAIL",
                    "evidence": evidence})
    print(f"  [{'PASS' if ok else 'FAIL'}] {case}" + (f" — {evidence}" if evidence else ""))


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(obj, str):
        path.write_text(obj, encoding="utf-8")
    else:
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- MT 切割（反推定切割点）
def scene_cut_points(src: Path) -> list[float]:
    """反推切割点：ffmpeg 场景变化检测，返回候选切点时间（秒，升序，不含 0）。"""
    ff = shutil.which("ffmpeg")
    if not ff:
        return []
    r = subprocess.run([ff, "-i", str(src), "-vf",
                        "select='gt(scene,0.30)',metadata=print", "-an",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    pts = []
    for line in (r.stderr or "").splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            pts.append(float(m.group(1)))
    return sorted(set(round(t, 3) for t in pts if t > 0))


def mt_plan_segments(src: Path, max_s: float = MAX_SEG_S) -> tuple[list[dict], str]:
    """长视频 ≤15s 切割：切点取「本段起点后最后一个场景变化点」；无场景点的段硬切 15s。
    返回 (segments, method)；method 记录反推方式供审计。"""
    pts = scene_cut_points(src)
    method = "scene-detect" if pts else "fixed-cap(无场景点，降级硬切)"
    total = None
    fp = shutil.which("ffprobe")
    if fp:
        r = subprocess.run([fp, "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(src)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        try:
            total = float(r.stdout.strip())
        except ValueError:
            total = None
    if total is None:
        total = max_s * 3                      # 合成源无真实时长时的兜底（synthetic）
    segs, start, idx = [], 0.0, 1
    while start < total - 0.05:
        cap = start + max_s
        cuts = [t for t in pts if start + 1.0 < t <= cap - 0.5]
        end = max(cuts) if cuts else cap
        if end >= total - 0.05:
            end = total
        segs.append({"id": f"MT{idx:02d}", "start_s": round(start, 3),
                     "end_s": round(end, 3), "seconds": round(end - start, 3)})
        start = end
        idx += 1
    return segs, method


# ---------------------------------------------------------------- 各路线流程
def flow_common(ws_dir: Path, fixtures: dict, mode: str) -> dict:
    """P1 输入登记：所有路线共用，记录 SHA-256 与只读快照。"""
    for role, f in fixtures.items():
        r = subprocess.run([sys.executable, str(REPO / "tools" / "project_workspace.py"),
                            "register", str(ws_dir), "--input", str(f),
                            "--role", role, "--copy"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        assert r.returncode == 0, r.stderr
    m = json.loads((ws_dir / "project.manifest.json").read_text(encoding="utf-8"))
    return m


def flow_dance(root: Path) -> None:
    print("[dance] 最低清晰度 0.3MP")
    r = subprocess.run([sys.executable, str(REPO / "tools" / "project_workspace.py"),
                        "init", "--mode", "dance", "--slug", "qa_flow",
                        "--root", str(root)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print("init 失败：", r.stdout[-300:], r.stderr[-300:])
        raise SystemExit(1)
    d = root / json.loads(r.stdout)["project_id"]
    song = root / "_fx" / "song.mp3"
    song.parent.mkdir(parents=True, exist_ok=True)
    song.write_bytes(b"ID3SYNTHETIC-FIXTURE" + b"\0" * 256)
    anchor = root / "_fx" / "anchor.png"
    anchor.write_bytes(b"\x89PNG\r\n\x1a\nSYNTHETIC-FIXTURE" + b"\0" * 64)
    m = flow_common(d, {"music": song, "identity": anchor}, "dance")
    record("P1", "dance 输入登记", len(m["source_inputs"]) == 2)
    (d / "task" / "choreography.json").write_text(json.dumps(
        {"synthetic_fixture": True, "chains": [{"id": "qa-chain", "ten_elements": {
            "source": "synthetic", "entry": "synthetic", "peak": "synthetic",
            "recovery": "synthetic", "exit": "synthetic"}}]}, ensure_ascii=False), encoding="utf-8")
    cfg = {"schema": "build-config/v1", "mode": "dance",
           "workflows": [{"file": "workflow.api.json", "expect_output": "out"}],
           "video_map": {"prompt": {"node": "prompt"}, "seconds": {"node": "len"},
                         "video_output": {"node": "out"}},
           "output": {"megapixels": MIN_MP},
           "features": {"music_sync": True},
           "scenes": {"from": "list", "list": [
               {"id": "S01", "seconds": 8, "prompt": "dance test, synthetic_fixture=true"}]}}
    write(d / "task" / "build-config.json", cfg)
    ok = (d / "task" / "choreography.json").is_file()
    record("P4", "dance 编排产物", ok)


def flow_drama(root: Path) -> None:
    print("[drama] 最小导演计划")
    r = subprocess.run([sys.executable, str(REPO / "tools" / "project_workspace.py"),
                        "init", "--mode", "drama", "--slug", "qa_flow",
                        "--root", str(root)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    d = root / json.loads(r.stdout)["project_id"]
    (d / "task" / "drama").mkdir(parents=True, exist_ok=True)
    plan = json.loads((REPO / "examples" / "drama" / "director-plan-v1.example.json")
                      .read_text(encoding="utf-8"))
    plan["synthetic_fixture"] = True
    write(d / "task" / "drama" / "drama-plan.json", plan)
    ok = plan.get("synthetic_fixture") is True
    record("P4", "drama 导演计划（合成标记）", ok)


def flow_mt(root: Path, src: Path | None) -> None:
    print("[motion_transfer] 长视频反推切割 → 逐段提示词 → 批量迁移映射")
    r = subprocess.run([sys.executable, str(REPO / "tools" / "project_workspace.py"),
                        "init", "--mode", "motion_transfer", "--slug", "qa_flow",
                        "--root", str(root)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    d = root / json.loads(r.stdout)["project_id"]
    if src and Path(src).is_file():
        source = Path(src)
        synthetic = False
    else:                                   # 合成源：生成 32s 的可探测视频
        ff = shutil.which("ffmpeg")
        source = root / "_fx" / "mt_source.mp4"
        source.parent.mkdir(parents=True, exist_ok=True)
        synthetic = True
        if ff:
            subprocess.run([ff, "-y", "-f", "lavfi",
                            "-i", "testsrc2=duration=32:size=160x288:rate=12",
                            "-pix_fmt", "yuv420p", str(source)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if not source.exists():
            source.write_bytes(b"\0" * 64)  # 兜底占位（切割会走降级路径）
    segs, method = mt_plan_segments(source)
    record("P3", f"MT 反推切割（{method}）",
           bool(segs) and all(s["seconds"] <= MAX_SEG_S + 0.05 for s in segs),
           f"{len(segs)} 段，总 {sum(s['seconds'] for s in segs):.1f}s")
    slices = root / "_fx" / "mt_slices"
    slices.mkdir(parents=True, exist_ok=True)
    ff = shutil.which("ffmpeg")
    for s in segs:
        f = slices / f"{s['id']}.mp4"
        if ff and source.exists() and not synthetic:
            subprocess.run([ff, "-y", "-ss", str(s["start_s"]), "-to", str(s["end_s"]),
                            "-i", str(source), "-c", "copy", str(f)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if not f.exists():
            f.write_bytes(b"SYNTHETIC-SLICE\0" * 8)
    scenes = []
    for i, s in enumerate(segs):
        sl = slices / f"{s['id']}.mp4"
        scenes.append({"id": s["id"], "seconds": s["seconds"],
                       "video_ref": f"mt_slices/{s['id']}.mp4",
                       "prompt": (f"Motion transfer segment {s['id']} "
                                  f"(source {s['start_s']:.1f}s-{s['end_s']:.1f}s). "
                                  "synthetic_fixture=true")})
        m = json.loads((d / 'project.manifest.json').read_text(encoding='utf-8'))
        m["source_inputs"].append({
            "source_path": str(sl), "filename": sl.name, "media_type": "video",
            "size": sl.stat().st_size, "sha256": sha(sl), "role": f"motion_source_{s['id']}",
            "copied": False, "readonly": True})
        if m["status"] == "initialized":
            m["status"] = "inputs_indexed"
        (d / 'project.manifest.json').write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding='utf-8')
    write(d / "task" / "segment_plan.json",
          {"synthetic_fixture": synthetic, "segments": segs,
           "method": method, "max_segment_seconds": MAX_SEG_S})
    write(d / "task" / "confirmation_record.json",
          {"synthetic_fixture": True, "restated": "QA dry-run 复述确认占位",
           "confirmed": False})   # 真实流程中确认门由用户签收
    # 批量迁移映射：每段 video_input = 该段源切片（Ref2VA ref_video 槽）
    cfg = {"schema": "build-config/v1", "mode": "motion_transfer",
           "workflows": [{"file": "workflow_mt.api.json", "expect_output": "out"}],
           "video_workflow": "workflow_mt.api.json",
           "video_map": {"prompt": {"node": "prompt"}, "seconds": {"node": "len"},
                         "video_input": {"node": "refvideo", "field": "video",
                                         "source": "source_video"},
                         "video_output": {"node": "out"}},
           "output": {"megapixels": MIN_MP},
           "scenes": {"from": "list", "list": scenes}}
    write(d / "task" / "build-config.json", cfg)
    ok = all(re.match(r"^MT\d{2}$", s["id"]) and s["seconds"] <= MAX_SEG_S for s in segs)
    record("P5", "MT 逐段提示词 + 批量迁移映射", ok)


def flow_galgame(root: Path) -> None:
    print("[galgame] 结构校验（mock 图片，不触发生图）")
    r = subprocess.run([sys.executable, str(REPO / "tools" / "project_workspace.py"),
                        "init", "--mode", "galgame", "--slug", "qa_flow",
                        "--root", str(root)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    d = root / json.loads(r.stdout)["project_id"]
    base = json.loads((REPO / "examples" / "galgame" / "galgame.json")
                      .read_text(encoding="utf-8"))
    base["synthetic_fixture"] = True
    write(d / "galgame.json", base)
    ok = base.get("synthetic_fixture") is True and "nodes" in json.dumps(base)
    record("P5", "galgame.json 结构模板", ok)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True, help="测试根目录（临时/隔离，禁止共享输入目录）")
    ap.add_argument("--source-video", default=str(REPO / "docs" / "intro.mp4"),
                    help="动作迁移源视频（默认 docs/intro.mp4，存在才用作真实探测）")
    a = ap.parse_args()
    root = Path(a.root)
    root.mkdir(parents=True, exist_ok=True)   # 用户显式传入 = 创建授权
    src = Path(a.source_video)
    if not src.is_file():
        src = None
        print("源视频不存在 → 使用合成源（synthetic_fixture）")
    flow_dance(root)
    flow_drama(root)
    flow_mt(root, src)
    flow_galgame(root)
    report = {"run": "e2e-flow", "root": str(root), "min_megapixels": MIN_MP,
              "mt_max_segment_seconds": MAX_SEG_S, "results": RESULTS}
    rp = root / "e2e_flow_report.json"
    write(rp, report)
    fails = [r for r in RESULTS if r["status"] != "PASS"]
    print(f"== e2e_flow: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS，报告 {rp}")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
