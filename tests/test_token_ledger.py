# -*- coding: utf-8 -*-
"""tools/token_ledger.py：必读账以 token 计；没有 tokenizer 就报错，不退回字节。"""
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def load_tool():
    spec = importlib.util.spec_from_file_location("_h3_token_ledger", REPO / "tools" / "token_ledger.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def mini_repo(tmp_path: Path) -> Path:
    files = {
        "AGENT_START_HERE.md": "入口\r\n第二行\r\n",  # 记账前 CRLF 归一，与阅读回执同一口径
        "skills/a/SKILL.md": "规则甲\n",
        "schemas/x.schema.json": "{}\n",
        "references/source-library/lib.md": "动作库\n",
    }
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="")
    (tmp_path / "core" / "quality").mkdir(parents=True, exist_ok=True)
    (tmp_path / "core" / "quality" / "route-reading-contract.json").write_text(json.dumps({
        "routes": {
            "dance": {"files": [{"path": "AGENT_START_HERE.md", "why": "入口"},
                                {"path": "skills/a/SKILL.md"},
                                {"path": "references/source-library/lib.md"}]},
            "drama": {"files": [{"path": "AGENT_START_HERE.md"},
                                {"path": "schemas/x.schema.json"}]},
        }}), encoding="utf-8")
    return tmp_path


def char_count(text: str) -> int:
    return len(text)  # 假 tokenizer：一个字符一个 token


def test_counts_use_the_receipt_normalization(tmp_path):
    tool = load_tool()
    dance = tool.ledger(mini_repo(tmp_path), char_count)["routes"]["dance"]
    entry = [e for e in dance["entries"] if e["path"] == "AGENT_START_HERE.md"][0]
    assert entry["tokens"] == len("入口\n第二行\n")
    assert entry["lines"] == 2


def test_rules_contracts_and_material_are_separate_columns(tmp_path):
    tool = load_tool()
    routes = tool.ledger(mini_repo(tmp_path), char_count)["routes"]
    assert routes["dance"]["by_kind"] == {tool.RULE: len("入口\n第二行\n规则甲\n"),
                                          tool.CONTRACT_KIND: 0,
                                          tool.MATERIAL: len("动作库\n")}
    assert routes["drama"]["by_kind"] == {tool.RULE: len("入口\n第二行\n"),
                                          tool.CONTRACT_KIND: len("{}\n"),
                                          tool.MATERIAL: 0}


def test_real_contract_paths_keep_their_kind():
    tool = load_tool()
    assert tool.kind_of("references/source-library/dance-motion-chain-h3-Rev1.14.md") == tool.MATERIAL
    assert tool.kind_of("schemas/drama-plan-v2.schema.json") == tool.CONTRACT_KIND
    assert tool.kind_of("AGENT_START_HERE.md") == tool.RULE


def test_shares_sum_to_one_within_each_route(tmp_path):
    tool = load_tool()
    for route in tool.ledger(mini_repo(tmp_path), char_count)["routes"].values():
        assert abs(sum(e["share"] for e in route["entries"]) - 1.0) < 1e-3


def test_files_shared_by_routes_are_counted_once_in_the_union(tmp_path):
    tool = load_tool()
    doc = tool.ledger(mini_repo(tmp_path), char_count)
    assert doc["union"]["files"] == 4
    assert doc["union"]["total_tokens"] == len("入口\n第二行\n规则甲\n动作库\n{}\n")
    assert doc["routes"]["dance"]["total_tokens"] + doc["routes"]["drama"]["total_tokens"] > doc["union"]["total_tokens"]


def test_route_filter_only_reports_requested_routes(tmp_path):
    tool = load_tool()
    assert list(tool.ledger(mini_repo(tmp_path), char_count, ["drama"])["routes"]) == ["drama"]


def test_no_tokenizer_is_an_error_not_an_estimate(tmp_path, monkeypatch):
    tool = load_tool()
    monkeypatch.delenv("H3AV_TOKENIZER", raising=False)
    assert tool.main([]) == 2
    assert tool.main(["--tokenizer", str(tmp_path / "missing.json")]) == 2


def test_tokenizer_identity_is_recorded(tmp_path):
    tool = load_tool()
    fake = tmp_path / "tokenizer.json"
    fake.write_bytes(b"{}")
    tk = tool.ledger(mini_repo(tmp_path), char_count, tokenizer_path=fake)["tokenizer"]
    assert tk["bytes"] == 2 and len(tk["sha256"]) == 64


def test_every_contract_file_exists_in_the_real_repo():
    """合同里登记的路径都能读到：登记了一个不存在的文件，回执和账本都会在这里断掉。"""
    tool = load_tool()
    doc = tool.ledger(REPO, char_count)
    assert set(doc["routes"]) == {"dance", "drama", "motion_transfer"}
    # dance 路线必读：2026-12-15 加入 dance-quality-system/README.md（19 → 20）
    assert doc["routes"]["dance"]["files"] == 20
    assert doc["entry"]["path"] == "SKILL.md"
