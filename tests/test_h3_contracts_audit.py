"""H3 contract audit: false-positive resistance + real-library verification.

The design artifact carries Chain Reference (verified against the real library);
the H3 body carries no chain ids (Rev.1.14 discipline). Audio is pre-cut: no
global offsets, no instructions to re-cut. Runtime length is NOT checked - H3
renders approximately (a 10s request may yield 9s or 11s).
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
# External user project is opt-in via H3_AUDIT_CASE_DIR; never a default dependency.
CASE = Path(os.environ["H3_AUDIT_CASE_DIR"]) if os.getenv("H3_AUDIT_CASE_DIR") else None
MERGED = CASE / "全部提示词合并.md" if CASE else None

spec = importlib.util.spec_from_file_location("audit_h3_contracts", REPO / "tools" / "h3_rules" / "contracts.py")
A = importlib.util.module_from_spec(spec)
sys.modules["audit_h3_contracts"] = A
spec.loader.exec_module(A)

BASE = """subject_definitions:
<Subject 1>: a dancer in <Picture 1>.

detailed_description:
[Shot 1]
She lifts both arms and settles.
"""

MUSIC = """
non_diegetic_music:
<Audio 1> is the complete pre-cut soundtrack for this segment, used 1:1 from the first frame to the last; no added music, no looping, no retiming.
"""


def run(text: str):
    rep = A.Report()
    A.audit_segments([("SEG01", text)], rep)
    return {e["code"] for e in rep.errors}


def warns(text: str):
    rep = A.Report()
    A.audit_segments([("SEG01", text)], rep)
    return {w["code"] for w in rep.warnings}


def design_doc(chain_id=None, name=None, line=None, version=None):
    ids, ver = A.load_library_ids()
    entries = A.load_library_entries()
    cid = chain_id if chain_id in ids else sorted(ids)[0]
    ent = entries[cid]
    return {"chain_references": [{
        "chain_id": cid,
        "chain_name": name if name is not None else ent["name"],
        "version": version or ver or "Rev1.14",
        "source": ("references/source-library/dance-motion-chain-h3-Rev1.14.md#L"
                   + str(line if line is not None else ent["line"])),
        "adaptation": {"retained": "weight transfer", "modified": "tempo",
                       "duration_mapping": "0.20s-5.00s"},
    }]}


def check_design(doc, tmp_path):
    p = tmp_path / "dance-composition.json"
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    rep = A.Report()
    facts = A.audit_chain_reference_design(p, rep)
    return ({e["code"] for e in rep.errors},
            {w["code"] for w in rep.warnings}, facts)


def test_library_version_is_rev_1_14_not_rev2():
    ids, ver = A.load_library_ids()
    assert ver == "Rev.1.14", f"版本解析错误: {ver}"
    assert len(ids) > 50
    # 'H3 视频动作迁移 Skill Rev2' appears in a historical note - must not win
    assert "Rev2" not in ver


def test_chain_id_in_body_is_reported_not_blocked():
    assert "W_CHAIN_ID_IN_H3_BODY" in warns(BASE + "CHOREOGRAPHY (chain C10) — 0.20s to 5.00s.\n")
    assert not run(BASE + "CHOREOGRAPHY (chain C10) — 0.20s to 5.00s.\n")


def test_chain_reference_verified_against_real_library(tmp_path):
    errs, ws, facts = check_design(design_doc(), tmp_path)
    assert not errs and not ws, (errs, ws)
    assert facts["verified_chains"]


def test_invented_chain_name_is_reported(tmp_path):
    errs, ws, _ = check_design(design_doc(name="sample-real-chain"), tmp_path)
    assert "W_CHAIN_NAME_MISMATCH" in ws
    assert not errs


def test_wrong_source_location_is_reported(tmp_path):
    errs, ws, _ = check_design(design_doc(line=99999), tmp_path)
    assert "W_CHAIN_SOURCE_LOCATION" in ws
    assert not errs


def test_invented_chain_id_is_reported(tmp_path):
    d = design_doc()
    d["chain_references"][0]["chain_id"] = "D999"  # not in the real library
    errs, ws, _ = check_design(d, tmp_path)
    assert "W_CHAIN_ID_NOT_IN_LIBRARY" in ws
    assert not errs


def test_wrong_version_is_reported(tmp_path):
    errs, ws, _ = check_design(design_doc(version="Rev2"), tmp_path)
    assert "W_CHAIN_REF_VERSION_MISMATCH" in ws
    assert not errs


def test_precut_audio_with_no_offset_passes():
    assert not run(BASE + MUSIC)


def test_global_audio_offset_is_reported():
    text = BASE + MUSIC + "retention_analysis: <Audio 1> from 147.44s to 161.84s of the source track.\n"
    assert "W_AUDIO_GLOBAL_OFFSET" in warns(text)
    assert not any(e.startswith("E_AUDIO") for e in run(text))


def test_request_to_recut_audio_is_reported():
    assert "W_AUDIO_REQUIRE_H3_CUT" in warns(BASE + MUSIC + "Trim the audio to remove silence.\n")
    assert not any(e.startswith("E_AUDIO") for e in run(BASE + MUSIC + "Trim the audio to remove silence.\n"))


def test_field_placement_is_not_mechanically_checked():
    """Tag placement is a design matter - a correct design won't get it wrong.
    Only contract violations (global offsets / re-cut requests) get E_*."""
    text = (BASE + "\nretention_analysis:\n<Audio 1> runs from 0.00s to 5.00s.\n"
            "\nnon_diegetic_music:\nThe supplied slice is used exactly as delivered.\n")
    assert not any(e.startswith("E_AUDIO") for e in run(text))


def test_no_runtime_length_validation():
    """H3 renders approximately: 9s/11s for a 10s request is normal.
    No auditor may fail a prompt because its timecode is near the front-matter duration."""
    errs = run(BASE + MUSIC + "[Shot 1]\n12.90s final pose.\n")
    assert not any("LENGTH" in e or "BEYOND" in e for e in errs)


def test_real_case_report_is_self_consistent():
    if MERGED is None or not MERGED.is_file():
        pytest.skip("set H3_AUDIT_CASE_DIR to run the external read-only case")
    rep = A.Report()
    facts = A.audit(CASE, [], MERGED, rep)
    assert facts["segments"] == 19
    assert facts["library_version"] == "Rev.1.14"
    for e in rep.errors:
        assert e["path"].startswith("SEG")

