# -*- coding: utf-8 -*-
"""步骤台账：把“有没有跳过关键步骤”变成可核对的行，而不是自我评价。

现状：`task/prompt-audit.md` 的交付门禁只验三章标题、审计对象/依据、提示词集
digest 与 PASS 结论——它验的是**回执的格式**。AI 可以一行 Skill 都不看就写一句
PASS，门禁无法区分“逐项查过”和“看了一眼”。同理，`reading-receipt.json` 只能
证明文件被机器读过，证明不了读者把哪些步骤当成了不必做。

台账不改这个事实，只要求写作方把“哪些步骤做了/跳了”写成行，并交付两样可核对的
东西：DONE 行的依据、SKIPPED 行的理由码。然后机器拿 `task/reading-receipt.json`
的全文覆盖去打脸“写了 DONE 其实没读完”的情况。

约定（`templates/prompt-audit.template.md` 同款）：

    ## 步骤台账

    | 步骤 | 状态 | 依据 | 跳过理由码 |
    |---|---|---|---|
    | skills/h3-multimodal-prompt/SKILL.md | DONE | 回执字段 files[].covered_lines=1-N | |
    | 音乐拍点分析 | SKIPPED | 无音轨，见 cuts_manifest.absent | ROUTE_NOT_APPLICABLE |

状态只认 DONE / SKIPPED / N_A；理由码只认 ALLOWED_REASONS。没有台账只报一条
note（旧回执仍可交付），一旦写了台账就按上面的规则硬判——写下来就得对得上。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

SECTION = "## 步骤台账"
STATES = {"DONE", "SKIPPED", "N_A"}
ALLOWED_REASONS = {
    "ROUTE_NOT_APPLICABLE",        # 这条路线的合同里本就没有这一步
    "USER_CONFIRMED_OUT_OF_SCOPE",  # 用户明确缩小了范围
    "BLOCKED_UPSTREAM",            # 上游缺失（素材/参考视频/工具），有记录
    "SUPERSEDED_BY_LATER_STEP",    # 被后续步骤覆盖，写明是哪一步
    "NOT_YET_RUN",                 # 没做：允许写，但不许配 PASS
}
# 写了 NOT_YET_RUN 却仍 PASS，是这个台账要拦的主要情形
UNRUN_REASONS = {"NOT_YET_RUN"}


def _norm(value: str) -> str:
    return value.strip().strip("*`").strip().replace("\\", "/")


def parse_ledger(text: str) -> list[dict] | None:
    """返回台账行；没有这一节返回 None。只认管道表格，不猜自然语言。"""
    if SECTION not in text:
        return None
    body = text.split(SECTION, 1)[1]
    # 截到下一个同级标题，避免把后面的表也算进来
    m = re.search(r"(?m)^##\s+\S", body)
    if m:
        body = body[:m.start()]
    rows: list[dict] = []
    for line in body.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        head = cells[0].lower()
        if set(cells[0]) <= set("-: ") or head in ("步骤", "step"):
            continue
        rows.append({
            "step": _norm(cells[0]),
            "state": _norm(cells[1]).upper(),
            "evidence": _norm(cells[2]) if len(cells) > 2 else "",
            "reason": _norm(cells[3]).upper() if len(cells) > 3 else "",
        })
    return rows


def load_receipt(root: Path) -> dict[str, dict]:
    path = root / "task" / "reading-receipt.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for item in doc.get("files") or []:
        rel = str(item.get("path") or "").replace("\\", "/")
        if rel:
            out[rel] = item
    return out


def required_paths(route: str) -> list[str]:
    try:
        from reading_receipt import required_files
    except ImportError:  # 被当包导入时
        from .reading_receipt import required_files  # type: ignore
    return [str(f.get("path") or "").replace("\\", "/")
            for f in required_files(route) if f.get("path")]


def _row_covers(row_step: str, rel: str) -> bool:
    """台账步骤名与必读路径对得上：按路径后缀匹配，只写 SKILL.md 不算（会撞多个文件）。"""
    s = [p for p in row_step.replace("`", "").strip().split("/") if p]
    r = [p for p in rel.split("/") if p]
    if not s or not r:
        return False
    if s[-len(r):] == r:          # 写成完整相对路径
        return True
    return len(s) >= 2 and r[-len(s):] == s   # 写成尾部两段以上，如 skills/x/SKILL.md


def audit(root: Path, route: str, text: str) -> list[dict]:
    """返回 [{level, code, message}]；level=error 会被门禁当 BLOCKED。"""
    manifest = root / "project.manifest.json"
    strict = False
    if manifest.is_file():
        try:
            strict = json.loads(manifest.read_text(encoding="utf-8")).get("require_prompt_ledger") is True
        except (OSError, ValueError, AttributeError):
            return [{"level": "error", "code": "E_AUDIT_MANIFEST_INVALID",
                     "message": "无法读取 project.manifest.json 中的审核要求"}]
    receipt_path = root / "task/reading-receipt.json"
    staged = False
    if receipt_path.exists():
        try:
            staged = json.loads(receipt_path.read_text(encoding="utf8")).get("schema_version") == "reading-receipt/v2"
        except (OSError, ValueError, AttributeError):
            return [{"level": "error", "code": "E_AUDIT_RECEIPT_INVALID", "message": "阅读回执不可读"}]
    rows = parse_ledger(text)
    if not rows and (strict or staged):
        return [{"level": "error", "code": "E_AUDIT_LEDGER_MISSING",
                 "message": "请按 templates/prompt-audit.template.md 记录必读文件及应用依据"}]
    if rows is None:
        return [{"level": "note", "code": "N_AUDIT_LEDGER_MISSING",
                 "message": "prompt-audit.md 没有「## 步骤台账」：无法核对哪些步骤被跳过；"
                            "按 templates/prompt-audit.template.md 补一节"}]
    issues: list[dict] = []
    receipt = load_receipt(root)

    for row in rows:
        step, state = row["step"], row["state"]
        if not step:
            continue
        if "<" in state or "<" in row["evidence"]:
            issues.append({"level": "error", "code": "E_AUDIT_LEDGER_PLACEHOLDER",
                           "message": f"步骤台账还有模板占位符未替换：{step}"})
            continue
        if state not in STATES:
            issues.append({"level": "error", "code": "E_AUDIT_LEDGER_STATE_UNKNOWN",
                           "message": f"步骤台账状态 {state!r} 不合法（只认 DONE/SKIPPED/N_A）：{step}"})
            continue
        if state == "DONE" and not row["evidence"]:
            issues.append({"level": "error", "code": "E_AUDIT_LEDGER_EVIDENCE_MISSING",
                           "message": f"步骤 {step} 标了 DONE 却没写依据（文件:行 / 回执字段 / 产物路径）"})
        if state == "SKIPPED":
            if row["reason"] not in ALLOWED_REASONS:
                issues.append({"level": "error", "code": "E_AUDIT_LEDGER_SKIP_NO_REASON",
                               "message": f"步骤 {step} 标了 SKIPPED 但理由码非法或缺失"
                                          f"（{row['reason'] or '空'}）；允许：{', '.join(sorted(ALLOWED_REASONS))}"})
            elif row["reason"] in UNRUN_REASONS:
                issues.append({"level": "error", "code": "E_AUDIT_LEDGER_SKIPPED_REQUIRED",
                               "message": f"步骤 {step} 是 NOT_YET_RUN（没做），不得配 PASS 交付"})

    if staged:
        from reading_receipt import verify_receipt
        for error in verify_receipt(root, route, stage="prompts"):
            issues.append({"level": "error", "code": error["code"], "message": error["reason"]})
        pattern = "job*.md" if route == "drama" else "seg*.md"
        prompts = {p.relative_to(root).as_posix() for p in (root / "prompts").glob(pattern)
                   if p.is_file() and p.stat().st_size}
        evidence = {row["evidence"].split("#", 1)[0].split(":", 1)[0].strip()
                    for row in rows if row["state"] == "DONE"}
        if not prompts.intersection(evidence):
            issues.append({"level": "error", "code": "E_AUDIT_APPLICATION_MISSING",
                           "message": "在步骤台账的 DONE 行用 prompts/文件.md#位置 引用本轮实际提示词"})
        return issues

    # 必读文件：台账写了 DONE 就必须能在阅读回执里找到全文覆盖
    for rel in required_paths(route):
        hit = next((r for r in rows if _row_covers(r["step"], rel)), None)
        if strict and (hit is None or hit["state"] != "DONE"):
            issues.append({"level": "error", "code": "E_AUDIT_REQUIRED_READING",
                           "message": f"路线必读项缺少 DONE 与应用依据：{rel}"})
            continue
        if hit is None:
            issues.append({"level": "note", "code": "N_AUDIT_LEDGER_INCOMPLETE",
                           "message": f"必读文件没有出现在步骤台账里：{rel}"})
            continue
        if hit["state"] != "DONE":
            continue
        entry = receipt.get(rel)
        if not entry:
            issues.append({"level": "error", "code": "E_AUDIT_LEDGER_DONE_UNVERIFIED",
                           "message": f"步骤台账写 {rel} 已 DONE，但 task/reading-receipt.json 里没有这条登记"
                                      f"（先跑 h3av.py reading open）"})
            continue
        total = int(entry.get("total_lines") or 0)
        covered = str(entry.get("covered_lines") or "")
        full = bool(entry.get("full")) and (covered == f"1-{total}" or total == 0)
        if not full:
            issues.append({"level": "error", "code": "E_AUDIT_LEDGER_DONE_UNVERIFIED",
                           "message": f"步骤台账写 {rel} 已 DONE，但阅读回执只有 {covered}/{total} 行，"
                                      f"不是全文；要么补读，要么如实改状态"})
    return issues


if __name__ == "__main__":  # 手动核对：python tools/prompt_audit_ledger.py <project> <route>
    import sys
    proj, r = Path(sys.argv[1]), sys.argv[2]
    txt = (proj / "task" / "prompt-audit.md").read_text(encoding="utf-8")
    found = audit(proj, r, txt)
    print("\n".join(f"[{i['level']}] {i['code']}: {i['message']}" for i in found) or "OK")
