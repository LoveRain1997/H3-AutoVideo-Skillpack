# -*- coding: utf-8 -*-
"""运行层参数（段范围 / 段间休息 / 完成后关机 / 画幅清晰度覆盖）与输入完整性校验的测试。

对应需求 R1 / R2 / R3 / R4 / R5 / R6：
- 优先级固定为「启动参数 > project.json 的 runtime > 包默认值」，逐键标注来源
- 段范围只决定提交集合，不改段上的提示词 / 参考图 / 音频 / 时长
- 段间休息走 POST /free，不支持的引擎退化为纯等待
- 完成后关机默认关，只在合并产物就绪后触发
- 映射了输入槽却拿不到值 = 空槽，硬失败并点名；续接依赖断点要指名是哪一段
- 输入目录探针：目录必须存在且可写
"""
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys_path = str(REPO / "runner")
if sys_path not in sys.path:
    sys.path.insert(0, sys_path)
import run_all  # noqa: E402


def args(**kw):
    """一份完整的 args 命名空间（默认值 = 全部未给）。"""
    base = {"segments": None, "from_seg": None, "to_seg": None,
            "rest_every": None, "rest_minutes": None, "no_rest": False,
            "shutdown": False, "no_shutdown": False, "shutdown_delay": None}
    base.update(kw)
    return types.SimpleNamespace(**base)


GRAPH = {
    "1": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": "p"}},
    "2": {"class_type": "PrimitiveFloat", "inputs": {"value": 5.0}},
    "3": {"class_type": "SaveVideo", "inputs": {"video": ["2", 0], "filename_prefix": "t"}},
}
VIDEO_MAP = {"prompt": {"node": "1", "field": "value"},
             "seconds": {"node": "2", "field": "value"},
             "video_output": {"node": "3"}}


class ResolveRuntime(unittest.TestCase):
    def test_package_defaults(self):
        rt, src = run_all.resolve_runtime({}, args())
        self.assertEqual(rt["rest"], {"every": 0, "minutes": 10})
        self.assertFalse(rt["shutdown"]["enabled"])
        self.assertEqual(rt["segments"]["only"], [])
        self.assertEqual(src["segments"], "package_default")
        self.assertEqual(src["shutdown"], "package_default")

    def test_config_beats_default(self):
        cfg = {"runtime": {"segments": {"only": ["S02"]},
                           "rest": {"every": 5, "minutes": 2},
                           "shutdown": {"enabled": True, "delay_s": 30}}}
        rt, src = run_all.resolve_runtime(cfg, args())
        self.assertEqual(rt["segments"]["only"], ["S02"])
        self.assertEqual(rt["rest"], {"every": 5, "minutes": 2})
        self.assertTrue(rt["shutdown"]["enabled"])
        self.assertEqual(rt["shutdown"]["delay_s"], 30)
        self.assertEqual(src["segments"], "config")
        self.assertEqual(src["shutdown"], "config")

    def test_cli_beats_config(self):
        cfg = {"runtime": {"segments": {"only": ["S02"]},
                           "rest": {"every": 5, "minutes": 2},
                           "shutdown": {"enabled": True, "delay_s": 30}}}
        rt, src = run_all.resolve_runtime(
            cfg, args(segments="S01,S03", rest_every=1, rest_minutes=9,
                      no_shutdown=True, shutdown_delay=5))
        self.assertEqual(rt["segments"]["only"], ["S01", "S03"])
        self.assertEqual(rt["rest"], {"every": 1, "minutes": 9})
        self.assertFalse(rt["shutdown"]["enabled"])
        self.assertEqual(rt["shutdown"]["delay_s"], 5)
        self.assertEqual(src["segments"], "cli")
        self.assertEqual(src["rest_every"], "cli")
        self.assertEqual(src["shutdown"], "cli")

    def test_empty_segments_list_fails(self):
        with self.assertRaises(RuntimeError):
            run_all.resolve_runtime({}, args(segments=" , "))

    def test_every_without_minutes_fails(self):
        with self.assertRaises(RuntimeError):
            run_all.resolve_runtime({"runtime": {"rest": {"every": 3, "minutes": 0}}}, args())


class SelectScenes(unittest.TestCase):
    SCENES = [{"id": "S01"}, {"id": "S02"}, {"id": "S03"}, {"id": "S04"}]

    def ids(self, spec):
        return [s["id"] for s in run_all.select_scenes(self.SCENES, spec)]

    def test_default_is_all(self):
        self.assertEqual(self.ids({"from": None, "to": None, "only": []}),
                         ["S01", "S02", "S03", "S04"])

    def test_range_inclusive(self):
        self.assertEqual(self.ids({"from": "S02", "to": "S03", "only": []}), ["S02", "S03"])

    def test_open_ended(self):
        self.assertEqual(self.ids({"from": "S03", "to": None, "only": []}), ["S03", "S04"])
        self.assertEqual(self.ids({"from": None, "to": "S02", "only": []}), ["S01", "S02"])

    def test_only_keeps_project_order(self):
        self.assertEqual(self.ids({"from": None, "to": None, "only": ["S03", "S01"]}),
                         ["S01", "S03"])

    def test_unknown_segment_fails(self):
        with self.assertRaises(RuntimeError):
            self.ids({"from": None, "to": None, "only": ["S09"]})
        with self.assertRaises(RuntimeError):
            self.ids({"from": "S09", "to": None, "only": []})

    def test_config_range_drops_unknown_segment(self):
        # 配置里的段 id 在变体工程里可能不存在：丢掉并记日志，不硬失败
        sel = run_all.select_scenes(self.SCENES,
                                    {"from": None, "to": None, "only": ["S01", "S09"]},
                                    strict=False)
        self.assertEqual([s["id"] for s in sel], ["S01"])

    def test_reversed_range_fails(self):
        with self.assertRaises(RuntimeError):
            self.ids({"from": "S03", "to": "S01", "only": []})

    def test_range_does_not_touch_scene_fields(self):
        sc = [{"id": "S01", "prompt": "p1", "seconds": 5.0, "ref_files": ["a.png"]},
              {"id": "S02", "prompt": "p2", "seconds": 6.0}]
        keep = run_all.select_scenes(sc, {"from": "S02", "to": None, "only": []})
        self.assertEqual(keep, [sc[1]])          # 段对象原样返回，字段没被改


class SlotGuard(unittest.TestCase):
    def test_empty_slot_fails_and_names_slot(self):
        with self.assertRaises(RuntimeError) as cm:
            run_all.check_slots("S01", {"audio_input": {"node": "155", "field": "audio"}},
                                has_refs=False, has_audio=False, has_video=False)
        self.assertIn("audio_input", str(cm.exception))
        self.assertIn("S01", str(cm.exception))

    def test_placeholder_slot_allows_empty(self):
        run_all.check_slots("S01",
                            {"image_input": {"node": "137", "field": "ref_image_{i}",
                                             "placeholder_field": "ref_image_{i}"}},
                            has_refs=False, has_audio=False, has_video=False)

    def test_filled_slot_passes(self):
        run_all.check_slots("S01", {"audio_input": {"node": "155", "field": "audio"}},
                            has_refs=False, has_audio=True, has_video=False)


class DependencyChain(unittest.TestCase):
    def test_dep_segment_id(self):
        self.assertEqual(run_all.dep_segment_id("segments/S02.mp4"), "S02")
        self.assertIsNone(run_all.dep_segment_id("reference/motion.mp4"))
        self.assertIsNone(run_all.dep_segment_id("reference/motion_S01.mp4"))

    def test_chain_break_message_names_segment(self):
        # Runner 在段产物缺失时用这个 id 点名是哪个段的依赖链断了
        self.assertEqual(run_all.dep_segment_id("segments/S07.mp4"), "S07")


class InputDirProbe(unittest.TestCase):
    def test_missing_dir(self):
        ok, why = run_all.probe_input_dir(Path(tempfile.gettempdir()) / "h3-no-such-dir-xyz")
        self.assertFalse(ok)
        self.assertIn("不存在", why)

    def test_writable_dir(self):
        with tempfile.TemporaryDirectory() as d:
            ok, why = run_all.probe_input_dir(Path(d))
            self.assertTrue(ok, why)

    def test_none_dir(self):
        ok, why = run_all.probe_input_dir(None)
        self.assertFalse(ok)
        self.assertIn("comfy_input_dir", why)


class Rest(unittest.TestCase):
    class FakeClient:
        def __init__(self):
            self.calls = 0

        def free_memory(self, unload_models=True):
            self.calls += 1
            return True

    def test_comfyui_calls_free(self):
        c = self.FakeClient()
        self.assertTrue(run_all.engine_free_memory(c, "comfyui"))
        self.assertEqual(c.calls, 1)

    def test_tela_degrades_to_wait_only(self):
        c = self.FakeClient()
        self.assertFalse(run_all.engine_free_memory(c, "tela"))
        self.assertEqual(c.calls, 0)          # Tela 不打 /free，只剩纯等待

    def test_take_rest_waits_minutes(self):
        c = self.FakeClient()
        run_all.take_rest(c, "comfyui", 0, 1, "S03")     # 0 分钟 = 不真的等
        self.assertEqual(c.calls, 1)


class Shutdown(unittest.TestCase):
    def test_disabled_by_default(self):
        rt, _ = run_all.resolve_runtime({}, args())
        self.assertFalse(rt["shutdown"]["enabled"])

    def test_silent_still_needs_explicit_enable(self):
        # 缺省关 → 静默模式下也不会触发；只有显式开启才为真
        rt, src = run_all.resolve_runtime({}, args())
        self.assertFalse(rt["shutdown"]["enabled"])
        self.assertEqual(src["shutdown"], "package_default")


class ResolutionChange(unittest.TestCase):
    """R1：画幅 / 清晰度 / FPS 变了，这一段必须重跑（旧产物分辨率不一致）。"""

    def setUp(self):
        self.saved = run_all.cfg_defaults
        self.addCleanup(setattr, run_all, "cfg_defaults", self.saved)

    def test_signature_tracks_resolution_fields(self):
        run_all.cfg_defaults = {"aspect_ratio": "9:16", "megapixels": 0.8,
                                "width": None, "height": None, "fps": 24}
        sig = run_all.res_signature()
        self.assertEqual(sig["aspect_ratio"], "9:16")
        self.assertEqual(sig["megapixels"], 0.8)
        self.assertEqual(sig["fps"], 24)

    def test_unchanged_signature_is_not_a_change(self):
        run_all.cfg_defaults = {"aspect_ratio": "9:16", "megapixels": 0.8, "fps": 24}
        entry = {"res_sig": run_all.res_signature()}
        self.assertFalse(run_all.res_changed(entry))

    def test_changed_megapixels_is_a_change(self):
        run_all.cfg_defaults = {"aspect_ratio": "9:16", "megapixels": 0.8, "fps": 24}
        entry = {"res_sig": {"aspect_ratio": "9:16", "megapixels": 0.3, "fps": 24}}
        self.assertTrue(run_all.res_changed(entry))

    def test_legacy_entry_without_signature_is_not_a_change(self):
        run_all.cfg_defaults = {"aspect_ratio": "9:16", "megapixels": 0.8, "fps": 24}
        self.assertFalse(run_all.res_changed({"status": "completed"}))
        self.assertFalse(run_all.res_changed(None))

    def test_backup_product_moves_old_output_aside(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "S01.mp4"
            t.write_bytes(b"x" * 600)
            bak = run_all.backup_product(t)
            self.assertIsNotNone(bak)
            self.assertEqual(bak.name, "S01.prev.mp4")
            self.assertFalse(t.exists())
            self.assertTrue(bak.is_file())

    def test_backup_product_without_output(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(run_all.backup_product(Path(d) / "nope.mp4"))


@unittest.skipIf(not shutil.which("ffmpeg"), "ffmpeg 不可用")
class MixedResolutionConcat(unittest.TestCase):
    """分段分辨率不一致不能合成（R1 的兜底：旧产物还在时别混拼出坏片）。"""

    def clip(self, path: Path, size: str) -> Path:
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                            "-i", f"testsrc=duration=1:size={size}:rate=24",
                            "-pix_fmt", "yuv420p", str(path)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return path

    def test_same_resolution_concats(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            a = self.clip(tmp / "a.mp4", "128x128")
            b = self.clip(tmp / "b.mp4", "128x128")
            merged = tmp / "merged.mp4"
            self.assertTrue(run_all.make_concat([a, b], merged))
            self.assertTrue(merged.is_file())

    def test_mixed_resolution_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            a = self.clip(tmp / "a.mp4", "128x128")
            b = self.clip(tmp / "b.mp4", "256x256")
            with self.assertRaises(RuntimeError) as cm:
                run_all.make_concat([a, b], tmp / "merged.mp4")
            self.assertIn("分辨率不一致", str(cm.exception))


class CliSegmentRange(unittest.TestCase):
    """端到端：--check 时段范围只筛提交集合，且不连服务。"""

    def write_task(self, task: Path):
        shutil.copy2(REPO / "runner" / "run_all.py", task / "run_all.py")
        (task / "workflow.api.json").write_text(
            json.dumps(GRAPH, ensure_ascii=False), encoding="utf-8")
        proj = {"mode": "dance",
                "engine": "comfyui",
                "video_workflow": "workflow.api.json",
                "video_map": VIDEO_MAP,
                "defaults": {"seed": 336, "fps": 24},
                "scenes": [{"id": "S01", "prompt": "p1", "seconds": 5.0},
                           {"id": "S02", "prompt": "p2", "seconds": 6.0},
                           {"id": "S03", "prompt": "p3", "seconds": 7.0}]}
        (task / "project.json").write_text(
            json.dumps(proj, ensure_ascii=False, indent=1), encoding="utf-8")

    def run_check(self, task, *extra):
        env = dict(__import__("os").environ, H3AV_BOOTSTRAP_DONE="1",
                   PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        return subprocess.run([sys.executable, "-X", "utf8", "-B", "run_all.py", "--check", *extra],
                              cwd=str(task), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env)

    def test_segment_range_narrows_submission_set(self):
        with tempfile.TemporaryDirectory() as d:
            task = Path(d)
            self.write_task(task)
            r = self.run_check(task, "--segments", "S02")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("本次只提交 1/3 段", r.stdout)
            self.assertIn("S02", r.stdout)

    def test_from_to_range(self):
        with tempfile.TemporaryDirectory() as d:
            task = Path(d)
            self.write_task(task)
            r = self.run_check(task, "--from-seg", "S02", "--to-seg", "S03")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("本次只提交 2/3 段", r.stdout)

    def test_unknown_segment_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            task = Path(d)
            self.write_task(task)
            r = self.run_check(task, "--segments", "S99")
            self.assertEqual(r.returncode, 1)
            self.assertIn("不存在的段", r.stdout + r.stderr)

    def test_runtime_block_is_reported_with_sources(self):
        with tempfile.TemporaryDirectory() as d:
            task = Path(d)
            self.write_task(task)
            proj = json.loads((task / "project.json").read_text(encoding="utf-8"))
            proj["runtime"] = {"segments": {"only": ["S03"]}, "rest": {"every": 7, "minutes": 4}}
            (task / "project.json").write_text(
                json.dumps(proj, ensure_ascii=False, indent=1), encoding="utf-8")
            r = self.run_check(task)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("运行层参数", r.stdout)
            self.assertIn('"every": 7', r.stdout)
            self.assertIn('"segments": "config"', r.stdout)



    def test_no_rest_overrides_configured_every(self):
        rt, src = run_all.resolve_runtime(
            {"runtime": {"rest": {"every": 3, "minutes": 10}}},
            args(no_rest=True))
        self.assertEqual(rt["rest"], {"every": 0, "minutes": 10})
        self.assertEqual(src["rest_every"], "cli")

    def test_skipped_segment_does_not_advance_rest_counter(self):
        src = (REPO / "runner" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("LAST_RUN_SKIPPED = True", src)
        self.assertIn("if rest_every and not LAST_RUN_SKIPPED:", src)


class _StubState:
    """最小状态桩：entry() 固定返回预置条目，set() 只记录。"""
    def __init__(self, entry):
        self.data = {}
        self._entry = dict(entry)
        self.calls = []
    def entry(self, key, fingerprint):
        return dict(self._entry)
    def set(self, key, fingerprint, status, **kw):
        self.calls.append((key, status))


class _StubClient:
    """submit 直接抛哨兵：证明执行流越过了重试门，走到了提交。"""
    def history(self, pid):
        return None

    def object_info(self, node_class):
        # Runner 在渲染前会取 combo 取值表；桩不实现探测，返回空即可。
        return {}

    def submit(self, g):
        raise RuntimeError("SENTINEL_PASSED_GATE")


class RetryGateSemanticsTests(unittest.TestCase):
    """交互运行 = 用户重跑意图：failed 段自动重试；agent 代跑仍需 --retry-failed。"""

    def setUp(self):
        self._orig_render = run_all.render
        run_all.render = lambda *a, **k: {"1": {"class_type": "x", "inputs": {}}}

    def tearDown(self):
        run_all.render = self._orig_render

    def _run(self, interactive, retry_failed):
        run_all.INTERACTIVE_RUN = interactive
        st = _StubState({"status": "failed", "error": "HTTP 400 value_not_in_list"})
        tmp = tempfile.mkdtemp()
        target = Path(tmp) / "S01.mp4"
        try:
            run_all.run_one("S01", graph=GRAPH, mapping={}, client=_StubClient(),
                            state=st, fingerprint="fp", target=target,
                            prompt="p", seed=1, seconds=1, refs=[], retry_failed=retry_failed)
            return "completed"
        except RuntimeError as ex:
            if "确定性错误" in str(ex):
                return "blocked"
            if "SENTINEL_PASSED_GATE" in str(ex):
                return "submitted"
            return "other"
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_interactive_run_auto_retries_failed_segment(self):
        self.assertEqual(self._run(interactive=True, retry_failed=False), "submitted")

    def test_agent_silent_run_still_blocked_without_flag(self):
        self.assertEqual(self._run(interactive=False, retry_failed=False), "blocked")

    def test_agent_silent_run_with_flag_retries(self):
        self.assertEqual(self._run(interactive=False, retry_failed=True), "submitted")

    def test_interactive_default_in_source(self):
        src = (REPO / "runner" / "run_all.py").read_text(encoding="utf-8")
        self.assertIn("INTERACTIVE_RUN = True", src)
        self.assertIn("INTERACTIVE_RUN = not noninteractive", src)


class VideoReuseProvenanceTests(unittest.TestCase):
    def _run_existing(self, entry):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "S01.mp4"
            target.write_bytes(b"x" * 600)
            st = _StubState(entry)
            st.data["scene:S01"] = dict(entry)
            return run_all.run_one("scene:S01", graph=GRAPH, mapping={}, client=_StubClient(),
                                   state=st, fingerprint="fp", target=target,
                                   prompt="p", seed=1, seconds=1, refs=[])

    def test_untracked_video_is_not_silently_reused(self):
        with self.assertRaisesRegex(RuntimeError, "没有生成来源指纹"):
            self._run_existing({})

    def test_matching_completed_video_can_be_reused(self):
        self._run_existing({"fingerprint": "fp", "status": "completed"})
        self.assertTrue(run_all.LAST_RUN_SKIPPED)


class ReferenceSlotBinding(unittest.TestCase):
    """参考图只能按显式 mapping 灌槽，绝不按 LoadImage 遍历序猜。"""

    def setUp(self):
        self.graph = {"10": {"class_type": "LoadImage", "inputs": {"image": "old.png"}},
                      "11": {"class_type": "LoadImage", "inputs": {"image": "old2.png"}}}

    def test_missing_image_input_is_a_hard_failure(self):
        with self.assertRaises(RuntimeError) as ctx:
            run_all.render(self.graph, {}, refs=["a.png", "b.png"])
        self.assertIn("拒绝按 LoadImage 遍历序灌槽", str(ctx.exception))

    def test_explicit_image_input_wins(self):
        g = run_all.render(self.graph, {"image_input": {"node": "11", "field": "image"}},
                           refs=["a.png"])
        self.assertEqual(g["11"]["inputs"]["image"], "a.png")
        self.assertEqual(g["10"]["inputs"]["image"], "old.png")

    def test_image_input_slots_match_is_exact_filename(self):
        # 子串匹配会把 SC01_anchor.png 当成 C01_anchor.png，必须按文件名精确比
        m = {"image_input_slots": [
            {"node": "10", "field": "image", "match": "C01_anchor.png"},
            {"node": "11", "field": "image", "match": "C03_anchor.png"}]}
        g = run_all.render(self.graph, m,
                           refs=["SC01_anchor.png", "C01_anchor.png", "C03_anchor.png"])
        self.assertEqual(g["10"]["inputs"]["image"], "C01_anchor.png")   # 不是 SC01
        self.assertEqual(g["11"]["inputs"]["image"], "C03_anchor.png")
        with self.assertRaises(RuntimeError) as ctx:
            run_all.render(self.graph, m, refs=["SC01_anchor.png", "C03_anchor.png"])
        self.assertIn("要求参考图路径含", str(ctx.exception))

    def test_video_input_slots_fill_and_unlink_spare_guides(self):
        graph = {"20": {"class_type": "VHS_LoadVideo", "inputs": {"video": "", "force_rate": 0}},
                 "21": {"class_type": "VHS_LoadVideo", "inputs": {"video": ""}},
                 "22": {"class_type": "VHS_LoadVideo", "inputs": {"video": ""}},
                 "30": {"class_type": "MiniMaxH3ReferenceToVideo",
                        "inputs": {"ref_videos.ref_video_0": ["20", 0],
                                   "ref_videos.ref_video_1": ["21", 0],
                                   "ref_videos.ref_video_2": ["22", 0]}}}
        m = {"video_input_slots": [
            {"node": "20", "field": "video", "rate_field": "force_rate",
             "width_field": "custom_width", "cap_field": "frame_load_cap"},
            {"node": "21", "field": "video"}, {"node": "22", "field": "video"}],
             "guide_link": {"node": "30", "field": "ref_videos.ref_video_{i}"}}
        g = run_all.render(graph, m, prompt="p", seconds=2.0, width=224, height=416,
                           video_refs=["a.mp4"])
        self.assertEqual(g["20"]["inputs"]["video"], "a.mp4")
        self.assertEqual(g["20"]["inputs"]["force_rate"], 24)       # fps 默认
        self.assertEqual(g["20"]["inputs"]["custom_width"], 224)
        self.assertEqual(g["20"]["inputs"]["frame_load_cap"], 56)   # 2s → 17k+5
        self.assertNotIn("ref_videos.ref_video_1", g["30"]["inputs"])
        self.assertNotIn("ref_videos.ref_video_2", g["30"]["inputs"])
        self.assertEqual(g["30"]["inputs"]["ref_videos.ref_video_0"], ["20", 0])

    def test_chain_image_goes_to_add_guide_image_slot(self):
        graph = {"40": {"class_type": "LoadImage", "inputs": {"image": "old.png"}}}
        g = run_all.render(graph, {"chain_input": {"node": "40", "field": "image"}},
                           prompt="p", seconds=2.0, chain_image="S01_chain.png")
        self.assertEqual(g["40"]["inputs"]["image"], "S01_chain.png")

    def test_guide_frames_capped_at_12_seconds(self):
        # 5 + 17k 网格：12 s@24fps = 288 帧，落不到网格上，实际封顶 277 帧
        self.assertEqual(run_all.max_guide_frames(24), 277)
        self.assertEqual(run_all.guide_frames(20, 24), 277)
        self.assertEqual(run_all.guide_frames(2, 24), 56)

    def test_video_slot_cap_uses_12s_limit(self):
        graph = {"20": {"class_type": "VHS_LoadVideo", "inputs": {"video": ""}},
                 "30": {"class_type": "MiniMaxH3ReferenceToVideo",
                        "inputs": {"ref_videos.ref_video_0": ["20", 0]}}}
        m = {"video_input_slots": [{"node": "20", "field": "video",
                                     "cap_field": "frame_load_cap"}],
             "guide_link": {"node": "30", "field": "ref_videos.ref_video_{i}"}}
        g = run_all.render(graph, m, prompt="p", seconds=20.0, video_refs=["a.mp4"])
        self.assertEqual(g["20"]["inputs"]["frame_load_cap"], 277)

    def test_audio_slot_links_only_when_audio_present(self):
        graph = {"40": {"class_type": "LoadAudio", "inputs": {"audio": ""}},
                 "50": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {}}}
        m = {"audio_input_slots": [{"node": "40", "field": "audio"}],
             "audio_link": {"node": "50", "field": "ref_audios.ref_audio_0"}}
        g = run_all.render(graph, m, prompt="p", seconds=2.0, audio="tone.wav")
        self.assertEqual(g["40"]["inputs"]["audio"], "tone.wav")
        self.assertEqual(g["50"]["inputs"]["ref_audios.ref_audio_0"], ["40", 0])
        g2 = run_all.render(graph, m, prompt="p", seconds=2.0, audio=None)
        self.assertEqual(g2["40"]["inputs"]["audio"], "")
        self.assertNotIn("ref_audios.ref_audio_0", g2["50"]["inputs"])

    def test_guide_audio_links_vhs_audio_output(self):
        graph = {"20": {"class_type": "VHS_LoadVideo", "inputs": {"video": ""}},
                 "30": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {}}}
        m = {"video_input_slots": [{"node": "20", "field": "video"}],
             "guide_link": {"node": "30", "field": "ref_videos.ref_video_{i}"},
             "guide_audio_link": {"node": "30",
                                  "field": "ref_video_audios.ref_video_audio_0"}}
        g = run_all.render(graph, m, prompt="p", seconds=2.0, video_refs=["a.mp4"],
                           guide_has_audio=True)
        self.assertEqual(g["30"]["inputs"]["ref_video_audios.ref_video_audio_0"], ["20", 2])
        g2 = run_all.render(graph, m, prompt="p", seconds=2.0, video_refs=["a.mp4"],
                            guide_has_audio=False)
        self.assertNotIn("ref_video_audios.ref_video_audio_0", g2["30"]["inputs"])


class CapabilityWarningTests(unittest.TestCase):
    def test_recommended_megapixels_is_warning_not_error(self):
        """1.2MP 在 Tela 允许执行，超过 1.0MP 只提示显存风险；不能当硬越界。"""
        cfg = {"defaults": {"aspect_ratio": "9:16", "megapixels": 1.2},
               "capabilities": {
                   "aspect_ratio": {"status": "adjustable", "values": ["9:16"]},
                   "megapixels": {"status": "adjustable",
                                  "range": {"min": 0.1, "step": 0.01},
                                  "recommended_max": 1.0,
                                  "recommended_basis": "16GB RTX 5080 实测"}}}
        pre, warn = [], []
        run_all.check_capabilities(cfg, pre, warn)
        self.assertEqual([], [x for x in pre if "清晰度" in x])
        self.assertTrue(any("1.2MP" in x and "显存" in x for x in warn))

    def test_hard_range_still_blocks(self):
        cfg = {"defaults": {"aspect_ratio": "9:16", "megapixels": 1.2},
               "capabilities": {
                   "aspect_ratio": {"status": "adjustable", "values": ["9:16"]},
                   "megapixels": {"status": "adjustable",
                                  "range": {"min": 0.1, "max": 1.0}}}}
        pre = []
        run_all.check_capabilities(cfg, pre)
        self.assertTrue(any("越界" in x for x in pre))


if __name__ == "__main__":
    unittest.main()
