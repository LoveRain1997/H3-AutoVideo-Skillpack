"""route-units plan_contracts: every design product must name a real file, schema and checker."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = json.loads((ROOT / "core" / "quality" / "route-units.json").read_text(encoding="utf-8"))


def test_every_design_key_has_a_plan_contract():
    plans = REGISTRY["plan_contracts"]
    for route, spec in REGISTRY["routes"].items():
        for key in spec["design"]:
            assert key in plans, f"{route}.design.{key} 没登记 plan_contracts"
            item = plans[key]
            assert item.get("path"), f"{key} 缺默认路径"


def test_registered_checkers_and_schemas_exist():
    plans = REGISTRY["plan_contracts"]
    for key, item in plans.items():
        if item.get("validator"):
            tool = item["validator"].split()[0]
            assert (ROOT / tool).is_file(), f"{key}: 校验器 {tool} 不存在"
        if item.get("schema"):
            assert (ROOT / item["schema"]).is_file(), f"{key}: schema {item['schema']} 不存在"


def test_drama_and_galgame_are_machine_checkable():
    plans = REGISTRY["plan_contracts"]
    for key in ("drama_plan", "story_master"):
        item = plans[key]
        assert item["validator"].startswith("tools/"), item["validator"]
        assert item["schema"].startswith("schemas/")
        assert item["path"].startswith("task/")


def test_validator_commands_use_real_arguments():
    """The registered command must be one the tool actually accepts. A word the tool
    would treat as a path (e.g. `gate.py check`) is a broken registration."""
    real_subcommands = {"dance-quality-system/check_composition.py": {"contract"}}
    for key, item in REGISTRY["plan_contracts"].items():
        cmd = item.get("validator")
        if not cmd:
            continue
        tokens = cmd.split()
        allowed = real_subcommands.get(tokens[0], set())
        for tok in tokens[1:]:
            if tok.startswith("-"):
                continue
            assert tok in allowed or (tok.startswith("<") and tok.endswith(">")), \
                f"{key}: {tok!r} is not an argument {tokens[0]} accepts"
