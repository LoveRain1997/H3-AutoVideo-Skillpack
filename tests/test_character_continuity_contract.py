"""Character visual-state and voice-identity contracts.

These are offline structural tests. They prove that the plan/context/audit can
carry the facts and that a missing binding is reported; they do not prove that
H3 actually preserves a face or a timbre. That remains an independent review
against real generations.
"""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EXAMPLE_PLAN = REPO / "examples" / "drama" / "drama-plan.example.json"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


drama = load(REPO / "tools" / "h3_rules" / "drama.py", "character_continuity_drama_t")
ctx = load(REPO / "tools" / "build_drama_job_context.py", "character_continuity_ctx_t")
voice_hash = load(REPO / "tools" / "voice_profile_hash.py", "character_continuity_hash_t")

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None


def plan() -> dict:
    return json.loads(EXAMPLE_PLAN.read_text(encoding="utf-8"))


def audit():
    return drama.Audit()


class VoiceRegistryTests(unittest.TestCase):
    def test_example_plan_has_valid_bindings(self):
        a = audit()
        by_id = drama.audit_voice_registry(plan(), a)
        self.assertIn("VOICE-001", by_id)
        self.assertEqual([], a.errors)

    def test_duplicate_base_for_same_character_and_language_is_rejected(self):
        p = plan()
        dup = copy.deepcopy(p["voice_profiles"][0])
        dup["voice_id"] = "VOICE-DUP"
        p["voice_profiles"].append(dup)
        a = audit()
        drama.audit_voice_registry(p, a)
        self.assertIn("E_VOICE_PROFILE_DUPLICATE", [e["code"] for e in a.errors])

    def test_line_without_voice_profile_is_reported(self):
        p = plan()
        p["dialogue_lines"][0].pop("voice_profile_id", None)
        a = audit()
        drama.audit_voice_registry(p, a)
        codes = [e["code"] for e in a.errors]
        self.assertIn("E_VOICE_BINDING_MISSING", codes)

    def test_voice_profile_hash_mismatch_is_reported(self):
        p = plan()
        p["voice_profiles"][0]["description_hash"] = "0" * 64
        a = audit()
        drama.audit_voice_registry(p, a)
        self.assertIn("E_VOICE_DESCRIPTION_HASH", [e["code"] for e in a.errors])

    def test_hash_tool_normalises_whitespace(self):
        self.assertEqual(voice_hash.description_hash("  a  b\n c "),
                         voice_hash.description_hash("a b c"))

    def test_hash_tool_writes_and_checks(self):
        p = plan()
        p["voice_profiles"] = [p["voice_profiles"][0]]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "plan.json"
            path.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(0, voice_hash.main([str(path), "--write"]))
            written = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(64, len(written["voice_profiles"][0]["description_hash"]))
            self.assertEqual(0, voice_hash.main([str(path), "--check"]))


class VoicePromptTests(unittest.TestCase):
    def test_fixed_description_absence_is_a_note_not_a_rewrite(self):
        p = plan()
        a = audit()
        by_id = drama.audit_voice_registry(p, a)
        line = p["dialogue_lines"][0]
        drama.audit_voice_prompt("The woman (S1) says: <d>[Chinese] 走吧。</d>",
                                 {line["line_id"]: line}, by_id, a, "S01")
        self.assertIn("N_VOICE_DESCRIPTION_ABSENT", [n["code"] for n in a.notes])
        self.assertNotIn("N_VOICE_DESCRIPTION_ABSENT", [e["code"] for e in a.errors])


class AppearanceAuditTests(unittest.TestCase):
    def _plan_with_state(self):
        p = plan()
        j1, j2 = p["scenes"][0]["jobs"][0], p["scenes"][0]["jobs"][1]
        for c in j1["handoff_out"]["characters"]:
            if c["character_id"] == "CHAR-A":
                c["appearance_state_asset_ids"] = ["AST-A-COSTUME"]
        for c in j2["handoff_in"]["characters"]:
            if c["character_id"] == "CHAR-A":
                c["appearance_state_asset_ids"] = ["AST-A-COSTUME-2"]
        return p

    def _write_assets(self, root: Path, ids=("AST-A-COSTUME", "AST-A-COSTUME-2")):
        doc = {"assets": [
            {"asset_id": aid, "owner_id": "CHAR-A", "asset_type": "costume",
             "state_key": aid.lower(), "status": "active", "approval": {"status": "approved"}}
            for aid in ids
        ]}
        path = root / "task/common/asset-registry.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(doc), encoding="utf-8")

    def test_declared_state_is_validated_and_change_without_transition_is_a_note(self):
        p = self._plan_with_state()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write_assets(root)
            a = audit()
            drama.audit_appearance_state(p, root, a)
            self.assertEqual([], a.errors)
            self.assertIn("N_APPEARANCE_STATE_CHANGE", [n["code"] for n in a.notes])

    def test_explicit_transition_explains_the_change(self):
        p = self._plan_with_state()
        p["scenes"][0]["jobs"][1]["handoff_in"]["appearance_transition"] = {
            "kind": "costume_change", "reason": "她换上了晚宴礼服"
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write_assets(root)
            a = audit()
            drama.audit_appearance_state(p, root, a)
            self.assertEqual([], a.errors)
            self.assertNotIn("N_APPEARANCE_STATE_CHANGE", [n["code"] for n in a.notes])

    def test_missing_asset_is_an_error(self):
        p = self._plan_with_state()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write_assets(root, ids=("AST-A-COSTUME",))
            a = audit()
            drama.audit_appearance_state(p, root, a)
            self.assertIn("E_APPEARANCE_STATE_MISSING", [e["code"] for e in a.errors])


class JobContextTests(unittest.TestCase):
    def _fixture(self, mutator=None, job="S03"):
        p = plan()
        p["asset_registry_ref"] = "task/common/asset-registry.json"
        if mutator:
            mutator(p)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "task/drama").mkdir(parents=True)
            (root / "task/common").mkdir(parents=True)
            (root / "task/drama/drama-plan.json").write_text(
                json.dumps(p, ensure_ascii=False), encoding="utf-8")
            (root / "task/common/asset-registry.json").write_text(json.dumps({
                "assets": [
                    {"asset_id": "AST-A-COSTUME", "owner_id": "CHAR-A",
                     "asset_type": "costume", "state_key": "costume_a",
                     "status": "active", "approval": {"status": "approved"}},
                    {"asset_id": "AST-A-COSTUME-2", "owner_id": "CHAR-A",
                     "asset_type": "costume", "state_key": "costume_b",
                     "status": "active", "approval": {"status": "approved"}},
                ]
            }), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ctx.main([str(root / "task/drama/drama-plan.json"), "--job", job])
            return rc, json.loads(buf.getvalue())

    def test_missing_line_binding_is_reported_but_profile_still_available(self):
        def mutate(p):
            p["dialogue_lines"][1].pop("voice_profile_id", None)
        rc, out = self._fixture(mutate)
        self.assertEqual(0, rc)
        self.assertIn("VOICE_PROFILE_UNBOUND",
                      [e["code"] for e in out["voice_binding_errors"]])
        self.assertIn("VOICE-002", [v["voice_id"] for v in out["voice_profiles"]])

    def test_speaker_binding_uses_the_job_speaking_order(self):
        rc, out = self._fixture()
        self.assertEqual(0, rc)
        self.assertEqual("CHAR-B", out["speaker_bindings"][0]["character_id"])
        self.assertEqual("S1", out["speaker_bindings"][0]["speaker_slot"])

    def test_appearance_state_is_compiled_with_assets(self):
        def mutate(p):
            for j in (p["scenes"][0]["jobs"][0], p["scenes"][0]["jobs"][1]):
                for side, aid in (("handoff_out", "AST-A-COSTUME"),
                                  ("handoff_in", "AST-A-COSTUME-2")):
                    for c in j[side]["characters"]:
                        if c["character_id"] == "CHAR-A":
                            c["appearance_state_asset_ids"] = [aid]
        rc, out = self._fixture(mutate, job="S02")
        self.assertEqual(0, rc)
        self.assertTrue(out["appearance_state"])
        self.assertEqual([], out["appearance_state_errors"])


@unittest.skipIf(jsonschema is None, "jsonschema not installed")
class SchemaCompatibilityTests(unittest.TestCase):
    def _validate(self, schema, doc):
        jsonschema.Draft7Validator(json.loads(
            (REPO / schema).read_text(encoding="utf-8"))).validate(doc)

    def test_example_plan_and_reference_map_still_validate(self):
        self._validate("schemas/drama-plan-v2.schema.json", plan())
        self._validate("schemas/reference-map.schema.json", json.loads(
            (REPO / "examples/multi-reference/reference-map.example.json").read_text(encoding="utf-8")))

    def test_variant_requires_variant_of_and_scope(self):
        p = plan()
        p["voice_profiles"][0]["voice_kind"] = "variant"
        with self.assertRaises(jsonschema.ValidationError):
            self._validate("schemas/drama-plan-v2.schema.json", p)

    def test_handoff_appearance_state_accepts_asset_ids(self):
        p = plan()
        p["scenes"][0]["jobs"][0]["handoff_out"]["characters"][0][
            "appearance_state_asset_ids"] = ["AST-A-COSTUME"]
        self._validate("schemas/drama-plan-v2.schema.json", p)


class DocumentationContractTests(unittest.TestCase):
    def test_reference_mapper_requires_object_dimension_time_and_forbid(self):
        text = (REPO / "skills/reference-mapper/SKILL.md").read_text(encoding="utf-8")
        for phrase in ("对象", "维度", "时间", "不继承", "effective_scope"):
            self.assertIn(phrase, text)

    def test_audio_direction_declares_fixed_voice_and_audio_reference_boundary(self):
        text = (REPO / "skills/drama-director/references/audio-direction.md").read_text(encoding="utf-8")
        for phrase in ("voice_family_id", "description_hash", "固定声线描述逐字复用",
                       "音色参考不是整段音频复制"):
            self.assertIn(phrase, text)

    def test_reviews_cover_voice_and_visual_state(self):
        c = (REPO / "skills/drama-director/reviews/character-review.md").read_text(encoding="utf-8")
        s = (REPO / "skills/drama-director/reviews/continuity-review.md").read_text(encoding="utf-8")
        self.assertIn("voice_description", c)
        self.assertIn("appearance_state_asset_ids", s)


if __name__ == "__main__":
    unittest.main()
