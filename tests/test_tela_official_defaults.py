import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


class TelaOfficialDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.profiles = json.loads((REPO / "templates/tela/profiles.json").read_text(encoding="utf-8"))
        self.template = json.loads((REPO / "templates/tela/tela-video-ref2va.json").read_text(encoding="utf-8"))

    def test_official_ref2va_sampling_block(self):
        official = self.profiles["official_defaults"]["ref2va"]
        self.assertEqual(official["sampler"], "lcm")
        self.assertEqual(official["steps"], 6)
        self.assertEqual(official["cfg"], 1.0)
        self.assertEqual(official["shift"], "6/3")
        self.assertEqual(official["knots"],
                         "1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0")
        self.assertEqual(official["lora"], "pika_h3_flex_ref2va_v1_bf16.safetensors:1.0:fold")

    def test_template_uses_official_sampling(self):
        ins = self.template["1"]["inputs"]
        self.assertEqual(ins["sampler"], "lcm")
        self.assertEqual(ins["steps"], 6)
        self.assertEqual(ins["cfg"], 1.0)
        self.assertEqual(ins["shift"], "6/3")
        self.assertEqual(ins["knots"],
                         "1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0")
        self.assertTrue(ins["lora"][0].endswith(":1.0:fold"))

    def test_official_upscaler_is_tela_not_topaz(self):
        up = self.profiles["official_defaults"]["upscaler"]
        self.assertEqual(up["route"], "relayvsr")
        self.assertEqual(up["scale"], 2.0)
        blob = json.dumps(up, ensure_ascii=False).lower()
        self.assertNotIn("topaz", blob)
        self.assertNotIn("starlight", blob)


if __name__ == "__main__":
    unittest.main()
