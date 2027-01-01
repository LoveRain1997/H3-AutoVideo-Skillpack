"""Single resolution authority for generation jobs (megapixels / width / height).

Resolution is an engineering execution parameter, never a director decision.
Every entry point (Runner, build, Studio, launcher) must call this module instead
of re-implementing provider duration tables or precedence rules.

Precedence (highest first), see the developer spec "智能清晰度与分段分辨率管理 v1.0":

  01 test mode          -> TEST_MEGAPIXELS (0.4), never falls back
  02 runtime job MP     -> --segment-mp S03=1.5
  03 runtime global MP  -> --megapixels 1.0
  04 project job MP     -> persisted single-segment override (scene.megapixels)
  05 project global MP  -> output.megapixels (numeric; legacy projects keep it)
  06 workflow fixed     -> workflow declares a fixed resolution
  07 engine auto policy -> provider profile + hardware tier + actual job seconds

Only source == "auto" allows OOM down-stepping.  Provider policy tables live in
existing provider files: templates/tela/profiles.json (Tela) and
config/project-defaults.json -> cf_video.adaptive_resolution (ComfyUI).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TELA_PROFILES = REPO / "templates" / "tela" / "profiles.json"
PROJECT_DEFAULTS = REPO / "config" / "project-defaults.json"

TEST_MEGAPIXELS = 0.4
FALLBACK_LEVELS = (1.5, 1.2, 1.0, 0.8, 0.6)
MAX_FALLBACK_RETRIES = 2
CONSERVATIVE_MP = 1.0          # unknown hardware / missing policy
VRAM_16GB_TIER = "vram_16gb"
VRAM_16GB_RANGE_MB = (15000, 18432)

AUTO_VALUES = ("auto", "", None)


class ResolutionError(ValueError):
    pass


@dataclass(frozen=True)
class ResolutionResult:
    megapixels: float
    width: int | None
    height: int | None
    source: str
    allow_fallback: bool = False
    tier: str | None = None

    def as_dict(self) -> dict:
        return {
            "megapixels": self.megapixels,
            "width": self.width,
            "height": self.height,
            "source": self.source,
            "allow_fallback": self.allow_fallback,
            "tier": self.tier,
        }


def _read_json(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def adaptive_policy(engine: str) -> dict:
    """Load the engine's own adaptive resolution table (never shared across providers)."""
    engine = str(engine or "").strip().lower()
    if engine == "tela":
        doc = _read_json(TELA_PROFILES)
        table = doc.get("adaptive_resolution")
        if not isinstance(table, dict) or not table:
            table = (doc.get("vram_guidance") or {}).get("adaptive_resolution")
        return dict(table or {})
    if engine == "comfyui":
        doc = _read_json(PROJECT_DEFAULTS)
        return dict((doc.get("cf_video") or {}).get("adaptive_resolution") or {})
    return {}


def recommended_max(engine: str) -> float | None:
    """推荐上限由 Provider Profile 的 adaptive_resolution 派生，不在 capabilities/文档里硬编码。"""
    values = []
    for tier, table in adaptive_policy(engine).items():
        if tier.startswith("_") or not isinstance(table, list):
            continue
        for row in table:
            if not isinstance(row, dict):
                continue
            mp = row.get("mp")
            if isinstance(mp, (int, float)) and not isinstance(mp, bool) and mp > 0:
                values.append(float(mp))
    return max(values) if values else None


def recommended_note(engine: str) -> str:
    policy = adaptive_policy(engine)
    note = policy.get("_note") if isinstance(policy, dict) else None
    return str(note).strip() if isinstance(note, str) and note.strip() \
        else "Provider Profile 初始推荐策略（非引擎硬限制）"


def hardware_tier(hardware: dict | None) -> str | None:
    """Map probed hardware to a known VRAM tier; unknown hardware returns None."""
    hw = hardware if isinstance(hardware, dict) else {}
    gpu = hw.get("gpu") if isinstance(hw.get("gpu"), dict) else hw
    total = gpu.get("total_mb") if isinstance(gpu, dict) else None
    if isinstance(total, bool) or not isinstance(total, (int, float)):
        return None
    lo, hi = VRAM_16GB_RANGE_MB
    if lo <= float(total) <= hi:
        return VRAM_16GB_TIER
    return None


def _tier_rows(engine: str, tier: str | None) -> list[dict] | None:
    if not tier:
        return None
    table = adaptive_policy(engine).get(tier)
    if not isinstance(table, list) or not table:
        return None
    rows = []
    for row in table:
        if not isinstance(row, dict):
            continue
        mp = row.get("mp")
        sec = row.get("max_seconds")
        if isinstance(mp, bool) or not isinstance(mp, (int, float)) or mp <= 0:
            continue
        if sec is not None and (isinstance(sec, bool) or not isinstance(sec, (int, float))):
            continue
        rows.append({"max_seconds": sec, "mp": float(mp)})
    if not rows:
        return None
    rows.sort(key=lambda r: (r["max_seconds"] is None, float(r["max_seconds"] or 0)))
    return rows


def auto_megapixels(engine: str, seconds: float, hardware: dict | None) -> tuple[float, str | None]:
    """Provider table + hardware tier + actual job seconds. Unknown hardware = conservative."""
    tier = hardware_tier(hardware)
    rows = _tier_rows(engine, tier)
    if not rows:
        return CONSERVATIVE_MP, tier
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return CONSERVATIVE_MP, tier
    for row in rows:
        limit = row["max_seconds"]
        if limit is None or value <= float(limit) + 1e-9:
            return row["mp"], tier
    return rows[-1]["mp"], tier


def parse_aspect(value) -> tuple[float, float] | None:
    import re
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return (float(value), 1.0)
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*[:：]\s*(\d+(?:\.\d+)?)", str(value))
    if m and float(m.group(2)) > 0:
        return float(m.group(1)), float(m.group(2))
    return None


def derive_size(megapixels: float, aspect_ratio, align: int = 32) -> tuple[int, int] | None:
    """Aspect + MP -> aligned width/height (nearest multiple of align, as providers do)."""
    ar = parse_aspect(aspect_ratio)
    if not ar or not megapixels or float(megapixels) <= 0:
        return None
    a = max(1, int(align or 16))
    rw, rh = ar[0] / ar[1], float(megapixels) * 1_000_000
    w = max(a, int(round((rh * rw) ** 0.5 / a) * a))
    h = max(a, int(round((rh / rw) ** 0.5 / a) * a))
    return w, h


def is_auto(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in ("auto", "")
    return False


def positive_mp(value, label: str = "megapixels") -> float:
    if isinstance(value, bool):
        raise ResolutionError(f"{label} 必须是大于零的有限数值，实际 {value!r}")
    try:
        mp = float(value)
    except (TypeError, ValueError):
        raise ResolutionError(f"{label} 必须是大于零的有限数值，实际 {value!r}")
    if not math.isfinite(mp) or mp <= 0:
        raise ResolutionError(f"{label} 必须是大于零的有限数值，实际 {value!r}")
    return mp


def validate_mp(mp: float, workflow_capabilities: dict | None, label: str = "megapixels") -> None:
    """Hard technical range/values only; recommended_max is a warning, not a block."""
    caps = ((workflow_capabilities or {}).get("megapixels") or {}) if workflow_capabilities else {}
    values = caps.get("values") or []
    if values:
        if not any(abs(float(mp) - float(v)) < 1e-9 for v in values):
            raise ResolutionError(f"{label} {mp}MP 不在工作流允许值 {values} 中")
        return
    rng = caps.get("range") or {}
    lo, hi = rng.get("min"), rng.get("max")
    if lo is not None and float(mp) < float(lo) - 1e-9:
        raise ResolutionError(f"{label} {mp}MP 低于工作流下限 {lo}（范围 {rng}）")
    if hi is not None and float(mp) > float(hi) + 1e-9:
        raise ResolutionError(f"{label} {mp}MP 超过工作流上限 {hi}（范围 {rng}）")


def parse_segment_mp_specs(items) -> dict[str, float]:
    """Parse --segment-mp S03=1.5 (repeatable, comma separated). Unknown ids checked by caller."""
    out: dict[str, float] = {}
    if not items:
        return out
    if isinstance(items, str):
        items = [items]
    for raw in items:
        for chunk in str(raw).split(","):
            text = chunk.strip()
            if not text:
                continue
            if "=" not in text:
                raise ResolutionError(f"--segment-mp 需要 SEG=MP 形式，实际 {text!r}")
            sid, value = (x.strip() for x in text.split("=", 1))
            if not sid:
                raise ResolutionError(f"--segment-mp 缺少段 id：{text!r}")
            mp = positive_mp(value, f"--segment-mp {sid}")
            if sid in out and abs(out[sid] - mp) > 1e-9:
                raise ResolutionError(f"--segment-mp 段 {sid} 给了两个不同值")
            out[sid] = mp
    return out


def _project_global_mp(project: dict):
    out = project.get("output") if isinstance(project.get("output"), dict) else {}
    value = out.get("megapixels")
    if is_auto(value):
        return None
    if out.get("quality_profile") and out.get("megapixels") is None:
        return None
    return positive_mp(value, "output.megapixels")


def _job_override_mp(job: dict, project: dict) -> float | None:
    if not isinstance(job, dict):
        return None
    value = job.get("megapixels")
    if not is_auto(value):
        return positive_mp(value, f"段 {job.get('id')} megapixels")
    sid = job.get("id")
    params = project.get("parameters") if isinstance(project.get("parameters"), dict) else {}
    job_layer = (params.get("jobs") or {}).get(sid) if sid else None
    if isinstance(job_layer, dict):
        val = job_layer.get("megapixels")
        if isinstance(val, dict) and "value" in val:
            val = val.get("value")
        if not is_auto(val):
            return positive_mp(val, f"段 {sid} megapixels")
    return None


def _explicit_width_height(project: dict, job: dict):
    out = project.get("output") if isinstance(project.get("output"), dict) else {}
    job = job if isinstance(job, dict) else {}
    w = job.get("width") or out.get("width")
    h = job.get("height") or out.get("height")
    if w and h:
        try:
            return int(w), int(h)
        except (TypeError, ValueError):
            return None
    return None


def resolve_generation_resolution(
    *,
    engine: str,
    job: dict | None,
    project: dict | None,
    runtime_options: dict | None = None,
    hardware: dict | None = None,
    workflow_capabilities: dict | None = None,
) -> ResolutionResult:
    """The only resolution resolver. Pure function; no file writes, no engine calls."""
    engine = str(engine or "").strip().lower()
    project = project if isinstance(project, dict) else {}
    job = job if isinstance(job, dict) else {}
    runtime_options = runtime_options if isinstance(runtime_options, dict) else {}
    caps = workflow_capabilities if workflow_capabilities is not None \
        else (project.get("capabilities") or {})
    out = project.get("output") if isinstance(project.get("output"), dict) else {}
    defaults = project.get("defaults") if isinstance(project.get("defaults"), dict) else {}
    aspect_ratio = job.get("aspect_ratio") or out.get("aspect_ratio") or defaults.get("aspect_ratio")
    try:
        align = int(out.get("align") or defaults.get("align") or (32 if engine == "tela" else 16))
    except (TypeError, ValueError):
        align = 32 if engine == "tela" else 16
    sid = str(job.get("id") or "") or None

    def result(mp, source, allow_fallback, tier=None):
        fixed = _explicit_width_height(project, job)
        if fixed:
            w, h = fixed
        elif source == "workflow_fixed" and job.get("width") and job.get("height"):
            w, h = int(job["width"]), int(job["height"])
        else:
            w, h = derive_size(mp, aspect_ratio, align) or (None, None)
        return ResolutionResult(mp, w, h, source, allow_fallback, tier)

    # 01 test mode
    if runtime_options.get("test_mode"):
        mp = TEST_MEGAPIXELS
        validate_mp(mp, caps, "测试清晰度")
        return result(mp, "test", False)

    runtime_jobs = runtime_options.get("segment_megapixels") \
        if isinstance(runtime_options.get("segment_megapixels"), dict) else {}
    if sid and sid in runtime_jobs and runtime_jobs[sid] is not None:
        mp = positive_mp(runtime_jobs[sid], f"本次单段覆盖 {sid}")
        validate_mp(mp, caps, f"本次单段覆盖 {sid}")
        return result(mp, "runtime_job_override", False)

    runtime_global = runtime_options.get("megapixels")
    if runtime_global is not None and not is_auto(runtime_global):
        mp = positive_mp(runtime_global, "--megapixels")
        validate_mp(mp, caps, "--megapixels")
        return result(mp, "runtime_global_override", False)
    runtime_forces_auto = "megapixels" in runtime_options and is_auto(runtime_global)

    if not runtime_forces_auto:
        job_mp = _job_override_mp(job, project)
        if job_mp is not None:
            validate_mp(job_mp, caps, f"工程单段覆盖 {sid or ''}".strip())
            return result(job_mp, "project_job_override", False)

        project_mp = _project_global_mp(project)
        if project_mp is not None:
            validate_mp(project_mp, caps, "output.megapixels")
            return result(project_mp, "project_global", False)

    mp_caps = (caps.get("megapixels") or {}) if isinstance(caps, dict) else {}
    if str(mp_caps.get("status") or "").lower() == "fixed":
        fixed_values = mp_caps.get("values") or []
        fixed_mp = mp_caps.get("value")
        if fixed_mp is None and fixed_values:
            fixed_mp = fixed_values[0]
        if fixed_mp is None:
            fixed = _explicit_width_height(project, job) or (out.get("width"), out.get("height"))
            if fixed and fixed[0] and fixed[1]:
                fixed_mp = float(fixed[0]) * float(fixed[1]) / 1_000_000
        if fixed_mp is not None:
            mp = positive_mp(fixed_mp, "工作流固定清晰度")
            return result(mp, "workflow_fixed", False)

    seconds = job.get("seconds")
    auto_mp, tier = auto_megapixels(engine, seconds if seconds is not None else 0.0, hardware)
    # Conservative default is always technically legal for the provider; still honour
    # explicit workflow value lists when the workflow only accepts concrete values.
    values = mp_caps.get("values") or []
    if values and not any(abs(auto_mp - float(v)) < 1e-9 for v in values):
        capped = [float(v) for v in values if float(v) <= auto_mp + 1e-9]
        if capped:
            auto_mp = max(capped)
    try:
        validate_mp(auto_mp, caps, "智能清晰度")
    except ResolutionError:
        rng = mp_caps.get("range") or {}
        hi, lo = rng.get("max"), rng.get("min")
        if hi is not None and auto_mp > float(hi):
            auto_mp = float(hi)
        if lo is not None and auto_mp < float(lo):
            auto_mp = float(lo)
        validate_mp(auto_mp, caps, "智能清晰度")
    return result(auto_mp, "auto", True, tier)


def next_fallback(megapixels: float) -> float | None:
    """Next lower level from the fallback ladder; None when exhausted."""
    cur = float(megapixels)
    for level in FALLBACK_LEVELS:
        if level < cur - 1e-9:
            return level
    return None


_RESOURCE_TOKENS = (
    "out of memory", "outofmemory", "cuda_error_out_of_memory", "cuda error: out of memory",
    "显存不足", "显存溢出", "显存不够", "gpu 内存", "gpu memory allocation",
    "allocation failed", "unable to allocate", "failed to allocate", "cannot allocate",
    "insufficient memory", "not enough memory", "memory budget", "resource budget",
    "budget exceeded", "系统内存不足", "内存分配失败", "std::bad_alloc",
)


def is_resource_error(text) -> bool:
    """Only resource errors may trigger a resolution fallback. Model / param / workflow
    / connection errors are never solved by lowering MP."""
    msg = str(text or "").lower()
    if not msg:
        return False
    return any(tok in msg for tok in _RESOURCE_TOKENS)
