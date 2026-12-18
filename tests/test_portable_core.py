# -*- coding: utf-8 -*-
"""Portable Core tests: cross-Agent init, isolation, knowledge, offline safety."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CORE = REPO / "scripts" / "h3av.py"


def run(home: Path, *args, env_extra=None):
    # Tests must never initialize the real installed CF private library.
    env = dict(os.environ, H3AV_HOME=str(home), H3_PRIVATE_ROOT=str(home / "private"),
               PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-B", str(CORE), *args], cwd=str(REPO),
                          env=env, capture_output=True, text=True, encoding="utf-8")


class TestPortableCore(unittest.TestCase):
    def test_manifest_hash_ignores_line_endings(self):
        sys.path.insert(0, str(REPO / "scripts"))
        try:
            import h3av
        finally:
            sys.path.pop(0)
        self.assertIn(str(REPO), str(Path(h3av.__file__).resolve()))
        with tempfile.TemporaryDirectory() as d:
            lf = Path(d) / "a.py"
            crlf = Path(d) / "b.py"
            lf.write_bytes(b"x = 1\ny = 2\n")
            crlf.write_bytes(b"x = 1\r\ny = 2\r\n")
            expected = (len(lf.read_bytes()), hashlib.sha256(lf.read_bytes()).hexdigest())
            self.assertEqual(h3av.manifest_hash(lf), expected)
            self.assertEqual(h3av.manifest_hash(crlf), expected)
            # Windows checks out the launcher template with CRLF as well.
            template = Path(d) / "H3AutoVideo.bat.template"
            template.write_bytes(crlf.read_bytes())
            self.assertEqual(h3av.manifest_hash(template), expected)
            template.write_bytes(b"x = 2\r\ny = 2\r\n")
            self.assertNotEqual(h3av.manifest_hash(template), expected)
            # Binary fingerprints must still be sensitive to every byte.
            binary = Path(d) / "a.bin"
            binary.write_bytes(crlf.read_bytes())
            self.assertEqual(h3av.manifest_hash(binary),
                             (len(binary.read_bytes()), hashlib.sha256(binary.read_bytes()).hexdigest()))
            self.assertNotEqual(h3av.manifest_hash(binary), expected)

    def test_doctor_strict_alias_is_available(self):
        """`doctor --strict` 必须能被解析（发布门用），未初始化时按既有语义报 FAIL。"""
        self.assertEqual(run(self.home, "doctor", "--strict").returncode, 1)


    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "h3av"

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_init_then_idempotent(self):
        a = run(self.home, "init")
        self.assertEqual(a.returncode, 0, a.stdout + a.stderr)
        self.assertIn("H3AV INIT OK", a.stdout)
        self.assertTrue((self.home / "state" / "initialization.json").is_file())
        b = run(self.home, "init")
        self.assertIn("ALREADY INITIALIZED", b.stdout)
        c = run(self.home, "status")
        self.assertEqual(c.returncode, 0)
        self.assertIn("INITIALIZED", c.stdout)

    def test_data_home_is_outside_repo(self):
        run(self.home, "init")
        st = json.loads((self.home / "state" / "initialization.json").read_text(encoding="utf-8"))
        self.assertNotIn(str(REPO), str(self.home))
        self.assertEqual(st["data_home"], str(self.home))

    def test_private_data_never_written_to_repo(self):
        before = {p.name for p in REPO.iterdir()}
        run(self.home, "init")
        kd = Path(self.tmp.name) / "my_knowledge"
        kd.mkdir()
        (kd / "note.md").write_text("私人导演知识", encoding="utf-8")
        run(self.home, "knowledge", "register", str(kd), "--category", "drama")
        after = {p.name for p in REPO.iterdir()}
        self.assertEqual(before, after)

    def test_knowledge_register_read_only_and_search(self):
        run(self.home, "init")
        kd = Path(self.tmp.name) / "kd"
        kd.mkdir()
        (kd / "表演.md").write_text("情绪优先用眼神、呼吸与手部行为，不靠推近镜头。", encoding="utf-8")
        r = run(self.home, "knowledge", "register", str(kd), "--category", "drama")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("只读登记", r.stdout)
        self.assertTrue((kd / "表演.md").is_file())
        s = run(self.home, "knowledge", "search", "眼神")
        self.assertIn("表演.md", s.stdout)
        v = run(self.home, "knowledge", "verify")
        self.assertIn("verified", json.dumps(json.loads((self.home / "knowledge" / "manifest.json").read_text(encoding="utf-8"))))

    def test_secret_dir_rejected(self):
        run(self.home, "init")
        secret = Path(self.tmp.name) / "my_tokens"
        secret.mkdir()
        r = run(self.home, "knowledge", "register", str(secret))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("拒绝", r.stdout + r.stderr)

    def test_doctor_checks_permissions(self):
        run(self.home, "init")
        d = run(self.home, "doctor")
        self.assertEqual(d.returncode, 0, d.stdout + d.stderr)
        self.assertIn("DOCTOR OK", d.stdout)

    def test_update_check_offline_never_blocks(self):
        run(self.home, "init")
        r = run(self.home, "update", "--check", env_extra={
            "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue("OFFLINE" in r.stdout or "VERSION CHECK" in r.stdout)

    def test_update_check_is_report_only(self):
        run(self.home, "init")
        before = (self.home / "state" / "installation.json").read_text(encoding="utf-8")
        r = run(self.home, "update", "--check", env_extra={
            "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9"})
        after = (self.home / "state" / "installation.json").read_text(encoding="utf-8")
        self.assertEqual(before, after)
        self.assertNotIn("--apply", r.stdout)

    def test_skill_source_reports_actual_winner(self):
        run(self.home, "init")
        r = run(self.home, "skill-source")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("WINNER", r.stdout)

    def test_manifest_hashes_match_disk(self):
        """每条 sha256 必须与磁盘（LF 规范化）一致，不只是字段非空。

        只断言字段非空会长期假绿：文件改了、清单没跟上，测试照样通过，
        真正的一致性只能靠逐条比对。
        """
        mf = json.loads((REPO / "PACKAGE_MANIFEST.json").read_text(encoding="utf-8"))
        self.assertTrue(all(f.get("sha256") for f in mf["files"]))
        # Use the same normalization as the production manifest generator and doctor.
        # The independent fixtures above pin text/binary behavior and detect content drift.
        sys.path.insert(0, str(REPO / "scripts"))
        try:
            import h3av
        finally:
            sys.path.pop(0)
        self.assertEqual(Path(h3av.__file__).resolve(), CORE.resolve())

        bad = []
        for entry in mf["files"]:
            if entry["path"] == "PACKAGE_MANIFEST.json":
                continue                      # 自引用哈希天然不稳定
            p = REPO / entry["path"]
            if not p.is_file():
                bad.append(f"{entry['path']} (missing)")
            elif h3av.manifest_hash(p)[1] != entry["sha256"]:
                bad.append(entry["path"])
        self.assertEqual(bad, [], "清单与磁盘不一致：" + "、".join(bad[:10]))

    def test_version_file_semver(self):
        v = json.loads((REPO / "VERSION.json").read_text(encoding="utf-8"))
        self.assertRegex(v["package_version"], r"^\d+\.\d+\.\d+$")
        self.assertFalse(v["compatibility"]["hooks_required"])
        self.assertIn("dance", v["knowledge_revisions"])
        self.assertIn("drama", v["knowledge_revisions"])

    def test_version_command_reports_package_repo_and_upgrade_path(self):
        r = run(self.home, "version")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        v = json.loads((REPO / "VERSION.json").read_text(encoding="utf-8"))
        self.assertIn(v["package_version"], r.stdout)
        self.assertIn("https://github.com/", r.stdout)
        self.assertIn("pull --ff-only", r.stdout)          # 升级必须给出拉取步骤
        self.assertIn("doctor", r.stdout)                  # 以及自检步骤

    def test_version_command_json_is_machine_readable(self):
        r = run(self.home, "version", "--json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        payload = json.loads(r.stdout.strip().splitlines()[-1])
        v = json.loads((REPO / "VERSION.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["package_version"], v["package_version"])
        self.assertEqual(payload["repo"], f"https://github.com/{v['git']['repository']}")
        self.assertTrue(payload["core_version"])

    def test_version_flag_works_without_subcommand(self):
        r = run(self.home, "--version")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout.strip(), r"\d+\.\d+\.\d+")

    def test_manifest_version_follows_version_json(self):
        """包版本唯一权威是 VERSION.json；清单里的 version 必须由 manifest 命令同步。"""
        v = json.loads((REPO / "VERSION.json").read_text(encoding="utf-8"))
        mf = json.loads((REPO / "PACKAGE_MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(mf["version"], v["package_version"])

    def test_status_and_doctor_surface_version(self):
        run(self.home, "init")
        s = run(self.home, "status")
        v = json.loads((REPO / "VERSION.json").read_text(encoding="utf-8"))
        self.assertIn(v["package_version"], s.stdout)
        d = run(self.home, "doctor")
        self.assertIn(v["package_version"], d.stdout)

    def test_stale_install_snapshot_is_reported_not_hidden(self):
        """安装快照过期要如实说，并指出去哪里刷新——但不能变成构建失败。"""
        run(self.home, "init")
        inst = self.home / "state" / "installation.json"
        doc = json.loads(inst.read_text(encoding="utf-8"))
        doc["official"]["package_version"] = "0.5.0"
        inst.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        v = json.loads((REPO / "VERSION.json").read_text(encoding="utf-8"))
        s = run(self.home, "status")
        self.assertEqual(s.returncode, 0, s.stdout + s.stderr)
        self.assertIn("0.5.0", s.stdout)                    # 快照原值保留
        self.assertIn("已过期", s.stdout)                    # 明说过期
        self.assertIn(v["package_version"], s.stdout)       # 同时给出现状
        self.assertIn("init", s.stdout)                     # 给出刷新方式
        d = run(self.home, "doctor")
        self.assertEqual(d.returncode, 0, d.stdout + d.stderr)  # 记账过期不拦构建
        self.assertIn("安装记账过期", d.stdout)

    def test_init_refreshes_snapshot(self):
        run(self.home, "init")
        inst = self.home / "state" / "installation.json"
        doc = json.loads(inst.read_text(encoding="utf-8"))
        doc["official"]["package_version"] = "0.5.0"
        inst.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        run(self.home, "init")                              # 幂等重跑 = 刷新记账
        s = run(self.home, "status")
        self.assertIn("与仓库一致", s.stdout)
        self.assertNotIn("已过期", s.stdout)


class TestStageContext(unittest.TestCase):
    def test_bounded_original_pages_and_continuation(self):
        import importlib.util
        from unittest.mock import patch
        spec = importlib.util.spec_from_file_location("test_stage_reading", REPO / "tools/reading_receipt.py")
        rr = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rr)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "skill").mkdir()
            (root / "skill/SKILL.md").write_text("核心执行卡\n", encoding="utf-8")
            long_text = "专业规则与原始案例\n" * 1200
            (root / "long.md").write_text(long_text, encoding="utf-8")
            plan = {"route": "drama", "stage": "design",
                    "current": [{"path": "long.md", "why": "长原文"},
                                {"path": "skill/SKILL.md", "why": "核心卡"}],
                    "on_demand": [{"path": "not-loaded.md", "why": "按需"}]}
            with patch.object(rr, "REPO", root):
                packet = rr.stage_context(plan, max_bytes=512)
                self.assertEqual(packet["status"], "PARTIAL")
                self.assertLessEqual(packet["source_bytes"], 512)
                pages = packet["source_pages"]
                self.assertEqual([p["path"] for p in pages], ["skill/SKILL.md", "long.md"])
                self.assertEqual(pages[0]["text"], "核心执行卡\n")
                self.assertTrue(pages[0]["range_complete"])
                cursor = pages[1]["next_cursor"]
                restored = pages[1]["text"]
                while cursor:
                    page = rr.reading_page(plan, "long.md", cursor=cursor)
                    restored += page["text"]
                    cursor = page["next_cursor"]
                self.assertEqual(restored, long_text)
                self.assertFalse((root / rr.RECEIPT_REL).exists())


class TestDirectorOpportunities(unittest.TestCase):
    def test_catalog_projection_is_navigation_not_resolution(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("test_capability_navigation", REPO / "tools/capability_engine.py")
        ce = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ce)
        plan = {"route": "drama", "stage": "design", "platform": {"engine": "tela"},
                "current": [{"path": "skills/h3-camera-director/SKILL.md"}], "on_demand": []}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            result = ce.stage_opportunities(plan, root, repo=REPO)
            self.assertEqual(result["status"], "NAVIGATION_ONLY")
            rows = {row["id"]: row for group in result["groups"].values() for row in group}
            self.assertIn("creative.camera_design", rows)
            self.assertIn("video.condition.runtime_ref", rows)
            self.assertEqual(rows["video.continuity.addguide_chain"]["implementations"][0]["engine_relation"], "OTHER_ENGINE")
            self.assertEqual(rows["video.condition.runtime_ref"]["request_state"], "NOT_RECORDED")
            self.assertFalse((root / "task").exists())
            (root / "task").mkdir()
            (root / "task/capability-requests.json").write_text(json.dumps({
                "schema": "capability-request/v1", "requests": [
                    {"request_id": "r1", "capability_id": "video.condition.runtime_ref",
                     "necessity": "hard", "scope": {"job_id": "S02"}}]}), encoding="utf-8")
            result = ce.stage_opportunities(plan, root, repo=REPO)
            self.assertEqual(result["request_state"], "RECORDED_UNVERIFIED")
            self.assertEqual(result["recorded_requests"][0]["scope"], {"job_id": "S02"})


class TestGateRepair(unittest.TestCase):
    def test_format_and_decisions_are_separate_checks(self):
        import importlib.util
        from unittest.mock import patch
        spec = importlib.util.spec_from_file_location("test_gate_cli", CORE)
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "task").mkdir()
            (root / "task/creative_decisions.json").write_text("{}", encoding="utf-8")
            with patch.object(cli, "_gate_run_tool", side_effect=[
                    (1, "[FAIL] prompts/job01.md (E_TEST_FORMAT): broken\n", ""),
                    (0, "CREATIVE-DECISIONS OK\n", "")]) as called:
                state, issues, _ = cli._gate_format_check(root)
                self.assertEqual(called.call_count, 2)
                self.assertEqual(state, "BLOCKED")
                self.assertEqual(issues[0]["code"], "E_TEST_FORMAT")
            with patch.object(cli, "_gate_run_tool", side_effect=[
                    (0, "FINAL-FORMAT OK\n", ""), (2, "", "checker crashed")]):
                state, issues, _ = cli._gate_format_check(root)
                self.assertEqual(state, "NOT_RUN")
                self.assertEqual(issues[-1]["code"], "E_FORMAT_NOT_RUN")


class TestAuditBasis(unittest.TestCase):
    def test_design_changes_invalidate_audit_without_prompt_changes(self):
        import importlib.util
        from unittest.mock import patch
        spec = importlib.util.spec_from_file_location("test_audit_basis", REPO / "tools/check_deliverables.py")
        cd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cd)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "task/drama").mkdir(parents=True)
            (root / "prompts").mkdir()
            plan = root / "task/drama/drama-plan.json"
            plan.write_text('{"state":"seated"}', encoding="utf-8")
            (root / "prompts/job01.md").write_text("same prompt", encoding="utf-8")
            first = cd.audit_basis(root, "drama")
            plan.write_text('{"state":"lying"}', encoding="utf-8")
            second = cd.audit_basis(root, "drama")
            self.assertEqual(first["prompt_sha256"], second["prompt_sha256"])
            self.assertNotEqual(first["basis_sha256"], second["basis_sha256"])
            (root / "task/reference-map.json").write_text("{}", encoding="utf-8")
            third = cd.audit_basis(root, "drama")
            self.assertNotEqual(second["basis_sha256"], third["basis_sha256"])
            (root / "project.json").write_text("{}", encoding="utf-8")
            self.assertEqual(third["basis_sha256"], cd.audit_basis(root, "drama")["basis_sha256"])
            audit = root / "task/prompt-audit.md"
            audit.write_text("\n".join([
                "审计对象：job01", "审计依据：plan",
                "审计对象 SHA256：" + first["prompt_sha256"],
                "审计依据 SHA256：" + first["basis_sha256"],
                "G1 结论：PASS", "G2 结论：PASS", "G3 结论：PASS",
                "## G1 — Design Readiness", "## G2 — Batch Prompt Integrity",
                "## G3 — Whole-Work Consistency", "Final Recheck"]), encoding="utf-8")
            with patch.object(cd.reading_receipt, "verify_receipt", return_value=[]):
                res = cd.Result()
                cd._check_prompt_audit(audit, res, root=root, route="drama")
                self.assertIn("E_PROMPT_AUDIT_BASIS_MISMATCH", [row["code"] for row in res.errors])


class TestHostEntry(unittest.TestCase):
    def test_preview_attach_and_conflict_preserve_user_entry(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            home = root / "home"
            workspace = root / "project"
            workspace.mkdir()
            for host, filename in (("codex", "AGENTS.md"), ("claude", "CLAUDE.md"),
                                   ("gemini", "GEMINI.md")):
                args = ("host", "attach", "--host", host, "--workspace", str(workspace))
                p = run(home, *args)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(json.loads(p.stdout)["status"], "MISSING")
                target = workspace / filename
                self.assertFalse(target.exists())
                p = run(home, *args, "--apply")
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(json.loads(p.stdout)["status"], "CREATED")
                self.assertIn(str(REPO.resolve()), target.read_text(encoding="utf-8"))
                self.assertEqual(json.loads(run(home, *args, "--apply").stdout)["status"], "PRESENT")
                target.write_text("User project rules", encoding="utf-8")
                p = run(home, *args, "--apply")
                self.assertEqual(p.returncode, 1)
                self.assertEqual(json.loads(p.stdout)["status"], "CONFLICT")
                self.assertEqual(target.read_text(encoding="utf-8"), "User project rules")
            self.assertEqual(json.loads(run(home, "host", "status", "--host", "cursor",
                                           "--workspace", str(workspace)).stdout)["status"], "CONFLICT")


class TestRecoveryContext(unittest.TestCase):
    def test_recovery_uses_persisted_requirements_without_new_state(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("test_project_recovery", REPO / "tools/project_cli.py")
        pc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pc)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "task/drama").mkdir(parents=True)
            cc = root / "task/creative_context.json"
            req = [{"requirement_id": "REQ-01", "kind": "other",
                    "statement": "锁定背景，不改光线", "evidence_excerpt": "图1锁全背景"}]
            cc.write_text(json.dumps({"schema_version": "creative-context/v2",
                                      "task": {"route": "drama"}, "user_requirements": req},
                                     ensure_ascii=False), encoding="utf-8")
            mf = root / "project.manifest.json"
            mf.write_text(json.dumps({"current_stage": "completed",
                                      "user_confirmations": [{"kind": "generate", "at": "past"}]}),
                          encoding="utf-8")
            plan = root / "task/drama/drama-plan.json"
            plan.write_text("{}", encoding="utf-8")
            before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            packet = pc.recovery_context(root, "drama")
            self.assertEqual(packet["sections"]["user_requirements"]["value"], req)
            self.assertEqual(packet["sections"]["historical_confirmations"]["state"], "RECORDED_UNVERIFIED")
            self.assertNotIn("current_stage", packet["sections"]["project_identity"]["value"])
            self.assertEqual(next(a for a in packet["artifacts"] if a["artifact_id"] == "drama_plan")["state"],
                             "PRESENT_UNVERIFIED")
            limited = pc.recovery_context(root, "drama", max_bytes=8)
            self.assertLessEqual(limited["value_bytes"], 8)
            self.assertEqual(limited["sections"]["user_requirements"]["state"], "REQUIRES_READ")
            self.assertTrue(any(row["field"] == "/user_requirements" for row in limited["required_reads"]))
            after = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(before, after)
            cc.write_text("not JSON", encoding="utf-8")
            broken = pc.recovery_context(root, "drama")
            self.assertEqual(broken["sections"]["user_requirements"]["state"], "UNREADABLE")
            self.assertEqual(broken["status"], "PARTIAL")


if __name__ == "__main__":
    unittest.main()
