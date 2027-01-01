"""Execution efficiency tests split by responsibility (stage/reading, compiler/audit, cache/CLI)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from execution_test_support import *  # noqa: F401,F403


class StageTransactionTests(unittest.TestCase):
    def test_brief_has_working_commands_and_bounded_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for route in ("dance", "drama", "motion_transfer", "galgame"):
                write_json(root/"project.manifest.json", {"mode": route, "delivery_scope": "design_only"})
                def query(*args):
                    return json.loads(subprocess.check_output([
                        sys.executable, "-B", "-X", "utf8", str(REPO/"scripts/h3av.py"),
                        "task", "next", str(root), "--json", *args]))
                short = query("--brief")
                self.assertEqual(set(short), {"agent_head"})
                head = short["agent_head"]
                self.assertNotIn("instruction", head)
                self.assertTrue(head["required_outputs"])
                self.assertEqual("dance_job" in head["commands"], route == "dance")
                if route == "galgame":
                    self.assertEqual(head["director"], "galgame-director")
                    self.assertIn("--skill galgame-director", head["commands"]["reading_plan"])
                    self.assertNotIn("reading_open", head["commands"])
                    self.assertNotIn("decision_commands", head)
                else:
                    self.assertNotIn("reading_open", head["commands"])
                self.assertTrue(head["commands"]["recheck"].endswith("--brief"))
                self.assertEqual(head["recovery_status"], "ON_DEMAND")
                self.assertIn("reading page", head["read_source"])
                recovery = query("--section", "recovery")
                self.assertIn("recovery_context", recovery)
                self.assertNotIn("stage_context", recovery)
                self.assertEqual(recovery["action"], head["action"])
                sources = query("--section", "sources")
                self.assertIn("stage_context", sources)
                self.assertNotIn("recovery_context", sources)

    def test_case_repairs_are_narrow(self):
        motions = [{"origin": "original"}, {"origin": "adapted"}, {"origin": "original", "source": "keep"}]
        d = {"segments": [{"motions": motions}]}
        self.assertEqual(ac._normalize_design("dance_composition", d), 1)
        self.assertIsNone(motions[0]["source"])
        self.assertNotIn("source", motions[1])
        self.assertEqual(motions[2]["source"], "keep")
        rhythm = {"intentional_pauses": ["停顿一", "停顿二"]}
        self.assertEqual(ac._normalize_design("art_direction", {"director_intent": {"rhythm": rhythm}}), 1)
        self.assertEqual(rhythm["intentional_pauses"], "停顿一\n停顿二")

    def test_structured_edit_plan_commit_idempotence_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            comp, board = scaffold_dance_project(root)
            path = root / "task/storyboard.json"
            previous = path.read_bytes()
            op = {"op": "set", "target": "storyboard", "selector": {"shot_id": "SEG01-SH01"},
                  "field": "transition_kind", "value": "soft_dissolve"}
            request = {"operations": [op]}
            self.assertFalse(ac.apply_design(root, "dance", request)["applied"])
            self.assertEqual(path.read_bytes(), previous)
            invalid = {"operations": [op, dict(op, field="end", value="bad")]}
            with self.assertRaises(ValueError):
                ac.apply_design(root, "dance", invalid, write=True)
            self.assertEqual(path.read_bytes(), previous)
            self.assertTrue(ac.apply_design(root, "dance", request, write=True)["applied"])
            self.assertFalse(ac.apply_design(root, "dance", request, write=True)["applied"])
            self.assertEqual(json.loads(path.read_bytes())["segments"][0]["shots"][0]["transition_kind"], op["value"])
            for target in ("prompt_audit", "gate_status", "../escape", "segment_plan"):
                with self.assertRaises(ValueError):
                    ac.apply_design(root, "dance", {"artifacts": {target: {}}}, write=True)
            with self.assertRaises(ValueError):
                ac.apply_design(root, "dance", {"expected_sha256": {"storyboard": "old"}}, write=True)
            with self.assertRaisesRegex(ValueError, "locked"):
                ac.apply_design(root, "dance", {"artifacts": {"dance_composition": dict(comp, permission={})}}, write=True)

    def test_mid_commit_failure_restores_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a").write_bytes(b"before")
            original = os.replace
            def fail_second(src, dest):
                if Path(dest).name == "b":
                    raise OSError("injected")
                original(src, dest)
            with patch("os.replace", side_effect=fail_second), self.assertRaises(RuntimeError):
                ac._atomic_commit(root, {"a": b"new", "b": b"other"})
            self.assertEqual((root / "a").read_bytes(), b"before")
            self.assertFalse((root / "b").exists())

    def test_bind_only_declared_asset_role_and_segment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "reference/ref.png", "fixture")
            write_json(root / "assets/manifest.json", {"assets": [{"asset_id": "A1", "path": "reference/ref.png"}]})
            row = {"label": "<Picture 1>", "asset_id": "A1", "role": "identity", "source": "reference/ref.png",
                   "effective_scope": ["SEG01"]}
            mapping = {"assets": [row], "per_segment": {"SEG01": {}, "SEG02": {}}}
            op = {"op": "bind_asset", "target": "SEG01", "asset_id": "A1", "role": "identity"}
            ac._bind_asset(root, mapping, op)
            ac._bind_asset(root, mapping, op)
            self.assertEqual(mapping["per_segment"]["SEG01"]["add"], ["<Picture 1>"])
            for bad in (dict(op, target="SEG02"), dict(op, role="costume")):
                with self.assertRaises(ValueError):
                    ac._bind_asset(root, mapping, bad)

    def test_advance_respects_scope_and_stops_without_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "design_only"})
            base = [sys.executable, "-B", str(REPO / "scripts/h3av.py"), "task", "advance", str(root)]
            plan = subprocess.run(base + ["--plan", "--json"], capture_output=True)
            self.assertEqual(json.loads(plan.stdout)["stop_reason"], "PLANNED")
            self.assertFalse((root / "task").exists())
            for options, expected in ((["--until", "prompts", "--refresh-sources"], "NEEDS_CREATIVE_DESIGN"),
                                      (["--prepare"], "NEEDS_USER_AUTHORIZATION")):
                proc = subprocess.run(base + options, capture_output=True)
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertEqual(json.loads(proc.stdout)["stop_reason"], expected)
            self.assertFalse((root / "task/reading-receipt.json").exists())
            self.assertFalse((root / "prompts").exists())

    def test_section_cursor_and_stale_binding(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(rr, "REPO", Path(tmp)):
            doc = Path(tmp) / "source.md"
            write_text(doc, "# A\n## B\n正文\n## C\n后文\n")
            plan = {"current": [{"path": "source.md"}], "on_demand": [], "route": "dance", "stage": "design"}
            page = rr.reading_page(plan, "source.md", section="B", max_lines=1)
            more = rr.reading_page(plan, "source.md", cursor=page["next_cursor"])
            self.assertEqual(page["text"] + more["text"], "## B\n正文\n")
            write_text(doc, "# A\n## B\n变化\n## C\n后文\n")
            with self.assertRaises(ValueError):
                rr.reading_page(plan, "source.md", cursor=page["next_cursor"])

    def test_metrics_append_and_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rm.record(root, "first")
            with patch.object(Path, "read_text", side_effect=AssertionError("append must not read history")):
                rm.record(root, "second")
            with patch.object(rm, "ROTATE_BYTES", 1):
                rm.record(root, "third")
            self.assertEqual(rm.summary(root)["events"], {"first": 1, "second": 1, "third": 1})

    def test_incremental_deletion_and_exact_crlf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "task/storyboard.json"
            path.parent.mkdir()
            path.write_bytes(b"{}\r\n")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            write_json(root / "task/gate-status.json", {"schema_version": "gate-status/v3",
                       "contract": {"evidence": [{"path": "task/storyboard.json", "artifact_sha256": digest}]}})
            self.assertEqual(lc.check_changed(root, "dance")["state"], "NO_CHANGES")
            path.unlink()
            self.assertEqual(lc.check_changed(root, "dance")["state"], "BLOCKED")


class AdvanceStopReasonAndContextTests(unittest.TestCase):
    def test_prepare_plan_does_not_probe_or_write_runtime(self):
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = project_cli.project_prepare(root, plan=True)
            self.assertEqual(result["planned"], {"asset_repairs": []})
            self.assertEqual(list(root.iterdir()), [])

    def test_advance_attaches_task_context_without_second_query(self):
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "design_only"})
            result = project_cli.advance_stage(root)
            self.assertEqual(result["stop_reason"], "NEEDS_CREATIVE_DESIGN")
            task = result["task"]
            self.assertTrue(task["objective"])
            self.assertEqual(set(task["writing"]["guidance"]), {"共通", "舞蹈"})
            self.assertNotIn("writing", project_cli.next_action(root, metadata_only=True))
            self.assertEqual(project_cli.next_action(root, brief=True)["agent_head"]["writing"], task["writing"])
            payload = project_cli.next_action(root)
            self.assertIn("creative_brief", payload["agent_head"])
            self.assertNotIn("creative_brief", payload)
            self.assertNotIn("creative_handoff", payload)
            section = project_cli.next_action(root, section="capabilities")
            self.assertIn("creative_brief", section)
            self.assertNotIn("creative_brief", section["agent_head"])
            self.assertNotIn("creative_exploration", task)
            self.assertNotIn("creative_exploration", payload["agent_head"])
            self.assertIn("knowledge context", task["commands"]["dance_job"])
            details = project_cli._advance_task_context({"stage": "design", "knowledge_navigation": {}}, details=True)
            self.assertNotIn("creative_exploration", details)
            self.assertNotIn("stage_context", task)
            self.assertIn("--section sources", task["commands"]["sources"])
            self.assertFalse((root / "task/reading-receipt.json").exists())
            self.assertTrue(task["required_outputs"])
            self.assertIn("commands", task)

    def test_prompts_receive_direction_without_interview_or_material_reanalysis(self):
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
            write_json(root / "task/common/user-contract.json", {"constraints": [
                {"kind": "hard", "statement": "single dancer"}]})
            with patch("gate.check_stage", side_effect=[
                    {"status": "PASS"}, {"status": "BLOCKED", "issues": [{"code": "E_ARTIFACT_MISSING"}]}]), \
                    patch("artifact_compiler.compile_target", return_value={"status": "UNCHANGED"}):
                result = project_cli.advance_stage(root)
            self.assertEqual(result["task"]["stage"], "prompts")
            brief = result["task"]["creative_brief"]
            self.assertNotIn("instruction", brief)
            self.assertEqual(brief["user_contract"]["constraints"][0]["statement"], "single dancer")
            self.assertFalse((root / "task/creative-brief.json").exists())

    def test_cli_override_and_snapshot_match_runner_without_mutating_project(self):
        from engine_request_evidence import config_fingerprint
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "parameter-snapshot.json").write_bytes(b"snapshot")
            cfg = {"output": {"fps": 24}}
            last = {"execution": {"settings": {
                "megapixels": {"value": 1.2, "source": "cli"},
                "aspect_ratio": {"value": "9:16", "source": "cli"},
                "segments": {"value": ["S01"], "source": "cli"}}}}
            effective = {"output": {"fps": 24, "megapixels": 1.2, "aspect_ratio": "9:16",
                                    "sources": {"megapixels": "cli", "aspect_ratio": "cli"}}}
            expected = hashlib.sha256(json.dumps(effective, sort_keys=True).encode() + b"snapshot").hexdigest()
            self.assertEqual(config_fingerprint(root, cfg, last), expected)
            self.assertEqual(config_fingerprint(root, effective), expected)
            self.assertEqual(cfg, {"output": {"fps": 24}})

    def test_camera_request_locates_options_without_overriding_locked_camera(self):
        # R04/R05: creative_call no longer turns brief keywords into camera cases,
        # camera-method or choreography injections; explicit --use Skill/capability IDs
        # control only technical delivery and checks. Keyword retrieval via
        # _library_search remains available when the AI already knows the term.
        from scripts.h3av import _library_search
        import capability_engine as ce
        import reading_receipt as rr
        nav = rr.knowledge_browse("dance")
        self.assertNotIn("creative_exploration", nav)
        self.assertIn("knowledge search --semantic", nav["next"])
        lexical_hit = _library_search("camera", ["竖屏运镜案例"], 1)["results"][0]
        self.assertIn("竖屏运镜案例", lexical_hit["heading"])
        for request in ("拍一条竖屏手势舞，运镜丰富。", "机位固定，一镜到底，运镜要丰富"):
            with self.subTest(request=request):
                doc = ce.creative_call("dance", request, [])
                self.assertEqual(doc["request"], request)
                self.assertNotIn("camera_cases", doc)
                self.assertNotIn("camera_method", doc)
                self.assertNotIn("phrase_rehearsal", doc)
                self.assertNotIn("technical_check", doc)
                nav_domains = doc["capability_navigation"]["domains"]
                self.assertTrue(any("摄影" in d["domain"] for d in nav_domains))
                self.assertTrue(any("线稿" in d["domain"] or "关键帧" in d["domain"] for d in nav_domains))
                self.assertEqual(doc["execution"], "NOT_RUN")
        cam_doc = ce.creative_call("dance", "机位固定，一镜到底，运镜要丰富",
                                   ["h3-camera-director"])
        self.assertNotIn("camera_method", cam_doc)
        self.assertNotIn("phrase_rehearsal", cam_doc)
        self.assertNotIn("camera_cases", cam_doc)
        self.assertIn("h3-camera-director", [a["skill"] for a in cam_doc["planned"]])
        ch_doc = ce.creative_call("dance", "跳一支舞", ["dance-choreography"])
        self.assertNotIn("phrase_rehearsal", ch_doc)
        self.assertNotIn("camera_method", ch_doc)
        self.assertIn("dance-choreography", [a["skill"] for a in ch_doc["planned"]])

    def test_capability_discovery_and_technical_check_contract(self):
        # R04 §28.5 six problem scenarios: verify candidates are discoverable from
        # layered navigation (not that any specific capability is forced), and
        # explicit capability selection gets technical checks only.
        import capability_engine as ce
        scenarios = [
            ("drama", "两个人在狭窄走廊交换位置", "摄影与空间调度", "visual.storyboard_lineart"),
            ("drama", "人物突然从正常光照变成黑色剪影", "角色、场景与视觉参考", "visual.identity_anchor"),
            ("drama", "同一个人物在房间里来回踱步", "编舞、动作与表演", "creative.dance_choreography"),
            ("dance", "给角色制作原创歌曲MV", "音乐与声音设计", "creative.music_direction"),
            ("drama", "多集短剧中角色手臂逐渐恢复", "角色、场景与视觉参考", "visual.identity_anchor"),
            ("drama", "一个角色始终坐着讲故事", "音乐与声音设计", "audio.voice_generation"),
        ]
        for route, brief, expected_domain, _candidate in scenarios:
            with self.subTest(brief=brief):
                doc = ce.creative_call(route, brief, [])
                domains = {d["domain"]: d for d in doc["capability_navigation"]["domains"]}
                self.assertIn(expected_domain, domains)
                self.assertTrue(domains[expected_domain]["problems"])
                # All six problem scenarios see the full cross-domain discovery surface
                # without forcing lineart, LoRA or keyframes into the design.
                self.assertGreaterEqual(len(doc["capability_navigation"]["domains"]), 5)
                self.assertNotIn("status_note", doc)
                self.assertNotIn("technical_check", doc)
        # Explicit lineart selection is never forced by not selecting it.
        lineart = ce.creative_call("drama", "一个人坐在窗边发呆", ["visual.storyboard_lineart"])
        self.assertIn("technical_check", lineart)
        self.assertIn(lineart["technical_check"]["status"], ("OK", "TECHNICAL_GAPS"))
        self.assertEqual(lineart["technical_check"]["artistic_choice"], "BY_AI_DIRECTOR")
        audio = ce.creative_call("drama", "角色有内心独白", ["audio.voice_generation", "audio.music_generation"])
        voices = audio["technical_check"]["audio_implementations"]
        self.assertIn("voice_generation", str(voices))
        self.assertTrue(voices["audio.voice_generation"]["registered_options"])
        self.assertEqual(voices["audio.voice_generation"]["direction_reference"]["path"],
                         "skills/drama-director/references/audio-direction.md")
        self.assertEqual(voices["audio.music_generation"]["direction_reference"]["locator"], "## 从需求到声音")
        audio_refs = audio["technical_check"]["provider_knowledge"]["audio.voice_generation"]
        self.assertIn("drama-director", audio_refs["owner_skills"])
        self.assertTrue(any("audio-direction.md" in (row.get("notes") or "")
                            or "audio-direction.md" in (row.get("direction_reference") or {}).get("path", "")
                            for row in audio_refs["implementations"]))
        h3 = ce.creative_call("drama", "首尾帧镜头", ["video.h3.fl2va"])
        h3_ref = h3["technical_check"]["provider_knowledge"]["video.h3.fl2va"]
        self.assertIn("h3-multimodal-prompt", h3_ref["owner_skills"])
        self.assertIn("modes-and-references.md", h3_ref["implementations"][0]["notes"])
        # Unknown --use entry raises clearly instead of falling back to keyword routing.
        with self.assertRaises(ValueError):
            ce.creative_call("drama", "电影感很强", ["电影感"])

    def test_capability_owner_skills_lora_multiview_and_stage_filter(self):
        import subprocess
        import capability_engine as ce
        cat = ce.load_catalog()
        idx = ce.index_catalog(cat)
        skills = idx["skills"]
        for cid, cap in idx["capabilities"].items():
            with self.subTest(cid=cid):
                owners = cap.get("owner_skills") or []
                self.assertTrue(owners, f"{cid} has no owner_skills")
                for own in owners:
                    self.assertIn(own, skills)
                    self.assertTrue((REPO / skills[own]["path"]).is_file(), skills[own]["path"])
        for cid in ("visual.multi_view_identity", "reference.lora_adapter"):
            self.assertIn(cid, idx["capabilities"])
            impls = idx["implementations"][cid]
            self.assertTrue(impls)
            self.assertTrue(all((REPO / im["path"]).is_file() for im in impls if im.get("path")))

        base = {"route": "drama", "platform": {}, "current": [], "on_demand": []}
        design = ce.stage_opportunities(dict(base, stage="design"), REPO)
        self.assertEqual(len(design["domains"]), 6)
        vdom = next(d for d in design["domains"] if d["domain"] == "角色、场景与视觉参考")
        vcands = {c["id"] for c in vdom["candidates"]}
        self.assertIn("visual.multi_view_identity", vcands)
        self.assertIn("reference.lora_adapter", vcands)
        for d in design["domains"]:
            self.assertIn("capability list --id", d["detail_hint"])
            for c in d["candidates"]:
                self.assertTrue(c["owner_skills"], c["id"])

        prompts = ce.stage_opportunities(dict(base, stage="prompts"), REPO)
        pnames = {d["domain"] for d in prompts["domains"]}
        self.assertNotIn("关键帧、分镜与动作预演", pnames)
        self.assertIn("摄影与空间调度", pnames)

        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", str(REPO / "scripts/h3av.py"),
                               "capability", "list", "--domain", "角色、场景与视觉参考"],
                              cwd=str(REPO), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        cli_ids = {r["id"] for r in json.loads(proc.stdout)["results"]}
        self.assertTrue({"visual.multi_view_identity", "reference.lora_adapter"} <= cli_ids)

    def test_knowledge_chapter_on_demand_delivery_and_exclusion(self):
        # R05 §29.4: one shared section loader for all professional domains.
        import knowledge_architecture as ka
        targets = [
            ("references/film-directing-knowledge/ACTING.md", "## 2. 五个判断"),
            ("references/film-directing-knowledge/CAMERA-EDIT-SOUND.md", "## 1. 摄影：只改有动机的维度"),
            ("skills/dance-choreography/references/movement-and-continuity.md", "## 表演命题、发展与动力连续性"),
            ("references/film-directing-knowledge/LIGHTING-REVEAL.md", "## 1. 核心视觉机制：视觉揭示 + 视觉隐藏"),
            ("references/film-directing-knowledge/CAMERA-EDIT-SOUND.md", "## 3. 视觉分句与切点"),
            ("core/quality/reference-authority.md", "## 1. 默认锁定与创作空间"),
            ("skills/drama-director/references/audio-direction.md", "## 2. 对白的六种发声方式"),
            ("IMAGE_GEN.md", "### 权责表"),
            ("references/generation-continuity-policy.md", "## 5. 情况 C：真正连续镜头与三种执行机制"),
        ]
        for path, locator in targets:
            with self.subTest(locator=locator):
                outline = ka.chapter(path)
                self.assertEqual(outline["status"], "OUTLINE")
                self.assertTrue(any(h["locator"] == locator for h in outline["headings"]))
                sec = ka.chapter(path, locator=locator)
                self.assertEqual(sec["status"], "OK")
                self.assertIn(locator, sec["text"])
                self.assertEqual(sec["chars"], len(sec["text"]))
        miss = ka.chapter(targets[0][0], locator="## 不存在的章节标题xyz")
        self.assertEqual(miss["status"], "LOCATOR_UNRESOLVED")
        self.assertTrue(miss["candidates"])
        self.assertEqual(ka.chapter("../outside.md")["status"], "INVALID_PATH")
        # L3 style knowledge is default-excluded and must not be delivered via chapter.
        import reading_receipt as rr
        contract = rr.load_contract()
        l3_file = None
        for eid, entry in contract["progressive"]["knowledge_entries"].items():
            if entry.get("layer") == "L3" and entry.get("files"):
                f0 = entry["files"][0]
                l3_file = f0 if isinstance(f0, str) else f0.get("path")
                break
        if l3_file:
            blocked = ka.chapter(l3_file)
            self.assertEqual(blocked["status"], "EXCLUDED")
        # CLI surface works end-to-end.
        import subprocess
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", str(REPO / "scripts/h3av.py"),
                               "knowledge", "chapter", "--path", targets[0][0], "--locator", targets[0][1]],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "OK")

    def test_creative_decisions_optional_and_only_checks_execution_facts(self):
        # R07: creative_decisions.json is no longer a mandatory 8-section form.
        import jsonschema
        import final_format as ff
        from condition_ast import requirement_state
        route_units = json.loads((REPO / "core/quality/route-units.json").read_text(encoding="utf-8"))
        entry = route_units["routes"]["dance"]["artifact_contract"]["creative_decisions"]
        self.assertNotIn("required_scopes", entry)
        _scope, req = requirement_state(entry, {}, "build")
        self.assertEqual(req, "OPTIONAL")
        schema = json.loads((REPO / entry["schema"]).read_text(encoding="utf-8"))
        minimal = {"schema_version": 1, "mode": "dance"}
        jsonschema.validate(minimal, schema)
        jsonschema.validate({"schema_version": 1, "mode": "dance",
                             "boundaries": [{"from": "S01", "to": "S02",
                                             "transition": {"decision": "not_use", "type": "hard_cut"},
                                             "addguide": {"decision": "not_use"}}]}, schema)
        with tempfile.TemporaryDirectory() as tmp:
            dp = Path(tmp) / "creative_decisions.json"
            dp.write_text(json.dumps(minimal), encoding="utf-8")
            result = ff.collect(Path(tmp), decisions=dp)
            codes = [e["code"] for e in result["errors"]]
            self.assertNotIn("E_DECISIONS_MISSING", codes)
            self.assertNotIn("E_DECISIONS_REASON", codes)
            self.assertNotIn("E_DECISIONS_SUMMARY", codes)
            dp.write_text(json.dumps({"schema_version": 1, "mode": "dance",
                                      "boundaries": [{"from": "S01", "to": "S02",
                                                      "transition": {"decision": "bogus", "type": "hard_cut"}}]}),
                          encoding="utf-8")
            result2 = ff.collect(Path(tmp), decisions=dp)
            self.assertIn("E_DECISIONS_VALUE", [e["code"] for e in result2["errors"]])
            # Consumer-less mirror fields removed from schema and from self-validation loops.
            for orphan in ("reference_frames", "visual_effects", "lora", "summary"):
                self.assertNotIn(orphan, schema["properties"])
            dp.write_text(json.dumps({"schema_version": 1, "mode": "dance",
                                      "lora": [{"decision": "bogus"}],
                                      "visual_effects": [{"effect": "bogus"}]}), encoding="utf-8")
            result3 = ff.collect(Path(tmp), decisions=dp)
            self.assertEqual(result3["errors"], [])

    def test_storyboard_schema_fixed_camera_and_hard_cut_minimal(self):
        # R08: fixed camera does not invent motion path; plain hard cut needs no essay.
        import jsonschema
        schema = json.loads((REPO / "dance-quality-system/schemas/storyboard.schema.json").read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        # Minimal execution contract v2: only shot timeline + execution fields stay required.
        self.assertEqual(schema["$defs"]["shot"]["required"],
                         ["id", "start", "end"])
        minimal_shot = {"id": "SEG01-SH01", "start": 0, "end": 4}
        validator.validate({"schema": "storyboard/v2",
                            "segments": [{"id": "SEG01", "seconds": 4, "shots": [minimal_shot]}]})
        with self.assertRaises(jsonschema.ValidationError):
            validator.validate({"schema": "storyboard/v2", "segments": [{
                "id": "SEG01", "seconds": 4,
                "shots": [dict(minimal_shot, camera={"position": "正前方"})]}]})
        # Legacy storyboard/v1 keeps the artistic camera/music/state fields it used to accept.
        legacy_schema = json.loads((REPO / "dance-quality-system/schemas/storyboard.v1.schema.json").read_text(encoding="utf-8"))
        legacy_validator = jsonschema.Draft202012Validator(legacy_schema)
        fixed_shot = {"id": "SEG01-SH01", "start": 0, "end": 4, "size": "中景", "motion_refs": [],
                      "camera": {"movement": None, "position": "正前方 2 米平视"}}
        seg = {"id": "SEG01", "seconds": 4, "shots": [fixed_shot]}
        legacy_validator.validate({"schema": "storyboard/v1", "segments": [seg]})
        arc_shot = dict(fixed_shot, id="SEG01-SH02", start=4, end=8,
                        camera={"trajectory": [{"at": 4, "behavior": "从正面低机位逆时针环绕半圈", "end_framing": "侧后全身"}]})
        seg2 = {"id": "SEG01", "seconds": 8, "shots": [fixed_shot, arc_shot]}
        legacy_validator.validate({"schema": "storyboard/v1", "segments": [seg2]})
        with self.assertRaises(jsonschema.ValidationError):
            legacy_validator.validate({"schema": "storyboard/v1",
                                "segments": [{"id": "SEG01", "seconds": 4, "shots": [dict(fixed_shot, camera={})]}]})
        rich = dict(fixed_shot, music_interval={"start": 0, "end": 4}, start_state="抬手",
                    end_state="收手", transition_note="普通硬切")
        legacy_validator.validate({"schema": "storyboard/v1",
                            "segments": [{"id": "SEG01", "seconds": 4, "shots": [rich]}]})
        # Engineering gate E_SHOT_DESIGN_MISSING stays intact.
        from tools.h3_rules import prompt_contract as pc
        with tempfile.TemporaryDirectory() as tmp:
            seg_info, issue = pc._dance_segment(Path(tmp), 1)
            self.assertIsNone(seg_info)
            self.assertEqual(issue.code, "E_SHOT_DESIGN_MISSING")

    def test_camera_cases_are_found_through_the_shared_library(self):
        from scripts.h3av import _library_search
        for query in ("安全裤系列", "物理机位", "贴脸自拍", "手掌遮镜", "下俯上甩",
                      "上摇环绕", "正上方鱼眼", "腰裙特写", "曝光漂移"):
            with self.subTest(query=query):
                hit = _library_search("camera", [query], 1)["results"][0]
                self.assertEqual(hit["path"], "references/physical-camera-and-movement.md")
                self.assertIn("L1.camera_directing", hit["entry_ids"])
                self.assertIn(query, hit["heading"])

        for term in ("仰拍", "腰部180°环绕", "贴脸广角", "摄影机高度", "转身回眸",
                     "物理摄影机视角", "角色朝向", "白平衡", "身体角度"):
            with self.subTest(term=term):
                hit = _library_search("camera", [term], 1)["results"][0]
                self.assertEqual(hit["path"], "references/physical-camera-and-movement.md")

    def test_default_advance_exposes_route_practice_and_writing_commands(self):
        import project_cli
        for route, key in (("drama", "drama_job"), ("motion_transfer", "segment_context"),
                           ("galgame", "scene_context")):
            with self.subTest(route=route), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                write_json(root/"project.manifest.json", {"mode": route, "delivery_scope": "prompts"})
                result = project_cli.advance_stage(root)
                self.assertEqual(result["stop_reason"], "NEEDS_CREATIVE_DESIGN", result.get("issues"))
                task = result["task"]
                self.assertIn("creative_brief", task)
                self.assertIn("knowledge context", task["commands"][key])
                field = {"drama": "短剧", "motion_transfer": "迁移", "galgame": "互动"}[route]
                self.assertEqual(set(task["writing"]["guidance"]), {"共通", field})
                self.assertIn("--section capabilities", task["commands"]["capabilities"])
                self.assertNotIn("dance_job", task["commands"])
                self.assertNotIn("creative_exploration", task)
                if route == "drama":
                    self.assertTrue(set(task["drama_direction"]["chapters"]) >=
                                    {"L1.performance_directing", "L1.space_blocking", "L1.camera_directing"})
                menu = project_cli.next_action(root, section="capabilities")
                self.assertIn("music", [x["name"] for x in menu["knowledge_navigation"]["cross_route_libraries"]])
                self.assertNotIn("creative_exploration", menu["knowledge_navigation"])
                if route == "drama":
                    chapter = menu["drama_direction"]["chapters"]["L1.performance_directing"]
                    self.assertTrue(chapter["text"].startswith(chapter["locator"]))

    def test_dance_job_command_uses_inherited_slots_without_loading_unbound_lineart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root/"project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
            write_json(root/"task/common/user-contract.json", {
                "constraints": [{"statement": "Keep the costume"}], "open_questions": ["old question"],
                "approval_gates": ["upload"]})
            segments = [{"id": f"SEG0{i}", "shots": [{"id": f"S{i}", "motion_refs": ["M"]}]}
                        for i in range(1, 4)]
            write_json(root/"task/storyboard.json", {"segments": segments})
            write_json(root/"task/dance-composition.json", {"segments": [
                {"id": s["id"], "motions": [{"id": "M"}]} for s in segments]})
            write_json(root/"assets/manifest.json", {"assets": [
                {"kind": "storyboard_lineart", "asset_id": "REF"}]})
            (root/"assets/sketch.png").write_bytes(b"fixture without image content")
            write_json(root/"task/reference-map.json", {
                "assets": [{"asset_id": "REF", "label": "REF", "role": "camera_composition",
                            "source": "assets/sketch.png", "scope": "SEG01"}],
                "per_segment": {"SEG01": {"inherit_from": None, "add": ["REF"]},
                                "SEG03": {"inherit_from": None}}})
            def snapshot():
                return {p: p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}
            before = snapshot()
            cmd = [sys.executable, "-B", "-X", "utf8", str(REPO/"scripts/h3av.py"),
                   "knowledge", "context", "--project", str(root), "--job"]
            inherited = json.loads(subprocess.check_output([*cmd, "SEG02"]))
            boundaries = inherited["creative_brief"]["user_contract"]
            self.assertEqual(boundaries["constraints"], [{"statement": "Keep the costume"}])
            self.assertEqual(boundaries["approval_gates"], ["upload"])
            self.assertNotIn("open_questions", boundaries)
            self.assertNotIn("instruction", inherited["creative_brief"])
            slots = inherited["job"]["design"]["reference_preview"]
            self.assertEqual(slots[0]["asset_id"], "REF")
            self.assertNotIn("source", slots[0])
            import review_coverage
            review = review_coverage._design_slices(root, "dance", ["prompts/seg02.md"], ["prompts/seg02.md"])
            self.assertEqual(review["prompts/seg02.md"]["reference_preview"], slots)
            self.assertIn("cinematic multi-panel storyboard and camera-blocking reference only", inherited["lineart"]["text"])
            self.assertNotIn("lineart", json.loads(subprocess.check_output([*cmd, "SEG03"])))
            for args in (["UNKNOWN"], ["SEG01", "--route", "drama"], ["SEG01", "--shot", "S1"]):
                result = subprocess.run(cmd + args, capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn(b"Traceback", result.stderr)
            self.assertEqual(snapshot(), before)

    def test_mechanical_design_failure_is_internal_error_not_creative_decision(self):
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "design_only"})
            with patch.object(project_cli, "_design_transaction", side_effect=OSError("disk full")):
                result = project_cli.advance_stage(root)
            self.assertEqual(result["stop_reason"], "INTERNAL_ERROR")
            self.assertTrue(result["issues"][0]["mechanical"])
            self.assertIn("task", result)

    def test_unclassified_action_never_defaults_to_creative_decision(self):
        import project_cli
        result = project_cli._advance_result({"action": "NEW_UNMAPPED_ACTION", "next_query": "q"}, False)
        self.assertEqual(result["stop_reason"], "INTERNAL_ERROR")
        self.assertEqual(result["issues"][0]["code"], "E_ADVANCE_ACTION_UNCLASSIFIED")

    def test_video_completion_requires_run_evidence_not_only_merged_file(self):
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = {"mode": "drama", "merged_file": "output/merged.mp4",
                   "scenes": [{"id": "S01"}, {"id": "S02"}]}
            write_json(root / "project.json", cfg)
            segments = root / "segments"
            segments.mkdir()
            (segments / "S01.mp4").write_bytes(b"one")
            (segments / "S02.mp4").write_bytes(b"two")
            merged = root / "output/merged.mp4"
            merged.parent.mkdir()
            merged.write_bytes(b"merged")

            def digest(path):
                return hashlib.sha256(path.read_bytes()).hexdigest()

            write_json(root / "runs/r1/run.json", {"run_id": "r1", "config_sha256": "old-full-run"})
            # An untouched Job may legitimately reuse a run from an older full config.
            write_json(root / "runs/r0/run.json", {"run_id": "r0", "config_sha256": "older-config"})
            write_json(root / ".run_state.json", {
                "scene:S01": {"status": "completed", "file": "segments/S01.mp4",
                              "output_sha256": digest(segments / "S01.mp4"), "run_id": "r0",
                              "deps": {}},
                "scene:S02": {"status": "completed", "file": "segments/S02.mp4",
                              "output_sha256": digest(segments / "S02.mp4"), "run_id": "r1",
                              "deps": {"S01": digest(segments / "S01.mp4")}},
            })
            write_json(root / "task/last-run.json", {"delivery": {
                "scope": "full", "status": "merged", "missing": [], "selected": ["S01", "S02"],
                "expected_count": 2, "file": "output/merged.mp4",
                "sha256": digest(merged), "run_id": "r1"}})
            # The full merge must be current even if both old segment hashes still match.
            self.assertIsNone(project_cli._video_generation_completion(root, "drama"))
            current = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()
            write_json(root / "runs/r1/run.json", {"run_id": "r1", "config_sha256": current})
            done = project_cli._video_generation_completion(root, "drama")
            self.assertEqual(done["status"], "GENERATION_COMPLETE")
            self.assertEqual(done["segments"], ["S01", "S02"])
            write_json(root / "runs/r0/run.json", {"run_id": "wrong"})
            self.assertIsNone(project_cli._video_generation_completion(root, "drama"))
            write_json(root / "runs/r0/run.json", {"run_id": "r0", "config_sha256": "older-config"})
            last = root / "task/last-run.json"
            valid = json.loads(last.read_text(encoding="utf-8"))
            for field, bad in (("expected_count", "broken"), ("selected", 2), ("file", []),
                               ("run_id", "../runs/r1")):
                with self.subTest(field=field):
                    write_json(last, {"delivery": {**valid["delivery"], field: bad}})
                    self.assertIsNone(project_cli._video_generation_completion(root, "drama"))
            write_json(last, valid)
            # A present merged.mp4 with changed bytes is not completion.
            merged.write_bytes(b"stale")
            self.assertIsNone(project_cli._video_generation_completion(root, "drama"))

    def test_prepared_existing_movie_still_goes_to_final_gate(self):
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "project.manifest.json", {"mode": "motion_transfer", "delivery_scope": "generate"})
            with (patch.object(project_cli, "_design_transaction", return_value={}),
                  patch("artifact_compiler.compile_target", return_value={"status": "UNCHANGED"}),
                  patch("reading_receipt.locked_platform", return_value={"engine": "tela"}),
                  patch.object(project_cli, "project_prepare", return_value={"status": "READY"}),
                  patch.object(project_cli, "_video_generation_completion", return_value={"scope": "full"}),
                  patch("gate.check_stage", return_value={"status": "PASS"}) as check):
                doc = project_cli._walk(root, write=True, requested_scope=None, prepare=True)
            self.assertEqual(doc["action"], "DELIVER", doc)
            self.assertEqual(check.call_args.args[1], "final")
            self.assertEqual(doc["verified"][-3:], ["build", "preflight", "final"])

    def test_final_review_reaches_merged_seams_through_compact_advance(self):
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "project.manifest.json", {"mode": "motion_transfer", "delivery_scope": "generate"})
            done = {"scope": "full", "file": "output/merged.mp4", "segments": ["A", "B"]}
            def gate(project, stage, *args, **kwargs):
                if stage == "final":
                    return {"status": "BLOCKED", "issues": [{"code": "E_FINAL_REVIEW_MISSING"}]}
                return {"status": "PASS"}
            with (patch.object(project_cli, "_design_transaction", return_value={}),
                  patch("artifact_compiler.compile_target", return_value={"status": "UNCHANGED"}),
                  patch("reading_receipt.locked_platform", return_value={"engine": "tela"}),
                  patch.object(project_cli, "project_prepare", return_value={"status": "READY"}),
                  patch.object(project_cli, "_video_generation_completion", return_value=done),
                  patch("gate.check_stage", side_effect=gate)):
                doc = project_cli._walk(root, write=True, requested_scope=None, prepare=True)
                head = project_cli._next_payload(doc, None, True)["agent_head"]
            self.assertEqual(doc["action"], "PERFORM_SEMANTIC_REVIEW")
            self.assertIn("--merged", head["commands"]["merged_seams"])
            self.assertIn("--route motion_transfer", head["commands"]["merged_seams"])

    def test_missing_design_at_delivery_requires_repair_not_film_review(self):
        import project_cli
        blocked = {"status": "BLOCKED", "issues": [
            {"code": "E_ARTIFACT_MISSING", "artifact_id": "drama_plan"}]}
        with patch("gate.check_stage", return_value=blocked):
            out = project_cli._finalize_video_delivery(
                Path("."), "drama", {}, no_write=True, task_type=None)
        self.assertEqual(out["action"], "REPAIR")
        self.assertNotIn("semantic_review_head", out)

    def test_final_delivery_requires_final_gate_pass_not_generation_only(self):
        import project_cli
        completion = {"status": "GENERATION_COMPLETE", "scope": "full", "run_id": "r1",
                      "file": "output/merged.mp4", "sha256": "abc", "segments": ["S01"]}
        blocked = {"status": "BLOCKED", "issues": [
            {"code": "E_FINAL_REVIEW_MISSING", "artifact_id": "final-review",
             "reason": "最终交付缺 task/reviews/receipt.json"}]}
        with patch("gate.check_stage", return_value=blocked):
            out = project_cli._finalize_video_delivery(
                Path("."), "drama", completion, no_write=True, task_type=None)
        self.assertEqual(out["action"], "PERFORM_SEMANTIC_REVIEW")
        self.assertNotIn("delivery", out)
        self.assertEqual(out["generation"]["status"], "GENERATION_COMPLETE")
        with patch("gate.check_stage", return_value={"status": "PASS", "issues": []}):
            out = project_cli._finalize_video_delivery(
                Path("."), "drama", completion, no_write=True, task_type=None)
        self.assertEqual(out["action"], "DELIVER")
        self.assertEqual(out["delivery"]["status"], "COMPLETED")
        self.assertEqual(out["verified_add"], "final")

    def test_final_acceptance_records_unverified_scope_without_faking_observation(self):
        import project_cli
        import review_receipt as rr
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "output").mkdir()
            (root / "output/merged.mp4").write_bytes(b"film-v1")
            rr.write_receipt(
                root, reviewer="reviewer", artifacts=["output/merged.mp4"],
                verdict="PASS", visual_verification="verified", blocking_count=0,
                unverified_scope=["continuous_playback", "audio_listening"],
                evidence_reviewed=["contact_sheet", "dense_frames", "subtitle_band"])
            review = rr.inspect_review_state(root)
            self.assertEqual(rr.final_acceptance_errors(root, review), [])
            dims = rr.final_acceptance_dimensions(root, review)
            self.assertEqual(dims["state"], "ACCEPTED")
            self.assertFalse(dims["complete"])
            self.assertIn("audio_listening", dims["unverified_scope"])
            completion = {"status": "GENERATION_COMPLETE", "scope": "full", "file": "output/merged.mp4"}
            with patch("gate.check_stage", return_value={"status": "PASS", "issues": []}):
                out = project_cli._finalize_video_delivery(
                    root, "drama", completion, no_write=True, task_type=None)
            self.assertEqual(out["action"], "DELIVER")
            self.assertFalse(out["delivery"]["acceptance_complete"])
            self.assertIn("audio_listening", out["delivery"]["acceptance_note"])

    def test_full_verified_acceptance_reaches_acceptance_complete_true(self):
        # P0 regression: complete verification must not be rewritten into partial scope.
        import project_cli
        import review_receipt as rr
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "output").mkdir()
            (root / "output/merged.mp4").write_bytes(b"film-complete")
            rr.write_receipt(
                root, reviewer="reviewer", artifacts=["output/merged.mp4"],
                verdict="PASS", visual_verification="verified", blocking_count=0,
                unverified_scope=[],
                evidence_reviewed=["playback", "audio_listening"])
            review = rr.inspect_review_state(root)
            self.assertEqual(rr.final_acceptance_errors(root, review), [])
            dims = rr.final_acceptance_dimensions(root, review)
            self.assertTrue(dims["complete"])
            self.assertEqual(dims["unverified_scope"], [])
            self.assertIsNone(rr.partial_delivery_receipt(root))
            completion = {"status": "GENERATION_COMPLETE", "scope": "full", "file": "output/merged.mp4"}
            with patch("gate.check_stage", return_value={"status": "PASS", "issues": []}):
                out = project_cli._finalize_video_delivery(
                    root, "drama", completion, no_write=True, task_type=None)
            self.assertEqual(out["action"], "DELIVER")
            self.assertEqual(out["delivery"]["status"], "COMPLETED")
            self.assertTrue(out["delivery"]["acceptance_complete"])
            self.assertEqual(out["delivery"]["acceptance"]["unverified_scope"], [])
            self.assertNotIn("acceptance_note", out["delivery"])
            self.assertEqual(out["verified_add"], "final")

    def test_unobserved_visual_scope_delivers_with_not_run_but_defects_still_block(self):
        import project_cli
        import review_receipt as rr
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "output").mkdir()
            (root / "output/merged.mp4").write_bytes(b"film-v1")
            rr.write_receipt(
                root, reviewer="reviewer", artifacts=["output/merged.mp4"],
                verdict="PASS", visual_verification="not_run", blocking_count=0,
                unverified_scope=["visual_frames", "audio_listening"])
            review = rr.inspect_review_state(root)
            codes = {e["code"] for e in rr.final_acceptance_errors(root, review)}
            self.assertIn("E_FINAL_VISUAL_NOT_VERIFIED", codes)
            completion = {"status": "GENERATION_COMPLETE", "scope": "full", "file": "output/merged.mp4"}
            blocked = {"status": "BLOCKED", "issues": [
                {"code": "E_FINAL_VISUAL_NOT_VERIFIED", "artifact_id": "final-acceptance"}]}
            with patch("gate.check_stage", return_value=blocked):
                out = project_cli._finalize_video_delivery(
                    root, "drama", completion, no_write=True, task_type=None)
            self.assertEqual(out["action"], "DELIVER")
            self.assertEqual(out["delivery"]["acceptance"]["visual"], "not_run")
            self.assertFalse(out["delivery"]["acceptance_complete"])

            rr.write_receipt(
                root, reviewer="reviewer", artifacts=["output/merged.mp4"],
                verdict="FIX", visual_verification="not_run", blocking_count=1,
                unverified_scope=["visual_frames"])
            blocked_fix = {"status": "BLOCKED", "issues": [
                {"code": "E_FINAL_BLOCKING_OPEN", "artifact_id": "final-acceptance"},
                {"code": "E_FINAL_VISUAL_NOT_VERIFIED", "artifact_id": "final-acceptance"}]}
            with patch("gate.check_stage", return_value=blocked_fix):
                out2 = project_cli._finalize_video_delivery(
                    root, "drama", completion, no_write=True, task_type=None)
            self.assertNotEqual(out2["action"], "DELIVER")

    def test_audio_design_real_sample_block_but_native_prompt_not_blocked(self):
        import audio_decision
        plan = json.loads((REPO / "tests/fixtures/drama-plan.legacy.json").read_text(encoding="utf-8"))
        plan.pop("audio_strategy", None)
        # Native H3 prompt carries speech; absent audio strategy is advisory only, not blocking.
        issues = audio_decision.design_contract_issues(Path("."), plan)
        self.assertFalse(any(i.startswith("E_AUDIO_DESIGN_MISSING") for i in issues), issues)
        self.assertEqual(issues, [])
        plan["audio_strategy"] = "voice_reference"
        for profile in plan.get("voice_profiles") or []:
            profile["reference_audio_id"] = "missing-sample"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            issues = audio_decision.design_contract_issues(root, plan)
        self.assertTrue(any(i.startswith("E_AUDIO_VOICE_SAMPLE_INVALID") for i in issues), issues)

    def test_drama_audio_probe_runs_direct_timing_and_produce_preview_read_only(self):
        import project_cli
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "project.manifest.json", {"mode": "drama", "delivery_scope": "design_only"})
            plan = root / "task/drama/drama-plan.json"
            plan.parent.mkdir(parents=True)
            shutil.copyfile(REPO / "tests/fixtures/drama-plan.legacy.json", plan)
            doc = json.loads(plan.read_text(encoding="utf-8"))
            doc.pop("audio_strategy", None)
            plan.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
            before = plan.read_bytes()
            probe = project_cli._drama_audio_probe(root)
            self.assertEqual(probe["status"], "READ")
            self.assertEqual(probe["contract"]["state"], "PASS")
            self.assertIsNone(probe["direct"]["strategy"])
            self.assertFalse(probe["direct"]["explicit"])
            self.assertIn("先完成逐角色声音路线", probe["direct"]["next_step"])
            self.assertTrue(probe["timing"]["needs_revision"])
            self.assertEqual(probe["produce"]["status"], "NEEDS_AUDIO_DESIGN")
            self.assertEqual(plan.read_bytes(), before)




    def test_advance_task_merges_automatic_probe_results(self):
        import project_cli
        doc = {"auto_mechanics": {"capability_sync": {"status": "PASS"}},
               "stage_context": {"status": "AVAILABLE"}}
        task = project_cli._advance_task_context(doc)
        self.assertEqual(task["auto_mechanics"]["capability_sync"]["status"], "PASS")
        self.assertNotIn("stage_context", task)
        self.assertIn("stage_context", project_cli._advance_task_context(doc, details=True))

    def test_advance_task_surfaces_stage_scoped_director_decisions(self):
        import project_cli
        doc = {"route": "drama", "stage": "design", "action": "REPAIR"}
        self.assertNotIn("director_decisions", project_cli._advance_task_context(doc))
        focus = project_cli._director_decision_focus(doc)
        self.assertEqual(focus["states"], ["DECIDED", "NOT_APPLICABLE", "UNRESOLVED"])
        design_ids = [item["id"] for item in focus["items"]]
        self.assertEqual(design_ids, [f"CAP{n:02d}" for n in range(1, 9)])
        self.assertNotIn("G01", design_ids)
        self.assertNotIn("D01", design_ids)
        self.assertNotIn("S01", design_ids)
        design_rows = {item["id"]: item["question"] for item in focus["items"]}
        self.assertIn("单窗帧数", design_rows["CAP01"])
        self.assertNotIn("124 帧", design_rows["CAP01"])
        self.assertIn("不支持", design_rows["CAP06"])
        self.assertIn("唯一艺术权威", focus["instruction"])
        self.assertIn("不要求决策理由 JSON", focus["instruction"])
        self.assertNotIn("强制考虑不等于强制记录", focus["instruction"])
        self.assertNotIn("0–10", focus["instruction"])
        self.assertGreater(focus["specialized_available"], 0)
        self.assertNotIn("E01", design_ids)
        expanded = project_cli._director_decision_focus(
            {"route": "drama", "stage": "design"}, details=True)
        expanded_ids = [item["id"] for item in expanded["items"]]
        self.assertIn("D01", expanded_ids)
        self.assertIn("S01", expanded_ids)
        self.assertGreater(len(expanded_ids), 8)
        prompt_focus = project_cli._advance_task_context(
            {"route": "drama", "stage": "prompts"})["director_decisions"]
        prompt_ids = [item["id"] for item in prompt_focus["items"]]
        self.assertIn("E01", prompt_ids)
        self.assertIn("E06", prompt_ids)
        self.assertNotIn("D01", prompt_ids)
        build_focus = project_cli._advance_task_context(
            {"route": "motion_transfer", "stage": "build"})["director_decisions"]
        self.assertIn("M02", [item["id"] for item in build_focus["items"]])
        # route-less docs (e.g. unit-level projections) stay unchanged
        self.assertNotIn("director_decisions", project_cli._advance_task_context(
            {"stage": "design"}))

    def test_director_focus_resumes_with_selected_sources_only(self):
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root/"project.manifest.json", {"mode": "drama", "delivery_scope": "prompts"})
            write_json(root/"task/creative_context.json", {"knowledge_policy": {
                "select": ["L2.micro_expression"], "exclude": ["L2.combat_melee"]}})
            original = (root/"task/creative_context.json").read_bytes()
            self.assertNotIn("director_decisions", project_cli.advance_stage(root)["task"])
            focus = project_cli.next_action(root, section="capabilities")["director_decisions"]
            self.assertEqual(project_cli.advance_stage(root, details=True)["task"]["director_decisions"],
                             project_cli.next_action(root, section="capabilities", details=True)["director_decisions"])
            self.assertEqual(original, (root/"task/creative_context.json").read_bytes())
            self.assertIn("L2.micro_expression", focus["selected_sources"])
            self.assertNotIn("L2.combat_melee", focus["selected_sources"])
            ids = [q["id"] for q in focus["items"]]
            self.assertEqual(ids, [f"CAP{n:02d}" for n in range(1, 9)])
            self.assertGreater(focus["specialized_available"], 0)
            self.assertNotIn("director_decisions", project_cli.next_action(root, section="sources"))

    def test_decision_registry_is_route_scoped_and_prompt_local(self):
        import project_cli
        for route in ("dance", "drama", "motion_transfer", "galgame"):
            for stage in ("design", "prompts", "build", "final"):
                doc = {"route": route, "stage": stage, "knowledge_navigation": {
                    "selected": [{"id": "L2.micro_expression", "files": [{"path": "source.md"}]}]}}
                focus = project_cli._director_decision_focus(doc)
                self.assertTrue(focus["items"])
                if stage == "design":
                    import review_coverage
                    self.assertEqual(focus["shot_direction"], review_coverage.shot_direction(route))
                    self.assertIn("visibility", focus["shot_direction"])
                    self.assertEqual("camera_cause" in focus["shot_direction"], route != "galgame")
                    route_ids = [q["id"] for q in focus["items"]]
                    for cap in [f"CAP{n:02d}" for n in range(1, 9)]:
                        if route == "galgame":
                            self.assertNotIn(cap, route_ids)
                        else:
                            self.assertIn(cap, route_ids)
                else:
                    self.assertNotIn("shot_direction", focus)
                if route == "galgame":
                    self.assertNotIn("LoRA", str(focus))
                    self.assertNotIn("Job", str(focus))
                if stage != "design":
                    self.assertNotIn("selected_sources", focus)
                if stage == "design" and route == "motion_transfer":
                    expanded = project_cli._director_decision_focus(
                        {"route": route, "stage": stage}, details=True)
                    self.assertIn("M03", [q["id"] for q in expanded["items"]])


    def test_capability_sync_probe_summarizes_and_never_decides(self):
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(project_cli._capability_sync_probe(root)["status"], "NOT_READY")
            write_json(root / "task/capability-requests.json", {"requests": []})
            synced = {"status": "PASS", "updated": ["task/capability-discovery.json"],
                      "issues": [], "summary": {"hard_blocked": False}}
            with patch("capability_engine.sync", return_value=synced) as call:
                probe = project_cli._capability_sync_probe(root)
            self.assertEqual(probe["status"], "PASS")
            self.assertEqual(probe["updated"], ["task/capability-discovery.json"])
            self.assertEqual(probe["issue_count"], 0)
            call.assert_called_once_with(root, generate_config=True)

class ReadingExecutionTests(unittest.TestCase):
    def test_execution_card_is_bounded_and_index_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_text(root / "skills/alpha/SKILL.md", "核心执行卡 A\n" * 20)
            write_text(root / "skills/beta/SKILL.md", "核心执行卡 B\n" * 20)
            write_text(root / "core/long.md", "长专业规则\n" * 2000)
            plan = {"route": "dance", "stage": "design",
                    "current": [{"path": "skills/alpha/SKILL.md", "why": "核心"},
                                {"path": "core/long.md", "why": "专业规则"},
                                {"path": "skills/beta/SKILL.md", "why": "核心"}],
                    "on_demand": []}
            with patch.object(rr, "REPO", root):
                card = rr.stage_execution_card(plan, max_bytes=1024)
            self.assertEqual(card["status"], "EXECUTION_CARD")
            self.assertLessEqual(card["source_bytes"], 1024)
            self.assertEqual([p["path"] for p in card["execution_cards"]],
                             ["skills/alpha/SKILL.md", "skills/beta/SKILL.md"])
            self.assertEqual(len(card["sources_index"]), 3)
            self.assertEqual(card["pending_sections"], ["core/long.md"])
            self.assertIn("core/long.md", [i["path"] for i in card["sources_index"]])
            self.assertNotIn("长专业规则\n长专业规则", json.dumps(card, ensure_ascii=False))

    def test_route_scoped_identity_tolerates_unrelated_contract_change(self):
        route_hash = rr.route_contract_sha256("dance")
        self.assertEqual(route_hash, rr.route_contract_sha256("dance"))
        self.assertNotEqual(route_hash, rr.route_contract_sha256("drama"))
        current = rr._identity("dance", "full_music_mv")
        unrelated = dict(current, contract_sha256="old-global-hash")
        self.assertTrue(rr._identity_compatible(unrelated, current))
        affected = dict(current, contract_sha256="old-global-hash",
                        route_contract_sha256="different-route-slice")
        self.assertFalse(rr._identity_compatible(affected, current))
        self.assertFalse(rr._identity_compatible(dict(current, route="drama"), current))
        self.assertTrue(rr._identity_compatible(
            dict(current, contract_sha256="x", route_contract_sha256=None), current) is False)

    def test_verify_stages_reports_changes_and_skill_reload_flag(self):
        intake = {"files": [{"path": "skills/dance-director/SKILL.md", "sha256": "a"},
                            {"path": "task/creative_context.json", "sha256": "c1"}],
                  "detail_sources": [], "engine": None}
        design = {"files": [{"path": "skills/dance-choreography/SKILL.md", "sha256": "b"}],
                  "detail_sources": [], "engine": None}
        stored = {"intake": copy.deepcopy(intake), "design": copy.deepcopy(design)}

        def fake_stage_record(root, route, stage, readings=None, _fingerprints=None):
            if stage == "intake":
                rec = copy.deepcopy(intake)
                rec["files"][0]["sha256"] = "a2"  # skill source changed
                rec["files"][1]["sha256"] = "c2"  # project state changed
                return rec
            return copy.deepcopy(design)

        doc = {"stages": stored}
        with patch.object(rr, "stage_record", side_effect=fake_stage_record), \
                patch.object(rr, "reading_plan", return_value={"delivery_scope": "prompts"}):
            issues = rr.verify_stages(Path("."), "dance", doc, "design")
        self.assertEqual(len(issues), 1)
        issue = issues[0]
        self.assertEqual(issue["code"], "E_READING_STAGE_STALE")
        self.assertEqual(issue["stage"], "intake")
        self.assertEqual(issue["changes"]["modified"],
                         ["skills/dance-director/SKILL.md", "task/creative_context.json"])
        self.assertTrue(issue["changes"]["requires_source_reload"])
        self.assertIn("skill_source", issue["changes"]["changed_kinds"])
        self.assertIn("project_state", issue["changes"]["changed_kinds"])
        self.assertFalse(issue["requires_intake_reset"])

    def test_project_state_only_change_does_not_require_skill_reload(self):
        rec = {"files": [{"path": "task/creative_context.json", "sha256": "old"}],
               "detail_sources": [], "engine": None}
        current = {"files": [{"path": "task/creative_context.json", "sha256": "new"}],
                   "detail_sources": [], "engine": None}
        diff = rr._record_diff(rec, current)
        self.assertEqual(diff["modified"], ["task/creative_context.json"])
        self.assertFalse(diff["requires_source_reload"])

    def test_verify_receipt_missing_and_status_resume_shape(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
            issues = rr.verify_receipt(root, "dance")
            self.assertEqual(issues[0]["code"], "E_READING_RECEIPT_MISSING")
            status = rr.reading_status(root, "dance", "full_music_mv", "design")
            self.assertEqual(status["status"], "NO_RECEIPT")
            resume = rr.reading_resume(root, "dance", "full_music_mv", "design")
            self.assertEqual(resume["status"], "NO_RECEIPT")
            self.assertIn("next", resume)
            self.assertNotIn("stage_context", resume)

class ContractServiceTests(unittest.TestCase):
    def test_drama_draft_and_all_transaction_errors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_json(root / "project.manifest.json", {"project_id": "draft", "mode": "drama"})
            data = cs.scaffold_artifact(root, "drama", "drama_plan", scope="prompts")
            draft = json.loads(data["content"])
            self.assertEqual(draft["schema_version"], "drama-director-plan/v2")
            self.assertEqual(draft["status"], "draft")
            self.assertIn("mode", data["row_templates"]["cameraDesign"])
            self.assertNotIn("locked_rationale", data["row_templates"]["cameraDesign"])
            self.assertIn("sync_mode", data["row_templates"]["dialogueEvent"])
            self.assertIn("line_id", data["row_templates"]["dialogueEvent"])
            self.assertNotIn("character_id", data["row_templates"]["dialogueEvent"])
            self.assertNotIn("text", data["row_templates"]["dialogueEvent"])
            self.assertIn("sync_requirement", data["row_templates"]["soundEvent"])
            self.assertIn("vocal_mode", data["row_templates"]["dialogueLine"])
            scene = draft["scenes"][0]
            # Art-only scene objects are optional and no longer scaffolded as empty shells.
            self.assertNotIn("scene_timeline", scene)
            self.assertNotIn("blocking", scene)
            self.assertFalse((root / data["path"]).exists())
            with self.assertRaises(ac.DesignValidationError) as exc:
                ac.apply_design(root, "drama", {"artifacts":{"drama_plan":draft}}, write=True)
            # Transaction rejected atomically with real schema issues (not a fixed padded count).
            self.assertGreaterEqual(len(exc.exception.issues), 1)
            self.assertTrue(any("scene_time_range" in str(i.get("path", "")) or
                                "scene_end" in str(i.get("path", ""))
                                for i in exc.exception.issues if isinstance(i, dict)))
            self.assertFalse((root / data["path"]).exists())
            write_json(root / data["path"], draft)
            result = cs.validate_artifact(root, "drama", "drama_plan", scope="prompts")
            self.assertTrue(any(i.get("code") == "E_SCHEMA_INVALID" for i in result["issues"]))
            job = scene["jobs"][0]
            job.update(scene_time_range=[0, 5], shot_refs=None)
            scene["shots"][0]["scene_end"] = 5
            draft.pop("source_refs", None)
            draft.setdefault("dialogue_lines", []).append({"line_id": "LINE-01", "character_id": "C",
                                                           "text": "x", "device": None})
            draft["voice_profiles"] = [{"voice_description":"dry measured tone"}]
            self.assertGreater(ac._normalize_design("drama_plan", draft), 0)
            self.assertEqual(draft["source_refs"], [])
            self.assertNotIn("device", draft["dialogue_lines"][0])
            self.assertEqual(job["shot_refs"], ["SC01-SH01"])
            self.assertEqual(job["duration_seconds"], 5)
            self.assertEqual(ac._normalize_design("drama_plan", draft), 0)

    def test_prompt_local_check_uses_only_current_speakers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            job = {"scene_time_range":[0,6],"shot_refs":["SH01"]}
            scene = {"jobs":[job], "scene_timeline":{"dialogue_events":[{"start":1,"line_id":"L"}]}}
            plan = {"schema_version":"drama-director-plan/v2","scenes":[scene],
                    "dialogue_lines":[{"line_id":"L","voice_profile_id":"V","text":"你好"}],
                    "voice_profiles":[
                        {"voice_id":"V","voice_description":"quiet steady voice"},
                        # Off-screen character has no voice_description: must not cause false errors.
                        {"voice_id":"V-OFF","character_id":"C-OFF"}]}
            write_json(root / "task/drama/drama-plan.json", plan)
            target = root / "prompts/job01.md"
            # Native prompt writing does not repeat voice_description verbatim.
            write_text(target, """## H3 BODY
summary: test
detailed_description:
[Shot 1] Waits. <d>[Chinese] 你好</d>""")
            result = cs.validate_prompt_file(root, "drama", target)["issues"]
            codes = {i["code"] for i in result}
            self.assertNotIn("E_VOICE_DESCRIPTION_MISMATCH", codes)
            self.assertEqual(codes, set(), result)
            # Mechanical <d> dialogue tag syntax is still validated.
            write_text(target, """## H3 BODY
summary: test
detailed_description:
[Shot 1] Waits. <d>你好</d>""")
            bad_codes = {i["code"] for i in cs.validate_prompt_file(root, "drama", target)["issues"]}
            self.assertIn("E_DRAMA_VOICE_TAG", bad_codes)
            self.assertNotIn("E_VOICE_DESCRIPTION_MISMATCH", bad_codes)

    def test_describe_lists_artifact_contract_and_legal_routine_ids(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            doc = cs.describe_artifact(root, "dance", "dance_composition", scope="prompts")
            self.assertEqual(doc["authority"], "legacy_compat")
            # Optional on v2 (storyboard / director manuscript carries design); only legacy v1 requires it.
            self.assertEqual(doc["requirement"], "OPTIONAL")
            self.assertTrue(doc["template"].endswith("composition.template.json"))
            self.assertIn("segments", doc["schema"]["properties"])
            res = doc["available_resources"]
            self.assertGreater(len(res["routine_ids"]), 0)
            self.assertTrue(res["original_choreography"]["allowed"])
            self.assertIn("knowledge search", res["motion_chain_catalog"]["query"])
            # New projects cannot scaffold a legacy art file.
            with self.assertRaisesRegex(ValueError, "legacy"):
                cs.scaffold_artifact(root, "dance", "dance_composition")
            # Cross-route artifact id is rejected, not silently guessed.
            with self.assertRaises(ValueError):
                cs.describe_artifact(root, "dance", "not_an_artifact")

    def test_scaffold_fills_only_deterministic_facts(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts",
                                                         "project_id": "P-7", "title": "测试作品"})
            # Legacy projects that already own the old file keep edit compatibility.
            write_json(root / "task/dance-composition.json", {})
            doc = cs.scaffold_artifact(root, "dance", "dance_composition")
            body = json.loads(doc["content"])
            self.assertEqual(body["work"]["id"], "P-7")
            self.assertEqual(body["work"]["title"], "测试作品")
            # No measured audio facts yet → template sample numbers are cleared, not faked.
            self.assertIsNone(body["work"]["bpm"])
            self.assertIsNone(body["work"]["duration_seconds"])
            self.assertIn("work.bpm", doc["missing_facts"])
            self.assertIn("work.duration_seconds", doc["missing_facts"])
            self.assertNotIn("work.bpm", doc["deterministic_facts_filled"])
            write_json(root / "task/music-analysis.json", {"bpm": 123.4, "duration_seconds": 181.5,
                                                           "file": "assets/song.mp3"})
            doc2 = cs.scaffold_artifact(root, "dance", "dance_composition")
            body2 = json.loads(doc2["content"])
            self.assertEqual(body2["work"]["bpm"], 123.4)
            self.assertEqual(body2["work"]["duration_seconds"], 181.5)
            self.assertEqual(body2["work"]["music"]["file"], "assets/song.mp3")
            self.assertIn("work.bpm", doc2["deterministic_facts_filled"])

    def test_validate_artifact_reports_missing_and_schema_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
            missing = cs.validate_artifact(root, "dance", "dance_composition")
            self.assertEqual(missing["state"], "MISSING")
            self.assertFalse(missing["full_gate"])
            write_json(root / "task/dance-composition.json", {"schema": "wrong"})
            bad = cs.validate_artifact(root, "dance", "dance_composition")
            self.assertEqual(bad["state"], "BLOCKED")
            self.assertTrue(any(i["code"] == "E_SCHEMA_INVALID" and "json_path" in i.get("location", {})
                                for i in bad["issues"]))


class ProjectCreateComfyTests(unittest.TestCase):
    def test_comfyui_create_derives_executable_workflow_and_video_map(self):
        import project_cli
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "20261224_dance_probe_v01"
            captured = {}
            code = project_cli.create_project(
                str(root), template="dance", name="探针", scope="design_only",
                engine="comfyui", report=lambda payload, lines: captured.update(payload=payload),
                no_register=True)
            self.assertEqual(code, 0)
            cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["engine"], "comfyui")
            self.assertEqual(cfg["video_workflow"], "workflow.api.json")
            self.assertEqual(cfg["workflows"][0]["file"], "workflow.api.json")
            vm = cfg["video_map"]
            graph = json.loads((root / "workflow.api.json").read_text(encoding="utf-8"))
            for key in ("prompt", "image_input", "audio_input", "seed", "seconds",
                        "aspect_ratio", "megapixels", "video_output"):
                self.assertIn(key, vm)
            for key in ("prompt", "image_input", "audio_input"):
                node = str(vm[key]["node"])
                self.assertIn(node, graph)
                self.assertIn(vm[key]["field"], graph[node]["inputs"])
            out_id = str(vm["video_output"]["node"])
            self.assertEqual(graph[out_id]["class_type"], "SaveVideo")
            create_id = graph[out_id]["inputs"]["video"][0]
            audio_id = str(vm["audio_input"]["node"])
            self.assertEqual(graph[create_id]["class_type"], "CreateVideo")
            self.assertEqual(graph[create_id]["inputs"]["audio"], [audio_id, 0])
            self.assertEqual(graph[audio_id]["class_type"], "LoadAudio")
            cond = next(n for n in graph.values() if n.get("class_type") == "MiniMaxH3ReferenceToVideo")
            self.assertEqual(cond["inputs"]["ref_audios.ref_audio_0"], [audio_id, 0])
            prompt = str(vm["prompt"]["node"])
            self.assertEqual(graph[prompt]["inputs"][vm["prompt"]["field"]], "")
            self.assertTrue((root / "extra_model_paths.yaml").is_file())
            self.assertIn("extra_model_paths", captured["payload"]["comfy_setup"])


if __name__ == "__main__":
    unittest.main()


class ReadingMetricIntervalTests(unittest.TestCase):
    def test_overlapping_source_intervals_count_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rm.record(root, "reading_page", view="source", path="skills/a/SKILL.md",
                      source_sha256="abc", byte_start=0, byte_end=100, source_bytes=100)
            rm.record(root, "reading_open", mode="context", source_intervals=[
                {"path": "skills/a/SKILL.md", "source_sha256": "abc",
                 "byte_start": 50, "byte_end": 150, "bytes": 100}])
            rm.record(root, "reading_page", view="source", path="skills/a/SKILL.md",
                      source_sha256="abc", byte_start=0, byte_end=100, source_bytes=100)
            summary = rm.summary(root)
            self.assertEqual(summary["source_bytes"], 300)
            self.assertEqual(summary["repeated_source_bytes"], 150)

    def test_reading_page_byte_offsets_follow_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "skills/a/SKILL.md"
            source.parent.mkdir(parents=True)
            source.write_text("第一段内容\n第二段内容\n第三段内容\n", encoding="utf-8")
            plan = {"route": "dance", "stage": "design",
                    "current": [{"path": "skills/a/SKILL.md", "why": "核心"}], "on_demand": []}
            with patch.object(rr, "REPO", root):
                first = rr.reading_page(plan, "skills/a/SKILL.md", max_bytes=16)
                second = rr.reading_page(plan, "skills/a/SKILL.md", max_bytes=16,
                                         cursor=first["next_cursor"])
            self.assertEqual(first["byte_start"], 0)
            self.assertEqual(first["byte_end"], first["bytes"])
            self.assertEqual(second["byte_start"], first["byte_end"])
            self.assertEqual(second["byte_end"] - second["byte_start"], second["bytes"])


class DramaDesignAudioGateTests(unittest.TestCase):
    def test_declared_audio_route_blockers_surface_at_design_gate(self):
        import artifact_compiler as ac
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = json.loads((REPO / "tests/fixtures/drama-plan.legacy.json").read_text(
                encoding="utf-8"))
            plan["audio_strategy"] = "native_av"
            plan["audio_production_plan"] = {"voice_profiles": [], "dialogue_events": []}
            path = root / "task/drama/drama-plan.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            state, issues, _ = ac._validate_drama(root)
            self.assertEqual(state, "BLOCKED")
            self.assertTrue(issues)
            self.assertEqual(issues[0]["validator"], "audio_decision")
            self.assertTrue(issues[0]["reason"].startswith("E_AUDIO"))


class ResumeWalkStageTests(unittest.TestCase):
    def test_resume_walk_uses_unchanged_v3_gate_evidence(self):
        import hashlib
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir(parents=True)
            plan = root / "task/drama/drama-plan.json"
            plan.parent.mkdir(parents=True)
            plan.write_text('{"scenes":[]}', encoding="utf-8")
            digest = hashlib.sha256(plan.read_bytes()).hexdigest()
            status_path = root / "task/gate-status.json"

            def write_status(stage, evidence):
                write_json(status_path, {"schema_version": "gate-status/v3", "route": "drama",
                                         "contract": {"stage": stage, "evidence": evidence}})

            plan_evidence = {"artifact_id": "drama_plan", "path": "task/drama/drama-plan.json",
                             "artifact_sha256": digest, "artifact_state": "VALID"}
            write_status("prompts", [plan_evidence])
            self.assertEqual(project_cli._resume_walk_stage(root, "drama", "preflight"), "prompts")
            self.assertEqual(project_cli._resume_walk_stage(root, "drama", "design"), "design")

            write_status("build", [plan_evidence])
            self.assertEqual(project_cli._resume_walk_stage(root, "drama", "build"), "capability")
            self.assertEqual(project_cli._resume_walk_stage(root, "drama", "preflight"), "capability")

            write_status("prompts", [plan_evidence, {"artifact_id": "prompts", "path": "prompts/seg*.md",
                                                      "artifact_sha256": "glob-ignored", "artifact_state": "VALID"}])
            self.assertEqual(project_cli._resume_walk_stage(root, "drama", "prompts"), "prompts")

            write_status("prompts", [{**plan_evidence, "artifact_state": "MISSING", "artifact_sha256": None}])
            self.assertEqual(project_cli._resume_walk_stage(root, "drama", "preflight"), "design")

            plan.write_text('{"scenes":[{"scene_id":"S1"}]}', encoding="utf-8")
            self.assertEqual(project_cli._resume_walk_stage(root, "drama", "preflight"), "design")


class SingleInputCreativeUpgradeTests(unittest.TestCase):
    """A single creative input must reach a proposal and existing route authorities."""

    def test_entry_docs_point_to_single_input_creative_upgrade(self):
        root = (REPO / "SKILL.md").read_text(encoding="utf-8")
        router = (REPO / "skills/intent-router/SKILL.md").read_text(encoding="utf-8")
        guide = (REPO / "AGENT_ROUTE_GUIDE.md").read_text(encoding="utf-8")
        protocol = (REPO / "references/creator-interview-protocol.md").read_text(encoding="utf-8")
        routing = (REPO / "skills/intent-router/references/routing-and-interaction.md").read_text(encoding="utf-8")
        orchestrator = (REPO / "skills/creative-orchestrator/SKILL.md").read_text(encoding="utf-8")

        anchor = "skills/intent-router/SKILL.md#单输入创作升级入口"
        self.assertIn(anchor, root)
        self.assertIn(anchor, guide)
        self.assertIn("## 单输入创作升级入口", router)
        self.assertIn(anchor, protocol)
        for fact in ("输入成熟度", "Creative Grilling", "跨领域机会规划", "music-director",
                     "asset-art-director", "正式视觉资产", "h3-multimodal-prompt",
                     "T2VA", "待授权", "不强制发展故事", "动作迁移与翻拍"):
            self.assertIn(fact, router)
        self.assertIn("默认停在提案或提示词稿", guide)
        self.assertIn("不因没有工程或素材停在空白追问", protocol)
        self.assertIn("非叙事的一句话舞蹈", routing)
        self.assertIn("非故事路线", routing)
        self.assertIn("单输入创作升级入口", orchestrator)
        self.assertIn("不复制第二账本", orchestrator)
        self.assertIn("cross_domain_navigation", root)
        self.assertIn("cross_domain_navigation", routing)
        self.assertIn("asset-registry.json#requests", router)
        self.assertIn("task/music/music-plan.json", router)
        self.assertIn("cross_domain_navigation", protocol)

    def test_projectless_joint_brief_reads_specialists_and_preserves_locks(self):
        import subprocess
        request = ("朋友站在人行道拍成年女性手势舞，ACE 女声跟唱，本地配图。"
                   "张臂入画，一镜到底，屏左是她右手，先枕右后枕左，右指点屏左脸。"
                   "无字幕、不变焦。不建项目，不启动模型。")
        args = [sys.executable, "-X", "utf8", "-B", str(REPO / "scripts/h3av.py"),
                "knowledge", "browse", "--route", "dance", "--brief", "-",
                "--use", "music-director", "asset-art-director", "--delivery", "720x1280", "30", "358"]
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(args, input=request, encoding="utf-8", cwd=tmp, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(list(Path(tmp).iterdir()))
        doc = json.loads(result.stdout)
        self.assertEqual(doc["request"], request)
        self.assertEqual(doc["execution"], "NOT_RUN")
        self.assertEqual(doc["director"], "dance-director")
        skills = [a["skill"] for a in doc["assignments"]]
        self.assertEqual(skills[0], doc["director"])
        self.assertEqual(skills, ["dance-director"])
        skills += [a["skill"] for a in doc["planned"]]
        self.assertNotIn("h3-multimodal-prompt", skills)
        self.assertFalse(doc["design_ready"] or doc["h3_prompt_ready"])
        self.assertNotIn("story-developer", skills)
        self.assertIn("music-director", skills)
        self.assertNotIn("music-analysis", skills)
        # 未显式 --use dance-choreography / h3-camera-director / reference-mapper / music-analysis 时不自动排入
        self.assertNotIn("dance-choreography", skills)
        self.assertNotIn("h3-camera-director", skills)
        self.assertNotIn("reference-mapper", skills)
        import capability_engine as ce
        with_both = ce.creative_call("dance", request, ["music-director", "dance-choreography"])
        both_skills = [a["skill"] for a in with_both["assignments"] + with_both["planned"]]
        # Explicit selection order is preserved; no Python-imposed specialist sequencing.
        self.assertLess(both_skills.index("music-director"), both_skills.index("dance-choreography"))
        self.assertNotIn("music-analysis", both_skills)
        self.assertNotIn("performance_audio", doc)
        self.assertNotIn("direction", doc["music"])
        self.assertEqual(doc["music"]["direction_reference"]["path"],
                         "references/ace-music.md")
        self.assertNotIn("translation", doc["images"])
        self.assertEqual(doc["images"]["method"], "local_only")
        with_cam = ce.creative_call("dance", request, ["music-director", "asset-art-director", "h3-camera-director"])
        self.assertNotIn("camera_method", with_cam)
        self.assertNotIn("phrase_rehearsal", with_cam)
        self.assertIn("h3-camera-director", [a["skill"] for a in with_cam["planned"]])
        self.assertNotIn("performance_audio", doc)
        self.assertAlmostEqual(doc["delivery"]["seconds"], 358 / 30)
        estimate = doc["delivery"]["single_take_24fps_estimate"]
        self.assertEqual((estimate["generation_frames"], estimate["trim_frames"]), (294, 286))

    def test_explicit_capabilities_reach_the_same_dance_specialists(self):
        import capability_engine as ce
        picked = ["audio.music_generation", "visual.image_generation", "creative.camera_design",
                  "creative.dance_choreography", "analysis.audio_analysis", "creative.music_analysis"]
        doc = ce.creative_call("dance", "手势舞", picked)
        self.assertEqual(doc["music_source"], "original")
        self.assertEqual(doc["images"]["method"], "local_only")
        self.assertNotIn("camera_method", doc)
        self.assertNotIn("phrase_rehearsal", doc)
        self.assertEqual([s["skill"] for s in doc["planned"]],
                         ["music-director", "asset-art-director", "h3-camera-director",
                          "dance-choreography", "music-analysis"])
        self.assertFalse(doc["h3_prompt_ready"])
        self.assertEqual(doc["technical_check"]["execution"], "NOT_RUN")
        existing = ce.creative_call("dance", "手势舞", ["analysis.audio_analysis"], proposal_only=True)
        self.assertEqual(existing["music_source"], "existing")
        self.assertNotIn("music", existing)
        self.assertNotIn("prompt_draft", existing)
        self.assertNotIn("stop_after", existing)
        self.assertTrue(existing["proposal_only"])
        self.assertEqual(existing["status"], "PROPOSAL_ONLY")
        with self.assertRaises(ValueError):
            ce.creative_call("dance", "手势舞", picked, music_source="existing")
        with self.assertRaises(ValueError):
            ce.creative_call("dance", "手势舞", ["analysis.audio_analysis"], music_source="none")
        seed = ce.creative_call("drama", "重逢", ["creative.story_development"])
        self.assertEqual(seed["now"], "story_seed")
        self.assertEqual(seed["assignments"][0]["skill"], "story-developer")

    def test_catalog_lookup_is_not_execution_or_generation_authority(self):
        import capability_engine as ce
        doc = ce.creative_call("dance", "参考图", ["analysis.image_analysis", "audio.audio_processing"])
        self.assertNotIn("images", doc)
        self.assertEqual(doc["image_analysis"]["execution"], "NOT_RUN")
        self.assertNotIn("prompt_draft", doc)
        self.assertNotIn("stop_after", doc)
        self.assertNotIn("requires", doc)
        self.assertNotIn("handoff", doc)
        tech = doc["technical_check"]
        self.assertIn("analysis.image_analysis", tech["needs_confirmation"])
        self.assertEqual(tech["audio_implementations"]["audio.audio_processing"]["operation"], "compose")

    def test_registry_explicit_implementation_and_alternate_requirements(self):
        import capability_engine as ce
        catalog = ce.load_catalog()
        index = ce.index_catalog(catalog)
        cid = "execution.workflow_analysis"
        first, second = index["implementations"][cid][:2]
        req = {"capability_id": cid, "necessity": "hard", "requirements": {"implementation_id": second["id"]}}
        row = ce.resolve({"requests": [req]}, catalog)["requests"][0]
        self.assertEqual(row["selected"]["implementation_id"], second["id"])
        self.assertEqual(row["alternatives"], [])
        req["requirements"]["implementation_id"] = "impl.asset_inventory.skill"
        req["fallback"] = {"allow_soft_reference": True}
        bad = ce.resolve({"requests": [req]}, catalog)
        self.assertTrue(bad["summary"]["hard_blocked"])
        self.assertIsNone(bad["requests"][0]["selected"])
        first["requires_capabilities"] = ["visual.asset_inventory"]
        second["requires_capabilities"] = []
        self.assertFalse(ce._capability_technical_check([cid], index)["missing_prerequisites"])
        second["status"]["technical"] = "unsupported"
        self.assertTrue(ce._capability_technical_check([cid], index)["missing_prerequisites"])

    def test_brief_cannot_promote_missing_media_to_prompt_authority(self):
        import capability_engine as ce
        def dry(source=None, selected=("asset-art-director",)):
            return ce.creative_call("dance", "一个人在人行道上做手势舞，需要角色图", selected, music_source=source)
        plan = dry()
        self.assertEqual(plan["status"], "NEEDS_MUSIC_DECISION")
        self.assertEqual(plan["assets"], "UNBOUND")
        self.assertNotIn("writing", plan)
        self.assertEqual(dry("none")["clock"], "performance")
        self.assertNotIn("performance_audio", dry("none"))
        with self.assertRaises(ValueError):
            dry("existing", ["music-director"])
        for source in ("existing", "original"):
            doc = dry(source)
            self.assertFalse(doc["h3_prompt_ready"])
            self.assertEqual("music" in doc, source == "original")
            planned = [a["skill"] for a in doc["planned"]]
            if source == "existing":
                self.assertIn("music-analysis", planned)
            else:
                self.assertNotIn("music-analysis", planned)
        story = ce.creative_call("drama", "一次重逢", ["h3-multimodal-prompt", "story-developer"])
        self.assertEqual([a["skill"] for a in story["assignments"]], ["story-developer"])
        self.assertFalse(story["h3_prompt_ready"])

    def test_story_and_media_do_not_implicitly_authorize_writing(self):
        import capability_engine as ce
        import director_intent as di
        doc = ce.creative_call("drama", "重逢", [])
        self.assertEqual(doc["story_source"], "none")
        self.assertEqual(doc["status"], "DESIGN_ONLY")
        self.assertEqual([a["skill"] for a in doc["assignments"]], ["drama-director"])
        for field in ("stop_after", "prompt_draft", "requires", "handoff", "story"):
            self.assertNotIn(field, doc)
        self.assertFalse(doc["h3_prompt_ready"])
        explicit_undecided = ce.creative_call("drama", "重逢", [], story_source="undecided")
        self.assertEqual(explicit_undecided["status"], "NEEDS_STORY_DECISION")
        self.assertEqual(explicit_undecided["now"], "story_intake")
        self.assertNotIn("stop_after", explicit_undecided)
        self.assertFalse(doc["design_ready"])
        fixed = ce.creative_call("drama", "重逢", [], story_source="screenplay")
        self.assertEqual(fixed["assignments"][0]["skill"], "drama-director")
        seed = ce.creative_call("dance", "重逢", [], story_source="seed", music_source="original")
        self.assertEqual(seed["assignments"][0]["skill"], "story-developer")
        self.assertFalse(seed["h3_prompt_ready"])
        with self.assertRaises(ValueError):
            ce.creative_call("drama", "重逢", ["story-developer"], story_source="screenplay")
        self.assertFalse(di.creative_handoff("dance", stage="prompts")["h3_prompt_ready"])
        self.assertTrue(di.creative_handoff("dance", stage="prompts", design_verified=True)["h3_prompt_ready"])
        for aid in ("reference_map", "music_analysis", "cuts_manifest"):
            view = di.creative_handoff("dance", stage="prompts", design_verified=True,
                                       issues=[{"artifact_id": aid, "code": "E_ARTIFACT_MISSING"}])
            self.assertFalse(view["h3_prompt_ready"])
            self.assertFalse(view["design_ready"])
        self.assertTrue(di.creative_handoff("dance", stage="prompts", design_verified=True,
                        issues=[{"artifact_id": "prompts", "code": "E_ARTIFACT_MISSING"}])["h3_prompt_ready"])

    def test_projectless_brief_supports_standalone_galgame_and_music_routes(self):
        import subprocess
        import capability_engine as ce
        doc = ce.creative_call("galgame", "做一个雨夜便利店相遇的galgame，双女主",
                               ["story-developer", "audio.voice_generation"])
        self.assertEqual(doc["director"], "galgame-director")
        self.assertEqual([a["skill"] for a in doc["assignments"]], ["story-developer"])
        skills = [a["skill"] for a in doc["assignments"] + doc["planned"]]
        self.assertIn("galgame-director", skills)
        self.assertNotIn("h3-multimodal-prompt", skills)
        for field in ("prompt_draft", "stop_after", "requires"):
            self.assertNotIn(field, doc)
        self.assertEqual(doc["technical_check"]["status"], "OK")
        self.assertFalse(doc["h3_prompt_ready"])
        for field in ("director_draft", "parallel_design", "handoff"):
            self.assertNotIn(field, doc)
        self.assertIn("now", doc)
        self.assertEqual(doc["assets"], "UNBOUND")
        with self.assertRaises(ValueError):
            ce.creative_call("galgame", "测试", [], delivery=("720x1280", 30, 90))
        with self.assertRaises(ValueError):
            ce.creative_call("unknown-route", "测试", [])
        music = ce.creative_call("music", "写一首雨夜 R&B，女声，90BPM", [])
        self.assertEqual(music["director"], "music-director")
        self.assertEqual([a["skill"] for a in music["assignments"]], ["music-director"])
        self.assertNotIn("prompt_draft", music)
        self.assertFalse(music["h3_prompt_ready"])
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(REPO / "scripts/h3av.py"),
                                "knowledge", "browse", "--route", "galgame", "--brief", "一句话 galgame 创意"],
                               encoding="utf-8", cwd=tmp, capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout)["route"], "galgame")

    def test_project_apply_op_patch_updates_single_field_without_full_doc(self):
        import subprocess, json as _json, tempfile as _tempfile
        from pathlib import Path as _P
        repo = _P(__file__).resolve().parents[1]
        cli = repo / "scripts/h3av.py"
        with _tempfile.TemporaryDirectory() as td:
            proj = _P(td) / "drama_patch"
            env = dict(os.environ, H3_SKILLPACK_ROOT=str(repo))

            def run(*args):
                p = subprocess.run([sys.executable, "-X", "utf8", "-B", str(cli), *args],
                                   capture_output=True, text=True, encoding="utf-8", env=env)
                return p.returncode, (p.stdout or p.stderr)

            rc, out = run("project", "create", str(proj), "--template", "drama", "--scope", "prompts")
            self.assertEqual(rc, 0, out)
            # Scaffold advertises full schema enums including optional nested fields.
            rc, out = run("contract", "scaffold", "--project", str(proj), "--artifact", "drama_plan")
            self.assertEqual(rc, 0, out)
            scaffold_doc = _json.loads(out)
            av = scaffold_doc.get("allowed_values") or {}
            self.assertIn("$.dialogue_lines[].delivery.volume", av)
            self.assertIn("whisper", av["$.dialogue_lines[].delivery.volume"])
            # Use the repository's valid example mother plan and patch one field via --op.
            example_plan = repo / "tests/fixtures/drama-plan.legacy.json"
            plan_path = proj / "task/drama/drama-plan.json"
            plan_path.parent.mkdir(parents=True, exist_ok=True)
            plan_path.write_text(example_plan.read_text(encoding="utf-8"), encoding="utf-8")
            before = _json.loads(plan_path.read_text(encoding="utf-8"))
            old_status = before.get("status") or "draft"
            new_status = "in_review" if old_status != "in_review" else "needs_review"
            op = _json.dumps({"op": "set", "target": "drama_plan", "field": "status", "value": new_status}, ensure_ascii=False)
            rc, out = run("project", "apply", str(proj), "--plan", "--op", op)
            self.assertEqual(rc, 0, out)
            self.assertEqual(_json.loads(out)["status"], "PLANNED")
            self.assertEqual(_json.loads(plan_path.read_text(encoding="utf-8"))["status"], old_status)
            rc, out = run("project", "apply", str(proj), "--op", op)
            self.assertEqual(rc, 0, out)
            after = _json.loads(plan_path.read_text(encoding="utf-8"))
            self.assertEqual(after["status"], new_status)
            self.assertEqual(after["plan_id"], before["plan_id"])
            # Bad enum value returns compact error_summary with allowed_values.
            bad = _json.dumps({"op": "set", "target": "drama_plan", "field": "status", "value": "bogus"}, ensure_ascii=False)
            rc, out = run("project", "apply", str(proj), "--plan", "--op", bad)
            self.assertEqual(rc, 1, out)
            payload = _json.loads(out)
            self.assertNotIn("Traceback", out)
            self.assertTrue(payload.get("error_summary"))
            self.assertNotIn("issues", payload)
            rc, out = run("project", "apply", str(proj), "--plan", "--op", bad, "--details")
            self.assertEqual(rc, 1, out)
            detailed = _json.loads(out)
            self.assertTrue(detailed.get("issues"))
            self.assertTrue(detailed.get("error_summary"))
            # Missing --file and --op rejected cleanly
            rc, out = run("project", "apply", str(proj))
            self.assertEqual(rc, 1, out)
            self.assertNotIn("Traceback", out)

    def test_contract_validate_draft_checks_official_shot_clock_without_envelope(self):
        import subprocess, tempfile
        from pathlib import Path
        repo = Path(__file__).resolve().parents[1]
        cli = repo / "scripts/h3av.py"
        good = ("integrated_multimodal_description: cinematic shot.\n[Shot 1] A wide shot holds still, then she turns slowly toward the window.\n"
                "[Shot 2] At 00:04.000, cut to a closer view as she stops by the door.\n"
                "overall_soundscape: soft rain outside the window\nnon_diegetic_music: N/A\n")
        bad = good.replace("[Shot 1] A wide shot", "[Shot 1] From 00:00.000 A wide shot")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "my_draft.md"  # arbitrary name, outside any project
            p.write_text(good, encoding="utf-8")
            r1 = subprocess.run([sys.executable, "-X", "utf8", "-B", str(cli), "contract", "validate",
                                 "--draft", "--mode", "T2VA", "--file", str(p), "--duration", "8", "--json"],
                                capture_output=True, text=True, encoding="utf-8", cwd=td)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            self.assertEqual(json.loads(r1.stdout)["state"], "PASS")
            self.assertEqual(list(Path(td).glob("*.json")), [])  # zero metric/status files written
            p.write_text(bad, encoding="utf-8")
            r2 = subprocess.run([sys.executable, "-X", "utf8", "-B", str(cli), "contract", "validate",
                                 "--draft", "--mode", "T2VA", "--file", str(p), "--duration", "8", "--json"],
                                capture_output=True, text=True, encoding="utf-8", cwd=td)
            self.assertEqual(r2.returncode, 1)
            codes = [x["code"] for x in json.loads(r2.stdout)["issues"]]
            self.assertIn("E_SHOT_FIRST_TS", codes)

    def test_contract_validate_draft_marks_inferred_mode_and_flags_mixed_families(self):
        import subprocess, tempfile
        from pathlib import Path
        repo = Path(__file__).resolve().parents[1]
        cli = repo / "scripts/h3av.py"
        ref_body = ("subject_definitions: <Subject 1> the woman shown in <Picture 1>.\n"
                    "summary: a short exchange.\nretention_analysis: keep identity.\n"
                    "detailed_description: [Shot 1] she turns toward the door.\n"
                    "overall_soundscape: quiet room tone\nnon_diegetic_music: N/A\n")
        mixed = ref_body.replace("detailed_description:", "integrated_multimodal_description:")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "draft.md"
            p.write_text(ref_body, encoding="utf-8")
            r1 = subprocess.run([sys.executable, "-X", "utf8", "-B", str(cli), "contract", "validate",
                                 "--draft", "--file", str(p), "--duration", "6", "--json"],
                                capture_output=True, text=True, encoding="utf-8", cwd=td)
            doc = json.loads(r1.stdout)
            self.assertEqual(doc["mode"], "Ref2VA")
            self.assertEqual(doc["mode_source"], "inferred")
            self.assertIn("显式声明 h3_mode", doc["formal_mode_note"])
            p.write_text(mixed, encoding="utf-8")
            r2 = subprocess.run([sys.executable, "-X", "utf8", "-B", str(cli), "contract", "validate",
                                 "--draft", "--file", str(p), "--duration", "6", "--json"],
                                capture_output=True, text=True, encoding="utf-8", cwd=td)
            doc2 = json.loads(r2.stdout)
            self.assertEqual(doc2["state"], "BLOCKED")
            self.assertIn("E_MODE_FIELD_MIX", [x["code"] for x in doc2["issues"]])

    def test_stable_interfaces_resolve_to_one_capability(self):
        import capability_engine as ce
        cat = ce.load_catalog()
        idx = ce.index_catalog(cat)
        self.assertEqual(idx["interfaces"]["analysis.audio_analysis"], "creative.music_analysis")
        self.assertEqual(idx["interfaces"]["video.video_generation"], "execution.video_generation")
        for cid in ("motion.motion_transfer", "visual.image_editing", "analysis.image_analysis"):
            self.assertIn(cid, idx["capabilities"])

    def test_call_uses_host_selection_not_words_or_implicit_authority(self):
        import capability_engine as ce
        doc = ce.creative_call("dance", "不用 ACE，不生图。用已有音频", ["music-analysis", "music-analysis"])
        self.assertNotIn("images", doc)
        self.assertNotIn("music", doc)
        self.assertNotIn("music_source", doc["performance_audio"])
        self.assertEqual(sum(a["skill"] == "music-analysis" for a in doc["planned"]), 1)
        for route in ("drama", "motion_transfer"):
            alt = ce.creative_call(route, "需要配乐", ["music-director"])
            self.assertEqual(alt["music"]["serves"], route)
            self.assertNotIn("performance_audio", alt)
        for opts in ({"selected": ["missing"]}, {"selected": [], "delivery": ["9:16", "0", "0"]}):
            with self.assertRaises(ValueError):
                ce.creative_call("dance", "仅试排", **opts)

    def test_directors_consume_brief_navigation_without_overdispatch(self):
        for rel, facts in {
            "skills/dance-director/SKILL.md": (
                "task.creative_brief", "cross_domain_navigation", "候选导航不是清单",
                "不自动触发生图、音乐或视频生成"),
            "skills/drama-director/SKILL.md": (
                "task.creative_brief", "cross_domain_navigation", "候选导航不是清单",
                "不默认所有短剧都要配乐"),
            "skills/music-director/SKILL.md": ("task.creative_brief", "director_intent"),
            "skills/asset-art-director/SKILL.md": ("task.creative_brief", "不因跨领域候选导航自行扩图或生成"),
            "skills/h3-multimodal-prompt/SKILL.md": ("task.creative_brief", "不因候选导航引入未获授权"),
        }.items():
            text = (REPO / rel).read_text(encoding="utf-8")
            for fact in facts:
                with self.subTest(file=rel, fact=fact):
                    self.assertIn(fact, text)

    def test_cross_domain_navigation_is_on_demand(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = str(REPO / "scripts/h3av.py")
            create = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", script, "project", "create",
                 str(Path(tmp) / "proj"), "--template", "dance", "--scope", "prompts",
                 "--json", "--no-register"],
                cwd=tmp, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(create.returncode, 0, create.stderr)
            advance = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", script, "task", "advance",
                 str(Path(tmp) / "proj"), "--json"],
                cwd=tmp, capture_output=True, text=True, encoding="utf-8")
            self.assertIn(advance.returncode, (0, 1), advance.stderr)
            payload = json.loads(advance.stdout)
            self.assertEqual(payload.get("stop_reason"), "NEEDS_CREATIVE_DESIGN")
            task = payload.get("task") or {}
            self.assertNotIn("director_opportunities", task)
            self.assertNotIn("cross_domain_navigation", task["creative_brief"])
            self.assertNotIn("director_decisions", task)
            expanded = subprocess.run([*advance.args, "--details"], cwd=tmp, capture_output=True,
                                      text=True, encoding="utf-8")
            nav = json.loads(expanded.stdout)["task"]["creative_brief"]["cross_domain_navigation"]
            self.assertEqual(nav["status"], "NAVIGATION_ONLY")
            self.assertIn("不是需求清单", nav["note"])
            candidates = {row["id"]: row for row in nav["candidates"]}
            for cid, owner in (("creative.music_direction", "music-director"),
                               ("visual.asset_inventory", "asset-art-director"),
                               ("visual.storyboard_lineart", "storyboard-lineart")):
                self.assertIn(cid, candidates)
                self.assertIn(owner, candidates[cid]["owner_skills"])
            brief = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", script, "task", "next",
                 str(Path(tmp) / "proj"), "--json", "--brief"],
                cwd=tmp, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(brief.returncode, 0, brief.stderr)
            head = json.loads(brief.stdout)["agent_head"]
            self.assertNotIn("cross_domain_navigation", head["creative_brief"])
            normal = json.loads(subprocess.check_output(brief.args[:-1], cwd=tmp))
            self.assertEqual(normal["action"], head["action"])
            self.assertIn("recovery_context", normal)
            for key in ("knowledge_navigation", "director_opportunities", "director_decisions", "reference_materials"):
                self.assertNotIn(key, normal)
            self.assertIn("--section", head["expand"])

    def test_protocol_separates_story_exploration_and_mature_brief_upgrade(self):
        protocol = (REPO / "references/creator-interview-protocol.md").read_text(encoding="utf-8")
        for fact in ("故事探索", "方案强化", "收敛标准", "成熟文案只深化尚未利用的创作机会",
                     "不是把用户问透", "非故事路线", "不使用故事包前置"):
            self.assertIn(fact, protocol)

    def test_four_input_cases_resolve_existing_route_authorities(self):
        cases = [
            ("12秒人物舞蹈文案", "dance", "dance-director"),
            ("完整分镜短剧剧本", "drama", "drama-director"),
            ("已有音乐", "music", "music-director"),
            ("参考视频与目标角色图", "motion_transfer", "video-reverse"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for label, route, director in cases:
                with self.subTest(case=label):
                    cmd = [sys.executable, "-B", "-X", "utf8", str(REPO / "scripts/h3av.py"),
                           "reading", "plan"]
                    if route == "music":
                        cmd += ["--skill", "music-director", "--json"]
                    else:
                        cmd += ["--route", route, "--stage", "design", "--json"]
                    proc = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True,
                                          encoding="utf-8")
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertEqual(json.loads(proc.stdout)["director"], director)

    def test_creative_brief_projects_authorities_without_guidance(self):
        import director_intent as di
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "task/common/user-contract.json", {
                "constraints": [{"kind": "hard", "statement": "keep locked"}],
                "approval_gates": ["upload"]})
            write_json(root / "task/creative_context.json", {
                "user_requirements": [{"requirement_id": "R1", "kind": "constraint",
                                       "statement": "single dancer", "source_ids": ["u1"]}],
                "sources": [{"source_id": "img1", "kind": "image", "role": "identity"}]})
            brief = di.creative_brief(root, "dance")
            for field in ("instruction", "decision"):
                self.assertNotIn(field, brief)
            self.assertEqual(brief["user_contract"]["constraints"][0]["statement"], "keep locked")
            self.assertEqual(brief["requirements"][0]["statement"], "single dancer")
            self.assertEqual(brief["material_roles"], {"img1": ["image", "identity"]})
            # Missing/undecided facts remain projections, not Python-authored coaching.
            self.assertFalse((root / "task/creative-brief.json").exists())


class TaskAdvanceNonFormalGateTests(unittest.TestCase):
    def _root(self, root: Path, route="drama", scope="generate"):
        write_json(root / "project.manifest.json", {"mode": route, "delivery_scope": scope})
        write_text(root / "task/director-manuscript.md", "# 母稿\n整片与镜头设计。")
        if route == "drama":
            write_json(root / "task/drama/drama-plan.json", {"schema_version": "drama-director-plan/v2", "scenes": []})

    def test_drama_asset_gate_and_advance_never_block_on_unrequested_asset_gaps(self):
        import gate, project_cli
        gaps = [
            {"kind": "character_identity", "owner_id": "C01", "gap": "no_identity_asset",
             "jobs": ["J01"], "requirement_id": "R1"},
            {"kind": "scene_environment", "owner_id": "SC01", "gap": "missing_view",
             "requirement_id": "R2"},
        ]
        with patch("asset_requirements.summary", return_value={"status": "NEEDS_PRODUCTION", "gaps": gaps}):
            issues, advisories = gate._drama_asset_gate(Path("."), "drama")
        self.assertEqual(issues, [])
        self.assertTrue(advisories)
        self.assertIn("非阻断", advisories[0])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._root(root, "drama", "generate")
            calls = []

            def fake_check(project, stage, **kwargs):
                calls.append(stage)
                if stage == "prompts":
                    return {"status": "BLOCKED", "issues": [
                        {"code": "E_ARTIFACT_MISSING", "artifact_id": "prompts",
                         "path": "prompts/job01.md", "reason": "prompts/job01.md missing"}]}
                return {"status": "PASS", "issues": []}

            fake_probe = {"status": "NEEDS_PRODUCTION", "gaps": [{"kind": "character_identity", "requirement_id": "R1"}]}
            with patch.object(project_cli, "_design_transaction", return_value={}), \
                 patch.object(project_cli, "_asset_production_probe", return_value=fake_probe), \
                 patch.object(project_cli, "_drama_audio_probe", return_value={}), \
                 patch("artifact_compiler.compile_target", return_value={"status": "UNCHANGED"}), \
                 patch("gate.check_stage", side_effect=fake_check):
                out = project_cli.advance_stage(root, until="prompts")
            self.assertNotEqual(out["stop_reason"], "NEEDS_ASSET_PRODUCTION")
            self.assertNotEqual(out["action"], "PRODUCE_ASSETS")
            # Advance progressed past design into prompt authoring without stopping on assets.
            self.assertIn("design", calls)
            self.assertIn("prompts", calls)
            self.assertEqual(out["stage"], "prompts")
            self.assertEqual(out["stop_reason"], "NEEDS_PROMPT_AUTHORING")

    def test_advance_refreshes_derived_contracts_on_resume_and_writes_no_prompts(self):
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._root(root, "drama", "generate")
            events = []

            def fake_compile(project, route, **kwargs):
                events.append(("compile", kwargs))
                return {"status": "COMPILED"}

            def fake_check(project, stage, **kwargs):
                events.append(("check", stage))
                return {"status": "PASS", "issues": []}

            with patch.object(project_cli, "_design_transaction", return_value={}), \
                 patch.object(project_cli, "_resume_walk_stage", return_value="prompts"), \
                 patch("artifact_compiler.compile_target", side_effect=fake_compile), \
                 patch("gate.check_stage", side_effect=fake_check), \
                 patch("gate.capability_gate", return_value=[]), \
                 patch.object(project_cli, "_drama_audio_probe", return_value={}):
                out = project_cli.advance_stage(root, until="capability")
            # Resumed at prompts (design skipped) yet derived refresh ran before prompt check.
            self.assertNotIn("design", [v[1] for v in events if v[0] == "check"])
            first_compile = next(i for i, v in enumerate(events) if v[0] == "compile")
            first_check = next(i for i, v in enumerate(events) if v[0] == "check")
            self.assertLess(first_compile, first_check)
            for kind, payload in events:
                if kind == "compile":
                    self.assertFalse(payload.get("include_prompts"))
            self.assertIn("prompts", out["engineering_verified"])
            # At capability stage required_outputs no longer demands capability-decisions.json.
            from unittest.mock import patch as _p
            with _p.object(project_cli, "_design_transaction", return_value={}), \
                 _p.object(project_cli, "_resume_walk_stage", return_value="prompts"), \
                 _p("artifact_compiler.compile_target", return_value={"status": "UNCHANGED"}), \
                 _p("gate.check_stage", return_value={"status": "PASS", "issues": []}), \
                 _p("gate.capability_gate", return_value=[]), \
                 _p.object(project_cli, "_drama_audio_probe", return_value={}):
                res = project_cli._walk(root, write=True, requested_scope="generate", until="capability")
            self.assertEqual(res["required_outputs"], ["task/director-manuscript.md"])

    def test_advance_issue_sanitizer_strips_bookkeeping_and_adds_continuity_guidance(self):
        import project_cli
        issues = [
            {"code": "E_CAPABILITY_DISCOVERY_STALE", "path": "task/capability-discovery.json",
             "reason": "stored inventory differs from current environment; run capability discover, then capability resolve --strict on the current scope first"},
            {"code": "E_CAPABILITY_DECISION_STALE", "path": "task/capability-decisions.json",
             "reason": "update actual decisions and discovery_sha256 together"},
            {"code": "E_FRESHNESS", "artifact_id": "job_contexts",
             "path": "task/generation/contexts/J01.json",
             "reason": "contexts do not match current drama-plan sha256; rerun the compiler"},
            {"code": "E_ENTRY_PREPARATION", "artifact_id": "entry_preparation",
             "path": "task/storyboard.json",
             "reason": "SEG02: missing state input; delete start_state or record boundary_tradeoff"},
        ]
        clean = project_cli._advance_actionable_issues(issues, Path("/tmp/demo"))
        for row in clean:
            blob = str(row.get("reason", "")) + str(row.get("action", ""))
            self.assertNotIn("capability discover", blob)
            self.assertNotIn("capability resolve", blob)
            self.assertNotIn("discovery_sha256", blob)
            self.assertNotIn("boundary_tradeoff", blob)
            self.assertNotIn("rerun the compiler", blob)
        seam_reason = clean[-1]["reason"]
        for needle in ("当前镜头声明依赖前序连续画面", "硬切", "continued_from", "runtime_refs",
                       "addguide+video_ref", "extend_from", "windowed_long_video"):
            self.assertIn(needle, seam_reason)
        self.assertNotIn("删除 start_state", seam_reason)
        # Sanitizer output survives _advance_result grouping without truncation of guidance
        grouped = project_cli._advance_result(
            {"action": "REPAIR", "stage": "prompts", "issues": clean, "next_query": "h3av task next"}, False)
        self.assertIn("windowed_long_video", grouped["issues"][-1]["reason"])
