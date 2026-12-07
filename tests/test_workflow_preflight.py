# -*- coding: utf-8 -*-
"""Regression: workflow preflight trio (verify / png / sanitize), no ComfyUI needed.

Covers the P0 contract from references/workflow-preflight-contract.md:
structure checks, activity grading, COMBO layered matching (suggest, never
rewrite), model-file matching against a temp models dir, PNG tEXt/iTXt/zTXt
recovery, and the sanitize auto-vs-confirm split.
"""
import json
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
sys.path.insert(0, str(TOOLS))
import read_comfy_png as png  # noqa: E402
import sanitize_workflow as sw  # noqa: E402
import verify_workflow_inputs as vw  # noqa: E402

VERIFY = TOOLS / "verify_workflow_inputs.py"
PNG_TOOL = TOOLS / "read_comfy_png.py"
SANITIZE = TOOLS / "sanitize_workflow.py"


def write_json(path: Path, obj) -> Path:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run(args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable] + [str(a) for a in args],
                          capture_output=True, text=True)


def codes(issues) -> set:
    return {i.code for i in issues}


class Tmp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class TestStructure(Tmp):
    def graph(self, **extra):
        g = {"1": {"class_type": "LoadImage", "inputs": {"image": "example.png"}},
             "2": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}}}
        g.update(extra)
        return g

    def test_clean_graph_reports_clean_and_exit_0(self):
        p = write_json(self.root / "ok.api.json", self.graph())
        issues, _ = vw.check(p)
        self.assertEqual(issues, [])
        r = run([VERIFY, p])
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(r.stdout.startswith("CLEAN:"), r.stdout)

    def test_no_output_node(self):
        g = {"1": {"class_type": "LoadImage", "inputs": {"image": "example.png"}}}
        issues, _ = vw.check(write_json(self.root / "noout.json", g))
        self.assertIn("NO_OUTPUT", codes(issues))

    def test_virtual_node_residue(self):
        g = self.graph(**{"9": {"class_type": "Note", "inputs": {"text": "hi"}}})
        issues, _ = vw.check(write_json(self.root / "note.json", g))
        self.assertIn("VIRTUAL_NODE", codes(issues))

    def test_dangling_reference(self):
        g = self.graph(**{"2": {"class_type": "SaveVideo", "inputs": {"images": ["404", 0]}}})
        issues, _ = vw.check(write_json(self.root / "dangling.json", g))
        self.assertIn("DANGLING_REF", codes(issues))

    def test_orphan_load_is_error_without_ui(self):
        g = self.graph(**{"3": {"class_type": "LoadAudio", "inputs": {"audio": "x.wav"}}})
        issues, _ = vw.check(write_json(self.root / "orphan.json", g))
        orphan = [i for i in issues if i.code == "ORPHAN_INPUT"]
        self.assertEqual(len(orphan), 1)
        self.assertEqual(orphan[0].severity, vw.ERROR)

    def test_orphan_downgraded_when_ui_marks_bypass(self):
        g = self.graph(**{"3": {"class_type": "LoadAudio", "inputs": {"audio": "x.wav"}}})
        wf = write_json(self.root / "orphan.api.json", g)
        ui = write_json(self.root / "orphan.ui.json", {"nodes": [{"id": 3, "mode": 4}], "links": []})
        issues, _ = vw.check(wf, ui_path=ui)
        orphan = [i for i in issues if i.code == "ORPHAN_INPUT"]
        self.assertEqual(orphan[0].severity, vw.WARNING)
        self.assertIn("BYPASSED", orphan[0].location)

    def test_map_node_missing_and_type_mismatch(self):
        g = self.graph()
        wf = write_json(self.root / "map.api.json", g)
        proj = write_json(self.root / "project.json", {"video_map": {
            "image_input": {"node": "2"},            # 存在但类型不符
            "audio_input": {"node": "77"},           # 不存在
        }})
        issues, _ = vw.check(wf, map_path=proj)
        self.assertIn("MAP_TYPE_MISMATCH", codes(issues))
        self.assertIn("MAP_NODE_MISSING", codes(issues))

    def test_not_api_graph_exit_2(self):
        p = write_json(self.root / "ui.json", {"nodes": [], "links": []})
        r = run([VERIFY, p])
        self.assertEqual(r.returncode, 2, r.stdout)


class TestCombo(Tmp):
    OBJECT_INFO = {"KSampler": {"input": {"required": {
        "sampler_name": [["euler", "dpmpp_2m"]],
        "seed": ["INT", {}],
    }}}}

    def check_value(self, value, options=None):
        graph = {"1": {"class_type": "KSampler", "inputs": {"sampler_name": value, "seed": 1}},
                 "2": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}}}
        ctx = vw.Context(graph=graph)
        ctx.object_info = {"KSampler": {"input": {"required": {
            "sampler_name": [options or ["euler", "dpmpp_2m"]], "seed": ["INT", {}]}}}}
        vw.check_combos(ctx, {"1": "ACTIVE", "2": "ACTIVE"})
        return ctx.issues

    def test_exact_passes_silently(self):
        self.assertEqual(self.check_value("dpmpp_2m"), [])

    def test_case_difference_is_info_only(self):
        issues = self.check_value("DPMPP_2M")
        self.assertEqual(codes(issues), {"COMBO_SUGGESTION"})
        self.assertEqual(issues[0].severity, vw.INFO)

    def test_exact_and_ambiguous_and_single_candidate(self):
        self.assertEqual(self.check_value("dpmpp_2m", ["euler", "dpmpp_2m"]), [])
        amb = self.check_value("dpmpp", ["euler", "dpmpp_2m", "dpmpp_3m_sde"])
        self.assertEqual(codes(amb), {"COMBO_AMBIGUOUS"})
        self.assertEqual(amb[0].severity, vw.WARNING)
        amb2 = self.check_value("euler_a", ["euler", "euler_ancestral"])
        self.assertIn("COMBO_AMBIGUOUS", codes(amb2))

    def test_single_substring_candidate(self):
        issues = self.check_value("dpmpp_2m_s", ["euler", "dpmpp_2m"])
        self.assertEqual(codes(issues), {"COMBO_SUGGESTION"})
        self.assertEqual(issues[0].severity, vw.WARNING)
        self.assertIn("不改值", issues[0].hint)

    def test_invalid_value_no_candidate(self):
        issues = self.check_value("zzz")
        self.assertEqual(codes(issues), {"COMBO_INVALID"})
        self.assertEqual(issues[0].severity, vw.ERROR)

    def test_control_word_residue(self):
        graph = {"1": {"class_type": "KSampler", "inputs": {"seed": "fixed"}},
                 "2": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}}}
        ctx = vw.Context(graph=graph)
        ctx.object_info = self.OBJECT_INFO
        vw.check_combos(ctx, {"1": "ACTIVE", "2": "ACTIVE"})
        self.assertIn("CONTROL_WORD_RESIDUE", codes(ctx.issues))

    def test_v3_combo_spec_shape(self):
        spec = ["COMBO", {"options": ["a.safetensors", "b.safetensors"]}]
        self.assertEqual(vw.combo_options(spec), ["a.safetensors", "b.safetensors"])

    def test_node_not_registered(self):
        graph = {"1": {"class_type": "Mystery", "inputs": {}},
                 "2": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}}}
        ctx = vw.Context(graph=graph)
        ctx.object_info = {}
        vw.check_nodes_registered(ctx, {"1": "ACTIVE", "2": "ACTIVE"})
        self.assertIn("NODE_NOT_REGISTERED", codes(ctx.issues))
        self.assertEqual(ctx.issues[0].severity, vw.ERROR)


class TestModels(Tmp):
    def build(self, filename, sub=""):
        models = self.root / "models"
        target = models / "diffusion_models"
        if sub:
            target = target / sub
        target.mkdir(parents=True, exist_ok=True)
        (target / filename).write_bytes(b"stub")
        return models

    def graph(self, unet="x.safetensors", reachable=True):
        g = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": unet}},
             "2": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}}}
        if not reachable:
            g["9"] = {"class_type": "LoadImage", "inputs": {"image": "example.png"}}
        return g

    def test_exact_match_passes(self):
        models = self.build("x.safetensors")
        issues, _ = vw.check(write_json(self.root / "a.json", self.graph()), models_root=[models])
        self.assertEqual(issues, [])

    def test_missing_on_active_is_error(self):
        models = self.build("other.safetensors")
        issues, _ = vw.check(write_json(self.root / "b.json", self.graph("nope.safetensors")),
                             models_root=[models])
        found = [i for i in issues if i.code == "MODEL_MISSING"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].severity, vw.ERROR)

    def test_unreachable_dependency_is_only_potential(self):
        models = self.build("x.safetensors")
        g = self.graph("ghost.safetensors", reachable=False)
        g["1"]["inputs"]["unet_name"] = "x.safetensors"
        g["3"] = {"class_type": "UNETLoader", "inputs": {"unet_name": "ghost.safetensors"}}
        issues, _ = vw.check(write_json(self.root / "c.json", g), models_root=[models])
        self.assertIn("MODEL_POTENTIAL_MISSING", codes(issues))
        self.assertNotIn("MODEL_MISSING", codes(issues))

    def test_basename_suggestion(self):
        models = self.build("x.safetensors")
        issues, _ = vw.check(write_json(self.root / "d.json", self.graph("some/dir/x.safetensors")),
                             models_root=[models])
        self.assertEqual(codes(issues), {"MODEL_SUGGESTION"})
        self.assertEqual(issues[0].severity, vw.WARNING)

    def test_case_normalization_passes(self):
        models = self.build("X.SafeTensors")
        issues, _ = vw.check(write_json(self.root / "e.json", self.graph("x.safetensors")),
                             models_root=[models])
        self.assertEqual(codes(issues), set())

    def test_no_models_root_reports_unverified_not_missing(self):
        issues, ctx = vw.check(write_json(self.root / "f.json", self.graph()))
        self.assertEqual(issues, [])
        self.assertTrue(any("模型依赖未验证" in n for n in ctx.notes), ctx.notes)
        self.assertNotIn("MODEL_MISSING", codes(issues))


class TestLoraManagerInputs(Tmp):
    """真机 LoraManager 节点（0.8.30）作为事实源时的预检行为。"""

    def models(self, lora_files=()):
        models = self.root / "models"
        (models / "checkpoints").mkdir(parents=True)
        (models / "checkpoints" / "x.safetensors").write_bytes(b"stub")
        loras = models / "loras"
        loras.mkdir()
        for name in lora_files:
            (loras / name).write_bytes(b"stub")
        return models

    def graph(self, loras, active=True):
        items = [{"name": "ghost", "strength": 0.8, "active": active,
                  "expanded": False, "clipStrength": 0.8,
                  "selected": False, "locked": False}]
        return {
            "1": {"class_type": "CheckpointLoaderSimple",
                  "inputs": {"ckpt_name": "x.safetensors"}},
            "2": {"class_type": "Lora Loader (LoraManager)",
                  "inputs": {"model": ["1", 0], "clip": ["1", 1],
                             "text": "", "loras": loras if loras is not None else items}},
            "7": {"class_type": "Save Image (LoraManager)",
                  "inputs": {"images": ["2", 2]}},
        }

    def test_save_image_loramanager_is_an_output(self):
        models = self.models(["ghost.safetensors"])
        issues, _ = vw.check(write_json(self.root / "a.json", self.graph(None)),
                             models_root=[models])
        self.assertNotIn("NO_OUTPUT", codes(issues))
        self.assertNotIn("MODEL_MISSING", codes(issues))

    def test_missing_lora_entry_is_error_when_active(self):
        models = self.models()
        issues, _ = vw.check(write_json(self.root / "b.json", self.graph(None)),
                             models_root=[models])
        found = [i for i in issues if i.code == "MODEL_MISSING"]
        self.assertEqual(len(found), 1)
        self.assertIn("ghost", found[0].message)

    def test_inactive_entry_is_not_a_hard_dependency(self):
        models = self.models()
        issues, _ = vw.check(write_json(self.root / "c.json", self.graph(None, active=False)),
                             models_root=[models])
        self.assertNotIn("MODEL_MISSING", codes(issues))

    def test_value_wrapper_payload_is_parsed(self):
        models = self.models()
        issues, _ = vw.check(
            write_json(self.root / "d.json",
                       self.graph({"__value__": [
                           {"name": "ghost", "strength": 0.8, "active": True}]})),
            models_root=[models])
        self.assertIn("MODEL_MISSING", codes(issues))

    def test_extensionless_name_matches_suggestion(self):
        models = self.models(["ghost.safetensors"])
        issues, _ = vw.check(write_json(self.root / "e.json", self.graph(None)),
                             models_root=[models])
        self.assertIn("MODEL_SUGGESTION", codes(issues))
        self.assertNotIn("MODEL_MISSING", codes(issues))


class TestGateFlags(Tmp):
    """--require-live / --require-models：发布门，不接受"未验证"降级。"""

    def graph(self):
        return {"1": {"class_type": "UNETLoader",
                      "inputs": {"unet_name": "x.safetensors"}},
                "2": {"class_type": "SaveImage", "inputs": {"images": ["1", 0]}}}

    def file(self):
        return write_json(self.root / "g.json", self.graph())

    def test_require_live_without_server_is_error(self):
        issues, _ = vw.check(self.file(), require_live=True)
        found = [i for i in issues if i.code == "LIVE_REQUIRED"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].severity, vw.ERROR)

    def test_require_live_with_dead_server_is_error(self):
        issues, _ = vw.check(self.file(), server="http://127.0.0.1:1",
                             require_live=True)
        found = [i for i in issues if i.code == "SERVER_UNREACHABLE"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].severity, vw.ERROR)

    def test_dead_server_without_flag_stays_warning(self):
        issues, _ = vw.check(self.file(), server="http://127.0.0.1:1")
        found = [i for i in issues if i.code == "SERVER_UNREACHABLE"]
        self.assertEqual(found[0].severity, vw.WARNING)

    def test_require_models_without_roots_is_error(self):
        issues, _ = vw.check(self.file(), require_models=True)
        self.assertIn("MODELS_REQUIRED", codes(issues))

    def test_require_models_with_empty_root_is_error(self):
        empty = self.root / "models"
        empty.mkdir()
        issues, _ = vw.check(self.file(), models_root=[empty], require_models=True)
        self.assertIn("MODELS_REQUIRED", codes(issues))

    def test_require_models_with_index_passes(self):
        models = self.root / "models"
        (models / "diffusion_models").mkdir(parents=True)
        (models / "diffusion_models" / "x.safetensors").write_bytes(b"stub")
        issues, _ = vw.check(self.file(), models_root=[models], require_models=True)
        self.assertEqual(issues, [])

    def test_cli_require_live_exit_1(self):
        p = self.file()
        r = run([VERIFY, p, "--require-live"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("LIVE_REQUIRED", r.stdout)


class TestOutputClasses(Tmp):
    def test_orphan_product_without_input_is_error(self):
        """孤立 SaveVideo（没接任何输入）不算产物（P2-2）。"""
        g = {"1": {"class_type": "PreviewImage", "inputs": {"images": ["2", 0]}},
             "2": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0]}},
             "3": {"class_type": "KSampler", "inputs": {"positive": ["4", 0]}},
             "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "x"}},
             "5": {"class_type": "SaveVideo", "inputs": {}}}
        p = write_json(self.root / "orphan.json", g)
        issues, _ = vw.check(p)
        self.assertIn("PRODUCT_OUTPUT_UNCONNECTED", codes(issues))
        self.assertNotIn("NO_OUTPUT", codes(issues))

    def test_connected_product_still_passes(self):
        g = {"1": {"class_type": "PreviewImage", "inputs": {"images": ["2", 0]}},
             "2": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0]}},
             "3": {"class_type": "KSampler", "inputs": {"positive": ["4", 0]}},
             "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "x"}},
             "5": {"class_type": "SaveVideo", "inputs": {"images": ["2", 0]}}}
        p = write_json(self.root / "ok.json", g)
        issues, _ = vw.check(p)
        self.assertNotIn("PRODUCT_OUTPUT_UNCONNECTED", codes(issues))
        self.assertNotIn("NO_OUTPUT", codes(issues))

    """产物节点与预览节点必须分开：预览算输出、但不算产物。"""

    def test_preview_only_graph_reports_no_product_but_not_orphan(self):
        g = {"1": {"class_type": "LoadImage", "inputs": {"image": "a.png"}},
             "2": {"class_type": "PreviewImage", "inputs": {"images": ["1", 0]}}}
        issues, _ = vw.check(write_json(self.root / "p.json", g))
        self.assertIn("NO_OUTPUT", codes(issues))
        self.assertNotIn("ORPHAN_INPUT", codes(issues))

    def test_ui_conversion_keeps_preview_only_graph(self):
        sys.path.insert(0, str(TOOLS / "workflow-tools"))
        import ui_to_api as u2a
        doc = {
            "nodes": [
                {"id": 1, "type": "LoadImage", "mode": 0,
                 "inputs": [{"name": "image", "type": "COMBO",
                             "widget": {"name": "image"}, "link": None}],
                 "widgets_values": ["a.png"]},
                {"id": 2, "type": "PreviewImage", "mode": 0,
                 "inputs": [{"name": "images", "type": "IMAGE", "link": 1}],
                 "widgets_values": []},
            ],
            "links": [[1, 1, 0, 2, 0, "IMAGE"]],
        }
        api, _ = u2a.ui_to_api(doc)
        self.assertEqual(sorted(api), ["1", "2"])


def png_chunk(ctype: bytes, body: bytes) -> bytes:
    return len(body).to_bytes(4, "big") + ctype + body + b"\x00\x00\x00\x00"


def make_png(texts, ztxt=None, itxt=None) -> bytes:
    out = png.PNG_SIG + png_chunk(b"IHDR", (1).to_bytes(4, "big")
                                  * 2 + b"\x08\x02\x00\x00\x00")
    for k, v in texts.items():
        out += png_chunk(b"tEXt", k.encode("latin-1") + b"\x00" + v.encode("latin-1"))
    for k, v in (ztxt or {}).items():
        out += png_chunk(b"zTXt", k.encode("latin-1") + b"\x00\x00"
                         + zlib.compress(v.encode("utf-8")))
    for k, v in (itxt or {}).items():
        out += png_chunk(b"iTXt", k.encode("latin-1") + b"\x00\x00\x00" + b"\x00"
                         + b"\x00" + v.encode("utf-8"))
    return out + png_chunk(b"IEND", b"")


API_WF = {"1": {"class_type": "SaveVideo", "inputs": {}}}
UI_WF = {"nodes": [{"id": 1, "type": "SaveVideo"}], "links": []}


class TestPng(Tmp):
    def test_text_chunks_recover_both_formats(self):
        data = make_png({"prompt": json.dumps(API_WF), "workflow": json.dumps(UI_WF)})
        path = self.root / "shot.png"
        path.write_bytes(data)
        got = png.extract(path)
        self.assertEqual(got["prompt"]["format"], "api")
        self.assertEqual(got["workflow"]["format"], "ui")
        self.assertEqual(got["recovered"], ["prompt", "workflow"])
        self.assertEqual(got["trust"], "untrusted_input")

    def test_ztxt_and_itxt_supported(self):
        path = self.root / "z.png"
        path.write_bytes(make_png({}, ztxt={"prompt": json.dumps(API_WF)},
                                  itxt={"workflow": json.dumps(UI_WF)}))
        got = png.extract(path)
        self.assertEqual(got["prompt"]["format"], "api")
        self.assertEqual(got["workflow"]["format"], "ui")

    def test_corrupt_payload_reported_not_faked(self):
        path = self.root / "bad.png"
        path.write_bytes(make_png({"prompt": '{"1": {"class_type": '}))
        got = png.extract(path)
        self.assertTrue(got["prompt"]["present"])
        self.assertFalse(got["prompt"]["parsed"])
        self.assertEqual(got["recovered"], [])
        r = run([PNG_TOOL, path])
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("解析失败", r.stdout)

    def test_missing_metadata_exit_1(self):
        path = self.root / "plain.png"
        path.write_bytes(make_png({}))
        r = run([PNG_TOOL, path])
        self.assertEqual(r.returncode, 1)
        self.assertIn("缺失", r.stdout)

    def test_non_png_exit_2(self):
        path = self.root / "no.png"
        path.write_bytes(b"not a png")
        self.assertEqual(run([PNG_TOOL, path]).returncode, 2)

    def test_out_dir_writes_separate_files(self):
        path = self.root / "shot.png"
        path.write_bytes(make_png({"prompt": json.dumps(API_WF),
                                   "workflow": json.dumps(UI_WF)}))
        out = self.root / "out"
        r = run([PNG_TOOL, path, "--out-dir", out])
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue((out / "shot.api.json").is_file())
        self.assertTrue((out / "shot.ui.json").is_file())


class TestSanitize(Tmp):
    def api(self):
        return {
            "1": {"class_type": "Power Lora Loader (rgthree)", "inputs": {
                "model": ["0", 0],
                "lora_1": {"on": True, "lora": "pub.safetensors", "strength": 1.0},
                "lora_2": {"on": True, "lora": "私有模型v3.safetensors", "strength": 0.7},
            }},
            "2": {"class_type": "LoadImage",
                  "inputs": {"image": "D:\\Users\\me\\refs\\face.png"}},
            "3": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": "路径感构图 D:\\Users\\me\\style 参考"}},
            "4": {"class_type": "SaveVideo", "inputs": {"images": ["2", 0]}},
        }

    def test_auto_scrub_and_private_lora_removed(self):
        src = write_json(self.root / "in.json", self.api())
        out = self.root / "pub.json"
        r = run([SANITIZE, src, "--out", out, "--private-lora", "私有模型v3.safetensors"])
        self.assertIn(r.returncode, (0, 1), r.stdout)
        clean = json.loads(out.read_text(encoding="utf-8"))
        inputs = clean["1"]["inputs"]
        self.assertIn("lora_1", inputs)
        self.assertNotIn("lora_2", inputs)
        self.assertEqual(clean["2"]["inputs"]["image"], "face.png")
        # 提示词正文不被路径擦除破坏
        self.assertIn("D:\\Users\\me\\style", clean["3"]["inputs"]["text"])

    def test_local_media_needs_confirm_exit_1(self):
        src = write_json(self.root / "in2.json", self.api())
        report = self.root / "report.json"
        r = run([SANITIZE, src, "--out", self.root / "pub2.json", "--report", report])
        self.assertEqual(r.returncode, 1, r.stdout)
        payload = json.loads(report.read_text(encoding="utf-8"))
        rules = {i["rule"] for i in payload["needs_user_confirm"]}
        self.assertIn("local_media", rules)
        self.assertTrue(payload["auto_changed"])

    def test_reset_media_and_refuse_overwrite(self):
        src = write_json(self.root / "in3.json", self.api())
        out = self.root / "pub3.json"
        r = run([SANITIZE, src, "--out", out, "--reset-media",
                 "--private-lora", "私有模型v3.safetensors"])
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["2"]["inputs"]["image"],
                         "example.png")
        self.assertEqual(run([SANITIZE, src, "--out", src]).returncode, 2)

    def test_unc_and_posix_paths(self):
        doc = {"2": {"class_type": "LoadImage",
                     "inputs": {"image": "\\\\NAS\\share\\refs\\a.png"}},
               "3": {"class_type": "LoadImage",
                     "inputs": {"image": "/home/me/refs/b.png"}},
               "4": {"class_type": "SaveVideo", "inputs": {"images": ["2", 0]}}}
        cleaned = sw.handle_api(doc, set(), False, sw.Report())
        self.assertEqual(cleaned["2"]["inputs"]["image"], "a.png")
        self.assertEqual(cleaned["3"]["inputs"]["image"], "b.png")

    def test_gate_switch_reported(self):
        doc = {"5": {"class_type": "PrimitiveBoolean",
                     "inputs": {"value": True}, "_meta": {"title": "启用骨骼控姿"}},
               "6": {"class_type": "SaveVideo", "inputs": {"images": ["5", 0]}}}
        report = sw.Report()
        sw.handle_api(doc, set(), False, report)
        self.assertIn("gate_switch_on", {i["rule"] for i in report.confirm})

    def test_loramanager_family_private_lora_detected(self):
        """三种序列化 + 纯语法文本都要能被脱敏识别（P1-3）。"""
        doc = {
            "1": {"class_type": "Lora Loader (LoraManager)", "inputs": {
                "model": ["0", 0],
                "text": "<lora:private_style_v1:0.8>",
                "loras": [{"name": "private_style_v1", "strength": 0.8, "active": True}]}},
            "2": {"class_type": "Lora Stacker (LoraManager)", "inputs": {
                "loras": json.dumps([{"name": "sub/private_stack", "strength": 1.0}])}},
            "3": {"class_type": "WanVideo Lora Select (LoraManager)", "inputs": {
                "loras": {"__value__": [{"name": "private_wan.safetensors", "strength": 0.6}]}}},
            "4": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}},
        }
        report = sw.Report()
        sw.handle_api(doc, sw.private_set(["private_style_v1.safetensors",
                                           "private_stack", "private_wan"]), False, report)
        hits = [i for i in report.confirm if i["rule"] == "private_lora_lora_manager"]
        self.assertEqual(len(hits), 3, report.confirm)
        # 只报告不删除：列表原样留着，让人确认
        self.assertEqual(len(doc["1"]["inputs"]["loras"]), 1)

    def test_syntax_only_lora_is_matched_by_identity(self):
        doc = {"1": {"class_type": "Lora Loader (LoraManager)", "inputs": {
            "text": "a photo, <lora:private_style_v1:0.8>", "loras": []}},
            "2": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}}}
        report = sw.Report()
        sw.handle_api(doc, sw.private_set(["private_style_v1.safetensors"]), False, report)
        self.assertIn("private_lora_lora_manager", {i["rule"] for i in report.confirm})

    def test_public_lora_not_reported(self):
        doc = {"1": {"class_type": "Lora Loader (LoraManager)", "inputs": {
            "text": "<lora:public_x:0.8>", "loras": [{"name": "public_x", "strength": 0.8}]}},
            "2": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}}}
        report = sw.Report()
        sw.handle_api(doc, sw.private_set(["private_style_v1.safetensors"]), False, report)
        self.assertEqual(report.confirm, [])

    def test_ui_loramanager_private_lora_detected(self):
        doc = {"nodes": [{"id": 7, "type": "Lora Loader (LoraManager)",
                          "widgets_values": [{"version": 1},
                                             "<lora:private_style_v1:0.8>",
                                             [{"name": "private_style_v1", "strength": 0.8,
                                               "active": True}]]}],
               "links": []}
        report = sw.Report()
        sw.handle_ui(doc, sw.private_set(["private_style_v1.safetensors"]), False, report)
        self.assertIn("private_lora_lora_manager", {i["rule"] for i in report.confirm})


class TestServerSource(Tmp):
    """真起一个 /object_info 服务，验证 --server 路径与失败降级。"""

    def serve(self, payload):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import threading

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                if self.path != "/object_info":
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    def test_live_object_info_drives_combo_and_registration(self):
        info = {"KSampler": {"input": {"required": {
            "sampler_name": [["euler", "dpmpp_2m", "dpmpp_3m_sde"]], "seed": ["INT", {}]}}},
            "SaveVideo": {"input": {}}}
        graph = {"1": {"class_type": "KSampler", "inputs": {"sampler_name": "dpmpp_2m", "seed": 1}},
                 "2": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}}}
        p = write_json(self.root / "live.json", graph)
        server = self.serve(info)
        issues, _ = vw.check(p, server=server)
        self.assertEqual(issues, [])

        graph["1"]["inputs"]["sampler_name"] = "dpmpp"
        p2 = write_json(self.root / "live2.json", graph)
        issues, _ = vw.check(p2, server=server)
        self.assertIn("COMBO_AMBIGUOUS", codes(issues))

        graph["3"] = {"class_type": "Mystery", "inputs": {}}
        graph["2"]["inputs"]["extra"] = ["3", 0]
        p3 = write_json(self.root / "live3.json", graph)
        issues, _ = vw.check(p3, server=server)
        self.assertIn("NODE_NOT_REGISTERED", codes(issues))

    def test_unreachable_server_degrades_to_note(self):
        graph = {"1": {"class_type": "KSampler", "inputs": {"seed": 1}},
                 "2": {"class_type": "SaveVideo", "inputs": {"images": ["1", 0]}}}
        p = write_json(self.root / "down.json", graph)
        issues, ctx = vw.check(p, server="http://127.0.0.1:1")
        self.assertIn("SERVER_UNREACHABLE", codes(issues))
        self.assertTrue(any("未连 ComfyUI" in n for n in ctx.notes))
        self.assertNotIn("NODE_NOT_REGISTERED", codes(issues))


class TestSubgraphActivity(Tmp):
    """子图展平后 id 对不上时，只给 UNKNOWN，不冒充 UI 的 bypass/mute。"""

    def graph(self):
        return {"12_7": {"class_type": "UNETLoader",
                         "inputs": {"unet_name": "m.safetensors"}},
                "13": {"class_type": "SaveVideo", "inputs": {"images": ["12_7", 0]}}}

    def test_unknown_when_ui_id_cannot_be_matched(self):
        wf = write_json(self.root / "sub.api.json", self.graph())
        ui = write_json(self.root / "sub.ui.json",
                        {"nodes": [{"id": 12}, {"id": 13}], "links": []})
        empty_models = self.root / "models"
        (empty_models / "diffusion_models").mkdir(parents=True)
        issues, ctx = vw.check(wf, ui_path=ui, models_root=[empty_models])
        st = vw.node_states(ctx)["12_7"]
        self.assertEqual(st.activation, "UNKNOWN")
        self.assertEqual(st.reachability, "REACHABLE")
        self.assertEqual(st.source, "unknown")
        # 未确认活跃 → 只报潜在缺失，绝不判硬缺失
        self.assertIn("MODEL_POTENTIAL_MISSING", codes(issues))
        self.assertNotIn("MODEL_MISSING", codes(issues))
        self.assertTrue(any("无法判定" in n for n in ctx.notes), ctx.notes)

    def test_without_ui_reachability_still_decides(self):
        wf = write_json(self.root / "sub2.api.json", self.graph())
        empty_models = self.root / "models"
        (empty_models / "diffusion_models").mkdir(parents=True)
        issues, ctx = vw.check(wf, models_root=[empty_models])
        st = vw.node_states(ctx)["12_7"]
        self.assertEqual(st.activation, "ACTIVE")
        self.assertEqual(st.source, "api_graph")
        self.assertIn("MODEL_MISSING", codes(issues))

    def test_json_exposes_three_dimensions(self):
        wf = write_json(self.root / "sub3.api.json", self.graph())
        ui = write_json(self.root / "sub3.ui.json",
                        {"nodes": [{"id": 12}, {"id": 13}], "links": []})
        r = run([VERIFY, wf, "--ui", ui, "--json"])
        payload = json.loads(r.stdout)
        node = payload["states"]["12_7"]
        self.assertEqual(set(node), {"activation", "reachability", "source"})


if __name__ == "__main__":
    unittest.main()
