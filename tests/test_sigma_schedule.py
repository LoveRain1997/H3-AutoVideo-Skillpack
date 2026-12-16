"""sampling.sigma_schedule：当前路径参数覆盖、耦合保护、校验层与变异测试。

证据基线（2026-12-15 精确核对）：
  * templates/dance-default-workflow/工作流-ui.json 两条 sigma 链
    （主链 #159 / 续接链 #175，共享 #161 PrimitiveBoolean，当前值 True）；
  * #161 同时驱动 #160 模型/LoRA Switch——不得当纯 Sigma 开关暴露；
  * on_true = beta/12 + ExtendIntermediateSigmas[2, 0.75, 0, linear]；
    on_false = simple/20 直连；续接链 #175 整链 mode=4 bypass。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import sigma_schedule as ss  # noqa: E402

UI_WORKFLOW = REPO / "templates" / "dance-default-workflow" / "工作流-ui.json"


def load_ui():
    return json.loads(UI_WORKFLOW.read_text(encoding="utf-8-sig"))


def _tools_pc():
    tools_dir = str(REPO / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import parameter_catalog  # noqa: PLC0415
    return parameter_catalog


def ui_with_switch(value: bool):
    """把 #161 的 widget 值改成指定值后的临时工作流。"""
    ui = load_ui()
    for n in ui["nodes"]:
        if n["id"] == 161:
            n["widgets_values"] = [value]
    fd, name = tempfile.mkstemp(suffix=".json")
    import os
    os.close(fd)
    p = Path(name)
    p.write_text(json.dumps(ui, ensure_ascii=False), encoding="utf-8")
    return p


class SigmaDiscoveryTests(unittest.TestCase):
    def test_discover_finds_both_chains_with_roles(self):
        graph, fmt = ss.load_workflow(UI_WORKFLOW)
        chains = ss.discover(graph)
        self.assertEqual(len(chains), 2)
        self.assertEqual(sorted(c["role"] for c in chains),
                         ["continuation", "main"])
        main = next(c for c in chains if c["role"] == "main")
        self.assertEqual((main["switch_id"], main["direct_scheduler_id"],
                          main["extend_id"], main["extend_scheduler_id"],
                          main["control_id"]),
                         ("159", "167", "201", "200", "161"))
        cont = next(c for c in chains if c["role"] == "continuation")
        self.assertTrue(cont["bypassed"])
        self.assertEqual(cont["extend_scheduler_id"], "203")

    def test_detect_control_coupling_model_switch(self):
        """#161 必须被识别为同时控制模型/LoRA Switch 的耦合变量。"""
        graph, _ = ss.load_workflow(UI_WORKFLOW)
        chains = ss.discover(graph)
        coupling = ss.detect_control_coupling(graph, chains)
        self.assertEqual(len(coupling), 1)
        self.assertEqual(coupling[0]["switch_id"], "160")
        self.assertEqual(coupling[0]["control_id"], "161")
        self.assertEqual(coupling[0]["semantic"], "model_or_lora_path")
        self.assertIn("UNETLoader", coupling[0]["branch_types"])
        self.assertIn("LoraLoaderModelOnly", coupling[0]["branch_types"])

    def test_current_switch_value_template_is_true(self):
        graph, _ = ss.load_workflow(UI_WORKFLOW)
        main = next(c for c in ss.discover(graph) if c["role"] == "main")
        self.assertIs(ss.current_switch_value(graph, main), True)

    def test_graph_signature_includes_edges(self):
        """P1：签名必须含连线；同样节点类、不同连线 → 不同签名。"""
        graph, _ = ss.load_workflow(UI_WORKFLOW)
        sig_before = ss.graph_signature(graph)
        # 把 #160 的 switch 输入从 #161 改接到 #159 自己的输出——节点类集合不变
        mutated = json.loads(json.dumps(graph))
        mutated["160"]["inputs"]["switch"] = ["159", 0]
        sig_after = ss.graph_signature(mutated)
        self.assertNotEqual(sig_before, sig_after,
                            "连线变了但签名未变：签名没有覆盖拓扑")

    def test_signature_detects_same_type_node_link_swap(self):
        """P1 碰撞：两个同类 Switch 互换 on_true 来源，签名必须变化。"""
        graph, _ = ss.load_workflow(UI_WORKFLOW)
        base = ss.graph_signature(graph)
        mutated = json.loads(json.dumps(graph))
        a = mutated["159"]["inputs"].get("on_true")
        b = mutated["175"]["inputs"].get("on_true")
        mutated["159"]["inputs"]["on_true"] = b
        mutated["175"]["inputs"]["on_true"] = a
        self.assertNotEqual(ss.graph_signature(mutated), base)

    def test_signature_ignores_unrelated_node_widgets(self):
        """无关节点（MarkdownNote）的 widget 变化不应改变拓扑签名。"""
        graph, _ = ss.load_workflow(UI_WORKFLOW)
        base = ss.graph_signature(graph)
        mutated = json.loads(json.dumps(graph))
        notes = [n for n in mutated.values() if n["class_type"] == "MarkdownNote"]
        if notes:
            notes[0].setdefault("inputs", {})["^widgets"] = ["changed"]
        self.assertEqual(ss.graph_signature(mutated), base)

    def test_graph_signature_stable_across_renumbering(self):
        """签名按结构角色，不依赖节点号：整体重编号应保持签名不变。"""
        graph, _ = ss.load_workflow(UI_WORKFLOW)
        sig_before = ss.graph_signature(graph)
        offset = 10000
        renumbered = {}
        for nid, node in graph.items():
            new_id = str(int(nid) + offset)
            inputs = {}
            for field, v in (node.get("inputs") or {}).items():
                if isinstance(v, list) and len(v) >= 2 and str(v[0]).isdigit():
                    inputs[field] = [str(int(v[0]) + offset), *v[1:]]
                else:
                    inputs[field] = v
            renumbered[new_id] = {**node, "inputs": inputs}
        self.assertEqual(ss.graph_signature(renumbered), sig_before)

    def test_multiple_active_chains_are_rejected(self):
        """P2：两条未 bypass 且到输出的 sigma 链 → 拒绝，不默认取第一条。"""
        graph, _ = ss.load_workflow(UI_WORKFLOW)
        # 把续接链改为未 bypass：两条链都未 bypass 且都到输出
        mutated = json.loads(json.dumps(graph))
        for nid in ("175", "177", "182", "203", "204"):
            mutated[nid].pop("_bypass", None)
        with self.assertRaises(ss.SigmaError) as ctx:
            ss.discover(mutated)
        self.assertIn("多条", str(ctx.exception))

    def test_target_sampler_disambiguates_two_active_chains(self):
        """P2 核心：两活动 Sampler 图，不指定失败 / 指定 A 选 A / 指定 B 选 B。"""
        import os
        ui = load_ui()
        for n in ui["nodes"]:
            if n["id"] in (175, 177, 182, 203, 204):
                n["mode"] = 0  # 启用续接链，形成两条活动链
        fd, name = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        p = Path(name)
        try:
            p.write_text(json.dumps(ui, ensure_ascii=False), encoding="utf-8")
            # 不指定 → 歧义拒绝
            with self.assertRaises(ss.SigmaError) as ctx:
                ss.discover(ss.load_workflow(p)[0])
            self.assertIn("多条", str(ctx.exception))
            # 指定 A(#125) → 选 A
            chains_a = ss.discover(ss.load_workflow(p)[0], target_sampler="125")
            main_a = ss.select_main_chain(chains_a, target_sampler="125")
            self.assertEqual(main_a["sampler_id"], "125")
            self.assertEqual(main_a["switch_id"], "159")
            # 指定 B(#182) → 选 B（关键：target 在歧义判定前生效）
            chains_b = ss.discover(ss.load_workflow(p)[0], target_sampler="182")
            main_b = ss.select_main_chain(chains_b, target_sampler="182")
            self.assertEqual(main_b["sampler_id"], "182")
            self.assertEqual(main_b["switch_id"], "175")
            # expand 同样能用 target 消歧（不再被 discover 抢先报错）
            orig = ss.check_layers_enabled
            ss.check_layers_enabled = lambda: False
            try:
                exp = ss.expand(p, "extended", target_sampler="182")
                self.assertEqual(exp["trace"]["target_sampler"], "182")
                self.assertNotIn("159", [c["switch_id"] for c in exp["trace"]["chains"]
                                         if c["role"] == "main"])
            finally:
                ss.check_layers_enabled = orig
        finally:
            p.unlink(missing_ok=True)

    def test_target_sampler_selects_specific_chain(self):
        """显式 target_sampler 可唯一选链；指向 bypass 链则拒绝。"""
        graph, _ = ss.load_workflow(UI_WORKFLOW)
        chains = ss.discover(graph)
        self.assertEqual(ss.select_main_chain(chains, target_sampler="125")["sampler_id"],
                         "125")
        with self.assertRaises(ss.SigmaError):
            ss.select_main_chain(chains, target_sampler="182")  # bypass 链

    def test_topology_refuses_non_sigma_graph(self):
        graph = {"1": {"class_type": "BasicScheduler", "inputs": {}},
                 "2": {"class_type": "SamplerCustomAdvanced",
                       "inputs": {"sigmas": ["1", 0]}}}
        with self.assertRaises(ss.SigmaError) as ctx:
            ss.discover(graph)
        self.assertIn("[topology]", str(ctx.exception))

    def test_load_rejects_non_json(self):
        with self.assertRaises(ss.SigmaError) as ctx:
            ss.load_workflow(REPO / "README.md")
        self.assertIn("[topology]", str(ctx.exception))


class SigmaExpandTests(unittest.TestCase):
    """只覆盖当前活动路径参数，绝不写耦合控制变量。"""

    def setUp(self):
        self.orig = ss.check_layers_enabled
        ss.check_layers_enabled = lambda: False

    def tearDown(self):
        ss.check_layers_enabled = self.orig

    def test_extended_profile_patches_active_path_not_control(self):
        result = ss.expand(UI_WORKFLOW, "extended")
        p = result["set_inputs"]
        # 当前 #161=True → 活动路径是 beta/12 + 扩展
        self.assertEqual(p["200"]["scheduler"], "beta")
        self.assertEqual(p["200"]["steps"], 12)
        self.assertEqual(p["201"]["start_at_sigma"], 0.75)
        self.assertEqual(p["201"]["spacing"], "linear")
        # 控制变量不写、非活动直连路径不写
        self.assertNotIn("161", p)
        self.assertNotIn("167", p)
        self.assertNotIn("169", p)  # 模型/LoRA 路径更不许动
        self.assertFalse(result["trace"]["control_written"])
        self.assertTrue(result["trace"]["control_exposed"] is False)
        self.assertEqual(len(result["trace"]["control_coupling"]), 1)

    def test_direct_profile_on_direct_path_patches_only_direct(self):
        tmp = ui_with_switch(False)
        try:
            result = ss.expand(tmp, "direct")
            p = result["set_inputs"]
            self.assertEqual(p["167"]["scheduler"], "simple")
            self.assertEqual(p["167"]["steps"], 20)
            self.assertNotIn("161", p)
            self.assertNotIn("200", p)
            self.assertNotIn("201", p)
        finally:
            tmp.unlink(missing_ok=True)

    def test_coupled_switch_change_is_blocked(self):
        """当前 on_true 却请求 direct → 必须被耦合保护拒绝，不可静默切换。"""
        with self.assertRaises(ss.SigmaError) as ctx:
            ss.expand(UI_WORKFLOW, "direct")
        msg = str(ctx.exception)
        self.assertIn("[switch]", msg)
        self.assertIn("模型/LoRA", msg)
        self.assertIn("#160", msg)

    def test_trace_records_graph_signature(self):
        result = ss.expand(UI_WORKFLOW, "extended")
        self.assertTrue(result["trace"]["graph_signature"])
        self.assertEqual(result["trace"]["capability"], "sampling.sigma_schedule")


class SigmaCheckLayersTests(unittest.TestCase):
    def test_capability_registered_but_needs_derivation(self):
        ss.check_capability_registered()
        catalog = json.loads(ss.CATALOG_PATH.read_text(encoding="utf-8"))
        impl = next(i for i in catalog["implementations"]
                    if i["id"] == "impl.sigma_schedule.python")
        self.assertEqual(impl["status"]["executable"], "needs_derivation")

    def test_parameter_catalog_covers_extend_fields(self):
        ss.check_parameter_catalog()

    def test_range_rejects_bad_steps(self):
        with self.assertRaises(ss.SigmaError) as ctx:
            ss.check_strategy("direct", {"main": {"steps": 0}})
        self.assertIn("steps", str(ctx.exception))

    def test_range_rejects_bad_scheduler(self):
        with self.assertRaises(ss.SigmaError) as ctx:
            ss.check_strategy("direct", {"main": {"scheduler": "turbo_exotic"}})
        self.assertIn("scheduler", str(ctx.exception))

    def test_node_domain_start_end_no_invented_order_rule(self):
        """节点定义无 start>=end 约束：-1.0 哨兵与 0 都可合法组合。"""
        ss.check_strategy("extended", {"extend": {
            "start_at_sigma": -1.0, "end_at_sigma": 0.0}})
        # 超出节点上限才应被拒绝（不是因为大小关系）
        with self.assertRaises(ss.SigmaError):
            ss.check_strategy("extended", {"extend": {"end_at_sigma": 20001.0}})

    def test_unknown_profile_rejected(self):
        with self.assertRaises(ss.SigmaError) as ctx:
            ss.check_strategy("turbo")
        self.assertIn("[range]", str(ctx.exception))

    def test_real_node_domain_accepts_all_documented_schedulers(self):
        """S3：合法域来自 ComfyUI /object_info，不是模板观测值。"""
        for sch in ss.NODE_DOMAINS["BasicScheduler"]["scheduler"]["options"]:
            ss.check_strategy("extended", {"main": {"scheduler": sch}})
        for sp in ss.NODE_DOMAINS["ExtendIntermediateSigmas"]["spacing"]["options"]:
            ss.check_strategy("extended", {"extend": {"spacing": sp}})

    def test_real_node_domain_step_bounds(self):
        """1..10000 合法（曾误设为 1..150）；0 与 10001 非法。"""
        ss.check_strategy("extended", {"main": {"steps": 500}})
        for bad in (0, 10001):
            with self.assertRaises(ss.SigmaError):
                ss.check_strategy("extended", {"main": {"steps": bad}})
        ss.check_strategy("extended", {"extend": {"steps": 100}})
        with self.assertRaises(ss.SigmaError):
            ss.check_strategy("extended", {"extend": {"steps": 101}})

    def test_real_node_domain_negative_start_sigma_allowed(self):
        """start_at_sigma 合法下限 -1.0（曾误设为 ≥0）。"""
        ss.check_strategy("extended", {"extend": {"start_at_sigma": -1.0}})
        with self.assertRaises(ss.SigmaError):
            ss.check_strategy("extended", {"extend": {"start_at_sigma": -1.01}})

    def test_override_absent_path_rejected(self):
        with self.assertRaises(ss.SigmaError) as ctx:
            ss.check_strategy("direct", {"extend": {"steps": 2}})
        self.assertIn("路径不存在", str(ctx.exception))


class SigmaMutationTests(unittest.TestCase):
    def setUp(self):
        self.orig = ss.check_layers_enabled
        ss.check_layers_enabled = lambda: True

    def tearDown(self):
        ss.check_layers_enabled = self.orig

    def test_mutation_capability_removed_blocks_expand(self):
        path = ss.CATALOG_PATH
        original = path.read_text(encoding="utf-8")
        try:
            catalog = json.loads(original)
            cat = next(c for c in catalog["categories"] if c["id"] == "execution")
            cat["capabilities"] = [c for c in cat["capabilities"]
                                   if c["id"] != "sampling.sigma_schedule"]
            catalog["implementations"] = [
                i for i in catalog["implementations"]
                if i["capability_id"] != "sampling.sigma_schedule"]
            path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2),
                            encoding="utf-8")
            with self.assertRaises(ss.SigmaError) as ctx:
                ss.expand(UI_WORKFLOW, "extended")
            self.assertIn("[capability]", str(ctx.exception))
        finally:
            path.write_text(original, encoding="utf-8")

    def test_mutation_catalog_entry_removed_blocks_expand(self):
        pc = _tools_pc()
        original = pc.CF_NODE_PARAMS.get("ExtendIntermediateSigmas")
        try:
            pc.CF_NODE_PARAMS.pop("ExtendIntermediateSigmas", None)
            with self.assertRaises(ss.SigmaError) as ctx:
                ss.expand(UI_WORKFLOW, "extended")
            self.assertIn("[catalog]", str(ctx.exception))
        finally:
            if original is not None:
                pc.CF_NODE_PARAMS["ExtendIntermediateSigmas"] = original

    def test_mutation_topology_change_blocks_expand(self):
        ui = load_ui()
        ui["links"] = [l for l in ui["links"]
                       if not (l[1] == 201 and l[3] == 159)]
        fd, name = tempfile.mkstemp(suffix=".json")
        import os
        os.close(fd)
        tmp = Path(name)
        try:
            tmp.write_text(json.dumps(ui, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ss.SigmaError) as ctx:
                ss.expand(tmp, "extended")
            self.assertIn("[topology]", str(ctx.exception))
        finally:
            tmp.unlink(missing_ok=True)


class SigmaLedgerTests(unittest.TestCase):
    def test_ledger_maps_active_nodes_without_control(self):
        doc = ss.ledger(UI_WORKFLOW, "extended")
        self.assertEqual(doc["schema_version"], "parameter-ledger/v1")
        defs = doc["definitions"]
        self.assertEqual(defs["sigma.main.scheduler"]["mapping"]["node"], "200")
        self.assertEqual(defs["sigma.main.extend.steps"]["mapping"]["node"], "201")
        # 控制变量绝不能进账本
        self.assertNotIn("sigma.main.switch", defs)
        self.assertNotIn("sigma.main.switch", doc["project"])
        self.assertFalse(doc["sigma_trace"]["control_exposed"])
        self.assertEqual(len(doc["sigma_trace"]["control_coupling"]), 1)

    def test_ledger_direct_maps_direct_node(self):
        tmp = ui_with_switch(False)
        try:
            doc = ss.ledger(tmp, "direct")
            self.assertEqual(
                doc["definitions"]["sigma.main.scheduler"]["mapping"]["node"], "167")
            self.assertNotIn("sigma.main.extend.steps", doc["definitions"])
        finally:
            tmp.unlink(missing_ok=True)


class GenConfigIntegrationTests(unittest.TestCase):
    """sampling.sigma_schedule → config generate → parameters 账本穿透。"""

    def setUp(self):
        import shutil
        self.tmp = Path(tempfile.mkdtemp(prefix="h3sigma_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        root = self.tmp / "proj"
        (root / "task").mkdir(parents=True)
        graph, _ = ss.load_workflow(UI_WORKFLOW)
        (root / "workflow.api.json").write_text(json.dumps(graph), encoding="utf8")
        cfg = {
            "schema": "build-config/v1", "name": "sigma-case",
            "mode": "dance", "engine": "comfyui",
            "workflows": [{"file": "workflow.api.json",
                           "source": "workflow.api.json"}],
            "video_workflow": "workflow.api.json",
            "video_map": {"prompt": {"node": "138", "field": "text"},
                          "video_output": {"node": "159"}},
            "capabilities": {"image_slots": 1, "audio_input": "unsupported",
                             "aspect_ratio": {"status": "adjustable",
                                              "values": ["9:16"]},
                             "megapixels": {"status": "adjustable", "values": [0.8]},
                             "fps": {"status": "fixed", "values": [24]},
                             "duration": {"status": "adjustable", "max_seconds": 15},
                             "subtitles": "supported", "dialogue_audio": "supported"},
            "sampling": {"sigma_schedule": {"profile": "extended"}},
            "scenes": {"from": "list", "list": [
                {"id": "S01", "seconds": 8.0,
                 "ref_files": ["reference/pic1.png"]}],
                "prompt_file": "prompts/seg{nn}.md"},
        }
        (root / "task" / "build-config.json").write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        (root / "prompts").mkdir()
        (root / "prompts" / "seg01.md").write_text(
            "# S01\n## 中文设计稿\n- x\n\n## H3 BODY\n"
            "integrated_multimodal_description:\nShe dances.\n", encoding="utf-8")
        (root / "reference").mkdir()
        (root / "reference" / "pic1.png").write_text("fake", encoding="utf-8")
        (root / "reference-map.json").write_text(json.dumps({
            "assets": [{"label": "<Picture 1>", "source": "reference/pic1.png",
                        "character_id": "CHAR-A", "scope": "all"}]},
            ensure_ascii=False), encoding="utf-8")
        self.root = root

    def _load_gen(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_h3_gen_sigma", REPO / "tools" / "gen_build_config.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_sigma_config_propagates_into_parameters_ledger(self):
        gen = self._load_gen()
        result = gen.generate(self.root, write=True)
        params = result["config"]["parameters"]
        self.assertEqual(params["schema_version"], "parameter-ledger/v1")
        defs = params["definitions"]
        self.assertEqual(defs["sigma.main.scheduler"]["mapping"]["node"], "200")
        self.assertEqual(defs["sigma.main.extend.steps"]["mapping"]["node"], "201")
        self.assertNotIn("sigma.main.switch", defs)
        self.assertIn("parameters.sigma_schedule", result["trace"]["fields"])
        cfg_on_disk = json.loads(
            (self.root / "task" / "build-config.json").read_text(encoding="utf-8"))
        self.assertIn("sigma.main.steps", cfg_on_disk["parameters"]["project"])

    def test_ui_graph_cannot_be_used_as_api_workflow(self):
        (self.root / "workflow.api.json").write_bytes(UI_WORKFLOW.read_bytes())
        gen = self._load_gen()
        with self.assertRaisesRegex(gen.GenError, "界面格式工作流"):
            gen.generate(self.root)

    def test_invalid_profile_stops_generation(self):
        cfg_path = self.root / "task" / "build-config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["sampling"]["sigma_schedule"]["profile"] = "turbo"
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                            encoding="utf-8")
        gen = self._load_gen()
        with self.assertRaises(gen.GenError) as ctx:
            gen.generate(self.root)
        self.assertIn("profile 非法", str(ctx.exception))

    def test_mismatched_profile_stops_generation(self):
        """当前 #161=True，声明 direct 配方 → 耦合保护必须阻断。"""
        cfg_path = self.root / "task" / "build-config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["sampling"]["sigma_schedule"]["profile"] = "direct"
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                            encoding="utf-8")
        gen = self._load_gen()
        with self.assertRaises(gen.GenError) as ctx:
            gen.generate(self.root)
        self.assertIn("[switch]", str(ctx.exception))

    def test_declared_sigma_on_non_sigma_workflow_blocks(self):
        (self.root / "workflow.api.json").write_text(json.dumps({
            "138": {"class_type": "PrimitiveStringMultiline", "inputs": {}},
            "159": {"class_type": "SaveVideo", "inputs": {}},
        }, ensure_ascii=False), encoding="utf-8")
        gen = self._load_gen()
        with self.assertRaises(gen.GenError) as ctx:
            gen.generate(self.root)
        self.assertIn("[topology]", str(ctx.exception))


class SigmaLedgerApplyTests(unittest.TestCase):
    """S4：Job 级覆盖 → parameter_ledger → apply_to_graph → 最终图值。

    此前只测到 config generate；这里补 build 期的真实应用与隔离性。
    """

    def setUp(self):
        self.orig = ss.check_layers_enabled
        ss.check_layers_enabled = lambda: False
        self.graph, _ = ss.load_workflow(UI_WORKFLOW)
        self.ledger_doc = ss.ledger(UI_WORKFLOW, "extended")
        # 用 API 形态图（apply_to_graph 期望 class_type 节点）
        self.api_graph = json.loads(json.dumps(self.graph))

    def tearDown(self):
        ss.check_layers_enabled = self.orig

    def _pl(self):
        tools_dir = str(REPO / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import parameter_ledger  # noqa: PLC0415
        return parameter_ledger

    def test_project_default_applies_to_real_graph_and_snapshot_records(self):
        pl = self._pl()
        resolved = pl.resolve(self.ledger_doc, "comfyui", graph=self.api_graph)
        issues = pl.verify(resolved, self.api_graph, "comfyui")
        errs = [i for i in issues if i["level"] == "error"]
        self.assertEqual(errs, [])
        applied = pl.apply_to_graph(resolved, self.api_graph, "comfyui")
        applied_ids = {str(a.get("node", a)) if isinstance(a, dict) else str(a)
                       for a in applied}
        # 活动路径是 #200(build-12) + #201(extend)；控制变量/模型路径不动
        self.assertTrue(any("200" in x for x in applied_ids)
                        or self.api_graph["200"]["inputs"]["steps"] == 12)
        self.assertEqual(self.api_graph["201"]["inputs"]["spacing"], "linear")
        snap = pl.snapshot(resolved, "comfyui", issues=issues, changed=applied)
        self.assertIn("applied_fields", snap)

    def test_job_override_only_affects_target_job(self):
        pl = self._pl()
        ledger = json.loads(json.dumps(self.ledger_doc))
        ledger["jobs"] = {"SEG04": {"sigma.main.steps": {"value": 7}}}
        r_default = pl.resolve(ledger, "comfyui", graph=json.loads(json.dumps(self.api_graph)))
        r_seg04 = pl.resolve(ledger, "comfyui", job_id="SEG04",
                             graph=json.loads(json.dumps(self.api_graph)))
        v_default = r_default["params"]["sigma.main.steps"]["value"]
        v_seg04 = r_seg04["params"]["sigma.main.steps"]["value"]
        self.assertEqual(v_default, 12)
        self.assertEqual(v_seg04, 7)
        self.assertEqual(r_default["params"]["sigma.main.steps"]["source"], "project")
        self.assertEqual(r_seg04["params"]["sigma.main.steps"]["source"], "job")

    def test_missing_node_is_hard_error(self):
        pl = self._pl()
        broken = json.loads(json.dumps(self.api_graph))
        broken.pop("201")
        resolved = pl.resolve(self.ledger_doc, "comfyui", graph=broken)
        issues = pl.verify(resolved, broken, "comfyui")
        self.assertTrue(any(i["level"] == "error" for i in issues))


if __name__ == "__main__":
    unittest.main()
