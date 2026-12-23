"""Storyboard continuity tests (split by responsibility from the original module).

No engine is started and no image is opened or judged; backend behavior is mocked."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from storyboard_continuity_support import (  # noqa: E402
    FakeBackend,
    NEVER_UPSTREAM,
    build_story,
    issues_codes,
    load_json,
    plan_item,
    run_of,
    sha,
    sp,
    story_assets,
    story_plan,
    story_references,
    visual_deps,
    write_prompts,
)


@unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
class ThreeSceneEndToEndTests(unittest.TestCase):
    """T25: three Scenes, 27 stills, mock backend, build -> prepare -> render-all -> auto-pack/register."""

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
                          "storyboard still for S01 Shot 3 moment A04; it contributes pose, camera to this still.", prompt)
            self.assertIn("This still draws the following from its own references and director description: "
                          "<image4> blocking (state from another Scene is carried by the state timeline and state assets, "
                          "not by a still); <image4> damage (state from another Scene is carried by the state timeline "
                          "and state assets, not by a still).", prompt)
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
            # Machine checks auto-register the gate receipt; no human approval is required.
            self.assertEqual(sp.approved_errors(root), [])
            receipt = load_json(self.root / sp.APPROVED_PATH)
            self.assertEqual(receipt["validation"]["status"], "PASS")
            self.assertNotIn("review", receipt)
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
