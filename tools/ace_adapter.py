"""ACE Music adapter: installed-version capability discovery and music-control mapping.

Capabilities are read from the installed CLI's own version/help output, never assumed
from vendor docs. A CLI flag only proves the interface exists (DISCOVERED) and that this
adapter integrates it (INTEGRATED); whether generated audio actually follows a control
(EXECUTION_VERIFIED / CONTROL_OBSERVED / CONTROL_VERIFIED) stays UNVERIFIED until measured
on real output.

The adapter is model-facing only: it does not decide artistic intent, does not add
defaults for fields the music director left open, and does not run any model.
"""

import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess

CONTROLS_SCHEMA = "ace-controls/v1"
PLAN_SCHEMA = "ace-plan-fields/v1"
PLAN_FIELDS = ("bpm", "caption", "duration", "keyscale", "language", "timesignature")
PLAN_SUBMIT_ORDER = ("bpm", "keyscale", "timesignature", "language")
SUBMIT_ORDER = PLAN_SUBMIT_ORDER
PRIORITIES = ("required", "preferred")
DEFAULT_PRIORITY = "preferred"
SCORE_FORMATS = ("abc", "midi", "musicxml")

# Limits observed in the installed package source (options.py / step15/pipeline.py; checked on
# 0.3.2 and 0.4.3): bpm 0.08..300; beats per bar 1..32 (only the numerator is consumed);
# language is a 2-3 letter code such as "zh" or "en".
BPM_MIN, BPM_MAX = 0.08, 300.0
BEATS_MIN, BEATS_MAX = 1, 32
METER_DENOMINATORS = (1, 2, 4, 8, 16, 32)

_CONTROL_BLOCKS = {
    "tempo": ("target_bpm", "bpm"),
    "tonality": ("target", "keyscale"),
    "meter": ("target", "timesignature"),
    "language": ("target", "language"),
}
_OTHER_BLOCKS = ("score", "write_score", "score_output", "reference_audio", "whole_song", "plan_caption")
# Installed options.py limits: plan_caption is whitespace-collapsed, <=2048 chars, must not be
# a placeholder (N/A etc.) and must not contain model markers such as </think>.
PLAN_CAPTION_MAX = 2048
_PLAN_CAPTION_PLACEHOLDERS = {"n/a", "none", "null"}
_PLAN_CAPTION_MARKERS = re.compile(r"</?think>|<\|[^|]*\|>")
_KEY = re.compile(r"^([A-Ga-g])([#b♯♭]|-?flat|-?sharp)?\s*(major|minor|maj|min)$", re.I)
_METER = re.compile(r"^(\d{1,2})\s*/\s*(\d{1,2})$")
_LANG = re.compile(r"^[a-z]{2,3}$")
_VERSION = re.compile(r"(\d+\.\d+(?:\.\d+)?)")
_ACCIDENTAL = {
    "": "", "b": "♭", "♭": "♭", "-flat": "♭", "flat": "♭",
    "#": "♯", "♯": "♯", "-sharp": "♯", "sharp": "♯",
}
# Deterministic header anchors only (same patterns the installed options.py uses for
# score_metas); this is exact-anchor extraction, not musical interpretation.
_ABC_KEY = re.compile(r"^K:\s*([A-G])([#b]?)(m|min|minor|maj|major)?\s*$", re.M)
_ABC_METER = re.compile(r"^M:\s*(\d+)/(\d+)\s*$", re.M)
_ABC_TEMPO = re.compile(r"^Q:\s*(\d+)/(\d+)\s*=\s*(\d+(?:\.\d+)?)\s*$", re.M)
_ABC_K = re.compile(r"^K:\s*\S+", re.M)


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


# Which adapter path uses each discovered interface. "plan" and everything Batch B adds
# is INTEGRATED only once audio_production actually passes it; discovery alone is
# DISCOVERED. Execution/control evidence is never claimed from help text.
_INTEGRATION = {
    "plan": "INTEGRATED (audio render --control-file)",
    "abc": "INTEGRATED (music_control.write_score)",
    "score": "INTEGRATED (music_control.score)",
    "cover": "INTEGRATED (music_control.reference_audio)",
    "score_output": "INTEGRATED (music_control.score_output)",
    "whole_song": "INTEGRATED (music_control.whole_song)",
    "plan_caption": "INTEGRATED (music_control.plan_caption)",
    "plan_caption_prompt": "INTEGRATED (music_control.plan_caption.use_in_prompt)",
    "retake": "INTEGRATED (audio retake)",
    "song_score": "INTEGRATED (audio score)",
    "sheet_sage2": "NOT_INTEGRATED (installed CLI has the subcommand; not wrapped)",
}


def settings_files(base):
    """ACE settings files in precedence order.

    The CLI saves its settings under ``$XDG_CONFIG_HOME/acemusic/settings.json``
    (``~/.config/acemusic/settings.json`` by default). The base-local config
    folder is also checked so installs that keep XDG_CONFIG_HOME beside the
    program remain discoverable.
    """
    base = Path(base)
    candidates = []
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        candidates.append(Path(xdg) / "acemusic" / "settings.json")
    candidates.append(Path.home() / ".config" / "acemusic" / "settings.json")
    candidates.append(base / "config" / "acemusic" / "settings.json")
    seen, unique = set(), []
    for path in candidates:
        key = str(path)
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def saved_settings(base):
    """Merge readable ACE settings; earlier files win for each key."""
    merged = {}
    for path in settings_files(base):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        if isinstance(data, dict):
            for key, value in data.items():
                if key not in merged and value is not None:
                    merged[key] = value
    return merged


def _models_dir(base):
    """Resolve the ACE models directory without starting any service."""
    base = Path(base)
    configured = saved_settings(base).get("models")
    if isinstance(configured, str) and configured:
        path = Path(configured)
        return path if path.is_absolute() else base / path
    return base / "models"


def audio_dirs(base):
    """Candidate ACE song-library roots, most authoritative first.

    Settings ``audio`` wins; the CLI defaults to ``outputs`` under its data root.
    Older/base-local layouts stay as fallbacks so sessions remain discoverable
    across install styles.
    """
    base = Path(base)
    roots = []
    configured = saved_settings(base).get("audio")
    if isinstance(configured, str) and configured:
        path = Path(configured)
        roots.append(path if path.is_absolute() else base / path)
    roots.append(base / "outputs")
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        roots.append(Path(xdg_data) / "acemusic" / "outputs")
    roots.append(Path.home() / ".local" / "share" / "acemusic" / "outputs")
    roots.append(base / "data" / "acemusic" / "outputs")
    seen, unique = set(), []
    for path in roots:
        key = str(path)
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def language_model_dir(models):
    """Locate the installed ACE language-model folder (the precision suffix varies by GPU)."""
    models = Path(models)
    if not models.is_dir():
        return None
    dirs = sorted(
        p for p in models.iterdir()
        if p.is_dir() and (p.name == "lm" or p.name.startswith("lm-"))
    )
    for directory in dirs:
        if (directory / "model.safetensors").is_file() and (
            directory / "loop" / "weights.safetensors"
        ).is_file():
            return directory
    return dirs[0] if dirs else None


def install_files(base):
    """Existing core install files (binary + weights) used for fingerprints."""
    base = Path(base)
    models = _models_dir(base)
    files = []
    exe = executable(base)
    if exe.is_file():
        files.append(exe)
    for name in ("dit", "decoder"):
        path = models / name / "weights.safetensors"
        if path.is_file():
            files.append(path)
    lm = language_model_dir(models)
    if lm is not None:
        for rel in ("model.safetensors", "loop/weights.safetensors"):
            path = lm / rel
            if path.is_file():
                files.append(path)
    return files


def missing_files(base):
    """Missing required ACE install entries; checked cross-platform and for any LM precision."""
    base = Path(base)
    models = _models_dir(base)
    missing = []
    if not executable(base).is_file():
        missing.append("bin/" + ("acemusic.exe" if os.name == "nt" else "acemusic"))
    for name in ("dit", "decoder"):
        if not (models / name / "weights.safetensors").is_file():
            missing.append(f"models/{name}/weights.safetensors")
    lm = language_model_dir(models)
    if lm is None:
        missing.append("models/lm-*/model.safetensors")
    else:
        for rel in ("model.safetensors", "loop/weights.safetensors"):
            if not (lm / rel).is_file():
                missing.append(f"models/{lm.name}/{rel}")
    return missing




def inspect_optional_components(base):
    """Read-only optional model-store discovery (never downloads or starts models)."""
    models = _models_dir(base)
    root = models / "sheetsage2"
    required = {
        "sheet_sage2_config": root / "SheetSage2" / "config.json",
        "sheet_sage2_weights": root / "SheetSage2" / "model.safetensors",
        "mert_config": root / "MERT-v2-FullSong" / "config.json",
        "mert_weights": root / "MERT-v2-FullSong" / "model.safetensors",
    }
    files = {}
    for name, path in required.items():
        present = path.is_file() and path.stat().st_size > 0
        files[name] = {
            "present": present,
            "bytes": path.stat().st_size if path.is_file() else 0,
            "path": str(path),
        }
    present = all(item["present"] for item in files.values())
    partial = root.is_dir() and any(root.rglob("*.part"))
    status = "PRESENT" if present else ("INCOMPLETE" if root.exists() and any(root.iterdir()) else "MISSING")
    if partial:
        status = "INCOMPLETE"
    config_info = {}
    for key in ("sheet_sage2_config", "mert_config"):
        path = required[key]
        if files[key]["present"]:
            try:
                cfg = json.loads(path.read_text(encoding="utf-8"))
                config_info[key] = {
                    "architectures": cfg.get("architectures"),
                    "model_type": cfg.get("model_type"),
                    "name_or_path": cfg.get("_name_or_path"),
                    "base_model_revision": cfg.get("base_model_revision"),
                    "base_model_sha256": cfg.get("base_model_sha256"),
                    "tokenizer_schema_version": cfg.get("tokenizer_schema_version"),
                    "tokenizer_fingerprint": cfg.get("tokenizer_fingerprint"),
                }
            except (OSError, ValueError, TypeError):
                config_info[key] = {}
    licenses = [p for p in sorted(root.rglob("LICENSE*")) if p.is_file()] if root.is_dir() else []
    version = None
    revision = None
    config_info_main = config_info.get("sheet_sage2_config") or {}
    revision = config_info_main.get("base_model_revision")
    config_path = required["sheet_sage2_config"]
    fingerprint = None
    if files["sheet_sage2_config"]["present"]:
        try:
            cfg = json.loads(config_path.read_text(encoding="utf-8"))
            for field in ("version", "model_version", "release", "revision"):
                if cfg.get(field):
                    version = str(cfg[field])
                    break
        except (OSError, ValueError, TypeError):
            pass
    license_text = ""
    if licenses:
        try:
            license_text = licenses[0].read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    if "Attribution-NonCommercial 4.0" in license_text:
        license_label = "CC BY-NC 4.0"
    elif "NonCommercial" in license_text or "non-commercial" in license_text.lower():
        license_label = "non-commercial"
    else:
        license_label = "unknown"
    if present:
        digest = hashlib.sha256()
        for name in sorted(required):
            digest.update(name.encode("utf-8"))
            digest.update(str(files[name]["bytes"]).encode("utf-8"))
            if name.endswith("_config"):
                digest.update(required[name].read_bytes())
        fingerprint = digest.hexdigest()[:16]
    return {
        "schema": "ace-optional-components/v1",
        "models_dir": str(models),
        "sheet_sage2": {
            "component": "sheet_sage2",
            "used_by": ["cover"],
            "required": False,
            "status": status,
            "present": present,
            "path": str(root),
            "files": files,
            "config_info": config_info,
            "version": version,
            "revision": revision,
            "fingerprint": fingerprint,
            "license": {
                "present": bool(licenses),
                "files": [str(p) for p in licenses],
                "label": license_label,
                "non_commercial": True,
                "acknowledgement_required": True,
                "note": "ACE setup --sheetsage2 标注为非商业许可；安装/使用前需用户明确授权，缺失只阻塞 Cover。",
            },
            "authorization": {
                "required": True,
                "state": "installed" if present else "not_installed_requires_user_authorization",
                "license_acknowledgement": "user_confirmed_before_install (not machine-verifiable)",
                "tool_auto_download": False,
            },
            "install_hint": "acemusic setup --sheetsage2",
            "background": "可选组件；不参与普通歌曲、Plan、Score 或 Retake 路径。",
        },
    }


def discover(base):
    """Report the installed ACE CLI's control interfaces with their evidence."""
    exe = executable(base)
    report = {
        "schema": CONTROLS_SCHEMA,
        "executable": str(exe),
        "version": None,
        "controls": {},
        "runtime": {
            "source": "installed CLI `ps --json` + model directory discovery (read-only; never starts the service or downloads models)",
            "service_running": None,
            "sheetsage2_available": None,
            "sheetsage2_installed": None,
            "sheetsage2_model_status": None,
            "probe_error": None,
        },
        "optional_components": inspect_optional_components(base),
        "evidence_levels": [
            "DISCOVERED", "INTEGRATED", "EXECUTION_VERIFIED",
            "CONTROL_OBSERVED", "CONTROL_VERIFIED", "UNVERIFIED", "UNSUPPORTED",
        ],
        "verification": {
            "plan_fields_enforced": "UNVERIFIED",
            "score_following": "UNVERIFIED",
            "cover_preservation": "UNVERIFIED",
            "retake_continuity": "UNVERIFIED",
            "whole_song_equivalence": "UNVERIFIED",
            "plan_caption_following": "UNVERIFIED",
            "score_output_matches_audio": "UNVERIFIED",
            "note": "CLI 帮助只证明接口存在（DISCOVERED）；适配器已接入记 INTEGRATED；"
                    "是否真正生效（EXECUTION_VERIFIED / CONTROL_OBSERVED / CONTROL_VERIFIED）"
                    "必须做完真实生成并核对输出，不能由帮助文本推断。",
        },
    }
    component = report["optional_components"]["sheet_sage2"]
    report["runtime"]["sheetsage2_installed"] = component["present"]
    report["runtime"]["sheetsage2_model_status"] = component["status"]
    if not exe.is_file():
        report["error"] = "ACE 可执行文件不存在"
        for name in ("plan", "abc", "score", "cover", "retake", "score_output",
                     "whole_song", "song_score", "plan_caption", "plan_caption_prompt"):
            report["controls"][name] = {
                "supported": False, "status": "UNSUPPORTED", "evidence": "可执行文件不存在",
            }
        return report
    try:
        version_text = _help(exe, ["--version"]).strip()
        run_help = _help(exe, ["run", "--help"])
        plan_help = _help(exe, ["plan", "--help"])
        retake_help = _help(exe, ["retake", "--help"])
        score_help = _help(exe, ["score", "--help"])
        sheetsage_help = _help(exe, ["sheetsage2", "--help"])
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        report["error"] = f"能力探测失败：{type(exc).__name__}: {exc}"
        for name in ("plan", "abc", "score", "cover", "retake", "score_output",
                     "whole_song", "song_score", "plan_caption", "plan_caption_prompt"):
            report["controls"][name] = {
                "supported": False, "status": "UNSUPPORTED", "evidence": report["error"],
            }
        return report
    found = _VERSION.search(version_text)
    report["version"] = found.group(1) if found else None
    try:
        ps = subprocess.run(
            [str(exe), "ps", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        raw = (ps.stdout or "").strip()
        if raw:
            state = json.loads(raw)
            if isinstance(state, dict):
                if isinstance(state.get("running"), bool):
                    report["runtime"]["service_running"] = state["running"]
                if "sheetsage2" in state:
                    report["runtime"]["sheetsage2_available"] = bool(state["sheetsage2"])
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        report["runtime"]["probe_error"] = f"{type(exc).__name__}: {exc}"[:200]

    run_flags = _flags(run_help)
    plan_fields = []
    fields_line = re.search(r"Fields:\s*([A-Za-z0-9_,\s]+)", plan_help)
    if fields_line:
        plan_fields = [f.strip() for f in fields_line.group(1).split(",") if f.strip()]

    def flag_control(name, flags, source):
        present = [f for f in flags if f in run_flags]
        supported = len(present) == len(flags)
        return {
            "supported": supported,
            "status": "DISCOVERED" if supported else "UNSUPPORTED",
            "integration": _INTEGRATION[name] if supported else None,
            "verification": "UNVERIFIED" if supported else None,
            "evidence": f"installed CLI `{source}` lists " + ", ".join("--" + f for f in present)
            if present else f"installed CLI `{source}` has no " + " / ".join("--" + f for f in flags),
        }

    sheet_text = (score_help + "\n" + sheetsage_help).lower()
    plan_supported = "plan" in run_flags and bool(plan_fields)
    report["controls"] = {
        "plan": {
            "supported": plan_supported,
            "status": "DISCOVERED" if plan_supported else "UNSUPPORTED",
            "integration": _INTEGRATION["plan"] if plan_supported else None,
            "verification": "UNVERIFIED" if plan_supported else None,
            "evidence": "installed CLI `run --help` lists --plan; `plan --help` fields: "
            + (", ".join(plan_fields) if plan_fields else "未列出"),
            "fields": plan_fields,
        },
        "abc": flag_control("abc", ("abc",), "run --help"),
        "score": flag_control("score", ("score",), "run --help"),
        "cover": flag_control("cover", ("cover",), "run --help"),
        "score_output": flag_control("score_output", ("score-output",), "run --help"),
        "whole_song": flag_control("whole_song", ("whole-song",), "run --help"),
        "plan_caption": flag_control(
            "plan_caption", ("plan-caption", "plan-caption-file"), "run --help"
        ),
        "plan_caption_prompt": flag_control(
            "plan_caption_prompt", ("plan-caption-prompt",), "run --help"
        ),
        "retake": {
            "supported": "at" in _flags(retake_help),
            "status": "DISCOVERED" if "at" in _flags(retake_help) else "UNSUPPORTED",
            "integration": _INTEGRATION["retake"] if "at" in _flags(retake_help) else None,
            "verification": "UNVERIFIED" if "at" in _flags(retake_help) else None,
            "evidence": "installed CLI `retake --help` lists --at"
            if "at" in _flags(retake_help)
            else "installed CLI `retake --help` has no --at",
        },
        "song_score": {
            "supported": "format" in _flags(score_help),
            "status": "DISCOVERED" if "format" in _flags(score_help) else "UNSUPPORTED",
            "integration": _INTEGRATION["song_score"] if "format" in _flags(score_help) else None,
            "verification": "UNVERIFIED" if "format" in _flags(score_help) else None,
            "evidence": "installed CLI `score --help` lists --format"
            if "format" in _flags(score_help)
            else "installed CLI `score --help` has no --format",
        },
        "sheet_sage2": {
            "supported": "sheetsage" in sheet_text,
            "status": "DISCOVERED" if "sheetsage" in sheet_text else "UNSUPPORTED",
            "integration": None,
            "verification": "UNVERIFIED",
            "evidence": "installed CLI `score --help` / `sheetsage2 --help`"
            + (" mention SheetSage2" if "sheetsage" in sheet_text else " do not mention SheetSage2"),
        },
    }
    cover_control = report["controls"].get("cover")
    if isinstance(cover_control, dict) and cover_control.get("supported"):
        availability = report["runtime"].get("sheetsage2_available")
        if availability is True:
            dep_availability = "AVAILABLE"
        elif availability is False:
            dep_availability = "MISSING"
        elif component["present"]:
            dep_availability = "INSTALLED_UNVERIFIED"
        elif component["status"] == "MISSING":
            dep_availability = "MISSING"
        else:
            dep_availability = "UNKNOWN"
        cover_control["dependencies"] = [
            {
                "name": "sheet_sage2",
                "required_for": ["reference transcription before --cover generation"],
                "availability": dep_availability,
                "component_status": component["status"],
                "version": component["version"],
                "license": component["license"]["label"],
                "note": (
                    "ACE --cover 需要 SheetSage2 转写参考音频；服务运行时 `ps --json` "
                    "报告 sheetsage2=false 或磁盘模型缺失时适配层会明确拒绝，不静默降级；"
                    "服务未运行时磁盘发现只记 INSTALLED_UNVERIFIED。缺失只阻塞 Cover。"
                ),
            }
        ]
    return report


def normalize_bpm(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("目标 BPM 必须是数字")
    number = float(value)
    if not math.isfinite(number) or not BPM_MIN <= number <= BPM_MAX:
        raise ValueError(f"目标 BPM 超出已安装 ACE 接受范围 {BPM_MIN}..{BPM_MAX}")
    return int(number) if number.is_integer() else round(number, 3)


def normalize_tonality(value):
    """Return the ACE plan spelling for a major/minor key; other modes are refused."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("调性需要写成字符串，例如 E-flat major 或 F# minor")
    match = _KEY.match(value.strip())
    if not match:
        raise ValueError(
            f"无法识别的调性写法 {value!r}：ACE keyscale 只接受 major/minor 调"
            "（根音 + 可选一个升降号 + major/minor）；其它调式请写进设计/Caption，"
            "不要作为 tonality.target 下发。升降号按输入原样保留，不做等音改写。"
        )
    root, accidental, mode = match.group(1).upper(), match.group(2) or "", match.group(3).lower()
    accidental = _ACCIDENTAL.get(accidental.lower() if accidental else "", accidental)
    return f"{root}{accidental} {'minor' if mode in ('minor', 'min') else 'major'}"


def parse_meter(value):
    """Return (beats, unit, declared) for an N/D meter string."""
    if not isinstance(value, str):
        raise ValueError("拍号需要写成字符串，例如 4/4")
    declared = value.strip()
    match = _METER.match(declared)
    if not match:
        raise ValueError(f"无法识别的拍号写法 {value!r}（需要 N/D，例如 4/4）")
    beats, unit = int(match.group(1)), int(match.group(2))
    if not BEATS_MIN <= beats <= BEATS_MAX:
        raise ValueError(f"拍号每小节拍数需在 {BEATS_MIN}..{BEATS_MAX} 之间")
    if unit not in METER_DENOMINATORS:
        raise ValueError("拍号分母需是 1/2/4/8/16/32")
    return beats, unit, declared


def normalize_meter(value):
    # Installed ACE consumes only the numerator before "/" as timesignature; the
    # denominator is NOT structured-controlled and is recorded as a limitation.
    return str(parse_meter(value)[0])


def normalize_language(value):
    if not isinstance(value, str) or not _LANG.fullmatch(value.strip().lower()):
        raise ValueError("语言需是 2–3 位小写代码，例如 zh、ja、en")
    return value.strip().lower()


def normalize_plan_caption(value):
    """Collapse a director caption to the single line the installed CLI stores in its plan."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("music_control.plan_caption.text 需要非空字符串")
    text = " ".join(value.split())
    if len(text) > PLAN_CAPTION_MAX:
        raise ValueError(f"music_control.plan_caption.text 超过 {PLAN_CAPTION_MAX} 字符（已安装 ACE 限制）")
    if text.casefold() in _PLAN_CAPTION_PLACEHOLDERS:
        raise ValueError("music_control.plan_caption.text 不能是占位词（N/A、none 等）")
    if _PLAN_CAPTION_MARKERS.search(text):
        raise ValueError("music_control.plan_caption.text 不能包含模型标记（如 </think>）")
    return text


def _priority(value, where):
    if value is None:
        return DEFAULT_PRIORITY
    if value not in PRIORITIES:
        raise ValueError(f"{where}.priority 只能是 required 或 preferred")
    return value


def validate_abc(text):
    """Deterministic ABC anchor check matching the installed parser's requirement:
    a K: header and at least one complete bar after it."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("ABC 乐谱为空")
    header = _ABC_K.search(text)
    if not header:
        raise ValueError("ABC 乐谱缺少 K: 调性头")
    for line in text[header.end():].splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("%") or re.match(r"^[A-Za-z]:", stripped):
            continue
        if "|" in stripped and re.search(r"[A-Ga-gzZxX]", stripped.split("|", 1)[0]):
            return text
    raise ValueError("ABC 乐谱需要 K: 头之后至少一个完整小节（以 | 结束）")


def score_metas(text):
    """Exact ABC header anchors (key / metre numerator / quarter-note tempo)."""
    metas = {}
    key = _ABC_KEY.search(text)
    if key:
        mode = "minor" if key.group(3) in ("m", "min", "minor") else "major"
        metas["keyscale"] = f"{key.group(1)}{key.group(2).replace('b', '♭')} {mode}"
    metre = _ABC_METER.search(text)
    if metre:
        metas["timesignature"] = metre.group(1)
    tempo = _ABC_TEMPO.search(text)
    if tempo:
        bpm = float(tempo.group(3)) * 4 * int(tempo.group(1)) / int(tempo.group(2))
        metas["bpm"] = int(bpm) if bpm.is_integer() else round(bpm, 1)
    return metas


def _sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _project_file(source, base_dir, what):
    if not isinstance(source, str) or not source.strip() or "\x00" in source:
        raise ValueError(f"{what}.source 需要非空文件路径")
    if base_dir is None:
        path = Path(source)
        if not path.is_absolute():
            raise ValueError(f"{what}.source 相对路径需要工程根目录作为基准")
    else:
        path = Path(source) if Path(source).is_absolute() else Path(base_dir) / source
    root = Path(base_dir).resolve() if base_dir is not None else None
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"{what}.source 文件不存在：{source}") from exc
    if not resolved.is_file():
        raise ValueError(f"{what}.source 不是文件：{source}")
    if root is not None and not resolved.is_relative_to(root):
        raise ValueError(f"{what}.source 越出工程目录：{source}")
    return resolved


def _string_list(value, where):
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip() for v in value):
        raise ValueError(f"{where} 需要非空字符串列表")
    return [v.strip() for v in value]


def map_control(control, *, base_dir=None):
    """Map a model-agnostic music control intent onto ACE inputs.

    Unspecified blocks stay unspecified: no default bpm, key, meter, score or reference
    is ever added. Limitations (e.g. a meter denominator ACE cannot receive) and conflicts
    (explicit plan fields overriding score header values) are reported, never hidden.
    """
    if not isinstance(control, dict):
        raise ValueError("music_control 需要 JSON 对象")
    unknown = sorted(set(control) - set(_CONTROL_BLOCKS) - set(_OTHER_BLOCKS))
    if unknown:
        raise ValueError(f"music_control 含未知字段：{', '.join(unknown)}")
    normalizers = {
        "bpm": normalize_bpm,
        "keyscale": normalize_tonality,
        "timesignature": normalize_meter,
        "language": normalize_language,
    }
    fields, priorities, intent, limitations, warnings = {}, {}, {}, [], []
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
        if block == "meter":
            beats, unit, declared = parse_meter(target)
            if unit != 4:
                limitations.append(
                    f"meter_denominator: 拍号 {declared} 只把分子 {beats} 作为 timesignature 下发；"
                    f"分母 {unit} 没有得到结构化控制（已安装 ACE 只消费 '/' 前分子），"
                    "不能视为精确实现了该拍号"
                )
    if not fields and not any(control.get(k) is not None for k in _OTHER_BLOCKS):
        raise ValueError(
            "music_control 未给出任何控制字段（tempo / tonality / meter / language / "
            "score / write_score / score_output / reference_audio / whole_song / plan_caption）"
        )

    score = None
    if control.get("score") is not None:
        raw = control["score"]
        if not isinstance(raw, dict):
            raise ValueError("music_control.score 需要对象")
        extra = sorted(set(raw) - {"source", "purpose", "priority"})
        if extra:
            raise ValueError(f"music_control.score 含未知字段：{', '.join(extra)}")
        if not isinstance(raw.get("source"), str):
            raise ValueError("music_control.score.source 缺失")
        purpose = raw.get("purpose")
        if purpose is not None and (not isinstance(purpose, str) or not purpose.strip()):
            raise ValueError("music_control.score.purpose 需要非空字符串")
        priority = _priority(raw.get("priority"), "music_control.score")
        path = _project_file(raw["source"], base_dir, "music_control.score")
        if path.suffix.lower() != ".abc":
            raise ValueError("music_control.score.source 需要 .abc 文件")
        text = validate_abc(path.read_text(encoding="utf-8-sig"))
        score = {
            "file": "score.abc",
            "sha256": _sha256_text(text),
            "bytes": len(text.encode("utf-8")),
            "source": raw["source"],
            "purpose": purpose.strip() if purpose else None,
            "priority": priority,
            "metas": score_metas(text),
        }
        intent["score"] = {
            k: v for k, v in (("source", raw["source"]), ("purpose", score["purpose"]),
                              ("priority", priority)) if v is not None
        }
        score["_text"] = text

    write_score = None
    if control.get("write_score") is not None:
        raw = control["write_score"]
        if not isinstance(raw, dict):
            raise ValueError("music_control.write_score 需要对象")
        extra = sorted(set(raw) - {"priority"})
        if extra:
            raise ValueError(f"music_control.write_score 含未知字段：{', '.join(extra)}")
        write_score = {"priority": _priority(raw.get("priority"), "music_control.write_score")}
        intent["write_score"] = dict(write_score)

    score_output = None
    if control.get("score_output") is not None:
        raw = control["score_output"]
        if not isinstance(raw, dict):
            raise ValueError("music_control.score_output 需要对象")
        extra = sorted(set(raw) - {"format"})
        if extra:
            raise ValueError(f"music_control.score_output 含未知字段：{', '.join(extra)}")
        fmt = raw.get("format")
        if fmt not in SCORE_FORMATS:
            raise ValueError("music_control.score_output.format 需要 abc / midi / musicxml 之一")
        score_output = {"format": fmt}
        intent["score_output"] = {"format": fmt}

    reference = None
    if control.get("reference_audio") is not None:
        raw = control["reference_audio"]
        if not isinstance(raw, dict):
            raise ValueError("music_control.reference_audio 需要对象")
        extra = sorted(set(raw) - {"source", "preserve", "allow_changes", "priority"})
        if extra:
            raise ValueError(f"music_control.reference_audio 含未知字段：{', '.join(extra)}")
        if not isinstance(raw.get("source"), str):
            raise ValueError("music_control.reference_audio.source 缺失")
        priority = _priority(raw.get("priority"), "music_control.reference_audio")
        preserve = _string_list(raw.get("preserve"), "music_control.reference_audio.preserve")
        allow_changes = _string_list(
            raw.get("allow_changes"), "music_control.reference_audio.allow_changes"
        )
        path = _project_file(raw["source"], base_dir, "music_control.reference_audio")
        reference = {
            "file": "reference-audio" + path.suffix.lower(),
            "path": str(path),
            "sha256": _sha256_file(path),
            "bytes": path.stat().st_size,
            "source": raw["source"],
            "priority": priority,
            "preserve": preserve,
            "allow_changes": allow_changes,
        }
        intent["reference_audio"] = {
            "source": raw["source"],
            **({"preserve": preserve} if preserve else {}),
            **({"allow_changes": allow_changes} if allow_changes else {}),
            "priority": priority,
        }
        warnings.append(
            "reference_audio: preserve / allow_changes 是导演意图，不是 ACE 独立参数；"
            "安装版只提供 --cover 参考条件（固定参考噪声强度），能否保留旋律/节奏/音色或更换编曲未验证（UNVERIFIED）"
        )

    whole_song = None
    if control.get("whole_song") is not None:
        raw = control["whole_song"]
        if not isinstance(raw, dict) or set(raw) - {"priority"}:
            raise ValueError("music_control.whole_song 需要对象且只接受 priority")
        whole_song = {"priority": _priority(raw.get("priority"), "music_control.whole_song")}
        intent["whole_song"] = dict(whole_song)

    plan_caption = None
    if control.get("plan_caption") is not None:
        raw = control["plan_caption"]
        if not isinstance(raw, dict):
            raise ValueError("music_control.plan_caption 需要对象")
        extra = sorted(set(raw) - {"text", "use_in_prompt", "priority"})
        if extra:
            raise ValueError(f"music_control.plan_caption 含未知字段：{', '.join(extra)}")
        if raw.get("text") is None:
            raise ValueError("music_control.plan_caption.text 缺失")
        text = normalize_plan_caption(raw["text"])
        use_in_prompt = raw.get("use_in_prompt", False)
        if not isinstance(use_in_prompt, bool):
            raise ValueError("music_control.plan_caption.use_in_prompt 需要 true 或 false")
        priority = _priority(raw.get("priority"), "music_control.plan_caption")
        plan_caption = {
            "file": "plan-caption.txt",
            "text": text,
            "sha256": _sha256_text(text),
            "bytes": len(text.encode("utf-8")),
            "use_in_prompt": use_in_prompt,
            "priority": priority,
        }
        intent["plan_caption"] = {"text": text, "use_in_prompt": use_in_prompt, "priority": priority}

    required_fields = [k for k in PLAN_SUBMIT_ORDER if priorities.get(k) == "required"]
    if required_fields:
        warnings.append(
            "required 字段（" + ", ".join(required_fields) + "）已按计划字段提交，"
            "但是否被生成音频遵循尚未验证（UNVERIFIED），不能静默视为已满足"
        )

    conflicts = None
    if score is not None:
        metas = score["metas"]
        overridden = [
            k for k in ("bpm", "keyscale", "timesignature")
            if k in fields and k in metas and str(fields[k]) != str(metas[k])
        ]
        conflicts = {
            "score_metas": metas,
            "overridden_by_music_control": overridden,
            "policy": "显式 music_control 字段优先于乐谱头值（已安装源码：given values win）；"
                      "Caption 文本不做解析，与 plan/score 的一致性由导演保证",
        }

    capabilities = []
    if fields:
        capabilities.append("plan")
    if score is not None:
        capabilities.append("score")
    if write_score is not None:
        capabilities.append("abc")
    if score_output is not None:
        capabilities.append("score_output")
    if reference is not None:
        capabilities.append("cover")
    if whole_song is not None:
        capabilities.append("whole_song")
    if plan_caption is not None:
        capabilities.append("plan_caption")
        if plan_caption["use_in_prompt"]:
            capabilities.append("plan_caption_prompt")

    mapped = {
        "schema": PLAN_SCHEMA,
        "fields": {k: fields[k] for k in PLAN_SUBMIT_ORDER if k in fields},
        "priorities": {k: priorities[k] for k in PLAN_SUBMIT_ORDER if k in priorities},
        "intent": intent,
        "unspecified": [k for k in PLAN_SUBMIT_ORDER if k not in fields],
        "limitations": limitations,
        "warnings": warnings,
        "conflicts": conflicts,
        "score": score,
        "write_score": write_score,
        "score_output": score_output,
        "reference_audio": reference,
        "whole_song": whole_song,
        "plan_caption": plan_caption,
        "flags": {
            **({"abc": True} if write_score is not None else {}),
            **({"whole_song": True} if whole_song is not None else {}),
            **({"cover": True} if reference is not None else {}),
        },
        "capabilities_required": capabilities,
    }
    return mapped


def plan_text(mapped):
    """Render the submitted fields as the ACE `key: value` plan file."""
    fields = mapped["fields"]
    lines = [
        "# ACE plan fields submitted by H3 music director (adapter ace_plan/v1).",
        "# Unlisted fields are left to the model; do not add defaults here.",
    ]
    for key in PLAN_SUBMIT_ORDER:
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