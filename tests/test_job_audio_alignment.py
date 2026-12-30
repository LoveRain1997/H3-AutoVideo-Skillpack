import hashlib
import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import job_audio_alignment as jaa  # noqa: E402


def _path_for_deviation(n, anchors):
    """Build a monotone DTW path whose source frame j at ref frame i follows anchors."""
    path = []
    anchors = sorted(anchors)
    for idx in range(len(anchors) - 1):
        i0, j0 = anchors[idx]
        i1, j1 = anchors[idx + 1]
        steps = max(1, i1 - i0)
        for k in range(steps):
            i = i0 + k
            j = int(round(j0 + (j1 - j0) * (k / steps)))
            path.append((i, max(0, min(n - 1, j))))
    path.append(anchors[-1])
    return path


class AlignmentMappingTests(unittest.TestCase):
    def test_confidence_gate_rejects_unreliable_alignment(self):
        alignment = {"confidence": 0.2, "matched_events": 1,
                     "reference_envelope": [0.0] * 10, "source_envelope": [0.0] * 10,
                     "path": [(i, i) for i in range(10)]}
        result = jaa.build_time_mapping(
            alignment, target_duration=1.0, source_video_duration=1.0,
            source_audio_duration=1.0, reference_audio_duration=1.0)
        self.assertEqual(result["status"], "unverified")
        self.assertTrue(any(x.startswith("low_confidence") for x in result["reasons"]))
        self.assertEqual(result["knots"], [])

    def test_uniform_fallback_below_deviation_threshold(self):
        n = 100
        alignment = {"confidence": 0.95, "matched_events": 8,
                     "reference_envelope": [0.0] * n, "source_envelope": [0.0] * n,
                     "path": [(i, i) for i in range(n)]}
        result = jaa.build_time_mapping(
            alignment, target_duration=1.0, source_video_duration=1.08,
            source_audio_duration=1.08, reference_audio_duration=1.0)
        self.assertEqual(result["status"], "aligned", result.get("reasons"))
        self.assertEqual(len(result["knots"]), 2)
        self.assertEqual(len(result["segments"]), 1)
        self.assertAlmostEqual(result["segments"][0]["speed"], 1.08, places=3)
        self.assertFalse(result["visual_review_required"])

    def test_local_deviation_generates_piecewise_monotone_mapping(self):
        n = 100
        # Ref events at 20/50/80; source events shifted later by ~0.12-0.16s
        # mid-clip, with zero deviation at both endpoints.
        anchors = [(0, 0), (18, 18), (30, 36), (50, 58), (70, 78),
                   (82, 84), (99, 99)]
        path = _path_for_deviation(n, anchors)
        alignment = {"confidence": 0.96, "matched_events": 8,
                     "reference_envelope": [0.0] * n, "source_envelope": [0.0] * n,
                     "path": path}
        result = jaa.build_time_mapping(
            alignment, target_duration=2.0, source_video_duration=2.0,
            source_audio_duration=2.0, reference_audio_duration=2.0,
            min_speed=0.75, max_speed=1.15, knot_seconds=0.2)
        self.assertEqual(result["status"], "aligned", result.get("reasons"))
        self.assertGreater(len(result["knots"]), 2)
        self.assertTrue(result["speed_max"] > 1.0)
        prev_t = prev_s = -1.0
        for knot in result["knots"]:
            self.assertGreater(knot["target"], prev_t)
            self.assertGreater(knot["source"], prev_s)
            prev_t, prev_s = knot["target"], knot["source"]
        self.assertAlmostEqual(result["knots"][0]["target"], 0.0)
        self.assertAlmostEqual(result["knots"][-1]["source"], 2.0)

    def test_speed_out_of_range_needs_review_without_rendering(self):
        alignment = {"confidence": 0.95, "matched_events": 8,
                     "reference_envelope": [0.0] * 100, "source_envelope": [0.0] * 100,
                     "path": [(i, i) for i in range(100)]}
        result = jaa.build_time_mapping(
            alignment, target_duration=1.0, source_video_duration=2.0,
            source_audio_duration=2.0, reference_audio_duration=1.0)
        self.assertEqual(result["status"], "needs_review")
        self.assertTrue(any(x.startswith("speed_out_of_range") for x in result["reasons"]))

    def test_offset_and_grid_tail_are_not_uniformly_stretched(self):
        beats = [10.0 if i in (8, 23, 40) else 0.0 for i in range(50)]
        alignment = jaa.dtw_align_onsets(beats, beats)
        self.assertEqual(alignment["matched_events"], 3)
        self.assertEqual(alignment["independent_events"], 3)
        alignment.update(reference_envelope=beats, source_envelope=beats)
        args = dict(target_duration=1, source_video_duration=1.4, source_audio_duration=1,
                    reference_audio_duration=1)
        result = jaa.build_time_mapping(alignment, audio_offset=.1, **args)
        self.assertEqual(result["trim_start"], .1)
        self.assertAlmostEqual(result["trailing_video"], .3)
        self.assertAlmostEqual(result["segments"][0]["speed"], 1)
        self.assertNotEqual(jaa.build_time_mapping(alignment, audio_offset=-.2, **args)["status"], "aligned")
        alignment["independent_events"] = 1
        self.assertIn("insufficient_independent_onsets", jaa.build_time_mapping(alignment, **args)["reasons"])

    def test_retime_filter_is_built_from_inverse_mapping(self):
        mapping = {"status": "aligned", "knots": [
            {"target": 0.0, "source": 0.0},
            {"target": 1.0, "source": 0.8},
            {"target": 2.0, "source": 2.0},
        ]}
        expr = jaa._retime_filter(mapping, 24)
        self.assertIn("setpts=", expr)
        self.assertIn("if(lt(T,", expr)
        self.assertIn("fps=24", expr)

    def test_abnormal_mapping_inputs_are_rejected_not_silently_rendered(self):
        n = 10
        good = {"confidence": 0.95, "matched_events": 2,
                "reference_envelope": [0.0] * n, "source_envelope": [0.0] * n,
                "path": [(i, i) for i in range(n)]}
        base = dict(target_duration=1.0, source_video_duration=1.0,
                    source_audio_duration=1.0, reference_audio_duration=1.0)
        for bad in (float("nan"), float("inf"), 0.0, -1.0):
            result = jaa.build_time_mapping(good, **{**base, "target_duration": bad})
            self.assertEqual(result["status"], "unverified")
            self.assertIn("invalid_media_duration", result["reasons"])
        nan_conf = {**good, "confidence": float("nan")}
        result = jaa.build_time_mapping(nan_conf, **base)
        self.assertEqual(result["status"], "unverified")
        self.assertIn("invalid_confidence", result["reasons"])
        bad_path = {**good, "path": [(0, 0), (2, 2), (1, 5), (9, 9)]}
        result = jaa.build_time_mapping(bad_path, **base)
        self.assertEqual(result["status"], "unverified")
        self.assertIn("invalid_alignment_path", result["reasons"])
        bad_end = {**good, "path": [(0, 0), (9, 8)]}
        result = jaa.build_time_mapping(bad_end, **base)
        self.assertIn("invalid_alignment_path", result["reasons"])
        bad_param = jaa.build_time_mapping(
            good, **{**base, "min_speed": 1.2, "max_speed": 1.1})
        self.assertEqual(bad_param["status"], "unverified")
        self.assertIn("invalid_parameters", bad_param["reasons"])

    def test_dtw_bad_parameters_and_short_envelopes_are_safe(self):
        short = jaa.dtw_align_onsets([0.0] * 3, [0.0] * 3)
        self.assertEqual(short["confidence"], 0.0)
        self.assertEqual(short["path"], [])
        with self.assertRaises(ValueError):
            jaa.dtw_align_onsets([0.0] * 10, [0.0] * 10, fs=0)
        with self.assertRaises(ValueError):
            jaa.dtw_align_onsets([0.0] * 10, [0.0] * 10, max_band_ratio=-1)
        with self.assertRaises(ValueError):
            jaa.dtw_align_onsets([0.0, float("nan")] + [0.0] * 8, [0.0] * 10)

    def test_retime_filter_rejects_non_monotone_or_non_origin_knots(self):
        bad_maps = [
            [{"target": 0.0, "source": 0.0}, {"target": 2.0, "source": 1.0},
             {"target": 1.0, "source": 2.0}],
            [{"target": 0.0, "source": 0.1}, {"target": 1.0, "source": 1.0}],
            [{"target": 0.0, "source": 0.0}, {"target": 1.0, "source": 1.0},
             {"target": 2.0, "source": 1.0}],
        ]
        for knots in bad_maps:
            with self.assertRaises(ValueError):
                jaa._retime_filter({"knots": knots}, 24)
        with self.assertRaises(ValueError):
            jaa._retime_filter({"knots": [
                {"target": 0.0, "source": 0.0},
                {"target": 1.0, "source": 1.0}]}, 0)


def _write_beated_wav(path, seconds=1.0, sr=16000):
    frames = []
    beat_times = (0.2, 0.5, 0.8)
    for i in range(int(seconds * sr)):
        t = i / sr
        value = 0.0
        for beat in beat_times:
            dt = t - beat
            if 0 <= dt < 0.12:
                value += 0.7 * math.sin(2 * math.pi * 220 * dt) * math.exp(-dt * 18)
        frames.append(int(max(-1.0, min(1.0, value)) * 32767))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sr)
        wav.writeframes(struct.pack("<" + "h" * len(frames), *frames))


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
class AlignmentRenderTests(unittest.TestCase):
    def test_align_and_retime_job_preserves_raw_and_writes_record(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref = root / "ref.wav"
            _write_beated_wav(ref)
            raw = root / "raw.mp4"
            subprocess.run([
                "ffmpeg", "-v", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=s=64x64:r=24:d=1.25",
                "-i", str(ref),
                "-frames:v", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-t", "1.25", str(raw),
            ], check=True, capture_output=True, text=True)
            before = _sha(raw)
            out = root / "aligned" / "J01.mp4"
            record = root / "alignment" / "J01.json"
            rec = jaa.align_and_retime_job(
                raw, ref, out, target_frames=27, fps=24,
                record_path=record, job_id="J01")
            self.assertEqual(rec["alignment"]["status"], "aligned", rec)
            self.assertEqual(rec["retiming"]["output_frames"], 27)
            self.assertTrue(out.is_file())
            self.assertEqual(jaa.probe_video(out)["frames"], 27)
            self.assertEqual(_sha(raw), before)
            saved = json.loads(record.read_text(encoding="utf-8"))
            self.assertEqual(saved["job_id"], "J01")
            self.assertEqual(saved["retiming"]["mode"], "piecewise_smooth")
            self.assertTrue(saved["output_sha256"])
            self.assertTrue(saved["source_video_sha256"])

    def test_native_tail_and_speed_changes_use_actual_stream_clock(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref, raw = root / "test.wav", root / "raw.mp4"
            _write_beated_wav(ref)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            "testsrc2=s=64x64:r=24:d=1.5", "-i", str(ref),
                            "-c:v", "libx264", "-c:a", "aac", str(raw)], check=True)
            for frames in (22, 24, 27):
                out = root / f"{frames}.mp4"
                rec = jaa.align_and_retime_job(raw, ref, out, target_frames=frames, fps=24)
                self.assertEqual(rec["alignment"]["status"], "aligned", rec["alignment"])
                self.assertAlmostEqual(rec["retiming"]["trailing_video"], .5, places=2)
                self.assertEqual(jaa.probe_video(out)["frames"], frames)
            silent = root / "silent.wav"
            with wave.open(str(silent), "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", ""))
                wav.writeframes(bytes(32000))
            failed = root / "unverified.mp4"
            rec = jaa.align_and_retime_job(raw, silent, failed, target_frames=24, fps=24)
            self.assertNotEqual(rec["alignment"]["status"], "aligned")
            self.assertFalse(failed.exists())

    def test_missing_audio_keeps_raw_and_records_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref = root / "ref.wav"
            _write_beated_wav(ref)
            raw = root / "raw.mp4"
            subprocess.run([
                "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                "-i", "testsrc2=s=64x64:r=24:d=0.2", "-c:v", "libx264",
                "-pix_fmt", "yuv420p", str(raw),
            ], check=True, capture_output=True, text=True)
            out = root / "aligned.mp4"
            rec = jaa.align_and_retime_job(raw, ref, out, target_frames=12, fps=24)
            self.assertEqual(rec["alignment"]["status"], "error")
            self.assertFalse(out.exists())
            self.assertTrue(rec["alignment"].get("error"))


if __name__ == "__main__":
    unittest.main()
