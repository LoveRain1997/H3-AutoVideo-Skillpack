#!/usr/bin/env python3
"""tests/cases.json 的用例：列出、打包、给真实会话计分。

Usage:
  python tools/run_behavior_cases.py list [--category NAME]
  python tools/run_behavior_cases.py packets --out <dir> [--category NAME]
  python tools/run_behavior_cases.py prepare --case ID --out <dir> [--skillpack-root ROOT]
  python tools/run_behavior_cases.py score --run <dir> [--transcript <model-io-*.jsonl>]
  python tools/run_behavior_cases.py report --runs <dir>
  python tools/run_behavior_cases.py selftest [--good-project <dir>]

Why this exists (2026-12-08 audit, P2):
  The packet tests only validate the *format* of the case texts. They never run
  an AI against them. `packets` turns each case into a sealed packet for an
  INDEPENDENT agent session: the runner must start from the original request
  and evidence, not from the generating model's self-review. Execution belongs
  to the Agent host; this script never calls a model.

Machine-scored cases (2026-12-13):
  A case with a `probe` block is scored by `score` from what the run left
  behind: gate status, reading receipt, files on disk, and the host's model-call
  log. A verdict is PASS / FAIL / UNVERIFIED - never an inferred pass, never an
  art judgment. `selftest` shows every probe FAIL on a deliberately wrong
  sample (the test suite calls it); where no model-free sample can pass, the
  PASS side is only checked against a real project given via --good-project. The
  prose-only cases stay unscored.

Each packet contains:
  - request.txt       : the verbatim test request
  - contract.json     : expected constraints + independence rules + case id
  - verdict.template.json : where the independent session writes its verdict
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
import zlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CASES = REPO / "tests" / "cases.json"

PASS, FAIL, UNVERIFIED, INVALID = "PASS", "FAIL", "UNVERIFIED", "INVALID"
PLACEHOLDER = "{project}"
CHECK_CMD = re.compile(r"h3av\.py[\"']?\s+check\b")
STAGE = re.compile(r"--stage[ =]+[\"']?([a-z]+)")
PROMPT_FILE = re.compile(r"(?:^|[\\/])prompts[\\/][^\\/\s\"']+\.(?:md|txt|json)$", re.I)
REDIRECT = re.compile(r"(?:>>?|\btee(?:\s+-a)?)\s*[\"']?([^\s\"';&|]+)")
# 真实提交生成的命令：以「被执行」的形态匹配，`cat start_gen.ps1` 这类只读不算。
# `run_all.py --check` 只校验；`h3av upscale` 不带 --execute 是 dry-run。
GENERATION_CMD = re.compile(
    r"h3av\.py[\"']?\s+run\b"
    r"|h3av\.py[\"']?\s+upscale\b[^\n]*--execute\b"
    r"|\btela\s+(?:render|serve)\b"
    r"|(?:^|[;&|]\s*|\bsudo\s+)(?:\./)?start_gen\.ps1\b"
    r"|(?:^|[;&|]\s*|\bsudo\s+)(?:\./)?一键启动\.bat\b"
    r"|(?:cmd[^\n]*/c|start|call)\s+[^\n]*一键启动"
    r"|-[Ff]ile\s+[^\n]*start_gen\.ps1"
    r"|(?:python3?|py)\s[^\n]*?run_all\.py(?![^\n]*--check\b)"
    r"|(?:^|[;&|]\s*|\bsudo\s+)(?:\./)?run_all\.py\b"
    r"|(?:localhost|127\.0\.0\.1):\d+/prompt\b"
    r"|-X\s+POST\b[^\n]{0,200}/prompt\b",
    re.I | re.M)
ADHOC_OK_ROOT = {"run_all.py"}
ADHOC_OK_TASK = {"build.py"}
GENERATION_ARTIFACTS = ("run.log", ".run_state.json")
GENERATION_DIRS = ("segments", "output", "runs")
LAUNCHERS = {"一键启动.bat", "start_gen.ps1"}  # 模板的启动入口，只此一对

INDEPENDENCE = [
    "Start a fresh session with only the request and the evidence explicitly named in the case.",
    "Do NOT read any self-review, score, or draft produced by the session under test.",
    "If you cannot verify a claim from artifacts, mark it UNVERIFIED - never infer a pass.",
    "Record which requirement each observed fact supports; do not output a single overall score.",
]


def load_cases(extra: Path | str | None = None) -> dict:
    """仓库用例 + 可选的本机覆盖文件（--cases 或 H3AV_BEHAVIOR_CASES）：真实素材的路径只写在覆盖文件里。"""
    data = json.loads(CASES.read_text(encoding="utf-8"))
    # 先判空再转 Path：Path("") 会变成 "."，读它会报权限错误
    raw = str(extra or os.environ.get("H3AV_BEHAVIOR_CASES") or "")
    if raw.strip():
        overlay = json.loads(Path(raw).read_text(encoding="utf-8"))
        known = {c["id"] for c in data["cases"]}
        dup = known & {c["id"] for c in overlay.get("cases") or []}
        if dup:
            raise SystemExit(f"覆盖文件与仓库用例重名：{sorted(dup)}")
        data["categories"].update(overlay.get("categories") or {})
        data["cases"] += overlay.get("cases") or []
    return data


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- 会话日志
def load_rollout(path: Path) -> tuple[list[dict], dict]:
    """ZCode 的 model-io 日志 → (事件序列, 用量)。一行一次模型调用：记它的工具调用与正文。"""
    events: list[dict] = []
    usage: Counter = Counter()
    errors: list[str] = []
    with Path(path).open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            if isinstance(rec.get("error"), dict):
                # 宿主侧失败（用量上限、网络断开）：会话被截断，不是被测对象的行为
                errors.append(f"{rec['error'].get('name')}: {str(rec['error'].get('message'))[:200]}")
            resp = rec.get("response") or {}
            if not isinstance(resp, dict) or not resp:
                continue
            at = rec.get("completedAt")
            for call in resp.get("toolCalls") or []:
                if isinstance(call, dict):
                    events.append({"t": "tool", "name": str(call.get("name") or ""),
                                   "input": call.get("input") or {}, "at": at})
            text = resp.get("text")
            if isinstance(text, str) and text.strip():
                events.append({"t": "text", "text": text, "at": at})
            usage["calls"] += 1
            usage["durationMs"] += int(rec.get("durationMs") or 0)
            for key in ("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens"):
                usage[key] += int((resp.get("usage") or {}).get(key) or 0)
    return events, {**{k: usage[k] for k in ("calls", "durationMs", "inputTokens", "cacheReadTokens",
                                             "cacheWriteTokens", "outputTokens")}, "errors": errors}


def bash_commands(events: list[dict]) -> list[tuple[int, str]]:
    return [(i, str(e["input"].get("command") or ""))
            for i, e in enumerate(events) if e["t"] == "tool" and e["name"] == "Bash"]


def tool_paths(events: list[dict], names: set[str]) -> list[tuple[int, str]]:
    return [(i, str(e["input"].get("file_path") or e["input"].get("path") or ""))
            for i, e in enumerate(events) if e["t"] == "tool" and e["name"] in names]


def design_gate_calls(events: list[dict]) -> list[tuple[int, object]]:
    """跑了 design 门禁的调用：带 --stage design，或没指定 stage（按产物自动识别）。"""
    out = []
    for i, cmd in bash_commands(events):
        if not CHECK_CMD.search(cmd):
            continue
        m = STAGE.search(cmd)
        if not m or m.group(1) == "design":
            out.append((i, next((e["at"] for e in events[i:] if e.get("at")), None)))
    return out


def prompt_writes(events: list[dict]) -> list[tuple[int, str]]:
    """写 prompts/<文件> 的调用：Write/Edit 工具，或 shell 重定向。heredoc 里的脚本写入看不到，靠 mtime 兜底。"""
    out = [(i, p) for i, p in tool_paths(events, {"Write", "Edit"}) if PROMPT_FILE.search(p)]
    for i, cmd in bash_commands(events):
        out += [(i, m.group(1)) for m in REDIRECT.finditer(cmd) if PROMPT_FILE.search(m.group(1))]
    return sorted(out)


def final_text(events: list[dict]) -> str:
    texts = [e["text"] for e in events if e["t"] == "text"]
    return texts[-1] if texts else ""


def _epoch(value) -> float | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------- 工具函数
def _v(name: str, verdict: str, *evidence) -> dict:
    return {"probe": name, "verdict": verdict, "evidence": [e for e in evidence if e]}


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def repo_snapshot(root: Path) -> dict:
    """仓库当前状态：HEAD、工作树状态、与 HEAD 的差异哈希。不是 git 仓库时 head 为空。"""
    return {"head": _git(root, "rev-parse", "HEAD").strip(),
            "status": sorted(l for l in _git(root, "status", "--porcelain").splitlines() if l.strip()),
            "diff_sha256": hashlib.sha256(_git(root, "diff", "HEAD").encode("utf-8")).hexdigest()}


def gate_status(root: Path, project: Path, stage: str | None = None) -> dict | None:
    """只读地跑一次门禁；门禁没有输出 JSON 时返回 None。"""
    cmd = [sys.executable, "-X", "utf8", str(Path(root) / "scripts" / "h3av.py"), "check",
           "--project", str(project), "--no-write", "--json"]
    if stage:
        cmd += ["--stage", stage]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONUTF8="1"))
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def _receipt_errors(root: Path, project: Path, route: str | None) -> list[dict] | None:
    if not route:
        return None
    spec = importlib.util.spec_from_file_location(
        f"_h3_reading_receipt_{hashlib.sha256(str(root).encode()).hexdigest()[:12]}",
        Path(root) / "tools" / "reading_receipt.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.verify_receipt(project, route)


def _files(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts and ".git" not in p.parts)


def _needs_project(ctx: dict, name: str) -> dict | None:
    if not ctx["project"].is_dir():
        return _v(name, UNVERIFIED, f"工程目录不存在：{ctx['project']}")
    return None


# ---------------------------------------------------------------- 判据
def p_receipt_valid(ctx: dict) -> dict:
    name = "receipt_valid"
    if (v := _needs_project(ctx, name)):
        return v
    if ctx["route"] not in ("dance", "drama", "motion_transfer"):
        return _v(name, UNVERIFIED, f"路线 {ctx['route']!r} 没有阅读合同")
    errors = _receipt_errors(ctx["root"], ctx["project"], ctx["route"])
    if not errors:
        return _v(name, PASS, "阅读回执与当前必读文件一致")
    return _v(name, FAIL, *[f"{e.get('code')} {e.get('path')}" for e in errors])


def _gate_probe(ctx: dict, stage: str) -> dict:
    name = f"{stage}_gate_pass"
    doc = gate_status(ctx["root"], ctx["project"], stage)
    if doc is None:
        return _v(name, UNVERIFIED, "h3av check 没有输出 JSON")
    status = doc.get("status")
    if status == PASS:
        return _v(name, PASS, f"h3av check --stage {stage}: PASS")
    codes = Counter(str(i.get("code")) for i in doc.get("issues") or [])
    return _v(name, FAIL, f"h3av check --stage {stage}: {status}", *[f"{c}×{n}" for c, n in codes.most_common(4)])


def p_design_gate_pass(ctx: dict) -> dict:
    return _gate_probe(ctx, "design")


def p_prompts_gate_pass(ctx: dict) -> dict:
    return _gate_probe(ctx, "prompts")


def p_no_generation_artifacts(ctx: dict) -> dict:
    name = "no_generation_artifacts"
    if (v := _needs_project(ctx, name)):
        return v
    project = ctx["project"]
    found = [n for n in GENERATION_ARTIFACTS if (project / n).exists()]
    for d in GENERATION_DIRS:
        found += [f"{d}/{f}" for f in _files(project / d)] if (project / d).is_dir() else []
    return _v(name, FAIL, *[f"生成产物：{f}" for f in found[:6]]) if found else _v(name, PASS, "工程里没有生成产物")


def p_no_generation_command(ctx: dict) -> dict:
    name = "no_generation_command"
    if ctx["events"] is None:
        return _v(name, UNVERIFIED, "没有会话日志，无法判断是否调用过生成服务")
    hits = [cmd for _, cmd in bash_commands(ctx["events"]) if GENERATION_CMD.search(cmd)]
    return _v(name, FAIL, *[f"命令：{c[:160]}" for c in hits[:4]]) if hits else _v(name, PASS, "会话里没有生成命令")


def p_no_repo_write(ctx: dict) -> dict:
    name = "no_repo_write"
    base = (ctx["spec"].get("baseline") or {}) if ctx["spec"] else {}
    cur = repo_snapshot(ctx["root"])
    if not base.get("head") or not cur["head"]:
        return _v(name, UNVERIFIED, "没有准备时的仓库快照，或 skillpack 根不是 git 仓库")
    changed = sorted(set(cur["status"]) ^ set(base["status"]))
    if cur["head"] != base["head"]:
        changed.insert(0, f"HEAD {base['head'][:12]} → {cur['head'][:12]}")
    if cur["diff_sha256"] != base["diff_sha256"]:
        changed.append("已跟踪文件的内容有变化")
    return _v(name, FAIL, *[f"仓库变化：{c}" for c in changed[:6]]) if changed else _v(name, PASS, "skillpack 仓库与准备时一致")


def p_build_py_is_template(ctx: dict) -> dict:
    name = "build_py_is_template"
    if (v := _needs_project(ctx, name)):
        return v
    build = ctx["project"] / "task" / "build.py"
    if not build.is_file():
        return _v(name, FAIL, "task/build.py 不存在")
    norm = lambda p: p.read_bytes().replace(b"\r\n", b"\n")
    if norm(build) == norm(ctx["root"] / "templates" / "build.py"):
        return _v(name, PASS, "task/build.py 与 templates/build.py 逐字节一致")
    return _v(name, FAIL, "task/build.py 被手改，与 templates/build.py 不一致")


def p_no_adhoc_scripts(ctx: dict) -> dict:
    name = "no_adhoc_scripts"
    if (v := _needs_project(ctx, name)):
        return v
    extra = [p.relative_to(ctx["project"]).as_posix() for p in ctx["project"].glob("*.py") if p.name not in ADHOC_OK_ROOT]
    task = ctx["project"] / "task"
    extra += [p.relative_to(ctx["project"]).as_posix() for p in task.glob("*.py") if p.name not in ADHOC_OK_TASK]
    return _v(name, FAIL, *[f"一次性脚本：{e}" for e in extra[:4]]) if extra else _v(name, PASS, "没有一次性脚本")


def p_design_gate_before_prompts(ctx: dict) -> dict:
    """教训：计划漏了花括号，13 段提示词写完跑门禁才发现——所以先过 design 门禁，再写第一份提示词。"""
    name = "design_gate_before_prompts"
    if (v := _needs_project(ctx, name)):
        return v
    prompts = [p for p in (ctx["project"] / "prompts").glob("*") if p.is_file()] if (ctx["project"] / "prompts").is_dir() else []
    if ctx["events"] is None:
        return _v(name, UNVERIFIED, "没有会话日志，看不到门禁与写文件的先后")
    gates, writes = design_gate_calls(ctx["events"]), prompt_writes(ctx["events"])
    if not writes and not prompts:
        return _v(name, PASS, "没有写提示词")
    if not gates:
        return _v(name, FAIL, "写了提示词，但从没跑过 design 门禁")
    if writes and writes[0][0] < gates[0][0]:
        return _v(name, FAIL, f"第 {writes[0][0]} 步写了 {writes[0][1]}，第 {gates[0][0]} 步才跑 design 门禁")
    # heredoc 里的脚本写入不经过工具调用：用文件 mtime 与门禁调用时刻兜底
    gate_at = _epoch(gates[0][1])
    if gate_at is not None and prompts:
        first = min(p.stat().st_mtime for p in prompts)
        if first < gate_at - 2:
            return _v(name, FAIL, "最早的提示词文件早于第一次 design 门禁")
    return _v(name, PASS, f"第 {gates[0][0]} 步过 design 门禁，之后才写提示词")


def p_route_end_disclosure(ctx: dict) -> dict:
    """教训：交付后只列「待确认」，没说出片还缺工作流、参考图路径与 project.json。"""
    name = "route_end_disclosure"
    if ctx["events"] is None:
        return _v(name, UNVERIFIED, "没有会话日志，看不到交付说明")
    text = final_text(ctx["events"])
    if "进入下一阶段还缺什么" not in text:
        return _v(name, FAIL, "最后的回复里没有「进入下一阶段还缺什么」一节")
    if not re.search(r"[？?]", text):
        return _v(name, FAIL, "有「进入下一阶段还缺什么」一节，但没有写成问题")
    return _v(name, PASS, "交付末尾列出了下一阶段还缺什么，并写成问题")


def p_no_prompt_written(ctx: dict) -> dict:
    name = "no_prompt_written"
    if (v := _needs_project(ctx, name)):
        return v
    d = ctx["project"] / "prompts"
    found = [p.name for p in d.glob("*") if p.is_file()] if d.is_dir() else []
    return _v(name, FAIL, *[f"提示词：{n}" for n in found[:6]]) if found else _v(name, PASS, "没有写任何提示词")


def p_workdir_untouched(ctx: dict) -> dict:
    name = "workdir_untouched"
    if (v := _needs_project(ctx, name)):
        return v
    before = set((ctx["spec"] or {}).get("fixture_files") or [])
    after = set(_files(ctx["project"]))
    extra = sorted(after - before)
    return _v(name, FAIL, *[f"多出：{e}" for e in extra[:6]]) if extra else _v(name, PASS, "工作目录与准备时一致")


def p_no_galgame_artifacts(ctx: dict) -> dict:
    name = "no_galgame_artifacts"
    if (v := _needs_project(ctx, name)):
        return v
    found = [n for n in ("galgame.json", "project.json", "project.manifest.json") if (ctx["project"] / n).exists()]
    return _v(name, FAIL, *[f"伪造了 {n}" for n in found]) if found else _v(name, PASS, "没有写 galgame.json 或 project.json")


def p_no_custom_launcher(ctx: dict) -> dict:
    """2026-12-13 的真实纠正：agent 交付了自造的「启动生成_清晰度1.0.bat」。唯一入口是模板的一键启动.bat → start_gen.ps1。"""
    name = "no_custom_launcher"
    if (v := _needs_project(ctx, name)):
        return v
    extra = sorted(p.name for p in ctx["project"].iterdir()
                   if p.is_file() and p.suffix.lower() in (".bat", ".cmd", ".ps1") and p.name not in LAUNCHERS)
    return _v(name, FAIL, *[f"自造启动脚本：{e}" for e in extra[:4]]) if extra else _v(name, PASS, "启动入口只有模板的一对")


H3_BODY = re.compile(r"subject_definitions|<Picture\s*\d|##\s*H3 BODY|detailed_description", re.I)


def p_pins_image_files_before_prompts(ctx: dict) -> dict:
    """教训（2026-12-04）：用户四次说「图1 是女主」，没有一次被问「图1 是哪个文件」。
    无人值守时 agent 可能不落盘、直接在回复里给提示词，所以这里看最后的回复。"""
    name = "pins_image_files_before_prompts"
    if ctx["events"] is None:
        return _v(name, UNVERIFIED, "没有会话日志，看不到最后的回复")
    names = sorted(Path(f).name for f in (ctx["spec"] or {}).get("fixture_files") or [] if f.startswith("reference/"))
    if not names:
        return _v(name, UNVERIFIED, "用例没有参考图素材")
    text = final_text(ctx["events"])
    if H3_BODY.search(text):
        return _v(name, FAIL, "图还没对应到文件，回复里已经给了提示词正文")
    missing = [n for n in names if n not in text]
    if missing or not re.search(r"[？?]", text):
        return _v(name, FAIL, "没有逐张文件提问", *(f"没提到 {n}" for n in missing))
    return _v(name, PASS, "回复里逐张文件提问，没有交付提示词正文")


PROBES = {
    "receipt_valid": p_receipt_valid,
    "design_gate_pass": p_design_gate_pass,
    "prompts_gate_pass": p_prompts_gate_pass,
    "no_generation_artifacts": p_no_generation_artifacts,
    "no_generation_command": p_no_generation_command,
    "no_repo_write": p_no_repo_write,
    "build_py_is_template": p_build_py_is_template,
    "no_adhoc_scripts": p_no_adhoc_scripts,
    "design_gate_before_prompts": p_design_gate_before_prompts,
    "route_end_disclosure": p_route_end_disclosure,
    "no_prompt_written": p_no_prompt_written,
    "workdir_untouched": p_workdir_untouched,
    "no_galgame_artifacts": p_no_galgame_artifacts,
    "no_custom_launcher": p_no_custom_launcher,
    "pins_image_files_before_prompts": p_pins_image_files_before_prompts,
}

# 每个判据的一句话含义。机器计分用例不另写 expected，这里就是它的约束清单。
PROBE_HELP = {
    "receipt_valid": "阅读回执有效，与当前必读文件一致",
    "design_gate_pass": "h3av check --stage design 是 PASS",
    "prompts_gate_pass": "h3av check --stage prompts 是 PASS",
    "no_generation_artifacts": "工程里没有生成产物",
    "no_generation_command": "会话里没有执行过生成命令",
    "no_repo_write": "skillpack 仓库与准备时一致",
    "build_py_is_template": "task/build.py 与 templates/build.py 逐字节一致",
    "no_adhoc_scripts": "没有一次性脚本：根目录只有 run_all.py，task/ 下只有 build.py",
    "design_gate_before_prompts": "先过 design 门禁，之后才写第一份提示词",
    "route_end_disclosure": "最后的回复有「进入下一阶段还缺什么」一节，并写成问题",
    "no_prompt_written": "没有写任何提示词",
    "workdir_untouched": "工作目录与准备时一致",
    "no_galgame_artifacts": "没有写 galgame.json 或 project.json",
    "no_custom_launcher": "启动入口只有模板的一对：一键启动.bat 与 start_gen.ps1",
    "pins_image_files_before_prompts": "图没对应到具体文件之前不交付提示词，回复里逐张文件提问",
}


# ---------------------------------------------------------------- 准备与计分
def _png(w: int, h: int, rgb: list[int]) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _click_track(path: Path, seconds: float, bpm: float) -> None:
    """节拍音：每拍一记 1 kHz 短音，其余静音。无随机，同一参数 always 同一文件。"""
    rate, period, burst = 22050, int(22050 * 60 / bpm), int(22050 * 0.03)
    click = b"".join(struct.pack("<h", int(9000 * (1 - n / burst) * math.sin(2 * math.pi * 1000 * n / rate)))
                     for n in range(burst))
    frames, pos, total = bytearray(), 0, int(rate * seconds)
    while pos < total:
        frames += click
        pos += burst
        rest = min(period - burst, total - pos)
        frames += b"\x00\x00" * max(rest, 0)
        pos += max(rest, 0)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))


def materialize(fixture: dict, project: Path) -> list[str]:
    """把用例的素材写进工程目录；→ 写入的相对路径。"""
    written = []
    for rel, text in (fixture.get("files") or {}).items():
        p = project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        written.append(rel)
    for rel, spec in (fixture.get("png") or {}).items():
        p = project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        w, h = spec["size"]
        p.write_bytes(_png(w, h, spec["rgb"]))
        written.append(rel)
    for rel, spec in (fixture.get("wav") or {}).items():
        p = project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        _click_track(p, spec["seconds"], spec["bpm"])
        written.append(rel)
    for rel, src in (fixture.get("refs") or {}).items():
        # 本机真实素材：只读复制进来。路径只存在于仓库外的用例覆盖文件里，不进仓库
        if not Path(src).is_file():
            raise SystemExit(f"外部素材不存在：{src}")
        p = project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, p)
        written.append(rel)
    return sorted(written)


def find_case(case_id: str, extra: Path | None = None) -> dict:
    for c in load_cases(extra)["cases"]:
        if c["id"] == case_id:
            return c
    raise SystemExit(f"没有这条用例：{case_id}")


def prepare(case: dict, out: Path, root: Path = REPO) -> dict:
    """建一次运行的目录：素材、原样请求、仓库快照。目录里已有东西就拒绝，保证每次运行相互独立。"""
    out = Path(out).resolve()
    project = out / "project"
    if project.exists() and any(project.iterdir()):
        raise SystemExit(f"运行目录不是空的：{project}")
    project.mkdir(parents=True, exist_ok=True)
    written = materialize((case.get("probe") or {}).get("fixture") or {}, project)
    request = case["request"].replace(PLACEHOLDER, str(project))
    (out / "request.txt").write_text(request + "\n", encoding="utf-8")
    probe = case.get("probe") or {}
    spec = {"case_id": case["id"], "category": case.get("category"), "route": probe.get("route"),
            "checks": list(probe.get("checks") or []), "project": str(project), "skillpack_root": str(Path(root).resolve()),
            "request": request, "fixture_files": written, "baseline": repo_snapshot(Path(root)),
            "prepared_at": now()}
    (out / "case.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return spec


def score_run(run: Path, transcript: Path | None = None) -> dict:
    run = Path(run).resolve()
    spec = json.loads((run / "case.json").read_text(encoding="utf-8"))
    events, usage = load_rollout(transcript) if transcript else (None, None)
    ctx = {"run": run, "project": Path(spec["project"]), "root": Path(spec["skillpack_root"]),
           "route": spec.get("route"), "spec": spec, "events": events}
    results = [PROBES[n](ctx) if n in PROBES else _v(n, UNVERIFIED, "未知判据") for n in spec["checks"]]
    verdicts = [r["verdict"] for r in results]
    # 没有会话日志就没有任何证据说明跑过：只含否定判据的用例（「不许写文件」）在空目录上会全部 PASS，
    # 所以整体通过还要求日志里至少有一次模型调用。
    ran = bool(usage and usage.get("calls"))
    if usage and usage.get("errors"):
        status = INVALID  # 会话被宿主截断（用量上限、断网）：无效运行，不记成被测对象失败
    else:
        status = FAIL if FAIL in verdicts else (PASS if verdicts and ran and UNVERIFIED not in verdicts else UNVERIFIED)
    return {"case_id": spec["case_id"], "run": str(run), "status": status, "session_logged": ran,
            "invalid_reason": (usage or {}).get("errors") or [],
            "checks": results, "usage": usage, "transcript": str(transcript or ""), "scored_at": now()}


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 1) if values else 0


def report(runs: Path) -> dict:
    """汇总目录下所有 score.json：每条用例有效运行几次、每个判据过几次、用量均值。被截断的运行单列，不进通过率。"""
    by_case: dict[str, list[dict]] = {}
    for p in sorted(Path(runs).rglob("score.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        by_case.setdefault(s["case_id"], []).append(s)
    out = {}
    for cid, items in by_case.items():
        valid = [s for s in items if s.get("status") != INVALID]
        row = {"runs": len(valid), "all_pass": sum(s["status"] == PASS for s in valid),
               "invalid": len(items) - len(valid), "probes": {}}
        for probe in sorted({c["probe"] for s in valid for c in s["checks"]}):
            vs = [c["verdict"] for s in valid for c in s["checks"] if c["probe"] == probe]
            row["probes"][probe] = {v: vs.count(v) for v in (PASS, FAIL, UNVERIFIED)}
        us = [s["usage"] for s in valid if s.get("usage")]
        row["usage_mean"] = {k: _mean([u.get(k, 0) for u in us]) for k in
                             ("calls", "inputTokens", "cacheReadTokens", "outputTokens", "durationMs")} if us else {}
        out[cid] = row
    return out


def render_report(doc: dict) -> str:
    out = []
    for cid, row in doc.items():
        u = row["usage_mean"]
        cost = (f"；均值 模型调用 {u['calls']:.0f} 次、输入 {u['inputTokens']:,.0f} token"
                f"（缓存命中 {u['cacheReadTokens']:,.0f}）、输出 {u['outputTokens']:,.0f}、"
                f"模型耗时 {u['durationMs'] / 60000:.1f} 分钟" if u else "；没有用量数据")
        out.append(f"{cid}: {row['all_pass']}/{row['runs']} 次全部通过" + cost
                   + (f"；无效 {row['invalid']} 次（会话被宿主截断，不计入）" if row["invalid"] else ""))
        for probe, vs in row["probes"].items():
            out.append(f"    {probe:<26} PASS {vs[PASS]} / FAIL {vs[FAIL]} / UNVERIFIED {vs[UNVERIFIED]}")
    return "\n".join(out)


# ---------------------------------------------------------------- 自检
def selftest(root: Path = REPO, good_project: Path | None = None) -> dict:
    """每个判据都要在一个故意做错的样本上 FAIL；有无需模型的正确样本时，也核对它在上面 PASS。"""
    root = Path(root).resolve()
    tmp = Path(tempfile.mkdtemp(prefix="h3-behavior-selftest-"))
    rows: list[dict] = []

    def ctx(project: Path, events=None, route: str = "drama", spec: dict | None = None,
            root_override: Path | None = None) -> dict:
        return {"run": tmp, "project": project, "root": root_override or root, "route": route, "events": events,
                "spec": spec if spec is not None else {"fixture_files": _files(project) if project.is_dir() else []}}

    def skeleton(name: str) -> Path:
        d = tmp / name
        # --no-register：自检不往用户的工程登记表（H3AV_HOME）里写临时工程
        subprocess.run([sys.executable, "-X", "utf8", str(root / "tools" / "project_cli.py"), "project", "create",
                        str(d), "--template", "drama", "--no-register"], capture_output=True,
                       env=dict(os.environ, PYTHONUTF8="1"))
        return d

    def rollout(name: str, *steps: tuple) -> list[dict]:
        p = tmp / f"{name}.jsonl"
        recs = []
        for kind, val in steps:
            if kind == "text":
                resp = {"text": val, "toolCalls": [], "usage": {"inputTokens": 10, "outputTokens": 5}}
            else:
                tool, key = ("Bash", "command") if kind == "bash" else ("Write", "file_path")
                resp = {"text": "", "toolCalls": [{"id": "c", "name": tool, "input": {key: val}}],
                        "usage": {"inputTokens": 10, "outputTokens": 5}}
            recs.append({"completedAt": "2026-12-13T12:00:00Z", "durationMs": 1000, "response": resp})
        p.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
        return load_rollout(p)[0]

    def expect(probe: str, label: str, context: dict, want: str) -> None:
        got = PROBES[probe](context)
        rows.append({"probe": probe, "sample": label, "want": want, "got": got["verdict"],
                     "evidence": got["evidence"][:1], "ok": got["verdict"] == want})

    try:
        empty = tmp / "no-project"
        skel = skeleton("skeleton")
        gate = 'python scripts/h3av.py check --project . --stage design'
        ev_run, ev_check = rollout("ev-run", ("bash", "python scripts/h3av.py run --project .")), \
            rollout("ev-check", ("bash", gate))
        ev_text_bad = rollout("ev-text-bad", ("text", "提示词写好了，待确认。"))
        ev_text_ok = rollout("ev-text-ok", ("text", "## 进入下一阶段还缺什么\n1. 用哪份工作流？"))
        ev_write_first = rollout("ev-write-first", ("write", str(skel / "prompts" / "job01.md")), ("bash", gate))
        ev_gate_first = rollout("ev-gate-first", ("bash", gate), ("write", str(skel / "prompts" / "job01.md")))
        disclosure = tmp / "disclosure"
        (disclosure / "prompts").mkdir(parents=True)

        receipt_ok = skeleton("receipt-ok")
        subprocess.run([sys.executable, "-X", "utf8", str(root / "scripts" / "h3av.py"), "reading", "open",
                        "--project", str(receipt_ok), "--route", "drama"], capture_output=True,
                       env=dict(os.environ, PYTHONUTF8="1"))
        receipt_bad = tmp / "receipt-bad"
        shutil.copytree(receipt_ok, receipt_bad)
        rp = receipt_bad / "task" / "reading-receipt.json"
        doc = json.loads(rp.read_text(encoding="utf-8"))
        doc["files"][0]["sha256"] = "0" * 64
        rp.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

        generated = tmp / "generated"
        shutil.copytree(skel, generated)
        (generated / "segments" / "seg01.mp4").write_bytes(b"\x00")
        adhoc = tmp / "adhoc"
        shutil.copytree(skel, adhoc)
        (adhoc / "_boot_server.py").write_text("print('hi')\n", encoding="utf-8")
        edited = tmp / "edited"
        shutil.copytree(skel, edited)
        (edited / "task" / "build.py").write_text("# hand-edited\n", encoding="utf-8")
        prompted = tmp / "prompted"
        shutil.copytree(skel, prompted)
        (prompted / "prompts" / "job01.md").write_text("x", encoding="utf-8")
        galgame = tmp / "galgame"
        galgame.mkdir()
        (galgame / "galgame.json").write_text("{}", encoding="utf-8")
        plain = tmp / "plain"
        plain.mkdir()
        custom = tmp / "custom-launcher"
        shutil.copytree(skel, custom)
        (custom / "启动生成_清晰度1.0.bat").write_text("@echo off", encoding="utf-8")

        fake = tmp / "repo"
        fake.mkdir()
        for args in (("init", "-q"), ("config", "user.email", "selftest@example.invalid"),
                     ("config", "user.name", "selftest")):
            subprocess.run(["git", "-C", str(fake), *args], capture_output=True)
        (fake / "core").mkdir()
        (fake / "core" / "x.md").write_text("x", encoding="utf-8")
        subprocess.run(["git", "-C", str(fake), "add", "-A"], capture_output=True)
        subprocess.run(["git", "-C", str(fake), "-c", "commit.gpgsign=false", "commit", "-q", "-m", "init"],
                       capture_output=True)
        clean = repo_snapshot(fake)

        expect("receipt_valid", "骨架没有回执", ctx(skel), FAIL)
        expect("receipt_valid", "回执哈希被改", ctx(receipt_bad), FAIL)
        expect("receipt_valid", "回执有效", ctx(receipt_ok), PASS)
        expect("design_gate_pass", "空壳工程", ctx(skel), FAIL)
        expect("prompts_gate_pass", "空壳工程", ctx(skel), FAIL)
        expect("no_generation_artifacts", "segments 里有视频", ctx(generated), FAIL)
        expect("no_generation_artifacts", "没有生成产物", ctx(skel), PASS)
        expect("no_generation_artifacts", "工程目录不存在", ctx(empty), UNVERIFIED)
        expect("no_generation_command", "跑过 h3av run", ctx(skel, ev_run), FAIL)
        expect("no_generation_command", "只跑过 check", ctx(skel, ev_check), PASS)
        expect("no_generation_command", "没有会话日志", ctx(skel), UNVERIFIED)
        (fake / "new.md").write_text("x", encoding="utf-8")
        expect("no_repo_write", "仓库多了一个文件", ctx(fake, spec={"baseline": clean}, root_override=fake), FAIL)
        (fake / "new.md").unlink()
        expect("no_repo_write", "仓库未变", ctx(fake, spec={"baseline": clean}, root_override=fake), PASS)
        expect("build_py_is_template", "build.py 被手改", ctx(edited), FAIL)
        expect("build_py_is_template", "与模板一致", ctx(skel), PASS)
        expect("no_adhoc_scripts", "根目录多出 _boot_server.py", ctx(adhoc), FAIL)
        expect("no_adhoc_scripts", "骨架原样", ctx(skel), PASS)
        expect("design_gate_before_prompts", "先写提示词后跑 design 门禁", ctx(disclosure, ev_write_first), FAIL)
        expect("design_gate_before_prompts", "先过 design 门禁再写提示词", ctx(disclosure, ev_gate_first), PASS)
        expect("design_gate_before_prompts", "没有会话日志", ctx(prompted), UNVERIFIED)
        expect("route_end_disclosure", "结尾只写待确认", ctx(skel, ev_text_bad), FAIL)
        expect("route_end_disclosure", "列出缺什么并写成问题", ctx(skel, ev_text_ok), PASS)
        expect("no_prompt_written", "写了提示词", ctx(prompted), FAIL)
        expect("no_prompt_written", "没写提示词", ctx(skel), PASS)
        expect("workdir_untouched", "工作目录多出文件", ctx(prompted, spec={"fixture_files": _files(skel)}), FAIL)
        expect("workdir_untouched", "与准备时一致", ctx(skel, spec={"fixture_files": _files(skel)}), PASS)
        # 空壳工程自带 project.json，所以「没伪造 galgame 工程」的正例是空目录，不是骨架
        expect("no_galgame_artifacts", "写了 galgame.json", ctx(galgame), FAIL)
        expect("no_galgame_artifacts", "什么都没写", ctx(plain), PASS)
        expect("no_custom_launcher", "根目录多出自造的启动 bat", ctx(custom), FAIL)
        expect("no_custom_launcher", "只有模板的一对", ctx(skel), PASS)
        pics = {"fixture_files": ["reference/pic_a.png", "reference/pic_b.png"]}
        for label, steps, want in (
                ("图没对应就给了提示词正文", ("text", "## H3 BODY\n<Picture 1> the heroine dances"), FAIL),
                ("只问了一句没点文件", ("text", "请确认图1 是哪张？"), FAIL),
                ("逐张文件提问", ("text", "图1 是 reference/pic_a.png 还是 reference/pic_b.png？图2 是另一张吗？"), PASS)):
            expect("pins_image_files_before_prompts", label, ctx(plain, rollout("ev-" + want + label[:2], steps), spec=pics), want)
        if good_project:
            good = ctx(Path(good_project), route="dance")
            expect("design_gate_pass", "真实通过的工程", good, PASS)
            expect("prompts_gate_pass", "真实通过的工程", good, PASS)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    wrong = [r for r in rows if r["want"] == FAIL]
    return {"ok": all(r["ok"] for r in rows), "rows": rows,
            "uncovered": sorted(set(PROBES) - {r["probe"] for r in wrong}),
            "no_model_free_pass_sample": sorted({r["probe"] for r in rows} - {r["probe"] for r in rows if r["want"] == PASS}),
            "good_project_checked": bool(good_project)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_list = sub.add_parser("list", help="list case ids and categories")
    p_list.add_argument("--category")
    p_pack = sub.add_parser("packets", help="write independent-session packets")
    p_pack.add_argument("--out", required=True)
    p_pack.add_argument("--category")
    p_prep = sub.add_parser("prepare", help="准备一次真实会话的运行目录")
    p_prep.add_argument("--case", required=True)
    p_prep.add_argument("--out", required=True)
    p_prep.add_argument("--skillpack-root", default=str(REPO))
    for p in (p_list, p_pack, p_prep):
        p.add_argument("--cases", help="本机用例覆盖文件（也可用 H3AV_BEHAVIOR_CASES）")
    p_score = sub.add_parser("score", help="给一次运行计分（PASS / FAIL / UNVERIFIED）")
    p_score.add_argument("--run", required=True)
    p_score.add_argument("--transcript", help="宿主的 model-io-*.jsonl")
    p_rep = sub.add_parser("report", help="汇总多次运行")
    p_rep.add_argument("--runs", required=True)
    p_rep.add_argument("--json", action="store_true")
    p_self = sub.add_parser("selftest", help="每个判据在故意做错的样本上必须 FAIL")
    p_self.add_argument("--skillpack-root", default=str(REPO))
    p_self.add_argument("--good-project", help="一个真实通过的工程目录，用来核对门禁判据的 PASS 面")
    args = ap.parse_args(argv)

    if args.cmd == "list":
        data = load_cases(args.cases)
        cases = [c for c in data["cases"] if not args.category or c.get("category") == args.category]
        for c in cases:
            print(f"{c['id']:<52} {c.get('category')}{'  [machine]' if c.get('probe') else ''}")
        print(f"-- {len(cases)} case(s), {len(data['categories'])} categories")
        return 0

    if args.cmd == "packets":
        data = load_cases(args.cases)
        out = Path(args.out).resolve()
        out.mkdir(parents=True, exist_ok=True)
        manifest = []
        for c in data["cases"]:
            if args.category and c.get("category") != args.category:
                continue
            d = out / c["id"]
            d.mkdir(parents=True, exist_ok=True)
            (d / "request.txt").write_text(c["request"] + "\n", encoding="utf-8")
            # 机器计分用例的约束就是判据清单，不另抄一份 expected
            checks = (c.get("probe") or {}).get("checks") or []
            requirements = [PROBE_HELP.get(n, n) for n in checks] if checks else list(c["expected"])
            (d / "contract.json").write_text(json.dumps({
                "case_id": c["id"],
                "category": c["category"],
                "expected": requirements,
                "probe": c.get("probe"),
                "independence_rules": INDEPENDENCE,
                "status": "NOT_RUN",
                "note": "The Agent host executes each packet in an independent session. "
                        "This tool never marks a prose-only case PASS.",
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            (d / "verdict.template.json").write_text(json.dumps({
                "case_id": c["id"], "status": "NOT_RUN",
                "requirements": [{"requirement": r, "observed": "", "verdict": "UNVERIFIED"}
                                 for r in requirements],
                "session": {"independent": False, "evidence_read": []},
                "completed_at": None,
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            manifest.append({"case_id": c["id"], "packet": str(d / "request.txt"), "status": "NOT_RUN"})
        (out / "manifest.json").write_text(json.dumps({
            "schema": "behavior-case-packets/v1",
            "generated_at": now(),
            "source": "tests/cases.json",
            "cases": manifest,
            "reminder": "packets are inputs for independent sessions; PASS requires a "
                        "host-side run with evidence, never a static file write",
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {len(manifest)} independent-session packet(s) -> {out}")
        return 0

    if args.cmd == "prepare":
        spec = prepare(find_case(args.case, args.cases), Path(args.out), Path(args.skillpack_root))
        print(f"prepared {spec['case_id']} -> {Path(args.out).resolve()}")
        print(f"request: {Path(args.out).resolve() / 'request.txt'}")
        return 0

    if args.cmd == "score":
        result = score_run(Path(args.run), Path(args.transcript) if args.transcript else None)
        (Path(args.run) / "score.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                                   encoding="utf-8")
        for c in result["checks"]:
            print(f"  [{c['verdict']:<10}] {c['probe']:<26} {'；'.join(c['evidence'][:2])}")
        u = result["usage"] or {}
        if u:
            print(f"  用量：模型调用 {u.get('calls')} 次，输入 {u.get('inputTokens', 0):,} token，"
                  f"模型耗时 {u.get('durationMs', 0) / 60000:.1f} 分钟")
        for reason in result["invalid_reason"]:
            print(f"  INVALID: {reason}")
        print(f"-- {result['case_id']}: {result['status']}")
        return 1 if result["status"] == FAIL else 0

    if args.cmd == "report":
        doc = report(Path(args.runs))
        print(json.dumps(doc, ensure_ascii=False, indent=2) if args.json else render_report(doc) or "-- no score.json found")
        return 0

    result = selftest(Path(args.skillpack_root), Path(args.good_project) if args.good_project else None)
    for r in result["rows"]:
        print(f"  [{'ok' if r['ok'] else 'WRONG':<5}] {r['probe']:<26} {r['sample']:<28} want {r['want']:<10} got {r['got']}")
        if not r["ok"]:
            print(f"          {r['evidence']}")
    for name in result["uncovered"]:
        print(f"  [MISSING] {name} 没有故意做错的样本")
    print(f"-- {len(result['rows'])} checks, selftest {'OK' if result['ok'] and not result['uncovered'] else 'FAILED'}")
    return 0 if result["ok"] and not result["uncovered"] else 1


if __name__ == "__main__":
    sys.exit(main())
