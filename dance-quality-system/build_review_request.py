#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把导演台、切段与节拍、导演构思与设计依据、提示词、回执拼成一份可以直接发给审核 AI 的投喂包。

发的东西按业务定：本业务的导演台（core/quality/director-stand.md 原文）+ 切段与节拍（舞蹈）
+ 导演构思与设计依据（review_io_contract.ROUTE_INPUTS 里除提示词以外的文件：art-direction、
composition、storyboard、参考权责等，原文内嵌）+ 提示词全文。
审核者要能对照「导演想做什么 → 镜头怎么设计 → 提示词写成了什么」；只给提示词，
审核就只能判文字表面。回执名只从 REVIEW_OUTPUT 取。

    python build_review_request.py --route dance --project "D:\\...\\2026-12-silver-fairy-moonlit-dance-mv"
    python build_review_request.py --route dance --project "..." --write

--write 落盘到项目的 task/review-request.md（固定名字），stdout 也打印同一份原文。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))

import review_io_contract as contract  # noqa: E402

STAND_DOC = REPO / "core" / "quality" / contract.DIRECTOR_STAND
REQUEST_OUTPUT = contract.REVIEW_REQUEST


def director_stand_block(route: str) -> str:
    """该业务那一台导演台，原文照抄（```text 之间的内容）。"""
    title = contract.director_stand(route)
    text = STAND_DOC.read_text(encoding="utf-8")
    if title not in text:
        raise KeyError(f"{contract.DIRECTOR_STAND} 里没有 {title}")
    body = text[text.index(title):]
    opened = body.index("```text") + len("```text")
    closed = body.index("```", opened)
    return body[opened:closed].strip("\r\n")


TEXT_SUFFIXES = {".md", ".json", ".jsonl", ".txt", ".csv", ".log"}


def _expand(path: Path) -> list[Path]:
    """目录型输入展开成可内嵌的文本文件。

    motion_transfer 的取证目录是 reverse-engineering/ 整个目录；不展开就会把目录当文件读，
    投喂包直接崩。只收文本类文件：证据帧（png/jpg）留在目录里，由 .md 里引用。
    """
    if path.is_dir():
        return [p for p in sorted(path.rglob("*")) if p.is_file() and p.suffix.lower() in TEXT_SUFFIXES]
    return [path]


def prompt_paths(project: Path, route: str) -> list[Path] | None:
    """Use the same ordered Job source and prompt path resolver as config generation."""
    cfg_path = project / "task/build-config.json"
    if route in ("dance", "drama", "motion_transfer") and cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            if cfg.get("mode") != route:
                raise ValueError("build-config mode differs from review route")
            sys.path.insert(0, str(REPO / "tools"))
            import gen_build_config as gen
            segments, _, _ = gen.collect_segments(project, cfg)
            rows, _ = gen.check_prompts(project, cfg, segments)
            return [contract.project_rel_path(project, row["path"], "review prompt") for row in rows]
        except Exception as exc:
            raise contract.ReviewInputError(f"无法按实际 Job 定位提示词: {exc}") from exc
    sources = {"drama": ("task/drama/drama-plan.json", "job"),
               "dance": ("task/cuts_manifest.json", "seg"),
               "motion_transfer": ("master/transfer-plan.json", "seg")}
    if route in sources:
        # Before build-config exists, use the route's authoritative design source,
        # not the number of files that happen to be present in prompts/.
        rel, prefix = sources[route]
        try:
            source = contract.project_rel_path(project, rel, "review plan")
            plan = json.loads(source.read_text(encoding="utf-8-sig"))
            if route == "drama":
                jobs = [job for scene in plan["scenes"] for job in scene["jobs"]]
            else:
                jobs = plan["segments"] if isinstance(plan, dict) else plan
            if not isinstance(jobs, list) or not jobs or any(not isinstance(j, dict) for j in jobs):
                raise ValueError("director plan has no valid Jobs")
            paths = []
            for i, job in enumerate(jobs, 1):
                # Use the standard pre-build naming convention. Nonstandard paths
                # are resolved by the real build-config prompt_file mapping.
                path = f"prompts/{prefix}{i:02d}.md"
                paths.append(contract.project_rel_path(project, path, "review prompt"))
            return paths
        except (OSError, ValueError, TypeError, KeyError, contract.ReviewInputError) as exc:
            raise contract.ReviewInputError(f"无法按导演计划定位提示词: {exc}") from exc
    return None


def attachments(project: Path, route: str) -> tuple[list[tuple[str, Path, bool, str]], list[str]]:
    """按业务的输入表逐项定位；返回 ([(标签, 路径, 是否存在, 缺因)], [定位失败原因])。

    galgame 的原文账本不硬编码路径：只按 story-master.json 的 source.canon_ledger 定位。
    定位失败就是失败——不回退默认路径，也不静默跳过，原因随行显示给读包的人。
    """
    rows: list[tuple[str, Path, bool, str]] = []
    problems: list[str] = []
    for label, pattern in contract.required_inputs(route).items():
        if pattern == contract.CANON_FROM_STORY_MASTER:
            try:
                rows.append((label, contract.canon_ledger_path(project), True, ""))
            except contract.ReviewInputError as exc:
                problems.append(str(exc))
                rows.append((label, project / contract.STORY_MASTER, False, str(exc)))
            continue
        explicit = prompt_paths(project, route) if label == "prompts" else None
        found = explicit if explicit is not None else sorted(project.glob(pattern.replace("{index:02d}", "*")))
        if not found:
            rows.append((label, project / pattern, False, ""))
            continue
        for path in found:
            if not path.exists():
                rows.append((label, path, False, "missing"))
                continue
            expanded = _expand(path)
            if not expanded:
                rows.append((label, path, False, "no text inputs"))
            for item in expanded:
                try:
                    item.resolve(strict=True).relative_to(project.resolve())
                except (OSError, ValueError) as exc:
                    raise contract.ReviewInputError("评审输入越出工程目录") from exc
                rows.append((label, item, item.is_file(), ""))
    return rows, problems


def round_number(project: Path) -> int:
    report = project / contract.REVIEW_OUTPUT
    if not report.exists():
        return 1
    first = report.read_text(encoding="utf-8").splitlines()[:1]
    hit = re.search(r"第\s*(\d+)\s*轮", first[0]) if first else None
    return int(hit.group(1)) + 1 if hit else 2


def compose(project: Path, route: str, *, round_no: int | None = None) -> str:
    """一份文件自足：导演台 + 切段与节拍（舞蹈）+ 全部提示词原文 + 回执要求。

    提示词与 cuts_manifest 都内嵌在包里，不是给路径让审核者自己去开——每多开一个
    文件就多一轮，19 段散读就是 19 轮，慢的是这个。
    """
    numerals = ["一", "二", "三", "四", "五", "六"]
    out = contract.REVIEW_OUTPUT
    rows, problems = attachments(project, route)
    # 评审对象（提示词）与设计依据（导演构思、镜头时间轴、参考权责…）分开成节：
    # 审核者要能对照「导演想做什么 → 镜头怎么设计 → 提示词写成了什么」。
    evidence = [(label, path) for label, path, exists, _ in rows if exists and label != "prompts"
                and path.relative_to(project).as_posix() not in contract.inline_json(route)]
    present = [(label, path) for label, path, exists, _ in rows if exists and label == "prompts"]
    missing = [(label, path, note) for label, path, exists, note in rows if not exists]

    lines = [
        f"# 艺术审核投喂包 · {route} · 第 {round_no if round_no is not None else round_number(project)} 轮",
        "",
        "这份文件自足：导演台、导演构思与设计依据、全部提示词、回执要求都在这里。读完这一份就能作答，不需要再打开任何别的文件，也不许引用别的文件。",
        "",
        f"## {numerals[0]}、本业务的导演台（原文，不改）",
        "",
        director_stand_block(route),
        "",
    ]
    idx = 1
    for rel in contract.inline_json(route):
        path = project / rel
        if not path.exists():
            lines += [f"## {numerals[idx]}、切段与节拍（{rel}）", "", f"- [缺] {rel}：{path}", ""]
        else:
            body = path.read_text(encoding="utf-8").replace("\r\n", "\n").strip("\n")
            lines += [
                f"## {numerals[idx]}、切段与节拍（{rel} 原文，判“与音乐同拍”只看这里，不许自己重算时间）",
                "",
                "```json",
                body,
                "```",
                "",
            ]
        idx += 1

    if evidence:
        lines += [f"## {numerals[idx]}、导演构思与设计依据（原文，不改）", "",
                  "这些是导演原本的设计，不是评审对象。用它们核对：设计想达到的，提示词做到了没有；提示词里有的，设计里有没有依据。", ""]
        idx += 1
        for label, path in evidence:
            body = path.read_text(encoding="utf-8").replace("\r\n", "\n").strip("\n")
            lines += [f"### {label}（{path.relative_to(project).as_posix()}）", "", "```json" if path.suffix == ".json" else "```text", body, "```", ""]

    lines += [f"## {numerals[idx]}、要审的提示词（{len(present)} 段，全文内嵌）——这是评审对象", ""]
    idx += 1
    for label, path, note in missing:
        lines.append(f"- [缺] {label}：{path}" + (f"（{note}）" if note else ""))
    if missing:
        lines.append("")
    for label, path in present:
        body = path.read_text(encoding="utf-8").replace("\r\n", "\n").strip("\n")
        lines += [f"### {path.relative_to(project).as_posix()}", "", body, ""]
    if contract.inline_json(route):
        lines.append("事实（引用、时间、结构）由门禁脚本验；拍点与段界以上面的 cuts_manifest 为准，审核不复核、不重测、不重数。")
    else:
        lines.append("事实（引用、时间、拍点数值、结构）由门禁脚本验，审核不复核、不重测、不重数。")
    lines += [
        "",
        f"## {numerals[idx]}、回执（固定名字，只写这一个文件）",
        "",
        f"{out}",
        "",
        "首行写“第几轮 / 被审的是哪一版提示词”；主体按导演台那几问各写一段大白话，点到具体段号；",
        "结尾一张清单「第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向」，一次列完；末句一句判断。",
        "不评分、不编号、不写字段、不改提示词、不查字段与哈希。",
        "",
    ]
    return "\n".join(lines)


def validate_packet(project: Path, request: str) -> list[str]:
    """Check exact current source coverage and original text, not reviewer judgement."""
    project = project.resolve()
    header = re.fullmatch(r"# 艺术审核投喂包 · ([a-z_]+) · 第 ([1-9]\d*) 轮",
                          request.splitlines()[0] if request.splitlines() else "")
    if not header or header[1] not in contract.ROUTE_INPUTS:
        raise ValueError("评审投喂包必须由 build_review_request.py 生成，不能手写摘要")
    route, round_no = header[1], int(header[2])
    cfg_path = project / "task/build-config.json"
    if cfg_path.is_file():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        if not isinstance(cfg, dict) or cfg.get("mode") != route:
            raise ValueError("评审业务路线与当前 build-config 不一致")
    rows, problems = attachments(project, route)
    missing = [str(path) for _, path, exists, _ in rows if not exists]
    missing += [rel for rel in contract.inline_json(route) if not (project / rel).is_file()]
    paths = [path.relative_to(project).as_posix() for label, path, exists, _ in rows
             if exists and label == "prompts"]
    if problems or missing or not paths or len(paths) != len(set(paths)):
        raise ValueError("评审投喂缺失或重复: " + "; ".join(problems + missing))
    for _, path, exists, _ in rows:
        if exists:
            try:
                path.resolve(strict=True).relative_to(project)
            except (OSError, ValueError) as exc:
                raise ValueError("评审输入越出工程目录") from exc
    canonical = compose(project, route, round_no=round_no)
    if request.replace("\r\n", "\n").rstrip("\n") != canonical.rstrip("\n"):
        raise ValueError("评审投喂与当前导演台/设计依据/全部提示词原文不一致；请重新生成投喂包")
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description="导演台 + 提示词 + 固定回执，拼成一份投喂包")
    parser.add_argument("--route", required=True, choices=sorted(contract.ROUTE_INPUTS))
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--write", action="store_true", help=f"另存为项目的 {REQUEST_OUTPUT}")
    args = parser.parse_args()

    project = args.project.resolve()
    if not project.is_dir():
        print(f"missing project: {project}")
        return 2
    try:
        text = compose(project, args.route)
        paths = validate_packet(project, text)
    except (OSError, ValueError, contract.ReviewInputError) as exc:
        print(f"评审投喂未生成：{exc}", file=sys.stderr)
        return 1
    if args.write:
        target = project / REQUEST_OUTPUT
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    print(text)
    print(f"（提示词 {len(paths)} 项，完整原文）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
