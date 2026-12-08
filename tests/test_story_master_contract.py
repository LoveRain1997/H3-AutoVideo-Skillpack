from __future__ import annotations

import importlib.util
import json
from pathlib import Path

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
