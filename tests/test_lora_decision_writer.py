# -*- coding: utf-8 -*-
"""LoRA 决策 → 写入闭环回归（metadata / decision 授权门 / 适配器 / 回读）。

夹具说明见 tests/fixtures/lora/README.md：节点结构按 LoraManager 公开 schema 构造，
真实插件导出样本仍需在装有插件的实例上复核。
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
FIX = REPO / "tests" / "fixtures" / "lora"
TOOL = TOOLS / "add_lora.py"
sys.path.insert(0, str(TOOLS))
import lora_decision as ld  # noqa: E402
import lora_metadata as lm  # noqa: E402


def run(args):
    return subprocess.run([sys.executable] + [str(a) for a in args],
                          capture_output=True, text=True)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def candidate(**over):
    c = {
        "id": "DANCE-minimax-h3",
        "lora_file": "DANCE-minimax-h3.safetensors",
        "meta_file": "DANCE-minimax-h3.metadata.json",
        "sha256": None,
        "base_model": "Wan Video",
        "purpose": "dance motion",
        "trigger_words": ["dance_motion", "h3_dance"],
        "recommendation": {"model_strength": 0.8, "clip_strength": 0.7, "source": "usage_tips"},
        "decision": "enable",
        "final_strength": 0.8,
        "final_clip_strength": 0.7,
        "user_confirmed": True,
    }
    c.update(over)
    return c


class Tmp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def decision(self, candidates, status="approved", version=2, source_dir=None):
        doc = {"status": status,
               "source_dir": str(FIX) if source_dir is None else str(source_dir),
               "candidates": candidates, "notes": ""}
        if version is not None:
            doc["schema_version"] = version
        path = self.root / "lora_decision.json"
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def stub(self, *names):
        """在临时目录造 LoRA 文件，供"正式链必须核对真实文件"的用例使用。"""
        for name in names:
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"stub")
        return self.root

    def workflow(self, name, mutate=None):
        doc = load(FIX / name)
        if mutate:
            mutate(doc)
        path = self.root / name
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return path


class TestMetadata(Tmp):
    def test_usage_tips_beats_description(self):
        meta = lm.read_lora("DANCE-minimax-h3.safetensors", FIX)
        self.assertEqual(meta.status, "ok")
        rec = meta.recommendation
        self.assertEqual(rec["source"], "usage_tips")
        self.assertEqual(rec["model_strength"], 0.8)
        self.assertEqual(rec["strength_range"], [0.5, 1.0])
        self.assertEqual(rec["clip_strength"], 0.7)
        self.assertEqual(rec["clip_skip"], 2)
        self.assertEqual(meta.base_model, "Wan Video")
        self.assertEqual(meta.trigger_words, ["dance_motion", "h3_dance"])

    def test_description_fallback_when_no_usage_tips(self):
        meta = lm.read_lora("Plain-no-tips.safetensors", FIX)
        self.assertEqual(meta.status, "ok")
        rec = meta.recommendation
        self.assertEqual(rec["source"], "model_description")
        self.assertEqual(rec["strength_range"], [0.6, 0.9])
        self.assertEqual(rec["model_strength"], 0.75)
        self.assertEqual(meta.trigger_words, [])

    def test_corrupt_metadata_reports_unknown(self):
        meta = lm.read_lora("Broken.safetensors", FIX)
        self.assertEqual(meta.status, "unknown")
        self.assertTrue(any(e.startswith("META_CORRUPT") for e in meta.errors), meta.errors)
        self.assertEqual(meta.recommendation, {})

    def test_missing_metadata_reports_unknown(self):
        meta = lm.read_lora("no-such-lora.safetensors", FIX)
        self.assertEqual(meta.status, "unknown")
        self.assertIn("META_MISSING", meta.errors[0])

    def test_no_fabricated_strength_without_evidence(self):
        (self.root / "Empty.safetensors").write_bytes(b"stub")
        (self.root / "Empty.metadata.json").write_text(
            json.dumps({"civitai": {"baseModel": "SDXL"}}), encoding="utf-8")
        meta = lm.read_lora("Empty.safetensors", self.root)
        self.assertEqual(meta.status, "ok")
        self.assertEqual(meta.recommendation, {})
        self.assertIsNone(meta.recommendation.get("model_strength"))

    def test_sidecar_metadata_root(self):
        side = self.root / "meta-root"
        side.mkdir()
        (side / "DANCE-minimax-h3.metadata.json").write_text(
            (FIX / "DANCE-minimax-h3.metadata.json").read_text(encoding="utf-8"),
            encoding="utf-8")
        loras = self.root / "loras"
        loras.mkdir()
        (loras / "DANCE-minimax-h3.safetensors").write_bytes(b"stub")
        meta = lm.read_lora("DANCE-minimax-h3.safetensors", loras, side)
        self.assertEqual(meta.status, "ok")
        self.assertIn("meta-root", meta.meta_file)

    def test_workflow_json_is_not_metadata(self):
        (self.root / "W.safetensors").write_bytes(b"stub")
        (self.root / "W.json").write_text(
            json.dumps({"nodes": [], "links": []}), encoding="utf-8")
        meta = lm.read_lora("W.safetensors", self.root)
        self.assertEqual(meta.status, "unknown")
        self.assertIn("META_IS_WORKFLOW", meta.errors[0])

    def test_empty_json_object_is_unknown(self):
        (self.root / "E.safetensors").write_bytes(b"stub")
        (self.root / "E.metadata.json").write_text("{}", encoding="utf-8")
        meta = lm.read_lora("E.safetensors", self.root)
        self.assertEqual(meta.status, "unknown")
        self.assertIn("META_EMPTY", meta.errors[0])

    def test_partial_usage_tips_still_falls_back_for_strength(self):
        (self.root / "P.safetensors").write_bytes(b"stub")
        (self.root / "P.metadata.json").write_text(json.dumps({
            "usage_tips": json.dumps({"clip_strength": 0.6}),
            "modelDescription": "推荐强度 0.4-0.9，适合写实人像。"}), encoding="utf-8")
        meta = lm.read_lora("P.safetensors", self.root)
        self.assertEqual(meta.status, "ok")
        rec = meta.recommendation
        self.assertEqual(rec["clip_strength"], 0.6)
        self.assertEqual(rec["strength_range"], [0.4, 0.9], "缺模型强度时应回落描述")
        self.assertIn("model_description", rec["source"])
        self.assertTrue(meta.facets["strength"])
        self.assertTrue(meta.facets["clip"])

    def test_cli_exit_codes(self):
        self.assertEqual(run([TOOLS / "lora_metadata.py", "DANCE-minimax-h3.safetensors",
                              "--loras-dir", FIX]).returncode, 0)
        self.assertEqual(run([TOOLS / "lora_metadata.py", "Broken.safetensors",
                              "--loras-dir", FIX]).returncode, 1)


class TestDecisionGate(Tmp):
    def problems(self, cands, **kw):
        return ld.validate(ld.load_decision(self.decision(cands, **kw)))

    def codes(self, cands, **kw):
        return {p.code for p in self.problems(cands, **kw)}

    def test_pending_status_rejected(self):
        self.assertIn("DECISION_NOT_APPROVED", self.codes([candidate()], status="pending_review"))

    def test_unconfirmed_rejected(self):
        self.assertIn("DECISION_UNCONFIRMED", self.codes([candidate(user_confirmed=False)]))

    def test_pending_decision_rejected(self):
        self.assertIn("DECISION_PENDING", self.codes([candidate(decision="pending")]))

    def test_text_strength_rejected(self):
        self.assertIn("DECISION_STRENGTH_NOT_NUMERIC", self.codes([candidate(final_strength="0.3-0.8")]))

    def test_file_identity_required(self):
        self.assertIn("DECISION_FILE_IDENTITY_MISSING", self.codes([candidate(lora_file="")]))

    def test_file_must_exist_when_loras_dir_given(self):
        dec = ld.load_decision(self.decision([candidate(lora_file="ghost.safetensors")]))
        codes = {p.code for p in ld.validate(dec, FIX)}
        self.assertIn("DECISION_FILE_NOT_FOUND", codes)

    def test_hash_mismatch(self):
        dec = ld.load_decision(self.decision([candidate(sha256="0" * 64)]))
        codes = {p.code for p in ld.validate(dec, FIX)}
        self.assertIn("DECISION_HASH_MISMATCH", codes)

    def test_legacy_without_file_identity_rejected(self):
        dec = ld.load_decision(self.decision([candidate(lora_file=None)], version=None))
        codes = {p.code for p in ld.validate(dec)}
        self.assertIn("DECISION_FILE_IDENTITY_MISSING", codes)

    def test_legacy_with_file_identity_accepted(self):
        dec = ld.load_decision(self.decision([candidate()], version=None))
        self.assertEqual(ld.validate(dec), [])
        self.assertEqual(len(dec.requests()), 1)

    def test_future_schema_rejected(self):
        self.assertIn("DECISION_SCHEMA_UNSUPPORTED", self.codes([candidate()], version=3))

    def test_disable_entry_not_written(self):
        dec = ld.load_decision(self.decision([candidate(decision="disable")]))
        self.assertEqual(dec.requests(), [])

    # ---- 正式写入链必须核对真实文件（P1-1）----

    def test_strict_needs_a_dir_at_all(self):
        dec = ld.load_decision(self.decision([candidate()], source_dir=""))
        codes = {p.code for p in ld.validate(dec, require_files=True)}
        self.assertIn("DECISION_MODEL_DIR_MISSING", codes)

    def test_strict_resolves_source_dir(self):
        dec = ld.load_decision(self.decision([candidate()]))     # source_dir=FIX
        self.assertEqual(ld.validate(dec, require_files=True), [])

    def test_strict_rejects_missing_file(self):
        self.stub("other.safetensors")
        dec = ld.load_decision(self.decision(
            [candidate(lora_file="ghost.safetensors")], source_dir=self.root))
        codes = {p.code for p in ld.validate(dec, require_files=True)}
        self.assertIn("DECISION_FILE_NOT_FOUND", codes)

    def test_strict_rejects_hash_mismatch(self):
        self.stub("real.safetensors")
        dec = ld.load_decision(self.decision(
            [candidate(lora_file="real.safetensors", sha256="0" * 64)], source_dir=self.root))
        codes = {p.code for p in ld.validate(dec, require_files=True)}
        self.assertIn("DECISION_HASH_MISMATCH", codes)

    def test_strict_rejects_path_escape(self):
        dec = ld.load_decision(self.decision(
            [candidate(lora_file="../escape.safetensors")]))
        codes = {p.code for p in ld.validate(dec, require_files=True)}
        self.assertIn("DECISION_PATH_ESCAPE", codes)

    def test_cli_require_files_flag(self):
        dec = self.decision([candidate()], source_dir="")
        self.assertEqual(run([TOOLS / "lora_decision.py", dec, "--require-files"]).returncode, 1)
        self.assertEqual(run([TOOLS / "lora_decision.py", dec]).returncode, 0)

    def test_writer_refuses_without_any_dir(self):
        dec = self.decision([candidate()], source_dir="")
        wf = self.root / "wf.json"
        wf.write_text((FIX / "loramanager-loader.api.json").read_text(encoding="utf-8"),
                      encoding="utf-8")
        r = run([TOOL, wf, "--decision", dec, "--out", self.root / "o.json"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("DECISION_MODEL_DIR_MISSING", r.stdout)

    def test_cli_rejects_pending(self):
        path = self.decision([candidate()], status="pending_review")
        r = run([TOOLS / "lora_decision.py", "check", path])
        self.assertEqual(r.returncode, 1)
        self.assertIn("DECISION_NOT_APPROVED", r.stdout)


class TestWriter(Tmp):
    def write(self, wf_name, decision, *extra, node=None):
        out = self.root / "out.json"
        args = [TOOL, FIX / wf_name, "--decision", decision, "--out", out]
        if node:
            args += ["--node", node]
        args += list(extra)
        return run(args), out

    def test_loader_writes_model_and_clip_and_keeps_unknown_fields(self):
        dec = self.decision([candidate()])
        r, out = self.write("loramanager-loader.api.json", dec)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        node = load(out)["2"]
        items = node["inputs"]["loras"]
        self.assertIsInstance(items, list, "原图是数组序列化，写回必须还是数组")
        self.assertEqual(len(items), 3)
        first = items[0]
        self.assertEqual(first["name"], "illustrious_all_rated_v1")
        self.assertTrue(first["active"])
        inactive = items[1]
        self.assertEqual(inactive["name"], "748cm_illu")
        self.assertFalse(inactive["active"])
        self.assertEqual(inactive["lbw"], {"preset": "block-a"})
        self.assertEqual(inactive["curve"], {"enabled": False})
        new = items[2]
        self.assertEqual(new["name"], "DANCE-minimax-h3",
                         "LoraManager 列表里的名字不带扩展名")
        self.assertEqual(new["strength"], 0.8)
        self.assertEqual(new["clipStrength"], 0.7)
        self.assertTrue(new["active"])
        for key in ("expanded", "selected", "locked"):
            self.assertIn(key, new, f"新条目要跟住真机 UI 字段 {key}")
        self.assertNotIn("lbw", new, "新条目不能继承别人的分块配置")
        self.assertEqual(
            node["inputs"]["text"],
            "<lora:illustrious_all_rated_v1:0.6> <lora:748cm_illu:0.6> "
            "<lora:DANCE-minimax-h3:0.8:0.7>")

    def test_disable_entry_is_not_loaded(self):
        dec = self.decision([candidate(decision="disable")])
        r, out = self.write("loramanager-loader.api.json", dec)
        self.assertEqual(r.returncode, 1)
        self.assertIn("DECISION_NO_ENABLED", r.stdout)
        self.assertFalse(out.exists())

    def test_duplicate_updates_instead_of_appending(self):
        # 夹具条目名不带扩展名，决策里带 .safetensors：必须按同一文件更新
        self.stub("748cm_illu.safetensors")
        dec = self.decision([candidate(lora_file="748cm_illu.safetensors",
                                       final_strength=0.4, final_clip_strength=0.4)],
                            source_dir=self.root)
        r, out = self.write("loramanager-loader.api.json", dec)
        self.assertEqual(r.returncode, 0, r.stdout)
        items = load(out)["2"]["inputs"]["loras"]
        self.assertEqual(len(items), 2)
        hit = [x for x in items if x["name"] == "748cm_illu"][0]
        self.assertEqual(hit["strength"], 0.4)
        self.assertEqual(hit["clipStrength"], 0.4)
        self.assertTrue(hit["active"], "决策 enable 应把原禁用行重新启用")

    def test_same_name_different_path_is_ambiguous(self):
        loras = self.root / "loras"
        (loras / "sub").mkdir(parents=True)
        (loras / "illustrious_all_rated_v1.safetensors").write_bytes(b"a")
        (loras / "sub" / "illustrious_all_rated_v1.safetensors").write_bytes(b"b")
        dec = self.decision([candidate(lora_file="sub/illustrious_all_rated_v1.safetensors")])
        r, _ = self.write("loramanager-loader.api.json", dec, "--loras-dir", loras)
        self.assertEqual(r.returncode, 1)
        self.assertIn("DUPLICATE_AMBIGUOUS", r.stdout)

    def test_stacker_writes_and_leaves_loader_untouched(self):
        dec = self.decision([candidate()])
        r, out = self.write("loramanager-stacker.api.json", dec, node="10")
        self.assertEqual(r.returncode, 0, r.stdout)
        g = load(out)
        stack = g["10"]["inputs"]["loras"]
        self.assertIsInstance(stack, list)
        self.assertEqual([i["name"] for i in stack],
                         ["stack-base", "DANCE-minimax-h3"])
        self.assertEqual(g["11"]["inputs"]["loras"], [])

    def test_stacker_multi_consumer_refused(self):
        dec = self.decision([candidate()])

        def mutate(doc):
            doc["13"] = {"class_type": "Lora Loader (LoraManager)",
                         "inputs": {"model": ["10", 0], "loras": "[]"}}

        wf = self.workflow("loramanager-stacker.api.json", mutate)
        out = self.root / "out.json"
        r = run([TOOL, wf, "--decision", dec, "--out", out, "--node", "10"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("STACK_MULTI_CONSUMER", r.stdout)

    def test_stacker_wrong_consumer_refused(self):
        dec = self.decision([candidate()])
        doc = load(FIX / "loramanager-stacker.api.json")
        doc["11"] = {"class_type": "SaveVideo", "inputs": {"images": ["10", 0]}}
        wf = self.root / "wrong.json"
        wf.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        r = run([TOOL, wf, "--decision", dec, "--out", self.root / "o.json", "--node", "10"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("STACK_WRONG_CONSUMER", r.stdout)

    def test_wanvideo_applies_model_strength(self):
        dec = self.decision([candidate(final_clip_strength=None, final_strength=0.6)])
        r, out = self.write("wanvideo-select.api.json", dec, node="20")
        self.assertEqual(r.returncode, 0, r.stdout)
        items = load(out)["20"]["inputs"]["loras"]
        self.assertEqual(items[-1]["name"], "DANCE-minimax-h3")
        self.assertEqual(items[-1]["strength"], 0.6)
        self.assertEqual(items[-1]["clipStrength"], 0.6)

    def test_wanvideo_rejects_clip_strength(self):
        dec = self.decision([candidate(final_clip_strength=0.3, final_strength=0.6)])
        r, _ = self.write("wanvideo-select.api.json", dec, node="20")
        self.assertEqual(r.returncode, 1)
        self.assertIn("TARGET_NO_CLIP", r.stdout)

    def test_text_loader_is_recognised_but_refused(self):
        dec = self.decision([candidate()])
        doc = load(FIX / "loramanager-loader.api.json")
        doc["2"]["class_type"] = "LoRA Text Loader (LoraManager)"
        wf = self.root / "text.json"
        wf.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        r = run([TOOL, wf, "--decision", dec, "--out", self.root / "o.json", "--node", "2"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("TARGET_UNSUPPORTED", r.stdout)

    def test_multiple_targets_require_node(self):
        dec = self.decision([candidate()])
        r, _ = self.write("loramanager-stacker.api.json", dec)
        self.assertEqual(r.returncode, 1)
        self.assertIn("MULTI_TARGET", r.stdout)

    def test_unreachable_target_refused(self):
        dec = self.decision([candidate()])

        def mutate(doc):
            doc["12"] = {"class_type": "SaveVideo", "inputs": {}}

        wf = self.workflow("loramanager-stacker.api.json", mutate)
        r = run([TOOL, wf, "--decision", dec, "--out", self.root / "o.json", "--node", "11"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("TARGET_UNREACHABLE", r.stdout)

    def test_manual_mode_requires_explicit_flag(self):
        r = run([TOOL, FIX / "loramanager-loader.api.json", "--lora", "x.safetensors",
                 "--out", self.root / "o.json"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("DECISION_GATE", r.stdout)

    def test_decision_and_manual_lora_conflict(self):
        dec = self.decision([candidate()])
        r = run([TOOL, FIX / "loramanager-loader.api.json", "--decision", dec,
                 "--manual", "--lora", "x.safetensors", "--out", self.root / "o.json"])
        self.assertEqual(r.returncode, 2)

    def test_dry_run_writes_nothing(self):
        dec = self.decision([candidate()])
        out = self.root / "never.json"
        r = run([TOOL, FIX / "loramanager-loader.api.json", "--decision", dec,
                 "--out", out, "--dry-run"])
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertFalse(out.exists())

    def test_trigger_words_are_reported_not_injected(self):
        dec = self.decision([candidate()])

        def mutate(doc):
            doc["4"] = {"class_type": "CLIPTextEncode",
                        "inputs": {"text": "dance_motion, slow camera", "clip": ["1", 1]}}

        wf = self.workflow("loramanager-loader.api.json", mutate)
        out = self.root / "o.json"
        r = run([TOOL, wf, "--decision", dec, "--out", out, "--node", "2"])
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("触发词已在提示词中：dance_motion", r.stdout)
        self.assertIn("h3_dance", r.stdout)
        g = load(out)
        self.assertEqual(g["4"]["inputs"]["text"], "dance_motion, slow camera")

    def test_json_output_is_machine_readable(self):
        dec = self.decision([candidate()])
        out = self.root / "o.json"
        r = run([TOOL, FIX / "loramanager-loader.api.json", "--decision", dec,
                 "--out", out, "--json"])
        payload = json.loads(r.stdout)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["node"], "2")

    def test_v3_value_wrapper_shape_is_preserved(self):
        dec = self.decision([candidate()])
        r, out = self.write("loramanager-loader-v3.api.json", dec)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        raw = load(out)["2"]["inputs"]["loras"]
        self.assertIsInstance(raw, dict)
        self.assertIn("__value__", raw)
        names = [i["name"] for i in raw["__value__"]]
        self.assertEqual(names, ["ppw_v7_Animv4", "DANCE-minimax-h3"])

    def test_prompt_text_is_never_rewritten_as_lora_syntax(self):
        dec = self.decision([candidate()])

        def mutate(doc):
            doc["2"]["inputs"]["text"] = "a photo, <lora:illustrious_all_rated_v1:0.6>"

        wf = self.workflow("loramanager-loader.api.json", mutate)
        out = self.root / "o.json"
        r = run([TOOL, wf, "--decision", dec, "--out", out, "--node", "2"])
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("不是纯 LoRA 语法", r.stdout)
        self.assertEqual(load(out)["2"]["inputs"]["text"],
                         "a photo, <lora:illustrious_all_rated_v1:0.6>")
        self.assertEqual(len(load(out)["2"]["inputs"]["loras"]), 3)

    def test_text_syntax_follows_updated_strength(self):
        self.stub("748cm_illu.safetensors")
        dec = self.decision([candidate(lora_file="748cm_illu.safetensors",
                                       final_strength=0.35, final_clip_strength=0.35)],
                            source_dir=self.root)
        r, out = self.write("loramanager-loader.api.json", dec)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(
            load(out)["2"]["inputs"]["text"],
            "<lora:illustrious_all_rated_v1:0.6> <lora:748cm_illu:0.35>")

    def test_save_image_loramanager_counts_as_output(self):
        self.stub("illustrious_all_rated_v1.safetensors")
        dec = self.decision([candidate(lora_file="illustrious_all_rated_v1.safetensors",
                                       final_strength=0.6, final_clip_strength=0.6)],
                            source_dir=self.root)
        r, out = self.write("loramanager-save-image.api.json", dec)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        g = load(out)
        self.assertEqual(len(g["2"]["inputs"]["loras"]), 1,
                         "同一文件按扩展名无关判重，不应追加第二条")

    def test_clip_null_follows_model_strength_on_update(self):
        """已有条目 clip≠strength，决策给 null：最终两者必须相等（P1-2）。"""
        def mutate(doc):
            item = doc["2"]["inputs"]["loras"][1]        # 748cm_illu
            item["strength"] = 0.8
            item["clipStrength"] = 0.3
            item["active"] = True

        self.stub("748cm_illu.safetensors")
        wf = self.workflow("loramanager-loader.api.json", mutate)
        dec = self.decision([candidate(lora_file="748cm_illu.safetensors",
                                       final_strength=0.5, final_clip_strength=None)],
                            source_dir=self.root)
        out = self.root / "clip.json"
        r = run([TOOL, wf, "--decision", dec, "--out", out, "--node", "2"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        hit = [x for x in load(out)["2"]["inputs"]["loras"] if x["name"] == "748cm_illu"][0]
        self.assertEqual(hit["strength"], 0.5)
        self.assertEqual(hit["clipStrength"], 0.5, "clip=null 必须跟随模型强度，不能留旧值")

    def test_empty_text_is_initialised_from_list(self):
        def mutate(doc):
            doc["2"]["inputs"]["text"] = ""

        self.stub("748cm_illu.safetensors")
        wf = self.workflow("loramanager-loader.api.json", mutate)
        dec = self.decision([candidate(lora_file="748cm_illu.safetensors",
                                       final_strength=0.5, final_clip_strength=0.5)],
                            source_dir=self.root)
        out = self.root / "emptytext.json"
        r = run([TOOL, wf, "--decision", dec, "--out", out, "--node", "2"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = load(out)["2"]["inputs"]["text"]
        self.assertIn("<lora:illustrious_all_rated_v1:0.6>", text)
        self.assertIn("<lora:748cm_illu:0.5>", text)

    def test_clip_null_follows_model_strength_rgthree(self):
        """rgthree 已有槽位同理：clip=null 必须把 strengthTwo 拉回模型强度。"""
        g = {"1": {"class_type": "Power Lora Loader (rgthree)", "inputs": {
                "model": ["9", 0],
                "lora_1": {"on": True, "lora": "DANCE-minimax-h3.safetensors",
                           "strength": 0.8, "strengthTwo": 0.3}}},
             "2": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}}}
        wf = self.root / "rg.json"
        wf.write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
        dec = self.decision([candidate(final_strength=0.5, final_clip_strength=None)])
        out = self.root / "rg.out.json"
        r = run([TOOL, wf, "--decision", dec, "--out", out, "--node", "1"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        slot = load(out)["1"]["inputs"]["lora_1"]
        self.assertEqual(slot["strength"], 0.5)
        self.assertEqual(slot["strengthTwo"], 0.5)

    def test_widget_shift_blocks_write_instead_of_dropping_loras(self):
        """老工作流把 LoRA 列表存到了别的字段：宁可不写，也不能覆盖原列表。"""
        dec = self.decision([candidate()])

        def mutate(doc):
            inputs = doc["2"]["inputs"]
            inputs["__lm_autocomplete_meta_text"] = inputs.pop("loras")
            inputs["loras"] = []

        wf = self.workflow("loramanager-loader.api.json", mutate)
        r = run([TOOL, wf, "--decision", dec, "--out", self.root / "o.json", "--node", "2"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("TARGET_SCHEMA_AMBIGUOUS", r.stdout)
        self.assertFalse((self.root / "o.json").exists())


if __name__ == "__main__":
    unittest.main()
