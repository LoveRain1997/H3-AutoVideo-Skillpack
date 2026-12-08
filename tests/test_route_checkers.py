"""Route-aware whole-work-first / prompt-batch gate regressions.

Covers exactly the P1 findings: filename-based route confusion (motion_transfer
mistaken for dance), no drama JOB support, no galgame SCENE support and galgame
being subjected to video-duration rules.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(f"_rc_{name}", REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"_rc_{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


WWF = _load("check_whole_work_first")
BATCH = _load("check_prompt_batch")


def write(root: Path, rel: str, obj) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(obj, str):
        p.write_text(obj, encoding="utf-8")
    else:
        p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def master(version="v1", total=10.0) -> str:
    return (f"# Master\n\nversion: {version}\n\n00:00.00 start\n"
            f"00:{total / 2:05.2f} middle\n00:{total:05.2f} end\n")


def prompt(version, seg, seconds) -> str:
    return (f"---\nversion: {version}\nsegment: {seg}\nduration_audio: {seconds:.2f}\n---\n\n"
            "## H3 BODY\n\nfixture\n")


def declare(root: Path, route: str) -> None:
    write(root, "task/creative_context.json", {"route": route, "unit": "fixture"})


# -------------------------------------------------------- whole-work-first

def test_declared_motion_transfer_not_mistaken_for_dance(tmp_path):
    declare(tmp_path, "motion_transfer")
    write(tmp_path, "task/transfer-master.md", master())
    write(tmp_path, "prompts/SEG01.md", prompt("v1", "SEG01", 10.0))
    write(tmp_path, "project.json", {"scenes": [{"id": "SEG01", "seconds": 10.0}]})
    ok, msg = WWF.check(tmp_path)
    assert ok, msg
    assert "motion_transfer" in msg and "文件名兜底" not in msg


def test_undeclared_route_fails_instead_of_filename_guess(tmp_path):
    write(tmp_path, "task/transfer-master.md", master())
    write(tmp_path, "prompts/SEG01.md", prompt("v1", "SEG01", 10.0))
    ok, msg = WWF.check(tmp_path)
    assert not ok and "route 声明" in msg
    ok, errs = BATCH.check(tmp_path, tmp_path / "prompts")
    assert not ok and any("route 声明" in e for e in errs)


def test_galgame_story_arc_not_subjected_to_video_duration(tmp_path):
    declare(tmp_path, "galgame")
    write(tmp_path, "task/story-master.md", "# 剧情弧\n\nversion: v1\n\n01 → 02 → 03\n")
    write(tmp_path, "task/galgame/story-master.json", {
        "scene_count": 3, "route_graph": {"branches": [{"id": "B1", "to": ["s2a", "s2b"]}]}})
    write(tmp_path, "prompts/scene01.md", "fixture")
    ok, msg = WWF.check(tmp_path)
    assert ok, msg
    # no video total anywhere; the old checker would have failed on missing duration
    assert not (tmp_path / "project.json").exists()


def test_galgame_without_branches_blocked(tmp_path):
    declare(tmp_path, "galgame")
    write(tmp_path, "task/galgame/story-master.json", {"scene_count": 3,
                                                        "route_graph": {"branches": []}})
    write(tmp_path, "prompts/scene01.md", "fixture")
    ok, msg = WWF.check(tmp_path)
    assert not ok and "branches" in msg


# -------------------------------------------------------- prompt batch

def test_drama_job_batch_supported(tmp_path):
    declare(tmp_path, "drama")
    write(tmp_path, "task/drama/drama-plan.json", {"scenes": [{"jobs": [
        {"job_id": "S01", "duration_seconds": 4.0},
        {"job_id": "S02", "duration_seconds": 6.0}]}]})
    write(tmp_path, "task/episode-master.md", master(total=10.0))
    write(tmp_path, "prompts/job01.md", prompt("v1", "S01", 4.0))
    write(tmp_path, "prompts/job02.md", prompt("v1", "S02", 6.0))
    ok, errs = BATCH.check(tmp_path, tmp_path / "prompts")
    assert ok, errs


def test_drama_job_version_mix_blocked(tmp_path):
    declare(tmp_path, "drama")
    write(tmp_path, "task/drama/drama-plan.json", {"scenes": [{"jobs": [
        {"job_id": "S01", "duration_seconds": 10.0}]}]})
    write(tmp_path, "task/episode-master.md", master(total=10.0))
    write(tmp_path, "prompts/job01.md", prompt("OLD", "S01", 10.0))
    ok, errs = BATCH.check(tmp_path, tmp_path / "prompts")
    assert not ok and any("混版" in e for e in errs)


def test_galgame_scene_batch_supported(tmp_path):
    declare(tmp_path, "galgame")
    write(tmp_path, "task/galgame/story-master.json", {"scene_count": 2,
                                                        "route_graph": {"nodes": ["s1", "s2"]}})
    write(tmp_path, "task/story-master.md", "# 剧情弧\n\nversion: gg1\n\n01 → 02\n")
    write(tmp_path, "prompts/scene01.md", "---\nversion: gg1\n---\n\n## SCENE\n\nfixture\n")
    write(tmp_path, "prompts/scene02.md", "---\nversion: gg1\n---\n\n## SCENE\n\nfixture\n")
    ok, errs = BATCH.check(tmp_path, tmp_path / "prompts")
    assert ok, errs


def test_motion_transfer_seg_batch_supported(tmp_path):
    declare(tmp_path, "motion_transfer")
    write(tmp_path, "task/transfer-master.md", master(total=10.0))
    write(tmp_path, "project.json", {"scenes": [{"id": "SEG01", "seconds": 10.0}]})
    write(tmp_path, "prompts/SEG01.md", prompt("v1", "SEG01", 10.0))
    ok, errs = BATCH.check(tmp_path, tmp_path / "prompts")
    assert ok, errs
