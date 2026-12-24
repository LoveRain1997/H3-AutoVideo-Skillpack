import array
import math
import unittest

from runner import run_all as runner
from tools import dialogue_audio_audit as audit


def _sine(seconds, sr=16000, freq=220, amp=12000):
    return array.array(
        "h",
        [int(amp * math.sin(2 * math.pi * freq * i / sr)) for i in range(int(seconds * sr))],
    )


def _silence(seconds, sr=16000):
    return array.array("h", [0] * int(seconds * sr))


class DialogueTextMatchTests(unittest.TestCase):
    def test_complete_line_passes(self):
        row = audit.match_line("王经理，你被解雇了。", "王经理你被解雇了")
        self.assertEqual(row["status"], "PASS")
        self.assertTrue(row["final_syllable_present"])

    def test_cut_final_syllable_fails(self):
        row = audit.match_line("王经理，你被解雇了。", "王经理你被解雇")
        self.assertEqual(row["status"], "FAIL")
        self.assertEqual(row["reason"], "LAST_SYLLABLE_MISSING")
        self.assertFalse(row["final_syllable_present"])

    def test_homophone_at_line_end_still_passes(self):
        row = audit.match_line("签了它。", "签了他")
        self.assertEqual(row["status"], "PASS")

    def test_boundary_flags_speech_cut(self):
        samples = _silence(1.0) + _sine(1.0) + _silence(1.0)
        row = audit.boundary_activity(samples, 16000, 2.0)
        self.assertEqual(row["status"], "FAIL")
        self.assertEqual(row["reason"], "BOUNDARY_SPEECH_CUT")

    def test_boundary_allows_silent_tail(self):
        samples = _sine(1.0) + _silence(1.0)
        row = audit.boundary_activity(samples, 16000, 2.0)
        self.assertEqual(row["status"], "PASS")


class DeliveryTrimAudioGuardTests(unittest.TestCase):
    def test_active_tail_detected(self):
        samples = _silence(1.0) + _sine(1.0)
        row = runner.audio_tail_activity(samples, 16000, 2.0)
        self.assertTrue(row["available"])
        self.assertTrue(row["active"])

    def test_silent_tail_not_flagged(self):
        samples = _sine(1.0) + _silence(1.0)
        row = runner.audio_tail_activity(samples, 16000, 2.0)
        self.assertFalse(row["active"])

    def test_constant_music_not_flagged_as_speech_cut(self):
        samples = _sine(2.0)
        row = runner.audio_tail_activity(samples, 16000, 2.0)
        self.assertFalse(row["active"])


if __name__ == "__main__":
    unittest.main()