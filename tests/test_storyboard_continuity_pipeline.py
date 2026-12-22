"""Storyboard continuity tests (split by responsibility from the original module).

No engine is started and no image is opened or judged; backend behavior is mocked."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from storyboard_continuity_support import (  # noqa: E402
    AUTHORITY,
    FakeBackend,
    NEVER_UPSTREAM,
    director_scene,
    issues_codes,
    load_json,
    reference,
    run_of,
    sha,
    shot,
    sp,
    state,
    visual_deps,
    write_png,
    write_project,
    write_prompts,
)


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
        self.assertEqual(sorted(p.name for p in self.draft.iterdir() if p.name.endswith(".context.json")),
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
        self.assertIn("Permanent identity, costume, prop and scene authority come from the references above; "
                      "each upstream still and stand-in contributes its stated scope.", prompt)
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
                "<image3> is the selected upstream storyboard still for S01 Shot 1; it contributes blocking, environment "
                "to this still. This shot's own references and director description remain the authority for framing, "
                "camera position, background, lighting and all other aspects.",
                "This still draws the following from its own references and director description: <image3> equipment "
                "(the state timeline changed it between the two stills).",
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


if __name__ == "__main__":
    unittest.main()
