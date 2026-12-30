"""通用音频工具集：语音修复、转写与说话人分段、音轨分离、换声与扒谱。

能力归属在 capability-catalog（audio.speech_restoration / audio.transcription /
audio.source_separation / audio.voice_conversion / audio.score_transcription），
本地实现由 audio.cpp 运行时（MossFormer2、Voice Isolator、MOSS-Transcribe-Diarize、
BS-RoFormer、SheetSage2、Seed-VC）与 Bandit v2（PyTorch）承担。

本模块有两面：
- 宿主面（h3av audio repair|transcribe|separate|convert-voice|sheet 调用）：只做
  参数校验、路径与哈希、GPU 租约和工作进程编排，不在宿主进程导入推理库。
- 工作进程面（`python audio_workshop.py _worker`，在 services/audio-cpp/.venv 里跑）：
  加载模型、执行请求、把结果写进工作目录的 out/ 与 out/worker.json。

默认只输出执行计划；--execute 才真正推理。产物落在
audio/workshop/<tool>/<request_digest>/，是候选结果，不自动成为已授权资产。
"""

import argparse
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

RUNTIME_FILES = ("audiocpp.dll", "ggml-cuda.dll", "ggml-cpu-x64.dll", "cudart64_12.dll")
MODEL_RATE = 48000
BANDIT_RATE = 44100

# 每个工具：能力 ID、匹配特性、本地引擎、权重（相对 models/audio-cpp）、输入/输出约定。
TOOLS = {
    "denoise": {
        "title": "语音降噪",
        "capability": "audio.speech_restoration",
        "feature": "denoise",
        "engine": "audio_cpp",
        "family": "mossformer2",
        "task": "s2s",
        "weight": "denoise/mossformer2-se-48k-f32.gguf",
        "rate": MODEL_RATE,
        "channels": 1,
        "outputs": ("result.wav",),
        "min_free_mb": 4096,
    },
    "isolate": {
        "title": "人声提取",
        "capability": "audio.speech_restoration",
        "feature": "isolate",
        "engine": "audio_cpp",
        "family": "voice_isolator",
        "task": "s2s",
        "weight": "isolate/voice-isolator-offline-f32.gguf",
        "rate": MODEL_RATE,
        "channels": 1,
        "outputs": ("result.wav",),
        "min_free_mb": 4096,
    },
    "restore": {
        "title": "高频修复",
        "capability": "audio.speech_restoration",
        "feature": "restore",
        "engine": "audio_cpp",
        "family": "mossformer2",
        "task": "s2s",
        "weight": "restore/mossformer2-sr-48k-f16.gguf",
        "rate": MODEL_RATE,
        "channels": 1,
        "outputs": ("result.wav",),
        "min_free_mb": 4096,
    },
    "transcribe": {
        "title": "转写与说话人分段",
        "capability": "audio.transcription",
        "feature": "transcribe",
        "engine": "audio_cpp",
        "family": "moss_transcribe_diarize",
        "task": "asr",
        "weight": "moss/moss-transcribe-diarize-q8_0.gguf",
        "rate": MODEL_RATE,
        "channels": 1,
        "outputs": ("transcript.json", "transcript.srt"),
        "min_free_mb": 4096,
    },
    "roformer": {
        "title": "歌曲六轨分离",
        "capability": "audio.source_separation",
        "feature": "six_stem",
        "engine": "audio_cpp",
        "family": "bs_roformer",
        "task": "sep",
        "weight": "roformer/bs-roformer-sw-q8_0.gguf",
        "rate": BANDIT_RATE,
        "channels": 2,
        "stems": ("vocals", "drums", "bass", "guitar", "piano", "other"),
        "min_free_mb": 6144,
    },
    "bandit": {
        "title": "影视三轨分离",
        "capability": "audio.source_separation",
        "feature": "three_stem",
        "engine": "bandit",
        "weight": "bandit/checkpoint-multi.ckpt",
        "rate": BANDIT_RATE,
        "channels": 2,
        "stems": ("speech", "music", "sfx"),
        "min_free_mb": 4096,
    },
    "sheet": {
        "title": "音乐扒谱",
        "capability": "audio.score_transcription",
        "feature": "abc_score",
        "engine": "audio_cpp",
        "family": "sheetsage2",
        "task": "midi",
        "weight": "sheetsage2/sheetsage2-orig.gguf",
        "rate": MODEL_RATE,
        "channels": 1,
        "outputs": ("score.abc",),
        "session_options": {"attention_tile_rows": "256"},
        "min_seconds": 5,
        "max_seconds": 240,
        "min_free_mb": 3072,
    },
    "seed_vc": {
        "title": "换声与歌声转换",
        "capability": "audio.voice_conversion",
        "feature": "voice_conversion",
        "engine": "audio_cpp",
        "family": "seed_vc",
        "task": "vc",
        "weight": "seed_vc/seed-vc-mlx-f16.gguf",
        "rate": MODEL_RATE,
        "channels": 1,
        "needs_reference": True,
        "outputs": ("result.wav",),
        "min_free_mb": 4096,
    },
}

ROUTES = {
    "v2_vc": "vc",
    "v1_whisper_bigvgan_vc": "vc",
    "v1_xlsr_hift_vc": "vc",
    "v1_svc": "svc",
}


def layout():
    """LAYOUT 片段：服务环境、运行时 DLL、全部权重，供 audio doctor 统一检查。"""
    return {
        "audio_cpp": ("services/audio-cpp", [".venv/Scripts/python.exe"]),
        "cpp_runtime": ("runtime/audio-cpp", list(RUNTIME_FILES)),
        "cpp_models": ("models/audio-cpp", [spec["weight"] for spec in TOOLS.values()]),
    }


def readiness(found=None):
    """只读就绪状态：每个工具的权重、运行时与运行环境文件是否齐备（不加载模型）。"""
    if found is None:
        import audio_production as audio

        found = audio.locations()
    runtime = found.get("cpp_runtime")
    service = found.get("audio_cpp")
    models = found.get("cpp_models")
    qwen = found.get("qwen")
    rows = {}
    for tool, spec in TOOLS.items():
        missing = []
        weight = (models / spec["weight"]) if models else None
        if not weight or not weight.is_file() or not weight.stat().st_size:
            missing.append(spec["weight"])
        if spec["engine"] == "audio_cpp":
            for name in RUNTIME_FILES:
                if not runtime or not (runtime / name).is_file():
                    missing.append("runtime/audio-cpp/" + name)
            if not service or not (service / ".venv/Scripts/python.exe").is_file():
                missing.append("services/audio-cpp/.venv")
        if spec["engine"] == "bandit":
            # Bandit 走 PyTorch：直接用已部署的 Qwen TTS 服务 venv 的 python+torch 跑子进程，不跨 venv 拼包。
            py_bin = qwen / ".venv/Scripts/python.exe" if qwen else None
            torch_dir = qwen / ".venv/Lib/site-packages/torch" if qwen else None
            if not py_bin or not py_bin.is_file() or not torch_dir or not torch_dir.is_dir():
                missing.append("services/tts-qwen/.venv (python+torch)")
        rows[tool] = {
            "title": spec["title"],
            "capability": spec["capability"],
            "feature": spec["feature"],
            "engine": spec["engine"],
            "family": spec.get("family"),
            "weight": str(weight) if weight else None,
            "status": "READY" if not missing else "MISSING",
            "missing": missing,
        }
    return {
        "schema": "audio-workshop/v1",
        "ready": all(row["status"] == "READY" for row in rows.values()),
        "tools": rows,
    }


# --------------------------------------------------------------------------
# 宿主面
# --------------------------------------------------------------------------


def _decode(source, target, rate, channels):
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-i", str(source), "-vn", "-map", "0:a:0",
            "-ar", str(rate), "-ac", str(channels), "-c:a", "pcm_s16le",
            str(target),
        ],
        check=True,
        timeout=1800,
    )
    if not target.is_file() or not target.stat().st_size:
        raise ValueError("音频解码为空")


def _duration(path):
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        timeout=60,
    )
    return float(out.decode().strip())


def _now():
    return datetime.now(timezone.utc).isoformat()


def _srt_time(ms):
    ms = max(0, int(ms))
    hours, rest = divmod(ms, 3600000)
    minutes, rest = divmod(rest, 60000)
    seconds, milli = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{milli:03d}"


def _options(tool, args):
    options = {}
    if tool == "transcribe" and getattr(args, "max_tokens", None):
        options["max_tokens"] = str(int(args.max_tokens))
    if tool == "seed_vc":
        options["route"] = args.route
        if args.steps:
            options["num_inference_steps"] = str(int(args.steps))
        if args.seed is not None:
            options["seed"] = str(int(args.seed))
        if ROUTES[args.route] == "svc" and args.semitone_shift:
            options["semitone_shift"] = str(int(args.semitone_shift))
    return options


def _check_ready(tool, found=None):
    state = readiness(found)["tools"][tool]
    if state["status"] != "READY":
        raise ValueError(
            f"{tool} 本地环境缺文件：{', '.join(state['missing'])}；运行 `h3av audio doctor` 查看部署"
        )
    return state


def run(root, args):
    """执行或预览一个音频工具请求；同一请求（输入 SHA256+参数）复用已有产物。"""
    import audio_production as audio

    tool = args.tool
    spec = TOOLS[tool]
    root = Path(root).resolve()
    source = audio.local(root, args.input)
    if not source.is_file():
        raise ValueError(f"输入音频不存在：{args.input}")
    src_sha = audio.assets._sha256_file(source)
    inputs = {"source": args.input, "source_sha256": src_sha}
    ref = None
    if spec.get("needs_reference"):
        ref = audio.local(root, args.reference)
        if not ref.is_file():
            raise ValueError(f"参考声线不存在：{args.reference}")
        inputs.update(reference=args.reference, reference_sha256=audio.assets._sha256_file(ref))
    if spec.get("min_seconds"):
        seconds = _duration(source)
        if not spec["min_seconds"] <= seconds <= spec["max_seconds"]:
            raise ValueError(
                f"{spec['title']}需要 {spec['min_seconds']}–{spec['max_seconds']} 秒音频，当前 {seconds:.1f} 秒"
            )
    options = _options(tool, args)
    request = {"tool": tool, "inputs": inputs, "options": options}
    key = audio.digest(request)[:16]
    rel = f"audio/workshop/{tool}/{key}"
    folder = audio.local(root, rel)
    result_file = folder / "result.json"
    partial_ignored = False
    if folder.is_dir() and result_file.is_file():
        existing = audio.read(result_file)
        if not isinstance(existing, dict) or not isinstance(existing.get("outputs"), dict):
            raise ValueError(f"已有产物回执格式异常，请删除该目录后重跑：{rel}")
        for name, sha in existing["outputs"].items():
            path = folder / name
            if not path.is_file() or audio.assets._sha256_file(path) != sha:
                raise ValueError(f"已有产物与回执不一致：{rel}/{name}")
        return dict(existing, cached=True)
    if folder.is_dir():
        partial_ignored = True

    impl = audio.audio_implementation(spec["capability"], features=[spec["feature"]])
    if impl["path"] != "tools/audio_workshop.py":
        raise ValueError("能力目录实现与本地音频工具集不一致")
    task = spec.get("task") or ""
    if tool == "seed_vc":
        task = ROUTES[args.route]
    preview = {
        "schema": "audio-workshop/v1",
        "tool": tool,
        "title": spec["title"],
        "capability": spec["capability"],
        "feature": spec["feature"],
        "implementation": impl["id"],
        "model_id": impl["adapter"]["model_id"],
        "inputs": inputs,
        "options": options,
        "output": rel,
        "executed": False,
        "note": "预览：未加载模型；确认参数后加 --execute 执行，产物是候选音频，需试听核对后再 register",
    }
    if partial_ignored:
        preview["ignored_partial_output"] = rel
    if not args.execute:
        return preview

    state = _check_ready(tool)
    import audio_batch
    import resource_runtime
    import task_control
    import tela_window_plan as host

    with audio_batch.exclusive_audio():
        if task_control.active_tasks(root):
            raise ValueError("工程有运行中或待核实的视频任务，请先检查 task status")
        gpu = host.probe()["gpu"]
        with resource_runtime.acquire(
            spec["engine"] == "bandit" and "bandit" or "audio_cpp",
            job=key,
            min_free_mb=(args.min_free_mb if getattr(args, "min_free_mb", None) is not None else spec["min_free_mb"]),
            policy=args.gpu_policy,
            wait_seconds=args.gpu_wait_seconds,
            gpu=gpu,
            device=None,
        ) as lease:
            folder.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".work-") as tmp:
                work = Path(tmp)
                src_wav = work / "input.wav"
                _decode(source, src_wav, spec["rate"], spec["channels"])
                ref_wav = None
                if ref is not None:
                    ref_wav = work / "reference.wav"
                    _decode(ref, ref_wav, spec["rate"], 1)
                out = work / "out"
                out.mkdir()
                found = audio.locations()
                payload = {
                    "tool": tool,
                    "staged": str(out),
                    "source_wav": str(src_wav),
                    "ref_wav": str(ref_wav) if ref_wav else None,
                    "runtime": str(found["cpp_runtime"]),
                    "weight": str(found["cpp_models"] / spec["weight"]),
                    "family": spec.get("family"),
                    "task": task,
                    "options": options,
                    "session_options": spec.get("session_options") or {},
                    "route": getattr(args, "route", None) if tool == "seed_vc" else None,
                    "rate": spec["rate"],
                }
                env = dict(
                    os.environ,
                    PYTHONUTF8="1",
                    PYTHONIOENCODING="utf-8",
                    HF_HUB_OFFLINE="1",
                    TRANSFORMERS_OFFLINE="1",
                )
                if lease.get("device") is not None:
                    env["CUDA_VISIBLE_DEVICES"] = str(lease["device"])
                base = found["audio_cpp"]
                is_bandit = spec["engine"] == "bandit"
                python = (found["qwen"] / ".venv/Scripts/python.exe") if is_bandit else (base / ".venv/Scripts/python.exe")
                work_cwd = str(found["qwen"]) if is_bandit else str(base)
                started = time.monotonic()
                with (work / "worker.log").open("wb") as log:
                    proc = subprocess.run(
                        [str(python), "-X", "utf8", "-B", str(Path(__file__).resolve()), "_worker"],
                        cwd=work_cwd,
                        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        env=env,
                        timeout=3600,
                    )
                elapsed = round(time.monotonic() - started, 3)
                worker_json = out / "worker.json"
                if proc.returncode != 0 or not worker_json.is_file():
                    saved = audio.local(
                        root,
                        f"logs/audio-workshop-{time.time_ns()}-{uuid.uuid4().hex[:8]}.log",
                    )
                    saved.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(work / "worker.log", saved)
                    raise ValueError(
                        f"{tool} 执行失败，查看 {saved}（退出码 {proc.returncode}）"
                    )
                worker = audio.read(worker_json)
                if spec["engine"] == "bandit":
                    _resample_stems(out, spec["stems"])
                for name in spec.get("outputs") or [s + ".wav" for s in spec["stems"]]:
                    path = out / name
                    if not path.is_file() or not path.stat().st_size:
                        raise ValueError(f"产物缺失：{name}")
                outputs = {
                    path.name: audio.assets._sha256_file(path)
                    for path in sorted(out.iterdir())
                    if path.name != "worker.json"
                }
                receipt = {
                    "schema": "audio-workshop/v1",
                    "tool": tool,
                    "title": spec["title"],
                    "capability": spec["capability"],
                    "feature": spec["feature"],
                    "implementation": impl["id"],
                    "model_id": impl["adapter"]["model_id"],
                    "key": key,
                    "inputs": inputs,
                    "options": options,
                    "outputs": outputs,
                    "status": "CANDIDATE",
                    "note": "候选产物：试听核对并确认授权后用 audio register 登记",
                    "worker": worker.get("meta", {}),
                    "seconds": elapsed,
                    "resource": {
                        k: lease.get(k)
                        for k in ("backend", "policy", "min_free_mb", "waited_seconds", "device", "device_name")
                    },
                    "service": {
                        "backend": "pytorch" if spec["engine"] == "bandit" else "audio_cpp",
                        "ownership": "ephemeral_child",
                        "started_before": "stopped",
                        "service_started_by_skill": True,
                        "gpu_device": lease.get("device"),
                        "release_policy": "child_exit",
                        "release_action": "child_exited",
                        "end_status": "stopped",
                        "note": "audio_workshop 一次性工作进程，随任务结束退出；无长期服务",
                    },
                    "executed_at": _now(),
                }
                # 产物与回执一起搬运：rename 原子替换（目标已存在则保留已有版本）。
                full = work / "final"
                out.rename(full)
                audio.assets.write_json_atomic(full / "result.json", receipt)
                try:
                    full.rename(folder)
                except OSError:
                    if result_file.is_file():
                        return dict(audio.read(result_file), cached=True)
                    if folder.is_dir():
                        shutil.rmtree(folder)
                    full.rename(folder)
    return receipt


# --------------------------------------------------------------------------
# 工作进程面
# --------------------------------------------------------------------------


def _bind(lib, name, restype, *argtypes):
    fn = getattr(lib, "audiocpp_" + name)
    fn.argtypes, fn.restype = list(argtypes), restype
    return fn


class ModelConfig(ctypes.Structure):
    _fields_ = [(k, ctypes.c_char_p) for k in ("family_hint", "config_id", "weight_id", "model_spec_override")]


class BackendConfig(ctypes.Structure):
    _fields_ = [("backend", ctypes.c_char_p), ("device", ctypes.c_int), ("threads", ctypes.c_int)]


class AudioCpp:
    """audio.cpp 0.9.9 的 ctypes 封装：单进程单会话，调用完释放。"""

    def __init__(self, runtime):
        from ctypes import CDLL

        runtime = Path(runtime)
        library = runtime / "audiocpp.dll"
        if not library.is_file():
            raise FileNotFoundError(f"audio.cpp 运行时缺失：{library}")
        os.environ["PATH"] = str(runtime) + os.pathsep + os.environ["PATH"]
        self._dll_dir = os.add_dll_directory(str(runtime)) if os.name == "nt" else None
        self.lib = lib = CDLL(str(library))
        c = ctypes
        handle, string = c.c_void_p, c.c_char_p
        ref = c.POINTER(handle)
        self.model_config_t = ModelConfig
        self.backend_config_t = BackendConfig
        self.error = _bind(lib, "last_error", string)
        self.abi_version = _bind(lib, "abi_version", c.c_int)
        self.registry_create = _bind(lib, "registry_create", c.c_int, string, ref)
        self.registry_free = _bind(lib, "registry_free", None, handle)
        self.model_load = _bind(
            lib, "model_load", c.c_int, handle, string, c.POINTER(ModelConfig), handle, ref
        )
        self.model_free = _bind(lib, "model_free", None, handle)
        self.options_create = _bind(lib, "options_create", handle)
        self.options_set = _bind(lib, "options_set", c.c_int, handle, string, string)
        self.options_free = _bind(lib, "options_free", None, handle)
        self.session_create = _bind(
            lib, "session_create", c.c_int, handle, string, string, c.POINTER(BackendConfig), handle, ref
        )
        self.session_free = _bind(lib, "session_free", None, handle)
        self.session_backend = _bind(
            lib, "session_backend", c.c_int, handle, c.POINTER(string), c.POINTER(c.c_int),
            c.POINTER(string), c.POINTER(string),
        )
        self.request_create = _bind(lib, "request_create", handle)
        self.request_free = _bind(lib, "request_free", None, handle)
        self.request_set_audio = _bind(
            lib, "request_set_audio", c.c_int, handle, c.POINTER(c.c_float), c.c_size_t, c.c_int, c.c_int,
        )
        self.request_set_voice_audio = _bind(
            lib, "request_set_voice_audio", c.c_int, handle, c.POINTER(c.c_float), c.c_size_t, c.c_int, c.c_int,
        )
        self.request_set_option = _bind(lib, "request_set_option", c.c_int, handle, string, string)
        self.session_run = _bind(lib, "session_run", c.c_int, handle, handle, ref)
        self.result_free = _bind(lib, "result_free", None, handle)
        self.result_audio = _bind(
            lib, "result_audio", c.c_int, handle, c.POINTER(c.POINTER(c.c_float)),
            c.POINTER(c.c_size_t), c.POINTER(c.c_int), c.POINTER(c.c_int),
        )
        self.result_text = _bind(lib, "result_text", c.c_int, handle, c.POINTER(string), c.POINTER(string))
        self.named_count = _bind(lib, "result_named_audio_count", c.c_size_t, handle)
        self.named_audio = _bind(
            lib, "result_named_audio", c.c_int, handle, c.c_size_t, c.POINTER(string),
            c.POINTER(c.POINTER(c.c_float)), c.POINTER(c.c_size_t), c.POINTER(c.c_int), c.POINTER(c.c_int),
        )
        self.turn_count = _bind(lib, "result_speaker_turn_count", c.c_size_t, handle)
        self.speaker_turn = _bind(
            lib, "result_speaker_turn", c.c_int, handle, c.c_size_t, c.POINTER(c.c_int64),
            c.POINTER(c.c_int64), c.POINTER(string), c.POINTER(c.c_float), c.POINTER(string),
        )
        self.artifact_count = _bind(lib, "result_artifact_count", c.c_size_t, handle)
        self.artifact = _bind(
            lib, "result_artifact", c.c_int, handle, c.c_size_t, c.POINTER(c.c_int),
            c.POINTER(string), c.POINTER(handle), c.POINTER(c.c_size_t),
        )
        self.session = None

    def _check(self, code):
        if code:
            raw = self.error()
            message = raw.decode("utf-8", "replace") if raw else ""
            raise RuntimeError(message or f"audio.cpp 返回状态 {code}")

    def load(self, *, family, task, weight, backend="cuda", threads=6, session_options=None, model_path=None):
        import ctypes
        from ctypes import byref, c_void_p

        reg, model, opts, session = c_void_p(), c_void_p(), self.options_create(), c_void_p()
        try:
            self._check(self.registry_create(None, byref(reg)))
            config = self.model_config_t(family.encode("utf-8"), None, None, None)
            self._check(self.model_load(reg, str(weight).encode("utf-8"), byref(config), None, byref(model)))
            for key, value in (session_options or {}).items():
                self._check(self.options_set(opts, str(key).encode("utf-8"), str(value).encode("utf-8")))
            bcfg = self.backend_config_t(backend.encode("utf-8"), 0, int(threads))
            self._check(
                self.session_create(model, task.encode("utf-8"), b"offline", byref(bcfg), opts, byref(session))
            )
            self.session = session
            name, device, dev_name, dev_desc = ctypes.c_char_p(), ctypes.c_int(), ctypes.c_char_p(), ctypes.c_char_p()
            info = {}
            if self.session_backend(session, byref(name), byref(device), byref(dev_name), byref(dev_desc)) == 0:
                info = {
                    "backend": (name.value or b"").decode(),
                    "device": device.value,
                    "device_name": (dev_name.value or b"").decode(),
                }
            return info
        except Exception:
            if session.value:
                self.session_free(session)
            raise
        finally:
            self.options_free(opts)
            if model.value:
                self.model_free(model)
            if reg.value:
                self.registry_free(reg)

    def close(self):
        if self.session is not None:
            self.session_free(self.session)
            self.session = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def run(self, pcm, rate, options=None, voice=None, voice_rate=None):
        """执行一次离线请求，返回 dict：audio/named/turns/text/abc。"""
        import numpy as np
        from ctypes import POINTER, byref, c_char_p, c_float, c_int, c_int64, c_size_t, c_void_p, string_at

        pcm = np.ascontiguousarray(pcm, dtype=np.float32)
        req, result = self.request_create(), c_void_p()
        try:
            self._check(
                self.request_set_audio(
                    req, pcm.ctypes.data_as(POINTER(c_float)), len(pcm), int(rate), int(pcm.shape[1])
                )
            )
            if voice is not None:
                voice = np.ascontiguousarray(voice, dtype=np.float32)
                self._check(
                    self.request_set_voice_audio(
                        req, voice.ctypes.data_as(POINTER(c_float)), len(voice),
                        int(voice_rate or rate), int(voice.shape[1]),
                    )
                )
            for key, value in (options or {}).items():
                self._check(
                    self.request_set_option(req, str(key).encode("utf-8"), str(value).encode("utf-8"))
                )
            self._check(self.session_run(self.session, req, byref(result)))
            data = {"audio": None, "named": {}, "turns": [], "text": None, "language": None, "abc": None}

            samples, frames, hz, channels = POINTER(c_float)(), c_size_t(), c_int(), c_int()
            if self.result_audio(result, byref(samples), byref(frames), byref(hz), byref(channels)) == 0:
                if samples and frames.value:
                    array = np.ctypeslib.as_array(samples, shape=(frames.value, channels.value)).copy()
                    data["audio"] = (array, hz.value, channels.value)

            text, language = c_char_p(), c_char_p()
            if self.result_text(result, byref(text), byref(language)) == 0:
                data["text"] = (text.value or b"").decode("utf-8", "replace").strip() or None
                data["language"] = (language.value or b"").decode("utf-8", "replace") if language.value else None

            for i in range(self.named_count(result)):
                key, buf = c_char_p(), POINTER(c_float)()
                nframes, nrate, nch = c_size_t(), c_int(), c_int()
                self._check(
                    self.named_audio(result, i, byref(key), byref(buf), byref(nframes), byref(nrate), byref(nch))
                )
                name = (key.value or b"").decode("utf-8")
                data["named"][name] = (
                    np.ctypeslib.as_array(buf, shape=(nframes.value, nch.value)).copy(),
                    nrate.value,
                    nch.value,
                )

            for i in range(self.turn_count(result)):
                start, end = c_int64(), c_int64()
                speaker, confidence, words = c_char_p(), c_float(), c_char_p()
                self._check(
                    self.speaker_turn(
                        result, i, byref(start), byref(end), byref(speaker), byref(confidence), byref(words)
                    )
                )
                data["turns"].append(
                    {
                        "start_sample": start.value,
                        "end_sample": end.value,
                        "speaker": (speaker.value or b"").decode("utf-8"),
                        "confidence": round(float(confidence.value), 4),
                        "text": (words.value or b"").decode("utf-8", "replace").strip(),
                    }
                )
                data["turns"][-1]["_length"] = len(pcm)

            for i in range(self.artifact_count(result)):
                kind, name, payload, size = c_int(), c_char_p(), c_void_p(), c_size_t()
                if self.artifact(result, i, byref(kind), byref(name), byref(payload), byref(size)) != 0:
                    continue
                if payload and 0 < size.value <= 2 * 1024 * 1024:
                    raw = string_at(payload, size.value)
                    if data["abc"] is None and b"K:" in raw:
                        data["abc"] = raw.decode("utf-8-sig", "replace").strip()
            return data
        finally:
            if result.value:
                self.result_free(result)
            self.request_free(req)


def _normalize(arr):
    import numpy as np

    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    return arr / max(1.0, peak)


def _write_wav(path, data, rate, subtype="PCM_16"):
    import soundfile as sf

    sf.write(str(path), data, rate, subtype=subtype)


def _run_cpp(spec, tool, job, staged):
    import numpy as np
    import soundfile as sf

    meta = {}
    with AudioCpp(job["runtime"]) as engine:
        info = engine.load(
            family=job["family"],
            task=job["task"],
            weight=job["weight"],
            backend=job.get("backend") or "cuda",
            threads=int(job.get("threads") or 6),
            session_options=job.get("session_options") or {},
        )
        meta.update(info)
        meta.update(tool=tool, family=job["family"], task=job["task"], weight=Path(job["weight"]).name)
        pcm, rate = sf.read(job["source_wav"], dtype="float32", always_2d=True)
        voice, voice_rate = None, None
        if job.get("ref_wav"):
            voice, voice_rate = sf.read(job["ref_wav"], dtype="float32", always_2d=True)
        data = engine.run(pcm, rate, options=job.get("options") or {}, voice=voice, voice_rate=voice_rate)

        if tool in ("denoise", "isolate", "restore"):
            if pcm.shape[1] != 1 or rate != MODEL_RATE:
                raise ValueError("语音修复需要 48 kHz 单声道输入")
            if data["audio"] is None:
                raise ValueError("修复任务没有返回音频")
            out, hz, channels = data["audio"]
            if channels != 1 or hz != rate or abs(len(out) - len(pcm)) > 256:
                raise ValueError("修复输出形状与输入不一致")
            if not np.isfinite(out).all():
                raise ValueError("修复输出包含非有限值")
            out = out[:, 0]
            if len(out) < len(pcm):
                out = np.pad(out, (0, len(pcm) - len(out)))
            _write_wav(staged / "result.wav", _normalize(out[: len(pcm)]), rate)
            meta["samples"] = int(len(pcm))
            meta["seconds"] = round(len(pcm) / rate, 3)

        elif tool == "seed_vc":
            if data["audio"] is None:
                raise ValueError("换声任务没有返回音频")
            out, hz, channels = data["audio"]
            if hz <= 0 or channels not in (1, 2) or not len(out):
                raise ValueError(f"换声输出格式不符：{hz} Hz / {channels} 声道 / {len(out)} 帧")
            if not np.isfinite(out).all() or float(np.max(np.abs(out))) < 1e-5:
                raise ValueError("换声输出为空或包含非有限值")
            _write_wav(staged / "result.wav", _normalize(out), hz)
            meta.update(
                route=job.get("route"), sample_rate=hz, samples=int(len(out)), seconds=round(len(out) / hz, 3)
            )

        elif tool == "transcribe":
            seconds = len(pcm) / rate
            turns, texts = [], []
            for turn in data["turns"]:
                begin = max(0, round(turn["start_sample"] * 1000 / rate))
                finish = round(min(turn["end_sample"], len(pcm)) * 1000 / rate)
                text = turn["text"]
                if not text or finish <= begin:
                    continue
                turns.append(
                    {
                        "start_ms": begin,
                        "end_ms": finish,
                        "speaker": turn["speaker"],
                        "confidence": turn["confidence"],
                        "text": text,
                    }
                )
                texts.append(text)
            if not turns and data["text"]:
                turns.append(
                    {"start_ms": 0, "end_ms": round(seconds * 1000), "speaker": "", "confidence": None,
                     "text": data["text"]}
                )
                texts.append(data["text"])
            if not turns:
                raise ValueError("没有识别到语音内容")
            transcript = {
                "language": data.get("language"),
                "text": "\n".join(texts),
                "duration_seconds": round(seconds, 3),
                "turns": turns,
            }
            (staged / "transcript.json").write_text(
                json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            lines = []
            for index, row in enumerate(turns, start=1):
                label = f"[{row['speaker']}] " if row["speaker"] else ""
                lines.extend(
                    [str(index), f"{_srt_time(row['start_ms'])} --> {_srt_time(row['end_ms'])}",
                     label + row["text"], ""]
                )
            (staged / "transcript.srt").write_text("\n".join(lines), encoding="utf-8")
            meta.update(turns=len(turns), seconds=round(seconds, 3))

        elif tool == "roformer":
            expected = set(spec["stems"])
            if set(data["named"]) != expected:
                raise ValueError(f"六轨输出轨名不符：{sorted(data['named'])}")
            for name in spec["stems"]:
                arr, hz, channels = data["named"][name]
                if (len(arr), hz, channels) != (len(pcm), rate, 2):
                    raise ValueError(f"{name} 轨形状与输入不一致")
                if not np.isfinite(arr).all():
                    raise ValueError(f"{name} 轨包含非有限值")
                _write_wav(staged / (name + ".wav"), _normalize(arr), hz)
            meta.update(stems=list(spec["stems"]), samples=int(len(pcm)), seconds=round(len(pcm) / rate, 3))

        elif tool == "sheet":
            if not data["abc"]:
                raise ValueError("没有返回 ABC 乐谱")
            (staged / "score.abc").write_text(data["abc"] + "\n", encoding="utf-8")
            meta.update(seconds=round(len(pcm) / rate, 3), chars=len(data["abc"]))

        else:
            raise ValueError(f"未知工具 {tool}")
        return meta


def _run_bandit(spec, job, staged):
    import audio_bandit as bandit

    meta, stems = bandit.separate(Path(job["weight"]), Path(job["source_wav"]))
    for name in spec["stems"]:
        if name not in stems:
            raise ValueError(f"三轨输出缺少 {name}")
        # 44.1 kHz 原生轨先写临时文件，再由宿主统一转 48 kHz PCM16。
        _write_wav(staged / (name + ".wav"), stems[name], BANDIT_RATE)
    meta.update(stems=list(spec["stems"]))
    return meta


def _resample_stems(folder, names, target_rate=MODEL_RATE):
    """把工作进程写出的原生采样率轨转成工程统一的 48 kHz stereo PCM16。"""
    import audio_production as audio

    for name in names:
        path = folder / (name + ".wav")
        if not path.is_file():
            continue
        tmp = folder / (".resample-" + name + ".wav")
        audio.ff("-i", path, "-ar", target_rate, "-ac", 2, "-c:a", "pcm_s16le", tmp)
        tmp.replace(path)


def worker(job):
    tool = job["tool"]
    spec = TOOLS[tool]
    staged = Path(job["staged"])
    staged.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    if spec["engine"] == "bandit":
        meta = _run_bandit(spec, job, staged)
    else:
        meta = _run_cpp(spec, tool, job, staged)
    meta["elapsed_seconds"] = round(time.monotonic() - started, 3)
    meta["native_rate"] = spec["rate"]
    (staged / "worker.json").write_text(
        json.dumps({"meta": meta}, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["_worker"]:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        worker(payload)
    else:
        raise SystemExit("audio_workshop 只作为 h3av audio 的子命令或 _worker 运行")
