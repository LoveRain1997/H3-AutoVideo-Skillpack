#!/usr/bin/env python3
"""ComfyUI extra_model_paths.yaml preflight gate (start-time hard gate).

The task-local extra_model_paths.yaml is passed to `main.py
--extra-model-paths-config` before any service starts. A placeholder, bad
YAML syntax, or a missing directory silently produces an empty model list and
POST /prompt 400 (value_not_in_list) - the exact 2026-12-06 incident. This
validator is the missing pre-start gate.

Run with the SAME Python that will launch ComfyUI (it owns PyYAML):

    <cfPy> tools/validate_extra_model_paths.py <task-root>/extra_model_paths.yaml

Exit codes (stable):
    0  valid
    1  validation failed (errors on stdout/stderr, actionable)
    2  tool environment failure (PyYAML missing / unreadable file)

A task copy is placed in <task>/tools/ by build.py so the task runs standalone.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

TOOL_VERSION = "1.0.0"
REQUIRED_KEYS = (
    "checkpoints", "clip", "clip_vision", "diffusion_models", "unet", "vae",
    "vae_approx", "loras", "embeddings", "upscale_models", "audio_encoders",
    "text_encoders",
)
PLACEHOLDER_RE = re.compile(
    r"EDIT-ME|<[^<>\n]+>|TODO|\bFIXME\b|\$\{[^}\n]+\}|\{\{[^}\n]+\}\}", re.I)


class Issue:
    __slots__ = ("code", "message", "path", "line", "column", "hint")

    def __init__(self, code, message, path=None, line=None, column=None, hint=None):
        self.code, self.message, self.path = code, message, path
        self.line, self.column, self.hint = line, column, hint

    def as_dict(self):
        return {"code": self.code, "message": self.message, "path": self.path,
                "line": self.line, "column": self.column, "hint": self.hint}

    def __str__(self):
        loc = f"{self.path}:{self.line}:{self.column}: " if self.line else \
              (f"{self.path}: " if self.path else "")
        msg = f"{loc}[{self.code}] {self.message}"
        return msg + (f" | 修复: {self.hint}" if self.hint else "")


def _check_placeholders(text: str) -> list[Issue]:
    issues = []
    for i, line in enumerate(text.splitlines(), 1):
        # Skip comments - templates are allowed to describe EDIT-ME.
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
    # Windows drive with forward slashes (E:/models) - os.path.isabs on POSIX
    # would say no, but the gate runs on the ComfyUI host (Windows here).
    return bool(re.match(r"^[A-Za-z]:[\\/]", p))


def validate(path: Path, require_dirs: bool = True) -> list[Issue]:
    issues: list[Issue] = []
    if not path.is_file():
        return [Issue("MISSING_FILE", f"文件不存在: {path}", path=str(path),
                      hint="从 templates/extra_model_paths.yaml 复制到任务根并填 base_path")]
    text = path.read_text(encoding="utf-8", errors="replace")
    issues.extend(_check_placeholders(text))

    try:
        import yaml
    except ImportError as e:
        raise RuntimeError("PyYAML unavailable - run this gate with the ComfyUI Python") from e

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        issue = Issue("YAML_SYNTAX", f"YAML 语法错误: {getattr(e, 'problem', str(e))}",
                      path=str(path),
                      hint="YAML 里未加引号的盘符冒号（base_path: E:\\models）会断句，"
                           "写成 base_path: 'E:/models'")
        if mark is not None:
            issue.line, issue.column = mark.line + 1, mark.column + 1
        return issues + [issue]

    if not isinstance(data, dict) or not isinstance(data.get("local"), dict):
        return issues + [Issue("SCHEMA", "缺少 local: 配置块", path=str(path),
                               hint="模板结构: local: 下含 base_path 与 12 类目录映射")]
    local = data["local"]
    base = local.get("base_path")
    if not base or not str(base).strip():
        issues.append(Issue("EMPTY_BASE_PATH", "local.base_path 为空", path=str(path),
                            hint="填本机 ComfyUI models 目录绝对路径"))
    else:
        base = str(base).strip().strip("'\"")
        if not _is_absolute(base):
            issues.append(Issue("RELATIVE_BASE_PATH", f"base_path 不是绝对路径: {base!r}",
                                path=str(path),
                                hint="用绝对路径；Windows 盘符建议正斜杠并加引号: 'E:/ComfyUI/models'"))
        elif require_dirs and not Path(base).is_dir():
            issues.append(Issue("BASE_PATH_MISSING", f"模型根目录不存在: {base}", path=str(path),
                                hint="确认 ComfyUI 安装位置，或用 setup_comfyui.py 安装模型"))

    for key in REQUIRED_KEYS:
        if key not in local:
            issues.append(Issue("MISSING_MAPPING", f"缺少目录映射 local.{key}", path=str(path),
                                hint=f"补一行 {key}: {key}"))
            continue
        val = str(local[key]).strip().strip("'\"")
        if not val:
            issues.append(Issue("EMPTY_MAPPING", f"local.{key} 为空", path=str(path),
                                hint=f"补 {key}: {key}"))
            continue
        if "/" in val or "\\" in val or os.path.isabs(val):
            issues.append(Issue("MAPPING_NOT_RELATIVE",
                                f"local.{key} 应是相对 base_path 的目录名: {val!r}", path=str(path),
                                hint=f"写成 {key}: {key}"))
            continue
        if require_dirs and base and _is_absolute(base):
            target = Path(base) / val
            if not target.is_dir():
                issues.append(Issue("MAPPING_DIR_MISSING",
                                    f"local.{key} 目录不存在: {target}", path=str(path),
                                    hint=f"在 {base} 下建 {val}/ 或确认模型目录结构"))
    return issues


def _cli() -> int:
    ap = argparse.ArgumentParser(description="Validate task-local extra_model_paths.yaml before ComfyUI starts")
    ap.add_argument("yaml", type=Path, help="task-root extra_model_paths.yaml")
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
    except RuntimeError as e:
        print(f"[ENV] {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"[ENV] cannot read {a.yaml}: {e}", file=sys.stderr)
        return 2

    result = {"tool_version": TOOL_VERSION, "file": str(a.yaml),
              "passed": not issues, "issues": [i.as_dict() for i in issues]}
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for issue in issues:
            print(issue, file=sys.stderr)
        print(f"EXTRA_MODEL_PATHS {'OK' if not issues else 'FAILED'}: "
              f"{len(issues)} issue(s); tool={TOOL_VERSION}")
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(_cli())
