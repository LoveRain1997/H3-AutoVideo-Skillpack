import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build_drama_job_context as compiler


class Direction(unittest.TestCase):
    def test_style_round_trip_and_no_default(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "task/drama/drama-plan.json"
            plan.parent.mkdir(parents=True)
            base = dict(episode_engine={"style_brief": "表演克制"},
                        scenes=[dict(scene_id="S", jobs=[dict(job_id="A", shot_refs=["X"], duration_seconds=2)],
                                     shots=[dict(shot_id="X")])], )
            original = json.dumps(base).encode()
            plan.write_bytes(original)

            def edit(action, **fields):
                return json.loads(subprocess.check_output([sys.executable, "-B", "-X", "utf8",
                    str(ROOT/"scripts/h3av.py"), "project", "edit", temp, "--job", "A", "--json"],
                    input=json.dumps(dict(key="rhythm_preference", action=action, **fields)).encode()))

            def context():
                out = root/"ctx.json"
                self.assertEqual(compiler.main([str(plan), "--job", "A", "--out", str(out)]), 0)
                return json.loads(out.read_bytes())["director_style"]

            style = context()
            self.assertEqual(style["rhythm_preference"], "declared_in_style_brief")
            self.assertEqual(style["style_brief"], "表演克制")
            self.assertTrue(style["declared"])
            self.assertEqual(style["source"], "legacy_fields")
            self.assertNotEqual(style["label"], "payoff")
            self.assertEqual(len(style["intent_sha256"]), 64)

            info = edit("read")
            self.assertIn(compiler.UNDECIDED_LABEL, info["options"])
            self.assertEqual(len(info["options"]), 7)
            fields = dict(value="电影叙事", revision=info["revision"])
            preview = edit("preview", **fields)
            self.assertEqual(plan.read_bytes(), original)
            saved = edit("save", preview=preview["preview"], **fields)
            style = context()
            self.assertEqual(style["rhythm_preference"], "cinema")
            self.assertEqual(style["style_brief"], "表演克制")
            edit("undo", revision=saved["revision"], before=saved["before"])
            self.assertEqual(plan.read_bytes(), original)

    def test_undeclared_and_custom_strategy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "task/drama/drama-plan.json"
            plan.parent.mkdir(parents=True)
            plan.write_text(json.dumps(dict(
                episode_engine={"format": "vertical", "opening_strategy": "x", "core_conflict": "x",
                                "hook_type": "information", "expectation_ledger": []},
                scenes=[dict(scene_id="S", jobs=[dict(job_id="A", shot_refs=["X"], duration_seconds=2)],
                             shots=[dict(shot_id="X")])])), encoding="utf-8")
            out = root / "ctx.json"
            self.assertEqual(compiler.main([str(plan), "--job", "A", "--out", str(out)]), 0)
            style = json.loads(out.read_bytes())["director_style"]
            self.assertFalse(style["declared"])
            self.assertEqual(style["rhythm_preference"], "undecided")
            self.assertEqual(style["label"], compiler.UNDECIDED_LABEL)
            self.assertIsNone(style["director_intent"])

            info = json.loads(subprocess.check_output([sys.executable, "-B", "-X", "utf8",
                str(ROOT/"scripts/h3av.py"), "project", "edit", temp, "--job", "A", "--json"],
                input=json.dumps(dict(key="rhythm_preference", action="read")).encode()))
            value = "混合节奏：克制表演＋快速反转"
            preview = json.loads(subprocess.check_output([sys.executable, "-B", "-X", "utf8",
                str(ROOT/"scripts/h3av.py"), "project", "edit", temp, "--job", "A", "--json"],
                input=json.dumps(dict(key="rhythm_preference", action="preview", value=value,
                                      revision=info["revision"])).encode()))
            saved = json.loads(subprocess.check_output([sys.executable, "-B", "-X", "utf8",
                str(ROOT/"scripts/h3av.py"), "project", "edit", temp, "--job", "A", "--json"],
                input=json.dumps(dict(key="rhythm_preference", action="save", value=value,
                                      revision=info["revision"],
                                      preview=preview["preview"])).encode()))
            self.assertEqual(saved["value"], value)
            self.assertEqual(compiler.main([str(plan), "--job", "A", "--out", str(out)]), 0)
            style = json.loads(out.read_bytes())["director_style"]
            self.assertTrue(style["declared"])
            self.assertEqual(style["rhythm_preference"], value)

    def test_explicit_director_intent_overrides_legacy(self):
        plan = {
            "episode_engine": {"rhythm_preference": "drama", "style_brief": "旧字段"},
            "director_intent": {
                "schema": "director-intent/v1",
                "task_type": "drama",
                "creative_goal": {"audience": "streaming", "experience": "slow-burn suspense"},
                "style_brief": {"visual_style": "custom mixed", "performance_style": "restrained"},
                "rhythm": {"strategy": "slow-burn-suspense", "rationale": "信息差累积"},
                "execution_intent": {"editing": "少量长镜头"},
                "creative_priorities": ["悬念"],
                "review_focus": ["伏笔是否累积"],
            },
        }
        style = compiler.director_style(plan)
        self.assertEqual(style["rhythm_preference"], "slow-burn-suspense")
        self.assertEqual(style["source"], "director_intent")
        self.assertTrue(style["declared"])
        self.assertEqual(style["label"], "slow-burn-suspense")
        self.assertEqual(style["style_brief"], plan["director_intent"]["style_brief"])
        self.assertEqual(style["review_focus"], ["伏笔是否累积"])
        self.assertEqual(style["intent_sha256"], compiler.director_intent.resolve_for_plan(plan)["intent_sha256"])

    def test_project_cli_edits_authoritative_explicit_intent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "task/drama/drama-plan.json"
            plan.parent.mkdir(parents=True)
            explicit = {
                "schema": "director-intent/v1", "task_type": "drama",
                "creative_goal": "悬疑叙事", "style_brief": "电影悬疑风格",
                "rhythm": {"strategy": "slow-burn", "rationale": "旧理由"},
            }
            plan.write_text(json.dumps({
                "episode_engine": {"rhythm_preference": "slow-burn"},
                "director_intent": explicit,
            }, ensure_ascii=False, indent=2), encoding="utf-8")

            def edit(action, **fields):
                return json.loads(subprocess.check_output([sys.executable, "-B", "-X", "utf8",
                    str(ROOT/"scripts/h3av.py"), "project", "edit", temp, "--job", "A", "--json"],
                    input=json.dumps(dict(key="rhythm_preference", action=action, **fields)).encode()))

            info = edit("read")
            self.assertEqual(info["source"], "director_intent")
            self.assertEqual(info["value"], "slow-burn")
            self.assertIn("强冲突兑现", info["options"])

            preview = edit("preview", value="强冲突兑现", revision=info["revision"])
            saved = edit("save", value="强冲突兑现", revision=info["revision"],
                         preview=preview["preview"])
            data = json.loads(plan.read_text(encoding="utf-8"))
            self.assertEqual(data["director_intent"]["rhythm"]["strategy"], "payoff")
            self.assertEqual(data["episode_engine"]["rhythm_preference"], "slow-burn")
            self.assertEqual(saved["source"], "director_intent")
            self.assertEqual(saved["value"], "强冲突兑现")
            self.assertNotEqual(saved["intent_sha256"], info["intent_sha256"])
            self.assertEqual(saved["intent_sha256"], compiler.director_style(data)["intent_sha256"])

            info2 = edit("read")
            custom = "混合节奏：克制表演＋局部爆发"
            prev2 = edit("preview", value=custom, revision=info2["revision"])
            saved2 = edit("save", value=custom, revision=info2["revision"],
                          preview=prev2["preview"])
            data2 = json.loads(plan.read_text(encoding="utf-8"))
            self.assertEqual(data2["director_intent"]["rhythm"]["strategy"], custom)
            self.assertNotIn("rationale", data2["director_intent"]["rhythm"])
            self.assertEqual(data2["episode_engine"]["rhythm_preference"], "slow-burn")
            self.assertEqual(saved2["value"], custom)
            self.assertNotEqual(saved2["intent_sha256"], saved["intent_sha256"])

            info3 = edit("read")
            prev3 = edit("preview", value=compiler.UNDECIDED_LABEL, revision=info3["revision"])
            saved3 = edit("save", value=compiler.UNDECIDED_LABEL, revision=info3["revision"],
                          preview=prev3["preview"])
            data3 = json.loads(plan.read_text(encoding="utf-8"))
            self.assertNotIn("rhythm", data3["director_intent"])
            self.assertEqual(saved3["value"], compiler.UNDECIDED_LABEL)
            self.assertTrue(saved3["declared"])
            style3 = compiler.director_style(data3)
            self.assertEqual(style3["rhythm_preference"], compiler.director_intent.UNDECLARED_STRATEGY)
            self.assertEqual(style3["label"], compiler.UNDECIDED_LABEL)

    def test_legacy_and_schema(self):
        opts = compiler.rhythm_options()
        schema = json.loads((ROOT/"schemas/drama-plan-v2.schema.json").read_bytes())
        field = schema["properties"]["episode_engine"]["properties"]["rhythm_preference"]
        self.assertNotIn("default", field)
        self.assertNotIn("enum", field)
        self.assertNotIn("default", opts)
        self.assertTrue(all("recommended" not in item for item in opts["options"]))
        self.assertIn("director_intent", schema["properties"])
        for key in [v["key"] for v in opts["options"]] + ["custom-open-strategy"]:
            self.assertEqual(compiler.director_style({"episode_engine": {"rhythm_preference": key}})["rhythm_preference"], key)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_board(self):
        from storyboard_preview import grid
        from PIL import Image
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            frames = [root/f"{i}.png" for i in range(9)]
            for i, path in enumerate(frames):
                Image.new("RGB", (32, 16), (i,0,0)).save(path)
            with Image.open(grid(frames, root/"board", 3)) as image:
                self.assertEqual(image.size, (96,48))
                self.assertEqual([image.getpixel((i%3*32,i//3*16))[0] for i in range(9)], list(range(9)))
            with self.assertRaises(FileExistsError):
                grid(frames, root/"board", 3)