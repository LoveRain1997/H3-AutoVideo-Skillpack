"""Scene art channels: only the ones the Scene actually declares are asked for.

History: this check used to test all six CHANNEL_TOKENS on every Job, so a Scene
that declared lighting/colour/depth but said nothing about rain or mist still got
a note because the body had no "medium" word. The plan was never asking for it.
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


drama = load(REPO / "tools" / "h3_rules" / "drama.py", "drama_art_channels_t")

ART = {
    "lighting": "hard desk lamp from frame right, window as weak fill",
    "color": "cool grey walls against warm lamp pool",
    "depth": "medium depth, background office softens",
    "texture": "matte paper, wet window reflection",
    "mood": "late-night office, air still",
}


class DeclaredChannelTests(unittest.TestCase):
    def test_undeclared_channel_is_not_asked_for(self):
        body = "The desk lamp throws light; cool grey walls; paper on the table."
        missing = dict(drama.unrealized_channels(ART, body))
        self.assertNotIn("medium", missing,
                         "Scene never declared rain/mist — asking for it is noise")
        self.assertIn("depth", missing,
                      "Scene did declare depth but the body has no focus/depth word")

    def test_declared_and_realised_gives_nothing(self):
        art = dict(ART, mood="late-night office, rain outside")
        body = ("Hard lamp light spills across a warm palette; shallow focus; wet grain; "
                "rain on the window.")
        self.assertEqual(drama.unrealized_channels(art, body), [])

    def test_silent_scene_produces_no_channel_noise(self):
        self.assertEqual(drama.unrealized_channels({"mood": "still air"},
                                                   "Two men at a table."), [])

    def test_empty_art_direction_produces_nothing(self):
        self.assertEqual(drama.unrealized_channels({}, "Two men at a table."), [])

    def test_plan_text_travels_with_the_finding(self):
        art = {"depth": "medium depth, background softens"}
        declared = drama.declared_channels(art)
        self.assertIn("depth", declared)
        self.assertEqual(declared["depth"][1], art["depth"])
        found = drama.unrealized_channels(art, "Two men at a table.")
        self.assertEqual(found[0][0], "depth")
        self.assertIn("softens", found[0][1])


if __name__ == "__main__":
    unittest.main()
