import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import director_intent as di
import reading_receipt as rr

KNOWLEDGE_DOCS = (
    "songwriting.md",
    "composition.md",
    "arrangement-production.md",
    "vocal-direction.md",
    "genre-playbook.md",
    "media-scoring.md",
)


def run_h3av(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "h3av.py"), *args],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class MusicDirectorRegistration(unittest.TestCase):
    def test_contract_registers_music_route_and_knowledge(self):
        contract = json.loads(
            (ROOT / "core/quality/route-reading-contract.json").read_text(encoding="utf-8"))
        progressive = contract["progressive"]
        self.assertEqual(progressive["standalone_routes"]["music"]["skill"], "music-director")
        # Music stays a standalone route; video gate routes are untouched.
        self.assertNotIn("music", contract["routes"])

        library = progressive["knowledge_libraries"]["music"]
        self.assertEqual(library["routes"], ["music"])
        self.assertEqual(sorted(Path(p).name for p in library["files"]), sorted(KNOWLEDGE_DOCS))
        for path in library["files"]:
            source = ROOT / path
            self.assertTrue(source.is_file(), path)
            self.assertGreater(len(source.read_text(encoding="utf-8")), 2000, path)

        details = [row["path"] for row in
                   progressive["detail_sources"]["skills/music-director/SKILL.md"]]
        for path in details:
            self.assertTrue((ROOT / path).is_file(), path)
        for name in KNOWLEDGE_DOCS:
            self.assertIn(f"skills/music-director/references/{name}", details)
        self.assertIn("references/ace-music.md", details)

    def test_standalone_reading_plan_and_knowledge_browse(self):
        self.assertIn("music-director", rr.STANDALONE_SKILLS)
        self.assertEqual(rr.standalone_routes(), {"music": "music-director", "galgame": "galgame-director"})
        game = rr.knowledge_browse("galgame")
        self.assertEqual(game["standalone_skill"], "galgame-director")
        self.assertNotIn("--library galgame", game["note"])

        plan = rr.standalone_plan("music-director")
        self.assertEqual(plan["current"][0]["path"], "skills/music-director/SKILL.md")
        on_demand = [row["path"] for row in plan["on_demand"]]
        for name in KNOWLEDGE_DOCS:
            self.assertIn(f"skills/music-director/references/{name}", on_demand)
        self.assertIn("references/ace-music.md", on_demand)
        self.assertEqual(rr.standalone_plan("music-director", route="music")["route"], "music")

        music = rr.knowledge_browse("music")
        names = [lib["name"] for lib in music["libraries"]]
        self.assertIn("music", names)
        self.assertEqual(music["standalone_skill"], "music-director")
        # Video routes keep their default navigation clean, but music stays
        # discoverable on demand (route isolation is not capability isolation).
        for route in ("dance", "drama"):
            browse = rr.knowledge_browse(route)
            self.assertNotIn("music", [lib["name"] for lib in browse["libraries"]])
            self.assertIn("music", [lib["name"] for lib in browse["cross_route_libraries"]])
            self.assertIn("cross_route_note", browse)
        # Global navigation still discovers music.
        self.assertIn("music", [lib["name"] for lib in rr.knowledge_browse(None)["libraries"]])
        with self.assertRaises(ValueError):
            rr.knowledge_browse("not-a-route")

    def test_cross_route_dici_opportunity_for_video_routes(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "music_director_capability_engine", ROOT / "tools/capability_engine.py")
        engine = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(engine)
        with tempfile.TemporaryDirectory() as tmp:
            for route in ("dance", "drama", "galgame", "motion_transfer"):
                plan = {"route": route, "stage": "design", "platform": {"engine": "tela"},
                        "current": [{"path": "skills/intent-router/SKILL.md"}], "on_demand": []}
                result = engine.stage_opportunities(plan, Path(tmp), repo=ROOT)
                cross = {row["id"]: row for row in result["groups"]["cross_domain"]}
                self.assertIn("creative.music_direction", cross, route)
                self.assertEqual(cross["creative.music_direction"]["owner_skills"], ["music-director"])
                self.assertEqual(cross["creative.music_direction"]["request_state"], "NOT_RECORDED")
                self.assertNotIn("creative.music_direction",
                                 {row["id"] for row in result["groups"]["route_professional"]})
            self.assertFalse((Path(tmp) / "project.json").exists())

    def test_cli_music_reading_and_knowledge(self):
        proc = run_h3av("reading", "plan", "--skill", "music-director", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        plan = json.loads(proc.stdout)
        self.assertEqual(plan["route"], "music-director")
        self.assertEqual(plan["current"][0]["path"], "skills/music-director/SKILL.md")

        proc = run_h3av("reading", "plan", "--route", "music", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["route"], "music")

        proc = run_h3av("reading", "page", "--skill", "music-director", "--path",
                        "skills/music-director/references/songwriting.md",
                        "--max-lines", "5", "--text")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("作词与多语言创作", proc.stdout)

        proc = run_h3av("knowledge", "browse", "--route", "music")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        browse = json.loads(proc.stdout)
        self.assertEqual(browse["route"], "music")
        music_lib = next(lib for lib in browse["libraries"] if lib["name"] == "music")
        self.assertEqual(sorted(Path(p).name for p in music_lib["files"]), sorted(KNOWLEDGE_DOCS))

        proc = run_h3av("knowledge", "search", "--library", "music", "押韵", "--limit", "3")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        hits = json.loads(proc.stdout)
        self.assertGreater(hits["total"], 0)
        for row in hits["results"]:
            self.assertTrue(row["path"].startswith("skills/music-director/references/"), row["path"])

        # --skill still cannot be mixed with project/route options.
        proc = run_h3av("reading", "plan", "--skill", "music-director", "--route", "music")
        self.assertEqual(proc.returncode, 2)

    def test_capability_catalog_registers_music_direction(self):
        catalog = json.loads(
            (ROOT / "core/abstraction/capability-catalog.json").read_text(encoding="utf-8"))
        creative = next(cat for cat in catalog["categories"] if cat["id"] == "creative")
        ids = [cap["id"] for cat in catalog["categories"] for cap in cat["capabilities"]]
        self.assertEqual(len(ids), len(set(ids)))
        capability = next(cap for cap in creative["capabilities"]
                          if cap["id"] == "creative.music_direction")
        self.assertIn("music-director", capability["owner_skills"])

        skills = {skill["id"]: skill for skill in catalog["skills"]}
        self.assertIn("music-director", skills)
        self.assertEqual(skills["music-director"]["path"], "skills/music-director/SKILL.md")
        self.assertIn("creative.music_direction", skills["music-director"]["capabilities"])
        self.assertIn("music-analysis", skills)  # analysis stays a separate skill
        for owner in ("music-director", "music-analysis"):
            self.assertTrue((ROOT / skills[owner]["path"]).is_file(), owner)

        implementations = [row for row in catalog["implementations"]
                           if row["capability_id"] == "creative.music_direction"]
        self.assertTrue(implementations)
        self.assertTrue(any(row["provider"] == "music-director" for row in implementations))
        for row in implementations:
            self.assertTrue((ROOT / row["path"]).is_file(), row["path"])
        impl_ids = [row["id"] for row in catalog["implementations"]]
        self.assertEqual(len(impl_ids), len(set(impl_ids)))


class MusicDirectorIntent(unittest.TestCase):
    INTENT = {
        "schema": "director-intent/v1",
        "task_type": "music/standalone-song",
        "creative_goal": "深夜城市通勤时的循环播放",
        "style_brief": {"genre": "city pop", "vocal": "warm female lead"},
        "rhythm": {"strategy": "steady mid-tempo groove, no forced drop"},
        "review_focus": ["hook within the first 15 seconds"],
    }

    def test_explicit_music_plan_in_workspace_and_project(self):
        for rel in ("music-plan.json", "task/music/music-plan.json"):
            with tempfile.TemporaryDirectory() as tmp:
                write_json(Path(tmp) / rel, {"director_intent": self.INTENT})
                resolved = di.resolve_for_project(Path(tmp), "music")
                self.assertTrue(resolved["declared"])
                self.assertEqual(resolved["route"], "music")
                self.assertEqual(resolved["source"], "director_intent")
                self.assertEqual(resolved["master_path"], rel)
                self.assertEqual(resolved["strategy"], "steady mid-tempo groove, no forced drop")
                self.assertEqual(len(resolved["intent_sha256"]), 64)

    def test_project_master_takes_precedence_over_workspace_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_json(Path(tmp) / "music-plan.json",
                       {"director_intent": {**self.INTENT, "creative_goal": "standalone"}})
            write_json(Path(tmp) / "task/music/music-plan.json",
                       {"director_intent": {**self.INTENT, "creative_goal": "in-project"}})
            resolved = di.resolve_for_project(Path(tmp), "music")
            self.assertEqual(resolved["master_path"], "task/music/music-plan.json")
            self.assertEqual(resolved["intent"]["creative_goal"], "in-project")

    def test_legacy_music_plan_fields_without_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_json(Path(tmp) / "music-plan.json", {"schema_version": "music-plan/v1"})
            empty = di.resolve_for_project(Path(tmp), "music")
            self.assertFalse(empty["declared"])
            self.assertEqual(empty["strategy"], "undecided")

            write_json(Path(tmp) / "music-plan.json", {
                "creative_goal": "毕业晚会的合唱曲",
                "genre": "mandopop ballad",
                "mood": "warm, nostalgic",
                "bpm": 78,
                "rhythm": "loose half-time pulse",
                "sections": [{"name": "verse"}, {"name": "chorus"}],
            })
            legacy = di.resolve_for_project(Path(tmp), "music")
            self.assertTrue(legacy["declared"])
            self.assertEqual(legacy["source"], "legacy_fields")
            self.assertEqual(legacy["intent"]["style_brief"]["genre"], "mandopop ballad")
            self.assertEqual(legacy["intent"]["style_brief"]["bpm"], 78)
            self.assertEqual(legacy["strategy"], "loose half-time pulse")
            self.assertIn("sections", legacy["intent"]["execution_intent"])

    def test_music_route_cross_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_json(Path(tmp) / "music-plan.json",
                       {"director_intent": {**self.INTENT, "task_type": "drama"}})
            with self.assertRaises(di.DirectorIntentError) as ctx:
                di.resolve_for_project(Path(tmp), "music")
            self.assertEqual(ctx.exception.code, "E_DIRECTOR_INTENT_ROUTE_MISMATCH")

        inline = di.resolve_inline({**self.INTENT, "task_type": "music"})
        self.assertEqual(inline["route"], "music")
        inline = di.resolve_inline({**self.INTENT, "task_type": "music:score_for_drama"})
        self.assertEqual(inline["route"], "music")

    def test_music_serves_upstream_business_intent(self):
        drama_intent = {
            "schema": "director-intent/v1",
            "task_type": "drama",
            "creative_goal": "家庭悬疑短剧，压抑克制",
            "style_brief": "冷色写实",
            "rhythm": {"strategy": "缓慢累积的压迫感"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            write_json(Path(tmp) / "task/drama/drama-plan.json",
                       {"director_intent": drama_intent})
            write_json(Path(tmp) / "music-plan.json", {"director_intent": {
                **self.INTENT,
                "task_type": "music/score_for_drama",
                "serves": {"route": "drama", "scope": "第三场至结尾配乐"},
            }})
            resolved = di.resolve_for_project(Path(tmp), "music")
            inherited = resolved["inherited"]
            self.assertEqual(inherited["route"], "drama")
            self.assertEqual(inherited["status"], "inherited")
            self.assertTrue(inherited["declared"])
            self.assertEqual(inherited["strategy"], "缓慢累积的压迫感")
            self.assertEqual(inherited["scope"], "第三场至结尾配乐")
            self.assertEqual(inherited["master_path"], "task/drama/drama-plan.json")
            self.assertFalse(inherited["recheck_required"])

            upstream_sha = inherited["intent_sha256"]
            # Pinned to the current upstream fingerprint: still valid.
            write_json(Path(tmp) / "music-plan.json", {"director_intent": {
                **self.INTENT,
                "task_type": "music/score_for_drama",
                "serves": {"route": "drama", "intent_sha256": upstream_sha},
            }})
            pinned = di.resolve_for_project(Path(tmp), "music")["inherited"]
            self.assertEqual(pinned["status"], "pinned")
            self.assertFalse(pinned["recheck_required"])

            # An authorized artistic contrast is recorded, not judged as loss.
            write_json(Path(tmp) / "music-plan.json", {"director_intent": {
                **self.INTENT,
                "task_type": "music/score_for_drama",
                "serves": {"route": "drama", "relationship": "counterpoint",
                           "authorization": "user explicitly asked for a cheerful counterpoint"},
            }})
            contrast = di.resolve_for_project(Path(tmp), "music")["inherited"]
            self.assertEqual(contrast["relationship"], "counterpoint")
            self.assertIn("user explicitly", contrast["authorization"])

            # Upstream director changes direction: the pin goes stale and asks
            # for a re-check, without forcing regeneration by itself.
            write_json(Path(tmp) / "music-plan.json", {"director_intent": {
                **self.INTENT,
                "task_type": "music/score_for_drama",
                "serves": {"route": "drama", "intent_sha256": upstream_sha},
            }})
            write_json(Path(tmp) / "task/drama/drama-plan.json", {"director_intent": {
                **drama_intent, "rhythm": {"strategy": "轻快喜剧节奏"}}})
            stale = di.resolve_for_project(Path(tmp), "music")["inherited"]
            self.assertEqual(stale["status"], "stale_pin")
            self.assertTrue(stale["recheck_required"])
            self.assertEqual(stale["strategy"], "轻快喜剧节奏")

    def test_serves_reports_missing_or_unsupported_upstream(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_json(Path(tmp) / "music-plan.json", {"director_intent": {
                **self.INTENT, "task_type": "music/score_for_galgame",
                "serves": {"route": "galgame"},
            }})
            missing = di.resolve_for_project(Path(tmp), "music")["inherited"]
            self.assertEqual(missing["status"], "upstream_undeclared")
            self.assertFalse(missing["declared"])

            write_json(Path(tmp) / "music-plan.json", {"director_intent": {
                **self.INTENT, "serves": {"route": "music"},
            }})
            unsupported = di.resolve_for_project(Path(tmp), "music")["inherited"]
            self.assertEqual(unsupported["status"], "unsupported_upstream_route")

    def test_serves_schema_validation(self):
        for bad in ("drama", {"route": "  "}, {"route": "drama", "intent_sha256": "abc"},
                    {"route": "drama", "scope": 5}):
            with self.assertRaises(di.DirectorIntentError):
                di.resolve_inline({**self.INTENT, "serves": bad})
        schema = json.loads(
            (ROOT / "schemas/director-intent-v1.schema.json").read_text(encoding="utf-8"))
        serves = schema["properties"]["serves"]
        self.assertEqual(serves["type"], "object")
        self.assertIn("route", serves["properties"])
        self.assertIn("relationship", serves["properties"])
        self.assertIn("authorization", serves["properties"])
        self.assertEqual(serves["properties"]["intent_sha256"]["pattern"], "^[0-9a-f]{64}$")

    def test_upstream_change_invalidates_music_review_dependency_not_own_fingerprint(self):
        import check_deliverables as cd
        import film_review
        drama_intent = {
            "schema": "director-intent/v1", "task_type": "drama",
            "creative_goal": "家庭悬疑短剧，压抑克制",
            "style_brief": "冷色写实", "rhythm": {"strategy": "缓慢累积的压迫感"},
        }
        music_intent = {
            **self.INTENT, "task_type": "music/score_for_drama",
            "serves": {"route": "drama", "scope": "第三场至结尾配乐"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "task/drama/drama-plan.json",
                       {"director_intent": drama_intent})
            write_json(root / "task/music/music-plan.json",
                       {"director_intent": music_intent})

            first = di.resolve_for_project(root, "music")
            self.assertTrue(first["declared"])
            self.assertEqual(len(first["intent_dependency_sha256"]), 64)
            self.assertEqual(di.verify_resolution(first)["intent_sha256"],
                             first["intent_sha256"])
            self.assertEqual(di.verify_resolution_fresh(first, root, "music")
                             ["intent_dependency_sha256"],
                             first["intent_dependency_sha256"])
            first_basis = cd.audit_basis(root, "music")
            self.assertEqual(first_basis["director_intent_sha256"],
                             first["intent_sha256"])
            self.assertEqual(first_basis["intent_dependency_sha256"],
                             first["intent_dependency_sha256"])

            # Tampering with the derived dependency is rejected.
            forged = json.loads(json.dumps(first))
            forged["intent_dependency_sha256"] = "0" * 64
            with self.assertRaises(di.DirectorIntentError) as ctx:
                di.verify_resolution(forged)
            self.assertEqual(ctx.exception.code, "E_RESOLUTION_TAMPERED")

            # Upstream drama director changes rhythm. Music's own design and
            # intent_sha256 stay identical; its review dependency and basis change.
            write_json(root / "task/drama/drama-plan.json",
                       {"director_intent": {
                           **drama_intent, "rhythm": {"strategy": "轻快喜剧节奏"},
                       }})
            second = di.resolve_for_project(root, "music")
            self.assertEqual(second["intent_sha256"], first["intent_sha256"])
            self.assertNotEqual(second["intent_dependency_sha256"],
                                first["intent_dependency_sha256"])
            second_basis = cd.audit_basis(root, "music")
            self.assertEqual(second_basis["director_intent_sha256"],
                             first_basis["director_intent_sha256"])
            self.assertNotEqual(second_basis["intent_dependency_sha256"],
                                first_basis["intent_dependency_sha256"])
            self.assertNotEqual(second_basis["basis_sha256"],
                                first_basis["basis_sha256"])

            # Old music resolution/review is stale because its dependency moved;
            # the error asks for re-check, not forced regeneration.
            with self.assertRaises(di.DirectorIntentError) as ctx:
                di.verify_resolution_fresh(first, root, "music")
            self.assertEqual(ctx.exception.code, "E_DIRECTOR_INTENT_STALE")
            self.assertIn("重新判断", str(ctx.exception))
            with self.assertRaises(ValueError):
                film_review.resolve_review_intent(first, route="music", project=root)

            # Normal CLI entry exposes the same audit basis and dependency.
            proc = run_h3av("audit-basis", "--project", str(root),
                            "--route", "music", "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            cli_basis = json.loads(proc.stdout)
            self.assertEqual(cli_basis["intent_dependency_sha256"],
                             second_basis["intent_dependency_sha256"])

    def test_standalone_music_dependency_is_stable_against_unrelated_upstream(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "music-plan.json", {"director_intent": self.INTENT})
            first = di.resolve_for_project(root, "music")
            self.assertNotIn("inherited", first)
            self.assertEqual(len(first["intent_dependency_sha256"]), 64)
            write_json(root / "task/drama/drama-plan.json", {"director_intent": {
                "schema": "director-intent/v1", "task_type": "drama",
                "creative_goal": "g", "style_brief": "s",
                "rhythm": {"strategy": "r"},
            }})
            second = di.resolve_for_project(root, "music")
            self.assertEqual(second["intent_sha256"], first["intent_sha256"])
            self.assertEqual(second["intent_dependency_sha256"],
                             first["intent_dependency_sha256"])

    def test_pinned_upstream_stale_dependency_and_missing_master_state(self):
        import check_deliverables as cd
        drama_intent = {
            "schema": "director-intent/v1", "task_type": "drama",
            "creative_goal": "g", "style_brief": "s",
            "rhythm": {"strategy": "r1"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "task/drama/drama-plan.json",
                       {"director_intent": drama_intent})
            drama = di.resolve_for_project(root, "drama")
            write_json(root / "music-plan.json", {"director_intent": {
                **self.INTENT, "task_type": "music/score_for_drama",
                "serves": {"route": "drama", "intent_sha256": drama["intent_sha256"]},
            }})
            pinned = di.resolve_for_project(root, "music")
            self.assertEqual(pinned["inherited"]["status"], "pinned")
            self.assertFalse(pinned["inherited"]["recheck_required"])
            write_json(root / "task/drama/drama-plan.json",
                       {"director_intent": {**drama_intent,
                                            "rhythm": {"strategy": "r2"}}})
            stale = di.resolve_for_project(root, "music")
            self.assertEqual(stale["intent_sha256"], pinned["intent_sha256"])
            self.assertNotEqual(stale["intent_dependency_sha256"],
                                pinned["intent_dependency_sha256"])
            self.assertEqual(stale["inherited"]["status"], "stale_pin")
            self.assertTrue(stale["inherited"]["recheck_required"])
            with self.assertRaises(di.DirectorIntentError) as ctx:
                di.verify_resolution_fresh(pinned, root, "music")
            self.assertEqual(ctx.exception.code, "E_DIRECTOR_INTENT_STALE")

        # Missing music master stays declared=false in the resolver; stage
        # contracts decide whether a master is required. The resolver still
        # returns a deterministic derived dependency for audit-basis consumers.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = di.resolve_for_project(root, "music")
            self.assertFalse(missing["declared"])
            self.assertEqual(len(missing["intent_dependency_sha256"]), 64)
            basis = cd.audit_basis(root, "music")
            self.assertEqual(basis["route"], "music")
            self.assertEqual(basis["inputs"][0]["state"], "ABSENT")


if __name__ == "__main__":
    unittest.main()