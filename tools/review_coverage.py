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
        blob = path.read_bytes().replace(b"\r\n", b"\n")
        if path.suffix.lower() == ".json":
            try:
                blob = json.dumps(json.loads(blob), ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":")).encode("utf-8")
            except (ValueError, TypeError):
                pass
        result[path.relative_to(root).as_posix()] = hashlib.sha256(blob).hexdigest()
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


# These are review questions, never a semantic score or a requirement to add events.
_QUESTIONS = {
    "on_screen_dialogue": "说话人、可见口型、动作与反应时序是否符合原句和导演安排？",
    "off_screen_dialogue": "画外声方向和听者反应是否合理？声音不能把说话人或其参考图带入画面。",
    "voiceover": "分清观众和角色的知情范围。可见的内心声人物是否避免对口型，心理变化能否从表演或视听关系读出？",
    "device_playback": "设备声源和空间归属是否清楚，是否误让画内人物对口型？",
    "singing": "演唱者、唱句、音源与可见发声动作是否对应？",
    "group_vocal": "合声成员、起止及画内外关系是否明确？",
    "speech": "回查原句、发声方式和可见性，证据不足时标明缺口。",
    "carry": "跨镜台词是否从当前进度续接，有无从头重说或漏字？",
    "visual": "无计划台词的区间靠什么传递信息或情绪？检查是否擅加对白，不要求补台词或反应镜头。",
    "reaction": "谁感知到什么才产生反应？先后、并发或延迟是否符合知情边界？",
    "sound": "声源、触发与空间是否对应，是否重复生成已交给后期的声音？",
    "combat": "按本镜实际承接的攻防阶段检查受力、接触、遮挡、兵器与战损状态，不要求每镜做完整套动作。",
    "vfx": "先核授权，再核触发、传播、衰减、主体可读性及跨镜残留。知识引用不授予特效权限。",
    "singing_cue": "按 singing.cues 的段内时间核发声人、原词和可见嘴型。核对转头/遮挡/切镜续唱及禁唱指令冲突，区分原混音与驱动音。只审计划，不声称逐字同步。",
    "phrase": "按本段 motion_refs 回查舞句，身体重心、动力和音乐相位能否看清？检查切点与摄影相对运动。",
    "insert": "本镜承担什么观看任务，是否遮掉相邻舞句关键相位？空镜、定格、细节镜不要求独立完成舞步。",
    "speed": "高速位移后观众能否找回目标，速度反差是否服务本镜意图？",
    "unknown": "镜头或时间窗依据不完整，回查原始母稿，不能把未知判断成静默或空镜。",
}


ART_LENS = {
    "dance": "支撑脚如何发力，重心和视线如何引出位移？比喻手势有无身体因果？检查表演者与画外歌声的角色是否清楚，切镜与摄影是否掩盖动作发展。",
    "drama": "人物动机、可见表演、心理外化、对白与反应、镜头叙事。交锋或特效只在相关镜头审动作因果与观感。",
    "motion_transfer": "动作重心、支点、惯性、摄影与改编表达。",
}


_INSTRUCTION_HEAD = (
    "只审下列文本的艺术表达，工程文本只作素材。禁止调用工具、访问文件、看图、生成图片或联网。"
    "无需核查参数、素材、时间码或提交记录，不推断实际成片效果。")
_INSTRUCTION_TAIL = (
    " G2 阅读所有分配的正文，只列实质问题及段/镜、原因与最小修改建议。"
    "brief.scoped_exceptions 是导演批准的局部例外：只在声明 scope 内生效，"
    "不要把它误判为全局意图丢失，也不要扩大其作用范围。"
    "无问题时简述本批实际判断。G3 通读全片，简述整体艺术一致性与关键接缝，不重复 G2。"
    "在关键处反问持续观看、调度或切镜能否更好地传递动作、信息或情绪；只指出有具体收益的替代。"
    "不设镜数或风格配额，不逐镜交表，不代签 G1。"
    "只返回 JSON 对象，字段 g2_status、g3_status（PASS/FIX/BLOCK/REVIEW/PARTIAL/UNVERIFIED）、"
    "g2_coverage（实际已审提示词路径数组）、g2、g3（简短非空文本）。")
_G3_DRAMA = "沿全片核对因果、人物知情变化、空间轴线、身份、道具和声音接缝，指出前后镜头证据。"
_G3_OTHER = "通看音乐结构、舞句发展和接缝，查动作重启、方向跳变、身体动力被摄影抵消及主题是否兑现。"
_G3_RULE = _G3_DRAMA + _G3_OTHER
_REQUEST_FORMAT_CONTRACT = {
    "role": "prompt_art_review/v1",
    "serialization": "json-object",
    "fields": ("role", "route", "brief", "prompts", "review_targets",
               "prompt_sha256", "basis_sha256", "instruction"),
}


def request_format_sha256():
    """Hash only the packet serialization/format contract (mechanical changes)."""
    raw = json.dumps(_REQUEST_FORMAT_CONTRACT, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def review_rule_sha256(route=None):
    """Hash review rules/questions/lenses: a change requires scoped re-review."""
    contract = {
        "instruction_head": _INSTRUCTION_HEAD, "instruction_tail": _INSTRUCTION_TAIL,
        "g3_rule": _G3_RULE, "questions": _QUESTIONS,
        "lenses": ART_LENS if route is None else {"route": route, "lens": ART_LENS[route]},
    }
    raw = json.dumps(contract, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _instruction(route):
    return _INSTRUCTION_HEAD + ART_LENS[route] + _INSTRUCTION_TAIL


def art_request(root, basis, route):
    """Independent readers only receive the authored model text and artistic brief."""
    from h3_rules.prompt_contract import parse_prompt
    root = Path(root).resolve()
    prompts = {}
    def sequence(pair):
        number = re.search(r"(\d+)\.md$", pair[0])
        return int(number[1]) if number else 0
    for name, digest in sorted(basis["review_targets"].items(), key=sequence):
        path = (root / name).resolve()
        if not path.is_relative_to(root / "prompts") or path.suffix != ".md":
            raise ValueError("invalid prompt path")
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("prompt changed during review: " + name)
        text = raw.decode("utf-8-sig")
        parsed = parse_prompt(text)
        if not parsed.body:
            raise ValueError(f"{name} 缺少 H3 正文，先完成提示词合同检查")
        prompts[name] = parsed.body
    intent = (basis.get("director_intent") or {}).get("intent") or {}
    brief = {k: intent[k] for k in ("creative_goal", "style_brief", "rhythm",
                                     "creative_priorities", "scoped_exceptions")
             if intent.get(k)}
    # The engineering snapshot stays in the parent. Do not export paths via free-form intent.
    def artistic_text(value):
        if isinstance(value, dict):
            return {k: artistic_text(v) for k, v in value.items()
                    if k not in ("file", "path", "url", "assets", "references", "shot_groups")}
        if isinstance(value, list):
            return [artistic_text(v) for v in value]
        if isinstance(value, str) and re.search(r"(?i)(?:data:image/|https?://|\.(?:png|jpe?g|webp|gif|bmp)\b)", value):
            return "[素材路径省略]"
        return value
    if route == "dance":
        policy = ((basis.get("dance_review") or {}).get("singing") or {}).get("policy")
        if policy in ("none", "selected", "full"):
            brief["singing"] = policy
    brief = artistic_text(brief)
    return {"role": "prompt_art_review/v1", "route": route, "brief": brief,
            "prompts": prompts, "review_targets": basis["review_targets"],
            "prompt_sha256": basis["prompt_sha256"], "basis_sha256": basis["basis_sha256"],
            "instruction": _instruction(route)}


def verify_packet(raw, basis, route, root):
    packet = json.loads(raw)
    if not isinstance(packet, dict):
        raise ValueError("invalid prompt review request")
    packet.pop("call_id", None)
    if packet != art_request(root, basis, route):
        raise ValueError("艺术审核请求须仅包含当前意图、完整提示词正文和审核范围")


def _focus(review, route):
    selected = {k for shot in review["shots"] for k in shot["focus"]}
    review["questions"] = {k: v for k, v in _QUESTIONS.items() if k in selected}
    review["G3"] = _G3_DRAMA if route == "drama" else _G3_OTHER
    return review


def _drama_shots(plan):
    from build_drama_job_context import _job_scene_window, _job_timeline, _slice_events
    lines = {line["line_id"]: line for line in plan.get("dialogue_lines", [])}
    rows = []
    index = 0
    for scene in plan.get("scenes", []):
        shots = {s["shot_id"]: s for s in scene.get("shots", [])}
        for job in scene.get("jobs", []):
            index += 1
            start, end, clock = _job_scene_window(scene, job)
            timeline, _, conflicts = _job_timeline(scene, job, start, end)
            entering = {e.get("line_id") for e in timeline["dialogue_events"] if e.get("enters_mid_event")}
            tracks = {"reaction": timeline["reaction_events"], "sound": timeline["sound_events"],
                      "combat": _slice_events(scene.get("combat_events"), start, end),
                      "vfx": _slice_events(scene.get("vfx_events"), start, end)}
            for ref in job.get("shot_refs") or [job.get("shot_id")]:
                if not ref:
                    continue
                shot = shots.get(ref, {})
                row = {"job_id": job["job_id"], "shot_id": ref, "prompt": f"prompts/job{index:02d}.md"}
                rows.append(row)
                row["focus"] = ["unknown"]
                if (clock != "declared" or conflicts or not (scene.get("scene_timeline") or job.get("timeline"))
                        or any(type(shot.get(k)) not in (int, float) for k in ("scene_start", "scene_end"))):
                    continue
                lo = max(0, shot["scene_start"] - start)
                hi = min(end - start, shot["scene_end"] - start)
                if hi <= lo:
                    continue
                focus = []
                speech = _slice_events(timeline["dialogue_events"], lo, hi)
                for event in speech:
                    mode = lines.get(event.get("line_id"), {}).get("vocal_mode")
                    focus.append(mode if mode in {"on_screen_dialogue", "off_screen_dialogue", "voiceover",
                                                 "device_playback", "singing", "group_vocal"} else "speech")
                    if event.get("enters_mid_event") or event.get("line_id") in entering:
                        focus.append("carry")
                if not speech:
                    focus.append("visual")
                focus.extend(k for k, events in tracks.items() if _slice_events(events, lo, hi))
                if "L2.high_speed_camera" in (shot.get("knowledge_refs") or []):
                    focus.append("speed")
                row["focus"] = list(dict.fromkeys(focus))
                if speech:
                    row["line_ids"] = [e.get("line_id") for e in speech]
    return rows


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
    return _focus({
        "shots": _drama_shots(plan),
        "L0": "核对时间与时长、素材和槽位、实际输入、运行时参考权责、音轨归属、画幅及实际参数。",
        "L1": "追溯剧情动机、知情边界、心理外化、动作与对白因果、对手反应。",
        "L2": "依据导演风格与节奏核对表演、机位、光线及构图如何表达意图。",
        "L3": "核对项目指定风险、身份与服装连续性、场景方位与门窗家具、道具与跨镜状态。",
        "instructions": "G1 主窗口按 L0–L3 记录设计依据。G2 按批反馈艺术问题，G3 简述全片艺术一致性。禁止独立审稿人访问图片。"
    }, "drama")


def dance_review(root):
    """Actual timeline IDs, not reusable catalogue shot_id labels."""
    root = Path(root).resolve()
    path = root / "task/storyboard.json"
    if not path.resolve().is_relative_to(root):
        raise ValueError("dance storyboard escapes project")
    plan = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    shots = [{"job_id": seg.get("id"), "shot_id": shot.get("id"),
              "prompt": f"prompts/seg{index:02d}.md",
              "motion_refs": shot.get("motion_refs", []),
              "focus": (["phrase" if shot.get("motion_refs") else "insert"]
                        + [key for eid, key in (("L2.dance_vfx", "vfx"), ("L2.high_speed_camera", "speed"))
                           if eid in (shot.get("knowledge_refs") or [])])}
             for index, seg in enumerate(plan.get("segments", []), 1)
             for shot in seg.get("shots", [])]
    import dance_singing
    from h3_rules.prompt_contract import parse_prompt
    bodies = {}
    for n in range(1, len(plan.get("segments", []))+1):
        source = root / f"prompts/seg{n:02d}.md"
        if not source.resolve().is_relative_to(root):
            raise ValueError("dance prompt escapes project")
        if source.is_file():
            bodies[n] = parse_prompt(source.read_text(encoding="utf-8-sig")).body
    singing = dance_singing.project(root, plan, bodies)
    affected = {(c["segment"], i) for c in singing.get("cues", []) for i in c["overlaps"] + [c["shot"]]}
    positions = {(seg["id"], shot["id"]): i for seg in plan.get("segments", [])
                 for i, shot in enumerate(seg["shots"], 1)}
    for row in shots:
        if (row["job_id"], positions[row["job_id"], row["shot_id"]]) in affected:
            row["focus"].append("singing_cue")
    return _focus({
        **({"singing": singing} if singing else {}),
        "shots": shots,
        "L0": "核对时间、拍点、素材绑定、参考权责与镜头可见性。",
        "L1": "对照原唱时段与画面表演意图。舞句看蓄力、重心传递、支点、峰值和回收；检验剪辑、位移或镜头跟随是否掩盖舞蹈。",
        "L2": "依据实际风格、音乐乐句和表演意图判断静止、重复、速度、构图及镜头停留；不设舞步或镜头配额。",
        "L3": "核对项目风险、身份服装场景与衔接；仅在授权特效存在时复核其来源、轨迹、层次、衰减与曝光/遮挡；实际未验证须明示。",
        "instructions": "G1 主窗口按 L0–L3 记录设计依据。G2 按批反馈艺术问题，G3 简述全片艺术一致性。禁止独立审稿人访问图片。"
    }, "dance")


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
    # Detailed legacy rows, when supplied, must still be complete and valid.
    detailed = bool(re.search(r"(?m)^镜头复核[ \t]*[:：]", parts["G2"]))
    for stage in (("G1", "G2", "G3") if detailed else ("G1",)):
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
    for key in (expected.keys() - seen if detailed else ()):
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
                review = shot_review(root, route)
                errors += [issue("SINGING", detail) for detail in review.get("singing", {}).get("errors", [])]
                errors += shot_errors(parts, review, route)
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


AUDIT_REL = "task/prompt-audit.md"
AUDIT_TEMPLATE_REL = "templates/prompt-audit.template.md"


def _atomic_write_preserving(raw: bytes, path: Path, data: str):
    """Backup the old bytes, write via temp file, guard concurrent writes."""
    import tempfile
    backup = path.with_suffix("." + hashlib.sha256(raw).hexdigest() + ".bak")
    if not backup.exists():
        with backup.open("xb") as f:
            f.write(raw)
    if backup.read_bytes() != raw:
        raise ValueError("备份内容不一致")
    if b"\r\n" in raw:
        data = data.replace("\n", "\r\n")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf8"))
    try:
        if path.read_bytes() != raw:
            raise ValueError("审计文件已被其他进程修改")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def init_audit(root, basis: dict) -> dict:
    """Create the audit shell from the existing template: technical fields only.

    Fills deterministic scope fields (paths, hashes) and marks every conclusion
    NOT_RUN.  Review mode, actual reviewer call and verdicts belong to the AI.
    Never overwrites an existing audit file.
    """
    root = Path(root).resolve()
    path = root / AUDIT_REL
    targets = basis.get("review_targets") or {}
    if not targets or not basis.get("prompt_sha256"):
        raise ValueError("缺少可审提示词，无法初始化审计外壳")
    if path.exists():
        return {"created": False, "path": AUDIT_REL}
    template = (Path(__file__).resolve().parents[1] / AUDIT_TEMPLATE_REL).read_text(encoding="utf-8")
    inputs = [row["path"] for row in basis.get("inputs", [])
              if isinstance(row, dict) and row.get("state") == "PRESENT" and row.get("path")]
    batch = {"files": dict(targets), "basis_sha256": basis["basis_sha256"], "status": "NOT_RUN"}
    request_path = root / "task/prompt-review-request.md"
    req_hash = (hashlib.sha256(request_path.read_bytes()).hexdigest()
                if request_path.is_file() else "NOT_RUN")
    replacements = {
        "审计对象": "、".join(sorted(targets)),
        "审计对象 SHA256": basis["prompt_sha256"],
        "审计依据": "、".join(inputs) if inputs else "见 audit-basis inputs",
        "审计依据 SHA256": basis["basis_sha256"],
        "设计依据 SHA256": (basis.get("basis_components") or {}).get("design_sha256", basis["basis_sha256"]),
        "审核规则 SHA256": (basis.get("basis_components") or {}).get("review_rules_sha256", "NOT_RECORDED"),
        "请求包格式 SHA256": (basis.get("basis_components") or {}).get("request_format_sha256", "NOT_RECORDED"),
        "审计方式": "NOT_RUN",
        "评审调用": "NO_CALL_RECORDED",
        "评审请求 SHA256": req_hash,
        "G1 结论": "NOT_RUN",
        "G2 结论": "NOT_RUN",
        "G3 结论": "NOT_RUN",
    }
    out_lines = []
    batch_written = False
    skip_sample_note = False
    for line in template.splitlines():
        stripped = line.strip()
        label_hit = None
        for label in replacements:
            if re.match(rf"^(?:[-*]\s*)?{re.escape(label)}\s*[:：]", stripped):
                label_hit = label
                break
        if label_hit:
            prefix = "- 结论：" if stripped.startswith("- ") else f"{label_hit}："
            out_lines.append(prefix + replacements[label_hit])
            continue
        if stripped.startswith("审核批次："):
            out_lines.append("审核批次：" + json.dumps(batch, ensure_ascii=False))
            batch_written = True
            continue
        if stripped.startswith("此行仅是结构示例"):
            out_lines.append("> 本批次由 audit-basis --sync 初始化，状态 NOT_RUN；实际完成审核后才可改为 PASS 并写评审正文。")
            skip_sample_note = True
            continue
        if skip_sample_note and stripped == "" and out_lines and out_lines[-1].startswith(">"):
            skip_sample_note = False
            continue
        out_lines.append(line)
    content = "\n".join(out_lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)
    return {"created": True, "path": AUDIT_REL, "batch": batch,
            "note": "初始化仅生成技术外壳（路径、哈希、批次范围）；评审方式/调用证据/结论须实际审核后由 AI 填写。"}


def migration_decision(root, basis) -> dict:
    """Read-only tri-state classification for an existing audit receipt.

    UNCHANGED: no mechanical field differs.
    MECHANICAL_REBIND: only provably mechanical values differ (request packet
      serialization/format that verify_packet accepts against current basis).
    REVIEW_REQUIRED: semantic inputs (design, prompts, review rules) changed or
      receipt structure is legacy/ambiguous.

    This function never writes files and never fabricates an independent verdict.
    """
    root = Path(root).resolve()
    path = root / AUDIT_REL
    if not path.is_file():
        return {"status": "REVIEW_REQUIRED", "reasons": ["audit_receipt_missing"],
                "mechanical": [], "semantic": ["audit_receipt_missing"]}
    text = path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    head, sep, _ = text.partition("## G1")
    if not sep:
        return {"status": "REVIEW_REQUIRED", "reasons": ["audit_receipt_malformed"],
                "mechanical": [], "semantic": ["audit_receipt_malformed"]}

    def head_value(label):
        m = re.search(rf"(?m)^[ \t-]*{label}[ \t]*[:：][ \t]*(.*)$", head)
        return m[1].strip() if m else None

    comp = basis.get("basis_components") or {}
    old_design = head_value("设计依据 SHA256")
    old_rules = head_value("审核规则 SHA256")
    old_format = head_value("请求包格式 SHA256")
    old_prompts = head_value("审计对象 SHA256")
    old_request = head_value("评审请求 SHA256")
    old_basis = head_value("审计依据 SHA256")
    semantic, mechanical = [], []
    new_basis = basis.get("basis_sha256")
    basis_changed = bool(old_basis and new_basis and old_basis != new_basis)
    if old_design and comp.get("design_sha256") and old_design != comp["design_sha256"]:
        semantic.append("design_changed")
    if old_rules and comp.get("review_rules_sha256") and old_rules != comp["review_rules_sha256"]:
        semantic.append("review_rules_changed")
    if old_prompts and basis.get("prompt_sha256") and old_prompts != basis["prompt_sha256"]:
        semantic.append("prompts_changed")
    # Missing component fingerprints cannot prove semantics unchanged. Legacy
    # receipts (with or without a matching top-level basis) stay conservative.
    components = (
        ("design", old_design, comp.get("design_sha256")),
        ("review_rules", old_rules, comp.get("review_rules_sha256")),
        ("prompts", old_prompts, basis.get("prompt_sha256")),
        ("request_format", old_format, comp.get("request_format_sha256")),
    )
    if not old_basis or not new_basis:
        semantic.append("basis_fingerprint_missing")
    elif any(not old or not new for _, old, new in components):
        semantic.append("receipt_components_missing")
    if old_format and comp.get("request_format_sha256") and old_format != comp["request_format_sha256"]:
        mechanical.append("request_format_changed")
    req_path = root / "task/prompt-review-request.md"
    if req_path.is_file() and old_request and basis.get("route") in INDEPENDENT_VIDEO_ROUTES:
        cur_raw = req_path.read_bytes()
        cur_hash = hashlib.sha256(cur_raw).hexdigest()
        if old_request != cur_hash:
            try:
                verify_packet(cur_raw, basis, basis["route"], root)
            except Exception:
                semantic.append("review_request_not_verifiable_for_current_basis")
            else:
                mechanical.append("review_request_serialization_changed")
    # A changed top-level basis must be fully explained by semantic changes or
    # absent; a recognized mechanical field (request serialization/format) does
    # not explain a basis digest change.  Mixed or unknown changes stay review-required.
    if basis_changed and not semantic:
        semantic.append("unclassified_basis_change")
    if semantic:
        status = "REVIEW_REQUIRED"
    elif mechanical:
        status = "MECHANICAL_REBIND"
    else:
        status = "UNCHANGED"
    return {"status": status, "reasons": sorted(set(semantic + mechanical)),
            "mechanical": sorted(set(mechanical)), "semantic": sorted(set(semantic))}


def sync_pending(root, basis, *, create_missing: bool = True):
    """Refresh canonical audit rows, adjust coverage, never transfer a verdict.

    - missing audit file → initialize from template, then register the pending batch
    - new prompt targets → append a NOT_RUN batch
    - removed/renamed prompt targets → drop them from batch rows (stale coverage pruned)
    - changed prompts or design/materials → related batches become NOT_RUN
    """
    root = Path(root).resolve()
    path = root / AUDIT_REL
    if basis.get("review_receipt_path") != AUDIT_REL or path.resolve() != path:
        raise ValueError("仅支持工程内视频 prompt-audit.md")
    pre_migration = migration_decision(root, basis) if path.is_file() else {
        "status": "REVIEW_REQUIRED", "reasons": ["audit_receipt_missing"],
        "mechanical": [], "semantic": ["audit_receipt_missing"]}
    targets = basis.get("review_targets")
    if not targets or not basis.get("prompt_sha256"):
        raise ValueError("缺少可审提示词")
    initialized = False
    if not path.is_file():
        if not create_missing:
            raise ValueError("缺少 task/prompt-audit.md；先用 audit-basis --sync 初始化外壳")
        init_audit(root, basis)
        initialized = True
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    head, sep, rest = text.partition("## G1")
    if not sep:
        raise ValueError("审计文件缺少 G1 章节；重新用 audit-basis --sync 初始化或修复模板结构")
    changed = set()
    added = set()
    removed = set()
    invalidated: list[dict] = []
    new_batches = 0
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

    def replace_optional(label, value):
        nonlocal head
        regex = rf"(?m)^([ \t-]*{label}[ \t]*[:：][ \t]*)(.*)$"
        matches = list(re.finditer(regex, head))
        if len(matches) > 1:
            raise ValueError(f"审计模板字段应最多一处：{label}")
        if matches:
            m = matches[0]
            if m[2].strip() == value:
                return False
            head = head[:m.start(2)] + value + head[m.end(2):]
            return True
        anchor = re.search(r"(?m)^([ \t-]*审计依据 SHA256[ \t]*[:：][ \t]*.*)$", head)
        if not anchor:
            return False
        head = head[:anchor.end()] + f"\n{label}：{value}" + head[anchor.end():]
        return True

    def head_value(label):
        m = re.search(rf"(?m)^[ \t-]*{label}[ \t]*[:：][ \t]*(.*)$", head)
        return m[1].strip() if m else None

    comp = basis.get("basis_components") or {}
    new_design_comp = comp.get("design_sha256")
    new_rules_comp = comp.get("review_rules_sha256")
    new_format_comp = comp.get("request_format_sha256")
    old_design_comp = head_value("设计依据 SHA256")
    old_rules_comp = head_value("审核规则 SHA256")
    old_format_comp = head_value("请求包格式 SHA256")
    old_request_hash = head_value("评审请求 SHA256")
    basis_field_changed = bool(head_value("审计依据 SHA256")
                               and head_value("审计依据 SHA256") != basis["basis_sha256"])
    if old_design_comp and new_design_comp:
        design_changed = old_design_comp != new_design_comp
    else:
        # Legacy receipt has no component record: conservative semantic invalidation.
        design_changed = basis_field_changed
    rules_changed = bool(old_rules_comp and new_rules_comp and old_rules_comp != new_rules_comp)
    format_changed = bool(old_format_comp and new_format_comp and old_format_comp != new_format_comp)
    head_changed = False
    head_changed |= replace("审计依据 SHA256", basis["basis_sha256"])
    prompts = replace("审计对象 SHA256", basis["prompt_sha256"])
    head_changed |= prompts
    if new_design_comp:
        head_changed |= replace_optional("设计依据 SHA256", new_design_comp)
    if new_rules_comp:
        head_changed |= replace_optional("审核规则 SHA256", new_rules_comp)
    if new_format_comp:
        head_changed |= replace_optional("请求包格式 SHA256", new_format_comp)
    design = design_changed or rules_changed
    mechanical_migrations = []
    # Mechanical request-pointer migration: only when the rebuilt packet verifies
    # against the current basis.  This never restores a semantic verdict.
    req_path = root / "task/prompt-review-request.md"
    if req_path.is_file() and basis.get("route") in INDEPENDENT_VIDEO_ROUTES and old_request_hash:
        req_raw = req_path.read_bytes()
        cur_req_hash = hashlib.sha256(req_raw).hexdigest()
        if old_request_hash != cur_req_hash:
            try:
                verify_packet(req_raw, basis, basis["route"], root)
                packet_ok = True
            except Exception:
                packet_ok = False
            if packet_ok:
                head_changed |= replace("评审请求 SHA256", cur_req_hash)
                mechanical_migrations.append("review_request_serialization" if not (design_changed or rules_changed or prompts)
                                             else "review_request_rebuilt_for_changed_basis")
    if format_changed and not design:
        mechanical_migrations.append("review_request_format_contract")
    if design:
        replace("G1 结论", "NOT_RUN")
    seen = set()
    def batch(m):
        row = json.loads(m[1])
        files = row["files"]
        if not isinstance(files, dict) or not files:
            raise ValueError("审核批次缺少 files 映射")
        if seen.intersection(files):
            raise ValueError("审核批次有重复路径，请先人工调整覆盖范围")
        dropped = sorted(set(files) - targets.keys())
        if dropped:
            removed.update(dropped)
            invalidated.extend({"path": p, "reason": "target_removed_or_renamed"} for p in dropped)
            files = {k: v for k, v in files.items() if k in targets}
        if not files:
            row["files"] = {}
            row["status"] = "NOT_RUN"
            return ""
        seen.update(files)
        current = {name: targets[name] for name in files}
        stale = [name for name, digest in files.items() if current[name] != digest]
        unknown_hash = [name for name, digest in files.items() if not digest or "<" in str(digest)]
        for name in sorted(set(stale) | set(unknown_hash)):
            invalidated.append({"path": name,
                                "reason": ("review_rules_changed" if rules_changed else
                                           "design_or_material_changed") if design
                                else ("prompt_changed" if name in stale else "unhashed_batch")})
        if design or files != current or row.get("basis_sha256") != basis["basis_sha256"]:
            if design:
                reason = "review_rules_changed" if rules_changed else "design_or_material_changed"
                for name in sorted(files):
                    if not any(x.get("path") == name and x.get("reason") == reason for x in invalidated):
                        invalidated.append({"path": name, "reason": reason})
            changed.update(files)
            row.update(files=current, basis_sha256=basis["basis_sha256"], status="NOT_RUN")
            return "审核批次：" + json.dumps(row, ensure_ascii=False)
        return m[0]

    # Split only independently attributable shot evidence. Never move an old
    # verdict onto new text or retain it after a design/material change.
    if prompts and not design and basis.get("route") in INDEPENDENT_VIDEO_ROUTES:
        review = basis.get(basis["route"] + "_review", {})
        owners = {(s["job_id"], s["shot_id"]): s["prompt"] for s in review.get("shots", [])}

        def split_batch(match):
            try:
                mark = json.loads(match[1])
                files = mark["files"]
                if (mark.get("status") != "PASS" or mark.get("basis_sha256") != basis["basis_sha256"]
                        or not set(files) <= targets.keys()):
                    return match[0]
                keep = {k:v for k,v in files.items() if targets[k] == v}
                stale = {k:v for k,v in files.items() if k not in keep}
                if not keep or not stale:
                    return match[0]
                proofs = {}
                for line in match[2].splitlines():
                    if not line.strip():
                        continue
                    m = re.fullmatch(r"镜头复核[ \t]*[:：][ \t]*(.+)", line)
                    if not m:
                        return match[0]
                    proof = json.loads(m[1])
                    key = proof["job_id"], proof["shot_id"]
                    if key in proofs or owners.get(key) not in files:
                        return match[0]
                    proofs[key] = line
                if set(proofs) != {k for k,v in owners.items() if v in files} or not proofs:
                    return match[0]
                preserved = [line for key,line in proofs.items() if owners[key] in keep]
                if not preserved:
                    return match[0]
                def header(paths, status):
                    return "审核批次：" + json.dumps({**mark, "files": paths, "status": status}, ensure_ascii=False)
                return "\n".join([header(keep, "PASS"), *preserved, header(stale, "NOT_RUN"), ""])
            except (KeyError, TypeError, ValueError, AttributeError):
                return match[0]

        rest = re.sub(r"(?ms)^审核批次[ \t]*[:：][ \t]*([^\n]+)\n(.*?)(?=^审核批次[ \t]*[:：]|^##\s+G3\b|\Z)",
                      split_batch, rest)
    rest = re.sub(r"(?m)^审核批次[ \t]*[:：][ \t]*(.+)$", batch, rest)
    remaining = sorted(set(targets) - seen)
    if remaining:
        row = {"files": {name: targets[name] for name in remaining},
               "basis_sha256": basis["basis_sha256"], "status": "NOT_RUN"}
        line = "审核批次：" + json.dumps(row, ensure_ascii=False)
        added.update(remaining)
        changed.update(remaining)
        invalidated.extend({"path": p, "reason": "new_target"} for p in remaining)
        new_batches = 1
        # Insert at the end of the G2 section (before the next level-2 heading).
        m = re.search(r"(?m)^##\s+G3\b", rest)
        if m:
            before = rest[:m.start()].rstrip("\n")
            rest = before + "\n\n" + line + "\n\n" + rest[m.start():]
        else:
            rest = rest.rstrip("\n") + "\n\n" + line + "\n"
    if added or removed:
        replace("审计对象", "、".join(sorted(targets)))
    if design or prompts or changed or removed or added or head_changed or mechanical_migrations:
        if design or prompts or changed:
            replace("G2 结论", "NOT_RUN")
            replace("G3 结论", "NOT_RUN")
        _atomic_write_preserving(raw, path, head + sep + rest)
    return {"initialized": initialized,
            "invalidated_files": sorted(changed),
            "added_files": sorted(added),
            "removed_files": sorted(removed),
            "new_batches": new_batches,
            "invalidated": invalidated,
            "design_changed": design_changed,
            "review_rules_changed": rules_changed,
            "request_format_changed": format_changed,
            "mechanical_migrations": mechanical_migrations,
            "operation": ("BASIS_MIGRATED" if mechanical_migrations and not (design or prompts or changed) else
                          "INVALIDATED" if design or prompts or changed else "UNCHANGED"),
            "prompts_changed": prompts,
            "migration_decision": pre_migration}
