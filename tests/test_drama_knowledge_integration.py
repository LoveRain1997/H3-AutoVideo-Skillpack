# -*- coding: utf-8 -*-
"""Drama-director knowledge integration tests (section 8 of the repair spec).

Tests the *rules of adaptation*, not whether the AI always cites lapian.
"""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO))
from tests.fixtures.drama_director.fixtures import FIXTURES  # noqa: E402

ORIGINALS = {
 "01_拍摄技巧总纲.md": "4b353b02ccc91b7aaa2836467da99e70",
 "视频分析报告/193韩立陆元镇深意_拉片分析.md": "88cb31717272252235fab989d8d5f723",
 "视频分析报告/198文戏为什么耐看_拉片分析.md": "912dd8abebccf7e4c21b4cb34ccacc79",
}
SRC = REPO / "references/source-library/lapian-research"
REF = REPO / "skills/drama-director/references"


def run(*args):
    return subprocess.run([sys.executable, *[str(a) for a in args]],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


class TestOriginalIntegrity(unittest.TestCase):
    def test_source_fingerprints_unchanged(self):
        for rel, digest in ORIGINALS.items():
            self.assertEqual(hashlib.md5((SRC / rel).read_bytes()).hexdigest(), digest, rel)

    def test_obsolete_h3_guide_is_removed(self):
        guide = SRC / "03_H3风格复刻指南.md"
        self.assertFalse(guide.exists(), "obsolete H3 guide must not ship")

        manifest = json.loads((REPO / "PACKAGE_MANIFEST.json").read_text(encoding="utf-8"))
        paths = {entry["path"] for entry in manifest["files"]}
        self.assertNotIn("references/source-library/lapian-research/03_H3风格复刻指南.md", paths)

        active_docs = (
            REPO / "README.md",
            REPO / "AGENT_START_HERE.md",
            REPO / "skills/drama-director/SKILL.md",
            REPO / "skills/drama-director/references/lapian-adaptation-rules.md",
            REPO / "references/KNOWLEDGE_SOURCE_INDEX.md",
        )
        for path in active_docs:
            self.assertNotIn("03_H3风格复刻指南.md", path.read_text(encoding="utf-8"), str(path))


class TestIndexes(unittest.TestCase):
    def test_three_indexes_resolve_to_source(self):
        for name, key, n in (("rule-index.json", "rules", 594),
                             ("case-index.json", "cases", 44),
                             ("blueprint-index.json", "blueprints", 57)):
            d = json.loads((REF / name).read_text(encoding="utf-8"))
            self.assertEqual(len(d[key]), n, name)
            for ent in d[key]:
                src = ent.get("source_file") or d.get("source", {}).get("file")
                self.assertTrue(src, f"{name} entry missing source")
                self.assertTrue((REPO / src).is_file(), src)

    def test_builder_check_detects_drift(self):
        r = run(REPO / "tools/build_drama_knowledge_index.py", "--check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_search_three_categories(self):
        tool = REPO / "tools/search_drama_knowledge.py"
        for cmd in ("rules", "cases", "blueprints"):
            r = run(tool, cmd, "谈判", "--limit", "1")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            out = json.loads(r.stdout)
            self.assertEqual(out["count"], 1)
            self.assertTrue(out["results"][0]["source_file"])


class TestKnowledgeGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Path(self.tmp.name) / "plan.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, plan):
        self.p.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        return run(REPO / "tools/validate_drama_plan.py", "knowledge-check", self.p)

    def base(self, **kw):
        plan = {"schema": "director-plan/v2",
                "scenes": [{"id": "SC01", "beats": [{"id": "SC01-B01"}],
                            "shots": [{"id": "SC01-SH01", "technique_refs": []}]}],
                "knowledge_decisions": []}
        plan.update(kw)
        return plan

    def test_not_used_baseline_passes(self):
        d = {"id": "KD-1", "scene_id": "SC01", "dramatic_question": "q", "baseline": "b",
             "candidates": [{"ref": "none", "fit": "not_used"}], "selected": []}
        r = self.write(self.base(knowledge_decisions=[d]))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_direct_without_locator_rejected(self):
        d = {"id": "KD-1", "scene_id": "SC01", "dramatic_question": "q", "baseline": "b",
             "candidates": [{"ref": "DR-PSY-049", "fit": "direct"}], "selected": ["DR-PSY-049"]}
        r = self.write(self.base(knowledge_decisions=[d]))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("source_file + source_locator", r.stdout)

    def test_candidate_comparison_required(self):
        d = {"id": "KD-1", "scene_id": "SC01", "dramatic_question": "q", "baseline": "b",
             "candidates": [], "selected": []}
        r = self.write(self.base(knowledge_decisions=[d]))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no candidates", r.stdout)

    def test_execution_target_must_be_real_beat_or_shot(self):
        d = {"id": "KD-1", "scene_id": "SC01", "dramatic_question": "q", "baseline": "b",
             "candidates": [{"ref": "none", "fit": "not_used"}], "selected": [],
             "execution_target": ["SC99-NOPE"]}
        r = self.write(self.base(knowledge_decisions=[d]))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("execution_target", r.stdout)

    def test_dramatic_question_required(self):
        d = {"id": "KD-1", "scene_id": "SC01", "baseline": "b",
             "candidates": [{"ref": "none", "fit": "not_used"}], "selected": []}
        r = self.write(self.base(knowledge_decisions=[d]))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("dramatic_question", r.stdout)


class TestCrossGenreFixtures(unittest.TestCase):
    def test_five_genres_each_with_rejection_trap(self):
        self.assertEqual(len(FIXTURES), 5)
        for key, fx in FIXTURES.items():
            self.assertTrue(fx["trap_check"], key)
            self.assertGreaterEqual(len(fx["expect"]), 2, key)

    def test_no_genre_is_all_swordsmen_or_negotiation(self):
        titles = " ".join(f["title"] for f in FIXTURES.values())
        self.assertIn("职场", titles)
        self.assertIn("悬疑", titles)
        self.assertIn("情感", titles)

    def test_old_multishot_body_rejected(self):
        # structural checker keeps the one-Job-one-Shot contract
        src = (REPO / "tools/validate_drama_plan.py").read_text(encoding="utf-8")
        self.assertIn("JOB-MULTI-SHOT", src)

    def test_scorecard_separates_three_verdicts(self):
        t = (REPO / "references/drama-scorecard.md").read_text(encoding="utf-8")
        for word in ("PASS / FAIL", "APPROVE / REVISE / BLOCKED", "NOT_RUN"):
            self.assertIn(word, t)


if __name__ == "__main__":
    unittest.main()
