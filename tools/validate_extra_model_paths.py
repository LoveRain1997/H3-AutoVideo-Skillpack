#!/usr/bin/env python3
"""ComfyUI extra_model_paths.yaml preflight gate (start-time hard gate).

The task-local extra_model_paths.yaml is passed to `main.py
--extra-model-paths-config` before any service starts. A placeholder, bad
YAML syntax, or a missing directory silently produces an empty model list and
POST /prompt 400 (value_not_in_list).

This gate validates the configuration's semantics, not one fixed template:
  - every top-level section with `base_path` is accepted (section names are free);
  - only categories that are actually declared are checked (no mandatory 12-dir list);
  - non-standard section naming is a non-blocking warning;
  - model files requested by the workflow are resolved against declared paths.

Exit codes (stable):
    0  valid (warnings allowed; use --json for details)
    1  validation failed (errors on stdout/stderr, actionable)
    2  tool environment failure (PyYAML missing / unreadable file)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

TOOL_VERSION = "2.0.0"
PLACEHOLDER_RE = re.compile(
    r"EDIT-ME|<[^<>\n]+>|TODO|\bFIXME\b|\$\{[^}\n]+\}|\{\{[^}\n]+\}\}", re.I)

# Workflow widget field -> candidate extra_model_paths category keys.
MODEL_FIELD_KINDS = {
    "ckpt_name": ("checkpoints",),
    "checkpoint": ("checkpoints",),
    "unet_name": ("diffusion_models", "unet"),
    "lora_name": ("loras",),
    "vae_name": ("vae",),
    "clip_name": ("clip", "text_encoders"),
    "clip_name1": ("clip", "text_encoders"),
    "clip_name2": ("clip", "text_encoders"),
    "clip_name3": ("clip", "text_encoders"),
    "clip_vision_name": ("clip_vision",),
    "control_net_name": ("controlnet",),
    "upscale_model_name": ("upscale_models",),
    "audio_encoder_name": ("audio_encoders",),
    "embedding_name": ("embeddings",),
}


class Issue:
    __slots__ = ("code", "message", "path", "line", "column", "hint", "severity")

    def __init__(self, code, message, path=None, line=None, column=None, hint=None,
                 severity="error"):
        self.code, self.message, self.path = code, message, path
        self.line, self.column, self.hint = line, column, hint
        self.severity = "warning" if severity == "warning" else "error"

    def as_dict(self):
        return {"code": self.code, "message": self.message, "path": self.path,
                "line": self.line, "column": self.column, "hint": self.hint,
                "severity": self.severity}

    def __str__(self):
        loc = f"{self.path}:{self.line}:{self.column}: " if self.line else \
              (f"{self.path}: " if self.path else "")
        tag = "WARN" if self.severity == "warning" else "ERROR"
        msg = f"{loc}[{tag} {self.code}] {self.message}"
        return msg + (f" | 修复: {self.hint}" if self.hint else "")


def _check_placeholders(text: str) -> list[Issue]:
    issues = []
    for i, line in enumerate(text.splitlines(), 1):
        code = line.split("#", 1)[0]
        m = PLACEHOLDER_RE.search(code)
        if m:
            issues.append(Issue(
                "PLACEHOLDER", f"未替换占位符 {m.group(0)!r}", line=i,
                column=code.index(m.group(0)) + 1,
                hint="把 base_path 改成实际 ComfyUI models 目录（例: E:/ComfyUI/models）"))
    return issues


def _is_absolute(p: str) -> bool:
    if os.path.isabs(p):
        return True
    return bool(re.match(r"^[A-Za-z]:[\\/]", p))


def _load_yaml(path: Path):
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError("PyYAML unavailable - run this gate with the ComfyUI Python") from exc
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        return yaml.safe_load(text), text
    except yaml.YAMLError as exc:
        return exc, text


def _sections(data: dict) -> dict[str, dict]:
    return {str(k): v for k, v in data.items()
            if isinstance(v, dict) and "base_path" in v}


def validate(path: Path, require_dirs: bool = True) -> list[Issue]:
    issues: list[Issue] = []
    if not path.is_file():
        return [Issue("MISSING_FILE", f"文件不存在: {path}", path=str(path),
                      hint="从 templates/extra_model_paths.yaml 复制到任务根并填 base_path")]
    try:
        data, text = _load_yaml(path)
    except RuntimeError:
        raise
    issues.extend(_check_placeholders(text))
    if not isinstance(data, dict):
        return issues + [Issue("YAML_SYNTAX", f"YAML 语法错误: {getattr(data, 'problem', str(data))}",
                               path=str(path),
                               hint="检查缩进与未加引号的盘符冒号，base_path 建议写成 'E:/models'")]
    sections = _sections(data)
    if not sections:
        return issues + [Issue(
            "SCHEMA", "没有任何含 base_path 的模型路径配置块", path=str(path),
            hint="顶层可自由命名（如 workbench / h3_models），但每块必须含 base_path")]
    if "local" not in sections:
        issues.append(Issue(
            "NONSTANDARD_SECTION_NAME",
            f"未使用默认块名 local（实际：{', '.join(sections)}）；配置语义有效，仅提示",
            path=str(path), severity="warning",
            hint="无需修改；local 只是默认模板名，不是强制名称"))
    for name, section in sections.items():
        base = section.get("base_path")
        if not base or not str(base).strip():
            issues.append(Issue("EMPTY_BASE_PATH", f"{name}.base_path 为空", path=str(path),
                                hint="填本机 ComfyUI models 目录绝对路径"))
            continue
        base = str(base).strip().strip("'\"")
        if not _is_absolute(base):
            issues.append(Issue("RELATIVE_BASE_PATH", f"{name}.base_path 不是绝对路径: {base!r}",
                                path=str(path),
                                hint="用绝对路径；Windows 盘符建议正斜杠并加引号: 'E:/ComfyUI/models'"))
            continue
        if require_dirs and not Path(base).is_dir():
            issues.append(Issue("BASE_PATH_MISSING", f"{name}.base_path 目录不存在: {base}",
                                path=str(path),
                                hint="确认 ComfyUI 模型目录位置，或修正该块 base_path"))
            continue
        for key, val in section.items():
            if key in ("base_path", "is_default"):
                continue
            if isinstance(val, dict):
                issues.append(Issue("MAPPING_SCHEMA",
                                    f"{name}.{key} 不应是嵌套对象", path=str(path),
                                    hint=f"写成单行相对目录：{key}: {key}"))
                continue
            val = str(val).strip().strip("'\"")
            if not val:
                issues.append(Issue("EMPTY_MAPPING", f"{name}.{key} 为空", path=str(path),
                                    hint=f"补 {key}: {key}"))
                continue
            if "/" in val or "\\" in val or os.path.isabs(val) or _is_absolute(val):
                issues.append(Issue("MAPPING_NOT_RELATIVE",
                                    f"{name}.{key} 应是相对 base_path 的目录名: {val!r}",
                                    path=str(path),
                                    hint=f"写成 {key}: {key}（子目录可写 a/b，但不能是绝对路径）"))
                continue
            if require_dirs and not (Path(base) / val).is_dir():
                issues.append(Issue("MAPPING_DIR_MISSING",
                                    f"{name}.{key} 目录不存在: {Path(base) / val}",
                                    path=str(path),
                                    hint=f"在 {base} 下建 {val}/ 或修正 {key} 映射"))
    return issues


def model_search_dirs(path: Path, kind_keys: tuple[str, ...] | list[str]) -> list[Path]:
    """Declared model search dirs for one or more category keys. Raises RuntimeError without PyYAML."""
    if not path.is_file():
        return []
    data, _ = _load_yaml(Path(path))
    if not isinstance(data, dict):
        return []
    wanted = set(kind_keys)
    dirs: list[Path] = []
    for section in _sections(data).values():
        base = section.get("base_path")
        if not base or not str(base).strip():
            continue
        base_path = Path(str(base).strip().strip("'\""))
        for key, val in section.items():
            if key in ("base_path", "is_default") or str(key) not in wanted:
                continue
            d = base_path / str(val).strip().strip("'\"")
            if d not in dirs:
                dirs.append(d)
    return dirs


def _find_file(dirs: list[Path], name: str) -> Path | None:
    rel = str(name).replace("\\", "/").strip("/")
    for d in dirs:
        cand = d / rel
        if cand.is_file():
            return cand
        if os.name == "nt" and d.is_dir():
            cur = d
            ok = True
            for part in Path(rel).parts:
                if not cur.is_dir():
                    ok = False
                    break
                exact = cur / part
                if exact.is_file() or exact.is_dir():
                    cur = exact
                    continue
                hits = [e for e in cur.iterdir() if e.name.casefold() == part.casefold()]
                if len(hits) != 1:
                    ok = False
                    break
                cur = hits[0]
            if ok and cur.is_file():
                return cur
    return None


def check_workflow_models(yaml_path: Path, graph: dict, *, require_dirs: bool = True) -> list[Issue]:
    """Resolve model names referenced by a workflow against declared YAML paths.

    Returns structured Issues: error MODEL_NOT_FOUND when declared search dirs were
    checked and the model is absent; warning MODEL_PATH_UNVERIFIED when YAML/PyYAML
    or the relevant category is unavailable (never reported as found).
    """
    if not yaml_path.is_file():
        return [Issue("MISSING_FILE", f"文件不存在: {yaml_path}", path=str(yaml_path))]
    issues: list[Issue] = []
    try:
        data, _ = _load_yaml(Path(yaml_path))
    except RuntimeError as exc:
        return [Issue("MODEL_PATH_UNVERIFIED", str(exc), path=str(yaml_path), severity="warning")]
    if not isinstance(data, dict):
        return [Issue("YAML_SYNTAX", "模型路径 YAML 无法解析，无法验证模型文件",
                      path=str(yaml_path))]
    # Reuse structural validation so missing base dirs become errors, not silent not_found.
    issues.extend(i for i in validate(Path(yaml_path), require_dirs=require_dirs)
                  if i.severity == "error")
    seen: set[tuple[str, str]] = set()
    for node in (graph or {}).values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs") or {}
        if not isinstance(inputs, dict):
            continue
        for field, value in inputs.items():
            if field not in MODEL_FIELD_KINDS or not isinstance(value, str) or not value.strip():
                continue
            value = value.strip()
            if PLACEHOLDER_RE.search(value):
                continue       # placeholder handled by the config gate
            kind_keys = MODEL_FIELD_KINDS[field]
            key = (field, value)
            if key in seen:
                continue
            seen.add(key)
            try:
                dirs = model_search_dirs(Path(yaml_path), kind_keys)
            except RuntimeError as exc:
                issues.append(Issue("MODEL_PATH_UNVERIFIED", str(exc), path=str(yaml_path),
                                    severity="warning"))
                continue
            if not dirs:
                issues.append(Issue(
                    "MODEL_PATH_UNVERIFIED",
                    f"工作流字段 {field}={value!r} 没有对应的模型目录映射"
                    f"（类别 {', '.join(kind_keys)}），搜索范围不完整，不能判定存在",
                    path=str(yaml_path), severity="warning",
                    hint="在 extra_model_paths.yaml 任一配置块中补对应目录映射"))
                continue
            existing_dirs = [d for d in dirs if d.is_dir()]
            if not existing_dirs:
                continue           # BASE_PATH_MISSING/MAPPING_DIR_MISSING already reported
            hit = _find_file(existing_dirs, value)
            if hit is None:
                issues.append(Issue(
                    "MODEL_NOT_FOUND",
                    f"模型不存在：{field}={value!r}；已检查 {', '.join(str(d) for d in existing_dirs)}",
                    path=str(yaml_path),
                    hint="把模型放到已配置目录，或修正 extra_model_paths.yaml 的类别映射"))
    return issues


def _cli() -> int:
    ap = argparse.ArgumentParser(description="Validate task-local extra_model_paths.yaml before ComfyUI starts")
    ap.add_argument("yaml", type=Path, help="task-root extra_model_paths.yaml")
    ap.add_argument("--workflow", type=Path, default=None,
                    help="optional workflow API json：同时核对其中引用的模型文件是否存在")
    ap.add_argument("--no-dir-check", action="store_true",
                    help="syntax/schema only (e.g. off-host lint)")
    ap.add_argument("--lint-only", action="store_true",
                    help="build-time placeholder check; no PyYAML needed, no dir checks")
    ap.add_argument("--json", action="store_true", help="machine-readable result")
    a = ap.parse_args()

    try:
        if a.lint_only:
            if not a.yaml.is_file():
                issues = [Issue("MISSING_FILE", f"文件不存在: {a.yaml}", path=str(a.yaml))]
            else:
                issues = _check_placeholders(a.yaml.read_text(encoding="utf-8", errors="replace"))
        else:
            issues = validate(a.yaml, require_dirs=not a.no_dir_check)
            if a.workflow is not None:
                try:
                    graph = json.loads(a.workflow.read_text(encoding="utf-8-sig"))
                except (OSError, ValueError) as exc:
                    issues.append(Issue("WORKFLOW_UNREADABLE", f"无法读取工作流: {exc}",
                                        path=str(a.workflow)))
                else:
                    issues.extend(i for i in check_workflow_models(
                        a.yaml, graph, require_dirs=not a.no_dir_check)
                        if i.code not in {x.code for x in issues})
    except RuntimeError as e:
        print(f"[ENV] {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"[ENV] cannot read {a.yaml}: {e}", file=sys.stderr)
        return 2

    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]
    result = {"tool_version": TOOL_VERSION, "file": str(a.yaml),
              "passed": not errors, "issues": [i.as_dict() for i in issues],
              "error_count": len(errors), "warning_count": len(warnings)}
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for issue in issues:
            print(issue, file=sys.stderr)
        print(f"EXTRA_MODEL_PATHS {'OK' if not errors else 'FAILED'}: "
              f"{len(errors)} error(s), {len(warnings)} warning(s); tool={TOOL_VERSION}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(_cli())