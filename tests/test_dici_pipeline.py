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
        cfg["scenes"]["prompt_file"] = "prompts/job{nn}.md"
        task.write("task/episode-master.md", "Synthetic office scene")
        task.write("task/reviews/fixture.md", "Synthetic schema test only")
        for n, job in enumerate((j for scene in plan["scenes"] for j in scene["jobs"]), 1):
            task.json(f"task/generation/contexts/{job['job_id']}.json",
                      {"job": job, "input_hashes": {"plan": cd.file_hash(task.root / "task/drama/drama-plan.json")}})
            prompt = REPO / f"tests/fixtures/dici-drama/job{n:02d}.md"
            task.write(f"prompts/job{n:02d}.md", prompt.read_text(encoding="utf8"))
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
                       "[Shot 1] Night stage. <Picture 1> <Picture 2> <Picture 3>\n"
                       "<Audio 1> plays once as the complete soundtrack.\n")
        examples = REPO / "dance-quality-system/examples"
        composition = cd.read(examples / "segment-01.composition.json")
        board = cd.read(examples / "segment-01.storyboard.json")
        board["composition"] = "dance-composition.json"
        shot = board["segments"][0]["shots"][0]
        board["segments"] = [{"id": f"SEG0{i}", "seconds": c["seconds"],
                              "single_take_reason": "continuous motion",
                              "shots": [{**shot, "id": f"SEG0{i}-SH01", "end": c["seconds"]}]}
                             for i, c in enumerate(cuts, 1)]
        task.json("task/dance-composition.json", composition)
        task.json("task/storyboard.json", board)
        task.json("task/music-analysis.json", {"cuts": cuts})
        task.json("task/segment-plan.json", {"segments": cuts})
        task.json("task/knowledge_trace.json", {"source": "segment-01.composition.json"})
        task.write("task/master-prompt.md", "Synthetic stage")
        task.json("task/art-direction.json", {
            "schema": "art-direction/v1", "unit": "stage", "core_emotion": "quiet delight",
            "remembered_image": "a slow turn", "development": "rising tempo",
            "high_points": [{"segment": "SEG01", "reason": "a slow turn"}],
            "breathing_points": [{"segment": "SEG02", "purpose": "rest before the turn"}],
            "camera_language": {"unifying_trait": "stable horizon", "intentional_change": "distance"},
            "boundary_intent": [{"from": "SEG01", "to": "SEG02", "audience_sees": "a slow turn",
                                 "continuity_kind": "full_body"}]})
        task.json("task/creative_decisions.json", {
            "schema_version": 1, "mode": mode, "boundaries": [], "reference_frames": [],
            "visual_effects": [], "lora": [], "workflow_capability": [],
            "summary": dict(use=0, not_use=0, unsupported=0, needs_user_confirmation=0)})
    else:
        task.write("reference_motion.mp4", "synthetic source")
        for name in ("char_left.png", "char_right.png", "motion_S01.mp4", "motion_S02.mp4"):
            task.write("reference/" + name, "synthetic media")
        for n in (1, 2):
            task.write(f"prompts/seg{n:02d}.md",
                       f"# S0{n}\n## H3 BODY\nintegrated_multimodal_description:\n"
                       "The dancers from <Picture 1> and <Picture 2> follow <Video 1>.\n")
        task.write("reverse-engineering/V01.md", "Synthetic turn")
        task.write("task/transfer-master.md", "Synthetic guide")
        task.json("task/reference-map.json", {"motion": "reference_motion.mp4"})
        engine = {"name": "tela", "video_slot": True}
        timeline, segments = [], []
        for i, start, end in [(1, 0, 14.5), (2, 14.5, 21.32)]:
            span = dict(source="V01", start=start, end=end, entry_state="standing", exit_state="standing")
            timeline.append(dict(span, id=f"MS0{i}", action="a slow turn", initiation="step", peak="spin", recovery="stop"))
            segments.append(dict(span, id=f"SEG0{i}", prompt_file=f"prompts/seg0{i}.md", sequence_ids=[f"MS0{i}"]))
        task.json("master/motion-sequence.json", {
            "schema_version": "motion-sequence/v1", "unit": "a slow turn", "mode": "single_source",
            "sources": [{"id": "V01", "file": "reference_motion.mp4",
                         "sha256": cd.file_hash(task.root / "reference_motion.mp4"), "duration_seconds": 21.32,
                         "fps": 24, "reverse_report": "reverse-engineering/V01.md", "status": "COMPLETE"}],
            "authority": dict(identity="reference image", motion="source video", audio="source audio"),
            "identity_map": {"never_swap": True, "performers": [dict(source_performer="A", subject="Subject 1")]},
            "timeline": timeline, "handoffs": [], "engine": dict(engine, note="synthetic")})
        task.json("master/transfer-plan.json", {
            "schema_version": "transfer-plan/v1", "unit": "a slow turn", "sequence": "master/motion-sequence.json",
            "engine": engine, "output": dict(aspect="16:9", fps=24), "segments": segments})
    from tests.test_prompt_audit_contract import VALID
    import reading_receipt
    from check_deliverables import prompt_set_digest
    task.write("task/prompt-audit.md", f"审计对象 SHA256: {prompt_set_digest(task.root)}\n" + VALID)
    task.json("task/creative_context.json", {"route": mode, "task_type": reading_receipt.detect_task_type(task.root, mode)})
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
    assert "E_READING_RECEIPT_MISSING" in out
    import reading_receipt
    reading_receipt.open_receipt(task.root, mode)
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


@pytest.mark.parametrize("mode", ["dance", "drama", "motion_transfer"])
def test_job_context_is_scoped_and_read_only(tmp_path, capsys, mode):
    import engine_lock
    task, _ = make_fixture(tmp_path, mode)
    project = {"mode": mode}
    engine_lock.attach_to_project(project, engine_lock.build_lock("tela"))
    task.json("project.json", project)
    inventory, _ = review_fixture(task)
    jid, job = next(iter(inventory["jobs"].items()))
    args = ["context", "--project", str(task.root), "--job", jid]
    capsys.readouterr()
    before = {p: p.stat().st_mtime_ns for p in task.root.rglob("*") if p.is_file()}
    assert ce.main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["job_id"] == jid and "jobs" not in result
    assert result["job"]["effective_parameters"] == job["effective_parameters"]
    assert result["job"]["strategy_review"]["required_comparisons"] == job["strategy_review"]["required_comparisons"]
    assert result["platform_snapshot"]["state"] == "unknown"
    assert len(result["resolution"]) == 3
    assert before == {p: p.stat().st_mtime_ns for p in task.root.rglob("*") if p.is_file()}
    report = {"schema": "capability-platform-report/v1", "engine": "tela",
              "discovery_sha256": cd.digest(inventory), "jobs": {jid: {"workflow": job["workflow"],
              "requirements": job["runtime_requirements"], "selected": {"state": "blocked"}}}}
    task.json("snapshot.json", report)
    args.extend(["--platform-report", str(task.root / "snapshot.json")])
    assert ce.main(args) == 0
    assert json.loads(capsys.readouterr().out)["platform_snapshot"]["state"] == "blocked"
    report["discovery_sha256"] = "stale"
    task.json("snapshot.json", report)
    assert ce.main(args) == 1
    assert "stale" in capsys.readouterr().out
