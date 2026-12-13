# -*- coding: utf-8 -*-
"""Tela 引擎胶水层：run_all.py 的 TelaClient / TelaCliClient 与端到端流程。

分三层：
1. tela_build：把填好值的单节点模板转成 tela serve 请求体 / tela render 参数表（不联网）；
2. TelaClient / TelaCliClient：对假 tela serve、假 tela 命令行的协议行为（路由、状态码、失败语义）；
3. 端到端：在临时任务目录里真跑 run_all.py（舞蹈带音频与续接、动作迁移、短剧多图、资产图、
   进程中断后续跑不重复提交、超时后取回、失败与 --retry-failed、任务丢失自动重投、--check 零请求、
   预检拦截、cli 通道、非 ASCII 路径暂存、示例配置经 build.py 一路跑通）。
只验证 Runner 的请求构造与状态机，不代表真实 Tela 出片通过。run.log / 状态文件都落在临时目录，
不碰仓库。运行：
  python -I -X utf8 -B -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "runner") not in sys.path:
    sys.path.insert(0, str(REPO / "runner"))
import run_all  # noqa: E402

from tests.tela_support import (  # noqa: E402
    AUDIO_MAP, CHECKPOINT, FFMPEG, FFPROBE, HAS_FFMPEG, LORA, MP4_BYTES, PNG_BYTES, MEDIA_MP4,
    MEDIA_PNG, TELA_DIR, VIDEO_MAP, MockTela, cli_calls, fake_cli_env, fake_tela_cli, make_png,
    make_task, make_video, project, read_log, run_runner, runner_env, tela_template, write_json,
)

IDENT = lambda p: p                            # noqa: E731  原样透传的暂存函数（单元测试用）
NO_CHAIN = lambda p: "/work/chain/none.png"    # noqa: E731


def has_pair(argv, flag, value):
    return any(argv[i:i + 2] == [flag, value] for i in range(len(argv) - 1))


def posix(path) -> str:
    return Path(path).resolve().as_posix()


def video_graph(**inputs):
    g = tela_template()
    g["1"]["inputs"].update(inputs)
    return g


class UnitBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3tela_u_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        # 单元测试直接调 run_all 的函数：日志与「任务目录」都指到临时目录，不写仓库里的 runner/
        self.addCleanup(setattr, run_all, "LOG_FILE", run_all.LOG_FILE)
        self.addCleanup(setattr, run_all, "BASE", run_all.BASE)
        run_all.LOG_FILE = self.tmp / "run.log"
        run_all.BASE = self.tmp / "base"
        run_all.BASE.mkdir()

    def log(self) -> str:
        return run_all.LOG_FILE.read_text(encoding="utf-8")


# ====================================================================== 1. tela_build

class TelaBuildTests(UnitBase):
    def test_video_request_for_server_and_cli(self):
        g = video_graph(prompt="Dance <Picture 1> <Picture 2> <Audio 1>", seed=0, frames=73,
                        width=672, height=1184, ref_image_0="/w/a.png",
                        ref_image_1="/w/b.jpg:0.5mp", ref_audio_0="/w/s01.mp3", prompt_neg="")
        req = run_all.tela_build(g, IDENT, NO_CHAIN)
        body = req["body"]
        # 一等字段原样下发；空值（prompt_neg、没填的参考图槽）不下发
        self.assertEqual(body["prompt"], "Dance <Picture 1> <Picture 2> <Audio 1>")
        self.assertEqual(body["seed"], 0)                  # 0 是合法种子，不能被当成空值
        self.assertEqual((body["frames"], body["width"], body["height"]), (73, 672, 1184))
        self.assertEqual((body["cfg"], body["sampler"], body["crf"]), (1.0, "lcm", 16))
        self.assertEqual(body["pix_fmt"], "yuv420p")
        self.assertEqual(body["model"], CHECKPOINT)        # 两个接口都用 model 选权重
        self.assertEqual(body["quant"], "dit=int8,vae-video-dec=int8")
        self.assertEqual(body["audio"], "generate")
        self.assertNotIn("checkpoint", body)
        self.assertNotIn("prompt_neg", body)
        for k in ("ref_image_2", "ref_image_7"):
            self.assertNotIn(k, body)
        self.assertEqual(body["refs"], ["/w/a.png", "/w/b.jpg:0.5mp", "/w/s01.mp3"])  # 音频进 refs
        self.assertEqual(body["steps"], 6)
        self.assertEqual(sorted(body["options"]), sorted([
            "lora=" + LORA + ":1.0:fold", "spark=on", "shift=6/3",
            "knots=1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0"]))
        # CLI 参数表：不含子命令 / --prompt / --ref / --audio / -o（由 submit 补）
        argv = req["argv"]
        for late in ("--prompt", "--ref", "--audio", "-o", "render", "--prompt-neg"):
            self.assertNotIn(late, argv)
        for flag, value in (("--checkpoint", CHECKPOINT), ("--lora", LORA + ":1.0:fold"),
                            ("--quant", "dit=int8"), ("--quant", "vae-video-dec=int8"),
                            ("--spark", "on"), ("--shift", "6/3"), ("--seed", "0"),
                            ("--steps", "6"),
                            ("--knots", "1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0"),
                            ("--frames", "73"), ("--width", "672"), ("--height", "1184"),
                            ("--crf", "16"), ("--pix-fmt", "yuv420p"),   # 下划线键 → 连字符旗标
                            ("--cfg", "1.0"), ("--sampler", "lcm")):
            self.assertTrue(has_pair(argv, flag, value), f"{flag} {value} 不在 {argv}")
        self.assertEqual(argv.count("--lora"), 1)          # 第一条 lora= 就清掉预置缺省，不必先写 none
        self.assertEqual((req["audio_file"], req["audio_mode"]), ("/w/s01.mp3", "generate"))
        self.assertEqual(req["inputs"], [("<Picture 1>", "a.png"), ("<Picture 2>", "b.jpg"),
                                         ("<Audio 1>", "s01.mp3")])
        self.assertEqual((req["kind"], req["nid"]), ("video", "1"))

    def test_chain_frame_is_last_picture_at_canvas_size(self):
        g = video_graph(prompt="continue", ref_image_0="/w/a.png", ref_image_1="/w/b.png",
                        chain_last_frame="/t/segments/S01.mp4", width=672, height=1184)
        seen = []
        req = run_all.tela_build(g, IDENT, lambda p: seen.append(p) or "/work/chain/abc.png")
        self.assertEqual(seen, ["/t/segments/S01.mp4"])
        self.assertEqual(req["refs"], ["/w/a.png", "/w/b.png", "/work/chain/abc.png:672x1184"])
        self.assertEqual(req["body"]["refs"][-1], "/work/chain/abc.png:672x1184")
        self.assertEqual(req["inputs"][2], ("<Picture 3>", "S01.mp4 末帧"))
        self.assertIsNone(req["audio_file"])

    def test_chain_frame_without_canvas_has_no_size_suffix(self):
        g = video_graph(chain_last_frame="/t/segments/S01.mp4")
        g["1"]["inputs"].pop("width")
        g["1"]["inputs"].pop("height")
        self.assertEqual(run_all.tela_build(g, IDENT, NO_CHAIN)["refs"], ["/work/chain/none.png"])

    def test_guide_video_is_video1_after_pictures(self):
        g = video_graph(prompt="swap", ref_image_0="/w/a.png", ref_video_0="/w/guide.mp4:0.28mp",
                        ref_audio_0="/w/voice.mp3", audio="forced")
        req = run_all.tela_build(g, IDENT, NO_CHAIN)
        self.assertEqual(req["refs"], ["/w/a.png", "/w/guide.mp4:0.28mp"])
        self.assertEqual(req["body"]["refs"], ["/w/a.png", "/w/guide.mp4:0.28mp", "/w/voice.mp3"])
        self.assertEqual(req["audio_mode"], "forced")
        self.assertEqual(req["audio_file"], "/w/voice.mp3")
        self.assertEqual(req["inputs"], [("<Picture 1>", "a.png"), ("<Video 1>", "guide.mp4"),
                                         ("<Audio 1>", "voice.mp3")])

    def test_image_request_uses_model_and_image_flags(self):
        g = tela_template("tela-image.json")
        g["1"]["inputs"].update(prompt="still", ref_image_0="/w/a.png")     # 其余槽留空 → 不下发
        req = run_all.tela_build(g, IDENT, NO_CHAIN)
        self.assertEqual(req["kind"], "image")
        self.assertEqual(req["body"]["model"], CHECKPOINT)
        self.assertEqual(req["body"]["frames"], 1)
        self.assertEqual(req["body"]["audio"], "none")
        self.assertEqual(req["body"]["image_vae"], "auto")
        self.assertEqual(req["refs"], ["/w/a.png"])
        self.assertTrue(has_pair(req["argv"], "--frames", "1"))
        self.assertTrue(has_pair(req["argv"], "--image-vae", "auto"))
        self.assertNotIn("--audio", req["argv"])        # 音频模式词由 submit 单独追加

    def test_first_and_last_frame_take_staged_files_or_video_last_frame(self):
        g = {"1": {"class_type": "TelaVideo", "inputs": {"checkpoint": CHECKPOINT, "quant": "dit=int8,vae-video-dec=int8", "ref_audio_0": "", "ref_image_0": "", "first_frame": "", "last_frame": ""}}}
        staged = []
        g["1"]["inputs"].update(prompt="x", first_frame="/t/segments/S01.mp4", last_frame="/w/end.png")
        req = run_all.tela_build(g, lambda p: staged.append(p) or p, lambda p: "/work/chain/f.png")
        self.assertEqual(staged, ["/w/end.png"])
        self.assertEqual(req["body"]["first_frame"], "/work/chain/f.png")   # 视频源 → 取末帧
        self.assertEqual(req["body"]["last_frame"], "/w/end.png")
        self.assertTrue(has_pair(req["argv"], "--first-frame", "/work/chain/f.png"))
        self.assertTrue(has_pair(req["argv"], "--last-frame", "/w/end.png"))

    def test_flags_toggles_lists_and_empty_values(self):
        g = video_graph(prompt="x", preview=True, ref_tokens=["a", "b"], steps=0, ref_cache="")
        req = run_all.tela_build(g, IDENT, NO_CHAIN)
        self.assertIn("preview=on", req["body"]["options"])
        self.assertEqual(req["body"]["options"].count("ref_tokens=a"), 1)
        self.assertNotIn("steps", req["body"])
        self.assertNotIn("ref_cache", req["body"])
        self.assertTrue(has_pair(req["argv"], "--preview", "on"))
        self.assertEqual(req["argv"].count("--ref-tokens"), 2)

    def test_audio_must_be_a_mode_word(self):
        with self.assertRaisesRegex(RuntimeError, "forced / generate / none"):
            run_all.tela_build(video_graph(audio="/w/song.mp3"), IDENT, NO_CHAIN)

    def test_template_must_be_exactly_one_tela_node(self):
        with self.assertRaisesRegex(RuntimeError, "恰好是一个 Tela 节点"):
            run_all.tela_build({"1": {"class_type": "SaveVideo", "inputs": {}}}, IDENT, NO_CHAIN)
        with self.assertRaisesRegex(RuntimeError, "恰好是一个 Tela 节点"):
            run_all.tela_build({"1": {"class_type": "TelaVideo", "inputs": {}},
                                "2": {"class_type": "Note", "inputs": {}}}, IDENT, NO_CHAIN)

    def test_split_ref_keeps_drive_colon_and_strips_size_suffix(self):
        self.assertEqual(run_all.tela_split_ref("C:/w/a.png"), ("C:/w/a.png", ""))
        self.assertEqual(run_all.tela_split_ref("/w/g.mp4:0.28mp"), ("/w/g.mp4", "0.28mp"))
        self.assertEqual(run_all.tela_split_ref("/w/a.png:736x1024"), ("/w/a.png", "736x1024"))
        self.assertEqual(run_all.tela_split_ref("/w/a:b/x.png"), ("/w/a:b/x.png", ""))
        self.assertEqual(run_all.tela_split_ref("/w/stage:final.mp4"), ("/w/stage:final.mp4", ""))

    def test_slot_keys_are_sorted_numerically(self):
        self.assertEqual(run_all.tela_slot_keys({"ref_image_10": 1, "ref_image_2": 1, "ref_image_0": 1,
                                                 "ref_image_x": 1, "ref_video_0": 1}),
                         ["ref_image_0", "ref_image_2", "ref_image_10"])

    def test_needs_lists_checkpoint_lora_and_quant(self):
        ckpts, loras, adapters, quant = run_all.tela_needs([
            video_graph(lora=[LORA + ":1.0:branch"]),
            {"1": {"class_type": "TelaVideo", "inputs": {"checkpoint": CHECKPOINT,
                                                          "quant": "dit=int8,vae-video-dec=int8",
                                                          "lora": [LORA + ":1.0:branch"]}}}, None])
        self.assertEqual(ckpts, [CHECKPOINT])            # 两个模板共用同一份混合主干
        self.assertEqual(len(loras), 1)   # only the Ref2VA LoRA; fl2va template removed
        self.assertNotIn(":1.0", " ".join(loras))
        self.assertIn("int8", quant)
        self.assertEqual(adapters, [])

    def test_workdir_needs_an_ascii_path(self):
        self.assertEqual(run_all.tela_workdir({"tela_workdir": str(self.tmp / "tela_work")}),
                         (self.tmp / "tela_work").resolve())
        bad = self.tmp / "中文目录"
        try:
            got = run_all.tela_workdir({"tela_workdir": str(bad)})
        except RuntimeError as e:
            self.assertIn("纯 ASCII", str(e))              # 没有任何 ASCII 候选时如实报错并给出路
        else:
            self.assertTrue(str(got).isascii(), got)       # 退到临时目录 / 8.3 短路径也可以


# ====================================================================== 2. server 通道

class TelaVersionGateTests(UnitBase):
    def test_version_gate_and_slot_capacity(self):
        self.assertFalse(run_all.tela_supports_multi_guide("0.4.31"))
        self.assertFalse(run_all.tela_supports_multi_guide("0.4.26"))
        self.assertTrue(run_all.tela_supports_multi_guide("0.4.36"))
        self.assertTrue(run_all.tela_supports_multi_guide("0.5.4"))
        self.assertFalse(run_all.tela_supports_multi_guide(""))
        self.assertEqual(run_all.tela_version_tuple("0.5.4 (abi v4)"), (0, 5, 4))
        self.assertEqual(run_all.tela_guide_capacity(tela_template()), 4)


class TelaClientTests(UnitBase):
    def setUp(self):
        super().setUp()
        self.mock = MockTela(MP4_BYTES, PNG_BYTES)
        self.addCleanup(self.mock.close)
        self.work = self.tmp / "tela_work"
        self.client = run_all.TelaClient(self.mock.url, self.work, timeout_s=10, poll_s=0.05)
        self.w = self.tmp / "w"
        for name in ("a.png", "b.png", "s01.mp3"):
            (self.w / name).parent.mkdir(parents=True, exist_ok=True)
            (self.w / name).write_bytes(b"x" * 600)

    def graph(self, prompt="p", refs=("a.png",), audio=None):
        return run_all.render(tela_template(), dict(VIDEO_MAP, audio_input=AUDIO_MAP), prompt=prompt,
                              seed=336, seconds=3.0, refs=[str(self.w / r) for r in refs],
                              audio=str(self.w / audio) if audio else None, fps=24,
                              width=672, height=1184)

    def test_health_and_models(self):
        self.assertTrue(self.client.health())
        self.assertEqual(self.client.models(), [CHECKPOINT])
        self.assertFalse(run_all.TelaClient("http://127.0.0.1:1", self.work).health())

    def test_tela_timeout_defaults_to_unlimited(self):
        """Tela 缺省不设等待上限；ComfyUI 仍保留 3600 秒。0 也按无上限处理。"""
        self.assertIsNone(run_all.TelaClient("http://127.0.0.1:1", self.work).timeout_s)
        self.assertIsNone(run_all.TelaClient("http://127.0.0.1:1", self.work,
                                             timeout_s=0).timeout_s)
        self.assertEqual(run_all.ComfyClient("http://127.0.0.1:1").timeout_s, 3600)

    def test_api_key_header_is_optional_and_forwarded(self):
        """tela 0.5.x 的 serve --api-key：设了 TELA_API_KEY 就带 Bearer，不设就不带。"""
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TELA_API_KEY", None)
            self.assertNotIn("Authorization", self.client._auth())
        with unittest.mock.patch.dict(os.environ, {"TELA_API_KEY": "s3cret"}, clear=False):
            self.assertEqual(self.client._auth()["Authorization"], "Bearer s3cret")
            merged = self.client._auth({"X-Test": "1"})
            self.assertEqual(merged["X-Test"], "1")
            self.assertEqual(merged["Authorization"], "Bearer s3cret")

    def test_submit_wait_download_and_server_side_cleanup(self):
        jid = self.client.submit(self.graph(refs=("a.png", "b.png"), audio="s01.mp3"))
        self.assertRegex(jid, r"^1~vid_\d+$")
        post = self.mock.posts[0]
        self.assertEqual(post["frames"], 73)
        self.assertEqual(post["refs"], [posix(self.w / "a.png"), posix(self.w / "b.png"),
                                        posix(self.w / "s01.mp3")])
        self.assertEqual(post["model"], CHECKPOINT)
        outs = self.client.wait(jid)
        info = self.client.pick_output(outs, "1", kinds=("videos",))
        self.assertEqual(Path(info["filename"]).parent, (self.work / "out").resolve())
        target = self.tmp / "segments" / "S01.mp4"
        self.client.download(info, target, kind="videos")
        self.assertEqual(target.read_bytes(), MP4_BYTES)
        self.assertFalse(Path(info["filename"]).exists(), "取回后暂存件应被移走")
        self.assertEqual(self.mock.jobs, {}, "取回后 DELETE 掉服务端任务")
        paths = [p for _, p, _ in self.mock.requests]
        self.assertIn("/v1/videos/" + run_all.TelaClient._sid(jid), paths)
        self.assertFalse(any(p.startswith(("/system_stats", "/upload", "/prompt", "/history"))
                             for p in paths), "Tela 通道不得碰 ComfyUI 的接口")

    def test_tiny_or_undecodable_output_is_rejected(self):
        self.mock.scenario = {"bytes": b"x" * 100}
        jid = self.client.submit(self.graph())
        with self.assertRaisesRegex(RuntimeError, "产物过小"):
            self.client.wait(jid)

    def test_failed_job_reports_server_message(self):
        self.mock.scenario = {"fail": {"boom": "CUDA out of memory (mock)"}}
        jid = self.client.submit(self.graph(prompt="boom"))
        with self.assertRaisesRegex(RuntimeError, "tela 执行出错.*CUDA out of memory"):
            self.client.wait(jid)

    def test_job_vanishing_mid_wait_is_job_gone(self):
        jid = self.client.submit(self.graph())
        self.mock.jobs.clear()                     # 服务重启 / 任务表被清理
        with self.assertRaises(run_all.TelaJobGone):
            self.client.wait(jid)
        self.assertIn("tela 队列里找不到 vid_0001", self.log())
        self.assertTrue(run_all.TelaJobGone("x").lost)

    def test_history_unknown_404_and_server_error(self):
        self.assertIsNone(self.client.history("1~vid_nope"))
        jid = self.client.submit(self.graph())
        self.mock.scenario = {"get_status": 500}
        with self.assertRaisesRegex(RuntimeError, "HTTP 500"):
            self.client.history(jid)

    def test_progress_is_logged_and_content_before_completion_is_409(self):
        self.mock.scenario = {"polls": 2}
        jid = self.client.submit(self.graph())
        self.assertNotIn("tela进度", self.log())
        self.client.wait(jid)
        self.assertRegex(self.log(), r"tela进度 vid_\d+ in_progress \d+%")
        self.mock.jobs["vid_hold"] = {"id": "vid_hold", "status": "queued", "progress": 0, "error": None}
        with self.assertRaises(Exception) as ctx:
            self.client._get("/v1/videos/vid_hold/content", binary=True)
        self.assertEqual(getattr(ctx.exception, "code", None), 409)

    def test_wait_timeout_tries_to_cancel_and_reports_the_truth(self):
        self.mock.scenario = {"hold": True}
        jid = self.client.submit(self.graph())
        self.client.timeout_s = 0.2
        with self.assertRaisesRegex(RuntimeError, "等待 tela 超时.*无法取消"):
            self.client.wait(jid)
        self.assertIn("vid_0001", self.mock.jobs, "进行中的任务删不掉")
        self.mock.jobs.clear()
        self.mock.scenario = {"hold": "queued"}
        jid = self.client.submit(self.graph())
        self.client.timeout_s = 0.2
        with self.assertRaisesRegex(RuntimeError, "等待 tela 超时.*已从 tela 队列删除"):
            self.client.wait(jid)
        self.assertEqual(self.mock.jobs, {})

    def test_reclaim_returns_card_or_none(self):
        jid = self.client.submit(self.graph())
        self.assertEqual(self.client.reclaim(jid)["id"], "vid_0001")
        self.assertIsNone(self.client.reclaim("1~vid_gone"))

    def test_image_endpoints_sync_b64(self):
        g = tela_template("tela-image.json")
        g["1"]["inputs"].update(prompt="still", ref_image_0=str(self.w / "a.png"))
        jid = self.client.submit(g)
        self.assertEqual(jid, "1~img-1")
        path, body = self.mock.image_posts[0]
        self.assertEqual(path, "/v1/images/edits")
        self.assertEqual(body["response_format"], "b64_json")
        self.assertEqual(body["model"], CHECKPOINT)
        outs = self.client.wait(jid)
        info = self.client.pick_output(outs, "1", kinds=("images",))
        self.assertEqual(Path(info["filename"]).read_bytes(), PNG_BYTES)
        target = self.tmp / "assets" / "character" / "c1.png"
        self.client.download(info, target, kind="images")
        self.assertEqual(target.read_bytes(), PNG_BYTES)
        g["1"]["inputs"].update(ref_image_0="")
        self.client.submit(g)
        self.assertEqual(self.mock.image_posts[1][0], "/v1/images/generations")
        self.assertEqual(self.mock.posts, [], "图片任务不进视频队列")
        # 同步接口没有服务端任务号：进程重启后找不回 → 诚实失败，不假装成功
        fresh = run_all.TelaClient(self.mock.url, self.work)
        self.assertEqual(fresh.history(jid).get("status"), "failed")
        with self.assertRaisesRegex(RuntimeError, "没有落盘"):
            fresh.wait(jid)

    def test_image_endpoint_failure_is_pre_submit(self):
        self.mock.scenario = {"image_fail": True}
        g = tela_template("tela-image.json")
        g["1"]["inputs"].update(prompt="still", ref_image_0=str(self.w / "a.png"))
        with self.assertRaisesRegex(RuntimeError, "HTTP 500"):
            self.client.submit(g)

    def test_check_models_lists_what_is_missing(self):
        g = self.graph()
        self.client.check_models([g])                 # 权重在：不报错
        self.assertIn(LORA, self.log())               # LoRA 无法经 HTTP 核对：如实提示
        self.mock.models = ["other-nvfp4.safetensors"]
        with self.assertRaisesRegex(RuntimeError, "没有安装模板需要的权重.*" + CHECKPOINT):
            self.client.check_models([g])
        self.assertIn("other-nvfp4.safetensors", self.log())
        with self.assertRaisesRegex(RuntimeError, "TELA_SETUP_GUIDE.md"):
            self.client.check_models([g])

    def test_non_ascii_inputs_are_staged_into_workdir(self):
        src = self.tmp / "参考图" / "角色 一.png"
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_bytes(b"\x89PNG" + bytes(600))
        staged = Path(self.client._stage_path(src))
        self.assertTrue(str(staged).isascii())
        self.assertEqual(staged.parent, (self.work / "in").resolve())
        self.assertEqual(staged.read_bytes(), src.read_bytes())
        self.assertEqual(self.client._stage_path(staged), staged.resolve().as_posix(),
                         "ASCII 路径原样透传，不复制")
        src.write_bytes(b"\x89PNG" + bytes(700))      # 内容变了 → 另一个暂存名，绝不复用旧副本
        self.assertNotEqual(self.client._stage_path(src), staged.as_posix())
        self.assertEqual(self.client._stage_path(self.w / "a.png"), posix(self.w / "a.png"))
        with self.assertRaisesRegex(RuntimeError, "输入文件不存在"):
            self.client._stage_path(self.tmp / "absent.png")

    @unittest.skipIf(FFMPEG is None, "ffmpeg 不可用，无法验证末帧提取")
    def test_chain_frame_extraction_is_cached(self):
        src = self.tmp / "S01.mp4"
        self.assertTrue(make_video(src))
        calls = []
        real = run_all.subprocess.run
        run_all.subprocess.run = lambda *a, **k: calls.append(a) or real(*a, **k)
        self.addCleanup(setattr, run_all.subprocess, "run", real)
        out = Path(self.client._chain_frame(src))
        self.assertEqual(out.parent, (self.work / "chain").resolve())
        self.assertGreater(out.stat().st_size, 512)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.client._chain_frame(src), out.as_posix())
        self.assertEqual(len(calls), 1, "同一源视频只提取一次")
        with self.assertRaisesRegex(RuntimeError, "续接源视频不存在"):
            self.client._chain_frame(self.tmp / "nope.mp4")

    def test_prepare_never_reuses_a_stale_output(self):
        req = self.client._prepare(self.graph())
        stale = req["out"]
        stale.write_bytes(b"old" * 400)
        self.client._jobs = {}                         # 同一请求再来一次：tag 相同、目标相同
        req2 = self.client._prepare(self.graph())
        self.assertEqual(req2["out"], stale)
        self.assertFalse(stale.exists(), "已存在的旧产物先清掉，绝不复用")


# ====================================================================== 2. cli 通道

class TelaCliClientTests(UnitBase):
    def setUp(self):
        super().setUp()
        self.work = self.tmp / "tela_work"
        self.calls_log = self.tmp / "calls.jsonl"
        self.mp4, self.png = self.tmp / "m.mp4", self.tmp / "m.png"
        make_video(self.mp4)
        make_png(self.png)
        self.models = self.tmp / "models"
        self.exe = fake_tela_cli(self.tmp / "bin")
        for rel in ("diffusion_models/" + CHECKPOINT, "loras/" + LORA):
            p = self.models / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"weights")
        self.client = run_all.TelaCliClient(self.exe, self.work, timeout_s=30, poll_s=0.05,
                                            models_dir=str(self.models))

    def env(self, **extra):
        return fake_cli_env(self.calls_log, self.mp4, self.png, FAKE_TELA_MODELS=str(self.models),
                            **extra)

    def test_doctor_checks_gpu_arch_files_and_media(self):
        tpl = tela_template()
        with unittest.mock.patch.dict(os.environ, self.env(), clear=False):
            self.client.check_models([tpl])                  # 全都在：通过
            for bad, needle in ((self.env(FAKE_TELA_NO_CUDA="1"), "CUDA 不可用"),):
                with unittest.mock.patch.dict(os.environ, bad, clear=False):
                    with self.assertRaisesRegex(RuntimeError, needle):
                        self.client.check_models([tpl])
        (self.models / "loras" / LORA).unlink()
        with unittest.mock.patch.dict(os.environ, self.env(), clear=False):
            with self.assertRaisesRegex(RuntimeError, "loras/"):
                self.client.check_models([tpl])
        (self.models / "diffusion_models" / CHECKPOINT).unlink()
        with unittest.mock.patch.dict(os.environ, self.env(), clear=False):
            with self.assertRaisesRegex(RuntimeError, CHECKPOINT):
                self.client.check_models([tpl])

    def test_check_models_rejects_weights_in_the_wrong_subdir(self):
        """放错目录不算安装：四个目录合并核对会把 loras/ 里的 checkpoint 当成已装。"""
        tpl = tela_template()
        (self.models / "diffusion_models" / CHECKPOINT).unlink()
        (self.models / "loras" / LORA).unlink()
        (self.models / "loras" / CHECKPOINT).write_bytes(b"weights")
        (self.models / "diffusion_models" / LORA).write_bytes(b"weights")
        with unittest.mock.patch.dict(os.environ, self.env(), clear=False):
            with self.assertRaisesRegex(RuntimeError, "diffusion_models/"):
                self.client.check_models([tpl])

    def test_check_models_blocks_checkpoint_quant_mismatch(self):
        """INT8 权重配 INT4 量化：提交前拦下，不等服务端报错。"""
        tpl = tela_template()
        name = "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors"
        tpl["1"]["inputs"]["quant"] = "dit=w4a8,vae-video-dec=int8"
        (self.models / "diffusion_models" / name).write_bytes(b"weights")
        with unittest.mock.patch.dict(os.environ, self.env(), clear=False):
            with self.assertRaisesRegex(RuntimeError, "成对统一"):
                self.client.check_models([tpl])

    def test_health_runs_version(self):
        with unittest.mock.patch.dict(os.environ, self.env(), clear=False):
            self.assertTrue(self.client.health())
        self.assertEqual(cli_calls(self.calls_log)[0]["argv"], ["--version"])

    def test_submit_builds_render_argv_and_prompt_file(self):
        song = self.tmp / "歌曲 s01.mp3"                 # 非 ASCII 文件名：必须暂存成 ASCII 路径
        song.write_bytes(b"ID3" + bytes(300))
        pic = self.tmp / "pic a.png"                    # ASCII 路径（带空格）：原样透传
        pic.write_bytes(b"\x89PNG" + bytes(600))
        g = run_all.render(tela_template(), dict(VIDEO_MAP, audio_input=AUDIO_MAP),
                           prompt="跳舞 <Picture 1> <Audio 1> 'quote' \"dq\"", seed=336, seconds=3.0,
                           refs=[str(pic)], audio=str(song), fps=24, width=672, height=1184)
        with unittest.mock.patch.dict(os.environ, self.env(), clear=False):
            jid = self.client.submit(g)
            outs = self.client.wait(jid)
        self.assertRegex(jid, r"^1~cli-[0-9a-f]{12}-\d{4}$")
        call = cli_calls(self.calls_log)[0]
        argv = call["argv"]
        self.assertEqual(argv[0], "render")
        self.assertEqual(call["env"]["TELA_MODELS"], str(self.models))
        self.assertEqual(call["env"]["NO_COLOR"], "1")
        self.assertEqual(argv.count("--ref"), 1)
        self.assertTrue(has_pair(argv, "--ref", posix(pic)))
        staged_song = argv[argv.index("--audio") + 1]
        self.assertTrue(staged_song.isascii(), staged_song)
        self.assertEqual(Path(staged_song).parent, (self.work / "in").resolve())   # 外部音频走 --audio 文件
        for flag, value in (("--checkpoint", CHECKPOINT), ("--lora", LORA + ":1.0:fold"),
                            ("--frames", "73"), ("--quant", "dit=int8")):
            self.assertTrue(has_pair(argv, flag, value), f"{flag} {value} 不在 {argv}")
        i = argv.index("--prompt")
        self.assertTrue(argv[i + 1].startswith("@"))
        prompt_file = Path(argv[i + 1][1:])
        self.assertEqual(prompt_file.parent, (self.work / "prompts").resolve())
        self.assertEqual(prompt_file.read_text(encoding="utf-8"),
                         "跳舞 <Picture 1> <Audio 1> 'quote' \"dq\"")
        out = Path(argv[argv.index("-o") + 1])
        self.assertEqual(out.parent, (self.work / "out").resolve())
        self.assertEqual(out.read_bytes(), self.mp4.read_bytes())
        self.assertEqual(Path(self.client.pick_output(outs, "1", kinds=("videos",))["filename"]),
                         out.resolve())
        self.assertIn("tela| clip ready", self.log())                     # tela 的 stderr 进 run.log

    def test_render_failure_is_deterministic_and_reports_stderr(self):
        g = run_all.render(tela_template(), VIDEO_MAP, prompt="p", seed=1, seconds=3.0, refs=[],
                           audio=None, fps=24, width=672, height=1184)
        with unittest.mock.patch.dict(os.environ, self.env(FAKE_TELA_RC="2"), clear=False):
            jid = self.client.submit(g)                 # 渲染失败不是传输失败：submit 正常返回
            with self.assertRaisesRegex(RuntimeError,
                                        r"tela render 退出码 2.*render refused on purpose"):
                self.client.wait(jid)
        with unittest.mock.patch.dict(os.environ, self.env(FAKE_TELA_NO_OUTPUT="1"), clear=False):
            jid = self.client.submit(g)
            with self.assertRaisesRegex(RuntimeError, "没有产出有效文件"):
                self.client.wait(jid)

    def test_unknown_job_and_no_server_side_reclaim(self):
        with self.assertRaisesRegex(RuntimeError, "--retry-failed"):
            self.client.wait("1~cli-deadbeef0000-0001")
        self.assertIsNone(self.client.history("x"))
        self.assertIsNone(self.client.reclaim("x"))

    def test_timeout_kills_the_child(self):
        client = run_all.TelaCliClient(self.exe, self.work, timeout_s=1)
        g = run_all.render(tela_template(), VIDEO_MAP, prompt="p", seed=1, seconds=3.0, refs=[],
                           audio=None, fps=24, width=672, height=1184)
        with unittest.mock.patch.dict(os.environ, self.env(FAKE_TELA_SLEEP="20"), clear=False):
            t0 = time.time()
            with self.assertRaisesRegex(RuntimeError, "tela 超时未结束"):
                client.submit(g)
        self.assertLess(time.time() - t0, 8)

    def test_missing_binary_is_pre_submit_failure(self):
        client = run_all.TelaCliClient(self.tmp / "nope" / "tela", self.work)
        with self.assertRaisesRegex(RuntimeError, "启动 tela 失败"):
            client.health()


# ====================================================================== 3. 端到端

def scene(sid, refs=("reference/a.png", "reference/b.png"), audio=True, **extra):
    sc = {"id": sid, "prompt": f"{sid} body. <Picture 1> <Picture 2>", "seconds": 3.0, "seed": 336,
          "ref_files": list(refs)}
    if audio:
        sc["audio_file"] = "segments/audio/s01.mp3"
    sc.update(extra)
    return sc


CHAIN_MAP = dict(VIDEO_MAP, audio_input=AUDIO_MAP,
                 video_input={"node": "1", "field": "chain_last_frame", "source": "source_video"})
GUIDE_MAP = dict(VIDEO_MAP, video_input={"node": "1", "field": "ref_video_0", "source": "source_video"})
MULTI_GUIDE_MAP = dict(VIDEO_MAP, guide_mode="slots",
                      video_input={"node": "1", "field": "ref_video_0",
                                   "placeholder_field": "ref_video_{i}",
                                   "source": "video_refs"})
AUDIO_VIDEO_MAP = dict(VIDEO_MAP, audio_input=AUDIO_MAP)


class _E2E(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3tela_e2e_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mock = MockTela(MP4_BYTES, PNG_BYTES)
        self.addCleanup(self.mock.close)
        self.workdir = self.root / "tela_work"

    def task(self, name="task", template="tela-video-ref2va.json", refs=2):
        task = make_task(self.root / name)
        write_json(task / "workflow.api.json", tela_template(template))
        (task / "reference").mkdir(parents=True, exist_ok=True)
        for i in range(refs):
            shutil.copyfile(MEDIA_PNG, task / "reference" / f"{'abcdefghi'[i]}.png")
        (task / "segments" / "audio").mkdir(parents=True, exist_ok=True)
        (task / "segments" / "audio" / "s01.mp3").write_bytes(b"ID3" + bytes(300))
        return task

    def policy(self, task, **extra):
        # server 通道只支持 single_pass：启动参数必须带本段真实窗口帧数；
        # 假 serve 不写日志，因此显式指出日志路径（内容为空 = v0.4.31 那种「无分窗记录」的通过口径）。
        log = task / "tela-server.log"
        if not log.exists():
            log.write_text("", encoding="utf-8")
        write_json(task / "execution-policy.json",
                   dict({"tela_transport": "server", "tela_workdir": str(self.workdir),
                         "tela_serve_args": "--window-frames 384 --window-rope global",
                         "tela_server_log": str(log)}, **extra))

    def start(self, task, env=None):
        return subprocess.Popen(
            [sys.executable, "-X", "utf8", "-B", "run_all.py"], cwd=str(task), env=env or runner_env(),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")

    def wait_until(self, cond, timeout=90):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if cond():
                return True
            time.sleep(0.1)
        return False

    def kill_mid_wait(self, task):
        """让 Runner 提交后卡在轮询里，再把它杀掉：留下 submitted 状态。"""
        self.mock.scenario = {"hold": True}
        proc = self.start(task)
        try:
            polled = lambda: len([1 for _, p, _ in self.mock.requests   # noqa: E731
                                  if p.startswith("/v1/videos/")]) >= 3
            self.assertTrue(self.wait_until(polled), "Runner 没有开始轮询")
        finally:
            proc.kill()
            proc.wait(timeout=30)
        self.mock.scenario = {}
        return json.loads((task / ".run_state.json").read_text(encoding="utf-8"))["scene:S01"]

    def assertValidMp4(self, path):
        self.assertTrue(path.is_file() and path.stat().st_size > 512, f"{path} 缺失或过小")
        if FFPROBE:
            r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=codec_type", "-of", "json", str(path)],
                               capture_output=True, text=True)
            self.assertIn('"codec_type": "video"', r.stdout)


class EndToEndServer(_E2E):
    @unittest.skipIf(not HAS_FFMPEG, "ffmpeg 不可用：无法生成可解码视频 / 合并")
    def test_dance_two_segments_with_audio_then_rerun_skips(self):
        task = self.task()
        self.policy(task)
        proj = project([scene("S01"), scene("S02")], self.mock.url,
                       video_map=AUDIO_VIDEO_MAP)
        write_json(task / "project.json", proj)
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        self.assertIn("Tela 通道：server", out)
        self.assertIn("全部完成", out)
        self.assertValidMp4(task / "segments" / "S01.mp4")
        self.assertValidMp4(task / "segments" / "S02.mp4")
        self.assertValidMp4(task / "output" / "merged.mp4")
        posts = self.mock.posts
        self.assertEqual(len(posts), 2)
        a, b = posix(task / "reference" / "a.png"), posix(task / "reference" / "b.png")
        mp3 = posix(task / "segments" / "audio" / "s01.mp3")
        self.assertEqual(posts[0]["refs"], [a, b, mp3])
        self.assertEqual((posts[0]["frames"], posts[0]["width"], posts[0]["height"]), (73, 672, 1184))
        self.assertEqual(posts[0]["seed"], 336)
        self.assertEqual(posts[0]["model"], CHECKPOINT)
        self.assertEqual(posts[1]["refs"], [a, b, mp3])
        self.assertEqual(posts[1]["audio"], "generate")     # 外部音频文件进 refs，由 tela 取代生成的音轨
        log = read_log(task)
        self.assertIn("<Picture 1>=a.png，<Picture 2>=b.png，<Audio 1>=s01.mp3", log)
        self.assertEqual(log.count("S01.mp4 末帧"), 0)
        cap_doc = (task / "workflow-capability.md").read_text(encoding="utf-8")
        self.assertIn("# 能力清单（可直接发给用户）", cap_doc)
        self.assertIn("| 引擎 | Tela 模板（本次预检口径） |", cap_doc)
        # 重跑：产物即完成判据，不再提交
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("跳过已完成"), 2)
        self.assertEqual(len(self.mock.posts), 2)

    @unittest.skipIf(not HAS_FFMPEG, "ffmpeg 不可用")
    def test_motion_transfer_guide_video_is_video1(self):
        task = self.task()
        self.policy(task)
        self.assertTrue(make_video(task / "reference" / "motion_S01.mp4", fps=24, seconds=1.0, audio=True))
        write_json(task / "project.json", project(
            [scene("S01", audio=False, video_ref="reference/motion_S01.mp4")], self.mock.url,
            mode="motion_transfer", video_map=GUIDE_MAP))
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        post = self.mock.posts[0]
        self.assertEqual(len(post["refs"]), 3)
        self.assertEqual(post["refs"][2], posix(task / "guides" / "S01_guide.mp4"))
        self.assertEqual(post["audio"], "generate")   # 模板没改就是 generate：Runner 不替用户改配方
        self.assertIn("<Video 1>=S01_guide.mp4", read_log(task))
        self.assertValidMp4(task / "segments" / "S01.mp4")

    def test_drama_three_pictures_generated_audio(self):
        task = self.task(refs=3)
        self.policy(task)
        write_json(task / "project.json", project(
            [scene("S01", refs=("reference/a.png", "reference/b.png", "reference/c.png"), audio=False)],
            self.mock.url, mode="drama",
            features={"music_sync": False, "dance_choreography": False, "dialogue_lipsync": True}))
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.mock.posts[0]["refs"]), 3)
        self.assertValidMp4(task / "segments" / "S01.mp4")

    def test_asset_image_feeds_the_video_segment(self):
        task = self.task(refs=0)
        self.policy(task)
        shutil.copyfile(MEDIA_PNG, task / "reference" / "x.png")
        write_json(task / "workflow_image.api.json", tela_template("tela-image.json"))
        img_map = {"prompt": {"node": "1", "field": "prompt", "source": "prompt"},
                   "seed": {"node": "1", "field": "seed", "source": "seed"},
                   "width": {"node": "1", "field": "width"}, "height": {"node": "1", "field": "height"},
                   "image_input": {"node": "1", "field": "ref_image_{i}",
                                   "placeholder_field": "ref_image_{i}"},
                   "image_output": {"node": "1"}}
        write_json(task / "project.json", project(
            [scene("S01", refs=(), audio=False, ref_assets=["c1"])], self.mock.url,
            assets=[{"id": "c1", "kind": "character", "prompt": "a dancer", "seed": 7,
                     "refs": ["reference/x.png"]}],
            image_workflow="workflow_image.api.json", image_map=img_map))
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        path, img_body = self.mock.image_posts[0]
        self.assertEqual(path, "/v1/images/edits")
        self.assertEqual((img_body["model"], img_body["frames"]), (CHECKPOINT, 1))
        self.assertEqual((img_body["width"], img_body["height"]), (672, 1184))
        self.assertEqual(img_body["refs"], [posix(task / "reference" / "x.png")])
        out_png = task / "assets" / "character" / "c1.png"
        self.assertEqual(out_png.read_bytes(), PNG_BYTES)
        self.assertEqual([Path(r).name for r in self.mock.posts[0]["refs"]], ["c1.png"])
        self.assertValidMp4(task / "segments" / "S01.mp4")
        self.assertEqual(run_runner(task)[0], 0)       # 资产已落盘：重跑不再打图片接口
        self.assertEqual(len(self.mock.image_posts), 1)

    def test_resume_after_interruption_does_not_resubmit(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project([scene("S01")], self.mock.url,
                                                  video_map=AUDIO_VIDEO_MAP))
        st = self.kill_mid_wait(task)
        self.assertEqual(st["status"], "submitted")
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        self.assertIn("查询 /history 续等：" + st["prompt_id"], out)
        self.assertEqual(len(self.mock.posts), 1, "续跑不得重复提交")
        self.assertValidMp4(task / "segments" / "S01.mp4")

    def test_resume_when_job_is_gone_resubmits(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project([scene("S01")], self.mock.url,
                                                  video_map=AUDIO_VIDEO_MAP))
        self.kill_mid_wait(task)
        self.mock.jobs.clear()                        # tela serve 重启过：任务没了
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        self.assertIn("已不在引擎服务端（服务重启过或被清理），自动重新提交", out)
        self.assertEqual(len(self.mock.posts), 2)
        self.assertValidMp4(task / "segments" / "S01.mp4")

    def test_timeout_then_rerun_reclaims_instead_of_resubmitting(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project([scene("S01")], self.mock.url, timeout_s=2,
                                                  video_map=AUDIO_VIDEO_MAP))
        self.mock.scenario = {"hold": True}
        code, out = run_runner(task)
        self.assertEqual(code, 1)
        self.assertIn("等待 tela 超时", out)
        self.assertIn("无法取消", out)
        self.mock.scenario = {}
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        self.assertIn("仍在引擎服务端", out)
        self.assertIn("续等取回，不重复提交", out)
        self.assertEqual(len(self.mock.posts), 1)

    def test_timeout_cancels_queued_job_then_resubmits(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project([scene("S01")], self.mock.url, timeout_s=2,
                                                  video_map=AUDIO_VIDEO_MAP))
        self.mock.scenario = {"hold": "queued"}
        code, out = run_runner(task)
        self.assertEqual(code, 1)
        self.assertIn("已从 tela 队列删除", out)
        self.assertEqual(self.mock.jobs, {})
        self.mock.scenario = {}
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        self.assertIn("上次超时的任务已不在引擎服务端，自动重新提交", out)
        self.assertEqual(len(self.mock.posts), 2)

    def test_failed_job_interactive_rerun_auto_retries(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project([scene("S01", prompt="boom segment")], self.mock.url,
                                                  video_map=AUDIO_VIDEO_MAP))
        self.mock.scenario = {"fail": {"boom": "CUDA out of memory (mock)"}}
        code, out = run_runner(task)
        self.assertEqual(code, 1)
        self.assertIn("tela 执行出错（vid_0001）：CUDA out of memory (mock)", out)
        st = json.loads((task / ".run_state.json").read_text(encoding="utf-8"))["scene:S01"]
        self.assertEqual(st["status"], "failed")
        self.assertFalse(st.get("pre_submit"), "渲染失败是确定性失败，不能自动重投")
        self.mock.scenario = {}
        # 交互重跑 = 用户重跑意图：不加参数也自动重试
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        self.assertIn("交互运行视为用户重跑意图，自动重试", out)
        self.assertEqual(len(self.mock.posts), 2)
        self.assertValidMp4(task / "segments" / "S01.mp4")

    def test_failed_job_agent_run_requires_retry_failed(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project([scene("S01", prompt="boom segment")], self.mock.url,
                                                  video_map=AUDIO_VIDEO_MAP))
        self.mock.scenario = {"fail": {"boom": "CUDA out of memory (mock)"}}
        code, out = run_runner(task)
        self.assertEqual(code, 1)
        self.mock.scenario = {}
        # agent 代跑（--silent）必须显式 --retry-failed，防止无授权重投
        code, out = run_runner(task, "--silent")
        self.assertEqual(code, 1)
        self.assertIn("确定性错误", out)
        self.assertIn("--retry-failed", out)
        self.assertEqual(len(self.mock.posts), 1)
        code, out = run_runner(task, "--silent", "--retry-failed")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.mock.posts), 2)
        self.assertValidMp4(task / "segments" / "S01.mp4")

    def test_submit_rejected_by_server_is_pre_submit_and_retried(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project([scene("S01")], self.mock.url,
                                                  video_map=AUDIO_VIDEO_MAP))
        self.mock.scenario = {"get_status": 0, "post_status": 400}
        code, out = run_runner(task)
        self.assertEqual(code, 1)
        self.assertIn("HTTP 400", out)
        st = json.loads((task / ".run_state.json").read_text(encoding="utf-8"))["scene:S01"]
        self.assertEqual((st["status"], st.get("pre_submit")), ("failed", True))
        self.mock.scenario = {}
        code, out = run_runner(task)                   # 从没进过队列：不加参数也自动重试
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.mock.posts), 1)

    def test_job_lost_right_after_submit_auto_resubmits_next_run(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project([scene("S01")], self.mock.url,
                                                  video_map=AUDIO_VIDEO_MAP))
        self.mock.scenario = {"drop_after_submit": True}
        code, out = run_runner(task)
        self.assertEqual(code, 1)
        self.assertIn("tela 队列里找不到 vid_0001", out)
        self.mock.scenario = {}
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        self.assertIn("上次的任务已不在引擎服务端，自动重新提交", out)
        self.assertEqual(len(self.mock.posts), 2)

    def test_check_makes_no_requests(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project(
            [scene("S01"), scene("S02", audio=False)],
            self.mock.url, video_map=AUDIO_VIDEO_MAP))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.mock.requests, [])
        self.assertFalse((task / ".run_state.json").exists())
        self.assertFalse((task / "segments" / "S01.mp4").exists())

    def test_missing_checkpoint_stops_before_any_submit(self):
        task = self.task()
        self.policy(task)
        self.mock.models = ["minimax-h3-ref2va-nvfp4.safetensors"]
        write_json(task / "project.json", project([scene("S01")], self.mock.url))
        code, out = run_runner(task)
        self.assertEqual(code, 1)
        self.assertIn("没有安装模板需要的权重", out)
        self.assertIn(CHECKPOINT, out)
        self.assertIn("TELA_SETUP_GUIDE.md", out)
        self.assertEqual(self.mock.posts, [])

    def test_unreachable_server_tells_how_to_start_it(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project([scene("S01")], "http://127.0.0.1:9"))
        code, out = run_runner(task)
        self.assertEqual(code, 1)
        self.assertIn("tela serve 不可达", out)
        self.assertIn("tela_transport 设成 cli", out)

    def test_non_ascii_task_path_is_staged_into_ascii_workdir(self):
        if not str(self.root).isascii():
            self.skipTest("临时目录本身含非 ASCII 字符，无法构造对照")
        task = self.task("冒烟 任务", refs=0)
        self.policy(task)
        ref = task / "参考图" / "角色 一.png"
        ref.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(MEDIA_PNG, ref)
        song = task / "音乐" / "第01段.mp3"
        song.parent.mkdir(parents=True, exist_ok=True)
        song.write_bytes(b"ID3" + bytes(300))
        write_json(task / "project.json", project(
            [scene("S01", refs=("参考图/角色 一.png",), audio=False, audio_file="音乐/第01段.mp3")],
            self.mock.url, video_map=AUDIO_VIDEO_MAP))
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        refs = self.mock.posts[0]["refs"]
        self.assertEqual(len(refs), 2)
        for r in refs:
            self.assertTrue(r.isascii(), r)
            self.assertEqual(Path(r).resolve().parent, (self.workdir / "in").resolve(), r)
        self.assertValidMp4(task / "segments" / "S01.mp4")
        self.assertIn("<Picture 1>=角色 一.png", read_log(task))

    def test_second_segment_fails_halfway_leaves_first_done(self):
        task = self.task()
        self.policy(task)
        write_json(task / "project.json", project(
            [scene("S01"), scene("S02", prompt="boom segment", audio=False)], self.mock.url,
            video_map=AUDIO_VIDEO_MAP))
        self.mock.scenario = {"fail": {"boom": "mock failure"}}
        code, out = run_runner(task)
        self.assertEqual(code, 1)
        self.assertTrue((task / "segments" / "S01.mp4").is_file())
        self.assertFalse((task / "segments" / "S02.mp4").exists())
        self.assertFalse((task / "output" / "merged.mp4").exists())
        self.mock.scenario = {}
        code, out = run_runner(task, "--retry-failed")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("跳过已完成"), 1)
        self.assertEqual(len(self.mock.posts), 3)


class EndToEndPreflight(_E2E):
    """预检拦截：一次收集、不发请求。"""

    def check_fails(self, proj, *needles, template="tela-video-ref2va.json"):
        task = self.task(template=template)
        self.policy(task)
        write_json(task / "project.json", proj)
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertTrue("预检失败" in out or "流水线中止" in out, out)
        for n in needles:
            self.assertIn(n, out)
        self.assertEqual(self.mock.requests, [])
        return task

    def proj(self, scenes, **extra):
        extra.setdefault("video_map", AUDIO_VIDEO_MAP)
        return project(scenes, self.mock.url, **extra)

    def test_seconds_without_grid_transform(self):
        p = self.proj([scene("S01")])
        p["video_map"]["seconds"] = {"node": "1", "field": "frames", "source": "seconds"}
        self.check_fails(p, "帧数必须是 17k+5 网格值", "实际 3.0")

    def test_size_not_multiple_of_32(self):
        p = self.proj([scene("S01")])
        p["output"]["align"] = 16
        self.check_fails(p, "height=1200 必须是 32 的正倍数", "align=32")

    def test_too_many_pictures(self):
        self.check_fails(self.proj([scene("S01", refs=tuple(f"reference/{c}.png" for c in "abcdefghi"))]),
                         "模板只接住 8 张", "9 张参考图")

    def test_unsupported_input_extensions(self):
        task = self.task()
        (task / "reference" / "a.tif").write_bytes(b"x")
        (task / "segments" / "audio" / "s01.m4b").write_bytes(b"x")
        self.policy(task)
        write_json(task / "project.json", self.proj(
            [scene("S01", refs=("reference/a.tif",), audio=False, audio_file="segments/audio/s01.m4b")]))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn(".tif Tela 不认", out)
        self.assertIn(".m4b Tela 不认", out)
        self.assertEqual(self.mock.requests, [])

    def test_legacy_chain_field_is_rejected(self):
        self.check_fails(self.proj([dict(scene("S01", video_ref="segments/S02.mp4"), video_map=CHAIN_MAP),
                                    scene("S02", audio=False)]),
                         "chain_last_frame")

    def test_video_input_not_caught_by_template(self):
        self.check_fails(self.proj([scene("S01", video_ref="segments/S00.mp4")]), "但模板没有接住")

    def test_legacy_chain_with_guide_is_rejected(self):
        task = self.task()
        tpl = tela_template()
        tpl["1"]["inputs"]["ref_video_0"] = "reference/motion.mp4"     # 模板自带引导视频
        write_json(task / "workflow.api.json", tpl)
        self.policy(task)
        write_json(task / "project.json", self.proj(
            [scene("S01", video_ref="segments/S00.mp4", video_map=CHAIN_MAP)]))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("chain_last_frame", out)

    def test_two_guide_videos_fill_two_slots(self):
        """Ref2VA 多引导视频：段级 video_refs 两个文件 → ref_video_0 / ref_video_1。

        模板能接住多个槽，但 Tela 的一次请求只接受一个引导视频（实测 0.4.31 报
        `request accepts at most one guide video`），提交时会把多段参考拼成一条 guide。"""
        task = self.task()
        self.policy(task)
        (task / "reference").mkdir(exist_ok=True)
        for name in ("motion_a.mp4", "motion_b.mp4"):
            (task / "reference" / name).write_bytes(b"\x00" * 600)
        vmap = dict(VIDEO_MAP, video_input={
            "node": "1", "field": "ref_video_0",
            "placeholder_field": "ref_video_{i}", "source": "video_refs"})
        sc = scene("S01", audio=False, seconds=3.0,
                   video_refs=["reference/motion_a.mp4", "reference/motion_b.mp4"],
                   video_map=vmap)
        write_json(task / "project.json", self.proj([sc]))
        code, out = run_runner(task, "--check")
        # 两个引导视频应被 4 个模板槽接住：不得报“互斥”或“模板没有接住”
        self.assertNotIn("只能指向 ref_video_*", out)
        self.assertNotIn("模板没有接住", out)

    def test_guide_text_collapses_extra_video_numbers(self):
        """多段参考拼成一条 guide 后，`<Video 2..N>` 归一到 `<Video 1>`（同一条片的不同时段）。"""
        txt = "<Video 1> 前半段动作、<Video 2> 后半段动作，<Video 3> 收尾"
        self.assertEqual(
            run_all.tela_guide_text(txt, 3),
            "<Video 1> 前半段动作、<Video 1> 后半段动作，<Video 1> 收尾")
        # 单 guide 不动原文；`<Picture N>` 也不许被误伤
        self.assertEqual(run_all.tela_guide_text(txt, 1), txt)
        self.assertEqual(run_all.tela_guide_text("<Picture 2>", 4), "<Picture 2>")

    def test_merge_guide_videos_without_ffmpeg_fails_loudly(self):
        """拼接需要 ffmpeg：PATH 里没有就报错，绝不静默只送第一段。"""
        with unittest.mock.patch.object(run_all.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "ffmpeg"):
                run_all.merge_guide_videos(["/a.mp4", "/b.mp4"], "/tmp/guide.mp4")

    @unittest.skipUnless(HAS_FFMPEG, "需要 ffmpeg")
    def test_prepare_guide_trim_and_skip_match_segment(self):
        """归一要等价于 VHS_LoadVideo 的 frame_load_cap / skip_first_frames：
        多段拼完再裁到本段帧数，跳过开头的秒数。"""
        d = Path(tempfile.mkdtemp(prefix="h3norm_"))
        self.addCleanup(shutil.rmtree, d, True)
        a, b = d / "a.mp4", d / "b.mp4"
        self.assertTrue(make_video(a, seconds=2.0, audio=True))
        self.assertTrue(make_video(b, seconds=2.0, audio=True))
        guide = run_all.prepare_guide([a, b], d / "g.mp4", frames=73,
                                      width=672, height=1184, skip_s=0.25)
        fps, n, has_audio = run_all.tela_probe_video(guide)
        self.assertEqual(n, 73, "guide 没有裁到本段的 73 帧")
        self.assertTrue(has_audio)
        # 单段 2s、跳过 1s → 只剩 1s（24 帧）
        guide2 = run_all.prepare_guide([a], d / "g2.mp4", frames=24, skip_s=1.0)
        self.assertEqual(run_all.tela_probe_video(guide2)[1], 24)


        """两段都带音轨 → 拼出来的 guide 也要有音轨（动作迁移段用 audio=forced 吃原音）。"""
        d = Path(tempfile.mkdtemp(prefix="h3merge_"))
        self.addCleanup(shutil.rmtree, d, True)
        a, b = d / "a.mp4", d / "b.mp4"
        self.assertTrue(make_video(a, seconds=1.0, audio=True))
        self.assertTrue(make_video(b, seconds=1.0, audio=True))
        out = run_all.merge_guide_videos([a, b], d / "guide.mp4")
        fps, n, has_audio = run_all.tela_probe_video(out)
        self.assertTrue(has_audio, "guide 的音轨被丢了")
        self.assertGreaterEqual(n or 0, 48)          # 2×1s @24fps

    @unittest.skipUnless(HAS_FFMPEG, "需要 ffmpeg")
    def test_merge_guide_videos_rejects_mixed_audio(self):
        """一段有一段的没有 → 报错，不允许静默丢掉某一段的声。"""
        d = Path(tempfile.mkdtemp(prefix="h3merge_"))
        self.addCleanup(shutil.rmtree, d, True)
        a, b = d / "a.mp4", d / "b.mp4"
        self.assertTrue(make_video(a, seconds=1.0, audio=True))
        self.assertTrue(make_video(b, seconds=1.0, audio=False))
        with self.assertRaisesRegex(RuntimeError, "音轨不一致"):
            run_all.merge_guide_videos([a, b], d / "guide.mp4")

    def test_audio_mode_conflicts(self):
        task = self.task()
        tpl = tela_template()
        tpl["1"]["inputs"]["audio"] = "none"
        write_json(task / "workflow.api.json", tpl)
        self.policy(task)
        write_json(task / "project.json", self.proj([scene("S01")]))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("模板 audio=none", out)

        tpl["1"]["inputs"]["audio"] = "forced"
        write_json(task / "workflow.api.json", tpl)
        write_json(task / "project.json", self.proj([scene("S01", audio=False)]))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("audio=forced 需要 <Video 1> 的音轨", out)

    def test_lcm_without_lora(self):
        task = self.task()
        tpl = tela_template()
        tpl["1"]["inputs"]["lora"] = []
        write_json(task / "workflow.api.json", tpl)
        self.policy(task)
        write_json(task / "project.json", self.proj([scene("S01", audio=False)]))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("6 步 lcm 必须配蒸馏 LoRA", out)

    def test_lora_fold_is_legal_on_int8(self):
        """官方 Tela：INT8/BF16 的默认 LoRA 模式是 :fold，不是 :branch。"""
        task = self.task()
        tpl = tela_template()
        tpl["1"]["inputs"]["lora"] = [LORA + ":1.0:fold"]
        write_json(task / "workflow.api.json", tpl)
        self.policy(task)
        write_json(task / "project.json", self.proj([scene("S01", audio=False)]))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 0, out)
        self.assertNotIn("只能用 :branch 或 :ref", out)

    def test_lora_fold_is_rejected_on_nvfp4(self):
        task = self.task()
        tpl = tela_template()
        tpl["1"]["inputs"]["checkpoint"] = "minimax-h3-ref2va-nvfp4.safetensors"
        tpl["1"]["inputs"]["quant"] = "dit=nvfp4a8,vae-video-dec=int8"
        tpl["1"]["inputs"]["lora"] = [LORA + ":1.0:fold"]
        write_json(task / "workflow.api.json", tpl)
        self.policy(task)
        write_json(task / "project.json", self.proj([scene("S01", audio=False)]))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("INT4/NVFP4", out)

    def test_pins_need_one_index_per_picture(self):
        task = self.task()
        tpl = tela_template()
        tpl["1"]["inputs"]["pins"] = "0"
        write_json(task / "workflow.api.json", tpl)
        self.policy(task)
        write_json(task / "project.json", self.proj([scene("S01", audio=False)]))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("pins 给了 1 个帧号，但本段有 2 张参考图", out)

    def test_first_last_frame_exclusive_with_pictures(self):
        task = self.task()
        tpl = tela_template()
        tpl["1"]["inputs"]["first_frame"] = "reference/a.png"
        write_json(task / "workflow.api.json", tpl)
        self.policy(task)
        write_json(task / "project.json", self.proj([scene("S01", audio=False)]))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("first_frame / last_frame 不能与参考图", out)

    def test_guide_video_must_be_24_fps(self):
        task = self.task()
        if not make_video(task / "reference" / "motion_30.mp4", fps=30, seconds=1.0, audio=True):
            self.skipTest("ffmpeg 不可用，无法造 30 fps 引导视频")
        self.policy(task)
        write_json(task / "project.json", self.proj(
            [scene("S01", audio=False, video_ref="reference/motion_30.mp4")],
            mode="motion_transfer", video_map=GUIDE_MAP))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("引导视频是 30 fps", out)
        self.assertIn("Tela 要求 24 fps", out)

    def test_guide_without_sound_cannot_feed_forced_audio(self):
        task = self.task()
        if not make_video(task / "reference" / "silent.mp4", fps=24, seconds=1.0, audio=False):
            self.skipTest("ffmpeg 不可用")
        tpl = tela_template()
        tpl["1"]["inputs"]["audio"] = "forced"
        write_json(task / "workflow.api.json", tpl)
        self.policy(task)
        write_json(task / "project.json", self.proj(
            [scene("S01", audio=False, video_ref="reference/silent.mp4")],
            mode="motion_transfer", video_map=GUIDE_MAP))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("没有音轨", out)

    def test_engine_and_template_must_match(self):
        task = self.task()
        self.policy(task)
        p = self.proj([scene("S01", audio=False)])
        p["engine"] = "comfyui"                        # 显式锁定错误引擎：模板却是 Tela
        write_json(task / "project.json", p)
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("workflow.api.json 是 Tela 模板，但 engine=comfyui", out)
        self.assertIn("engine=tela", out)
        write_json(task / "workflow.api.json", {       # engine=tela 却给 ComfyUI 图
            "1": {"class_type": "LoadImage", "inputs": {"image": "a.png"}},
            "2": {"class_type": "SaveVideo", "inputs": {"video": ["1", 0]}}})
        p["video_map"] = {"prompt": {"node": "1", "field": "image"}, "video_output": {"node": "2"}}
        p["engine"] = "tela"
        write_json(task / "project.json", p)
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("不是 Tela 模板", out)
        self.assertEqual(self.mock.requests, [])

    def test_unknown_engine_and_cli_override(self):
        task = self.task()
        self.policy(task)
        p = self.proj([scene("S01", audio=False)])
        p["engine"] = "x"
        write_json(task / "project.json", p)
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 1, out)
        self.assertIn("只能是 comfyui / tela", out)
        p["engine"] = "tela"
        write_json(task / "project.json", p)
        code, out = run_runner(task, "--check", "--engine", "comfyui")
        self.assertEqual(code, 1, out)
        self.assertIn("不得运行时切换引擎", out)
        code, out = run_runner(task, "--check", "--engine", "tela")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.mock.requests, [])

    def test_longer_guide_only_warns(self):
        task = self.task()
        if not make_video(task / "reference" / "long.mp4", fps=24, seconds=4.0, audio=True):
            self.skipTest("ffmpeg 不可用")
        self.policy(task)
        write_json(task / "project.json", self.proj(
            [scene("S01", audio=False, video_ref="reference/long.mp4")],
            mode="motion_transfer", video_map=GUIDE_MAP))
        code, out = run_runner(task, "--check")
        self.assertEqual(code, 0, out)
        self.assertIn("只按它开头的 73 帧做动作", out)


class EndToEndCli(_E2E):
    def setUp(self):
        super().setUp()
        self.exe = fake_tela_cli(self.root / "bin")
        self.calls_log = self.root / "calls.jsonl"
        self.models = self.root / "models"
        for rel in ("diffusion_models/" + CHECKPOINT, "loras/" + LORA):
            p = self.models / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"weights")
        # 完整的进程环境 + 假 tela 的控制变量（少了关闭自举的标记，Runner 会在任务目录里建 .venv）
        self.env = runner_env(**fake_cli_env(
            self.calls_log, MEDIA_MP4, MEDIA_PNG, FAKE_TELA_MODELS=str(self.models)))

    def renders(self):
        return [c for c in cli_calls(self.calls_log) if c["argv"][:1] == ["render"]]

    def test_cli_transport_runs_and_logs_stderr(self):
        task = self.task()
        self.policy(task, tela_transport="cli", tela_bin=str(self.exe), tela_models=str(self.models))
        write_json(task / "project.json", project([scene("S01")], "http://127.0.0.1:9",
                                                  video_map=AUDIO_VIDEO_MAP))
        code, out = run_runner(task, env=self.env)
        self.assertEqual(code, 0, out)
        self.assertIn("Tela 通道：cli", out)
        self.assertIn("tela| clip ready", read_log(task))
        self.assertValidMp4(task / "segments" / "S01.mp4")
        self.assertEqual(self.mock.requests, [], "cli 通道不碰 HTTP")
        self.assertEqual(len([c for c in cli_calls(self.calls_log) if c["argv"][:2] == ["doctor", "--json"]]), 1)
        self.assertEqual(len(self.renders()), 1)
        call = self.renders()[0]
        argv = call["argv"]
        self.assertTrue(has_pair(argv, "--window-frames", "73"), argv)   # 3 s → 73 帧，不再固定 384
        self.assertTrue(has_pair(argv, "--window-rope", "global"), argv)
        self.assertEqual(argv.count("--ref"), 2)          # 两张参考图；外部音频走 --audio
        self.assertTrue(has_pair(argv, "--ref", posix(task / "reference" / "a.png")))
        self.assertTrue(has_pair(argv, "--audio", posix(task / "segments" / "audio" / "s01.mp3")))
        self.assertEqual(call["env"]["TELA_MODELS"], str(self.models))

    def test_cli_render_failure_interactive_rerun_auto_retries(self):
        task = self.task()
        self.policy(task, tela_transport="cli", tela_bin=str(self.exe), tela_models=str(self.models))
        write_json(task / "project.json", project([scene("S01")], "http://127.0.0.1:9",
                                                  video_map=AUDIO_VIDEO_MAP))
        code, out = run_runner(task, env=dict(self.env, FAKE_TELA_RC="3"))
        self.assertEqual(code, 1)
        self.assertIn("tela render 退出码 3", out)
        code, out = run_runner(task, env=self.env)
        self.assertEqual(code, 0, out)
        self.assertIn("交互运行视为用户重跑意图，自动重试", out)
        self.assertEqual(len(self.renders()), 2)
        self.assertValidMp4(task / "segments" / "S01.mp4")

    def test_cli_transport_without_binary_fails_with_guidance(self):
        task = self.task()
        (self.root / "empty_path").mkdir()
        self.policy(task, tela_transport="cli", tela_bin="", tela_models="")
        write_json(task / "project.json", project([scene("S01")], "http://127.0.0.1:9"))
        env = dict(runner_env(), PATH=str(self.root / "empty_path"))
        code, out = run_runner(task, env=env)
        self.assertEqual(code, 1, out)
        self.assertIn("找不到 tela 可执行文件", out)
        self.assertIn("TELA_BIN", out)


class EndToEndExampleThroughBuild(_E2E):
    """包内示例配置 → build.py → run_all.py（假 tela serve）一路跑通。"""

    def test_motion_transfer_example(self):
        if not HAS_FFMPEG:
            self.skipTest("ffmpeg 不可用：造不出 24 fps 引导视频")
        cfg = json.loads((REPO / "tests" / "fixtures" / "build-config" / "build-config.tela-motion-transfer.example.json")
                         .read_text(encoding="utf-8"))
        task = make_task(self.root / "example_task")
        (task / "task").mkdir()
        (task / "reference").mkdir()
        (task / "prompts").mkdir()
        shutil.copy2(REPO / "templates" / "build.py", task / "task" / "build.py")
        for name in ("char_left.png", "char_right.png"):
            shutil.copyfile(MEDIA_PNG, task / "reference" / name)
        for n, sid in enumerate(("S01", "S02"), 1):
            self.assertTrue(make_video(task / "reference" / f"motion_{sid}.mp4", fps=24, seconds=1.0,
                                       audio=True))
            (task / "prompts" / f"seg{n:02d}.md").write_text(
                f"# {sid}\n## 中文设计稿\n- 说明\n\n## H3 BODY (English only)\n"
                f"integrated_multimodal_description:\n"
                f"{sid}: the dancers from <Picture 1> and <Picture 2> follow the motion of <Video 1>.\n",
                encoding="utf-8")
        write_json(task / "task" / "build-config.json", cfg)
        # Build gate 2 runs tela_env.py check: give it a fake tela + fake models so
        # the e2e fixture exercises the gate instead of failing on a missing install.
        fake_exe = fake_tela_cli(self.root / "bin")
        models = self.root / "models"
        for rel in ("diffusion_models/" + CHECKPOINT, "loras/" + LORA,
                    "text_encoders/qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors",
                    "vae/minimax_h3_video_vae_int8_convrot.safetensors",
                    "vae/minimax_h3_audio_vae_fp32.safetensors"):
            p = models / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"weights")
        calls_log = self.root / "build_calls.jsonl"
        build_env = runner_env(
            H3_SKILLPACK_ROOT=str(REPO),
            **fake_cli_env(calls_log, MEDIA_MP4, MEDIA_PNG,
                           FAKE_TELA_MODELS=str(models), TELA_BIN=str(fake_exe)))
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", "task/build.py"], cwd=str(task),
                           env=build_env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("BUILD OK", r.stdout)
        self.assertIn("BUILD OK", r.stdout)
        proj = json.loads((task / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(proj["engine"], "tela")
        # gate 2 must have run against the fake doctor (not silently skipped)
        self.assertIn("tela_env.py check", r.stdout)
        self.assertTrue(all(s["video_workflow"] == "workflow_guide.api.json" for s in proj["scenes"]))
        guide_tpl = json.loads((task / "workflow_guide.api.json").read_text(encoding="utf-8"))
        self.assertEqual(guide_tpl["1"]["inputs"]["audio"], "forced")      # set_inputs 只改了这一份
        base_tpl = json.loads((task / "workflow.api.json").read_text(encoding="utf-8"))
        self.assertEqual(base_tpl["1"]["inputs"]["audio"], "generate")
        policy = json.loads((task / "execution-policy.json").read_text(encoding="utf-8"))
        self.assertEqual((policy["tela_base_url"], policy["tela_transport"]),
                         ("http://127.0.0.1:8791", "cli"))
        # 构建期按真实段长生成窗口参数，不再固定 384 帧。
        # 14.5s × 24fps = 348 帧，按 17j+5 网格向上取整：21×17+5 = 362（0.27.6 起向上取整）。
        self.assertEqual(policy["tela_serve_args"], "--window-frames 362 --window-rope global")
        # 假 serve 不写日志：显式给日志路径，内容为空 = 无分窗记录（单次采样口径）
        (task / "tela-server.log").write_text("", encoding="utf-8")
        policy["tela_server_log"] = str(task / "tela-server.log")
        # build 现在默认 cli（免常驻）；这个用例专门验 serve 通道，所以显式切回 server
        policy["tela_transport"] = "server"
        write_json(task / "execution-policy.json", policy)
        # Runner：project.server 是示例里的 8791，用 --base-url 指到假服务
        code, out = run_runner(task, "--base-url", self.mock.url)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.mock.posts), 2)
        for i, sid in enumerate(("S01", "S02")):
            post = self.mock.posts[i]
            self.assertEqual([Path(x).name for x in post["refs"]],
                             ["char_left.png", "char_right.png", f"{sid}_guide.mp4"])
            self.assertEqual(post["audio"], "forced")
            self.assertValidMp4(task / "segments" / f"{sid}.mp4")


class EndToEndMultiGuide(_E2E):
    """0.4.36+ 单请求多引导视频：多条直送、按槽上限硬拦。"""

    def _task_with_guides(self, n, audio="none"):
        task = self.task(refs=1)
        self.mock.version = "0.5.4"
        wf = json.loads((task / "workflow.api.json").read_text(encoding="utf-8"))
        wf["1"]["inputs"]["audio"] = audio
        write_json(task / "workflow.api.json", wf)
        guides = []
        for i in range(n):
            p = task / "reference" / f"m{i}.mp4"
            self.assertTrue(make_video(p, fps=24, seconds=2.0, audio=True), "造不出参考视频")
            guides.append(str(p.relative_to(task)).replace("\\", "/"))
        self.policy(task)
        write_json(task / "project.json", project(
            [scene("S01", refs=("reference/a.png",), audio=False, video_refs=guides)],
            self.mock.url, mode="motion_transfer", video_map=MULTI_GUIDE_MAP))
        return task

    @unittest.skipIf(not HAS_FFMPEG, "ffmpeg 不可用：无法生成可解码视频")
    def test_two_guides_are_sent_as_two_videos(self):
        task = self._task_with_guides(2)
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        post = self.mock.posts[0]
        self.assertEqual([Path(x).name for x in post["refs"]],
                         ["a.png", "S01_guide1.mp4", "S01_guide2.mp4"])
        log = read_log(task)
        self.assertIn("Tela 0.5.4 支持单请求多引导视频", log)
        self.assertIn("<Video 1>=S01_guide1.mp4，<Video 2>=S01_guide2.mp4", log)
        self.assertValidMp4(task / "segments" / "S01.mp4")

    @unittest.skipIf(not HAS_FFMPEG, "ffmpeg 不可用：无法生成可解码视频")
    def test_multiple_guides_without_mode_fails(self):
        # 默认 single：多条参考不拼接、不静默丢，直接报错要求只留一条
        task = self._task_with_guides(2)
        p = task / "project.json"
        proj = json.loads(p.read_text(encoding="utf-8"))
        m = dict(MULTI_GUIDE_MAP)
        m.pop("guide_mode", None)
        proj["scenes"][0]["video_map"] = m
        write_json(p, proj)
        code, out = run_runner(task)
        self.assertNotEqual(code, 0, out)
        self.assertIn("单条参考只允许 1 条", out)

    @unittest.skipIf(not HAS_FFMPEG, "ffmpeg 不可用：无法生成可解码视频")
    def test_explicit_concat_within_12s(self):
        # 显式 concat 且合计 ≤12 s 才允许拼成一条
        task = self._task_with_guides(2)
        p = task / "project.json"
        proj = json.loads(p.read_text(encoding="utf-8"))
        m = dict(MULTI_GUIDE_MAP)
        m["guide_mode"] = "concat"
        proj["scenes"][0]["video_map"] = m
        write_json(p, proj)
        code, out = run_runner(task)
        self.assertEqual(code, 0, out)
        post = self.mock.posts[0]
        self.assertEqual([Path(x).name for x in post["refs"]], ["a.png", "S01_guide.mp4"])
        self.assertIn("guide_mode=concat（显式）", read_log(task))

    @unittest.skipIf(not HAS_FFMPEG, "ffmpeg 不可用：无法生成可解码视频")
    def test_more_guides_than_slots_fails_loudly(self):
        task = self._task_with_guides(5)
        code, out = run_runner(task)
        self.assertNotEqual(code, 0, out)
        self.assertIn("只有 4 个 ref_video 槽", out)
        self.assertEqual(self.mock.posts, [])          # 提交前就拦，不烧显卡


class CapabilityReportTests(unittest.TestCase):
    """能力清单不能因为模板没声明 image_slots 就崩。"""

    def test_tela_without_image_slots_writes_report(self):
        old_base = run_all.BASE
        with tempfile.TemporaryDirectory() as td:
            run_all.BASE = Path(td)
            try:
                cfg = {
                    "capabilities": {},
                    "scenes": [{"id": "S01"}],
                    "video_map": {"audio_input": {}},
                    "output": {},
                }
                run_all.write_capability_report(cfg, {}, (672, 1184), engine="tela", graph=None)
                text = (Path(td) / "workflow-capability.md").read_text(encoding="utf-8")
            finally:
                run_all.BASE = old_base
        self.assertIn("Tela 模板未声明参考图槽数", text)
        self.assertNotIn("ref_image_0..-1", text)


if __name__ == "__main__":
    unittest.main()

