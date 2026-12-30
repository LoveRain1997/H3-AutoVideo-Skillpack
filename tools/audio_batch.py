"""Build an in-memory episode queue from the director plan and candidate receipts."""

import argparse
from contextlib import nullcontext
import json
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import time
import uuid

import audio_decision
import audio_production as audio
import resource_runtime
from resource_runtime import ace_session
import task_control
import tela_window_plan as host


@contextmanager
def exclusive_audio():
    # Kernel locks are released on process exit, including crashes.
    home = Path(os.environ.get("H3AV_HOME") or Path.home() / ".h3-autovideo")
    home.mkdir(parents=True, exist_ok=True)
    with (home / "audio.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("另一个声音任务正在执行，请等待释放资源") from exc
        yield


def _attach_evidence(batch, entry):
    """Copy resource/service evidence onto each candidate receipt in this batch."""
    for job in batch:
        folder = Path(job["output"]).parent
        resource_runtime.merge_receipt(folder, {
            "resource": entry.get("resource"),
            "service": entry.get("service"),
        })


def execute(root, jobs, min_free_mb=0, plan_hash=None, policy=None, wait_seconds=None):
    if not jobs:
        return []
    batches = []
    with exclusive_audio():
        groups_by_model = {}
        for job in jobs:
            if not audio.cached(job):
                groups_by_model.setdefault((job["backend"], job.get("model_id")), []).append(job)
        for (backend, _model), group in groups_by_model.items():
            if not group:
                continue
            groups = [[j] for j in group] if backend == "ace" else [group]
            done = []
            # One service session per backend group: consecutive jobs reuse the service
            # instead of stopping and re-warming between candidates.
            session = ace_session(group[0]) if backend == "ace" else nullcontext()
            session_device = None
            with session:
                for batch in groups:
                    if task_control.active_tasks(root):
                        raise ValueError(
                            "工程有运行中或待核实的视频任务，请先检查 task status"
                        )
                    if (
                        plan_hash
                        and audio.assets._sha256_file(audio.local(root, audio.PLAN))
                        != plan_hash
                    ):
                        raise ValueError("导演计划已变化，请重新预览")
                    gpu = host.probe()["gpu"]
                    log = audio.local(
                        root,
                        f"logs/audio-{backend}-{time.time_ns()}-{uuid.uuid4().hex[:8]}.log",
                    )
                    log.parent.mkdir(parents=True, exist_ok=True)
                    with resource_runtime.acquire(
                        backend,
                        job=batch[0].get("key", ""),
                        min_free_mb=min_free_mb,
                        policy=policy,
                        wait_seconds=wait_seconds,
                        gpu=gpu,
                        device=session_device if backend == "ace" else None,
                    ) as lease:
                        start = time.monotonic()
                        try:
                            with log.open("xb") as stream:
                                audio.launch(batch, stream, device=lease.get("device"))
                            if not all(audio.cached(j) for j in batch):
                                raise ValueError("候选缺失")
                        except (
                            OSError,
                            subprocess.SubprocessError,
                            ValueError,
                            KeyError,
                        ) as exc:
                            raise ValueError(
                                f"{backend} 执行失败，已完成候选保留。查看 {log} ({type(exc).__name__})"
                            ) from exc
                        elapsed = round(time.monotonic() - start, 3)
                        if backend == "ace" and session_device is None and lease.get("device") is not None:
                            session_device = str(lease.get("device"))
                        done.append(
                            dict(
                                backend=backend,
                                count=len(batch),
                                log=str(log),
                                seconds=elapsed,
                                inference_seconds=elapsed,
                                gpu_before=gpu,
                                gpu_after=host.probe()["gpu"],
                                resource=lease,
                            )
                        )
                service = group[0].get("service")
            if service is None:
                service = resource_runtime.external_service_evidence(backend)
            for entry, batch in zip(done, groups):
                entry["service"] = dict(service)
                resource_runtime.bind_service_gpu(entry["service"], entry["resource"])
                entry["service"]["wait_seconds"] = entry["resource"].get("waited_seconds")
                entry["service"]["inference_seconds"] = entry.get("inference_seconds")
                if service.get("service_started_by_skill") and entry is done[0]:
                    entry["service"]["warmup_inference_seconds"] = entry.get("inference_seconds")
                _attach_evidence(batch, entry)
            batches.extend(done)
    return batches


def requests(plan, *, voice_backend=None):
    decision = audio_decision.resolve(plan)
    if decision["state"] != "READY":
        # Sound/music layers are independent of dialogue casting.  A plan with
        # no spoken lines may still preview external SFX/music before the
        # audio director fills in the (empty) dialogue plan.
        if not (decision["state"] == "NEEDS_AUDIO_DESIGN" and not plan.get("dialogue_lines")):
            raise ValueError(decision["next_step"])
    strategy = decision["strategy"]
    new_production_plan = (
        "audio_production_plan" in plan and plan.get("audio_production_plan") is not None
    )
    # Resolve a provider once per distinct request within this preview.
    resolved = {}

    def provider(cid, locked=None):
        if (cid, locked) not in resolved:
            features = ["voice_clone"] if cid == "audio.voice_generation" else []
            resolved[cid, locked] = audio.audio_implementation(cid, backend=locked, features=features)["provider"]
        return resolved[cid, locked]

    for line in plan.get("dialogue_lines", []):
        route = (decision.get("line_routes") or {}).get(line["line_id"], {})
        if route.get("production_route") not in audio_decision.VOICE_ROUTES:
            continue
        yield dict(
            kind="dialogue",
            capability_id="audio.voice_generation",
            backend=provider("audio.voice_generation", "index" if route["production_route"] == "index_tts"
                             else voice_backend),
            line=line["line_id"],
            asset=line.get("audio_asset_id"),
        )
    previous = {}
    for scene in plan.get("scenes", []):
        following = {}
        direction = scene.get("audio_direction") or {}
        timeline = scene.get("scene_timeline") or {}
        duration = sum(job["duration_seconds"] for job in scene.get("jobs", []))
        for layer, kind, items in [
            ("sound_events", "sfx", timeline.get("sound_events", [])),
            ("ambience_beds", "ambience", direction.get("ambience_beds", [])),
            ("diegetic_music", "music", direction.get("diegetic_music", [])),
            (
                "non_diegetic_score",
                "music",
                [direction.get("non_diegetic_score") or {}],
            ),
        ]:
            for i, item in enumerate(items):
                if not item:
                    continue
                aid = item.get("audio_asset_id")
                prompt = item.get("production_prompt")
                if not aid and not prompt:
                    continue
                label = (
                    item.get("event_id")
                    or item.get("bed_id")
                    or item.get("source")
                    or str(i)
                )
                route = None
                if new_production_plan:
                    route_row = audio_decision.layer_route(plan, layer, label, item)
                    route = route_row.get("production_route") if route_row else None
                    if route == "h3_native":
                        continue
                start = item.get("start", item.get("entry", 0))
                stop = item.get("end", item.get("exit", duration))
                span = round(stop - start, 6)
                row = dict(
                    scene=scene["scene_id"],
                    layer=layer,
                    index=i,
                    event=label,
                    kind=kind,
                    capability_id="audio.music_generation" if kind == "music" else "audio.sfx_generation",
                    asset=aid,
                )
                locked = {"moss_sfx": "moss", "ace_music": "ace"}.get(route)
                row["backend"] = provider(row["capability_id"], locked if (
                    route in (audio_decision.MUSIC_ROUTES if kind == "music" else audio_decision.SFX_ROUTES)
                ) else None)
                if new_production_plan:
                    row["route"] = route
                    if route is None:
                        row["error"] = (
                            f"{label}: 未声明非对白事件路线；请在 audio_production_plan."
                            f"{'music_events' if kind == 'music' else 'sound_events'} "
                            f"显式选择 production_route"
                        )
                    elif route in ("external_asset", "audio_lock") and not aid:
                        row["error"] = f"{label}: {route} 路线需绑定已审 audio_asset_id"
                    elif route in audio_decision.SFX_ROUTES and kind == "music":
                        row["error"] = f"{label}: {route} 路线不能用于音乐事件"
                    elif route in audio_decision.MUSIC_ROUTES and kind != "music":
                        row["error"] = f"{label}: {route} 路线只能用于音乐事件"
                slot = (layer, label)
                if not aid and item.get("continue_from_previous"):
                    candidates = previous.pop(slot, [])
                    if len(candidates) != 1 or start != 0 or span <= 0:
                        row["error"] = (
                            "续播需匹配上一场末尾的唯一同层同标识素材，或显式绑定已审资产"
                        )
                    else:
                        origin = candidates[0]
                        if origin["asset"]:
                            row["asset"] = origin["asset"]
                            row["suggested"] = True
                        else:
                            origin["seconds"] = round(origin["seconds"] + span, 6)
                            origin.setdefault("continues", []).append(row)
                            if stop == duration:
                                following.setdefault(slot, []).append(origin)
                            continue
                if not row["asset"]:
                    row.update(
                        prompt=prompt
                        or item.get("description")
                        or " ".join(
                            filter(
                                None,
                                [item.get("source"), item.get("acoustic_character")],
                            )
                        ),
                        lyrics=item.get("production_lyrics"),
                        seconds=span,
                        seed=item.get("production_seed", 0),
                    )
                    # Optional structured music control declared by the music director;
                    # absent means the caption + lyrics route stays unchanged.
                    if item.get("music_control") is not None:
                        row["control"] = item["music_control"]
                if stop == duration:
                    following.setdefault(slot, []).append(row)
                yield row
        previous = following


def produce(root, args):
    if args.min_free_mb < 0:
        raise ValueError("显存下限不能为负")
    path = audio.local(root, audio.PLAN)
    fingerprint = audio.assets._sha256_file(path)
    plan = audio.read(path)
    decision = audio_decision.resolve(plan)
    if decision["state"] != "READY" and not (
        decision["state"] == "NEEDS_AUDIO_DESIGN" and not plan.get("dialogue_lines")
    ):
        return dict(
            queue_order=[],
            min_free_mb=args.min_free_mb,
            status=decision["state"],
            blockers=decision["blockers"],
            items=[],
            unique_pending=0,
            batches=[],
        )
    rows = [
        r for r in requests(plan, voice_backend=getattr(args, "voice_backend", None))
        if not args.backend or r["backend"] in args.backend
    ]
    pending = {}
    for row in rows:
        try:
            if row.get("error"):
                raise ValueError(row["error"])
            if row["asset"]:
                if row["kind"] == "dialogue":
                    line = audio.unique_line(plan, row["line"])
                    audio.checked_dialogue(root, plan, line, row["asset"])
                else:
                    audio.audio_file(root, row["asset"], row["kind"])
                row["status"] = "BIND_EXISTING" if row.get("suggested") else "BOUND"
                continue
            opts = argparse.Namespace(
                capability=row.get("capability_id"), backend=row["backend"],
                line=row.get("line"),
                prompt=row.get("prompt"),
                lyrics=row.get("lyrics"),
                seconds=row.get("seconds"),
                seed=row.get("seed"),
                control=row.get("control"),
            )
            job = audio.prepare(root, opts, plan)
            key = job["key"]
            row.update(key=key, output=job["output"])
            receipt = audio.cached(job)
            if receipt:
                row.update(status="UNREVIEWED", sha256=receipt["sha256"])
            else:
                row["status"] = "SHARED" if key in pending else "PENDING"
                pending[key] = job
        except (ValueError, KeyError, OSError, TypeError) as exc:
            row.update(status="BLOCKED", error=str(exc))
    blocked = any(r["status"] == "BLOCKED" for r in rows)
    result = dict(
        queue_order=list(dict.fromkeys(j["backend"] for j in pending.values())),
        min_free_mb=args.min_free_mb,
        status="BLOCKED" if blocked else "PREVIEW",
        items=rows,
        unique_pending=len(pending),
        batches=[],
    )
    if args.execute and not blocked:
        result["batches"] = execute(
            root,
            list(pending.values()),
            args.min_free_mb,
            fingerprint,
            policy=getattr(args, "gpu_policy", None),
            wait_seconds=getattr(args, "gpu_wait_seconds", None),
        )
        for row in rows:
            if row.get("key") in pending:
                receipt = audio.cached(pending[row["key"]])
                row.update(status="UNREVIEWED", sha256=receipt["sha256"])
        result["unique_pending"] = 0
        result["status"] = (
            "REVIEW" if any(r["status"] != "BOUND" for r in rows) else "NO_WORK"
        )
    return result
