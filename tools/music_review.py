"""Music candidate review, listening feedback and four-layer intent reconciliation.

Batch D (P2.8-P2.9). This module does not generate audio, start a model/service, or
score artistic quality. It records facts and evidence on the existing candidate
receipt (`audio/candidates/<key>/result.json`) and reuses:

* `tools/audio-lyric-splitter/scripts/analyze_audio.py` for estimated BPM/duration facts;
* ffmpeg `ebur128=peak=true` for integrated loudness / true peak (same method as edit_plan);
* `tools/director_intent.py` for the authoritative Music Director intent;
* `tools/ace_adapter.py` plan field names for layer separation.

Scripts only verify files, hashes, schemas, counts and explicit project tolerances.
Artistic judgement (melody, vocal, arrangement, adoption) belongs to the music director,
the user, or an audio-capable reviewer. Automatic BPM is an ESTIMATE, not absolute truth.
Stale analysis/feedback/decisions (bound to an old audio SHA256) are never reused as
current evidence. Required controls are never marked satisfied by generation success.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

import asset_manager as assets
import director_intent
import ace_adapter

REVIEW_SCHEMA = "music-candidate-review/v1"
REVIEW_SNAPSHOT_SCHEMA = "music-review/v1"
ANALYSIS_SCHEMA = "music-technical-analysis/v1"
COMPARE_SCHEMA = "music-compare/v1"

CAPABILITIES = ("audio_capable", "text_only", "metadata_only", "unknown")
DECISIONS = {
    "adopt": "ADOPTED",
    "keep": "KEPT",
    "retake": "RETAKE_REQUESTED",
    "reject": "REJECTED",
}
ARTISTIC_PLACEHOLDER = "待试听（由音乐导演/具备听觉能力的评审解释）"

BPM_METHOD_NOTE = (
    "BPM 由 audio-lyric-splitter 的自相关候选 + 半速/倍速相位扫描估算，"
    "慢板/自由散板可能存在半速/倍速歧义；估算值不是绝对事实，需结合试听或人工锁定。"
)
LOUDNESS_METHOD_NOTE = (
    "响度/真峰值由 ffmpeg ebur128=peak=true 测量；不同测量工具可能有小幅差异。"
)
MODEL_PLAN_NOTE = (
    "当前候选目录未捕获 ACE 模型内部计划（model-plan.json）；ace-plan.txt 是适配器"
    "生成的提交文件，已归入“实际提交”层，不能冒充模型内部计划。"
)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _num(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        try:
            parsed = float(value.strip())
        except ValueError:
            return None
        if math.isfinite(parsed):
            return int(parsed) if parsed.is_integer() else parsed
    return None


def _finite_number(value, where):
    parsed = _num(value)
    if parsed is None:
        raise ValueError(f"{where} 需要有限数值，实际 {value!r}")
    return float(parsed)


def _identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError(f"非法 ID {value}")
    return value


def _local(root, rel):
    root = Path(root).resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"工程路径越界 {rel}")
    return path


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _sha_text(text):
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _candidate(root, key):
    key = _identity(key)
    folder = _local(root, "audio/candidates/" + key)
    receipt_path = folder / "result.json"
    if not folder.is_dir() or not receipt_path.is_file():
        raise ValueError("候选不存在：" + key)
    receipt = _read(receipt_path)
    if not isinstance(receipt, dict):
        raise ValueError("候选回执不是 JSON 对象：" + key)
    return key, folder, receipt


def _audio_path(root, folder, receipt):
    """Resolve the candidate audio inside its own candidate folder only."""
    folder = Path(folder).resolve()
    raw = receipt.get("output")
    candidates = []
    if isinstance(raw, str) and raw:
        p = Path(raw)
        if not p.is_absolute():
            p = Path(root) / p
        candidates.append(p.resolve())
    candidates.extend([folder / "original.flac", folder / "original.wav"])
    for path in candidates:
        if path.parent == folder and path.is_file():
            return path
    raise ValueError("候选音频文件不存在：" + folder.name)


def _audio_duration(receipt):
    audio = receipt.get("audio")
    if isinstance(audio, dict):
        value = _num(audio.get("duration"))
        if value is not None and value > 0:
            return float(value)
    return None


def _load_review(receipt):
    review = receipt.get("review")
    return dict(review) if isinstance(review, dict) else {}


def _review_block(receipt):
    review = _load_review(receipt)
    review.setdefault("schema", REVIEW_SCHEMA)
    analysis = review.get("technical_analysis")
    review["technical_analysis"] = dict(analysis) if isinstance(analysis, dict) else None
    listening = review.get("listening")
    listening = dict(listening) if isinstance(listening, dict) else {}
    if not isinstance(listening.get("feedback"), list):
        listening["feedback"] = []
    review["listening"] = listening
    if not isinstance(review.get("decisions"), list):
        review["decisions"] = []
    if not isinstance(review.get("decision"), dict):
        review["decision"] = None
    return review


def _write_receipt(folder, receipt):
    assets.write_json_atomic(Path(folder) / "result.json", receipt)


# ---------------------------------------------------------------------------
# Reusing existing music analysis capability (no new audio analyzer)
# ---------------------------------------------------------------------------

def _analysis_python():
    """Interpreter that runs the existing numpy+scipy analysis script."""
    override = (os.environ.get("H3AV_ANALYSIS_PYTHON") or "").strip()
    if override:
        found = shutil.which(override) or override
        if not Path(found).is_file():
            raise ValueError("H3AV_ANALYSIS_PYTHON 指向的解释器不存在：" + override)
        return found
    return sys.executable


def run_bpm_analyzer(audio_path):
    """Call the existing audio-lyric-splitter analysis script (pure numpy+scipy)."""
    script = Path(__file__).parent / "audio-lyric-splitter/scripts/analyze_audio.py"
    if not script.is_file():
        raise ValueError("缺少现有音乐分析脚本：" + str(script))
    python = _analysis_python()
    with tempfile.TemporaryDirectory(prefix="music-analysis-") as tmp:
        dest = Path(tmp) / "analysis.json"
        try:
            subprocess.run(
                [
                    python, "-X", "utf8", "-B", str(script),
                    str(audio_path), "--out", str(dest),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=600,
            )
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or b"").decode("utf-8", "replace")[-400:].strip()
            if "No module named 'numpy'" in detail or "No module named 'scipy'" in detail:
                raise ValueError(
                    "现有 BPM/节拍分析需要 numpy 与 scipy；当前解释器缺少依赖。"
                    "请使用已安装 numpy/scipy 的 Python 运行 h3av，或设置 H3AV_ANALYSIS_PYTHON"
                    f" 指向该解释器。原始错误：{detail[-180:]}"
                ) from exc
            raise ValueError("现有 BPM/节拍分析失败：" + detail) from exc
        if not dest.is_file():
            raise ValueError("现有分析脚本未写出结果 JSON")
        facts = _read(dest)
    if not isinstance(facts, dict):
        raise ValueError("现有分析脚本输出不是 JSON 对象")
    return facts


def measure_loudness(audio_path):
    """Reuse the ffmpeg ebur128 measurement used by tools/edit_plan.py."""
    command = [
        "ffmpeg", "-hide_banner", "-nostdin", "-i", str(audio_path),
        "-vn", "-af", "ebur128=peak=true", "-f", "null", "-",
    ]
    try:
        completed = subprocess.run(
            command, capture_output=True, check=True, timeout=600
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "status": "FAILED",
            "integrated_lufs": None,
            "true_peak_dbfs": None,
            "raw": {},
            "error": f"{type(exc).__name__}: {exc}"[:300],
        }
    report = (completed.stderr or b"").decode("utf-8", "replace")
    integrated = re.findall(r"I:\s+([\d.\-inf]+) LUFS", report)
    peaks = re.findall(r"Peak:\s+([\d.\-inf]+) dBFS", report)
    raw = {
        "integrated": integrated[-1] if integrated else None,
        "true_peak": peaks[-1] if peaks else None,
    }

    def parsed(values):
        if not values:
            return None
        try:
            number = float(values[-1])
        except ValueError:
            return None
        return number if math.isfinite(number) else None

    lufs = parsed(integrated)
    peak = parsed(peaks)
    return {
        "status": "MEASURED" if lufs is not None else "PARTIAL",
        "integrated_lufs": lufs,
        "true_peak_dbfs": peak,
        "raw": raw,
        "error": None if lufs is not None else "ffmpeg 输出中未找到有效 Integrated loudness",
    }


def _analysis_summary(doc):
    facts = doc.get("facts") if isinstance(doc.get("facts"), dict) else {}
    loud = doc.get("loudness") if isinstance(doc.get("loudness"), dict) else {}
    return {
        "duration_seconds": _num(facts.get("duration")),
        "measured_bpm": _num(facts.get("bpm")),
        "bpm_candidates": facts.get("bpm_candidates") or [],
        "tested_half_double": facts.get("tested_half_double"),
        "first_downbeat_sec": facts.get("first_downbeat_sec"),
        "sample_rate": facts.get("sample_rate"),
        "low_energy_sec": facts.get("low_energy_sec") or [],
        "lufs_integrated": _num(loud.get("integrated_lufs")),
        "true_peak_dbfs": _num(loud.get("true_peak_dbfs")),
        "loudness_status": loud.get("status"),
        "bpm_verification": "ESTIMATED",
        "analysis_status": doc.get("analysis_status"),
    }


def _load_analysis(folder, receipt, actual_sha):
    """Return registered technical analysis only when bound to the current audio."""
    review = _load_review(receipt)
    meta = review.get("technical_analysis")
    if not isinstance(meta, dict):
        return {"status": "MISSING", "stale_reason": None, "summary": None,
                "note": "尚未运行现有音乐分析；不能用提示词推断生成事实"}
    path = Path(folder) / "analysis.json"
    if not path.is_file():
        return {"status": "STALE", "stale_reason": "ANALYSIS_FILE_MISSING",
                "summary": None, "file": "analysis.json"}
    if meta.get("sha256") and assets._sha256_file(path) != meta["sha256"]:
        return {"status": "STALE", "stale_reason": "ANALYSIS_FILE_CHANGED",
                "summary": None, "file": "analysis.json"}
    try:
        doc = _read(path)
    except (OSError, ValueError):
        return {"status": "STALE", "stale_reason": "ANALYSIS_FILE_UNREADABLE",
                "summary": None, "file": "analysis.json"}
    if not isinstance(doc, dict):
        return {"status": "STALE", "stale_reason": "ANALYSIS_FILE_INVALID",
                "summary": None, "file": "analysis.json"}
    if doc.get("audio_sha256") != actual_sha or (
        meta.get("audio_sha256") and meta.get("audio_sha256") != actual_sha
    ):
        return {"status": "STALE", "stale_reason": "AUDIO_CHANGED",
                "summary": None, "file": "analysis.json",
                "audio_sha256": doc.get("audio_sha256")}
    return {
        "status": "CURRENT",
        "stale_reason": None,
        "file": "analysis.json",
        "sha256": assets._sha256_file(path),
        "audio_sha256": actual_sha,
        "analyzed_at": doc.get("analyzed_at") or meta.get("analyzed_at"),
        "summary": _analysis_summary(doc),
        "methods": doc.get("methods") if isinstance(doc.get("methods"), dict) else {},
        "limitations": doc.get("limitations") if isinstance(doc.get("limitations"), list) else [],
    }


def analyze_candidate(root, key):
    """Run existing analysis on the candidate audio and bind results by SHA256."""
    key, folder, receipt = _candidate(root, key)
    audio = _audio_path(root, folder, receipt)
    start_sha = assets._sha256_file(audio)
    if receipt.get("sha256") != start_sha:
        raise ValueError("候选音频与回执 SHA256 不一致，拒绝把分析绑定到未确认音频")
    facts = run_bpm_analyzer(audio)
    loudness = measure_loudness(audio)
    if assets._sha256_file(audio) != start_sha:
        raise ValueError("分析期间候选音频发生变化，分析结果作废")
    now = _now()
    doc = {
        "schema": ANALYSIS_SCHEMA,
        "candidate_key": key,
        "audio_sha256": start_sha,
        "audio_file": audio.relative_to(Path(root).resolve()).as_posix(),
        "analyzed_at": now,
        "analysis_status": "COMPLETE" if (
            _num(facts.get("bpm")) is not None and loudness.get("integrated_lufs") is not None
        ) else "PARTIAL",
        "facts": {
            "duration": _num(facts.get("duration")),
            "sample_rate": facts.get("sample_rate"),
            "bpm": _num(facts.get("bpm")),
            "beat_sec": facts.get("beat_sec"),
            "bar_sec": facts.get("bar_sec"),
            "phrase_sec": facts.get("phrase_sec"),
            "first_downbeat_sec": facts.get("first_downbeat_sec"),
            "bpm_candidates": facts.get("bpm_candidates") or [],
            "tested_half_double": facts.get("tested_half_double"),
            "low_energy_sec": facts.get("low_energy_sec") or [],
        },
        "loudness": loudness,
        "methods": {
            "bpm": {
                "tool": "tools/audio-lyric-splitter/scripts/analyze_audio.py",
                "capability": "creative.music_analysis (DICI)",
                "authority": "ESTIMATE",
                "note": BPM_METHOD_NOTE,
            },
            "loudness": {
                "tool": "ffmpeg -af ebur128=peak=true",
                "authority": "MEASUREMENT",
                "note": LOUDNESS_METHOD_NOTE,
            },
        },
        "limitations": [
            BPM_METHOD_NOTE,
            "自动分析不判断旋律是否动听、演唱是否到位或编曲是否合理；这些属于试听/AI 审核。",
        ],
    }
    analysis_path = folder / "analysis.json"
    assets.write_json_atomic(analysis_path, doc)
    analysis_sha = assets._sha256_file(analysis_path)
    summary = _analysis_summary(doc)
    review = _review_block(receipt)
    review["technical_analysis"] = {
        "file": "analysis.json",
        "sha256": analysis_sha,
        "audio_sha256": start_sha,
        "analyzed_at": now,
        "status": doc["analysis_status"],
        "summary": summary,
        "methods": doc["methods"],
    }
    receipt["review"] = review
    _write_receipt(folder, receipt)
    return {
        "schema": ANALYSIS_SCHEMA,
        "candidate_key": key,
        "audio_sha256": start_sha,
        "analysis_file": str(analysis_path),
        "analysis_sha256": analysis_sha,
        "analysis_status": doc["analysis_status"],
        "summary": summary,
        "methods": doc["methods"],
        "limitations": doc["limitations"],
    }


# ---------------------------------------------------------------------------
# Music Director intent and project tolerance (no global BPM threshold)
# ---------------------------------------------------------------------------

def _resolve_intent(root):
    try:
        return director_intent.resolve_for_project(Path(root), "music"), None
    except director_intent.DirectorIntentError as exc:
        return None, exc.as_dict()


def _raw_music_plan(root, resolved=None):
    paths = []
    if resolved and isinstance(resolved.get("master_path"), str):
        paths.append((resolved["master_path"], resolved.get("master_path")))
    for rel in director_intent.ROUTE_MASTERS["music"]:
        if all(rel != item[0] for item in paths):
            paths.append((rel, rel))
    for rel, _ in paths:
        path = _local(root, rel)
        if not path.is_file():
            continue
        try:
            doc = _read(path)
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict):
            return doc, rel
    return None, None


def _intent_baseline(resolved):
    return {
        "intent_sha256": resolved.get("intent_sha256"),
        "intent_dependency_sha256": resolved.get("intent_dependency_sha256"),
        "declared": resolved.get("declared"),
        "source": resolved.get("source"),
        "master_path": resolved.get("master_path"),
        "recorded_at": _now(),
    }


def _intent_recheck(review, resolved, error):
    baseline = review.get("intent_baseline") if isinstance(review.get("intent_baseline"), dict) else None
    current_sha = resolved.get("intent_sha256") if resolved else None
    current_dep = resolved.get("intent_dependency_sha256") if resolved else None
    row = {
        "recheck_required": False,
        "reason": "NO_BASELINE",
        "message": "尚未记录导演意图基线；运行 music-review 后将记录，后续意图变更会提示复核。",
        "baseline": baseline,
        "current_intent_sha256": current_sha,
        "current_intent_dependency_sha256": current_dep,
        "declared": resolved.get("declared") if resolved else None,
        "source": resolved.get("source") if resolved else None,
        "master_path": resolved.get("master_path") if resolved else None,
        "intent_changed": False,
        "upstream_dependency_changed": False,
        "error": error,
    }
    if error is not None:
        row["reason"] = "INTENT_UNREADABLE"
        row["recheck_required"] = bool(baseline)
        row["message"] = (
            "当前导演意图无法解析，不能确认与已记录基线一致；请先修复母稿再复核（不强制重新生成）。"
            if baseline else
            "当前导演意图无法解析；候选对账缺少第一层权威来源。"
        )
        return row
    if baseline is None:
        return row
    own_changed = baseline.get("intent_sha256") != current_sha
    dep_changed = baseline.get("intent_dependency_sha256") != current_dep
    row["intent_changed"] = own_changed
    row["upstream_dependency_changed"] = dep_changed
    if own_changed or dep_changed:
        row["recheck_required"] = True
        row["reason"] = "INTENT_CHANGED" if own_changed else "UPSTREAM_DEPENDENCY_CHANGED"
        row["message"] = (
            "导演意图（或上游继承依赖）已变化：请复核现有候选与当前创作目标是否仍匹配，"
            "必要时再决定返修或重新生成；不强制重新生成。"
        )
    else:
        row["reason"] = "OK"
        row["message"] = "候选记录时的导演意图与当前母稿一致。"
    return row


def _tempo_tolerance(root, resolved, raw_plan, raw_rel):
    result = {
        "max_abs_percent": None,
        "source": None,
        "error": None,
        "note": "未声明项目明确容差；不设置全局 BPM 阈值，required 速度项保持 UNVERIFIED。",
    }
    if not isinstance(raw_plan, dict):
        return result
    criteria = raw_plan.get("acceptance_criteria")
    if criteria is None:
        return result
    if not isinstance(criteria, dict):
        result["error"] = "acceptance_criteria 必须是 JSON 对象"
        result["note"] = "项目容差配置无效，未采用任何阈值。"
        return result
    tempo = criteria.get("tempo", criteria.get("bpm"))
    if tempo is None:
        return result
    if not isinstance(tempo, dict) or "max_abs_percent" not in tempo:
        result["error"] = "acceptance_criteria.tempo 需要对象且包含 max_abs_percent"
        result["note"] = "项目容差配置无效，未采用任何阈值。"
        return result
    value = _num(tempo.get("max_abs_percent"))
    if value is None or value <= 0:
        result["error"] = "acceptance_criteria.tempo.max_abs_percent 必须是正数"
        result["note"] = "项目容差配置无效，未采用任何阈值。"
        return result
    result.update(
        max_abs_percent=value,
        source=f"{raw_rel}#acceptance_criteria.tempo.max_abs_percent",
        note="只适用于当前项目母稿声明的速度容差；不得推广为全局 BPM 合格线。",
    )
    return result


def _target_from_plan(raw_plan, raw_rel):
    """Read explicit target fields only; never infer defaults."""
    targets = {}
    if not isinstance(raw_plan, dict):
        return targets
    block = raw_plan.get("music_control") if isinstance(raw_plan.get("music_control"), dict) else {}
    plan_fields = {
        "tempo_bpm": (block.get("tempo") if isinstance(block.get("tempo"), dict) else {}).get("target_bpm"),
        "tonality": (block.get("tonality") if isinstance(block.get("tonality"), dict) else {}).get("target"),
        "meter": (block.get("meter") if isinstance(block.get("meter"), dict) else {}).get("target"),
        "language": (block.get("language") if isinstance(block.get("language"), dict) else {}).get("target"),
    }
    for key, value in plan_fields.items():
        if value is not None:
            targets[key] = {
                "value": _num(value) if key == "tempo_bpm" else value,
                "priority": None,
                "source": f"{raw_rel}#music_control.{ {'tempo_bpm': 'tempo'}.get(key, key) }",
            }
    # Common legacy music-plan fields, only when explicitly present.
    if "tempo_bpm" not in targets:
        tempo = raw_plan.get("tempo")
        value = None
        source = None
        if isinstance(tempo, dict):
            for name in ("target_bpm", "bpm", "target"):
                if tempo.get(name) is not None:
                    value, source = _num(tempo[name]), f"{raw_rel}.tempo.{name}"
                    break
        elif tempo is not None:
            value, source = _num(tempo), f"{raw_rel}.tempo"
        if value is None and raw_plan.get("bpm") is not None:
            value, source = _num(raw_plan.get("bpm")), f"{raw_rel}.bpm"
        if value is not None:
            targets["tempo_bpm"] = {"value": value, "priority": None, "source": source}
    mapping = {
        "tonality": ("key", "keyscale"),
        "meter": ("time_signature", "meter", "timesignature"),
        "language": ("language",),
    }
    for key, names in mapping.items():
        if key in targets:
            continue
        for name in names:
            if raw_plan.get(name) is not None:
                targets[key] = {
                    "value": raw_plan[name], "priority": None,
                    "source": f"{raw_rel}.{name}",
                }
                break
    return targets


def _director_targets(request, raw_plan, raw_rel):
    targets = {}
    control = request.get("music_control") if isinstance(request.get("music_control"), dict) else {}
    blocks = {
        "tempo_bpm": ("tempo", "target_bpm"),
        "tonality": ("tonality", "target"),
        "meter": ("meter", "target"),
        "language": ("language", "target"),
    }
    for name, (block_name, field) in blocks.items():
        block = control.get(block_name)
        if isinstance(block, dict) and block.get(field) is not None:
            raw_value = block[field]
            targets[name] = {
                "value": _num(raw_value) if name == "tempo_bpm" else raw_value,
                "raw": raw_value,
                "priority": block.get("priority"),
                "source": f"music-request.json#music_control.{block_name}.{field}",
                "origin": "candidate_music_control",
            }
    for name, row in _target_from_plan(raw_plan, raw_rel).items():
        if name not in targets:
            targets[name] = row
            targets[name]["origin"] = "music_plan"
    # Control-only requests (not in plan/master fields): keep them visible too.
    others = {}
    for name in ("score", "write_score", "score_output", "reference_audio", "whole_song", "plan_caption"):
        if isinstance(control.get(name), dict):
            others[name] = dict(control[name])
            others[name]["source"] = f"music-request.json#music_control.{name}"
    return targets, others


# ---------------------------------------------------------------------------
# Four-layer reconciliation
# ---------------------------------------------------------------------------

def _read_request(folder):
    path = Path(folder) / "music-request.json"
    if not path.is_file():
        return None, None, "MISSING"
    try:
        doc = _read(path)
    except (OSError, ValueError):
        return None, assets._sha256_file(path), "UNREADABLE"
    if not isinstance(doc, dict):
        return None, assets._sha256_file(path), "INVALID"
    return doc, assets._sha256_file(path), "CURRENT"


def _layer_submitted(folder, receipt, request):
    if request is None:
        return {
            "available": False,
            "source": "music-request.json",
            "note": "候选缺少 music-request.json，无法确认实际提交参数",
            "plan_fields": {},
            "priorities": {},
            "flags": {},
            "score_input": None,
            "plan_caption": None,
            "reference_audio": None,
            "ace_plan_file": None,
            "highlights": {},
        }
    ace_plan = request.get("ace_plan") if isinstance(request.get("ace_plan"), dict) else {}
    controls = request.get("ace_controls") if isinstance(request.get("ace_controls"), dict) else {}
    plan_file = Path(folder) / "ace-plan.txt"
    plan_meta = None
    if plan_file.is_file():
        actual = _sha_text(plan_file.read_text(encoding="utf-8"))
        expected = receipt.get("ace_plan_sha256") or ace_plan.get("plan_sha256")
        plan_meta = {
            "file": "ace-plan.txt",
            "sha256": actual,
            "matches_receipt": bool(expected and actual == expected),
            "note": "ace-plan.txt 是适配器提交给 ACE 的 plan 文件（不是模型内部计划）",
        }
    elif "ace_plan" in request or receipt.get("ace_plan_sha256"):
        plan_meta = {
            "file": "ace-plan.txt", "sha256": None, "matches_receipt": False,
            "note": "回执声明有 plan，但候选目录缺少 ace-plan.txt",
        }
    return {
        "available": True,
        "source": "music-request.json",
        "request_sha256": None,
        "backend": receipt.get("backend"),
        "mode": request.get("mode"),
        "plan_schema": ace_plan.get("schema"),
        "plan_fields": dict(ace_plan.get("fields") or {}) if isinstance(ace_plan.get("fields"), dict) else {},
        "priorities": dict(ace_plan.get("priorities") or {}) if isinstance(ace_plan.get("priorities"), dict) else {},
        "unspecified": list(ace_plan.get("unspecified") or []),
        "conflicts": ace_plan.get("conflicts"),
        "ace_plan_file": plan_meta,
        "score_input": controls.get("score"),
        "plan_caption": controls.get("plan_caption"),
        "reference_audio": controls.get("reference_audio"),
        "flags": dict(controls.get("flags") or {}) if isinstance(controls.get("flags"), dict) else {},
        "score_output_requested": controls.get("score_output"),
        "whole_song": controls.get("whole_song"),
        "limitations": controls.get("limitations") or [],
        "warnings": controls.get("warnings") or [],
        "highlights": {
            "prompt": request.get("prompt"),
            "seconds": request.get("seconds"),
            "seed": request.get("seed"),
            "has_lyrics": "lyrics" in request,
            "lyrics_sha256": _sha_text(request["lyrics"]) if isinstance(request.get("lyrics"), str) else None,
        },
    }


def _layer_model_plan(root, folder, receipt, request):
    model_plan = {
        "captured": False,
        "source": None,
        "captured_from": None,
        "session_id": None,
        "file": None,
        "sha256": None,
        "receipt_registered": False,
        "fields": None,
        "score_output": None,
        "note": MODEL_PLAN_NOTE,
        "error": None,
    }
    path = Path(folder) / "model-plan.json"
    if path.is_file():
        try:
            doc = _read(path)
        except (OSError, ValueError) as exc:
            model_plan["error"] = f"model-plan.json 无法读取：{exc}"
        else:
            if isinstance(doc, dict):
                fields = doc.get("fields") if isinstance(doc.get("fields"), dict) else doc
                picked = {
                    k: fields[k] for k in ace_adapter.PLAN_FIELDS
                    if isinstance(fields, dict) and k in fields
                }
                if picked:
                    actual = assets._sha256_file(path)
                    registered = receipt.get("model_plan")
                    registered_ok = bool(
                        isinstance(registered, dict)
                        and registered.get("file") == "model-plan.json"
                        and registered.get("sha256") == actual
                    )
                    model_plan.update(
                        captured=True,
                        source="model-plan.json",
                        captured_from=(
                            doc.get("source") if isinstance(doc.get("source"), str) else None
                        ),
                        session_id=(
                            doc.get("session_id") if isinstance(doc.get("session_id"), str) else None
                        ),
                        file="model-plan.json",
                        sha256=actual,
                        receipt_registered=registered_ok,
                        fields=picked,
                        note=(
                            "model-plan.json 是从 ACE run 输出捕获的模型内部计划"
                            "（0.4+ `run --json` 结果 plan 字段、旧版日志 Plan 行或会话 events.jsonl 回退），"
                            "哈希已登记在候选回执。"
                            if registered_ok else
                            "model-plan.json 存在于候选目录但未在回执登记哈希（可能为人工补充证据）。"
                        ),
                    )
                else:
                    model_plan["error"] = "model-plan.json 没有可识别的 ACE plan 字段"
            else:
                model_plan["error"] = "model-plan.json 顶层必须是对象"
    score_out = receipt.get("score_output")
    if isinstance(score_out, dict) and isinstance(score_out.get("file"), str):
        name = score_out["file"]
        if "/" in name or "\\" in name or name in ("", ".", ".."):
            model_plan["score_output"] = {
                "file": name, "status": "INVALID", "sha256": score_out.get("sha256"),
                "format": score_out.get("format"),
            }
        else:
            out_path = Path(folder) / name
            if not out_path.is_file():
                status, current = "MISSING", None
            else:
                current = assets._sha256_file(out_path)
                status = "CURRENT" if current == score_out.get("sha256") else "STALE"
            input_score = (
                (request.get("ace_controls") or {}).get("score")
                if isinstance(request.get("ace_controls"), dict)
                else None
            )
            input_sha = (
                input_score.get("sha256") if isinstance(input_score, dict) else None
            )
            if input_sha:
                same = current == input_sha
                provenance = (
                    "identical_to_input_score" if same else
                    "differs_from_input_score" if current else "MISSING"
                )
                note = (
                    "与输入乐谱 score.abc 字节一致；不能证明模型独立生成了乐谱，"
                    "来源与输入乐谱相同。"
                    if same else
                    "与输入乐谱 score.abc 不同；但仍未证明音频遵循该乐谱。"
                )
            else:
                provenance = "output_only_no_input_score"
                note = (
                    "未提供输入乐谱可比对；文件由 ACE --score-output 写出，"
                    "只证明输出来源，不代表它是音频实录转录。"
                )
            model_plan["score_output"] = {
                "file": name,
                "format": score_out.get("format"),
                "sha256": score_out.get("sha256"),
                "current_sha256": current,
                "status": status,
                "input_score_sha256": input_sha,
                "matches_input_score": (current == input_sha) if input_sha else None,
                "provenance": provenance,
                "note": note,
            }
    return model_plan


def _tempo_reconciliation(targets, submitted, model_plan, analysis_current, tolerance):
    target = targets.get("tempo_bpm")
    target_value = target.get("value") if isinstance(target, dict) else None
    submitted_bpm = (submitted.get("plan_fields") or {}).get("bpm")
    model_bpm = None
    if model_plan.get("captured") and isinstance(model_plan.get("fields"), dict):
        model_bpm = model_plan["fields"].get("bpm")
    measured = analysis_current.get("measured_bpm") if analysis_current else None
    row = {
        "target_bpm": target_value,
        "target_source": target.get("source") if isinstance(target, dict) else None,
        "target_priority": target.get("priority") if isinstance(target, dict) else None,
        "submitted_bpm": submitted_bpm,
        "model_plan_bpm": model_bpm,
        "model_plan_captured": bool(model_plan.get("captured")),
        "measured_bpm": measured,
        "measured_method": "ESTIMATE: audio-lyric-splitter analyze_audio.py" if measured is not None else None,
        "bpm_candidates": analysis_current.get("bpm_candidates") if analysis_current else [],
        "method_note": BPM_METHOD_NOTE,
        "deviation_from_target_bpm": None,
        "deviation_from_target_percent": None,
        "project_tolerance_percent": tolerance.get("max_abs_percent"),
        "tolerance_source": tolerance.get("source"),
        "tolerance_error": tolerance.get("error"),
        "tolerance_evaluation": "NOT_MEASURED",
        "status": "NO_TARGET",
        "required": bool(isinstance(target, dict) and target.get("priority") == "required"),
        "required_satisfied": None,
        "note": "",
    }
    chain = {
        "target": target_value,
        "submitted": submitted_bpm,
        "model_plan": model_bpm,
        "measured": measured,
        "target_to_submitted": None,
        "submitted_to_model_plan": None,
        "model_plan_to_measured": None,
        "target_to_measured": None,
        "target_to_measured_percent": None,
    }
    if target_value is not None and submitted_bpm is not None:
        chain["target_to_submitted"] = round(_num(submitted_bpm) - _num(target_value), 3)
    if submitted_bpm is not None and model_bpm is not None:
        chain["submitted_to_model_plan"] = round(_num(model_bpm) - _num(submitted_bpm), 3)
    if model_bpm is not None and measured is not None:
        chain["model_plan_to_measured"] = round(_num(measured) - _num(model_bpm), 3)
    if target_value is not None and measured is not None:
        delta = _num(measured) - _num(target_value)
        chain["target_to_measured"] = round(delta, 3)
        if _num(target_value):
            chain["target_to_measured_percent"] = round(delta / _num(target_value) * 100, 3)
            row["deviation_from_target_percent"] = chain["target_to_measured_percent"]
        row["deviation_from_target_bpm"] = chain["target_to_measured"]
    row["chain"] = chain
    row["model_plan_note"] = None if model_plan.get("captured") else MODEL_PLAN_NOTE

    if target_value is None and measured is None:
        row["status"] = "UNVERIFIED"
        row["note"] = "未声明明确的目标 BPM，也没有可用实测值；不推导结论。"
        return row
    if target_value is None:
        row["status"] = "OBSERVED_NO_TARGET"
        row["note"] = "只有实测值；母稿/请求未声明明确目标 BPM。"
        return row
    if measured is None:
        row["status"] = "UNVERIFIED"
        row["tolerance_evaluation"] = "NOT_MEASURED"
        row["note"] = "目标已声明，但没有绑定当前音频哈希的实测 BPM；不能凭生成成功判定满足。"
        return row

    tol = tolerance.get("max_abs_percent")
    if tol is None:
        row["tolerance_evaluation"] = "NOT_SPECIFIED"
        row["status"] = "OBSERVED_NO_PROJECT_TOLERANCE"
        row["note"] = (
            "已测得与目标的偏差，但项目未声明速度容差，也没有全局 BPM 阈值；"
            "请由音乐导演按业务场景判断该偏差是否需要返修。"
        )
        if row["required"]:
            row["note"] += " required 控制项保持 UNVERIFIED（required_satisfied=null）。"
        return row
    within = abs(row["deviation_from_target_percent"]) <= tol + 1e-9
    row["tolerance_evaluation"] = "WITHIN" if within else "OUTSIDE"
    row["status"] = "WITHIN_PROJECT_TOLERANCE" if within else "OUTSIDE_PROJECT_TOLERANCE"
    if row["required"]:
        row["required_satisfied"] = bool(within)
    row["note"] = (
        "按当前项目 acceptance_criteria 的明确容差判定；BPM 为自动估计值，"
        "容差结论不推广到其他业务。"
    )
    return row


def _required_controls(request, tempo_row):
    control = request.get("music_control") if isinstance(request, dict) and isinstance(request.get("music_control"), dict) else {}
    rows = []
    for name, block in control.items():
        if not isinstance(block, dict) or block.get("priority") != "required":
            continue
        target = {k: v for k, v in block.items() if k != "priority"}
        entry = {
            "control": name,
            "priority": "required",
            "target": target,
            "submitted": None,
            "verification": "UNVERIFIED",
            "required_satisfied": None,
            "note": "当前脚本不测量该属性；生成成功不等于用户/导演要求已满足。",
        }
        if name == "tempo":
            entry.update(
                submitted=None,
                measured_bpm=tempo_row.get("measured_bpm"),
                submitted_bpm=tempo_row.get("submitted_bpm"),
                model_plan_bpm=tempo_row.get("model_plan_bpm"),
                deviation_from_target_percent=tempo_row.get("deviation_from_target_percent"),
                project_tolerance_percent=tempo_row.get("project_tolerance_percent"),
                tolerance_evaluation=tempo_row.get("tolerance_evaluation"),
                required_satisfied=tempo_row.get("required_satisfied"),
                verification=(
                    "MEASURED_WITHIN_PROJECT_TOLERANCE"
                    if tempo_row.get("tolerance_evaluation") == "WITHIN"
                    else "MEASURED_OUTSIDE_PROJECT_TOLERANCE"
                    if tempo_row.get("tolerance_evaluation") == "OUTSIDE"
                    else "UNVERIFIED"
                ),
                note=(
                    "已按项目明确容差核对速度。"
                    if tempo_row.get("tolerance_evaluation") in ("WITHIN", "OUTSIDE")
                    else "速度项未验证：缺少绑定当前音频的实测值或项目明确容差，不能仅凭生成成功判通过。"
                ),
            )
        rows.append(entry)
    total = len(rows)
    satisfied = sum(1 for row in rows if row["required_satisfied"] is True)
    deviated = sum(1 for row in rows if row["required_satisfied"] is False)
    unverified = sum(1 for row in rows if row["required_satisfied"] is None)
    return rows, {
        "total": total,
        "satisfied": satisfied,
        "deviated": deviated,
        "unverified": unverified,
        "verdict": (
            "NO_REQUIRED_CONTROLS" if total == 0 else
            "HAS_DEVIATION" if deviated else
            "ALL_REQUIRED_VERIFIED" if unverified == 0 else "UNVERIFIED_REQUIRED_CONTROLS"
        ),
        "note": "只有带项目明确容差且已测得的控制项才可能 required_satisfied=true；其余保持 null/UNVERIFIED。",
    }


def _provenance(receipt, request):
    retake = receipt.get("retake") if isinstance(receipt.get("retake"), dict) else None
    parent = None
    if retake and isinstance(retake.get("parent"), dict):
        parent = dict(retake["parent"])
    elif isinstance(receipt.get("parent_candidate"), dict):
        parent = dict(receipt["parent_candidate"])
    mode = "retake" if retake or (isinstance(request, dict) and request.get("mode") == "retake") else "generation"
    origin = "retake" if mode == "retake" else "original_generation"
    return {
        "origin": origin,
        "mode": mode,
        "parent_candidate": parent,
        "retake": {
            k: retake.get(k) for k in ("request", "parent", "keeps", "regenerates",
                                       "not_supported", "resolution", "verification")
        } if retake else None,
        "note": (
            "Retake 是保留前缀、重新生成后段；不是任意区间精确编辑。"
            if mode == "retake" else "原始生成候选。"
        ),
    }


def _listening_summary(review, actual_sha):
    feedback = review["listening"].get("feedback") or []
    current, stale = [], []
    for entry in feedback:
        if not isinstance(entry, dict):
            continue
        if entry.get("audio_sha256") != actual_sha:
            stale.append({
                **entry,
                "stale": True,
                "stale_reason": "AUDIO_CHANGED",
            })
        else:
            current.append({**entry, "stale": False})
    verified = [e for e in current if e.get("audition_verified") is True]
    unverified = [e for e in current if e.get("audition_verified") is not True]
    status = "PROVIDED" if verified else "UNVERIFIED"
    return {
        "status": status,
        "verified_count": len(verified),
        "unverified_count": len(unverified),
        "stale_count": len(stale),
        "entries": current,
        "stale_entries": stale,
        "note": (
            "已有绑定当前音频的实际试听反馈；艺术结论仍由音乐导演解释。"
            if status == "PROVIDED" else
            "尚无具备实际听觉能力且绑定当前音频的试听证据；不得把文本/元数据审核当作试听，状态保持 UNVERIFIED。"
        ),
    }


# ---------------------------------------------------------------------------
# Listener feedback (timeline ranges + audio hash binding + capability)
# ---------------------------------------------------------------------------

def add_feedback(root, key, start, end, observation, reviewer=None, capability="unknown"):
    key, folder, receipt = _candidate(root, key)
    if capability not in CAPABILITIES:
        raise ValueError(f"capability 只能是 {' / '.join(CAPABILITIES)}")
    if not isinstance(observation, str) or not observation.strip():
        raise ValueError("试听反馈 observation 不能为空")
    audio = _audio_path(root, folder, receipt)
    actual_sha = assets._sha256_file(audio)
    if receipt.get("sha256") != actual_sha:
        raise ValueError("候选音频与回执 SHA256 不一致，不能写入试听反馈")
    start_value = _finite_number(start, "start 秒")
    if start_value < 0:
        raise ValueError("start 秒不能为负")
    duration = _audio_duration(receipt)
    if duration is None:
        analysis = _load_analysis(folder, receipt, actual_sha)
        if analysis["status"] == "CURRENT":
            duration = analysis["summary"].get("duration_seconds")
    if end in (None, ""):
        end_value = None
    else:
        end_value = _finite_number(end, "end 秒")
        if end_value <= start_value:
            raise ValueError("end 秒必须大于 start 秒")
        if duration is not None and end_value > duration + 0.5:
            raise ValueError(f"end 秒 {end_value} 超出候选时长 {duration:.3f}")
    if duration is not None and start_value > duration + 0.5:
        raise ValueError(f"start 秒 {start_value} 超出候选时长 {duration:.3f}")
    if reviewer is not None and (not isinstance(reviewer, str) or not reviewer.strip()):
        raise ValueError("reviewer 需要非空字符串")
    review = _review_block(receipt)
    feedback = review["listening"]["feedback"]
    entry = {
        "id": "fb-" + str(len(feedback) + 1),
        "start_seconds": start_value,
        "end_seconds": end_value,
        "open_ended": end_value is None,
        "observation": observation.strip(),
        "reviewer": (reviewer.strip() if isinstance(reviewer, str) and reviewer.strip() else "unspecified"),
        "capability": capability,
        "audition_verified": capability == "audio_capable",
        "audio_sha256": actual_sha,
        "created_at": _now(),
    }
    if not entry["audition_verified"]:
        entry["note"] = (
            "声明能力为 " + capability + "：不具备实际听觉能力或未确认具备；"
            "此条不构成已试听证据，整体状态保持 UNVERIFIED。"
        )
    feedback.append(entry)
    receipt["review"] = review
    _write_receipt(folder, receipt)
    summary = _listening_summary(review, actual_sha)
    return {
        "candidate_key": key,
        "audio_sha256": actual_sha,
        "entry": entry,
        "listening": {
            "status": summary["status"],
            "verified_count": summary["verified_count"],
            "unverified_count": summary["unverified_count"],
            "stale_count": summary["stale_count"],
            "note": summary["note"],
        },
    }


# ---------------------------------------------------------------------------
# Candidate decision (adopt / keep / retake / reject); record only, no gate
# ---------------------------------------------------------------------------

def record_decision(root, key, decision, reason, reviewer=None, at_seconds=None):
    key, folder, receipt = _candidate(root, key)
    if decision not in DECISIONS:
        raise ValueError("decision 只能是 " + " / ".join(DECISIONS))
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("候选决策 reason 不能为空")
    if reviewer is not None and (not isinstance(reviewer, str) or not reviewer.strip()):
        raise ValueError("reviewer 需要非空字符串")
    audio = _audio_path(root, folder, receipt)
    actual_sha = assets._sha256_file(audio)
    if receipt.get("sha256") != actual_sha:
        raise ValueError("候选音频与回执 SHA256 不一致，不能记录候选决策")
    status = DECISIONS[decision]
    retake = None
    if decision != "retake" and at_seconds is not None:
        raise ValueError("--at 仅用于 retake 决策")
    if decision == "retake":
        retake = {
            "at_seconds": None,
            "boundary_semantics": "保留前缀、重新生成后段；不是任意区间的精确局部编辑。",
            "not_supported": "不能把时间轴反馈直接转换为任意区间局部编辑；"
                             "Retake 只能选择保留前 N 秒并重生成其后的全部内容。",
            "verification": "UNVERIFIED",
            "feedback_relations": [],
        }
        if at_seconds is not None:
            at = _finite_number(at_seconds, "at_seconds")
            if not 0 < at < 600:
                raise ValueError("retake at_seconds 需要在 0–600 秒之间")
            retake["at_seconds"] = at
            retake["keeps"] = f"0–{at:g}s 前缀"
            retake["regenerates"] = f"{at:g}s 之后全部内容"
            retake["note"] = (
                "at_seconds 语义沿用 ACE 曲库歌曲的保留前缀秒数；"
                "若候选与曲库歌曲时间轴不同，请由音乐导演先确认对应关系。"
            )
            listening = _listening_summary(_review_block(receipt), actual_sha)
            for entry in listening["entries"]:
                start = entry.get("start_seconds")
                end = entry.get("end_seconds")
                if start is None:
                    continue
                if end is not None and end <= at:
                    relation = "fully_in_kept_prefix"
                elif start >= at:
                    relation = "inside_regenerated_suffix"
                else:
                    relation = "spans_cut_boundary"
                retake["feedback_relations"].append({
                    "id": entry.get("id"),
                    "start_seconds": start,
                    "end_seconds": end,
                    "relation": relation,
                    "note": (
                        "该反馈区间完全位于保留前缀内，Retake 不会重新生成它。"
                        if relation == "fully_in_kept_prefix" else
                        "该反馈区间位于重生成后段，可随 Retake 一起重做。"
                        if relation == "inside_regenerated_suffix" else
                        "该反馈区间跨越切点：切点之前保留、之后重生成，不是只改反馈区间。"
                    ),
                })
    review = _review_block(receipt)
    listening = _listening_summary(review, actual_sha)
    analysis = _load_analysis(folder, receipt, actual_sha)
    resolved, error = _resolve_intent(root)
    intent = _intent_recheck(review, resolved, error)
    entry = {
        "id": "decision-" + str(len(review["decisions"]) + 1),
        "status": status,
        "action": decision,
        "reason": reason.strip(),
        "reviewer": (reviewer.strip() if isinstance(reviewer, str) and reviewer.strip() else "unspecified"),
        "audio_sha256": actual_sha,
        "decided_at": _now(),
        "evidence_at_decision": {
            "technical_analysis": analysis.get("status"),
            "listening_status": listening.get("status"),
            "verified_listening_count": listening.get("verified_count"),
            "stale_listening_count": listening.get("stale_count"),
            "intent_recheck_required": intent.get("recheck_required"),
        },
    }
    if retake is not None:
        entry["retake"] = retake
    review["decisions"].append(entry)
    review["decision"] = entry
    receipt["review"] = review
    receipt["status"] = status
    _write_receipt(folder, receipt)
    return {
        "candidate_key": key,
        "status": status,
        "decision": entry,
        "audio_sha256": actual_sha,
        "evidence_at_decision": entry["evidence_at_decision"],
    }


# ---------------------------------------------------------------------------
# Review snapshot, intent recheck and candidate comparison
# ---------------------------------------------------------------------------

def review_candidate(root, key, persist=True, ack_intent=False):
    key, folder, receipt = _candidate(root, key)
    audio = _audio_path(root, folder, receipt)
    actual_sha = assets._sha256_file(audio)
    receipt_sha = receipt.get("sha256")
    matches = actual_sha == receipt_sha
    review = _review_block(receipt)
    resolved, intent_error = _resolve_intent(root)
    raw_plan, raw_rel = _raw_music_plan(root, resolved)
    request, request_sha, request_status = _read_request(folder)

    if persist:
        if ack_intent and resolved is None:
            raise ValueError("当前导演意图无法解析，不能确认意图复核基线")
        if ack_intent:
            review["intent_baseline"] = _intent_baseline(resolved)
            review["intent_acknowledged_at"] = _now()
        elif not isinstance(review.get("intent_baseline"), dict) and resolved is not None:
            review["intent_baseline"] = _intent_baseline(resolved)
        receipt["review"] = review

    intent_recheck = _intent_recheck(review, resolved, intent_error)
    analysis = _load_analysis(folder, receipt, actual_sha)
    summary = analysis.get("summary") if analysis.get("status") == "CURRENT" else None
    tolerance = _tempo_tolerance(root, resolved, raw_plan, raw_rel) if raw_plan else {
        "max_abs_percent": None, "source": None, "error": None,
        "note": "未找到可读取的 music-plan.json，不设置全局 BPM 阈值。",
    }
    targets, control_others = _director_targets(request or {}, raw_plan, raw_rel)
    submitted = _layer_submitted(folder, receipt, request)
    if isinstance(submitted, dict):
        submitted["request_sha256"] = request_sha
        submitted["request_status"] = request_status
    model_plan = _layer_model_plan(root, folder, receipt, request)
    tempo_row = _tempo_reconciliation(targets, submitted, model_plan, summary, tolerance)
    required_rows, required_summary = _required_controls(request or {}, tempo_row)
    listening = _listening_summary(review, actual_sha)

    duration_seconds = None
    duration_source = None
    if summary and summary.get("duration_seconds") is not None:
        duration_seconds = summary["duration_seconds"]
        duration_source = "technical_analysis"
    elif _audio_duration(receipt) is not None:
        duration_seconds = _audio_duration(receipt)
        duration_source = "receipt.audio"
    layer4 = {
        "authority": "生成事实（实际音频分析及试听证据）",
        "audio_sha256": actual_sha,
        "receipt_sha256": receipt_sha,
        "matches_receipt": matches,
        "duration_seconds": duration_seconds,
        "duration_source": duration_source,
        "technical_analysis": {
            "status": analysis.get("status"),
            "stale_reason": analysis.get("stale_reason"),
            "summary": summary,
            "methods": analysis.get("methods") if analysis.get("status") == "CURRENT" else {},
        },
        "listening": {
            "status": listening.get("status"),
            "verified_count": listening.get("verified_count"),
            "unverified_count": listening.get("unverified_count"),
            "stale_count": listening.get("stale_count"),
        },
    }
    layer1 = {
        "authority": "Music Director（第一层：创作目标）",
        "available": resolved is not None,
        "declared": resolved.get("declared") if resolved else False,
        "source": resolved.get("source") if resolved else None,
        "master_path": resolved.get("master_path") if resolved else (raw_rel if raw_rel else None),
        "intent_sha256": resolved.get("intent_sha256") if resolved else None,
        "intent_dependency_sha256": resolved.get("intent_dependency_sha256") if resolved else None,
        "intent": resolved.get("intent") if resolved else None,
        "strategy": resolved.get("strategy") if resolved else None,
        "direction": resolved.get("direction") if resolved else None,
        "style_brief_text": resolved.get("style_brief_text") if resolved else None,
        "review_focus": resolved.get("review_focus") if resolved else [],
        "inherited": resolved.get("inherited") if resolved else None,
        "error": intent_error,
        "targets": targets,
        "other_controls": control_others,
        "targets_origin": "candidate music_control 优先；否则取当前 music-plan 明确字段；不推断默认值",
    }
    layer2 = {
        "authority": "ACE Adapter（第二层：实际提交）",
        **(submitted if isinstance(submitted, dict) else {}),
    }
    layer3 = {
        "authority": "ACE 模型内部计划 / Score 产物（第三层）",
        **model_plan,
    }
    layers = {
        "director_target": layer1,
        "submitted": layer2,
        "model_plan": layer3,
        "generation_facts": layer4,
    }

    stored_decision = review.get("decision") if isinstance(review.get("decision"), dict) else None
    if stored_decision:
        valid = stored_decision.get("audio_sha256") == actual_sha
        decision_view = {
            **stored_decision,
            "valid": valid,
            "stale": not valid,
            "stale_reason": None if valid else "AUDIO_CHANGED",
        }
    else:
        decision_view = {
            "status": "UNDECIDED",
            "valid": True,
            "stale": False,
            "stale_reason": None,
            "reason": None,
            "audio_sha256": None,
        }
    snapshot = {
        "schema": REVIEW_SNAPSHOT_SCHEMA,
        "candidate_key": key,
        "reviewed_at": _now(),
        "backend": receipt.get("backend"),
        "receipt_status": receipt.get("status"),
        "audio": {
            "file": audio.name,
            "sha256": actual_sha,
            "receipt_sha256": receipt_sha,
            "matches_receipt": matches,
        },
        "generation_facts": {
            "backend": receipt.get("backend"),
            "model": "ace" if receipt.get("backend") == "ace" else receipt.get("backend"),
            "key": receipt.get("key"),
            "seed": (request or {}).get("seed"),
            "install_fingerprint": receipt.get("install_fingerprint"),
            "inputs": receipt.get("inputs"),
            "sha256": receipt_sha,
            "request_file": "music-request.json" if request is not None else None,
            "request_status": request_status,
            "request_sha256": request_sha,
            "receipt_fields": {
                k: receipt.get(k) for k in (
                    "backend", "key", "inputs", "install_fingerprint", "output",
                    "sha256", "audio", "status", "resource", "service",
                ) if k in receipt
            },
        },
        "provenance": _provenance(receipt, request),
        "technical_analysis": analysis,
        "listening": listening,
        "layers": layers,
        "reconciliation": {
            "four_layers": {
                "1_director_target": "Music Director",
                "2_submitted": "ACE Adapter",
                "3_model_plan": "ACE model plan / score artifacts",
                "4_generation_facts": "actual audio analysis + listening evidence",
            },
            "tempo_bpm": tempo_row,
            "required_controls": required_rows,
            "required_summary": required_summary,
            "model_plan_captured": bool(model_plan.get("captured")),
            "note": "四层分开记录，不把上层或提交值当作生成事实；脚本不计算艺术评分。",
        },
        "decision": decision_view,
        "decision_history_count": len(review["decisions"]),
        "intent_recheck": intent_recheck,
        "tolerance": tolerance,
        "notes": [
            BPM_METHOD_NOTE if summary else "尚无绑定当前音频的技术分析；BPM/响度为未测得。",
            "无项目明确容差时不存在全局 BPM 合格阈值；是否返修由音乐导演按业务判断。",
            "试听/艺术审核未执行时保持 UNVERIFIED，不能用提示词或生成成功代替。",
        ],
    }

    if persist:
        compact = {
            "reviewed_at": snapshot["reviewed_at"],
            "audio_sha256": actual_sha,
            "intent_recheck": {
                "recheck_required": intent_recheck.get("recheck_required"),
                "reason": intent_recheck.get("reason"),
                "current_intent_sha256": intent_recheck.get("current_intent_sha256"),
            },
            "tempo_bpm": {
                k: tempo_row.get(k) for k in (
                    "target_bpm", "submitted_bpm", "model_plan_bpm", "measured_bpm",
                    "deviation_from_target_percent", "project_tolerance_percent",
                    "tolerance_evaluation", "status", "required", "required_satisfied",
                )
            },
            "required_summary": required_summary,
            "technical_analysis_status": analysis.get("status"),
            "technical_analysis_stale_reason": analysis.get("stale_reason"),
            "listening_status": listening.get("status"),
            "decision_status": decision_view.get("status"),
            "decision_valid": decision_view.get("valid"),
            "model_plan_captured": bool(model_plan.get("captured")),
        }
        review["last_review"] = compact
        review["reconciliation"] = {
            "tempo_bpm": compact["tempo_bpm"],
            "required_summary": required_summary,
            "model_plan_captured": compact["model_plan_captured"],
        }
        receipt["review"] = review
        _write_receipt(folder, receipt)
    return snapshot


def compare_candidates(root, keys):
    if not isinstance(keys, (list, tuple)):
        raise ValueError("candidates 需要候选 key 列表")
    ordered = []
    for key in keys:
        key = _identity(key)
        if key in ordered:
            raise ValueError("候选 key 重复：" + key)
        ordered.append(key)
    if len(ordered) < 2:
        raise ValueError("至少需要两个候选才能比较")
    snapshots = {key: review_candidate(root, key, persist=False) for key in ordered}

    def metric_values(getter, numeric=False):
        values = {}
        for key in ordered:
            value = getter(snapshots[key])
            if numeric:
                value = _num(value)
            values[key] = value
        return values

    metrics = []
    numeric_specs = [
        ("measured_bpm", "bpm", lambda s: (s["technical_analysis"].get("summary") or {}).get("measured_bpm")
         if s["technical_analysis"].get("status") == "CURRENT" else None, "自动估计值，非绝对事实"),
        ("duration_seconds", "s", lambda s: s["layers"]["generation_facts"].get("duration_seconds"),
         "来自技术分析或回执 ffprobe 音频事实"),
        ("lufs_integrated", "LUFS", lambda s: (s["technical_analysis"].get("summary") or {}).get("lufs_integrated")
         if s["technical_analysis"].get("status") == "CURRENT" else None, "ffmpeg ebur128 测量"),
        ("true_peak_dbfs", "dBFS", lambda s: (s["technical_analysis"].get("summary") or {}).get("true_peak_dbfs")
         if s["technical_analysis"].get("status") == "CURRENT" else None, "ffmpeg ebur128 测量"),
    ]
    for name, unit, getter, note in numeric_specs:
        values = metric_values(getter, numeric=True)
        numbers = [v for v in values.values() if v is not None]
        metrics.append({
            "metric": name,
            "unit": unit,
            "values": values,
            "measured_count": len(numbers),
            "min": min(numbers) if numbers else None,
            "max": max(numbers) if numbers else None,
            "spread": round(max(numbers) - min(numbers), 3) if numbers else None,
            "differences_from_first": {
                key: (
                    round(values[key] - values[ordered[0]], 3)
                    if values[key] is not None and values[ordered[0]] is not None else None
                )
                for key in ordered
            },
            "note": note,
        })
    for name, getter, note in (
        ("decision_status", lambda s: s["decision"].get("status"), "候选采用/返修记录；脚本不自动判定"),
        ("decision_valid", lambda s: s["decision"].get("valid"), "音频哈希变化后旧决策失效"),
        ("listening_status", lambda s: s["listening"].get("status"), "无实际试听证据时保持 UNVERIFIED"),
        ("technical_analysis_status", lambda s: s["technical_analysis"].get("status"), "缺失或音频变化后不可继承"),
        ("intent_recheck_required", lambda s: s["intent_recheck"].get("recheck_required"), "导演意图变更复核提示"),
    ):
        metrics.append({
            "metric": name,
            "values": metric_values(getter),
            "note": note,
        })
    candidates = {}
    for key in ordered:
        snap = snapshots[key]
        candidates[key] = {
            "sha256": snap["audio"]["sha256"],
            "audio_matches_receipt": snap["audio"]["matches_receipt"],
            "backend": snap.get("backend"),
            "seed": snap["generation_facts"].get("seed"),
            "measured_bpm": (snap["technical_analysis"].get("summary") or {}).get("measured_bpm")
            if snap["technical_analysis"].get("status") == "CURRENT" else None,
            "duration_seconds": snap["layers"]["generation_facts"].get("duration_seconds"),
            "lufs_integrated": (snap["technical_analysis"].get("summary") or {}).get("lufs_integrated")
            if snap["technical_analysis"].get("status") == "CURRENT" else None,
            "true_peak_dbfs": (snap["technical_analysis"].get("summary") or {}).get("true_peak_dbfs")
            if snap["technical_analysis"].get("status") == "CURRENT" else None,
            "decision_status": snap["decision"].get("status"),
            "decision_valid": snap["decision"].get("valid"),
            "listening_status": snap["listening"].get("status"),
            "technical_analysis_status": snap["technical_analysis"].get("status"),
            "artistic_review": {
                "melody": ARTISTIC_PLACEHOLDER,
                "vocal_performance": ARTISTIC_PLACEHOLDER,
                "arrangement": ARTISTIC_PLACEHOLDER,
                "status": "UNVERIFIED",
                "note": "脚本不给出旋律/演唱/编曲的审美分数；由音乐导演/试听评审解释。",
            },
        }
    return {
        "schema": COMPARE_SCHEMA,
        "candidates": candidates,
        "order": ordered,
        "metrics": metrics,
        "artistic_review_note": "旋律、演唱、编曲等待试听字段只表示脚本未评估，不是负面评价。",
        "note": "脚本只整理事实、时间轴与数值差异；艺术判断与采用决定属于音乐导演和用户确认流程。",
    }