"""P8-D2 事实编译器：四状态、Runner 路径、证据重算。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import engine_capability_snapshot as snap  # noqa: E402


def _project(tmp_path: Path, engine="comfyui", workflow=None, wf_text=None,
             video_map=None):
    (tmp_path / "task").mkdir(exist_ok=True)
    doc = {"engine": engine, "video_workflow": "wf.json"}
    if video_map:
        doc["video_map"] = video_map
    (tmp_path / "project.json").write_text(json.dumps(doc), encoding="utf-8")
    if wf_text is not None:
        (tmp_path / "wf.json").write_text(wf_text, encoding="utf-8")
    elif workflow is not None:
        (tmp_path / "wf.json").write_text(json.dumps(workflow), encoding="utf-8")
    return tmp_path


def _cf_graph(loader_mode=0, addguide_mode=4, with_ref_image=True):
    inputs = {"ref_videos.ref_video_0": ["10", 0]}
    if with_ref_image:
        inputs["ref_image_0"] = ""
    graph = {
        "10": {"class_type": "VHS_LoadVideo", "inputs": {"video": ""}, "mode": loader_mode},
        "20": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": inputs},
        "30": {"class_type": "BasicGuider", "inputs": {"conditioning": ["40", 0]}},
        "40": {"class_type": "MiniMaxH3AddGuide", "inputs": {"image": ["10", 0]},
               "mode": addguide_mode},
        "50": {"class_type": "KSampler", "inputs": {"guider": ["30", 0]}},
        "60": {"class_type": "SaveVideo", "inputs": {"images": ["50", 0]}},
        "70": {"class_type": "SaveVideo", "inputs": {"images": ["20", 0]}},
    }
    return graph


def _facts(doc, namespace=None, scope=None):
    return [f for f in doc["facts"]
            if (namespace is None or f["namespace"] == namespace)
            and (scope is None or f.get("scope") == scope)]


def _by_id(doc, fid):
    return next(f for f in doc["facts"] if f["id"] == fid)


def test_missing_engine_is_unknown_not_comfyui(tmp_path):
    (tmp_path / "project.json").write_text(json.dumps({"video_workflow": "wf.json"}),
                                           encoding="utf-8")
    doc = snap.collect(tmp_path)
    assert doc["project"]["engine"] == ""
    assert all(f["status"] == "unknown" for f in doc["facts"])
    assert any("不得默认 comfyui" in d for d in doc["diagnostics"])


def test_conflicting_engine_declarations_are_unknown(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph())
    (p / "task" / "build-config.json").write_text(
        json.dumps({"engine": "tela", "video_workflow": "wf.json"}), encoding="utf-8")
    doc = snap.collect(p)
    assert doc["project"]["engine"] == ""
    assert all(f["status"] == "unknown" for f in doc["facts"])
    assert any("矛盾" in d for d in doc["diagnostics"])


def test_missing_workflow_is_unknown(tmp_path):
    p = _project(tmp_path, workflow=None)
    doc = snap.collect(p)
    assert _by_id(doc, "guide_video")["status"] == "unknown"
    assert all(f["status"] == "unknown" for f in _facts(doc, "continuity-capability/v1"))


def test_broken_json_is_unknown(tmp_path):
    p = _project(tmp_path, wf_text="{not json")
    doc = snap.collect(p)
    assert _by_id(doc, "guide_video")["status"] == "unknown"
    assert doc["sources"]["workflows"][0]["status"] == "verified"  # 文件在，解析失败


def test_active_loader_is_available(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph(loader_mode=0),
                 video_map={"video_input": {"node": "10", "field": "video",
                                             "source": "source_video"}})
    doc = snap.collect(p)
    f = _by_id(doc, "guide_video")
    assert f["status"] == "available"
    assert f["verification_level"] == "runner_path_confirmed"


def test_active_loader_without_video_mapping_is_derivation(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph(loader_mode=0))
    f = _by_id(snap.collect(p), "guide_video")
    assert f["status"] == "available_after_derivation"
    assert f["status"] != "available"
    assert "video_input" in f["derivation"]["method"]


def test_wrong_video_mapping_is_not_available(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph(loader_mode=0),
                 video_map={"video_input": {"node": "20", "field": "video"}})
    f = _by_id(snap.collect(p), "guide_video")
    assert f["status"] == "available_after_derivation"
    assert f["status"] != "available"


def test_mapping_to_unwired_loader_is_not_available(tmp_path):
    graph = _cf_graph(loader_mode=0)
    graph["11"] = {"class_type": "VHS_LoadVideo", "inputs": {"video": ""}, "mode": 0}
    p = _project(tmp_path, workflow=graph,
                 video_map={"video_input": {"node": "11", "field": "video"}})
    f = _by_id(snap.collect(p), "guide_video")
    assert f["status"] == "available_after_derivation"
    assert f["status"] != "available"


def test_compiler_change_invalidates_all_facts(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph(),
                 video_map={"video_input": {"node": "10", "field": "video"}})
    doc = snap.collect(p)
    doc["sources"]["snapshot_compiler"]["sha256"] = "0" * 64
    fresh = snap.revalidate(doc, p)
    assert all(f["status"] == "unknown" for f in fresh["facts"])


def test_derivation_tool_change_invalidates_only_derived_facts(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph(loader_mode=0),
                 video_map={"video_input": {"node": "10", "field": "video"}})
    doc = snap.collect(p)
    add = _by_id(doc, "addguide")
    assert add["status"] == "available_after_derivation"
    doc["sources"]["derivation_tools"][0]["sha256"] = "0" * 64
    fresh = snap.revalidate(doc, p)
    assert _by_id(fresh, "addguide")["status"] == "unknown"
    assert _by_id(fresh, "guide_video")["status"] == "available"


def test_placeholder_field_must_expand_to_real_input(tmp_path):
    graph = _cf_graph(loader_mode=0)
    graph["10"]["inputs"] = {"video_0": ""}
    p = _project(tmp_path, workflow=graph,
                 video_map={"video_input": {"node": "10",
                                             "placeholder_field": "video_{i}"}})
    f = _by_id(snap.collect(p), "guide_video")
    assert f["status"] == "available"
    (p / "project.json").write_text(json.dumps({
        "engine": "comfyui", "video_workflow": "wf.json",
        "video_map": {"video_input": {"node": "10",
                                      "placeholder_field": "missing_{i}"}}}),
        encoding="utf-8")
    assert _by_id(snap.collect(p), "guide_video")["status"] == "available_after_derivation"


def test_changed_workflow_sha_forces_unknown(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph(loader_mode=0),
                 video_map={"video_input": {"node": "10", "field": "video"}})
    doc = snap.collect(p)
    assert _by_id(doc, "guide_video")["status"] == "available"
    (p / "wf.json").write_text(json.dumps(_cf_graph(loader_mode=4)), encoding="utf-8")
    fresh = snap.revalidate(doc, p)
    assert _by_id(fresh, "guide_video")["status"] == "unknown"
    assert "SHA256 已变化" in _by_id(fresh, "guide_video")["reason"]


def test_unverified_profiles_not_promoted_to_available():
    tpl = {"1": {"class_type": "TelaVideo", "inputs": {"guides": [], "lora": []}}}
    profiles = {"capability_units": {"units": {"video.control_guides": {
        "status": "unverified", "upstream": {"supported": True}}}}}
    f = next(x for x in snap._tela_facts(tpl, "t", profiles) if x["id"] == "addguide")
    assert f["status"] == "unknown"
    assert f["status"] != "available"


def test_active_but_unwired_addguide_is_not_available(tmp_path):
    graph = {
        "10": {"class_type": "VHS_LoadVideo", "inputs": {}},
        "20": {"class_type": "MiniMaxH3ReferenceToVideo",
               "inputs": {"ref_videos.ref_video_0": ["10", 0]}},
        "40": {"class_type": "MiniMaxH3AddGuide", "inputs": {"image": ["10", 0]},
               "mode": 0},
        "70": {"class_type": "SaveVideo", "inputs": {"images": ["20", 0]}},
    }
    p = _project(tmp_path, workflow=graph)
    f = _by_id(snap.collect(p), "addguide")
    assert f["status"] == "unavailable"
    assert f["status"] != "available"


def test_bypassed_loader_with_derivation(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph(loader_mode=4))
    doc = snap.collect(p)
    f = _by_id(doc, "guide_video")
    assert f["status"] == "available_after_derivation"
    assert f["derivation"]["method"] and f["derivation"]["validation"]


def test_bypassed_node_without_derivation_tool_is_not_available(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "REPO", tmp_path / "no-repo")
    p = _project(tmp_path, workflow=_cf_graph(addguide_mode=4))
    doc = snap.collect(p)
    f = _by_id(doc, "addguide")
    assert f["status"] == "unknown"
    assert f["status"] != "available_after_derivation"


def test_wired_node_without_connection_is_not_available(tmp_path):
    graph = _cf_graph(loader_mode=0)
    graph["20"]["inputs"].pop("ref_videos.ref_video_0")
    p = _project(tmp_path, workflow=graph)
    doc = snap.collect(p)
    assert _by_id(doc, "guide_video")["status"] == "unavailable"


def test_complete_graph_without_slot_is_unavailable(tmp_path):
    graph = {"20": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {}},
             "60": {"class_type": "SaveVideo", "inputs": {"images": ["20", 0]}}}
    p = _project(tmp_path, workflow=graph)
    doc = snap.collect(p)
    assert _by_id(doc, "guide_video")["status"] == "unavailable"


def test_tela_slot_and_runner_path_available(tmp_path):
    tpl = {"1": {"class_type": "TelaVideo",
                 "inputs": {"prompt": "", "ref_video_0": "", "lora": []}}}
    p = _project(tmp_path, engine="tela", workflow=tpl,
                 video_map={"video_input": {"node": "1", "field": "ref_video_0"}})
    doc = snap.collect(p)
    assert _by_id(doc, "guide_video")["status"] == "available"
    assert _by_id(doc, "addguide")["status"] == "unavailable"
    assert _by_id(doc, "lora_slots")["status"] == "available"
    assert doc["sources"]["profiles"]["status"] == "verified"


def test_tela_slot_without_engine_mapping_is_unknown(tmp_path):
    tpl = {"1": {"class_type": "TelaVideo", "inputs": {"ref_video_0": "", "lora": []}}}
    p = _project(tmp_path, engine="tela", workflow=tpl)
    assert _by_id(snap.collect(p), "guide_video")["status"] == "unknown"


def test_tela_wrong_node_or_field_is_not_available(tmp_path):
    tpl = {"1": {"class_type": "TelaVideo", "inputs": {"ref_video_0": "", "lora": []}}}
    p = _project(tmp_path, engine="tela", workflow=tpl,
                 video_map={"video_input": {"node": "999", "field": "ref_video_7"}})
    assert _by_id(snap.collect(p), "guide_video")["status"] == "unknown"
    (p / "project.json").write_text(json.dumps({
        "engine": "tela", "video_workflow": "wf.json",
        "video_map": {"video_input": {"node": "1", "field": "ref_video_7"}}}),
        encoding="utf-8")
    assert _by_id(snap.collect(p), "guide_video")["status"] == "unknown"


def test_tela_unconsumed_slot_fails_evidence(tmp_path):
    tpl = {"1": {"class_type": "TelaVideo",
                 "inputs": {"weird_slot": "", "ref_video_0": ""}}}
    p = _project(tmp_path, engine="tela", workflow=tpl)
    dec = p / "d.json"
    dec.write_text("{}", encoding="utf-8")
    ev = {"engine": "tela", "template": "wf.json", "slot": "weird_slot",
          "active": True, "reachable": True}
    assert snap.verify_tela_evidence(ev, p, dec)


def test_tela_slot_without_runner_consumption_not_available():
    tpl = {"1": {"class_type": "TelaVideo", "inputs": {"guides": [], "lora": []}}}
    facts = snap._tela_facts(tpl, "t", {})
    guide = next(f for f in facts if f["id"] == "guide_video")
    assert guide["status"] == "unavailable"


def test_allowed_false_kept_separate_from_capability(tmp_path):
    g = _cf_graph()
    g["80"] = {"class_type": "MiniMaxH3Continuation", "inputs": {}}
    g["81"] = {"class_type": "SaveVideo", "inputs": {"images": ["80", 0]}}
    p = _project(tmp_path, workflow=g)
    doc = snap.collect(p)
    f = next(f for f in _facts(doc, "continuity-capability/v1")
             if f["id"] == "native_av_latent_continuation")
    assert f["status"] == "available"
    assert f["allowed"] is False


def test_multi_workflow_modes_are_scoped(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph())
    (p / "task" / "build-config.json").write_text(json.dumps({
        "engine": "comfyui",
        "workflows": [{"file": "wf.json"}, {"file": "wf2.json"}],
        "video_workflow": "wf.json"}), encoding="utf-8")
    (p / "wf2.json").write_text(json.dumps(
        {"20": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {}},
         "60": {"class_type": "SaveVideo", "inputs": {"images": ["20", 0]}}}),
        encoding="utf-8")
    doc = snap.collect(p)
    a = _facts(doc, "creative-decision-feature", "workflows[0]")
    b = _facts(doc, "creative-decision-feature", "workflows[1]")
    assert a and b
    assert next(f for f in a if f["id"] == "guide_video")["status"] != "unavailable"
    assert next(f for f in b if f["id"] == "guide_video")["status"] == "unavailable"


def test_workflow_business_metadata_is_kept(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph())
    (p / "task" / "build-config.json").write_text(json.dumps({
        "engine": "comfyui",
        "workflows": [{"file": "wf.json", "mode": "ref2va", "scene_ids": ["S01"],
                       "job_ids": ["J01"]}],
        "video_workflow": "wf.json"}), encoding="utf-8")
    doc = snap.collect(p)
    biz = doc["sources"]["workflows"][0]["business"]
    assert biz["mode"] == "ref2va"
    assert biz["scene_ids"] == ["S01"]
    assert biz["job_ids"] == ["J01"]
    assert biz["role"] == "default_video_workflow"


def test_segment_override_selects_workflow_scope(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph())
    (p / "wf2.json").write_text(json.dumps(_cf_graph()), encoding="utf-8")
    (p / "task" / "build-config.json").write_text(json.dumps({
        "engine": "comfyui",
        "workflows": [{"file": "wf.json"}, {"file": "wf2.json"}],
        "video_workflow": "wf.json",
        "scenes": {"overrides": {"S02": {"video_workflow": "wf2.json"}}}}),
        encoding="utf-8")
    doc = snap.collect(p)
    first, second = doc["sources"]["workflows"]
    assert first["business"]["role"] == "default_video_workflow"
    assert second["business"]["segment_ids"] == ["S02"]
    assert second["business"]["selection_source"] == "scenes.overrides"


def test_project_config_change_forces_all_facts_unknown(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph(),
                 video_map={"video_input": {"node": "10", "field": "video"}})
    doc = snap.collect(p)
    proj = json.loads((p / "project.json").read_text(encoding="utf-8"))
    proj["note"] = "changed"
    (p / "project.json").write_text(json.dumps(proj), encoding="utf-8")
    fresh = snap.revalidate(doc, p)
    assert all(f["status"] == "unknown" for f in fresh["facts"])


def test_build_config_change_forces_all_facts_unknown(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph(),
                 video_map={"video_input": {"node": "10", "field": "video"}})
    doc = snap.collect(p)
    (p / "task" / "build-config.json").write_text(json.dumps({
        "engine": "comfyui", "video_workflow": "wf.json", "note": "changed"}),
        encoding="utf-8")
    fresh = snap.revalidate(doc, p)
    assert all(f["status"] == "unknown" for f in fresh["facts"])


def test_continuity_or_policy_change_forces_continuity_unknown(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph())
    doc = snap.collect(p)
    doc["sources"]["continuity"]["sha256"] = "0" * 64
    fresh = snap.revalidate(doc, p)
    cont = _facts(fresh, "continuity-capability/v1")
    assert cont and all(f["status"] == "unknown" for f in cont)

    doc2 = snap.collect(p)
    doc2["sources"]["policy"]["sha256"] = "0" * 64
    fresh2 = snap.revalidate(doc2, p)
    cont2 = _facts(fresh2, "continuity-capability/v1")
    assert cont2 and all(f["status"] == "unknown" for f in cont2)


def test_runner_change_forces_injection_facts_unknown(tmp_path):
    p = _project(tmp_path, workflow=_cf_graph(),
                 video_map={"video_input": {"node": "10", "field": "video"}})
    doc = snap.collect(p)
    doc["sources"]["runner"]["sha256"] = "0" * 64
    fresh = snap.revalidate(doc, p)
    assert _by_id(fresh, "guide_video")["status"] == "unknown"


def test_profiles_change_forces_creative_facts_unknown(tmp_path):
    tpl = {"1": {"class_type": "TelaVideo",
                 "inputs": {"ref_video_0": "", "lora": []}}}
    p = _project(tmp_path, engine="tela", workflow=tpl,
                 video_map={"video_input": {"node": "1", "field": "ref_video_0"}})
    doc = snap.collect(p)
    doc["sources"]["profiles"]["sha256"] = "0" * 64
    fresh = snap.revalidate(doc, p)
    assert _by_id(fresh, "guide_video")["status"] == "unknown"




def _evidence_doc(tmp_path):
    graph = _cf_graph(loader_mode=0)
    p = _project(tmp_path, workflow=graph)
    dec = p / "decisions.json"
    dec.write_text("{}", encoding="utf-8")
    return p, dec, graph


def test_fake_reachable_without_edges_fails(tmp_path):
    p, dec, graph = _evidence_doc(tmp_path)
    graph["20"]["inputs"].pop("ref_videos.ref_video_0")  # 断开 loader→H3 的输入
    ev = {"engine": "comfyui", "workflow": "wf.json", "sha256": "",
          "node_id": "10", "class_type": "VHS_LoadVideo", "active": True,
          "reachable": True, "consumer_path": ["10", "20", "60"]}
    errs = snap.verify_cf_evidence(ev, p, dec)
    assert errs


def test_fabricated_consumer_path_fails(tmp_path):
    p, dec, _ = _evidence_doc(tmp_path)
    ev = {"engine": "comfyui", "workflow": "wf.json", "sha256": "",
          "node_id": "10", "class_type": "VHS_LoadVideo", "active": True,
          "reachable": True, "consumer_path": ["10", "999", "60"]}
    errs = snap.verify_cf_evidence(ev, p, dec)
    assert any("不是真实连通路径" in e for e in errs)
