"""Run 隔离与「改参数不再跳过旧视频」的回归测试。

规格：《H3 生成工程系统改造方案》P0-3 / P0-4 / §八「历史不覆盖」——
  1. 改了有效配置（模型 / LoRA / 采样 / 提示词 / 参考图）必须重新生成，
     旧产物**归档**而不是留在原地被当成这次的结果（更不能要求用户手删）。
  2. 每次改配置产生独立 Run（runs/<引擎>-<配置指纹>/），旧 Run 的产物保留。
  3. CF 与 Tela 的产物各归各的 Run，不互相覆盖。
  4. 段级参数（参数账本 Job 层）落到该段自己的工作流副本，互不影响。
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "runner") not in sys.path:
    sys.path.insert(0, str(REPO / "runner"))


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


runner = load("runner_runs", REPO / "runner" / "run_all.py")


class FakeClient:
    """最小可用的引擎客户端：提交 → 等 → 取产物。"""

    def __init__(self):
        self.submits = 0

    def submit(self, graph):
        self.submits += 1
        return f"pid-{self.submits}"

    def object_info(self):
        return {}

    def wait(self, pid):
        return {"outputs": {}}

    def pick_output(self, outs, node, kinds=("videos",)):
        return {"node": node}

    def download(self, info, target, kind="videos"):
        Path(target).write_bytes(b"0" * 4096)


class RunIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self._orig = (runner.BASE, runner.STATE_FILE, runner.LOG_FILE)
        runner.BASE = self.root
        runner.STATE_FILE = self.root / ".run_state.json"
        runner.LOG_FILE = self.root / "run.log"
        runner.cfg_defaults = {}

    def tearDown(self):
        runner.BASE, runner.STATE_FILE, runner.LOG_FILE = self._orig
        self.tmp.cleanup()

    # -------------------------------------------------- Run 标识

    def test_run_id_is_stable_for_the_same_config(self):
        cfg = {"scenes": [{"id": "S01"}], "defaults": {"seed": 336}}
        self.assertEqual(runner.compute_run_id("comfyui", cfg),
                         runner.compute_run_id("comfyui", cfg))

    def test_run_id_changes_with_config_and_engine(self):
        cfg = {"scenes": [{"id": "S01"}]}
        other = {"scenes": [{"id": "S01", "prompt": "x"}]}
        self.assertNotEqual(runner.compute_run_id("comfyui", cfg),
                            runner.compute_run_id("comfyui", other))
        self.assertNotEqual(runner.compute_run_id("comfyui", cfg),
                            runner.compute_run_id("tela", cfg))

    def test_run_id_carries_the_engine_prefix(self):
        cfg = {"scenes": []}
        self.assertTrue(runner.compute_run_id("tela", cfg).startswith("tela-"))

    # -------------------------------------------------- 产物归档与挂载

    def test_archive_moves_the_old_product_into_its_run_dir(self):
        target = self.root / "segments" / "S01.mp4"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"0" * 4096)
        dst = runner.archive_product(target, "comfyui-aaaaaaaa")
        self.assertIsNotNone(dst)
        self.assertFalse(target.exists())
        self.assertTrue(dst.is_file())
        self.assertIn("runs", dst.parts)

    def test_link_into_run_keeps_the_canonical_product(self):
        target = self.root / "segments" / "S01.mp4"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"0" * 4096)
        dst = runner.link_into_run(target, "comfyui-aaaaaaaa")
        self.assertIsNotNone(dst)
        self.assertTrue(target.is_file())
        self.assertTrue(dst.is_file())

    # -------------------------------------------------- 改参数不再跳过

    def _run_one(self, fingerprint, state, target):
        client = FakeClient()
        runner.run_one("scene:S01", graph={"1": {"class_type": "SaveVideo", "inputs": {}}},
                       mapping={"video_output": {"node": "1"}}, client=client,
                       state=state, fingerprint=fingerprint, target=target,
                       prompt="p", seed=1, seconds=1, refs=[], kinds=("videos",),
                       node_key="video_output", run_id="comfyui-bbbbbbbb")
        return client

    def test_changed_fingerprint_regenerates_instead_of_skipping(self):
        state = runner.State()
        target = self.root / "segments" / "S01.mp4"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"1" * 4096)
        state.set("scene:S01", "old-fingerprint", "completed",
                  file=str(target), run_id="comfyui-oldoldold")
        client = self._run_one("new-fingerprint", state, target)
        self.assertEqual(client.submits, 1, "配置变了却跳过了重新生成")
        archived = self.root / "runs" / "comfyui-oldoldold" / "segments" / "S01.mp4"
        self.assertTrue(archived.is_file(), "旧产物没有归档到旧 Run 目录")

    def test_same_fingerprint_still_skips(self):
        state = runner.State()
        target = self.root / "segments" / "S01.mp4"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"1" * 4096)
        state.set("scene:S01", "same", "completed", file=str(target), run_id="comfyui-samesame")
        client = self._run_one("same", state, target)
        self.assertEqual(client.submits, 0, "配置没变却重复提交了")

    def test_legacy_state_without_fingerprint_is_not_treated_as_changed(self):
        state = runner.State()
        target = self.root / "segments" / "S01.mp4"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"1" * 4096)
        state.data["scene:S01"] = {"status": "completed", "file": str(target)}
        client = self._run_one("whatever", state, target)
        self.assertEqual(client.submits, 0)


class SceneParameterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_parameters_are_written_into_the_scene_graph(self):
        g = {"169": {"class_type": "LoraLoaderModelOnly",
                     "inputs": {"lora_name": "a.safetensors", "strength_model": 0.8}}}
        changed = runner.apply_scene_parameters(g, {
            "lora.pika.strength": {"value": 0.5,
                                   "mapping": {"node": "169", "field": "strength_model"}}}, "S09")
        self.assertEqual(changed, ["169.strength_model"])
        self.assertEqual(g["169"]["inputs"]["strength_model"], 0.5)

    def test_unknown_node_is_refused(self):
        g = {"169": {"class_type": "LoraLoaderModelOnly", "inputs": {}}}
        with self.assertRaises(RuntimeError):
            runner.apply_scene_parameters(g, {
                "x": {"value": 1, "mapping": {"node": "999", "field": "strength_model"}}}, "S09")

    def test_unknown_field_is_refused(self):
        g = {"169": {"class_type": "LoraLoaderModelOnly", "inputs": {}}}
        with self.assertRaises(RuntimeError):
            runner.apply_scene_parameters(g, {
                "x": {"value": 1, "mapping": {"node": "169", "field": "nope"}}}, "S09")

    def test_scene_param_hash_changes_with_parameters(self):
        a = {"id": "S01", "parameters": {"x": {"value": 1, "mapping": {"node": "1", "field": "a"}}}}
        b = {"id": "S01", "parameters": {"x": {"value": 2, "mapping": {"node": "1", "field": "a"}}}}
        self.assertNotEqual(runner.scene_param_hash(a), runner.scene_param_hash(b))
        self.assertIsNone(runner.scene_param_hash({"id": "S01"}))


if __name__ == "__main__":
    unittest.main()
