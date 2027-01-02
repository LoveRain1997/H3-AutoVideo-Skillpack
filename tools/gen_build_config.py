#!/usr/bin/env python3
"""Generate task/build-config.json from project facts, never from example JSON.

The rule this tool enforces:
  * script generates every field that can be derived from a project fact;
  * AI supplies only creative intent and facts a script cannot know;
  * a missing/ambiguous fact is an error, never a guessed default;
  * schema is the validation contract, not a copyable template.

Usage:
  python tools/gen_build_config.py <project>                # check only
  python tools/gen_build_config.py <project> --write        # write config + source trace
  python tools/gen_build_config.py <project> --write --preflight
  python tools/gen_build_config.py <project> --json

Sources:
  engine / mode / engine_lock     task/build-config.json written by project create
  segments / durations / order    scene source named by scenes.from
  prompts                          prompts/seg{nn}.md scan + H3 BODY check
  audio                            cuts_manifest.json or segment-plan.json audio_file
  references                      reference-map.json / scene ref_files
  engine capability               templates/tela/profiles.json + Tela workflow template
  workflows / video_map           Tela: derived from the real template;
                                  ComfyUI: must already be explicit workflow facts
  execution policy                existing config; Tela transport is filled only when absent

Exit codes: 0 OK / 1 facts or validation failed / 2 usage or I/O failed.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from h3_rules.prompt_contract import parse_prompt  # noqa: E402
from engine_limits import limits_for  # noqa: E402
import resolution_policy  # noqa: E402
import dance_jobs  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SCHEMA_PATH = REPO / "schemas" / "build-config.schema.json"
TELA_PROFILES = REPO / "templates" / "tela" / "profiles.json"
TELA_VIDEO = REPO / "templates" / "tela" / "tela-video-ref2va.json"
TELA_SOURCE = "skillpack://templates/tela/tela-video-ref2va.json"
PACKAGE_DEFAULTS = REPO / "config" / "project-defaults.json"
DEFAULT_FILES = {
    "director_plan": "task/drama/drama-plan.json",
    "cuts_manifest": "task/cuts_manifest.json",
    "segment_plan": "task/segment-plan.json",
}
TRANSFER_PLAN = "master/transfer-plan.json"
TRANSFER_POLICY_KEYS = ("transfer_motion", "transfer_camera", "transfer_identity",
                        "transfer_outfit", "transfer_background", "transfer_lighting")
MOTION_BACKGROUND_MITIGATIONS = ("direct_guide", "foreground_isolation", "pose_guidance",
                                 "masked_guide", "target_background_composite",
                                 "per_shot_regeneration")
MOTION_HIGH_RISK_MITIGATIONS = ("foreground_isolation", "pose_guidance", "masked_guide",
                                "target_background_composite", "per_shot_regeneration")


class GenError(Exception):
    pass


def read_json(path: Path, label: str):
    try:
        return json.loads(path.read_bytes().decode("utf-8-sig"))
    except FileNotFoundError:
        raise GenError(f"{label} 不存在：{path}")
    except ValueError as exc:
        raise GenError(f"{label} 不是合法 JSON：{path}（{exc}）")


def capability_resolution_trace(root: Path, engine: str,
                                errors: list[str], warnings: list[str]) -> dict | None:
    """Consume DICI resolution at the build boundary.

    DICI remains the owner of capability selection; build-config stays the
    execution config.  The generator does not invent a second selection.  It
    checks the resolved decision is not hard-blocked / from another engine and
    records the selected implementations in the source trace, so the chain is
    no longer a dead end.
    """
    path = root / "task" / "capability-resolution.json"
    requests = root / "task" / "capability-requests.json"
    if not path.is_file():
        if requests.is_file():
            errors.append("task/capability-requests.json 存在但没有 capability-resolution.json；"
                          "先跑 h3av capability resolve，不能跳过能力解析直接编译")
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        errors.append(f"task/capability-resolution.json 不是合法 JSON：{exc}")
        return None
    if not isinstance(doc, dict) or doc.get("schema") != "capability-resolution/v1":
        errors.append("task/capability-resolution.json 不是 capability-resolution/v1")
        return None
    summary = doc.get("summary") if isinstance(doc.get("summary"), dict) else {}
    if summary.get("hard_blocked") or any(
            item.get("necessity") == "hard" and item.get("outcome") != "satisfied"
            for item in doc.get("requests") or [] if isinstance(item, dict)):
        errors.append("capability-resolution.json 的 hard_blocked=true；"
                      "先解决 blocked/unknown 的硬能力，不能继续编译")
    resolved_engine = doc.get("engine")
    if resolved_engine and str(resolved_engine).lower() != engine:
        errors.append(f"capability-resolution.json 按 {resolved_engine} 解析，"
                      f"但 build-config.json 锁定 {engine}；两套引擎事实不能混用")
    selected = []
    for item in doc.get("requests") or []:
        choice = item.get("selected") if isinstance(item, dict) else None
        if isinstance(choice, dict):
            selected.append({
                "request_id": item.get("request_id"),
                "capability_id": item.get("capability_id"),
                "implementation_id": choice.get("implementation_id"),
                "kind": choice.get("kind"),
                "provider": choice.get("provider"),
            })
    return {
        "path": "task/capability-resolution.json",
        "sha256": sha(path),
        "engine": resolved_engine,
        "selected": selected,
    }


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)


def tela_facts() -> dict:
    """Read the one Tela capability source; do not restate its numbers elsewhere."""
    profiles = read_json(TELA_PROFILES, "Tela profiles")
    policy = ((profiles.get("vram_guidance") or {}).get("single_pass_policy") or {})
    frames = int(policy.get("single_pass_frames") or 0)
    fps = int(policy.get("fps") or 24)
    if frames <= 0:
        raise GenError("templates/tela/profiles.json 缺少 single_pass_policy.single_pass_frames")
    seconds = policy.get("single_pass_seconds")
    if seconds is None:
        seconds = round(frames / fps, 3)
    template = read_json(TELA_VIDEO, "Tela video template")
    node_id = None
    inputs = {}
    for nid, node in (template or {}).items():
        if isinstance(node, dict) and node.get("class_type") == "TelaVideo":
            node_id, inputs = str(nid), (node.get("inputs") or {})
            break
    if not node_id:
        raise GenError("Tela 视频模板缺少 class_type=TelaVideo 节点")
    image_slots = sum(1 for k in inputs if re.fullmatch(r"ref_image_\d+", k))
    video_slots = sum(1 for k in inputs if re.fullmatch(r"ref_video_\d+", k))
    return {
        "profiles": profiles,
        "frames": frames,
        "fps": fps,
        "seconds": float(seconds),
        "node_id": node_id,
        "inputs": inputs,
        "image_slots": image_slots,
        "video_slots": video_slots,
        "max_segment_seconds": float(policy.get("max_segment_seconds") or 600),
        "source_files": [TELA_PROFILES, TELA_VIDEO],
    }


def tela_capabilities(facts: dict) -> dict:
    return {
        "image_slots": facts["image_slots"],
        "audio_input": "supported" if any(k.startswith("ref_audio_") for k in facts["inputs"]) else "unsupported",
        "video_input": "supported" if facts["video_slots"] else "unsupported",
        # TelaVideo 直接接受任意 32 倍数宽高；画幅列表补入项目实际使用的 4:3，
        # 让显式画幅 + 智能清晰度（auto）可被构建器校验并推导尺寸。
        "aspect_ratio": {"status": "adjustable", "values": ["9:16 (Portrait Widescreen)",
                                                               "16:9 (Landscape Widescreen)", "1:1 (Square)",
                                                               "4:3"]},
        # 清晰度交给 Python 的智能清晰度策略（按实际生成任务时长计算）；推荐上限与档位只在
        # Tela 的 Provider Profile 维护，这里从 Profile 派生，不硬编码。
        # 硬约束只有宽高 32 倍数 / 帧数网格 / 模板槽位。
        "megapixels": {
            "status": "adjustable",
            "range": {"min": 0.1, "step": 0.01},
            "recommended_max": resolution_policy.recommended_max("tela"),
            "recommended_basis": resolution_policy.recommended_note("tela"),
        },
        "fps": {"status": "fixed", "values": [facts["fps"]]},
        "duration": {"status": "adjustable", "max_seconds": facts["seconds"],
                     "single_pass_frames": facts["frames"],
                     "windowed_long_video": True},
        "subtitles": "supported",
        "dialogue_audio": "supported",
    }


def _workflow_names(wf: dict) -> set[str]:
    """Return every name a workflow entry can be addressed by."""
    names: set[str] = set()
    for key in ("file", "source", "video_workflow"):
        value = wf.get(key)
        if isinstance(value, str) and value.strip():
            names.add(value.strip())
    for alias in wf.get("aliases") or []:
        if isinstance(alias, str) and alias.strip():
            names.add(alias.strip())
    return names


def _tela_primary_target(cfg: dict) -> str:
    current = cfg.get("video_workflow")
    target = current if isinstance(current, str) and current.strip() else "workflow.api.json"
    if target.startswith("skillpack://"):
        target = "workflow.api.json"
    return target


def tela_workflows(cfg: dict, facts: dict, *, reset: bool = False) -> list[dict]:
    """Build the Tela workflow list without destroying explicit user overrides.

    ``config generate`` is both a reader and a writer of build-config.json.  A
    full rebuild here used to silently erase ``set_inputs`` (checkpoint/quant/
    LoRA) and any extra workflow entry the project had added.  The generator
    now treats existing entries as facts and only fills missing keys; a
    destructive rebuild requires ``--reset-workflows``.
    """
    target = _tela_primary_target(cfg)
    default = {
        "file": target,
        "source": TELA_SOURCE,
        "aliases": ["workflow_first.api.json"] if target != "workflow_first.api.json" else [],
        "expect_output": facts["node_id"],
    }
    if reset:
        return [default]

    existing = [copy.deepcopy(wf) for wf in (cfg.get("workflows") or [])
                if isinstance(wf, dict)]
    if not existing:
        return [default]

    for wf in existing:
        wf.setdefault("source", TELA_SOURCE)
        wf.setdefault("aliases", [])
        wf.setdefault("expect_output", facts["node_id"])

    names = {target}
    if target == "workflow.api.json":
        names.add("workflow_first.api.json")
    if not any(_workflow_names(wf) & names for wf in existing):
        existing.insert(0, default)
    return existing


def _pick_video_workflow(cfg: dict, workflows: list[dict]) -> str:
    """Keep an explicit primary file when it still exists; otherwise pick the Tela template."""
    current = cfg.get("video_workflow")
    files = {wf.get("file") for wf in workflows if isinstance(wf.get("file"), str)}
    if isinstance(current, str) and current in files:
        return current
    for wf in workflows:
        if wf.get("source") == TELA_SOURCE and isinstance(wf.get("file"), str):
            return wf["file"]
    return str(workflows[0]["file"])


def tela_video_map(facts: dict) -> dict:
    inputs = facts["inputs"]
    out = {
        "prompt": {"node": facts["node_id"], "field": "prompt"},
        "seed": {"node": facts["node_id"], "field": "seed"},
        "seconds": {"node": facts["node_id"], "field": "frames",
                    "source": "seconds", "transform": "seconds_to_frames_17k5"},
        "video_output": {"node": facts["node_id"]},
    }
    if "width" in inputs:
        out["width"] = {"node": facts["node_id"], "field": "width"}
    if "height" in inputs:
        out["height"] = {"node": facts["node_id"], "field": "height"}
    if any(k.startswith("ref_image_") for k in inputs):
        # field 是“逐槽模板”，不是单槽事实。槽数由 image_slots 表达；
        # 写成 ref_image_0 会让读者误判 Tela 只支持一张参考图。
        out["image_input"] = {
            "node": facts["node_id"],
            "field": "ref_image_{i}",
            "placeholder_field": "ref_image_{i}",
            "slots": facts["image_slots"],
        }
    if any(k.startswith("ref_audio_") for k in inputs):
        out["audio_input"] = {"node": facts["node_id"], "field": "ref_audio_0"}
    if any(k.startswith("ref_video_") for k in inputs):
        out["video_input"] = {"node": facts["node_id"], "field": "ref_video_0"}
    # Native Ref2VA timecode pins must be available in the ordinary config
    # path as well as the per-mode template compiler. No invented slot.
    if "pins" in inputs:
        out["pins"] = {"node": facts["node_id"], "field": "pins", "source": "pins"}
    return out


def _load_manifest(root: Path) -> tuple[dict | None, list[str]]:
    """Load assets/manifest.json and verify identity, paths and hashes."""
    path = root / "assets" / "manifest.json"
    errors: list[str] = []
    if not path.is_file():
        return None, errors
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return None, [f"assets/manifest.json 不可读：{exc}"]
    if not isinstance(doc, dict) or doc.get("schema_version") != "asset-manifest/v1":
        return None, ["assets/manifest.json 不是 asset-manifest/v1"]
    by_id: dict[str, dict] = {}
    for i, asset in enumerate(doc.get("assets") or [], 1):
        if not isinstance(asset, dict):
            errors.append(f"assets/manifest.json assets[{i}] 不是对象")
            continue
        aid = asset.get("asset_id")
        if not isinstance(aid, str) or not aid.strip():
            errors.append(f"assets/manifest.json assets[{i}] 缺少 asset_id")
            continue
        if aid in by_id:
            errors.append(f"assets/manifest.json asset_id 重复：{aid}")
        by_id[aid] = asset
        rel_path = asset.get("path")
        if not isinstance(rel_path, str) or not rel_path.strip():
            errors.append(f"assets/manifest.json {aid} 缺少 path")
            continue
        file_path = (root / rel_path).resolve()
        try:
            file_path.relative_to(root.resolve())
        except ValueError:
            errors.append(f"assets/manifest.json {aid} 路径越出工程：{rel_path}")
            continue
        if not file_path.is_file():
            errors.append(f"assets/manifest.json {aid} 文件不存在：{rel_path}")
            continue
        want = asset.get("sha256")
        if not isinstance(want, str) or not re.fullmatch(r"[0-9a-f]{64}", want):
            errors.append(f"assets/manifest.json {aid} 缺少合法 sha256")
        elif sha(file_path) != want:
            errors.append(f"assets/manifest.json {aid} 素材已被修改，哈希失效：{rel_path}；重新登记后再生成")
    return {"doc": doc, "by_id": by_id}, errors


def _reference_map_path(root: Path) -> Path | None:
    for cand in (root / "reference-map.json", root / "task" / "reference-map.json"):
        if cand.is_file():
            return cand
    return None


def motion_policy_payload(root: Path) -> tuple[dict | None, str | None, list[str]]:
    """Read the director's motion_reference_policy from reference-map or its own task file."""
    errors: list[str] = []
    policy = None
    source = None
    task_path = root / "task" / "motion-reference-policy.json"
    if task_path.is_file():
        try:
            doc = json.loads(task_path.read_text(encoding="utf-8-sig"))
            policy = doc.get("motion_reference_policy", doc) if isinstance(doc, dict) else None
            source = "task/motion-reference-policy.json"
        except (OSError, ValueError) as exc:
            errors.append(f"task/motion-reference-policy.json 不可读：{exc}")
    rm = _reference_map_path(root)
    if policy is None and rm:
        try:
            doc = json.loads(rm.read_text(encoding="utf-8-sig"))
            if isinstance(doc, dict) and isinstance(doc.get("motion_reference_policy"), dict):
                policy = doc["motion_reference_policy"]
                source = rel(root, rm)
        except (OSError, ValueError) as exc:
            errors.append(f"reference-map.json 不可读：{exc}")
    if policy is not None and not isinstance(policy, dict):
        errors.append("motion_reference_policy 必须是对象")
        policy = None
    return policy, source, errors


def motion_policy_errors(root: Path, *, required: bool = True) -> tuple[dict | None, list[str]]:
    """Validate motion_reference_policy and whether its mitigation is actually available."""
    policy, source, errors = motion_policy_payload(root)
    manifest, manifest_errors = _load_manifest(root)
    errors.extend(manifest_errors)
    if policy is None:
        if required:
            errors.append(
                "E_MOTION_POLICY_MISSING: motion_transfer 使用源视频引导时必须声明 motion_reference_policy"
                "（reference-map.json 根字段或 task/motion-reference-policy.json）")
        return None, errors
    for key in TRANSFER_POLICY_KEYS:
        if key not in policy or not isinstance(policy.get(key), bool):
            errors.append(f"motion_reference_policy.{key} 必须是显式布尔值")
    if not isinstance(policy.get("background_risk"), str) \
            or policy.get("background_risk") not in ("low", "medium", "high"):
        errors.append("motion_reference_policy.background_risk 必须是 low / medium / high")
    mitigation = policy.get("mitigation")
    if mitigation not in MOTION_BACKGROUND_MITIGATIONS:
        errors.append("motion_reference_policy.mitigation 必须是 "
                      + " / ".join(MOTION_BACKGROUND_MITIGATIONS))
    risk = policy.get("background_risk")
    if policy.get("transfer_background") is True and risk in ("medium", "high"):
        errors.append("motion_reference_policy 禁止在 medium/high 背景风险下仍声明 transfer_background=true")
    if not isinstance(policy.get("mitigation_note"), str) or not policy["mitigation_note"].strip():
        if risk in ("medium", "high"):
            errors.append("motion_reference_policy.mitigation_note 需写明该风险的具体处理方式")
    asset_id = policy.get("mitigation_asset_id")
    if isinstance(asset_id, str) and asset_id.strip() and manifest and asset_id in manifest["by_id"]:
        asset = manifest["by_id"][asset_id]
        if asset.get("media") != "video":
            errors.append(f"E_MOTION_MITIGATION_ASSET_TYPE: {asset_id} 必须是 video 且已处理")
        else:
            policy["_resolved_mitigation_path"] = asset.get("path")
    if risk == "high" and mitigation == "direct_guide":
        errors.append("E_MOTION_BACKGROUND_RISK: 高风险源背景不得只用提示词/原视频直接引导；"
                      "需选择分割净化、姿态引导、遮罩局部引导、目标背景合成或高风险近景独立生成")
    if risk == "high" and mitigation in MOTION_HIGH_RISK_MITIGATIONS:
        if not isinstance(asset_id, str) or not asset_id.strip():
            errors.append(
                f"E_MOTION_MITIGATION_CAPABILITY_MISSING: 已选 {mitigation} 但未提供已处理的引导素材 "
                "mitigation_asset_id；当前本机没有可直接假装完成的背景净化执行器。"
                "请先产出净化/姿态/遮罩引导视频并用 asset_manager 登记为 video 素材")
        elif not manifest or asset_id not in manifest["by_id"]:
            errors.append(f"E_MOTION_MITIGATION_ASSET_UNREGISTERED: {asset_id} 未在 assets/manifest.json 登记")
        elif manifest["by_id"][asset_id].get("media") != "video":
            errors.append(f"E_MOTION_MITIGATION_ASSET_TYPE: {asset_id} 必须是 video 且已处理")
    return policy, [e for e in errors if e]


DANCE_GENERATION_MODES = ("ref2va", "i2va", "l2va", "fl2va")


def _dance_job_generation_strategy(shots: list[dict], sid: str, *, declared: dict | None = None) -> dict | None:
    """归一化一个 dance 生成 Job 的 generation_strategy。

    与 templates/build.py::_job_generation_strategy 同一语义：一个 Job 只允许一种
    生成模式；单镜头保留完整策略，多镜头只保留 mode；混用模式必须由导演先拆段。
    多 Job 段落可在 jobs[] 条目上声明本 Job 的策略；它只作用于该 Job 的镜头。
    """
    from_shots = []
    for shot in shots:
        if not isinstance(shot, dict):
            continue
        gs = shot.get("generation_strategy")
        if not isinstance(gs, dict) or not str(gs.get("mode") or "").strip():
            continue
        mode = str(gs["mode"]).strip().lower()
        if mode not in DANCE_GENERATION_MODES:
            raise GenError(f"{sid}: 未知生成模式 {gs.get('mode')!r}，只认 {'/'.join(DANCE_GENERATION_MODES)}")
        from_shots.append((shot, mode, gs))
    modes = list(dict.fromkeys(mode for _, mode, _ in from_shots))
    job_mode = None
    if declared is not None:
        if not isinstance(declared, dict) or not str(declared.get("mode") or "").strip():
            raise GenError(f"{sid}: jobs[].generation_strategy 必须是带 mode 的对象")
        job_mode = str(declared["mode"]).strip().lower()
        if job_mode not in DANCE_GENERATION_MODES:
            raise GenError(f"{sid}: 未知生成模式 {declared.get('mode')!r}，只认 {'/'.join(DANCE_GENERATION_MODES)}")
        if modes and any(m != job_mode for m in modes):
            raise GenError(f"{sid}: jobs[].generation_strategy.mode={job_mode} 与本 Job 镜头的 generation_strategy.mode "
                           f"{'/'.join(modes)} 冲突；请统一到同一 Job 的生成方式")
    if len(modes) > 1:
        raise GenError(f"{sid}: 同一生成段混用了多种 generation_strategy.mode {'/'.join(modes)}；"
                       "请按生成模式拆成不同段/Job，不要在一个 Job 内静默合并")
    if not modes and job_mode is None:
        return None
    if declared is not None:
        if len(shots) == 1:
            out = copy.deepcopy(declared)
            out["mode"] = job_mode
            return out
        return {"mode": job_mode}
    if len(shots) == 1 and len(from_shots) == 1:
        out = copy.deepcopy(from_shots[0][2])
        out["mode"] = modes[0]
        return out
    return {"mode": modes[0]}


def _slice_job_audio(src, job):
    """Prepare the audio in isolation. Only the enclosing transaction publishes it."""
    ext = src.suffix.lower()
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise GenError(f"{job['id']}: 多 Job 音频切片需要本机 ffmpeg")
    codec = {".wav": ["-c:a", "pcm_s16le"], ".mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
             ".m4a": ["-c:a", "aac", "-b:a", "192k"], ".flac": ["-c:a", "flac"],
             ".ogg": ["-c:a", "libvorbis", "-q:a", "5"]}[ext]
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder) / ("slice" + ext)
        cmd = [ffmpeg, "-nostdin", "-v", "error", "-progress", "pipe:1", "-ss", f"{job['start']:.6f}",
               "-i", str(src), "-t", f"{job['seconds']:.6f}", "-vn", *codec, str(tmp)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=120)
        except (OSError, subprocess.SubprocessError) as exc:
            raise GenError(f"{job['id']}: 音频切片失败：{exc}") from exc
        if proc.returncode or not tmp.is_file() or not tmp.stat().st_size:
            raise GenError(f"{job['id']}: 音频切片失败：{(proc.stderr or '').strip()[-300:]}")
        # ffmpeg can exit successfully with a header-only file or a truncated last cut.
        times = [int(s) for line in proc.stdout.splitlines() if line.startswith("out_time_us=")
                 and (s := line.partition("=")[2]).isdigit()]
        if not times or max(times) / 1e6 < job["seconds"] - (0.002 if ext in (".wav", ".flac") else 0.05):
            raise GenError(f"{job['id']}: 音频不足 {job['seconds']:g}s，请复核父切片 {src.name} 和起止时间")
        return tmp.read_bytes()


def derive_dance_segments(root: Path, storyboard_path: Path,
                          cuts_path: Path | None = None, *, audio_outputs=None) -> tuple[dict, dict]:
    """Derive task/segment-plan.json from storyboard Shot Timeline.

    task/storyboard.json（v2 最小执行合同）与 task/director-manuscript.md 是权威；
    本函数按 storyboard 真实镜头时间轴与 jobs_for_storyboard 派生 Job，
    不自动按乐句或时长拆分 Shot。
    cuts_manifest 仅提供显式音频文件路径（不猜测）。
    """
    sb = read_json(storyboard_path, "storyboard")
    if not isinstance(sb, dict) or sb.get("schema") != "storyboard/v2":
        raise GenError("task/storyboard.json 必须是 storyboard/v2（旧 storyboard/v1 已移除）")
    if not isinstance(sb.get("segments"), list) or not sb["segments"]:
        raise GenError("task/storyboard.json 缺少 segments")
    cuts_path = Path(cuts_path) if cuts_path is not None else root / "task/cuts_manifest.json"
    cuts = read_json(cuts_path, "cuts_manifest") if cuts_path.is_file() else {}
    cut_segs = cuts.get("segments") if isinstance(cuts, dict) and isinstance(cuts.get("segments"), list) else []
    ids = [s.get("id") if isinstance(s, dict) else None for s in sb["segments"]]
    if any(not isinstance(i, str) or not i.strip() for i in ids) or len(set(ids)) != len(ids):
        raise GenError("task/storyboard.json segments[].id 缺失或重复")
    if cuts_path.exists() and len(cut_segs) != len(ids):
        raise GenError("task/cuts_manifest.json segments 数量与 storyboard 不符")
    segments = []
    elapsed = 0.0
    root = Path(root).resolve()
    prior_path = root / DEFAULT_FILES["segment_plan"]
    try:
        prior = json.loads(prior_path.read_text(encoding="utf-8-sig"))["generated_from"]["audio_slices"]
    except (OSError, ValueError, TypeError, KeyError):
        prior = {}
    slices = {}
    parents = {}

    def track(source, job, field):
        name = dance_jobs.job_track(source, job, field)
        if name == source:
            return name
        src, dst = root / source, root / name
        if dst.resolve() != dst or name in slices or src.suffix.lower() not in (".wav", ".mp3", ".m4a", ".flac", ".ogg"):
            raise GenError(f"{job['id']}: 音频切片路径冲突或格式不支持 {name}")
        spec = dance_jobs.slice_inputs(parents[src], job)
        old = prior.get(name) if isinstance(prior, dict) else None
        if (isinstance(old, dict) and all(old.get(k) == v for k, v in spec.items())
                and dst.is_file() and dst.stat().st_size and old.get("sha256") == sha(dst)):
            spec["sha256"] = old["sha256"]
        elif audio_outputs is not None:
            data = _slice_job_audio(src, job)
            spec["sha256"] = hashlib.sha256(data).hexdigest()
            audio_outputs[name] = data
        slices[name] = spec
        return name

    import dance_singing
    import dance_reference_analysis as dra
    try:
        jobs = dance_jobs.jobs_for_storyboard(sb)
    except dance_jobs.DanceJobsError as exc:
        raise GenError(str(exc)) from exc
    direction = dra.direction(root, jobs=jobs)
    mixed_jobs = dance_jobs.has_explicit_jobs(sb)
    reference_declared = bool(direction.get("fusion")
                              or direction.get("mode") in ("reference_assisted", "fusion")
                              or direction.get("by_job") or direction.get("clips"))
    if direction["issues"] and reference_declared:
        raise GenError("E_REFERENCE_DIRECTION " + "；".join(direction["issues"]))
    by_segment = {}
    for job in jobs:
        by_segment.setdefault(job["segment_id"], []).append(job)
    for n, st in enumerate(sb["segments"], 1):
        if not isinstance(st, dict):
            raise GenError(f"storyboard 第 {n} 段不是对象")
        shots = [s for s in (st.get("shots") or []) if isinstance(s, dict)]
        shot_ends = [float(s["end"]) for s in shots if isinstance(s.get("end"), (int, float))]
        fallback_seconds = max(shot_ends) if shot_ends else sum(
            float(s.get("end") or 0) - float(s.get("start") or 0) for s in shots)
        seg_base = {
            "id": str(st.get("id") or f"S{n:02d}"),
            "seconds": float(st.get("seconds") or fallback_seconds),
            "shots": len(shots) or 1,
        }
        cut = cut_segs[n - 1] if cut_segs else {}
        sid, seconds = seg_base["id"], seg_base["seconds"]
        if not dance_jobs.cut_matches(cut, n, sid):
            raise GenError(f"cuts_manifest.segments[{n-1}] 段编号与 {sid} 不符")
        if not 0 < seconds < float("inf"):
            raise GenError(f"{sid} storyboard.seconds 须为有限正数")
        if (("start" in cut) != ("end" in cut)
                or ("start_sec" in cut) != ("end_sec" in cut)):
            raise GenError(f"{sid} cuts_manifest.start/end 必须成对提供")
        for row, fields in [(cut, {"seconds": seconds, "length": seconds, "duration": seconds,
                                   "duration_sec": seconds, "duration_seconds": seconds,
                                   "start_sec": elapsed, "end_sec": elapsed + seconds,
                                   "start": elapsed, "end": elapsed + seconds})]:
            for field, expected in fields.items():
                if field in row and (type(row[field]) not in (int, float)
                                     or not abs(row[field] - expected) <= 0.001):
                    raise GenError(f"{sid} cuts_manifest.{field}"
                                   f"={row[field]} 与 storyboard 预期 {expected:.3f}s 不符")
        elapsed += seconds
        audio_raw = cut.get("audio_file") or cut.get("file")
        if cut_segs and not audio_raw:
            raise GenError(f"{sid} cuts_manifest 缺少 audio_file/file")
        audio_rel = None
        if audio_raw:
            found = dance_singing.track_path(root, str(audio_raw), cut.get("audio_sha256"))
            if found is None or not found.resolve().is_relative_to(root.resolve()):
                raise GenError(f"{sid} cuts_manifest 音轨缺失或越界 {audio_raw}")
            parents[found.resolve()] = sha(found)
            if cut.get("audio_sha256") and parents[found.resolve()] != cut["audio_sha256"]:
                raise GenError(f"{sid} cuts_manifest 音轨内容已改变 {audio_raw}")
            audio_rel = found.resolve().relative_to(root.resolve()).as_posix()
        driver_raw = cut.get("audio_driver_file") or st.get("audio_driver_file")
        driver_rel = None
        if driver_raw:
            found = dance_singing.track_path(root, str(driver_raw), cut.get("audio_driver_sha256"))
            if found is None or not found.resolve().is_relative_to(root.resolve()):
                raise GenError(f"{sid} cuts_manifest 独立驱动轨缺失或越界 {driver_raw}")
            parents[found.resolve()] = sha(found)
            if cut.get("audio_driver_sha256") and parents[found.resolve()] != cut["audio_driver_sha256"]:
                raise GenError(f"{sid} cuts_manifest 独立驱动轨内容已改变 {driver_raw}")
            driver_rel = found.resolve().relative_to(root.resolve()).as_posix()
        ap = st.get("action_previsualization")
        vd = st.get("visual_dependencies")
        jobs = by_segment[st["id"]]
        explicit = not (len(jobs) == 1 and jobs[0]["legacy_single_job"])
        if explicit:
            if isinstance(ap, dict):
                raise GenError(f"{sid}: 多 Job 段落的 action_previsualization 必须写到 jobs[] 条目，使用 Job 内镜号")
            if isinstance(vd, list) and vd:
                raise GenError(f"{sid}: 多 Job 段落的 visual_dependencies 必须写到 jobs[] 条目，使用 Job 内镜号")
        for job in jobs:
            seg = copy.deepcopy(seg_base)
            if mixed_jobs or job["prompt_file"] != f"prompts/seg{n:02d}.md":
                # After a split or with explicit prompt path, bind the Job's real prompt file.
                seg["prompt_file"] = job["prompt_file"]
            if explicit:
                jid = job["id"]
                seg["id"] = jid
                seg["seconds"] = job["seconds"]
                seg["shots"] = len(job["shots"])
                # R1/R2: 同一 Shot 拆成多个 Job 时共享 shot_id；下游 Build/编译据此识别
                # Extend / AddGuide 是同一不中断镜头内部续接，而不是新剪辑镜头。
                if len(job["shots"]) == 1 and isinstance(job["shots"][0], dict) and job["shots"][0].get("id"):
                    seg["shot_id"] = str(job["shots"][0]["id"]).strip()
                contract = job["raw"].get("continuity_contract")
                if isinstance(contract, dict):
                    seg["continuity_contract"] = copy.deepcopy(contract)
                mode = job.get("continuity_mode") or st.get("continuity_mode")
                if mode:
                    seg["continuity_mode"] = str(mode).strip()
                if audio_rel:
                    seg["audio_file"] = track(audio_rel, job, "audio_file")
                audio_mode = job["raw"].get("audio_input_mode", "inherit")
                if audio_mode not in ("inherit", "delivery_only"):
                    raise GenError(f"{jid}: unknown audio_input_mode {audio_mode}")
                if audio_mode == "delivery_only" and not audio_rel:
                    raise GenError(f"{jid}: delivery_only requires a delivery track")
                if driver_rel and audio_mode == "inherit":
                    seg["audio_driver_file"] = track(driver_rel, job, "audio_driver_file")
                ap_job = job.get("action_previsualization")
                if isinstance(ap_job, dict):
                    seg["action_previsualization"] = copy.deepcopy(ap_job)
                vd_job = job.get("visual_dependencies")
                if isinstance(vd_job, list) and vd_job:
                    seg["visual_dependencies"] = copy.deepcopy(vd_job)
                gs = _dance_job_generation_strategy(job["shots"], jid, declared=job.get("generation_strategy"))
                if gs:
                    seg["generation_strategy"] = gs
            else:
                if audio_rel:
                    seg["audio_file"] = audio_rel
                if driver_rel:
                    seg["audio_driver_file"] = driver_rel
                if isinstance(ap, dict):
                    seg["action_previsualization"] = copy.deepcopy(ap)
                gs = _dance_job_generation_strategy(job["shots"], seg["id"])
                if gs:
                    seg["generation_strategy"] = gs
                if isinstance(vd, list) and vd:
                    seg["visual_dependencies"] = copy.deepcopy(vd)
            clip = direction["clips"].get(seg["id"])
            if clip:
                seg["video_ref"] = clip["file"]
            segments.append(seg)
    if any((root / name) in parents for name in slices):
        raise GenError("派生的 Job 音频路径与源切片重名，保留源文件")
    if audio_outputs is not None and any(sha(src) != digest for src, digest in parents.items()):
        raise GenError("切片期间音频源文件发生变化，未写入")
    sb_sha = sha(storyboard_path)
    out = {
        "schema_version": "segment-plan/v1",
        "generated_from": {
            "file": rel(root, storyboard_path),
            "sha256": sb_sha,
            "storyboard": rel(root, storyboard_path),
            "storyboard_sha256": sb_sha,
            **({"audio_slices": slices} if slices else {}),
        },
        "segments": segments,
    }
    derived_text = json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    fact = {
        "from": "segment_plan",
        "file": "task/segment-plan.json",
        "derived_from": rel(root, storyboard_path),
        "derived_from_sha256": sb_sha,
        "sha256": hashlib.sha256(derived_text.encode("utf-8")).hexdigest(),
        "generated": True,
    }
    return out, fact


def derive_transfer_segments(root: Path, transfer_path: Path) -> tuple[dict, dict]:
    """Derive task/segment-plan.json from the sole director authority: transfer-plan.json."""
    doc = read_json(transfer_path, "transfer-plan")
    if not isinstance(doc, dict) or doc.get("schema_version") != "transfer-plan/v1":
        raise GenError("master/transfer-plan.json 不是 transfer-plan/v1")
    raw_segments = doc.get("segments")
    if not isinstance(raw_segments, list) or not raw_segments:
        raise GenError("master/transfer-plan.json 缺少 segments")
    shot_spec = None
    if (doc.get("engine") or {}).get("name") in ("cf", "tela") or (root / "task/shot-spec.json").is_file():
        import source_timeline
        shot_spec, spec_issues = source_timeline.load_shot_spec(root)
        spec_issues = spec_issues or source_timeline.execution_issues(shot_spec, doc)
        if spec_issues:
            first = spec_issues[0]
            raise GenError(f"shot-spec 校验失败 [{first.get('code')}]: {first.get('reason')}"
                           + (f"（共 {len(spec_issues)} 项）" if len(spec_issues) > 1 else ""))
    policy, _, _ = motion_policy_payload(root)
    manifest, _ = _load_manifest(root)
    guide_path = None
    if isinstance(policy, dict) and isinstance(policy.get("_resolved_mitigation_path"), str):
        guide_path = policy["_resolved_mitigation_path"]
    elif isinstance(policy, dict) and policy.get("mitigation_asset_id") and manifest:
        asset = manifest["by_id"].get(str(policy["mitigation_asset_id"]))
        if asset and asset.get("media") == "video":
            guide_path = asset.get("path")
    source_video = guide_path or None
    source_asset_id = (policy or {}).get("mitigation_asset_id") if guide_path else None
    if not source_video and manifest:
        videos = [a for a in manifest["by_id"].values() if a.get("media") == "video"]
        rm = _reference_map_path(root)
        rm_doc = read_json(rm, "reference-map") if rm else {}
        vr = rm_doc.get("video_ref") if isinstance(rm_doc, dict) else None
        if isinstance(vr, dict):
            if vr.get("asset_id") and str(vr["asset_id"]) in manifest["by_id"]:
                source_asset_id = str(vr["asset_id"])
                source_video = manifest["by_id"][source_asset_id].get("path")
            elif isinstance(vr.get("path"), str) and (root / vr["path"]).is_file():
                source_video = vr["path"]
        elif isinstance(vr, str) and (root / vr).is_file():
            source_video = vr
        if not shot_spec and not source_video and len(videos) == 1:
            source_video = videos[0].get("path")
            source_asset_id = videos[0].get("asset_id")
    # A source window is relative to its own video. A global guide cannot
    # represent several distinct source clocks, including processed guides.
    direct_sources = {}
    if shot_spec:
        if not doc["engine"].get("video_slot"):
            source_video = source_asset_id = None
        elif len({row["source"] for row in raw_segments}) > 1:
            # 多源任务按每条段的 source 绑定自己的源视频切片；只有需要单条全局处理后
            # 引导（运动迁移高风险净化）且没有逐源映射时，才不能共享一条 guide。
            direct_sources = {s["source_id"]: s["file"] for s in shot_spec.get("sources") or []
                              if isinstance(s, dict) and s.get("source_id") and s.get("file")}
            if shot_spec.get("mode") == "motion_transfer":
                if (policy or {}).get("mitigation") in MOTION_HIGH_RISK_MITIGATIONS or guide_path:
                    raise GenError("E_SOURCE_GUIDE_AMBIGUOUS: 多源动作迁移的高风险净化引导需按源分别绑定，"
                                   "不能共享单条处理后引导")
                if (policy or {}).get("mitigation") == "direct_guide" and (policy or {}).get("background_risk") not in ("low", "medium"):
                    raise GenError("E_MOTION_BACKGROUND_RISK: 高风险源背景不得直接引导")
            source_video = source_asset_id = None
        elif (not source_video and shot_spec.get("mode") == "motion_transfer"
              and (policy or {}).get("mitigation") == "direct_guide"
              and policy.get("background_risk") in ("low", "medium")):
            direct_sources = {s["source_id"]: s["file"] for s in shot_spec["sources"]}
    segments = []
    for i, item in enumerate(raw_segments, 1):
        if not isinstance(item, dict):
            raise GenError(f"transfer-plan.segments[{i}] 不是对象")
        start, end = item.get("start"), item.get("end")
        if not isinstance(start, (int, float)) or isinstance(start, bool) \
                or not isinstance(end, (int, float)) or isinstance(end, bool) or end <= start:
            raise GenError(f"transfer-plan 段 {item.get('id')} 的 start/end 无效")
        seconds = round(float(end) - float(start), 6)
        if not math.isfinite(seconds) or seconds <= 0:
            raise GenError(f"transfer-plan 段 {item.get('id')} 的时长必须为有限正数，实际 {seconds:g}s")
        seg = {
            "id": item["id"],
            "seconds": seconds,
            "source": item.get("source"),
            "source_start": float(start),
            "source_end": float(end),
            "prompt_file": item.get("prompt_file"),
            "sequence_ids": item.get("sequence_ids"),
            "handoff_in": item.get("entry_state"),
            "handoff_out": item.get("exit_state"),
        }
        for key in ("continuity_anchor", "claim", "status", "generation_strategy", "action_previsualization"):
            if key in item:
                seg[key] = copy.deepcopy(item[key])
        if shot_spec is not None:
            import source_timeline
            src = next((s for s in shot_spec.get("sources") or []
                        if isinstance(s, dict) and s.get("source_id") == item.get("source")), None)
            overlaps = source_timeline._overlaps(src.get("shots") or [], float(start), float(end)) if src else []
            preserve = shot_spec["authority_policy"]["cuts"] == "preserve"
            if preserve and len(overlaps) == 1:
                seg["shot_id"] = overlaps[0].get("shot_id")
            prev_item = raw_segments[i - 2] if i >= 2 and isinstance(raw_segments[i - 2], dict) else None
            is_continuous = preserve and len(overlaps) == 1 and overlaps[0].get("kind") == "continuous_take"
            prev_cont = None
            if (prev_item and prev_item.get("source") == item.get("source")
                    and abs(float(prev_item.get("end", 0)) - float(start)) <= source_timeline.TOL):
                prev_gs = prev_item.get("generation_strategy") or {}
                if prev_gs.get("motion_bridge") == "chain" and any(sh["start"] < start < sh["end"] for sh in overlaps):
                    prev_cont = prev_gs.get("continuation")
                    is_continuous = True
            if is_continuous:
                contract = {"visual_continuity": "uninterrupted", "shot_type": "continuous_take"}
                if isinstance(prev_cont, dict):
                    mech = str(prev_cont.get("mechanism") or "")
                    if mech in ("addguide_chain", "windowed_long_video"):
                        contract["generation_preference"] = mech
                    if mech == "addguide_chain" and prev_cont.get("handoff_frames"):
                        contract["handoff_frames"] = prev_cont.get("handoff_frames")
                seg["continuity_contract"] = contract
        video = direct_sources.get(item["source"], source_video)
        if video:
            seg["video_ref"] = video
        segments.append(seg)
    transfer_sha = sha(transfer_path)
    out = {
        "schema_version": "segment-plan/v1",
        "generated_from": {
            "file": rel(root, transfer_path),
            "sha256": transfer_sha,
            "unit": doc.get("unit"),
            "sequence": doc.get("sequence"),
            "source_video": source_video,
            "source_asset_id": source_asset_id,
        },
        "segments": segments,
    }
    derived_text = json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    fact = {
        "from": "segment_plan",
        "file": "task/segment-plan.json",
        "derived_from": rel(root, transfer_path),
        "derived_from_sha256": transfer_sha,
        "sha256": hashlib.sha256(derived_text.encode("utf-8")).hexdigest(),
        "generated": True,
    }
    return out, fact


def collect_segments(root: Path, cfg: dict, *, audio_outputs=None) -> tuple[list[dict], str, dict]:
    sc = cfg.get("scenes") or {}
    src = sc.get("from")
    if not src:
        raise GenError("build-config.json 缺少 scenes.from")
    if src not in DEFAULT_FILES and src != "list":
        raise GenError(f"scenes.from 不支持 {src!r}")
    source = {"from": src}
    if src == "list":
        raw = sc.get("list") or []
        source["file"] = None
    else:
        path = root / (sc.get("file") or DEFAULT_FILES[src])
        derived_doc = None
        if src == "segment_plan" and cfg.get("mode") == "motion_transfer":
            transfer_path = root / TRANSFER_PLAN
            if transfer_path.is_file():
                derived_doc, source = derive_transfer_segments(root, transfer_path)
                path = root / DEFAULT_FILES["segment_plan"]
        elif src == "segment_plan" and cfg.get("mode") == "dance":
            storyboard_path = root / "task/storyboard.json"
            if storyboard_path.is_file():
                derived_doc, source = derive_dance_segments(root, storyboard_path, audio_outputs=audio_outputs)
                path = root / DEFAULT_FILES["segment_plan"]
        if derived_doc is not None:
            raw = derived_doc["segments"]
            source["_derived_doc"] = derived_doc
        else:
            if not path.is_file():
                raise GenError(f"段来源不存在：{path}")
            source.update({"file": rel(root, path), "sha256": sha(path)})
            raw = read_json(path, f"段来源 {src}")
        if src == "director_plan":
            import audio_production
            import audio_decision
            decision = audio_decision.resolve(raw)
            try:
                drive = audio_production.drive_tracks(root,raw,cfg)
            except (OSError, ValueError, KeyError) as exc:
                raise GenError(f"音轨未就绪，请核对 audio plan / compose：{exc}") from exc
            items = []
            for scene in raw.get("scenes") or []:
                for job in scene.get("jobs") or []:
                    jid = job.get("job_id") or job.get("id")
                    track = drive.get(jid) or {}
                    prior = ((sc.get("overrides") or {}).get(jid) or {}).get("audio_file")
                    for explicit in (prior, job.get("audio_file")):
                        if not explicit:
                            continue
                        path = Path(explicit).as_posix()
                        if path != track.get("file") and (drive or path.startswith("audio/mixes/")):
                            # A new music mix can relocate an unchanged generated dialogue slice.
                            if (track and re.fullmatch(r"audio/mixes/[0-9a-f]{64}/" + re.escape(jid) + r"\.drive\.wav", path)
                                    and audio_production.local(root, path).is_file()
                                    and sha(root / path) == track["sha256"]):
                                continue
                            raise GenError(f"{jid}: 旧 audio_file 与声音策略冲突，核对后移除旧覆盖")
                    sec_val = job.get("duration_seconds")
                    if sec_val is None:
                        sec_val = job.get("seconds")
                    if sec_val is None and isinstance(job.get("scene_time_range"), (list, tuple)) \
                            and len(job["scene_time_range"]) == 2 \
                            and all(isinstance(v, (int, float)) for v in job["scene_time_range"]):
                        sec_val = float(job["scene_time_range"][1]) - float(job["scene_time_range"][0])
                    if sec_val is None:
                        sids = [str(r) for r in (job.get("shot_refs") or [])]
                        all_shots = [s for s in (scene.get("shots") or []) if isinstance(s, dict)]
                        chosen = [s for s in all_shots if s.get("shot_id") in sids] or all_shots
                        durs = [(float(s["scene_end"]) - float(s["scene_start"]))
                                for s in chosen
                                if isinstance(s.get("scene_start"), (int, float))
                                and isinstance(s.get("scene_end"), (int, float)) and s["scene_end"] > s["scene_start"]]
                        if not durs:
                            durs = [float(s["duration_seconds"]) for s in chosen
                                    if isinstance(s.get("duration_seconds"), (int, float)) and s["duration_seconds"] > 0]
                        if durs:
                            sec_val = sum(durs)
                    row = {
                        "id": jid,
                        **({"dialogue_drive":track} if track else {}),
                        "audio_strategy": decision.get("strategy"),
                        "seconds": sec_val,
                        "scene_id": scene.get("scene_id") or scene.get("id"),
                        "audio_file": track.get("file") or job.get("audio_file"),
                        "voice_references": audio_production.voice_reference_bindings(root, raw, jid),
                        "shots": len(job.get("shot_refs") or []) or job.get("shots", 1),
                        "shot_id": (job["shot_refs"][0] if len(job.get("shot_refs") or []) == 1
                                    else job.get("shot_id")),
                        "continuity_mode": job.get("continuity_mode"),
                        "render_strategy": job.get("render_strategy"),
                    }
                    pf = job.get("prompt_path") or job.get("prompt_file")
                    if pf:
                        row["prompt_file"] = str(pf)
                    items.append(row)
            raw = items
        else:
            raw = (raw.get("segments") or []) if isinstance(raw, dict) else raw
    if not isinstance(raw, list) or not raw:
        raise GenError("段来源为空：没有可生成的段")
    items = []
    for n, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise GenError(f"第 {n} 个段不是对象")
        sid = item.get("id") or ((sc.get("id_format") or "S{:02d}").format(n))
        seconds = item.get("seconds")
        if seconds is None and isinstance(item.get("start"), (int, float)) \
           and isinstance(item.get("end"), (int, float)):
            seconds = float(item["end"]) - float(item["start"])
        if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or seconds <= 0:
            raise GenError(f"段 {sid} 缺少合法 seconds / start-end")
        items.append({**item, "id": str(sid), "seconds": float(seconds)})
    ids = [x["id"] for x in items]
    if len(ids) != len(set(ids)):
        dup = sorted({x for x in ids if ids.count(x) > 1})
        raise GenError(f"段 id 重复：{dup}；生成器不会替你改名")
    return items, src, source


def check_prompts(root: Path, cfg: dict, segments: list[dict]) -> tuple[list[dict], str]:
    sc = cfg.get("scenes") or {}
    pattern = sc.get("prompt_file") or ("prompts/job{nn}.md" if cfg.get("mode") == "drama" else "prompts/seg{nn}.md")
    rows = []
    for idx, item in enumerate(segments, 1):
        variables = {**item, "index": idx, "nn": f"{idx:02d}",
                     "prev_id": segments[idx - 2]["id"] if idx > 1 else ""}
        item_pattern = str(item.get("prompt_path") or item.get("prompt_file") or pattern)
        try:
            text_path = item_pattern.format(**variables) if "{" in item_pattern else item_pattern
        except KeyError as exc:
            raise GenError(f"prompt_file 模板缺变量 {exc}（段 {item['id']}）")
        path = root / text_path
        if not path.is_file():
            raise GenError(f"段 {item['id']} 的提示词不存在：{text_path}")
        raw = path.read_text(encoding="utf-8-sig")
        parsed = parse_prompt(raw)
        errors = [i for i in parsed.issues if i.severity == "ERROR"]
        if errors:
            raise GenError(f"段 {item['id']} 的提示词 {text_path}：" +
                           "；".join(i.message for i in errors))
        body = parsed.body
        if not body.strip():
            raise GenError(f"段 {item['id']} 的提示词 {text_path} 的 H3 BODY 为空")
        rows.append({"id": item["id"], "path": text_path, "sha256": sha(path),
                     "body_chars": len(body.strip())})
    return rows, pattern


def build_audio(root: Path, cfg: dict, segments: list[dict], source: str,
                errors: list[str], warnings: list[str], *, planned=()) -> tuple[list[str], list[str], list[dict]]:
    """Resolve explicit delivery and optional driver audio tracks; never invent a track name."""
    sc = cfg.get("scenes") or {}
    audio_files, driver_files = [], []
    copies = []
    need_copy = source == "cuts_manifest"

    def resolve_track(item: dict, field: str, required_manifest: bool) -> str:
        raw = item.get(field)
        if field == "audio_file" and not raw and source == "cuts_manifest":
            raw = item.get("file")
        if not raw:
            if required_manifest:
                errors.append(f"段 {item['id']} 在 cuts_manifest 中没有 audio_file；生成器不猜音轨")
            elif field == "audio_file":
                warnings.append(f"段 {item['id']} 没有 audio_file：若本段静默，"
                                "或由 H3 同步生成对白/环境声，属正常；否则请补显式音轨")
            return ""
        path = root / str(raw)
        if not path.is_file() and raw not in planned:
            errors.append(f"段 {item['id']} 的 {field} 不存在：{raw}")
            return ""
        rel = str(raw).replace("\\", "/")
        if need_copy:
            parent = path.parent.resolve()
            try:
                parent_rel = parent.relative_to(root.resolve()).as_posix()
            except ValueError:
                errors.append(f"段 {item['id']} 的音频不在工程目录内：{raw}")
                return ""
            cp = {"from": f"{parent_rel}/*{path.suffix}", "to": "segments/audio"}
            if cp not in copies:
                copies.append(cp)
        return rel

    for item in segments:
        audio_files.append(resolve_track(item, "audio_file", source == "cuts_manifest"))
        driver_files.append(resolve_track(item, "audio_driver_file", False))
    if need_copy and audio_files and all(audio_files):
        derive = dict(sc.get("derive") or {})
        derive.setdefault("audio_file", "segments/audio/{basename:file}")
        if driver_files and all(driver_files):
            derive.setdefault("audio_driver_file", "segments/audio/{basename:audio_driver_file}")
        sc["derive"] = derive
    return audio_files, driver_files, copies


ACTION_REF_ROLE = "action_storyboard"
ACTION_REF_CONTROLS = ("storyboard_panels", "reference_images")
ACTION_REF_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
_GLOBAL_SCOPES = ("", "全片", "all", "*")


def _is_action_asset(asset: dict) -> bool:
    if str(asset.get("role") or "").strip() == ACTION_REF_ROLE:
        return True
    roles = asset.get("roles")
    return isinstance(roles, list) and any(str(r).strip() == ACTION_REF_ROLE for r in roles)


def validate_refs(root: Path, cfg: dict, segment_ids: set[str], errors: list[str],
                  warnings: list[str]) -> list[str]:
    checked = []

    def check_file(raw, where):
        if not raw or not isinstance(raw, str):
            return
        p = root / raw
        if cfg.get("mode")=="drama" and Path(raw).as_posix().startswith("runtime_refs/"):
            errors.append(f"{where}: 不得手工填写运行时占位路径 {raw}，请只在 reference-map.per_segment 声明 runtime_refs")
        elif not p.is_file():
            errors.append(f"{where} 引用的文件不存在：{raw}")
        else:
            checked.append(raw)

    sc = cfg.get("scenes") or {}
    for where, block in (("scenes.defaults.ref_files", (sc.get("defaults") or {}).get("ref_files")),
                         ("scenes.derive.ref_files", (sc.get("derive") or {}).get("ref_files"))):
        for f in block or []:
            check_file(f, where)
    for rule in sc.get("when") or []:
        for f in ((rule.get("set") or {}).get("ref_files") or []):
            check_file(f, "scenes.when.ref_files")
    for sid, ov in (sc.get("overrides") or {}).items():
        for f in (ov.get("ref_files") or []):
            check_file(f, f"scenes.overrides.{sid}.ref_files")
    for role in ((cfg.get("user_options") or {}).get("reference_roles") or []):
        if isinstance(role, dict):
            check_file(role.get("file"), "user_options.reference_roles[].file")
            for sid in role.get("per_segment") or {}:
                if sid not in segment_ids:
                    errors.append(f"reference_roles.per_segment 指向不存在的段：{sid}")

    rm = _reference_map_path(root)
    manifest, manifest_errors = _load_manifest(root)
    errors.extend(manifest_errors)
    if rm:
        doc = read_json(rm, "reference-map.json")
        for i, asset in enumerate(doc.get("assets") or [], 1):
            if not isinstance(asset, dict):
                errors.append(f"reference-map.assets[{i}] 不是对象")
                continue
            raw = asset.get("source") or asset.get("file")
            aid = asset.get("asset_id")
            if manifest is not None:
                if not isinstance(aid, str) or not aid.strip():
                    errors.append(f"reference-map.assets[{i}] 缺少 asset_id：存在 assets/manifest.json 时"
                                  "参考权责必须指向已登记素材")
                elif aid not in manifest["by_id"]:
                    errors.append(f"reference-map.assets[{i}] asset_id={aid!r} 未在 assets/manifest.json 登记")
                else:
                    path = manifest["by_id"][aid].get("path")
                    if raw and (root / raw).resolve() != (root / path).resolve():
                        errors.append(f"reference-map.assets[{i}] source={raw!r} 与 manifest {aid} 的 path={path!r} 不一致")
                    raw = raw or path
            elif aid:
                errors.append(f"reference-map.assets[{i}] 使用 asset_id={aid!r} 但缺少 assets/manifest.json")
            check_file(raw, f"reference-map.assets[{i}]")
            if _is_action_asset(asset):
                # 动作分镜参考的有限权责：软参考（宫格/关键接触图），绑定到具体 Job，绝不
                # 全片继承、不当首帧、不冒充身份/服装/场景权威。
                label = asset.get("label") or f"assets[{i}]"
                control = str(asset.get("keyframe_control") or "")
                if control not in ACTION_REF_CONTROLS:
                    errors.append(f"reference-map.assets[{i}] {label}: action_storyboard 必须声明 "
                                  f"keyframe_control=storyboard_panels（动作宫格）或 reference_images"
                                  f"（单张关键接触姿态图），实际 {control or '未声明'}")
                scope = asset.get("effective_scope") or asset.get("scope")
                bits = list(scope) if isinstance(scope, (list, tuple)) else [scope]
                if any(str(x or "").strip().lower() in _GLOBAL_SCOPES or str(x or "").strip() == "全片"
                       for x in bits):
                    errors.append(f"reference-map.assets[{i}] {label}: action_storyboard 必须限定到"
                                  "具体 Job/镜头（如 job:S01 或 S01），不得全片生效")
                if not (asset.get("controls") and asset.get("forbid")):
                    errors.append(f"reference-map.assets[{i}] {label}: action_storyboard 必须同时声明 "
                                  "controls 与 forbid（只提供身体力学/间距/兵器轨迹/接触关系/反应姿态，"
                                  "不覆盖身份/服装/场景权威）")
                if isinstance(raw, str) and raw and Path(raw).suffix.lower() not in ACTION_REF_EXTS:
                    errors.append(f"reference-map.assets[{i}] {label}: action_storyboard 必须是图片文件，"
                                  f"实际 {raw}")
                if str(asset.get("temporal_role") or "") == "opening_keyframe":
                    errors.append(f"reference-map.assets[{i}] {label}: action_storyboard 不是开场首帧")
            for sid in asset.get("per_segment") or {}:
                if sid not in segment_ids:
                    errors.append(f"reference-map.assets[{i}].per_segment 指向不存在的段：{sid}")
        vr = doc.get("video_ref") if isinstance(doc, dict) else None
        if isinstance(vr, dict) and vr.get("asset_id"):
            if not manifest or vr["asset_id"] not in manifest["by_id"]:
                errors.append(f"reference-map.video_ref.asset_id={vr['asset_id']!r} 未在 assets/manifest.json 登记")
            else:
                asset = manifest["by_id"][vr["asset_id"]]
                if asset.get("media") != "video":
                    errors.append("reference-map.video_ref 必须引用 video 素材")
                if vr.get("path") and (root / vr["path"]).resolve() != (root / asset.get("path", "")).resolve():
                    errors.append("reference-map.video_ref.path 与 manifest path 不一致")
    else:
        warnings.append("未找到 reference-map.json；如果工程使用参考图，必须补上，不能用示例名代替")
    if cfg.get("mode") == "motion_transfer":
        _, policy_errors = motion_policy_errors(root, required=True)
        errors.extend(policy_errors)
    return checked


def merge_video_map(default: dict, existing: dict) -> dict:
    """Merge a generated Tela map with explicit per-key user overrides."""
    out = copy.deepcopy(default)
    if not isinstance(existing, dict):
        return out
    for key, value in existing.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = {**out[key], **copy.deepcopy(value)}
        else:
            out[key] = copy.deepcopy(value)
    return out


def package_output_defaults() -> dict:
    """Package-level output defaults, not engine facts.

    `config/project-defaults.json` used to be an orphan: documented but never
    read.  Reading it here makes the configured aspect and pixel budget explicit and
    traceable as ``package_default`` instead of silently inheriting whatever
    the engine template happened to ship with (for Tela: 832x480 landscape).
    """
    try:
        doc = read_json(PACKAGE_DEFAULTS, "config/project-defaults.json")
    except GenError:
        return {}
    if not isinstance(doc, dict):
        return {}
    return {k: doc[k] for k in ("aspect_ratio", "megapixels") if doc.get(k) is not None}


def output_contract(cfg):
    """Resolve the same output facts for editing, discovery and compilation."""
    import math
    caps = cfg.get("capabilities") or {}
    if cfg.get("engine") == "tela":
        caps = tela_capabilities(tela_facts())
    choices = (caps.get("aspect_ratio") or {}).get("values") or []
    output = cfg.get("output") or {}
    ratio = output.get("aspect_ratio")
    mp = output.get("megapixels")
    if ratio is not None and (not isinstance(ratio, str) or not ratio.strip()):
        raise ValueError("output.aspect_ratio 需要非空画幅名称")
    if ratio and choices and ratio not in choices:
        raise ValueError(f"task/build-config.json output.aspect_ratio={ratio!r} 不在工作流选项 {choices}")
    if mp is not None and not (isinstance(mp, str) and mp.strip().lower() == "auto"):
        limits = (caps.get("megapixels") or {}).get("range") or {}
        if (type(mp) not in (int, float) or not math.isfinite(mp) or mp <= 0
                or mp < (limits.get("min") or 0) or (limits.get("max") is not None and mp > limits["max"])):
            raise ValueError(f"task/build-config.json output.megapixels={mp!r} 无效，范围 {limits}")
    return dict(aspect_ratio=ratio, supported_ratios=choices, megapixels=mp,
                width=output.get("width"), height=output.get("height"),
                source="workflow" if choices else "unverified")


def apply_output_defaults(cfg: dict, source_fields: dict, warnings: list[str]) -> None:
    """Fill only absent output fields; never overwrite an explicit user choice.

    A user-declared width/height is a complete size decision and must not be
    mixed with a package aspect/MP.  A quality_profile is also complete: its MP
    is derived by build.py, so we do not inject a competing megapixels value.
    """
    defaults = package_output_defaults()
    if not defaults:
        warnings.append("config/project-defaults.json 不可读；output 画幅/清晰度需显式声明")
        return
    out = dict(cfg.get("output") or {})
    sources = dict(out.get("sources") or {})
    has_explicit_size = out.get("width") is not None and out.get("height") is not None
    inserted = []
    if not has_explicit_size:
        if out.get("aspect_ratio") is None and defaults.get("aspect_ratio") is not None:
            out["aspect_ratio"] = defaults["aspect_ratio"]
            sources["aspect_ratio"] = "package_default"
            inserted.append("aspect_ratio")
        if out.get("quality_profile") is None \
                and out.get("megapixels") is None and defaults.get("megapixels") is not None:
            out["megapixels"] = defaults["megapixels"]
            sources["megapixels"] = "package_default"
            inserted.append("megapixels")
    if inserted:
        out["sources"] = sources
        cfg["output"] = out
        source_fields["output"] = (
            "config/project-defaults.json（" + ", ".join(inserted)
            + "；未覆盖显式 output）")


def apply_tela(cfg: dict, facts: dict, source_fields: dict,
               *, reset_workflows: bool = False) -> None:
    caps = tela_capabilities(facts)
    workflows = tela_workflows(cfg, facts, reset=reset_workflows)
    cfg["workflows"] = workflows
    cfg["video_workflow"] = _pick_video_workflow(cfg, workflows)
    cfg["video_map"] = merge_video_map(tela_video_map(facts),
                                       cfg.get("video_map") if isinstance(cfg.get("video_map"), dict) else {})
    cfg["capabilities"] = caps
    cfg["max_segment_seconds"] = facts["max_segment_seconds"]
    output = dict(cfg.get("output") or {})
    output.setdefault("dir", "segments")
    output["align"] = 32            # Tela 的宽高硬约束，不是用户可省略的默认值
    cfg["output"] = output
    defaults = dict(cfg.get("defaults") or {})
    defaults["fps"] = facts["fps"]
    cfg["defaults"] = defaults
    policy = dict(cfg.get("execution_policy") or {})
    policy.setdefault("tela_transport", "cli")
    policy.setdefault("tela_bin", "")
    policy.setdefault("tela_models", "")
    policy.setdefault("tela_workdir", "")
    cfg["execution_policy"] = policy
    source_fields.update({
        "workflows": "templates/tela/profiles.json + tela-video-ref2va.json；保留现有 set_inputs / 额外 workflow",
        "video_map": "TelaVideo 节点生成；保留现有 video_map 键覆盖",
        "capabilities": "templates/tela/profiles.json single_pass_policy",
        "max_segment_seconds": "templates/tela/profiles.json",
        "output": "Tela 宽高 32 对齐（构建硬约束）",
        "execution_policy": "现有配置；缺失通道填 cli，不写机器路径",
    })


def validate_config(root: Path, cfg: dict, segments: list[dict], errors: list[str]) -> None:
    try:
        import jsonschema
        schema = read_json(SCHEMA_PATH, "build-config schema")
        resolver = jsonschema.RefResolver(base_uri=(REPO / "schemas").as_uri() + "/",
                                          referrer=schema)
        jsonschema.validate(cfg, schema, resolver=resolver)
    except ImportError:
        errors.append("缺少 jsonschema，无法执行配置 Schema 校验（安装后重试）")
    except Exception as exc:
        errors.append(f"配置 Schema 校验失败：{exc}")

    for wf in cfg.get("workflows") or []:
        if not isinstance(wf, dict):
            errors.append("workflows 项不是对象")
            continue
        src = wf.get("source")
        if src and str(src).startswith("skillpack://"):
            path = REPO / str(src)[len("skillpack://"):]
            if not path.is_file():
                errors.append(f"workflows.source 包内文件不存在：{src}")
        elif src:
            if not (root / str(src)).is_file():
                errors.append(f"workflows.source 不存在：{src}")
    limits = limits_for(cfg.get("engine"))
    fps = int((cfg.get("defaults") or {}).get("fps")
              or (cfg.get("output") or {}).get("fps") or 24)
    if limits.engine == "tela":
        import tela_window_plan as tw
        ordinary_seconds = tw.ordinary_single_pass_seconds(fps)
        ordinary_frames = tw.ordinary_single_pass_frames(fps)
    overrides = (cfg.get("scenes") or {}).get("overrides") or {}
    def _check_driver_binding(label: str, vm: dict):
        drv, aud = vm.get("audio_driver_input"), vm.get("audio_input")
        if not isinstance(drv, dict) or not drv.get("node"):
            errors.append(f"{label}: 配置了 audio_driver_file，但 video_map 缺少 audio_driver_input 映射")
        elif (isinstance(aud, dict) and str(aud.get("node")) == str(drv.get("node"))
              and str(aud.get("field") or "audio") == str(drv.get("field") or "audio")):
            errors.append(f"{label}: video_map.audio_driver_input 与 audio_input 指向同一节点字段；双音轨必须分开两个 LoadAudio")
    for item in segments:
        sid = item["id"]
        override = overrides.get(sid) or {}
        has_driver = False
        for raw in (item.get("audio_driver_file"), override.get("audio_driver_file")):
            if not raw:
                continue
            has_driver = True
            if not (root / str(raw)).is_file():
                errors.append(f"段 {sid} 的 audio_driver_file 不存在：{raw}")
        if has_driver:
            # Scene-level video_map is authoritative for that Job; otherwise inherit top.
            effective_vm = override.get("video_map") or cfg.get("video_map") or {}
            _check_driver_binding(f"段 {sid}", effective_vm)
    import generation_strategy as gs
    effective = [{**item, **(((cfg.get("scenes") or {}).get("overrides") or {}).get(item["id"]) or {})}
                 for item in segments]
    extend_jobs = set()
    internal_guides = set()
    for prev, cur in zip(effective, effective[1:]):
        pref = (cur.get("continuity_contract") or {}).get("generation_preference")
        if (limits.engine == "comfyui" and (cur.get("addguide") or pref in ("addguide_chain", "add_guide"))
                and cur.get("video_ref") == f"segments/{prev['id']}.mp4"
                and not (cur.get("video_refs") or cur.get("guide_video") or cfg.get("source_video"))
                and gs.same_shot_bridge(prev, cur)):
            internal_guides.add(cur["id"])
        if cur.get("extend_from") or pref == "tela_extend":
            if gs.same_shot_bridge(prev, cur):
                extend_jobs.update((prev["id"], cur["id"]))
            else:
                errors.append(f"段 {cur['id']} 的 Extend 不能跨剪辑点或不同 Shot")
    for item in segments:
        sec = float(item["seconds"])
        scenes = cfg.get("scenes") or {}
        override = (scenes.get("overrides") or {}).get(item["id"]) or {}
        # 段覆盖 > 段本身：render_strategy 与 continuity_contract.generation_preference
        # 是同一个渲染策略决定的两种写法，都与 build 期 apply_window_plans 共用同一解析。
        strategy = gs.declared_render_strategy(override, item)
        if not strategy and limits.engine == "tela" and (override.get("window_plan") or item.get("window_plan")):
            strategy = "windowed_long_video"
        # 生成策略由导演显式决定；Python 不按秒数静默改写。超过 15 秒常规单窗
        # 上限而未声明策略时，明确要求导演选择 windowed_long_video 或拆分镜头。
        if limits.engine == "tela" and not strategy and sec > ordinary_seconds + 0.000001:
            if sec > limits.max_segment_seconds + 0.000001:
                errors.append(f"段 {item['id']} 的 {sec:g}s 超过 Tela windowed_long_video "
                              f"工程防呆上限 {limits.max_segment_seconds:g}s")
            else:
                errors.append(f"段 {item['id']} 的 {sec:g}s 超过 Tela 常规单窗上限 {ordinary_seconds:g}s"
                              f"（{ordinary_frames} 帧 / {fps} FPS）；请由导演显式选择 "
                              "windowed_long_video 或拆分镜头，不能由时长自动决定策略")
            continue
        if (limits.engine == "tela" and not strategy
                and item["id"] not in extend_jobs):
            alternative = tw.alternative_window_plan(sec, fps)
            if alternative:
                errors.append(
                    f"段 {item['id']} 的 {sec:g}s 同时存在 single_pass 与 windowed_long_video 两个可行策略"
                    f"（windowed 约 {alternative['expected_windows']} 窗）；请由导演按本镜头连续性需求显式选择 "
                    "render_strategy 或优先在 storyboard 声明 continuity_contract.generation_preference"
                    "（有真实切点时按镜头拆分）；scenes.overrides 仅作单段执行覆盖，"
                    "勿用全片同一策略一刀切消报错，不能由 Python 默认 single_pass")
        if limits.engine == "tela":
            explicit_strategy = str(strategy or "").strip().lower() in ("single_pass", "windowed_long_video")
            limit = tw.production_limit_for(strategy, fps,
                                            max_segment_seconds=limits.max_segment_seconds,
                                            explicit=explicit_strategy)
        else:
            limit = limits.limit_for(strategy)
        if sec > limit + 0.000001:
            if limits.engine == "tela" and str(strategy or "") == "single_pass":
                errors.append(f"段 {item['id']} 显式声明 single_pass 但 {sec:g}s 超过 Tela "
                              f"引擎单次采样硬边界 {tw.SINGLE_PASS_MAX_FRAMES} 帧 "
                              f"（{limit:g}s / {fps} FPS）；请改用 windowed_long_video，或按导演镜头拆分")
            elif limits.engine == "comfyui" and str(strategy or "") in ("", "single_pass"):
                errors.append(f"段 {item['id']} 的 {sec:g}s 超过 ComfyUI 普通单窗口 15 s 上限；"
                              "同一不中断长镜头请由导演显式声明 render_strategy=windowed_long_video"
                              "（ComfyUI ≥0.44 自动同 Job 窗口化），或拆分 ≤15s Job 并接通 AddGuide")
            else:
                errors.append(f"段 {item['id']} 的 {sec:g}s 超过 {limits.engine} "
                              f"{strategy or 'single_pass'} 上限 {limit:g}s")
        # 10 秒专项限制属于实际 Video 参考输入的生成执行合同，不是任务名或导演镜头时长限制。
        has_video_ref = any(
            (block or {}).get(key)
            for block in (item, override)
            for key in ("video_ref", "video_refs", "guide_video")
        ) or bool(cfg.get("source_video") and not (override.get("video_ref") or override.get("video_refs")))
        if has_video_ref and item["id"] not in internal_guides and sec > 10.0 + 0.000001:
            errors.append(f"段 {item['id']} 实际传入 Video 参考，单次生成上限 10s；"
                          f"当前 {sec:g}s 请剪为 ≤10s 的 Video 参考片段，或改用图片/首尾帧/仅分析源视频")


def apply_sigma_schedule(root: Path, cfg: dict, errors: list[str],
                         warnings: list[str], source_fields: dict) -> None:
    """sampling.sigma_schedule → parameter-ledger 片段（能力 C1→C5 全链）。

    声明（导演意图）在 cfg["sampling"]["sigma_schedule"]；节点映射由
    tools/sigma_schedule.py 按工作流**结构**发现（不猜节点号）；生成结果并入
    cfg["parameters"]，构建期 parameter_ledger.verify 会再核对节点/字段真实存在。
    任何一层校验失败都进 errors，绝不静默丢弃。
    """
    sigma = (cfg.get("sampling") or {}).get("sigma_schedule")
    if not isinstance(sigma, dict):
        return
    profile = sigma.get("profile")
    try:
        import sigma_schedule as ss
    except ImportError:
        errors.append("sampling.sigma_schedule 已声明但 tools/sigma_schedule.py 不可加载")
        return
    if profile not in ss.PROFILES:
        errors.append(f"sampling.sigma_schedule.profile 非法：{profile!r}；"
                      f"可用 {sorted(ss.PROFILES)}")
        return
    # 定位视频工作流文件（source 或 file；skillpack:// 指向包内）
    target = next((w for w in cfg.get("workflows") or []
                   if isinstance(w, dict) and w.get("file") == cfg.get("video_workflow")),
                  None)
    if not target:
        errors.append("sampling.sigma_schedule 找不到承载它的 workflows 条目")
        return
    try:
        import capability_decision as cd
        draft = copy.deepcopy(cfg)
        draft["skillpack_root"] = str(REPO)
        draft["workflows"] = [target]
        graphs, _, _ = cd._build_module().prepare_workflows(draft, root)
        with tempfile.TemporaryDirectory() as tmp:
            wf_path = Path(tmp) / "effective.api.json"
            wf_path.write_text(json.dumps(graphs[target["file"]], ensure_ascii=False), encoding="utf-8")
            ledger = ss.ledger(wf_path, profile, sigma.get("overrides"),
                               target_sampler=sigma.get("target_sampler"))
    except Exception as exc:
        errors.append(f"sampling.sigma_schedule 校验失败：{exc}")
        return
    params = cfg.setdefault("parameters", {"schema_version": "parameter-ledger/v1"})
    if params.get("schema_version") != "parameter-ledger/v1":
        errors.append("cfg.parameters 已存在但不是 parameter-ledger/v1；"
                      "sigma 片段不与旧格式混写")
        return
    defs = params.setdefault("definitions", {})
    conflicts = sorted(k for k in set(defs) & set(ledger["definitions"]) if defs[k] != ledger["definitions"][k])
    if conflicts:
        errors.append(f"sigma 参数与现有账本定义冲突：{conflicts}；"
                      "同一参数只能有一个权威映射")
        return
    defs.update(ledger["definitions"])
    proj = params.setdefault("project", {})
    proj.update(ledger["project"])
    params["sigma_trace"] = ledger["sigma_trace"]
    source_fields["parameters.sigma_schedule"] = (
        f"sampling.sigma_schedule profile={profile}（tools/sigma_schedule.py 结构发现，"
        f"图签名 {ledger['sigma_trace']['graph_signature']}）")


_PROJECT_PATH_OVERRIDE_KEYS = {"audio_file", "audio_driver_file", "voice_references", "ref_files", "video_ref", "source_start"}


def _read_trace(root: Path) -> dict:
    trace = root / "task/build-config.source.json"
    if not trace.is_file():
        return {}
    try:
        doc = json.loads(trace.read_text(encoding="utf-8-sig"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _stable_project_id(root: Path) -> str | None:
    try:
        manifest = json.loads((root / "project.manifest.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if isinstance(manifest, dict):
        value = manifest.get("project_id")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def resolve_config_identity(root: Path, cfg: dict, manifest: dict, trace: dict) -> tuple[str, bool, str | None]:
    """Return (identity, foreign, reason).

    Stable ``project.manifest.json.project_id`` plus the existing source trace
    is authoritative.  Names (display name / directory name) are only fallback
    hints for legacy projects without a stable id or trace.
    """
    stable = manifest.get("project_id") if isinstance(manifest, dict) else None
    stable = stable.strip() if isinstance(stable, str) and stable.strip() else None
    display = manifest.get("display_name") if isinstance(manifest, dict) else None
    title = manifest.get("title") if isinstance(manifest, dict) else None
    identity = str(stable or display or root.name)
    old_name = cfg.get("name")
    trace_id = trace.get("project_id") if isinstance(trace, dict) else None
    trace_id = str(trace_id).strip() if trace_id else None
    aliases = {x for x in (identity, display, title, root.name) if isinstance(x, str) and x}
    if stable and trace_id:
        if trace_id == stable:
            return identity, False, None
        return identity, True, f"来源 trace 的 project_id={trace_id!r} 与当前工程 {stable!r} 不一致"
    if stable:
        # First generation has no trace yet; a foreign-looking name still marks
        # a copied config, while matching stable/display/directory names pass.
        if old_name and old_name not in aliases and old_name != root.name:
            return identity, True, f"build-config.name={old_name!r} 与当前工程身份 {stable!r} 不一致"
        return identity, False, None
    if trace_id:
        prior_project = trace.get("project")
        same_path = False
        if prior_project:
            try:
                same_path = Path(prior_project).resolve() == Path(root).resolve()
            except OSError:
                same_path = False
        if same_path or (display and trace_id in {display, root.name}):
            return identity, False, None
        return identity, True, f"来源 trace 的 project_id={trace_id!r} 不属于当前工程"
    if old_name and display and old_name not in aliases and old_name != root.name:
        return identity, True, f"build-config.name={old_name!r} 不属于当前工程"
    return identity, False, None


def sanitize_foreign_config(cfg: dict, trace: dict) -> None:
    """Drop inherited runtime/path bindings but keep verified explicit parameters."""
    if not isinstance(cfg.get("scenes"), dict):
        return
    overrides = cfg["scenes"].get("overrides")
    if not isinstance(overrides, dict):
        return
    owned = trace.get("derived_overrides") if isinstance(trace.get("derived_overrides"), dict) else {}
    kept = {}
    for sid, slot in overrides.items():
        if not isinstance(slot, dict):
            continue
        drop = set(_PROJECT_PATH_OVERRIDE_KEYS) | set((owned.get(sid) or {}).keys())
        clean = {key: value for key, value in slot.items() if key not in drop}
        if clean:
            kept[sid] = clean
    if kept:
        cfg["scenes"]["overrides"] = kept
    else:
        cfg["scenes"].pop("overrides", None)
    cfg.pop("copy", None)


def refresh_segment_overrides(root, cfg, segments, source, derived=None):
    """Project the same source ownership in discovery and build, including after recuts."""
    trace = root / "task/build-config.source.json"
    prior = read_json(trace, "build-config.source") if trace.is_file() else {}
    prior_project = prior.get("project") if isinstance(prior, dict) else None
    if prior_project:
        try:
            same_project = Path(prior_project).resolve() == Path(root).resolve()
        except OSError:
            same_project = False
        stable = _stable_project_id(root)
        if not same_project and stable and str(prior.get("project_id") or "") == stable:
            # Directory renamed/moved: stable identity still proves ownership.
            same_project = True
        if not same_project:
            # A copied source trace from another project cannot prove ownership here.
            prior = {}
    owned = prior.get("derived_overrides")
    if owned is None:
        owned = {sid: {"audio_file": path} for sid, path in prior.get("derived_audio", {}).items()}
        if prior.get("schema") == "build-config-source/v1":
            slots = (cfg.get("scenes") or {}).get("overrides") or {}
            current = {s["id"]: s for s in segments}
            for old in prior.get("segments", []):
                sid = old["id"]
                for key in ("audio_file", "audio_driver_file"):
                    if key == "audio_file" and "derived_audio" in prior:
                        continue
                    value = old.get(key)
                    if (value and value == (slots.get(sid) or {}).get(key)
                            and value != current.get(sid, {}).get(key)):
                        raise GenError(f"{sid} 旧版音轨来源不明，请核对 scenes.overrides.{sid}.{key}，"
                                       "删除旧值以重新派生，或明确指定新的覆盖路径")
    return apply_segment_overrides(cfg, segments, source, previous=owned, derived=derived)


def apply_segment_overrides(cfg: dict, segments: list[dict], source: str, *,
                            previous_audio=None, derived_audio=None, previous=None, derived=None) -> int:
    """Only replace unchanged, previously derived values. Preserve explicit overrides."""
    sc = cfg.setdefault("scenes", {})
    overrides = dict(sc.get("overrides") or {})
    owned = dict(previous or {})
    for sid, old in (previous_audio or {}).items():
        owned[sid] = {"audio_file": old}
    for sid, fields in owned.items():
        slot = dict(overrides.get(sid) or {})
        for key in ("audio_file", "audio_driver_file", "voice_references", "ref_files", "video_ref", "source_start",
                    "shot_id", "continuity_contract"):
            if key in fields and key in slot and slot[key] == fields[key]:
                del slot[key]
        if slot:
            overrides[sid] = slot
        else:
            overrides.pop(sid, None)
    written = 0
    for item in segments:
        sid = item.get("id")
        patch = {}
        if item.get("ref_files"):
            patch["ref_files"] = list(item["ref_files"])
        if source != "cuts_manifest" and item.get("audio_file"):
            patch["audio_file"] = str(item["audio_file"]).replace("\\", "/")
        if source != "cuts_manifest" and item.get("audio_driver_file"):
            patch["audio_driver_file"] = str(item["audio_driver_file"]).replace("\\", "/")
        if item.get("video_ref"):
            patch["video_ref"] = str(item["video_ref"]).replace("\\", "/")
        if item.get("voice_references"):
            patch["voice_references"] = copy.deepcopy(item["voice_references"])
        if item.get("source_start") is not None:
            patch["source_start"] = item["source_start"]
        if item.get("shot_id"):
            patch["shot_id"] = item["shot_id"]
        if isinstance(item.get("continuity_contract"), dict):
            patch["continuity_contract"] = copy.deepcopy(item["continuity_contract"])
        if not patch:
            continue
        slot = dict(overrides.get(sid) or {})
        # Explicit director override keeps precedence over derived reference binding.
        for key, value in patch.items():
            if key not in slot and derived is not None:
                derived.setdefault(sid, {})[key] = copy.deepcopy(value)
            if key == "audio_file" and key not in slot and derived_audio is not None:
                derived_audio[sid] = value
            slot.setdefault(key, value)
        overrides[sid] = slot
        written += 1
    if written or owned:
        sc["overrides"] = overrides
    return written


def apply_time_budget(cfg: dict, segments: list[dict], source_fields: dict,
                      warnings: list[str]) -> None:
    """Record design target and request estimate; trim only as an explicit strategy.

    Default is Native Duration First: H3's real output duration is observed by
    the Runner and kept.  ``trim_to_target=true`` remains available as an
    explicit project opt-in and only then produces delivery trim budgets.
    """
    import tela_window_plan as tw
    fps = int((cfg.get("defaults") or {}).get("fps")
              or (cfg.get("output") or {}).get("fps") or 24)
    if fps <= 0:
        raise GenError(f"output/ defaults fps 非法：{fps}")
    existing = dict(cfg.get("postprocess") or {})
    trim_enabled = existing.get("trim_to_target", False)
    if not isinstance(trim_enabled, bool):
        raise GenError("postprocess.trim_to_target 必须是布尔值")
    rows = {}
    # 交付时钟按「累计时间边界」取整：第 i 段的交付帧数 = round(前 i 段累计目标秒数 × fps) − 前 i−1 段累计边界。
    # 舞蹈母带合成（runner merge_music_master）按 cuts_manifest 相邻切点同样累计取整；交付裁切每段
    # 只留 trim_frames 帧再喂给母带合成，所以逐段预算必须回收敛到那条累计边界。逐段各自
    # round(target×fps) 会让分数帧误差随段数累积，个别段预算比母带边界少 1 帧即触发
    # E_MASTER_FRAME_SHORTAGE（不能静默补帧）。
    elapsed = 0.0
    previous_boundary = 0
    for item in segments:
        target = float(item["seconds"])
        gen_frames = tw.frames_from_seconds(target, fps)
        gen_seconds = round(gen_frames / fps, 6)
        elapsed += target
        boundary = int(round(elapsed * fps))
        target_frames = max(1, boundary - previous_boundary)
        previous_boundary = boundary
        trim_frames = min(gen_frames, target_frames) if trim_enabled else gen_frames
        delivered = round(trim_frames / fps, 6)
        if trim_enabled and trim_frames < gen_frames:
            warnings.append(
                f"段 {item['id']}：目标 {target:g}s，生成 {gen_frames} 帧/{gen_seconds:g}s，"
                f"裁到 {trim_frames} 帧/{delivered:g}s（帧级量化）")
        rows[item["id"]] = {
            "target_seconds": target,
            "generation_frames": gen_frames,
            "generation_fps": fps,
            "generation_seconds": gen_seconds,
            "trim_to_target": bool(trim_enabled and trim_frames < gen_frames),
            "trim_frames": trim_frames if trim_enabled else None,
            "delivered_seconds": delivered if trim_enabled else None,
            "grid_headroom_seconds": round(gen_seconds - target, 6),
        }
    cfg["postprocess"] = {
        "trim_to_target": trim_enabled,
        "segments": rows,
    }
    source_fields["postprocess"] = (
        "target_seconds + 请求网格估算 generation_frames；默认 Native Duration First 不裁切，"
        "只有显式 trim_to_target=true 才生成 trim_frames 交付预算；实际媒体事实由 Runner 写入 run.json")


def generate(root: Path, write: bool = False, preflight: bool = False,
             reset_workflows: bool = False) -> dict:
    cfg_path = root / "task" / "build-config.json"
    cfg = read_json(cfg_path, "task/build-config.json")
    if not isinstance(cfg, dict):
        raise GenError("task/build-config.json 顶层必须是对象")
    mode = cfg.get("mode")
    if mode not in ("dance", "drama", "motion_transfer"):
        raise GenError("build-config.json 缺少合法 mode")
    engine = cfg.get("engine")
    if engine not in ("comfyui", "tela"):
        raise GenError("build-config.json 缺少显式 engine（comfyui / tela），生成器不猜引擎")

    errors, warnings = [], []
    lock = cfg.get("engine_lock") if isinstance(cfg.get("engine_lock"), dict) else {}
    if lock.get("locked") and str(lock.get("engine") or "").lower() != engine:
        errors.append(f"engine_lock 锁定为 {lock.get('engine')}，但配置 engine={engine}；"
                      "生成器不改锁定，也不把两套引擎事实混在一起")
    source_fields = {
        "mode": "task/build-config.json",
        "engine": "task/build-config.json",
    }
    try:
        manifest = json.loads((root / "project.manifest.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        manifest = {}
    prior_trace = _read_trace(root)
    identity, foreign, foreign_reason = resolve_config_identity(
        root, cfg, manifest if isinstance(manifest, dict) else {}, prior_trace)
    old_name = cfg.get("name")
    if foreign:
        # Copied config carries another project's runtime identity/path bindings;
        # keep verified explicit generation parameters, rebind identity and
        # re-resolve audio/reference/segment-derived paths from this project.
        warnings.append(f"build-config.name={old_name!r} 不属于当前工程（{foreign_reason}）；"
                        f"已按工程身份 {identity!r} 重新派生，并重新解析路径与段级派生覆盖")
        cfg["name"] = identity
        sanitize_foreign_config(cfg, prior_trace)
        source_fields["identity"] = "project.manifest.json stable project_id（忽略其他工程遗留 name / 路径覆盖）"
    elif not old_name:
        cfg["name"] = identity
        source_fields["identity"] = "project.manifest.json / 工程目录"
    import capability_decision as cd
    if cd.managed(root):
        errors.extend(cd.verify(root))
    cap_trace = capability_resolution_trace(root, engine, errors, warnings)
    if cap_trace:
        source_fields["capability_resolution"] = (
            f"{cap_trace['path']}（{len(cap_trace['selected'])} 个已选实现）")
    cfg = copy.deepcopy(cfg)
    cfg["schema"] = "build-config/v1"
    cfg["mode"] = mode
    cfg["engine"] = engine

    outputs = {}
    segments, src, src_fact = collect_segments(root, cfg, audio_outputs=outputs if write else None)
    derived_doc = src_fact.pop("_derived_doc", None)
    if derived_doc is not None:
        source_fields["scenes"] = (
            f"task/segment-plan.json（自动派生自 {src_fact.get('derived_from')} "
            f"sha256={src_fact.get('derived_from_sha256','')[:12]}）")
    else:
        source_fields["scenes"] = f"{src_fact.get('file') or 'scenes.list'}（{src}）"
    prompt_rows, prompt_pattern = check_prompts(root, cfg, segments)
    planned = ((derived_doc or {}).get("generated_from") or {}).get("audio_slices", {})
    audio_files, driver_files, copies = build_audio(root, cfg, segments, src, errors, warnings, planned=planned)
    if copies:
        cfg["copy"] = list(cfg.get("copy") or [])
        for cp in copies:
            if cp not in cfg["copy"]:
                cfg["copy"].append(cp)
        source_fields["copy"] = "cuts_manifest 音轨目录（显式存在）"

    sc = dict(cfg.get("scenes") or {})
    if src != "list":
        sc["file"] = src_fact["file"]
    sc["from"] = src
    sc["prompt_file"] = prompt_pattern
    cfg["scenes"] = sc
    source_fields["prompts"] = "prompts 扫描：" + ", ".join(r["path"] for r in prompt_rows)
    if audio_files and any(audio_files):
        source_fields["audio"] = "cuts_manifest / segment-plan 的显式 audio_file"
    if driver_files and any(driver_files):
        source_fields["audio_driver"] = "cuts_manifest / segment-plan 的显式 audio_driver_file（独立驱动轨）"
    derived_overrides = {}
    overrides = refresh_segment_overrides(root, cfg, segments, src, derived_overrides)
    if overrides:
        source_fields["overrides"] = "segment-plan 显式 ref_files/audio_file（构建期必须逐段落到 project.json）"

    if engine == "tela":
        facts = tela_facts()
        apply_tela(cfg, facts, source_fields, reset_workflows=reset_workflows)
    else:
        if not cfg.get("workflows") or not cfg.get("video_workflow") or not cfg.get("video_map"):
            errors.append("ComfyUI 工程缺少 workflows/video_workflow/video_map；"
                          "先由工作流分析得到节点映射并显式写入，生成器不复制示例")
        if not cfg.get("capabilities"):
            warnings.append("ComfyUI 工程未声明 capabilities；构建期会按工作流静态推导")
        apply_sigma_schedule(root, cfg, errors, warnings, source_fields)
        source_fields["workflows"] = "现有配置（显式工作流事实）"
        source_fields["video_map"] = "现有配置（显式节点映射）"

    apply_output_defaults(cfg, source_fields, warnings)
    apply_time_budget(cfg, segments, source_fields, warnings)
    try:
        if mode in ("dance", "motion_transfer"):
            import audio_production as audio
            rendered = [dict(s, audio_file=a) for s, a in zip(segments, audio_files)]
            if spec := audio.performance_spec(root, mode, rendered):
                cfg["postprocess"]["performance_audio_sha256"] = audio.digest(spec)
        output_contract(cfg)
    except ValueError as exc:
        raise GenError(str(exc)) from exc

    refs = validate_refs(root, cfg, {x["id"] for x in segments}, errors, warnings)
    validate_config(root, cfg, segments, errors)
    if errors:
        raise GenError("配置生成失败：\n- " + "\n- ".join(errors))

    trace = {
        "schema": "build-config-source/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": str(root),
        "project_id": identity,
        "inputs": {k: v for k, v in {
            "task/build-config.json": sha(cfg_path),
            "task/capability-resolution.json": (
                cap_trace.get("sha256") if cap_trace else None),
            src_fact.get("file"): src_fact.get("sha256"),
            **{r["path"]: r["sha256"] for r in prompt_rows},
        }.items() if k and v},
        "derived_overrides": derived_overrides,
        "derived_audio": {sid: row["audio_file"] for sid, row in derived_overrides.items() if "audio_file" in row},
        "fields": source_fields,
        "capability_resolution": cap_trace,
        "segments": [{"id": s["id"], "seconds": s["seconds"], "audio_file": a,
                      "audio_driver_file": d}
                     for s, a, d in zip(segments, audio_files, driver_files)],
        "references_checked": refs,
        "warnings": warnings,
    }

    result = {"ok": True, "config": cfg, "trace": trace, "errors": [], "warnings": warnings}
    compiled = None
    if mode == "motion_transfer":
        import source_timeline
        compiled = source_timeline.compile_project(root, write=write, engine=engine)
        if not compiled["ok"]:
            first = compiled["issues"][0]
            raise GenError(f"源计划编译失败 [{first.get('code')}]: {first.get('reason')}")
    if write:
        old = cfg_path.read_text(encoding="utf-8-sig") if cfg_path.is_file() else ""
        new_text = json.dumps(cfg, ensure_ascii=False, indent=2) + "\n"
        if old != new_text:
            if old:
                outputs["task/build-config.bak.json"] = old.encode("utf-8")
                result["backup"] = "task/build-config.bak.json"
            outputs[rel(root, cfg_path)] = new_text.encode("utf-8")
        trace_path = root / "task" / "build-config.source.json"
        result["written"] = list(outputs)
        try:
            previous_trace = json.loads(trace_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous_trace = None
        if isinstance(previous_trace, dict) and {**trace, "generated_at": previous_trace.get("generated_at")} == previous_trace:
            result["trace"] = previous_trace
        else:
            outputs[rel(root, trace_path)] = (json.dumps(trace, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            result["written"].append(rel(root, trace_path))
        if derived_doc is not None:
            seg_path = root / DEFAULT_FILES["segment_plan"]
            old_seg = seg_path.read_text(encoding="utf-8-sig") if seg_path.is_file() else ""
            new_seg = json.dumps(derived_doc, ensure_ascii=False, indent=2) + "\n"
            if old_seg != new_seg:
                if old_seg:
                    outputs["task/segment-plan.bak.json"] = old_seg.encode("utf-8")
                    result["segment_plan_backup"] = "task/segment-plan.bak.json"
                outputs[rel(root, seg_path)] = new_seg.encode("utf-8")
                result["written"].append(rel(root, seg_path))
        if outputs:
            from artifact_compiler import _atomic_commit
            try:
                _atomic_commit(root, outputs)
            except (OSError, RuntimeError, ValueError) as exc:
                raise GenError(f"配置与派生产物提交失败：{exc}") from exc
        if compiled:
            result["execution_plan"] = {"written": compiled.get("written", []),
                                        "total_duration": compiled["plan"].get("total_duration"),
                                        "job_count": len(compiled["plan"].get("jobs") or [])}
            for item in compiled.get("written", []):
                if item not in result["written"]:
                    result["written"].append(item)
        if preflight:
            build = Path(__file__).resolve().parents[1] / "templates" / "build.py"
            if not build.is_file():
                raise GenError("--preflight 需要 Skillpack 共享构建器 templates/build.py")
            proc = subprocess.run([sys.executable, "-X", "utf8", "-B", str(build),
                                   "--project-root", str(root), "--dry-run"],
                                  cwd=str(root), capture_output=True, text=True,
                                  encoding="utf-8", errors="replace")
            result["preflight"] = {"code": proc.returncode,
                                   "output": ((proc.stdout or "") + (proc.stderr or "")).strip()}
            if proc.returncode != 0:
                result["ok"] = False
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="从工程事实生成 task/build-config.json（禁止复制示例）")
    ap.add_argument("project", help="任务目录")
    ap.add_argument("--write", action="store_true", help="写入配置与 build-config.source.json；默认只检查")
    ap.add_argument("--check", action="store_true", help="显式检查模式（默认行为，保留兼容）")
    ap.add_argument("--preflight", action="store_true", help="写入后运行共享 templates/build.py --dry-run")
    ap.add_argument("--reset-workflows", action="store_true",
                    help="危险：丢弃现有 workflows[].set_inputs / 额外 workflow，按模板重建")
    ap.add_argument("--json", action="store_true", help="输出 JSON 结果")
    a = ap.parse_args(argv)
    root = Path(a.project).expanduser().resolve()
    if not root.is_dir():
        print(f"ERROR: 工程目录不存在：{root}", file=sys.stderr)
        return 2
    try:
        result = generate(root, write=a.write, preflight=a.preflight,
                          reset_workflows=a.reset_workflows)
    except GenError as exc:
        if a.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print("CONFIG CHECK FAILED\n" + str(exc), file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        status = "CONFIG CHECK OK" if result["ok"] else "CONFIG PREFLIGHT FAILED"
        print(status)
        print(f"  段数：{len(result['trace']['segments'])}")
        for s in result["trace"]["segments"]:
            print(f"  {s['id']}: {s['seconds']:g}s  audio={s['audio_file'] or '（无）'}")
        if result.get("written"):
            print("  写入：" + ", ".join(result["written"]))
        for w in result["warnings"]:
            print("  note: " + w)
        if result.get("preflight"):
            print(f"  preflight exit={result['preflight']['code']}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
