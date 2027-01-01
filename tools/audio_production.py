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
import time
import uuid
import wave
from datetime import datetime, timezone
from decimal import Decimal

import asset_manager as assets
import ace_adapter
import audio_decision
import audio_workshop
from capability_engine import audio_implementation, load_catalog
import resource_runtime

RATE = 48000
PLAN = "task/drama/drama-plan.json"
LAYOUT = {
    "qwen": ("services/tts-qwen", [
        ".venv/Scripts/python.exe", "qwen_tts/inference/qwen3_tts_model.py",
    ]),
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
# 音频工具集（修复/转写/分轨/换声/扒谱）的服务环境、运行时 DLL 与权重。
LAYOUT.update(audio_workshop.layout())


# All three Qwen packages have the same file layout. Their purposes come from DICI.
for _implementation in load_catalog()["implementations"]:
    if _implementation.get("provider") != "qwen" or _implementation["capability_id"] != "audio.voice_generation":
        continue
    _contract = _implementation["adapter"]
    LAYOUT[_contract["model_key"]] = ("models/Qwen3-TTS/" + _contract["model_id"], [
        "config.json", "model.safetensors", "vocab.json", "merges.txt", "generation_config.json",
        "speech_tokenizer/config.json", "speech_tokenizer/model.safetensors",
    ])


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


def doctor(deep=False):
    """Lightweight, read-only readiness report with per-dimension states.

    Never starts a model or a service: ACE status uses `ps --json` only; Tela/ComfyUI
    services are not probed here. `deep=True` additionally reads the installed ACE CLI's
    help text (still no service start). Inference verification is always NOT_RUN until a
    real generated sample is checked.
    """
    found = locations()
    gpu_report = resource_runtime.probe_gpu()
    gpu_state = gpu_report.get("status") or "UNKNOWN"
    report = {}
    for name, (_, files) in LAYOUT.items():
        root = found.get(name)
        if name == "ace" and root:
            missing = ace_adapter.missing_files(root)
        else:
            missing = [
                f
                for f in files
                if not root or not (root / f).is_file() or not (root / f).stat().st_size
            ]
        config_state = "CONFIGURED" if root else "NOT_CONFIGURED"
        files_state = "PRESENT" if not missing else "MISSING"
        service = {"status": "NOT_APPLICABLE", "evidence": "无独立服务"}
        if name == "ace":
            exe = ace_adapter.executable(root) if root else None
            cli_state = "AVAILABLE" if exe and exe.is_file() else "UNAVAILABLE"
            runtime_state = (
                "READY" if cli_state == "AVAILABLE"
                else ("NOT_CHECKED" if not root else "INVALID")
            )
            if exe and exe.is_file():
                service = resource_runtime.ace_service_status(exe)
            else:
                service = {"status": "UNKNOWN", "evidence": "可执行文件不存在"}
            model_state = "UNLOADED" if service["status"] == "STOPPED" else "UNKNOWN"
        elif name in ("index", "moss", "qwen", "audio_cpp"):
            venv = root / ".venv/Scripts/python.exe" if root else None
            cli_state = "AVAILABLE" if venv and venv.is_file() else "UNAVAILABLE"
            runtime_state = (
                "READY" if cli_state == "AVAILABLE"
                else ("NOT_CHECKED" if not root else "INVALID")
            )
            model_state = "UNLOADED"
        elif name == "cpp_runtime":
            cli_state = "NOT_APPLICABLE"
            runtime_state = "READY" if not missing else "INVALID"
            model_state = "NOT_APPLICABLE"
        elif name == "cpp_models":
            cli_state, runtime_state = "NOT_APPLICABLE", "NOT_APPLICABLE"
            model_state = "UNLOADED" if not missing else "MISSING"
        else:
            cli_state, runtime_state, model_state = "NOT_CHECKED", "NOT_CHECKED", "UNLOADED"
        dimensions = {
            "config": config_state,
            "files": files_state,
            "runtime_env": runtime_state,
            "cli": cli_state,
            "service": service["status"],
            "model": model_state,
            "inference": "NOT_RUN",
            "gpu_resource": gpu_state,
        }
        row = dict(
            root=str(root) if root else None,
            missing=missing,
            status="MISSING" if missing else "FILES_PRESENT",
            dimensions=dimensions,
            service_evidence=service.get("evidence"),
        )
        if deep and name == "ace" and root:
            row["capabilities"] = ace_adapter.discover(root)
        report[name] = row
    deep_result = {
        "backends": report,
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
        "inference": "NOT_RUN",
        "services": {name: row["dimensions"]["service"] for name, row in report.items()},
        "gpu": gpu_report,
        # Device availability is not task sufficiency: 2.9 GiB free can still be too
        # little for ACE. Doctor only reports device state; task fit is decided when a
        # generation acquires a lease with an explicit --min-free-mb / backend need.
        "gpu_task_fit": {
            "status": "UNKNOWN",
            "note": "Doctor 只探测设备可用与当前可用显存；任务是否足够需在生成申请资源时按后端需求和 --min-free-mb 判断，不把 AVAILABLE 当作任务资源充足",
        },
        "deep": bool(deep),
        "side_effects": "readonly: no model load, no service start, no lease acquired",
    }
    deep_result["audio_workshop"] = audio_workshop.readiness(found)
    return deep_result


def ace_capabilities():
    """Probe the installed ACE CLI's controls (no model is started)."""
    base = locations().get("ace")
    if base is None:
        return {
            "schema": ace_adapter.CONTROLS_SCHEMA,
            "error": "未配置 ACE 安装目录（H3_ACE_ROOT / audio-paths.json ace_root）",
            "controls": {},
        }
    return ace_adapter.discover(base)


def _sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def local(root, rel):
    root = Path(root).resolve()
    p = root / rel
    if p.resolve() != p or not p.is_relative_to(root):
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
        if path.is_relative_to(root / "audio/auditions"):
            clip = read(path.parent / "result.json")
            if clip["sha256"] != args.sha256:
                raise ValueError("试音与提取回执不一致")
            source["audition"] = {
                k: clip[k] for k in ("source_sha256", "start_sample", "end_sample")
            }
    if args.kind == "dialogue":
        plan = dialogue_plan(root)
        line = unique_line(plan, args.line)
        _, _, sample = voice(root, plan, line)
        source.update(
            line_id=args.line,
            line_sha256=line_hash(line),
            voice_sha256=sample["sha256"],
        )
    if path.is_relative_to(root / "audio/candidates"):
        receipt = read(path.parent / "result.json")
        impl = audio_implementation(receipt.get("capability_id"), backend=receipt["backend"], model_id=receipt.get("model_id"))
        if args.kind == "voice_sample" and receipt.get("inputs", {}).get("character_id") != args.character:
            raise ValueError("候选试音角色与登记角色不一致")
        if (
            receipt.get("sha256") != args.sha256
            or receipt.get("key") != path.parent.name
            or args.kind not in impl["adapter"]["asset_kinds"]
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


def performance_events(root, route):
    """Only the selected director master owns timed events. Never infer them from prose."""
    if route == "dance":
        path = local(root, "task/reference-map.json")
        if not path.is_file():
            return []
        doc = read(path)
        direction = doc.get("creative_direction") if isinstance(doc, dict) else None
        if not isinstance(direction, dict):
            return []
        return validate_events(direction.get("performance_events", []))
    if route != "motion_transfer":
        return []
    import director_intent
    for rel in director_intent.ROUTE_MASTERS[route]:
        path = local(root, rel)
        if not path.is_file():
            continue
        intent = director_intent.explicit_intent(route, read(path))
        if intent is not None:
            if not isinstance(intent, dict):
                raise ValueError(f"{rel}: director_intent 必须是对象")
            return validate_events(intent.get("performance_events", []))
    return []


def validate_events(events):
    if not isinstance(events, list):
        raise ValueError("director_intent.performance_events 必须是数组")
    if not events:
        return []
    schema = read(Path(__file__).resolve().parents[1] / "schemas/director-intent-v1.schema.json")
    from jsonschema import Draft202012Validator
    validator = Draft202012Validator(schema["properties"]["performance_events"])
    error = next(validator.iter_errors(events), None)
    if error:
        raise ValueError(f"director_intent.performance_events{error.json_path[1:]}: {error.message}")
    seen = set()
    for index, event in enumerate(events):
        where = f"director_intent.performance_events[{index}]"
        if not all(math.isfinite(event.get(k, 0)) for k in ("start", "end", "gain_db")):
            raise ValueError(f"{where}: 时间与增益必须是有限数")
        eid = event["event_id"]
        if not eid.strip() or eid in seen:
            raise ValueError(f"{where} event_id 为空或重复: {eid}")
        seen.add(eid)
        if event["start"] < 0 or frame(event["end"]) <= frame(event["start"]):
            raise ValueError(f"{eid}: 需要非空的全片时间窗 [start,end)")
        if event["lip_sync"] and (event["source"] != "on_screen" or event["production"] == "post"
                                  or event["kind"] not in ("dialogue", "vocal")):
            raise ValueError(f"{eid}: lip_sync 需要画内发声与实际口型驱动，后期叠音不提供同步")
        if event["kind"] in ("dialogue", "narration") and not event.get("text", "").strip():
            raise ValueError(f"{eid}: 缺少 text")
    return events


def performance_windows(events, jobs):
    """Project film seconds onto consecutive target Jobs, never source-video offsets."""
    if not events:
        return {}
    elapsed = Decimal(0)
    windows = {}
    for jid, seconds in jobs:
        left = frame(elapsed)
        elapsed += Decimal(str(seconds))
        right = frame(elapsed)
        if right <= left or jid in windows:
            raise ValueError(f"{jid}: 无效或重复的声音时间窗")
        windows[jid] = []
        for event in events:
            start, end = frame(event["start"]), frame(event["end"])
            if end <= left or start >= right:
                continue
            windows[jid].append(dict(event, local=[(max(start, left) - left) / RATE,
                                                    (min(end, right) - left) / RATE],
                                     continues_in=start < left, continues_out=end > right))
    for event in events:
        if frame(event["end"]) > frame(elapsed):
            raise ValueError(f"{event['event_id']}: 超出全片 {elapsed}s")
    return windows


def performance_voices(events):
    lines, profiles = [], {}
    for event in events:
        if event["production"] != "post" or event["kind"] not in ("dialogue", "narration"):
            continue
        eid = event["event_id"]
        for key in ("character_id", "voice_profile_id", "reference_audio_id", "language"):
            if not event.get(key, "").strip():
                raise ValueError(f"{eid}: 配音缺少 {key}")
        vid = event["voice_profile_id"]
        profile = dict(voice_id=vid, character_id=event["character_id"],
                       reference_audio_id=event["reference_audio_id"], language=event["language"])
        if profiles.setdefault(vid, profile) != profile:
            raise ValueError(f"{eid}: {vid} 音色绑定冲突")
        lines.append(dict(line_id=eid, **{k: event[k] for k in (
            "text", "character_id", "voice_profile_id", "delivery", "language") if k in event}))
    return dict(dialogue_lines=lines, voice_profiles=list(profiles.values()))


def dialogue_plan(root):
    from contract_service import detect_route
    route = detect_route(root)
    if route in ("dance", "motion_transfer"):
        return performance_voices(performance_events(root, route))
    if route == "galgame":
        raise ValueError("Galgame 请使用 audio galgame-voice")
    return read(local(root, PLAN))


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
    reference = profile.get("reference_audio_id")
    if not reference:
        route = (audio_decision.resolve(plan).get("voice_routes") or {}).get(
            line["character_id"], {}
        )
        reference = route.get("reference_audio_id")
    if not reference:
        raise ValueError(
            "音色样本缺失：voice_profiles 与 audio_production_plan.voice_profiles "
            "均未提供 reference_audio_id"
        )
    path, row = audio_file(root, reference, "voice_sample")
    if row["source"]["character_id"] != line["character_id"]:
        raise ValueError("音色授权角色不一致")
    return profile, path, row


def voice_reference_bindings(root, plan, job_id=None, *, decision=None):
    """Resolve identity-only voice references for H3-native performance.

    Only characters whose production route is ``h3_voice_reference`` are
    returned.  The audio sample constrains vocal identity; it is never a
    delivery track and its emotional performance is not copied.
    """
    if decision is None:
        decision = audio_decision.resolve(plan)
    if decision["state"] != "READY":
        raise ValueError(decision["next_step"])
    routes = decision.get("voice_routes") or {}
    active = None
    if job_id:
        active = set()
        lines = {line["line_id"]: line for line in plan.get("dialogue_lines", [])}
        for scene in plan.get("scenes") or []:
            jobs = [j for j in scene.get("jobs") or []
                    if (j.get("job_id") or j.get("id")) == job_id]
            if not jobs:
                continue
            span = jobs[0].get("scene_time_range") or []
            if len(span) != 2:
                continue
            for event in (scene.get("scene_timeline") or {}).get("dialogue_events") or []:
                start, end = event.get("start"), event.get("end")
                if start is None or end is None:
                    continue
                if max(span[0], start) < min(span[1], end):
                    active.add(audio_decision.dialogue_line(lines, event)["character_id"])
    bindings = []
    root = Path(root)
    for character_id in sorted(routes):
        if active is not None and character_id not in active:
            continue
        route = routes.get(character_id) or {}
        if route.get("production_route") != "h3_voice_reference":
            continue
        reference_id = route.get("reference_audio_id")
        if not reference_id:
            raise ValueError(f"{character_id}: h3_voice_reference 缺少 reference_audio_id")
        path, row = audio_file(root, reference_id, "voice_sample")
        if row.get("source", {}).get("character_id") != character_id:
            raise ValueError(f"{reference_id}: 音色授权角色不一致")
        try:
            rel = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = path.resolve().as_posix()
        bindings.append({
            "character_id": character_id,
            "voice_id": route.get("voice_id"),
            "reference_audio_id": reference_id,
            "file": rel,
            "sha256": row["sha256"],
            "usage": "voice_identity_only",
        })
    return bindings


def delivery_prompt(line):
    """Translate explicit vocal direction into an IndexTTS natural-language cue.

    The plan's ``delivery`` is authoritative; this mapping only restates the
    declared values and never invents an emotion or performance not in the plan.
    """
    delivery = line.get("delivery") or {}
    emotion = str(delivery.get("emotion") or "").strip()
    if not emotion:
        return None
    labels = {
        "intensity": {"low": "克制", "medium": "适中", "high": "强烈"},
        "pace": {"slow": "偏慢", "measured": "平稳", "fast": "偏快"},
        "breath": {
            "controlled": "呼吸平稳",
            "audible": "呼吸可闻",
            "labored": "呼吸费力",
            "held": "屏息克制",
        },
        "volume": {
            "whisper": "耳语",
            "low": "轻声",
            "conversational": "日常音量",
            "raised": "提高音量",
            "shout": "喊叫",
        },
    }
    details = []
    for key, table in labels.items():
        value = delivery.get(key)
        if value in table:
            details.append(
                f"情绪{table[value]}" if key == "intensity" else table[value]
            )
    articulation = str(delivery.get("articulation") or "").strip()
    if articulation:
        details.append(articulation)
    text = emotion if not details else f"{emotion}；" + "，".join(details)
    return text[:512]


def index_language(value):
    tag = value.strip().lower()
    return {
        "chinese": "zh",
        "mandarin": "zh",
        "中文": "zh",
        "普通话": "zh",
        "english": "en",
        "japanese": "ja",
        "spanish": "es",
        "cantonese": "yue",
    }.get(tag, tag.split("-")[0])


def bind(root, args):
    path = local(root, PLAN)
    before = assets._sha256_file(path)
    plan = read(path)
    if args.voice:
        profiles = [v for v in plan["voice_profiles"] if v["voice_id"] == args.voice]
        if len(profiles) != 1:
            raise ValueError("需要唯一 voice_id")
        target = profiles[0]
        key = "reference_audio_id"
        _, row = audio_file(root, args.id, "voice_sample")
        if row["source"]["character_id"] != target["character_id"]:
            raise ValueError("样本与角色不符")
    else:
        target = unique_line(plan, args.line)
        key = "audio_asset_id"
        checked_dialogue(root, plan, target, args.id)
    old = target.get(key)
    if old != args.id:
        if old != args.replace:
            raise ValueError(f"当前绑定为 {old}，换声或换对白须用 --replace 指明原 ID")
        target[key] = args.id
        if assets._sha256_file(path) != before:
            raise ValueError("计划已变化，重新读取后再绑定")
        assets.write_json_atomic(path, plan)
    return dict(
        target=args.voice or args.line,
        previous=old,
        asset_id=args.id,
        changed=old != args.id,
    )


def checked_dialogue(root, plan, line, aid):
    _, _, sample = voice(root, plan, line)
    path, row = audio_file(root, aid, "dialogue")
    for key, value in dialogue_inputs(line, sample).items():
        if key != "voice_id" and row["source"].get(key) != value:
            raise ValueError(f"{line['line_id']}: 台词、表演或音色已变化，请复核对白")
    return path


def direct(root, plan):
    """Read a draft before jobs or final timing exist. Never infer artistic intent."""
    decision = audio_decision.resolve(plan)
    strategy = decision["strategy"]
    cfg_path = local(root, "task/build-config.json")
    cfg = read(cfg_path) if cfg_path.is_file() else {}
    from reading_receipt import locked_platform

    lock = locked_platform(root)
    engine = lock["engine"]
    transport = (cfg.get("execution_policy") or {}).get("tela_transport", "cli")
    lines = plan.get("dialogue_lines", [])
    active = {line.get("voice_profile_id") for line in lines}
    requests = []
    assets_now = assets.list_assets(root) if active else []
    for vid in sorted(active, key=str):
        profiles = [
            p for p in plan.get("voice_profiles", []) if p.get("voice_id") == vid
        ]
        if not vid or len(profiles) != 1:
            raise ValueError(f"{vid}: 发声角色需要唯一音色档案")
        profile = profiles[0]
        speaker = profile["character_id"]
        spoken = [line for line in lines if line.get("voice_profile_id") == vid]
        if any(line["character_id"] != speaker for line in spoken):
            raise ValueError(f"{vid}: 发声角色不一致")
        route = decision["voice_routes"].get(speaker) or {}
        selected = profile.get("reference_audio_id") or route.get("reference_audio_id")
        available = [
            a["asset_id"]
            for a in assets_now
            if a.get("kind") == "voice_sample"
            and a.get("source", {}).get("character_id") == speaker
        ]
        row = dict(
            voice_id=vid,
            character_id=speaker,
            language=profile.get("language"),
            description=profile.get("voice_description"),
            production_route=route.get("production_route"),
            identity_requirement=route.get("identity_requirement"),
            voice_status=route.get("status"),
            selected=selected,
            registered=available,
            lines=[line["line_id"] for line in spoken],
        )
        if selected:
            try:
                voice(root, plan, spoken[0])
                row["action"] = "REUSE"
            except (OSError, ValueError, KeyError) as exc:
                row.update(action="RECHECK", reason=str(exc))
        else:
            row["action"] = "SELECT" if available else "PLAN_H3_AUDITION"
            row["brief"] = (
                "单人原创短句，自然语速，无音乐、其他人声和明显环境声。试听后确认。"
            )
        requests.append(row)
    routes = {
        "native_av": "保留原生表演，无需外部台词，不承诺锁声",
        "dialogue_drive": (
            "无发声角色，无需驱动"
            if not lines
            else "可评估独立对白，先选声再实测时长"
            if engine == "tela" and transport == "cli"
            else "需确认 Tela CLI，禁止自动切换引擎"
        ),
        "voice_reference": "H3 原生表演 + 音色身份参考；需对应引擎能力证据为 SUPPORTED，参考音频只锁声线，不作对白驱动",
        "mixed": "按角色/逐事件混合路线；未验证能力与跨路线冲突会阻断，不静默降级",
    }
    new_production_plan = (
        "audio_production_plan" in plan and plan.get("audio_production_plan") is not None
    )
    providers = {k: audio_implementation(cid)["provider"] for k, cid in (
        ("sfx", "audio.sfx_generation"), ("music", "audio.music_generation"))}
    layers = []
    for scene in plan.get("scenes", []):
        direction = scene.get("audio_direction") or {}
        timeline = scene.get("scene_timeline") or {}
        for layer, kind, backend, items in [
            ("sound_events", "sfx", providers["sfx"], timeline.get("sound_events", [])),
            ("ambience_beds", "ambience", providers["sfx"], direction.get("ambience_beds", [])),
            ("diegetic_music", "music", providers["music"], direction.get("diegetic_music", [])),
            (
                "non_diegetic_score",
                "music",
                providers["music"],
                [direction["non_diegetic_score"]]
                if direction.get("non_diegetic_score")
                else [],
            ),
        ]:
            for i, item in enumerate(items):
                label = (
                    item.get("event_id")
                    or item.get("bed_id")
                    or item.get("source")
                    or i
                )
                aid = item.get("audio_asset_id")
                prompt = item.get("production_prompt")
                route = None
                if new_production_plan:
                    route_row = audio_decision.layer_route(plan, layer, label, item)
                    route = route_row.get("production_route") if route_row else None
                    can_generate = (route in audio_decision.MUSIC_ROUTES if kind == "music"
                                    else route in audio_decision.SFX_ROUTES)
                    source = (
                        "asset"
                        if aid
                        else "external"
                        if can_generate and prompt
                        else "native"
                        if route == "h3_native"
                        else "decision_required"
                    )
                    candidate = backend if can_generate and prompt and not aid else None
                else:
                    source = (
                        "asset"
                        if aid
                        else "external"
                        if prompt
                        else "native"
                        if strategy == "native_av"
                        else "decision_required"
                        if decision["state"] != "READY"
                        else "check_final_mix"
                    )
                    candidate = backend if prompt else None
                row = dict(
                    scene_id=scene["scene_id"],
                    kind=kind,
                    event=label,
                    selected=aid,
                    candidate=candidate,
                    source=source,
                )
                if new_production_plan:
                    row["route"] = route
                layers.append(row)
    from drama_timeline import drama_review_targets
    shared = drama_review_targets(plan)["cross_job_voices"]
    next_step = (
        decision["next_step"]
        if decision["state"] != "READY"
        else "复核引擎与策略，不可自动改锁"
        if strategy == "voice_reference"
        or (
            strategy == "dialogue_drive"
            and (not lines or engine != "tela" or transport != "cli")
        )
        else "跨段原生声画未锁音色。需固定声线时先确认 Tela CLI 对白驱动、批准样本与逐句音轨；保留原生则逐角色跨段对听。"
        if strategy == "native_av" and shared
        else "原生声画，无需外部配音。试音建议只用于角色设计。"
        if strategy == "native_av"
        else "确认并绑定试音样本"
        if any(x["action"] != "REUSE" for x in requests)
        else "登记并绑定已审对白，或授权后使用独立配音制作候选"
        if any(not x.get("audio_asset_id") for x in lines)
        else "运行 audio timing 复核台词与动作时间轴"
    )
    return dict(
        cross_job_voices=shared,
        layers=layers,
        audio_plan=decision,
        blockers=decision["blockers"],
        warnings=decision["warnings"],
        next_step=next_step,
        engine_reasons=lock.get("reasons", []),
        strategy=strategy,
        explicit=decision["explicit"],
        engine=engine,
        transport=transport,
        options=routes,
        voices=requests,
        unbound_lines=[x["line_id"] for x in lines if not x.get("audio_asset_id")],
        inference="NOT_RUN",
    )


def decode_audio(source, path):
    ff("-i", source, "-ar", RATE, "-ac", 2, "-c:a", "pcm_s16le", path)
    length = samples(path)
    if not length:
        raise ValueError("空音轨")
    return length


def timing(root, plan):
    """Measure the same PCM used for mixing, even before Job segmentation."""
    decision = audio_decision.resolve(plan)
    events = {}
    lines = {line["line_id"]: line for line in plan.get("dialogue_lines", [])}
    if len(lines) != len(plan.get("dialogue_lines", [])):
        raise ValueError("重复 line_id")
    for scene in plan.get("scenes", []):
        for ev in (scene.get("scene_timeline") or {}).get("dialogue_events", []):
            lid = ev["line_id"]
            audio_decision.dialogue_line(lines, ev)
            if lid in events:
                raise ValueError(f"{lid}: 重复事件")
            events[lid] = (scene["scene_id"], ev)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, line in enumerate(plan.get("dialogue_lines", [])):
            lid = line["line_id"]
            route = (decision.get("line_routes") or {}).get(lid, {})
            timing_policy = route.get("timing_policy")
            row = dict(
                line_id=lid,
                production_route=route.get("production_route"),
                timing_policy=timing_policy,
                status="NEEDS_RECORDING",
            )
            rows.append(row)
            if not line.get("audio_asset_id"):
                if timing_policy == "performance_driven":
                    row.update(
                        status="NATIVE"
                        if route.get("production_route") == "h3_native"
                        else "PERFORMANCE_SYNC"
                    )
                    row["needs_measured_audio"] = False
                continue
            source = checked_dialogue(root, plan, line, line["audio_asset_id"])
            count = decode_audio(source, Path(tmp) / f"{i}.wav")
            row.update(status="NEEDS_EVENT", samples=count, seconds=count / RATE)
            if lid not in events:
                continue
            sid, ev = events[lid]
            start, end = frame(ev["start"]), frame(ev["end"])
            if start < 0 or end <= start:
                raise ValueError(f"{lid}: 事件区间无效")
            extra = count - (end - start)
            row.update(
                scene_id=sid,
                event_id=ev["event_id"],
                slot_samples=end - start,
                measured_end=(start + count) / RATE,
                delta_seconds=extra / RATE,
                status="OVERFLOW" if extra > 0 else "FITS",
            )
    return dict(
        sample_rate=RATE,
        lines=rows,
        needs_revision=any(
            r["status"] not in ("FITS", "NATIVE", "PERFORMANCE_SYNC") for r in rows
        ),
    )


def frame(t):
    return round(Decimal(str(t)) * RATE)


def schedule(root, plan):
    """Scene events are the only clock. Do not repeat a sentence for each Job."""
    from build_drama_job_context import _job_scene_window

    root = Path(root).resolve()
    lines = {x["line_id"]: x for x in plan.get("dialogue_lines", [])}
    if len(lines) != len(plan.get("dialogue_lines", [])):
        raise ValueError("重复 line_id")
    jobs, cues, seen = {}, [], set()
    offset = 0
    previous = {}
    for scene in plan["scenes"]:
        following = {}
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
        timeline = scene.get("scene_timeline") or {}
        direction = scene.get("audio_direction") or {}

        def add(item, kind, aid, event, *, layer=None, **meta):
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
            if layer:
                for key in ("continue_from_previous", "duck_under_dialogue"):
                    if key in item and not isinstance(item[key], bool):
                        raise ValueError(f"{event}: {key} 必须为布尔值")
                slot = (layer, aid)
                span = stop - start
                fades = []
                for side in ("fade_in", "fade_out"):
                    default = (
                        min(span, RATE // 4) if item.get("continuity") == side else 0
                    )
                    key = side + "_seconds"
                    fades.append(frame(item[key]) if key in item else default)
                if min(fades) < 0 or sum(fades) > span:
                    raise ValueError(f"{event}: 淡入淡出长度超过事件区间")
                source_start = 0
                if item.get("continue_from_previous"):
                    candidates = previous.pop(slot, [])
                    if start or len(candidates) != 1:
                        raise ValueError(
                            f"{event}: 续播需要上一场末尾唯一且同层同资产的声音，本场从零开始"
                        )
                    source_start = candidates[0]
                if stop == end:
                    following.setdefault(slot, []).append(source_start + span)
                meta.update(
                    layer=layer,
                    source_start=source_start,
                    fade_in=fades[0],
                    fade_out=fades[1],
                    duck=kind == "music"
                    and item.get("duck_under_dialogue", layer == "score"),
                )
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
            line = audio_decision.dialogue_line(lines, ev)
            if line["line_id"] in seen:
                raise ValueError(f"对白重复 {line['line_id']}")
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
        for key, kind, layer, group in [
            ("event_id", "sfx", "sfx", timeline.get("sound_events", [])),
            ("bed_id", "ambience", "ambience", direction.get("ambience_beds", [])),
            ("source", "music", "diegetic", direction.get("diegetic_music", [])),
            ("source", "music", "score", [direction.get("non_diegetic_score") or {}]),
        ]:
            for i, item in enumerate(group):
                if item.get("audio_asset_id"):
                    add(
                        item,
                        kind,
                        item["audio_asset_id"],
                        item.get(key, str(i)),
                        layer=layer,
                    )
        previous = following
        offset += end
    if set(lines) != seen:
        raise ValueError("对白表与场景发声事件不一致")
    if not jobs or not cues:
        raise ValueError("没有已绑定音频的场景或 Job")
    return dict(
        sample_rate=RATE,
        samples=offset,
        jobs=jobs,
        cues=cues,
        mixer="scene-v2",
        peak_limit=0.89,
    )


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


def pcm_peak(path):
    from array import array

    peak = 0
    with wave.open(str(path)) as stream:
        while chunk := stream.readframes(RATE):
            values = array("h", chunk)
            if sys.byteorder != "little":
                values.byteswap()
            peak = max(peak, max(values), -min(values))
    return peak


def mix(root, spec, folder):
    """Mix once, then cut sample-exact Job tracks from the dialogue stem."""
    root = Path(root).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        inputs, filters, voices, beds, music = [], [], [], [], []
        decoded = {}
        warnings = []
        for i, cue in enumerate(spec["cues"]):
            if cue["sha256"] not in decoded:
                path = Path(scratch) / f"{i}.wav"
                decoded[cue["sha256"]] = (path, decode_audio(root / cue["path"], path))
            path, length = decoded[cue["sha256"]]
            span = cue["end"] - cue["start"]
            if cue["kind"] == "dialogue" and length > span:
                raise ValueError(
                    f"{cue['event']}: {length} samples / slot {span}，请运行 audio timing 核对导演时钟，不截断对白"
                )
            source = cue.get("source_start", 0)
            available = length - source
            if available <= 0:
                raise ValueError(f"{cue['event']}: 续播素材已耗尽，请补充音源")
            if available < span and (source or cue["kind"] in ("ambience", "music")):
                warnings.append(
                    dict(
                        scene=cue["scene"],
                        event=cue["event"],
                        short_samples=span - available,
                    )
                )
            inputs.extend(["-i", str(path)])
            chain = [
                f"atrim=start_sample={source}:end_sample={source + span}",
                "asetpts=PTS-STARTPTS",
                "aformat=sample_fmts=fltp",
                f"volume={cue['gain_db']}dB",
            ]
            for side in ("in", "out"):
                count = min(cue.get("fade_" + side, 0), available)
                if count:
                    at = 0 if side == "in" else min(span, available) - count
                    chain.append(f"afade=t={side}:ss={at}:ns={count}")
            chain.append(f"adelay={cue['start']}S:all=1")
            filters.append(f"[{i}:a]" + ",".join(chain) + f"[c{i}]")
            group = (
                voices
                if cue["kind"] == "dialogue"
                else music
                if cue.get("duck")
                else beds
            )
            group.append(f"[c{i}]")

        def layer(labels, name):
            filters.append(
                "".join(labels) + f"amix=inputs={len(labels)}:normalize=0,"
                f"apad=whole_len={spec['samples']},atrim=end_sample={spec['samples']}[{name}]"
            )

        maps = []
        limiter = f"alimiter=limit={spec['peak_limit']}:level=false:latency=true"
        if voices:
            layer(voices, "voice")
            split = (
                "asplit=3[drive][spoken][key]" if music else "asplit=2[drive][spoken]"
            )
            filters.append(f"[voice]{limiter},{split}")
            maps += ["-map", "[drive]", "-c:a", "pcm_s16le", folder / "dialogue.wav"]
            beds.append("[spoken]")
        if music and voices:
            layer(music, "music")
            filters.append(
                "[music][key]sidechaincompress=threshold=0.012:ratio=3:attack=20:release=350[ducked]"
            )
            beds.append("[ducked]")
        else:
            beds.extend(music)
        layer(beds, "sum")
        filters.append(f"[sum]{limiter}[mix]")
        graph_text = ";".join(filters)
        # Keep the filter graph out of a non-ASCII script path on Windows: some
        # FFmpeg builds cannot open filter_complex_script there. Inline ASCII
        # graphs avoid that path while large graphs still fall back to a script.
        input_chars = sum(len(str(item)) + 3 for item in inputs)
        if input_chars + len(graph_text) < 20000:
            graph_args = ("-filter_complex", graph_text)
        else:
            graph = Path(scratch) / "mix.txt"
            graph.write_text(graph_text, encoding="utf8")
            graph_args = ("-filter_complex_script", graph)
        ff(
            *inputs,
            *graph_args,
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
    peaks = {"master": pcm_peak(master)}
    if voices:
        peaks["dialogue"] = pcm_peak(folder / "dialogue.wav")
    if max(peaks.values()) > math.ceil(spec["peak_limit"] * 32768):
        raise ValueError("混音超出 PCM 峰值限制，请检查增益和 FFmpeg 限幅")
    doc = dict(
        pcm16_peaks=peaks,
        source_sha256=digest(spec),
        tracks=tracks,
        master_sha256=assets._sha256_file(master),
        warnings=warnings,
        ducking_active=bool(music and voices),
        **spec,
    )
    assets.write_json_atomic(folder / "mix.json", doc)
    return doc


def performance_spec(root, route, scenes):
    """Use the same facts in config generation and Runner preflight. No generated stems."""
    events = performance_events(root, route)
    if not events:
        return {}
    windows = performance_windows(events, ((s["id"], s["seconds"]) for s in scenes))
    for scene in scenes:
        for event in windows[scene["id"]]:
            where = f"{scene['id']}/{event['event_id']}"
            if event["production"] == "native" and scene.get("audio_file"):
                raise ValueError(f"{where}: 外置交付轨可能覆盖原生声音，请先混入交付轨或改用独立后期层")
            if event["production"] == "embedded" and not scene.get("audio_file"):
                raise ValueError(f"{where}: embedded 缺少实际 audio_file")
    plan = performance_voices(events)
    cues = []
    for e in events:
        if e["production"] != "post":
            continue
        eid, aid = e["event_id"], e.get("audio_asset_id")
        if not aid:
            raise ValueError(f"{eid}: 请先试听并登记后期声音，回填 audio_asset_id")
        kind = {"narration": "dialogue", "vocal": "sfx"}.get(e["kind"], e["kind"])
        if kind == "dialogue":
            path = checked_dialogue(root, plan, unique_line(plan, eid), aid)
        else:
            path, _ = audio_file(root, aid, kind)
        cues.append(dict(event=eid, scene=route, kind=kind, asset_id=aid,
                         path=path.relative_to(root).as_posix(), sha256=assets._sha256_file(path),
                         start=frame(e["start"]), end=frame(e["end"]), gain_db=e.get("gain_db", 0)))
    if cues and audio_implementation("audio.audio_processing", features=["mix"],
                                     operation="compose")["provider"] != "ffmpeg":
        raise ValueError("当前混音实现未接入")
    return dict(events=events, cues=cues, timeline=[(s["id"], frame(s["seconds"])) for s in scenes])


def verified_performance(root, route, scenes, cfg):
    spec = performance_spec(root, route, scenes)
    signature = (cfg.get("postprocess") or {}).get("performance_audio_sha256")
    if signature != (digest(spec) if spec else None):
        raise ValueError("表演声音或时位已变化，请重新生成配置并构建")
    return spec


def check_performance_clock(spec, durations, fps):
    if len(durations) != len(spec["timeline"]) or not fps:
        raise ValueError("缺少实际交付时间轴")
    expected = actual = 0
    for duration, (jid, count) in zip(durations, spec["timeline"]):
        if not duration:
            raise ValueError(f"{jid}: 缺少媒体时长")
        actual += frame(duration)
        expected += count
        if abs(actual - expected) > math.ceil(RATE / fps):
            raise ValueError(f"{jid}: 实际切点与声音设计偏差超过一帧，请核对交付裁切或重排事件")


def layer_mix(root, bed, count, cues, folder):
    layers = list(cues)
    for cue in layers:
        if cue["end"] > count or assets._sha256_file(local(root, cue["path"])) != cue["sha256"]:
            raise ValueError(f"{cue['event']}: 事件超出成片或音源已变更")
    if bed:
        layers.insert(0, dict(kind="ambience", event="base", scene="delivery", start=0, end=count,
                             path=str(bed), sha256=assets._sha256_file(bed), gain_db=0))
    mix(root, dict(samples=count, cues=layers, jobs={}, peak_limit=0.89), folder)
    return folder / "master.wav"


def mix_performance(root, video, spec):
    """Add each approved cue once to a freshly merged full cut, preserving the base track."""
    root, video = Path(root).resolve(), Path(video).resolve()
    streams = probe(video)
    picture, = [s for s in streams if s["codec_type"] == "video"]
    beds = [s for s in streams if s["codec_type"] == "audio"]
    if len(beds) > 1 or (not beds and any(e["production"] != "post" for e in spec["events"])):
        raise ValueError("成片缺少唯一的原声底轨")
    count = frame(picture["duration"])
    if not spec["cues"]:
        return
    with tempfile.TemporaryDirectory(dir=video.parent) as tmp:
        folder = Path(tmp) / "stems"
        layer_mix(root, video if beds else None, count, spec["cues"], folder)
        target = Path(tmp) / video.name
        ff("-i", video, "-i", folder / "master.wav", "-map", "0:v:0", "-map", "1:a:0",
           "-c:v", "copy", "-c:a", "aac", target)
        output = probe(target)
        result, = [s for s in output if s["codec_type"] == "video"]
        track, = [s for s in output if s["codec_type"] == "audio"]
        if (result["nb_frames"] != picture["nb_frames"]
                or abs(frame(track["duration"]) - count) > 1024):
            raise ValueError("后期混音后视频帧数或音频长度异常")
        os.replace(target, video)


def compose(root, plan, create=False):
    if audio_implementation("audio.audio_processing", features=["mix"], operation="compose")["provider"] != "ffmpeg":
        raise ValueError("当前混音实现未接入")
    root = Path(root).resolve()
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
    if not folder.exists():
        raise ValueError(
            "声音时间轴或混音版本已变化，请运行 audio compose 并复核构建绑定"
        )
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
    decision = audio_decision.resolve(plan)
    if decision["state"] != "READY":
        raise ValueError(decision["next_step"])
    strategy = decision["strategy"]
    native_routes = {"h3_native", "h3_voice_reference"}
    if strategy in ("native_av", "voice_reference"):
        return {}
    if strategy == "mixed":
        native_lines = [
            line_id
            for line_id, row in decision["line_routes"].items()
            if row.get("production_route") in native_routes
        ]
        external_lines = [
            line_id
            for line_id, row in decision["line_routes"].items()
            if row.get("production_route") not in native_routes
        ]
        if external_lines:
            raise ValueError(
                "混合声音路线仍包含外部音轨对白（"
                + "、".join(sorted(external_lines))
                + "）；当前 compose 只能编译整片外部对白，不能把原生对白混入强制音轨，请按 Scene/Job 拆分路线后再编译"
            )
        if native_lines:
            # All lines are H3-native (with or without identity-only voice
            # references): no external drive track is generated or injected.
            return {}
    if (
        strategy not in ("dialogue_drive", "mixed")
        or cfg.get("engine") != "tela"
        or (cfg.get("execution_policy") or {}).get("tela_transport", "cli") != "cli"
    ):
        raise ValueError("dialogue_drive 目前仅接入 Tela CLI，其他后端尚未验证")
    _, doc = compose(root, plan)
    tracks = doc["tracks"]
    if not tracks:
        raise ValueError("dialogue_drive 未绑定任何对白")
    return tracks


def _qwen_language(value):
    language = {"zh": "Chinese", "en": "English", "ja": "Japanese", "es": "Spanish",
                "fr": "French", "ko": "Korean", "de": "German", "it": "Italian",
                "ru": "Russian", "pt": "Portuguese"}.get(index_language(value or ""))
    if not language:
        raise ValueError("请明确指定受支持的语种，例如 --language zh")
    return language


def _qwen_sampling(args):
    """Explicit generation controls shared by all Qwen voice modes (replayable)."""
    options = {}
    seed = getattr(args, "seed", None)
    if seed is not None:
        options["seed"] = int(seed)
    temperature = getattr(args, "temperature", None)
    if temperature is not None:
        if not 0.1 <= float(temperature) <= 1.5:
            raise ValueError("采样温度需在 0.1–1.5 之间")
        options["temperature"] = round(float(temperature), 3)
    return options


def prepare(root, args, plan=None):
    """Resolve a single request for both render and episode production."""
    features = set(getattr(args, "require_feature", None) or ())
    if getattr(args, "speaker", None):
        features.add("custom_voice")
    impl = audio_implementation(getattr(args, "capability", None), backend=args.backend,
                                features=features)
    backend, adapter = impl["provider"], impl["adapter"]
    if impl["path"] != "tools/audio_production.py" or backend not in {"index", "qwen", "ace", "moss"}:
        raise ValueError("没有可用的本地适配器")
    if getattr(args, "temperature", None) is not None and backend != "qwen":
        raise ValueError("采样温度只适用于 Qwen 配音")
    if getattr(args, "capability", None) and getattr(args, "line", None) and impl["capability_id"] != "audio.voice_generation":
        raise ValueError("台词只用于独立配音")
    lyrics = getattr(args, "lyrics", None)
    lyric_file = getattr(args, "lyrics_file", None)
    if lyric_file is not None:
        lyrics = Path(lyric_file).read_text(encoding="utf-8-sig")
    if lyrics is not None and backend != "ace":
        raise ValueError("歌词只适用于 ACE")
    control = getattr(args, "control", None)
    control_file = getattr(args, "control_file", None)
    if control is not None and control_file is not None:
        raise ValueError("音乐控制参数只能给出一种来源")
    if control_file is not None:
        control = ace_adapter.control_from_file(control_file)
    if control is not None and backend != "ace":
        raise ValueError("音乐控制参数只适用于 ACE")
    paths = locations()
    info = doctor()["backends"]
    required = {"qwen": ["qwen", adapter.get("model_key")], "moss": ["moss", "effects"]}.get(backend, [backend])
    if any(info[k]["missing"] for k in required):
        raise ValueError("模型文件未就绪，请先运行 audio doctor")
    base = paths[backend]
    sample_text = (getattr(args, "sample_text", None) or "").strip()
    character = (getattr(args, "character", None) or "").strip()
    if adapter.get("voice_method") in ("voice_design", "custom_voice"):
        if not sample_text or not character or getattr(args, "line", None):
            raise ValueError("试音只用 --sample-text 和 --character，不接收正式台词 ID")
        request = dict(text=sample_text, language=_qwen_language(getattr(args, "language", None)),
                       **_qwen_sampling(args))
        instruction = (args.prompt or "").strip()
        if adapter["voice_method"] == "voice_design" and not instruction:
            raise ValueError("VoiceDesign 需要 --prompt 声线指导")
        if instruction:
            request["instruct"] = instruction
        if adapter["voice_method"] == "custom_voice":
            speaker = (getattr(args, "speaker", None) or "").strip().lower()
            config = read(paths[adapter["model_key"]] / "config.json")
            speakers = config["talker_config"]["spk_id"]
            if not speaker or speaker not in speakers:
                raise ValueError("请选择本地模型已安装的 --speaker：" + ", ".join(sorted(speakers)))
            request["speaker"] = speaker
        inputs = dict(character_id=character, sample_text_sha256=_sha256_text(sample_text))
    elif sample_text or character or getattr(args, "language", None):
        raise ValueError("独立试音须明确选择 voice_design 或 custom_voice 特性")
    elif impl["capability_id"] == "audio.voice_generation":
        if plan is None:
            plan = dialogue_plan(root)
        line = unique_line(plan, args.line)
        profile, path, row = voice(root, plan, line)
        # Qwen 声音克隆只吃干净台词 + 音色参考；计划里的 delivery 属于不支持该路线的字段，
        # 不应先被要求填写、再在执行层拒绝。外部显式 --prompt 仍按能力边界处理。
        emotion = args.prompt or (None if backend == "qwen" else delivery_prompt(line))
        request = dict(
            spk_audio_prompt=str(path),
            text=line["text"],
            lang=index_language(line.get("language") or profile["language"]),
            use_emo_text=bool(emotion),
            emo_text=emotion or None,
        )
        if backend == "qwen":
            if emotion:
                raise ValueError("当前配音实现只支持声线参考，不能静默忽略显式表演指导")
            language = _qwen_language(request["lang"])
            request = dict(text=line["text"], language=language, ref_audio=str(path),
                           x_vector_only_mode=True, **_qwen_sampling(args))
        inputs = dialogue_inputs(line, row)
    else:
        if (
            not args.prompt
            or not args.prompt.strip()
            or not 0 < args.seconds <= adapter["max_seconds"]
        ):
            raise ValueError("请指定声音描述和有效时长")
        request = dict(
            prompt=args.prompt.strip(), seconds=float(args.seconds), seed=args.seed
        )
        if backend == "ace":
            if lyrics is not None:
                lyrics = lyrics.strip()
                if not re.sub(r"\[[^\]]*\]", "", lyrics).strip():
                    raise ValueError("歌曲需要实际歌词，纯音乐请省略歌词参数")
                request["lyrics"] = lyrics
            if len(args.prompt) + len(lyrics or "") > 4096:
                raise ValueError("ACE 描述与歌词合计不能超过 4096 字符")
            plan_text = None
            score_text = None
            plan_caption_text = None
            reference_source = None
            if control is not None:
                mapped = ace_adapter.map_control(control, base_dir=root)
                capabilities = ace_adapter.discover(base)
                unsupported = [
                    name for name in mapped["capabilities_required"]
                    if not capabilities["controls"].get(name, {}).get("supported")
                ]
                if unsupported:
                    details = "; ".join(
                        f"{name}: {capabilities['controls'].get(name, {}).get('evidence')}"
                        for name in unsupported
                    )
                    raise ValueError("已安装的 ACE 不支持所需控制（不静默降级）：" + details)
                if mapped["reference_audio"] is not None:
                    runtime = capabilities.get("runtime") or {}
                    component = (capabilities.get("optional_components") or {}).get("sheet_sage2") or {}
                    if runtime.get("sheetsage2_available") is False:
                        raise ValueError(
                            "ACE cover 需要 SheetSage2 转写参考音频，但当前 ACE 服务报告 "
                            "sheetsage2=false；未启动生成。请先安装/配置 SheetSage2，"
                            "或改用非 Cover 控制；不静默降级。"
                        )
                    if runtime.get("sheetsage2_available") is None and component.get("present") is False:
                        raise ValueError(
                            "ACE cover 需要 SheetSage2（含 MERT）；服务未运行且磁盘模型目录未发现完整组件"
                            f"（状态 {component.get('status')}，路径 {component.get('path')}）；未启动生成。"
                            "请先由用户授权执行 `acemusic setup --sheetsage2`，或改用非 Cover 控制；不静默降级。"
                        )
                # Director target (music_control) and submitted ACE inputs are recorded
                # separately; see docs in references/ace-music.md.
                request["music_control"] = mapped["intent"]
                controls_meta = {
                    "limitations": mapped["limitations"],
                    "warnings": mapped["warnings"],
                    "flags": mapped["flags"],
                }
                if mapped["fields"]:
                    plan_text = ace_adapter.plan_text(mapped)
                    request["ace_plan"] = {
                        "schema": ace_adapter.PLAN_SCHEMA,
                        "fields": mapped["fields"],
                        "priorities": mapped["priorities"],
                        "unspecified": mapped["unspecified"],
                        "plan_sha256": _sha256_text(plan_text),
                        "ace_version": capabilities.get("version"),
                        "conflicts": mapped["conflicts"],
                    }
                if mapped["score"] is not None:
                    score_text = mapped["score"]["_text"]
                    controls_meta["score"] = {
                        k: v for k, v in mapped["score"].items() if k != "_text"
                    }
                for name in ("write_score", "score_output", "whole_song", "plan_caption"):
                    if mapped[name] is not None:
                        controls_meta[name] = mapped[name]
                if mapped["plan_caption"] is not None:
                    plan_caption_text = mapped["plan_caption"]["text"]
                    # --plan-caption-prompt rebuilds the strict LM prompt (# Caption / # Lyric
                    # headings included) and refuses to cut lyrics past 4096 characters.
                    if (
                        mapped["plan_caption"]["use_in_prompt"]
                        and len(plan_caption_text) + len(lyrics or "") + 32 > 4096
                    ):
                        raise ValueError(
                            "plan_caption.use_in_prompt 时描述与歌词（含 # Caption / # Lyric 标题行）"
                            "合计不能超过 4096 字符"
                        )
                if mapped["reference_audio"] is not None:
                    ref = mapped["reference_audio"]
                    reference_source = ref["path"]
                    controls_meta["reference_audio"] = {
                        k: v for k, v in ref.items() if k != "path"
                    }
                    try:
                        ref_streams = probe(Path(reference_source))
                        ref_duration = float(ref_streams[0]["duration"])
                    except (OSError, subprocess.SubprocessError, KeyError, IndexError, ValueError) as exc:
                        raise ValueError(f"无法读取参考音频时长：{exc}") from exc
                    if float(args.seconds) > ref_duration + 1e-6:
                        raise ValueError(
                            f"参考音频翻唱时长上限：请求 {format(float(args.seconds), 'g')}s "
                            f"超过参考音频 {ref_duration:.2f}s（已安装源码限制）"
                        )
                    controls_meta["reference_audio"]["duration_seconds"] = round(ref_duration, 3)
                request["ace_controls"] = controls_meta
        if backend == "moss":
            request["weights"] = str(paths["effects"])
        inputs = {}
    if backend == "ace":
        files = ace_adapter.install_files(paths[backend])
    else:
        files = [
            paths[k] / f
            for k in required
            for f in LAYOUT[k][1]
        ]
    version = digest([(str(f), f.stat().st_size, f.stat().st_mtime_ns) for f in files])
    if backend == "qwen":
        version = digest([version, adapter["model_id"], adapter["voice_method"]])
    key = digest([backend, version, inputs, request])
    folder = local(root, "audio/candidates/" + key)
    filename = "original.flac" if backend == "ace" else "original.wav"
    job = dict(
        backend=backend,
        capability_id=impl["capability_id"], model_id=adapter["model_id"],
        base=str(base),
        request=request,
        key=key,
        inputs=inputs,
        install_fingerprint=version,
        output=str(folder / filename),
    )
    if backend == "ace" and "ace_controls" in request:
        if "ace_plan" in request:
            job["plan_text"] = plan_text
        if score_text is not None:
            job["score_text"] = score_text
        if plan_caption_text is not None:
            job["plan_caption_text"] = plan_caption_text
        if reference_source is not None:
            job["reference"] = {"source": reference_source}
    return job


def cached(job):
    path = Path(job["output"])
    if not path.parent.exists():
        return None
    receipt = read(path.parent / "result.json")
    if (
        any(
            receipt.get(k) != job[k]
            for k in ("key", "inputs", "backend", "install_fingerprint")
        )
        or assets._sha256_file(path) != receipt["sha256"]
    ):
        raise ValueError(f"候选缓存已变化 {path}")
    if job.get("plan_text") is not None:
        plan_path = path.parent / "ace-plan.txt"
        expected = _sha256_text(job["plan_text"])
        if (
            receipt.get("ace_plan_sha256") != expected
            or not plan_path.is_file()
            or _sha256_text(plan_path.read_text(encoding="utf-8")) != expected
        ):
            raise ValueError(f"候选缓存已变化 {path}")
    if job.get("plan_caption_text") is not None:
        caption_path = path.parent / "plan-caption.txt"
        expected = _sha256_text(job["plan_caption_text"])
        if (
            receipt.get("ace_plan_caption_sha256") != expected
            or not caption_path.is_file()
            or _sha256_text(caption_path.read_text(encoding="utf-8")) != expected
        ):
            raise ValueError(f"候选缓存已变化 {path}")
    model_plan_meta = receipt.get("model_plan")
    if isinstance(model_plan_meta, dict):
        name = model_plan_meta.get("file")
        model_plan_path = path.parent / name if isinstance(name, str) else None
        if (
            not isinstance(name, str)
            or not name
            or "/" in name
            or "\\" in name
            or not model_plan_path.is_file()
            or assets._sha256_file(model_plan_path) != model_plan_meta.get("sha256")
        ):
            raise ValueError(f"候选缓存已变化 {path}")
    controls = job["request"].get("ace_controls") if job.get("backend") == "ace" else None
    if controls:
        if controls.get("score"):
            score_path = path.parent / "score.abc"
            expected = controls["score"]["sha256"]
            if (
                receipt.get("ace_score_sha256") != expected
                or not score_path.is_file()
                or _sha256_text(score_path.read_text(encoding="utf-8")) != expected
            ):
                raise ValueError(f"候选缓存已变化 {path}")
        if controls.get("reference_audio"):
            ref_path = path.parent / controls["reference_audio"]["file"]
            expected = controls["reference_audio"]["sha256"]
            if (
                receipt.get("reference_audio_sha256") != expected
                or not ref_path.is_file()
                or assets._sha256_file(ref_path) != expected
            ):
                raise ValueError(f"候选缓存已变化 {path}")
        if controls.get("score_output"):
            meta = receipt.get("score_output") or {}
            name = meta.get("file")
            if (
                not isinstance(name, str)
                or not name
                or "/" in name
                or "\\" in name
                or not (path.parent / name).is_file()
                or assets._sha256_file(path.parent / name) != meta.get("sha256")
            ):
                raise ValueError(f"候选缓存已变化 {path}")
    return dict(receipt, output=str(path))


def publish(job, generate):
    """Publish a complete candidate before starting the next request."""
    target = Path(job["output"])
    folder = target.parent
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp) / "candidate"
        stage.mkdir()
        out = stage / target.name
        generate(out)
        streams = probe(out)
        if (
            len(streams) != 1
            or streams[0]["codec_type"] != "audio"
            or not float(streams[0]["duration"]) > 0
        ):
            raise ValueError("无有效独立音频")
        receipt = {
            k: job[k]
            for k in ("backend", "inputs", "key", "install_fingerprint", "output")
        }
        receipt.update({k: job[k] for k in ("capability_id", "model_id") if k in job})
        receipt.update(
            status="UNREVIEWED", sha256=assets._sha256_file(out), audio=streams[0]
        )
        if job["backend"] == "ace":
            if job.get("plan_text") is not None:
                plan_path = stage / "ace-plan.txt"
                plan_sha = (
                    _sha256_text(plan_path.read_text(encoding="utf-8"))
                    if plan_path.is_file()
                    else None
                )
                if plan_sha != _sha256_text(job["plan_text"]):
                    raise ValueError("ACE 计划文件缺失或与请求不一致")
                receipt["ace_plan_sha256"] = plan_sha
            controls = job["request"].get("ace_controls") or {}
            if controls.get("plan_caption"):
                caption_path = stage / "plan-caption.txt"
                caption_sha = (
                    _sha256_text(caption_path.read_text(encoding="utf-8"))
                    if caption_path.is_file()
                    else None
                )
                if caption_sha != controls["plan_caption"]["sha256"]:
                    raise ValueError("ACE plan 描述文件缺失或与请求不一致")
                receipt["ace_plan_caption_sha256"] = caption_sha
            if controls.get("score"):
                score_path = stage / "score.abc"
                score_sha = (
                    _sha256_text(score_path.read_text(encoding="utf-8"))
                    if score_path.is_file()
                    else None
                )
                if score_sha != controls["score"]["sha256"]:
                    raise ValueError("ACE 输入乐谱文件缺失或与请求不一致")
                receipt["ace_score_sha256"] = score_sha
            if controls.get("reference_audio"):
                ref_meta = controls["reference_audio"]
                ref_path = stage / ref_meta["file"]
                if (
                    not ref_path.is_file()
                    or assets._sha256_file(ref_path) != ref_meta["sha256"]
                ):
                    raise ValueError("ACE 参考音频文件缺失或与请求不一致")
                receipt["reference_audio_sha256"] = ref_meta["sha256"]
            if controls.get("score_output"):
                fmt = controls["score_output"]["format"]
                name = f"score-output.{fmt}"
                score_out = stage / name
                if not score_out.is_file():
                    raise ValueError("请求了乐谱输出但 ACE 未写出乐谱文件：" + name)
                out_sha = assets._sha256_file(score_out)
                meta = {"file": name, "format": fmt, "sha256": out_sha}
                input_score = controls.get("score") or {}
                if input_score.get("sha256"):
                    same = out_sha == input_score["sha256"]
                    meta.update(
                        input_score_sha256=input_score["sha256"],
                        matches_input_score=same,
                        provenance=(
                            "identical_to_input_score" if same
                            else "differs_from_input_score"
                        ),
                        note=(
                            "ACE 写出的 score-output 与输入 score.abc 字节一致；"
                            "不能把它当模型独立生成的乐谱，来源与输入乐谱相同。"
                            if same else
                            "ACE 写出的 score-output 与输入 score.abc 不同；"
                            "仍未证明音频遵循该乐谱。"
                        ),
                    )
                else:
                    meta.update(
                        input_score_sha256=None,
                        matches_input_score=None,
                        provenance="output_only_no_input_score",
                        note=(
                            "未提供输入乐谱可供比对；文件由 ACE --score-output 写出，"
                            "只证明输出来源，不代表它是音频实录转录。"
                        ),
                    )
                receipt["score_output"] = meta
            assets.write_json_atomic(stage / "music-request.json", job["request"])
            model_plan_path = stage / "model-plan.json"
            if model_plan_path.is_file():
                receipt["model_plan"] = {
                    "file": "model-plan.json",
                    "sha256": assets._sha256_file(model_plan_path),
                }
        if job.get("receipt_extra"):
            receipt.update(job["receipt_extra"])
        assets.write_json_atomic(stage / "result.json", receipt)
        stage.rename(folder)


def worker(backend, root, jobs):
    if backend == "index":
        from indextts.infer_v2_5 import IndexTTS2

        model = root / "checkpoints"
        tts = IndexTTS2(
            cfg_path=str(model / "config.yaml"),
            model_dir=str(model),
            use_qwen_emo=any(j["request"]["use_emo_text"] for j in jobs),
        )

        def generate(out, req):
            tts.infer(output_path=str(out), **req)
    elif backend == "qwen":
        import torch
        import soundfile
        from transformers import set_seed
        from qwen_tts import Qwen3TTSModel
        adapter = audio_implementation("audio.voice_generation", backend="qwen",
                                       model_id=jobs[0]["model_id"])["adapter"]
        if any(job["model_id"] != adapter["model_id"] for job in jobs):
            raise ValueError("同一配音批次不得混用模型")
        dtype = (
            torch.bfloat16
            if torch.cuda.is_bf16_supported(including_emulation=False)
            else torch.float16
        )
        model = Qwen3TTSModel.from_pretrained(
            str(locations()[adapter["model_key"]]),
            device_map="cuda:0",
            dtype=dtype,
            attn_implementation="sdpa",
            local_files_only=True,
        )
        clone_prompts = {}

        def generate(out, req):
            method = adapter["voice_method"]
            params = dict(req)
            seed = params.pop("seed", None)
            if seed is not None:
                set_seed(int(seed))
            if method == "voice_clone":
                ref_audio = params.pop("ref_audio")
                ref_text = params.pop("ref_text", None)
                x_vector_only = bool(params.pop("x_vector_only_mode", False))
                prompt_key = (ref_audio, ref_text, x_vector_only)
                prompt = clone_prompts.get(prompt_key)
                if prompt is None:
                    prompt = model.create_voice_clone_prompt(
                        ref_audio=ref_audio, ref_text=ref_text,
                        x_vector_only_mode=x_vector_only,
                    )
                    clone_prompts[prompt_key] = prompt
                waves, rate = model.generate_voice_clone(voice_clone_prompt=prompt, **params)
            else:
                waves, rate = getattr(model, "generate_" + method)(**params)
            soundfile.write(str(out), waves[0], rate)
    elif backend == "moss":
        import importlib.util

        if os.name == "nt" and importlib.util.find_spec("triton") is None:
            os.environ["TORCH_COMPILE_DISABLE"] = "1"
        import torch
        from moss_soundeffect_v2 import MossSoundEffectPipeline

        pipe = MossSoundEffectPipeline.from_pretrained(
            jobs[0]["request"]["weights"], torch_dtype=torch.bfloat16, device="cuda"
        )

        def generate(out, req):
            data = (
                pipe(**{k: v for k, v in req.items() if k != "weights"})
                .detach()
                .float()
                .cpu()
            )
            if data.ndim == 3:
                data = data[0]
            if data.ndim == 1:
                data = data.unsqueeze(0)
            if data.ndim != 2 or not torch.isfinite(data).all() or not data.abs().max():
                raise ValueError("MOSS 返回无效或空波形")
            pcm = (data.clamp(-1, 1) * 32767).round().short().T.contiguous().numpy()
            with wave.open(str(out), "wb") as f:
                f.setparams((data.shape[0], 2, int(pipe.sample_rate), 0, "NONE", ""))
                f.writeframes(pcm.tobytes())
    else:
        raise ValueError("unsupported worker")
    for job in jobs:
        req = job["request"]
        print("candidate", job["key"], flush=True)
        if (
            (backend == "index" or (backend == "qwen" and adapter["voice_method"] == "voice_clone"))
            and assets._sha256_file(Path(req["ref_audio" if backend == "qwen" else "spk_audio_prompt"]))
            != job["inputs"]["voice_sha256"]
        ):
            raise ValueError("试音样本在执行前变更")
        publish(job, lambda out, request=req: generate(out, request))


def _json_objects(text):
    """Yield the JSON objects embedded in a mixed log, in order."""
    decoder = json.JSONDecoder()
    index = 0
    while True:
        start = text.find("{", index)
        if start < 0:
            return
        try:
            value, end = decoder.raw_decode(text, start)
        except ValueError:
            index = start + 1
            continue
        if isinstance(value, dict):
            yield value
        index = end


def _ace_plan_fields(metadata):
    """Pick known ACE plan fields from a model plan object (None if empty)."""
    if not isinstance(metadata, dict):
        return None
    fields = {key: metadata[key] for key in ace_adapter.PLAN_FIELDS if key in metadata}
    return fields or None


def _capture_ace_model_plan(stage, log, base):
    """Capture the model's internal plan from the finished ACE run (best effort).

    Output contracts differ across ACE CLI releases:
      0.4+  `run --json` returns one JSON result whose `plan` object is the plan
            the model rewrote (id, audio path, score path and seed alongside);
      older `Plan: {...}` log line;
      session `events.jsonl` `metadata` event under the song library's
            `versions/<id>/` folder as the last fallback.
    If none can be read, model-plan.json is not written and music review keeps
    model_plan.captured=false instead of faking one.
    """
    name = getattr(log, "name", None)
    if not name:
        return False
    try:
        text = Path(name).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    fields = None
    session_id = None
    session_raw = None
    source = None
    # 0.4+ official JSON result contract: {"id": ..., "plan": {...}, ...}
    for obj in _json_objects(text):
        candidate = _ace_plan_fields(obj.get("plan"))
        if candidate:
            fields = candidate
            if isinstance(obj.get("id"), str) and obj["id"].strip():
                session_id = obj["id"].strip()
            source = "ACE run --json result plan field (model internal plan)"
        for key in ("session", "session_dir", "session_id"):
            value = obj.get(key)
            if isinstance(value, str) and value.strip():
                session_raw = value.strip()
                if session_id is None:
                    session_id = session_raw
        if session_id is None:
            value = obj.get("id")
            if isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{8,64}", value.strip()):
                session_id = value.strip()
    # Older CLI printed the rewritten plan as a `Plan: {...}` line.
    if fields is None:
        for line in reversed(text.splitlines()):
            match = re.match(r"^\s*Plan:\s*(\{.*\})\s*$", line)
            if not match:
                continue
            try:
                parsed = json.loads(match.group(1))
            except ValueError:
                parsed = None
            candidate = _ace_plan_fields(parsed)
            if candidate:
                fields = candidate
                source = "ACE run log Plan line (model internal plan)"
                break
    if session_id is None:
        ids = re.findall(r'"id"\s*:\s*"([0-9a-f]{32})"', text)
        if ids:
            session_id = ids[-1]
    if fields is None:
        session_dirs = []
        if session_raw:
            session_dirs.append(Path(session_raw))
            for library in ace_adapter.audio_dirs(base):
                session_dirs.append(library / "versions" / Path(session_raw).name)
        if session_id and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session_id):
            for library in ace_adapter.audio_dirs(base):
                session_dirs.append(library / "versions" / session_id)
        seen = set()
        for session_dir in session_dirs:
            marker = str(session_dir)
            if marker in seen:
                continue
            seen.add(marker)
            events = session_dir / "events.jsonl"
            if not events.is_file():
                continue
            try:
                lines = events.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for line in lines:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict) and event.get("event") == "metadata":
                    candidate = _ace_plan_fields(event.get("metadata"))
                    if candidate:
                        fields = candidate
            if fields is not None:
                session_id = session_id or session_dir.name
                source = "ACE session events.jsonl metadata event"
                break
    if not fields:
        return False
    assets.write_json_atomic(
        Path(stage) / "model-plan.json",
        {
            "schema": "ace-model-plan/v1",
            "source": source,
            "session_id": session_id,
            "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fields": fields,
        },
    )
    return True


def launch(jobs, log, device=None):
    backend = jobs[0]["backend"]
    base = Path(jobs[0]["base"])
    proc_env = dict(os.environ, HF_HUB_OFFLINE="1")
    if device is not None:
        # Pin CUDA's logical device 0 to the physical GPU held by the lease.
        proc_env["CUDA_VISIBLE_DEVICES"] = str(device)

    def run(cmd, payload=None):
        subprocess.run(
            cmd,
            cwd=base,
            input=payload,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=3600 * len(jobs),
            env=proc_env,
        )

    if backend == "ace":
        (job,) = jobs
        req = job["request"]
        controls = req.get("ace_controls") or {}

        def generate(out):
            stage = Path(out).parent
            command = [
                str(ace_adapter.executable(base)),
                "run",
                "--json",
                "--duration",
                format(req["seconds"], "g"),
                *(["--lyrics-file", "-"] if "lyrics" in req else []),
                "--seed",
                str(req["seed"]),
            ]
            if job.get("plan_text") is not None:
                plan_path = stage / "ace-plan.txt"
                with plan_path.open("w", encoding="utf-8", newline="\n") as stream:
                    stream.write(job["plan_text"])
                command += ["--plan", str(plan_path)]
            if controls.get("plan_caption"):
                caption_path = stage / "plan-caption.txt"
                with caption_path.open("w", encoding="utf-8", newline="\n") as stream:
                    stream.write(job["plan_caption_text"])
                command += ["--plan-caption-file", str(caption_path)]
                if controls["plan_caption"].get("use_in_prompt"):
                    command += ["--plan-caption-prompt"]
            if controls.get("score"):
                score_path = stage / "score.abc"
                with score_path.open("w", encoding="utf-8", newline="\n") as stream:
                    stream.write(job["score_text"])
                command += ["--score", str(score_path)]
            if controls.get("reference_audio"):
                ref_meta = controls["reference_audio"]
                source = Path(job["reference"]["source"])
                if assets._sha256_file(source) != ref_meta["sha256"]:
                    raise ValueError("参考音频在执行前被修改")
                ref_path = stage / ref_meta["file"]
                shutil.copyfile(source, ref_path)
                command += ["--cover", str(ref_path)]
            if controls.get("score_output"):
                fmt = controls["score_output"]["format"]
                command += [
                    "--score-output", str(stage / f"score-output.{fmt}"),
                    "--score-format", fmt,
                ]
            flags = controls.get("flags") or {}
            if flags.get("abc"):
                command += ["--abc"]
            if flags.get("whole_song"):
                command += ["--whole-song"]
            command += ["-o", str(out), "--", req["prompt"]]
            run(
                command,
                req["lyrics"].encode("utf8") if "lyrics" in req else None,
            )
            _capture_ace_model_plan(stage, log, base)

        publish(job, generate)
    else:
        run(
            [
                str(base / ".venv/Scripts/python.exe"),
                "-X",
                "utf8",
                "-B",
                str(Path(__file__).resolve()),
                "_worker",
                backend,
            ],
            json.dumps(jobs).encode(),
        )


def _galgame_targets_renpy(root: Path, script_rel: str):
    """Collect voiced lines from Ren'Py ``game/*.rpy`` via the lightweight static projection.

    Returns [(node_id, node)] where node_id is ``label@line`` and node carries
    voice_file relative to the project root (Ren'Py voice paths are relative to game/).
    """
    import galgame_renpy as gr

    proj = gr.rpy_projection(root)
    script_text_len = len((root / script_rel).read_text(encoding="utf-8-sig", errors="replace"))
    targets = []
    for v in proj.get("voices") or []:
        vf = str(v.get("file") or "").replace("\\", "/")
        if not vf:
            continue
        rel = vf if vf.startswith("game/") else f"game/{vf}"
        node_id = f"{v.get('label')}@{v.get('line')}"
        targets.append((node_id, {"voice_file": rel, "speaker": v.get("speaker") or "",
                                  "speaker_var": v.get("speaker_var") or "",
                                  "text": v.get("text") or "", "label": v.get("label"),
                                  "line": v.get("line"), "language": None}))
    if script_text_len and not targets and script_rel != gr.SCRIPT_REL:
        # voices may live in any game/*.rpy; projection already scanned all of them
        pass
    return targets


def galgame_voice(root, args):
    """Galgame 台词配音官方批处理：复用 prepare 与 audio_batch 单会话队列，产物为 CANDIDATE 试听候选。

    不读取 drama-plan.json，不写第二套声音账本。台词来源为 Ren'Py 原生脚本（默认 ``game/script.rpy``）
    中带 ``voice "..."`` 的行，产物落该 voice 文件路径（相对 game/），Ren'Py 直接播放；
    也兼容旧式节点 JSON（``--script path.json`` 的 nodes[].voice_file，路径相对工程根）。
    """
    import re

    root = Path(root).resolve()
    script_rel = str(getattr(args, "script", None) or "game/script.rpy")
    script_path = local(root, script_rel)
    if script_path.suffix.lower() == ".json":
        script = read(script_path)
        raw_nodes = script.get("nodes") or {}
        if isinstance(raw_nodes, dict):
            nodes = {str(k): v for k, v in raw_nodes.items() if isinstance(v, dict)}
        else:
            nodes = {str(n.get("id")): n for n in raw_nodes if isinstance(n, dict) and n.get("id")}
        all_targets = [(nid, node) for nid, node in nodes.items()]
        default_voice = lambda nid, node: f"audio/voice/{nid}.wav"
    else:
        if not script_path.is_file():
            raise ValueError(f"找不到 Galgame 脚本：{script_rel}")
        all_targets = _galgame_targets_renpy(root, script_rel)
        default_voice = lambda nid, node: f"game/audio/voice/{nid.split('@')[0]}_{nid.split('@')[-1]}.wav"
    if args.node:
        targets = []
        for nid in args.node:
            key = str(nid)
            hits = [(k, v) for k, v in all_targets
                    if k == key or k == key.split("@")[0] or k.split("@")[0] == key
                    or (v.get("label") == key and "@" in k)]
            if not hits:
                raise ValueError(f"galgame 节点不存在：{nid}")
            targets.extend(hits)
        seen = set()
        targets = [(k, v) for k, v in targets if not (k in seen or seen.add(k))]
    else:
        targets = [(k, v) for k, v in all_targets if v.get("voice_file")]
        if not targets:
            raise ValueError("没有目标配音节点：在 game/*.rpy 里给台词加 voice \"audio/voice/xx.wav\"（或 --node 指定 label，默认落点 game/audio/voice/<label>_<line>.wav）")

    vmap_path = args.voice_map or ("task/galgame/voice-map.json" if local(root, "task/galgame/voice-map.json").is_file() else None)
    vmap = read(local(root, vmap_path)) if vmap_path else {}
    if not isinstance(vmap, dict):
        raise ValueError("voice-map 必须是 {角色 speaker: voice_sample asset_id} 对象")

    previews, jobs, missing = [], [], []
    for nid, node in targets:
        safe_nid = re.sub(r"[^A-Za-z0-9_.-]+", "_", nid) or "node"
        voice_file = (node.get("voice_file") or default_voice(nid, node)).replace("\\", "/")
        dest = local(root, voice_file)
        if dest.suffix.lower() != ".wav":
            raise ValueError(f"节点 {nid} 的 voice 必须是工程内 .wav 路径")
        speaker = str(node.get("speaker") or node.get("character") or "").strip()
        speaker_var = str(node.get("speaker_var") or "").strip()
        text = str(node.get("text") or "").strip()
        if not text:
            raise ValueError(f"配音节点 {nid} 的 text 为空")
        aid = vmap.get(speaker) or (vmap.get(speaker_var) if speaker_var else None)
        if not aid:
            missing.append({"node_id": nid, "speaker": speaker, "voice_file": voice_file,
                            "reason": "未在 voice-map 配置该角色的已登记并确认的 voice_sample asset_id；"
                                      "先用 audio register --kind voice_sample 登记试音选定样本"})
            continue
        _, sample_row = audio_file(root, aid, "voice_sample")
        character_id = sample_row["source"]["character_id"]
        voice_id = f"VOCAL-{character_id}"
        emotion = args.prompt if args.prompt is not None else node.get("emo_text")
        line = {"line_id": f"GV-{safe_nid}", "character_id": character_id, "voice_profile_id": voice_id,
                "text": text, "language": node.get("language") or "zh"}
        profile = {"voice_id": voice_id, "character_id": character_id,
                   "reference_audio_id": aid, "language": line["language"]}
        shim = argparse.Namespace(
            line=line["line_id"], backend=args.backend, capability="audio.voice_generation",
            require_feature=None, speaker=None, temperature=args.temperature, prompt=emotion,
            sample_text=None, character=None, language=None, seconds=0, seed=int(args.seed or 0),
        )
        job = prepare(root, shim, plan={"dialogue_lines": [line], "voice_profiles": [profile]})
        unmanaged = False
        marker_rel = "task/galgame/.voice-generated.json"
        if args.execute and dest.is_file():
            marker_file = local(root, marker_rel)
            prior = (read(marker_file) if marker_file.is_file() else {}).get(voice_file, {})
            if prior.get("sha256") != assets._sha256_file(dest):
                unmanaged = True
        item = {"node_id": nid, "speaker": speaker, "character_id": character_id, "voice_file": voice_file,
                "text": text, "backend": job["backend"], "model_id": job["model_id"],
                "cached": Path(job["output"]).is_file()}
        if unmanaged:
            previews.append((item, voice_file, None))
            continue
        previews.append((item, voice_file, job))
        jobs.append(job)

    if not args.execute:
        return {
            "status": "NEEDS_VOICE_SAMPLE" if (missing and not jobs) else "NOT_RUN",
            "execute": False,
            "count": len(previews),
            "items": [p[0] for p in previews],
            "missing_voice_samples": missing,
            "note": "预览未加载模型、未写产物；确认参数后加 --execute 用统一音频队列一次批量合成候选并写入 voice 路径，Ren'Py 可直接试听。",
        }

    if not jobs and not previews:
        return {"status": "NEEDS_VOICE_SAMPLE", "execute": True, "count": 0, "items": [],
                "missing_voice_samples": missing, "note": "没有可执行节点，未启动 TTS 引擎。"}

    batches = []
    if jobs:
        from audio_batch import execute as batch_execute
        batches = batch_execute(
            root, jobs,
            min_free_mb=(args.min_free_mb if args.min_free_mb is not None else 0),
            policy=getattr(args, "gpu_policy", None),
            wait_seconds=getattr(args, "gpu_wait_seconds", None),
        )
    marker_path = local(root, "task/galgame/.voice-generated.json")
    marker = read(marker_path) if marker_path.is_file() else {}
    generated = []
    for item, voice_file, job in previews:
        if job is None:
            generated.append(dict(item, status="SKIPPED_UNMANAGED_FILE",
                                  reason="voice 文件已存在非本工具生成的文件，未覆盖且未重新推理"))
            continue
        cached(job)
        dest = local(root, voice_file)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest_key = voice_file.replace("\\", "/")
        prior_sha = (marker.get(dest_key) or {}).get("sha256")
        if dest.is_file() and assets._sha256_file(dest) != prior_sha:
            generated.append(dict(item, status="SKIPPED_UNMANAGED_FILE",
                                  reason="voice 文件已存在非本工具生成的文件，未覆盖；请换路径或先人工移走"))
            continue
        tmp_out = dest.parent / f".tmp-{time.time_ns()}-{uuid.uuid4().hex[:6]}.wav"
        try:
            ff("-i", job["output"], "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", tmp_out)
            tmp_out.replace(dest)
        finally:
            if tmp_out.exists():
                tmp_out.unlink()
        sha = assets._sha256_file(dest)
        marker[dest_key] = {"sha256": sha}
        assets.write_json_atomic(marker_path, marker)
        assets.write_json_atomic(dest.with_suffix(".result.json"), {
            "schema": "galgame-voice/v1", "node_id": item["node_id"], "voice_file": voice_file,
            "sha256": sha, "candidate_key": job["key"], "status": "CANDIDATE",
            "note": "候选配音：Ren'Py 已可直接播放试听；未自动登记为已确认资产",
        })
        generated.append(dict(item, status="CANDIDATE", sha256=sha))
    return {
        "status": "COMPLETED" if not missing else "PARTIAL",
        "execute": True,
        "count": sum(1 for g in generated if g.get("status") == "CANDIDATE"),
        "items": generated,
        "missing_voice_samples": missing,
        "batches": [{"backend": b.get("backend"), "count": b.get("count"), "seconds": b.get("seconds")} for b in batches],
    }


def render(root, args):
    job = prepare(root, args)
    if not args.execute:
        result = dict(
            status="NOT_RUN",
            **{k: job[k] for k in ("backend", "inputs", "key", "output", "capability_id", "model_id") if k in job},
        )
        if job["backend"] == "qwen":
            adapter = audio_implementation(job["capability_id"], backend="qwen", model_id=job["model_id"])["adapter"]
            result["voice_request"] = {"mode": adapter["voice_method"], "asset_kind": adapter["asset_kinds"][0],
                                       **{k: v for k, v in job["request"].items() if k != "ref_audio"}}
        if job["backend"] == "ace":
            result["music_request"] = {key: job["request"][key]
                                       for key in ("prompt", "lyrics", "seconds", "seed")
                                       if key in job["request"]}
        if "ace_plan" in job["request"]:
            result["ace_plan"] = job["request"]["ace_plan"]
            result["plan_text"] = job["plan_text"]
        if "ace_controls" in job["request"]:
            result["ace_controls"] = job["request"]["ace_controls"]
        if "music_control" in job["request"]:
            result["music_control"] = job["request"]["music_control"]
        return result
    from audio_batch import execute

    batches = execute(
        root,
        [job],
        min_free_mb=getattr(args, "min_free_mb", 0) or 0,
        policy=getattr(args, "gpu_policy", None),
        wait_seconds=getattr(args, "gpu_wait_seconds", None),
    )
    result = cached(job)
    if batches:
        result["resource"] = batches[0].get("resource")
        result["service"] = batches[0].get("service")
    return result


def _retake_command(exe, song, at, seed, out):
    return [
        str(exe),
        "retake",
        "--json",
        "--at",
        format(at, "g"),
        *(["--seed", str(int(seed))] if seed is not None else []),
        "-o",
        str(out),
        song,
    ]


def retake(root, args):
    """Prefix-keep retake of an ACE library song (never an arbitrary mid-interval edit)."""
    import time
    import uuid

    base = locations().get("ace")
    if base is None:
        raise ValueError("未配置 ACE 安装目录，请先运行 audio doctor")
    info = doctor()["backends"]
    if info["ace"]["missing"]:
        raise ValueError("模型文件未就绪，请先运行 audio doctor")
    song = str(getattr(args, "song", "") or "").strip()
    if not song or song.startswith("-") or "\x00" in song or "\n" in song:
        raise ValueError("需要 ACE 曲库歌曲 ID、唯一前缀或标题")
    at = float(args.at)
    if not math.isfinite(at) or not 0 < at < 600:
        raise ValueError("--at 需要 0–600 秒之间的保留时长")
    seed = getattr(args, "seed", None)
    if seed is not None and int(seed) < 0:
        raise ValueError("--seed 不能为负")
    capabilities = ace_adapter.discover(base)
    support = capabilities["controls"].get("retake", {})
    if not support.get("supported"):
        raise ValueError(
            "已安装的 ACE 不支持 retake（不静默降级）：" + str(support.get("evidence"))
        )
    parent = None
    parent_key = getattr(args, "parent_candidate", None)
    if parent_key:
        parent_key = identity(parent_key)
        parent_dir = local(root, "audio/candidates/" + parent_key)
        receipt_path = parent_dir / "result.json"
        if not receipt_path.is_file():
            raise ValueError("父候选不存在：" + parent_key)
        parent_receipt = read(receipt_path)
        parent_audio = parent_dir / "original.flac"
        parent_sha = parent_receipt.get("sha256")
        if parent_audio.is_file() and assets._sha256_file(parent_audio) != parent_sha:
            raise ValueError("父候选文件与回执不一致：" + parent_key)
        parent = {"key": parent_key, "sha256": parent_sha}
    request = {
        "mode": "retake",
        "song": song,
        "at_seconds": at,
        "seed": int(seed) if seed is not None else None,
    }
    version = digest(
        [(str(f), f.stat().st_size, f.stat().st_mtime_ns)
         for f in ace_adapter.install_files(base)]
    )
    key = digest(["ace-retake", version, request, parent])
    folder = local(root, "audio/candidates/" + key)
    output = str(folder / "original.flac")
    exe = ace_adapter.executable(base)
    semantics = {
        "keeps": "ACE 曲库歌曲 --at 秒之前的前缀",
        "regenerates": "--at 之后的部分（可用新 seed）",
        "not_supported": "任意局部区间替换或中段编辑；安装源码 Timeline.fork 只保留前缀 latent，"
                         "切点之后仅留最多 256 帧原 PCM 作声学重叠，再重生成后续"
                         "（0.4.x 起 CLI 另有 replace 子命令可处理指定区间，当前适配层未封装）",
        "resolution": "安装版把 --at 向下取整到内部 token 边界（0.3.x 源码按 25 帧/秒偶数帧，0.4.x 文档为 80 ms 音乐 token）；实际切点以本次输出/回执为准",
        "verification": "UNVERIFIED",
    }
    if not getattr(args, "execute", False):
        return {
            "status": "NOT_RUN",
            "mode": "retake",
            "backend": "ace",
            "key": key,
            "output": output,
            "request": request,
            "parent": parent,
            "retake": semantics,
            "command": _retake_command(exe, song, at, seed, output),
        }
    min_free_mb = int(getattr(args, "min_free_mb", 0) or 0)
    if min_free_mb < 0:
        raise ValueError("显存下限不能为负")
    import task_control
    from audio_batch import ace_session, exclusive_audio
    import tela_window_plan as host

    if task_control.active_tasks(root):
        raise ValueError("工程有运行中或待核实的视频任务，请先检查 task status")
    gpu = host.probe()["gpu"]
    log = local(root, f"logs/audio-ace-retake-{time.time_ns()}-{uuid.uuid4().hex[:8]}.log")
    log.parent.mkdir(parents=True, exist_ok=True)
    job = dict(
        backend="ace",
        base=str(base),
        request=request,
        key=key,
        inputs={},
        install_fingerprint=version,
        output=output,
        receipt_extra={"retake": {**semantics, "request": request, "parent": parent}},
    )
    start = time.monotonic()

    def generate(out):
        retake_env = dict(os.environ, HF_HUB_OFFLINE="1")
        if lease.get("device") is not None:
            retake_env["CUDA_VISIBLE_DEVICES"] = str(lease["device"])
        subprocess.run(
            _retake_command(exe, song, at, seed, out),
            cwd=base,
            stdout=log_stream,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=3600,
            env=retake_env,
        )

    try:
        with log.open("xb") as log_stream, exclusive_audio(), ace_session(job):
            with resource_runtime.acquire(
                "ace",
                job=key,
                min_free_mb=min_free_mb,
                policy=getattr(args, "gpu_policy", None),
                wait_seconds=getattr(args, "gpu_wait_seconds", None),
                gpu=gpu,
            ) as lease:
                publish(job, generate)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        raise ValueError(
            f"ace retake 执行失败，已完成的候选保留。查看 {log} ({type(exc).__name__})"
        ) from exc
    result = cached(job)
    elapsed = round(time.monotonic() - start, 3)
    result["elapsed_seconds"] = elapsed
    evidence = {"resource": dict(lease)}
    service = job.get("service")
    if service is not None:
        service = dict(service)
        resource_runtime.bind_service_gpu(service, lease)
        service["wait_seconds"] = lease.get("waited_seconds")
        service["inference_seconds"] = elapsed
        evidence["service"] = service
    resource_runtime.merge_receipt(Path(job["output"]).parent, evidence)
    result.update(evidence)
    return result


def _song_score_command(exe, song, fmt, out):
    return [str(exe), "score", "--json", "--format", fmt, "-o", str(out), song]


def song_score(root, args):
    """Export/transcribe an ACE library song's score (a library-side transcription,
    not a transcription of the candidate audio and not the model-written score)."""
    import time
    import uuid

    base = locations().get("ace")
    if base is None:
        raise ValueError("未配置 ACE 安装目录，请先运行 audio doctor")
    if doctor()["backends"]["ace"]["missing"]:
        raise ValueError("模型文件未就绪，请先运行 audio doctor")
    song = str(getattr(args, "song", "") or "").strip()
    if not song or song.startswith("-") or "\x00" in song or "\n" in song:
        raise ValueError("需要 ACE 曲库歌曲 ID、唯一前缀或标题")
    fmt = args.format
    capabilities = ace_adapter.discover(base)
    support = capabilities["controls"].get("song_score", {})
    if not support.get("supported"):
        raise ValueError(
            "已安装的 ACE 不支持 score 命令（不静默降级）：" + str(support.get("evidence"))
        )
    key = digest(["ace-song-score", fmt, song])
    folder = local(root, "audio/scores/" + key)
    output = str(folder / f"score.{fmt}")
    exe = ace_adapter.executable(base)
    command = _song_score_command(exe, song, fmt, output)
    if not getattr(args, "execute", False):
        return {
            "status": "NOT_RUN",
            "mode": "score",
            "backend": "ace",
            "key": key,
            "output": output,
            "song": song,
            "format": fmt,
            "source": "ace_library",
            "verification": "UNVERIFIED",
            "note": "score 命令导出的谱来自 ACE 曲库歌曲（安装源码可能走 SheetSage2），"
                    "既不是候选音频的转录，也不是模型生成的 Score Output",
            "command": command,
        }
    receipt_path = folder / "result.json"
    if receipt_path.is_file():
        receipt = read(receipt_path)
        if assets._sha256_file(folder / receipt["file"]) != receipt["sha256"]:
            raise ValueError("既有乐谱文件已变化")
        return receipt
    import task_control
    from audio_batch import ace_session, exclusive_audio
    import tela_window_plan as host

    if task_control.active_tasks(root):
        raise ValueError("工程有运行中或待核实的视频任务，请先检查 task status")
    gpu = host.probe()["gpu"]
    log = local(root, f"logs/audio-ace-score-{time.time_ns()}-{uuid.uuid4().hex[:8]}.log")
    log.parent.mkdir(parents=True, exist_ok=True)
    job = dict(backend="ace", base=str(base), request={"song": song, "format": fmt},
               key=key, inputs={}, install_fingerprint=digest(["ace-song-score", fmt, song]),
               output=output)
    folder.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp) / "score"
        stage.mkdir()
        staged = stage / f"score.{fmt}"
        try:
            with log.open("xb") as stream, exclusive_audio(), ace_session(job):
                with resource_runtime.acquire(
                    "ace",
                    job=key,
                    min_free_mb=int(getattr(args, "min_free_mb", 0) or 0),
                    policy=getattr(args, "gpu_policy", None),
                    wait_seconds=getattr(args, "gpu_wait_seconds", None),
                    gpu=gpu,
                ) as lease:
                    subprocess.run(
                        _song_score_command(exe, song, fmt, staged),
                        cwd=base, stdout=stream, stderr=subprocess.STDOUT,
                        check=True, timeout=900,
                        env=dict(os.environ, HF_HUB_OFFLINE="1"),
                    )
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            raise ValueError(
                f"ace score 执行失败。查看 {log} ({type(exc).__name__})"
            ) from exc
        if not staged.is_file() or staged.stat().st_size == 0:
            raise ValueError("ACE 未写出乐谱文件：" + staged.name)
        elapsed = round(time.monotonic() - start, 3)
        service = job.get("service")
        if service is not None:
            service = dict(service)
            if service.get("gpu_device") is None:
                service["gpu_device"] = lease.get("device")
            service["wait_seconds"] = lease.get("waited_seconds")
            service["inference_seconds"] = elapsed
        receipt = {
            "schema": "ace-score/v1",
            "mode": "score",
            "backend": "ace",
            "song": song,
            "format": fmt,
            "file": staged.name,
            "sha256": assets._sha256_file(staged),
            "bytes": staged.stat().st_size,
            "source": "ace_library",
            "verification": "UNVERIFIED",
            "ace_version": capabilities.get("version"),
            "resource": dict(lease),
            "service": service,
        }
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
                "stream=codec_type,duration,nb_frames,r_frame_rate,avg_frame_rate,width,height,sample_rate,channels,duration_ts,time_base",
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
        resolved_strategy = audio_decision.resolve(read(root / PLAN)).get("strategy")
        if resolved_strategy in ("dialogue_drive", "mixed"):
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
            "-r", str(fps),  # concat may omit the final frame duration on FFmpeg 7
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


def music_source(root, args):
    """Prepare an approved source without changing a video plan or starting generation."""
    root = Path(root).resolve()
    source, row = audio_file(root, args.id, "music")
    result = dict(
        asset_id=args.id, source=str(source), sha256=row["sha256"], target=args.target
    )
    if args.target == "dance":
        dest = local(root, "audio/music-analysis/" + row["sha256"] + ".json")
        dest.parent.mkdir(parents=True, exist_ok=True)
        import music_review

        facts = music_review.run_bpm_analyzer(source)
        if (facts.get("source_sha256", row["sha256"]) != row["sha256"]
                or assets._sha256_file(source) != row["sha256"]):
            raise ValueError("音乐分析与已登记母带不一致，请重新核对")
        assets.write_json_atomic(dest, dict(facts, source_sha256=row["sha256"]))
        # The splitter consumes these exact paths. Engine and SRT must still be supplied
        # from the actual platform lock and aligned vocal performance.
        splitter = ["tools/audio-lyric-splitter/scripts/cut_by_lyrics.py",
                    "--audio", str(source), "--analysis", str(dest),
                    "--outdir", str(root / "task/audio_cuts"), "--engine", "<locked-engine>"]
        result.update(
            analysis=str(dest),
            bpm_candidate=facts["bpm"],
            onset_candidates=len(facts.get("onset_candidates", [])),
            first_beat_candidate_s=facts.get("first_downbeat_sec"),
            next="先听整曲，对照分析文件的起音候选，核对首拍、半倍速、重音、乐句与实唱。按锁定引擎和已校准 SRT 预览；无唱词按乐句设计，不伪造歌词。",
            lyric_cut_plan=[*splitter, "--srt", "<aligned.srt>", "--plan"],
            instrumental_cut_plan=[*splitter, "--instrumental", "--plan"],
        )
    elif args.target == "game":
        dest = local(root, "audio/music/" + row["sha256"] + ".wav")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            wav = Path(tmp) / "bgm.wav"
            decode_audio(source, wav)
            if dest.exists():
                if assets._sha256_file(dest) != assets._sha256_file(wav):
                    raise ValueError("既有 BGM 已变化，拒绝覆盖")
            else:
                wav.rename(dest)
        result["bgm_file"] = dest.relative_to(root).as_posix()
    elif args.target == "drama":
        result["non_diegetic_score"] = {
            "audio_asset_id": args.id,
            "duck_under_dialogue": True,
        }
    return result


def main(argv):
    parser = argparse.ArgumentParser(prog="h3av audio")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser(
        "doctor",
        help="只读就绪报告：配置/文件/环境/CLI/服务/模型/推理/GPU 多维度，不启动模型",
    ).add_argument("--deep", action="store_true", help="额外读取 ACE CLI 帮助（仍不启动服务）")
    sub.add_parser(
        "ace-capabilities", help="探测已安装 ACE CLI 的原生控制接口（不启动模型）"
    )
    gpu_choices = list(resource_runtime.POLICIES)

    def add_gpu_args(target):
        target.add_argument("--min-free-mb", type=int, default=0,
                            help="GPU 租约前可用显存下限（MiB）")
        target.add_argument("--gpu-policy", choices=gpu_choices, default=None,
                            help="GPU 资源冲突策略，缺省读 H3AV_RESOURCE_POLICY 或 auto")
        target.add_argument("--gpu-wait-seconds", type=float, default=None,
                            help="等待资源释放的最长秒数，缺省读 H3AV_GPU_WAIT_S 或 0")
    ops = {}
    for name in (
        "direct",
        "bind",
        "timing",
        "extract",
        "register",
        "render",
        "retake",
        "score",
        "music-source",
        "produce",
        "music-analyze",
        "music-review",
        "music-feedback",
        "music-decision",
        "music-compare",
        "plan",
        "compose",
        "mux",
        "repair",
        "transcribe",
        "separate",
        "convert-voice",
        "sheet",
        "galgame-voice",
    ):
        ops[name] = sub.add_parser(
            name,
            help={
                "direct": "草案阶段比较声音路线与角色试音需求",
                "bind": "绑定已确认角色样本或台词",
                "timing": "实测对白并反馈导演时间轴差值",
                "extract": "截取待审试音",
                "register": "登记已审音频",
                "render": "预览后端请求，显式 --execute 才执行",
                "retake": "ACE 曲库歌曲保留前缀、重生成后段（默认只预览）",
                "score": "导出 ACE 曲库歌曲的乐谱（abc/midi/musicxml，默认只预览）",
                "music-source": "已确认音乐交给舞蹈分析、短剧或游戏",
                "produce": "整集声音分批制作，默认只列待办，--execute 串行执行并续作",
                "music-analyze": "复用现有音乐分析，绑定候选音频 SHA256 记录技术事实",
                "music-review": "候选评审快照：四层对账、试听反馈、候选决策与意图复核提示",
                "music-feedback": "记录带时间区间的试听反馈（绑定音频 SHA256）",
                "music-decision": "记录候选采用/保留/返修/放弃决策（不新增门禁）",
                "music-compare": "多候选事实比较（不给艺术评分）",
                "plan": "核对场景与音频资产",
                "compose": "合成母轨与对白切片",
                "mux": "生成替换音轨的候选视频",
                "repair": "语音修复：降噪/人声提取/高频修复（默认只预览，--execute 执行）",
                "transcribe": "语音转写与说话人分段，产出 transcript.json 与 SRT（默认只预览）",
                "separate": "音轨分离：影视三轨（bandit）或歌曲六轨（roformer）（默认只预览）",
                "convert-voice": "换声与歌声转换：Seed-VC 把源音频转成参考声线（默认只预览）",
                "sheet": "任意音频扒谱为 ABC 乐谱（SheetSage2，默认只预览）",
                "galgame-voice": "Galgame 台词配音批处理：按 Ren'Py 脚本 voice 语句合成候选语音并落对应 .wav（默认只预览）",
            }[name],
        )
        ops[name].add_argument("--project", type=Path, required=True)
    choice = ops["bind"].add_mutually_exclusive_group(required=True)
    choice.add_argument("--voice")
    choice.add_argument("--line")
    ops["bind"].add_argument("--id", required=True)
    ops["bind"].add_argument("--replace")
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
    ops["music-source"].add_argument("--id", required=True)
    ops["music-source"].add_argument(
        "--target", choices=["dance", "game", "drama"], required=True
    )
    batch = ops["produce"]
    batch.add_argument(
        "--backend",
        choices=["index", "qwen", "moss", "ace"],
        action="append",
        help="只处理指定后端，可重复",
    )
    batch.add_argument("--voice-backend", help="仅指定未锁定实现的独立配音，--backend 仍只筛选队列")
    batch.add_argument("--execute", action="store_true")
    add_gpu_args(batch)
    run = ops["render"]
    run.add_argument("--backend", help="可选，锁定本地实现，不隐式切换")
    run.add_argument("--capability", help="目录能力 ID，如 audio.voice_generation")
    run.add_argument("--require-feature", action="append", help="所需特性，可重复，不支持时停止")
    words = run.add_mutually_exclusive_group()
    words.add_argument("--lyrics", help="ACE 歌词正文，省略歌词制作纯音乐")
    words.add_argument("--lyrics-file", type=Path, help="带段落标签的 UTF-8 歌词")
    run.add_argument("--prompt")
    run.add_argument("--line")
    run.add_argument("--sample-text", help="新建试音候选的文本，不绑定正式台词")
    run.add_argument("--character", help="试音角色 ID")
    run.add_argument("--language", help="试音语言，如 zh")
    run.add_argument("--speaker", help="本地预设声线名称")
    run.add_argument("--seconds", type=float, default=0)
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--temperature", type=float, default=None,
                     help="Qwen 配音采样温度 0.1–1.5，省略沿用模型默认")
    run.add_argument(
        "--control-file",
        type=Path,
        help="音乐控制意图 JSON（含 music_control：tempo/tonality/meter/language/"
             "score/write_score/score_output/reference_audio/whole_song）",
    )
    run.add_argument("--execute", action="store_true")
    add_gpu_args(run)
    again = ops["retake"]
    again.add_argument("--song", required=True, help="ACE 曲库歌曲 ID、唯一前缀或标题")
    again.add_argument("--at", type=float, required=True, help="保留前缀的秒数")
    again.add_argument("--seed", type=int, default=None)
    again.add_argument("--parent-candidate", help="来源候选 key（记录新旧候选关系）")
    add_gpu_args(again)
    again.add_argument("--execute", action="store_true")
    sheet = ops["score"]
    sheet.add_argument("--song", required=True, help="ACE 曲库歌曲 ID、唯一前缀或标题")
    sheet.add_argument("--format", choices=list(ace_adapter.SCORE_FORMATS), default="abc")
    add_gpu_args(sheet)
    sheet.add_argument("--execute", action="store_true")
    ops["music-analyze"].add_argument("--candidate", required=True, help="候选 key")
    ops["music-review"].add_argument("--candidate", required=True, help="候选 key")
    ops["music-review"].add_argument("--ack-intent", action="store_true",
                                     help="复核后将当前导演意图记录为新的基线")
    feedback = ops["music-feedback"]
    feedback.add_argument("--candidate", required=True, help="候选 key")
    feedback.add_argument("--start", type=float, required=True, help="反馈区间开始秒")
    feedback.add_argument("--end", type=float, default=None, help="反馈区间结束秒（省略表示至结尾）")
    feedback.add_argument("--note", required=True, help="具体观察：哪一段、什么现象")
    feedback.add_argument("--reviewer", default=None, help="反馈来源（用户/评审）")
    feedback.add_argument("--capability", choices=["audio_capable", "text_only", "metadata_only", "unknown"],
                          default="unknown",
                          help="是否具备实际听觉能力；非 audio_capable 记为 UNVERIFIED")
    decision = ops["music-decision"]
    decision.add_argument("--candidate", required=True, help="候选 key")
    decision.add_argument("--decision", choices=["adopt", "keep", "retake", "reject"], required=True)
    decision.add_argument("--reason", required=True, help="决策原因")
    decision.add_argument("--reviewer", default=None)
    decision.add_argument("--at", type=float, default=None,
                          help="仅 retake：保留前缀秒数（之后全部重生成，不是任意区间编辑）")
    compare = ops["music-compare"]
    compare.add_argument("--candidates", nargs="+", required=True, help="至少两个候选 key")
    ops["extract"].add_argument("--file", type=Path, required=True)
    ops["extract"].add_argument("--start", type=float, default=0)
    ops["extract"].add_argument("--end", type=float, required=True)
    repair = ops["repair"]
    repair.add_argument("--input", required=True, help="工程内音频相对路径")
    repair.add_argument("--op", choices=["denoise", "isolate", "restore"], required=True)
    repair.add_argument("--execute", action="store_true")
    add_gpu_args(repair)
    repair.set_defaults(min_free_mb=None)
    transcribe = ops["transcribe"]
    transcribe.add_argument("--input", required=True, help="工程内音频相对路径")
    transcribe.add_argument("--max-tokens", type=int, default=0, help="长录音可提高生成上限")
    transcribe.add_argument("--execute", action="store_true")
    add_gpu_args(transcribe)
    transcribe.set_defaults(min_free_mb=None)
    separate = ops["separate"]
    separate.add_argument("--input", required=True, help="工程内音频相对路径")
    separate.add_argument(
        "--stems", choices=["film", "song"], required=True,
        help="film=对白/音乐/音效三轨（Bandit）；song=人声/鼓/贝斯/吉他/钢琴/其他六轨（RoFormer）",
    )
    separate.add_argument("--execute", action="store_true")
    add_gpu_args(separate)
    separate.set_defaults(min_free_mb=None)
    voice = ops["convert-voice"]
    voice.add_argument("--input", required=True, help="工程内源音频相对路径")
    voice.add_argument("--reference", required=True, help="工程内目标声线参考（建议 5–15 秒干声）")
    voice.add_argument(
        "--route", choices=list(audio_workshop.ROUTES), default="v2_vc",
        help="v2_vc/v1_* 为说话换声，v1_svc 为歌声换声（保留旋律与歌词）",
    )
    voice.add_argument("--steps", type=int, default=30)
    voice.add_argument("--seed", type=int, default=None)
    voice.add_argument("--semitone-shift", type=int, default=0, help="仅 v1_svc 生效")
    voice.add_argument("--execute", action="store_true")
    add_gpu_args(voice)
    voice.set_defaults(min_free_mb=None)
    sheet = ops["sheet"]
    sheet.add_argument("--input", required=True, help="工程内音频相对路径（5–240 秒）")
    sheet.add_argument("--execute", action="store_true")
    add_gpu_args(sheet)
    sheet.set_defaults(min_free_mb=None)
    gv = ops["galgame-voice"]
    gv.add_argument("--script", default="game/script.rpy", help="工程内 Galgame 脚本相对路径（默认 game/script.rpy；voice 路径相对 game/）")
    gv.add_argument("--node", action="append", default=[], help="只处理指定台词：Ren'Py 侧为 label@line 或 label（该 label 下全部 voice 行）；兼容节点 JSON 的 node id")
    gv.add_argument("--voice-map", help='角色 speaker 到已登记 voice_sample asset_id 的 JSON 映射文件（相对工程路径）；缺省读 task/galgame/voice-map.json（若存在）')
    gv.add_argument("--backend", choices=["index", "qwen"], help="锁定本地 TTS 实现；省略按能力目录优先级解析")
    gv.add_argument("--prompt", help="可选表演提示（IndexTTS emo_text 情绪提示；Qwen 纯声线克隆不支持情绪参数）")
    gv.add_argument("--temperature", type=float, default=None, help="仅 Qwen 生效的采样温度")
    gv.add_argument("--seed", type=int, default=0)
    gv.add_argument("--execute", action="store_true")
    add_gpu_args(gv)
    gv.set_defaults(min_free_mb=None)
    source = ops["mux"].add_mutually_exclusive_group(required=True)
    source.add_argument("--video", type=Path)
    source.add_argument("--segments", action="store_true")
    ops["mux"].add_argument("--replace-audio", action="store_true", required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "doctor":
            result = doctor(deep=bool(getattr(args, "deep", False)))
        elif args.action == "ace-capabilities":
            result = ace_capabilities()
        else:
            root = args.project.resolve(strict=True)
            if args.action == "direct":
                result = direct(root, read(local(root, PLAN)))
            elif args.action == "bind":
                result = bind(root, args)
            elif args.action == "timing":
                result = timing(root, read(local(root, PLAN)))
            elif args.action == "extract":
                result = extract(root, args)
            elif args.action == "register":
                result = register(root, args)
            elif args.action == "music-source":
                result = music_source(root, args)
            elif args.action == "produce":
                import audio_batch

                result = audio_batch.produce(root, args)
                if result["status"] == "BLOCKED":
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                    return 1
            elif args.action == "render":
                result = render(root, args)
            elif args.action == "galgame-voice":
                result = galgame_voice(root, args)
            elif args.action == "retake":
                result = retake(root, args)
            elif args.action == "score":
                result = song_score(root, args)
            elif args.action in ("repair", "transcribe", "separate", "convert-voice", "sheet"):
                if args.action == "repair":
                    tool = args.op
                elif args.action == "separate":
                    tool = "bandit" if args.stems == "film" else "roformer"
                elif args.action == "convert-voice":
                    tool = "seed_vc"
                else:
                    tool = args.action
                args.tool = tool
                result = audio_workshop.run(root, args)
            elif args.action in (
                "music-analyze", "music-review", "music-feedback",
                "music-decision", "music-compare",
            ):
                import music_review

                if args.action == "music-analyze":
                    result = music_review.analyze_candidate(root, args.candidate)
                elif args.action == "music-review":
                    result = music_review.review_candidate(
                        root, args.candidate, persist=True, ack_intent=bool(args.ack_intent)
                    )
                elif args.action == "music-feedback":
                    result = music_review.add_feedback(
                        root, args.candidate, args.start, args.end, args.note,
                        reviewer=args.reviewer, capability=args.capability,
                    )
                elif args.action == "music-decision":
                    result = music_review.record_decision(
                        root, args.candidate, args.decision, args.reason,
                        reviewer=args.reviewer, at_seconds=getattr(args, "at", None),
                    )
                else:
                    result = music_review.compare_candidates(root, args.candidates)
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
        worker(sys.argv[2], Path.cwd(), json.load(sys.stdin))
    else:
        raise SystemExit(main(sys.argv[1:]))
