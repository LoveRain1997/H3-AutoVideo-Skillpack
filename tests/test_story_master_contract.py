from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import tempfile

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "validate_galgame_story_master.py"


def _load():
    spec = importlib.util.spec_from_file_location("story_master_tool", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _doc() -> dict:
    return {
        "schema_version": "galgame-story-master/v1",
        "unit": "chapter 01",
        "source": {"title": "测试原文", "canon_ledger": "canon_ledger.md", "adaptation_policy": "light_vn"},
        "constraints": {"visual_style": "赛璐璐二维动画", "aspect": "16:9"},
        "characters": [{"id": "CH01", "name": "甲", "identity_anchor": "黑色短发，灰蓝色眼，深灰外套，身高中等"}],
        "locations": [{"id": "LOC01", "name": "旧教室", "scene_anchor": "木地板，靠窗一排课桌，主光自左窗进入，色温偏冷"}],
        "scenes": [{
            "id": "SC01", "title": "放学后", "location": "LOC01", "characters": ["CH01"],
            "assets": ["A001", "A002"],
            "beats": [
                {"id": "B01", "kind": "dialogue", "speaker": "CH01", "text": "你还没走？", "purpose": "建立关系"},
                {"id": "B02", "kind": "narration", "text": "窗外的光落在课桌上。", "purpose": "交代时间"}
            ]
        }],
        "route_graph": {
            "entry": "ND01",
            "flags": [{"name": "stayed", "default": False}],
            "nodes": [
                {"id": "ND01", "type": "dialogue", "scene": "SC01", "next": "ND02"},
                {"id": "ND02", "type": "choice", "scene": "SC01", "choices": [
                    {"id": "C1", "label": "留下陪她", "target": "ND03", "set_flags": ["stayed"]},
                    {"id": "C2", "label": "先回家", "target": "ND04"}
                ]},
                {"id": "ND03", "type": "dialogue", "scene": "SC01", "next": "ND05"},
                {"id": "ND04", "type": "dialogue", "scene": "SC01", "next": "ND06"},
                {"id": "ND05", "type": "end", "scene": "SC01"},
                {"id": "ND06", "type": "end", "scene": "SC01"}
            ],
            "endings": [
                {"id": "END01", "node": "ND05", "label": "留下"},
                {"id": "END02", "node": "ND06", "label": "回家"}
            ]
        },
        "asset_plan": [
            {"id": "A001", "kind": "background", "owner": "LOC01", "prompt_brief": "旧教室横版背景，窗光自左侧，底部留站人区"},
            {"id": "A002", "kind": "character", "owner": "CH01", "refs": ["A001"], "prompt_brief": "甲的基础立绘，透明底，站姿，冷调窗光"}
        ]
    }


def test_story_master_passes():
    mod = _load()
    ok, errs, _ = mod.check(_doc())
    assert ok, errs


def test_story_master_flags_and_scene_coverage():
    mod = _load()
    doc = _doc()
    doc["scenes"].append({
        "id": "SC02", "title": "走廊", "location": "LOC01", "characters": ["CH01"],
        "assets": ["A001", "A002"],
        "beats": [{"id": "B01", "kind": "narration", "text": "走廊空着。", "purpose": "过场"}]
    })
    ok, errs, _ = mod.check(doc)
    assert not ok
    assert any("没有节点使用的场景" in e for e in errs)

    doc = _doc()
    doc["route_graph"]["nodes"][1]["choices"][0]["set_flags"] = ["unregistered"]
    ok, errs, _ = mod.check(doc)
    assert not ok and any("FLAG" in e for e in errs)


def test_story_master_unreachable_and_dead_end():
    mod = _load()
    doc = _doc()
    doc["route_graph"]["nodes"].append({"id": "ND07", "type": "dialogue", "scene": "SC01", "next": "ND05"})
    ok, errs, _ = mod.check(doc)
    assert not ok and any("不可达节点" in e for e in errs)

    doc = _doc()
    doc["route_graph"]["nodes"][2].pop("next")
    ok, errs, _ = mod.check(doc)
    assert not ok
    assert any("走不到任何结局" in e or "必须有 next" in e for e in errs)


# ---- 原文账本：位置项目自定，定位只认 story-master 的 source.canon_ledger ----

CANON = {"schema_version": "canon/v1", "entries": [{
    "canon_id": "CAN-001", "entity_type": "event", "entity_id": "EV01",
    "claim": "放学后两人留在教室", "epistemic_status": "source_fact",
    "confidence": "high", "status": "active",
}]}


def _ledger_file(root: Path, rel: str, body=None) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    text = body if isinstance(body, str) else json.dumps(body if body is not None else CANON, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


def _root_with_ledger(tmp: str) -> Path:
    root = Path(tmp)
    _ledger_file(root, "task/common/canon.json")
    return root


def test_canon_at_shared_core_path_passes():
    mod = _load()
    with tempfile.TemporaryDirectory() as tmp:
        root = _root_with_ledger(tmp)
        doc = _doc()
        doc["source"]["canon_ledger"] = "task/common/canon.json"
        assert mod.check_canon_ledger(doc, root) == []


def test_canon_at_project_local_path_passes():
    mod = _load()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _ledger_file(root, "task/galgame/source-canon.json")
        doc = _doc()
        doc["source"]["canon_ledger"] = "task/galgame/source-canon.json"
        assert mod.check_canon_ledger(doc, root) == []


def test_missing_canon_is_blocked_and_never_falls_back():
    mod = _load()
    with tempfile.TemporaryDirectory() as tmp:
        root = _root_with_ledger(tmp)  # 默认位置有账本
        doc = _doc()
        doc["source"]["canon_ledger"] = "task/galgame/new-canon.json"
        errs = mod.check_canon_ledger(doc, root)
        # 指向的文件不存在就失败：不许因为默认位置有账本就悄悄读旧的
        assert any(e.startswith("CANON-MISSING") for e in errs), errs


def test_canon_must_be_json_and_canon_schema():
    mod = _load()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _ledger_file(root, "task/common/canon.json", body="{not json")
        doc = _doc()
        doc["source"]["canon_ledger"] = "task/common/canon.json"
        assert any(e.startswith("CANON-JSON") for e in mod.check_canon_ledger(doc, root))

        _ledger_file(root, "task/common/canon.json", body={"schema_version": "canon/v2", "entries": []})
        assert any(e.startswith("CANON-SCHEMA") for e in mod.check_canon_ledger(doc, root))

        _ledger_file(root, "task/common/canon.json",
                     body={"schema_version": "canon/v1", "entries": [{"canon_id": "CAN-001"}]})
        assert any(e.startswith("CANON-SCHEMA") for e in mod.check_canon_ledger(doc, root))

        # 空账本合规，但什么也没证明：不能拿它冒充“原文事实已读完”
        _ledger_file(root, "task/common/canon.json", body={"schema_version": "canon/v1", "entries": []})
        assert any(e.startswith("CANON-EMPTY") for e in mod.check_canon_ledger(doc, root))


def test_canon_path_must_stay_inside_project():
    mod = _load()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        root = base / "proj"
        root.mkdir()
        _ledger_file(root, "task/common/canon.json")
        (base / "outside-canon.json").write_text(json.dumps(CANON), encoding="utf-8")
        for bad in ("../outside-canon.json", str(root / "task" / "common" / "canon.json")):
            doc = _doc()
            doc["source"]["canon_ledger"] = bad
            errs = mod.check_canon_ledger(doc, root)
            assert any(e.startswith("CANON-PATH") for e in errs), (bad, errs)


def test_two_authority_indexes_must_agree():
    mod = _load()
    with tempfile.TemporaryDirectory() as tmp:
        root = _root_with_ledger(tmp)
        _ledger_file(root, "task/galgame/source-canon.json")
        doc = _doc()
        doc["source"]["canon_ledger"] = "task/common/canon.json"
        (root / "task").mkdir(exist_ok=True)
        (root / "task" / "creative_project.json").write_text(
            json.dumps({"authorities": {"canon": "task/galgame/source-canon.json"}}), encoding="utf-8")
        errs = mod.check_canon_ledger(doc, root)
        assert any(e.startswith("CANON-CONFLICT") for e in errs), errs

        (root / "task" / "creative_project.json").write_text(
            json.dumps({"authorities": {"canon": "task/common/canon.json"}}), encoding="utf-8")
        assert mod.check_canon_ledger(doc, root) == []


def test_cli_blocks_on_missing_canon():
    mod = _load()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        doc = _doc()
        doc["source"]["canon_ledger"] = "task/common/canon.json"  # 文件不存在
        (root / "task" / "galgame").mkdir(parents=True)
        (root / "task" / "galgame" / "story-master.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        assert mod.main(["check", str(root / "task" / "galgame" / "story-master.json")]) == 1
