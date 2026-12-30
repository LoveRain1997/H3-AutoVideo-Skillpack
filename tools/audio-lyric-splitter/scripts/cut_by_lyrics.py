#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cut_by_lyrics.py — 歌词感知的音乐分段切割（为 H3/AI 视频多段生成准备片段）

默认按 ComfyUI 的 10–15s 切；Tela 项目用 --engine tela，默认上限 27.125s
（Tela single_pass 651 帧/24fps）。更长的同一不中断镜头应由生成层
render_strategy=windowed_long_video 分窗，而不是把音频硬切成多个短段。

核心保证：切点绝不进入任何唱句发声区间内部；每段时长受限；切点尽量落在节拍/句间气口。
输入：一个音频 + 一个逐句歌词 SRT（标准 SubRip：序号 / HH:MM:SS,mmm --> HH:MM:SS,mmm / 歌词）。

用法：
  # 1) 先看方案（不切文件）。BPM 自动分析，也可手动锁定：
  python cut_by_lyrics.py --audio "song.mp3" --srt "song.srt" --outdir out --plan
  python cut_by_lyrics.py --audio "song.mp3" --srt "song.srt" --outdir out --plan --bpm 60.75

  # 2) 实际切割 + 写 cuts_manifest.json（含段内节奏点 beats 与唱句 lyric_events）：
  python cut_by_lyrics.py --audio "song.mp3" --srt "song.srt" --outdir out

  # 3) 切割并打包 zip：
  python cut_by_lyrics.py --audio "song.mp3" --srt "song.srt" --outdir out --title "歌名"

BPM 来源优先级：--bpm/--first-beat 显式参数 > --analysis JSON > 自动分析（调用同目录 analyze_audio.py）。
"""
import hashlib, tempfile
import argparse, json, os, re, shutil, subprocess, sys, zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

EPS = 0.08
# 可选：PATH 找不到 ffmpeg 时，可在此追加 ffmpeg 绝对路径作为兜底
# （ffprobe 需与之同目录，脚本会按文件名自动推导）；列表可留空
FFMPEG_FALLBACK = []

# ----------------------------- 外部工具 -----------------------------
def find_exe(name):
    p = shutil.which(name)
    if p: return p
    for c in FFMPEG_FALLBACK:
        if os.path.exists(c):
            return c if name == "ffmpeg" else c.replace("ffmpeg.exe", "ffprobe.exe")
    return None

def probe_duration(fp, src):
    r = subprocess.run([fp, "-v", "error", "-show_entries", "format=duration",
                        "-of", "json", str(src)], capture_output=True, text=True, encoding="utf-8")
    return float(json.loads(r.stdout)["format"]["duration"])

# ----------------------------- SRT 解析 -----------------------------
_TC = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")
_TAG = re.compile(r"<[^>]+>|\{[^}]*\}")
_CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

def _tc(g):
    g = list(map(int, g))
    return (g[0]*3600 + g[1]*60 + g[2] + g[3]/1000.0,
            g[4]*3600 + g[5]*60 + g[6] + g[7]/1000.0)

def parse_srt(path):
    raw = None
    for enc in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
        try:
            with open(path, "r", encoding=enc) as f:
                raw = f.read(); break
        except (UnicodeDecodeError, OSError):
            continue
    if raw is None:
        sys.exit(f"无法读取 SRT：{path}")
    out = []
    for block in re.split(r"\r?\n\r?\n+", raw.strip()):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        ti = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if ti is None:
            continue
        m = _TC.search(lines[ti])
        if not m:
            continue
        s, e = _tc(m.groups())
        body = [_TAG.sub("", ln).strip() for ln in lines[ti+1:]]
        body = [b for b in body if b]
        if not body:
            text = ""
        else:
            joined = "".join(body) if _CJK.search("".join(body)) else " ".join(body)
            text = joined.strip()
        if e > s:
            out.append((round(s, 3), round(e, 3), text))
    out.sort(key=lambda x: x[0])
    if not out:
        sys.exit("SRT 未解析出任何唱句，请检查格式。")
    return out

# ----------------------------- 切割算法 -----------------------------
class Cutter:
    def __init__(self, lyrics, T, bpm, first_beat, min_seg=10.0, max_seg=15.0,
                 target=12.5, guard=0.06, gap_step=0.02):
        self.lyrics = lyrics
        self.IV = sorted((s, e) for s, e, _ in lyrics)
        self.T = T
        self.bpm = bpm; self.beat = 60.0 / bpm; self.bar = 4 * self.beat
        self.fb = first_beat
        self.min_seg, self.max_seg, self.target = min_seg, max_seg, target
        self.guard, self.gap_step = guard, gap_step
        self.OCC = self._merge_occ()

    def inside_any(self, t):
        return any(s < t < e for s, e in self.IV)
    def legal(self, t):
        return not self.inside_any(t)

    def _merge_occ(self):
        out = []
        for s, e in self.IV:
            if out and s <= out[-1][1] + 1e-6:
                out[-1][1] = max(out[-1][1], e)
            else:
                out.append([s, e])
        return [(s, e) for s, e in out]

    def _beat_pref(self, t):
        k = (t - self.fb) / self.beat; kf = round(k)
        if kf < 0: return 0.0
        d = abs(t - (self.fb + kf * self.beat))
        if d > 0.08: return 0.0
        return 1.5 if kf % 4 == 0 else 0.6

    def _build_candidates(self):
        IV, T = self.IV, self.T
        junc = set()
        for i in range(len(IV) - 1):
            if IV[i+1][0] - IV[i][1] < 0.15:
                junc.add(round(IV[i][1], 3))
        gaps = [(0.0, T)] if not self.OCC else [(0.0, self.OCC[0][0])] + \
               [(self.OCC[i][1], self.OCC[i+1][0]) for i in range(len(self.OCC) - 1)] + \
               [(self.OCC[-1][1], T)]

        def safe(t):
            if not self.legal(t): return False
            if t <= 1e-6 or t >= T - 1e-6: return True
            if any(abs(t - jx) < 0.02 for jx in junc): return True
            for a, b in gaps:
                if a - 1e-9 <= t <= b + 1e-9:
                    if a == 0.0: return t <= b - self.guard
                    if b == T:    return t >= a + self.guard
                    if b - a >= 0.15:
                        return t >= a + self.guard and t <= b - self.guard
                    return False
            return False

        c = {0.0, round(T, 3)}
        k = 0
        while True:
            t = self.fb + k * self.beat
            if t >= T - 0.2: break
            if t > 0.3 and safe(t): c.add(round(t, 3))
            k += 1
        for jx in junc:
            if 0.0 < jx < T and safe(jx): c.add(jx)
        for a, b in gaps:
            if a == 0.0: lo, hi = 0.0, b - self.guard
            elif b == T: lo, hi = a + self.guard, T
            else:
                if b - a < 0.15: continue
                lo, hi = a + self.guard, b - self.guard
            if hi >= -1e-9:
                t = lo
                while t <= hi + 1e-9:
                    if safe(t): c.add(round(t, 3))
                    t += self.gap_step
        return sorted(c)

    def plan(self):
        c = self._build_candidates(); n = len(c); INF = float("inf")
        dp = [INF] * n; pv = [-1] * n; dp[0] = 0
        for i in range(1, n):
            bi = self._beat_pref(c[i])
            for j in range(i):
                L = c[i] - c[j]
                if L < self.min_seg - EPS or L > self.max_seg + EPS or dp[j] == INF:
                    continue
                cost = dp[j] + (L - self.target) ** 2 - bi
                if cost < dp[i]:
                    dp[i], pv[i] = cost, j
        if dp[n-1] == INF:
            raise RuntimeError("约束下无解：可适当放宽 --min/--max，或检查 SRT 时间轴。")
        idx = n - 1; ends = []
        while idx > 0:
            ends.append(idx); idx = pv[idx]
        ends.reverse()
        bd = [0] + [c[i] for i in ends]
        rows = []
        for i in range(len(bd) - 1):
            a, b = bd[i], bd[i+1]
            rows.append(dict(seg=i+1, start=round(a, 3), end=round(b, 3),
                             length=round(b - a, 3), cut=self.inside_any(b)))
        return rows

    def accent(self, k):
        if k % 8 == 0: return "phrase"    # 8拍/2小节 乐句强拍
        if k % 4 == 0: return "downbeat" # 4拍 小节强拍
        if k % 2 == 0: return "onbeat"   # 正拍
        return "offbeat"                  # 弱拍/反拍

    def beats_in_segment(self, a, b):
        out = []
        k0 = int(round((a - self.fb) / self.beat)) - 2
        k1 = int(round((b - self.fb) / self.beat)) + 2
        for k in range(k0, k1 + 1):
            t = self.fb + k * self.beat
            if a - 1e-9 <= t <= b + 1e-9:
                out.append({"local": round(t - a, 3), "global": round(t, 3),
                            "k": k, "accent": self.accent(k)})
        return out

# ----------------------------- 切割/命名/打包 -----------------------------
def hms(t):
    m = int(t // 60); return f"{m:02d}m{t - m*60:05.2f}s".replace(".", "p")

def cut_one(ff, src, s, e, out, bitrate="192k"):
    r = subprocess.run([ff, "-y", "-v", "error", "-i", str(src), "-ss", f"{s:.3f}",
                        "-to", f"{e:.3f}", "-c:a", "libmp3lame", "-b:a", bitrate,
                        "-map_metadata", "-1", str(out)],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode: raise RuntimeError(r.stderr[-500:])


def cut_wav_exact(ff, src, start_sample, end_sample, sample_rate, out):
    """Cut a PCM track on the exact same sample grid for delivery and driver audio."""
    af = (f"aresample={sample_rate}:first_pts=0,"
          f"atrim=start_sample={int(start_sample)}:end_sample={int(end_sample)},"
          "asetpts=PTS-STARTPTS")
    r = subprocess.run([ff, "-y", "-v", "error", "-i", str(src), "-vn", "-map", "0:a:0",
                        "-af", af, "-ar", str(int(sample_rate)), "-ac", "2",
                        "-c:a", "pcm_s16le", "-map_metadata", "-1", str(out)],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode: raise RuntimeError(r.stderr[-500:])

def verify(fp, outdir, rows, lyrics, T, min_seg, max_seg):
    segs = [(r["start"], r["end"]) for r in rows]
    problems = []
    measured = []
    for r in rows:
        f = os.path.join(outdir, r["file"])
        d = probe_duration(fp, f); measured.append(d)
        if not (min_seg - 0.15 <= d <= max_seg + 0.15):
            problems.append(f"seg{r['seg']} 实测 {d:.3f}s 越界[{min_seg},{max_seg}]")
    split = [i + 1 for i, (s, e) in enumerate(sorted((s, e) for s, e, _ in lyrics))
             if not any(a <= s + 1e-6 and e <= b + 1e-6 for a, b in segs)]
    if split: problems.append("被切开的唱句: " + ",".join(map(str, split)))
    incut = [round(r["end"], 3) for r in rows[:-1] if r["cut"]]
    if incut: problems.append("切点进入唱词内部: " + ",".join(map(str, incut)))
    return dict(measured=[round(x, 3) for x in measured],
                total=round(sum(measured), 3), problems=problems, split=split)

def file_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def cached_cut(ff, src, row, outdir, bitrate, source_hash, previous):
    target = outdir / row["file"]
    key = [source_hash, row["start"], row["end"], bitrate, "mp3-lame/v1"]
    old = previous.get(target.name, {})
    hit = (old.get("cut_key") == key and target.is_file() and not target.is_symlink()
           and old.get("audio_sha256") == file_digest(target))
    if not hit:
        with tempfile.TemporaryDirectory(dir=outdir) as scratch:
            staged = Path(scratch) / target.name
            cut_one(ff, src, row["start"], row["end"], staged, bitrate)
            staged.replace(target)
    row.update(cut_key=key, audio_sha256=old["audio_sha256"] if hit else file_digest(target))
    return hit


def cached_cut_exact(ff, src, name, start_sample, end_sample, sample_rate, outdir,
                     source_hash, previous):
    target = outdir / name
    key = [source_hash, int(start_sample), int(end_sample), int(sample_rate), "wav-s16-exact/v1"]
    old = previous.get(name, {})
    hit = (old.get("cut_key") == key and target.is_file() and not target.is_symlink()
           and old.get("track_sha256") == file_digest(target))
    if not hit:
        with tempfile.TemporaryDirectory(dir=outdir) as scratch:
            staged = Path(scratch) / target.name
            cut_wav_exact(ff, src, start_sample, end_sample, sample_rate, staged)
            staged.replace(target)
    return hit, (old["track_sha256"] if hit else file_digest(target))


def wav_frames(path):
    import wave
    with wave.open(str(path), "rb") as w:
        return w.getnframes(), w.getframerate(), w.getnchannels()


def main():
    ap = argparse.ArgumentParser(description="歌词感知音乐分段（切点不进唱词；默认 ComfyUI 10-15s，Tela 10-27.125s）")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--driver-role", choices=("vocals", "instrumental", "rhythm"),
                    help="声明驱动轨用途，纯舞可用已对齐伴奏或节奏轨。未声明时不推断内容")
    ap.add_argument("--driver-audio",
                    help="可选：独立驱动音频（如本地 Demucs 人声干声）。给出后同时按同一采样网格切出 "
                         "PCM WAV 成片音轨 *_mix.wav 与驱动轨 *_角色.wav，写入 audio_driver_file 等字段")
    ap.add_argument("--sample-rate", type=int, default=48000,
                    help="--driver-audio 模式的采样率（默认 48000）")
    voice = ap.add_mutually_exclusive_group(required=True)
    voice.add_argument("--srt", help="已校准唱句时间轴")
    voice.add_argument("--instrumental", action="store_true", help="明确为无唱词母带，按节拍规划，不生成歌词")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--analysis", help="analyze_audio.py 产出的 JSON")
    ap.add_argument("--bpm", type=float, help="手动锁定 BPM（慢板常需在半速/加倍间定夺）")
    ap.add_argument("--first-beat", type=float, dest="first_beat", help="首拍时间(秒)")
    ap.add_argument("--engine", choices=["comfyui", "tela"], default="comfyui",
                    help="分段上限所属引擎；tela 默认 --max 27.125")
    ap.add_argument("--min", dest="min_seg", type=float, default=10.0)
    ap.add_argument("--max", dest="max_seg", type=float, default=None,
                    help="缺省：comfyui 15.0，tela 27.125")
    ap.add_argument("--target", dest="target", type=float, default=None,
                    help="缺省取 (--min + --max) / 2")
    ap.add_argument("--guard", type=float, default=0.06)
    ap.add_argument("--gap-step", dest="gap_step", type=float, default=0.02)
    ap.add_argument("--bitrate", default="192k")
    ap.add_argument("--plan", action="store_true", help="只输出方案与校验，不切割")
    ap.add_argument("--zip", dest="zip_path", help="切割后打包到该 zip 路径")
    ap.add_argument("--title", help="用于自动命名 zip（与 --zip 二选一）")
    args = ap.parse_args()

    for p, label in ((args.audio, "音频"), (args.srt, "SRT")):
        if p is not None and not os.path.exists(p): sys.exit(f"找不到{label}：{p}")
    if args.driver_role and not args.driver_audio:
        ap.error("--driver-role requires --driver-audio")
    if args.driver_audio and not os.path.exists(args.driver_audio):
        sys.exit(f"找不到独立驱动音频：{args.driver_audio}")
    if args.sample_rate <= 0:
        sys.exit("--sample-rate 必须为正整数")

    lyrics = [] if args.instrumental else parse_srt(args.srt)
    ff, fp = find_exe("ffmpeg"), find_exe("ffprobe")
    if not ff or not fp:
        sys.exit("未找到 ffmpeg/ffprobe，请安装并加入 PATH。")
    T = probe_duration(fp, args.audio)

    info = None
    if args.bpm is None or args.first_beat is None or args.analysis:
        try:
            from analyze_audio import measured_facts
            info, reused = measured_facts(args.audio, existing=args.analysis)
            print(("复用实测" if reused else "重新分析") + f" BPM {info['bpm']:.2f}")
        except (ImportError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as ex:
            if args.bpm is None or args.first_beat is None:
                sys.exit(f"自动分析失败({ex})。修复依赖，或明确指定 --bpm 与 --first-beat。")
            print(f"起音提取不可用({ex})，只使用手动拍网。", file=sys.stderr)
    bpm = args.bpm if args.bpm is not None else info["bpm"]
    fb = args.first_beat if args.first_beat is not None else info["first_downbeat_sec"]

    max_seg = args.max_seg if args.max_seg is not None else (
        27.125 if args.engine == "tela" else 15.0)
    target = args.target if args.target is not None else (args.min_seg + max_seg) / 2
    if max_seg <= args.min_seg:
        sys.exit(f"--max {max_seg:g} 必须大于 --min {args.min_seg:g}")

    cu = Cutter(lyrics, T, bpm, fb, args.min_seg, max_seg, target,
                args.guard, args.gap_step)
    rows = cu.plan()
    print(f"\n总时长 {T:.3f}s | BPM {bpm:.2f} beat {cu.beat:.3f}s bar {cu.bar:.3f}s 首拍 {fb:.3f}s "
          f"| 唱句 {len(lyrics)} 合并演唱区 {len(cu.OCC)} | 共 {len(rows)} 段\n")
    for r in rows:
        flag = "  <==切点进入唱句内部!" if r["cut"] else ""
        print(f"{r['seg']:>2} {r['start']:>8.3f} {r['end']:>8.3f} {r['length']:>6.3f}{flag}")
    in_range = all(args.min_seg - EPS <= r["length"] <= max_seg + EPS for r in rows)
    print(f"\n全部∈[{args.min_seg:g},{max_seg:g}]={in_range}; "
          f"进入唱词的切点={sum(r['cut'] for r in rows)}; 合计 {sum(r['length'] for r in rows):.3f}/原 {T:.3f}")
    bd = [0] + [r["end"] for r in rows]
    split = [i+1 for i, (s, e) in enumerate(cu.IV)
             if not any(a <= s + 1e-6 and e <= b + 1e-6 for a, b in zip(bd, bd[1:]))]
    print("被切开的唱句:", split if split else f"无 —— {len(cu.IV)} 句全部完整落在单段内")
    if args.plan:
        return

    outdir = Path(args.outdir); outdir.mkdir(parents=True, exist_ok=True)
    manifest_path = outdir / "cuts_manifest.json"
    try:
        cached = json.loads(manifest_path.read_text(encoding="utf-8-sig"))["segments"]
        previous = {s["file"]: s for s in cached}
        for row in cached:
            for name, field, digest in (("file", "mix_cut_key", "audio_sha256"),
                                        ("audio_driver_file", "driver_cut_key", "audio_driver_sha256")):
                if row.get(field) and row.get(name) and row.get(digest):
                    previous[row[name]] = {"cut_key": row[field], "track_sha256": row[digest]}
    except (OSError, ValueError, KeyError, TypeError):
        previous = {}
    source_hash = file_digest(args.audio)
    if info and info.get("source_sha256") != source_hash:
        sys.exit("源音频在测量后改变，请重新分析。")
    driver_hash = file_digest(args.driver_audio) if args.driver_audio else None
    # Keep optional CTC positions with their exact lyric occurrence across exports.
    positions = {}
    alignment = Path(args.srt).with_suffix(".align.json") if args.srt else None
    if alignment and alignment.is_file():
        for item in json.loads(alignment.read_text(encoding="utf-8-sig"))["rows"]:
            if item.get("chars") and item.get("start") is not None and item.get("end") is not None:
                positions[(item["text"], round(item["start"], 3), round(item["end"], 3))] = item["chars"]
    segs = []
    for r in rows:
        a, b = r["start"], r["end"]
        if args.driver_audio:
            sr = int(args.sample_rate)
            start_sample, end_sample = int(round(a * sr)), int(round(b * sr))
            base = f"seg{r['seg']:02d}_{hms(a)}-{hms(b)}"
            suffix = args.driver_role or "vocals"
            mix_nm, voc_nm = base + "_mix.wav", f"{base}_{suffix}.wav"
            r["file"] = mix_nm
            r.update(start_sample=start_sample, end_sample=end_sample,
                     samples=end_sample - start_sample, sample_rate=sr)
            reused_mix, mix_sha = cached_cut_exact(
                ff, args.audio, mix_nm, start_sample, end_sample, sr, outdir, source_hash, previous)
            reused_voc, voc_sha = cached_cut_exact(
                ff, args.driver_audio, voc_nm, start_sample, end_sample, sr, outdir,
                driver_hash, previous)
            r.update(audio_sha256=mix_sha, audio_driver_file=voc_nm,
                     mix_cut_key=[source_hash, start_sample, end_sample, sr, "wav-s16-exact/v1"],
                     driver_cut_key=[driver_hash, start_sample, end_sample, sr, "wav-s16-exact/v1"],
                     audio_driver_sha256=voc_sha,
                     audio_driver_start_sample=start_sample,
                     audio_driver_samples=end_sample - start_sample)
            reused = reused_mix and reused_voc
            print("已复用" if reused else "已生成", mix_nm, "+", voc_nm)
        else:
            nm = f"seg{r['seg']:02d}_{hms(a)}-{hms(b)}.mp3"
            r["file"] = nm
            reused = cached_cut(ff, args.audio, r, outdir, args.bitrate, source_hash, previous)
            print("已复用" if reused else "已生成", nm)
        ev = [{"text": tx, "local_start": round(s - a, 3), "local_end": round(e - a, 3),
               "global_start": round(s, 3), "global_end": round(e, 3)}
              for s, e, tx in lyrics if a - 1e-6 <= s and e <= b + 1e-6]
        for event in ev:
            chars = positions.get((event["text"], event["global_start"], event["global_end"]))
            if chars:
                event["chars"] = chars
        if info and "onset_candidates" in info:
            r["onset_candidates"] = [
                {"local": round(o["time_s"] - a, 4), "strength": o["strength"]}
                for o in info["onset_candidates"] if a <= o["time_s"] < b]
        segs.append({**r,
                     "lyrics": [x["text"] for x in ev],
                     "lyric_events": ev,
                     "beats": cu.beats_in_segment(a, b)})

    meta = {"source": os.path.basename(args.audio), "source_sha256": source_hash, "srt": os.path.basename(args.srt) if args.srt else None,
            "bpm": bpm, "beat_sec": round(cu.beat, 4), "bar_sec": round(cu.bar, 4),
            "phrase_sec": round(8 * cu.beat, 4), "first_downbeat_sec": fb,
            "min_sec": args.min_seg, "max_sec": max_seg, "target_sec": target,
            "total_duration": round(T, 3), "segment_count": len(segs),
            "accent_legend": {
                "phrase": f"乐句强拍 k%8==0（每8拍/2小节，约{8*cu.beat:.2f}s）",
                "downbeat": f"小节强拍 k%4==0（约{4*cu.beat:.2f}s）",
                "onbeat": f"正拍 k%2==0（约{2*cu.beat:.2f}s）",
                "offbeat": f"弱拍/反拍（每{cu.beat:.2f}s）"},
            "note": "beats 是推算网格，accent 是周期假设。onset_candidates 是混音起音候选，不识别鼓种。local 为段内秒，global 为原曲时间。"}
    if args.driver_audio:
        exact_problems = []
        for row in segs:
            if row["file"].endswith(".wav"):
                try:
                    mf, mr, _ = wav_frames(outdir / row["file"])
                    vf, vr, _ = wav_frames(outdir / row["audio_driver_file"])
                except Exception as exc:
                    exact_problems.append(f"seg{row['seg']} 无法读取 WAV：{exc}")
                    continue
                if mr != args.sample_rate or vr != args.sample_rate:
                    exact_problems.append(f"seg{row['seg']} 采样率不一致：{mr}/{vr}")
                if mf != row["samples"] or vf != row["samples"]:
                    exact_problems.append(f"seg{row['seg']} 采样数不一致：{mf}/{vf}，期望 {row['samples']}")
        if exact_problems:
            sys.exit("双音轨采样级校验失败：" + "；".join(exact_problems[:8]))
        meta.update({"driver_role": args.driver_role or "unspecified", "driver_source": os.path.basename(args.driver_audio),
                     "driver_sha256": driver_hash, "sample_rate": int(args.sample_rate),
                     "track_format": "pcm_s16le wav sample-exact dual-track"})
    manifest = {"meta": meta, "segments": segs}
    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2)
    with tempfile.TemporaryDirectory(dir=outdir) as scratch:
        staged = Path(scratch) / manifest_path.name
        staged.write_text(manifest_text, encoding="utf-8")
        staged.replace(manifest_path)
    # H3 工程按 task/audio_cuts 输出切片时，同一份 manifest 登记到正式门禁读取的
    # task/cuts_manifest.json；通用 --outdir 保持只写 outdir/cuts_manifest.json。
    canonical = None
    if outdir.name == "audio_cuts" and outdir.parent.name == "task":
        canonical = outdir.parent / "cuts_manifest.json"
        with tempfile.TemporaryDirectory(dir=canonical.parent) as scratch:
            staged = Path(scratch) / canonical.name
            staged.write_text(manifest_text, encoding="utf-8")
            staged.replace(canonical)
        print(f"已登记 {canonical}")

    rep = verify(fp, outdir, rows, lyrics, T, args.min_seg, max_seg)
    print("\n=== ffprobe 独立校验 ===")
    print("实测段长:", rep["measured"])
    print(f"求和 {rep['total']:.3f}/原 {T:.3f}")
    if rep["problems"]:
        print("发现问题:")
        for x in rep["problems"]: print("  -", x)
    else:
        print("全部通过：无越界、无切词、唱句完整。")

    zip_path = args.zip_path
    if not zip_path and args.title:
        zip_path = str(outdir.parent / f"{args.title}_H3分段_{len(segs)}段_不切歌词.zip")
    if zip_path:
        files = [manifest_path] + [outdir / row[k] for row in segs
                                   for k in ("file", "audio_driver_file") if row.get(k)]
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for p in files: z.write(p, p.name)
        print("已打包", zip_path, f"({len(files)} 个文件)")

    sys.exit(1 if rep["problems"] else 0)

if __name__ == "__main__":
    main()
