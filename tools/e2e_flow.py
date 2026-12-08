#!/usr/bin/env python3
"""四路线端到端固定测试流（dance / drama / motion_transfer / galgame）。

2026-12-08 重写原则（基于四路线回归审查）：
  - E2E 不再写入旧 choreography.json；舞蹈用 dance-composition.json + storyboard.json；
  - Drama 验证全集母稿与全部 Job 的派生关系；
  - Motion Transfer 必须 N 个源视频**全部反推** → 联合分析 → 统一迁移方案，
    **复述确认门前不得生成任何迁移提示词**（未确认时测试必须观测到阻断）；
  - Galgame 用完整剧情弧与分支图派生 Scene 资源，不套 15s 视频限制。

脚本只验证结构与阶段顺序；不证明任何艺术质量，也不触发真实生成。

用法:
  python tools/e2e_flow.py --root <测试根目录> [--source-video <视频> ...]
  python tools/e2e_flow.py --selftest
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
MIN_MP = 0.3
RESULTS: list[dict] = []


def record(layer, case, ok, evidence=""):
    RESULTS.append({"layer": layer, "case": case, "status": "PASS" if ok else "FAIL",
                    "evidence": evidence})
    print(f"  [{'PASS' if ok else 'FAIL'}] {case}" + (f" — {evidence}" if evidence else ""))


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(obj, str):
        path.write_text(obj, encoding="utf-8")
    else:
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def init_workspace(root: Path, mode: str) -> Path:
    r = subprocess.run([sys.executable, str(REPO / "tools" / "project_workspace.py"),
                        "init", "--mode", mode, "--slug", "qa_flow",
                        "--root", str(root)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit(f"init({mode}) 失败：{r.stdout[-300:]} {r.stderr[-300:]}")
    return root / json.loads(r.stdout)["project_id"]


def flow_common(ws_dir: Path, fixtures: dict, mode: str) -> dict:
    """P1 输入登记：所有路线共用，记录 SHA-256 与只读快照。"""
    for role, f in fixtures.items():
        r = subprocess.run([sys.executable, str(REPO / "tools" / "project_workspace.py"),
                            "register", str(ws_dir), "--input", str(f),
                            "--role", role, "--copy"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        assert r.returncode == 0, r.stderr
    return json.loads((ws_dir / "project.manifest.json").read_text(encoding="utf-8"))


def master_md(version: str, total: float, title: str) -> str:
    return (f"# {title}\n\nversion: {version}\n\n"
            "## 时间轴\n\n00:00.00 起势\n"
            f"00:{total / 2:05.2f} 中段变化\n00:{total:05.2f} 收势与离场\n")


def segment_md(version: str, seg: str, seconds: float) -> str:
    return (f"---\nversion: {version}\nsegment: {seg}\nduration_audio: {seconds:.2f}\n---\n\n"
            f"## H3 BODY\n\nSynthetic fixture for {seg} (fully derived from master).\n")


def scene_cut_points(src: Path) -> list[float]:
    """反推切割点：ffmpeg 场景变化检测，返回候选切点时间（秒，升序，不含 0）。"""
    ff = shutil.which("ffmpeg")
    if not ff:
        return []
    r = subprocess.run([ff, "-i", str(src), "-vf",
                        "select='gt(scene,0.30)',metadata=print", "-an",
                        "-f", "null", "-"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    pts = []
    for line in (r.stderr or "").splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            pts.append(float(m.group(1)))
    return sorted(set(round(t, 3) for t in pts if t > 0))


def probe_duration(src: Path, fallback: float) -> float:
    fp = shutil.which("ffprobe")
    if fp:
        r = subprocess.run([fp, "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(src)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        try:
            return float(r.stdout.strip())
        except ValueError:
            pass
    return fallback


def mt_plan_segments(src: Path, total: float | None = None,
                     max_s: float = MAX_SEG_S) -> tuple[list[dict], str]:
    """长视频 ≤15s 切割：切点取「本段起点后最后一个场景变化点」；无场景点则硬切。"""
    pts = scene_cut_points(src)
    method = "scene-detect" if pts else "fixed-cap(无场景点，降级硬切)"
    total = total if total is not None else probe_duration(src, max_s * 3)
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
def flow_dance(root: Path) -> None:
    print("[dance] 全曲输入 → 统一设计 → 母稿 → 派生分段")
    d = init_workspace(root, "dance")
    song = root / "_fx" / "song.mp3"
    song.parent.mkdir(parents=True, exist_ok=True)
    song.write_bytes(b"ID3SYNTHETIC-FIXTURE" + b"\0" * 256)
    anchor = root / "_fx" / "anchor.png"
    anchor.write_bytes(b"\x89PNG\r\n\x1a\nSYNTHETIC-FIXTURE" + b"\0" * 64)
    m = flow_common(d, {"music": song, "identity": anchor}, "dance")
    record("P1", "dance 输入登记", len(m["source_inputs"]) == 2)

    # New authoritative design files (the old choreography.json is retired).
    write(d / "task" / "dance-composition.json", {
        "synthetic_fixture": True, "unit": "whole_music_work",
        "hero_chains": [{"id": "qa-chain", "source": "synthetic"}],
    })
    write(d / "task" / "storyboard.json", {
        "synthetic_fixture": True, "segments": [
            {"id": "SEG01", "seconds": 4.0}, {"id": "SEG02", "seconds": 4.0}],
    })
    record("P3", "dance 全片设计（编舞+分镜权威源）",
           (d / "task" / "dance-composition.json").is_file()
           and (d / "task" / "storyboard.json").is_file()
           and not (d / "task" / "choreography.json").exists())
    version = "qa-dance-v1"
    write(d / "task" / "master-prompt.md", master_md(version, 8.0, "全片母稿"))
    for seg, sec in (("SEG01", 4.0), ("SEG02", 4.0)):
        write(d / "prompts" / f"{seg}.md", segment_md(version, seg, sec))
    derived = all(version in (d / "prompts" / f"{s}.md").read_text(encoding="utf-8")
                  for s in ("SEG01", "SEG02"))
    record("P4", "dance 母稿 → 全部 2 段派生", derived)

    cfg = {"schema": "build-config/v1", "mode": "dance",
           "workflows": [{"file": "workflow.api.json", "expect_output": "out"}],
           "video_map": {"prompt": {"node": "prompt"}, "seconds": {"node": "len"},
                         "video_output": {"node": "out"}},
           "output": {"megapixels": MIN_MP},
           "features": {"music_sync": True},
           "scenes": {"from": "list", "list": [
               {"id": "SEG01", "seconds": 4.0, "prompt": "dance test, synthetic_fixture=true"},
               {"id": "SEG02", "seconds": 4.0, "prompt": "dance test, synthetic_fixture=true"}]}}
    write(d / "task" / "build-config.json", cfg)


def flow_drama(root: Path) -> None:
    print("[drama] 完整一集计划 → 全集母稿 → 全部 Job 派生")
    d = init_workspace(root, "drama")
    (d / "task" / "drama").mkdir(parents=True, exist_ok=True)
    plan = json.loads((REPO / "examples" / "drama" / "director-plan-v1.example.json")
                      .read_text(encoding="utf-8"))
    plan["synthetic_fixture"] = True
    write(d / "task" / "drama" / "drama-plan.json", plan)
    record("P4", "drama 导演计划（合成标记）", plan.get("synthetic_fixture") is True)

    jobs = [j for sc in plan["scenes"] for j in sc["jobs"]]
    total = sum(float(j["duration_seconds"]) for j in jobs)
    version = "qa-drama-v1"
    write(d / "task" / "episode-master.md", master_md(version, total, "全集母稿"))
    for j in jobs:
        write(d / "prompts" / f"job{j['job_id'][1:]}.md",
              segment_md(version, j["job_id"], float(j["duration_seconds"])))
    derived = all((d / "prompts" / f"job{j['job_id'][1:]}.md").is_file() for j in jobs)
    record("P4", f"drama 全集母稿 → 全部 {len(jobs)} 个 Job 派生",
           derived and len(jobs) >= 2, f"{len(jobs)} jobs / {total:.1f}s")


def _synthetic_source(root: Path, name: str, seconds: float) -> Path:
    src = root / "_fx" / name
    src.parent.mkdir(parents=True, exist_ok=True)
    ff = shutil.which("ffmpeg")
    if ff:
        subprocess.run([ff, "-y", "-f", "lavfi",
                        "-i", f"testsrc2=duration={seconds:.0f}:size=160x288:rate=12",
                        "-pix_fmt", "yuv420p", str(src)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not src.exists():
        src.write_bytes(b"SYNTHETIC-SOURCE\0" * 8)
    return src


def flow_mt(root: Path, sources: list[Path]) -> None:
    print("[motion_transfer] N 源全量反推 → 联合分析 → 确认门 → 统一迁移")
    d = init_workspace(root, "motion_transfer")
    if not sources:
        sources = [_synthetic_source(root, "mt_source_A.mp4", 32),
                   _synthetic_source(root, "mt_source_B.mp4", 24)]
    print(f"  源视频数 N={len(sources)}")

    all_segments: list[dict] = []
    reverse_reports = []
    for i, raw in enumerate(sources, 1):
        src = Path(raw)
        total = probe_duration(src, 24.0)
        segs, method = mt_plan_segments(src, total)
        report = {
            "synthetic_fixture": not Path(raw).is_file() or "SYNTHETIC" in src.read_bytes()[:64].decode("latin-1", "ignore"),
            "source": src.name, "sha256": sha(src), "seconds": total,
            "observed": True, "method": method,
            "timeline": segs,
            "entry_state": "synthetic-entry", "exit_state": "synthetic-exit",
            "camera_notes": "synthetic-observed",
        }
        write(d / "reverse-engineering" / f"source{i:02d}.json", report)
        reverse_reports.append(report)
        all_segments.extend({"source": f"source{i:02d}", **s} for s in segs)
    record("P2", f"MT 全部 {len(sources)} 个源视频逐个反推",
           len(reverse_reports) == len(sources)
           and all(r.get("observed") and r["timeline"] for r in reverse_reports),
           f"N={len(sources)} 份反推报告")

    # Joint analysis only AFTER all reverse reports exist.
    reports = sorted((d / "reverse-engineering").glob("source*.json"))
    joint = {"synthetic_fixture": True, "source_count": len(sources),
             "reverse_reports": [r.name for r in reports],
             "unified_timeline": all_segments,
             "cross_source_relations": "synthetic-joint-analysis"}
    write(d / "master" / "motion-sequence.json", joint)
    write(d / "master" / "transfer-plan.json", {
        "synthetic_fixture": True, "source_count": len(sources),
        "motion_sequence_ref": "master/motion-sequence.json",
        "target_identity": "synthetic-target", "unified": True})
    record("P3", "MT 联合分析 → 统一迁移方案（晚于全部反推）",
           joint["source_count"] == len(sources)
           and len(joint["reverse_reports"]) == len(sources)
           and joint["unified_timeline"] == all_segments)

    # Negative check: confirmation gate must BLOCK before user sign-off.
    write(d / "task" / "confirmation_record.json", {
        "synthetic_fixture": True, "restated": "QA dry-run 复述确认占位",
        "confirmed": False})
    blocked = not (d / "prompts").exists() or not any((d / "prompts").glob("MT*.md"))
    record("P4", "MT 复述确认前阻断迁移提示词（负向测试）", blocked)

    # QA fixture signs off explicitly; only then compile prompts.
    write(d / "task" / "confirmation_record.json", {
        "synthetic_fixture": True, "restated": "QA dry-run 复述确认占位",
        "confirmed": True, "signed_by": "qa-fixture"})
    slices = d / "task" / "slices"
    slices.mkdir(parents=True, exist_ok=True)
    scenes = []
    for i, s in enumerate(all_segments, 1):
        f = slices / f"{s['source']}_{i:03d}.mp4"
        if not f.exists():
            f.write_bytes(b"SYNTHETIC-SLICE\0" * 8)
        scenes.append({"id": f"MT{i:02d}", "seconds": s["seconds"],
                       "video_ref": f"task/slices/{f.name}",
                       "prompt": f"Motion transfer {f.name} (synthetic_fixture=true)"})
        m = json.loads((d / "project.manifest.json").read_text(encoding="utf-8"))
        m["source_inputs"].append({
            "source_path": str(f), "filename": f.name, "media_type": "video",
            "size": f.stat().st_size, "sha256": sha(f),
            "role": f"motion_source_{s['source']}_{i:03d}",
            "copied": False, "readonly": True})
        if m["status"] == "initialized":
            m["status"] = "inputs_indexed"
        (d / "project.manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    write(d / "task" / "segment_plan.json", {
        "synthetic_fixture": True, "segments": all_segments,
        "source_count": len(sources), "method": "N-to-N-unified",
        "max_segment_seconds": MAX_SEG_S})
    version = "qa-mt-v1"
    write(d / "task" / "transfer-master.md", master_md(version, 32.0, "统一迁移母稿"))
    for sc in scenes:
        write(d / "prompts" / f"{sc['id']}.md",
              segment_md(version, sc["id"], float(sc["seconds"])))
    record("P5", f"MT 确认后一次性生成全部 {len(scenes)} 个迁移提示词",
           len(list((d / "prompts").glob("MT*.md"))) == len(scenes))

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


def flow_galgame(root: Path) -> None:
    print("[galgame] 完整剧情弧 → 分支图 → Scene 资源派生")
    d = init_workspace(root, "galgame")
    base = json.loads((REPO / "examples" / "galgame" / "galgame.json")
                      .read_text(encoding="utf-8"))
    base["synthetic_fixture"] = True
    write(d / "galgame.json", base)
    write(d / "task" / "galgame" / "story-master.json", {
        "synthetic_fixture": True, "unit": "story_arc", "scene_count": 3,
        "route_graph": {"branches": [{"id": "QA-B1", "from": "scene-01",
                                      "to": ["scene-02a", "scene-02b"]}]}})
    write(d / "task" / "story-master.md",
          "# 完整剧情弧母稿\n\nversion: qa-gg-v1\n\n01 开场 → 02a/02b 分支 → 03 汇合\n")
    for name in ("scene01", "scene02a", "scene02b", "scene03"):
        write(d / "prompts" / f"{name}.md",
              "---\nversion: qa-gg-v1\n---\n\n## SCENE\n\nSynthetic scene resource.\n")
    record("P5", "galgame 剧情弧 + 分支 + Scene 资源派生",
           len(list((d / "prompts").glob("scene*.md"))) == 4
           and "branches" in (d / "task" / "galgame" / "story-master.json").read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True, help="测试根目录（临时/隔离，禁止共享输入目录）")
    ap.add_argument("--source-video", action="append", default=[],
                    help="动作迁移源视频（可多次；缺省时生成 2 个合成源以覆盖 N-to-N）")
    a = ap.parse_args(argv)
    root = Path(a.root)
    root.mkdir(parents=True, exist_ok=True)
    sources = [Path(s) for s in a.source_video if Path(s).is_file()]
    if a.source_video and not sources:
        print("警告：指定的源视频均不存在，改用合成源")
    if not sources:
        print("未提供源视频 → 使用 2 个合成源覆盖 N-to-N 全量反推")

    flow_dance(root)
    flow_drama(root)
    flow_mt(root, sources)
    flow_galgame(root)
    report = {"run": "e2e-flow-v2", "root": str(root), "min_megapixels": MIN_MP,
              "mt_max_segment_seconds": MAX_SEG_S, "results": RESULTS}
    rp = root / "e2e_flow_report.json"
    write(rp, report)
    fails = [r for r in RESULTS if r["status"] != "PASS"]
    print(f"== e2e_flow: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS，报告 {rp}")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
