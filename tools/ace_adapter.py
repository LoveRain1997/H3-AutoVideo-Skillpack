"""ACE Music adapter: installed-version capability discovery and music-control mapping.

Capabilities are read from the installed CLI's own version/help output, never assumed
from vendor docs. A CLI flag only proves the interface exists; whether generated audio
actually follows submitted plan fields stays UNVERIFIED until measured on real output.

The adapter is model-facing only: it does not decide artistic intent, does not add
defaults for fields the music director left open, and does not run any model.
"""

import json
import math
import os
from pathlib import Path
import re
import subprocess

CONTROLS_SCHEMA = "ace-controls/v1"
PLAN_SCHEMA = "ace-plan-fields/v1"
PLAN_FIELDS = ("bpm", "caption", "duration", "keyscale", "language", "timesignature")
SUBMIT_ORDER = ("bpm", "keyscale", "timesignature", "language")
PRIORITIES = ("required", "preferred")
DEFAULT_PRIORITY = "preferred"

# Limits observed in the installed 0.3.2 package source (options.py / step15/pipeline.py):
# bpm 0.08..300; beats per bar 1..32 (only the numerator is consumed); language is a
# 2-3 letter code such as "zh" or "en".
BPM_MIN, BPM_MAX = 0.08, 300.0
BEATS_MIN, BEATS_MAX = 1, 32
METER_DENOMINATORS = (1, 2, 4, 8, 16, 32)

_CONTROL_BLOCKS = {
    "tempo": ("target_bpm", "bpm"),
    "tonality": ("target", "keyscale"),
    "meter": ("target", "timesignature"),
    "language": ("target", "language"),
}
_KEY = re.compile(r"^([A-Ga-g])([#b♯♭]|-?flat|-?sharp)?\s*(major|minor|maj|min)$", re.I)
_METER = re.compile(r"^(\d{1,2})\s*/\s*(\d{1,2})$")
_LANG = re.compile(r"^[a-z]{2,3}$")
_VERSION = re.compile(r"(\d+\.\d+(?:\.\d+)?)")
_ACCIDENTAL = {
    "": "", "b": "♭", "♭": "♭", "-flat": "♭", "flat": "♭",
    "#": "♯", "♯": "♯", "-sharp": "♯", "sharp": "♯",
}


def executable(base):
    base = Path(base)
    for name in ("acemusic.exe", "acemusic"):
        candidate = base / "bin" / name
        if candidate.is_file():
            return candidate
    return base / "bin" / ("acemusic.exe" if os.name == "nt" else "acemusic")


def _help(exe, args):
    proc = subprocess.run(
        [str(exe), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        env=dict(os.environ, HF_HUB_OFFLINE="1"),
    )
    return (proc.stdout or "") + "\n" + (proc.stderr or "")


def _flags(text):
    return set(re.findall(r"--([a-z][a-z0-9-]*)", text))


def discover(base):
    """Report the installed ACE CLI's control interfaces with their evidence."""
    exe = executable(base)
    report = {
        "schema": CONTROLS_SCHEMA,
        "executable": str(exe),
        "version": None,
        "controls": {},
        "verification": {
            "plan_fields_enforced": "UNVERIFIED",
            "note": "CLI 帮助只证明接口存在；字段是否被生成结果遵循必须先做真实生成并实测音频，不能由帮助文本推断。",
        },
    }
    if not exe.is_file():
        report["error"] = "ACE 可执行文件不存在"
        for name in ("plan", "abc", "score", "cover", "retake", "score_output", "whole_song"):
            report["controls"][name] = {"supported": False, "evidence": "可执行文件不存在"}
        return report
    try:
        version_text = _help(exe, ["--version"]).strip()
        run_help = _help(exe, ["run", "--help"])
        plan_help = _help(exe, ["plan", "--help"])
        retake_help = _help(exe, ["retake", "--help"])
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        report["error"] = f"能力探测失败：{type(exc).__name__}: {exc}"
        for name in ("plan", "abc", "score", "cover", "retake", "score_output", "whole_song"):
            report["controls"][name] = {"supported": False, "evidence": report["error"]}
        return report
    found = _VERSION.search(version_text)
    report["version"] = found.group(1) if found else None

    run_flags = _flags(run_help)
    plan_fields = []
    fields_line = re.search(r"Fields:\s*([A-Za-z0-9_,\s]+)", plan_help)
    if fields_line:
        plan_fields = [f.strip() for f in fields_line.group(1).split(",") if f.strip()]

    def flag_control(name, flags, source):
        present = [f for f in flags if f in run_flags]
        return {
            "supported": bool(present),
            "evidence": f"installed CLI `{source}` lists " + ", ".join("--" + f for f in present)
            if present else f"installed CLI `{source}` has no " + " / ".join("--" + f for f in flags),
        }

    report["controls"] = {
        "plan": {
            "supported": "plan" in run_flags and bool(plan_fields),
            "evidence": "installed CLI `run --help` lists --plan; `plan --help` fields: "
            + (", ".join(plan_fields) if plan_fields else "未列出"),
            "fields": plan_fields,
        },
        "abc": flag_control("abc", ("abc",), "run --help"),
        "score": flag_control("score", ("score",), "run --help"),
        "cover": flag_control("cover", ("cover",), "run --help"),
        "score_output": flag_control("score_output", ("score-output",), "run --help"),
        "whole_song": flag_control("whole_song", ("whole-song",), "run --help"),
        "retake": {
            "supported": "at" in _flags(retake_help),
            "evidence": "installed CLI `retake --help` lists --at"
            if "at" in _flags(retake_help)
            else "installed CLI `retake --help` has no --at",
        },
    }
    return report


def normalize_bpm(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("目标 BPM 必须是数字")
    number = float(value)
    if not math.isfinite(number) or not BPM_MIN <= number <= BPM_MAX:
        raise ValueError(f"目标 BPM 超出已安装 ACE 接受范围 {BPM_MIN}..{BPM_MAX}")
    return int(number) if number.is_integer() else round(number, 3)


def normalize_tonality(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("调性需要写成字符串，例如 E-flat major 或 F# minor")
    match = _KEY.match(value.strip())
    if not match:
        raise ValueError(f"无法识别的调性写法 {value!r}（需要根音 + 可选升降号 + major/minor）")
    root, accidental, mode = match.group(1).upper(), match.group(2) or "", match.group(3).lower()
    accidental = _ACCIDENTAL.get(accidental.lower() if accidental else "", accidental)
    return f"{root}{accidental} {'minor' if mode in ('minor', 'min') else 'major'}"


def normalize_meter(value):
    if not isinstance(value, str):
        raise ValueError("拍号需要写成字符串，例如 4/4")
    match = _METER.match(value.strip())
    if not match:
        raise ValueError(f"无法识别的拍号写法 {value!r}（需要 N/D，例如 4/4）")
    beats, unit = int(match.group(1)), int(match.group(2))
    if not BEATS_MIN <= beats <= BEATS_MAX:
        raise ValueError(f"拍号每小节拍数需在 {BEATS_MIN}..{BEATS_MAX} 之间")
    if unit not in METER_DENOMINATORS:
        raise ValueError("拍号分母需是 1/2/4/8/16/32")
    # Installed ACE consumes only the numerator before "/" as timesignature.
    return str(beats)


def normalize_language(value):
    if not isinstance(value, str) or not _LANG.fullmatch(value.strip().lower()):
        raise ValueError("语言需是 2–3 位小写代码，例如 zh、ja、en")
    return value.strip().lower()


def _priority(value, where):
    if value is None:
        return DEFAULT_PRIORITY
    if value not in PRIORITIES:
        raise ValueError(f"{where}.priority 只能是 required 或 preferred")
    return value


def map_control(control):
    """Map a model-agnostic music control intent onto ACE plan fields.

    Unspecified blocks stay unspecified: no default bpm, key or meter is ever added.
    """
    if not isinstance(control, dict):
        raise ValueError("music_control 需要 JSON 对象")
    unknown = sorted(set(control) - set(_CONTROL_BLOCKS))
    if unknown:
        raise ValueError(f"music_control 含未知字段：{', '.join(unknown)}")
    normalizers = {
        "bpm": normalize_bpm,
        "keyscale": normalize_tonality,
        "timesignature": normalize_meter,
        "language": normalize_language,
    }
    fields, priorities, intent = {}, {}, {}
    for block, (target_key, ac_key) in _CONTROL_BLOCKS.items():
        raw = control.get(block)
        if raw is None:
            continue
        if not isinstance(raw, dict):
            raise ValueError(f"music_control.{block} 需要对象")
        extra = sorted(set(raw) - {target_key, "priority"})
        if extra:
            raise ValueError(f"music_control.{block} 含未知字段：{', '.join(extra)}")
        target = raw.get(target_key)
        if target is None:
            raise ValueError(
                f"music_control.{block}.{target_key} 缺失（不想控制该字段请整个省略 {block}）"
            )
        priority = _priority(raw.get("priority"), f"music_control.{block}")
        fields[ac_key] = normalizers[ac_key](target)
        priorities[ac_key] = priority
        intent[block] = {target_key: target, "priority": priority}
    if not fields:
        raise ValueError("music_control 未给出任何控制字段（tempo / tonality / meter / language）")
    return {
        "schema": PLAN_SCHEMA,
        "fields": {k: fields[k] for k in SUBMIT_ORDER if k in fields},
        "priorities": {k: priorities[k] for k in SUBMIT_ORDER if k in priorities},
        "intent": intent,
        "unspecified": [k for k in SUBMIT_ORDER if k not in fields],
    }


def plan_text(mapped):
    """Render the submitted fields as the ACE `key: value` plan file."""
    fields = mapped["fields"]
    lines = [
        "# ACE plan fields submitted by H3 music director (adapter ace_plan/v1).",
        "# Unlisted fields are left to the model; do not add defaults here.",
    ]
    for key in SUBMIT_ORDER:
        if key in fields:
            lines.append(f"{key}: {fields[key]}")
    return "\n".join(lines) + "\n"


def control_from_document(document, where="控制文件"):
    """Return the raw music_control block from a plan/request document."""
    if not isinstance(document, dict) or "music_control" not in document:
        raise ValueError(f"{where} 需要包含 music_control")
    return document["music_control"]


def control_from_file(path):
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"控制文件不是有效 JSON：{exc}") from exc
    return control_from_document(document, str(path))