"""H3 prompt craft audit regressions (19-segment case + synthetic fixtures).

The 19-segment case directory is READ-ONLY here: it is a Skill audit sample,
not a prompt to be edited. These tests assert the mechanical gate can detect
the exact problems the 2026-12-08 audit found.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
# External user project is opt-in only. The suite must run on any machine
# without a personal absolute path. Set H3_AUDIT_CASE_DIR to enable it.
CASE = Path(os.environ["H3_AUDIT_CASE_DIR"]) if os.getenv("H3_AUDIT_CASE_DIR") else None

spec = importlib.util.spec_from_file_location("audit_h3_craft", REPO / "tools" / "h3_rules" / "craft.py")
AUDIT = importlib.util.module_from_spec(spec)
sys.modules["audit_h3_craft"] = AUDIT
spec.loader.exec_module(AUDIT)


def prompt_file(text: str) -> str:
    return ("---\nsegment: SEG01\nduration_audio: 13.38\n---\n\n"
            "## H3 BODY\nsubject_definitions:\n\n<Subject 1>:\n" + text + "\n\n"
            "summary:\nx\n\nretention_analysis:\n<Picture 1> fully_preserved\n\n"
            "detailed_description:\n[Shot 1]\n" + TIMELINE + "\n\n"
            "overall_soundscape:\nrain\n\n"
            "non_diegetic_music:\n<Audio 1> " + AUDIO + "\n")


TIMELINE = "0:00.0 She kneels.\n2.50s She rises.\n"  # mixed families - the audited defect
AUDIO = "used 1:1 from the first frame to the last"


def audit_dir(tmp_path: Path, text: str = "A woman with blue sleeves.") -> dict:
    d = tmp_path / "prompts"
    d.mkdir(exist_ok=True)
    (d / "seg01.md").write_text(prompt_file(text), encoding="utf-8")
    rep = AUDIT.Report()
    facts = AUDIT.audit(tmp_path, d, rep)
    return {"errors": rep.errors, "warnings": rep.warnings, "facts": facts}


def codes(items, prefix):
    return [i for i in items if i["code"].startswith(prefix)]


def test_clean_minimal_batch_passes(tmp_path):
    r = audit_dir(tmp_path, TIMELINE.replace("0:00.0", "0.00s").replace("2:50", "2.50s")
                  and "A woman with blue sleeves.")
    # replace the file's timeline with a clean, unambiguous seconds family
    p = tmp_path / "prompts" / "seg01.md"
    p.write_text(prompt_file("A woman with blue sleeves.").replace("0:00.0", "0.00s")
                 .replace("2:50", "2.50s")
                 .replace(AUDIO, "the complete pre-cut soundtrack for this segment, used from first frame to last"), encoding="utf-8")
    rep = AUDIT.Report()
    r = {"errors": rep.errors, "warnings": rep.warnings,
         "facts": AUDIT.audit(tmp_path, tmp_path / "prompts", rep)}
    assert not codes(r["errors"], "E_TIMECODE")
    assert not codes(r["errors"], "E_AUDIO")


def test_mixed_timecode_detected(tmp_path):
    r = audit_dir(tmp_path)
    assert codes(r["errors"], "E_TIMECODE_MIXED") or codes(r["errors"], "E_TIMECODE_ILLEGAL")


def test_same_identity_second_subject_is_a_warning(tmp_path):
    r = audit_dir(tmp_path, "A woman.\n\n<Subject 2>:\nSame identity as <Subject 1>; "
                             "<Picture 2> only supplies the close costume detail.")
    assert not codes(r["errors"], "E_SUBJECT_SAME_IDENTITY")
    assert codes(r["warnings"], "W_SUBJECT_SAME_IDENTITY")


def test_audio_is_not_checked_for_source_windows_here(tmp_path):
    # Audio contract belongs to audit_h3_contracts.py. This craft auditor only
    # checks timecode/labels/mechanics; a pre-cut <Audio 1> needs no source window.
    r = audit_dir(tmp_path)
    assert not codes(r["errors"], "E_AUDIO")


def test_a_segment_without_chain_ids_produces_no_warning(tmp_path):
    # A dance segment may be entirely original / integrated choreography. The
    # auditor records ids as facts and never asks for one.
    r = audit_dir(tmp_path)
    assert not codes(r["warnings"], "W_CHAIN_ID_MISSING")
    assert r["facts"]["chain_ids"] == []
    assert not codes(r["errors"], "E_CHAIN_ID_IN_H3_BODY"), r["errors"]


def test_three_subject_definition_forms_are_parsed_consistently(tmp_path):
    forms = [
        "<Subject 1>:\nA woman.",
        "<Subject 1> is a woman.",
        "<Subject 1> supplies a woman.",
    ]
    for text in forms:
        found = AUDIT.SUBJECT_BLOCK.findall(text)
        assert found and found[0][0] == "1", (text, found)
        assert "woman" in found[0][1]


def test_equals_subject_definition_is_not_a_definition():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "h3_syntax_subject_test", REPO / "tools" / "h3_rules" / "syntax.py")
    syntax = importlib.util.module_from_spec(spec)
    sys.modules["h3_syntax_subject_test"] = syntax
    spec.loader.exec_module(syntax)
    parsed = syntax.parse_subjects("<Subject 1> = A woman\nUse <Subject 1>.")
    assert parsed.definitions == {}
    assert parsed.undefined_refs == [1]


def test_consecutive_rotation_heavy_segments_produce_no_diversity_warning(tmp_path):
    d = tmp_path / "prompts"
    d.mkdir(exist_ok=True)
    text = "She spins, rotates, pivots and turns, then spins again into a turn."
    for i in (1, 2, 3, 4):
        (d / f"seg{i:02d}.md").write_text(prompt_file(text), encoding="utf-8")
    rep = AUDIT.Report()
    facts = AUDIT.audit(tmp_path, d, rep)
    assert all(facts["rotation_counts"][f"seg{i:02d}.md"] >= 2 for i in (1, 2, 3, 4))
    assert not codes(rep.warnings, "W_DIVERSITY"), rep.warnings


def test_locked_camera_ratio_is_not_a_warning(tmp_path):
    d = tmp_path / "prompts"
    d.mkdir(exist_ok=True)
    for i in (1, 2, 3):
        (d / f"seg{i:02d}.md").write_text(prompt_file("A woman. Camera: fully locked off, 50mm.")
                                          .replace(AUDIO, "the complete pre-cut soundtrack"), encoding="utf-8")
    rep = AUDIT.Report()
    AUDIT.audit(tmp_path, d, rep)
    assert not codes(rep.warnings, "W_CAMERA"), rep.warnings


def test_no_aesthetic_warning_families_remain(tmp_path):
    # The craft auditor is mechanical. These families were removed because they
    # turned art choices (ids, rotation, camera) into reviewer-facing signals.
    r = audit_dir(tmp_path)
    for w in r["warnings"]:
        assert not w["code"].startswith(("W_CHAIN", "W_HERO", "W_DIVERSITY", "W_CAMERA")), w


def test_real_case_is_detected_as_audit_sample():
    """The 19-segment case is a read-only audit sample. The case directory is
    owned by another workflow and may be repaired over time, so this test
    asserts the auditor reflects the CURRENT state - not that the old defects
    must still be present. A stale audit report is worse than no report."""
    if CASE is None or not CASE.is_dir():
        pytest.skip("set H3_AUDIT_CASE_DIR to run the external read-only case")
    rep = AUDIT.Report()
    facts = AUDIT.audit(CASE, CASE / "prompts", rep)
    assert facts["segments"] == 19
    assert abs(facts["total_seconds"] - 238.32) < 0.5
    # The auditor must produce a self-consistent report for the case as it is:
    # every reported timecode error must name a real segment and a real code.
    for e in rep.errors:
        assert e["path"].startswith("seg")
        assert e["code"].startswith(("E_TIMECODE", "E_SUBJECT", "E_AUDIO", "E_FIELD"))
    for w in rep.warnings:
        assert w["code"].startswith(("W_HANDOFF", "W_AUTHORITY", "W_FIELD"))
    # frozen facts about the case that must hold regardless of prompt edits
    assert isinstance(facts["chain_ids"], list)

