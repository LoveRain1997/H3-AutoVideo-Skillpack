"""智能清晰度与分段分辨率管理（v1.0 规范）离线回归测试。

纯 Python、模拟硬件与模拟 OOM，不启动 GPU / 模型。
覆盖规范 §16.1–16.5 的策略、参数覆盖、能力、恢复与架构回归。
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import resolution_policy as rp  # noqa: E402
from runner import run_all as runner  # noqa: E402

GPU16 = {"gpu": {"name": "mock 16G", "total_mb": 16303, "free_mb": 15000}}
GPU8 = {"gpu": {"name": "mock 8G", "total_mb": 8192, "free_mb": 7000}}


def caps_tela():
    return {"megapixels": {"status": "adjustable", "range": {"min": 0.1, "step": 0.01},
                           "recommended_max": 1.5}}


def project(engine="tela", mp="auto", seconds=5, **job_extra):
    job = {"id": "S01", "seconds": seconds, **job_extra}
    return {"engine": engine, "output": {"aspect_ratio": "9:16", "megapixels": mp, "align": 32},
            "defaults": {"fps": 24, "align": 32}, "capabilities": caps_tela(), "scenes": [job]}, job


def resolve(engine="tela", mp="auto", seconds=5, runtime=None, hardware=GPU16,
            caps=None, job_extra=None, output_extra=None):
    proj, job = project(engine, mp, seconds, **(job_extra or {}))
    if output_extra:
        proj["output"].update(output_extra)
    if caps is not None:
        proj["capabilities"] = caps
    return rp.resolve_generation_resolution(
        engine=engine, job=job, project=proj, runtime_options=runtime or {},
        hardware=hardware, workflow_capabilities=proj["capabilities"])


class BaseStrategy(unittest.TestCase):
    """T01–T12：Tela / ComfyUI 独立时长策略（16GB 档初始推荐值）。"""

    def test_tela_table(self):
        rows = [(2, 1.5), (5, 1.5), (10, 1.5), (10.1, 1.2), (15, 1.2), (15.1, 1.0), (40, 1.0)]
        for sec, want in rows:
            r = resolve("tela", seconds=sec)
            self.assertAlmostEqual(r.megapixels, want, msg=f"tela {sec}s")
            self.assertEqual(r.source, "auto")
            self.assertTrue(r.allow_fallback)

    def test_cf_table(self):
        rows = [(2, 1.5), (3, 1.5), (3.1, 1.2), (5, 1.2), (5.1, 1.0), (10, 1.0)]
        for sec, want in rows:
            r = resolve("comfyui", seconds=sec)
            self.assertAlmostEqual(r.megapixels, want, msg=f"cf {sec}s")

    def test_tables_are_independent(self):
        tela = rp.adaptive_policy("tela")["vram_16gb"]
        cf = rp.adaptive_policy("comfyui")["vram_16gb"]
        self.assertNotEqual(tela, cf)
        self.assertEqual(tela[0]["max_seconds"], 10)
        self.assertEqual(cf[0]["max_seconds"], 3)

    def test_unknown_hardware_conservative(self):
        self.assertAlmostEqual(resolve("tela", seconds=2, hardware=None).megapixels, 1.0)
        self.assertAlmostEqual(resolve("tela", seconds=2, hardware=GPU8).megapixels, 1.0)

    def test_unknown_engine_conservative(self):
        r = resolve("unknown-engine", seconds=2)
        self.assertAlmostEqual(r.megapixels, 1.0)

    def test_size_derivation_and_aspects(self):
        self.assertEqual(rp.derive_size(1.0, "9:16", 32), (736, 1344))
        self.assertEqual(rp.derive_size(1.0, "16:9", 32), (1344, 736))
        w, h = rp.derive_size(1.0, "4:3", 32)
        self.assertEqual((w % 32, h % 32), (0, 0))
        self.assertGreater(w, h)
        self.assertEqual(rp.derive_size(1.5, "4:3", 64), tuple(
            max(64, int(round(v / 64) * 64)) for v in rp.derive_size(1.5, "4:3", 64)))

    def test_tier_table_matches_policy_files(self):
        self.assertEqual(rp.hardware_tier(GPU16), "vram_16gb")
        self.assertIsNone(rp.hardware_tier(GPU8))
        self.assertIn("vram_16gb", rp.adaptive_policy("tela"))
        self.assertIn("vram_16gb", rp.adaptive_policy("comfyui"))


class Precedence(unittest.TestCase):
    """P01–P12：统一参数优先级。"""

    def test_p01_default_auto(self):
        r = resolve()
        self.assertEqual(r.source, "auto")

    def test_p02_p03_global_fixed(self):
        self.assertEqual(resolve(runtime={"megapixels": 1.0}).megapixels, 1.0)
        self.assertEqual(resolve(runtime={"megapixels": 1.5}).megapixels, 1.5)
        self.assertFalse(resolve(runtime={"megapixels": 1.0}).allow_fallback)

    def test_p04_auto_with_single_segment_override(self):
        r = resolve(runtime={"segment_megapixels": {"S01": 0.8}})
        self.assertEqual(r.megapixels, 0.8)
        self.assertEqual(r.source, "runtime_job_override")
        self.assertFalse(r.allow_fallback)

    def test_p05_global_plus_segment(self):
        r = resolve(runtime={"megapixels": 1.0, "segment_megapixels": {"S01": 1.5}})
        self.assertEqual(r.megapixels, 1.5)
        self.assertEqual(r.source, "runtime_job_override")
        r2 = resolve(runtime={"megapixels": 1.0, "segment_megapixels": {"S02": 1.5}})
        self.assertEqual(r2.megapixels, 1.0)

    def test_p06_runtime_global_beats_persisted_segment(self):
        r = resolve(runtime={"megapixels": 1.0}, job_extra={"megapixels": 1.5})
        self.assertEqual(r.megapixels, 1.0)
        self.assertEqual(r.source, "runtime_global_override")
        r2 = resolve(job_extra={"megapixels": 1.5})
        self.assertEqual(r2.megapixels, 1.5)
        self.assertEqual(r2.source, "project_job_override")
        self.assertFalse(r2.allow_fallback)

    def test_p07_p08_test_mode_overrides_everything(self):
        for runtime in ({"test_mode": True, "megapixels": 1.5},
                        {"test_mode": True, "segment_megapixels": {"S01": 1.5}},
                        {"test_mode": True, "megapixels": 1.5, "segment_megapixels": {"S01": 1.5}}):
            r = resolve(runtime=runtime)
            self.assertEqual(r.megapixels, 0.4)
            self.assertEqual(r.source, "test")
            self.assertFalse(r.allow_fallback)

    def test_p09_cleared_override_inherits(self):
        r = resolve(runtime={"megapixels": 1.5})
        self.assertEqual(r.megapixels, 1.5)
        r2 = resolve(runtime={"megapixels": 1.5, "segment_megapixels": {}})
        self.assertEqual(r2.megapixels, 1.5)

    def test_p10_legacy_project_numeric_mp_kept(self):
        r = resolve(mp=1.0, seconds=2)
        self.assertEqual(r.megapixels, 1.0)
        self.assertEqual(r.source, "project_global")
        self.assertFalse(r.allow_fallback)
        # runtime auto 可显式切回智能清晰度
        r2 = resolve(mp=1.0, seconds=2, runtime={"megapixels": "auto"})
        self.assertEqual(r2.source, "auto")
        self.assertAlmostEqual(r2.megapixels, 1.5)

    def test_p11_p12_invalid_segment_or_mp(self):
        with self.assertRaises(rp.ResolutionError):
            rp.parse_segment_mp_specs(["S03"])
        with self.assertRaises(rp.ResolutionError):
            rp.parse_segment_mp_specs(["S03=abc"])
        with self.assertRaises(rp.ResolutionError):
            rp.parse_segment_mp_specs(["S03=0"])
        with self.assertRaises(rp.ResolutionError):
            rp.parse_segment_mp_specs(["S03=-1"])
        with self.assertRaises(rp.ResolutionError):
            rp.parse_segment_mp_specs(["=1.5"])
        self.assertEqual(rp.parse_segment_mp_specs(["S03=1.5,S08=0.8"]),
                         {"S03": 1.5, "S08": 0.8})


class WorkflowCapability(unittest.TestCase):
    """W01–W10：工作流能力、固定尺寸、值越界、依赖链与混合分辨率。"""

    def test_w01_cf_adjustable_injected(self):
        r = resolve("comfyui", runtime={"megapixels": 1.2})
        self.assertEqual(r.megapixels, 1.2)

    def test_w02_fixed_workflow_not_faked(self):
        caps = {"megapixels": {"status": "fixed", "values": [1.0]}}
        # 用户固定值超出固定工作流能力 → 明确报错，不伪造可调能力
        with self.assertRaises(rp.ResolutionError):
            resolve("comfyui", mp="auto", caps=caps, runtime={"megapixels": 1.2})
        r_auto = resolve("comfyui", mp="auto", caps=caps)
        self.assertEqual(r_auto.source, "workflow_fixed")
        self.assertEqual(r_auto.megapixels, 1.0)
        self.assertFalse(r_auto.allow_fallback)

    def test_w03_fixed_workflow_test_mode_incompatible(self):
        caps = {"megapixels": {"status": "fixed", "values": [1.0]}}
        with self.assertRaises(rp.ResolutionError):
            resolve("comfyui", mp="auto", caps=caps, runtime={"test_mode": True})

    def test_w04_tela_align_matches_native_32(self):
        r = resolve("tela", runtime={"megapixels": 1.5})
        self.assertEqual(r.width % 32, 0)
        self.assertEqual(r.height % 32, 0)
        self.assertEqual((r.width, r.height), rp.derive_size(1.5, "9:16", 32))

    def test_w05_aspects(self):
        for ar in ("4:3", "9:16", "16:9"):
            proj, job = project(mp=1.0)
            proj["output"]["aspect_ratio"] = ar
            r = rp.resolve_generation_resolution(engine="tela", job=job, project=proj,
                                                 workflow_capabilities=proj["capabilities"])
            self.assertIsNotNone(r.width)
            self.assertEqual(r.width % 32, 0)

    def test_w06_out_of_range_errors(self):
        caps = {"megapixels": {"status": "adjustable", "range": {"min": 0.5, "max": 2.0}}}
        with self.assertRaises(rp.ResolutionError):
            resolve(caps=caps, runtime={"megapixels": 3.0})
        with self.assertRaises(rp.ResolutionError):
            resolve(caps=caps, runtime={"megapixels": 0.2})
        caps_v = {"megapixels": {"status": "adjustable", "values": [0.4, 1.0]}}
        with self.assertRaises(rp.ResolutionError):
            resolve(caps=caps_v, runtime={"megapixels": 0.9})

    def test_w07_above_recommended_allowed(self):
        caps = {"megapixels": {"status": "adjustable", "range": {"min": 0.1},
                               "recommended_max": 1.5}}
        r = resolve(caps=caps, runtime={"megapixels": 2.0})
        self.assertEqual(r.megapixels, 2.0)
        self.assertFalse(r.allow_fallback)

    def test_w08_mixed_job_resolutions(self):
        proj = {"engine": "tela", "output": {"aspect_ratio": "9:16", "megapixels": "auto"},
                "defaults": {"align": 32}, "capabilities": caps_tela(),
                "scenes": [{"id": "S01", "seconds": 2}, {"id": "S02", "seconds": 12},
                           {"id": "S03", "seconds": 20}]}
        out = runner.resolve_scene_resolutions(
            "tela", proj, proj["scenes"],
            {"test_mode": False, "megapixels": None, "segment_megapixels": {"S03": 1.2}},
            GPU16)
        self.assertEqual([out[k].megapixels for k in ("S01", "S02", "S03")], [1.5, 1.2, 1.2])
        self.assertEqual(out["S03"].source, "runtime_job_override")

    def test_w09_windows_consistent_resolution(self):
        # 连续窗口属于同一 Job：解析结果只有一个 MP；window_plan 不改清晰度
        proj = {"engine": "tela", "output": {"aspect_ratio": "9:16", "megapixels": "auto"},
                "defaults": {"align": 32}, "capabilities": caps_tela(),
                "scenes": [{"id": "S01", "seconds": 20, "render_strategy": "windowed_long_video",
                            "window_plan": {"frames": 121, "windows": 4, "overlap": 4}}]}
        out = runner.resolve_scene_resolutions("tela", proj, proj["scenes"], {}, GPU16)
        r = out["S01"]
        self.assertAlmostEqual(r.megapixels, 1.0)
        # 同一 Job 派生出的每段默认值内部一致（所有窗口共用）
        d = runner.scene_output_defaults({"aspect_ratio": "9:16", "align": 32, "megapixels": "auto"}, r)
        self.assertEqual((d["width"], d["height"]), (r.width, r.height))

    def test_w10_extend_chain_compatible(self):
        proj = {"engine": "tela", "output": {"aspect_ratio": "9:16", "megapixels": "auto"},
                "defaults": {"align": 32}, "capabilities": caps_tela(),
                "scenes": [{"id": "S01", "seconds": 8},      # auto 1.5
                           {"id": "S02", "seconds": 12, "extend_from": "S01"}]}  # auto 1.2
        out = runner.resolve_scene_resolutions("tela", proj, proj["scenes"], {}, GPU16)
        self.assertAlmostEqual(out["S01"].megapixels, out["S02"].megapixels)
        self.assertAlmostEqual(out["S01"].megapixels, 1.5)
        # 固定值冲突必须明确报错
        proj2 = copy.deepcopy(proj)
        proj2["scenes"][0]["megapixels"] = 1.5
        proj2["scenes"][1]["megapixels"] = 1.0
        with self.assertRaises(RuntimeError):
            runner.resolve_scene_resolutions("tela", proj2, proj2["scenes"], {}, GPU16)


class Recovery(unittest.TestCase):
    """R01–R10：OOM 降档规则（纯逻辑层，不启动 GPU）。"""

    def test_r01_r02_auto_fallback_ladder(self):
        self.assertEqual(rp.next_fallback(1.5), 1.2)
        self.assertEqual(rp.next_fallback(1.2), 1.0)
        self.assertEqual(rp.next_fallback(1.0), 0.8)
        self.assertEqual(rp.next_fallback(0.8), 0.6)
        self.assertIsNone(rp.next_fallback(0.6))
        self.assertEqual(rp.MAX_FALLBACK_RETRIES, 2)

    def test_r03_r04_fixed_never_falls_back(self):
        for runtime in ({"megapixels": 1.5}, {"segment_megapixels": {"S01": 1.5}},
                        {"test_mode": True}):
            r = resolve(runtime=runtime)
            self.assertFalse(r.allow_fallback, runtime)
        # 固定 workfow 尺寸也不降档
        caps = {"megapixels": {"status": "fixed", "values": [1.0]}}
        self.assertFalse(resolve(caps=caps).allow_fallback)

    def test_r05_r06_non_resource_errors_never_trigger(self):
        for msg in ("model missing: h3.safetensors not found",
                    "workflow node 42 missing", "connection refused",
                    "参数错误: aspect_ratio invalid", "HTTP 500 internal error"):
            self.assertFalse(rp.is_resource_error(msg), msg)
        for msg in ("CUDA out of memory", "torch.OutOfMemoryError",
                    "tela render 退出码 1：显存不足", "GPU memory allocation failed",
                    "std::bad_alloc", "系统内存不足"):
            self.assertTrue(rp.is_resource_error(msg), msg)

    def test_r07_retry_limit(self):
        levels = [1.5]
        cur = 1.5
        for _ in range(rp.MAX_FALLBACK_RETRIES):
            cur = rp.next_fallback(cur)
            levels.append(cur)
        self.assertEqual(levels, [1.5, 1.2, 1.0])

    def test_r08_retry_only_changes_resolution(self):
        base = {"aspect_ratio": "9:16", "megapixels": "auto", "fps": 24, "align": 32,
                "seed": 336}
        auto = resolve(seconds=5)
        fixed = resolve(runtime={"megapixels": 1.2})
        d1 = runner.scene_output_defaults(base, auto)
        d2 = runner.scene_output_defaults(base, fixed)
        changed = {k for k in set(d1) | set(d2) if d1.get(k) != d2.get(k)}
        self.assertEqual(changed, {"megapixels", "width", "height"})
        for key in ("fps", "seed", "aspect_ratio"):
            self.assertEqual(d1[key], d2[key])

    def test_r09_r10_resolution_in_signature(self):
        src = (ROOT / "runner/run_all.py").read_text(encoding="utf-8")
        self.assertIn('"megapixels"', src)
        # 指纹函数必须包含 width/height/megapixels（清晰度变化 → 指纹变化 → 不复用旧产物）
        i = src.index("def res_signature")
        block = src[i:i + 900]
        for key in ("megapixels", "width", "height"):
            self.assertIn(key, block)


class Architecture(unittest.TestCase):
    """A01–A10：单一解析入口与不侵入导演层。"""

    def test_a01_cli_and_preview_share_plan(self):
        import describe_generation as dg
        from unittest.mock import patch
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / "task").mkdir()
        proj = {"engine": "tela", "mode": "dance", "defaults": {"fps": 24, "align": 32},
                "output": {"aspect_ratio": "9:16", "megapixels": "auto"},
                "capabilities": caps_tela(), "scenes": [{"id": "S01", "seconds": 2}]}
        (root / "project.json").write_text(json.dumps(proj), encoding="utf-8")
        (root / "execution-policy.json").write_text("{}", encoding="utf-8")
        args = ["--megapixels", "1.0", "--segment-mp", "S01=1.5"]
        parsed = runner.runner_parser().parse_args(args)
        self.assertEqual(parsed.megapixels, "1.0")
        self.assertEqual(parsed.segment_mp, ["S01=1.5"])
        with patch("tela_window_plan.probe", return_value=GPU16):
            _, _, plan = dg.resolve_launch(root, None, args)
        self.assertEqual(plan["resolution"]["segment_megapixels"], {"S01": 1.5})
        self.assertEqual(plan["jobs"][0]["megapixels"], 1.5)
        self.assertEqual(plan["jobs"][0]["resolution_source"], "runtime_job_override")
        self.assertEqual(plan["resolutions"]["S01"]["megapixels"], 1.5)
        # 与 Runner 走的是同一个解析器、同一个优先级
        r = resolve(runtime={"megapixels": 1.0, "segment_megapixels": {"S01": 1.5}})
        self.assertEqual(r.megapixels, 1.5)

    def test_a02_no_duplicate_policy_tables(self):
        for rel in ("runner/run_all.py", "templates/build.py", "tools/gen_build_config.py"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("adaptive_resolution", text, rel)
            self.assertNotIn("vram_16gb", text, rel)
        only = [p.name for p in (ROOT / "tools").glob("*.py")
                if "adaptive_resolution" in p.read_text(encoding="utf-8", errors="ignore")]
        self.assertEqual(only, ["resolution_policy.py"])

    def test_a03_prompt_compilation_has_no_mp_policy(self):
        # 提示词编译链（templates/build.py 与提示词模板）不携带清晰度策略说明
        build_text = (ROOT / "templates/build.py").read_text(encoding="utf-8")
        self.assertNotIn("自适应清晰度", build_text)
        self.assertNotIn("adaptive_resolution", build_text)
        for p in (ROOT / "templates").rglob("*"):
            if p.suffix.lower() in (".md", ".txt", ".rst"):
                self.assertNotIn("自适应清晰度", p.read_text(encoding="utf-8", errors="ignore"), p.name)
        self.assertFalse((ROOT / "tools/resolution_policy.py").read_text(
            encoding="utf-8").find("prompt_compiler") >= 0)

    def test_a04_director_schema_has_no_resolution_fields(self):
        p = ROOT / "schemas/drama-plan-v2.schema.json"
        if p.is_file():
            doc = json.loads(p.read_text(encoding="utf-8"))
            self.assertNotIn("megapixels", json.dumps(doc))

    def test_a05_a06_durations_and_strategy_untouched(self):
        proj, job = project(seconds=12, render_strategy="windowed_long_video")
        before = copy.deepcopy(job)
        r = rp.resolve_generation_resolution(engine="tela", job=job, project=proj,
                                             hardware=GPU16, workflow_capabilities=proj["capabilities"])
        self.assertEqual(job, before)
        self.assertAlmostEqual(r.megapixels, 1.2)
        self.assertEqual(job["seconds"], 12)
        self.assertEqual(job["render_strategy"], "windowed_long_video")

    def test_a07_a10_resolution_never_needs_ai(self):
        # 纯函数：无网络 / 无 AI / 无文件写入，四种模式均可解析
        self.assertEqual(resolve(runtime={"test_mode": True}).megapixels, 0.4)
        self.assertEqual(resolve(runtime={"megapixels": 1.0}).megapixels, 1.0)
        self.assertEqual(resolve(runtime={"segment_megapixels": {"S01": 0.8}}).megapixels, 0.8)
        self.assertEqual(resolve().source, "auto")

    def test_a11_build_output_accepts_auto_and_keeps_legacy(self):
        from templates import build
        auto = build.resolve_output({"aspect_ratio": "9:16", "megapixels": "auto"})
        self.assertEqual(auto["megapixels"], "auto")
        legacy = build.resolve_output({"aspect_ratio": "9:16", "megapixels": 1.0})
        self.assertEqual(legacy["megapixels"], 1.0)
        with self.assertRaises(build.BuildError):
            build.resolve_output({"aspect_ratio": "9:16", "megapixels": "1.0x"})
        with self.assertRaises(build.BuildError):
            build.resolve_output({"aspect_ratio": "9:16", "quality_profile": "standard",
                                  "megapixels": "auto"})

    def test_a12_gen_build_config_accepts_auto_default(self):
        import gen_build_config as gen
        caps = gen.output_contract({"engine": "comfyui", "mode": "dance",
                                    "output": {"aspect_ratio": "9:16", "megapixels": "auto"}})
        self.assertEqual(caps["megapixels"], "auto")
        self.assertIsNone(caps["width"])
        self.assertIsNone(caps["height"])
        defaults = json.loads((ROOT / "config/project-defaults.json").read_text(encoding="utf-8"))
        self.assertEqual(defaults["megapixels"], "auto")
        self.assertIn("adaptive_resolution", defaults["cf_video"])

    def test_a13_capability_recommendation_derives_from_provider_profile(self):
        """推荐上限与说明只能来自 Provider Profile，不允许在 capabilities 或文档硬编码副本。"""
        import gen_build_config as gen
        from templates import build
        tela_profile = json.loads((ROOT / "templates/tela/profiles.json").read_text(encoding="utf-8"))
        tela_rows = tela_profile["adaptive_resolution"]["vram_16gb"]
        expected_tela = max(float(r["mp"]) for r in tela_rows if isinstance(r.get("mp"), (int, float)))
        cf_rows = json.loads((ROOT / "config/project-defaults.json").read_text(encoding="utf-8"))["cf_video"]["adaptive_resolution"]["vram_16gb"]
        expected_cf = max(float(r["mp"]) for r in cf_rows if isinstance(r.get("mp"), (int, float)))
        self.assertEqual(rp.recommended_max("tela"), expected_tela)
        self.assertEqual(rp.recommended_max("comfyui"), expected_cf)
        self.assertEqual(build.tela_capabilities()["megapixels"]["recommended_max"], expected_tela)
        self.assertEqual(build.tela_capabilities()["megapixels"]["recommended_basis"], rp.recommended_note("tela"))
        caps = gen.tela_capabilities({"image_slots": 8, "inputs": {}, "video_slots": 1, "fps": 24,
                                      "seconds": 27.1, "frames": 651})
        self.assertEqual(caps["megapixels"]["recommended_max"], expected_tela)
        self.assertEqual(caps["megapixels"]["recommended_basis"], rp.recommended_note("tela"))
        # 运行时共享模型不在 AI 必读用户文档中重复维护推荐档位数值
        for doc in ("USAGE.md", "USER_INPUT_GUIDE.md", "TELA_SETUP_GUIDE.md",
                    "skills/python-script-generator/references/tela-engine.md"):
            text = (ROOT / doc).read_text(encoding="utf-8")
            for token in ("≤10s 1.5", "10–15s 1.2", "3 秒内 1.5", "3 到 5 秒 1.2",
                          "1.5→1.2→1.0→0.8→0.6"):
                self.assertNotIn(token, text, f"{doc} 不应重复维护策略档位: {token}")


class MixedResolutionConcat(unittest.TestCase):
    def test_concat_normalizes_mixed_sizes(self):
        src = (ROOT / "runner/run_all.py").read_text(encoding="utf-8")
        i = src.index("def make_concat")
        block = src[i:i + 6000]
        self.assertIn("delivery_size", block)
        self.assertIn("force_original_aspect_ratio=decrease", block)
        self.assertNotIn("分段分辨率不一致，不能合成", block)


if __name__ == "__main__":
    unittest.main()
