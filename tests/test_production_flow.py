"""Offline integration of draft, proof invalidation and partial delivery."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"tools"), str(ROOT)]
import capability_engine as ce
import capability_decision as cd
import review_coverage as review
from runner import run_all as runner


class Production(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="短剧-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.task = self.root/"task"
        self.task.mkdir()
        self.cfg = self.task/"build-config.json"
        self.cfg.write_text(json.dumps(dict(mode="dance", engine="tela",
            scenes={"from":"list","list":[dict(id="A",seconds=12)]})), encoding="utf8")

    def cli(self, *args, ok=True):
        r = subprocess.run([sys.executable,"-X","utf8","-B",str(ROOT/"scripts/h3av.py"),*args],
                           capture_output=True, text=True, encoding="utf8")
        self.assertEqual(r.returncode == 0, ok, r.stdout+r.stderr)
        return r.stdout+r.stderr

    def test_output_round_trip(self):
        before = self.cfg.read_bytes()
        args = ["config","set",self.root,"output.aspect_ratio"]
        self.cli(*args,"3:4",ok=False)
        self.cli(*args,"16:9","--preview")
        self.cli("config","set",self.root,"output.megapixels","NaN",ok=False)
        self.assertEqual(before, self.cfg.read_bytes())
        self.cli(*args,"16:9")
        self.cli("config","set",self.root,"output.megapixels","1.0")
        self.assertEqual(json.loads(self.cfg.read_bytes())["output"]["megapixels"],1)
        view = json.loads(self.cli("capability","render-plan","--project",self.root))
        self.assertTrue(view["output_contract"]["aspect_ratio"].startswith("16:9"))
        self.assertEqual(len(view["output_contract"]["supported_ratios"]),3)
        cfg = json.loads(self.cfg.read_bytes())
        cfg["output"]["aspect_ratio"] = "3:4"
        self.cfg.write_text(json.dumps(cfg), encoding="utf8")
        self.assertIn("output.aspect_ratio",self.cli("capability","render-plan","--project",self.root,ok=False))

    def test_assets_before_compilation(self):
        f = self.root/"sample.txt"
        f.write_text("fixture", encoding="utf8")
        self.cli("assets","add",self.root,"--file",f,"--id","AST-A")
        index, present = ce._load_asset_index(self.root)
        self.assertTrue(present and "AST-A" in index)
        errors, _, _ = ce._check_input_assets({"inputs":{"ref":{"asset_id":"AST-A","path":"wrong"}}},
                                               self.root,index,present)
        self.assertIn("asset_path_mismatch:AST-A", errors)

    def test_partial(self):
        jobs=[{"id":"A"},{"id":"B"}]
        cfg=dict(scenes=jobs)
        with patch.object(runner,"BASE",self.root):
            full=runner.delivery_scope(cfg,jobs)
            partial=runner.delivery_scope(cfg,jobs[:1])
            self.assertEqual(full["target"],"output/merged.mp4")
            self.assertTrue(partial["target"].startswith("output/partial/"))
            self.assertEqual(partial["missing"],["B"])
            self.assertNotEqual(partial["target"],runner.delivery_scope(cfg,jobs[1:])["target"])

    def test_sync_keeps_decisions(self):
        doc = {"schema":"capability-request/v1","requests":[dict(request_id="gen",
               capability_id="execution.video_generation", necessity="hard")]}
        (self.root/cd.REQUEST).write_text(json.dumps(doc), encoding="utf8")
        decisions = self.root/cd.DECISIONS
        decisions.write_bytes(b'{"discovery_sha256":"old"}')
        self.cli("capability","sync","--project",self.root,ok=False)
        self.assertTrue((self.root/cd.DISCOVERY).exists())
        self.assertTrue((self.root/cd.RESOLUTION).exists())
        self.assertEqual(decisions.read_bytes(),b'{"discovery_sha256":"old"}')

    def test_single_pass_evidence(self):
        import tela_window_plan as tw
        host = {"gpu": dict(name="test",driver="test",total_mb=16384,free_mb=12000)}
        policy = json.loads((ROOT/"templates/tela/profiles.json").read_bytes())["vram_guidance"]["single_pass_policy"]
        samples = [dict(outcome="ok",frames=362,windows=1,free_mb=11500,elapsed_s=120),
                   dict(outcome="ok",frames=124,windows=4,free_mb=11500,elapsed_s=120)]
        with patch.object(tw, "recent", return_value=samples):
            rec = tw.advise(host, {"megapixels":1}, {"seconds":15}, {"checkpoint":"mock"}, "cli","mock",policy)
        # 15 s sits inside the ordinary single-pass ceiling, but both single_pass and
        # windowed are technically viable: resource advice must not choose for the director.
        self.assertEqual(rec["action"], "review_strategy")
        self.assertEqual(rec["options"], ["single_pass", "windowed_long_video"])
        self.assertNotIn("scene_override", rec)

    def test_isolated_import(self):
        subprocess.run([sys.executable,"-I","-X","utf8",str(ROOT/"tools/h3_rules/drama.py"),"--help"],
                       check=True,capture_output=True)
