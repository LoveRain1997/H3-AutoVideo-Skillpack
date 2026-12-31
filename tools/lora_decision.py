#!/usr/bin/env python3
"""校验 `task/lora_decision.json`：它是写入工作流的**唯一授权来源**。

规则（契约见 LORA_DECISION.md §四）:
- 只有 `status=approved` + `decision=enable` + `user_confirmed=true` 的条目可写入；
- `final_strength` 必须是数字（`"0.3-0.8"` 这种文本一律拒绝）；
- `final_clip_strength` 可为空，空表示跟随模型强度；
- `lora_file` 必须能定位真实文件；缺文件身份的旧格式不猜，直接报错；
- `recommendation` 只读留痕，用户改最终值不得覆盖推荐依据。

用法:
  python tools/lora_decision.py check task/lora_decision.json [--loras-dir D:/ComfyUI/models/loras]
  python tools/lora_decision.py check task/lora_decision.json --require-files   # 正式写入前的口径
退出码: 0 可写入；1 不可写入（列出原因）；2 文件读不了 / JSON 坏了。

`--loras-dir` 缺省时用决策文件里的 `source_dir`；两者都没有时默认口径只看决策本身，
`--require-files` 则直接报 `DECISION_MODEL_DIR_MISSING`（正式写入链用这个）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

SCHEMA_VERSION = 2
DECISIONS = ("enable", "disable", "pending")


# Provider 模型配置里的默认蒸馏加速 LoRA / 兼容适配器不是创作型 LoRA：
# 它们随模型 Profile 自动选定，不需要 task/lora_decision.json 的用户逐次审批。
# 权威来源只读 Provider 自己的配置（Tela profiles.json / ComfyUI project-defaults.json），
# 不在代码里硬编码文件名或强度；配置读不到时返回空集合（fail closed，回到普通授权路径）。
REPO = Path(__file__).resolve().parents[1]
ACCELERATION_ROLES = {"turbo", "acceleration", "accelerator", "distill", "distilled", "lora_acceleration"}


def _norm_lora_name(name: str | None) -> str:
    return str(name or "").replace("\\", "/").strip()


def _parse_tela_lora_spec(spec):
    if not isinstance(spec, str):
        return None
    parts = spec.rsplit(":", 2)
    if len(parts) != 3:
        return None
    try:
        strength = float(parts[1])
    except (TypeError, ValueError):
        return None
    if not math.isfinite(strength) or not parts[0].strip():
        return None
    return _norm_lora_name(parts[0]), strength


def provider_default_acceleration_loras(engine: str | None = None) -> list[dict]:
    """Return provider-declared default acceleration/distillation LoRA entries.

    Each entry: {file, strength, source, role, sampler?, steps?, cfg?}.
    Only provider configuration is authoritative; unknown/corrupt config fails closed.
    """
    items: dict[tuple[str, float], dict] = {}

    def add(file, strength, source, role="acceleration", **extra):
        if not isinstance(file, str) or not file.strip():
            return
        if isinstance(strength, bool) or not isinstance(strength, (int, float)):
            return
        strength = float(strength)
        if not math.isfinite(strength):
            return
        key = (_norm_lora_name(file), round(strength, 6))
        if key not in items:
            row = {"file": key[0], "strength": strength, "source": source, "role": role}
            items[key] = row
        else:
            row = items[key]
        for k, v in extra.items():
            if v is not None and row.get(k) is None:
                row[k] = v

    eng = str(engine or "").lower()
    if eng in ("", "comfyui"):
        path = REPO / "config" / "project-defaults.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
            for entry in ((doc.get("cf_video") or {}).get("loras") or []):
                if not isinstance(entry, dict):
                    continue
                role = str(entry.get("role") or "").lower()
                kind = str(entry.get("kind") or "").lower()
                if role not in ACCELERATION_ROLES and kind not in ACCELERATION_ROLES:
                    continue
                add(entry.get("file"), entry.get("strength"),
                    "config/project-defaults.json:cf_video.loras", role or kind)
        except (OSError, ValueError, TypeError):
            pass

    if eng in ("", "tela"):
        path = REPO / "templates" / "tela" / "profiles.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
            ref = (doc.get("official_defaults") or {}).get("ref2va") or {}
            sampling = {k: ref.get(k) for k in ("sampler", "steps", "cfg") if ref.get(k) is not None}

            def walk(node, source, with_sampling):
                if isinstance(node, dict):
                    for key, value in node.items():
                        if key in ("lora", "fallback_lora"):
                            specs = value if isinstance(value, list) else [value]
                            for spec in specs:
                                parsed = _parse_tela_lora_spec(spec)
                                if parsed:
                                    file, strength = parsed
                                    add(file, strength, f"{source}:{key}", "acceleration",
                                        **(sampling if with_sampling else {}))
                        else:
                            walk(value, f"{source}:{key}", with_sampling)
                elif isinstance(node, list):
                    for idx, value in enumerate(node):
                        walk(value, f"{source}[{idx}]", with_sampling)

            walk(ref, "templates/tela/profiles.json:official_defaults.ref2va", True)
            ref_files = {row["file"] for row in items.values()
                         if row.get("source", "").startswith("templates/tela/profiles.json")}
            for pname, pdata in (doc.get("profiles") or {}).items():
                if not isinstance(pdata, dict):
                    continue

                def walk_profile(node, source):
                    if isinstance(node, dict):
                        for key, value in node.items():
                            if key in ("lora", "fallback_lora"):
                                specs = value if isinstance(value, list) else [value]
                                for spec in specs:
                                    parsed = _parse_tela_lora_spec(spec)
                                    if parsed:
                                        file, strength = parsed
                                        add(file, strength, f"{source}:{key}", "acceleration",
                                            **(sampling if file in ref_files else {}))
                            else:
                                walk_profile(value, f"{source}:{key}")
                    elif isinstance(node, list):
                        for idx, value in enumerate(node):
                            walk_profile(value, f"{source}[{idx}]")

                walk_profile(pdata, f"templates/tela/profiles.json:profiles.{pname}")
        except (OSError, ValueError, TypeError):
            pass

    return sorted(items.values(), key=lambda row: (row["file"], row["strength"]))


def provider_default_acceleration_entry(name, strength, clip=None, engine: str | None = None):
    """Return the matching provider default entry, or None when not an unchanged default."""
    if not isinstance(name, str) or not name.strip():
        return None
    if isinstance(strength, bool) or not isinstance(strength, (int, float)):
        return None
    try:
        strength = float(strength)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(strength):
        return None
    if clip is not None:
        if isinstance(clip, bool) or not isinstance(clip, (int, float)):
            return None
        clip = float(clip)
        if not math.isfinite(clip) or not math.isclose(clip, strength, rel_tol=0, abs_tol=1e-6):
            return None
    wanted = _norm_lora_name(name)
    for item in provider_default_acceleration_loras(engine):
        if item["file"] != wanted:
            continue
        if math.isclose(float(item["strength"]), strength, rel_tol=0, abs_tol=1e-6):
            return item
    return None


def is_provider_default_acceleration(name, strength, clip=None, engine: str | None = None) -> bool:
    return provider_default_acceleration_entry(name, strength, clip, engine) is not None


def provider_default_sampling_errors(graph: dict, engine: str | None = "tela") -> list[str]:
    """Validate Provider default acceleration LoRA compatibility with sampling parameters.

    Tela official defaults declare sampler/steps/cfg next to the LoRA; if the action graph
    changed those parameters or stacked another provider acceleration LoRA, fail closed.
    """
    if str(engine or "").lower() != "tela" or not isinstance(graph, dict):
        return []
    node = graph.get("1")
    ins = node.get("inputs") if isinstance(node, dict) else None
    if not isinstance(ins, dict):
        return []
    raw = ins.get("lora") or []
    specs = raw if isinstance(raw, list) else [raw]
    active_defaults = []
    active_files = []
    for spec in specs:
        parsed = _parse_tela_lora_spec(spec)
        if not parsed:
            continue
        file, strength = parsed
        entry = provider_default_acceleration_entry(file, strength, None, "tela")
        if entry:
            active_defaults.append((file, entry))
        active_files.append(file)
    if not active_defaults:
        return []
    errors = []
    for file, entry in active_defaults:
        if entry.get("sampler") is not None and str(ins.get("sampler") or "") != str(entry["sampler"]):
            errors.append(f"E_LORA_PROVIDER_SAMPLER_MISMATCH: {file} requires sampler={entry['sampler']}, actual={ins.get('sampler')!r}")
        if entry.get("steps") is not None:
            try:
                actual_steps = int(ins.get("steps"))
            except (TypeError, ValueError):
                actual_steps = None
            if actual_steps != int(entry["steps"]):
                errors.append(f"E_LORA_PROVIDER_SAMPLING_MISMATCH: {file} requires steps={entry['steps']}, actual={ins.get('steps')!r}")
        if entry.get("cfg") is not None:
            try:
                actual_cfg = float(ins.get("cfg"))
            except (TypeError, ValueError):
                actual_cfg = None
            if actual_cfg is None or not math.isclose(actual_cfg, float(entry["cfg"]), rel_tol=0, abs_tol=1e-6):
                errors.append(f"E_LORA_PROVIDER_SAMPLING_MISMATCH: {file} requires cfg={entry['cfg']}, actual={ins.get('cfg')!r}")
    all_defaults = {row["file"] for row in provider_default_acceleration_loras(None)}
    stacked = [f for f in dict.fromkeys(active_files) if _norm_lora_name(f) in all_defaults]
    if len(stacked) > 1:
        errors.append("E_LORA_PROVIDER_INCOMPATIBLE: Provider default acceleration LoRAs cannot be stacked: " + ", ".join(stacked))
    return errors


def _provider_lora_dirs(engine: str | None) -> list[Path]:
    eng = str(engine or "").lower()
    dirs: list[Path] = []
    if eng == "comfyui":
        try:
            import private_library as pl
            home = Path(os.environ.get("H3AV_HOME") or (Path.home() / ".h3-autovideo"))
            found = pl.find_loras_dir(home)
            if found:
                dirs.append(Path(found))
        except Exception:
            pass
        for raw in (os.environ.get("COMFYUI_MODELS_DIR"), os.environ.get("COMFYUI_MODELS"), os.environ.get("H3_CF_MODELS")):
            if not raw:
                continue
            p = Path(raw).expanduser()
            for cand in (p, p / "loras", p / "models" / "loras"):
                if cand.is_dir():
                    dirs.append(cand)
    elif eng == "tela":
        for raw in (os.environ.get("TELA_MODELS"), os.environ.get("TELA_MODELS_DIR"), os.environ.get("H3_TELA_MODELS")):
            if not raw:
                continue
            p = Path(raw).expanduser()
            for cand in (p / "loras", p):
                if cand.is_dir():
                    dirs.append(cand)
        home_loras = Path.home() / ".tela" / "models" / "loras"
        if home_loras.is_dir():
            dirs.append(home_loras)
    out: list[Path] = []
    seen = set()
    for d in dirs:
        try:
            key = str(d.expanduser().resolve())
        except OSError:
            continue
        if key not in seen:
            seen.add(key)
            out.append(Path(key))
    return out


def provider_default_weight_errors(entries, engine: str | None) -> list[str]:
    """When known engine LoRA directories exist, provider defaults must be present there."""
    if not entries:
        return []
    dirs = _provider_lora_dirs(engine)
    if not dirs:
        return []
    errors = []
    for name, _strength, _clip in entries:
        rel = _norm_lora_name(name)
        if any((d / rel).is_file() for d in dirs):
            continue
        errors.append(f"E_LORA_PROVIDER_WEIGHT_MISSING: {rel} not found in known {engine or 'provider'} LoRA dir(s): " + ", ".join(str(d) for d in dirs))
    return errors


@dataclass
class Problem:
    code: str
    message: str
    entry: str = ""


@dataclass
class LoraRequest:
    entry_id: str
    lora_file: str
    model_strength: float
    clip_strength: float | None = None
    meta_file: str = ""
    sha256: str | None = None
    base_model: str | None = None
    trigger_words: list[str] = field(default_factory=list)
    notes: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Decision:
    path: str
    schema_version: int | None = None
    status: str = ""
    source_dir: str = ""
    candidates: list[dict] = field(default_factory=list)
    notes: str = ""
    problems: list[Problem] = field(default_factory=list)

    @property
    def approved(self) -> bool:
        return self.status == "approved"

    def requests(self) -> list[LoraRequest]:
        out: list[LoraRequest] = []
        for c in self.candidates:
            if not isinstance(c, dict) or c.get("decision") != "enable":
                continue
            clip = c.get("final_clip_strength")
            out.append(LoraRequest(
                entry_id=str(c.get("id") or c.get("lora_file") or ""),
                lora_file=str(c.get("lora_file") or ""),
                model_strength=c.get("final_strength"),
                clip_strength=clip if isinstance(clip, (int, float)) else None,
                meta_file=str(c.get("meta_file") or ""),
                sha256=c.get("sha256"),
                base_model=c.get("base_model"),
                trigger_words=[w for w in (c.get("trigger_words") or []) if isinstance(w, str)],
                notes=str(c.get("notes") or ""),
            ))
        return out


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_decision(path: Path) -> Decision:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError("顶层不是对象")
    dec = Decision(
        path=str(path),
        schema_version=doc.get("schema_version"),
        status=str(doc.get("status") or ""),
        source_dir=str(doc.get("source_dir") or ""),
        candidates=[c for c in (doc.get("candidates") or []) if isinstance(c, dict)],
        notes=str(doc.get("notes") or ""),
    )
    if dec.schema_version is None:
        # 旧格式仍可读，但不给"猜文件身份"的余地：缺少 lora_file 的启用项照常报错。
        pass
    elif not isinstance(dec.schema_version, int) or dec.schema_version > SCHEMA_VERSION:
        dec.problems.append(Problem(
            "DECISION_SCHEMA_UNSUPPORTED",
            f"schema_version={dec.schema_version!r}，本工具支持 ≤{SCHEMA_VERSION}"))
    if not dec.candidates:
        dec.problems.append(Problem("DECISION_NO_CANDIDATES", "candidates 为空"))
    return dec


def resolve_model_dir(dec: Decision, loras_dir: Path | None = None) -> Path | None:
    """能核对文件身份的目录：命令行优先，其次决策文件的 source_dir，都没有返回 None。

    顺序是刻意的：`--loras-dir` 覆盖 `source_dir`，避免决策文件里写死的路径在换机器后
    悄悄失效；两者都没有时**不猜任何默认目录**（猜错会把别人的模型当成自己的）。
    """
    for cand in (loras_dir, dec.source_dir or None):
        if cand:
            return Path(cand).expanduser()
    return None


def validate(dec: Decision, loras_dir: Path | None = None,
             require_files: bool = False) -> list[Problem]:
    """校验决策文件。

    `require_files=True` 是正式写入链的口径：必须能定位真实 LoRA 文件，且 sha256 一致，
    否则拒绝。默认宽松口径保留给"只检查决策本身"的场景（如编辑器里先看问题）。
    """
    problems = list(dec.problems)
    if dec.status != "approved":
        problems.append(Problem("DECISION_NOT_APPROVED",
                                f"status={dec.status!r}，必须为 approved"))
    root = resolve_model_dir(dec, loras_dir)
    enabled = 0
    for i, c in enumerate(dec.candidates):
        eid = str(c.get("id") or f"#{i}")
        decision = c.get("decision", "pending")
        if decision == "disable":
            continue
        if decision not in DECISIONS:
            problems.append(Problem("DECISION_INVALID_VALUE",
                                    f"decision={decision!r} 不在 {DECISIONS}", eid))
            continue
        if decision != "enable":
            problems.append(Problem("DECISION_PENDING",
                                    f"decision={decision!r}，未决定不得写入", eid))
            continue
        enabled += 1
        if c.get("user_confirmed") is not True:
            problems.append(Problem("DECISION_UNCONFIRMED",
                                    "user_confirmed 不是 true", eid))
        strength = c.get("final_strength")
        if isinstance(strength, bool) or not isinstance(strength, (int, float)):
            problems.append(Problem(
                "DECISION_STRENGTH_NOT_NUMERIC",
                f"final_strength={strength!r}，必须是数字（区间请先选定一个值）", eid))
        clip = c.get("final_clip_strength")
        if clip is not None and (isinstance(clip, bool) or not isinstance(clip, (int, float))):
            problems.append(Problem(
                "DECISION_CLIP_NOT_NUMERIC",
                f"final_clip_strength={clip!r}，必须是数字或 null", eid))
        lora_file = c.get("lora_file")
        if not isinstance(lora_file, str) or not lora_file.strip():
            problems.append(Problem(
                "DECISION_FILE_IDENTITY_MISSING",
                "缺 lora_file（真实文件名）；不按展示名猜测", eid))
            continue
        if root is None:
            if require_files:
                problems.append(Problem(
                    "DECISION_MODEL_DIR_MISSING",
                    "正式写入必须能定位 LoRA 目录：传 --loras-dir，或在决策文件写 source_dir；"
                    "两者都没有时不会跳过文件身份校验", eid))
            continue
        target = Path(lora_file)
        if not target.is_absolute():
            target = root / lora_file
        try:
            target.resolve().relative_to(root.resolve())
        except ValueError:
            problems.append(Problem(
                "DECISION_PATH_ESCAPE",
                f"lora_file={lora_file!r} 解析为 {target}，越出目录 {root}", eid))
            continue
        if not target.is_file():
            problems.append(Problem("DECISION_FILE_NOT_FOUND",
                                    f"{target} 不存在", eid))
            continue
        want = c.get("sha256")
        if isinstance(want, str) and want and _sha256(target) != want:
            problems.append(Problem("DECISION_HASH_MISMATCH",
                                    f"{target} 的 sha256 与决策文件不符", eid))
    if enabled == 0:
        problems.append(Problem("DECISION_NO_ENABLED", "没有任何 decision=enable 的条目"))
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("decision", nargs="+", help="task/lora_decision.json（可写成 check <file>）")
    ap.add_argument("--loras-dir", help="用于核对 lora_file 是否存在、sha256 是否一致")
    ap.add_argument("--require-files", action="store_true",
                    help="正式写入口径：必须能定位 LoRA 目录并核对文件与 sha256")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    rest = [x for x in a.decision if x != "check"]
    if len(rest) != 1:
        print("ERROR: 需要且只接受一个 lora_decision.json 路径（可写成 check <file>）")
        return 2
    path = Path(rest[0])
    try:
        dec = load_decision(path)
    except (OSError, ValueError) as e:
        print(f"ERROR: 读取 {path} 失败：{e}")
        return 2
    problems = validate(dec, Path(a.loras_dir) if a.loras_dir else None,
                        require_files=a.require_files)
    if a.json:
        print(json.dumps({"decision": str(path), "status": dec.status,
                          "schema_version": dec.schema_version,
                          "writable": not problems,
                          "requests": [r.as_dict() for r in dec.requests()],
                          "problems": [asdict(p) for p in problems]},
                         ensure_ascii=False, indent=2))
    else:
        print(f"{path}: status={dec.status} schema={dec.schema_version}")
        for p in problems:
            where = f" [{p.entry}]" if p.entry else ""
            print(f"  PROBLEM {p.code}{where} {p.message}")
        if not problems:
            print(f"  OK：{len(dec.requests())} 条可写入")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
