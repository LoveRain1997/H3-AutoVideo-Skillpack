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
from dataclasses import asdict, dataclass, field
from pathlib import Path

SCHEMA_VERSION = 2
DECISIONS = ("enable", "disable", "pending")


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
