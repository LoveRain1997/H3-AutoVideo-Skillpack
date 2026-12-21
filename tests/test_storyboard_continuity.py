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

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import image_engine_adapter as iea  # noqa: E402
import storyboard_continuity as sc  # noqa: E402
import storyboard_preview as sp  # noqa: E402
from test_action_previsualization import load_build_module, sha, write_png  # noqa: E402

AUTHORITY = "Reference authority (binding contract, compiler-applied)"
NEVER_UPSTREAM = "Camera: framing, camera position and screen-space composition follow the director's still "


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
            "required": True, "reason": "complex_weapon_combat", "moments": moments,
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

class ContinuityModuleTests(unittest.TestCase):
    """T04, T05, T07-T11: nodes, edges, narrowing — no I/O."""

    @classmethod
    def setUpClass(cls):
        cls.build = load_build_module()

    def test_inherit_dimensions_and_node_keys_are_shared_contracts(self):
        # One six-dimension list serves the action DAG and cross-Shot dependencies alike.
        self.assertEqual(tuple(sc.INHERIT_DIMS), tuple(self.build.ACTION_MOMENT_INHERIT))
        for job, number, moment in (("S01", 2, None), ("S01", 2, "action:A01"), ("J7", 11, "action:impact_1")):
            self.assertEqual(sc.node_key(job, number, moment), sp._key(job, number, moment))
        self.assertEqual(sc.node_key("S01", 2), "S01-shot02")
        self.assertEqual(sc.node_key("S01", 2, "action:A01"), "S01-shot02-action-A01")
        self.assertEqual(sc.action_moment_id("action:A01"), "A01")
        self.assertIsNone(sc.action_moment_id("hero"))

    def test_adapter_capacity_has_one_source_and_identity_is_honest(self):
        import gen_image
        spec = iea.resolve_backend(requested="qwen")
        caps = iea.describe_reference_capabilities(spec)
        self.assertEqual(caps["reference_inputs"]["capacity"], gen_image.MAX_REFS)
        self.assertEqual(caps["execution"]["max_concurrency"], 1)
        identity = iea.implementation_identity(spec)
        self.assertEqual(identity["implementation_id"], spec["implementation_id"])
        self.assertEqual(identity["evidence_missing"], ["model_weights", "comfyui_version", "output_resolution"])
        for entry in identity["files"].values():
            self.assertEqual(entry["sha256"], sha(REPO / entry["path"]))     # real evidence, not a placeholder
            self.assertFalse(Path(entry["path"]).is_absolute())              # and no machine path

    @staticmethod
    def scenes():
        return [
            {"id": "S01", "shots": 2, "prompt": "detailed_description:\n[Shot 1] a\n[Shot 2] b\n", "visual_dependencies": [
                {"shot": 2, "depends_on": [{"source": {"job_id": "S03", "shot": 1}, "inherit": ["environment"]}]}]},
            {"id": "S02", "prompt": "detailed_description:\n[Shot 1] a\n", "visual_dependencies": [
                {"shot": 1, "depends_on": [{"source": {"job_id": "S01", "shot": 2}, "inherit": ["pose"]}]}]},
            {"id": "S03", "prompt": "detailed_description:\n[Shot 1] a\n"},
        ]

    def test_t04_t05_cross_shot_and_cross_job_dependencies_resolve_and_order(self):
        nodes = sc.collect_nodes(self.scenes())
        edges = sc.resolve_edges(self.scenes(), nodes=nodes)
        self.assertEqual([n["key"] for n in nodes], ["S01-shot01", "S01-shot02", "S02-shot01", "S03-shot01"])
        self.assertEqual([(e["source_key"], e["target_key"], e["inherit"], e["kind"], e["via"]) for e in edges],
                         [("S03-shot01", "S01-shot02", ["environment"], "visual", "shot"),
                          ("S01-shot02", "S02-shot01", ["pose"], "visual", "shot")])
        # T05: a cross-Job upstream is produced before its consumer even though it sits later editorially
        # (stable order: ready stills are taken in editorial order).
        self.assertEqual(sc.topological_order(nodes, edges), ["S01-shot01", "S03-shot01", "S01-shot02", "S02-shot01"])
        self.assertEqual(sc.downstream(["S01-shot02"], edges), {"S01-shot02", "S02-shot01"})
        self.assertEqual(sc.upstream(["S02-shot01"], edges), {"S02-shot01", "S01-shot02", "S03-shot01"})
        self.assertEqual(sc.compiled_errors(self.scenes()), [])

    def test_t07_t08_unknown_node_and_cycle_are_blocked(self):
        unknown = self.scenes()
        unknown[0]["visual_dependencies"][0]["depends_on"][0]["source"]["shot"] = 9
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(unknown)
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_UNKNOWN")
        self.assertEqual(caught.exception.args[0], "E_VISUAL_DEPENDENCY_UNKNOWN: " + caught.exception.message)
        # A non-action moment names no picture; it must not fall back to the Shot-level still.
        hero = self.scenes()
        hero[1]["visual_dependencies"][0]["depends_on"][0]["source"]["moment"] = "exit"
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(hero)
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_SCOPE")
        self.assertIn("action:<id>", caught.exception.message)
        cycle = self.scenes()
        cycle[2]["visual_dependencies"] = [{"shot": 1, "depends_on": [
            {"source": {"job_id": "S01", "shot": 2}, "inherit": ["blocking"]}]}]
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.topological_order(sc.collect_nodes(cycle), sc.resolve_edges(cycle))
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_CYCLE")
        self.assertEqual(caught.exception.message, "视觉依赖成环：S01-shot02 -> S03-shot01 -> S01-shot02")
        errors = sc.compiled_errors(cycle)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("E_VISUAL_DEPENDENCY_CYCLE: 视觉依赖成环"))

    def test_t09_t10_future_action_moment_blocked_but_flashback_allowed(self):
        future = [{"id": "S01", "prompt": "detailed_description:\n[Shot 1] a\n", "action_previsualization": {"moments": [
            {"id": "A01", "shot": 1, "scene_time": 1.0, "depends_on": [{"moment_id": "A02", "inherit": ["pose"]}]},
            {"id": "A02", "shot": 1, "scene_time": 2.0}]}}]
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(future)
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_SCOPE")
        self.assertIn("未来时刻", caught.exception.message)
        # A cross-Shot edge is a production dependency: story time may run either way.
        same_time = copy.deepcopy(future)
        same_time[0]["action_previsualization"]["moments"][0]["scene_time"] = 2.0
        self.assertEqual(len(sc.resolve_edges(same_time)), 1)

    def test_cross_shot_declaration_needs_a_dimension_and_rejects_self(self):
        scenes = self.scenes()
        scenes[0]["visual_dependencies"][0]["depends_on"][0]["inherit"] = []
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(scenes)
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_SCOPE")
        self.assertIn("至少写一个继承维度", caught.exception.message)
        scenes = self.scenes()
        scenes[0]["visual_dependencies"][0]["depends_on"][0]["source"] = {"job_id": "S01", "shot": 2}
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(scenes)
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_SCOPE")
        self.assertIn("依赖自己", caught.exception.message)
        scenes = self.scenes()
        scenes[0]["visual_dependencies"][0]["depends_on"][0]["inherit"] = ["identity"]
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(scenes)
        self.assertIn("identity", caught.exception.message)

    def test_t11_only_declared_dimensions_are_inherited_and_events_win(self):
        common = dict(node_kind="shot", node_is_entry=True, same_scene=True)
        # T11: a new camera that inherits only blocking never borrows the upstream framing.
        effective, dropped, _ = sc.filter_inherit(["blocking"], **common)
        self.assertEqual((effective, dropped), (["blocking"], []))
        # Shot-level instant dimensions reach only the entry node of an action Shot ...
        effective, dropped, _ = sc.filter_inherit(["pose", "blocking", "camera", "damage"], node_kind="action",
                                                   node_is_entry=False, same_scene=True, via="shot")
        self.assertEqual(effective, ["damage"])
        self.assertEqual([(d["dim"], d["reason"]) for d in dropped],
                         [("pose", "shot_level_instant"), ("blocking", "shot_level_instant"),
                          ("camera", "shot_level_instant")])
        # ... while the same Shot's entry node and a moment-level declaration keep them.
        self.assertEqual(sc.filter_inherit(["pose"], node_kind="action", node_is_entry=True,
                                           same_scene=True, via="shot")[0], ["pose"])
        self.assertEqual(sc.filter_inherit(["pose"], node_kind="action", node_is_entry=False,
                                           same_scene=True, via="moment")[0], ["pose"])
        # A still from another Scene lends pose/camera only.
        effective, dropped, _ = sc.filter_inherit(["pose", "camera", "blocking", "damage", "equipment"],
                                                  node_kind="shot", node_is_entry=True, same_scene=False)
        self.assertEqual(effective, ["pose", "camera"])
        self.assertEqual([d["reason"] for d in dropped], ["cross_scene"] * 3)
        # An upstream still never reverts a prop / injury the timeline changed in between.
        before = {"props": [{"asset_id": "sword", "holder": "C1", "location": "hand", "state": "gripped"}],
                  "characters": [{"character_id": "C1", "appearance_state_asset_ids": []}]}
        after = {"props": [{"asset_id": "sword", "holder": None, "location": "ground", "state": "dropped"}],
                 "characters": [{"character_id": "C1", "appearance_state_asset_ids": ["AST-INJURY"]}]}
        effective, dropped, checked = sc.filter_inherit(
            ["equipment", "damage", "environment", "pose"], node_kind="shot", node_is_entry=True,
            same_scene=True, node_state=after, source_state=before)
        self.assertEqual((effective, checked), (["environment", "pose"], True))
        self.assertEqual([(d["dim"], d["reason"]) for d in dropped],
                         [("equipment", "state_changed"), ("damage", "state_changed")])
        # Without a comparable timeline nothing is dropped silently; it is reported as unchecked.
        self.assertEqual(sc.filter_inherit(["equipment"], node_kind="shot", node_is_entry=True,
                                           same_scene=True)[2], False)

    def test_render_fingerprint_covers_every_execution_fact(self):
        base = {"prompt": "a", "inputs": [{"index": 1, "sha256": "x"}], "seed": 336, "aspect_ratio": "9:16",
                "count": None, "engine": {"files": {"cli": "1"}}}
        first = sc.render_fingerprint(base)
        self.assertTrue(first.startswith("sha256:"))
        self.assertEqual(first, sc.render_fingerprint(dict(reversed(list(base.items())))))   # key order is irrelevant
        for change in ({"seed": 337}, {"aspect_ratio": "1:1"}, {"count": 2},
                       {"inputs": [{"index": 1, "sha256": "y"}]}, {"prompt": "b"},
                       {"engine": {"files": {"cli": "2"}}}):
            self.assertNotEqual(first, sc.render_fingerprint({**base, **change}), change)
        with mock.patch.object(sc, "COMPILER_VERSION", "storyboard-continuity/2"):
            self.assertNotEqual(first, sc.render_fingerprint(base))


# ------------------------------------------------------------------ build

class BuildCompileTests(unittest.TestCase):
    """Director addressing -> Job node identity, and whole-graph validation at build end."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        story_assets(self.root)
        self.build = load_build_module()

    def tearDown(self):
        self.temp.cleanup()

    def compile(self, plan, references=None):
        return build_story(self.root, plan, references or story_references(), build=self.build)

    def test_t25_compile_resolves_director_addressing_into_job_nodes(self):
        project, _ = self.compile(story_plan())
        by_id = {s["id"]: s for s in project["scenes"]}
        self.assertEqual(len(sp.expected_items(project)), 27)
        self.assertEqual([len([r for r in sp.expected_items(project) if r["job"] == j]) for j in ("S01", "S02", "S03")],
                         [9, 9, 9])
        s01 = by_id["S01"]["visual_dependencies"]
        self.assertEqual(s01, [{"shot": 3, "depends_on": [{
            "source": {"job_id": "S01", "shot": 2, "moment": "action:A01", "source_shot_id": "SC01-SH02",
                       "source_scene_id": "SC01"}, "inherit": ["pose", "blocking", "equipment", "damage"]}]}])
        s02 = by_id["S02"]["visual_dependencies"]
        self.assertEqual(s02[0]["shot"], 1)
        self.assertEqual(s02[0]["still_time"], 0.5)
        self.assertEqual(s02[0]["depends_on"][0]["source"],
                         {"job_id": "S01", "shot": 3, "moment": "action:A04", "source_shot_id": "SC01-SH03",
                          "source_scene_id": "SC01"})
        # A moment-level cross-Shot source is stored apart from the same-Shot action DAG.
        s02_moments = {m["id"]: m for m in by_id["S02"]["action_previsualization"]["moments"] if m["shot"] == 2}
        self.assertNotIn("depends_on", s02_moments["A02"])
        self.assertEqual(s02_moments["A02"]["visual_depends_on"][0]["source"],
                         {"job_id": "S02", "shot": 1, "moment": None, "source_shot_id": "SC02-SH01",
                          "source_scene_id": "SC02"})
        # The legacy action DAG keeps its storage shape.
        a02 = next(m for m in by_id["S01"]["action_previsualization"]["moments"] if m["shot"] == 2 and m["id"] == "A02")
        self.assertEqual(a02["depends_on"], [{"moment_id": "A01", "inherit": ["pose", "equipment"]}])
        self.assertNotIn("visual_depends_on", a02)
        # project.json carries only build output: the director's visual_continuity itself is not copied.
        self.assertNotIn("visual_continuity", json.dumps(project))

    def test_build_rejects_bad_addressing_and_state_declarations(self):
        plan = story_plan()
        shots = plan["scenes"][0]["shots"]
        shots[2]["visual_continuity"]["depends_on"][0]["source"] = {"shot_id": "SC01-SH03", "moment": "action:A01"}
        with self.assertRaisesRegex(self.build.BuildError, "依赖自己所在的 Shot"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][0]["shots"][2]["visual_continuity"]["depends_on"][0]["source"] = {"shot_id": "NOPE"}
        with self.assertRaisesRegex(self.build.BuildError, "不在导演计划里"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][0]["shots"][2]["visual_continuity"]["depends_on"][0]["source"] = {
            "shot_id": "SC01-SH01", "moment": "exit"}
        with self.assertRaisesRegex(self.build.BuildError, "无图可指"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][0]["shots"][2]["visual_continuity"]["depends_on"][0]["source"] = {"shot_id": "SC01-SH02"}
        with self.assertRaisesRegex(self.build.BuildError, "action:<id>"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][0]["shots"][2]["visual_continuity"]["depends_on"][0]["inherit"] = []
        with self.assertRaisesRegex(self.build.BuildError, "至少写一个继承维度"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][1]["shots"][0]["visual_continuity"]["still_time"] = 4.0
        with self.assertRaisesRegex(self.build.BuildError, "不在本 Shot 的 Scene 时间区间"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][0]["shots"][0]["visual_continuity"] = {"state_ref": "ST-99"}
        with self.assertRaisesRegex(self.build.BuildError, "不在本 Scene 的 blocking.state_timeline"):
            self.compile(plan)

    def test_duplicate_shot_ids_need_scene_id(self):
        plan = story_plan()
        # Two director Scenes use the same shot_id: addressing must say which one is meant.
        plan["scenes"][2]["shots"][0]["shot_id"] = plan["scenes"][0]["shots"][0]["shot_id"]
        plan["scenes"][2]["jobs"][0]["shot_refs"][0] = plan["scenes"][0]["shots"][0]["shot_id"]
        plan["scenes"][1]["shots"][0]["visual_continuity"]["depends_on"] = [
            {"source": {"shot_id": "SC01-SH01"}, "inherit": ["environment"]}]
        with self.assertRaisesRegex(self.build.BuildError, "重名"):
            self.compile(plan)
        plan["scenes"][1]["shots"][0]["visual_continuity"]["depends_on"][0]["source"] = {
            "scene_id": "SC03", "shot_id": "SC01-SH01"}
        project, _ = self.compile(plan)
        self.assertEqual(project["scenes"][1]["visual_dependencies"][0]["depends_on"][0]["source"]["job_id"], "S03")

    def test_build_end_validates_the_whole_graph(self):
        # A Shot that is not carried by any Job is unknown: caught while the declaration is compiled.
        plan = story_plan()
        plan["scenes"][2]["shots"][0]["visual_continuity"]["depends_on"][0]["source"] = {
            "shot_id": "SC01-SH01", "scene_id": "SC09"}
        with self.assertRaisesRegex(self.build.BuildError, "不在 Scene 'SC09' 里"):
            self.compile(plan)
        # A dependency across Jobs that closes a loop is caught at build end, after every Shot compiled.
        plan = story_plan()
        plan["scenes"][0]["shots"][0]["visual_continuity"] = {"depends_on": [
            {"source": {"shot_id": "SC02-SH02", "moment": "action:A01"}, "inherit": ["environment"]}]}
        project, _ = self.compile(plan)               # S01 -> S02 alone is a production dependency, not a loop
        self.assertEqual(len(sp.expected_items(project)), 27)
        plan["scenes"][1]["shots"][1]["action_previsualization"]["moments"][0]["depends_on"] = [
            {"source": {"shot_id": "SC01-SH01"}, "inherit": ["environment"]}]
        with self.assertRaises(self.build.BuildError) as caught:
            self.compile(plan)
        self.assertIn("视觉依赖：E_VISUAL_DEPENDENCY_CYCLE", str(caught.exception))
        self.assertIn("S01-shot01 -> S02-shot02-action-A01 -> S01-shot01", str(caught.exception))


# ------------------------------------------------------------------ pipeline

@mock.patch.object(sp, "_confirm_review", new=lambda *args: True)
class PipelineTests(unittest.TestCase):
    """T12-T24 on small compiled projects; every generation is the mock backend."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.backend = FakeBackend()
        self.draft = self.root / "previews/storyboard/draft01"
        self.renders = self.root / "previews/storyboard/render01"

    def tearDown(self):
        self.temp.cleanup()

    def chain(self):
        """S01 -> S02 -> S03 (cross-Shot chain) plus an unrelated S04; each Job one Shot."""
        write_png(self.root / "assets/set.png", 64, 64, (10, 20, 30))
        write_png(self.root / "assets/hero.png", 64, 64, (30, 20, 10))
        write_png(self.root / "assets/other.png", 64, 64, (5, 5, 5))
        (self.root / "reference-resolution.json").write_text(json.dumps({"segments": {
            "S01": {"references": [reference("assets/set.png", "world_scene"), reference("assets/hero.png", "identity_costume")]},
            "S02": {"references": [reference("assets/set.png", "world_scene"), reference("assets/hero.png", "identity_costume")]},
            "S03": {"references": [reference("assets/set.png", "world_scene"), reference("assets/hero.png", "identity_costume")]},
            "S04": {"references": [reference("assets/set.png", "world_scene"), reference("assets/other.png", "identity_costume")]},
        }}), encoding="utf-8")
        (self.root / "task").mkdir(parents=True, exist_ok=True)
        (self.root / "task/reference-map.json").write_text("{}", encoding="utf-8")
        project = {"mode": "drama", "output": {"aspect_ratio": "9:16 (Portrait Widescreen)"},
                   "reference_resolution": {"file": "reference-resolution.json"}, "scenes": [
            {"id": "S01", "prompt": "detailed_description:\n[Shot 1] Hero waits.\n"},
            {"id": "S02", "prompt": "detailed_description:\n[Shot 1] Hero turns.\n", "visual_dependencies": [
                {"shot": 1, "depends_on": [{"source": {"job_id": "S01", "shot": 1}, "inherit": ["pose"]}]}]},
            {"id": "S03", "prompt": "detailed_description:\n[Shot 1] Hero leaves.\n", "visual_dependencies": [
                {"shot": 1, "depends_on": [{"source": {"job_id": "S02", "shot": 1}, "inherit": ["blocking"]}]}]},
            {"id": "S04", "prompt": "detailed_description:\n[Shot 1] Rain falls.\n"}]}
        write_project(self.root, project)
        return project

    def prepare(self, project, moment="hero", text="Keep <image1> scene and <image2> hero."):
        rows = sp.prepare(self.root, project, self.draft, None, "all", moment)
        write_prompts(self.draft, [name[:-5] for name, _ in rows])
        for name, _ in rows:
            if text:
                (self.draft / name.replace(".json", ".txt")).write_text(text, encoding="utf-8")
        return rows

    def test_t01_t02_projects_without_cross_shot_dependencies_are_unchanged(self):
        project = self.chain()
        for scene in project["scenes"]:
            scene.pop("visual_dependencies", None)
        write_project(self.root, project)
        rows = self.prepare(project)
        self.assertEqual([name for name, _ in rows], ["S01-shot01.json", "S02-shot01.json", "S03-shot01.json",
                                                     "S04-shot01.json"])
        for _, packet in rows:
            # Exactly the packet keys a draft had before the continuity contract.
            self.assertEqual(sorted(packet), sorted([
                "purpose", "job", "shot", "moment", "action_moment", "action_dependencies", "director_plan",
                "director_still_context", "content_fingerprint", "prompt_sha256", "reference_map_sha256",
                "reference_resolution_sha256", "ratio", "references", "native_frames", "subject_definitions",
                "retention_analysis", "shot_source", "instruction"]))
        self.assertFalse(any(p.name.endswith(".context.json") for p in self.draft.iterdir()))
        # A declaration on another Shot never changes this Shot's content fingerprint.
        fingerprint = {packet["job"]: packet["content_fingerprint"] for _, packet in rows}
        project["scenes"][1]["visual_dependencies"] = [
            {"shot": 1, "depends_on": [{"source": {"job_id": "S01", "shot": 1}, "inherit": ["pose"]}]}]
        write_project(self.root, project)
        same = sp.content_fingerprint(self.root, project, project["scenes"][0], 1, "hero")
        self.assertEqual(same, fingerprint["S01"])
        self.assertNotEqual(sp.content_fingerprint(self.root, project, project["scenes"][1], 1, "hero"),
                            fingerprint["S02"])
        # ... and the declaration itself is part of the fingerprint of the Shot that declares it.
        changed = copy.deepcopy(project)
        changed["scenes"][1]["visual_dependencies"][0]["depends_on"][0]["inherit"] = ["blocking"]
        self.assertNotEqual(sp.content_fingerprint(self.root, changed, changed["scenes"][1], 1, "hero"),
                            sp.content_fingerprint(self.root, project, project["scenes"][1], 1, "hero"))

    def test_packet_lists_only_the_inputs_this_still_really_gets(self):
        project = self.chain()
        rows = self.prepare(project)
        packets = {name: packet for name, packet in rows}
        self.assertNotIn("visual_dependencies", packets["S01-shot01.json"])
        self.assertNotIn("visual_dependencies", packets["S04-shot01.json"])
        dep = packets["S02-shot01.json"]["visual_dependencies"][0]
        self.assertEqual(dep["source"], {"job_id": "S01", "shot": 1, "moment": None})
        self.assertEqual(dep["source_key"], "S01-shot01")
        self.assertEqual((dep["inherit"], dep["inherit_declared"], dep["passed"], dep["input_index"]),
                         (["pose"], ["pose"], True, 3))
        self.assertEqual(dep["input_role"], "dep_S01-shot01")
        self.assertIn("<image3> = S01-shot01 (inherit only: pose)", packets["S02-shot01.json"]["instruction"])
        context = load_json(self.draft / "S02-shot01.context.json")
        self.assertEqual(context["purpose"], "still_context")
        self.assertEqual(context["visual_dependencies"][0]["inherit"], ["pose"])
        self.assertIsNone(context["current_state"])        # no drama plan here: no world-state block is invented
        # A packet is authoring context only; the sidecar is not a packet and never a model input.
        self.assertEqual([p.name for p in self.draft.iterdir() if p.name.endswith(".context.json")],
                         ["S02-shot01.context.json", "S03-shot01.context.json"])

    def test_t13_reselect_re_evaluates_only_the_nodes_that_use_the_still(self):
        project = self.chain()
        self.prepare(project)
        self.backend.candidates = {"S01-shot01"}
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            images, report = sp.run_all(self.root, project, self.draft, self.renders,
                                        selections={"S01-shot01": 1})
            self.assertEqual(len(images), 4)
            self.assertEqual(report["rerender"], [{"key": k, "reason": "no cached render"} for k in
                                                  ("S01-shot01", "S02-shot01", "S03-shot01", "S04-shot01")])
            calls = list(self.backend.calls)
            _, report = sp.run_all(self.root, project, self.draft, self.renders, resume=True, dry_run=True,
                                   selections={"S01-shot01": 2})
            self.assertEqual(report["dry_run"], True)
            self.assertEqual([r["key"] for r in report["reselect"]], ["S01-shot01"])
            self.assertEqual(sorted(r["key"] for r in report["pending"]), ["S02-shot01", "S03-shot01"])
            self.assertEqual([r["key"] for r in report["reuse"]], ["S04-shot01"])
            self.assertEqual(self.backend.calls, calls)                    # a dry run generates nothing
            self.assertEqual(run_of(self.renders, "S01-shot01")["selected_candidate"]["index"], 1)   # and rewrites nothing
            _, report = sp.run_all(self.root, project, self.draft, self.renders, resume=True,
                                   selections={"S01-shot01": 2})
        # S01 was only re-selected; its consumers re-render in dependency order; S04 is untouched.
        self.assertEqual(self.backend.calls, calls + ["S02-shot01", "S03-shot01"])
        self.assertEqual([r["key"] for r in report["reselect"]], ["S01-shot01"])
        self.assertEqual([r["key"] for r in report["rerender"]], ["S02-shot01", "S03-shot01"])
        self.assertTrue(all("changed (dependency)" in r["reason"] for r in report["rerender"]))
        self.assertEqual([r["key"] for r in report["reuse"]], ["S04-shot01"])
        self.assertEqual(report["review"], ["S01-shot01", "S02-shot01", "S03-shot01"])
        self.assertTrue(report["repack_required"])
        self.assertEqual(run_of(self.renders, "S01-shot01")["selected_candidate"], {
            "file": "c2.png", "sha256": sha(self.renders / "S01-shot01/c2.png"), "index": 2, "candidates": 2,
            "policy": "explicit_index"})
        self.assertEqual(run_of(self.renders, "S02-shot01")["dependency_inputs"][0]["sha256"],
                         sha(self.renders / "S01-shot01/c2.png"))
        self.assertTrue((self.renders / "_superseded/S02-shot01-1").is_dir())
        self.assertEqual(load_json(self.renders / "render-report.json")["rerender"], report["rerender"])
        self.assertEqual(list((self.renders / ".staging").iterdir()), [])   # no staging leftovers

    def test_two_workers_respect_visual_dependency_chain(self):
        project = self.chain()
        self.prepare(project)
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            images, report = sp.run_all(self.root, project, self.draft, self.renders, workers=2)
        self.assertEqual(len(images), 4)
        self.assertEqual(len(report["rerender"]), 4)
        calls = self.backend.calls
        self.assertLess(calls.index("S01-shot01"), calls.index("S02-shot01"))
        self.assertLess(calls.index("S02-shot01"), calls.index("S03-shot01"))

    def test_t14_prompt_change_rerenders_that_still_and_its_dependents_only(self):
        project = self.chain()
        self.prepare(project)
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            sp.run_all(self.root, project, self.draft, self.renders)
            first = list(self.backend.calls)
            (self.draft / "S02-shot01.txt").write_text("Keep <image1> scene; hero turns to <image3>.", encoding="utf-8")
            _, report = sp.run_all(self.root, project, self.draft, self.renders, resume=True)
        self.assertEqual(self.backend.calls, first + ["S02-shot01", "S03-shot01"])
        self.assertEqual([(r["key"], r["reason"]) for r in report["rerender"]], [
            ("S02-shot01", "still prompt changed"), ("S03-shot01", "input <image3> changed (dependency)")])
        self.assertEqual(sorted(r["key"] for r in report["reuse"]), ["S01-shot01", "S04-shot01"])
        self.assertTrue((self.renders / "_superseded/S02-shot01-1/image-prompt.txt").is_file())
        self.assertIn("hero turns to <image3>", self.backend.prompts["S02-shot01"])
        # The old version stays readable where it was moved, not where downstream nodes look.
        self.assertNotIn("hero turns to <image3>", (self.renders / "_superseded/S02-shot01-1/image-prompt.txt")
                         .read_text(encoding="utf-8"))

    def test_t15_permanent_asset_change_invalidates_only_the_stills_that_use_it(self):
        project = self.chain()
        self.prepare(project)
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            sp.run_all(self.root, project, self.draft, self.renders)
            first = len(self.backend.calls)
            write_png(self.root / "assets/hero.png", 64, 64, (200, 0, 0))
            # The draft binds reference hashes: it must be prepared again before anything is reused.
            with self.assertRaisesRegex(ValueError, "preview source is stale"):
                sp.run_all(self.root, project, self.draft, self.renders, resume=True)
            self.assertEqual(len(self.backend.calls), first)
            self.draft = self.root / "previews/storyboard/draft02"
            self.prepare(project)
            _, report = sp.run_all(self.root, project, self.draft, self.renders, resume=True)
        self.assertEqual(sorted(self.backend.calls[first:]), ["S01-shot01", "S02-shot01", "S03-shot01"])
        self.assertEqual([r["key"] for r in report["reuse"]], ["S04-shot01"])
        self.assertTrue(all(r["reason"] == "director content or packet changed" for r in report["rerender"]))

    def test_t16_engine_implementation_change_invalidates_every_cached_render(self):
        project = self.chain()
        self.prepare(project)
        real = sp.iea.implementation_identity

        def bumped(spec):
            identity = real(spec)
            identity["files"]["adapter_cli"]["sha256"] = "0" * 64
            return identity

        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            sp.run_all(self.root, project, self.draft, self.renders)
            first = len(self.backend.calls)
            with mock.patch.object(sp.iea, "implementation_identity", side_effect=bumped):
                _, report = sp.run_all(self.root, project, self.draft, self.renders, resume=True)
        self.assertEqual(len(self.backend.calls), 2 * first)
        self.assertEqual([r["key"] for r in report["rerender"]], ["S01-shot01", "S02-shot01", "S03-shot01", "S04-shot01"])
        # The first still sees the engine change; its consumers then see their changed input.
        self.assertEqual([r["reason"] for r in report["rerender"]][:1] + [r["reason"] for r in report["rerender"]][3:],
                         ["image engine implementation or template changed"] * 2)
        self.assertTrue(all("changed (dependency)" in r["reason"] for r in report["rerender"][1:3]))

    def test_t17_runtime_standin_change_invalidates_the_still_that_uses_it(self):
        write_png(self.root / "assets/set.png", 64, 64, (10, 20, 30))
        (self.root / "reference-resolution.json").write_text(json.dumps({"segments": {
            "S01": {"references": [reference("assets/set.png", "world_scene")]},
            "S02": {"references": [reference("assets/set.png", "world_scene"),
                                   {"file": "runtime_refs/S02_S01_1.png", "role": "runtime_frame", "asset_id": "runtime_S01_1",
                                    "type": "generated_video_frame", "status": "pending", "source_job": "S01",
                                    "capture": {"mode": "end"}, "authority": ["body_pose"]}]}}}), encoding="utf-8")
        (self.root / "task").mkdir(parents=True, exist_ok=True)
        project = {"mode": "drama", "output": {"aspect_ratio": "9:16 (Portrait Widescreen)"},
                   "reference_resolution": {"file": "reference-resolution.json"}, "scenes": [
            {"id": "S01", "prompt": "detailed_description:\n[Shot 1] Hero enters.\n[Shot 2] Hero turns.\n"},
            {"id": "S02", "prompt": "detailed_description:\n[Shot 1] Hero sits.\n"}]}
        write_project(self.root, project)
        self.prepare(project, moment="exit", text="Keep the <image1> scene and follow the described pose.")
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            sp.run_all(self.root, project, self.draft, self.renders)
            first = len(self.backend.calls)
            sub = run_of(self.renders, "S02-shot01")["runtime_preview_substitutions"][0]
            self.assertEqual((sub["approximate"], sub["upstream_moment"]), (False, "exit"))
            self.assertEqual(self.backend.slots["S02-shot01"], [1, 2])       # the stand-in keeps its own slot
            _, report = sp.run_all(self.root, project, self.draft, self.renders, resume=True,
                                   invalidate=["S01-shot02"])
        # Only the last exit still of S01 was re-rendered, and the one still that stands on it followed.
        self.assertEqual(self.backend.calls[first:], ["S01-shot02", "S02-shot01"])
        self.assertEqual([r["key"] for r in report["reuse"]], ["S01-shot01"])
        self.assertEqual(run_of(self.renders, "S02-shot01")["dependency_inputs"], [])

    def test_t12_reference_capacity_is_checked_before_any_generation(self):
        project = self.chain()
        files = []
        for i in range(16):
            name = f"assets/ref{i:02d}.png"
            write_png(self.root / name, 64, 64, (i, i, i))
            files.append(reference(name, "world_scene"))
        resolution = {"segments": {"S01": {"references": files[:2]}, "S02": {"references": files},
                                  "S03": {"references": files[:2]}, "S04": {"references": files[:2]}}}
        (self.root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
        write_project(self.root, project)
        self.prepare(project)
        (self.root / "project.json").write_text(json.dumps(project), encoding="utf-8")
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            with self.assertRaisesRegex(ValueError, "E_VISUAL_REFERENCE_CAPACITY: S02-shot01 needs 17 image inputs "
                                                    "but the resolved image backend accepts 16 .*upstream stills 1"):
                sp.run_all(self.root, project, self.draft, self.renders)
        # The over-capacity still never reaches the engine and publishes nothing; earlier stills stay valid.
        self.assertNotIn("S02-shot01", self.backend.calls)
        self.assertFalse((self.renders / "S02-shot01").exists())
        self.assertEqual(list((self.renders / ".staging").iterdir()), [])

    def test_t19_stale_upstream_hash_cannot_be_packed_or_approved(self):
        project = self.chain()
        self.prepare(project)
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            sp.run_all(self.root, project, self.draft, self.renders)
            pack_path = sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack01")
            sp.approve(self.root, pack_path, "user", "checked the chain")
            self.assertEqual(sp.approved_errors(self.root), [])
            # The upstream still is re-rendered alone; the consumer still holds the old image.
            upstream = self.renders / "S01-shot01/still.png"
            sp.render(self.root, project, self.draft / "S01-shot01.json", self.draft / "S01-shot01.txt",
                      self.renders / "S01-shot01", seed=336, supersede=True)
            self.assertNotEqual(sha(upstream), run_of(self.renders, "S02-shot01")["dependency_inputs"][0]["sha256"])
            # The consumer's recorded input no longer exists on disk: pack refuses before writing anything.
            with self.assertRaisesRegex(ValueError, r"E_VISUAL_RENDER_STALE: input <image3> \(dependency\) of "
                                                    r"S02-shot01 is missing or changed since it was rendered"):
                sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack02")
            self.assertFalse((self.root / "previews/storyboard/pack02").exists())
            # The approved contract reports the stale dependency instead of passing silently.
            approved = load_json(self.root / sp.APPROVED_PATH)
            self.assertIn("E_VISUAL_DEPENDENCY_STALE", issues_codes(sp.validate_manifest(self.root, approved,
                                                                                         project=project)))
            # A dropped dependency record is caught against the current plan as well.
            tampered = copy.deepcopy(approved)
            row = next(r for r in tampered["shots"] if r["job"] == "S02")
            row["dependency_inputs"] = []
            issues = sp.validate_manifest(self.root, tampered, project=project)
            self.assertTrue(any(i["code"] == "E_VISUAL_DEPENDENCY_STALE" and "missing=['S01-shot01']" in i["reason"]
                                for i in issues), issues)
            # resume repairs exactly the stale consumer and nothing else.
            _, report = sp.run_all(self.root, project, self.draft, self.renders, resume=True)
        self.assertEqual([r["key"] for r in report["rerender"]], ["S02-shot01", "S03-shot01"])
        self.assertEqual(sorted(r["key"] for r in report["reuse"]), ["S01-shot01", "S04-shot01"])
        pack_path = sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack03")
        self.assertEqual(sp.validate_manifest(self.root, load_json(pack_path), project=project), [])

    def test_t22_interrupted_rerender_keeps_the_old_version_and_reports_it_stale(self):
        project = self.chain()
        self.prepare(project)
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            sp.run_all(self.root, project, self.draft, self.renders)
            pack_path = sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack01")
            sp.approve(self.root, pack_path, "user", "checked")
            old_run = load_json(self.renders / "S02-shot01/preview-run.json")
            old_image = (self.renders / "S02-shot01/still.png").read_bytes()
            self.backend.fail = {"S02-shot01"}
            with self.assertRaisesRegex(RuntimeError, "engine interrupted"):
                sp.run_all(self.root, project, self.draft, self.renders, resume=True, invalidate=["S01-shot01"])
        # The failed node keeps its previous files and receipt; nothing half-finished is published.
        self.assertEqual(load_json(self.renders / "S02-shot01/preview-run.json"), old_run)
        self.assertEqual((self.renders / "S02-shot01/still.png").read_bytes(), old_image)
        self.assertFalse((self.renders / "_superseded/S02-shot01-1").exists())
        self.assertEqual(list((self.renders / ".staging").iterdir()), [])
        self.assertTrue((self.root / sp.APPROVED_PATH).is_file())
        # ... and the contract says that this old version no longer matches its upstream.
        with self.assertRaisesRegex(ValueError, r"E_VISUAL_RENDER_STALE: input <image3> \(dependency\) of S02-shot01"):
            sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack02")
        approved = load_json(self.root / sp.APPROVED_PATH)
        self.assertIn("E_VISUAL_DEPENDENCY_STALE", issues_codes(sp.validate_manifest(self.root, approved,
                                                                                     project=project)))
        self.assertIn("E_STORYBOARD_PREVIEW_IMAGE", issues_codes(sp.approved_errors(self.root)))
        # Retrying without the failure publishes the new version and moves the old one aside.
        self.backend.fail = set()
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            _, report = sp.run_all(self.root, project, self.draft, self.renders, resume=True)
        self.assertEqual([r["key"] for r in report["rerender"]], ["S02-shot01", "S03-shot01"])
        self.assertTrue((self.renders / "_superseded/S02-shot01-1/preview-run.json").is_file())
        self.assertEqual(load_json(self.renders / "_superseded/S02-shot01-1/preview-run.json"), old_run)
        pack_path = sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack03")
        sp.approve(self.root, pack_path, "user", "checked again")
        self.assertEqual(sp.approved_errors(self.root), [])

    def test_t18_repacking_with_another_page_size_generates_nothing(self):
        project = self.chain()
        self.prepare(project)
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            sp.run_all(self.root, project, self.draft, self.renders)
            calls = list(self.backend.calls)
            first = sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack01")
            second = sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack02",
                             per_page=2)
        self.assertEqual(self.backend.calls, calls)
        one, two = load_json(first), load_json(second)
        self.assertEqual((len(one["pages"]), [len(p["shots"]) for p in one["pages"]]), (1, [4]))
        self.assertEqual((len(two["pages"]), [len(p["shots"]) for p in two["pages"]]), (2, [2, 2]))
        self.assertEqual([s["image"] for s in one["shots"]], [s["image"] for s in two["shots"]])
        for doc in (one, two):
            self.assertEqual(sp.validate_manifest(self.root, doc, project=project), [])
        self.assertNotIn("continuity_boards", two)
        with self.assertRaises(ValueError):
            sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack03", per_page=10)

    def test_continuity_board_is_a_review_aid_only(self):
        project = self.chain()
        self.prepare(project)
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            sp.run_all(self.root, project, self.draft, self.renders)
            pack_path = sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack01",
                                continuity_board=True)
        doc = load_json(pack_path)
        self.assertEqual([b["still"] for b in doc["continuity_boards"]], ["S02-shot01", "S03-shot01"])
        board = doc["continuity_boards"][0]
        self.assertEqual((board["upstream"], board["file"]),
                         (["S01-shot01"], "previews/storyboard/pack01/continuity-S02-shot01.png"))
        self.assertEqual(sha(self.root / board["file"]), board["sha256"])
        # It is not a page: pages still cover every still exactly once.
        self.assertEqual([k for p in doc["pages"] for k in p["shots"]], ["S01-shot01", "S02-shot01", "S03-shot01", "S04-shot01"])
        self.assertEqual(sp.validate_manifest(self.root, doc, project=project), [])
        broken = copy.deepcopy(doc)
        write_png(self.root / broken["continuity_boards"][0]["file"], 256, 256, (1, 1, 1))
        self.assertIn("E_STORYBOARD_PREVIEW_PAGES", issues_codes(sp.validate_manifest(self.root, broken, project=project)))

    def test_t21_experimental_plain_prompt_cannot_be_packed_or_approved(self):
        project = self.chain()
        self.prepare(project)
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            sp.run_all(self.root, project, self.draft, self.renders, experimental_plain_prompt=True)
        prompt = (self.renders / "S02-shot01/image-prompt.txt").read_text(encoding="utf-8")
        self.assertEqual(prompt, "Keep <image1> scene and <image2> hero.")
        self.assertNotIn(AUTHORITY, prompt)
        self.assertTrue(run_of(self.renders, "S02-shot01")["experimental_plain_prompt"])
        with self.assertRaisesRegex(ValueError, "S01-shot01: E_STORYBOARD_PREVIEW_EXPERIMENTAL"):
            sp.pack(self.root, project, self.draft, self.renders, self.root / "previews/storyboard/pack01")
        # The normal render is the only one that satisfies the contract.
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            _, report = sp.run_all(self.root, project, self.draft, self.renders, resume=True)
        self.assertEqual(len(report["rerender"]), 4)
        self.assertTrue(all(r["reason"] == "cached render is an experimental plain-prompt render"
                            for r in report["rerender"]))
        prompt = self.backend.prompts["S02-shot01"]
        self.assertTrue(prompt.startswith("Keep <image1> scene and <image2> hero."))
        self.assertIn(AUTHORITY, prompt)
        self.assertIn("Permanent identity, costume, prop and scene authority come only from the references above, "
                      "never from an upstream still or a stand-in.", prompt)
        self.assertIn(NEVER_UPSTREAM, prompt)
        # The director's own text is kept beside it for A/B comparison, not sent.
        self.assertEqual((self.renders / "S02-shot01/image-prompt.author.txt").read_text(encoding="utf-8"),
                         "Keep <image1> scene and <image2> hero.\n")

    def test_authority_block_states_each_input_and_the_state_at_the_still(self):
        write_png(self.root / "assets/set.png", 64, 64, (10, 20, 30))
        write_png(self.root / "assets/hero.png", 64, 64, (30, 20, 10))
        (self.root / "reference-resolution.json").write_text(json.dumps({"segments": {
            "S01": {"references": [reference("assets/set.png", "world_scene"),
                                   reference("assets/hero.png", "identity_costume", character_id="C1",
                                             controls=["face", "costume"], forbid=["pose_takeover"])]},
            "S02": {"references": [reference("assets/set.png", "world_scene"),
                                   reference("assets/hero.png", "identity_costume", character_id="C1",
                                             controls=["face", "costume"], forbid=["pose_takeover"]),
                                   reference("assets/set.png", "appearance_state", asset_id="AST-BANDAGE")],
                    "visual_dependencies": []}}}), encoding="utf-8")
        timeline = [state("ST-01", 0), state("ST-02", 4, sword="ground")]
        plan = {"scenes": [director_scene("SC01", "S01", [
            shot("SC01-SH01", 0, 5),
            shot("SC01-SH02", 5, 9, None, {"state_ref": "ST-02", "still_time": 6.0, "depends_on": [
                {"source": {"shot_id": "SC01-SH01"}, "inherit": ["equipment", "blocking", "environment"]}]}),
        ], timeline, "cliff_court")]}
        (self.root / "task/drama").mkdir(parents=True)
        (self.root / "task/drama/drama-plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (self.root / "task/reference-map.json").write_text("{}", encoding="utf-8")
        project = {"mode": "drama", "output": {"aspect_ratio": "9:16 (Portrait Widescreen)"},
                   "reference_resolution": {"file": "reference-resolution.json"}, "scenes": [
            {"id": "S01", "prompt": "detailed_description:\n[Shot 1] Hero waits.\n[Shot 2] Hero kneels.\n", "visual_dependencies": [
                {"shot": 2, "state_ref": "ST-02", "still_time": 6.0, "depends_on": [
                    {"source": {"job_id": "S01", "shot": 1}, "inherit": ["equipment", "blocking", "environment"]}]}]}]}
        write_project(self.root, project)
        self.prepare(project, moment="hero")
        packet = load_json(self.draft / "S01-shot02.json")
        dep = visual_deps(packet)["S01-shot01"]
        # The upstream still stands at the Shot start (sword in hand); the sword is on the ground by 6s.
        self.assertEqual((dep["inherit"], dep["state_checked"]), (["blocking", "environment"], True))
        self.assertEqual([(d["dim"], d["reason"]) for d in dep["dropped"]], [("equipment", "state_changed")])
        context = load_json(self.draft / "S01-shot02.context.json")
        self.assertEqual((context["current_state"]["source"], context["current_state"]["state_id"],
                          context["current_state"]["node_time"]), ("state_ref", "ST-02", 6.0))
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            _, report = sp.run_all(self.root, project, self.draft, self.renders)
            self.assertEqual([r["key"] for r in report["state_unresolved"]], ["S01-shot01"])
            self.assertEqual([r["asset_id"] for r in report["state_assets_unbound"]], [])
            sp.run_all(self.root, project, self.draft, self.renders, resume=True, state_detail="full",
                       invalidate=["S01-shot02"])
        prompt = self.backend.prompts["S01-shot02"]
        for expected in (
                AUTHORITY,
                "<image1> (world_scene) supplies only: what its role names.",
                "<image2> (identity_costume; character C1) supplies only: face; costume. Must not supply: pose_takeover.",
                "<image3> is the selected upstream storyboard still for S01 Shot 1; inherit only: blocking, environment "
                "from it. Do not copy its framing, camera position, background, lighting, or any aspect not listed.",
                "Do not inherit from upstream stills: <image3> equipment (the state timeline changed it between the two "
                "stills).",
                "World state at this still (Scene clock 6s; state ST-02):",
                "  C1 — position: frame_left; orientation: facing_right; pose: standing; gaze: forward; motion: still.",
                "  sword — state: dropped; location: ground.",
                NEVER_UPSTREAM):
            self.assertIn(expected, prompt)
        run = run_of(self.renders, "S01-shot02")
        self.assertEqual(run["state_detail"], "full")
        self.assertEqual([i["kind"] for i in run["input_plan"]], ["reference", "reference", "dependency"])
        self.assertEqual([i["index"] for i in run["input_plan"]], [1, 2, 3])
        self.assertEqual(run["input_plan"][2]["inherit"], ["blocking", "environment"])
        self.assertEqual(run["input_plan"][2]["inherit_declared"], ["equipment", "blocking", "environment"])
        self.assertEqual(run["dependency_inputs"][0]["kind"], "visual")
        self.assertEqual(run["current_state"]["state_id"], "ST-02")
        self.assertEqual(run["implementation"]["evidence_missing"],
                         ["model_weights", "comfyui_version", "output_resolution"])
        self.assertEqual(run["images"][0]["size"], [256, 256])
        self.assertTrue(run["render_fingerprint"].startswith("sha256:"))

    def test_state_conflicts_and_hero_instants_are_explicit(self):
        self.chain()          # assets + reference resolution for S01..S04
        scene = director_scene("SC01", "S01", [shot("SC01-SH01", 0, 4), shot("SC01-SH02", 4, 9)],
                               [state("ST-01", 0), state("ST-02", 5)], "cliff_court")
        scene["jobs"].append({"job_id": "S02", "shot_refs": ["SC01-SH02"], "scene_time_range": [4, 9],
                              "duration_seconds": 5, "h3_mode": "ref2va"})
        (self.root / "task/drama").mkdir(parents=True)
        (self.root / "task/drama/drama-plan.json").write_text(json.dumps({"scenes": [scene]}), encoding="utf-8")
        project = {"mode": "drama", "output": {"aspect_ratio": "9:16 (Portrait Widescreen)"},
                   "reference_resolution": {"file": "reference-resolution.json"}, "scenes": [
            {"id": "S01", "prompt": "detailed_description:\n[Shot 1] Hero waits.\n"},
            {"id": "S02", "prompt": "detailed_description:\n[Shot 1] Hero kneels.\n", "visual_dependencies": [
                {"shot": 1, "state_ref": "ST-02", "depends_on": [
                    {"source": {"job_id": "S01", "shot": 1}, "inherit": ["pose"]}]}]}]}
        write_project(self.root, project)
        # ST-02 only starts at 5s; the entry still of Shot SC01-SH02 stands at 4s.
        with self.assertRaisesRegex(ValueError, "E_VISUAL_STATE_CONFLICT: S02 Shot 1: state 'ST-02' only starts at 5s"):
            sp.prepare(self.root, project, self.draft, None, "all", "entry")
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            # A hero still with only state_ref takes its facts from that state without claiming an instant;
            # a hero still with nothing pinned is reported instead of silently borrowing the Shot start.
            self.prepare(project, moment="hero")
            _, report = sp.run_all(self.root, project, self.draft, self.renders)
        self.assertEqual([r["key"] for r in report["state_unresolved"]], ["S01-shot01"])
        self.assertIn("World state at this still (unpinned instant; state ST-02):", self.backend.prompts["S02-shot01"])
        self.assertNotIn("World state at this still", self.backend.prompts["S01-shot01"])
        self.assertEqual(report["dropped_dimensions"], [])

    def test_implicit_runtime_standin_needs_a_real_entry_or_exit_still(self):
        """P0-01: a Job's last panel is never assumed to be its exit still."""
        write_png(self.root / "assets/set.png", 64, 64, (10, 20, 30))
        (self.root / "reference-resolution.json").write_text(json.dumps({"segments": {
            "S01": {"references": [reference("assets/set.png", "world_scene")]},
            "S02": {"references": [reference("assets/set.png", "world_scene"),
                                   {"file": "runtime_refs/S02_S01_1.png", "role": "runtime_frame", "asset_id": "runtime_S01_1",
                                    "type": "generated_video_frame", "status": "pending", "source_job": "S01",
                                    "capture": {"mode": "end"}, "authority": ["body_pose"]}]}}}), encoding="utf-8")
        (self.root / "task").mkdir(parents=True, exist_ok=True)
        project = {"mode": "drama", "output": {"aspect_ratio": "9:16 (Portrait Widescreen)"},
                   "reference_resolution": {"file": "reference-resolution.json"}, "scenes": [
            {"id": "S01", "prompt": "detailed_description:\n[Shot 1] Hero enters.\n[Shot 2] Hero turns.\n"},
            {"id": "S02", "prompt": "detailed_description:\n[Shot 1] Hero sits.\n"}]}
        write_project(self.root, project)
        self.prepare(project, moment="hero", text="Keep the <image1> scene and follow the described pose.")
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            # Hero stills cannot pose as exit stills: reported before anything is rendered.
            with self.assertRaisesRegex(ValueError, "needs a exit preview from S01, but that Job has no exit still"):
                sp.run_all(self.root, project, self.draft, self.renders)
            self.assertEqual(self.backend.calls, [])
            self.assertFalse(self.renders.exists())
            # An approximate stand-in needs the project's explicit authorization and is recorded as such.
            project["storyboard_preview"] = {"allow_approximate_runtime_standin": True}
            sp.run_all(self.root, project, self.draft, self.renders)
        sub = run_of(self.renders, "S02-shot01")["runtime_preview_substitutions"][0]
        self.assertEqual((sub["approximate"], sub["upstream_moment"]), (True, "hero"))

    def test_t20_cross_shot_still_does_not_satisfy_action_montage_binding(self):
        # A visual dependency lends dimensions to one still; it never replaces the Job's own action montage.
        project = self.chain()
        project["scenes"][0]["prompt"] = "detailed_description:\n[Shot 1] Hero waits.\n[Shot 2] Hero strikes.\n"
        project["scenes"][0]["action_previsualization"] = {
            "required": True, "reason": "complex_weapon_combat",
            "delivery": {"control": "storyboard_panels", "required_model_input": True},
            "moments": [{"id": "A01", "shot": 2, "scene_time": 0.5, "purpose": "preparation"}]}
        write_project(self.root, project)
        self.prepare(project)
        issues = sp.action_binding_errors(self.root, project)
        self.assertTrue(issues and {i["code"] for i in issues} == {"E_ACTION_REF_MISSING"}, issues)

    def test_t23_t24_dry_run_and_cli_report(self):
        project = self.chain()
        self.prepare(project)
        argv = ["storyboard_preview.py", "--project", str(self.root), "--out-dir", str(self.renders),
                "render-all", "--draft", str(self.draft), "--dry-run"]
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend), \
                mock.patch.object(sys, "argv", argv), mock.patch("sys.stdout") as out:
            self.assertEqual(sp.main(), 0)
        report = json.loads(out.write.call_args_list[0].args[0])
        self.assertEqual((report["dry_run"], len(report["pending"])), (True, 4))
        self.assertEqual(self.backend.calls, [])
        self.assertFalse(self.renders.exists())
        self.assertEqual(self.backend.calls, [])
        self.assertFalse(self.renders.exists())
        self.assertEqual(sp.approved_errors(self.root)[0]["code"], "E_STORYBOARD_PREVIEW_MISSING")
        # --jobs never renders an upstream outside the selection without an explicit opt-in.
        jobs = ["storyboard_preview.py", "--project", str(self.root), "--out-dir", str(self.renders), "render-all",
                "--draft", str(self.draft), "--jobs", "S03"]
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend), \
                mock.patch.object(sys, "argv", jobs), mock.patch("sys.stdout"):
            with self.assertRaisesRegex(ValueError, "S01-shot01: an upstream still outside --jobs must be "
                                                    "re-rendered .*pass --include-dependencies"):
                sp.main()
        self.assertEqual(self.backend.calls, [])
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend), \
                mock.patch.object(sys, "argv", jobs + ["--jobs", "S04", "--include-dependencies"]), \
                mock.patch("sys.stdout"):
            self.assertEqual(sp.main(), 0)
        self.assertEqual(self.backend.calls, ["S01-shot01", "S02-shot01", "S03-shot01", "S04-shot01"])
        # T24: nothing may enter video generation before the preview is confirmed by a reviewer.
        self.assertEqual(sp.approved_errors(self.root)[0]["code"], "E_STORYBOARD_PREVIEW_MISSING")


# ------------------------------------------------------------------ end to end

@unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
@mock.patch.object(sp, "_confirm_review", new=lambda *args: True)
class ThreeSceneEndToEndTests(unittest.TestCase):
    """T25: three Scenes, 27 stills, mock backend, build -> prepare -> render-all -> pack -> approve -> validate."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        story_assets(self.root)
        self.project, self.build = build_story(self.root, story_plan(), story_references())
        self.backend = FakeBackend(candidates={"S01-shot02-action-A01"})
        self.draft = self.root / "previews/storyboard/draft01"
        self.renders = self.root / "previews/storyboard/render01"

    def tearDown(self):
        self.temp.cleanup()

    def test_t25_three_scenes_27_stills(self):
        root, renders = self.root, self.renders
        with mock.patch.object(sp.iea, "render_preview", side_effect=self.backend):
            # ---- prepare: every still gets its own packet and the declared inputs are already narrowed
            rows = sp.prepare(root, self.project, self.draft, None, "all", "hero")
            keys = [name[:-5] for name, _ in rows]
            self.assertEqual(len(keys), 27)
            write_prompts(self.draft, keys)
            packets = {name[:-5]: packet for name, packet in rows}
            self.assertEqual(visual_deps(packets["S02-shot01"])["S01-shot03-action-A04"]["inherit"], ["pose", "camera"])
            self.assertEqual([d["reason"] for d in visual_deps(packets["S02-shot01"])["S01-shot03-action-A04"]["dropped"]],
                             ["cross_scene", "cross_scene"])
            self.assertTrue((self.draft / "S02-shot01.context.json").is_file())
            self.assertEqual(sorted(p.name for p in self.draft.glob("*.context.json")), [
                "S01-shot03-action-A01.context.json", "S01-shot03-action-A02.context.json",
                "S01-shot03-action-A03.context.json", "S01-shot03-action-A04.context.json",
                "S02-shot01.context.json", "S02-shot02-action-A02.context.json", "S03-shot01.context.json"])

            # ---- render-all: global dependency order, one still at a time
            images, report = sp.run_all(root, self.project, self.draft, renders, selections={"S01-shot02-action-A01": 1})
            self.assertEqual(len(images), 27)
            self.assertEqual(len(self.backend.calls), 27)
            self.assertEqual(len(set(self.backend.calls)), 27)
            order = self.backend.calls
            self.assertLess(order.index("S03-shot03-action-A01"), order.index("S03-shot01"))     # flashback (T10)
            self.assertLess(order.index("S01-shot03-action-A04"), order.index("S02-shot01"))
            # A hero still without a pinned instant is reported, never silently given the Shot-start state.
            self.assertEqual([r["key"] for r in report["state_unresolved"]], ["S01-shot01"])

            # F09 -> F10: the still of another Shot is one ordered input after the permanent references.
            s02 = run_of(renders, "S02-shot01")
            self.assertEqual(self.backend.slots["S02-shot01"], [1, 2, 3, "dep_S01-shot03-action-A04"])
            self.assertEqual([i["file"] for i in plan_item(s02, "reference")],
                             ["assets/set2.png", "assets/hero.png", "assets/injury.png"])   # F19: no set1 anywhere
            self.assertFalse(any("set1" in i["file"] for i in s02["input_plan"]))
            dep = s02["dependency_inputs"][0]
            self.assertEqual((dep["kind"], dep["source_key"], dep["inherit"], dep["inherit_declared"]),
                             ("visual", "S01-shot03-action-A04", ["pose", "camera"], ["pose", "camera", "blocking", "damage"]))
            self.assertEqual(dep["sha256"], sha(renders / "S01-shot03-action-A04/still.png"))
            self.assertEqual(s02["current_state"]["state_id"], "ST-01")
            prompt = self.backend.prompts["S02-shot01"]
            self.assertIn("Upstream still scope (binding contract, compiler-applied): <image4> is the selected upstream "
                          "storyboard still for S01 Shot 3 moment A04; inherit only: pose, camera from it.", prompt)
            self.assertIn("Do not inherit from upstream stills: <image4> blocking (state from another Scene is carried by "
                          "the state timeline and state assets, not by a still); <image4> damage (state from another "
                          "Scene is carried by the state timeline and state assets, not by a still).", prompt)
            # F21: the injury of Scene 01 reaches Scene 02 through this Scene's own state timeline and asset.
            self.assertIn("World state at this still (Scene clock 0.5s; state ST-01):", prompt)
            self.assertIn("C1 — position: frame_right; pose: bandaging; appearance state: <image3>.", prompt)
            self.assertIn("<image3> (appearance_state; character C1) supplies only: what its role names.", prompt)
            self.assertIn(NEVER_UPSTREAM, prompt)

            # F15: a prop the timeline changed is not reverted by an older upstream still. A01 is the
            # entry node of its action Shot, so the Shot-level pose declaration reaches it; blocking and
            # damage do not (the hero moved and was injured between the two stills).
            shot3 = {k: v for k, v in visual_deps(packets["S01-shot03-action-A01"])["S01-shot02-action-A01"].items()
                     if k in ("inherit", "dropped", "passed")}
            self.assertEqual(shot3, {"inherit": ["pose", "equipment"], "passed": True, "dropped": [
                {"dim": "blocking", "reason": "state_changed"}, {"dim": "damage", "reason": "state_changed"}]})
            for later in ("A02", "A03", "A04"):
                dep = visual_deps(packets[f"S01-shot03-action-{later}"])["S01-shot02-action-A01"]
                self.assertEqual((dep["passed"], dep["inherit"]), (False, []))
                self.assertEqual([(d["dim"], d["reason"]) for d in dep["dropped"]], [
                    ("pose", "shot_level_instant"), ("blocking", "shot_level_instant"),
                    ("equipment", "state_changed"), ("damage", "state_changed")])   # the sword is down by 6.5s
                self.assertNotIn("dep_", str(self.backend.slots[f"S01-shot03-action-{later}"]))
            self.assertEqual(self.backend.slots["S01-shot03-action-A01"], [1, 2, "dep_S01-shot02-action-A01"])
            self.assertIn("World state at this still (Scene clock 6.2s; state ST-02):", self.backend.prompts["S01-shot03-action-A01"])
            self.assertIn("sword — state: gripped; holder: C1.", self.backend.prompts["S01-shot03-action-A01"])
            self.assertIn("World state at this still (Scene clock 6.6s; state ST-03):", self.backend.prompts["S01-shot03-action-A02"])
            self.assertIn("sword — state: dropped.", self.backend.prompts["S01-shot03-action-A02"])
            # A moment-level source (SC02-SH02 A02 -> SC02-SH01) is inherited as declared within one Scene.
            self.assertEqual(self.backend.slots["S02-shot02-action-A02"], [1, 2, 3, "dep_S02-shot01"])
            dropped = {(r["key"], r["source_key"], r["dim"], r["reason"]) for r in report["dropped_dimensions"]}
            self.assertIn(("S02-shot01", "S01-shot03-action-A04", "damage", "cross_scene"), dropped)
            self.assertIn(("S01-shot03-action-A01", "S01-shot02-action-A01", "damage", "state_changed"), dropped)
            self.assertIn(("S01-shot03-action-A01", "S01-shot02-action-A01", "blocking", "state_changed"), dropped)
            self.assertNotIn(("S01-shot03-action-A04", "S01-shot02-action-A01", "equipment", "state_changed"),
                             dropped)                       # not passed at all: no image, no plan entry

            # ---- pack / approve: three nine-panel pages, all 27 stills covered
            pack_path = sp.pack(root, self.project, self.draft, renders, root / "previews/storyboard/pack01",
                                continuity_board=True)
            doc = load_json(pack_path)
            self.assertEqual([len(p["shots"]) for p in doc["pages"]], [9, 9, 9])
            self.assertEqual(len(doc["action_montages"]), 6)
            self.assertEqual([b["still"] for b in doc["continuity_boards"]],
                             ["S01-shot03-action-A01", "S02-shot01", "S02-shot02-action-A02", "S03-shot01"])
            self.assertEqual(sp.validate_manifest(root, doc, project=self.project), [])
            self.assertEqual(sp.approved_errors(root)[0]["code"], "E_STORYBOARD_PREVIEW_MISSING")     # T24
            sp.approve(root, pack_path, "user", "checked 27 stills and the cross-shot pairs")
            self.assertEqual(sp.approved_errors(root), [])

            # ---- T18: re-paging only re-composes pages
            calls = list(self.backend.calls)
            paged = sp.pack(root, self.project, self.draft, renders, root / "previews/storyboard/pack02", per_page=4)
            self.assertEqual(self.backend.calls, calls)
            self.assertEqual([len(p["shots"]) for p in load_json(paged)["pages"]], [4, 4, 4, 4, 4, 4, 3])

            # ---- F08: reselecting one candidate re-evaluates only the stills that use it
            _, plan = sp.run_all(root, self.project, self.draft, renders, resume=True, dry_run=True,
                                 selections={"S01-shot02-action-A01": 2})
            self.assertEqual([r["key"] for r in plan["reselect"]], ["S01-shot02-action-A01"])
            self.assertEqual([r["key"] for r in plan["pending"]], ["S01-shot02-action-A02", "S01-shot03-action-A01"])
            self.assertEqual(len(plan["reuse"]), 24)
            _, report = sp.run_all(root, self.project, self.draft, renders, resume=True,
                                   selections={"S01-shot02-action-A01": 2})
            self.assertEqual(self.backend.calls, calls + ["S01-shot02-action-A02", "S01-shot03-action-A01"])
            self.assertEqual([r["key"] for r in report["rerender"]], ["S01-shot02-action-A02", "S01-shot03-action-A01"])
            self.assertEqual(len(report["reuse"]), 24)
            self.assertTrue((renders / "_superseded/S01-shot02-action-A02-1/still.png").is_file())
            # The approval of the earlier version no longer holds.
            self.assertIn("E_STORYBOARD_PREVIEW_IMAGE", issues_codes(sp.approved_errors(root)))
            with self.assertRaisesRegex(ValueError, "E_VISUAL_DEPENDENCY_STALE|E_STORYBOARD_PREVIEW"):
                sp.approve(root, pack_path, "user", "stale pack")
            self.assertEqual(list((renders / ".staging").iterdir()), [])
            final = sp.pack(root, self.project, self.draft, renders, root / "previews/storyboard/pack03")
            sp.approve(root, final, "user", "checked the two re-rendered stills")
            self.assertEqual(sp.approved_errors(root), [])
            self.assertEqual(sp.validate_manifest(root, load_json(self.root / sp.APPROVED_PATH), project=self.project,
                                                 require_review=True), [])


if __name__ == "__main__":
    unittest.main()
