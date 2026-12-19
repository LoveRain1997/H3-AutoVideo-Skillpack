"""Build an in-memory episode queue from the director plan and candidate receipts."""

import argparse
import json
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import time

import audio_production as audio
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


@contextmanager
def ace_session(job):
    """Release only a local service started for this call. Leave preexisting sessions alone."""
    if job["backend"] != "ace" or os.getenv("ACEMUSIC_HOST"):
        yield
        return
    exe = str(Path(job["base"]) / "bin/acemusic.exe")

    def status():
        return json.loads(subprocess.check_output([exe, "ps", "--json"], timeout=15))

    started_here = status().get("running") is False
    try:
        yield
    finally:
        if started_here:
            state = status()
            if (
                state.get("running")
                and not state.get("busy")
                and not state.get("generating")
            ):
                subprocess.run(
                    [exe, "service", "stop", "--json"],
                    check=True,
                    timeout=90,
                    stdout=subprocess.DEVNULL,
                )


def execute(root, jobs, min_free_mb=0, plan_hash=None):
    if not jobs:
        return []
    batches = []
    with exclusive_audio():
        for backend in ("index", "moss", "ace"):
            group = [j for j in jobs if j["backend"] == backend and not audio.cached(j)]
            if not group:
                continue
            for batch in [[j] for j in group] if backend == "ace" else [group]:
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
                if min_free_mb and (not gpu or gpu["free_mb"] < min_free_mb):
                    raise ValueError(f"无法确认显存满足 {min_free_mb} MiB，请稍后续作")
                log = audio.local(root, f"logs/audio-{backend}-{time.time_ns()}.log")
                log.parent.mkdir(parents=True, exist_ok=True)
                start = time.monotonic()
                try:
                    with log.open("xb") as stream, ace_session(batch[0]):
                        audio.launch(batch, stream)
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
                batches.append(
                    dict(
                        backend=backend,
                        count=len(batch),
                        log=str(log),
                        seconds=round(time.monotonic() - start, 3),
                        gpu_before=gpu,
                        gpu_after=host.probe()["gpu"],
                    )
                )
    return batches


def requests(plan):
    strategy = plan.get("audio_strategy", "native_av")
    if strategy not in ("native_av", "dialogue_drive"):
        raise ValueError("当前声音策略不支持整集制作")
    if strategy == "dialogue_drive":
        for line in plan.get("dialogue_lines", []):
            yield dict(
                kind="dialogue",
                backend="index",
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
                start = item.get("start", item.get("entry", 0))
                stop = item.get("end", item.get("exit", duration))
                span = round(stop - start, 6)
                row = dict(
                    scene=scene["scene_id"],
                    layer=layer,
                    index=i,
                    event=label,
                    kind=kind,
                    backend="ace" if kind == "music" else "moss",
                    asset=aid,
                )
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
    rows = [
        r for r in requests(plan) if not args.backend or r["backend"] in args.backend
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
                backend=row["backend"],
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
        queue_order=[
            k
            for k in ("index", "moss", "ace")
            if any(j["backend"] == k for j in pending.values())
        ],
        min_free_mb=args.min_free_mb,
        status="BLOCKED" if blocked else "PREVIEW",
        items=rows,
        unique_pending=len(pending),
        batches=[],
    )
    if args.execute and not blocked:
        result["batches"] = execute(
            root, list(pending.values()), args.min_free_mb, fingerprint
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
