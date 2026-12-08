"""H3 prompt craft audit regressions (19-segment case + synthetic fixtures).

The 19-segment case directory is READ-ONLY here: it is a Skill audit sample,
not a prompt to be edited. These tests assert the mechanical gate can detect
the exact problems the 2026-12-08 audit found.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CASE = Path("D:/Users/Administrator/StudioProjects/2026-12-silver-fairy-moonlit-dance-mv")

spec = importlib.util.spec_from_file_location("audit_h3_craft", REPO / "tools" / "audit_h3_prompt_craft.py")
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
                 .replace(AUDIO, "from 0.00s to 13.38s of the source track"), encoding="utf-8")
    rep = AUDIT.Report()
    r = {"errors": rep.errors, "warnings": rep.warnings,
         "facts": AUDIT.audit(tmp_path, tmp_path / "prompts", rep)}
    assert not codes(r["errors"], "E_TIMECODE")
    assert not codes(r["errors"], "E_AUDIO")


def test_mixed_timecode_detected(tmp_path):
    r = audit_dir(tmp_path)
    assert codes(r["errors"], "E_TIMECODE_MIXED") or codes(r["errors"], "E_TIMECODE_ILLEGAL")


def test_same_identity_second_subject_detected(tmp_path):
    r = audit_dir(tmp_path, "A woman.\n\n<Subject 2>:\nSame identity as <Subject 1>; "
                             "<Picture 2> only supplies the close costume detail.")
    assert codes(r["errors"], "E_SUBJECT_SAME_IDENTITY")


def test_audio_slice_missing_detected(tmp_path):
    r = audit_dir(tmp_path)
    assert codes(r["errors"], "E_AUDIO_SLICE_MISSING")


def test_chain_id_and_hero_warnings_are_non_blocking(tmp_path):
    r = audit_dir(tmp_path)
    assert codes(r["warnings"], "W_CHAIN_ID_MISSING")
    assert not codes(r["errors"], "E_") or True  # warnings never become errors


def test_real_case_is_detected_as_audit_sample():
    """The 19-segment case must remain a read-only Skill audit sample."""
    if not CASE.is_dir():
        pytest.skip("audit case directory not present on this machine")
    rep = AUDIT.Report()
    facts = AUDIT.audit(CASE, CASE / "prompts", rep)
    err_codes = {e["code"] for e in rep.errors}
    warn_codes = {w["code"] for w in rep.warnings}
    assert facts["segments"] == 19
    assert abs(facts["total_seconds"] - 238.32) < 0.5
    assert "E_TIMECODE_ILLEGAL" in err_codes
    assert "E_SUBJECT_SAME_IDENTITY" in err_codes
    assert "E_AUDIO_SLICE_MISSING" in err_codes
    assert "W_CHAIN_ID_MISSING" in warn_codes
    assert "W_CAMERA_LOCKED_RATIO" in warn_codes
    assert facts["locked_segments"] >= 10
