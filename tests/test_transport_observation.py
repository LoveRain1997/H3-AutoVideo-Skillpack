"""Transport evidence contracts without engines, network or GPU."""
import copy
import hashlib
import importlib.util
import json
import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("runner_transport_test", REPO / "runner/run_all.py")
runner = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = runner
spec.loader.exec_module(runner)


class TransportEvidenceTests(unittest.TestCase):
    def test_cli_order_and_private_paths(self):
        args = ["render", "--window-frames", "651", "--quant", "dit=nvfp4",
                "--quant", "text=int8", "--knots", "1,0.5,0", "--lora", "pika:1:branch",
                "--ref", "private.png", "--audio", "private.wav", "--prompt", "@private.txt",
                "--first-frame", "private-start.png", "-o", "private.mp4"]
        client = SimpleNamespace(_version="0.5.4")
        runner.record_transport(client, "1~cli-job", "tela_cli", args,
                                process_seconds=12, exit_code=0, observed_windows=None, expected_windows=1)
        record = client._last_transport_evidence
        self.assertEqual(record["request_sha256"], hashlib.sha256(json.dumps(args).encode()).hexdigest())
        self.assertEqual([r["field"] for r in record["parameters"]["fields"]],
                         ["window_frames", "quant", "quant", "knots", "lora"])
        self.assertNotIn("private", json.dumps(record))
        self.assertIsNone(record["windows"]["observed_in_process_log"])
        self.assertIsNone(record["peak_vram"])

    def test_http_preserves_actual_options(self):
        body = {"model": "model.safetensors", "prompt": "private prompt", "refs": ["private.png"],
                "options": ["knots=1,0.5,0", "lora=pika:1:branch", "unknown=private"],
                "audio": "forced"}
        client = SimpleNamespace()
        runner.record_transport(client, "1~server", "tela_server", body)
        record = client._last_transport_evidence
        self.assertEqual(record["hash_scope"], "http_json_body")
        self.assertEqual([r["field"] for r in record["parameters"]["fields"]],
                         ["model", "knots", "lora", "audio"])
        self.assertNotIn("private", json.dumps(record))
        self.assertNotIn("steps", [r["field"] for r in record["parameters"]["fields"]])

    def test_cf_body_digest_does_not_duplicate_graph(self):
        body = {"prompt": {"1": {"inputs": {"text": "private"}}}, "client_id": "local-id"}
        client = SimpleNamespace()
        runner.record_transport(client, "cf-job", "comfyui", body)
        record = client._last_transport_evidence
        self.assertEqual(record["request_sha256"], hashlib.sha256(json.dumps(body).encode()).hexdigest())
        self.assertEqual(record["parameters"]["fields"], [])
        self.assertNotIn("private", json.dumps(record))

    def test_probe_preserves_source_and_does_not_infer_gpu_use(self):
        probe = runner.runtime_probe_projection("tela_server_health", {"version": "0.5.4", "gpu": "GPU",
                                                                       "models": {"path": "private"}})
        self.assertEqual(probe["reported"], {"version": "0.5.4", "gpu": {"name": "GPU"}})
        self.assertEqual(probe["scope"], "cached_preflight_report_not_job_device_usage")
        cf = runner.runtime_probe_projection("cf_system_stats", {"devices": [{"name": "GPU", "vram_free": 123}],
                                                                   "system": {"comfyui_version": "example"}})
        self.assertEqual(cf["reported"]["devices"], [{"name": "GPU", "vram_free": 123}])

    def test_request_identity_and_copy(self):
        client = SimpleNamespace()
        runner.record_transport(client, "job-A", "tela_server", {"steps": 6})
        recipe = {}
        runner.attach_transport(recipe, client, "job-B")
        self.assertEqual(recipe, {})
        runner.attach_transport(recipe, client, "job-A")
        self.assertIn("transport_observation", recipe)
        client._last_transport_evidence["parameters"]["fields"].clear()
        self.assertEqual(recipe["transport_observation"]["parameters"]["fields"][0]["value"], 6)

    def test_observation_failure_clears_stale_record(self):
        client = SimpleNamespace(_last_transport_evidence={"request_id": "old"})
        runner.record_transport(client, "new", "tela_cli", ["render", "--steps"])
        self.assertIsNone(client._last_transport_evidence)


if __name__ == "__main__":
    unittest.main()
