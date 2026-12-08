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
