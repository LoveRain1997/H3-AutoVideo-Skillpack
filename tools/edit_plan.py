"""Optional drama/dance EDL. Frame boundaries are half open; originals stay immutable."""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import audio_production as audio
from asset_manager import _sha256_file as sha, write_json_atomic

PLAN = "task/edit/edit-plan.json"
VERIFY = "task/edit/edit-verify.json"
OUTPUT = "output/edited.mp4"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def compile_plan(root):
    plan = audio.read(audio.local(root, PLAN))
    project = audio.read(audio.local(root, "project.json"))
    require(isinstance(plan, dict) and isinstance(project, dict), "无效计划")
    route = project.get("mode")
    require(route in ("drama", "dance", "motion_transfer"), "edit 仅适用于短剧、舞蹈/MV 或动作迁移/翻拍")
    fps = project["output"]["fps"]
    require(type(fps) is int and fps > 0, "需要整数 FPS（首期仅支持 24/25/30）")
    scenes = {s["id"]: s for s in project["scenes"]}
    require(len(scenes) == len(project["scenes"]) and plan["cuts"], "空剪辑或重复 Job")
    takes = plan.get("takes", {})
    require(isinstance(takes, dict), "takes 应为 Job 到候选的映射")
    used = {}
    ids = set()
    cursor = 0
    cuts = []
    dims = set()

    def parse(rows):
        nonlocal cursor
        for item in rows:
            jid = item["source_job"]
            scene = scenes[jid]
            if jid not in used:
                take = takes.get(jid)
                source = take["file"] if take is not None else scene["file"]
                path = audio.local(root, source)
                require(
                    path.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"),
                    "仅使用本地视频",
                )
                fingerprint = sha(path)
                if take is not None:
                    require(
                        take["sha256"] == fingerprint and take["reason"].strip(),
                        "候选文件已变更或缺少选片理由",
                    )
                require(path != root / OUTPUT, "不能以交付文件为输入")
                streams = audio.probe(path)
                (v,) = [x for x in streams if x["codec_type"] == "video"]
                from fractions import Fraction

                raw_rate = str(v.get("r_frame_rate") or "")
                avg_rate = str(v.get("avg_frame_rate") or "")
                require(bool(raw_rate), f"{jid} 缺少帧率信息")
                if avg_rate and avg_rate not in ("0/0", raw_rate):
                    require(
                        Fraction(avg_rate) == Fraction(raw_rate),
                        f"{jid} 是可变帧率（VFR）：r_frame_rate={raw_rate}, avg_frame_rate={avg_rate}；"
                        "首期只支持整数 24/25/30 常量帧率，请先转码",
                    )
                require(
                    Fraction(raw_rate) == fps,
                    f"{jid} 帧率不一致：期望 {fps} fps（整数 24/25/30），实际 r_frame_rate={raw_rate}"
                    + (f"，avg_frame_rate={avg_rate}" if avg_rate else "")
                    + "；29.97/VFR 请先转码",
                )
                dims.add((v["width"], v["height"]))
                used[jid] = dict(
                    file=source,
                    sha256=fingerprint,
                    frames=int(v["nb_frames"]),
                    audio=any(x["codec_type"] == "audio" for x in streams),
                )
            start, end = item["in_frame"], item["out_frame"]
            require(
                type(start) is int
                and type(end) is int
                and 0 <= start < end <= used[jid]["frames"],
                f"{jid} 入出点越界",
            )
            cid = audio.identity(item["cut_id"])
            require(cid not in ids, "重复 cut_id")
            ids.add(cid)
            brightness = item.get("brightness", 0)
            require(
                type(brightness) in (float, int) and -1 <= brightness <= 1,
                "brightness 超出范围",
            )
            raw_speed = item.get("speed", 1.0)
            require(
                isinstance(raw_speed, (int, float))
                and not isinstance(raw_speed, bool)
                and 0.25 <= float(raw_speed) <= 4.0,
                "speed 必须为 [0.25, 4] 内的正数倍数",
            )
            speed_val = float(raw_speed)
            out_frames = (end - start) if speed_val == 1.0 else max(1, round((end - start) * speed_val))
            cuts.append(
                dict(
                    id=cid,
                    job=jid,
                    start=start,
                    end=end,
                    at=cursor,
                    brightness=brightness,
                    speed=speed_val,
                    out_frames=out_frames,
                )
            )
            cursor += out_frames

    parse(plan["cuts"])
    require(set(takes) <= set(used), "候选必须对应采用的 Job")
    require(len(dims) == 1, "素材尺寸不同")
    unused = plan.get("unused", {})
    require(
        set(unused) == set(scenes) - set(used)
        and all(str(r).strip() for r in unused.values()),
        "未采用 Job 需登记原因",
    )
    spec = dict(
        fps=fps,
        frames=cursor,
        cuts=cuts,
        sources=used,
        plan=audio.digest({k: v for k, v in plan.items() if k != "subtitles"}),
        project=audio.digest(project),
    )
    drama = audio.local(root, audio.PLAN)
    design = audio.read(drama) if drama.exists() else {}
    spec["design"] = audio.digest(design)
    default_audio = "master" if route == "dance" else "native"
    audio_mode = plan.get("audio", default_audio)

    def bind_master():
        raw_master = plan.get("master_audio") or project.get("merged_file") or "output/merged.mp4"
        require(isinstance(raw_master, str) and raw_master.strip(), "master_audio 必须是非空路径")
        master_path = audio.local(root, raw_master)
        require(master_path != audio.local(root, OUTPUT), "不能以交付文件为母带输入")
        require(master_path.is_file(), f"找不到音乐母带：{raw_master}")
        master_streams = audio.probe(master_path)
        audio_streams = [x for x in master_streams if x["codec_type"] == "audio"]
        require(len(audio_streams) == 1, f"音乐母带需要且只能有一条音轨：{raw_master}")
        try:
            master_duration = float(audio_streams[0]["duration"])
        except (KeyError, TypeError, ValueError):
            master_duration = 0.0
        require(master_duration > 0, f"无法读取音乐母带时长：{raw_master}")
        needed = cursor / fps
        require(
            master_duration + 0.05 >= needed,
            f"音乐母带过短：{master_duration:.3f}s < 剪辑需要 {needed:.3f}s",
        )
        spec["audio_source"] = dict(
            file=Path(raw_master).as_posix(),
            sha256=sha(master_path),
            duration=round(master_duration, 6),
        )

    if route == "dance":
        require(audio_mode in ("master", "silent"), "dance 剪辑 audio 只能是 master 或 silent")
        require(not plan.get("cue_frames"), "dance 剪辑不支持 cue_frames")
        if audio_mode == "master":
            bind_master()
    elif route == "motion_transfer":
        require(audio_mode in ("native", "master", "silent"), "motion_transfer 剪辑 audio 只能是 native、master 或 silent")
        require(not plan.get("cue_frames"), "motion_transfer 剪辑不支持 cue_frames")
        if audio_mode == "native":
            require(all(x["audio"] for x in used.values()), "原声缺失，若明确静音或配母带请指定 silent 或 master")
        elif audio_mode == "master":
            bind_master()
    else:
        require(audio_mode in ("native", "scene", "silent"), "未知声音模式")
        if design.get("audio_strategy") == "dialogue_drive":
            require(audio_mode == "scene", "对白驱动必须使用 scene")
        if audio_mode == "native":
            require(
                all(x["audio"] for x in used.values()), "原声缺失，若明确静音请指定 silent"
            )
        if audio_mode == "scene":
            folder, mix = audio.compose(root, design)
            for jid in used:
                track = mix["tracks"].get(jid)
                if design.get("audio_strategy") == "dialogue_drive":
                    require(
                        bool(track) == bool(scenes[jid].get("audio_file")),
                        "编译对白覆盖不一致",
                    )
                if track and design.get("audio_strategy") == "dialogue_drive":
                    if jid in takes:
                        require(
                            takes[jid].get("drive_sha256") == track["sha256"],
                            "候选缺少匹配的对白来源",
                        )
                    require(
                        sha(audio.local(root, scenes[jid]["audio_file"]))
                        == track["sha256"],
                        "过期对白切片",
                    )
            spec["mix"] = remap(mix, cuts, fps, cursor, plan.get("cue_frames", {}))
        require(audio_mode == "scene" or not plan.get("cue_frames"), "cue_frames 仅适用 scene")
    if any(c["speed"] != 1.0 for c in cuts):
        require(
            audio_mode in ("master", "silent"),
            "变速镜头（speed≠1）仅支持 master 或 silent 音轨，避免原生对白/场景音轨随速度拉伸错位",
        )
    spec["audio"] = audio_mode
    spec["master_policy"] = "clean-v1"
    return spec


def subtitle_cues(root, spec):
    plan = audio.read(audio.local(root, PLAN))
    require(
        audio.digest({k: v for k, v in plan.items() if k != "subtitles"})
        == spec["plan"],
        "剪辑计划已变化",
    )
    cuts = spec["cuts"]
    cues = []
    for entry in plan.get("subtitles", []):
        cut = next((c for c in cuts if c["id"] == entry["cut_id"]), None)
        a, b = entry["in_frame"], entry["out_frame"]
        require(
            cut
            and type(a) is int
            and type(b) is int
            and cut["start"] <= a < b <= cut["end"]
            and entry["text"].strip(),
            "字幕超出采用范围",
        )
        cues.append(
            [cut["at"] + a - cut["start"], cut["at"] + b - cut["start"], entry["text"]]
        )
    return cues


def remap(doc, cuts, fps, total, overrides):
    def sample(f):
        return round(f * audio.RATE / fps)

    windows = []
    for c in cuts:
        base, limit = doc["jobs"][c["job"]]
        start = base + sample(c["start"])
        end = base + sample(c["end"])
        require(end <= limit + sample(1), "不能把生成余帧当作场景声音")
        if windows and windows[-1][1] == start:
            windows[-1][1] = end
        else:
            windows.append([start, end, sample(c["at"])])
    cues = []
    remaining = set(overrides)
    for cue in doc["cues"]:
        key = cue["scene"] + "/" + str(cue["event"])
        a, b = cue["start"], cue["end"]
        spans = []
        if key in overrides:
            require(key in remaining, "音频事件标识不唯一")
            remaining.remove(key)
            for t in overrides[key]:
                require(type(t) is int and t >= 0, "重排需指定非负帧")
                spans.append((a, b, sample(t)))
        else:
            for left, right, at in windows:
                i, j = max(left, a), min(right, b)
                if j > i:
                    spans.append((i, j, at + i - left))
        for i, j, t in spans:
            if cue["kind"] == "dialogue":
                require(i == a and j == b, f"{key} 台词被切断，请调整切点或 cue_frames")
            require(t + j - i <= sample(total) + 1, f"{key} 超出成片")
            row = dict(
                cue,
                start=t,
                end=min(sample(total), t + j - i),
                source_start=cue.get("source_start", 0) + i - a,
            )
            if i != a:
                row["fade_in"] = 0
            if j != b:
                row["fade_out"] = 0
            cues.append(row)
    require(not remaining and cues, "空混音或未知音频事件")
    return dict(samples=sample(total), jobs={}, cues=cues, peak_limit=doc["peak_limit"])


def stamp(frame, fps):
    ms = round(frame * 1000 / fps)
    return (
        f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    )


def render(root, spec):
    fps = spec["fps"]
    dest = audio.local(root, OUTPUT)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        old = audio.read(audio.local(root, "task/edit/edit-render.json"))
        require(old["sha256"] == sha(dest), "既有文件未经本工具生成或已变更，拒绝覆盖")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tmp = Path(tmp)
        args = []
        filters = []
        videos = []
        sounds = []
        for n, c in enumerate(spec["cuts"]):
            args.extend(["-i", root / spec["sources"][c["job"]]["file"]])
            a, b = c["start"], c["end"]
            spd = c.get("speed", 1.0)
            if spd == 1.0:
                vt = f"trim=start_frame={a}:end_frame={b},setpts=N/({fps}*TB)"
            else:
                n_out = c.get("out_frames") or max(1, round((b - a) * spd))
                vt = (f"trim=start_frame={a}:end_frame={b},setpts=(PTS-STARTPTS)*{spd:.6f},"
                      f"fps={fps},trim=end_frame={n_out},setpts=N/({fps}*TB)")
            grade = f",eq=brightness={c['brightness']}" if c["brightness"] else ""
            filters.append(f"[{n}:v]{vt}{grade}[v{n}]")
            videos.append(f"[v{n}]")
            if spec["audio"] == "native":
                length = round((b - a) * 48000 / fps)
                filters.append(
                    f"[{n}:a:0]aresample=48000,aformat=channel_layouts=stereo,atrim=start_sample={round(a * 48000 / fps)}:end_sample={round(b * 48000 / fps)},asetpts=PTS-STARTPTS,apad=whole_len={length},atrim=end_sample={length}[a{n}]"
                )
                sounds.append(f"[a{n}]")
        filters.append(
            "".join(videos)
            + f"concat=n={len(videos)}:v=1:a=0,setpts=N/({fps}*TB)[picture]"
        )
        maps = ["-map", "[picture]"]
        if sounds:
            filters.append("".join(sounds) + f"concat=n={len(sounds)}:v=0:a=1[sound]")
            maps += ["-map", "[sound]"]
        if spec["audio"] == "scene":
            audio.mix(root, spec["mix"], tmp / "audio")
            maps += ["-map", f"{len(videos)}:a:0"]
            args += ["-i", tmp / "audio/master.wav"]
        if spec["audio"] == "master":
            args += ["-i", root / spec["audio_source"]["file"]]
            total_samples = round(spec["frames"] * audio.RATE / fps)
            filters.append(
                f"[{len(videos)}:a:0]aresample={audio.RATE},aformat=channel_layouts=stereo,"
                f"apad=whole_len={total_samples},atrim=end_sample={total_samples},"
                "asetpts=PTS-STARTPTS[master]"
            )
            maps += ["-map", "[master]"]
        output = tmp / "edited.mp4"
        audio.ff(
            *args,
            "-filter_complex",
            ";".join(filters),
            *maps,
            "-r",
            fps,
            "-c:v",
            "libx264",
            "-crf",
            16,
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            output,
        )
        require(compile_plan(root) == spec, "渲染期间素材发生变化")
        output.replace(dest)
        result = dict(basis=audio.digest(spec), file=OUTPUT, sha256=sha(dest))
        write_json_atomic(root / "task/edit/edit-render.json", result)
        return result


def validate(root, spec, verified=True):
    path = audio.local(root, OUTPUT)
    receipt = audio.read(
        audio.local(root, VERIFY if verified else "task/edit/edit-render.json")
    )
    require(
        receipt["file"] == OUTPUT
        and receipt["basis"] == audio.digest(spec)
        and receipt["sha256"] == sha(path),
        "剪辑或素材已变化，请重新 render 和 verify",
    )
    if verified:
        require(receipt["status"] == "VERIFIED", "剪辑未验证")
    return receipt


def cut_facts(path, spec):
    from array import array

    points = [c["at"] for c in spec["cuts"][1:]]
    if not points:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        gray = Path(tmp) / "gray"
        pcm = Path(tmp) / "mono"
        args = [
            "-i",
            path,
            "-map",
            "0:v:0",
            "-vf",
            "scale=16:16,format=gray",
            "-f",
            "rawvideo",
            gray,
        ]
        if spec["audio"] != "silent":
            args += ["-map", "0:a:0", "-ar", 48000, "-ac", 1, "-f", "s16le", pcm]
        audio.ff(*args)
        rows = []
        with gray.open("rb") as f:
            for t in points:
                f.seek((t - 1) * 256)
                a, b = f.read(256), f.read(256)
                require(len(b) == 256, "无法测量切点")
                row = dict(frame=t, luma_delta=(sum(b) - sum(a)) / 256)
                if pcm.exists():
                    center = round(t * 48000 / spec["fps"])
                    n = min(
                        center, 2400, round((spec["frames"] - t) * 48000 / spec["fps"])
                    )
                    with pcm.open("rb") as sound:
                        sound.seek(2 * (center - n))

                        def rms():
                            data = array("h", sound.read(2 * n))
                            return (
                                (sum(x * x for x in data) / len(data)) ** 0.5 / 32768
                                if data
                                else None
                            )

                        row.update(rms_before=rms(), rms_after=rms())
                rows.append(row)
        return rows


def verify(root, spec):
    result = validate(root, spec, False)
    path = root / OUTPUT
    streams = audio.probe(path)
    (video,) = [v for v in streams if v["codec_type"] == "video"]
    fps = spec["fps"]
    require(int(video["nb_frames"]) == spec["frames"], "成片帧数不符")
    for kind, need in (
        ("audio", spec["audio"] != "silent"),
        ("subtitle", False),
    ):
        require(
            sum(v["codec_type"] == kind for v in streams) == int(need),
            f"{kind} 轨数量不符",
        )
    for v in streams:
        if v["codec_type"] != "subtitle":
            require(
                abs(float(v["duration"]) * fps - spec["frames"]) <= 1, "音画时长不符"
            )
    if spec["audio"] != "silent":
        report = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-nostdin",
                "-i",
                str(path),
                "-vn",
                "-af",
                "ebur128=peak=true",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            check=True,
        ).stderr.decode(errors="replace")
        result["LUFS"] = re.findall(r"I:\s+([\d.\-inf]+) LUFS", report)[-1]
        result["true_peak_dBFS"] = re.findall(r"Peak:\s+([\d.\-inf]+) dBFS", report)[-1]
    result["cut_facts"] = cut_facts(path, spec)
    require(
        validate(root, spec, False)["sha256"] == result["sha256"], "核验期间文件变化"
    )
    result.update(status="VERIFIED", frames=spec["frames"], streams=streams)
    write_json_atomic(root / VERIFY, result)
    return result


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "render", "verify"])
    parser.add_argument("--project", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        root = args.project.resolve()
        spec = compile_plan(root)
        result = (
            spec
            if args.action == "check"
            else render(root, spec)
            if args.action == "render"
            else verify(root, spec)
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (
        OSError,
        ValueError,
        AttributeError,
        TypeError,
        KeyError,
        IndexError,
        ArithmeticError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"BLOCKED edit: {exc}", file=sys.stderr)
        return 1
