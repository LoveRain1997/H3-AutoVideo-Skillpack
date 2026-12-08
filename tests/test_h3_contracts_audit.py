"""Deep H3 contract audit regressions against the 2026-12-08 review.

The 19-segment case is registered as a Dance Prompt Regression Case (not a
short-drama case). The case is owned by another workflow and may be repaired
over time, so tests assert the auditor's DECISIONS are correct on controlled
fixtures; the real-case test asserts a self-consistent report on the current
file, not that old defects must still exist.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CASE = Path("D:/Users/Administrator/StudioProjects/2026-12-silver-fairy-moonlit-dance-mv")
MERGED = CASE / "全部提示词合并.md"

spec = importlib.util.spec_from_file_location("audit_h3_contracts", REPO / "tools" / "audit_h3_contracts.py")
A = importlib.util.module_from_spec(spec)
sys.modules["audit_h3_contracts"] = A
spec.loader.exec_module(A)


FIELDS = """subject_definitions:

<Subject 1>: a dancer in <Picture 1>.

detailed_description:
[Shot 1]
CHOREOGRAPHY (chain C10) — 0.20s to 5.00s.
"""


def run(text: str):
    rep = A.Report()
    facts = A.audit_segments([("SEG01", text)], rep)
    return rep, facts


def codes(items):
    return {e["code"] for e in items}


def test_bare_chain_id_is_blocked():
    rep, _ = run(FIELDS)
    assert {"E_CHAIN_REF_MISSING", "E_ADAPTATION_MISSING"} <= codes(rep.errors)


def test_full_chain_reference_from_real_library_passes():
    lib_ids, ver = A.load_library_ids()
    real = sorted(lib_ids)[0]
    text = FIELDS.replace("(chain C10)", f"(chain {real})") + f"""
Chain Reference:
  library: dance-motion-chain-library
  version: {ver or 'Rev2'}
  chain_id: {real}
  chain_name: sample-real-chain
  source: references/source-library/dance-motion-chain-h3-Rev1.14.md #{real}
Adaptation:
  retained: weight transfer
  modified: tempo
  duration_mapping: 0.20s-5.00s
"""
    rep, facts = run(text)
    assert not codes(rep.errors), rep.errors
    assert real in facts["chain_ids"]


def test_invented_chain_id_is_blocked():
    text = FIELDS + """
Chain Reference:
  library: dance-motion-chain-library
  version: Rev2
  chain_id: D999
  chain_name: invented-not-in-library
  source: none
Adaptation:
  retained: x
  modified: y
  duration_mapping: z
"""
    rep, _ = run(text)
    assert "E_CHAIN_ID_NOT_IN_LIBRARY" in codes(rep.errors)


def test_recovery_exit_conflict_is_blocked():
    text = FIELDS + """
Recovery: the hip returns toward centre, the weight evens out.
SEGMENT ENDING / EXIT STATE: Twisted line held, right hand pointing diagonally up, weight on the left foot.
"""
    rep, _ = run(text)
    assert "E_RECOVERY_EXIT_CONFLICT" in codes(rep.errors)


def test_consistent_recovery_exit_passes():
    text = FIELDS + """
Recovery: the sleeves settle, the diagonal stays held, weight on the left foot.
SEGMENT ENDING / EXIT STATE: Twisted line held: right hand pointing diagonally up, weight on the left foot.
"""
    rep, _ = run(text)
    assert "E_RECOVERY_EXIT_CONFLICT" not in codes(rep.errors)


def test_hero_spin_alias_is_blocked():
    rep, _ = run(FIELDS + "\nThe hero burst: three or four fast flat turns.\n")
    assert "E_HERO_SPIN_ALIAS" in codes(rep.errors)
    assert "E_MOTION_COUNT_VAGUE" in codes(rep.errors)


def test_behind_shoulder_lens_eye_conflict_is_blocked():
    text = FIELDS + """
Camera: a lens at her waist height behind her right shoulder.
The eyes stay above the sleeve edge and find the lens early.
"""
    rep, _ = run(text)
    assert "E_CAMERA_VIEWPOINT_CONFLICT" in codes(rep.errors)


def test_audio_unbound_is_blocked():
    text = FIELDS + """retention_analysis:
<Audio 1> runs from 0.00s to 5.00s.
non_diegetic_music:
The supplied audio slice is used exactly as delivered.
"""
    rep, _ = run(text)
    assert "E_AUDIO_UNBOUND" in codes(rep.errors)


def test_field_contract_missing_is_blocked():
    rep, _ = run("summary: a dancer moves.\n")
    assert "E_FIELD_CONTRACT" in codes(rep.errors)


def test_real_case_report_is_self_consistent():
    """The case may be repaired by another workflow - assert a live, coherent audit."""
    if not MERGED.is_file():
        pytest.skip("merged case file not present")
    rep = A.Report()
    facts = A.audit(CASE, [], MERGED, rep)
    assert facts["segments"] == 19
    assert facts["library_ids_found"] > 0
    assert facts["library_version"]
    for e in rep.errors:
        assert e["path"].startswith("SEG")
        assert e["code"].startswith(("E_CHAIN", "E_ADAPTATION", "E_RECOVERY", "E_HERO",
                                     "E_CAMERA", "E_MOTION", "E_AUDIO", "E_FIELD"))
    for w in rep.warnings:
        assert w["code"].startswith(("W_SFX", "W_TIME", "W_CAPABILITY", "W_STATE",
                                     "W_ENTRY", "W_PICTURE"))
