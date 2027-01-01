"""Review coverage only: no semantic proxy and no proof of cognition."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from h3_rules import prompt_contract
from prompt_master import job_bindings
import runtime_paths

INDEPENDENT_VIDEO_ROUTES = frozenset({"dance", "drama"})
REQUEST_ROLE = "prompt_art_review/v2"
LEGACY_REQUEST_ROLE = "prompt_art_review/v1"
EVIDENCE_DIR_REL = "task/reviews/prompt-review-calls"


def target_paths(root, route):
    """Enumerate local review targets without reading each prompt twice at execution."""
    root = Path(root).resolve()
    if route not in ("dance", "drama", "motion_transfer", "galgame"):
        raise ValueError("unknown review route: " + str(route))
    patterns = ("scene*.md",) if route == "galgame" else ("seg*.md", "job*.md")
    paths = [p for pattern in patterns for p in (root / "prompts").glob(pattern) if p.is_file()]
    if route in ("drama", "dance"):
        paths.extend(root / rel for _, rel in job_bindings(root, route) if (root / rel).is_file())
    if route == "galgame":
        paths += [p for p in (root / "task/galgame/story-master.json", root / "task/galgame/assets.json",
                              root / "game/script.rpy") if p.is_file()]
    result = {}
    for path in sorted(set(paths)):
        if not path.resolve().is_relative_to(root):
            raise ValueError("review target escapes project: " + str(path))
        result[path.relative_to(root).as_posix()] = path
    return result


def targets(root, route):
    result = {}
    for rel, path in target_paths(root, route).items():
        blob = path.read_bytes().replace(b"\r\n", b"\n")
        if path.suffix.lower() == ".json":
            try:
                blob = json.dumps(json.loads(blob), ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":")).encode("utf-8")
            except (ValueError, TypeError):
                pass
        result[rel] = hashlib.sha256(blob).hexdigest()
    return result


def issue(code, reason):
    return {"code": "E_PROMPT_AUDIT_" + code, "reason": reason}


# Art standards and route lenses live in core/quality/art-director-review.md and
# core/quality/art-review-data.json. Python only loads them and compiles the
# machine transport envelope; it does not author aesthetic rules
# (see REVIEW_POLICY.md).
_REPO = Path(__file__).resolve().parents[1]
_REVIEW_DATA = json.loads(
    (_REPO / "core/quality/art-review-data.json").read_text(encoding="utf-8"))
_ART_PROTOCOL = _REPO / "core/quality/art-director-review.md"
_QUESTIONS = _REVIEW_DATA["questions"]


def shot_direction(route):
    """One set of artistic questions for design, writing and text review."""
    key = "video" if route in ("dance", "drama", "motion_transfer") else route
    return dict(_REVIEW_DATA["shot_direction"].get(key, {}))


_ROUTE_LENSES = {**_REVIEW_DATA["lenses"],
                 "galgame": "\n".join(_REVIEW_DATA["route_questions"]["galgame"])}
ART_LENS = {route: lens + "\n只核对与本镜有关的关系，不按措辞打分。\n"
            + "\n".join(shot_direction(route).values()) for route, lens in _ROUTE_LENSES.items()}
_INCREMENTAL_NOTE = _REVIEW_DATA["scope_notes"]["incremental"]
_G3_DRAMA = _REVIEW_DATA["g3"]["drama"]
_G3_OTHER = _REVIEW_DATA["g3"]["other"]
_G3_RULE = _G3_DRAMA + _G3_OTHER
_SHOT_REVIEW = _REVIEW_DATA["shot_review"]


def _protocol_text() -> str:
    return _ART_PROTOCOL.read_text(encoding="utf-8").strip()


def _protocol_sha256() -> str:
    return hashlib.sha256(_protocol_text().encode("utf-8")).hexdigest()
REVIEW_MODES = ("full", "incremental")
_REQUEST_FORMAT_CONTRACT = {
    "role": REQUEST_ROLE,
    "serialization": "json-object",
    "fields": ("role", "route", "review_mode", "brief", "shared_design", "design_slices", "prompts",
               "context_prompts", "affected_handoffs", "review_targets", "prompt_sha256",
               "basis_sha256", "design_sha256", "review_policy_sha256", "target_rules_sha256",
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
        "protocol_sha256": _protocol_sha256(),
        "incremental_note": _INCREMENTAL_NOTE,
        "g3_rule": _G3_RULE,
        "output_contract": _REVIEW_DATA["output_contract"],
        "questions": questions,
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
    return (_protocol_text()
            + "\n\n## 本路线评价重点\n" + ART_LENS[route]
            + "\n\n## 机器传输接口\n" + _REVIEW_DATA["output_contract"]["full"])


def _instruction_for(route, mode):
    base = _instruction(route)
    return base if mode == "full" else base + "\n\n" + _INCREMENTAL_NOTE


def batch_instruction(route):
    """Structured G2-only request instruction; never derived by splitting prose."""
    return (_protocol_text()
            + "\n\n## 本路线评价重点\n" + ART_LENS[route]
            + "\n\n## 机器传输接口\n" + _REVIEW_DATA["output_contract"]["batch"])


def _sequence_key(value):
    match = re.search(r"(\d+)(?:-j(\d+))?\.md$", str(value))
    return (int(match[1]) if match else 10 ** 9, int(match[2] or 0) if match else 0, str(value))


def transfer_prompt_bindings(plan):
    """Editorial order comes from the transfer master, including reordered prompt files."""
    for i, segment in enumerate(plan.get("segments", []), 1):
        yield segment, str(segment.get("prompt_file") or f"prompts/seg{i:02d}.md").replace("\\", "/")


def _review_order(root, route, targets):
    if route == "motion_transfer":
        plan = _json_doc(root, "master/transfer-plan.json")
        if plan:
            names = [name for _, name in transfer_prompt_bindings(plan)]
            if len(set(names)) != len(names) or set(names) != set(targets):
                raise ValueError("master/transfer-plan.json 与实际提示词集合不一致，请核对 prompt_file")
            return names
    if route in ("drama", "dance"):
        declared = [rel for _, rel in job_bindings(root, route) if rel in targets]
        return declared + sorted(set(targets).difference(declared), key=_sequence_key)
    return sorted(targets, key=_sequence_key)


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
    seq = {name: index for index, name in enumerate(ordered, 1)}
    meta = {name: {"index": seq[name], "id": Path(name).stem, "motion": set(),
                   "subjects": set(), "music_section": None, "scene": None,
                   "shots": set(), "lines": set()} for name in ordered}

    if route == "dance":
        storyboard = _json_doc(root, "task/storyboard.json") or {}
        try:
            import dance_jobs
            jobs = dance_jobs.jobs_for_storyboard(storyboard) if storyboard else []
        except Exception:
            jobs = []
        seg_target = {}
        for job in jobs:
            target = job["prompt_file"]
            if target not in meta:
                continue
            job_id = str(job.get("id") or meta[target]["id"])
            seg_id = str(job.get("segment_id") or job_id)
            meta[target]["id"] = job_id
            seg_target.setdefault(seg_id, []).append(target)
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
        manuscript = Path(root).resolve() / "task/director-manuscript.md"
        composition = ({} if manuscript.is_file()
                       else _json_doc(root, "task/dance-composition.json")) or {}
        for target, design in dance_jobs.design_by_prompt(jobs, composition).items():
            if target not in meta:
                continue
            segment = design.get("dance_composition_segment") or {}
            meta[target]["motion"].update(_as_text_set([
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
        from drama_binding import job_prompt_rel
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
                if not isinstance(job, dict):
                    continue
                target = job_prompt_rel(job, index)
                if target not in meta:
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
    if not targets:
        return {"status": "NO_TARGETS", "review_mode": "covered", "required": [],
                "context": [], "affected_handoffs": [], "coverage": {}, "evidence": evidence or {},
                "g1_required": False, "g2_required": False, "g3_required": False}
    ordered = _review_order(root, route, targets)
    if route not in INDEPENDENT_VIDEO_ROUTES:
        return {"status": "REVIEW_REQUIRED", "review_mode": "full", "required": ordered,
                "context": [], "affected_handoffs": [], "coverage": {}, "evidence": evidence or {},
                "g1_required": False, "g2_required": True, "g3_required": True}
    ev = evidence if evidence is not None else evaluate_evidence(root, route, basis)
    stale = [name for name in ordered if name not in ev["coverage"]]
    if not stale:
        return {"status": "COVERED", "review_mode": "covered", "required": [],
                "context": [], "affected_handoffs": [], "coverage": ev["coverage"], "evidence": ev,
                "g1_required": False, "g2_required": False, "g3_required": False}
    if not ev["coverage"]:
        return {"status": "REVIEW_REQUIRED", "review_mode": "full", "required": ordered,
                "context": [], "affected_handoffs": [], "coverage": {}, "evidence": ev,
                "g1_required": False, "g2_required": True, "g3_required": True}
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
            "required": stale, "context": [p for p in ordered if p in context],
            "affected_handoffs": handoffs, "coverage": ev["coverage"], "evidence": ev,
            "g1_required": False, "g2_required": True, "g3_required": True}


def _artistic_text(value, parent=None):
    if isinstance(value, dict):
        # These two storyboard fields are physical trajectories, not asset locations.
        return {k: _artistic_text(v, k) for k, v in value.items()
                if k not in ("file", "url", "assets", "references", "shot_groups")
                and (k != "path" or (parent in ("camera", "dancer_space") and isinstance(v, str)))}
    if isinstance(value, list):
        return [_artistic_text(v, parent) for v in value]
    if isinstance(value, str) and re.search(r"(?i)(?:data:image/|https?://|\.(?:png|jpe?g|webp|gif|bmp)\b)", value):
        return "[素材路径省略]"
    return value


def _artistic_brief(basis, route):
    intent = (basis.get("director_intent") or {}).get("intent") or {}
    brief = {k: intent[k] for k in ("creative_goal", "style_brief", "rhythm",
                                     "creative_priorities", "scoped_exceptions")
             if intent.get(k)}
    if route == "dance":
        brief.update({k: intent[k] for k in ("creative_mode", "dance_intent") if intent.get(k)})
        policy = ((basis.get("dance_review") or {}).get("singing") or {}).get("policy")
        if policy in ("none", "selected", "full"):
            brief["singing"] = policy
    return _artistic_text(brief)


def _drama_design_items(plan):
    """Ordered per-Job execution design slices for drama.

    Review requests keep timing, blocking state and execution contracts, not
    the full authored scene/job prose.  Dialogue lines and voice profiles are
    limited to the ids referenced by this Scene/Job.
    """
    scene_fields = ("scene_id", "episode_id", "continuity_track", "location_asset_id",
                    "scene_timeline", "blocking", "audio_direction")
    job_fields = ("job_id", "shot_refs", "scene_time_range", "duration_seconds",
                  "h3_mode", "continuity_mode", "continuity_anchor",
                  "entry_preparation", "reference_ids", "timeline",
                  "render_strategy", "window_plan")
    lines = {str(row["line_id"]): row for row in plan.get("dialogue_lines") or []
             if isinstance(row, dict) and row.get("line_id")}
    profiles = {str(row["voice_id"]): row for row in plan.get("voice_profiles") or []
                if isinstance(row, dict) and row.get("voice_id")}

    def strings(value):
        if isinstance(value, dict):
            for item in value.values():
                yield from strings(item)
        elif isinstance(value, list):
            for item in value:
                yield from strings(item)
        elif isinstance(value, str):
            yield value

    from drama_binding import job_prompt_rel
    index = 0
    for scene in plan.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        for job in scene.get("jobs") or []:
            if not isinstance(job, dict):
                continue
            scene_slice = {key: scene[key] for key in scene_fields if key in scene}
            job_slice = {key: job[key] for key in job_fields if key in job}
            tokens = set(strings(scene_slice)) | set(strings(job_slice))
            scene_lines = [lines[lid] for lid in sorted(lines) if lid in tokens]
            profile_ids = {str(row["voice_profile_id"]) for row in scene_lines
                           if row.get("voice_profile_id")}
            profile_ids.update(token for token in tokens if token in profiles)
            index += 1
            yield job_prompt_rel(job, index), {
                "scene": scene_slice,
                "job": job_slice,
                "dialogue_lines": scene_lines,
                "voice_profiles": [profiles[pid] for pid in sorted(profile_ids) if pid in profiles],
            }


def drama_local_design(plan):
    return [local for _, local in _drama_design_items(plan)]


def _drama_local_map(plan, targets):
    items = dict(_drama_design_items(plan))
    result = {}
    for target in targets:
        rel = target if target in items else f"prompts/{target}.md"
        if rel in items:
            result[target] = items[rel]
    return result


def _drama_shared_context(plan, targets, included):
    """Shared Scene/dialogue/voice/global design sent once per request, never per Job."""
    local_map = _drama_local_map(plan, targets)
    included = set(included)
    scenes, lines, profiles = {}, {}, {}
    for target in sorted(targets, key=_sequence_key):
        if target not in included:
            continue
        local = local_map.get(target) or {}
        scene = local.get("scene") or {}
        if scene:
            sid = str(scene.get("scene_id") or scene.get("id") or len(scenes) + 1)
            scenes[sid] = scene
        for line in local.get("dialogue_lines") or []:
            if line.get("line_id"):
                lines[str(line["line_id"])] = line
        for prof in local.get("voice_profiles") or []:
            if prof.get("voice_id"):
                profiles[str(prof["voice_id"])] = prof
    from drama_timeline import speech_window
    timing = {ev["line_id"]: speech_window(lines[ev["line_id"]], ev)
              for sc in scenes.values()
              for ev in (sc.get("scene_timeline") or {}).get("dialogue_events", [])
              if ev.get("line_id") in lines}
    plan_shared = {k: v for k, v in (plan or {}).items()
                   if k not in ("scenes", "dialogue_lines", "voice_profiles")}
    return _artistic_text({
        "plan": plan_shared,
        "scenes": scenes,
        "speech_windows": timing,
        "dialogue_lines": [lines[k] for k in sorted(lines)],
        "voice_profiles": [profiles[k] for k in sorted(profiles)],
    })


def dance_reference_resolution(root, jobs):
    """Resolve dance references with build's real resolver (preview, no writes)."""
    if not (root / "task/reference-map.json").exists():
        return {}, []
    import capability_decision
    import reading_receipt
    refs = _json_doc(root, "task/reference-map.json")
    if not isinstance(refs, dict):
        raise ValueError("无法读取 task/reference-map.json")
    engine = reading_receipt.locked_platform(root).get("engine")
    build = capability_decision._build_module()
    return build.resolve_reference_plan(refs, jobs, engine, {}, root, preview=True)


def dance_reference_slots(root, jobs):
    preview, errors = dance_reference_resolution(root, jobs)
    return preview.get("slots", {}), errors


def dance_reference_preview(root, jobs, *, resolved=None, errors=None):
    """Text-only authority by canonical prompt, with build's actual slot ordering."""
    if not (root / "task/reference-map.json").exists():
        return {}, []
    if resolved is None:
        resolved, errors = dance_reference_slots(root, jobs)
    fields = ("picture_label", "asset_id", "role", "controls", "preserve", "forbid",
              "authority_dimensions", "shot_id", "subject_binding", "temporal_role")
    return {job["prompt_file"]: [
        {**{k: row[k] for k in fields if row.get(k)},
         **({"asset_id": row["manifest_id"]} if row.get("manifest_id") else {})}
        for row in resolved.get(job["id"], [])] for job in jobs}, errors or []


def dance_timed_design(root, jobs, composition):
    import dance_jobs
    import dance_singing
    designs = dance_jobs.design_by_prompt(jobs, composition, timing=True)
    from audio_production import performance_events, performance_windows
    if events := performance_events(root, "dance"):
        # A writing query can supply only the current Job and its neighbours.
        full = dance_jobs.jobs_for_storyboard(_json_doc(root, "task/storyboard.json"))
        windows = performance_windows(events, ((job["id"], job["seconds"]) for job in full))
        for job in jobs:
            if local := windows[job["id"]]:
                designs[job["prompt_file"]]["performance_events"] = local
    cuts = (_json_doc(root, "task/cuts_manifest.json") or {}).get("segments") or []
    if cuts:
        analysis = _json_doc(root, "task/music-analysis.json") or {}
        sections = (analysis.get("full_analysis") or {}).get("section_readings") or []
        for job in jobs:
            if music := dance_singing.music_window(job, cuts, sections):
                designs[job["prompt_file"]]["music_window"] = music
    return designs


def dance_local_design(root, *, with_references=False):
    import dance_jobs
    storyboard = _json_doc(root, "task/storyboard.json")
    if not isinstance(storyboard, dict):
        return {}
    # director-manuscript.md + storyboard are sufficient. Legacy choreography JSON is
    # compatibility input only for projects without the manuscript.
    manuscript = Path(root).resolve() / "task/director-manuscript.md"
    composition = ({} if manuscript.is_file()
                   else _json_doc(root, "task/dance-composition.json"))
    composition = composition if isinstance(composition, dict) else {}
    try:
        jobs = dance_jobs.jobs_for_storyboard(storyboard)
    except dance_jobs.DanceJobsError:
        return {}
    designs = dance_timed_design(root, jobs, composition)
    import dance_reference_analysis as dra
    direction = dra.direction(root, jobs=jobs)
    for job in jobs:
        if job["id"] in direction["by_job"]:
            designs[job["prompt_file"]]["reference_direction"] = direction["by_job"][job["id"]]
    if with_references:
        import knowledge_architecture as ka
        for name, view in ka.dance_direction(root, jobs, range(len(jobs))).items():
            designs[name].update(view)
        slots, errors = dance_reference_preview(root, jobs)
        for target, rows in slots.items():
            designs[target]["reference_preview"] = rows
            if errors:
                designs[target]["reference_status"] = "UNRESOLVED"
    return designs


def _outside_dance_edges(root, required, bodies):
    """Only supply the other side where a review batch splits the actual timeline."""
    import dance_jobs
    storyboard = _json_doc(root, "task/storyboard.json")
    if not storyboard:
        return {}
    try:
        jobs = dance_jobs.jobs_for_storyboard(storyboard)
    except dance_jobs.DanceJobsError:
        return {}
    outside = {i for i, job in enumerate(jobs) if job["prompt_file"] not in required}
    borders = [i for i in range(len(jobs)) if i not in outside and (i-1 in outside or i+1 in outside)]
    if not borders:
        return {}
    needed = {j for i in borders for j in (i-1, i+1) if 0 <= j < len(jobs)}
    manuscript = Path(root).resolve() / "task/director-manuscript.md"
    composition = ({} if manuscript.is_file()
                   else _json_doc(root, "task/dance-composition.json")) or {}
    designs = dance_jobs.design_by_prompt([jobs[j] for j in sorted(needed)], composition, timing=True)
    result = {}
    for i in borders:
        for side, edge in dance_jobs.phrase_neighbors(jobs, designs, i).items():
            name = edge["prompt_file"]
            if name in required:
                continue
            if name in bodies:
                from knowledge_architecture import _facing_shot
                edge["draft_excerpt"] = _facing_shot(bodies[name], side)
            result.setdefault(jobs[i]["prompt_file"], {})[side] = _artistic_text(edge)
    return result


def _shared_design(root, route, targets, included, basis, *, required=None, bodies=None):
    if route == "galgame":
        master = _json_doc(root, "task/galgame/story-master.json") or {}
        return _artistic_text({k: master[k] for k in ("constraints", "characters", "locations",
                                                      "scenes", "route_graph", "asset_plan") if k in master})
    if route not in ("drama", "dance"):
        return {}
    shared = {}
    if route == "drama":
        plan = _json_doc(Path(root).resolve(), "task/drama/drama-plan.json") or {}
        shared = _drama_shared_context(plan, targets, included) if isinstance(plan, dict) else {}
    elif route == "dance":
        manuscript_path = Path(root).resolve() / "task/director-manuscript.md"
        # Legacy art-direction is only a fallback for projects that have no manuscript;
        # never send old whole-work copy alongside the sole artistic authority.
        if not manuscript_path.is_file():
            import knowledge_architecture as ka
            art = _json_doc(Path(root).resolve(), "task/art-direction.json")
            if isinstance(art, dict) and (whole := ka._dance_whole_work(art, _artistic_brief(basis, route))):
                shared["whole_work"] = _artistic_text(whole)
        if manuscript_path.is_file():
            try:
                text = manuscript_path.read_text(encoding="utf-8-sig").strip()
            except OSError:
                text = ""
            if text:
                shared["director_manuscript"] = text
        if required and len(required) < len(targets):
            if edges := _outside_dance_edges(Path(root).resolve(), set(required), bodies or {}):
                shared["neighbors"] = edges
    # Send the actual scoped questions already used by the target rule hash.
    wanted = set(included)
    focus = [{k: shot[k] for k in ("prompt", "shot_id", "focus", "line_ids", "motion_refs") if k in shot}
             for shot in (basis.get(f"{route}_review") or {}).get("shots", [])
             if shot.get("prompt") in wanted]
    if focus:
        ids = {key for shot in focus for key in shot.get("focus", [])}
        shared["review_focus"] = _artistic_text({
            "shots": focus, "questions": {k: v for k, v in _QUESTIONS.items() if k in ids}})
    return shared


def _source_performance(doc, segment):
    """Supply source-clock evidence, never an instruction to copy the source."""
    from source_timeline import _num
    start, end = segment.get("start"), segment.get("end")
    if not (_num(start) and _num(end) and 0 <= start < end):
        return {}

    def rows(key):
        values = doc.get(key)
        return [v for v in values if isinstance(v, dict)] if isinstance(values, list) else []

    events = []
    for event in rows("events"):
        a, b = event.get("source_start"), event.get("source_end")
        if not (_num(a) and _num(b) and max(a, start) < min(b, end)):
            continue
        # A partial event may describe later reveals. Do not export its full prose.
        keys = ("id", "source_start", "source_end", "fact_state")
        if start <= a and b <= end:
            keys += ("performers", "formation_or_facing", "causal_chain", "notes")
        events.append({**{k: event[k] for k in keys if k in event},
                       "partial": a < start or b > end})
    camera = [{k: c[k] for k in ("time", "shot_size", "height_distance", "movement",
                                 "motivation", "fact_state") if k in c}
              for c in rows("camera") if _num(c.get("time")) and start <= c["time"] < end]
    ids = {e["id"] for e in events if isinstance(e.get("id"), str) and not e["partial"]}
    hypotheses = []
    for item in rows("speculation"):
        refs = item.get("event_ids")
        if isinstance(refs, list) and refs and all(isinstance(k, str) and k in ids for k in refs):
            hypotheses.append({k: item[k] for k in ("event_ids", "claim", "basis",
                                                    "candidate_explanations") if k in item})
    return {"source_id": segment["source"], "events": events, "camera": camera,
            "speculation": hypotheses}


def transfer_design(root, *, segment_id=None):
    """Use the authored motion sequence and the transfer plan, never a dance segment plan."""
    plan = _json_doc(root, "master/transfer-plan.json") or {}
    sequence = _json_doc(root, "master/motion-sequence.json") or {}
    import source_timeline as st
    spec = _json_doc(root, st.SPEC_REL)
    windows = {}
    if spec and not st.spec_issues(spec) and not st.execution_issues(spec, plan):
        for job in st.compile_execution_plan(spec, plan)["jobs"]:
            windows[job["job_id"]] = {
                "mode": spec["mode"], "authority_policy": spec["authority_policy"],
                **{k: job[k] for k in ("generation_unit", "source_start", "source_end", "source_shots",
                                      "motion_phrases", "internal_cuts", "previous_job", "next_job", "next_bridge")
                   if k in job}}
    timeline = {row["id"]: row for row in sequence.get("timeline", [])
                if isinstance(row, dict) and row.get("id")}
    result, sources, names = {}, {}, set()
    bindings = list(transfer_prompt_bindings(plan))
    from audio_production import performance_events, performance_windows
    audio = performance_windows(performance_events(root, "motion_transfer"),
                                ((row["id"], row["end"] - row["start"]) for row, _ in bindings))

    def seam(i):
        left, left_prompt = bindings[i]
        right, right_prompt = bindings[i + 1]
        return {"from": left.get("id"), "to": right.get("id"),
                "from_prompt": left_prompt, "to_prompt": right_prompt,
                "outgoing": {"source": left.get("source"), "time": left.get("end"),
                             "state": left.get("exit_state")},
                "incoming": {"source": right.get("source"), "time": right.get("start"),
                             "state": right.get("entry_state")},
                "bridge": (left.get("generation_strategy") or {}).get("motion_bridge")}

    for i, (segment, name) in enumerate(bindings):
        if name in names:
            raise ValueError(f"master/transfer-plan.json: 重复的 prompt_file {name}")
        names.add(name)
        if segment_id is not None and segment.get("id") != segment_id:
            continue
        ids = segment.get("sequence_ids") or []
        source = segment.get("source")
        evidence = {}
        if isinstance(source, str) and re.fullmatch(r"V[0-9]{2,}", source):
            if source not in sources:
                sources[source] = _json_doc(root, f"reverse-engineering/{source}.json")
            doc = sources[source]
            if (isinstance(doc, dict) and doc.get("source_id") == source
                    and doc.get("schema_version") == "source-evidence/v1"):
                evidence = _source_performance(doc, segment)
        result[name] = _artistic_text({
            "segment": segment,
            **({"source_evidence": evidence} if evidence else {}),
            "source_window": windows.get(segment.get("id")),
            **({"performance_events": audio[segment["id"]]} if audio.get(segment.get("id")) else {}),
            "physical_seams": {side: seam(j) for side, j in (("previous", i - 1), ("next", i))
                               if 0 <= j < len(bindings) - 1},
            "mode": sequence.get("mode"), "authority": sequence.get("authority"),
            "timeline": [timeline[key] for key in ids if key in timeline],
            "unresolved_sequence_ids": [key for key in ids if key not in timeline],
            "handoffs": [edge for edge in sequence.get("handoffs", [])
                         if edge.get("from") in ids or edge.get("to") in ids],
        })
    return result


def _design_slices(root, route, targets, required):
    """Deterministically extract per-target local director design slices from existing masters.

    Drama shared Scene/dialogue/voice/global context is packaged once in
    ``shared_design``; each target slice keeps only its own Job design and
    referenced IDs, avoiding repeated Scene payloads across Jobs.
    """
    root = Path(root).resolve()
    ordered = _review_order(root, route, targets)
    wanted = set(required)
    result = {}
    if route == "drama":
        plan = _json_doc(root, "task/drama/drama-plan.json") or {}
        local_map = _drama_local_map(plan, targets) if isinstance(plan, dict) else {}
        for target in ordered:
            if target not in wanted:
                continue
            local = local_map.get(target) or {}
            scene = local.get("scene") or {}
            slice_doc = {
                "scene_id": scene.get("scene_id") or scene.get("id"),
                "job": local.get("job") or {},
                "dialogue_line_ids": [str(row["line_id"]) for row in local.get("dialogue_lines") or []
                                      if row.get("line_id")],
                "voice_profile_ids": [str(row["voice_id"]) for row in local.get("voice_profiles") or []
                                      if row.get("voice_id")],
            }
            result[target] = {k: _artistic_text(v) for k, v in slice_doc.items()
                              if v not in (None, "", [], {})}
    elif route == "motion_transfer":
        local_map = transfer_design(root)
        ordered = list(local_map)
        for target in wanted:
            if target not in local_map:
                raise ValueError(f"master/transfer-plan.json: 未绑定 {target}，请核对 prompt_file")
            result[target] = local_map[target]
    elif route == "dance":
        local_map = dance_local_design(root, with_references=True)
        result = {target: _artistic_text(local_map.get(target, {})) for target in wanted}
    return {target: result.get(target, {}) for target in ordered if target in wanted}


def _prompt_bodies(root, target_map, route=None):
    from h3_rules.prompt_contract import parse_prompt
    root = Path(root).resolve()
    prompts = {}
    for name, digest in target_map.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root / "prompts") or path.suffix != ".md":
            raise ValueError("invalid prompt path")
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("prompt changed during review: " + name)
        text = raw.decode("utf-8-sig")
        parsed = parse_prompt(text, marker=None) if route == "galgame" else parse_prompt(text)
        if not parsed.body:
            raise ValueError(f"{name} 缺少提示词正文，先完成提示词合同检查")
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
        required = _review_order(root, route, targets)
        context = []
    else:
        required = list(scope["required"])
        context = list(scope["context"])
    prompts = _prompt_bodies(root, {p: targets[p] for p in required if p.endswith(".md")}, route)
    context_prompts = _prompt_bodies(root, {p: targets[p] for p in context if p.endswith(".md")}, route)
    design_slices = _design_slices(root, route, targets, required)
    shared_design = _shared_design(root, route, targets, list(required) + list(context), basis, required=required)
    comp = basis.get("basis_components") or {}
    target_rules = {p: target_review_rule_sha256(route, target_focus(basis, route, p))
                    for p in required}
    handoffs = list(scope.get("affected_handoffs") or []) if mode == "incremental" else []
    return {"role": REQUEST_ROLE, "route": route, "review_mode": mode,
            "brief": _artistic_brief(basis, route),
            "shared_design": shared_design,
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
        expected = _prompt_bodies(root, {p: targets[p]}, route)[p]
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
            graph = _dependency_graph(root, route, targets, _review_order(root, route, targets))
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
    shared_expected = _shared_design(root, route, targets,
                                     list(request_targets) + list(context), basis, required=request_targets)
    if packet.get("shared_design") != shared_expected:
        raise ValueError("艺术审核请求的共享设计上下文与当前母稿不一致")
    if packet.get("instruction") != _instruction_for(route, mode):
        raise ValueError("艺术审核请求 instruction 与当前审核模式不一致")
    return True


def shot_questions(shots):
    selected = {k for shot in shots for k in shot["focus"]}
    return {k: v for k, v in _QUESTIONS.items() if k in selected}


def _focus(review, route):
    review["questions"] = shot_questions(review["shots"])
    review["G3"] = _G3_DRAMA if route == "drama" else _G3_OTHER
    return review


def drama_job_focus(scene, job, shots, lines, start, end, clock, timeline, conflicts):
    """One timed set of shot concerns for writing and independent review."""
    from knowledge_architecture import preview_tracks
    from build_drama_job_context import _slice_events
    rows = []
    entering = {e.get("line_id") for e in timeline["dialogue_events"] if e.get("enters_mid_event")}
    tracks = {"reaction": timeline["reaction_events"], "sound": timeline["sound_events"],
              "combat": _slice_events(scene.get("combat_events"), start, end),
              "vfx": _slice_events(scene.get("vfx_events"), start, end)}
    for ref in job.get("shot_refs") or [job.get("shot_id")]:
        if not ref:
            continue
        shot = shots.get(ref, {})
        row = {"shot_id": ref}
        rows.append(row)
        knowledge = shot.get("knowledge_refs") or []
        declared = [focus for eid, focus in (("L2.combat_melee", "combat"),
                                             ("L2.vfx_directing", "vfx"),
                                             ("L2.high_speed_camera", "speed"))
                    if eid in knowledge]
        if clock == "declared":
            declared.extend(track.removesuffix("_events")
                            for track, _ in preview_tracks(shot, (start, end)))
        row["focus"] = list(dict.fromkeys(["unknown", *declared]))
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
        row["focus"] = list(dict.fromkeys(focus + declared))
        if speech:
            row["line_ids"] = [e.get("line_id") for e in speech]
    return rows


def _drama_shots(plan):
    from drama_binding import job_prompt_rel
    from build_drama_job_context import _job_scene_window, _job_timeline
    lines = {line["line_id"]: line for line in plan.get("dialogue_lines", [])}
    rows = []
    index = 0
    for scene in plan.get("scenes", []):
        shots = {s["shot_id"]: s for s in scene.get("shots", [])}
        for job in scene.get("jobs", []):
            index += 1
            start, end, clock = _job_scene_window(scene, job)
            timeline, _, conflicts = _job_timeline(scene, job, start, end)
            for row in drama_job_focus(scene, job, shots, lines, start, end, clock, timeline, conflicts):
                rows.append(dict(row, job_id=job["job_id"], prompt=job_prompt_rel(job, index)))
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
        **_SHOT_REVIEW["drama"],
    }, "drama")


def dance_focus(shot):
    keys = ["phrase", "dance_frame"] if shot.get("motion_refs") else ["insert"]
    return keys + [key for eid, key in (("L2.dance_vfx", "vfx"), ("L2.high_speed_camera", "speed"))
                   if eid in (shot.get("knowledge_refs") or [])]


def performance_focus(events, start=0, end=float("inf")):
    """Scope existing review questions to declared sources, not words in a prompt."""
    keys = set()
    for event in events:
        lo, hi = event["local"]
        if hi <= start or lo >= end:
            continue
        keys.add("sound")
        if event.get("reaction") or event.get("listener"):
            keys.add("reaction")
        if event["kind"] in ("dialogue", "narration"):
            keys.add({"inner": "voiceover", "narrator": "voiceover", "device": "device_playback",
                      "off_screen": "off_screen_dialogue"}.get(event["source"], "speech"))
            if event["continues_in"] or lo < start:
                keys.add("carry")
    return sorted(keys)


def dance_questions(shots=None, *, singing=False, events=()):
    keys = ({"phrase", "dance_frame"} if shots is None
            else {key for shot in shots for key in dance_focus(shot)})
    keys.update(performance_focus(events))
    if singing:
        keys.add("singing_cue")
    return {k: v for k, v in _QUESTIONS.items() if k in keys}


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
              "focus": dance_focus(shot)}
             for job in jobs
             for shot in job.get("shots", [])]
    if jobs:
        from audio_production import performance_events, performance_windows
        events = performance_windows(performance_events(root, "dance"),
                                     ((job["id"], job["seconds"]) for job in jobs))
        if events:
            rows = {(s["job_id"], s["shot_id"]): s for s in shots}
            for job in jobs:
                for w in job["shot_windows"]:
                    row = rows[job["id"], w["shot_id"]]
                    focus = performance_focus(events[job["id"]], w["local_start"], w["local_end"])
                    row["focus"].extend(key for key in focus if key not in row["focus"])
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
        **_SHOT_REVIEW["dance"],
    }, "dance")


def shot_review(root, route):
    if route == "dance":
        return dance_review(root)
    if route == "drama":
        return drama_review(root)
    raise ValueError("no shot review for " + str(route))
