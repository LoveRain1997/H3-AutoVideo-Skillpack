# -*- coding: utf-8 -*-
"""Local ONNX text embedding for semantic knowledge retrieval (Qwen3-Embedding).

Uses ONNX Runtime CPU + HuggingFace tokenizers (no torch, no external service,
no GPU requirement). Model weights and derived vectors live in the user cache
directory outside the repository, keyed by content hashes so unchanged units are
never re-embedded on rebuild.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import urllib.request
from pathlib import Path

import numpy as np


def cache_root() -> Path:
    raw = os.environ.get("H3AV_KNOWLEDGE_CACHE", "").strip()
    return Path(raw).expanduser() if raw else (Path.home() / ".cache" / "h3av" / "knowledge")


def model_dir_for(emb_cfg: dict) -> Path:
    raw = os.environ.get("H3AV_KNOWLEDGE_MODEL_DIR", "").strip()
    if raw:
        return Path(raw).expanduser()
    slug = emb_cfg.get("cache_dirname") or emb_cfg["repo"].split("/")[-1].lower()
    return cache_root() / "models" / slug


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    # Local model downloads must not be routed through an unreachable system HTTP proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=120) as resp, part.open("wb") as out:
            shutil.copyfileobj(resp, out, length=1024 * 1024)
        if part.stat().st_size == 0:
            raise OSError(f"empty download from {url}")
        part.replace(dest)
    finally:
        if part.exists():
            part.unlink(missing_ok=True)


_DEP_INSTALL_LOCK = None


def _load_ort_deps():
    """Import onnxruntime/tokenizers, auto-preparing optional deps once on normal installs.

    The scope of automatic installation is only the repository's pinned
    config/requirements-knowledge.txt for the current Python interpreter.
    """
    global _DEP_INSTALL_LOCK
    import threading
    if _DEP_INSTALL_LOCK is None:
        _DEP_INSTALL_LOCK = threading.Lock()
    try:
        import onnxruntime as ort
        from tokenizers import Tokenizer
        return ort, Tokenizer
    except ImportError:
        pass
    with _DEP_INSTALL_LOCK:
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
            return ort, Tokenizer
        except ImportError:
            pass
        import os
        import subprocess
        from runtime_paths import find_python
        req = Path(__file__).resolve().parents[1] / "config" / "requirements-knowledge.txt"
        env = {k: v for k, v in os.environ.items()
               if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
        proc = subprocess.run(
            [*find_python(), "-m", "pip", "install", "-r", str(req)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=600, env=env)
        if proc.returncode != 0:
            raise RuntimeError(
                f"语义检索自动安装本地依赖失败（可手动执行 python -m pip install -r {req}）："
                + proc.stderr[-800:]) from None
        try:
            import importlib
            importlib.invalidate_caches()
            import onnxruntime as ort
            from tokenizers import Tokenizer
            return ort, Tokenizer
        except ImportError as exc:
            raise RuntimeError("已执行依赖安装但仍无法导入 onnxruntime/tokenizers，请检查当前 Python 环境") from exc


def ensure_model_files(emb_cfg: dict, model_dir: Path | None = None, *, progress=None) -> Path:
    mdir = model_dir or model_dir_for(emb_cfg)
    mdir.mkdir(parents=True, exist_ok=True)
    endpoint = (os.environ.get("H3AV_HF_ENDPOINT") or os.environ.get("HF_ENDPOINT")
                or emb_cfg.get("default_endpoint") or "https://hf-mirror.com").rstrip("/")
    repo = emb_cfg["repo"]
    rev = emb_cfg.get("revision", "main")
    for rel in emb_cfg["files"]:
        local_name = emb_cfg.get("local_names", {}).get(rel, Path(rel).name)
        dest = mdir / local_name
        if dest.is_file() and dest.stat().st_size > 0:
            continue
        url = f"{endpoint}/{repo}/resolve/{rev}/{rel}"
        if progress:
            progress(f"下载模型文件 {rel} <- {url}")
        _download(url, dest)
    model_file = emb_cfg["model_file"]
    if not (mdir / model_file).is_file():
        raise FileNotFoundError(f"embedding model missing: {mdir / model_file}")
    return mdir


class Qwen3OnnxEmbedder:
    """Single-pass Qwen3 ONNX embedding with last-token pooling and L2 normalization."""

    def __init__(self, model_dir: Path, emb_cfg: dict, *, num_threads: int | None = None):
        ort, Tokenizer = _load_ort_deps()
        model_path = Path(model_dir) / emb_cfg["model_file"]
        if not model_path.is_file():
            raise FileNotFoundError(f"模型文件不存在：{model_path}；先运行 knowledge index --build")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = int(num_threads or min(16, os.cpu_count() or 8))
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(str(model_path), sess_options=opts,
                                           providers=["CPUExecutionProvider"])
        self.emb_cfg = emb_cfg
        self.max_seq = int(emb_cfg.get("max_seq_length", 1024))
        self.batch_size = int(emb_cfg.get("batch_size", 16))
        self.query_instruction = emb_cfg.get("query_instruction", "")
        self.input_names = {i.name for i in self.session.get_inputs()}
        self.past_specs = []
        for spec in self.session.get_inputs():
            if spec.name.startswith("past_key_values."):
                dims = list(spec.shape)
                kv_heads = int(dims[1]) if isinstance(dims[1], int) and dims[1] > 0 else 8
                head_dim = int(dims[3]) if isinstance(dims[3], int) and dims[3] > 0 else 128
                self.past_specs.append((spec.name, kv_heads, head_dim))
        output_names = [o.name for o in self.session.get_outputs()]
        self.output_name = "last_hidden_state" if "last_hidden_state" in output_names else output_names[0]
        self.tokenizer = Tokenizer.from_file(str(Path(model_dir) / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=self.max_seq)
        pad_id = 151643
        cfg_path = Path(model_dir) / "tokenizer_config.json"
        if cfg_path.is_file():
            tcfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            raw_pad = tcfg.get("pad_token_id") or tcfg.get("eos_token_id")
            if isinstance(raw_pad, int):
                pad_id = raw_pad
        self.pad_id = pad_id

    def encode(self, texts: list[str], *, batch_size: int | None = None) -> np.ndarray:
        """Encode each text at its exact token length without cross-text padding.

        This ONNX export contains per-tensor DynamicQuantizeLinear nodes whose scale
        depends on the whole batch tensor; padding or batch neighbors otherwise shift
        embeddings (breaking cache consistency and query/document comparability).
        Exact unpadded single-sequence passes are also faster on int8 CPU (GEMV).
        """
        if not texts:
            dim = int(self.emb_cfg.get("dimension", 1024))
            return np.zeros((0, dim), dtype=np.float32)
        dim = int(self.emb_cfg.get("dimension", 1024))
        result = np.zeros((len(texts), dim), dtype=np.float32)
        for row, text in enumerate(texts):
            tok_ids = self.tokenizer.encode(text).ids[:self.max_seq]
            seq_len = len(tok_ids)
            ids = np.array([tok_ids], dtype=np.int64)
            mask = np.ones((1, seq_len), dtype=np.int64)
            feeds = {"input_ids": ids, "attention_mask": mask}
            if "position_ids" in self.input_names:
                feeds["position_ids"] = np.arange(seq_len, dtype=np.int64)[None, :]
            for name, kv_heads, head_dim in self.past_specs:
                feeds[name] = np.zeros((1, kv_heads, 0, head_dim), dtype=np.float32)
            hidden = self.session.run([self.output_name], feeds)[0][0, seq_len - 1].astype(np.float32)
            norm = float(np.linalg.norm(hidden)) or 1.0
            result[row] = hidden / norm
        return result

    def encode_queries(self, queries: list[str]) -> np.ndarray:
        if self.query_instruction:
            wrapped = [f"Instruct: {self.query_instruction}\nQuery:{q}" for q in queries]
        else:
            wrapped = list(queries)
        return self.encode(wrapped, batch_size=min(8, self.batch_size))


class VectorCache:
    """Content-hash keyed embedding cache (deterministic mechanical cache only)."""

    def __init__(self, cache_path: Path, namespace: str):
        self.path = cache_path
        self.namespace = namespace
        self._map: dict[str, np.ndarray] | None = None
        self.last_stats: dict = {"encoded": 0, "cache_hits": 0, "pruned": 0}

    def _key(self, text: str) -> str:
        return hashlib.sha256((self.namespace + "\0" + text).encode("utf-8")).hexdigest()

    def _load(self) -> dict[str, np.ndarray]:
        if self._map is not None:
            return self._map
        self._map = {}
        if self.path.is_file():
            try:
                with np.load(self.path, allow_pickle=False) as z:
                    keys = z["keys"].tolist()
                    vecs = z["vectors"]
                for i, k in enumerate(keys):
                    self._map[str(k)] = np.asarray(vecs[i], dtype=np.float32)
            except (OSError, ValueError, KeyError):
                self._map = {}
        return self._map

    def encode_with_cache(self, texts: list[str], embedder: Qwen3OnnxEmbedder, *,
                          use_cache: bool = True) -> np.ndarray:
        """Encode texts via content-hash cache; prune keys absent from current corpus.

        ``use_cache=False`` forces fresh encoding of every text (model migration or
        explicit full rebuild) and replaces cache contents for the active set.
        """
        import uuid
        cache = self._load() if use_cache else {}
        keys = [self._key(t) for t in texts]
        missing_keys = list(dict.fromkeys(k for k in keys if k not in cache))
        text_by_key: dict[str, str] = {}
        for k, t in zip(keys, texts):
            text_by_key.setdefault(k, t)
        if missing_keys:
            ordered_missing = [text_by_key[k] for k in missing_keys]
            vecs = np.asarray(embedder.encode(ordered_missing), dtype=np.float32)
            for k, v in zip(missing_keys, vecs):
                cache[k] = v
        keep = set(keys)
        pruned = sum(1 for k in cache if k not in keep)
        if pruned:
            cache = {k: v for k, v in cache.items() if k in keep}
        self._map = cache
        if missing_keys or pruned or not use_cache:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            all_keys = list(cache)
            arr = (np.stack([cache[k] for k in all_keys]).astype(np.float32)
                   if all_keys else np.zeros((0, 0), dtype=np.float32))
            tmp = self.path.with_name(
                f"{self.path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.npz")
            try:
                np.savez(tmp, keys=np.asarray(all_keys), vectors=arr)
                tmp.replace(self.path)
            finally:
                if tmp.exists():
                    tmp.unlink(missing_ok=True)
        self.last_stats = {
            "encoded": len(missing_keys),
            "cache_hits": len(keys) - len(missing_keys),
            "pruned": pruned,
        }
        if not keys:
            dim = int(getattr(embedder, "emb_cfg", {}).get("dimension", 1024))
            return np.zeros((0, dim), dtype=np.float32)
        return np.stack([cache[k] for k in keys]).astype(np.float32)
