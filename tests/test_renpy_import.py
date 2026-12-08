"""Ren'Py (standard VN format) -> galgame-story-master/v1 import and gate."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


IMPORTER = _load("renpy_importer", "tools/import_renpy_story.py")
VALIDATOR = _load("story_master_gate", "tools/validate_galgame_story_master.py")

SCRIPT = '''
define a = Character(_("Alice"), color="#fff")
define b = Character("Bob")
default route = False

label start:
    scene bg room
    show alice happy
    a "Morning."
    "The room is quiet."
    menu:
        "Stay.":
            $ route = True
            jump stay
        "Leave.":
            jump leave

label stay:
    scene bg room
    show alice smile
    a "Thanks."
    jump finale

label leave:
    scene bg street
    "She walks out."
    jump finale

label finale:
    scene black
    "The end."
    return
'''


def test_renpy_project_imports_and_passes(tmp_path):
    game = tmp_path / "game"
    game.mkdir()
    script = game / "script.rpy"
    script.write_text(SCRIPT, encoding="utf-8")

    doc = IMPORTER.convert(script, "Demo")
    ok, errs, facts = VALIDATOR.check(doc)
    assert ok, (errs, facts)
    assert doc["characters"][0]["id"] == "CH01"
    nodes = {n["id"]: n for n in doc["route_graph"]["nodes"]}
    assert nodes["ND01"]["type"] == "choice"
    assert {c["label"] for c in nodes["ND01"]["choices"]} == {"Stay.", "Leave."}
    assert nodes["ND01"]["choices"][0]["target"] == "ND02"
    assert any(n["type"] == "end" for n in doc["route_graph"]["nodes"])
    assert doc["route_graph"]["endings"]
    # locations come from scene tags, not from label names
    assert {l["name"] for l in doc["locations"]} == {"bg room", "bg street", "black"}


def test_import_declares_canon_location_but_never_writes_it(tmp_path):
    """导入只搬结构：账本只登记位置，绝不生成空账本冒充“原文事实已读完”。"""
    game = tmp_path / "proj" / "game"
    game.mkdir(parents=True)
    script = game / "script.rpy"
    script.write_text(SCRIPT, encoding="utf-8")

    assert IMPORTER.convert(script, "Demo")["source"]["canon_ledger"] == "task/galgame/canon.json"

    out = tmp_path / "proj" / "task" / "galgame" / "story-master.json"
    out.parent.mkdir(parents=True)
    assert IMPORTER.main([str(script), "--out", str(out)]) == 0
    assert out.is_file()
    assert not (tmp_path / "proj" / "task" / "galgame" / "canon.json").exists()

    # 门禁就该拦在这里，且指出缺的是哪一份
    root = tmp_path / "proj"
    (root / "task" / "galgame" / "canon.json").parent.mkdir(exist_ok=True)
    code = VALIDATOR.main(["check", str(out)])
    assert code == 1
