import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import drama_session as session
from drama_timeline import sync_error, timeline_errors

PLAN = ROOT / "examples/drama/drama-plan.example.json"
CONTRACT = PLAN.with_name("creative-contract.example.json")


@pytest.mark.parametrize("mode,start,end", [
    ("overlap", 2, 5), ("action_leads", 1, 4), ("line_leads", 3, 5),
    ("after_action", 0, 2),
])
def test_sync(mode, start, end):
    line = dict(sync_mode=mode, action_ref="a", start=2, end=4, sync_reason="pause")
    assert not sync_error(line, {"a": dict(start=start, end=end)})
    assert sync_error(line, {})


def test_freedom_and_conflicts():
    plan = session.load_json(PLAN)
    scene = plan["scenes"][0]
    tracks = scene["scene_timeline"]
    assert not timeline_errors(plan)
    scene["beats"] = [dict(beat_id=f"SC01-BEAT-{i:02}") for i in range(1, 9)]
    for i in range(8):
        tracks["actor_events"].append(dict(event_id=f"A{i}", character_id="CHAR-A",
                                           start=i, end=i+2, action="turn"))
    tracks["dialogue_events"][1].update(start=2, end=3)
    assert not timeline_errors(plan)
    tracks["dialogue_events"][0]["action_ref"] = "A7"
    assert "G7" in str(timeline_errors(plan))
    tracks["dialogue_events"].clear()
    tracks["reaction_events"].clear()
    assert not timeline_errors(plan)
    camera = tracks["camera_events"][0]
    camera.update(mode="moving", trigger_ref="ACT-01", path="pan then track",
                  start_position="desk", end_position="door", final_composition="two shot")
    assert not timeline_errors(plan)
    camera["trigger_ref"] = "missing"
    assert "G8" in str(timeline_errors(plan))


def test_request_boundary(tmp_path):
    adapter = tmp_path / "model.py"
    adapter.write_text("""
import json, sys
from pathlib import Path
req = json.loads(sys.stdin.buffer.read())
Path(__file__).with_name(req['role']+'.json').write_text(json.dumps(req))
if req['role'] == 'generate':
    print(json.dumps({'prompt': 'draft'}))
else:
    print(json.dumps({'items': [dict(dimension=d,status='PASS',evidence='S01')
          for d in req['context']['review_dimensions']]}))
""", encoding="utf8")
    output = tmp_path / "run"
    args = [sys.executable, str(ROOT / "tools/drama_session.py"), str(PLAN),
            "--contract", str(CONTRACT), "--job", "S01", "--out", str(output),
            "--generator", sys.executable, str(adapter), "--reviewer", sys.executable, str(adapter)]
    subprocess.run(args, check=True)
    writer = session.load_json(tmp_path / "generate.json")
    reviewer = session.load_json(tmp_path / "prompt_review.json")
    assert writer["call_id"] != reviewer["call_id"]
    assert reviewer["prompt"] == "draft"
    context = writer["context"]
    assert context == reviewer["context"]
    assert context["creative_contract"] == session.load_json(CONTRACT)
    assert context["acceptance"] and context["timeline"]["camera_events"]
    assert context["dialogue_lines"][0]["line_id"] == "LINE-001"
    assert "G7" in context["criteria"] and "G8" in context["criteria"]
    skill = "skills/h3-multimodal-prompt/SKILL.md"
    paths = session.specialist_details("drama", skill)
    assert skill.replace("SKILL.md", "references/drama.md") in paths
    assert skill.replace("SKILL.md", "references/dance.md") not in paths
    assert context["prompt_skill"] == "\n\n".join(
        (ROOT / path).read_text(encoding="utf8") for path in [skill, *paths])
    assert session.load_json(output / "final_film_review.json")["status"] == "NOT_RUN"
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        video = tmp_path / "clip.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=size=32x32:duration=1", str(video)], check=True)
        subprocess.run(args + ["--video", str(video)], check=True)
        film = session.load_json(tmp_path / "final_film_review.json")
        assert film["context"] == context and film["prompt"] == "draft"
        assert session.base64.b64decode(film["video_base64"]) == video.read_bytes()


@pytest.mark.parametrize("severity,decision", [("Critical", "blocked"), ("Major", "rework"),
                                               ("Minor", "approve"), ("Optional", "approve")])
def test_review_severity(severity, decision):
    rows = [dict(dimension=d, evidence="S01", status="NOT_APPLICABLE") for d in session.DIMENSIONS]
    rows[0].update(status="ISSUE", severity=severity, problem="detail", fix="revision")
    assert session.verdict(rows) == decision


def test_v1_migration_is_read_only():
    import migrate_legacy_plans as migration
    from tests.drama_support import sample_plan

    example = session.load_json(PLAN)
    old = sample_plan(episode_engine=example["episode_engine"])
    scene = old["scenes"][0]
    for key in ("form", "fulcrum", "point_of_view", "spine", "type_contract"):
        old["directorial_thesis"].pop(key)
    for position in scene["blocking"]["initial_positions"]:
        position.pop("screen_layer")
        position.pop("support")
    for shot, source in zip(scene["shots"], example["scenes"][0]["shots"]):
        shot["edit_relation"] = source["edit_relation"]
    for job, source in zip(scene["jobs"], example["scenes"][0]["jobs"]):
        job["continuity_mode"] = source["continuity_mode"]
    snapshot = session.digest(old)
    migrated, info = migration.migrate_plan(old, migration.Migration())
    assert session.digest(old) == snapshot
    assert info["source_version"] == "drama-director-plan/v1"
    assert migrated["schema_version"] == "drama-director-plan/v2"
    assert migrated["status"] == "needs_review"
    assert migrated["scenes"][0]["scene_timeline"]["dialogue_events"]


@pytest.mark.parametrize("count", [1, 24])
def test_long_take_or_fast_cuts(count):
    plan = session.load_json(PLAN)
    scene = plan["scenes"][0]
    scene["shots"] = [dict(scene["shots"][0], shot_id=f"SC01-SH{i:02}",
                           scene_start=i*24/count, scene_end=(i+1)*24/count)
                      for i in range(count)]
    for job in scene["jobs"]:
        start, end = job["scene_time_range"]
        job["shot_refs"] = [s["shot_id"] for s in scene["shots"]
                            if s["scene_start"] < end and s["scene_end"] > start]
        job["shot_id"] = job["shot_refs"][0]
    assert not timeline_errors(plan)


def test_delivery_rejects_broken_sync(tmp_path):
    plan = session.load_json(PLAN)
    plan["scenes"][0]["scene_timeline"]["dialogue_events"][0]["action_ref"] = "unknown"
    target = tmp_path / "plan.json"
    target.write_text(json.dumps(plan), encoding="utf8")
    status, errors = session.schema_check(target, "schemas/drama-plan-v2.schema.json")
    assert status == "INVALID" and "G7" in str(errors)
