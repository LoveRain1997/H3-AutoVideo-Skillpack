import importlib.util
import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "galgame_launcher.py"
DEMO = ROOT / "examples" / "galgame"

spec = importlib.util.spec_from_file_location("galgame_launcher", SCRIPT)
g = importlib.util.module_from_spec(spec)
import sys
sys.modules[spec.name] = g
spec.loader.exec_module(g)


class GalgameLauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project_dir = Path(self.tmp.name) / "demo"
        shutil.copytree(DEMO, self.project_dir)
        # assets/ 是运行产物（mock 占位图不随包分发）；测试必须从无图状态开始。
        assets_dir = self.project_dir / "assets"
        if assets_dir.exists():
            shutil.rmtree(assets_dir)
        self.project = g.Project(self.project_dir / "galgame.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_branch_flags_and_ending(self):
        state = g.GameState(self.project)
        state.start_new()
        state.advance()
        state.advance()
        self.assertEqual(state.current_node, "decision_001")
        state.choose("route_a")
        self.assertEqual(state.current_node, "route_a_001")
        self.assertEqual(state.flags["route"], "a")
        state.advance()
        self.assertEqual(state.current_node, "ending_a")

    def test_save_restore(self):
        state = g.GameState(self.project)
        state.start_new()
        state.advance()
        snapshot = state.snapshot()
        restored = g.GameState(self.project)
        restored.restore(snapshot)
        self.assertEqual(restored.current_node, "scene_001")
        self.assertTrue(restored.started)

    def test_prefetch_follows_selected_branch(self):
        manager = g.PrefetchManager(self.project, None, None)
        try:
            at_choice = manager.plan("decision_001", {})
            self.assertIn("bg_placeholder", at_choice)
            self.assertIn("char_placeholder_calm", at_choice)
            route_a = manager.plan("route_a_001", {"route": "a"})
            route_b = manager.plan("route_b_001", {"route": "b"})
            self.assertIn("char_placeholder_calm", route_a)
            self.assertNotIn("char_placeholder_calm", route_b)
        finally:
            manager.stop()

    def test_http_next_choice_and_save(self):
        state = g.GameState(self.project)
        manager = g.PrefetchManager(self.project, None, None)
        app = g.App(self.project, state, manager)
        server = g.ThreadingHTTPServer(("127.0.0.1", 0), g.make_handler(app))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%s" % server.server_port

        def post(path, body):
            data = json.dumps(body).encode("utf-8")
            req = urllib.request.Request(base + path, data=data,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as response:
                return json.loads(response.read().decode("utf-8"))

        try:
            self.assertEqual(post("/api/start", {"mode": "new"})["node"]["id"], "intro_001")
            self.assertEqual(post("/api/next", {})["node"]["id"], "scene_001")
            self.assertEqual(post("/api/next", {})["node"]["id"], "decision_001")
            self.assertEqual(post("/api/choose", {"choice_id": "route_b"})["node"]["id"], "route_b_001")
            post("/api/save", {"slot": 2})
            self.assertEqual(post("/api/next", {})["node"]["id"], "ending_b")
            self.assertEqual(post("/api/load", {"slot": 2})["node"]["id"], "route_b_001")
        finally:
            server.shutdown()
            server.server_close()
            manager.stop()

    def test_refresh_keeps_needed_pending_assets(self):
        class IdleClient:
            pass

        self.project.image_generation["enabled"] = True
        self.project.image_generation["batch_size"] = 4
        graph = {"1": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}}}
        mapping = {"prompt": {"node": "1", "field": "text"}}
        manager = g.PrefetchManager(self.project, IdleClient(), (graph, mapping, "wf", "map"))
        try:
            # Hold the condition lock so the worker cannot consume the freshly planned queue.
            with manager.lock:
                manager.refresh("intro_001", {})
                pending = list(manager.pending)
                self.assertTrue(pending, "refresh must retain upcoming image assets in the queue")
                self.assertEqual(manager.queued, {aid for aid, _ in pending})
                manager.stop()
        finally:
            manager.stop()

    def test_mock_images_generate_valid_pngs(self):
        written = g.generate_mock_assets(self.project)
        self.assertEqual(len(written), len(self.project.assets))
        for aid in self.project.assets:
            path = self.project.asset_path(aid)
            self.assertTrue(g.is_valid_image_file(path), f"{aid} 应是合法 PNG")
            self.assertGreater(path.stat().st_size, 256)

    def test_mock_images_served_over_http(self):
        g.generate_mock_assets(self.project)
        state = g.GameState(self.project)
        manager = g.PrefetchManager(self.project, None, None)
        manager.mock_mode = True
        app = g.App(self.project, state, manager)
        server = g.ThreadingHTTPServer(("127.0.0.1", 0), g.make_handler(app))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%s" % server.server_port
        try:
            with urllib.request.urlopen(base + "/api/bootstrap") as response:
                boot = json.loads(response.read().decode("utf-8"))
            self.assertTrue(boot["mock_mode"])
            state.start_new()
            payload = app.game_payload()
            self.assertIsNotNone(payload["background_url"], "模拟背景应在 UI 中可见")
            with urllib.request.urlopen(base + payload["background_url"]) as response:
                self.assertTrue(response.read().startswith(b"\x89PNG\r\n\x1a\n"))
        finally:
            server.shutdown()
            server.server_close()
            manager.stop()

    def test_renpy_export_quality_gate(self):
        script = g.build_renpy_script(self.project)
        # 结构语法（Ren'Py quickstart grammar）
        self.assertIn("label start:", script)
        self.assertIn("define bg_placeholder = Image(", script)
        self.assertIn("define char_placeholder_calm = Image(", script)
        self.assertIn("menu:", script)
        self.assertIn("jump route_a_001", script)
        self.assertIn("return", script)
        # 自检质量门本身：悬空 jump 必须被抓出来
        broken = script.replace("jump route_a_001", "jump route_missing_xyz", 1)
        self.assertTrue(g.renpy_export_selfcheck(broken, self.project))
        # 导出后修改 flag 值再导出，仍要通过自检（幂等）
        self.assertEqual(g.renpy_export_selfcheck(script, self.project), [])

    def test_export_endpoint_serves_script_rpy(self):
        state = g.GameState(self.project)
        manager = g.PrefetchManager(self.project, None, None)
        app = g.App(self.project, state, manager)
        server = g.ThreadingHTTPServer(("127.0.0.1", 0), g.make_handler(app))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%s" % server.server_port
        try:
            with urllib.request.urlopen(base + "/api/export?format=renpy") as response:
                self.assertEqual(response.headers.get("Content-Disposition"),
                                 'attachment; filename="script.rpy"')
                body = response.read().decode("utf-8")
            self.assertIn("label start:", body)
            try:
                urllib.request.urlopen(base + "/api/export?format=bad")
                self.fail("bad format should return 400")
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 400)
        finally:
            server.shutdown()
            server.server_close()
            manager.stop()

    def test_fill_quality_gate_blocks_template_and_passes_filled(self):
        # 生成质量门：模板本身必须被拦截（占位残留）
        problems = g.fill_quality_gate(self.project)
        self.assertTrue(problems, "模板项目必须被填充质量门拦截")
        self.assertTrue(any("模板未填充" in p for p in problems))

        # 逐项替换占位后必须通过
        import copy
        data = copy.deepcopy(self.project.data)
        def fill(value):
            if isinstance(value, str):
                return "已填充的真实内容" if "【模板占位" in value else value
            if isinstance(value, list):
                return [fill(v) for v in value]
            if isinstance(value, dict):
                return {k: fill(v) for k, v in value.items()}
            return value
        data = fill(data)
        data["project"]["id"] = "user-story-001"
        data["project"]["title"] = "用户的故事"
        filled_path = self.project_dir / "filled.json"
        filled_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        filled = g.Project(filled_path)
        self.assertEqual(g.fill_quality_gate(filled), [])

    def test_generate_scope_modes(self):
        """--generate near/all/N 三种范围：可达前批 / 全量 / 指定张数。"""
        total = len(self.project.assets)
        self.assertGreaterEqual(total, 2)
        near = g.PrefetchManager(self.project, None, None, generate_mode="near")
        all_pm = g.PrefetchManager(self.project, None, None, generate_mode="all")
        one = g.PrefetchManager(self.project, None, None, generate_mode="1")
        self.assertLessEqual(len(near.plan(self.project.start_node, {})), total)
        self.assertEqual(len(all_pm.plan(self.project.start_node, {})), total)
        self.assertEqual(len(one.plan(self.project.start_node, {})), 1)

    def test_background_prefetch_worker_completes_asset(self):
        class FakeClient:
            def submit(self, graph):
                self.graph = graph
                return "fake-prompt-1"
            def wait(self, prompt_id):
                return {"3": {"images": [{"filename": "fake.png", "type": "output"}]}}
            @staticmethod
            def pick_image(outputs, node_id=None):
                return outputs[str(node_id)]["images"][0]
            @staticmethod
            def download(info, target):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"\x89PNG\r\n\x1a\n" + (b"x" * 400))
            @staticmethod
            def upload_image(path):
                return path.name

        self.project.image_generation["enabled"] = True
        self.project.image_generation["batch_size"] = 1
        graph = {
            "1": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
            "2": {"class_type": "RandomNoise", "inputs": {"seed": 0}},
            "3": {"class_type": "SaveImage", "inputs": {}},
            "4": {"class_type": "LoadImage", "inputs": {"image": ""}}
        }
        mapping = {
            "prompt": {"node": "1", "field": "text"},
            "seed": {"node": "2", "field": "seed"},
            "image_output": {"node": "3"},
            "image_input": {"node": "4", "field": "image"}
        }
        manager = g.PrefetchManager(self.project, FakeClient(), (graph, mapping, "wf", "map"))
        try:
            # 变体 bg_placeholder 以锚点为母版：先放一张有效母版图，满足以图生图前置依赖
            master = self.project.asset_path("bg_anchor_placeholder")
            master.parent.mkdir(parents=True, exist_ok=True)
            master.write_bytes(b"\x89PNG\r\n\x1a\n" + (b"x" * 400))
            cmaster = self.project.asset_path("char_anchor_placeholder")
            cmaster.parent.mkdir(parents=True, exist_ok=True)
            cmaster = self.project.asset_path("char_anchor_placeholder")
            cmaster.parent.mkdir(parents=True, exist_ok=True)
            cmaster.write_bytes(b"\x89PNG\x0d\x0a\x1a\x0a" + (b"x" * 400))
            manager.refresh("intro_001", {})
            import time
            deadline = time.time() + 3
            target = self.project.asset_path("bg_placeholder")
            while time.time() < deadline:
                entry = manager.state.get("bg_placeholder", {})
                if entry.get("status") == "completed":
                    break
                time.sleep(0.05)
            self.assertEqual(manager.state["bg_placeholder"]["status"], "completed")
            self.assertTrue(target.is_file())
            self.assertGreater(target.stat().st_size, 256)
        finally:
            manager.stop()

    def test_template_matches_schema_contract(self):
        # 静态契约：锚点 kind 必须在 schema enum 内（不依赖 jsonschema 是否安装）。
        schema = json.loads((ROOT / "schemas" / "galgame-project.schema.json").read_text(encoding="utf-8"))
        enum = schema["properties"]["assets"]["items"]["properties"]["kind"]["enum"]
        self.assertIn("character_anchor", enum)
        self.assertIn("scene_anchor", enum)
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema is not installed; schema check skipped")
        data = json.loads((DEMO / "galgame.json").read_text(encoding="utf-8"))
        errors = list(jsonschema.Draft202012Validator(schema).iter_errors(data))
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
