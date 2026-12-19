"""Optional audio production. No third-party inference imports in the host process."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from decimal import Decimal

import asset_manager as assets

RATE = 48000
PLAN = "task/drama/drama-plan.json"
LAYOUT = {
    "index": (
        "services/tts-index",
        [
            ".venv/Scripts/python.exe",
            "indextts/infer_v2_5.py",
            "checkpoints/config.yaml",
            "checkpoints/gpt.pth",
            "checkpoints/s2mel.pth",
            "checkpoints/codec.pth",
            "checkpoints/qwen0.6bemo4-merge/model.safetensors",
        ],
    ),
    "moss": (
        "services/sfx-moss",
        [
            ".venv/Scripts/python.exe",
            "moss_soundeffect_v2/pipeline_moss_soundeffect.py",
        ],
    ),
    "effects": (
        "models/MOSS-SoundEffect-v2.0",
        [
            "model_index.json",
            "vae/vae_128d_48k.pth",
            "text_encoder/model-00001-of-00002.safetensors",
            "text_encoder/model-00002-of-00002.safetensors",
            "transformer/diffusion_pytorch_model.safetensors",
        ],
    ),
    "ace": (
        "",
        [
            "bin/acemusic.exe",
            "models/lm-int8/model.safetensors",
            "models/lm-int8/loop/weights.safetensors",
            "models/dit/weights.safetensors",
            "models/decoder/weights.safetensors",
        ],
    ),
}


def digest(data):
    return hashlib.sha256(
        json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def locations():
    home = Path(os.environ.get("H3AV_HOME") or Path.home() / ".h3-autovideo")
    config = home / "audio-paths.json"
    saved = read(config) if config.is_file() else {}
    audio = os.environ.get("H3_AUDIO_ROOT") or saved.get("audio_root")
    ace = os.environ.get("H3_ACE_ROOT") or saved.get("ace_root")
    if not ace and shutil.which("acemusic"):
        ace = Path(shutil.which("acemusic")).parent.parent
    return {
        k: Path(base).resolve() / suffix
        for k, (suffix, _) in LAYOUT.items()
        if (base := (ace if k == "ace" else audio))
    }


def doctor():
    found = locations()
    report = {}
    for name, (_, files) in LAYOUT.items():
        root = found.get(name)
        missing = [
            f
            for f in files
            if not root or not (root / f).is_file() or not (root / f).stat().st_size
        ]
        report[name] = dict(
            root=str(root) if root else None,
            missing=missing,
            status="MISSING" if missing else "FILES_PRESENT",
        )
    return dict(
        backends=report,
        ffmpeg=shutil.which("ffmpeg"),
        ffprobe=shutil.which("ffprobe"),
        inference="NOT_RUN",
        services="NOT_PROBED",
    )


def local(root, rel):
    p = root / rel
    if not p.resolve().is_relative_to(root) or p.resolve() != p:
        raise ValueError(f"工程路径越界或重定向 {rel}")
    return p


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError(f"非法 ID {value}")
    return value


def audio_file(root, aid, kind):
    matches = [a for a in assets.list_assets(root) if a["asset_id"] == aid]
    if len(matches) != 1 or matches[0].get("kind") != kind:
        raise ValueError(f"{aid}: 需要已登记的 {kind}")
    row = matches[0]
    path = local(root, row["path"])
    if (
        not row.get("source", {}).get("approval")
        or assets._sha256_file(path) != row["sha256"]
    ):
        raise ValueError(f"{aid}: 未确认或 SHA256 已变化")
    return path, row


def register(root, args):
    path = args.file.resolve()
    if not args.approval.strip() or assets._sha256_file(path) != args.sha256:
        raise ValueError("请核对授权依据和待确认音频 SHA256")
    probe = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "json",
            str(path),
        ],
        timeout=30,
    )
    if [s["codec_type"] for s in json.loads(probe)["streams"]] != ["audio"]:
        raise ValueError("只登记独立单音轨文件")
    source = dict(type="approved_audio", approval=args.approval)
    if args.kind == "voice_sample":
        if not args.character:
            raise ValueError("音色必须指定 --character")
        source.update(character_id=args.character)
    if args.kind == "dialogue":
        plan = read(root / PLAN)
        line = unique_line(plan, args.line)
        _, _, sample = voice(root, plan, line)
        source.update(
            line_id=args.line,
            line_sha256=line_hash(line),
            voice_sha256=sample["sha256"],
        )
    if path.is_relative_to(root / "audio/candidates"):
        receipt = read(path.parent / "result.json")
        allowed = {"index": {"dialogue"}, "moss": {"sfx", "ambience"}, "ace": {"music"}}
        if (
            receipt.get("sha256") != args.sha256
            or receipt.get("key") != path.parent.name
            or args.kind not in allowed.get(receipt.get("backend"), set())
        ):
            raise ValueError("候选文件、声音用途或回执不一致")
        if args.kind == "dialogue" and receipt.get("inputs") != dialogue_inputs(
            line, sample
        ):
            raise ValueError("候选对白与当前台词、表演或音色不符，请重新试音")
        source["candidate_key"] = receipt["key"]
    result = assets.import_file(
        root, path, kind=args.kind, asset_id=identity(args.id), source_info=source
    )
    if result["asset"]["asset_id"] != args.id:
        raise ValueError("已有相同内容，请复核已有资产 " + result["asset"]["asset_id"])
    _, row = audio_file(root, args.id, args.kind)
    if row["sha256"] != args.sha256 or row["source"] != source:
        raise ValueError("已登记记录与此次确认不一致")
    return row


def unique_line(plan, lid):
    rows = [line for line in plan["dialogue_lines"] if line["line_id"] == lid]
    if len(rows) != 1:
        raise ValueError("需要唯一 --line")
    return rows[0]


def line_hash(line):
    return digest({k: v for k, v in line.items() if k != "audio_asset_id"})


def dialogue_inputs(line, sample):
    return dict(
        voice_sha256=sample["sha256"],
        voice_id=line["voice_profile_id"],
        line_id=line["line_id"],
        line_sha256=line_hash(line),
    )


def voice(root, plan, line):
    profiles = [
        v for v in plan["voice_profiles"] if v["voice_id"] == line["voice_profile_id"]
    ]
    if len(profiles) != 1 or profiles[0]["character_id"] != line["character_id"]:
        raise ValueError("音色与角色不一致")
    profile = profiles[0]
    path, row = audio_file(root, profile["reference_audio_id"], "voice_sample")
    if row["source"]["character_id"] != line["character_id"]:
        raise ValueError("音色授权角色不一致")
    return profile, path, row


def frame(t):
    return round(Decimal(str(t)) * RATE)


def schedule(root, plan):
    """Scene events are the only clock. Do not repeat a sentence for each Job."""
    from build_drama_job_context import _job_scene_window

    lines = {x["line_id"]: x for x in plan.get("dialogue_lines", [])}
    if len(lines) != len(plan.get("dialogue_lines", [])):
        raise ValueError("重复 line_id")
    jobs, cues, seen = {}, [], set()
    offset = 0
    for scene in plan["scenes"]:
        end = 0
        for job in scene["jobs"]:
            jid = identity(job["job_id"])
            a, b, _ = _job_scene_window(scene, job)
            if (
                jid in jobs
                or frame(a) != end
                or frame(b) <= end
                or abs(frame(b) - end - frame(job["duration_seconds"])) > 1
            ):
                raise ValueError(f"{jid}: Job 时间轴间隙、重叠或时长不一致")
            jobs[jid] = [offset + end, offset + frame(b)]
            end = frame(b)
        timeline = scene["scene_timeline"]
        direction = scene.get("audio_direction") or {}

        def add(item, kind, aid, event, **meta):
            start = frame(item.get("start", item.get("entry", 0)))
            stop = frame(item.get("end", item.get("exit", Decimal(end) / RATE)))
            if not 0 <= start < stop <= end:
                raise ValueError(f"{event}: 声音超出场景")
            path, row = audio_file(root, aid, kind)
            if kind == "dialogue" and any(
                row["source"].get(k) != meta[k]
                for k in ("line_id", "line_sha256", "voice_sha256")
            ):
                raise ValueError(f"{event}: 台词、表演或音色已变化，请复核对白")
            gain = float(item.get("gain_db", 0))
            if not math.isfinite(gain) or not -96 <= gain <= 24:
                raise ValueError("gain_db 超出范围")
            cues.append(
                dict(
                    scene=scene["scene_id"],
                    event=event,
                    kind=kind,
                    asset_id=aid,
                    path=path.relative_to(root).as_posix(),
                    sha256=row["sha256"],
                    start=offset + start,
                    end=offset + stop,
                    gain_db=gain,
                    **meta,
                )
            )

        for ev in timeline.get("dialogue_events", []):
            line = lines[ev["line_id"]]
            if line["line_id"] in seen or ev["character_id"] != line["character_id"]:
                raise ValueError("对白重复或说话人错误")
            seen.add(line["line_id"])
            profile, _, row = voice(root, plan, line)
            add(
                ev,
                "dialogue",
                line["audio_asset_id"],
                ev["event_id"],
                line_id=line["line_id"],
                speaker=line["character_id"],
                voice=profile["voice_id"],
                voice_sha256=row["sha256"],
                line_sha256=line_hash(line),
            )
        for key, kind, group in [
            ("event_id", "sfx", timeline.get("sound_events", [])),
            ("bed_id", "ambience", direction.get("ambience_beds", [])),
            ("source", "music", direction.get("diegetic_music", [])),
            ("source", "music", [direction.get("non_diegetic_score") or {}]),
        ]:
            for i, item in enumerate(group):
                if item.get("audio_asset_id"):
                    add(item, kind, item["audio_asset_id"], item.get(key, str(i)))
        offset += end
    if set(lines) != seen:
        raise ValueError("对白表与场景发声事件不一致")
    if not jobs or not cues:
        raise ValueError("没有已绑定音频的场景或 Job")
    return dict(sample_rate=RATE, samples=offset, jobs=jobs, cues=cues)


def ff(*args):
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-n", *map(str, args)],
        check=True,
        timeout=1800,
    )


def samples(path):
    with wave.open(str(path)) as f:
        if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (RATE, 2, 2):
            raise ValueError("需要 48kHz stereo PCM16")
        return f.getnframes()


def mix(root, spec, folder):
    """Mix once, then cut sample-exact Job tracks from the dialogue stem."""
    folder.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        inputs, filters, voices, beds = [], [], [], []
        for i, cue in enumerate(spec["cues"]):
            path = Path(scratch) / f"{i}.wav"
            ff(
                "-i",
                root / cue["path"],
                "-ar",
                RATE,
                "-ac",
                2,
                "-c:a",
                "pcm_s16le",
                path,
            )
            length = samples(path)
            span = cue["end"] - cue["start"]
            if not length or (cue["kind"] == "dialogue" and length > span):
                raise ValueError(
                    f"{cue['event']}: {length} samples / slot {span}，请调整导演时钟，不截断对白"
                )
            inputs.extend(["-i", str(path)])
            filters.append(
                f"[{i}:a]atrim=end_sample={span},asetpts=PTS-STARTPTS,"
                f"volume={cue['gain_db']}dB,adelay={cue['start']}S:all=1[c{i}]"
            )
            (voices if cue["kind"] == "dialogue" else beds).append(f"[c{i}]")

        def layer(labels, name):
            filters.append(
                "".join(labels) + f"amix=inputs={len(labels)}:normalize=0,"
                f"apad=whole_len={spec['samples']},atrim=end_sample={spec['samples']}[{name}]"
            )

        maps = []
        if voices:
            layer(voices, "voice")
            filters.append("[voice]asplit=2[drive][spoken]")
            maps += ["-map", "[drive]", "-c:a", "pcm_s16le", folder / "dialogue.wav"]
            beds.append("[spoken]")
        layer(beds, "mix")
        ff(
            *inputs,
            "-filter_complex",
            ";".join(filters),
            *maps,
            "-map",
            "[mix]",
            "-c:a",
            "pcm_s16le",
            folder / "master.wav",
        )
    tracks = {}
    if voices:
        with wave.open(str(folder / "dialogue.wav")) as stream:
            for jid, (start, end) in spec["jobs"].items():
                if not any(
                    c["kind"] == "dialogue" and c["start"] < end and c["end"] > start
                    for c in spec["cues"]
                ):
                    continue
                dest = folder / (jid + ".drive.wav")
                stream.setpos(start)
                with wave.open(str(dest), "wb") as f:
                    f.setparams(stream.getparams())
                    f.writeframes(stream.readframes(end - start))
                if samples(dest) != end - start:
                    raise ValueError(f"{jid}: 切片长度不足")
                tracks[jid] = dict(
                    file=dest.relative_to(root).as_posix(),
                    sha256=assets._sha256_file(dest),
                )
    master = folder / "master.wav"
    if samples(master) != spec["samples"]:
        raise ValueError("母轨采样数不符")
    doc = dict(
        source_sha256=digest(spec),
        tracks=tracks,
        master_sha256=assets._sha256_file(master),
        **spec,
    )
    assets.write_json_atomic(folder / "mix.json", doc)
    return doc


def compose(root, plan, create=False):
    spec = schedule(root, plan)
    folder = local(root, "audio/mixes/" + digest(spec))
    if create and not folder.exists():
        folder.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
            pending = Path(tmp) / "stems"
            doc = mix(root, spec, pending)
            for row in doc["tracks"].values():
                row["file"] = (
                    (folder / Path(row["file"]).name).relative_to(root).as_posix()
                )
            assets.write_json_atomic(pending / "mix.json", doc)
            pending.rename(folder)
    doc = read(local(root, (folder / "mix.json").relative_to(root)))
    if any(doc.get(k) != v for k, v in spec.items()) or doc["source_sha256"] != digest(
        spec
    ):
        raise ValueError("声音时间轴已变化")
    if not isinstance(doc.get("tracks"), dict) or set(doc["tracks"]) - set(
        spec["jobs"]
    ):
        raise ValueError("对白切片含未知 Job 或清单格式错误")
    for jid, (start, end) in spec["jobs"].items():
        used = any(
            c["kind"] == "dialogue" and c["start"] < end and c["end"] > start
            for c in spec["cues"]
        )
        if used != (jid in doc["tracks"]):
            raise ValueError(f"{jid}: 对白切片覆盖不符")
        if used:
            row = doc["tracks"][jid]
            path = local(root, row["file"])
            if (
                path != folder / (jid + ".drive.wav")
                or samples(path) != end - start
                or assets._sha256_file(path) != row["sha256"]
            ):
                raise ValueError(f"{jid}: 对白切片发生变化")
    if assets._sha256_file(folder / "master.wav") != doc["master_sha256"]:
        raise ValueError("终混已变化")
    return folder, doc


def drive_tracks(root, plan, cfg):
    strategy = plan.get("audio_strategy", "native_av")
    if strategy == "voice_reference":
        raise ValueError("音色参考未验证，不能用完整音频直驱冒充")
    if strategy == "native_av":
        return {}
    if (
        strategy != "dialogue_drive"
        or cfg.get("engine") != "tela"
        or (cfg.get("execution_policy") or {}).get("tela_transport", "cli") != "cli"
    ):
        raise ValueError("dialogue_drive 目前仅接入 Tela CLI，其他后端尚未验证")
    _, doc = compose(root, plan)
    tracks = doc["tracks"]
    if not tracks:
        raise ValueError("dialogue_drive 未绑定任何对白")
    return tracks


def worker(backend, root, request, out):
    if backend == "index":
        from indextts.infer_v2_5 import IndexTTS2

        model = root / "checkpoints"
        tts = IndexTTS2(
            cfg_path=str(model / "config.yaml"),
            model_dir=str(model),
            use_qwen_emo=request["use_emo_text"],
        )
        tts.infer(output_path=str(out), **request)
    elif backend == "moss":
        import torch
        from moss_soundeffect_v2 import MossSoundEffectPipeline

        pipe = MossSoundEffectPipeline.from_pretrained(
            request.pop("weights"), torch_dtype=torch.bfloat16, device="cuda"
        )
        pipe.save_audio(pipe(**request), str(out))
    else:
        raise ValueError("unsupported worker")


def render(root, args):
    """Generate one candidate on explicit request only. Never auto-approve."""
    backend = args.backend
    paths = locations()
    info = doctor()["backends"]
    if info[backend]["missing"] or (backend == "moss" and info["effects"]["missing"]):
        raise ValueError("模型文件未就绪，请先运行 audio doctor")
    base = paths[backend]
    if backend == "index":
        plan = read(root / PLAN)
        line = unique_line(plan, args.line)
        profile, path, row = voice(root, plan, line)
        emotion = args.prompt or (line.get("delivery") or {}).get("emotion")
        request = dict(
            spk_audio_prompt=str(path),
            text=line["text"],
            lang=line.get("language") or profile["language"],
            use_emo_text=bool(emotion),
            emo_text=emotion or None,
        )
        inputs = dialogue_inputs(line, row)
    else:
        if not args.prompt or not 0 < args.seconds <= (
            30 if backend == "moss" else 600
        ):
            raise ValueError("请指定声音描述和有效时长")
        request = dict(prompt=args.prompt, seconds=args.seconds, seed=args.seed)
        if backend == "moss":
            request["weights"] = str(paths["effects"])
        inputs = {}
    files = [
        paths[k] / f
        for k in ([backend, "effects"] if backend == "moss" else [backend])
        for f in LAYOUT[k][1]
    ]
    version = digest([(str(f), f.stat().st_size, f.stat().st_mtime_ns) for f in files])
    key = digest([backend, version, inputs, request])
    folder = local(root, "audio/candidates/" + key)
    filename = "original.flac" if backend == "ace" else "original.wav"
    if not args.execute:
        return dict(
            status="NOT_RUN",
            backend=backend,
            inputs=inputs,
            key=key,
            output=str(folder / filename),
        )
    if folder.exists():
        receipt = read(folder / "result.json")
        if (
            receipt.get("key") != key
            or receipt.get("inputs") != inputs
            or receipt.get("backend") != backend
            or assets._sha256_file(folder / filename) != receipt["sha256"]
        ):
            raise ValueError("缓存发生变化")
        return receipt
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp) / "candidate"
        stage.mkdir()
        out = stage / filename
        if backend == "ace":
            cmd = [
                str(base / "bin/acemusic.exe"),
                "run",
                "--json",
                "--duration",
                str(args.seconds),
                "--seed",
                str(args.seed),
                "-o",
                str(out),
                "--",
                args.prompt,
            ]
            payload = None
        else:
            cmd = [
                str(base / ".venv/Scripts/python.exe"),
                "-X",
                "utf8",
                "-B",
                str(Path(__file__).resolve()),
                "_worker",
                backend,
                str(out),
            ]
            payload = json.dumps(request).encode()
        proc = subprocess.run(
            cmd,
            cwd=base,
            input=payload,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3600,
            env=dict(os.environ, HF_HUB_OFFLINE="1"),
        )
        if proc.returncode or not out.is_file():
            raise ValueError(f"{backend} 生成失败，退出码 {proc.returncode}")
        stream = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=sample_rate,duration,channels,duration_ts,time_base",
                "-of",
                "json",
                str(out),
            ]
        )
        facts = json.loads(stream)["streams"][0]
        if not float(facts["duration"]) > 0:
            raise ValueError("无有效音频")
        receipt = dict(
            status="UNREVIEWED",
            backend=backend,
            inputs=inputs,
            key=key,
            install_fingerprint=version,
            sha256=assets._sha256_file(out),
            audio=facts,
            output=str(folder / filename),
        )
        assets.write_json_atomic(stage / "result.json", receipt)
        stage.rename(folder)
    return receipt


def extract(root, args):
    source = args.file.resolve(strict=True)
    start, end = frame(args.start), frame(args.end)
    if start < 0 or end <= start:
        raise ValueError("试音区间无效")
    src = assets._sha256_file(source)
    folder = local(root, "audio/auditions/" + digest([src, start, end]))
    folder.parent.mkdir(parents=True, exist_ok=True)
    if folder.exists():
        result = read(folder / "result.json")
        if assets._sha256_file(folder / "audition.wav") != result["sha256"]:
            raise ValueError("试音文件已变化")
        return result
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        pending = Path(tmp) / "clip"
        pending.mkdir()
        out = pending / "audition.wav"
        ff(
            "-i",
            source,
            "-map",
            "0:a:0",
            "-af",
            f"aresample={RATE},atrim=start_sample={start}:end_sample={end},asetpts=PTS-STARTPTS",
            "-ac",
            2,
            "-c:a",
            "pcm_s16le",
            out,
        )
        if samples(out) != end - start:
            raise ValueError("试音区间超出音源")
        result = dict(
            source_sha256=src,
            start_sample=start,
            end_sample=end,
            sha256=assets._sha256_file(out),
            output=str(folder / out.name),
            status="UNREVIEWED",
        )
        assets.write_json_atomic(pending / "result.json", result)
        pending.rename(folder)
    return result


def probe(path):
    return json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,duration,nb_frames,r_frame_rate,width,height",
                "-of",
                "json",
                str(path),
            ],
            timeout=60,
        )
    )["streams"]


def mux(root, folder, doc, video):
    from fractions import Fraction

    seconds = doc["samples"] / RATE
    if video:
        source = video.resolve(strict=True)
        streams = [s for s in probe(source) if s["codec_type"] == "video"]
        if len(streams) != 1 or abs(frame(streams[0]["duration"]) - doc["samples"]) > 1:
            raise ValueError("画面与母轨时长不同，请按导演时钟剪辑或使用 --segments")
        hashes = [assets._sha256_file(source)]
        args = [
            "-i",
            source,
            "-i",
            folder / "master.wav",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
        ]
        tolerance = 1 / float(Fraction(streams[0]["r_frame_rate"]))
    else:
        project = read(root / "project.json")
        scenes = project["scenes"]
        if project.get("mode") != "drama" or [s["id"] for s in scenes] != list(
            doc["jobs"]
        ):
            raise ValueError("画面顺序或工程类型与母轨不符")
        if read(root / PLAN).get("audio_strategy") == "dialogue_drive":
            for scene in scenes:
                jid = scene["id"]
                expected = doc["tracks"].get(jid)
                bound = scene.get("audio_file")
                if expected:
                    if (
                        not bound
                        or assets._sha256_file(local(root, bound)) != expected["sha256"]
                    ):
                        raise ValueError(
                            f"{jid}: 已编译对白与当前切片不符，请重新构建并核对画面"
                        )
                elif bound:
                    raise ValueError(f"{jid}: 无对白段残留旧切片，请重新构建")
        fps = int((project.get("output") or {}).get("fps") or 24)
        if fps <= 0:
            raise ValueError("无效帧率")
        tolerance = 1 / fps
        args, filters, hashes = [], [], []
        size = None
        for i, scene in enumerate(scenes):
            file = local(root, scene["file"])
            streams = [s for s in probe(file) if s["codec_type"] == "video"]
            if len(streams) != 1:
                raise ValueError(f"{file}: 需要唯一视频流")
            info = streams[0]
            start, end = doc["jobs"][scene["id"]]
            n = round(Fraction(end * fps, RATE)) - round(Fraction(start * fps, RATE))
            dims = (info["width"], info["height"])
            if (
                Fraction(info["r_frame_rate"]) != fps
                or n < 1
                or int(info["nb_frames"]) < n
                or size not in (None, dims)
                or abs(frame(scene["seconds"]) - (end - start)) > 1
            ):
                raise ValueError(f"{file}: 帧数、规格或计划不一致")
            size = dims
            hashes.append(assets._sha256_file(file))
            args.extend(["-i", file])
            filters.append(f"[{i}:v]trim=end_frame={n},setpts=PTS-STARTPTS[v{i}]")
        labels = "".join(f"[v{i}]" for i in range(len(scenes)))
        filters.append(f"{labels}concat=n={len(scenes)}:v=1:a=0[out]")
        args += [
            "-i",
            folder / "master.wav",
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-map",
            f"{len(scenes)}:a:0",
            "-c:v",
            "libx264",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
        ]
    dest = folder / (digest(hashes) + ".mp4")
    if dest.exists():
        raise ValueError("候选已存在，不覆盖")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        out = Path(tmp) / "mix.mp4"
        ff(*args, "-c:a", "aac", "-ar", RATE, out)
        streams = probe(out)
        if sorted(x["codec_type"] for x in streams) != ["audio", "video"] or any(
            abs(float(x["duration"]) - seconds) > tolerance for x in streams
        ):
            raise ValueError("输出流或时长不符")
        out.rename(dest)
    receipt = dict(
        output=str(dest),
        sha256=assets._sha256_file(dest),
        video_sources=hashes,
        master_sha256=doc["master_sha256"],
        streams=streams,
        status="UNREVIEWED",
    )
    assets.write_json_atomic(dest.with_suffix(".json"), receipt)
    return receipt


def main(argv):
    parser = argparse.ArgumentParser(prog="h3av audio")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("doctor", help="只检查本地文件")
    ops = {}
    for name in ("extract", "register", "render", "plan", "compose", "mux"):
        ops[name] = sub.add_parser(name)
        ops[name].add_argument("--project", type=Path, required=True)
    reg = ops["register"]
    reg.add_argument(
        "--kind",
        choices=["voice_sample", "dialogue", "music", "sfx", "ambience"],
        required=True,
    )
    reg.add_argument("--file", type=Path, required=True)
    reg.add_argument("--character")
    reg.add_argument("--line")
    for field in ("id", "approval", "sha256"):
        reg.add_argument("--" + field, required=True)
    run = ops["render"]
    run.add_argument("--backend", choices=["index", "moss", "ace"], required=True)
    run.add_argument("--prompt")
    run.add_argument("--line")
    run.add_argument("--seconds", type=float, default=0)
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--execute", action="store_true")
    ops["extract"].add_argument("--file", type=Path, required=True)
    ops["extract"].add_argument("--start", type=float, default=0)
    ops["extract"].add_argument("--end", type=float, required=True)
    source = ops["mux"].add_mutually_exclusive_group(required=True)
    source.add_argument("--video", type=Path)
    source.add_argument("--segments", action="store_true")
    ops["mux"].add_argument("--replace-audio", action="store_true", required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "doctor":
            result = doctor()
        else:
            root = args.project.resolve(strict=True)
            if args.action == "extract":
                result = extract(root, args)
            elif args.action == "register":
                result = register(root, args)
            elif args.action == "render":
                result = render(root, args)
            elif args.action == "plan":
                result = schedule(root, read(root / PLAN))
            else:
                folder, result = compose(
                    root, read(root / PLAN), args.action == "compose"
                )
                if args.action == "mux":
                    result = mux(root, folder, result, args.video)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OSError,
        subprocess.SubprocessError,
        wave.Error,
        ArithmeticError,
        EOFError,
    ) as exc:
        print(f"BLOCKED audio: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["_worker"]:
        sys.path.insert(0, str(Path.cwd()))
        worker(sys.argv[2], Path.cwd(), json.load(sys.stdin), Path(sys.argv[3]))
    else:
        raise SystemExit(main(sys.argv[1:]))
