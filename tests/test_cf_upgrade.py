"""ComfyUI 0.50.0 upgrade contracts: /api fallback, same-Job context windows,
BlockSparseAttention, live-schema degradation and version policy."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]

import cf_http  # noqa: E402
import cf_optimizations as cfo  # noqa: E402
import cf_window_plan as cw  # noqa: E402
import compat  # noqa: E402
from runner import run_all as runner  # noqa: E402
from templates import build  # noqa: E402


class _Resp:
    def __init__(self, body=b"{}"):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class CfHttpTests(unittest.TestCase):
    def test_candidates_prefixed_then_bare_and_never_double_prefix(self):
        self.assertEqual(cf_http.url_candidates("http://127.0.0.1:8188/", "/prompt"),
                         ["http://127.0.0.1:8188/api/prompt", "http://127.0.0.1:8188/prompt"])
        self.assertEqual(cf_http.url_candidates("http://h:1", "/api/queue"),
                         ["http://h:1/api/queue"])

    def test_404_falls_back_to_bare_and_remembers_legacy(self):
        seen = []
        state = {}

        def opener(req, timeout=60):
            seen.append(req.full_url)
            if req.full_url.endswith("/api/prompt"):
                raise urllib.error.HTTPError(req.full_url, 404, "nf", None, None)
            return _Resp(b'{"prompt_id":"p1"}')

        out = cf_http.request_json("http://h:1", "/prompt", data=b"{}", method="POST",
                                   opener=opener, state=state)
        self.assertEqual(out["prompt_id"], "p1")
        self.assertEqual(seen, ["http://h:1/api/prompt", "http://h:1/prompt"])
        self.assertTrue(state["legacy"])

        seen.clear()
        cf_http.request_bytes("http://h:1", "/queue", opener=opener, state=state)
        # sticky legacy: the next request goes bare first and never probes /api again
        self.assertEqual(seen, ["http://h:1/queue"])

    def test_405_also_falls_back_and_new_server_sticks_prefixed(self):
        seen = []
        state = {}

        def opener(req, timeout=60):
            seen.append(req.full_url)
            if req.full_url.endswith("/api/view"):
                raise urllib.error.HTTPError(req.full_url, 405, "na", None, None)
            return _Resp(b"ok")

        cf_http.request_bytes("http://h:1", "/view", opener=opener, state=state)
        self.assertEqual(seen, ["http://h:1/api/view", "http://h:1/view"])
        self.assertTrue(state["legacy"])

        state2, seen2 = {}, []

        def opener2(req, timeout=60):
            seen2.append(req.full_url)
            return _Resp(b"{}")

        cf_http.request_json("http://h:1", "/system_stats", opener=opener2, state=state2)
        self.assertFalse(state2["legacy"])
        seen2.clear()
        cf_http.request_bytes("http://h:1", "/queue", opener=opener2, state=state2)
        self.assertEqual(seen2, ["http://h:1/api/queue"])

    def test_params_and_split_url(self):
        seen = []

        def opener(req, timeout=60):
            seen.append(req.full_url)
            return _Resp(b"ok")

        cf_http.request_bytes("http://h:1", "/view", params={"filename": "a b.png"}, opener=opener)
        self.assertEqual(seen[0], "http://h:1/api/view?filename=a+b.png")
        self.assertEqual(cf_http.split_url("http://h:1/api/view?x=1"),
                         ("http://h:1", "/api/view?x=1"))


class CfWindowPlanTests(unittest.TestCase):
    def test_single_pass_then_explicit_windowed(self):
        with self.assertRaises(ValueError):
            cw.plan(seconds=20, fps=24)
        with self.assertRaises(ValueError):
            cw.plan(seconds=20, fps=24, render_strategy="single_pass")
        single = cw.plan(seconds=10, fps=24)
        self.assertEqual(single["render_strategy"], "single_pass")
        self.assertEqual(single["expected_windows"], 1)
        self.assertEqual(single["overlap"], 0)

        plan = cw.plan(seconds=20, fps=24, render_strategy="windowed_long_video")
        self.assertEqual(plan["schema"], "cf-window-plan/v1")
        self.assertEqual(plan["node_class"], "MiniMaxH3ContextWindows")
        self.assertEqual(plan["frames"], 124)
        self.assertEqual(plan["overlap"], 39)
        self.assertEqual(plan["sequential_steps"], 0)
        self.assertEqual(plan["carry_frames"], 5)
        self.assertGreaterEqual(plan["expected_windows"], 2)
        self.assertEqual(len(plan["windows"]), plan["expected_windows"])
        self.assertEqual(cw.validate_plan(plan), [])

    def test_grid_validation_and_caps(self):
        with self.assertRaises(ValueError):
            cw.plan(seconds=20, fps=24, render_strategy="windowed_long_video", frames=50)
        with self.assertRaises(ValueError):
            cw.plan(seconds=20, fps=24, render_strategy="windowed_long_video", overlap=10)
        with self.assertRaises(ValueError):
            cw.plan(seconds=20, fps=24, render_strategy="windowed_long_video", sequential_steps=-1)
        with self.assertRaises(ValueError):
            cw.plan(seconds=20, fps=24, render_strategy="windowed_long_video", carry_frames=6)
        ok_carry = cw.plan(seconds=20, fps=24, render_strategy="windowed_long_video",
                           overlap=5, carry_frames=22)
        self.assertEqual(cw.validate_plan(ok_carry), [])
        self.assertLessEqual(cw.plan(seconds=600, fps=24, render_strategy="windowed_long_video")["total_frames"], 24 * 601)
        with self.assertRaises(ValueError):
            cw.plan(seconds=601, fps=24, render_strategy="windowed_long_video")

    def test_validate_plan_reports_tampering(self):
        plan = cw.plan(seconds=20, fps=24, render_strategy="windowed_long_video")
        bad = json.loads(json.dumps(plan))
        bad["overlap"] = 10
        bad["carry_frames"] = 6
        errs = cw.validate_plan(bad)
        self.assertTrue(any("overlap" in e for e in errs))
        self.assertTrue(any("carry_frames" in e for e in errs))
        bad2 = json.loads(json.dumps(plan))
        bad2["expected_windows"] = 1
        self.assertTrue(cw.validate_plan(bad2))


class CfOptimizationsTests(unittest.TestCase):
    LIVE_SCHEMA = {"BlockSparseAttention": {"input": {
        "required": {
            "model": ["MODEL"],
            "selection": ["COMFY_DYNAMICCOMBO_V3", {"options": [
                {"key": "spark-attn"}, {"key": "sol-attn"}]}],
        },
        "optional": {
            "start_percent": ["FLOAT", {"default": 0.0}],
            "sink_conditioning": [["exact_kv", "off"]],
        },
    }}}

    def test_default_is_spark_training_free_with_audio_sink(self):
        out = cfo.resolve(None)
        self.assertTrue(out["available"] and out["allowed"])
        self.assertEqual(out["selection"], "spark-attn")
        self.assertEqual(out["inputs"]["selection"], "spark-attn")
        self.assertEqual(out["inputs"]["selection.keep_percent"], 20.0)
        self.assertEqual(out["inputs"]["sink_conditioning"], "exact_kv_and_rows")

    def test_sol_uses_tau_and_trained_modes_require_flag(self):
        out = cfo.resolve({"selection": "sol-attn", "tau": 1.5})
        self.assertTrue(out["available"])
        self.assertEqual(out["inputs"]["selection.tau"], 1.5)
        self.assertNotIn("selection.keep_percent", out["inputs"])
        self.assertFalse(cfo.resolve({"selection": "vsa", "weights_trained": False})["available"])
        self.assertTrue(cfo.resolve({"selection": "vsa", "weights_trained": True})["available"])
        self.assertFalse(cfo.resolve({"enabled": False})["allowed"])

    def test_live_schema_degrades_selection_sink_and_unknown_fields(self):
        out = cfo.resolve({"selection": "vsa", "weights_trained": True,
                           "sink_conditioning": "exact_kv_and_rows"},
                          node_info=self.LIVE_SCHEMA)
        self.assertTrue(out["available"])
        self.assertEqual(out["selection"], "spark-attn")
        self.assertEqual(out["inputs"]["sink_conditioning"], "exact_kv")
        self.assertNotIn("min_tokens", out["inputs"])
        self.assertFalse(cfo.resolve(True, node_info={})["available"])


class _FakeClient:
    def __init__(self, info):
        self.info = info

    def object_info(self, cls):
        if isinstance(self.info, Exception):
            raise self.info
        return self.info


class CfRenderInjectionTests(unittest.TestCase):
    def _graph(self):
        return {
            "1": {"class_type": "BasicGuider", "inputs": {"model": ["2", 0]}},
            "2": {"class_type": "UNETLoader", "inputs": {}},
        }

    def test_render_injects_context_windows_then_sparse_before_guider(self):
        graph = self._graph()
        out = runner.render(
            graph, {},
            context_windows={"frames": 124, "overlap": 39, "sequential_steps": 10,
                             "carry_frames": 5, "freenoise": True},
            sparse_attention={"selection": "spark-attn", "keep_percent": 15})
        by_cls = {n["class_type"]: (nid, n) for nid, n in out.items()}
        self.assertIn("MiniMaxH3ContextWindows", by_cls)
        self.assertIn("BlockSparseAttention", by_cls)
        cw_id, cw_node = by_cls["MiniMaxH3ContextWindows"]
        sa_id, sa_node = by_cls["BlockSparseAttention"]
        # chain: UNET -> ContextWindows -> BlockSparseAttention -> BasicGuider.model
        self.assertEqual(cw_node["inputs"]["model"], ["2", 0])
        self.assertEqual(sa_node["inputs"]["model"], [cw_id, 0])
        self.assertEqual(out["1"]["inputs"]["model"], [sa_id, 0])
        self.assertEqual(cw_node["inputs"]["context_length"], 124)
        self.assertEqual(cw_node["inputs"]["context_overlap"], 39)
        self.assertEqual(cw_node["inputs"]["sequential_steps"], 10)
        self.assertEqual(cw_node["inputs"]["carry_frames"], 5)
        self.assertEqual(sa_node["inputs"]["selection"], "spark-attn")
        self.assertEqual(sa_node["inputs"]["selection.keep_percent"], 15.0)
        # source graph is not mutated
        self.assertEqual(graph, self._graph())

    def test_context_inputs_omit_sequential_fields_when_disabled(self):
        ins = runner._context_window_node_inputs({
            "frames": 124, "overlap": 39, "sequential_steps": 0,
            "carry_frames": 5, "send_sequential": False})
        self.assertNotIn("sequential_steps", ins)
        self.assertNotIn("carry_frames", ins)
        self.assertEqual(ins["context_length"], 124)
        self.assertEqual(ins["context_overlap"], 39)

    def test_live_schema_old_node_drops_sequential_fields(self):
        old = {"MiniMaxH3ContextWindows": {"input": {
            "required": {"model": ["MODEL"], "context_length": ["INT"],
                         "context_overlap": ["INT"], "fuse_method": ["COMBO"],
                         "freenoise": ["BOOLEAN"], "split_conds_to_windows": ["BOOLEAN"]}}}}
        client = _FakeClient(old)
        spec = runner._resolve_cf_window_render_spec(
            client, {"frames": 124, "overlap": 39, "sequential_steps": 8,
                     "carry_frames": 5, "freenoise": True})
        self.assertFalse(spec["send_sequential"])
        self.assertNotIn("sequential_steps", spec)
        self.assertNotIn("carry_frames", spec)
        self.assertEqual(spec["frames"], 124)

        new = {"MiniMaxH3ContextWindows": {"input": {
            "required": {"model": ["MODEL"], "context_length": ["INT"],
                         "context_overlap": ["INT"], "fuse_method": ["COMBO"],
                         "freenoise": ["BOOLEAN"], "split_conds_to_windows": ["BOOLEAN"]},
            "optional": {"sequential_steps": ["INT"], "carry_frames": ["INT"]}}}}
        spec2 = runner._resolve_cf_window_render_spec(
            _FakeClient(new), {"frames": 124, "overlap": 39, "sequential_steps": 8,
                               "carry_frames": 5})
        self.assertTrue(spec2["send_sequential"])
        self.assertEqual(spec2["sequential_steps"], 8)

        with self.assertRaises(RuntimeError):
            runner._resolve_cf_window_render_spec(_FakeClient({}), {"frames": 124, "overlap": 39})
        # network failure leaves schema unknown: assume support, don't fail the job
        spec3 = runner._resolve_cf_window_render_spec(
            _FakeClient(RuntimeError("offline")), {"frames": 124, "overlap": 39})
        self.assertFalse(spec3["send_sequential"])
        self.assertNotIn("sequential_steps", spec3)

    def test_resolve_sparse_filters_to_live_schema_and_fails_when_node_missing(self):
        client = _FakeClient(CfOptimizationsTests.LIVE_SCHEMA)
        decision = runner._resolve_cf_sparse(client, {"selection": "spark-attn"})
        self.assertTrue(decision["available"])
        self.assertIn("selection.keep_percent", decision["inputs"])
        self.assertNotIn("min_tokens", decision["inputs"])
        self.assertNotIn("verbose", decision["inputs"])
        with self.assertRaises(RuntimeError):
            runner._resolve_cf_sparse(_FakeClient({}), {"selection": "spark-attn"})


class CfBuildWindowPlanTests(unittest.TestCase):
    def _cfg(self, scene):
        return {"skillpack_root": str(ROOT), "engine": "comfyui", "mode": "dance",
                "scenes": {"from": "list", "list": [dict(scene)]}}

    def test_cf_windowed_plan_is_built_without_prompt_block_compilation(self):
        scene = {"id": "A", "seconds": 20, "shots": 1,
                 "render_strategy": "windowed_long_video", "prompt": "Shot A full prompt"}
        project = {"engine": "comfyui", "output": {"fps": 24},
                   "scenes": [dict(scene)]}
        notes = []
        build.apply_window_plans(self._cfg(scene), project, notes)
        out = project["scenes"][0]
        self.assertEqual(out["render_strategy"], "windowed_long_video")
        self.assertEqual(out["window_plan"]["schema"], "cf-window-plan/v1")
        self.assertEqual(out["window_plan"]["frames"], 124)
        self.assertEqual(out["window_plan"]["overlap"], 39)
        self.assertGreaterEqual(out["window_plan"]["expected_windows"], 2)
        self.assertEqual(out["prompt"], "Shot A full prompt")
        self.assertNotIn("prompt_compilation", project)
        self.assertTrue(any("ComfyUI 同 Job 窗口化" in n for n in notes))
        self.assertEqual(cw.validate_plan(out["window_plan"]), [])

    def test_cf_over_15s_without_windowed_or_with_addguide_is_rejected(self):
        scene = {"id": "A", "seconds": 20, "shots": 1}
        project = {"engine": "comfyui", "output": {"fps": 24}, "scenes": [dict(scene)]}
        with self.assertRaises(build.BuildError) as ctx:
            build.apply_window_plans(self._cfg(scene), project, [])
        self.assertIn("windowed_long_video", str(ctx.exception))

        scene2 = {"id": "A", "seconds": 20, "shots": 1, "addguide": True,
                  "render_strategy": "windowed_long_video"}
        project2 = {"engine": "comfyui", "output": {"fps": 24}, "scenes": [dict(scene2)]}
        with self.assertRaises(build.BuildError) as ctx2:
            build.apply_window_plans(self._cfg(scene2), project2, [])
        self.assertIn("互斥", str(ctx2.exception))

    def test_cf_short_single_pass_still_uses_single_window(self):
        scene = {"id": "A", "seconds": 12, "shots": 1}
        project = {"engine": "comfyui", "output": {"fps": 24}, "scenes": [dict(scene)]}
        build.apply_window_plans(self._cfg(scene), project, [])
        out = project["scenes"][0]
        self.assertEqual(out["render_strategy"], "single_pass")
        self.assertNotIn("window_plan", out)


class CfCompatTests(unittest.TestCase):
    def test_dynamic_combo_options_are_verified(self):
        import verify_workflow_inputs as vwi
        spec = ["COMFY_DYNAMICCOMBO_V3", {"options": [{"key": "spark-attn"}, {"key": "sol-attn"}]}]
        self.assertEqual(vwi.combo_options(spec), ["spark-attn", "sol-attn"])
        self.assertEqual(vwi.combo_options([["a", "b"]]), ["a", "b"])
        self.assertIsNone(vwi.combo_options(["STRING", {}]))

    def test_verified_defaults_and_legacy_flags(self):
        tested = compat.comfyui_status((0, 50, 0))
        self.assertEqual(tested["state"], "tested")
        self.assertFalse(tested["blocking"])
        newer = compat.comfyui_status((0, 51, 0))
        self.assertEqual(newer["state"], "verified_default")
        self.assertFalse(newer["blocking"])
        legacy = compat.comfyui_status((0, 47, 3))
        self.assertEqual(legacy["state"], "supported")
        self.assertFalse(legacy["blocking"])
        old = compat.comfyui_status((0, 47, 0))
        self.assertEqual(old["state"], "legacy_supported")
        self.assertFalse(old["blocking"])
        partial = compat.comfyui_status((0, 40, 0))
        self.assertEqual(partial["state"], "legacy_partial")
        self.assertFalse(partial["blocking"])
        self.assertTrue(any("windowed_long_video" in n for n in partial["notes"]))
        self.assertEqual(compat.comfyui_status("")["state"], "unknown")


if __name__ == "__main__":
    unittest.main()
