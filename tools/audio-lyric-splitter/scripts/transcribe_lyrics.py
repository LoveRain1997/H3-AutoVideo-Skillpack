#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
transcribe_lyrics.py — 没有逐句歌词 SRT 时，用本地 faster-whisper 识别歌词，生成标准 SRT 草稿。

链路：faster-whisper（本地推理，不上传）→ 逐段 start/end/text/avg_logprob
      → 写标准 SubRip SRT（供 cut_by_lyrics.py 使用）+ 一份 .asr.json 原始结果。

用法：
  python transcribe_lyrics.py --audio "song.mp3"
  python transcribe_lyrics.py --audio "song.mp3" --language zh --content-type singing --out "song.srt"
  # 语种：auto（默认，自动探测）/ zh（中文）/ en（英语）/ ja（日语）等 faster-whisper 支持的语言
  # 内容：singing（默认，唱歌）/ speech（念白）/ auto（不附加提示）

重要：唱歌（尤其古风/戏曲/慢板/强伴奏/和声）ASR 文字错误率高，间奏可能误识别出“啊”等拟声。
本脚本产出的是【草稿 SRT】，必须人工校对后再交给 cut_by_lyrics.py：
  1) 对照原词逐句改错字；2) 删掉间奏里的误识别短句；3) 核对每句起止边界与真实句读。
“不切词”依赖时间轴准确，未校对的 SRT 不得直接用于切割。
强伴奏识别过差时，先用 scripts/separate_voice.py 在本地 demucs 分离人声，再识别。
"""
import argparse
import json
import math
import os
import sys

LANG_MAP = {"zh": "zh", "cn": "zh", "cmn": "zh", "en": "en", "eng": "en", "auto": None}


def load_model(model_name, device, compute_type):
    try:
        from faster_whisper import WhisperModel
    except Exception as exc:
        sys.exit("未安装 faster-whisper。请先运行：pip install faster-whisper\n" + str(exc))
    return WhisperModel(model_name, device=device, compute_type=compute_type)


def prompt_for(content, language):
    if content != "singing":
        return None
    if language in (None, "zh"):
        return "歌词"
    if language == "ja":
        return "歌詞"
    return "lyrics"


def confidence_of(avg_logprob):
    if avg_logprob is None:
        return None
    try:
        value = math.exp(float(avg_logprob))
    except Exception:
        return None
    if not math.isfinite(value):
        return None
    return round(min(1.0, max(0.0, value)), 4)


def srt_t(t):
    total_ms = int(round(max(0.0, float(t)) * 1000))
    h = total_ms // 3600000
    m = (total_ms % 3600000) // 60000
    s = (total_ms % 60000) // 1000
    ms = total_ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_srt(subs):
    lines = []
    for i, s in enumerate(subs, 1):
        st, et = s.get("start_time", 0.0), s.get("end_time", 0.0)
        text = (s.get("subtitle_text") or "").strip()
        lines.append(str(i))
        lines.append(f"{srt_t(st)} --> {srt_t(et)}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def transcribe(audio, model_name, language, content, device, compute_type,
               beam_size, vad_filter, confidence):
    model = load_model(model_name, device, compute_type)
    lang = LANG_MAP.get(language.lower(), language.lower())
    segments, info = model.transcribe(
        audio,
        language=lang,
        beam_size=beam_size,
        vad_filter=vad_filter,
        condition_on_previous_text=False,
        word_timestamps=False,
        initial_prompt=prompt_for(content, lang) if lang else None,
    )

    subs = []
    for seg in segments:
        text = (seg.text or "").strip()
        if not text:
            continue
        item = {
            "start_time": round(float(seg.start), 3),
            "end_time": round(float(seg.end), 3),
            "subtitle_text": text,
        }
        if confidence:
            item["confidence"] = confidence_of(getattr(seg, "avg_logprob", None))
            no_speech = getattr(seg, "no_speech_prob", None)
            item["no_speech_prob"] = round(float(no_speech), 4) if no_speech is not None else None
        subs.append(item)

    subs.sort(key=lambda x: x["start_time"])
    duration = getattr(info, "duration", None)
    if duration is None and subs:
        duration = subs[-1]["end_time"]
    return subs, {
        "engine": "faster-whisper",
        "model": model_name,
        "device": device,
        "compute_type": compute_type,
        "language": getattr(info, "language", None),
        "language_probability": round(float(getattr(info, "language_probability", 0.0) or 0.0), 4),
        "duration": round(float(duration or 0.0), 3),
        "segments": subs,
    }


def main():
    ap = argparse.ArgumentParser(description="本地 faster-whisper 识别歌词，生成供切割使用的 SRT 草稿（必须人工校对）")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out", help="输出 SRT 路径（默认与音频同名 .srt）")
    ap.add_argument("--language", default="auto", help="auto | zh | en | ja ...")
    ap.add_argument("--content-type", dest="content", default="singing",
                    choices=["singing", "speech", "auto"], help="singing（默认）| speech | auto")
    ap.add_argument("--model", default="large-v3", help="faster-whisper 模型（默认 large-v3）")
    ap.add_argument("--device", default="cpu", help="cpu | cuda | auto")
    ap.add_argument("--compute-type", default="int8", help="int8 | float16 | float32")
    ap.add_argument("--beam-size", type=int, default=5)
    ap.add_argument("--vad-filter", action="store_true", help="启用 VAD；唱歌长音可能被截，默认关闭")
    ap.add_argument("--no-confidence", action="store_true", help="不返回置信度")
    args = ap.parse_args()

    if not os.path.exists(args.audio):
        sys.exit(f"找不到音频：{args.audio}")

    print("本地识别（faster-whisper）…")
    subs, raw = transcribe(
        os.path.abspath(args.audio), args.model, args.language, args.content,
        args.device, args.compute_type, args.beam_size, args.vad_filter,
        confidence=not args.no_confidence,
    )
    out_srt = args.out or (os.path.splitext(args.audio)[0] + ".srt")
    with open(out_srt, "w", encoding="utf-8") as f:
        f.write(to_srt(subs))
    raw_path = os.path.splitext(out_srt)[0] + ".asr.json"
    with open(raw_path, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)

    confs = [s.get("confidence") for s in subs if s.get("confidence") is not None]
    print(f"\n识别 {len(subs)} 句 -> {out_srt}")
    print("原始结果(含置信度) ->", raw_path)
    if confs:
        avg = sum(confs) / len(confs)
        low = [(i + 1, round(c, 2), s.get("subtitle_text", ""))
               for i, (c, s) in enumerate(zip(confs, subs)) if c < 0.5]
        print(f"平均置信度 {avg:.2f}；低置信(<0.5) {len(low)} 句")
        for n, c, t in low:
            print(f"  #{n:<2} {c}  {t}")
    print("\n注意：这是草稿 SRT。请逐句校对歌词文字、删除间奏误识别、核对起止边界后，")
    print("      再运行 cut_by_lyrics.py --srt 该文件 进行切割。")


if __name__ == "__main__":
    main()
