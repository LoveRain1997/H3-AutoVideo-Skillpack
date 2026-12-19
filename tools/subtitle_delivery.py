"""Explicit, non-destructive subtitle delivery after picture lock."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import edit_plan as edit
from edit_plan import require
from audio_production import probe


def run(cmd, cwd):
    return subprocess.check_output(cmd, cwd=cwd, timeout=3600)


def deliver(video, source, mode, output, encoding="utf-8-sig", fonts=None):
    video = video.resolve(strict=True)
    source = source.resolve(strict=True)
    output = output.absolute()
    ext = source.suffix.lower()
    require(ext in (".ass", ".srt"), "仅接受 SRT 或 ASS")
    require(not output.exists() and not output.is_symlink(), "输出已存在，不覆盖")
    require(
        output.suffix.lower() == (ext if mode == "sidecar" else ".mp4"),
        "输出扩展名不符",
    )
    streams = probe(video)
    (v,) = [s for s in streams if s["codec_type"] == "video"]
    require(not any(s["codec_type"] == "subtitle" for s in streams), "请使用无字幕母版")
    text = source.read_text(encoding=encoding).lstrip("\ufeff")
    require(text.strip() and "\ufffd" not in text, "字幕为空或编码异常")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        tmp = Path(tmp)
        name = "input" + ext
        (tmp / name).write_text(text, encoding="utf8")
        packets = json.loads(
            run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "packet=pts_time,duration_time",
                    "-of",
                    "json",
                    name,
                ],
                tmp,
            )
        )["packets"]
        require(packets, "未读到字幕")
        for pkt in packets:
            a, d = float(pkt["pts_time"]), float(pkt["duration_time"])
            require(
                a >= 0 and d > 0 and a + d <= float(v["duration"]) + 0.001,
                "字幕时间超出定剪范围",
            )
        if mode == "sidecar":
            target = tmp / name
        else:
            target = tmp / "out.mp4"
            cmd = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-i", str(video)]
            if mode == "soft":
                cmd += [
                    "-i",
                    name,
                    "-map",
                    "0:v:0",
                    "-map",
                    "0:a?",
                    "-map",
                    "1:s:0",
                    "-c",
                    "copy",
                    "-c:s",
                    "mov_text",
                    "-disposition:s:0",
                    "0",
                ]
            else:
                vf = "subtitles=" + name
                if fonts:
                    folder = tmp / "fonts"
                    folder.mkdir()
                    for f in Path(fonts).resolve(strict=True).iterdir():
                        if f.suffix.lower() in (".ttf", ".otf", ".ttc"):
                            shutil.copyfile(f, folder / f.name)
                    vf += ":fontsdir=fonts"
                cmd += [
                    "-map",
                    "0:v:0",
                    "-map",
                    "0:a?",
                    "-vf",
                    vf,
                    "-c:v",
                    "libx264",
                    "-crf",
                    "16",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "copy",
                ]
            run(cmd + [str(target)], tmp)
            result = probe(target)
            (new,) = [s for s in result if s["codec_type"] == "video"]
            require(
                all(new[k] == v[k] for k in ("width", "height", "nb_frames")),
                "输出画面规格改变",
            )
            require(
                sum(s["codec_type"] == "subtitle" for s in result)
                == int(mode == "soft"),
                "字幕轨异常",
            )
            require(
                sum(s["codec_type"] == "audio" for s in result)
                == sum(s["codec_type"] == "audio" for s in streams),
                "音轨数改变",
            )
        with target.open("rb") as src, output.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    return dict(mode=mode, file=str(output), cues=len(packets), sha256=edit.sha(output))


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["sidecar", "soft", "burn"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--file", type=Path)
    parser.add_argument(
        "--project", type=Path, help="使用已验证的 edited.mp4 与剪辑计划字幕"
    )
    parser.add_argument("--encoding", default="utf-8-sig")
    parser.add_argument("--fonts", type=Path)
    args = parser.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            if args.project:
                require(
                    not args.video and not args.file, "工程模式使用剪辑版与 EDL 字幕"
                )
                root = args.project.resolve()
                spec = edit.compile_plan(root)
                edit.validate(root, spec)
                video = root / edit.OUTPUT
                source = Path(tmp) / "final.srt"
                source.write_text(
                    "".join(
                        f"{i}\n{edit.stamp(a, spec['fps'])} --> {edit.stamp(b, spec['fps'])}\n{text}\n\n"
                        for i, (a, b, text) in enumerate(
                            sorted(edit.subtitle_cues(root, spec)), 1
                        )
                    ),
                    encoding="utf8",
                )
            else:
                require(args.video and args.file, "需要 --video 和 --file")
                video, source = args.video, args.file
            print(
                json.dumps(
                    deliver(
                        video, source, args.mode, args.out, args.encoding, args.fonts
                    ),
                    ensure_ascii=False,
                )
            )
        return 0
    except (
        ValueError,
        LookupError,
        OSError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"BLOCKED subtitle: {exc}", file=sys.stderr)
        return 1
