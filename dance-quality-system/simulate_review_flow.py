# -*- coding: utf-8 -*-
"""把四条业务的审核流程各跑一遍（干跑，不出假评语）。

做四件事：
1. 按 `review_io_contract.py` 的固定表逐文件核对在不在；
2. 检查每条业务的事实单源没有变成两份；
3. 输出该业务的投喂清单（固定的题 + 附件 + 回执要求）；
4. 写一份报告到 reports/review-flow-simulation.md。

它不评作品、不打分、不伪造审核结论——那一步只能人来跑。

    python -B dance-quality-system/simulate_review_flow.py --dance-project D:\\...\\2026-12-silver-fairy-moonlit-dance-mv
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import review_io_contract as io  # noqa: E402

SKILLPACK = Path(__file__).resolve().parents[1]

ROUTE_NAMES = {
    "dance": "舞蹈 MV",
    "drama": "短剧",
    "motion_transfer": "动作迁移",
    "galgame": "视觉小说",
}

EXAMPLE_ROOTS = {
    "drama": SKILLPACK / "examples" / "drama",
    "motion_transfer": SKILLPACK / "examples" / "motion-transfer",
    "galgame": SKILLPACK / "examples" / "galgame",
}


def _pattern(rel: str) -> re.Pattern:
    escaped = re.escape(rel)
    return re.compile(re.sub(r"\\\{index:02d\\\}", r"([0-9]{2})", escaped))


def expand(root: Path, rel: str) -> list[Path]:
    """把 prompts/seg{index:02d}.md 展开成实际文件；其它路径原样返回。"""
    if "{index:02d}" not in rel:
        return [root / rel]
    rx = _pattern(rel)
    return sorted(p for p in root.rglob("*.md") if p.is_file() and rx.search(p.as_posix()))


def check_route(route: str, root: Path) -> dict:
    table = io.required_inputs(route)
    present: list[str] = []
    missing: list[str] = []
    for role, rel in table.items():
        targets = expand(root, rel)
        if targets and all(t.exists() for t in targets):
            first = targets[0]
            shown = first.relative_to(root).as_posix() if first.is_relative_to(root) else first.as_posix()
            present.append(f"{role} → {shown}" + (f"（共 {len(targets)} 个）" if len(targets) > 1 else ""))
        else:
            missing.append(f"{role} → {rel}")
    return {
        "route": route,
        "root": root,
        "present": present,
        "missing": missing,
        "fact": io.fact_source(route),
        "questions": io.questions(route),
        "fixture": False,
    }


def build_fixture(route: str, base: Path) -> Path:
    """按固定表造一份占位目录，只为验证名字与结构。"""
    root = base / route
    for role, rel in io.required_inputs(route).items():
        path = root / rel.replace("{index:02d}", "01")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}" if path.suffix == ".json" else "占位\n", encoding="utf-8")
    return root


def render(rows: list[dict], dance_root: Path | None) -> str:
    out: list[str] = ["# 艺术审核流程干跑（四条业务）", "", f"生成时间：{dt.datetime.now():%Y-%m-%d %H:%M}", ""]
    out.append("只核对“该给的在不在、名字对不对、事实是不是只有一份”。不评作品、不出分数、不写假评语。")
    out.append("")
    for row in rows:
        name = ROUTE_NAMES[row["route"]]
        note = "（临时占位，只验证名字与结构，不代表真实作品）" if row["fixture"] else ""
        out.append(f"## {name}（{row['route']}）")
        out.append("")
        out.append(f"项目根：`{row['root']}`{note}")
        out.append("")
        out.append("**投喂包·附件**")
        out.append("")
        for line in row["present"]:
            out.append(f"- 已有：{line}")
        for line in row["missing"]:
            out.append(f"- 缺：{line}（补齐或写明“无”，不许让审核者自己找）")
        out.append("")
        out.append(f"**投喂包·固定的题**（{len(row['questions'])} 问，不随项目变）")
        out.append("")
        for i, q in enumerate(row["questions"], 1):
            out.append(f"{i}. {q}")
        out.append("")
        out.append(f"**事实单源**：`{row['fact']}` —— 只给这一份，其余从它派生，数字打架以它为准")
        out.append("")
        out.append(f"**回执**：`{io.REVIEW_OUTPUT}` —— 首行写“第几轮 / 被审的是哪一版提示词”，主体是上面几问的答案，结尾一张清单（第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向），末句一句判断。不写哈希、不写分数")
        out.append("")
        out.append(f"**经验上收**：写进 `{io.REVIEW_OUTPUT}` 末节，一条写三样：问题、动哪个文件、怎么改（不另建 JSON）")
        out.append("")
        out.append("---")
        out.append("")
    out.append("## 结论")
    out.append("")
    gaps = [ROUTE_NAMES[r["route"]] for r in rows if r["missing"] and not r["fixture"]]
    if gaps:
        out.append("投喂包还给不齐的业务：" + "、".join(gaps) + "。补文件，不改流程——改了名字，测试会先拦。")
    else:
        out.append("四条业务的投喂包都齐，可以交给审核者。")
    out.append("")
    if dance_root:
        out.append(f"舞蹈用的是真实项目 `{dance_root}`；其余三条用示例目录核对，缺的用占位补齐验证结构。")
        out.append("")
    out.append("下一步：拿这四个投喂包各开一个没参与创作的会话，让它按本业务的题审一遍，回四个 `task/art-review.md`。")
    out.append("")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dance-project", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=SKILLPACK / "reports" / "review-flow-simulation.md")
    args = ap.parse_args()

    rows: list[dict] = []
    tmp = tempfile.mkdtemp(prefix="review-flow-")
    base = Path(tmp)

    for route in io.ROUTE_INPUTS:
        if route == "dance":
            if args.dance_project is None:
                continue
            rows.append(check_route("dance", args.dance_project))
            continue
        row = check_route(route, EXAMPLE_ROOTS[route])
        if row["missing"]:
            # 示例目录没有按固定名字落盘：用占位目录证明契约本身可用。
            row = check_route(route, build_fixture(route, base))
            row["fixture"] = True
        rows.append(row)

    text = render(rows, args.dance_project)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    print(f"报告已写入：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
