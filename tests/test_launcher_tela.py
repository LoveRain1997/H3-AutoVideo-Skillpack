# -*- coding: utf-8 -*-
"""templates/start_gen.ps1 的 Tela 分支：用 PowerShell 真跑一遍。

语法解析查不出这一类问题：拉起服务的命令以引号开头时，cmd /c 会剥掉首尾两个引号，
重定向目标随之变成未闭合的文件名，tela serve 根本起不来（2026-12-06 做 Tela 胶水层时
由本测试的前身抓到）。这里用只应答 /health 的假 tela、记录参数的桩 run_all.py，在系统
临时目录里建任务目录真跑模板，逐个场景核对：服务地址优先级、--models 等参数的引号、
Runner 的参数透传与退出码、收掉自己拉起的服务、cli 通道、tela_autostart=false、
服务秒退、找不到 tela；以及引擎选择：交互问一次（默认 ComfyUI）、答 1/2 切换工程声明的
引擎、--silent 不问、--engine 显式指定、非法引擎直接拒绝。

只在 Windows 且有 PowerShell 时运行，其余环境自动跳过。默认**不跑**（会起本地进程与监听
端口），显式开启：

  powershell -NoProfile -Command "$env:H3AV_LAUNCHER_INTEGRATION=1; python -I -X utf8 -B -m unittest discover -s tests -p 'test_launcher_tela.py' -v"

普通单元测试跑批不加这个变量，整套会跳过这一类；启动器本身仍由
`tests/test_launcher_cli_contract.py` 做不启服务的契约检查。
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PS1 = REPO / "templates" / "start_gen.ps1"
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")

# 只认 serve --listen <host:port>，其余参数记进日志；FAKE_DIE 置位时立刻退出（模拟端口被占、缺权重）
FAKE_TELA = '''import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(args) + "\\n")
if os.environ.get("FAKE_DIE"):
    sys.exit(3)
i = args.index("--listen")
host, port = args[i + 1].rsplit(":", 1)
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"status": "ok", "ok": True, "ready": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass
HTTPServer((host, int(port)), H).serve_forever()
'''

# 桩 Runner：记下收到的参数与工作目录，按 STUB_RC 退出
STUB_RUNNER = '''import json, os, sys
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd()}) + "\\n")
sys.exit(int(os.environ.get("STUB_RC", "0")))
'''

# 桩探针：启动器在起服前会调它解析 checkpoint 并做预检。这里永远给一个合格的
# Ref2VA 候选，让测试专注启动链本身，而不是本机装没装 Tela / 有没有权重。
FAKE_PROBE = '''import json, sys
args = sys.argv[1:]
cmd = args[0] if args else "check"
if cmd == "resolve-ref2va":
    print(json.dumps({"ok": True,
                      "checkpoint": "fake-ref2va-nvfp4.safetensors",
                      "quant": "dit=nvfp4a8,vae-video-dec=int8",
                      "format": "NVFP4",
                      "capabilities": {"image": True, "video": True, "audio": True},
                      "models_dir": "", "source": "fake",
                      "rejected_checkpoints": []}))
    sys.exit(0)
print(json.dumps({"ok": True, "state": "READY", "issues": []}))
sys.exit(0)
'''

# 桩探针：磁盘上没有任何可自动选用的 Ref2VA 权重（fail closed 场景）
PROBE_NO_CANDIDATE = '''import json, sys
args = sys.argv[1:]
cmd = args[0] if args else "check"
if cmd == "resolve-ref2va":
    print(json.dumps({"ok": False,
                      "error": "no compatible Ref2VA checkpoint",
                      "installed_checkpoints": ["w6a8.safetensors"],
                      "rejected_checkpoints": [
                          {"name": "w6a8.safetensors",
                           "reason": "doctor 标为 BF16，登记为 W6A8；未通过运行时兼容验证"}]}))
    sys.exit(1)
print(json.dumps({"ok": True, "state": "READY", "issues": []}))
sys.exit(0)
'''

# 桩探针：模拟中文 Windows 的 cp936 控制台把 UTF-8 中文解坏、连 JSON 的闭合引号一起吞掉。
# 语义仍是「预检通过」，启动器应走兜底放行，而不是报「预检无法运行」。
PROBE_MANGLED = '''import json, sys
args = sys.argv[1:]
cmd = args[0] if args else "check"
if cmd == "resolve-ref2va":
    print(json.dumps({"ok": True, "checkpoint": "fake-ref2va-nvfp4.safetensors",
                      "quant": "dit=nvfp4a8,vae-video-dec=int8", "format": "NVFP4",
                      "capabilities": {"image": True, "video": True, "audio": True},
                      "models_dir": "", "source": "fake", "rejected_checkpoints": []}))
    sys.exit(0)
sys.stdout.write('{"ok": true, "state": "READY", "state_guidance": "\u73af\u5883\u5c31\u7eea?, '
                 '"missing": [], "issues": [], "notes": []}\\n')
sys.exit(0)
'''

# 桩探针：同样被解坏，但 issues 非空——兜底不许把真失败放行。
PROBE_MANGLED_WITH_ISSUES = '''import json, sys
args = sys.argv[1:]
cmd = args[0] if args else "check"
if cmd == "resolve-ref2va":
    print(json.dumps({"ok": True, "checkpoint": "fake-ref2va-nvfp4.safetensors",
                      "quant": "dit=nvfp4a8,vae-video-dec=int8", "format": "NVFP4",
                      "capabilities": {"image": True, "video": True, "audio": True},
                      "models_dir": "", "source": "fake", "rejected_checkpoints": []}))
    sys.exit(0)
sys.stdout.write('{"ok": true, "state": "READY", "state_guidance": "???, '
                 '"missing": [], "issues": ["LoRA ??"], "notes": []}\\n')
sys.exit(0)
'''


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def listening(port: int) -> bool:
    s = socket.socket()
    s.settimeout(1)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def addr(port: int) -> str:
    return f"http://127.0.0.1:{port}"


OPTOUT = "H3AV_LAUNCHER_INTEGRATION"   # 设为 1 才真起本地进程与端口


@unittest.skipUnless(os.name == "nt" and POWERSHELL, "仅 Windows + PowerShell")
@unittest.skipUnless(os.environ.get(OPTOUT) == "1",
                     f"集成测试需要显式开启：{OPTOUT}=1（会起本地进程与监听端口）")
class LauncherTelaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3launcher_")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        tools = self.dir / "tools"
        tools.mkdir()
        (tools / "fake_tela.py").write_text(FAKE_TELA, encoding="utf-8")
        (tools / "tela.bat").write_text('@echo off\r\npython "%~dp0fake_tela.py" %*\r\n', encoding="ascii", newline="")
        (tools / "tela_env.py").write_text(FAKE_PROBE, encoding="utf-8")
        (self.dir / "run_all.py").write_text(STUB_RUNNER, encoding="utf-8")
        shutil.copyfile(PS1, self.dir / "start_gen.ps1")
        self.tela = str(tools / "tela.bat")
        self.serve_log = self.dir / "serve.log"
        self.stub_log = self.dir / "stub.log"
        self.port = free_port()

    # ---- helpers ----
    def write(self, name, doc):
        # ensure_ascii=False：JSON 里保留真实的中文，模拟真实工程文件（UTF-8 无 BOM）
        (self.dir / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")

    def project(self, engine="tela", server=None, **extra):
        doc = {"engine": engine} if engine else {}
        if server:
            doc["server"] = server
        doc.update(extra)
        self.write("project.json", doc)

    def policy(self, **extra):
        self.write("execution-policy.json", dict(tela_bin=self.tela, **extra))

    def fake_comfy(self):
        """假 ComfyUI 目录：main.py 立刻退出，ComfyUI 分支会快速 SERVER FAILED，
        这样测试不依赖本机是否真的装了 ComfyUI，也不会去占用 8188 端口。"""
        d = self.dir / "fakecf"
        d.mkdir(exist_ok=True)
        (d / "main.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
        return str(d)

    def launch(self, *args, rc=0, die=False, expect_timeout=None, env_extra=None, stdin_text=None):
        """真跑 start_gen.ps1。返回 (退出码, 输出)；expect_timeout 给定时要求它到时仍在运行。

        stdin_text 给定时把它当作引擎选择的输入喂给启动器；不给时用空 stdin（EOF），
        等同于自动化环境：启动器不会挂住，直接按默认分支走。
        """
        env = {k: v for k, v in os.environ.items() if k.upper() not in
               ("TELA_BASE_URL", "TELA_BIN", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")}
        env.update(FAKE_LOG=str(self.serve_log), STUB_LOG=str(self.stub_log), STUB_RC=str(rc),
                   PYTHONIOENCODING="utf-8",
                   PATH=os.pathsep.join([os.path.dirname(sys.executable), os.environ.get("PATH", "")]))
        env.pop("FAKE_DIE", None)
        if die:
            env["FAKE_DIE"] = "1"
        env.update(env_extra or {})
        cmd = [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(self.dir / "start_gen.ps1"), *args]
        # bytes mode (see below) requires bytes on stdin too
        kwargs = ({"input": stdin_text.encode("utf-8")} if stdin_text is not None
                  else {"stdin": subprocess.DEVNULL})
        try:
            # PowerShell 5.1 writes Chinese stdout with the system ANSI codepage
            # (GBK on this host), not UTF-8. Capture bytes and decode with the
            # active console codepage so assertions match what the script prints.
            r = subprocess.run(cmd, capture_output=True, env=env, cwd=str(self.dir),
                               timeout=expect_timeout or 120, **kwargs)
        except subprocess.TimeoutExpired:
            if expect_timeout is None:
                self.fail("启动器超时未结束")
            return None, ""
        def decode(b):
            if not b:
                return ""
            for enc in (sys.getdefaultencoding(), "utf-8", "mbcs", "gbk"):
                try:
                    return b.decode(enc)
                except (UnicodeDecodeError, LookupError):
                    continue
            return b.decode("utf-8", errors="replace")
        return r.returncode, decode(r.stdout) + decode(r.stderr)

    def serve_calls(self):
        if not self.serve_log.exists():
            return []
        return [json.loads(x) for x in self.serve_log.read_text(encoding="utf-8").splitlines()]

    def runner_calls(self):
        if not self.stub_log.exists():
            return []
        return [json.loads(x) for x in self.stub_log.read_text(encoding="utf-8").splitlines()]

    def listen_of(self, call):
        return call[call.index("--listen") + 1]

    # ---- tests ----
    def test_parses_without_errors(self):
        script = ("$e=$null; $t=$null; [void][System.Management.Automation.Language.Parser]::ParseFile("
                  f"'{PS1}', [ref]$t, [ref]$e); if ($e.Count) {{ $e | ForEach-Object {{ $_.Message }}; exit 1 }}")
        r = subprocess.run([POWERSHELL, "-NoProfile", "-Command", script],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_server_starts_on_project_address_and_is_cleaned_up(self):
        other = free_port()
        models = self.dir / "models dir"                      # 带空格：引号必须保住
        self.project(server=addr(self.port))
        self.policy(base_url=addr(other), tela_models=str(models), tela_serve_args="--device 0")
        rc, out = self.launch()
        self.assertEqual(rc, 0, out[-600:])
        serves = self.serve_calls()
        self.assertEqual(len(serves), 1)
        self.assertEqual(serves[0][0], "serve")
        self.assertEqual(self.listen_of(serves[0]), f"127.0.0.1:{self.port}")   # project.json.server 胜过 policy
        argv_text = " ".join(serves[0])
        for piece in ("--device 0", "--models", str(models), "--checkpoint", "--quant"):
            self.assertIn(piece, argv_text, "serve 必须显式带 checkpoint/quant，不能回退到发行包 preset")
        runs = self.runner_calls()
        self.assertEqual(runs[0]["argv"],
                         ["--base-url", addr(self.port), "--no-rest",
                          "--megapixels", "0.8", "--engine", "tela"])
        self.assertEqual(Path(runs[0]["cwd"]), self.dir.resolve())
        for text in ("tela serve 进程 pid=", "服务就绪", "Runner 退出码=0"):
            self.assertIn(text, out)
        self.assertFalse(listening(self.port), "Runner 结束后启动器必须收掉自己拉起的服务")

    def test_env_base_url_wins_over_everything(self):
        self.project(server=addr(free_port()))
        self.policy(base_url=addr(free_port()))
        rc, out = self.launch(env_extra={"TELA_BASE_URL": addr(self.port)})
        self.assertEqual(rc, 0, out[-600:])
        self.assertEqual(self.listen_of(self.serve_calls()[0]), f"127.0.0.1:{self.port}")
        self.assertEqual(self.runner_calls()[0]["argv"],
                         ["--base-url", addr(self.port), "--no-rest",
                          "--megapixels", "0.8", "--engine", "tela"])

    def test_config_variant_supplies_engine_and_address(self):
        self.project(engine="comfyui", server=addr(free_port()))
        self.write("project_variant.json", {"engine": "tela", "server": addr(self.port)})
        self.policy()
        rc, out = self.launch("--config", "project_variant.json", "--silent")
        self.assertEqual(rc, 0, out[-600:])
        self.assertEqual(self.listen_of(self.serve_calls()[0]), f"127.0.0.1:{self.port}")
        self.assertEqual(self.runner_calls()[0]["argv"],
                         ["--base-url", addr(self.port), "--config", "project_variant.json", "--silent",
                          "--engine", "tela"])

    def test_cli_transport_starts_no_server(self):
        self.project()
        self.policy(tela_transport="cli")
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-600:])
        self.assertEqual(self.serve_calls(), [])
        self.assertEqual(self.runner_calls()[0]["argv"], ["--silent", "--engine", "tela"])   # 没有 --base-url
        self.assertIn("tela 通道：cli", out)

    def test_engine_argument_beats_missing_engine_key(self):
        self.project(engine=None, server=addr(self.port))
        # 工程没声明 engine：不是原生 Tela 工程，不许继承 project.server——用 Tela 专用地址。
        self.policy(tela_base_url=addr(self.port))
        rc, out = self.launch("--engine=tela")
        self.assertEqual(rc, 0, out[-600:])
        self.assertEqual(len(self.serve_calls()), 1)
        self.assertEqual(self.runner_calls()[0]["argv"][:2], ["--base-url", addr(self.port)])

    def test_engine_policy_preference_decides_the_silent_default(self):
        """没有 engine 键时，engine_policy.preference 决定默认引擎（新工程 Tela-first）。"""
        self.write("project.json", {"engine_policy": {
            "preference": "tela", "fallback": "comfyui", "allow_automatic_fallback": True}})
        self.policy(tela_base_url=addr(self.port))
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-600:])
        self.assertIn("引擎：tela（来源：engine_policy）", out)
        self.assertEqual(self.runner_calls()[0]["argv"][-2:], ["--engine", "tela"])

    def test_missing_tela_binary_falls_back_to_comfyui_when_policy_allows(self):
        """Tela 二进制缺失 + allow_automatic_fallback=true：回退 ComfyUI，并说明可关闭。"""
        self.write("project.json", {"engine_policy": {
            "preference": "tela", "fallback": "comfyui", "allow_automatic_fallback": True}})
        self.write("execution-policy.json", {})          # 没有 tela_bin，PATH 里也没有 tela
        rc, out = self.launch("--silent", env_extra={"COMFYUI_DIR": self.fake_comfy()})
        self.assertIn("按 engine_policy.allow_automatic_fallback 回退到 ComfyUI", out)
        self.assertIn("引擎：comfyui（来源：自动回退）", out)

    def test_missing_tela_binary_stops_when_fallback_is_forbidden(self):
        """allow_automatic_fallback=false：宁可停，也不许悄悄改用 ComfyUI 出片。"""
        self.write("project.json", {"engine_policy": {
            "preference": "tela", "fallback": "comfyui", "allow_automatic_fallback": False}})
        self.write("execution-policy.json", {})
        rc, out = self.launch("--silent", env_extra={"COMFYUI_DIR": self.fake_comfy()})
        self.assertNotEqual(rc, 0, out[-600:])
        self.assertIn("未找到 tela 可执行文件", out)
        self.assertEqual(self.runner_calls(), [])

    def test_text_quant_is_appended_to_serve_args(self):
        """tela_text_quant=int8 → serve 多一个 --quant text=int8（Tela 只认 int8/int4）。"""
        self.project(engine="tela", server=addr(self.port))
        self.policy(tela_text_quant="int8")
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-600:])
        serve = self.serve_calls()[0]
        self.assertIn("text=int8", serve)
        self.assertIn("文本量化", out)

    def test_text_encoder_is_appended_to_serve_args(self):
        """tela_text_encoder=… → serve 多一个 --text-encoder（Tela 不会自动选 skill 默认的 heretic 编码器）。"""
        self.project(engine="tela", server=addr(self.port))
        self.policy(tela_text_encoder="qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors")
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-600:])
        serve = " ".join(self.serve_calls()[0])
        self.assertIn("--text-encoder", serve)
        self.assertIn("ultra_uncensored_heretic", serve)
        self.assertIn("文本编码器", out)

    def test_invalid_text_quant_is_ignored_with_a_warning(self):
        self.project(engine="tela", server=addr(self.port))
        self.policy(tela_text_quant="nvfp4")
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-600:])
        self.assertNotIn("text=nvfp4", self.serve_calls()[0])
        self.assertIn("只能是 int8 / int4", out)

    # ---- P0/P1/P2 硬约束 ----
    def test_comfyui_project_switched_to_tela_pins_checkpoint_and_quant(self):
        """ComfyUI 工程切 Tela：从探针解析并显式带 checkpoint + quant，绝不落 preset。"""
        self.project(engine="comfyui", server=addr(free_port()))
        self.policy(tela_base_url=addr(self.port))
        rc, out = self.launch(stdin_text="2\n")
        self.assertEqual(rc, 0, out[-600:])
        serve = self.serve_calls()[0]
        self.assertIn("--checkpoint", serve)
        self.assertIn("fake-ref2va-nvfp4.safetensors", serve)
        self.assertIn("--quant", serve)
        # tela serve 的 --quant 是 repeatable，一次一个 <part>=<type>；逗号串会被它拒绝
        self.assertIn("dit=nvfp4a8", serve)
        self.assertIn("vae-video-dec=int8", serve)
        self.assertIn("来源：resolved", out)

    def test_comfyui_8188_is_never_inherited_by_tela(self):
        """ComfyUI 的 base_url(8188) 不能被切换后的 Tela 继承。"""
        self.project(engine="comfyui", server="http://127.0.0.1:8188")
        self.policy(base_url="http://127.0.0.1:8188", tela_base_url=addr(self.port))
        rc, out = self.launch(stdin_text="2\n")
        self.assertEqual(rc, 0, out[-600:])
        self.assertEqual(self.listen_of(self.serve_calls()[0]), f"127.0.0.1:{self.port}")
        self.assertNotIn("8188", " ".join(self.runner_calls()[0]["argv"]))

    def test_checkpoint_conflict_aborts_before_starting_serve(self):
        """tela_serve_args 的 --checkpoint 与工程记录不一致：必须停，不许 A/B 分叉。"""
        self.project(server=addr(self.port),
                     tela_checkpoint="proj-ref2va.safetensors",
                     tela_quant="dit=nvfp4a8,vae-video-dec=int8")
        self.policy(tela_serve_args='--checkpoint "other-ref2va.safetensors"')
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 1, out[-600:])
        self.assertIn("冲突", out)
        self.assertEqual(self.serve_calls(), [])

    def test_no_compatible_checkpoint_never_starts_serve(self):
        """没有合格 Ref2VA 权重：fail closed，不省略 --checkpoint 回退 preset。"""
        (self.dir / "tools" / "tela_env.py").write_text(PROBE_NO_CANDIDATE, encoding="utf-8")
        self.project(engine="comfyui", server=addr(free_port()))
        self.policy(tela_base_url=addr(self.port))
        rc, out = self.launch(stdin_text="2\n")
        self.assertEqual(rc, 1, out[-600:])
        self.assertIn("没有可自动选用的 Ref2VA 权重", out)
        self.assertEqual(self.serve_calls(), [])

    def test_mangled_precheck_json_still_passes_via_fallback(self):
        """中文被控制台编码解坏、JSON 闭合引号被吞：按 ok=true/READY 兜底放行，不再「预检无法运行」。"""
        (self.dir / "tools" / "tela_env.py").write_text(PROBE_MANGLED, encoding="utf-8")
        self.project(server=addr(self.port),
                     tela_checkpoint="ref2va.safetensors",
                     tela_quant="dit=nvfp4a8,vae-video-dec=int8")
        self.policy()
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-800:])
        self.assertIn("预检通过", out)
        self.assertNotIn("预检无法运行", out)
        self.assertEqual(len(self.serve_calls()), 1)

    def test_mangled_precheck_with_issues_is_not_waved_through(self):
        """兜底只在语义明确时放行：issues 非空必须停下，不能把真失败当通过。"""
        (self.dir / "tools" / "tela_env.py").write_text(PROBE_MANGLED_WITH_ISSUES, encoding="utf-8")
        self.project(server=addr(self.port),
                     tela_checkpoint="ref2va.safetensors",
                     tela_quant="dit=nvfp4a8,vae-video-dec=int8")
        self.policy()
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 1, out[-800:])
        self.assertIn("预检无法运行", out)
        self.assertEqual(self.serve_calls(), [])

    def test_existing_ready_serve_is_reused_instead_of_starting_a_second(self):
        """端口上已有可用的 tela serve：直接复用，绝不起第二个（双实例会把显存吃爆）。"""
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"status":"ok","ok":true,"ready":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", self.port), H)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        self.project(server=addr(self.port),
                     tela_checkpoint="ref2va.safetensors",
                     tela_quant="dit=nvfp4a8,vae-video-dec=int8")
        self.policy()
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-800:])
        self.assertIn("直接复用", out)
        self.assertEqual(self.serve_calls(), [])          # 没有再拉第二个 serve
        self.assertEqual(self.runner_calls()[0]["argv"][:2], ["--base-url", addr(self.port)])

    def test_busy_port_auto_picks_free_one_and_writes_it_back(self):
        """端口被占用：自动换到相邻空闲端口、写回来源配置，然后正常起服。"""
        s = socket.socket()
        s.bind(("127.0.0.1", self.port))
        s.listen(1)
        self.addCleanup(s.close)
        self.project(server=addr(self.port),
                     tela_checkpoint="ref2va.safetensors",
                     tela_quant="dit=nvfp4a8,vae-video-dec=int8")
        self.policy()
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-800:])
        self.assertIn(f"Tela 端口 {self.port} 已被占用", out)
        self.assertIn("已自动改用", out)
        calls = self.serve_calls()
        self.assertEqual(len(calls), 1)
        new_port = int(self.listen_of(calls[0]).rsplit(":", 1)[1])
        self.assertNotEqual(new_port, self.port)
        # Runner 与 serve 必须指向同一地址
        self.assertEqual(self.runner_calls()[0]["argv"][:2],
                         ["--base-url", f"http://127.0.0.1:{new_port}"])
        # 来源是 project.json 的 server：写回的也必须是它，否则下次启动还撞
        proj = json.loads((self.dir / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(proj["server"], f"http://127.0.0.1:{new_port}")

    # ---- 引擎选择（启动器问一次，默认 ComfyUI）----
    def test_prompt_answer_switches_a_comfyui_project_to_tela(self):
        self.project(engine="comfyui", server=addr(self.port))
        # ComfyUI 工程的 server/base_url 属于 ComfyUI；切到 Tela 必须用 tela_base_url。
        self.policy(tela_base_url=addr(self.port))
        rc, out = self.launch(stdin_text="2\n")
        self.assertEqual(rc, 0, out[-600:])
        self.assertIn("引擎：[1] ComfyUI   [2] Tela", out)
        self.assertIn("默认：1（ComfyUI）——由 project.json 声明", out)
        self.assertIn("引擎：tela（来源：交互选择）", out)
        self.assertEqual(len(self.serve_calls()), 1)
        self.assertEqual(self.runner_calls()[0]["argv"],
                         ["--base-url", addr(self.port), "--no-rest",
                          "--megapixels", "0.8", "--engine", "tela"])

    def test_prompt_answer_switches_a_tela_project_to_comfyui(self):
        self.project(engine="tela")
        self.policy()
        rc, out = self.launch(stdin_text="1\n", env_extra={"COMFYUI_DIR": self.fake_comfy()})
        self.assertNotEqual(rc, 0, out[-600:])
        self.assertIn("默认：2（Tela）——由 project.json 声明", out)
        self.assertIn("引擎：comfyui（来源：交互选择）", out)
        self.assertIn("警告：project.json 声明 engine=tela，本次运行使用 comfyui。", out)
        self.assertEqual(self.serve_calls(), [])      # Tela 服务没起来
        self.assertEqual(self.runner_calls(), [])      # 没进 Runner

    def test_empty_prompt_keeps_the_declared_engine(self):
        self.project(engine="tela", server=addr(self.port))
        self.policy()
        rc, out = self.launch(stdin_text="\n")
        self.assertEqual(rc, 0, out[-600:])
        self.assertIn("引擎：tela（来源：交互选择）", out)
        self.assertEqual(self.runner_calls()[0]["argv"],
                         ["--base-url", addr(self.port), "--no-rest",
                          "--megapixels", "0.8", "--engine", "tela"])

    def test_menu_defaults_pass_only_the_default_clarity(self):
        self.project(engine="tela", server=addr(self.port))
        self.policy()
        rc, out = self.launch(stdin_text="\n")
        self.assertEqual(rc, 0, out[-600:])
        self.assertIn("段范围：[1] 全部", out)
        self.assertIn("段间休息：[1] 不歇（默认）", out)
        self.assertIn("画幅：[1] 跟随工程配置", out)
        self.assertIn("清晰度（MP）：[1] 0.8（默认）", out)
        # 只有清晰度带默认值 0.8，其余全回车不加旗标
        self.assertEqual(self.runner_calls()[0]["argv"],
                         ["--base-url", addr(self.port), "--no-rest",
                          "--megapixels", "0.8", "--engine", "tela"])

    def test_menu_choice_overrides_aspect(self):
        self.project(engine="tela", server=addr(self.port))
        self.policy()
        # 引擎回车 → 段范围回车 → 休息回车 → 完成后回车 → 画幅选 2(9:16) → 清晰度回车(0.8)
        rc, out = self.launch(stdin_text="\n\n\n\n2\n\n")
        self.assertEqual(rc, 0, out[-600:])
        argv = self.runner_calls()[0]["argv"]
        self.assertIn("--aspect-ratio", argv)
        self.assertIn("9:16", argv)
        self.assertEqual(argv[argv.index("--megapixels") + 1], "0.8")

    def test_menu_choice_overrides_clarity(self):
        self.project(engine="tela", server=addr(self.port))
        self.policy()
        # 画幅回车（跟随）→ 清晰度选 6（1.2MP）
        rc, out = self.launch(stdin_text="\n\n\n\n\n6\n")
        self.assertEqual(rc, 0, out[-600:])
        argv = self.runner_calls()[0]["argv"]
        self.assertIn("--megapixels", argv)
        self.assertIn("1.2", argv)

    def test_menu_skipped_in_silent_mode(self):
        self.project(engine="tela", server=addr(self.port))
        self.policy()
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-600:])
        self.assertNotIn("段范围：", out)
        self.assertNotIn("画幅：", out)

    def test_silent_never_asks_and_uses_the_declared_engine(self):
        self.project(engine="tela", server=addr(self.port))
        self.policy()
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-600:])
        self.assertNotIn("引擎：[1] ComfyUI", out)
        self.assertIn("引擎：tela（来源：工程声明）", out)
        self.assertEqual(self.runner_calls()[0]["argv"],
                         ["--base-url", addr(self.port), "--silent", "--engine", "tela"])

    def test_default_is_comfyui_when_no_engine_is_declared(self):
        self.write("project.json", {})
        self.policy()
        rc, out = self.launch(env_extra={"COMFYUI_DIR": self.fake_comfy()})
        self.assertNotEqual(rc, 0, out[-600:])
        self.assertIn("默认：1（ComfyUI）", out)
        self.assertIn("引擎：comfyui（来源：交互选择）", out)

    def test_silent_without_declared_engine_defaults_to_comfyui(self):
        self.write("project.json", {})
        self.policy()
        rc, out = self.launch("--silent", env_extra={"COMFYUI_DIR": self.fake_comfy()})
        self.assertNotEqual(rc, 0, out[-600:])
        self.assertNotIn("引擎：[1] ComfyUI", out)
        self.assertIn("引擎：comfyui（来源：缺省）", out)

    def test_unknown_engine_is_rejected_before_anything_starts(self):
        self.project(engine="tela", server=addr(self.port))
        self.policy()
        rc, out = self.launch("--engine=flux")
        self.assertEqual(rc, 1, out[-300:])
        self.assertIn("未知引擎 'flux'", out)
        self.assertEqual(self.serve_calls(), [])
        self.assertEqual(self.runner_calls(), [])

    def test_chinese_project_json_is_parsed(self):
        # PS 5.1 的 Get-Content 不带 -Encoding 时按 ANSI 读，UTF-8 无 BOM 的中文 JSON 会读坏；
        # 读坏时 project.json 的 engine 会被静默忽略，引擎就落到默认分支了
        self.write("project.json", {"engine": "tela", "server": addr(self.port),
                                    "note": "中文备注：真实工程文件都带中文"})
        self.policy()
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-600:])
        self.assertIn("引擎：tela（来源：工程声明）", out)
        self.assertEqual(self.runner_calls()[0]["argv"],
                         ["--base-url", addr(self.port), "--silent", "--engine", "tela"])

    def test_chinese_execution_policy_is_parsed(self):
        self.project(engine="tela", server=addr(self.port))
        self.write("execution-policy.json", {"tela_bin": self.tela,
                                             "note": "中文备注：留空 = 用工程目录下的 input"})
        rc, out = self.launch("--silent")
        self.assertEqual(rc, 0, out[-600:])
        self.assertNotIn("无法解析 execution-policy.json", out)
        self.assertEqual(len(self.serve_calls()), 1)

    def test_runner_exit_code_is_passed_through(self):
        self.project(server=addr(self.port))
        self.policy()
        rc, out = self.launch(rc=7)
        self.assertEqual(rc, 7, out[-300:])
        self.assertIn("Runner 退出码=7", out)
        self.assertFalse(listening(self.port))

    def test_autostart_false_never_spawns_and_waits_for_an_external_server(self):
        self.project(server=addr(self.port))
        self.policy(tela_autostart=False)
        # 没有服务在线：启动器只能等（等满才报 SERVER FAILED），期间既不代为拉起也不调 Runner
        rc, out = self.launch(expect_timeout=8)
        self.assertIsNone(rc, out[-300:])
        self.assertEqual(self.serve_calls(), [])
        self.assertEqual(self.runner_calls(), [])

    def test_server_that_dies_fails_fast_with_a_hint(self):
        self.project(server=addr(self.port))
        self.policy()
        t0 = time.time()
        rc, out = self.launch(die=True)
        self.assertLess(time.time() - t0, 40)
        self.assertEqual(rc, 1, out[-300:])
        self.assertIn("服务启动失败", out)
        # 日志按端口命名：非 8791 的端口用 tela-server-<port>.log，避免与别的实例抢文件锁
        self.assertIn(f"tela-server-{self.port}.log", out)
        self.assertEqual(self.runner_calls(), [])

    def test_missing_binary_points_at_the_guide(self):
        self.project()
        self.write("execution-policy.json", {})
        rc, out = self.launch()
        self.assertEqual(rc, 1, out[-300:])
        self.assertIn("未找到 tela 可执行文件", out)
        self.assertIn("TELA_SETUP_GUIDE.md", out)
        self.assertEqual(self.serve_calls(), [])


if __name__ == "__main__":
    unittest.main()
