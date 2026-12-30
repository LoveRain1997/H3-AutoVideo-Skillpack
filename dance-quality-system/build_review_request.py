#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""区分作品评议与提示词独立艺术审核。作品评议使用本业务设计依据。
提示词审核只发送 prompt_art_review/v2 文字、最小复审范围及依赖指纹，主窗口保留工程核查。

    python build_review_request.py --route dance --project P --prompt-audit
    python build_review_request.py --route dance --project "..."

审核请求只输出到 stdout，由调用方动态交给独立审稿人；不默认写入项目的 Markdown
请求文件或审核报告。--prompt-audit 输出结构化独立审核请求 JSON；否则输出自足的艺术评议
文字包供会话内独立评审使用。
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
sys.path.insert(0, str(REPO / "tools"))

import review_io_contract as contract  # noqa: E402
import director_intent  # noqa: E402
import runtime_paths as rp  # noqa: E402

STAND_DOC = REPO / "core" / "quality" / contract.DIRECTOR_STAND


def director_stand_block(route: str) -> str:
    """该业务那一台导演台，原文照抄（```text 之间的内容）。"""
    text = STAND_DOC.read_text(encoding="utf-8")
    def block(title):
        if title not in text:
            raise KeyError(f"{contract.DIRECTOR_STAND} 里没有 {title}")
        body = text[text.index(title):]
        opened = body.index("```text") + len("```text")
        closed = body.index("```", opened)
        return body[opened:closed].strip("\r\n")
    return block(contract.COMMON_STAND_TITLE) + "\n\n" + block(contract.director_stand(route))


TEXT_SUFFIXES = {".md", ".json", ".jsonl", ".txt", ".csv", ".log"}


def _expand(path: Path) -> list[Path]:
    """目录型输入展开成可内嵌的文本文件。

    motion_transfer 的取证目录是 reverse-engineering/ 整个目录；不展开就会把目录当文件读，
    投喂包直接崩。只收文本类文件：证据帧（png/jpg）留在目录里，由证据 JSON 的 evidence_frame 字段引用。
    """
    if path.is_dir():
        return [p for p in sorted(path.rglob("*")) if p.is_file() and p.suffix.lower() in TEXT_SUFFIXES]
    return [path]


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
        found = sorted(project.glob(pattern.replace("{index:02d}", "*")))
        if not found:
            rows.append((label, project / pattern, False, ""))
            continue
        for path in found:
            for item in _expand(path):
                rows.append((label, item, True, ""))
    # Only existing project-side evidence, never auto-read images, credentials or private libraries.
    # Missing later-stage artifacts are not new mandatory input files.
    optional = ["task/creative_context.json", "task/reference-map.json",
                "task/common/reference-registry.json", "task/common/asset-registry.json",
                "task/common/decisions.jsonl"]
    if route == "drama":
        optional += ["task/common/canon.json"]
    if route == "galgame":
        optional += ["task/galgame/voice-map.json"]
    else:
        optional += ["task/capability-requests.json", "task/capability-decisions.json",
                     "task/capability-resolution.json", "task/model-plan.json",
                     "task/lora_decision.json", "task/capability-authorizations.json",
                     "reference-resolution.json", "task/capability-execution-receipt.json"]
    existing = {path for _, path, _, _ in rows}
    for rel in optional:
        path = project / rel
        if path.is_file() and path.resolve().is_relative_to(project.resolve()) and path not in existing:
            rows.append(("authority", path, True, ""))
    return rows, problems


def material_review_inputs(project, basis, design_sources, *, include_source_text=False):
    """Only explicitly declared project files; external text transfer is opt-in."""
    import hashlib
    import creative_context_resolver as ccr
    evidence, text_sources = [], {}
    for source in basis.get("material_read_plan", []):
        row = dict(source)
        rel = row["path"]
        if row["availability"] != "PRESENT":
            status = "UNAVAILABLE"
        elif row["content_class"] != "text":
            status = "METADATA_ONLY"
        elif rel in design_sources and hashlib.sha256(
                ccr.normalize_text(design_sources[rel].encode("utf-8"))[1]).hexdigest() == row["source_sha256"]:
            status = "IN_DESIGN_SOURCES"
        elif include_source_text:
            read = ccr.safe_read(project, rel)
            if not read.get("ok"):
                raise ValueError(f"declared audit source unavailable: {rel}")
            text, normalized, _ = ccr.normalize_text(read["data"])
            if hashlib.sha256(normalized).hexdigest() != row["source_sha256"]:
                raise ValueError(f"declared audit source changed: {rel}")
            text_sources[rel] = text
            status = "IN_DECLARED_SOURCE_TEXT"
        else:
            status = "HASH_ONLY"
        row["packet_content"] = status
        evidence.append(row)
    return evidence, text_sources


def audit_protocol(route: str) -> dict:
    """Load route-scoped review lens data; art standards come from the protocol file."""
    data = json.loads((REPO / "core/quality/art-review-data.json").read_text(encoding="utf-8"))
    protocol = data["audit_protocol"]
    return {
        "mode": protocol["mode"],
        "note": protocol["note"],
        "layers": {k: v.replace("{route}", route) for k, v in protocol["layers"].items()},
        "route_questions": contract.questions(route),
    }


def _audit_fingerprint(project: Path, basis: dict, prompts: list[Path]) -> dict:
    """Cheap stat snapshot of files that feed the audit basis and request packet."""
    paths = {p for p in prompts}
    for row in basis.get("inputs") or []:
        if isinstance(row, dict) and row.get("path"):
            paths.add(project / str(row["path"]))
    for rel in (basis.get("review_targets") or {}):
        paths.add(project / str(rel))
    paths.add(project / "task/capability-discovery.json")
    snapshot = {}
    for path in sorted(paths, key=str):
        try:
            st = path.stat()
            snapshot[str(path)] = (st.st_size, st.st_mtime_ns, st.st_ino)
        except OSError:
            snapshot[str(path)] = None
    return snapshot


def compose_audit(project: Path, route: str, *, include_source_text=False) -> tuple[dict, dict]:
    """First review or minimal incremental G2/G3 request from current evidence."""
    sys.path.insert(0, str(REPO / "tools"))
    import check_deliverables as cd
    project = project.resolve()
    basis = cd.audit_basis(project, route)
    if not basis["prompt_sha256"]:
        raise ValueError("no current prompt set")
    prefix = {"drama": "job", "galgame": "scene"}.get(route, "seg")
    all_prompts = sorted(project / name for name in basis["review_targets"])
    dance_names = None
    if route == "dance":
        import dance_jobs
        jobs = dance_jobs.jobs_for_root(project)
        if any(not j["legacy_single_job"] for j in jobs):
            dance_names = {Path(j["prompt_file"]).name for j in jobs}
    if not all_prompts or (dance_names is None and any(
            not re.fullmatch(prefix + r"\d+\.md", p.name) for p in all_prompts)):
        raise ValueError("wrong route or malformed prompt filenames")
    entries = cd.load_json(cd.CONTRACT)["routes"][route]["artifact_contract"]
    missing = [row["path"] for row in basis["inputs"]
               if row.get("state") in ("ABSENT", "EMPTY")
               and "prompts" in (entries.get(row["artifact_id"], {}).get("required_scopes") or [])]
    if missing:
        raise ValueError("required review design inputs missing: " + ", ".join(missing))
    # Reuse the declared generation-unit count (not the number of Shots).
    from h3_rules import prompt_contract
    pc = prompt_contract.load_route_contract(route)
    expected = (len(dance_names) if dance_names is not None else
                prompt_contract._expected_count(project, pc, None) if pc else None)
    if expected is None or expected <= 0 or len(all_prompts) != expected:
        raise ValueError(f"whole-work review needs all {expected} declared prompts; found {len(all_prompts)}")
    expected_names = dance_names or {f"{prefix}{n:02d}.md" for n in range(1, expected + 1)}
    if {p.name for p in all_prompts} != expected_names:
        raise ValueError("prompt filenames do not cover the declared generation sequence")
    import review_coverage as rc
    if include_source_text:
        raise ValueError("提示词艺术审核不接受原始素材附件")
    before_snapshot = _audit_fingerprint(project, basis, all_prompts)
    scope = rc.review_scope(project, basis, route)
    if scope["status"] == "COVERED":
        raise ValueError("当前签名证据已覆盖全部目标，无需重复独立审核")
    request = rc.art_request(project, basis, route, scope=scope)
    if _audit_fingerprint(project, basis, all_prompts) != before_snapshot:
        after = cd.audit_basis(project, route)
        if any(after[k] != basis[k] for k in ("basis_sha256", "prompt_sha256", "basis_components", "review_job_inputs")):
            raise ValueError("audit inputs changed during packet creation")
    return request, basis


def round_number(project: Path) -> int:
    """审核轮次由本次会话决定，不依赖持久化报告文件。"""
    return 1


def compose(project: Path, route: str) -> str:
    """一份文件自足：导演台 + 切段与节拍（舞蹈）+ 全部提示词原文 + 回执要求。

    提示词与 cuts_manifest 都内嵌在包里，不是给路径让审核者自己去开——每多开一个
    文件就多一轮，19 段散读就是 19 轮，慢的是这个。
    """
    numerals = ["一", "二", "三", "四", "五", "六"]
    rows, problems = attachments(project, route)
    # 评审对象（提示词）与设计依据（导演构思、镜头时间轴、参考权责…）分开成节：
    # 审核者要能对照「导演想做什么 → 镜头怎么设计 → 提示词写成了什么」。
    evidence = [(label, path) for label, path, exists, _ in rows if exists and label != "prompts"]
    present = [(label, path) for label, path, exists, _ in rows if exists and label == "prompts"]
    missing = [(label, path, note) for label, path, exists, note in rows if not exists]

    lines = [
        f"# 艺术与合理性审核投喂包 · {route} · 第 {round_number(project)} 轮",
        "",
        contract.protocol_section("packet_self_contained"),
        "",
        f"## {numerals[0]}、共通合理性及本业务导演台（原文，不改）",
        "",
        director_stand_block(route),
        "",
    ]
    intent = director_intent.resolve_for_project(project, route)
    lines += [
        "## 导演意图与风格契约（总导演决策；按 L0–L3 动态检查）",
        "",
        "```json",
        json.dumps(intent, ensure_ascii=False, indent=2),
        "```",
        "",
        contract.protocol_section("packet_intro"),
        "",
        "### 本业务按需加载的审核问题（不含其他路线）",
        "",
        *[f"- {item}" for item in contract.questions(route)],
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
                  contract.protocol_section("packet_evidence_note"), ""]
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
        lines += [f"### {path.stem}", "", body, ""]
    if contract.inline_json(route):
        lines.append(contract.protocol_section("packet_prompts_facts_inline"))
    else:
        lines.append(contract.protocol_section("packet_prompts_facts"))
    lines += [
        "",
        f"## {numerals[idx]}、评审结论返回方式",
        "",
        "评审结论直接返回当前会话：先给总体艺术判断，再按目标列出问题与建议；"
        "只有 BLOCKER 或达到阻断标准的 MAJOR 需要标出并说明最小修改方向。"
        "不默认生成或修改项目内 Markdown 报告文件。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="动态组装审核请求；不默认写项目文件")
    parser.add_argument("--route", required=True, choices=sorted(contract.ROUTE_INPUTS))
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--prompt-audit", action="store_true",
                        help="输出结构化独立审核请求 JSON 到 stdout，不写入 task/prompt-review-request.md")
    parser.add_argument("--g2-batch", help="对本次动态组装的请求输出第 I/N 批文本")
    args = parser.parse_args()

    project = args.project.resolve()
    if not project.is_dir():
        print(f"missing project: {project}")
        return 2
    if args.prompt_audit:
        request, basis = compose_audit(project, args.route)
        if args.g2_batch:
            import hashlib
            text = json.dumps(request, ensure_ascii=False)
            match = re.fullmatch(r"([1-9]\d*)/([1-9]\d*)", args.g2_batch)
            names = list(request["prompts"])
            if not match or not 1 <= int(match[1]) <= int(match[2]) <= len(names):
                parser.error("请用 I/N，满足 1 <= I <= N <= 提示词数")
            i, n = map(int, match.groups())
            chosen = names[(i-1)*len(names)//n:i*len(names)//n]
            import review_coverage as rc
            bodies = {**request["context_prompts"], **request["prompts"]}
            for key in ("prompts", "review_targets", "design_slices", "target_rules_sha256",
                        "target_dependencies_sha256"):
                request[key] = {name: request[key][name] for name in chosen}
            handoffs = [row for row in request["affected_handoffs"] if row["target"] in chosen]
            context = {row["context"] for row in handoffs} - set(chosen)
            request["affected_handoffs"] = handoffs
            request["context_prompts"] = {k: v for k, v in bodies.items() if k in context}
            request["shared_design"] = rc._shared_design(
                project, args.route, basis["review_targets"], chosen + list(request["context_prompts"]), basis,
                required=chosen, bodies={k: v for k, v in bodies.items() if k not in context})
            request.update(role="prompt_art_batch/v2", batch=args.g2_batch,
                           parent_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                           instruction=rc.batch_instruction(args.route))
        print(json.dumps(request, ensure_ascii=False))
        return 0
    text = compose(project, args.route)
    print(text)
    rows, problems = attachments(project, args.route)
    for problem in problems:
        print(f"定位失败：{problem}", file=sys.stderr)
    missing_count = sum(1 for line in text.splitlines() if line.startswith("- [缺]"))
    print(f"（提示词 {len(rows)} 项，缺 {missing_count} 项；请求仅在 stdout 输出）", file=sys.stderr)
    return 0 if not missing_count and not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
