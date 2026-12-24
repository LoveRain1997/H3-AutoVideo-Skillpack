"""Storyboard Continuity (P0): one visual dependency graph for every preview still.

Every render goes through a mock backend: no engine is started and no image is opened or
judged. T-numbers refer to the continuity design's test list; T25 is the three-Scene /
27-still end-to-end regression (build -> prepare -> render-all -> pack -> approve -> validate).
"""
import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
REPO = TESTS_DIR.parent
for _p in (str(TESTS_DIR), str(REPO / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import image_engine_adapter as iea  # noqa: E402
import storyboard_continuity as sc  # noqa: E402
import storyboard_preview as sp  # noqa: E402
from test_action_previsualization import load_build_module, sha, write_png  # noqa: E402

AUTHORITY = "Reference authority (binding contract, compiler-applied)"
NEVER_UPSTREAM = "Camera: framing, camera position and screen-space composition follow the director's still "

__all__ = (
    "AUTHORITY", "FakeBackend", "NEVER_UPSTREAM", "REPO", "build_story",
    "director_scene", "iea", "issues_codes", "load_build_module", "load_json",
    "plan_item", "reference", "run_of", "sc", "sha", "shot", "sp", "state",
    "story_assets", "story_plan", "story_references", "visual_deps",
    "write_png", "write_project", "write_prompts",
)


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class FakeBackend:
    """Stands in for iea.render_preview: records each generation, writes real PNG files."""

    def __init__(self, candidates=(), fail=()):
        self.calls, self.slots, self.prompts = [], {}, {}
        self.candidates, self.fail = set(candidates), set(fail)

    def __call__(self, spec, *, prompt_file, out_dir, references, seed, aspect_ratio,
                 workflow_out=None, base=None, count=None):
        stem = Path(prompt_file).parent.name
        self.calls.append(stem)
        if stem in self.fail:
            raise RuntimeError("engine interrupted")
        self.slots[stem] = [r.get("slot") for r in references]
        self.prompts[stem] = Path(prompt_file).read_text(encoding="utf-8")
        n = 2 if stem in self.candidates or (count or 1) > 1 else 1
        for i in range(n):
            # A different colour per generation, so a re-render never reproduces the old hash.
            write_png(Path(out_dir) / (f"still.png" if n == 1 else f"c{i + 1}.png"), 256, 256,
                      (20 + len(self.calls), 40 + i, 60))


# ------------------------------------------------------------------ fixtures

def shot(sid, start, end, moments=None, continuity=None):
    row = {"shot_id": sid, "pov": "medium", "camera_design": {"mode": "locked"},
           "scene_start": start, "scene_end": end}
    if moments:
        row["action_previsualization"] = {
            "status": "required", "reason": "complex_weapon_combat", "moments": moments,
            "delivery": {"control": "storyboard_panels", "required_model_input": True}}
    if continuity:
        row["visual_continuity"] = continuity
    return row


def moments(start, deps=None):
    """Four action moments 0.4s apart; deps maps moment id -> depends_on list."""
    out = []
    for i in range(4):
        mid = f"A{i + 1:02d}"
        row = {"id": mid, "scene_time": round(start + 0.2 + i * 0.4, 3),
               "purpose": "preparation" if i % 2 == 0 else "weapon_contact"}
        if deps and mid in deps:
            row["depends_on"] = deps[mid]
        out.append(row)
    return out


def state(state_id, at, *, pose="standing", position="frame_left", appearance=(), sword="hand"):
    return {"state_id": state_id, "at": at,
            "characters": [{"character_id": "C1", "position": position, "pose": pose,
                            "orientation": "facing_right", "gaze": "forward", "motion": "still",
                            "appearance_state_asset_ids": list(appearance)}],
            "props": [{"asset_id": "sword", "holder": "C1" if sword == "hand" else None,
                       "location": sword, "state": "gripped" if sword == "hand" else "dropped"}]}


def director_scene(scene_id, job_id, shots, timeline, location):
    return {"scene_id": scene_id, "location_asset_id": location, "art_direction": "ink wash",
            "shots": shots,
            "jobs": [{"job_id": job_id, "shot_refs": [s["shot_id"] for s in shots],
                      "scene_time_range": [0, 9], "duration_seconds": 9, "h3_mode": "ref2va"}],
            "blocking": {"state_timeline": timeline},
            "scene_timeline": {"actor_events": []}}


def story_plan():
    """Three director Scenes, one Job each, nine stills per Job (1 + 4 + 4)."""
    scenes = [
        director_scene("SC01", "S01", [
            shot("SC01-SH01", 0, 3),
            shot("SC01-SH02", 3, 6, moments(3, {"A02": [{"moment_id": "A01", "inherit": ["pose", "equipment"]}]})),
            # Shot-level declaration on an action Shot: instant dimensions reach only its entry node.
            shot("SC01-SH03", 6, 9, moments(6), {"depends_on": [
                {"source": {"shot_id": "SC01-SH02", "moment": "action:A01"},
                 "inherit": ["pose", "blocking", "equipment", "damage"]}]}),
        ], [state("ST-01", 0), state("ST-02", 5, pose="kneeling", position="frame_center", appearance=("AST-INJURY",)),
            state("ST-03", 6.5, pose="kneeling", position="frame_center", appearance=("AST-INJURY",), sword="ground")],
            "cliff_court"),
        director_scene("SC02", "S02", [
            # Opening of the next Scene: another set, the injury carried by this Scene's own timeline.
            # A still from another Scene lends pose/camera only.
            shot("SC02-SH01", 0, 3, None, {"still_time": 0.5, "depends_on": [
                {"source": {"shot_id": "SC01-SH03", "moment": "action:A04"},
                 "inherit": ["pose", "camera", "blocking", "damage"]}]}),
            shot("SC02-SH02", 3, 6, moments(3, {"A02": [
                {"source": {"shot_id": "SC02-SH01"}, "inherit": ["environment", "camera"]}]})),
            shot("SC02-SH03", 6, 9, moments(6)),
        ], [state("ST-01", 0, pose="bandaging", position="frame_right", appearance=("AST-INJURY",))],
            "inner_hall"),
        director_scene("SC03", "S03", [
            # Flashback production dependency: the upstream still sits later in story time.
            shot("SC03-SH01", 0, 3, None, {"still_time": 1.0, "depends_on": [
                {"source": {"shot_id": "SC03-SH03", "moment": "action:A01"}, "inherit": ["environment"]}]}),
            shot("SC03-SH02", 3, 6, moments(3)),
            shot("SC03-SH03", 6, 9, moments(6)),
        ], [state("ST-01", 0, position="frame_right"), state("ST-02", 5, pose="walking", position="frame_center")],
            "cliff_path"),
    ]
    return {"scenes": scenes}


def build_story(root, plan, references, build=None):
    """Compile a director plan through templates/build.py and write a preview-ready project.

    Pass the same build module the test asserts against: each load_build_module() call creates its
    own module object, hence its own BuildError class.
    """
    (root / "task/drama").mkdir(parents=True, exist_ok=True)
    plan_path = root / "task/drama/drama-plan.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    (root / "prompts").mkdir(exist_ok=True)
    (root / "reference-resolution.json").write_text(
        json.dumps({"segments": {job: {"references": refs} for job, refs in references.items()}}),
        encoding="utf-8")
    (root / "task/reference-map.json").write_text("{}", encoding="utf-8")
    cfg = {"skillpack_root": str(REPO), "mode": "drama",
           "scenes": {"from": "director_plan", "file": "task/drama/drama-plan.json",
                      "prompt_file": "prompts/{id}.md"}}
    build = build or load_build_module()
    for job in references:
        count = sum(len(j["shot_refs"]) for s in plan["scenes"] for j in s["jobs"] if j["job_id"] == job)
        body = "\n".join(f"[Shot {n}] Hero beat {n}." for n in range(1, count + 1))
        (root / f"prompts/{job}.md").write_text("## H3 BODY\ndetailed_description:\n" + body + "\n", encoding="utf-8")
    scenes = build.assemble_scenes(cfg, root)
    for scene in scenes:
        scene["ref_files"] = [r["file"] for r in references[scene["id"]]]
    project = {"mode": "drama", "output": {"aspect_ratio": "9:16 (Portrait Widescreen)"},
               "reference_resolution": {"file": "reference-resolution.json"}, "scenes": scenes}
    write_project(root, project)
    return project, build


def write_project(root, project):
    (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")


def reference(file, role, **extra):
    return {"file": file, "role": role, **extra}


def story_references():
    return {
        "S01": [reference("assets/set1.png", "world_scene"),
                reference("assets/hero.png", "identity_costume", character_id="C1",
                          controls=["face", "costume"], forbid=["pose_takeover"])],
        "S02": [reference("assets/set2.png", "world_scene"),
                reference("assets/hero.png", "identity_costume", character_id="C1",
                          controls=["face", "costume"], forbid=["pose_takeover"]),
                reference("assets/injury.png", "appearance_state", asset_id="AST-INJURY", character_id="C1")],
        "S03": [reference("assets/set3.png", "world_scene"),
                reference("assets/hero.png", "identity_costume", character_id="C1",
                          controls=["face", "costume"], forbid=["pose_takeover"])],
    }


def story_assets(root):
    for name, rgb in (("set1", (10, 20, 30)), ("set2", (30, 10, 20)), ("set3", (20, 30, 10)),
                      ("hero", (30, 20, 10)), ("injury", (90, 30, 30))):
        write_png(root / f"assets/{name}.png", 64, 64, rgb)


def write_prompts(draft, keys):
    for key in keys:
        (draft / f"{key}.txt").write_text("Keep <image1> scene and <image2> hero.", encoding="utf-8")


def run_of(renders, key):
    return load_json(renders / key / "preview-run.json")


def plan_item(run, kind):
    return [i for i in run["input_plan"] if i["kind"] == kind]


def visual_deps(packet):
    return {d["source_key"]: d for d in packet.get("visual_dependencies") or []}


def issues_codes(issues):
    return sorted({i["code"] for i in issues})


# ------------------------------------------------------------------ pure module
