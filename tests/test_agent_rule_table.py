# -*- coding: utf-8 -*-
"""规则-执行对照表自检：表里声称的机检码必须真的存在。

`AGENT_START_HERE.md` §五·补 是「规则 → 谁强制」的索引。它的失效方式很隐蔽：
某条检查被删掉或改名后，表里那行还写着「机检 E_XXX」，下一个 agent 读到会以为
有门禁兜着——比没有门禁更糟。真实历史：0.27.2 删掉了 h3-camera-director 里
已经不存在的 `W_CAMERA_*` 告警声称；同类漂移在 0.19.1 也出现过一次（清单与
git tracked 对不上）。所以表本身也要被机检。

规则：表里每个 `E_/N_/W_` 码都要能在 `tools/`、`runner/`、`scripts/` 里找到；
找不到就是漂移，红。只写「制度」而没有码的行允许存在（那是显式承认的缺口），
但必须有强制层字样，不许留空。
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DOC = REPO / "AGENT_START_HERE.md"
TABLE_HEAD = "## 五·补"
CODE_DIRS = ("tools", "runner", "scripts")
CODE = re.compile(r"\b[ENW]_[A-Z0-9_]*[A-Z0-9]\b")
ENFORCER = re.compile(r"机检|制度|测试|回归")


def table_rows(text: str) -> list[list[str]]:
    """取 §五·补 那张表的数据行（跳过表头与分隔行）。"""
    if TABLE_HEAD not in text:
        return []
    body = text.split(TABLE_HEAD, 1)[1]
    m = re.search(r"(?m)^##\s+\S", body)
    if m:
        body = body[:m.start()]
    rows = []
    for line in body.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if set(cells[0]) <= set("-: ") or cells[0] == "规则（权威出处）":
            continue
        rows.append(cells)
    return rows


def claimed_codes(rows: list[list[str]]) -> dict[str, str]:
    """code -> 它所在的那行规则（用于报错时点名）。"""
    out: dict[str, str] = {}
    for cells in rows:
        for code in CODE.findall(" ".join(cells)):
            out.setdefault(code, cells[0][:80])
    return out


def enforcer_texts() -> str:
    blob = []
    for d in CODE_DIRS:
        for p in (REPO / d).rglob("*.py"):
            try:
                blob.append(p.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                pass
    return "\n".join(blob)


def missing_codes(rows: list[list[str]]) -> list[tuple[str, str]]:
    blob = enforcer_texts()
    return [(code, rule) for code, rule in claimed_codes(rows).items() if code not in blob]


def test_every_claimed_code_has_an_enforcer():
    rows = table_rows(DOC.read_text(encoding="utf-8"))
    assert rows, "AGENT_START_HERE.md 的 §五·补 规则-执行对照表不见了"
    missing = missing_codes(rows)
    assert not missing, (
        "这些规则声称有机检，但代码里找不到对应检查（删了检查就删这行，或改成『制度』）："
        + "; ".join(f"{code}（{rule}…）" for code, rule in missing))


def test_every_row_names_an_enforcer():
    rows = table_rows(DOC.read_text(encoding="utf-8"))
    bad = [cells[0][:60] for cells in rows if not ENFORCER.search(cells[1])]
    assert not bad, "这些规则行没写强制层（机检 / 制度 / 测试）：" + "; ".join(bad)


def test_step_ledger_rule_is_indexed():
    """指令层删掉台账规则就红：门禁在，但 agent 读不到要求，等于没有。"""
    text = DOC.read_text(encoding="utf-8")
    rows = table_rows(text)
    joined = " ".join(" ".join(c) for c in rows)
    assert "步骤台账" in joined, "§五·补 里没有步骤台账这一行"
    assert "E_AUDIT_LEDGER_DONE_UNVERIFIED" in joined, "台账行没点名它的机检码"
    assert "prompt_audit_ledger.py" in joined, "台账行没点名执行者在哪"
    assert "reading-receipt" in joined or "阅读回执" in joined, "台账行没写它与阅读回执对账"


def test_a_fake_code_is_caught():
    """真实形态：0.27.2 删掉的 W_CAMERA_* 曾被文档当成现行告警。"""
    fake = [["镜头核心问题必须报警", "机检 `W_CAMERA_NO_CORE_QUESTION`"]]
    assert missing_codes(fake) == [("W_CAMERA_NO_CORE_QUESTION", "镜头核心问题必须报警")]


def test_row_without_enforcer_is_caught():
    rows = [["某条只写在散文里的规则", "见上文"]]
    assert not ENFORCER.search(rows[0][1])
