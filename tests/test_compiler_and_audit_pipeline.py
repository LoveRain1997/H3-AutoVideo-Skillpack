"""Execution efficiency tests split by responsibility (stage/reading, compiler/audit, cache/CLI)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from execution_test_support import *  # noqa: F401,F403


class StructuredErrorAndTimeTests(unittest.TestCase):
    def _prompt(self, root: Path, body: str, idx: int = 1):
        path = root / f"prompts/seg{idx:02d}.md"
        write_text(path, "# seg\n\n## H3 BODY\n" + body)
        return path

    def test_first_shot_timestamp_accumulates_with_other_errors_and_lines(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            comp, sb = scaffold_dance_project(root)
            sb["segments"] = [sb["segments"][0]]
            seg = sb["segments"][0]
            seg["seconds"] = 10.0
            seg["shots"] = [{"id": "SEG01-SH01", "start": 0.0, "end": 5.0, "size": "full",
                             "start_state": "a", "end_state": "b", "camera": {"movement": "固定"}},
                            {"id": "SEG01-SH02", "start": 5.0, "end": 10.0, "size": "close_up",
                             "start_state": "b", "end_state": "c", "camera": {"movement": "固定"}}]
            write_json(root / "task/dance-composition.json", comp)
            write_json(root / "task/storyboard.json", sb)
            text = (
                "Picture: <Picture 1> ref image\n"
                "Audio: <Audio 1> 10s music\n"
                "Duration: 10s\n\n"
                "Style: cinematic\n\n"
                "Shot:\n"
                "[Shot 1] 00:02.200 她转身\n"
                "[Shot 2] At 00:12.500 她停住\n"
            )
            path = self._prompt(root, text)
            issues = prompt_contract.validate_prompt_shots(path, 1, "dance", root)
            codes = {i.code for i in issues}
            self.assertIn("E_SHOT_FIRST_TS", codes)
            self.assertIn("E_SHOT_BEYOND", codes)  # independent error still surfaced in same run
            first = next(i for i in issues if i.code == "E_SHOT_FIRST_TS")
            as_dict = first.as_dict()
            self.assertEqual(as_dict["location"]["shot"], 1)
            self.assertIsInstance(as_dict["location"]["line"], int)
            self.assertEqual(as_dict["repair_class"], "semantic_preserving")
            self.assertEqual(as_dict["actual"], "00:02.200")

    def test_local_file_check_structured_and_never_signs_gate(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold_dance_project(root)
            body = ("Picture: <Picture 1>\nAudio: <Audio 1>\nDuration: 10s\n\nStyle: x\n\nShot:\n"
                    "[Shot 1] At 00:01.000 起\n")
            self._prompt(root, body)
            res = lc.check_file(root, "dance", "prompts/seg01.md")
            self.assertFalse(res["full_gate"])
            self.assertEqual(res["state"], "BLOCKED")
            self.assertTrue(any(i["code"] == "E_SHOT_FIRST_TS" for i in res["issues"]))
            self.assertFalse((root / "task/gate-status.json").exists())

    def test_changed_check_uses_baseline_and_detects_modification(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold_dance_project(root)
            self._prompt(root, "Picture: <Picture 1>\nAudio: <Audio 1>\nDuration: 10s\n\nStyle: x\n\n"
                               "Shot:\n[Shot 1] 起\n")
            first = lc.check_changed(root, "dance")
            self.assertEqual(first["baseline"], "MISSING")
            self.assertIn(first["state"], ("PASS", "BLOCKED"))
            self.assertTrue(any(c["path"] == "prompts/seg01.md" for c in first["changed"]))
            # Write a gate-status v3 baseline with current hashes.
            evidence = []
            for p in [root / "task/storyboard.json", root / "task/dance-composition.json",
                      root / "prompts/seg01.md"]:
                evidence.append({"artifact_id": "x", "path": p.relative_to(root).as_posix(),
                                 "artifact_sha256": lc._sha(p)})
            write_json(root / "task/gate-status.json",
                       {"schema_version": "gate-status/v3", "contract": {"evidence": evidence}})
            again = lc.check_changed(root, "dance")
            self.assertEqual(again["state"], "NO_CHANGES")
            write_text(root / "prompts/seg01.md", "changed")
            parallel = lc.check_changed(root, "dance", parallel=True)
            self.assertTrue(parallel["parallel"])
            self.assertIn("prompts/seg01.md", [c["path"] for c in parallel["changed"]])

    def test_timeunits_exact_frames_and_milliseconds(self):
        self.assertEqual(tu.frame_to_ms(24, "24000/1001"), 1001)
        self.assertEqual(tu.ms_to_frame(1001, "24000/1001"), 24)
        self.assertEqual(tu.seconds_to_ms(1.0005), 1001)
        self.assertEqual(tu.format_h3_ms(62200), "01:02.200")
        self.assertEqual(tu.parse_clock_ms("At 01:02.200"), 62200)
        self.assertEqual(tu.parse_clock_ms("01:02.2"), 62200)
        self.assertIsNone(tu.parse_clock_ms("01:99.000"))
        self.assertTrue(tu.within_window(1000, 0, 1000))
        self.assertFalse(tu.within_window(1001, 0, 1000))

    def test_syntax_parse_shots_reports_line_and_clocks(self):
        parsed = syntax.parse_shots("[Shot 1] 00:00.000–00:01.000 x\n[Shot 2] At 00:01.000 y\n[Shot 3] At 00:00.500 z")
        codes = [e["code"] for e in parsed.errors]
        self.assertIn("E_SHOT_FIRST_TIMESTAMP", codes)
        self.assertIn("E_SHOT_TIME_ORDER", codes)
        self.assertTrue(all("line" in e for e in parsed.errors))

class CompilerTests(unittest.TestCase):
    def test_dance_compile_is_transactional_idempotent_and_refuses_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold_dance_project(root)
            (root / "task/audio").mkdir(parents=True)
            (root / "task/audio/seg01.mp3").write_bytes(b"a1")
            (root / "task/seg02.mp3").write_bytes(b"a2")
            write_json(root / "task/cuts_manifest.json", {"segments": [
                {"audio_file": "task/audio/seg01.mp3"}, {"file": "seg02.mp3"}]})
            first = ac.compile_target(root, "dance")
            self.assertEqual(first["status"], "COMPILED", first)
            out = root / "task/segment-plan.json"
            self.assertTrue(out.is_file())
            snapshot = out.read_bytes()
            second = ac.compile_target(root, "dance")
            self.assertEqual(second["status"], "UNCHANGED", second)
            self.assertEqual(out.read_bytes(), snapshot)
            # Invalid schema → BLOCKED and no write.
            comp = json.loads((root / "task/dance-composition.json").read_text(encoding="utf-8"))
            comp["segments"] = "not-an-array"
            write_json(root / "task/dance-composition.json", comp)
            blocked = ac.compile_target(root, "dance")
            self.assertEqual(blocked["status"], "BLOCKED")
            self.assertTrue(blocked["issues"])
            self.assertEqual(out.read_bytes(), snapshot)

    def test_dance_compile_registers_audio_cuts_manifest_at_canonical_path(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold_dance_project(root)
            (root / "task/audio_cuts").mkdir(parents=True)
            (root / "task/audio_cuts/seg01.mp3").write_bytes(b"a1")
            (root / "task/audio_cuts/seg02.mp3").write_bytes(b"a2")
            fallback = {"meta": {"source": "song.mp3"}, "segments": [
                {"audio_file": "task/audio_cuts/seg01.mp3"},
                {"file": "task/audio_cuts/seg02.mp3"}]}
            write_json(root / "task/audio_cuts/cuts_manifest.json", fallback)
            first = ac.compile_target(root, "dance")
            self.assertEqual(first["status"], "COMPILED", first)
            canonical = root / "task/cuts_manifest.json"
            self.assertTrue(canonical.is_file())
            self.assertEqual(json.loads(canonical.read_text(encoding="utf-8")), fallback)
            second = ac.compile_target(root, "dance")
            self.assertEqual(second["status"], "UNCHANGED", second)

    def test_compile_detects_input_change_during_compute(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold_dance_project(root)
            (root / "task/audio").mkdir(parents=True)
            (root / "task/audio/seg01.mp3").write_bytes(b"a1")
            (root / "task/seg02.mp3").write_bytes(b"a2")
            write_json(root / "task/cuts_manifest.json", {"segments": [
                {"audio_file": "task/audio/seg01.mp3"}, {"file": "seg02.mp3"}]})
            real = ac._compute_dance

            def mutating(r, *, materialize):
                self.assertTrue(materialize)
                out = real(r, materialize=materialize)
                # simulate a concurrent author edit during compile
                p = r / "task/storyboard.json"
                p.write_text(p.read_text(encoding="utf-8").replace("SEG02", "SEG02 "), encoding="utf-8")
                return out

            with patch.dict(ac.COMPUTERS, {"dance": mutating}):
                result = ac.compile_target(root, "dance")
            self.assertEqual(result["status"], "CONFLICT")
            self.assertFalse((root / "task/segment-plan.json").exists())

    def test_galgame_compile_writes_visual_plan(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "task/galgame/story-master.json", {
                "schema_version": "galgame-story-master/v1", "unit": "u1",
                "source": {"title": "测试标题", "canon_ledger": "task/galgame/canon.jsonl",
                           "adaptation_policy": "strict"},
                "constraints": {"visual_style": "anime style illustration with soft light",
                                "aspect": "16:9"},
                "characters": [{"id": "CH01", "name": "阿明",
                                "identity_anchor": "黑色短发，蓝色校服，身形瘦高，眼神坚定"}],
                "locations": [{"id": "LOC01", "name": "房间",
                               "scene_anchor": "靠窗的书桌与书架，午后暖光洒在地板上"}],
                "scenes": [{"id": "SC01", "title": "开场", "location": "LOC01",
                            "characters": ["CH01"],
                            "beats": [{"id": "B01", "kind": "dialogue",
                                       "purpose": "建立人物与场景关系的基本信息"}],
                            "assets": ["A001"]}],
                "route_graph": {"entry": "ND01",
                                "nodes": [{"id": "ND01", "type": "dialogue", "scene": "SC01"}],
                                "endings": [{"id": "END01", "label": "普通结局", "node": "ND01"}]},
                "asset_plan": [{"id": "A001", "kind": "background",
                                "prompt_brief": "房间靠窗书桌与书架，午后暖光"}],
            })
            (root / "game").mkdir(parents=True, exist_ok=True)
            write_json(root / "task/galgame/assets.json", {
                "schema_version": "galgame-assets/v1", "project": {"id": "g", "title": "g"},
                "assets": [{"id": "A001", "kind": "background", "file": "game/images/bg_room.png",
                            "prompt": "x"}],
            })
            (root / "game/script.rpy").write_text(
                'label ND01:\n    scene bg room\n    "a"\n    return\n', encoding="utf-8")
            res = ac.compile_target(root, "galgame")
            self.assertEqual(res["status"], "COMPILED", res)
            self.assertTrue((root / "task/galgame/visual-plan.json").is_file())

if __name__ == "__main__":
    unittest.main()
