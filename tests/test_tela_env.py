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

    # ------------------------------------------------------------ 权重核对

    def test_ready_when_every_file_is_present(self):
        self.report()
        self.install(*self.base_files(), "diffusion_models/" + CHECKPOINT, "loras/" + LORA)
        code, out, res = self.run_check("--json")
        self.assertEqual(code, 0, out)
        self.assertTrue(res["ok"])
        self.assertEqual(res["missing"], [])
        self.assertEqual(res["issues"], [])
        self.assertEqual(res["policy_hint"], {"tela_bin": str(self.exe), "tela_models": str(self.models),
                                              "tela_transport": "server"})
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
        self.assertEqual(te["command"], 'huggingface-cli download Comfy-Org/MiniMax-H3 '
                         'text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors '
                         f'--local-dir "{self.models}"')
        self.assertIn("直接落到位", te["where"])
        # DiT 在仓库里放在 dit/：先下到别处，再移进 diffusion_models/
        dit = missing[CHECKPOINT]
        self.assertEqual(dit["dir"], "diffusion_models")
        self.assertEqual(dit["approx_gb"], 12.83)
        self.assertIn("dit/minimax-h3-ref2va-nvfp4.safetensors", dit["command"])
        self.assertIn("<下载目录>", dit["command"])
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
        self.assertIn("约 12.83 GB", out)
        self.assertIn("未通过", out)

    def test_nvfp4_needs_blackwell_and_int4_is_the_fallback(self):
        self.models.mkdir()
        self.report(gpu={"cc": 89, "name": "Mock RTX 4090"})
        code, _, res = self.run_check("--json", "--profile", "nvfp4")
        self.assertEqual(code, 1)
        self.assertTrue(any("需要 Blackwell" in i and "sm_89" in i for i in res["issues"]))
        code, _, res = self.run_check("--json")                  # 不指定方案：按显卡自动选 int4
        self.assertEqual(code, 1)
        self.assertIn("minimax-h3-ref2va-int4.safetensors", {m["file"] for m in res["missing"]})
        self.assertFalse(any("Blackwell" in i for i in res["issues"]))
        self.report(gpu={"cc": 121, "name": "Mock RTX 5080", "support": "untested"})
        code, _, res = self.run_check("--json")
        self.assertIn("minimax-h3-ref2va-nvfp4.safetensors", {m["file"] for m in res["missing"]})
        self.assertTrue(any("未经测试" in n for n in res["notes"]), res["notes"])

    def test_templates_decide_what_is_checked(self):
        self.models.mkdir()
        self.report()
        _, _, res = self.run_check("--json", "--template", "tela-video-fl2va.json",
                                   "--template", "tela-image.json")
        files = {m["file"] for m in res["missing"]}
        self.assertIn("minimax-h3-fl2va-nvfp4.safetensors", files)
        self.assertIn(PROFILES["loras"]["lightx2v_fl2va_8step"]["file"], files)     # FL2VA 模板的 LoRA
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
        code, out, _ = self.run_check("--json", "--project", str(task / "project.json"))
        self.assertEqual(code, 2, out)
        self.assertIn("不是 Tela 模板", out)

    def test_gpu_media_and_models_dir_problems_are_issues(self):
        self.models.mkdir()
        self.report(gpu={"ok": False, "name": ""}, media={"ffprobe": ""}, models={"dir": ""})
        code, _, res = self.run_check("--json")
        self.assertEqual(code, 1)
        joined = "\n".join(res["issues"])
        self.assertIn("CUDA 不可用", joined)
        self.assertIn("PATH 里找不到 ffprobe", joined)
        self.assertIn("没有找到模型目录", joined)
        self.assertIn("TELA_SETUP_GUIDE.md", joined)
        self.assertEqual(res["models_dir"], "")

    def test_untested_gpu_is_only_a_note(self):
        self.report(gpu={"support": "untested"})
        self.install(*self.base_files(), "diffusion_models/" + CHECKPOINT, "loras/" + LORA)
        code, _, res = self.run_check("--json")
        self.assertEqual(code, 0, res)
        self.assertTrue(any("未经测试" in n for n in res["notes"]))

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


if __name__ == "__main__":
    unittest.main()
