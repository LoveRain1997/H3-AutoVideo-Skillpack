"""route-units plan_contracts: every design product must name a real file, schema and checker."""
from __future__ import annotations

import json
import re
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
    would treat as a path (e.g. `gate.py check`) is a broken registration.

    说明文字不许混进命令：注册串里出现中文或全角括号，说明有人把备注写进了
    validator，读它的人会照着敲一条跑不通的命令。
    """
    real_subcommands = {"dance-quality-system/check_composition.py": {"contract"}}
    value_flags = {"--stage", "--route", "--scope", "--task-type", "--report",
                   "--project", "--root", "--run"}
    for key, item in REGISTRY["plan_contracts"].items():
        cmd = item.get("validator")
        if not cmd:
            continue
        assert "（" not in cmd and "）" not in cmd, f"{key}: 命令里混进了说明文字：{cmd!r}"
        outside_placeholders = re.sub(r"<[^<>]*>", "", cmd)
        assert not any("\u4e00" <= ch <= "\u9fff" for ch in outside_placeholders), \
            f"{key}: 命令里混进了中文（占位符之外）：{cmd!r}"
        tokens = cmd.split()
        allowed = real_subcommands.get(tokens[0], set())
        skip_next = False
        for tok in tokens[1:]:
            if skip_next:
                skip_next = False
                continue
            if tok.startswith("-"):
                skip_next = tok in value_flags
                continue
            assert tok in allowed or (tok.startswith("<") and tok.endswith(">")), \
                f"{key}: {tok!r} is not an argument {tokens[0]} accepts"
