"""R3 prompt compilation contracts for windows and cross-job intervals (offline)."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]

import tela_window_plan as tw
from templates import build


def full_shot_prompt(seconds: int, step: float = 2.0) -> str:
    lines = [
        "subject_definitions:",
        "<Picture 1> — fully_preserved: identity, hair, costume.",
        "summary: one continuous rooftop dance shot.",
        "retention_analysis: keep <Subject 1> face and wardrobe stable.",
        "detailed_description:",
        "[Shot 1]",
        "Low wide shot along the rooftop, camera gradually arcing right.",
    ]
    t = 0.0
    while t < seconds:
        lines.append(
            f"At 00:{int(t):02d}.{int(round((t % 1) * 1000)):03d}, "
            f"<Subject 1> performs beat {t:g} with clear weight shift and camera response.")
        t += step
    lines.append(
        f"Handoff: At 00:{int(seconds):02d}.000, "
        "<Subject 1> settles into the final balanced stance facing the lens.")
    lines += [
        "overall_soundscape: steady wind and distant city hum.",
        "non_diegetic_music: soft continuous pulse, no new beats.",
    ]
    return "\n".join(lines)


class WindowPromptCompilerTests(unittest.TestCase):
    def test_full_shot_compiles_one_valid_prompt_per_window(self):
        plan = tw.plan(seconds=12, fps=24, render_strategy="windowed_long_video")
        source = full_shot_prompt(12)
        result = tw.compile_window_prompts(source, plan, fps=24)
        self.assertEqual(result["schema"], "tela-window-prompt-compilation/v1")
        self.assertEqual(result["mode"], "compiled_from_full_shot")
        self.assertEqual(result["window_count"], plan["expected_windows"])
        blocks = result["prompt"].split(" || ")
        self.assertEqual(len(blocks), plan["expected_windows"])
        self.assertEqual(len(set(blocks)), len(blocks))
        for block in blocks:
            self.assertIn("[Shot 1]", block)
            self.assertIn("Low wide shot along the rooftop", block)
            self.assertIn("overall_soundscape: steady wind", block)
            self.assertIn("non_diegetic_music: soft continuous pulse", block)
            self.assertNotIn("||", block)
        self.assertEqual(tw.validate_plan(
            plan, prompt=result["prompt"], engine="tela", transport="cli",
            strategy="windowed_long_video"), [])
        first, second = blocks[0], blocks[1]
        self.assertIn("beat 0", first)
        self.assertNotIn("beat 10", first)
        self.assertIn("beat 4", second)     # overlap context repeats the previous tail
        self.assertIn("beat 6", second)     # and advances with the new interval
        rows = result["blocks"]
        self.assertLess(rows[0]["start_frame"], rows[0]["end_frame"])
        self.assertEqual(rows[1]["start_frame"], rows[0]["end_frame"] - plan["overlap"])

    def test_build_auto_compiles_window_prompts_from_full_shot(self):
        cfg = {
            "engine": "tela", "mode": "dance",
            "scenes": {"from": "list", "list": [{
                "id": "A", "seconds": 12,
                "continuity_contract": {"visual_continuity": "uninterrupted",
                                        "generation_preference": "windowed_long_video"},
            }]},
        }
        source = full_shot_prompt(12)
        project = {"engine": "tela", "output": {"fps": 24}, "scenes": [{
            "id": "A", "seconds": 12, "prompt": source,
        }]}
        notes = []
        build.apply_window_plans(cfg, project, notes)
        sc = project["scenes"][0]
        self.assertEqual(sc["render_strategy"], "windowed_long_video")
        self.assertEqual(tw.prompt_block_count(sc["prompt"]),
                         sc["window_plan"]["expected_windows"])
        self.assertIn("beat 0", sc["prompt"])
        meta = project["prompt_compilation"]["A"]
        self.assertEqual(meta["mode"], "compiled_from_full_shot")
        self.assertEqual(meta["window_count"], sc["window_plan"]["expected_windows"])
        self.assertTrue(tw.prompt_matches_compiled(source, sc, fps=24))
        self.assertTrue(tw.prompt_matches_compiled(sc["prompt"], sc, fps=24))
        self.assertFalse(tw.prompt_matches_compiled(source, dict(sc, prompt=source), fps=24))
        self.assertFalse(tw.prompt_matches_compiled(sc["prompt"], dict(sc, window_plan=None)))
        self.assertFalse(tw.prompt_matches_compiled(source.replace("beat 0", "changed"), sc, fps=24))

    def test_existing_precompiled_blocks_are_not_recompiled(self):
        plan = tw.plan(seconds=12, fps=24, render_strategy="windowed_long_video")
        precompiled = " || ".join(f"authored block {i}" for i in range(plan["expected_windows"]))
        cfg = {
            "engine": "tela", "mode": "dance",
            "scenes": {"from": "list", "list": [{
                "id": "A", "seconds": 12,
                "continuity_contract": {"visual_continuity": "uninterrupted",
                                        "generation_preference": "windowed_long_video"},
            }]},
        }
        project = {"engine": "tela", "output": {"fps": 24},
                   "scenes": [{"id": "A", "seconds": 12, "prompt": precompiled}]}
        build.apply_window_plans(cfg, project, [])
        sc = project["scenes"][0]
        self.assertEqual(sc["prompt"], precompiled)
        self.assertEqual(project["prompt_compilation"]["A"]["mode"],
                         "precompiled_prompt_blocks")

    def test_missing_timecodes_or_coarse_beats_are_lossless_not_blocked(self):
        plan = tw.plan(seconds=12, fps=24, render_strategy="windowed_long_video")
        untimed = "[Shot 1]\nA dancer spins across the roof."
        res = tw.compile_window_prompts(untimed, plan)
        self.assertEqual(res["window_count"], plan["expected_windows"])
        for block in res["prompt"].split(" || "):
            self.assertIn("A dancer spins across the roof.", block)
            self.assertIn("[Shot 1]", block)
        plain = "A dancer breathes in stillness and slowly raises one arm."
        res_plain = tw.compile_prompt_blocks(
            plain, [{"start_frame": 0, "end_frame": 124}, {"start_frame": 85, "end_frame": 209}], fps=24)
        self.assertEqual(res_plain["prompt"].split(" || "), [plain, plain])
        coarse = ("[Shot 1]\nCamera arcs right.\n"
                  "At 00:00.000, the dancer spins once and continues to the end.")
        c_res = tw.compile_window_prompts(coarse, plan)
        self.assertEqual(c_res["window_count"], plan["expected_windows"])
        for block in c_res["prompt"].split(" || "):
            self.assertIn("the dancer spins once and continues to the end.", block)

    def test_multi_shot_prompt_is_rejected_for_windowed_job(self):
        plan = tw.plan(seconds=12, fps=24, render_strategy="windowed_long_video")
        source = full_shot_prompt(12).replace(
            "At 00:06.000", "[Shot 2] At 00:06.000")
        with self.assertRaisesRegex(ValueError, "只编译单一不中断 Shot"):
            tw.compile_window_prompts(source, plan)

    def test_generic_intervals_preserve_shot_preamble_for_cross_job(self):
        source = full_shot_prompt(15, step=1.0)
        windows = [
            {"start_frame": 0, "end_frame": 120},
            {"start_frame": 120, "end_frame": 240},
            {"start_frame": 240, "end_frame": 360},
        ]
        result = tw.compile_prompt_blocks(source, windows, fps=24, total_seconds=15)
        blocks = result["prompt"].split(" || ")
        self.assertEqual(len(blocks), 3)
        for block in blocks:
            self.assertIn("[Shot 1]", block)
            self.assertIn("overall_soundscape: steady wind", block)
        self.assertIn("beat 7", blocks[1])
        self.assertNotIn("beat 1 ", blocks[1])
        self.assertIn("beat 12", blocks[2])


if __name__ == "__main__":
    unittest.main()
