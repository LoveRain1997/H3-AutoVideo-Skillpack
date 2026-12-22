#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""成片预览：统一时间线 + 单一播放器进程（确定性脚本，不做创作决策）。

职责边界（见 core/quality/README.md）：
  本模块只做「把已完成的段拼成一条可连续播放的时间线」和「控制一个播放器进程」。
  不给段落加转场、不交叉淡化、不改原音频——"无缝"指播放单文件时不重新加载解码器。

两条后端，能力如实标注，不假装：
  - mpv（装了才用）：常驻进程 + JSON IPC，支持 loadfile / pause / stop / seek / playlist-clear。
  - 系统默认播放器（没装 mpv 时）：os.startfile / xdg-open 打开同一个 preview.mp4，
    连续播放仍然成立（单文件），但暂停/进度由系统播放器自己控制，IPC 命令返回 unsupported。

用法（都由 CLI 调用，UI 不直接拼命令）：
  python tools/playback_manager.py timeline <project> [--write] [--json]
  python tools/playback_manager.py capability [--json]
  python tools/playback_manager.py open <project> [--file preview.mp4] [--json]
  python tools/playback_manager.py control <action> [--arg value] [--json]
      action: play / pause / resume / stop / seek / clear
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PREVIEW_FILE = "preview.mp4"
PREVIEW_NEXT = "preview.next.mp4"
TIMELINE_FILE = "preview-timeline.json"
PREVIEW_DIR = "preview"
IPC_STATE = "mpv-ipc.json"           # 运行时 IPC 位置（sock 路径 / pid），在 H3AV_HOME 下

SEGMENTS_DIR = "segments"
MERGED_FILE = "output/merged.mp4"


def now() -> str:
    import datetime
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def _ffprobe() -> str | None:
    return shutil.which("ffprobe")


def _mpv() -> str | None:
    """只认 PATH 里的 mpv；没有就没有，不假装。用户装好后自动生效。"""
    return shutil.which("mpv")


def _json_out(doc: dict) -> None:
    print(json.dumps(doc, ensure_ascii=False))


def _fail(doc: dict, msg: str, rc: int = 1) -> int:
    doc["ok"] = False
    doc["error"] = msg
    _json_out(doc)
    return rc


# ---- 时间线：把已完成段拼成一条连续预览文件 ----

def _probe(path: Path) -> dict:
    """只读媒体事实：fps / 宽高 / 时长 / 有无音轨；ffprobe 不在就返回空事实，不猜。"""
    fp = _ffprobe()
    if not fp or not path.is_file():
        return {}
    try:
        r = subprocess.run(
            [fp, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=r_frame_rate,width,height:format=duration",
             "-of", "json", str(path)], capture_output=True, text=True, timeout=30)
        doc = json.loads(r.stdout or "{}")
        st = (doc.get("streams") or [{}])[0]
        num, _, den = str(st.get("r_frame_rate", "0/0")).partition("/")
        fps = float(num) / float(den) if den and float(den) else None
        dur = float((doc.get("format") or {}).get("duration")) if (doc.get("format") or {}).get("duration") else None
        ra = subprocess.run(
            [fp, "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=30)
        return {"fps": fps, "width": st.get("width"), "height": st.get("height"),
                "duration": dur, "audio": "audio" in (ra.stdout or "")}
    except (ValueError, TypeError, subprocess.TimeoutExpired, OSError):
        return {}


def collect_segments(project: Path) -> list[dict]:
    """读段的存在性与媒体事实，按 storyboard/段号顺序排序。不读提示词。"""
    seg_dir = project / SEGMENTS_DIR
    if not seg_dir.is_dir():
        return []
    segs = []
    for p in seg_dir.iterdir():
        if p.suffix.lower() != ".mp4" or not p.is_file():
            continue
        if p.name.startswith("."):
            continue
        facts = _probe(p)
        segs.append({"id": p.stem, "file": str(p),
                     "duration": facts.get("duration"), "fps": facts.get("fps"),
                     "width": facts.get("width"), "height": facts.get("height"),
                     "audio": bool(facts.get("audio")), "size": p.stat().st_size})
    # 数字段号 S01/S02 自然排序；非数字段号按名字
    def key(s):
        name = s["id"]
        digits = "".join(c for c in name if c.isdigit())
        return (0, int(digits), name) if digits else (1, 0, name)
    segs.sort(key=key)
    return segs


def build_timeline(project: Path, *, write: bool = False) -> dict:
    """生成 preview-timeline.json + 预览视频。先写 preview.next.mp4，校验通过后原子替换 preview.mp4。"""
    doc: dict = {"ok": False, "schema": "preview-timeline/v1", "project": str(project),
                 "generated_at": now()}
    segs = collect_segments(project)
    doc["segments"] = segs
    doc["segment_count"] = len(segs)
    if not segs:
        doc["error"] = "没有可预览的段（segments/ 下没有 mp4）"
        return doc
    ff = _ffmpeg()
    if not ff:
        doc["error"] = "未找到 ffmpeg，无法合成连续时间线（安装 ffmpeg 后重试）"
        return doc

    # 分辨率不一致直接报出，不替用户缩放（与 runner.make_concat 同纪律）
    sizes = {(s["width"], s["height"]) for s in segs if s["width"] and s["height"]}
    if len(sizes) > 1:
        doc["error"] = ("分段分辨率不一致，不能做单一时间线："
                        + "、".join(f"{w}×{h}" for w, h in sizes if w and h)
                        + "——重跑这些段使画幅/清晰度一致后再预览")
        return doc
    fps_values = [s["fps"] for s in segs if s["fps"]]
    fps = round(fps_values[0]) if fps_values else 24
    preview_dir = project / PREVIEW_DIR
    preview_dir.mkdir(parents=True, exist_ok=True)
    next_file = preview_dir / PREVIEW_NEXT
    final_file = preview_dir / PREVIEW_FILE

    inputs: list[str] = []
    silent_idx: list[int] = []
    for s in segs:
        inputs += ["-i", s["file"]]
        if not s["audio"]:
            silent_idx.append(len(inputs) // 2 - 1)
    n = len(segs)
    # 无声段补静音：ffmpeg 的 anullsrc 是确定性音源，不改原有音轨内容
    silent_input_index = {}
    for k, idx in enumerate(silent_idx):
        silent_input_index[idx] = n + k
        inputs += ["-f", "lavfi", "-t", str(segs[idx]["duration"] or 1),
                   "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    # concat filter 要求按 [v0][a0][v1][a1]… 严格交错排列：
    # 先集齐所有 v 链再接所有 a 链会让输入 pad 类型错配（v/v/a/a ≠ v/a/v/a）。
    chains = []
    for i in range(n):
        chains.append(f"[{i}:v]fps={fps},format=yuv420p,setpts=PTS-STARTPTS[v{i}]")
        if i in silent_input_index:
            ai = silent_input_index[i]
            chains.append(f"[{ai}:a]atrim=duration={segs[i]['duration'] or 1},"
                          f"asetpts=PTS-STARTPTS[a{i}]")
        else:
            chains.append(f"[{i}:a]asetpts=PTS-STARTPTS[a{i}]")
    interleaved = "".join(f"[v{i}][a{i}]" for i in range(n))
    fc = ";".join(chains) + ";" + interleaved + f"concat=n={n}:v=1:a=1[outv][outa]"
    tmp = next_file.with_name(f".{next_file.name}.{os.getpid()}.tmp.mp4")
    cmd = [ff, "-y", "-v", "error", *inputs, "-filter_complex", fc,
           "-map", "[outv]", "-map", "[outa]",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-c:a", "aac", "-shortest", str(tmp)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired:
        doc["error"] = "ffmpeg 合成预览超时（>30min）"
        return doc
    if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 512:
        doc["error"] = "预览合成失败：" + (r.stderr or "")[-800:]
        return doc
    # 校验新文件可解码后才原子替换，绝不覆盖正在播放的 preview.mp4
    facts = _probe(tmp)
    if not facts or not facts.get("fps"):
        doc["error"] = "预览文件 ffprobe 不可解码，拒绝替换现有 preview.mp4"
        try:
            tmp.unlink()
        except OSError:
            pass
        return doc
    os.replace(tmp, next_file)
    if next_file.stat().st_size < 512:
        doc["error"] = "preview.next.mp4 无效，拒绝替换"
        return doc
    os.replace(next_file, final_file)
    doc.update({"ok": True, "preview": str(final_file), "fps": fps,
                "duration": sum(s["duration"] or 0 for s in segs),
                "size": final_file.stat().st_size})
    timeline = {"schema": "preview-timeline/v1", "generated_at": now(),
                "fps": fps, "segments": segs,
                "preview": final_file.relative_to(project).as_posix()}
    doc["timeline"] = timeline
    if write:
        (project / PREVIEW_DIR / TIMELINE_FILE).write_text(
            json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")
        doc["timeline_file"] = str(project / PREVIEW_DIR / TIMELINE_FILE)
    return doc


# ---- 播放器：mpv IPC（有则强），无则系统播放器（如实降级） ----

def capability() -> dict:
    mpv = _mpv()
    return {"ok": True, "backend": "mpv" if mpv else "system",
            "mpv": mpv, "ffmpeg": _ffmpeg(), "ffprobe": _ffprobe(),
            "can_pause": bool(mpv), "can_seek": bool(mpv),
            "can_playlist_clear": bool(mpv),
            "note": ("mpv 可用：JSON IPC 控制播放/暂停/进度/停止"
                     if mpv else "未装 mpv：用系统默认播放器打开单文件时间线；"
                     "暂停/拖动进度由该播放器控制，本项目 IPC 命令返回 unsupported")}


def _home() -> Path:
    return Path(os.environ.get("H3AV_HOME") or (Path.home() / ".h3-autovideo"))


def _ipc_state_path() -> Path:
    p = _home() / "state"
    p.mkdir(parents=True, exist_ok=True)
    return p / IPC_STATE


def _load_ipc() -> dict:
    p = _ipc_state_path()
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_ipc(doc: dict) -> None:
    p = _ipc_state_path()
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def _ipc_send(command: list, timeout: float = 5.0) -> dict:
    """向常驻 mpv 的 JSON IPC socket 发一条命令；socket 不在就返回错误，不假装执行。"""
    st = _load_ipc()
    path = st.get("socket")
    if not path or not Path(path).exists():
        return {"ok": False, "error": "mpv 播放器未运行（没有 IPC socket）"}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(path)
            s.sendall((json.dumps({"command": command}) + "\n").encode("utf-8"))
            data = s.recv(65536).decode("utf-8", "replace")
        resp = json.loads(data.splitlines()[0] or "{}")
        return {"ok": resp.get("error") == "success", "mpv_response": resp}
    except (OSError, ValueError, IndexError) as e:
        return {"ok": False, "error": f"mpv IPC 通信失败：{e}"}


def open_preview(project: Path, file_arg: str | None = None) -> dict:
    """打开一条时间线文件。mpv 常驻进程走 IPC；无 mpv 用系统默认播放器。"""
    cap = capability()
    target = project / PREVIEW_DIR / (file_arg or PREVIEW_FILE)
    if not target.is_file():
        return {"ok": False, "error": f"预览文件不存在：{target}（先跑 playback timeline）"}
    if cap["backend"] != "mpv":
        try:
            if sys.platform == "win32":
                os.startfile(str(target))  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(target)])
            else:
                subprocess.Popen(["xdg-open", str(target)])
        except OSError as e:
            return {"ok": False, "error": f"系统播放器打不开：{e}"}
        return {"ok": True, "backend": "system", "opened": str(target),
                "note": "系统播放器：暂停/进度由它自己控制，本项目 IPC 命令不可用"}
    # mpv：每工程一个常驻 socket，重复 open 复用同一进程（loadfile replace，不新开窗口）
    st = _load_ipc()
    sock = st.get("socket")
    alive = bool(sock and Path(sock).exists())
    if not alive:
        sock = str(_home() / "state" / f"mpv-{abs(hash(str(project))) & 0xffff:04x}.sock")
        try:
            Path(sock).unlink(missing_ok=True)
        except OSError:
            pass
        logf = _home() / "state" / "mpv.log"
        with logf.open("ab") as lf:
            proc = subprocess.Popen(
                [_mpv(), "--idle=yes", "--force-window=yes", "--keep-open=yes",
                 f"--input-ipc-server={sock}", "--no-terminal", str(target)],
                stdout=lf, stderr=lf)
        _save_ipc({"socket": sock, "pid": proc.pid, "project": str(project)})
        return {"ok": True, "backend": "mpv", "opened": str(target), "pid": proc.pid}
    resp = _ipc_send(["loadfile", str(target), "replace"])
    return {"ok": resp.get("ok"), "backend": "mpv", "opened": str(target),
            "mpv_response": resp.get("mpv_response"), "error": resp.get("error")}


def control(action: str, arg=None) -> dict:
    cap = capability()
    if cap["backend"] != "mpv":
        return {"ok": False, "error": "unsupported：未装 mpv，暂停/进度由系统播放器控制"}
    cmds = {
        "play": ["set_property", "pause", False],
        "resume": ["set_property", "pause", False],
        "pause": ["set_property", "pause", True],
        "stop": ["stop"],
        "clear": ["playlist-clear"],
    }
    if action == "seek":
        try:
            cmds["seek"] = ["seek", float(arg), "absolute"]
        except (TypeError, ValueError):
            return {"ok": False, "error": "seek 需要一个秒数参数"}
    if action not in cmds:
        return {"ok": False, "error": f"未知控制动作：{action}"}
    resp = _ipc_send(cmds[action])
    return {"ok": resp.get("ok"), "action": action,
            "mpv_response": resp.get("mpv_response"), "error": resp.get("error")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="成片预览时间线与播放器控制")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ap.add_argument("--json", action="store_true", help=argparse.SUPPRESS)
    tl = sub.add_parser("timeline", help="合成统一时间线预览")
    tl.add_argument("project")
    tl.add_argument("--write", action="store_true", help="写出 preview-timeline.json")
    sub.add_parser("capability", help="播放器后端能力（mpv / system）")
    op = sub.add_parser("open", help="打开预览（单播放器连续播放）")
    op.add_argument("project")
    op.add_argument("--file", help="preview.mp4 或 preview.next.mp4")
    ct = sub.add_parser("control", help="播放/暂停/继续/停止/进度/清空")
    ct.add_argument("action", choices=("play", "pause", "resume", "stop", "seek", "clear"))
    ct.add_argument("--arg", help="seek 的秒数")
    a = ap.parse_args(argv)
    if a.cmd == "timeline":
        doc = build_timeline(Path(a.project).expanduser().resolve(), write=a.write)
    elif a.cmd == "capability":
        doc = capability()
    elif a.cmd == "open":
        doc = open_preview(Path(a.project).expanduser().resolve(), a.file)
    else:
        doc = control(a.action, a.arg)
    return 0 if doc.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
