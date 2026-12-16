# -*- coding: utf-8 -*-
"""Machine reading receipt: full-file hashes, stale detection, partial blocking."""
from __future__ import annotations

import json
import sys
import subprocess

import pytest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import reading_receipt as rr  # noqa: E402


def _mini_repo(tmp: Path) -> Path:
    root = tmp / "repo"
    (root / "core" / "quality").mkdir(parents=True)
    (root / "skills" / "demo").mkdir(parents=True)
    (root / "core" / "quality" / "route-reading-contract.json").write_text(json.dumps({
        "schema_version": "route-reading-contract/v1",
        "routes": {"dance": {"files": [
            {"path": "AGENT_START_HERE.md", "why": "entry"},
            {"path": "skills/demo/SKILL.md", "why": "demo"},
        ]}},
    }), encoding="utf-8")
    (root / "AGENT_START_HERE.md").write_text("line1\nline2\nline3\n", encoding="utf-8")
    (root / "skills" / "demo" / "SKILL.md").write_text("a\nb\n", encoding="utf-8")
    return root


def test_open_reads_full_files_and_verify_passes(tmp_path, monkeypatch):
    repo = _mini_repo(tmp_path)
    monkeypatch.setattr(rr, "REPO", repo)
    project = tmp_path / "project"
    project.mkdir()
    readings = []
    doc = rr.open_receipt(project, "dance", "full_music_mv", readings=readings)
    assert len(readings) == len(doc["files"])
    for entry, source in zip(doc["files"], readings):
        assert source["text"] == (repo / entry["path"]).read_text(encoding="utf8")
        assert entry["sha256"] == source["sha256"]
        assert "text" not in entry
    assert doc["files"][0]["covered_lines"] == "1-3"
    assert doc["files"][1]["covered_lines"] == "1-2"
    assert rr.verify_receipt(project, "dance", "full_music_mv") == []
    receipt = json.loads((project / "task" / "reading-receipt.json").read_text(encoding="utf-8"))
    assert receipt["contract_sha256"]


def test_changed_file_makes_receipt_stale(tmp_path, monkeypatch):
    repo = _mini_repo(tmp_path)
    monkeypatch.setattr(rr, "REPO", repo)
    project = tmp_path / "project"
    project.mkdir()
    rr.open_receipt(project, "dance", "full_music_mv")
    (repo / "skills" / "demo" / "SKILL.md").write_text("a\nb\nc\n", encoding="utf-8")
    errors = rr.verify_receipt(project, "dance", "full_music_mv")
    assert any(e["code"] == "E_READING_RECEIPT_STALE" for e in errors)


def test_partial_entry_blocks(tmp_path, monkeypatch):
    repo = _mini_repo(tmp_path)
    monkeypatch.setattr(rr, "REPO", repo)
    project = tmp_path / "project"
    project.mkdir()
    rr.open_receipt(project, "dance", "full_music_mv")
    receipt_path = project / "task" / "reading-receipt.json"
    doc = json.loads(receipt_path.read_text(encoding="utf-8"))
    doc["files"][0]["full"] = False
    doc["files"][0]["covered_lines"] = "1-1"
    receipt_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    errors = rr.verify_receipt(project, "dance", "full_music_mv")
    assert any(e["code"] == "E_READING_FILE_PARTIAL" for e in errors)


def test_missing_receipt_blocks(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    errors = rr.verify_receipt(project, "dance", "full_music_mv")
    assert errors and errors[0]["code"] == "E_READING_RECEIPT_MISSING"

def test_range_round_trip_and_stale_cursor(tmp_path, monkeypatch):
    repo = _mini_repo(tmp_path)
    monkeypatch.setattr(rr, "REPO", repo)
    rel = "skills/demo/SKILL.md"
    text = "first\r\n中文🎬abc长行\nthird\nfourth"
    (repo / rel).write_bytes(text.encode())
    plan = rr.reading_plan(tmp_path, "dance", "design")
    page = rr.reading_page(plan, rel, 2, 3, max_bytes=5)
    cursor = page["next_cursor"]
    result = page["text"]
    while page["next_cursor"]:
        page = rr.reading_page(plan, rel, cursor=page["next_cursor"], max_bytes=5, max_lines=1)
        assert 0 < len(page["text"].encode()) <= 5
        result += page["text"]
    assert result == "中文🎬abc长行\nthird\n"
    assert page["range_complete"] and page["end_line"] == 3
    assert not (tmp_path / rr.RECEIPT_REL).exists()
    for kwargs in ({"start": 0}, {"end": 9}, {"max_lines": 0}, {"start": 2, "max_bytes": 1}):
        with pytest.raises(ValueError):
            rr.reading_page(plan, rel, **kwargs)
    (repo / rel).write_text("changed", encoding="utf8")
    with pytest.raises(ValueError, match="stale"):
        rr.reading_page(plan, rel, cursor=cursor)


@pytest.mark.parametrize("route", ["dance", "drama", "motion_transfer"])
@pytest.mark.parametrize("engine", ["comfyui", "tela"])
def test_plan_respects_confirmed_platform_and_unknown(tmp_path, route, engine):
    import engine_lock
    project = {"mode": route, "engine": engine}
    engine_lock.attach_to_project(project, engine_lock.build_lock(engine))
    (tmp_path / "project.json").write_text(json.dumps(project))
    plan = rr.reading_plan(tmp_path, route, "preflight")
    assert plan["platform"]["engine"] == engine
    assert {x["path"] for x in plan["current"]} & set(rr.load_contract()["progressive"]["platforms"].values()) == {rr.load_contract()["progressive"]["platforms"][engine]}
    assert not rr.reading_plan(tmp_path, route, "build", "design_only")["current"]
    (tmp_path / "task").mkdir()
    other = "comfyui" if engine == "tela" else "tela"
    (tmp_path / "task/build-config.json").write_text(json.dumps({"engine": other}))
    conflict = rr.reading_plan(tmp_path, route, "build")
    assert conflict["platform"]["engine"] == "unknown"
    assert set(rr.load_contract()["progressive"]["platforms"].values()) <= {x["path"] for x in conflict["current"]}


def test_cli_plan_page_cannot_create_or_upgrade_receipt(tmp_path):
    (tmp_path / "project.json").write_text('{"mode":"dance","engine":"tela"}')
    def run(*args):
        return subprocess.run([sys.executable, "-X", "utf8", str(REPO / "scripts/h3av.py"),
                               "reading", *args, "--project", str(tmp_path)],
                              capture_output=True, text=True, encoding="utf8")
    plan = json.loads(run("plan", "--stage", "design").stdout)
    assert plan["platform"]["engine"] == "unknown"
    assert plan["on_demand"] and not plan["excluded"]
    assert run("plan", "--engine", "tela").returncode
    assert run("plan", "--route", "drama").returncode
    assert run("page", "--path", "../outside").returncode
    args = ("page", "--stage", "design", "--path", plan["current"][0]["path"], "--max-lines", "1")
    assert json.loads(run(*args).stdout)["next_cursor"]
    assert run("verify").returncode
    assert not (tmp_path / rr.RECEIPT_REL).exists()
    assert run("open").returncode == run("verify").returncode == 0
    receipt = tmp_path / rr.RECEIPT_REL
    before = receipt.read_bytes()
    assert run(*args).returncode == 0
    assert receipt.read_bytes() == before


def test_staged_registration_is_cumulative_and_migration_is_explicit(tmp_path):
    task = rr.detect_task_type(tmp_path, "dance")
    rr.open_receipt(tmp_path, "dance", task)
    old = (tmp_path / rr.RECEIPT_REL).read_bytes()
    with pytest.raises(ValueError, match="migrate"):
        rr.open_stage(tmp_path, "dance", task, "design")
    assert (tmp_path / rr.RECEIPT_REL).read_bytes() == old
    rr.open_stage(tmp_path, "dance", task, "design", migrate=True)
    assert rr.verify_receipt(tmp_path, "dance", stage="design")[0]["code"] == "E_READING_STAGE_MISSING"
    rr.open_stage(tmp_path, "dance", task, "intake")
    assert not rr.verify_receipt(tmp_path, "dance", stage="design")
    assert rr.verify_receipt(tmp_path, "dance", stage="prompts")
    assert rr.verify_receipt(tmp_path, "drama", stage="design")
    path = tmp_path / rr.RECEIPT_REL
    receipt = json.loads(path.read_text(encoding="utf8"))
    assert "files" not in receipt
    receipt["stages"]["design"]["files"].pop()
    path.write_text(json.dumps(receipt), encoding="utf8")
    assert rr.verify_receipt(tmp_path, "dance", stage="design")[0]["code"] == "E_READING_STAGE_STALE"


def test_staged_scope_engine_and_ledger(tmp_path):
    import engine_lock
    import prompt_audit_ledger as audit

    task = rr.detect_task_type(tmp_path, "drama")
    manifest = tmp_path / "project.manifest.json"
    manifest.write_text('{"delivery_scope":"prompts"}')
    for stage in rr.STAGES[:3]:
        rr.open_stage(tmp_path, "drama", task, stage)
    assert not rr.verify_receipt(tmp_path, "drama")
    with pytest.raises(ValueError, match="scope"):
        rr.open_stage(tmp_path, "drama", task, "build")
    text = "## 步骤台账\n| G2 | DONE | prompts/job01.md#S01 | |"
    assert audit.audit(tmp_path, "drama", text)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts/job01.md").write_text("S01", encoding="utf8")
    assert not audit.audit(tmp_path, "drama", text)
    manifest.write_text('{"delivery_scope":"generate"}')
    for stage in rr.STAGES[3:]:
        rr.open_stage(tmp_path, "drama", task, stage)
    assert not rr.verify_receipt(tmp_path, "drama")
    project = engine_lock.attach_to_project({"engine": "tela"}, engine_lock.build_lock("tela"))
    (tmp_path / "project.json").write_text(json.dumps(project))
    assert rr.verify_receipt(tmp_path, "drama")[0]["code"] == "E_READING_STAGE_STALE"


def test_cli_stage_roundtrip(tmp_path):
    (tmp_path / "project.json").write_text('{"mode":"drama"}')
    def command(*args):
        return subprocess.run([sys.executable, str(REPO / "scripts/h3av.py"), "reading",
                               *args, "--project", str(tmp_path), "--json"], capture_output=True)
    assert command("open", "--stage", "intake").returncode == 0
    assert command("verify", "--stage", "design").returncode != 0
    assert command("open", "--stage", "design").returncode == 0
    assert command("verify", "--stage", "design").returncode == 0
    assert command("open").returncode != 0
    assert command("open", "--migrate").returncode == 0
    assert command("verify").returncode == 0


@pytest.mark.parametrize("route", ["dance", "drama", "motion_transfer"])
def test_stage_materials_exist_and_entry_does_not_load_legacy_guides(tmp_path, route):
    for stage in rr.STAGES:
        plan = rr.reading_plan(tmp_path, route, stage)
        sources = {item["path"] for item in plan["current"]}
        assert sources and all((REPO / rel).is_file() for rel in sources)
        assert not {"AGENT_ROUTE_GUIDE.md", "SKILL_OPERATIONS.md"}.intersection(sources)
        assert all("dance-motion-chain" not in rel for rel in sources)
        if stage in ("intake", "design", "prompts"):
            assert all("python-script-generator" not in rel for rel in sources)
    assert any(item["path"] == "AGENT_ROUTE_GUIDE.md" for item in rr.required_files(route))


def test_task_next_recomputes_from_artifacts_and_respects_scope(tmp_path):
    (tmp_path / "project.manifest.json").write_text(json.dumps({
        "mode": "drama", "delivery_scope": "design_only", "current_stage": "completed"}))
    def query():
        before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
        result = subprocess.run([sys.executable, "-X", "utf8", str(REPO / "scripts/h3av.py"),
                                 "task", "next", str(tmp_path), "--json"],
                                capture_output=True, encoding="utf8")
        assert result.returncode == 0, result.stderr
        assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
        return json.loads(result.stdout)

    first = query()
    assert first["stage"] == "intake" and "--stage intake" in first["issues"][0]["action"]
    rr.open_stage(tmp_path, "drama", "episode", "intake")
    assert query()["stage"] == "design"
    rr.open_stage(tmp_path, "drama", "episode", "design")
    result = query()
    assert result["stage"] == "design" and result["action"] == "REPAIR"
    assert not result["verified"]
    assert "task/drama/drama-plan.json" in result["required_outputs"]
    assert all("tela-engine" not in item["path"] for item in result["materials"])


@pytest.mark.parametrize("content", ['{"execution":{"engine":"tela"}}',
                                     '{"execution":{"engine_locked":false}}', '{', '[]'])
def test_ambiguous_context_never_hides_platforms(tmp_path, content):
    import engine_lock
    project = {"mode": "dance"}
    engine_lock.attach_to_project(project, engine_lock.build_lock("comfyui"))
    (tmp_path / "project.json").write_text(json.dumps(project))
    (tmp_path / "task").mkdir()
    (tmp_path / "task/creative_context.json").write_text(content, encoding="utf-8-sig")
    plan = rr.reading_plan(tmp_path, "dance", "preflight")
    assert plan["platform"]["engine"] == "unknown"
    assert not plan["excluded"]
    assert set(rr.load_contract()["progressive"]["platforms"].values()) <= {
        item["path"] for item in plan["current"]}


def test_outline_ranges_and_cursor_isolation(tmp_path, monkeypatch):
    repo = _mini_repo(tmp_path)
    monkeypatch.setattr(rr, "REPO", repo)
    rel = "skills/demo/SKILL.md"
    (repo / rel).write_text("intro\n# 根\n~~~md\n## 示例\n~~~\n## 正文\n细节\n# 二", encoding="utf8")
    plan = rr.reading_plan(tmp_path, "dance", "design")
    page = rr.reading_page(plan, rel, outline=True, max_lines=2)
    assert page["text"] == "1-1 正文开头\n2-7 # 根\n"
    cursor = page["next_cursor"]
    assert rr.reading_page(plan, rel, outline=True, cursor=cursor)["text"] == "6-7 ## 正文\n8-8 # 二\n"
    with pytest.raises(ValueError):
        rr.reading_page(plan, rel, cursor=cursor)
    assert rr.reading_page(plan, rel, 6, 7)["text"] == "## 正文\n细节\n"


@pytest.mark.parametrize("route,stage,name", [
    ("dance", "design", "dance-director"), ("dance", "design", "dance-choreography"),
    ("drama", "design", "drama-director"), ("motion_transfer", "design", "video-reverse"),
    ("dance", "prompts", "h3-multimodal-prompt")])
def test_specialist_card_reachable(tmp_path, route, stage, name):
    plan = rr.reading_plan(tmp_path, route, stage)
    path = f"skills/{name}/SKILL.md"
    outline = rr.reading_page(plan, path, outline=True)
    span = next(row.split()[0] for row in outline["text"].splitlines() if "阶段执行卡" in row)
    card = rr.reading_page(plan, path, *map(int, span.split("-")))
    assert card["range_complete"] and card["text"].startswith("## 阶段执行卡")


@pytest.mark.parametrize("term,expected", [("a1", "A1"), ("K1", "K1"), ("猫爪颤肩", "A2"),
                                            ("K999999", None)])
def test_motion_search_matches_canonical_page(tmp_path, term, expected):
    result = subprocess.run([sys.executable, "-X", "utf8", str(REPO / "scripts/h3av.py"),
                             "knowledge", "search", "--motion", term, "--limit", "1"],
                            capture_output=True, encoding="utf8", check=True, cwd=tmp_path)
    data = json.loads(result.stdout)
    if not expected:
        assert not data["results"] and not data["total"]
        return
    hit, = data["results"]
    if term in ("a1", "K1"):
        assert data["total"] == 1
    assert hit["id"] == expected and hit["related"]
    plan = rr.reading_plan(tmp_path, "dance", "design")
    page = rr.reading_page(plan, data["source"], hit["heading_line"], hit["end_line"])
    assert data["sha256"] == page["sha256"]
    assert page["text"].startswith(hit["excerpt"])
    assert hit["excerpt"].startswith("### " + expected + " ")


@pytest.mark.parametrize("skill", ["story-developer", "asset-art-director", "galgame-director",
                                   "creative-orchestrator"])
def test_standalone_specialist_page(tmp_path, skill):
    cmd = [sys.executable, "-X", "utf8", str(REPO / "scripts/h3av.py"), "reading", "page", "--skill"]
    def page(*args):
        return subprocess.run(cmd + list(args), cwd=tmp_path, capture_output=True, encoding="utf8")
    outline = json.loads(page(skill, "--outline").stdout)
    assert "阶段执行卡" in outline["text"]
    assert "阶段执行卡" in json.loads(page(skill, "--end", "20").stdout)["text"]
    assert page(skill, "--stage", "build").returncode == 2
    assert page("../private").returncode == 2
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("declared", ["design_only", "prompts", "build", "generate"])
@pytest.mark.parametrize("requested", ["design_only", "prompts", "build", "generate"])
def test_delivery_scope_cannot_expand(tmp_path, declared, requested):
    order = ["design_only", "prompts", "build", "generate"]
    (tmp_path / "project.manifest.json").write_text(json.dumps({"delivery_scope": declared}))
    info = rr.delivery_scope(tmp_path)
    if order.index(requested) > order.index(declared):
        with pytest.raises(ValueError, match="exceeds"):
            rr.query_scope(info, requested, require_declared=True)
        with pytest.raises(ValueError, match="exceeds"):
            rr.reading_plan(tmp_path, "dance", "design", requested)
    else:
        assert rr.query_scope(info, requested, require_declared=True) == requested
        plan = rr.reading_plan(tmp_path, "dance", "design", requested)
        assert plan["declared_scope"] == declared and plan["delivery_scope"] == requested


@pytest.mark.parametrize("content", ["{", "[]", '{"delivery_scope":"invalid"}',
                                     '{"task":{"delivery_scope":"generate"}}'])
def test_ambiguous_scope_never_authorizes_progress(tmp_path, content):
    (tmp_path / "project.manifest.json").write_text('{"mode":"dance","delivery_scope":"design_only"}')
    (tmp_path / "task").mkdir()
    (tmp_path / "task/creative_context.json").write_text(content, encoding="utf8")
    diagnostic = rr.reading_plan(tmp_path, "dance", "intake")
    assert diagnostic["delivery_scope"] == "unknown" and diagnostic["scope_reasons"]
    with pytest.raises(ValueError, match="Resolve"):
        rr.reading_plan(tmp_path, "dance", "intake", "design_only")
    with pytest.raises(ValueError, match="Resolve"):
        rr.open_stage(tmp_path, "dance", rr.detect_task_type(tmp_path, "dance"), "intake")
    assert not (tmp_path / rr.RECEIPT_REL).exists()
    assert rr.delivery_scope(tmp_path)["scope"] == "unknown"


@pytest.mark.parametrize("declared", [None, "design_only"])
def test_task_next_requests_scope_before_reading(tmp_path, declared):
    manifest = {"mode": "drama"}
    if declared:
        manifest["delivery_scope"] = declared
    p = tmp_path / "project.manifest.json"
    p.write_text(json.dumps(manifest))
    before = p.read_bytes()
    cmd = [sys.executable, "-X", "utf8", str(REPO / "scripts/h3av.py"),
           "task", "next", str(tmp_path), "--scope", "generate", "--json"]
    result = subprocess.run(cmd, capture_output=True, encoding="utf8", check=True)
    doc = json.loads(result.stdout)
    assert doc["action"] == "DECLARE_SCOPE" and doc["stage"] == "intake"
    assert doc["declared_scope"] == (declared or "unknown")
    assert not (tmp_path / rr.RECEIPT_REL).exists() and p.read_bytes() == before


@pytest.mark.parametrize("route", ["dance", "drama", "motion_transfer"])
def test_split_specialist_sources_are_bound_without_full_injection(tmp_path, route):
    parent = "skills/h3-multimodal-prompt/SKILL.md"
    paths = rr.specialist_details(route, parent)
    assert len(paths) == (6 if route == "motion_transfer" else 5)
    design = rr.reading_plan(tmp_path, route, "design")
    assert set(paths).isdisjoint(row["path"] for row in design["on_demand"])
    plan = rr.reading_plan(tmp_path, route, "prompts")
    assert parent in {row["path"] for row in plan["current"]}
    assert set(paths) == {row["path"] for row in plan["on_demand"] if row.get("detail_for") == parent}
    assert set(paths).isdisjoint(row["path"] for row in plan["current"])
    assert set(paths) <= {row["path"] for row in rr.required_files(route)}
    for path in paths:
        assert rr.reading_page(plan, path, max_lines=1)["text"]
    readings = []
    record = rr.stage_record(tmp_path, route, "prompts", readings)
    assert {row["path"] for row in record["detail_sources"]} == set(paths)
    assert set(paths).isdisjoint(row["path"] for row in readings)
    task = rr.detect_task_type(tmp_path, route)
    for stage in rr.STAGES[:3]:
        rr.open_stage(tmp_path, route, task, stage)
    assert not rr.verify_receipt(tmp_path, route, stage="prompts")
    receipt = tmp_path / rr.RECEIPT_REL
    doc = json.loads(receipt.read_text(encoding="utf8"))
    doc["stages"]["prompts"]["detail_sources"][0]["sha256"] = "0" * 64
    receipt.write_text(json.dumps(doc), encoding="utf8")
    assert any(e["code"] == "E_READING_STAGE_STALE"
               for e in rr.verify_receipt(tmp_path, route, stage="prompts"))
