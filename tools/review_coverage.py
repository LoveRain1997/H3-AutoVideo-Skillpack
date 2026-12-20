"""Review coverage only: no semantic proxy and no proof of cognition."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

INDEPENDENT_VIDEO_ROUTES = frozenset({"dance", "drama"})


def targets(root, route):
    root = Path(root).resolve()
    if route not in ("dance", "drama", "motion_transfer", "galgame"):
        raise ValueError("unknown review route: " + str(route))
    patterns = ("scene*.md",) if route == "galgame" else ("seg*.md", "job*.md")
    paths = [p for pattern in patterns for p in (root / "prompts").glob(pattern) if p.is_file()]
    if route == "galgame":
        paths += [p for p in (root / "task/galgame/story-master.json", root / "galgame.json") if p.is_file()]
    result = {}
    for path in sorted(set(paths)):
        if not path.resolve().is_relative_to(root):
            raise ValueError("review target escapes project: " + str(path))
        result[path.relative_to(root).as_posix()] = hashlib.sha256(
            path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return result


def issue(code, reason):
    return {"code": "E_PROMPT_AUDIT_" + code, "reason": reason}


def sections(text, headings):
    found = sorted((m.start(), m.end(), label) for label, pattern in headings.items()
                   for m in re.finditer(pattern, text))
    if [label for _, _, label in found] != list(headings):
        return {}
    return {label: text[end:found[i+1][0] if i+1 < len(found) else len(text)].strip()
            for i, (_, end, label) in enumerate(found)}


def prose_present(text):
    return any(line.strip() and not line.lstrip().startswith(("#", "审核批次：", "审核批次:", "\x60\x60\x60"))
               for line in text.splitlines())


def coverage_errors(text, expected, basis_sha256=None):
    """Verify explicit batch scope, currentness and presence of review prose."""
    errors = []
    covered = set()
    marks = list(re.finditer(r"(?m)^审核批次\s*[:：]\s*(.+)$", text))
    if not marks:
        errors.append(issue("COVERAGE_MISSING", "No reviewed batch declared; perform actual review."))
    for i, mark in enumerate(marks):
        try:
            row = json.loads(mark.group(1))
            files = row["files"]
            if not isinstance(files, dict) or not files or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
                raise ValueError("files must map reviewed paths to SHA256")
            if basis_sha256 is not None and row.get("basis_sha256") != basis_sha256:
                errors.append(issue("BATCH_BASIS_STALE", f"batch {i+1}: review basis changed; re-review affected design"))
            if row.get("status") != "PASS":
                errors.append(issue("COVERAGE_NOT_PASS", f"batch {i+1}: {row.get('status')!r}"))
            body = text[mark.end():marks[i+1].start() if i+1 < len(marks) else len(text)]
            if not prose_present(body):
                errors.append(issue("BATCH_EMPTY", f"batch {i+1}: missing review evidence"))
            for name, digest in files.items():
                if name in covered:
                    errors.append(issue("COVERAGE_DUPLICATE", "duplicate reviewed path: " + name))
                covered.add(name)
                if name not in expected:
                    errors.append(issue("COVERAGE_UNKNOWN", "not a current review target: " + name))
                elif expected[name] != digest:
                    errors.append(issue("COVERAGE_STALE", "re-review changed target: " + name))
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            errors.append(issue("COVERAGE_INVALID", f"batch {i+1}: {exc}"))
    missing = sorted(set(expected) - covered)
    if missing:
        errors.append(issue("COVERAGE_PARTIAL", "unreviewed current targets: " + ", ".join(missing)))
    if not expected:
        errors.append(issue("COVERAGE_NO_TARGETS", "no current review targets"))
    return errors


def drama_review(root):
    """Expose the same planned shot scope to the writer, reviewer and gate."""
    root = Path(root).resolve()
    path = root / "task/drama/drama-plan.json"
    if not path.resolve().is_relative_to(root):
        raise ValueError("drama plan escapes project")
    plan = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    try:
        jobs = [job for scene in plan.get("scenes", []) for job in scene.get("jobs", [])]
    except AttributeError as exc:
        raise ValueError("drama-plan.json 缺少场景对象") from exc
    if not all(isinstance(job, dict) for job in jobs):
        raise ValueError("drama-plan.json 缺少 Job 对象")
    shots = [{"job_id": job.get("job_id"), "shot_id": ref,
              "prompt": f"prompts/job{index:02d}.md"}
             for index, job in enumerate(jobs, 1)
             for ref in (job.get("shot_refs") or [job.get("shot_id")]) if ref]
    return {
        "shots": shots,
        "L0": "核对时间与时长、素材和槽位、实际输入、运行时参考权责、音轨归属、画幅及实际参数。",
        "L1": "追溯剧情动机、知情边界、心理外化、动作与对白因果、对手反应。",
        "L2": "依据导演风格与节奏核对表演、机位、光线及构图如何表达意图。",
        "L3": "核对项目指定风险、身份与服装连续性、场景方位与门窗家具、道具与跨镜状态。",
        "instructions": "主窗口 G1、独立 G3 各写一行 分类复核：{L0至L3具体证据}；"
                        "独立 G2 在所属审核批次下每镜写一行 镜头复核：{job_id,shot_id,L0,L1,L2,L3}。"
                        "冒号后均为单行 JSON 对象，字段值用字符串。不适用须说明依据。"
                        "缺材料列出缺口，禁止代签 PASS。可辅助查看 h3av storyboard --project P --out P/review/board。",
    }


def dance_review(root):
    """Actual timeline IDs, not reusable catalogue shot_id labels."""
    root = Path(root).resolve()
    path = root / "task/storyboard.json"
    if not path.resolve().is_relative_to(root):
        raise ValueError("dance storyboard escapes project")
    plan = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    shots = [{"job_id": seg.get("id"), "shot_id": shot.get("id"),
              "prompt": f"prompts/seg{index:02d}.md"}
             for index, seg in enumerate(plan.get("segments", []), 1)
             for shot in seg.get("shots", [])]
    return {
        "shots": shots,
        "L0": "核对时间、拍点、素材绑定、参考权责与镜头可见性。",
        "L1": "核对舞句发力、支撑、峰值和回收；位移是否取代编舞，剪辑是否截断核心动作，摄影相对运动是否抹掉动作表现。",
        "L2": "依据实际风格、音乐乐句和表演意图判断静止、重复、速度、构图及镜头停留；不设舞步或镜头配额。",
        "L3": "核对项目风险、身份服装场景与衔接；仅在授权特效存在时复核其来源、轨迹、层次、衰减与曝光/遮挡；实际未验证须明示。",
        "instructions": "G1/G3 各写一行 分类复核：{L0至L3具体证据}；G2 在相应批次下逐镜写 镜头复核：{job_id,shot_id,L0,L1,L2,L3}。job_id 为 storyboard 段 id，shot_id 为 shots[].id（不是构图库 shot_id）；不适用须说明依据。"
    }


def shot_review(root, route):
    if route == "dance":
        return dance_review(root)
    if route == "drama":
        return drama_review(root)
    raise ValueError("no shot review for " + str(route))


def shot_errors(parts, review, route):
    """Check declared scope and evidence fields only, never judge their artistic merit."""
    errors = []
    expected = {(s["job_id"], s["shot_id"]): s["prompt"] for s in review["shots"]}
    if not expected or len(expected) != len(review["shots"]) or any(not all(k) for k in expected):
        errors.append(issue("SHOT_PLAN", "当前导演时间轴缺少有效且唯一的段/镜头组合"))
    seen = set()
    for stage in ("G1", "G2", "G3"):
        files = {}
        count = 0
        for kind, raw in re.findall(r"(?m)^(审核批次|镜头复核|分类复核)[ \t]*[:：][ \t]*(.*)$", parts[stage]):
            try:
                row = json.loads(raw)
                if not isinstance(row, dict):
                    raise ValueError("expected JSON object")
                if stage == "G2" and kind == "审核批次":
                    files = row["files"]
                    continue
                if stage == "G2" and kind == "镜头复核":
                    key = row["job_id"], row["shot_id"]
                    if key in seen or key not in expected or expected[key] not in files:
                        raise ValueError(f"重复、未知或不属于当前批次的镜头 {key}")
                    seen.add(key)
                elif stage != "G2" and kind == "分类复核":
                    count += 1
                else:
                    raise ValueError(f"{kind} 所在章节不符")
                for level in ("L0", "L1", "L2", "L3"):
                    value = row.get(level)
                    if not isinstance(value, str) or value.strip() in ("", "PASS", "…", "...", "N/A"):
                        raise ValueError(f"{level} 缺少复核依据")
            except (KeyError, ValueError, TypeError) as exc:
                errors.append(issue(route.upper() + "_EVIDENCE", f"{stage} {kind}: {exc}"))
        if stage != "G2" and count != 1:
            errors.append(issue(route.upper() + "_EVIDENCE", f"{stage} 需要一行分类复核（L0–L3）"))
    for key in expected.keys() - seen:
        errors.append(issue("SHOT_MISSING", f"G2 缺少镜头复核 {key}，见 {expected[key]}"))
    return errors


def drama_errors(parts, review):
    return shot_errors(parts, review, "drama")


def video_section_errors(parts, root, route, *, basis_sha256=None):
    if not parts:
        return [issue("SECTION_ORDER", "G1/G2/G3 must each occur once in order")]
    errors = []
    for label in ("G1", "G3"):
        if not prose_present(parts[label]):
            errors.append(issue(label + "_EMPTY", label + " has no review evidence"))
    if route in ("dance", "drama", "motion_transfer"):
        try:
            errors += coverage_errors(parts["G2"], targets(root, route), basis_sha256)
            if route in INDEPENDENT_VIDEO_ROUTES:
                errors += shot_errors(parts, shot_review(root, route), route)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            errors.append(issue("COVERAGE_UNAVAILABLE", str(exc)))
    elif not prose_present(parts["G2"]):
        errors.append(issue("G2_EMPTY", "G2 has no review evidence"))
    return errors


def galgame_errors(text, basis):
    text = text.replace("\r\n", "\n")
    heading = r"(?m)^##\s+G10\s*[-—–]\s*Semantic Review\s*$"
    parts = sections(text, {"G10": heading})
    if not parts:
        return [issue("G10_MISSING", "Perform Galgame G10 review; missing unique G10 chapter")]
    header = re.split(heading, text, maxsplit=1)[0]
    errors = []
    for name, value in {"审计依据 SHA256": basis["basis_sha256"], "G10 结论": "PASS"}.items():
        match = re.findall(r"(?m)^" + re.escape(name) + r"\s*[:：]\s*(.+?)\s*$", header)
        if match != [value]:
            errors.append(issue("G10_STALE_OR_INCOMPLETE", name + " missing, stale or not PASS"))
    mode = re.findall(r"(?m)^审计方式\s*[:：]\s*(.+?)\s*$", header)
    if len(mode) != 1 or mode[0] not in ("SELF_REVIEW", "HOST_INDEPENDENT", "EXTERNAL_EXPLICIT"):
        errors.append(issue("G10_MODE", "record actual reviewer mode"))
    return errors + coverage_errors(parts["G10"], basis["review_targets"], basis["basis_sha256"])


def sync_pending(root, basis):
    """Refresh canonical video audit rows, never transfer a verdict to changed evidence."""
    import tempfile
    path = root / "task/prompt-audit.md"
    if basis["review_receipt_path"] != "task/prompt-audit.md" or path.resolve() != path:
        raise ValueError("仅支持工程内视频 prompt-audit.md")
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    targets = basis["review_targets"]
    if not targets or not basis["prompt_sha256"]:
        raise ValueError("缺少可审提示词")
    head, sep, rest = text.partition("## G1")
    if not sep:
        raise ValueError("请先按模板创建审计标题与 G1/G2/G3")
    changed = set()
    def replace(label, value):
        nonlocal head
        regex = rf"(?m)^([ \t-]*{label}[ \t]*[:：][ \t]*)(.*)$"
        matches = list(re.finditer(regex, head))
        if len(matches) != 1:
            raise ValueError(f"审计模板字段应恰好一处：{label}")
        m = matches[0]
        if m[2].strip() == value:
            return False
        head = head[:m.start(2)] + value + head[m.end(2):]
        return True

    design = replace("审计依据 SHA256", basis["basis_sha256"])
    prompts = replace("审计对象 SHA256", basis["prompt_sha256"])
    seen = set()
    def batch(m):
        row = json.loads(m[1])
        files = row["files"]
        if not isinstance(files, dict) or not files or set(files) - targets.keys() or seen.intersection(files):
            raise ValueError("审核批次有重复或失效路径，请先人工调整覆盖范围")
        seen.update(files)
        current = {name: targets[name] for name in files}
        if design or files != current or row.get("basis_sha256") != basis["basis_sha256"]:
            changed.update(files)
            row.update(files=current, basis_sha256=basis["basis_sha256"], status="NOT_RUN")
            return "审核批次：" + json.dumps(row, ensure_ascii=False)
        return m[0]

    rest = re.sub(r"(?m)^审核批次[ \t]*[:：][ \t]*(.+)$", batch, rest)
    if set(targets) != seen:
        raise ValueError("请先为未覆盖文件划分真实审核批次：" + str(sorted(set(targets)-seen)))
    if design:
        replace("G1 结论", "NOT_RUN")
    if prompts or changed or design:
        replace("G2 结论", "NOT_RUN")
        replace("G3 结论", "NOT_RUN")
        data = head + sep + rest
        if b"\r\n" in raw:
            data = data.replace("\n", "\r\n")
        backup = path.with_suffix("." + hashlib.sha256(raw).hexdigest() + ".bak")
        if not backup.exists():
            with backup.open("xb") as f:
                f.write(raw)
        if backup.read_bytes() != raw:
            raise ValueError("备份内容不一致")
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf8"))
        try:
            if path.read_bytes() != raw:
                raise ValueError("审计文件已被其他进程修改")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    return {"invalidated_files": sorted(changed), "design_changed": design, "prompts_changed": prompts}
