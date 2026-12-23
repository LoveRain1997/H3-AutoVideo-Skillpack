"""Review coverage only: no semantic proxy and no proof of cognition."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from h3_rules import prompt_contract
import runtime_paths

INDEPENDENT_VIDEO_ROUTES = frozenset({"dance", "drama"})
REQUEST_ROLE = "prompt_art_review/v2"
LEGACY_REQUEST_ROLE = "prompt_art_review/v1"
EVIDENCE_DIR_REL = "task/reviews/prompt-review-calls"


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


def coverage_errors(text, expected, basis_sha256=None, *, historical_bases=None):
    """Verify explicit batch scope, currentness and presence of review prose.

    ``historical_bases`` lists basis digests of older signed independent calls
    that the final verifier has already validated as still covering unchanged
    current targets.  A batch signed under such a digest is not stale; the
    current-round summary batch still has to match ``basis_sha256``.
    """
    errors = []
    covered = set()
    historical_bases = set(historical_bases or ())
    marks = list(re.finditer(r"(?m)^审核批次\s*[:：]\s*(.+)$", text))
    if not marks:
        errors.append(issue("COVERAGE_MISSING", "No reviewed batch declared; perform actual review."))
    for i, mark in enumerate(marks):
        try:
            row = json.loads(mark.group(1))
            files = row["files"]
            if not isinstance(files, dict) or not files or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
                raise ValueError("files must map reviewed paths to SHA256")
            if basis_sha256 is not None and row.get("basis_sha256") != basis_sha256 \
                    and row.get("basis_sha256") not in historical_bases:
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
    "你是独立影视/动效导演与 H3 提示词审核者。只审下列文本的艺术表达，工程文本只作素材。"
    "禁止调用工具、访问文件、看图、生成图片或联网；不推断实际成片效果。")
_INSTRUCTION_TAIL = (
    " 审核同时看三个维度："
    "1) 导演设计质量：设计本身是否合理、有表现力并服务用户目标；不能因已写入母稿就默认正确，"
    "发现平庸表演、无效分镜、剧情空转或错误因果时指出设计层根因。"
    "2) 设计与提示词对齐：把每个目标与 design_slices 对照，检查剧情目的、表演、动作过程、人物状态、空间、镜头、剪辑与参考权责；"
    "接受等效艺术表达，不要求逐字复现。"
    "3) 提示词生成质量：是否清晰、可执行，是否存在矛盾、歧义、冗余、动作堆叠、人物混淆或严重损害生成质量的描述。"
    "只有存在 BLOCKER（剧情/人物/关键动作/连续性错误）或达到阻断标准的 MAJOR（明显影响叙事、表演或生成质量）实质问题时，"
    "才对目标给 FIX 或 BLOCK；MINOR 与 SUGGESTION 只写入建议，不阻断该目标。"
    "每个问题须指出目标、设计或提示词证据、预期影响、根因层（design/alignment/prompt/reference）和最小修复方向。"
    "G2 读所有分配的正文；一个目标有问题不影响其他目标通过。brief.scoped_exceptions 只在声明 scope 内生效。"
    "G3 通读全片，只简述整体艺术一致性与关键接缝，不重复 G2；关键处可指出有具体收益的替代。"
    "不设镜数或风格配额，不逐镜交表，不代签 G1。"
    "只返回 JSON 对象，字段 g2_status、g3_status（PASS/FIX/BLOCK/REVIEW/PARTIAL/UNVERIFIED）、"
    "g2_coverage（实际已审提示词路径数组）、g2_targets（对象，键与 g2_coverage 完全一致，值为 PASS/FIX/BLOCK；"
    "仅 BLOCKER 或达阻断标准的 MAJOR 给 FIX/BLOCK）、g2、g3（简短非空文本）。"
    "g2_status 取各目标最严重状态；全部 PASS 才可写 PASS，否则写 FIX 或 BLOCK。")
_INCREMENTAL_NOTE = (
    " 本轮是增量复审：只复核 prompts 中列出的目标，重点是尚未解决的 FIX/BLOCK 项、本次实际变更及其影响；"
    "不对未修改内容重新发起一般性艺术批评。context_prompts 与 affected_handoffs 只提供动作母题、角色、音乐结构、相邻交接和全局风格的上下文，"
    "不计入本轮 g2_coverage，也不得把未提供正文的段落写成新结论。"
    "G3 只说明本轮变更及其影响范围的接缝与整体一致性，不重复 G2；"
    "已有历史审核证据覆盖且未受影响的段落直接沿用，不重签、不伪造新结论。")
_G3_DRAMA = "沿全片核对因果、人物知情变化、空间轴线、身份、道具和声音接缝，指出前后镜头证据。"
_G3_OTHER = "通看音乐结构、舞句发展和接缝，查动作重启、方向跳变、身体动力被摄影抵消及主题是否兑现。"
_G3_RULE = _G3_DRAMA + _G3_OTHER
REVIEW_MODES = ("full", "incremental")
_REQUEST_FORMAT_CONTRACT = {
    "role": REQUEST_ROLE,
    "serialization": "json-object",
    "fields": ("role", "route", "review_mode", "brief", "design_slices", "prompts", "context_prompts",
               "affected_handoffs", "review_targets", "prompt_sha256", "basis_sha256",
               "design_sha256", "review_policy_sha256", "target_rules_sha256",
               "target_dependencies_sha256", "instruction"),
}


def request_format_sha256():
    """Hash only the packet serialization/format contract (mechanical changes)."""
    raw = json.dumps(_REQUEST_FORMAT_CONTRACT, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _rule_contract(route=None, focus=None):
    if focus is None:
        questions = _QUESTIONS
    else:
        questions = {k: _QUESTIONS[k] for k in sorted(set(focus)) if k in _QUESTIONS}
    return {
        "instruction_head": _INSTRUCTION_HEAD, "instruction_tail": _INSTRUCTION_TAIL,
        "incremental_note": _INCREMENTAL_NOTE,
        "g3_rule": _G3_RULE, "questions": questions,
        "lenses": ART_LENS if route is None else {"route": route, "lens": ART_LENS.get(route, "")},
    }


def review_rule_sha256(route=None, *, focus=None):
    """Hash review rules/questions/lenses: a change requires scoped re-review."""
    raw = json.dumps(_rule_contract(route, focus), ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def target_review_rule_sha256(route, focus):
    """Per-target rule fingerprint: question edits invalidate only targets using them."""
    return review_rule_sha256(route if route in ART_LENS else None, focus=focus)


def target_focus(basis, route, target):
    review = basis.get(f"{route}_review") or {}
    keys = set()
    for shot in review.get("shots") or []:
        if isinstance(shot, dict) and shot.get("prompt") == target:
            keys.update(shot.get("focus") or [])
    keys = {k for k in keys if k in _QUESTIONS}
    if not keys:
        keys = set(_QUESTIONS)
    return sorted(keys)


def _instruction(route):
    return _INSTRUCTION_HEAD + ART_LENS[route] + _INSTRUCTION_TAIL


def _instruction_for(route, mode):
    base = _instruction(route)
    return base if mode == "full" else base + _INCREMENTAL_NOTE


def _sequence_key(value):
    match = re.search(r"(\d+)\.md$", str(value))
    return (int(match[1]) if match else 10 ** 9, str(value))


def _json_doc(root, rel):
    path = root / rel
    if not path.is_file() or not path.resolve().is_relative_to(root):
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _as_text_set(value):
    if not value:
        return set()
    if isinstance(value, str):
        return {value}
    if isinstance(value, dict):
        return {str(k) for k in value}
    if isinstance(value, list):
        out = set()
        for item in value:
            if isinstance(item, (str, int, float)):
                out.add(str(item))
            elif isinstance(item, dict):
                for key in ("id", "character_id", "shot_id", "line_id", "name"):
                    if item.get(key) is not None:
                        out.add(str(item[key]))
                        break
        return out
    return set()


def _dependency_graph(root, route, targets, ordered):
    """Structured handoff/dependency graph; no semantic guessing from prose."""
    root = Path(root).resolve()
    ordered = list(ordered)
    seq = {name: _sequence_key(name)[0] for name in ordered}
    meta = {name: {"index": seq[name], "id": Path(name).stem, "motion": set(),
                   "subjects": set(), "music_section": None, "scene": None,
                   "shots": set(), "lines": set()} for name in ordered}

    def target_for_index(index):
        for name in ordered:
            if seq[name] == index:
                return name
        return None

    if route == "dance":
        storyboard = _json_doc(root, "task/storyboard.json") or {}
        try:
            import dance_jobs
            jobs = dance_jobs.jobs_for_storyboard(storyboard) if storyboard else []
        except Exception:
            jobs = []
        seg_target = {}
        previous_of = {}
        for i, job in enumerate(jobs, 1):
            target = target_for_index(i)
            if target is None:
                continue
            job_id = str(job.get("id") or meta[target]["id"])
            seg_id = str(job.get("segment_id") or job_id)
            meta[target]["id"] = job_id
            seg_target.setdefault(seg_id, []).append(target)
            previous_of[target] = job_id
            prep = job.get("entry_preparation")
            tradeoff = (prep or {}).get("boundary_tradeoff") if isinstance(prep, dict) else None
            if isinstance(tradeoff, dict) and tradeoff.get("previous_job"):
                meta[target]["explicit_previous"] = str(tradeoff["previous_job"])
            for shot in job.get("shots") or []:
                if not isinstance(shot, dict):
                    continue
                meta[target]["motion"].update(_as_text_set(shot.get("motion_refs")))
                meta[target]["subjects"].update(_as_text_set(shot.get("subject")))
                meta[target]["subjects"].update(_as_text_set(shot.get("characters")))
                meta[target]["subjects"].update(_as_text_set(shot.get("character_ids")))
        composition = _json_doc(root, "task/dance-composition.json") or {}
        for segment in composition.get("segments") or []:
            if not isinstance(segment, dict):
                continue
            targets = seg_target.get(str(segment.get("id"))) or []
            for target in targets:
                meta[target]["motion"].update(_as_text_set(segment.get("motions") and [
                    m.get("id") for m in segment.get("motions") or [] if isinstance(m, dict)]))
                meta[target]["subjects"].update(_as_text_set(segment.get("visual_subject")))
                if segment.get("section_role"):
                    meta[target]["section_role"] = str(segment["section_role"])
                for shot in segment.get("shots") or []:
                    if isinstance(shot, dict):
                        meta[target]["motion"].update(_as_text_set(shot.get("motion_refs")))
                        meta[target]["subjects"].update(_as_text_set(shot.get("subject")))
        music = _json_doc(root, "task/music-analysis.json") or {}
        full = music.get("full_analysis") if isinstance(music.get("full_analysis"), dict) else {}
        for section in full.get("section_readings") or []:
            if not isinstance(section, dict):
                continue
            for item in section.get("manifest_ranges") or []:
                if not isinstance(item, dict):
                    continue
                for target in seg_target.get(item.get("segment_id")) or []:
                    meta[target]["music_section"] = str(section.get("id"))
    elif route == "drama":
        plan = _json_doc(root, "task/drama/drama-plan.json") or {}
        index = 0
        for scene_no, scene in enumerate(plan.get("scenes") or [], 1):
            if not isinstance(scene, dict):
                continue
            scene_chars = set()
            for key in ("characters", "character_ids", "cast"):
                scene_chars.update(_as_text_set(scene.get(key)))
            for job in scene.get("jobs") or []:
                index += 1
                target = target_for_index(index)
                if target is None or not isinstance(job, dict):
                    continue
                meta[target]["id"] = str(job.get("job_id") or meta[target]["id"])
                meta[target]["scene"] = str(scene_no)
                meta[target]["shots"].update(_as_text_set(job.get("shot_refs")))
                meta[target]["lines"].update(_as_text_set(job.get("line_ids")))
                meta[target]["subjects"].update(scene_chars)
                for key in ("characters", "character_ids", "cast"):
                    meta[target]["subjects"].update(_as_text_set(job.get(key)))

    edges = {name: {} for name in ordered}

    def add(left, right, kind, detail):
        if left == right or left not in edges or right not in edges:
            return
        key = (right, kind)
        edges[left].setdefault(key, {"target": left, "context": right, "kind": kind, "detail": detail})

    # Ordered boundaries: explicit previous_job wins, otherwise index adjacency.
    for i, name in enumerate(ordered):
        prev_name = ordered[i - 1] if i > 0 else None
        next_name = ordered[i + 1] if i + 1 < len(ordered) else None
        if prev_name:
            add(prev_name, name, "adjacent", f"{meta[prev_name]['id']} -> {meta[name]['id']} boundary")
            add(name, prev_name, "adjacent", f"{meta[prev_name]['id']} -> {meta[name]['id']} boundary")
        if next_name:
            add(name, next_name, "adjacent", f"{meta[name]['id']} -> {meta[next_name]['id']} boundary")
            add(next_name, name, "adjacent", f"{meta[name]['id']} -> {meta[next_name]['id']} boundary")
    if route == "dance":
        by_id = {meta[name]["id"]: name for name in ordered}
        for name in ordered:
            prev_id = meta[name].get("explicit_previous")
            if prev_id and prev_id in by_id and by_id[prev_id] != name:
                prev_name = by_id[prev_id]
                add(name, prev_name, "adjacent", f"{prev_id} -> {meta[name]['id']} boundary")
                add(prev_name, name, "adjacent", f"{prev_id} -> {meta[name]['id']} boundary")

    def shared_nearest(kind, attr):
        groups = {}
        for name in ordered:
            for value in sorted(meta[name].get(attr) or []):
                if value:
                    groups.setdefault(value, []).append(name)
        for value, members in groups.items():
            if len(members) < 2:
                continue
            for pos, name in enumerate(members):
                before = members[pos - 1] if pos > 0 else None
                after = members[pos + 1] if pos + 1 < len(members) else None
                for other in (before, after):
                    if other:
                        detail = f"{kind}:{value}"
                        add(name, other, kind, detail)
                        add(other, name, kind, detail)

    for name in ordered:
        if meta[name].get("music_section") is not None:
            meta[name]["_music"] = {meta[name]["music_section"]}
        if meta[name].get("scene") is not None:
            meta[name]["_scene"] = {meta[name]["scene"]}
    shared_nearest("motion_motif", "motion")
    shared_nearest("character", "subjects")
    shared_nearest("music_section", "_music")
    shared_nearest("scene_continuity", "_scene")
    shared_nearest("shot_continuity", "shots")
    shared_nearest("line_continuity", "lines")
    result = {}
    for name in ordered:
        rows = list(edges[name].values())
        rows.sort(key=lambda row: (_sequence_key(row["context"]), row["kind"], row["detail"]))
        result[name] = rows
    return result


def _handoffs_for(graph, required, context):
    allowed = set(required) | set(context)
    rows = {}
    for target in sorted(required, key=_sequence_key):
        for edge in graph.get(target, []):
            if edge["context"] not in allowed:
                continue
            item = {"target": target, "context": edge["context"],
                    "kind": edge["kind"], "detail": edge["detail"]}
            rows[(target, edge["context"], edge["kind"], edge["detail"])] = item
    return sorted(rows.values(), key=lambda row: (
        _sequence_key(row["target"]), _sequence_key(row["context"]), row["kind"], row["detail"]))


def evaluate_evidence(root, route, basis):
    """Verify immutable review call records; keep only still-valid coverage.

    Records are either host-signed (assurance VERIFIED) or host-relayed under the
    native policy (assurance HOST_RECORDED: hash only detects accidental edits, not
    reviewer identity).  Original requests/responses are never rewritten.  Old
    evidence for an unchanged target remains valid even after the overall prompt
    digest changes.
    """
    import review_receipt as rr
    root = Path(root).resolve()
    records = rr.read_evidence_records(root)
    # Stable chronological order: a newer valid signed call owns a target when
    # two signed calls both cover it (re-review without intervening change).
    records = sorted(records, key=lambda row: (
        str(row.get("recorded_at") or "") if isinstance(row, dict) else "",
        str(row.get("call_id") or "") if isinstance(row, dict) else ""))
    targets = dict(basis.get("review_targets") or {})
    comp = basis.get("basis_components") or {}
    design = comp.get("design_sha256")
    policy = comp.get("review_policy_sha256")
    state = {"records": len(records), "verified_calls": [], "coverage": {},
             "tampered": [], "unverified": [], "historical_bases": set(), "errors": []}
    seen_call_ids = set()
    for record in records:
        if not isinstance(record, dict) or record.get("_invalid"):
            state["tampered"].append({"call_id": None, "reason": "evidence record file unreadable or malformed"})
            state["errors"].append(issue("EVIDENCE_TAMPERED", "独立审核证据文件损坏或被改写"))
            continue
        request = record.get("request")
        response = record.get("response")
        if not isinstance(request, dict) or not isinstance(response, dict):
            state["tampered"].append({"call_id": record.get("call_id"), "reason": "request/response missing"})
            state["errors"].append(issue("EVIDENCE_TAMPERED", "独立审核证据缺少原始请求或返回内容"))
            continue
        if request.get("route") != route:
            continue
        call_id = record.get("call_id") or request.get("call_id")
        if isinstance(call_id, str) and call_id:
            if call_id in seen_call_ids:
                state["tampered"].append({"call_id": call_id, "reason": "duplicate call_id evidence record"})
                state["errors"].append(issue("EVIDENCE_TAMPERED", f"独立审核调用证据重复: {call_id}"))
                continue
            seen_call_ids.add(call_id)
        host_state = rr.evidence_state(record)
        if host_state in ("NO_KEY", "NO_SIGNATURE", "NO_VERIFIER"):
            state["unverified"].append({"call_id": call_id, "state": host_state})
            continue
        if host_state not in ("VERIFIED", "HOST_RECORDED"):
            state["tampered"].append({"call_id": call_id, "state": host_state})
            state["errors"].append(issue("EVIDENCE_TAMPERED", f"独立审核记录损坏或签名无效: {call_id}"))
            continue
        try:
            if not request.get("call_id") or (record.get("call_id") not in (None, request.get("call_id"))):
                raise ValueError("call_id mismatch")
            if not isinstance(response.get("g2_coverage"), list) or \
                    len(set(response["g2_coverage"])) != len(response["g2_coverage"]) or \
                    not all(isinstance(p, str) for p in response["g2_coverage"]):
                raise ValueError("invalid g2_coverage")
            if not isinstance(response.get("g2"), str) or not response["g2"].strip():
                raise ValueError("missing g2 evidence")
            if not isinstance(response.get("g3"), str) or not response["g3"].strip():
                raise ValueError("missing g3 evidence")
            request_targets = request.get("review_targets")
            request_prompts = request.get("prompts")
            if not isinstance(request_targets, dict) or not isinstance(request_prompts, dict):
                raise ValueError("request targets missing")
            if set(request_targets) != set(request_prompts):
                raise ValueError("request targets and prompt bodies differ")
            covered = set(response["g2_coverage"])
            if not covered <= set(request_prompts):
                raise ValueError("coverage includes paths not present in the signed request")
            per_target_status = None
            if "g2_targets" in response:
                per_target_status = response.get("g2_targets")
                if not isinstance(per_target_status, dict) or set(per_target_status) != covered or any(
                        value not in ("PASS", "FIX", "BLOCK") for value in per_target_status.values()):
                    raise ValueError("g2_targets must map every covered path to PASS/FIX/BLOCK")
                if response.get("g2_status") == "PASS" and any(
                        value != "PASS" for value in per_target_status.values()):
                    raise ValueError("G2 PASS conflicts with a non-PASS target verdict")
            if response.get("g2_status") == "PASS" and covered != set(request_prompts):
                raise ValueError("G2 PASS does not cover the signed request targets")
            for path in covered:
                if path in targets and request_targets.get(path) == targets.get(path) and path.endswith(".md"):
                    current_body = _prompt_bodies(root, {path: targets[path]})[path]
                    if request_prompts.get(path) != current_body:
                        raise ValueError("signed prompt body differs from current prompt: " + path)
            role = request.get("role")
            per_target_deps = None
            if role == REQUEST_ROLE:
                if request.get("review_mode") not in REVIEW_MODES:
                    raise ValueError("invalid review_mode")
                context_prompts = request.get("context_prompts")
                if not isinstance(context_prompts, dict) or \
                        set(context_prompts) & set(request_prompts):
                    raise ValueError("invalid context_prompts")
                rule_map = request.get("target_rules_sha256")
                if not isinstance(rule_map, dict) or set(rule_map) != set(request_targets):
                    raise ValueError("target_rules_sha256 does not cover request targets")
                dep_map = request.get("target_dependencies_sha256")
                if isinstance(dep_map, dict):
                    if set(dep_map) != set(request_targets):
                        raise ValueError("target_dependencies_sha256 does not cover request targets")
                    per_target_deps = dep_map
                design_ok = request.get("review_policy_sha256") == policy
                if per_target_deps is None:
                    design_ok = design_ok and request.get("design_sha256") == design
            elif role == LEGACY_REQUEST_ROLE:
                design_ok = request.get("basis_sha256") == basis.get("basis_sha256") and \
                    request.get("prompt_sha256") == basis.get("prompt_sha256")
                rule_map = None
            else:
                raise ValueError("unsupported request role")
        except (TypeError, ValueError, KeyError, AttributeError) as exc:
            state["tampered"].append({"call_id": call_id, "reason": str(exc)})
            state["errors"].append(issue("EVIDENCE_INVALID", f"独立审核证据结构无效: {call_id}: {exc}"))
            continue
        valid_targets = []
        current_target_deps = basis.get("target_dependencies") or {}
        if design_ok:
            for path in sorted(covered, key=_sequence_key):
                passed = (per_target_status.get(path) == "PASS" if per_target_status is not None
                          else response.get("g2_status") == "PASS")
                if not passed:
                    continue
                if path not in targets:
                    continue
                if request["review_targets"].get(path) != targets[path]:
                    continue
                if per_target_deps is not None and per_target_deps.get(path) != current_target_deps.get(path):
                    continue
                if rule_map is not None:
                    rule_digest = target_review_rule_sha256(route, target_focus(basis, route, path))
                    if rule_map.get(path) != rule_digest:
                        continue
                valid_targets.append(path)
                state["coverage"][path] = {
                    "call_id": call_id, "basis_sha256": request.get("basis_sha256"),
                    "hash": targets[path],
                }
        state["verified_calls"].append({
            "call_id": call_id, "role": role, "assurance": host_state, "review_mode": request.get("review_mode"),
            "basis_sha256": request.get("basis_sha256"),
            "g2_status": response.get("g2_status"), "g3_status": response.get("g3_status"),
            "valid_targets": valid_targets, "request": request, "response": response,
        })
        # A current target belongs to exactly one still-valid call (the newest one).
    # Historical batches rendered from valid_targets stay disjoint and sum to the
    # full current audit set without duplicating a path across batches.
    winner = {}
    for call_row in state["verified_calls"]:
        for path in call_row["valid_targets"]:
            winner[path] = call_row["call_id"]
    coverage = {}
    for call_row in state["verified_calls"]:
        call_row["valid_targets"] = [
            p for p in call_row["valid_targets"] if winner.get(p) == call_row["call_id"]]
        for path in call_row["valid_targets"]:
            coverage[path] = {
                "call_id": call_row["call_id"],
                "basis_sha256": call_row.get("basis_sha256"),
                "hash": targets[path],
            }
        if call_row["valid_targets"] and isinstance(call_row.get("basis_sha256"), str):
            state["historical_bases"].add(call_row["basis_sha256"])
    state["coverage"] = coverage
    state["historical_bases"] = sorted(state["historical_bases"])
    return state


def combined_audit_status(root, route, basis, evidence=None):
    evidence = evidence if evidence is not None else evaluate_evidence(root, route, basis)
    targets = dict(basis.get("review_targets") or {})
    missing = [name for name in sorted(set(targets) - set(evidence["coverage"]), key=_sequence_key)]
    errors = list(evidence["errors"])
    if missing:
        errors.append(issue("INCREMENTAL_INCOMPLETE",
                            "独立审核证据未覆盖全部当前目标: " + ", ".join(missing)))
    return {"records": evidence["records"], "verified_calls": evidence["verified_calls"],
            "coverage": evidence["coverage"], "missing": missing,
            "assurance": sorted({row.get("assurance") for row in evidence["verified_calls"]
                                 if row.get("valid_targets") and row.get("assurance")}),
            "tampered": evidence["tampered"], "unverified": evidence["unverified"],
            "historical_bases": evidence["historical_bases"], "errors": errors,
            "complete": bool(targets) and not missing and not evidence["errors"]}


def review_scope(root, basis, route, *, evidence=None):
    """Deterministically decide first-review vs minimal incremental scope."""
    root = Path(root).resolve()
    targets = dict(basis.get("review_targets") or {})
    ordered = sorted(targets, key=_sequence_key)
    if not targets:
        return {"status": "NO_TARGETS", "review_mode": "covered", "required": [],
                "context": [], "affected_handoffs": [], "coverage": {}, "evidence": evidence or {},
                "g1_required": False, "g2_required": False, "g3_required": False}
    if route not in INDEPENDENT_VIDEO_ROUTES:
        return {"status": "REVIEW_REQUIRED", "review_mode": "full", "required": ordered,
                "context": [], "affected_handoffs": [], "coverage": {}, "evidence": evidence or {},
                "g1_required": True, "g2_required": True, "g3_required": True}
    ev = evidence if evidence is not None else evaluate_evidence(root, route, basis)
    stale = [name for name in ordered if name not in ev["coverage"]]
    if not stale:
        return {"status": "COVERED", "review_mode": "covered", "required": [],
                "context": [], "affected_handoffs": [], "coverage": ev["coverage"], "evidence": ev,
                "g1_required": False, "g2_required": False, "g3_required": False}
    if not ev["coverage"]:
        return {"status": "REVIEW_REQUIRED", "review_mode": "full", "required": ordered,
                "context": [], "affected_handoffs": [], "coverage": {}, "evidence": ev,
                "g1_required": True, "g2_required": True, "g3_required": True}
    graph = _dependency_graph(root, route, targets, ordered)
    required = set(stale)
    context = set()
    for target in stale:
        for edge in graph.get(target, []):
            other = edge["context"]
            if other in targets and other not in required:
                context.add(other)
    handoffs = _handoffs_for(graph, required, context)
    return {"status": "REVIEW_REQUIRED", "review_mode": "incremental",
            "required": stale, "context": sorted(context, key=_sequence_key),
            "affected_handoffs": handoffs, "coverage": ev["coverage"], "evidence": ev,
            "g1_required": False, "g2_required": True, "g3_required": True}


def _artistic_text(value):
    if isinstance(value, dict):
        return {k: _artistic_text(v) for k, v in value.items()
                if k not in ("file", "path", "url", "assets", "references", "shot_groups")}
    if isinstance(value, list):
        return [_artistic_text(v) for v in value]
    if isinstance(value, str) and re.search(r"(?i)(?:data:image/|https?://|\.(?:png|jpe?g|webp|gif|bmp)\b)", value):
        return "[素材路径省略]"
    return value


def _artistic_brief(basis, route):
    intent = (basis.get("director_intent") or {}).get("intent") or {}
    brief = {k: intent[k] for k in ("creative_goal", "style_brief", "rhythm",
                                     "creative_priorities", "scoped_exceptions")
             if intent.get(k)}
    if route == "dance":
        policy = ((basis.get("dance_review") or {}).get("singing") or {}).get("policy")
        if policy in ("none", "selected", "full"):
            brief["singing"] = policy
    return _artistic_text(brief)


def _design_slices(root, route, targets, required):
    """Deterministically extract per-target director design slices from existing masters.

    The reviewer cannot judge design quality or alignment from a design hash.  These
    slices are read-only projections of the authoritative plan/storyboard already
    bound into audit-basis; no new design file or AI-written summary is created.
    """
    root = Path(root).resolve()
    ordered = sorted(targets, key=_sequence_key)
    wanted = set(required)
    result = {}
    if route == "drama":
        plan = _json_doc(root, "task/drama/drama-plan.json") or {}
        index = 0
        for scene in plan.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            beats = {str(b.get("beat_id")): b for b in scene.get("beats") or []
                     if isinstance(b, dict) and b.get("beat_id")}
            shots = {str(s.get("shot_id")): s for s in scene.get("shots") or []
                     if isinstance(s, dict) and s.get("shot_id")}
            for job in scene.get("jobs") or []:
                if not isinstance(job, dict):
                    continue
                target = ordered[index] if index < len(ordered) else None
                index += 1
                if target not in wanted:
                    continue
                slice_doc = {
                    "target": target,
                    "job_id": job.get("job_id"),
                    "scene_id": scene.get("scene_id"),
                    "scene_time_range": job.get("scene_time_range"),
                    "duration_seconds": job.get("duration_seconds"),
                    "h3_mode": job.get("h3_mode"),
                    "render_strategy": job.get("render_strategy"),
                    "continuity_mode": job.get("continuity_mode"),
                    "dramatic_change": scene.get("dramatic_change"),
                    "audience_state": scene.get("audience_state"),
                    "starting_state": scene.get("starting_state"),
                    "ending_state": scene.get("ending_state"),
                    "art_direction": scene.get("art_direction"),
                    "beats": [beats[str(ref)] for ref in job.get("beat_refs") or []
                              if str(ref) in beats],
                    "shots": [shots[str(ref)] for ref in job.get("shot_refs") or []
                              if str(ref) in shots],
                    "handoff_in": job.get("handoff_in"),
                    "handoff_out": job.get("handoff_out"),
                    "entry_preparation": job.get("entry_preparation"),
                    "reference_ids": job.get("reference_ids"),
                }
                result[target] = {k: _artistic_text(v) for k, v in slice_doc.items()
                                  if v not in (None, "", [], {})}
    elif route == "dance":
        storyboard = _json_doc(root, "task/storyboard.json") or {}
        composition = _json_doc(root, "task/dance-composition.json") or {}
        story_segments = [s for s in storyboard.get("segments") or [] if isinstance(s, dict)]
        comp_segments = [s for s in composition.get("segments") or [] if isinstance(s, dict)]
        for target in ordered:
            if target not in wanted:
                continue
            idx = _sequence_key(target)[0]
            slice_doc = {}
            if 1 <= idx <= len(story_segments):
                slice_doc["storyboard_segment"] = story_segments[idx - 1]
            if 1 <= idx <= len(comp_segments):
                slice_doc["dance_composition_segment"] = comp_segments[idx - 1]
            result[target] = _artistic_text(slice_doc)
    else:
        for rel, key in (("task/storyboard.json", "storyboard_segment"),
                         ("task/segment-plan.json", "segment_plan_entry")):
            doc = _json_doc(root, rel) or {}
            segments = [s for s in doc.get("segments") or [] if isinstance(s, dict)]
            for target in ordered:
                if target not in wanted:
                    continue
                idx = _sequence_key(target)[0]
                if 1 <= idx <= len(segments):
                    result.setdefault(target, {})[key] = _artistic_text(segments[idx - 1])
    return {target: result.get(target, {}) for target in ordered if target in wanted}


def _prompt_bodies(root, target_map):
    from h3_rules.prompt_contract import parse_prompt
    root = Path(root).resolve()
    prompts = {}
    for name, digest in sorted(target_map.items(), key=lambda pair: _sequence_key(pair[0])):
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
    return prompts


def art_request(root, basis, route, *, scope=None):
    """Independent readers only receive scoped authored text, brief and handoffs."""
    root = Path(root).resolve()
    targets = dict(basis["review_targets"])
    scope = scope if scope is not None else review_scope(root, basis, route)
    mode = scope["review_mode"]
    if mode == "covered":
        required, context = [], []
    elif mode == "full":
        required = sorted(targets, key=_sequence_key)
        context = []
    else:
        required = list(scope["required"])
        context = list(scope["context"])
    prompts = _prompt_bodies(root, {p: targets[p] for p in required if p.endswith(".md")})
    context_prompts = _prompt_bodies(root, {p: targets[p] for p in context if p.endswith(".md")})
    design_slices = _design_slices(root, route, targets, required)
    comp = basis.get("basis_components") or {}
    target_rules = {p: target_review_rule_sha256(route, target_focus(basis, route, p))
                    for p in required}
    handoffs = list(scope.get("affected_handoffs") or []) if mode == "incremental" else []
    return {"role": REQUEST_ROLE, "route": route, "review_mode": mode,
            "brief": _artistic_brief(basis, route),
            "design_slices": design_slices,
            "prompts": prompts, "context_prompts": context_prompts,
            "affected_handoffs": handoffs,
            "review_targets": {p: targets[p] for p in required},
            "prompt_sha256": basis["prompt_sha256"], "basis_sha256": basis["basis_sha256"],
            "design_sha256": comp.get("design_sha256"),
            "review_policy_sha256": comp.get("review_policy_sha256"),
            "target_rules_sha256": target_rules,
            "target_dependencies_sha256": {
                p: (basis.get("target_dependencies") or {}).get(p) for p in required
            },
            "instruction": _instruction_for(route, mode if mode in REVIEW_MODES else "full")}


def verify_packet(raw, basis, route, root, *, evidence=None, scope=None):
    """Validate a review packet against one deterministic scope contract.

    Incremental packets must carry exactly the scope's required targets, required
    context prompts and affected handoffs computed by review_scope() -- the same
    contract art_request() uses to build them -- not merely be self-consistent.
    """
    packet = json.loads(raw)
    if not isinstance(packet, dict):
        raise ValueError("invalid prompt review request")
    packet = dict(packet)
    packet.pop("call_id", None)
    current_fields = set(_REQUEST_FORMAT_CONTRACT["fields"])
    legacy_fields = current_fields - {"target_dependencies_sha256", "design_slices"}
    if set(packet) not in (current_fields, legacy_fields):
        raise ValueError("艺术审核请求字段集合不符合当前请求合同")
    if packet.get("role") != REQUEST_ROLE or packet.get("route") != route:
        raise ValueError("艺术审核请求角色或业务路线不一致")
    mode = packet.get("review_mode")
    if mode not in REVIEW_MODES:
        raise ValueError("艺术审核请求的 review_mode 无效")
    targets = dict(basis.get("review_targets") or {})
    comp = basis.get("basis_components") or {}
    current_match = (
        packet.get("basis_sha256") == basis.get("basis_sha256")
        and packet.get("prompt_sha256") == basis.get("prompt_sha256")
        and packet.get("design_sha256") == comp.get("design_sha256")
        and packet.get("review_policy_sha256") == comp.get("review_policy_sha256"))
    if not current_match:
        # A still-valid signed historical packet may reference an older overall
        # digest while every current target remains covered by per-target
        # dependency fingerprints.  Its signature/evidence was already checked.
        if evidence is not None:
            combined = combined_audit_status(root, route, basis, evidence)
            historical = any(row.get("request") == packet
                             for row in evidence.get("verified_calls") or [])
            if historical and combined.get("complete") and not evidence.get("tampered"):
                return True
        raise ValueError("艺术审核请求绑定的提示词或依据哈希已过期")
    request_targets = packet.get("review_targets")
    prompts = packet.get("prompts")
    context = packet.get("context_prompts")
    if not isinstance(request_targets, dict) or not request_targets or \
            not isinstance(prompts, dict) or not isinstance(context, dict):
        raise ValueError("艺术审核请求缺少 review_targets/prompts/context_prompts")
    if set(request_targets) != set(prompts):
        raise ValueError("prompts 必须与 review_targets 一一对应")
    if set(context) & set(prompts) or any(p not in targets for p in set(context) | set(prompts)):
        raise ValueError("上下文提示词不得与复核目标重叠或越出当前目标")
    for p, digest in request_targets.items():
        if targets.get(p) != digest:
            raise ValueError("艺术审核请求目标哈希已过期: " + p)
    body_sources = {**prompts, **context}
    for p, body in body_sources.items():
        expected = _prompt_bodies(root, {p: targets[p]})[p]
        if body != expected:
            raise ValueError("艺术审核请求正文与当前提示词不一致: " + p)
    if mode == "full":
        if set(request_targets) != set(targets) or context:
            raise ValueError("首审必须覆盖全部当前目标且不得夹带增量上下文")
        if packet.get("affected_handoffs") != []:
            raise ValueError("首审请求的 affected_handoffs 必须为空")
    else:
        handoffs = packet.get("affected_handoffs")
        if not isinstance(handoffs, list):
            raise ValueError("incremental 请求缺少 affected_handoffs 列表")
        scope = scope if scope is not None else review_scope(root, basis, route, evidence=evidence)
        if scope["status"] == "REVIEW_REQUIRED" and scope["review_mode"] == "full":
            raise ValueError("存在全局变更或尚无有效审核证据，必须首审全片")
        if scope["review_mode"] == "incremental":
            missing = set(scope["required"]) - set(request_targets)
            if missing:
                raise ValueError("增量请求遗漏必要复审目标: " + ", ".join(sorted(missing)))
            omitted_context = set(scope["context"]) - set(context) - set(request_targets)
            if omitted_context:
                raise ValueError("增量请求遗漏必要关联上下文: " + ", ".join(sorted(omitted_context)))
            outside = ((set(request_targets) | set(context))
                       - set(scope["required"]) - set(scope["context"]))
            if outside:
                raise ValueError("增量请求超出当前审核范围: " + ", ".join(sorted(outside)))
            expected_handoffs = list(scope["affected_handoffs"])
        else:
            graph = _dependency_graph(root, route, targets, sorted(targets, key=_sequence_key))
            expected_handoffs = _handoffs_for(graph, set(request_targets), set(context))
        if handoffs != expected_handoffs:
            raise ValueError("affected_handoffs 与当前依赖范围不一致")
    tr = packet.get("target_rules_sha256")
    if not isinstance(tr, dict) or set(tr) != set(request_targets):
        raise ValueError("target_rules_sha256 必须覆盖本轮全部复核目标")
    for p, digest in tr.items():
        if digest != target_review_rule_sha256(route, target_focus(basis, route, p)):
            raise ValueError("审核规则指纹已过期: " + p)
    if "target_dependencies_sha256" in packet:
        td = packet.get("target_dependencies_sha256")
        if not isinstance(td, dict) or set(td) != set(request_targets):
            raise ValueError("target_dependencies_sha256 必须覆盖本轮全部复核目标")
        deps_now = basis.get("target_dependencies") or {}
        for p, digest in td.items():
            if digest != deps_now.get(p):
                raise ValueError("目标设计依赖指纹已过期: " + p)
    if packet.get("brief") != _artistic_brief(basis, route):
        raise ValueError("艺术审核请求 brief 与当前导演意图不一致")
    design_slices = packet.get("design_slices")
    if not isinstance(design_slices, dict) or set(design_slices) != set(request_targets):
        raise ValueError("design_slices 必须与 review_targets 一一对应")
    if design_slices != _design_slices(root, route, targets, list(request_targets)):
        raise ValueError("艺术审核请求的设计切片与当前母稿不一致")
    if packet.get("instruction") != _instruction_for(route, mode):
        raise ValueError("艺术审核请求 instruction 与当前审核模式不一致")
    return True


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
    import dance_jobs
    import dance_singing
    from h3_rules.prompt_contract import parse_prompt
    try:
        jobs = dance_jobs.jobs_for_storyboard(plan) if plan else []
    except dance_jobs.DanceJobsError:
        jobs = []
    shots = [{"job_id": job["id"], "shot_id": shot.get("id"),
              "prompt": job["prompt_file"],
              "motion_refs": shot.get("motion_refs", []),
              "focus": (["phrase" if shot.get("motion_refs") else "insert"]
                        + [key for eid, key in (("L2.dance_vfx", "vfx"), ("L2.high_speed_camera", "speed"))
                           if eid in (shot.get("knowledge_refs") or [])])}
             for job in jobs
             for shot in job.get("shots", [])]
    bodies = {}
    jobs_by_seg = {}
    for job in jobs:
        jobs_by_seg.setdefault(job["segment_index"], []).append(job)
    for n, _seg in enumerate(plan.get("segments", []), 1):
        parts = []
        for job in jobs_by_seg.get(n, []):
            source = root / job["prompt_file"]
            if not source.resolve().is_relative_to(root):
                raise ValueError("dance prompt escapes project")
            if source.is_file():
                parts.append(parse_prompt(source.read_text(encoding="utf-8-sig")).body)
        if parts:
            bodies[n] = "\n".join(parts)
    singing = dance_singing.project(root, plan, bodies)
    affected = {(c["segment"], i) for c in singing.get("cues", []) for i in c["overlaps"] + [c["shot"]]}
    seg_positions = {seg["id"]: {shot["id"]: i for i, shot in enumerate(seg.get("shots", []), 1)}
                     for seg in plan.get("segments", [])}
    job_segment = {job["id"]: job["segment_id"] for job in jobs}
    for row in shots:
        seg_id = job_segment.get(row["job_id"])
        pos = (seg_positions.get(seg_id) or {}).get(row["shot_id"])
        if (seg_id, pos) in affected:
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


def video_section_errors(parts, root, route, *, basis_sha256=None, historical_bases=None):
    if not parts:
        return [issue("SECTION_ORDER", "G1/G2/G3 must each occur once in order")]
    errors = []
    for label in ("G1", "G3"):
        if not prose_present(parts[label]):
            errors.append(issue(label + "_EMPTY", label + " has no review evidence"))
    if route in ("dance", "drama", "motion_transfer"):
        try:
            errors += coverage_errors(parts["G2"], targets(root, route), basis_sha256,
                                      historical_bases=historical_bases)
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


def _prune_audit_backups(path: Path, keep: int = 3) -> None:
    """Keep only the newest few content-addressed audit backups."""
    backups = []
    for p in path.parent.glob(path.stem + ".*.bak"):
        try:
            backups.append((p.stat().st_mtime, p))
        except OSError:
            continue
    for _, old in sorted(backups, key=lambda item: item[0], reverse=True)[keep:]:
        try:
            old.unlink()
        except OSError:
            pass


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
        # 只有新文件已原子落位后才清理旧备份，避免写失败时先丢恢复材料。
        _prune_audit_backups(path)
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
    runtime_paths.atomic_write_if_changed(path, content)
    return {"created": True, "path": AUDIT_REL, "batch": batch,
            "note": "初始化仅生成技术外壳（路径、哈希、批次范围）；评审方式/调用证据/结论须实际审核后由 AI 填写。"}


def migration_decision(root, basis, *, evidence=None) -> dict:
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

    head_fields = prompt_contract.parse_audit_fields(head)

    def head_value(label):
        return head_fields.get(label)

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
                verify_packet(cur_raw, basis, basis["route"], root, evidence=evidence)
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


def sync_pending(root, basis, *, create_missing: bool = True, evidence=None):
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
    pre_migration = migration_decision(root, basis, evidence=evidence) if path.is_file() else {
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

    head_fields = prompt_contract.parse_audit_fields(head)

    def head_value(label):
        return head_fields.get(label)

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
    historical_bases, valid_coverage = set(), set()
    ev = None
    if basis.get("route") in INDEPENDENT_VIDEO_ROUTES and not design:
        try:
            ev = evidence if evidence is not None else evaluate_evidence(root, basis["route"], basis)
            historical_bases = set(ev.get("historical_bases") or ())
            valid_coverage = set(ev.get("coverage") or ())
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            historical_bases, valid_coverage = set(), set()
    mechanical_migrations = []
    # Mechanical request-pointer migration: only when the rebuilt packet verifies
    # against the current basis.  This never restores a semantic verdict.
    req_path = root / "task/prompt-review-request.md"
    if req_path.is_file() and basis.get("route") in INDEPENDENT_VIDEO_ROUTES and old_request_hash:
        req_raw = req_path.read_bytes()
        cur_req_hash = hashlib.sha256(req_raw).hexdigest()
        if old_request_hash != cur_req_hash:
            try:
                verify_packet(req_raw, basis, basis["route"], root, evidence=ev)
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
        if (not design and basis.get("route") in INDEPENDENT_VIDEO_ROUTES
                and row.get("basis_sha256") != basis["basis_sha256"]
                and row.get("basis_sha256") in historical_bases
                and files == current and set(files) <= valid_coverage):
            # Unchanged targets stay covered by an older verified signed call;
            # keep the original signed batch basis instead of rewriting its fact.
            return m[0]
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
