"""Lifecycle (K01-K12) and retrieval-quality tests for the local HNSW knowledge index."""
import hashlib
import json
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

try:
    import numpy as np
    import knowledge_semantic as ks
except ImportError:  # pragma: no cover
    np = None
    ks = None


def _text_vec(text: str, dim: int = 256) -> np.ndarray:
    v = np.zeros(dim, dtype=np.float32)
    compact = "".join(ch for ch in text.lower() if ch.isalnum())
    if not compact:
        v[0] = 1.0
        return v
    for i in range(len(compact)):
        ch = compact[i]
        gram2 = compact[i:i + 2]
        h1 = int.from_bytes(hashlib.sha256(ch.encode()).digest()[:4], "big")
        h2 = int.from_bytes(hashlib.sha256(gram2.encode()).digest()[:4], "big")
        v[h1 % dim] += 0.5
        v[h2 % dim] += 1.0
    n = float(np.linalg.norm(v)) or 1.0
    return v / n


class TrackingEmbedder:
    """Deterministic bigram toy embedder counting document encode calls (thread-safe)."""

    def __init__(self, dim: int = 256):
        self.dim = dim
        self.doc_encoded = 0
        self.calls = []
        self._lock = threading.Lock()

    def reset(self):
        with self._lock:
            self.doc_encoded = 0
            self.calls = []

    def encode(self, texts):
        with self._lock:
            self.doc_encoded += len(texts)
            self.calls.append(list(texts))
        return np.array([_text_vec(t, self.dim) for t in texts], dtype=np.float32)

    def encode_queries(self, queries):
        return np.array([_text_vec(q, self.dim) for q in queries], dtype=np.float32)


def make_contract(paths, *, model="model-a", dim=256, soft_max=1400, min_body=8, embed_version=1):
    return {
        "progressive": {
            "knowledge_entries": {},
            "knowledge_libraries": {},
            "knowledge_architecture": {
                "semantic": {
                    "schema": "knowledge-semantic/v1",
                    "metric": "cosine",
                    "hnsw": {"metric": "cosine", "M": 8, "ef_construction": 64,
                             "ef_search": 32, "top_k": 8},
                    "unitization": {"soft_max_chars": soft_max, "min_body_chars": min_body},
                    "embedding": {
                        "repo": model, "revision": "main", "model_file": "model.onnx",
                        "dimension": dim, "embed_version": embed_version,
                        "query_instruction": "retrieve test directing knowledge",
                    },
                    "retrieval": {"rrf_k": 60, "mmr_lambda": 0.7},
                    "corpus": {"include_knowledge_entries": False, "extra_paths": list(paths)},
                    "domain_assignments": [{"path": p, "domains": ["action", "camera"]} for p in paths],
                    "domains": [{"id": "action", "name": "动作设计"},
                                {"id": "camera", "name": "摄影设计"}],
                }
            },
        },
        "knowledge_entries": {},
    }


def write_md(corpus_root: Path, rel: str, text: str):
    p = corpus_root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def set_corpus_paths(contract, paths):
    sem = contract["progressive"]["knowledge_architecture"]["semantic"]
    sem["corpus"]["extra_paths"] = list(paths)
    sem["domain_assignments"] = [{"path": p, "domains": ["action", "camera"]} for p in paths]


DAMPING_MD = (
    "# 动作动力学\n"
    "## 动作阻尼制动\n"
    "舞蹈动作通过重心控制与惯性余势形成制动和重量感，逐渐减速避免匀速到点硬停，慢板收势适用。\n"
    "## 停顿与爆发\n"
    "动作在峰值前短暂收束停顿，随后在节拍重音瞬间爆发加速，形成强烈速度反差。\n"
)
CAMERA_MD = (
    "# 摄影运动\n"
    "## 摄影机制动\n"
    "摄影机跟随舞者移动时保持惯性余韵，急停后保留轻微推进与回稳，配合身体阻尼。\n"
)


@unittest.skipIf(np is None or ks is None, "numpy / knowledge_semantic unavailable")
class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.base = Path(self._td.name)
        self.corpus = self.base / "corpus"
        self.idir = self.base / "cache" / "index"
        write_md(self.corpus, "knowledge/damping.md", DAMPING_MD)
        write_md(self.corpus, "knowledge/camera.md", CAMERA_MD)
        self.paths = ["knowledge/damping.md", "knowledge/camera.md"]
        self.contract = make_contract(self.paths)
        self.emb = TrackingEmbedder()

    def tearDown(self):
        self._td.cleanup()

    def build(self, **kw):
        return ks.build_index(contract=self.contract, index_path=self.idir,
                              corpus_root=self.corpus, embedder=self.emb, **kw)

    def search(self, queries, **kw):
        return ks.semantic_search(queries, contract=self.contract, index_path=self.idir,
                                  corpus_root=self.corpus, embedder=self.emb, **kw)

    def test_snapshot_identity_changes_with_encoder_and_catalog(self):
        sem = ks.semantic_cfg(self.contract)
        with mock.patch.dict("os.environ", {"H3AV_KNOWLEDGE_MODEL_DIR": str(self.base)}):
            model = self.base / "model.onnx"
            model.write_bytes(b"version1")
            self.build()
            model.write_bytes(b"version-two")
            self.assertEqual(self.search("a", auto_refresh=False)["status"], "INDEX_INCOMPATIBLE")
            self.assertTrue(self.search("a")["auto_refreshed"])
            sem["embedding"]["max_seq_length"] = 512
            self.assertEqual(self.search("a", auto_refresh=False)["status"], "INDEX_INCOMPATIBLE")
            self.build()
            sem["domain_assignments"][0]["domains"] = ["camera"]
            self.assertEqual(self.search("a", auto_refresh=False)["status"], "INDEX_STALE")

    def test_one_snapshot_per_search_and_independent_questions(self):
        self.build()
        questions = ["舞蹈动作通过重心控制与惯性余势形成制动", "摄影机跟随舞者移动时保持惯性余韵"]
        expected = [self.search(q, limit=1)["results"][0]["unit_id"] for q in questions]
        self.assertEqual(len(set(expected)), 2)
        with mock.patch.object(ks.HNSWIndex, "load", wraps=ks.HNSWIndex.load) as load:
            result = self.search(questions, limit=2, mmr=True)
            self.assertEqual(load.call_count, 1)
        self.assertEqual(result["retrieval_backend"], "exact_cosine")
        self.assertEqual([x["unit_id"] for x in result["results"]], expected)
        less = self.search(questions, limit=1, exact=False)
        self.assertEqual(less["retrieval_backend"], "hnsw")
        self.assertEqual(less["queries_without_top_hit"], questions[1:])

    def test_parent_budget_and_repeated_heading_scope(self):
        path = self.paths[0]
        set_corpus_paths(self.contract, [path])
        write_md(self.corpus, path,
                 "# 方法\n## 第一组\n### 重复标题\n第一段具体正文文字\n"
                 "### 相邻标题\n第二段具体正文文字\n## 第二组\n### 重复标题\n第三段具体正文文字\n")
        self.build()
        r = self.search("正文", detail="l3")["results"]
        self.assertEqual(len(r), 3)
        self.assertEqual(sum("text" in x for x in r), 2)
        delivered = {x["unit_id"] for x in r if "text" in x}
        self.assertIn(next(x["text_ref"] for x in r if "text_ref" in x), delivered)
        ks.semantic_cfg(self.contract)["retrieval"]["parent_max_chars"] = 12
        small = self.search("正文", detail="l3")["results"]
        self.assertTrue(all(x["parent_skipped"] == "size" for x in small))
        self.assertEqual(len({x["text"] for x in small}), 3)
        self.assertTrue(all(x["locator"] in x["chapter_command"] for x in small))

        with mock.patch.object(ks.ka, "REPO", self.corpus):
            for row in small:
                hit = ks.ka.chapter(path, locator=row["locator"],
                                    line=int(row["chapter_command"].split("--line ")[1]),
                                    contract=self.contract)
                self.assertEqual(hit["status"], "OK")
                self.assertIn(row["text"], hit["text"])
            stale = ks.ka.chapter(path, locator="### 重复标题", line=2, contract=self.contract)
            self.assertEqual(stale["status"], "LOCATOR_UNRESOLVED")

    def test_editorial_evidence_scope_and_retirement(self):
        path = self.paths[0]
        set_corpus_paths(self.contract, [path])
        write_md(self.corpus, path, "# 资料\n## 样例\n> 知识性质：实测案例\n\n样例正文保留独立来源\n"
                 "### 过期\n> 知识性质：已淘汰\n\n禁止泄漏的旧原文\n"
                 "## 归因\n> 知识性质：失败观察\n\n仍需实际验证归因\n")
        self.build()
        rows = self.search("样例", detail="l3")["results"]
        self.assertEqual({x["authority"] for x in rows}, {"case_evidence", "failure_observation"})
        self.assertTrue(all("禁止泄漏" not in x["text"] for x in rows))
        self.assertTrue(all(x["parent_skipped"] == "retired_section" for x in rows))

    def test_k01_new_markdown_knowledge_auto_indexed(self):
        self.build()
        self.assertEqual(ks.index_status(self.contract, index_path=self.idir, corpus_root=self.corpus)["status"], "ready")
        write_md(self.corpus, "knowledge/jelly.md",
                 "# 生物发光造型\n## 荧光水母伞裙旋辉\n半透明伞裙在旋转时呈现荧光水母般的层叠辉光与悬浮漂浮轨迹。\n")
        paths = self.paths + ["knowledge/jelly.md"]
        set_corpus_paths(self.contract, paths)
        res = self.search("荧光水母般的层叠辉光旋转漂浮")
        self.assertEqual(res["status"], "OK")
        self.assertTrue(res["auto_refreshed"])
        self.assertEqual(res["results"][0]["path"], "knowledge/jelly.md")
        self.assertEqual(ks.index_status(self.contract, index_path=self.idir, corpus_root=self.corpus)["status"], "ready")

    def test_k02_single_section_edit_reencodes_only_changed_units(self):
        self.build()
        self.emb.reset()
        edited = DAMPING_MD.replace("形成强烈速度反差", "形成海浪般层层推进的爆发反差")
        write_md(self.corpus, "knowledge/damping.md", edited)
        out = self.build()
        self.assertTrue(out["rebuilt"])
        self.assertEqual(out["reencoded"], 1, f"expected only 1 changed unit, stats={out}")
        self.assertEqual(self.emb.doc_encoded, 1)
        self.assertEqual(out["cache_hits"], out["units"] - 1)
        res = self.search("海浪般层层推进的爆发反差", detail="l2", limit=3)
        hit_texts = [r.get("text", "") for r in res["results"]]
        self.assertTrue(any("海浪般层层推进的爆发反差" in t for t in hit_texts))

    def test_k03_deleted_file_never_recalled_and_cache_pruned(self):
        self.build()
        vc_path = self.idir.parent / "vector_cache.npz"
        with np.load(vc_path) as z:
            before_keys = len(z["keys"])
        self.assertTrue(self.search("摄影机急停惯性余韵", limit=3)["results"])
        (self.corpus / "knowledge/camera.md").unlink()
        set_corpus_paths(self.contract, ["knowledge/damping.md"])
        res = self.search("摄影机急停惯性余韵", limit=8)
        self.assertEqual(res["status"], "OK")
        self.assertTrue(all(r["path"] != "knowledge/camera.md" for r in res["results"]))
        with np.load(vc_path) as z:
            after_keys = len(z["keys"])
        self.assertLess(after_keys, before_keys)
        manifest = json.loads((self.idir / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("knowledge/camera.md", manifest["files"])

    def test_k04_rename_updates_path_and_reuses_vectors(self):
        self.build()
        (self.corpus / "knowledge/camera.md").rename(self.corpus / "knowledge/camera_motion.md")
        set_corpus_paths(self.contract, ["knowledge/damping.md", "knowledge/camera_motion.md"])
        self.emb.reset()
        out = self.build()
        self.assertEqual(out["reencoded"], 0)
        self.assertEqual(self.emb.doc_encoded, 0)
        self.assertEqual(out["cache_hits"], out["units"])
        res = self.search("摄影机急停后轻微推进回稳", limit=5)
        paths = [r["path"] for r in res["results"]]
        self.assertIn("knowledge/camera_motion.md", paths)
        self.assertNotIn("knowledge/camera.md", paths)
        self.assertEqual(len({r["unit_id"] for r in res["results"]}), len(res["results"]))

    def test_k05_merge_removes_stale_units_and_keeps_merged_wisdom(self):
        write_md(self.corpus, "knowledge/dup_a.md",
                 "## 重心余势入门\n重心后移配合呼气延长形成动作收势的稳定支撑感。\n")
        write_md(self.corpus, "knowledge/dup_b.md",
                 "## 重心余势补充\n手腕末端的延迟跟随能让重心余势呈现丝绢般的柔化质感。\n")
        set_corpus_paths(self.contract, ["knowledge/dup_a.md", "knowledge/dup_b.md"])
        self.build()
        # Merge unique insight into A, delete B.
        write_md(self.corpus, "knowledge/dup_a.md",
                 "## 重心余势统一机制\n重心后移配合呼气延长形成稳定支撑，手腕末端延迟跟随带来丝绢般柔化质感。\n")
        (self.corpus / "knowledge/dup_b.md").unlink()
        set_corpus_paths(self.contract, ["knowledge/dup_a.md"])
        res = self.search("手腕末端延迟跟随丝绢般柔化质感", limit=5)
        self.assertEqual(res["status"], "OK")
        self.assertTrue(all(r["path"] == "knowledge/dup_a.md" for r in res["results"]))
        ids = [r["unit_id"] for r in res["results"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_k06_two_agents_concurrent_refresh_produce_clean_index(self):
        def run_one(_):
            return self.build(force=True)

        with ThreadPoolExecutor(max_workers=2) as pool:
            outs = list(pool.map(run_one, range(2)))
        self.assertTrue(all(o["status"] == "ready" for o in outs))
        st = ks.index_status(self.contract, index_path=self.idir, corpus_root=self.corpus)
        self.assertEqual(st["status"], "ready")
        leftovers = [p.name for p in self.idir.parent.iterdir()
                     if ".staging." in p.name or ".old." in p.name]
        self.assertEqual(leftovers, [])
        res = self.search("动作阻尼制动", limit=5)
        self.assertEqual(res["status"], "OK")
        self.assertTrue(res["results"])

    def test_k07_corpus_mutation_during_build_never_falsely_ready(self):
        # Case A: mutation happens once -> retry converges on new fingerprint.
        orig_encode = self.emb.encode
        state = {"mutated": False}

        def mutating_once(texts):
            vecs = orig_encode(texts)
            if not state["mutated"] and texts:
                state["mutated"] = True
                write_md(self.corpus, "knowledge/camera.md", CAMERA_MD + "\n补充：跟拍制动后再加一句惯性余韵。\n")
            return vecs

        self.emb.encode = mutating_once
        out = self.build(max_attempts=3)
        self.assertEqual(out["status"], "ready")
        self.assertEqual(out["attempt"], 2)
        self.assertEqual(ks.index_status(self.contract, index_path=self.idir, corpus_root=self.corpus)["status"], "ready")

        # Case B: concurrent writer edits corpus during every graph build (even with 100% vector cache hits).
        real_hnsw = ks.HNSWIndex

        def mutate_then_build(*args, **kwargs):
            write_md(self.corpus, "knowledge/damping.md",
                     DAMPING_MD + f"\n\n并发写入扰动 {time_ns()}。\n")
            return real_hnsw(*args, **kwargs)

        with mock.patch.object(ks, "HNSWIndex", side_effect=mutate_then_build):
            with self.assertRaises(RuntimeError):
                self.build(max_attempts=2)
        st = ks.index_status(self.contract, index_path=self.idir, corpus_root=self.corpus)
        self.assertIn(st["status"], ("stale", "not_built"))

    def test_k08_model_or_template_change_invalidates_old_vectors(self):
        self.build()
        sem = self.contract["progressive"]["knowledge_architecture"]["semantic"]
        sem["embedding"]["repo"] = "model-b"
        sem["embedding"]["embed_version"] = 2
        st = ks.index_status(self.contract, index_path=self.idir, corpus_root=self.corpus)
        self.assertEqual(st["status"], "incompatible")
        emb_b = TrackingEmbedder()
        res = ks.semantic_search("动作阻尼制动", contract=self.contract, index_path=self.idir,
                                 corpus_root=self.corpus, embedder=emb_b)
        self.assertEqual(res["status"], "OK")
        self.assertTrue(res["auto_refreshed"])
        self.assertEqual(res["model"], "model-b")
        self.assertEqual(emb_b.doc_encoded, st["units"], "model switch must re-encode every unit")
        with np.load(self.idir.parent / "vector_cache.npz") as z:
            self.assertEqual(len(z["keys"]), st["units"], "old namespace vectors pruned after migration")

    def test_k09_corrupt_bundle_detected_and_recovered_or_explicit_fallback(self):
        self.build()
        (self.idir / "units.json").write_bytes(b"{broken json")
        self.assertEqual(ks.index_status(self.contract, index_path=self.idir, corpus_root=self.corpus)["status"], "corrupt")
        off = self.search("动作阻尼", auto_refresh=False)
        self.assertEqual(off["status"], "INDEX_CORRUPT")
        recovered = self.search("动作阻尼")
        self.assertEqual(recovered["status"], "OK")
        self.assertTrue(recovered["auto_refreshed"])

        # Corrupt adjacency count in graph metadata via units mismatch.
        manifest = json.loads((self.idir / "manifest.json").read_text(encoding="utf-8"))
        manifest["units"] = manifest["units"] + 5
        (self.idir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.assertEqual(ks.index_status(self.contract, index_path=self.idir, corpus_root=self.corpus)["status"], "corrupt")

        with mock.patch.object(ks, "_build_index_locked", side_effect=RuntimeError("simulated disk failure")):
            failed = self.search("动作阻尼")
        self.assertEqual(failed["status"], "INDEX_UNAVAILABLE")
        self.assertIn("fallback", failed)
        self.assertNotEqual(failed["status"], "OK")

    def test_k10_no_change_refresh_does_not_reencode_or_rebuild(self):
        self.build()
        self.emb.reset()
        r1 = self.build()
        r2 = self.build()
        self.assertFalse(r1["rebuilt"])
        self.assertFalse(r2["rebuilt"])
        self.assertEqual(self.emb.doc_encoded, 0)
        forced = self.build(force=True)
        self.assertTrue(forced["rebuilt"])
        self.assertEqual(forced["reencoded"], 0)
        self.assertEqual(self.emb.doc_encoded, 0)
        self.assertEqual(forced["cache_hits"], forced["units"])

    def test_k11_remove_and_readd_restores_without_duplicates(self):
        unique_sentence = "银铃碰撞十二次后停驻在左肩前方的静定姿态。"
        write_md(self.corpus, "knowledge/special.md", f"## 静定姿态\n{unique_sentence}\n")
        set_corpus_paths(self.contract, self.paths + ["knowledge/special.md"])
        self.build()
        # Remove and rebuild.
        set_corpus_paths(self.contract, self.paths)
        self.build()
        gone = self.search("银铃碰撞十二次左肩静定", limit=5)
        self.assertFalse(any(r["path"] == "knowledge/special.md" for r in gone["results"]))
        # Re-add exact content and refresh.
        write_md(self.corpus, "knowledge/special.md", f"## 静定姿态\n{unique_sentence}\n")
        set_corpus_paths(self.contract, self.paths + ["knowledge/special.md"])
        back = self.search("银铃碰撞十二次左肩静定", limit=5)
        hits = [r for r in back["results"] if r["path"] == "knowledge/special.md"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(len({r["unit_id"] for r in back["results"]}), len(back["results"]))

    def test_k12_after_main_upgrade_first_search_uses_new_version(self):
        self.build()
        # Simulate git pull updating Markdown content on disk.
        write_md(self.corpus, "knowledge/damping.md",
                 DAMPING_MD.replace("逐渐减速避免匀速到点硬停", "非线性减速并在末端保留三重阻尼回弹"))
        res = self.search("三重阻尼回弹非线性减速", detail="l2", limit=3)
        self.assertEqual(res["status"], "OK")
        self.assertTrue(res["auto_refreshed"])
        self.assertTrue(any("三重阻尼回弹" in r.get("text", "") for r in res["results"]))
        st = ks.index_status(self.contract, index_path=self.idir, corpus_root=self.corpus)
        self.assertEqual(st["status"], "ready")


    def test_cross_route_business_tags_do_not_block_semantic_recall(self):
        # Register an entry explicitly scoped to dance only; query from drama route.
        self.contract["progressive"]["knowledge_entries"] = {
            "L1.dance_only_demo": {"layer": "L1", "paths": [{"path": "knowledge/camera.md"}], "routes": ["dance"]},
            "L3.isolated_demo": {"layer": "L3", "paths": [{"path": "knowledge/damping.md"}], "style": True},
        }
        # L3 excluded file must stay excluded (project/default isolation) while route-tagged L1 is cross-recallable.
        self.build()
        res = self.search("摄影机急停后轻微推进与回稳", route="drama", limit=8)
        self.assertEqual(res["status"], "OK")
        cam_hits = [r for r in res["results"] if r["path"] == "knowledge/camera.md"]
        self.assertTrue(cam_hits)
        self.assertTrue(all(r["cross_route"] is True for r in cam_hits))
        self.assertTrue(all(r["state"] != "excluded" for r in res["results"]))

    def test_new_markdown_in_include_dirs_needs_zero_json_edit(self):
        auto_dir = self.corpus / "knowledge" / "auto"
        write_md(self.corpus, "knowledge/auto/seed.md",
                 "## 目录默认种子知识\n镜头横向滑移时保持主体在视觉重心，适合交代环境层次。\n")
        sem = self.contract["progressive"]["knowledge_architecture"]["semantic"]
        sem["corpus"]["include_dirs"] = ["knowledge/auto/"]
        set_corpus_paths(self.contract, ["knowledge/auto/seed.md"])
        sem["domain_assignments"] = [{"prefix": "knowledge/auto/", "domains": ["camera"]}]
        ks.build_index(contract=self.contract, index_path=self.idir, corpus_root=self.corpus, embedder=self.emb)
        # Drop a brand new Markdown file into the declared directory WITHOUT editing contract JSON.
        write_md(self.corpus, "knowledge/auto/new_note.md",
                 "## 狭缝光斑遮挡转场\n人物穿过门缝窄光带时让前景阴影短暂吞没轮廓，再在另一侧暖光中显形完成转场。\n")
        res = self.search("门缝窄光带阴影吞没轮廓显形转场", limit=5)
        self.assertEqual(res["status"], "OK")
        hits = [r for r in res["results"] if r["path"] == "knowledge/auto/new_note.md"]
        self.assertTrue(hits)
        self.assertEqual(hits[0]["domains"], ["camera"])

    def test_semantic_dependency_auto_bootstrap_invokes_pinned_requirements_on_missing_import(self):
        import knowledge_embed as ke
        from unittest import mock
        calls = []

        class FakeProc:
            returncode = 0
            stdout = "ok"
            stderr = ""

        real_import = __import__

        def fake_import(name, *args, **kwargs):
            if name in ("onnxruntime", "tokenizers") and not calls:
                raise ImportError(f"simulated missing {name}")
            if name == "runtime_paths":
                class RT:
                    @staticmethod
                    def find_python():
                        return ["python"]
                return RT
            return real_import(name, *args, **kwargs)

        orig_run = __import__("subprocess").run
        state = {"pip_called": False}

        def fake_run(cmd, **kwargs):
            if "-m" in cmd and "pip" in cmd:
                state["pip_called"] = True
                calls.append(cmd)
            return FakeProc()

        import builtins
        orig_builtins_import = builtins.__import__

        def bi(name, *a, **kw):
            if name == "onnxruntime" and not state["pip_called"]:
                raise ImportError("simulated missing onnxruntime")
            if name == "tokenizers" and not state["pip_called"]:
                raise ImportError("simulated missing tokenizers")
            if name == "runtime_paths":
                return type("RTMod", (), {"find_python": staticmethod(lambda: ["python"])})
            return orig_builtins_import(name, *a, **kw)

        fake_ort = type("OrtMod", (), {})()
        fake_tok = type("TokMod", (), {"Tokenizer": object})()

        def bi2(name, *a, **kw):
            if name == "onnxruntime" and state["pip_called"]:
                return fake_ort
            if name == "tokenizers" and state["pip_called"]:
                return fake_tok
            return bi(name, *a, **kw)

        with mock.patch.object(builtins, "__import__", side_effect=bi2), \
             mock.patch("subprocess.run", side_effect=fake_run):
            ort, tok = ke._load_ort_deps()
        self.assertTrue(state["pip_called"])
        self.assertEqual(ort, fake_ort)
        self.assertTrue(any("requirements-knowledge.txt" in x for x in calls[0]))


def time_ns() -> int:
    import time
    return time.time_ns()


@unittest.skipIf(np is None or ks is None, "numpy / knowledge_semantic unavailable")
class RetrievalQualityTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.base = Path(self._td.name)
        self.corpus = self.base / "corpus"
        self.idir = self.base / "cache" / "index"
        self.emb = TrackingEmbedder()

    def tearDown(self):
        self._td.cleanup()

    def test_contextual_embedding_and_parent_child_progressive_detail(self):
        rel = "knowledge/dynamics.md"
        write_md(self.corpus, rel,
                 "# 运动篇\n"
                 "## 动作阻尼与动力学\n"
                 "阻尼动力学通过速度曲线而非姿态摆拍塑造重量，核心在于力与惯性的先后传递。\n"
                 "### 制动与余势\n"
                 "末端保留短暂惯性余势，手腕比躯干晚半拍停下，避免全身瞬间僵住。\n"
                 "### 摄影机弹簧制动\n"
                 "摄影机以轻微过冲后回弹模拟弹簧阻尼，不宜在慢歌中过度使用。\n")
        contract = make_contract([rel], soft_max=500)
        units = ks.extract_units(contract, corpus_root=self.corpus)
        child = next(u for u in units if u["locator"] == "### 制动与余势")
        self.assertEqual(child["parent_locator"], "## 动作阻尼与动力学")
        self.assertTrue(child["_embed_text"].startswith("知识域：动作设计、摄影设计\n章节："))
        self.assertIn("制动与余势", child["_embed_text"])

        ks.build_index(contract=contract, index_path=self.idir, corpus_root=self.corpus, embedder=self.emb)
        l1 = ks.semantic_search("手腕比躯干晚半拍停下", contract=contract, index_path=self.idir,
                                corpus_root=self.corpus, embedder=self.emb, detail="l1", limit=3)
        self.assertEqual(l1["status"], "OK")
        self.assertTrue(all("text" not in r for r in l1["results"]))
        top = next(r for r in l1["results"] if r["locator"] == "### 制动与余势")
        self.assertEqual(top["parent_locator"], "## 动作阻尼与动力学")
        self.assertIn("excerpt", top)

        l2 = ks.semantic_search("手腕比躯干晚半拍停下", contract=contract, index_path=self.idir,
                                corpus_root=self.corpus, embedder=self.emb, detail="l2", limit=1)
        self.assertIn("末端保留短暂惯性余势", l2["results"][0]["text"])
        self.assertNotIn("摄影机以轻微过冲", l2["results"][0]["text"])

        l3 = ks.semantic_search("手腕比躯干晚半拍停下", contract=contract, index_path=self.idir,
                                corpus_root=self.corpus, embedder=self.emb, detail="l3", limit=1)
        parent_text = l3["results"][0]["text"]
        self.assertIn("力与惯性的先后传递", parent_text)
        self.assertIn("摄影机以轻微过冲", parent_text)

    def test_rrf_fusion_mmr_section_collapse_and_exact_benchmark(self):
        rel = "knowledge/long.md"
        # Long multi-paragraph section so soft_max splits it into several parts.
        paras = "\n\n".join(
            f"第{i}段：阻尼减速与重量感训练，手腕延迟跟随与重心控制结合，形成连续的身体波浪余势。" for i in range(12))
        write_md(self.corpus, rel, f"# 长节\n## 综合阻尼长章\n{paras}\n")
        contract = make_contract([rel], soft_max=180)
        ks.build_index(contract=contract, index_path=self.idir, corpus_root=self.corpus, embedder=self.emb)
        res = ks.semantic_search(["手腕延迟跟随与重心控制", "阻尼减速与重量感训练"],
                                 contract=contract, index_path=self.idir, corpus_root=self.corpus,
                                 embedder=self.emb, limit=5, detail="l1")
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["fusion"], "rrf")
        locs = [(r["path"], r["locator"]) for r in res["results"]]
        self.assertEqual(len(locs), len(set(locs)), "same section must not be returned multiple times")
        self.assertTrue(all(len(r["matched_queries"]) == 2 for r in res["results"]))

        mmr_res = ks.semantic_search(["阻尼减速", "重心控制"], contract=contract, index_path=self.idir,
                                     corpus_root=self.corpus, embedder=self.emb, limit=3, mmr=True)
        self.assertEqual(mmr_res["fusion"], "rrf+mmr")

        exact_res = ks.semantic_search(["手腕延迟跟随与重心控制"], contract=contract, index_path=self.idir,
                                       corpus_root=self.corpus, embedder=self.emb, exact=True, limit=5)
        self.assertEqual(exact_res["retrieval_backend"], "exact_cosine")
        self.assertGreaterEqual(exact_res["available_units"], len(exact_res["results"]))
        self.assertEqual(exact_res["results"][0]["locator"], res["results"][0]["locator"])

        bench = ks.benchmark_index(contract=contract, index_path=self.idir, sample_size=6, top_k=5,
                                   embedder=self.emb, corpus_root=self.corpus)
        self.assertEqual(bench["status"], "OK")
        self.assertGreaterEqual(bench["hnsw_recall_at_k_vs_exact"], 0.8)


if __name__ == "__main__":
    unittest.main()
