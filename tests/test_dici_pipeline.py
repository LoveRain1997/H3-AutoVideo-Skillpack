"""Managed DICI discovery -> resolution -> review -> real builder -> receipt.

CPU integration using the packaged Tela templates and the existing fake host.
No GPU generation, visual claims, real model downloads, or real user approvals.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import capability_decision as cd
import capability_engine as ce
from tests.test_build_template import Task, EXAMPLE_PLAN, COATED, example
from tests.tela_support import CHECKPOINT, LORA, MEDIA_MP4, MEDIA_PNG, fake_cli_env, fake_tela_cli, runner_env


def make_fixture(tmp_path, mode):
    task = Task(tmp_path / "project")
    shutil.copy2(REPO / "runner/run_all.py", task.root / "run_all.py")
    name = mode.replace("_", "-")
    cfg = example(f"build-config.tela-{name}.example.json")
    cfg["variants"] = []
    if mode == "drama":
        plan = json.loads(EXAMPLE_PLAN.read_text(encoding="utf-8"))
        task.json("task/drama/drama-plan.json", plan)
        task.prompts([j["job_id"] for scene in plan["scenes"] for j in scene["jobs"]])
        task.write("reference/picture_1.jpg", "synthetic image")
    elif mode == "dance":
        cuts = [{"id": f"S0{n}", "seconds": 9.0 + n, "file": f"task/s0{n}.mp3",
                 "outfit": "coated"} for n in (1, 2)]
        task.json("task/cuts_manifest.json", cuts)
        task.write(COATED, "synthetic image")
        for n, cut in enumerate(cuts, 1):
            task.write(cut["file"], "ID3")
            task.write(f"segments/audio/s0{n}.mp3", "ID3")
            task.write(f"prompts/seg{n:02d}.md",
                       f"# S0{n}\n## H3 BODY\nintegrated_multimodal_description:\n"
                       "Night stage. <Picture 1> <Picture 2> <Picture 3>\n"
                       "<Audio 1> plays once as the complete soundtrack.\n")
        task.json("task/dance-composition.json", {
            "schema": "dance-composition/v1", "status": "draft",
            "segments": [{"id": "SEG01", "seconds": 1.0,
                          "motions": [{"id": "M01", "range": [0.0, 1.0], "role": "main",
                                       "custom": {"name": "qa", "reason": "synthetic QA fixture"}}]}]})
    else:
        task.write("reference_motion.mp4", "synthetic source")
        for name in ("char_left.png", "char_right.png", "motion_S01.mp4", "motion_S02.mp4"):
            task.write("reference/" + name, "synthetic media")
        for n in (1, 2):
            task.write(f"prompts/seg{n:02d}.md",
                       f"# S0{n}\n## H3 BODY\nintegrated_multimodal_description:\n"
                       "The dancers from <Picture 1> and <Picture 2> follow <Video 1>.\n")
    task.json("task/build-config.json", cfg)
    exe = fake_tela_cli(tmp_path / "bin")
    models = tmp_path / "models"
    for rel in ("diffusion_models/" + CHECKPOINT, "loras/" + LORA,
                "text_encoders/qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors",
                "vae/minimax_h3_video_vae_int8_convrot.safetensors",
                "vae/minimax_h3_audio_vae_fp32.safetensors"):
        p = models / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"synthetic weights")
    env = runner_env(**fake_cli_env(tmp_path / "calls.jsonl", MEDIA_MP4, MEDIA_PNG,
                                   FAKE_TELA_MODELS=str(models), TELA_BIN=str(exe)))
    return task, env


def review_fixture(task):
    """Create deliberately synthetic QA decisions, never a real authorization."""
    root = task.root
    caps = ["model.route_selection", "execution.video_generation", "video.h3.ref2va"]
    doc = {"schema": "capability-request/v1", "requests": [
        {"request_id": c, "capability_id": c, "necessity": "hard"} for c in caps]}
    task.json(cd.REQUEST, doc)
    catalog = ce.load_catalog()
    inventory = cd.discover(root, catalog)
    result = cd.resolve_project(root, doc, catalog, inventory)
    assert not result["summary"]["hard_blocked"], result
    decisions = {"schema": "capability-decisions/v1", "discovery_sha256": cd.digest(inventory), "jobs": {}}
    for jid, job in inventory["jobs"].items():
        axes = {a: {"choice": job["expected"].get(a, "use"),
                    "reason": f"synthetic QA fixture: exercise {a} binding"} for a in cd.AXES}
        for axis, ids in job["strategy_review"]["required_comparisons"].items():
            if ids:
                axes[axis]["comparisons"] = {cid: "synthetic QA: retain packaged active route, not a visual comparison"
                                             for cid in ids}
        decisions["jobs"][jid] = axes
    task.json(cd.DISCOVERY, inventory)
    task.json(cd.RESOLUTION, result)
    task.json(cd.DECISIONS, decisions)
    assert cd.verify(root) == []
    return inventory, decisions


@pytest.mark.slow
@pytest.mark.parametrize("mode", ["dance", "drama", "motion_transfer"])
def test_managed_tela_compile_and_receipt(tmp_path, mode):
    task, env = make_fixture(tmp_path, mode)
    inventory, decisions = review_fixture(task)
    jid = next(iter(inventory["jobs"]))
    # The real build must refuse an incomplete review, not merely the isolated validator.
    incomplete = json.loads(json.dumps(decisions))
    del incomplete["jobs"][jid]["sampling"]
    task.json(cd.DECISIONS, incomplete)
    rc, out = task.build(env_extra=env)
    assert rc != 0 and "E_CAPABILITY_AXIS_COVERAGE" in out, out
    assert not (task.root / "project.json").exists()
    task.json(cd.DECISIONS, decisions)
    rc, out = task.build("--dry-run", env_extra=env)
    assert rc == 0, out
    assert not (task.root / cd.RECEIPT).exists()
    rc, out = task.build(env_extra=env)
    assert rc == 0, out
    assert cd.verify_receipt(task.root) == []
    project = task.project()
    assert project["engine"] == "tela" and project["mode"] == mode
    assert {s["id"] for s in project["scenes"]} == set(inventory["jobs"])
    if mode == "motion_transfer":
        assert all(s.get("video_ref") for s in project["scenes"])
        assert all(s.get("video_workflow") == "workflow_guide.api.json" for s in project["scenes"])
    if mode == "dance":
        assert all(s.get("audio_file") for s in project["scenes"])
    task.write("run_all.py", "# obsolete runner")
    assert any("EXECUTION_COPY_STALE" in e for e in cd.verify_receipt(task.root))
