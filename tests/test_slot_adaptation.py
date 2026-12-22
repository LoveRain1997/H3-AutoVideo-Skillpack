"""Capacity short of the need is met by widening the workflow, never by dropping continuity."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import expand_workflow_image_slots as ew


ONE_SLOT = {"1": {"class_type": "MiniMaxH3ReferenceToVideo",
                  "inputs": {"ref_images.ref_image_0": ["2", 0], "prompt": "x"}},
            "2": {"class_type": "LoadImage", "inputs": {"image": "person.png"}}}


class SlotAdaptationTests(unittest.TestCase):
    def test_expand_adds_wired_loaders_without_touching_the_source(self):
        doc, added = ew.expand_workflow(ONE_SLOT, 2)
        self.assertEqual(added, 2)
        node, indices = ew.wired_slots(doc)
        self.assertEqual(indices, [0, 1, 2])
        for i in (1, 2):
            loader = doc[node["inputs"][f"ref_images.ref_image_{i}"][0]]
            self.assertEqual(loader["class_type"], "LoadImage")
            self.assertEqual(loader["inputs"]["image"], f"ref_image_{i}.png")
        self.assertEqual(ew.wired_slots(ONE_SLOT)[1], [0])
        with self.assertRaises(ValueError):
            ew.expand_workflow(ONE_SLOT, 0)
        with self.assertRaises(ValueError):
            ew.expand_workflow({"1": {"class_type": "Other", "inputs": {}}}, 1)

    def test_advice_names_the_legal_adaptation_and_never_dropping_inputs(self):
        comfy = ew.expansion_advice(ONE_SLOT, "comfyui", 4, 1)
        self.assertIn("--add 3", comfy)
        self.assertIn("dropping a continuity input to fit is not a fix", comfy)
        tela = ew.expansion_advice(ONE_SLOT, "tela", 4, 1)
        self.assertIn("fixed by the engine template", tela)
        self.assertNotIn("--add", tela)
        over = ew.expansion_advice(ONE_SLOT, "comfyui", 12, 9)
        self.assertIn("exceed the MiniMaxH3ReferenceToVideo maximum of 9", over)
        self.assertIn("cannot take more pictures", ew.expansion_advice({}, "comfyui", 4, 0))


if __name__ == "__main__":
    unittest.main()
