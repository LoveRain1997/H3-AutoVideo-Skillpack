# -*- coding: utf-8 -*-
"""Shot-First / Motion Unit / Editorial Sovereignty execution-chain tests.

Each test inspects real generation mappings, per-Job prompt/reference bindings and
rendered final timeline media via FFmpeg. Nothing is asserted by keyword PASS alone.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import edit_plan as ed  # noqa: E402
import generation_units as gu  # noqa: E402
import dance_jobs as dj  # noqa: E402
import source_timeline as st  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "media tools")
class ShotFirstProductionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "task/edit").mkdir(parents=True)
        (self.root / "task/audio_cuts").mkdir(parents=True)
        (self.root / "prompts").mkdir(parents=True)
        (self.root / "refs").mkdir(parents=True)

    def make_clip(self, name, frames, color="blue", with_audio=False):
        rel = f"{name}.mp4"
        dur = frames / 24.0
        cmd = ["-f", "lavfi", "-i", f"color={color}:size=64x64:r=24:d={dur:.6f}"]
        if with_audio:
            freq = 330 if color in ("blue", "0x2255CC") else 550
            cmd += ["-f", "lavfi", "-i", f"sine=frequency={freq}:duration={dur:.6f}", "-c:a", "aac"]
        cmd += ["-c:v", "libx264", "-r", "24", "-pix_fmt", "yuv420p", str(self.root / rel)]
        ed.audio.ff(*cmd)
        return {"id": name, "file": rel}

    def make_audio(self, rel, seconds):
        ed.audio.ff("-f", "lavfi", "-i", f"sine=frequency=220:duration={seconds}",
                    "-ar", "48000", "-ac", "2", str(self.root / rel))
        return rel

    def save_project(self, mode, scenes, merged_file=None):
        proj = {"mode": mode, "output": {"fps": 24}, "scenes": scenes}
        if merged_file:
            proj["merged_file"] = merged_file
        (self.root / "project.json").write_text(json.dumps(proj), encoding="utf-8")

    def save_edl(self, plan):
        (self.root / ed.PLAN).write_text(json.dumps(plan), encoding="utf-8")

    def render_and_verify(self):
        spec = ed.compile_plan(self.root)
        ed.render(self.root, spec)
        res = ed.verify(self.root, spec)
        return spec, res

    def test_01_8s_dense_pv_uses_13_independent_material_jobs(self):
        counts = [8, 12, 16, 20, 24, 10, 16, 14, 14, 18, 12, 14, 14]
        self.assertEqual(sum(counts), 192)
        colors = ["red", "blue", "green", "yellow", "purple", "cyan", "orange",
                  "magenta", "brown", "gray", "pink", "lime", "navy"]
        scenes = [self.make_clip(f"G{i:02d}", 60, color=colors[i - 1]) for i in range(1, 14)]
        master_rel = self.make_audio("master_music.wav", 10.0)
        self.save_project("dance", scenes, merged_file=master_rel)

        # Storyboard: each material job is one independent 2.5s segment (one shot per job).
        board = {
            "segments": [
                {
                    "id": f"SEG{i:02d}", "seconds": 2.5,
                    "shots": [{"id": f"PV_S{i:02d}", "start": 0.0, "end": 2.5, "motion_refs": []}],
                }
                for i in range(1, 14)
            ]
        }
        jobs_desc = []
        for i, seg in enumerate(board["segments"], 1):
            seg["jobs"] = [{"id": f"SEG{i:02d}-J01", "shots": [seg["shots"][0]["id"]]}]
        djobs = dj.jobs_for_storyboard(board)
        self.assertEqual(len(djobs), 13)
        for i, jb in enumerate(djobs, 1):
            self.assertEqual(jb["shot_ids"], [f"PV_S{i:02d}"])
            self.assertAlmostEqual(jb["seconds"], 2.5, places=3)

        # EDL picks only the good interval out of each 2.5s material (skipping 18 frames = 0.75s).
        cuts = []
        cursor = 0
        for i, n in enumerate(counts, 1):
            cuts.append({"cut_id": f"C{i:02d}", "source_job": f"G{i:02d}",
                         "in_frame": 18, "out_frame": 18 + n})
            self.assertEqual(n, cuts[-1]["out_frame"] - cuts[-1]["in_frame"])
            cursor += n
        self.save_edl({"audio": "master", "master_audio": master_rel, "cuts": cuts})
        spec, res = self.render_and_verify()
        self.assertEqual(spec["frames"], 192)
        self.assertEqual(res["frames"], 192)
        self.assertEqual([c["at"] for c in spec["cuts"]],
                         [sum(counts[:k]) for k in range(13)])
        self.assertAlmostEqual(float(res["streams"][0]["duration"]), 8.0, delta=0.05)

    def test_02_continuous_foot_to_face_stays_single_shot_single_job(self):
        scenes = [self.make_clip("TILT_UP", 96, color="teal")]
        self.save_project("drama", scenes)
        board = {"segments": [{"id": "SEG01", "seconds": 4.0, "shots": [
            {"id": "SH_FOOT_FACE", "start": 0.0, "end": 4.0, "motion_refs": []}]}]}
        board["segments"][0]["jobs"] = [{"id": "SEG01-J01", "shots": ["SH_FOOT_FACE"]}]
        djobs = dj.jobs_for_storyboard(board)
        self.assertEqual(len(djobs), 1)
        gmap = gu.compile_dance_board(board, djobs)
        self.assertEqual(len(gmap["shots"]), 1)
        self.assertEqual(gmap["shots"][0]["shot_id"], "SH_FOOT_FACE")
        self.assertEqual(gmap["shots"][0]["generation_units"][0]["jobs"][0]["job_id"], "SEG01-J01")
        self.assertTrue(gmap["shots"][0]["generation_units"][0]["jobs"][0]["covers_unit"])

        self.save_edl({"audio": "silent", "cuts": [
            {"cut_id": "C01", "source_job": "TILT_UP", "in_frame": 0, "out_frame": 96}]})
        spec, res = self.render_and_verify()
        self.assertEqual(len(spec["cuts"]), 1)
        self.assertEqual(res["frames"], 96)
        self.assertEqual(res["cut_facts"], [])

    def test_03_12s_continuous_orbit_not_mechanically_cut_to_5s(self):
        scenes = [self.make_clip("ORBIT_12S", 288, color="indigo")]
        self.save_project("drama", scenes)
        board = {"segments": [{"id": "SEG01", "seconds": 12.0,
                               "render_strategy": "windowed_long_video",
                               "shots": [{"id": "S_ORBIT", "start": 0.0, "end": 12.0, "motion_refs": []}],
                               "jobs": [{"id": "SEG01-J01", "shots": ["S_ORBIT"]}]}]}
        djobs = dj.jobs_for_storyboard(board)
        self.assertEqual(len(djobs), 1)
        self.assertEqual(djobs[0]["shot_ids"], ["S_ORBIT"])
        self.assertAlmostEqual(djobs[0]["seconds"], 12.0, places=3)
        self.save_edl({"audio": "silent", "cuts": [
            {"cut_id": "C01", "source_job": "ORBIT_12S", "in_frame": 0, "out_frame": 288}]})
        spec, res = self.render_and_verify()
        self.assertEqual(res["frames"], 288)
        self.assertEqual(len(spec["cuts"]), 1)

    def test_04_03s_flash_shot_cut_from_25s_material_at_exact_timeline_slot(self):
        scenes = [self.make_clip("PRE", 60, "red"), self.make_clip("EYE", 60, "white"),
                  self.make_clip("POST", 60, "blue")]
        self.save_project("dance", scenes)
        master = self.make_audio("master.wav", 6.0)
        # EYE final length 7 frames (~0.29s) taken from 20..27 of 60 generated frames.
        self.save_edl({"audio": "master", "master_audio": master, "cuts": [
            {"cut_id": "C1", "source_job": "PRE", "in_frame": 0, "out_frame": 48},
            {"cut_id": "C2", "source_job": "EYE", "in_frame": 20, "out_frame": 27},
            {"cut_id": "C3", "source_job": "POST", "in_frame": 12, "out_frame": 60},
        ]})
        spec, res = self.render_and_verify()
        self.assertEqual([(c["job"], c["start"], c["end"], c["at"]) for c in spec["cuts"]],
                         [("PRE", 0, 48, 0), ("EYE", 20, 27, 48), ("POST", 12, 60, 55)])
        self.assertEqual(res["frames"], 103)

    def test_05_drama_shot_reverse_shot_independent_jobs_native_audio_and_lipsync_guard(self):
        scenes = [self.make_clip("SPK_A", 60, "blue", with_audio=True),
                  self.make_clip("SPK_B", 60, "red", with_audio=True)]
        self.save_project("drama", scenes)
        # Reverse shots interleaved: A-B-A-B using non-overlapping takes of the two Jobs.
        self.save_edl({"audio": "native", "cuts": [
            {"cut_id": "K1", "source_job": "SPK_A", "in_frame": 0, "out_frame": 24},
            {"cut_id": "K2", "source_job": "SPK_B", "in_frame": 0, "out_frame": 24},
            {"cut_id": "K3", "source_job": "SPK_A", "in_frame": 24, "out_frame": 48},
            {"cut_id": "K4", "source_job": "SPK_B", "in_frame": 24, "out_frame": 48},
        ]})
        spec, res = self.render_and_verify()
        self.assertEqual(res["frames"], 96)
        self.assertEqual([c["job"] for c in spec["cuts"]], ["SPK_A", "SPK_B", "SPK_A", "SPK_B"])
        self.assertEqual(len(res["cut_facts"]), 3)
        self.assertTrue(all(cf["rms_before"] > 0 and cf["rms_after"] > 0 for cf in res["cut_facts"]))

        # Speed change on native-audio dialogue is refused (protects lip sync).
        plan = json.loads((self.root / ed.PLAN).read_text(encoding="utf-8"))
        plan["cuts"][0]["speed"] = 0.5
        self.save_edl(plan)
        with self.assertRaises(ValueError):
            ed.compile_plan(self.root)

    def test_06_continuous_dance_plus_insert_shots_with_master_music(self):
        scenes = [self.make_clip("DANCE_LONG", 144, "green"), self.make_clip("INSERT_HAND", 60, "gold")]
        master = self.make_audio("music_master.wav", 8.0)
        self.save_project("dance", scenes, merged_file=master)
        self.save_edl({"audio": "master", "cuts": [
            {"cut_id": "D1", "source_job": "DANCE_LONG", "in_frame": 0, "out_frame": 60},
            {"cut_id": "I1", "source_job": "INSERT_HAND", "in_frame": 20, "out_frame": 32},
            {"cut_id": "D2", "source_job": "DANCE_LONG", "in_frame": 60, "out_frame": 144},
        ]})
        spec, res = self.render_and_verify()
        # Same continuous dance material resumes after insert cut; master music clock is continuous.
        self.assertEqual(spec["cuts"][2]["start"], 60)
        self.assertEqual(spec["cuts"][2]["at"], 72)
        self.assertEqual(spec["frames"], 156)
        self.assertEqual(res["frames"], 156)
        self.assertEqual(spec["audio"], "master")
        self.assertEqual(spec["audio_source"]["file"], "music_master.wav")

    def test_07_remake_uses_source_cuts_director_recut_edl_and_material_bindings(self):
        scenes = [self.make_clip("R1", 60, "red"), self.make_clip("R2", 60, "blue"),
                  self.make_clip("R3", 60, "yellow")]
        self.save_project("motion_transfer", scenes)
        # Director re-cuts order R3 -> R1(partial) -> R2(partial), not one-to-one source segments.
        self.save_edl({"audio": "silent", "cuts": [
            {"cut_id": "M1", "source_job": "R3", "in_frame": 4, "out_frame": 28},
            {"cut_id": "M2", "source_job": "R1", "in_frame": 10, "out_frame": 31},
            {"cut_id": "M3", "source_job": "R2", "in_frame": 20, "out_frame": 40},
        ]})
        spec, res = self.render_and_verify()
        self.assertEqual(res["frames"], 65)
        self.assertEqual([c["job"] for c in spec["cuts"]], ["R3", "R1", "R2"])

        # Execution mapping & scoped reference bindings + per-Job prompt hashes.
        for jid, txt in (("R1", "refine close-up turn"), ("R2", "low-angle push"),
                         ("R3", "wide orbit burst")):
            (self.root / f"prompts/{jid.lower()}.md").write_text(txt, encoding="utf-8")
        (self.root / "refs/shared_id.png").write_bytes(b"PNG-SHARED")
        (self.root / "refs/r3_motion.png").write_bytes(b"PNG-R3-SPECIFIC")
        (self.root / "task/reference-map.json").write_text(json.dumps({"references": [
            {"id": "ID", "file": "refs/shared_id.png", "scopes": ["*"]},
            {"id": "R3_MOTION", "file": "refs/r3_motion.png", "scopes": ["R3"]},
        ]}), encoding="utf-8")
        spec_src = {"authority_policy": {"cuts": "recut"}, "sources": [{
            "source_id": "V01", "fps": 24,
            "shots": [{"shot_id": "SRC1", "start": 0.0, "end": 3.0, "kind": "micro_cut"},
                      {"shot_id": "SRC2", "start": 3.0, "end": 5.5, "kind": "micro_cut"},
                      {"shot_id": "SRC3", "start": 5.5, "end": 8.0, "kind": "micro_cut"}],
        }]}
        transfer = {
            "output": {"fps": 24},
            "segments": [
                {"id": "R3", "source": "V01", "start": 5.5, "end": 8.0, "prompt_file": "prompts/r3.md"},
                {"id": "R1", "source": "V01", "start": 0.0, "end": 3.0, "prompt_file": "prompts/r1.md"},
                {"id": "R2", "source": "V01", "start": 3.0, "end": 5.5, "prompt_file": "prompts/r2.md"},
            ],
        }
        plan = st.compile_execution_plan(spec_src, transfer, root=self.root)
        jobs = {j["job_id"]: j for j in plan["jobs"]}
        self.assertEqual([j["job_id"] for j in plan["jobs"]], ["R3", "R1", "R2"])
        self.assertTrue(all(j["generation_unit"] == "director_recut" for j in plan["jobs"]))
        mats_r3 = {m["ref_id"]: m["sha256"] for m in jobs["R3"]["materials"]}
        mats_r1 = {m["ref_id"] for m in jobs["R1"]["materials"]}
        self.assertIn("R3_MOTION", mats_r3)
        self.assertNotIn("R3_MOTION", mats_r1)
        self.assertEqual(mats_r3["R3_MOTION"], sha(self.root / "refs/r3_motion.png"))
        self.assertNotEqual(jobs["R1"]["prompt_sha256"], jobs["R3"]["prompt_sha256"])

    def test_08_speed_remap_route_and_native_multi_shot_active_choice(self):
        # D route: independent 2.5s material + post non-linear/constant speed change with master audio.
        scenes = [self.make_clip("B_MAT", 60, "purple")]
        master = self.make_audio("d_master.wav", 8.0)
        self.save_project("dance", scenes, merged_file=master)
        # Take 30 frames and slow to speed=0.5 -> 15 output frames; take 12 frames and speed=2.0 -> 24 output frames.
        self.save_edl({"audio": "master", "cuts": [
            {"cut_id": "S1", "source_job": "B_MAT", "in_frame": 10, "out_frame": 40, "speed": 0.5},
            {"cut_id": "S2", "source_job": "B_MAT", "in_frame": 44, "out_frame": 56, "speed": 2.0},
        ]})
        spec, res = self.render_and_verify()
        self.assertEqual([c["out_frames"] for c in spec["cuts"]], [15, 24])
        self.assertEqual(spec["frames"], 39)
        self.assertEqual(res["frames"], 39)
        self.assertEqual(spec["cuts"][1]["at"], 15)

        # Native multi-shot generation (--shots) remains an actively selectable route:
        # one Job covering two Shots maps both Shots' GUs to that Job.
        plan = {"scenes": [{
            "scene_id": "SC1",
            "jobs": [{"job_id": "J_MULTI", "scene_time_range": [0.0, 5.0]}],
            "shots": [
                {"shot_id": "SH_A", "scene_start": 0.0, "scene_end": 2.0},
                {"shot_id": "SH_B", "scene_start": 2.0, "scene_end": 5.0},
            ],
        }]}
        gmap = gu.compile_drama_plan(plan)
        bound_job_ids = {
            j["job_id"]
            for s in gmap["shots"] for u in s["generation_units"] for j in u["jobs"]
        }
        self.assertEqual(bound_job_ids, {"J_MULTI"})
        self.assertEqual([s["shot_id"] for s in gmap["shots"]], ["SH_A", "SH_B"])


if __name__ == "__main__":
    unittest.main()
