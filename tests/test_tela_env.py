# -*- coding: utf-8 -*-
"""tools/tela_env.py（Tela 环境探针）的行为。

探针的契约：只读——找到 tela、读 doctor 报告、按 templates/tela/profiles.json 核对权重，
列出缺什么和每项的官方下载命令；绝不下载、不安装、不改文件。退出码 0 就绪 / 1 有缺失 /
2 探针自身跑不起来。这里用假的 tela（doctor 报告由测试给定）。运行：
  python -I -X utf8 -B -m unittest discover -s tests -v
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.tela_support import CHECKPOINT, LORA, cli_calls, fake_cli_env, fake_tela_cli  # noqa: E402


def load_tela_env():
    spec = importlib.util.spec_from_file_location("tela_env", REPO / "tools" / "tela_env.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tela_env = load_tela_env()
PROFILES = json.loads((REPO / "templates" / "tela" / "profiles.json").read_text(encoding="utf-8"))

# 假 tela：doctor 报告来自环境变量 FAKE_DOCTOR 指向的 JSON 文件；每次调用的参数记进 FAKE_TELA_LOG
DOCTOR_TELA = r'''import json, os, sys
args = sys.argv[1:]
log = os.environ.get("FAKE_TELA_LOG")
if log:
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": args}) + "\n")
if args[:1] == ["--version"]:
    print("tela 0.4.26-mock"); sys.exit(0)
if args[:2] == ["doctor", "--json"]:
    print("tela 0.4.26-mock  cuda ok")
    sys.stderr.write("[tela] probing gpu ...\n")
    if os.environ.get("FAKE_DOCTOR_FAIL"):
        sys.stderr.write("tela: no CUDA runtime found\n"); sys.exit(1)
    print(json.dumps(json.load(open(os.environ["FAKE_DOCTOR"], encoding="utf-8"))))
    sys.exit(0)
sys.exit(64)
'''


class TelaEnvTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3tela_env_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.models = self.tmp / "models"
        self.exe = fake_tela_cli(self.tmp / "bin", source=DOCTOR_TELA)
        self.calls = self.tmp / "calls.jsonl"
        self.doctor_file = self.tmp / "doctor.json"

    def report(self, **over):
        rep = {"ok": True,
               "gpu": {"ok": True, "device": 0, "name": "Mock RTX 5090", "cc": 120,
                       "support": "supported", "vram_free_mb": 30000, "vram_total_mb": 32000},
               "media": {"ffmpeg": "/mock/ffmpeg", "ffprobe": "/mock/ffprobe"},
               "models": {"dir": str(self.models), "checkpoints": []}}
        for k, v in over.items():
            rep[k] = {**rep[k], **v} if isinstance(v, dict) and isinstance(rep.get(k), dict) else v
        self.doctor_file.write_text(json.dumps(rep), encoding="utf-8")
        return rep

    def run_check(self, *args, doctor_fail=False, env_extra=None):
        """跑 tela_env.main()，返回 (退出码, 输出, 解析出的 --json 结果或 None)。"""
        env = dict(os.environ)
        env.pop("TELA_BIN", None)
        env["FAKE_DOCTOR"] = str(self.doctor_file)
        env["FAKE_TELA_LOG"] = str(self.calls)
        if doctor_fail:
            env["FAKE_DOCTOR_FAIL"] = "1"
        env.update(env_extra or {})
        out = io.StringIO()
        argv = ["tela_env.py", "check", "--tela-bin", str(self.exe), *args]
        with unittest.mock.patch.dict(os.environ, env, clear=True), \
                unittest.mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
            code = tela_env.main()
        result = None
        if "--json" in args:
            text = out.getvalue()
            result = json.loads(text[text.index("{"):]) if "{" in text else None
        return code, out.getvalue(), result

    def install(self, *files):
        for rel in files:
            p = self.models / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"weights")

    def base_files(self):
        return [f"{x['dir']}/{x['file']}" for x in PROFILES["base_stack"]]

    # ------------------------------------------------------------ resolve-ref2va
    def run_resolve(self, *args, env_extra=None):
        env = dict(os.environ)
        env.pop("TELA_BIN", None)
        env["FAKE_DOCTOR"] = str(self.doctor_file)
        env["FAKE_TELA_LOG"] = str(self.calls)
        env.update(env_extra or {})
        out = io.StringIO()
        argv = ["tela_env.py", "resolve-ref2va", "--tela-bin", str(self.exe), "--json", *args]
        with unittest.mock.patch.dict(os.environ, env, clear=True), \
                unittest.mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
            code = tela_env.main()
        text = out.getvalue()
        return code, (json.loads(text[text.index("{"):]) if "{" in text else None)

    def test_resolve_picks_official_int8_with_int8_quant(self):
        self.report(models={"checkpoints": [
            {"name": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
             "format": "INT8", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["checkpoint"], "minimax_h3_ref2va_pruned_int8_convrot.safetensors")
        self.assertEqual(res["quant"], "dit=int8,vae-video-dec=int8")
        self.assertEqual(res["format"], "INT8")

    def test_resolve_refuses_auto_pick_on_untested_gpu(self):
        self.report(gpu={"support": "untested"})
        code, res = self.run_resolve()
        self.assertEqual(code, 1, res)
        self.assertFalse(res["ok"])
        self.assertIn("gpu", res["error"])

    def test_resolve_prefers_official_int8_over_int4(self):
        # 默认顺序：官方 INT8 在 INT4 之前（INT4 是模式专用，不进自动解析）
        self.report(models={"checkpoints": [
            {"name": "minimax-h3-ref2va-int4.safetensors", "format": "INT4", "bytes": 10},
            {"name": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
             "format": "INT8", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["checkpoint"], "minimax_h3_ref2va_pruned_int8_convrot.safetensors")
        self.assertEqual(res["quant"], "dit=int8,vae-video-dec=int8")
        self.assertEqual(res["format"], "INT8")

    def test_resolve_picks_w6a8_only_on_8gb_tier(self):
        # 8GB 档官方没有发布 Ref2VA 权重；登记过的 W6A8 兼容档仍可自动选用。
        # 其它档位（12GB+）只认官方 INT8/NVFP4，不允许本地 hybrid 冒充。
        self.report(gpu={"cc": 89, "name": "Mock RTX 4060", "vram_total_mb": 8 * 1024},
                    models={"checkpoints": [
                        {"name": "minimax_h3_hybrid_fl2va_ref2va_b25-49_w6a8.safetensors",
                         "format": "BF16", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["checkpoint"], "minimax_h3_hybrid_fl2va_ref2va_b25-49_w6a8.safetensors")
        self.assertEqual(res["format"], "W6A8")
        self.assertEqual(res["quant"], "dit=int8,vae-video-dec=int8")

    def test_resolve_refuses_hybrid_fallback_under_official_alignment(self):
        # official_defaults.ref2va 明确写了 allow_fallback=false：声明与实际必须一致。
        # 只装 hybrid 时不得悄悄当官方底模跑，必须让 ensure-ref2va 去下官方 INT8。
        self.report(gpu={"cc": 89, "name": "Mock RTX 4080", "vram_total_mb": 24576},
                    models={"checkpoints": [
                        {"name": "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors",
                         "format": "INT8", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 1, res)
        reasons = json.dumps(res["rejected_checkpoints"], ensure_ascii=False)
        self.assertIn("官方底模对齐", reasons)
        self.assertIn("ensure", reasons)

    def test_resolve_rejects_image_only_checkpoint_for_ref2va(self):
        self.report(models={"checkpoints": [
            {"name": "minimax_h3_image_pruned_bf16.safetensors",
             "format": "BF16", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 1, res)
        self.assertIn("video", json.dumps(res["rejected_checkpoints"], ensure_ascii=False))

    def test_resolve_rejects_unregistered_checkpoint(self):
        self.report(models={"checkpoints": [
            {"name": "mystery.safetensors", "format": "INT8", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 1, res)
        self.assertEqual(res["error"], "no compatible Ref2VA checkpoint")
        self.assertIn("未登记", json.dumps(res["rejected_checkpoints"], ensure_ascii=False))

    def test_resolve_prefers_tela_native_nvfp4_on_16gb_blackwell(self):
        # 2026-12-09: Tela 不支持 ComfyUI 打包的 b25-49 NVFP4；16GB 档默认改用 Tela 原生 ref2va-nvfp4
        self.report(gpu={"cc": 120, "name": "Mock RTX 5080", "vram_total_mb": 16303},
                    models={"checkpoints": [
                        {"name": "minimax-h3-ref2va-nvfp4.safetensors",
                         "format": "NVFP4", "bytes": 10},
                        {"name": "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors",
                         "format": "INT8", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["checkpoint"], "minimax-h3-ref2va-nvfp4.safetensors")
        self.assertEqual(res["format"], "NVFP4")
        self.assertEqual(res["quant"], "dit=nvfp4a8,vae-video-dec=int8")
        self.assertEqual(res["vram_tier"], "16gb")
        self.assertEqual(res["tela_text_quant"], "int8")

    def test_comfy_packaged_nvfp4_hybrid_is_not_auto_selected(self):
        # ComfyUI NVFP4 打包（CUTLASS 128x4 swizzled scale）Tela 加载不了；
        # 同时装了官方 NVFP4 时必须选官方，不能选 ComfyUI 打包 hybrid。
        self.report(gpu={"cc": 120, "name": "Mock RTX 5080", "vram_total_mb": 16303},
                    models={"checkpoints": [
                        {"name": "minimax-h3-ref2va-nvfp4.safetensors",
                         "format": "NVFP4", "bytes": 10},
                        {"name": "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors",
                         "format": "INT8", "bytes": 10},
                        {"name": "minimax_h3_hybrid_fl2va_ref2va_b25-49_nvfp4.safetensors",
                         "format": "NVFP4", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["checkpoint"], "minimax-h3-ref2va-nvfp4.safetensors")
        self.assertEqual(res["format"], "NVFP4")
        reasons = json.dumps(res["rejected_checkpoints"], ensure_ascii=False)
        self.assertIn("auto_select=false", reasons)

    def test_resolve_keeps_int8_on_40_series_with_nvfp4_hybrid_present(self):
        # 40 系没有 FP4 tensor core：即使装了 NVFP4 融合权重，也走官方 INT8
        self.report(gpu={"cc": 89, "name": "Mock RTX 4080", "vram_total_mb": 16303},
                    models={"checkpoints": [
                        {"name": "minimax_h3_hybrid_fl2va_ref2va_b25-49_nvfp4.safetensors",
                         "format": "NVFP4", "bytes": 10},
                        {"name": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
                         "format": "INT8", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["format"], "INT8", res)

    def test_resolve_auto_picks_tela_native_ref2va_nvfp4(self):
        # 2026-12-09: Tela 原生 ref2va-nvfp4 是 16GB 档默认；只装它时解析成功
        self.report(gpu={"cc": 120, "name": "Mock RTX 5080", "vram_total_mb": 16303},
                    models={"checkpoints": [
                        {"name": "minimax-h3-ref2va-nvfp4.safetensors",
                         "format": "NVFP4", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["checkpoint"], "minimax-h3-ref2va-nvfp4.safetensors")
        self.assertEqual(res["origin"], "profiles.nvfp4.ref2va")

    def test_resolve_keeps_official_int8_on_24gb_blackwell(self):
        # 24GB 档不提前 NVFP4：官方 NVFP4 只从显式 --profile 或 16GB 档进入
        self.report(gpu={"cc": 120, "name": "Mock RTX 5090", "vram_total_mb": 24576},
                    models={"checkpoints": [
                        {"name": "minimax-h3-ref2va-nvfp4.safetensors",
                         "format": "NVFP4", "bytes": 10},
                        {"name": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
                         "format": "INT8", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["format"], "INT8", res)
        self.assertEqual(res["checkpoint"], "minimax_h3_ref2va_pruned_int8_convrot.safetensors")

    def test_resolve_rejects_nvfp4_on_non_blackwell(self):
        self.report(gpu={"cc": 89, "name": "Mock RTX 4080", "vram_total_mb": 16303},
                    models={"checkpoints": [
                        {"name": "minimax-h3-ref2va-nvfp4.safetensors",
                         "format": "NVFP4", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 1, res)
        reasons = json.dumps(res["rejected_checkpoints"], ensure_ascii=False)
        self.assertIn("compute capability", reasons)

    def test_only_int4_specialised_weights_fails_instead_of_auto_pick(self):
        # 用户 2026-12-09：INT4 是模式专用权重，默认解析不得自动回落；只装 INT4 时必须失败并提示缺融合主干
        self.report(gpu={"cc": 89, "name": "Mock RTX 4080", "vram_total_mb": 16303},
                    models={"checkpoints": [
                        {"name": "minimax-h3-ref2va-int4.safetensors",
                         "format": "INT4", "bytes": 10},
                        {"name": "minimax-h3-fl2va-int4.safetensors",
                         "format": "INT4", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 1, res)
        self.assertEqual(res["error"], "no compatible Ref2VA checkpoint")
        self.assertEqual(res["rejected_checkpoints"][0]["name"], "minimax-h3-ref2va-int4.safetensors")
        reasons = json.dumps(res["rejected_checkpoints"], ensure_ascii=False)
        self.assertIn("自动选用范围", reasons)
        self.assertIn("融合主干", reasons)

    def test_amd_without_cuda_is_rejected_for_official_ref2va(self):
        # Tela 官方 fatbin 只覆盖 NVIDIA（sm_86/89/120/121）；AMD 没有可自动选用的官方档，
        # 不能拿本地 hybrid 冒充官方底模。
        self.report(gpu={"cc": None, "name": "Mock AMD Radeon", "vram_total_mb": 16303},
                    models={"checkpoints": [
                        {"name": "minimax-h3-ref2va-nvfp4.safetensors",
                         "format": "NVFP4", "bytes": 10},
                        {"name": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
                         "format": "INT8", "bytes": 10}]})
        code, res = self.run_resolve()
        self.assertEqual(code, 1, res)
        self.assertIn("compute capability", json.dumps(res["rejected_checkpoints"], ensure_ascii=False))

    def test_tela_native_nvfp4_is_16gb_default_comfy_pack_disabled(self):
        # 2026-12-09: 16GB 档自动选 Tela 原生 ref2va-nvfp4；ComfyUI b25-49 NVFP4 打包 auto_select=false
        prof = PROFILES["profiles"]["nvfp4"]
        self.assertIn("NVFP4", prof["label"])
        self.assertTrue(prof["checkpoints"]["ref2va"]["auto_select"])
        for key, ck in prof["checkpoints"].items():
            self.assertEqual(ck["format"], "NVFP4")
        self.assertTrue(PROFILES["runtime_compatibility"]["NVFP4"]["auto_select"])
        self.assertEqual(PROFILES["resolver"]["format_by_vram_tier"].get("16gb"), "NVFP4")
        self.assertIn("INT4", PROFILES["resolver"]["never_auto_select"])
        self.assertNotIn("minimax-h3-ref2va-nvfp4.safetensors",
                         PROFILES["resolver"]["never_auto_files"])
        self.assertTrue(all("fl2va" not in str(x).lower()
                        for x in PROFILES["resolver"]["never_auto_files"]))
        hybrid = PROFILES["profiles"]["nvfp4_hybrid"]["checkpoints"]
        self.assertEqual({ck["file"] for ck in hybrid.values()},
                         {"minimax_h3_hybrid_fl2va_ref2va_b25-49_nvfp4.safetensors"})
        self.assertFalse(any(ck["auto_select"] for ck in hybrid.values()))
        self.assertEqual(PROFILES["base_stack"][0]["file"],
                         "qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors")
        self.assertNotIn("NVFP4", [str(x).upper() for x in PROFILES["resolver"]["priority"]])

    def test_check_accepts_explicit_int4_profile(self):
        # INT4 不参与自动选模，但显式 --profile int4 仍然可用；没装文件时是 SETUP_REQUIRED
        self.report(gpu={"cc": 89, "name": "Mock RTX 4080"})
        code, out, res = self.run_check("--profile", "int4", "--json")
        self.assertEqual(code, 1, out)
        self.assertIn("int4", res["checked_against"])

    def test_check_accepts_explicit_nvfp4_profile(self):
        # 显式 --profile nvfp4 是允许的（备选可用），没装文件时是 SETUP_REQUIRED 而不是参数错误
        self.report(gpu={"cc": 120, "name": "Mock RTX 5080"})
        code, out, res = self.run_check("--profile", "nvfp4", "--json")
        self.assertEqual(code, 1, out)
        self.assertIn("nvfp4", res["checked_against"])

    def test_resolve_failure_has_stable_shape(self):
        self.report(models={"checkpoints": []})
        code, res = self.run_resolve()
        self.assertEqual(code, 1)
        for key in ("ok", "error", "installed_checkpoints", "rejected_checkpoints"):
            self.assertIn(key, res)
        self.assertFalse(res["ok"])

    # ------------------------------------------------------------ 目录必须按类型精确匹配
    def test_json_output_is_pure_ascii_for_windows_consoles(self):
        """cp936 控制台会把 UTF-8 中文解坏、连 JSON 闭合引号一起吞掉：--json 必须是纯 ASCII。"""
        self.report()
        code, out, res = self.run_check("--json")
        self.assertIn(code, (0, 1), out)          # 未装权重时允许 SETUP_REQUIRED
        self.assertTrue(out.isascii(), "控制台按任意单字节编码解码时也不该出乱码：" + out[:300])
        # \uXXXX 还原后仍是正确中文（有 CJK 字符、没有被替换成 ?）
        self.assertTrue(any("\u4e00" <= ch <= "\u9fff" for ch in res["state_guidance"]))
        self.assertNotIn("?", res["state_guidance"])

    def test_checkpoint_in_loras_is_reported_missing(self):
        self.report()
        self.install(*self.base_files(), LORA, f"loras/{CHECKPOINT}")
        code, out, res = self.run_check("--json")
        self.assertEqual(code, 1, out)
        self.assertTrue(any(m["file"] == CHECKPOINT and m["dir"] == "diffusion_models"
                            for m in res["missing"]), res)

    def test_lora_in_diffusion_models_is_reported_missing(self):
        self.report()
        self.install(*self.base_files(), CHECKPOINT, f"diffusion_models/{LORA}")
        code, out, res = self.run_check("--json")
        self.assertEqual(code, 1, out)
        self.assertTrue(any(m["file"] == LORA and m["dir"] == "loras"
                            for m in res["missing"]), res)

    def test_quant_mismatch_with_int8_weight_is_blocked(self):
        self.report()
        self.install(*self.base_files(),
                     "diffusion_models/minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors",
                     LORA)
        code, out, res = self.run_check("--json",
                                        "--checkpoint",
                                        "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors",
                                        "--quant", "dit=w4a8,vae-video-dec=int8")
        self.assertEqual(code, 1, out)
        self.assertTrue(any("不一致" in i for i in res["issues"]), res)

    # ------------------------------------------------------------ 权重核对

    def test_recommended_vram_budget_tracks_physical_vram(self):
        spec = importlib.util.spec_from_file_location("tela_env_vram", REPO / "tools" / "tela_env.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["tela_env_vram"] = mod
        spec.loader.exec_module(mod)
        guide = {"vram_guidance": {"8gb": {"budget": "6gb"}, "12gb": {"budget": "8gb"},
                                   "16gb": {"budget": "12gb"}, "24gb": {"budget": "16gb"},
                                   "32gb+": {"budget": "auto"}}}
        self.assertEqual(mod.recommend_vram(guide, 8151)["vram_budget"], "6gb")
        self.assertEqual(mod.recommend_vram(guide, 12282)["vram_budget"], "8gb")
        self.assertEqual(mod.recommend_vram(guide, 16275)["vram_budget"], "12gb")
        self.assertEqual(mod.recommend_vram(guide, 24564)["vram_budget"], "16gb")
        self.assertEqual(mod.recommend_vram(guide, 49152)["vram_budget"], "auto")
        self.assertEqual(mod.recommend_vram({}, 16275)["tier"], "16gb")   # 没登记也要给出档位

    def test_ready_when_every_file_is_present(self):
        self.report()
        self.install(*self.base_files(), "diffusion_models/" + CHECKPOINT, "loras/" + LORA)
        code, out, res = self.run_check("--json")
        self.assertEqual(code, 0, out)
        self.assertTrue(res["ok"])
        self.assertEqual(res["missing"], [])
        self.assertEqual(res["issues"], [])
        hint = res["policy_hint"]
        self.assertEqual(hint["tela_bin"], str(self.exe))
        self.assertEqual(hint["tela_models"], str(self.models))
        self.assertEqual(hint["tela_transport"], "cli")
        self.assertIn("tela_vram_budget", hint)   # 测试用 profiles 没登记推荐档，允许为空
        code, out, _ = self.run_check()                          # 文本模式
        self.assertEqual(code, 0, out)
        self.assertIn("Tela 环境就绪", out)
        self.assertIn("权重齐全", out)
        self.assertIn(f'tela_models="{self.models}"', out)

    def test_missing_files_each_carry_the_official_download_command(self):
        self.report()
        self.models.mkdir()
        code, out, res = self.run_check("--json")
        self.assertEqual(code, 1)
        self.assertFalse(res["ok"])
        missing = {m["file"]: m for m in res["missing"]}
        self.assertEqual(set(missing), {x["file"] for x in PROFILES["base_stack"]} | {CHECKPOINT, LORA})
        # 基础组件在仓库里的目录就是模型目录的子目录：直接落到位
        te = missing[PROFILES["base_stack"][0]["file"]]
        self.assertEqual(te["dir"], "text_encoders")
        self.assertEqual(te["command"], 'huggingface-cli download '
                         'OTMFLY/Qwen3-VL-32B-Ultra-Heretic-MiniMax-H3-ComfyUI-INT8-ConvRot '
                         'text_encoders/qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors '
                         f'--local-dir "{self.models}"')
        self.assertIn("直接落到位", te["where"])
        # 官方 INT8 在仓库里已经位于 diffusion_models/：直接落到位
        dit = missing[CHECKPOINT]
        self.assertEqual(dit["approx_gb"], 21.0)
        self.assertEqual(dit["command"], 'huggingface-cli download '
                         'Comfy-Org/MiniMax-H3 diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors '
                         f'--local-dir "{self.models}"')
        self.assertIn("直接落到位", dit["where"])
        self.assertIn("diffusion_models/", dit["where"])
        # LoRA 的仓库内路径官方文档没给：不编造，提示以仓库页面为准
        lora = missing[LORA]
        self.assertIn("Pika-Labs/Pika-H3-Flex", lora["command"])
        self.assertIn("<下载目录>", lora["command"])
        self.assertIn("以仓库页面为准", lora["where"])
        code, out, _ = self.run_check()                          # 文本模式把清单交给用户过目
        self.assertEqual(code, 1)
        self.assertIn("官方下载命令", out)
        self.assertIn("取得确认", out)
        self.assertIn("未通过", out)
        self.assertIn("未通过", out)

    def test_int8_is_default_and_int4_is_the_fallback(self):
        self.models.mkdir()
        self.report(gpu={"cc": 89, "name": "Mock RTX 4090"})
        code, _, res = self.run_check("--json")                  # 不指定方案：默认官方 INT8 Ref2VA
        self.assertEqual(code, 1)
        self.assertIn(CHECKPOINT, {m["file"] for m in res["missing"]})
        self.assertFalse(any("Blackwell" in i for i in res["issues"]))
        code, _, res = self.run_check("--json", "--profile", "int4")   # 通用备用方案
        self.assertEqual(code, 1)
        self.assertIn("minimax-h3-ref2va-int4.safetensors", {m["file"] for m in res["missing"]})
        self.report(gpu={"cc": 121, "name": "Mock RTX 5080", "support": "untested"})
        code, _, res = self.run_check("--json")
        self.assertIn(CHECKPOINT, {m["file"] for m in res["missing"]})
        self.assertTrue(any("未经测试" in n for n in res["notes"]), res["notes"])

    def test_templates_decide_what_is_checked(self):
        self.models.mkdir()
        self.report()
        _, _, res = self.run_check("--json", "--template", "tela-video-ref2va.json",
                                   "--template", "tela-image.json")
        files = {m["file"] for m in res["missing"]}
        self.assertIn(CHECKPOINT, files)   # ref2va 与 image 模板共用同一份官方 INT8
        self.assertIn(CHECKPOINT, files)                                           # 图片模板用的权重
        self.assertIn(LORA, files)
        code, out, res = self.run_check("--json", "--template", "no-such-template.json")
        self.assertEqual(code, 2, out)                           # 探针自身的错：不是「缺权重」
        self.assertIs(res["ok"], False)
        self.assertIn("没有模板", res["probe_error"])
        self.assertNotIn("missing", res)

    def test_project_mode_checks_the_templates_the_project_really_uses(self):
        self.models.mkdir()
        self.report()
        task = self.tmp / "task"
        task.mkdir()
        for name in ("tela-video-ref2va.json", "tela-image.json"):
            (task / name).write_bytes((REPO / "templates" / "tela" / name).read_bytes())
        (task / "project.json").write_text(json.dumps({
            "engine": "tela", "video_workflow": "tela-video-ref2va.json",
            "image_workflow": "tela-image.json", "assets": [{"id": "c1"}],
            "scenes": [{"id": "S01"}, {"id": "S02", "video_workflow": "tela-video-ref2va.json"}]}),
            encoding="utf-8")
        code, _, res = self.run_check("--json", "--project", str(task / "project.json"))
        self.assertEqual(code, 1)
        self.assertEqual(res["checked_against"], "project.json 实际用到的模板：tela-video-ref2va.json、tela-image.json")
        self.assertNotIn("minimax-h3-fl2va-nvfp4.safetensors", {m["file"] for m in res["missing"]})
        (task / "project.json").write_text(json.dumps({
            "video_workflow": "tela-video-ref2va.json",
            "scenes": [{"id": "S02", "video_workflow": "comfy_graph.json"}]}), encoding="utf-8")
        (task / "comfy_graph.json").write_text('{"1": {"class_type": "LoadImage", "inputs": {}}}', encoding="utf-8")
        code, out, res = self.run_check("--json", "--project", str(task / "project.json"))
        self.assertEqual(code, 2, out)
        self.assertIn("不是 Tela 模板", res["probe_error"])   # --json 是 ASCII 转义，判断请用解析后的字典

    def test_project_probe_uses_job_checkpoint_and_adapter(self):
        self.models.mkdir()
        self.report()
        task = self.tmp / "task"
        task.mkdir()
        name = "tela-video-ref2va.json"
        (task / name).write_bytes((REPO / "templates" / "tela" / name).read_bytes())
        job = {"id": "S02", "parameters": {
            "model.checkpoint": {"value": "job-only.safetensors", "mapping": {"node": "1", "field": "checkpoint"}},
            "model.dwd_adapter": {"value": "job-adapter.safetensors", "mapping": {"node": "1", "field": "dwd_adapter"}}}}
        project = {"engine": "tela", "video_workflow": name, "scenes": [{"id": "S01"}, job]}
        (task / "project.json").write_text(json.dumps(project), encoding="utf-8")
        code, out, res = self.run_check("--json", "--project", str(task / "project.json"))
        self.assertEqual(code, 1, out)
        files = {m["file"] for m in res["missing"]}
        self.assertIn("job-only.safetensors", files)
        self.assertIn("job-adapter.safetensors", files)

    def test_gpu_media_and_models_dir_problems_are_issues(self):
        self.models.mkdir()
        self.report(gpu={"ok": False, "name": ""}, media={"ffprobe": ""}, models={"dir": ""})
        # 本机可能装了 ffmpeg 只是没进 PATH；这条测的是“真没有”时的文案，所以要挡掉外部查找
        with unittest.mock.patch.object(tela_env, "find_tool_outside_path", return_value=None):
            code, _, res = self.run_check("--json")
        self.assertEqual(code, 1)
        joined = "\n".join(res["issues"])
        self.assertIn("CUDA 不可用", joined)
        self.assertIn("PATH 里找不到 ffprobe", joined)
        self.assertIn("没有找到模型目录", joined)
        self.assertIn("TELA_SETUP_GUIDE.md", joined)
        self.assertEqual(res["models_dir"], "")

    def test_installed_but_missing_from_path_is_reported_as_such(self):
        """装了却没继承 PATH 时，不能报成“找不到”——那会让人重装。"""
        self.models.mkdir()
        self.report(gpu={"cc": 120, "name": "Mock"}, media={"ffprobe": ""}, models={"dir": str(self.models)})
        with unittest.mock.patch.object(tela_env, "find_tool_outside_path",
                                        return_value=r"C:\tools\ffprobe.exe"):
            code, _, res = self.run_check("--json")
        joined = "\n".join(res["issues"])
        self.assertIn("已装在", joined)
        self.assertIn("不要重复下载", joined)

    def test_untested_gpu_is_not_ready(self):
        self.report(gpu={"cc": 120, "name": "Mock RTX 5090", "support": "untested"})
        self.install(*self.base_files(), "diffusion_models/" + CHECKPOINT, "loras/" + LORA)
        code, _, res = self.run_check("--json")
        self.assertEqual(code, 1, res)
        self.assertTrue(any("未经测试" in n for n in res["notes"]))
        self.assertTrue(any("未测试" in i and "不能作为默认" in i for i in res["issues"]), res["issues"])

    def test_unsupported_cc_75_and_80_are_blocked(self):
        for cc in (75, 80):
            self.report(gpu={"cc": cc, "name": f"Mock sm_{cc}", "support": "untested"})
            self.install(*self.base_files(), "diffusion_models/" + CHECKPOINT, "loras/" + LORA)
            code, _, res = self.run_check("--json")
            self.assertEqual(code, 1, res)
            self.assertTrue(any("不支持" in i and f"sm_{cc}" in i for i in res["issues"]), res["issues"])

    def test_non_ascii_models_dir_is_flagged_not_hidden(self):
        models = self.tmp / "模型 models"
        models.mkdir()
        self.report(models={"dir": str(models)})
        code, _, res = self.run_check("--json")
        if str(models).isascii():
            self.skipTest("临时目录本身就能表示成纯 ASCII，这里测不出对照")
        self.assertTrue(any("非 ASCII" in n and str(models) in n for n in res["notes"]), res["notes"])

    # ------------------------------------------------------------ 探针自身的失败

    def test_no_tela_binary_is_exit_2(self):
        (self.tmp / "empty_path").mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() != "TELA_BIN"}
        env["PATH"] = str(self.tmp / "empty_path")
        for mode in ("--json", None):
            out = io.StringIO()
            argv = ["tela_env.py", "check"] + ([mode] if mode else [])
            with unittest.mock.patch.dict(os.environ, env, clear=True), \
                    unittest.mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
                code = tela_env.main()
            self.assertEqual(code, 2)
            if mode:                                            # JSON 模式：报错也是一个 JSON 对象
                res = json.loads(out.getvalue())
                self.assertIs(res["ok"], False)
                message = res["probe_error"]
                self.assertNotIn("missing", res)
            else:
                self.assertTrue(out.getvalue().startswith("ERROR "))
                message = out.getvalue()
            self.assertIn("找不到 tela 可执行文件", message)
            self.assertIn("TELA_SETUP_GUIDE.md", message)

    def test_doctor_failure_is_exit_2_not_a_false_missing_list(self):
        code, out, res = self.run_check("--json", doctor_fail=True)
        self.assertEqual(code, 2)
        self.assertIs(res["ok"], False)
        self.assertIn("no CUDA runtime", res["probe_error"])
        self.assertNotIn("missing", res, "探针自己跑不起来时不输出「缺失清单」，免得误导用户去下载")

    def test_bin_override_wins_over_env(self):
        self.report()
        self.install(*self.base_files(), "diffusion_models/" + CHECKPOINT, "loras/" + LORA)
        code, _, res = self.run_check("--json", env_extra={"TELA_BIN": str(self.tmp / "elsewhere" / "tela")})
        self.assertEqual(code, 0, res)
        self.assertEqual(res["tela"], str(self.exe))

    # ------------------------------------------------------------ 只读契约

    def test_probe_only_ever_runs_doctor(self):
        self.models.mkdir()
        self.report()
        calls = []
        real = subprocess.run
        tela_env.subprocess.run = lambda cmd, *a, **k: calls.append(cmd) or real(cmd, *a, **k)
        self.addCleanup(setattr, tela_env.subprocess, "run", real)
        before = sorted(str(p) for p in self.tmp.rglob("*"))
        self.run_check("--json")
        self.run_check()
        self.assertEqual(len(calls), 2)
        for cmd in calls:
            self.assertEqual(cmd[0], str(self.exe))
            self.assertEqual(cmd[1:3], ["doctor", "--json"], "探针只能跑 doctor，绝不下载 / 安装 / 渲染")
        after = sorted(str(p) for p in self.tmp.rglob("*") if p.name != "calls.jsonl")
        self.assertEqual(before, after, "探针不改任何文件")

    def test_models_dir_is_forwarded_to_doctor(self):
        self.report()
        with unittest.mock.patch.dict(os.environ, {"FAKE_DOCTOR": str(self.doctor_file),
                                                    "FAKE_TELA_LOG": str(self.calls)}, clear=False):
            rep = tela_env.run_doctor(str(self.exe), str(self.models))
        self.assertEqual(rep["gpu"]["cc"], 120)
        self.assertEqual(cli_calls(self.calls)[0]["argv"], ["doctor", "--json", "--models", str(self.models)])

    def test_run_doctor_rejects_output_without_json(self):
        plain = fake_tela_cli(self.tmp / "plain", source='import sys\nprint("nothing here")\nsys.exit(0)\n')
        with self.assertRaisesRegex(tela_env.ProbeError, "没有返回 JSON"):
            tela_env.run_doctor(str(plain), None)
        with self.assertRaisesRegex(tela_env.ProbeError, "运行 tela doctor 失败"):
            tela_env.run_doctor(str(self.tmp / "absent" / "tela"), None)


class DownloadHintTests(unittest.TestCase):
    def test_direct_placement_when_repo_dir_matches_model_subdir(self):
        cmd, where = tela_env.download_hint(
            {"repo": "Comfy-Org/MiniMax-H3", "path_in_repo": "vae/x.safetensors", "dir": "vae",
             "file": "x.safetensors", "approx_gb": 1.0}, "M")
        self.assertEqual(cmd, "huggingface-cli download Comfy-Org/MiniMax-H3 vae/x.safetensors --local-dir \"M\"")
        self.assertIn("直接落到位：vae/x.safetensors", where)

    def test_move_needed_when_repo_dir_differs(self):
        cmd, where = tela_env.download_hint(
            {"repo": "sfumato-ai/MiniMax-H3-NVFP4", "path_in_repo": "dit/a.safetensors",
             "dir": "diffusion_models", "file": "a.safetensors", "approx_gb": 12.83}, "M")
        self.assertEqual(cmd, "huggingface-cli download sfumato-ai/MiniMax-H3-NVFP4 dit/a.safetensors "
                         "--local-dir <下载目录>")
        self.assertIn("移到模型目录的 diffusion_models/", where)

    def test_unknown_repo_path_is_not_invented(self):
        cmd, where = tela_env.download_hint(
            {"repo": "Pika-Labs/Pika-H3-Flex", "path_in_repo": None, "dir": "loras",
             "file": "pika.safetensors", "approx_gb": None}, "M")
        self.assertEqual(cmd, "huggingface-cli download Pika-Labs/Pika-H3-Flex pika.safetensors "
                         "--local-dir <下载目录>")
        self.assertIn("以仓库页面为准", where)
        cmd, where = tela_env.download_hint(
            {"repo": None, "path_in_repo": None, "dir": "vae", "file": "y.safetensors", "approx_gb": None}, "M")
        self.assertIn("<仓库>", cmd)
        self.assertIn("TELA_SETUP_GUIDE.md", where)


class NewerBuildNoticeTests(unittest.TestCase):
    """TELA_BIN 指旧二进制、同 build/ 下有更新版本时的提醒（只提示，不切换）。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3tela_builds_")
        self.addCleanup(tmp.cleanup)
        self.build = Path(tmp.name) / "tela" / "build"

    def exe(self, ver):
        p = self.build / f"tela-v{ver}" / "bin" / ("tela.exe" if os.name == "nt" else "tela")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
        return p

    def test_notice_when_newer_build_exists(self):
        old, new = self.exe("0.4.31"), self.exe("0.5.4")
        note = tela_env.newer_build_note(str(old))
        self.assertIn("0.4.31", note)
        self.assertIn("tela-v0.5.4", note)
        self.assertIn(str(new), note)

    def test_no_notice_for_latest_or_unrelated_path(self):
        newest = self.exe("0.5.4")
        self.assertEqual(tela_env.newer_build_note(str(newest)), "")
        loose = Path(tempfile.gettempdir()) / "tela_loose" / "tela.exe"
        self.assertEqual(tela_env.newer_build_note(str(loose)), "")


class OutsidePathLookupTests(unittest.TestCase):
    """ffmpeg 装了但当前进程没继承 PATH 时，不能报成“找不到”让人重装。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3tool_")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_finds_binary_in_extra_dir(self):
        name = "ffmpeg"
        exe = name + (".exe" if os.name == "nt" else "")
        (self.dir / exe).write_bytes(b"x")
        got = tela_env.find_tool_outside_path(name, extra_dirs=[str(self.dir)])
        self.assertEqual(got, str(self.dir / exe))

    def test_returns_none_when_absent_everywhere(self):
        self.assertIsNone(tela_env.find_tool_outside_path("h3_tool_that_does_not_exist_9f3a"))

    def test_expands_percent_variables_in_dirs(self):
        name = "h3probe"
        exe = name + (".exe" if os.name == "nt" else "")
        (self.dir / exe).write_bytes(b"x")
        os.environ["H3_PROBE_DIR"] = str(self.dir)
        self.addCleanup(os.environ.pop, "H3_PROBE_DIR", None)
        got = tela_env.find_tool_outside_path(name, extra_dirs=["%H3_PROBE_DIR%"])
        self.assertEqual(got, str(self.dir / exe))


if __name__ == "__main__":
    unittest.main()

