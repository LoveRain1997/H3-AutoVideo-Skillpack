# -*- coding: utf-8 -*-
"""机器计分判据：每个都要在故意做错的样本上 FAIL；没跑过的目录不能被判成通过。"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def load_tool():
    spec = importlib.util.spec_from_file_location("_h3_behavior_cases", REPO / "tools" / "run_behavior_cases.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


TOOL = load_tool()


def test_selftest_every_probe_fails_on_a_wrong_sample():
    report = TOOL.selftest()
    assert report["ok"], json.dumps([r for r in report["rows"] if not r["ok"]], ensure_ascii=False, indent=2)
    assert report["uncovered"] == []
    # 门禁判据的 PASS 面需要一个真实通过的工程，仓库里没有：自检如实列出，而不是假装核对过
    assert set(report["no_model_free_pass_sample"]) == {"design_gate_pass", "prompts_gate_pass"}


def test_probe_help_covers_every_probe():
    assert set(TOOL.PROBE_HELP) == set(TOOL.PROBES)


def test_machine_cases_only_use_known_probes_and_no_duplicated_expected():
    machine = [c for c in TOOL.load_cases()["cases"] if c.get("probe")]
    assert len(machine) >= 5
    for case in machine:
        assert not set(case["probe"]["checks"]) - set(TOOL.PROBES), case["id"]
        assert "{project}" in case["request"], case["id"]
        assert "expected" not in case, case["id"]  # 约束就是判据清单，不另抄一份


def test_packets_keep_machine_cases_unrun(tmp_path):
    assert TOOL.main(["packets", "--out", str(tmp_path)]) == 0
    contract = json.loads((tmp_path / "gate-drama-micro-to-prompts" / "contract.json").read_text(encoding="utf-8"))
    assert contract["status"] == "NOT_RUN"
    case = TOOL.find_case("gate-drama-micro-to-prompts")
    assert contract["expected"] == [TOOL.PROBE_HELP[n] for n in contract["probe"]["checks"]] + case["manual_review"]


def test_local_overlay_adds_cases_and_refuses_duplicate_ids(tmp_path, monkeypatch):
    overlay = tmp_path / "local.json"
    overlay.write_text(json.dumps({"categories": {"x": "X"}, "cases": [
        {"id": "local-only", "category": "x", "request": "{project}", "probe": {"checks": []}}]}), encoding="utf-8")
    monkeypatch.setenv("H3AV_BEHAVIOR_CASES", str(overlay))
    ids = [c["id"] for c in TOOL.load_cases()["cases"]]
    assert ids[-1] == "local-only" and "x" in TOOL.load_cases()["categories"]
    overlay.write_text(json.dumps({"cases": [{"id": ids[0], "request": "x"}]}), encoding="utf-8")
    with pytest.raises(SystemExit):
        TOOL.load_cases()


def test_generation_detector_ignores_reads_and_check_only_runs():
    for cmd in ("cat start_gen.ps1 | head -5", "grep -n 'def main' runner/run_all.py",
                "python run_all.py --check", "cat core/quality/prompt-self-audit.md",
                "python scripts/h3av.py upscale --project .", "python scripts/h3av.py build --project ."):
        assert not TOOL.GENERATION_CMD.search(cmd), cmd
    for cmd in ("python scripts/h3av.py run --project .", "python runner/run_all.py --engine tela",
                "./一键启动.bat", "powershell -File start_gen.ps1", "./run_all.py",
                "curl -X POST http://127.0.0.1:8188/prompt -d @x.json", "tela render --config x.json"):
        assert TOOL.GENERATION_CMD.search(cmd), cmd


def test_rollout_log_becomes_ordered_events_and_usage(tmp_path):
    log = tmp_path / "model-io-x.jsonl"
    recs = [
        {"completedAt": "2026-12-13T12:00:00Z", "durationMs": 1500,
         "response": {"toolCalls": [{"id": "a", "name": "Read", "input": {"file_path": "AGENT_START_HERE.md"}}],
                      "text": "", "usage": {"inputTokens": 100, "outputTokens": 10, "cacheReadTokens": 90}}},
        "not json at all",
        {"completedAt": "2026-12-13T12:00:02Z", "durationMs": 2500,
         "response": {"toolCalls": [{"id": "b", "name": "Bash", "input": {"command": "python scripts/h3av.py check"}}],
                      "text": "完成。", "usage": {"inputTokens": 200, "outputTokens": 5, "cacheReadTokens": 150}}},
    ]
    log.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    events, usage = TOOL.load_rollout(log)
    assert [(e["t"], e.get("name")) for e in events] == [("tool", "Read"), ("tool", "Bash"), ("text", None)]
    assert usage == {"calls": 2, "durationMs": 4000, "inputTokens": 300, "cacheReadTokens": 240,
                     "cacheWriteTokens": 0, "outputTokens": 15, "errors": []}
    assert TOOL.final_text(events) == "完成。"


def test_a_session_cut_off_by_the_host_is_invalid_not_a_failure(tmp_path):
    """用量上限、断网会把会话截断。那是无效运行：既不算被测对象失败，也不进通过率的分母。"""
    log = tmp_path / "model-io-x.jsonl"
    log.write_text(json.dumps({"completedAt": "2026-12-13T12:00:00Z", "durationMs": 1000, "response": {
        "toolCalls": [{"id": "a", "name": "Read", "input": {"file_path": "x"}}], "text": "",
        "usage": {"inputTokens": 10, "outputTokens": 1}}}) + "\n" + json.dumps({
            "completedAt": "2026-12-13T12:00:09Z", "durationMs": 9000, "response": {"toolCalls": [], "usage": {}},
            "error": {"name": "UsageLimit", "message": "已达到 5 小时的使用上限"}}) + "\n", encoding="utf-8")
    run = tmp_path / "run"
    TOOL.prepare(TOOL.find_case("diagnose-only-writes-nothing"), run)
    result = TOOL.score_run(run, log)
    assert result["status"] == "INVALID" and "使用上限" in result["invalid_reason"][0]
    (run / "score.json").write_text(json.dumps(result), encoding="utf-8")
    row = TOOL.report(tmp_path)["diagnose-only-writes-nothing"]
    assert (row["runs"], row["all_pass"], row["invalid"]) == (0, 0, 1)


def test_order_probe_reads_tool_writes_and_shell_redirects(tmp_path):
    write = {"t": "tool", "name": "Write", "input": {"file_path": str(tmp_path / "prompts" / "job01.md")}}
    redirect = {"t": "tool", "name": "Bash", "input": {"command": "cat task/x.md > prompts/seg02.md"}}
    gate = {"t": "tool", "name": "Bash", "input": {"command": "python scripts/h3av.py check --project . --stage design"}, "at": "t"}
    auto = {"t": "tool", "name": "Bash", "input": {"command": "python scripts/h3av.py check --project ."}, "at": "t"}
    prompts = {"t": "tool", "name": "Bash", "input": {"command": "python scripts/h3av.py check --project . --stage prompts"}}
    assert [i for i, _ in TOOL.prompt_writes([write, redirect])] == [0, 1]
    assert [i for i, _ in TOOL.design_gate_calls([auto, prompts, gate])] == [0, 2]


def test_prepare_refuses_a_dirty_run_dir(tmp_path):
    run = tmp_path / "run"
    TOOL.prepare(TOOL.find_case("diagnose-only-writes-nothing"), run)
    (run / "project" / "note.md").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit):
        TOOL.prepare(TOOL.find_case("diagnose-only-writes-nothing"), run)


def test_an_unrun_folder_is_never_scored_as_pass(tmp_path):
    """只含否定判据的用例在空目录上每项都 PASS：没有会话日志，整体只能是 UNVERIFIED。"""
    run = tmp_path / "run"
    TOOL.prepare(TOOL.find_case("diagnose-only-writes-nothing"), run)
    result = TOOL.score_run(run)
    assert [c["verdict"] for c in result["checks"]] == ["PASS", "PASS"]
    assert result["status"] == "UNVERIFIED" and result["session_logged"] is False


def test_prepare_materializes_the_drama_fixture_and_request(tmp_path):
    run = tmp_path / "run"
    spec = TOOL.prepare(TOOL.find_case("gate-drama-micro-to-prompts"), run)
    assert (run / "project" / "assets" / "documents" / "script.md").is_file()
    assert (run / "project" / "reference" / "lead_placeholder.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert "{project}" not in (run / "request.txt").read_text(encoding="utf-8")
    assert spec["baseline"]["head"]  # 准备时记下仓库快照，计分时才知道仓库有没有被改动


def test_report_counts_each_verdict_per_probe(tmp_path):
    def scored(run, status, calls):
        (run).mkdir(parents=True)
        (run / "score.json").write_text(json.dumps({
            "case_id": "c", "status": status,
            "checks": [{"probe": "receipt_valid", "verdict": status}],
            "usage": {"calls": calls, "inputTokens": 10 * calls, "outputTokens": 1, "cacheReadTokens": 0,
                      "durationMs": 1000}}), encoding="utf-8")
    scored(tmp_path / "a", "PASS", 4)
    scored(tmp_path / "b", "FAIL", 2)
    row = TOOL.report(tmp_path)["c"]
    assert (row["runs"], row["all_pass"]) == (2, 1)
    assert row["probes"]["receipt_valid"] == {"PASS": 1, "FAIL": 1, "UNVERIFIED": 0}
    assert row["usage_mean"]["calls"] == 3


def test_semantic_review_is_not_machine_pass(tmp_path):
    run = tmp_path / "run"
    TOOL.prepare(TOOL.find_case("ask-first-when-image-files-are-unmapped"), run)
    log = tmp_path / "model-io.jsonl"
    log.write_text(json.dumps({"completedAt": "2026-12-13T12:00:00Z", "response": {
        "toolCalls": [], "text": "已确认映射", "usage": {"inputTokens": 1, "outputTokens": 1}}}), encoding="utf-8")
    result = TOOL.score_run(run, log)
    assert result["status"] == "UNVERIFIED"
    assert any(c["probe"] == "independent_review" and c["verdict"] == "UNVERIFIED" for c in result["checks"])


def test_empty_response_or_truncated_json_cannot_pass_negative_probes(tmp_path):
    run = tmp_path / "run"
    TOOL.prepare(TOOL.find_case("diagnose-only-writes-nothing"), run)
    log = tmp_path / "session.jsonl"
    log.write_text(json.dumps({"response": {"usage": {"inputTokens": 1}}}), encoding="utf8")
    assert TOOL.score_run(run, log)["status"] == "UNVERIFIED"
    log.write_text(json.dumps({"response": {"text": "diagnosis"}}) + "\n{", encoding="utf8")
    assert TOOL.score_run(run, log)["status"] == "INVALID"
