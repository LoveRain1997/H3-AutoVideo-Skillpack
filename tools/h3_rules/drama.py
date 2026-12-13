#!/usr/bin/env python3
"""Machine audit of the drama pre-final checklist (h3-multimodal-prompt §9.1).

  python tools/h3_rules/drama.py --root . [--plan task/drama/drama-plan.json] [--json]

How it runs: **build.py does not call this file directly.** The chain is
build.py → tools/final_format.py → (drama plan present) → this module. A zero exit
lets final_format record "h3-drama OK"; a non-zero exit is what can fail the gate.

Authority split (do not blur it):
  E_*  file-decidable facts only — field family / section order, shot syntax,
       shot count vs shot_refs, required sound fields, planning residue. These gate.
  N_*  audit hints — a keyword was not found, a line was not verbatim, an anchor
       text was not repeated. They never gate, and **a note is not a repair order**:
       the AI may explain why it does not adopt one. Clearing notes by mechanically
       copying anchor text or padding keywords damages the prompt more than the note.

A keyword hit can never prove a shot works, and a keyword miss can never prove it
fails. Art realisation, listener lip-sync, reaction trio, voiceover lip closure,
off-screen space and "lines doing scenery" stay with the independent review.

  1  spoken line / invented line mismatch                       [note]
  2  a speaking role's face is readable in the body             [note]
  5  dialogue / overall_soundscape / non_diegetic_music fields  [format]
  6  voice tags beyond declared speakers                        [note]
  7  handoff anchor text not found in opening/closing           [note]
  8  planning residue (design ids only)                         [format]
  9  declared art channel keywords absent from the body         [note]

Exit 0 = pass, 1 = errors, 2 = usage/data error.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

RESIDUE = [r"\bDR-\d", r"\bDC-\d\d", r"\bdecision card\b"]
ART_KEYS = ("lighting", "color", "depth", "texture", "mood")
SHOT = re.compile(r"(?m)^[ \t]*\[Shot\s+(\d+)\]")
SHOT_AT = re.compile(r"^[\s,;:—-]{0,8}At\s+(\d{1,2}):(\d{2})\.(\d{3})")
SECTION_MARK = re.compile(r"(?m)^\s*(subject_definitions|summary|retention_analysis|"
                          r"detailed_description|overall_soundscape|non_diegetic_music|"
                          r"integrated_multimodal_description):")
OFFSCREEN_VO = re.compile(r"off-screen voiceover|voice-?over", re.I)
LIPS_CLOSED = re.compile(r"(?:lips?|mouth)\s+(?:remain|remains|stay|stays|are|is)\s+"
                         r"(?:completely\s+|fully\s+)?(?:closed|shut)", re.I)
OFFSCREEN_SOURCE = re.compile(r"off-screen|outside the frame|out of frame|beyond the door|"
                              r"from the corridor|behind the (?:wall|door)", re.I)
DEVICE = re.compile(r"\b(phone|speaker|radio|television|tv|recorder|intercom|headset|"
                    r"voicemail|answering machine|microphone)\b", re.I)
CHANNEL_TOKENS = {
    "lighting": re.compile(r"\b(lamp|window|drugstore|light|glow|flare|backlight)\b", re.I),
    "softness": re.compile(r"\b(hard|soft|diffused|direct|rim|silhouette)\b", re.I),
    "color": re.compile(r"\b(warm|cool|blue|sodium|white|amber|grey|gray|palette)\b", re.I),
    "depth": re.compile(r"\b(focus|depth|sharp|blurred|defocused|falls off)\b", re.I),
    "texture": re.compile(r"\b(grain|wet|specular|reflection|sheen|damp|rain-lit)\b", re.I),
    "medium": re.compile(r"\b(rain|drizzle|mist|smoke|steam|wind)\b", re.I),
}


def declared_channels(art: dict) -> dict:
    """通道 → (正则, 声明原文)。只认 Scene 真写了的通道。

    以前这里是「六个通道全查」，Scene 只声明了光影和色彩，正文也必须出现
    雨/雾才算过——那是拿导演没提过的东西扣分，纯噪声。
    """
    out = {}
    for ch, rx in CHANNEL_TOKENS.items():
        for key, text in (art or {}).items():
            text = str(text or "")
            if text.strip() and rx.search(text):
                out[ch] = (rx, text.strip())
                break
    return out


def unrealized_channels(art: dict, body: str) -> list[tuple[str, str]]:
    """Scene 声明了、正文里一个词都没出现的通道。是否落地仍交独立评审。"""
    out = []
    for ch, (rx, declared) in declared_channels(art).items():
        if not rx.search(body):
            out.append((ch, declared))
    return out


class Audit:
    def __init__(self) -> None:
        self.errors: list[dict] = []
        self.notes: list[dict] = []

    def error(self, code: str, loc: str, msg: str) -> None:
        self.errors.append({"code": code, "loc": loc, "msg": msg})

    def note(self, code: str, loc: str, msg: str) -> None:
        self.notes.append({"code": code, "loc": loc, "msg": msg})


def section_text(body: str, name: str) -> str | None:
    """Text of one field block, ending at the next top-level field marker."""
    m = re.search(rf"(?m)^\s*{name}:\s*", body)
    if not m:
        return None
    nxt = SECTION_MARK.search(body, m.end())
    return body[m.end():(nxt.start() if nxt else len(body))].strip()


def sentences(text: str) -> int:
    if not text or text.strip().strip('."').upper().startswith("N/A"):
        return 0
    parts = [p for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p.strip()]
    return len(parts)


def audit_shot_syntax(body: str, job: dict, dur: float, aud: "Audit", loc: str) -> None:
    """[Shot 1] untimed; later shots At MM:SS.mmm, strictly increasing, inside the Job.

    A Job may carry several real shots (H3 cuts natively). The count must match
    shot_refs when the plan declares them. [Shot N] 只在镜头正文段计数：
    subject_definitions / retention_analysis 按官方指南引用 [Shot N]（storyboard
    映射、appears-in 清单）不是镜头声明。
    """
    try:
        from .syntax import shot_field_text
    except ImportError:
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from h3_rules.syntax import shot_field_text
    scan = shot_field_text(body)
    hits = list(SHOT.finditer(scan))
    nums = [int(m.group(1)) for m in hits]
    refs = job.get("shot_refs") or ([job["shot_id"]] if job.get("shot_id") else [])
    if not nums:
        aud.error("E_SHOT_SYNTAX", loc, "正文没有 [Shot 1]")
        return
    if nums != list(range(1, len(nums) + 1)):
        aud.error("E_SHOT_SEQUENCE", loc, f"镜头编号不连续：{nums[:6]}")
    if refs and len(nums) != len(refs):
        aud.error("E_SHOT_COUNT", loc,
                  f"{len(nums)} 个 [Shot] 与 {len(refs)} 个 shot_refs 不一致")
    times: list[float] = []
    for i, m in enumerate(hits):
        stamp = SHOT_AT.search(scan[m.end():m.end() + 40])
        if i == 0:
            if stamp:
                aud.error("E_SHOT_FIRST_TS", loc, "[Shot 1] 不得带时间码")
            continue
        if not stamp:
            aud.error("E_SHOT_SYNTAX", loc, f"[Shot {i + 1}] 缺少 'At MM:SS.mmm'")
            continue
        t = int(stamp.group(1)) * 60 + int(stamp.group(2)) + int(stamp.group(3)) / 1000
        times.append(t)
        if dur and t > dur + 0.01:
            aud.error("E_SHOT_BEYOND", loc, f"切点 {stamp.group(0).strip()} 超出 Job {dur}s")
    if times != sorted(times) or len(set(times)) != len(times):
        aud.error("E_SHOT_ORDER", loc, f"切点时间必须严格递增：{times}")


D_BLOCK = re.compile(r"<d>\[(.*?)\](.*?)</d>", re.S)


def audit_ref2va_craft(body: str, expected: dict, aud: "Audit", loc: str) -> None:
    """Ref2VA craft rules decidable from text, from the official format guide
    (video-to-h3-prompt/references/ref-en.txt §3/§4.2/§5/§6).

    覆盖历史上真实翻车过的缺陷：summary 缺任务类型前缀、[Shot 1] 前缺画风开场、
    正文词量过薄、台词游离在 <d> 外、缺 (Sx) 说话人 ID。语义质量仍归独立评审。
    """
    summ = section_text(body, "summary")
    if summ is not None and not summ.lstrip().startswith("["):
        aud.error("E_SUMMARY_NO_TASK_PREFIX", loc,
                  "summary 未以任务类型前缀开头；按 guide §3 写成 "
                  "[reference generation + audio reuse] 这类 [类型 + 类型] 形式")
    dd = section_text(body, "detailed_description")
    if dd is not None:
        first_shot = dd.find("[Shot 1]")
        if first_shot >= 0 and not dd[:first_shot].strip():
            aud.error("E_STYLE_OPENING_MISSING", loc,
                      "detailed_description 的 [Shot 1] 前没有画风开场句；"
                      "按 guide §5.2 在 [Shot 1] 前用一两句英文建立画风")
        words = len(re.findall(r"[A-Za-z']+", dd))
        if words < 300:
            aud.error("E_DESC_TOO_THIN", loc,
                      f"detailed_description 只有 {words} 个英文词；guide §5.2 要求 "
                      "生成类 350-500 词（对白密集可少，但 ≥300），按逐镜头补足可见细节")
    if expected:
        # 非lexical事件（（哼唱）/ [间奏] 等括号标记）不是台词，音频 full_copy 时
        # 由画面表演哼唱即可，不要求进 <d> 标签。
        spoken = {lid: ln for lid, ln in expected.items()
                  if not re.fullmatch(r"[（\[【][^）\]】]*[）\]】]", ln["text"].strip())}
        d_blocks = D_BLOCK.findall(body)
        if spoken and not d_blocks:
            aud.error("E_DIALOGUE_NOT_IN_D", loc,
                      "有台词但正文没有 <d>[语言]...</d> 标签；按 guide §5.4/§6 把每句台词"
                      "写成 <d>[Chinese] ...</d>，不要用裸引号")
        elif spoken:
            missing = [lid for lid, line in spoken.items()
                       if not any(norm_speech(db) == norm_speech(line["text"])
                                  for _, db in d_blocks)]
            if missing:
                aud.error("E_DIALOGUE_NOT_IN_D", loc,
                          f"{', '.join(missing[:4])} 的台词不在任何 <d> 标签内；"
                          "对白只能写在 <d>[语言]...</d> 里（guide §6）")
        if spoken and not re.search(r"\(S\d+\)", body):
            aud.error("E_SPEAKER_ID_MISSING", loc,
                      "有台词但正文没有 (S1)/(S2) 说话人 ID；按 guide §5.4 给每个发声源"
                      "分配稳定 (Sx) 并在台词句写成 <Subject N> (Sx) ... <d>...</d>")


def audit_template_stamp(jobs_bodies: list[tuple[str, str]], aud: "Audit") -> None:
    """跨 Job 的 detailed_description 内逐字重复 ≥15 词句块 = 盖章缺陷。

    （E2 翻车源：脚本模板批量生成正文。正确生产方式是逐段手写。）
    只扫创作正文：subject_definitions 的身份锚句按 guide §2 本应跨段同义复用，
    handoff 锚点句按设计跨段相同，都不算缺陷。
    """
    seen: dict[str, tuple[str, str]] = {}
    reported: set[str] = set()
    for jid, body in jobs_bodies:
        dd = section_text(body, "detailed_description") or ""
        flat = re.sub(r"\s+", " ", dd)
        for s in re.split(r"(?<=[.!?])\s+", flat):
            words = s.split()
            if len(words) < 15:
                continue
            key = " ".join(words).lower()
            first_jid, first_sent = seen.get(key, ("", ""))
            if not first_jid:
                seen[key] = (jid, s)
            elif key not in reported:
                reported.add(key)
                aud.error("E_TEMPLATE_STAMP", f"{first_jid} / {jid}",
                          f"两个 Job 的 detailed_description 逐字重复同一 {len(words)} 词句块："
                          f"{first_sent[:80]!r}…；逐段手写各自的画面句，模板腔按本段实况重写")


def audit_sound(body: str, scene: dict, expected: dict, aud: "Audit", loc: str) -> None:
    """Sound contract decidable from the body: voiceover/off-screen/device modes,
    soundscape and score sentence budgets, unjustified silence."""
    scape = section_text(body, "overall_soundscape")
    score = section_text(body, "non_diegetic_music")
    if scape is not None:
        n = sentences(scape)
        if n == 0 and not scape.strip().upper().startswith("N/A"):
            aud.error("E_SOUNDSCAPE_EMPTY", loc, "overall_soundscape 为空")
        elif n > 4:
            aud.note("N_SOUNDSCAPE_SENTENCES", loc, f"overall_soundscape {n} 句，官方建议上限 4 句")
        beds = (scene.get("audio_direction") or {}).get("ambience_beds") or []
        if beds and scape.strip().upper().startswith("N/A"):
            aud.note("N_SILENCE_UNJUSTIFIED", loc,
                     "Scene 声明了环境声床，但 overall_soundscape 写 N/A；静默是否成立交独立评审")
    if score is not None:
        n = sentences(score)
        if n > 3:
            aud.note("N_SCORE_SENTENCES", loc, f"non_diegetic_music {n} 句，官方建议上限 3 句")

    modes = {lid: (ln.get("vocal_mode") or "") for lid, ln in expected.items()}
    any_vo = [lid for lid, m in modes.items() if m == "voiceover"]
    any_device = [lid for lid, m in modes.items() if m == "device_playback"]
    any_offscreen = [lid for lid, m in modes.items() if m == "off_screen_dialogue"]
    if any_vo:
        if not OFFSCREEN_VO.search(body):
            aud.note("N_VOICEOVER_PHRASE", loc,
                     f"{any_vo}: 正文没有官方句式 'says in an off-screen voiceover'；"
                     "是否真的按旁白处理交独立评审")
        if not LIPS_CLOSED.search(body):
            aud.note("N_VOICEOVER_LIPS", loc,
                     f"{any_vo}: 正文没有写明画面人物嘴唇闭合；是否真的闭口交独立评审")
    if any_device and not DEVICE.search(body):
        aud.note("N_AUDIO_SOURCE", loc,
                 f"{any_device}: 正文没有点名播放设备；声源是否可辨交独立评审")
    if any_offscreen and not OFFSCREEN_SOURCE.search(body):
        aud.note("N_OFFSCREEN_SOURCE", loc,
                 f"{any_offscreen}: 正文没有写明画外方向；空间关系是否成立交独立评审")


def norm_speech(s: str) -> str:
    """Ignore wrapping punctuation a body may keep inside the quote ('Good night, sir,')"""
    return s.strip().strip(" ,.;:!?—–-").lower()


def voice_description_hash(text: str) -> str:
    import hashlib
    return hashlib.sha256(" ".join(str(text or "").split()).encode("utf-8")).hexdigest()


def audit_voice_registry(plan: dict, aud: "Audit") -> dict[str, dict]:
    """Structural voice checks: one base profile per character/language, valid
    variants, and every dialogue line bound to a matching profile."""
    profiles = [p for p in plan.get("voice_profiles", []) if isinstance(p, dict)]
    by_id: dict[str, dict] = {}
    for p in profiles:
        vid = p.get("voice_id")
        if not vid:
            aud.error("E_VOICE_ID_MISSING", "voice_profiles", "voice profile without voice_id")
            continue
        if vid in by_id:
            aud.error("E_VOICE_ID_DUPLICATE", "voice_profiles", f"duplicate voice_id {vid}")
        by_id[vid] = p
        declared = p.get("description_hash")
        actual = voice_description_hash(p.get("voice_description", ""))
        if declared and declared != actual:
            aud.error("E_VOICE_DESCRIPTION_HASH", f"voice_profiles.{vid}",
                      f"description_hash does not match voice_description ({actual})")
        if (p.get("voice_kind") or "base") == "variant":
            if not p.get("variant_of") or not p.get("scope"):
                aud.error("E_VOICE_VARIANT_SCOPE", f"voice_profiles.{vid}",
                          "voice_kind=variant requires variant_of and scope")
            elif p.get("variant_of") not in by_id:
                aud.error("E_VOICE_VARIANT_UNKNOWN", f"voice_profiles.{vid}",
                          f"variant_of {p.get('variant_of')!r} does not exist")
            elif by_id[p.get("variant_of")].get("character_id") != p.get("character_id"):
                aud.error("E_VOICE_VARIANT_CHARACTER", f"voice_profiles.{vid}",
                          "variant_of belongs to another character")

    # One base identity per character per language. Multiple languages or an
    # explicitly scoped variant are allowed; two competing base profiles are not.
    groups: dict[tuple[str, str], list[dict]] = {}
    for p in profiles:
        if (p.get("voice_kind") or "base") == "base":
            key = (str(p.get("character_id") or ""), str(p.get("language") or ""))
            groups.setdefault(key, []).append(p)
    for (cid, language), rows in groups.items():
        if len(rows) > 1:
            aud.error("E_VOICE_PROFILE_DUPLICATE", "voice_profiles",
                      f"{cid}/{language} has {len(rows)} base profiles; use one base and scoped variants")

    for line in plan.get("dialogue_lines", []) or []:
        if not isinstance(line, dict):
            continue
        lid = line.get("line_id")
        vid = line.get("voice_profile_id")
        cid = line.get("character_id")
        if not vid:
            aud.error("E_VOICE_BINDING_MISSING", f"dialogue_lines.{lid}",
                      "实际发声行没有 voice_profile_id；不允许静默绑定")
            continue
        prof = by_id.get(vid)
        if prof is None:
            aud.error("E_VOICE_BINDING_UNKNOWN", f"dialogue_lines.{lid}",
                      f"voice_profile_id {vid!r} does not exist")
        elif prof.get("character_id") != cid:
            aud.error("E_VOICE_CHARACTER_MISMATCH", f"dialogue_lines.{lid}",
                      f"{vid} belongs to {prof.get('character_id')!r}, not {cid!r}")
    return by_id


def audit_voice_prompt(body: str, expected: dict, by_id: dict[str, dict],
                       aud: "Audit", loc: str) -> None:
    """Prompt-side deterministic checks. Whether it sounds like the same person
    remains an audio/independent review question."""
    for lid, line in expected.items():
        prof = by_id.get(line.get("voice_profile_id"))
        if not prof:
            continue
        desc = str(prof.get("voice_description") or "")
        if desc and " ".join(desc.split()) not in " ".join(body.split()):
            aud.note("N_VOICE_DESCRIPTION_ABSENT", loc,
                     f"{lid} 的固定声线描述没有逐字出现在正文；音色是否仍一致交听辨/评审")
        if prof.get("reference_audio_id") and "<Audio" not in body:
            aud.note("N_VOICE_AUDIO_REFERENCE_ABSENT", loc,
                     f"{lid} 声明了 reference_audio_id，但正文没有 <Audio N>；"
                     "若当前工作流没有音频槽位，不得在文字里假装已注入")


def _appearance_ids(job: dict, side: str) -> dict[str, frozenset[str]]:
    out: dict[str, frozenset[str]] = {}
    for c in (job.get(side) or {}).get("characters", []) or []:
        if not isinstance(c, dict):
            continue
        cid = c.get("character_id")
        ids = c.get("appearance_state_asset_ids") or []
        if cid and ids:
            out[cid] = frozenset(ids)
    return out


def audit_appearance_state(plan: dict, root: Path, aud: "Audit") -> None:
    """Check declared visual-state asset refs and unexplained adjacent changes."""
    assets: dict[str, dict] = {}
    rel = plan.get("asset_registry_ref")
    p = (root / rel) if rel and not Path(rel).is_absolute() else (Path(rel) if rel else None)
    if p and p.is_file():
        try:
            assets = {a.get("asset_id"): a for a in json.loads(p.read_text(encoding="utf-8"))
                      .get("assets", []) if isinstance(a, dict) and a.get("asset_id")}
        except (OSError, json.JSONDecodeError):
            assets = {}
    for sc in plan.get("scenes", []) or []:
        previous = None
        for job in sc.get("jobs", []) or []:
            for side in ("handoff_in", "handoff_out"):
                for c in (job.get(side) or {}).get("characters", []) or []:
                    if not isinstance(c, dict):
                        continue
                    cid = c.get("character_id")
                    for aid in c.get("appearance_state_asset_ids") or []:
                        asset = assets.get(aid)
                        if asset is None:
                            aud.error("E_APPEARANCE_STATE_MISSING", f"{job.get('job_id')}.{side}",
                                      f"{cid} references unknown asset {aid}")
                        elif asset.get("owner_id") != cid:
                            aud.error("E_APPEARANCE_STATE_OWNER", f"{job.get('job_id')}.{side}",
                                      f"{aid} belongs to {asset.get('owner_id')!r}, not {cid!r}")
                        elif asset.get("status") != "active":
                            aud.error("E_APPEARANCE_STATE_INACTIVE", f"{job.get('job_id')}.{side}",
                                      f"{aid} status is {asset.get('status')!r}")
            if previous is not None:
                before = _appearance_ids(previous, "handoff_out")
                after = _appearance_ids(job, "handoff_in")
                transition = (job.get("handoff_in") or {}).get("appearance_transition") or {}
                if not transition.get("reason"):
                    for cid in sorted(set(before) | set(after)):
                        if before.get(cid, frozenset()) != after.get(cid, frozenset()):
                            aud.note("N_APPEARANCE_STATE_CHANGE", str(job.get("job_id")),
                                     f"{cid} 的外观状态从 {sorted(before.get(cid, frozenset()))} "
                                     f"变为 {sorted(after.get(cid, frozenset()))}，"
                                     "但 handoff_in 没有 appearance_transition.reason；"
                                     "换装/受伤/时间跳跃应有剧情依据")
            previous = job


def quoted(text: str) -> list[str]:
    return re.findall(r'"([^"\n]{2,})"', text)


def _job_window(scene: dict, job: dict) -> tuple[float, float]:
    """Job's [start, end) on the Scene clock; mirrors the compiler's fallback."""
    rng = job.get("scene_time_range")
    if (isinstance(rng, list) and len(rng) == 2
            and all(isinstance(v, (int, float)) for v in rng) and rng[0] < rng[1]):
        return float(rng[0]), float(rng[1])
    offset = 0.0
    for other in scene.get("jobs", []):
        if other is job:
            break
        offset += float(other.get("duration_seconds") or 0)
    return offset, offset + float(job.get("duration_seconds") or 0)


def expected_lines(scene: dict, job: dict, lines: dict) -> dict:
    """Lines that START inside this Job, read from the authoritative Scene clock.

    A line that began in an earlier Job is not re-emitted here: two independent
    generations must not both speak the same sentence in full. The director fixes
    that at the seam (one sentence stays in one Job; split only at a natural pause).
    """
    st = scene.get("scene_timeline")
    if isinstance(st, dict) and isinstance(st.get("dialogue_events"), list):
        start, end = _job_window(scene, job)
        ids = [e.get("line_id") for e in st["dialogue_events"]
               if isinstance(e.get("start"), (int, float)) and start <= float(e["start"]) < end]
    else:
        ids = [e.get("line_id") for e in (job.get("timeline") or {}).get("dialogue_events", [])]
    return {lid: lines[lid] for lid in ids if lid in lines}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--plan", default="task/drama/drama-plan.json")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--report", default="")
    ap.add_argument("--warn-only", action="store_true",
                    help="report findings without failing (build-time advisory)")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    plan_p = (root / a.plan) if not Path(a.plan).is_absolute() else Path(a.plan)
    proj_p = root / "project.json"
    for p in (plan_p, proj_p):
        if not p.is_file():
            print(f"missing {p}", file=sys.stderr)
            return 2
    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    proj = json.loads(proj_p.read_text(encoding="utf-8"))
    lines = {l["line_id"]: l for l in plan.get("dialogue_lines", [])}
    aud = Audit()
    stats: list[dict] = []
    voice_by_id = audit_voice_registry(plan, aud)
    audit_appearance_state(plan, root, aud)

    jobs = [(sc, jb) for sc in plan.get("scenes", []) for jb in sc.get("jobs", [])]
    for _sc, jb in jobs:
        if jb.get("seam_method"):
            aud.note(
                "N_SEAM_METHOD_MIGRATION_ONLY", str(jb.get("job_id")),
                f"seam_method={jb.get('seam_method')!r} 只为旧工程迁移保留；新工程请写 "
                "continuity_mode / runtime_refs，run 层不再读 seam_method")
    scenes = proj.get("scenes", [])
    if len(scenes) != len(jobs):
        aud.error("E_JOB_COUNT", "project.json",
                  f"{len(scenes)} generated segments vs {len(jobs)} plan jobs")

    # 按段 id 配对，不靠数组下标：两个文件顺序不同也不会把提示词对到错 Job。
    by_id: dict[str, dict] = {}
    dup_ids: list[str] = []
    for s in scenes:
        sid = str(s.get("id") or "")
        if not sid:
            continue
        if sid in by_id:
            dup_ids.append(sid)
        by_id[sid] = s
    if dup_ids:
        aud.error("E_SEGMENT_ID_DUPLICATE", "project.json",
                  f"重复的段 id：{', '.join(sorted(set(dup_ids))[:6])}")
    plan_ids = [str(jb.get("job_id")) for _, jb in jobs]
    missing = [j for j in plan_ids if j not in by_id]
    if missing:
        aud.error("E_SEGMENT_ID_MISSING", "project.json",
                  f"project.json 缺少这些段：{', '.join(missing[:6])}"
                  f"{'…' if len(missing) > 6 else ''}；按位置配对会审计错位")
    no_id = [s for s in scenes if not str(s.get("id") or "")]
    if no_id:
        aud.note("N_SEGMENT_ID_ABSENT", "project.json",
                 f"{len(no_id)} 个段没有 id，只能按数组顺序配对；顺序不同就会错位")

    jobs_bodies: list[tuple[str, str]] = []
    for idx, (sc, job) in enumerate(jobs):
        jid = str(job.get("job_id"))
        seg = by_id.get(jid)
        mapped = seg is not None
        if seg is None:
            seg = scenes[idx] if idx < len(scenes) else {}
        body = seg.get("prompt", "") if seg else ""
        loc = f"segments[{jid}]" if mapped else f"prompts[{idx}] {jid}"
        scene_refs = seg.get("ref_files") or seg.get("ref_assets") or []
        if not body:
            aud.error("E_BODY_MISSING", loc, "segment prompt is empty")
            continue


        # Ref2VA 六段结构（§2）与参考关系（§4）：模式决定字段族，不能混用
        mode = str(job.get("h3_mode") or "").strip()
        if not mode:
            aud.error("E_MODE_MISSING", loc,
                      "job 未声明 h3_mode；字段族无从判定，拒绝降级放行")
        elif mode not in ("T2VA", "I2VA", "FL2VA", "L2VA", "Ref2VA"):
            aud.error("E_MODE_UNKNOWN", loc, f"未知 h3_mode {mode!r}")
        elif mode != "Ref2VA":
            if "subject_definitions" in body or "retention_analysis" in body:
                aud.error("E_MODE_FIELD_MIX", loc,
                          f"{mode} 不得使用 Ref2VA 六段字段（subject_definitions / retention_analysis）")
            if "integrated_multimodal_description" not in body:
                aud.error("E_MODE_FIELD_MIX", loc,
                          f"{mode} 提示词缺少 integrated_multimodal_description 字段族")
        else:
            sections = ["subject_definitions:", "summary:", "retention_analysis:",
                        "detailed_description:", "overall_soundscape:", "non_diegetic_music:"]
            pos = []
            for sec in sections:
                m = re.search(rf"(?m)^\s*{re.escape(sec)}", body)
                if not m:
                    aud.error("E_SECTION_MISSING", loc, f"Ref2VA 缺少段落 {sec}")
                else:
                    pos.append(m.start())
            if len(pos) == len(sections) and pos != sorted(pos):
                aud.error("E_SECTION_ORDER", loc, "Ref2VA 六段顺序不是 "
                          "subject_definitions → summary → retention_analysis → "
                          "detailed_description → overall_soundscape → non_diegetic_music")
            if "integrated_multimodal_description" in body:
                aud.error("E_MODE_FIELD_MIX", loc,
                          "Ref2VA 不得用 integrated_multimodal_description（那是 T2VA/I2VA 字段族）")
            block = ""
            if "retention_analysis:" in body:
                block = body.split("retention_analysis:", 1)[-1].split("detailed_description:", 1)[0]
            head = body.split("subject_definitions:", 1)[-1].split("summary:", 1)[0]
            refs = sorted(set(re.findall(r"<Picture \d+>", head)),
                          key=lambda x: int(re.search(r"\d+", x).group()))
            for r in refs:
                line = next((l for l in block.splitlines() if r in l), "")
                if not line:
                    aud.note("N_RETENTION_MISSING", loc, f"{r} 没有在 retention_analysis 里给出关系")
                elif not re.search(r"(fully_preserved|partially_preserved|transferred|weak_reference)", line):
                    aud.note("N_RETENTION_LABEL", loc, f"{r} 的关系行没有关系词")
        # 0b shot syntax: a Job may hold several real shots, but the cut times and
        # the shot count must match the plan
        audit_shot_syntax(body, job, float(job.get("duration_seconds") or 0), aud, loc)

        # 9 scene art: the scene must declare its channels (data). Whether the body
        # realises them is a review judgement, so a keyword miss is only a note.
        art = sc.get("art_direction") or {}
        for k in ART_KEYS:
            if not str(art.get(k) or "").strip():
                aud.note("N_ART_MISSING", f"{sc.get('scene_id')}.art_direction.{k}",
                         "Scene 未声明该美术通道；是否成立交独立评审")
        for ch, declared in unrealized_channels(art, body):
            aud.note("N_ART_CHANNEL_KEYWORD_ABSENT", loc,
                     f"Scene {sc.get('scene_id')} 声明了 {ch}（{declared[:80]!r}），"
                     f"正文没有出现该通道的关键词；这只说明字面没对上，不说明画面没做到，"
                     f"是否成立交独立评审")

        # 1 dialogue verbatim, read from the authoritative Scene clock
        expected = expected_lines(sc, job, lines)
        audit_voice_prompt(body, expected, voice_by_id, aud, loc)
        # 1b Ref2VA craft（guide §3/§4.2/§5/§6 的可机检规则）
        audit_ref2va_craft(body, expected, aud, loc)
        jobs_bodies.append((jid, body))
        declared = declared_channels(art)
        stats.append({
            "job": jid,
            "scene": sc.get("scene_id"),
            "lines": len(expected),
            "line_ids": ",".join(expected) or "—",
            "channels": f"{sum(1 for ch, (rx, _) in declared.items() if rx.search(body))}/{len(declared)}",
            "art": sum(1 for k in ART_KEYS if str(art.get(k) or "").strip()),
            "anchors": "in/out" if (job.get("handoff_in") or {}).get("prompt_anchor")
                       and (job.get("handoff_out") or {}).get("prompt_anchor") else "missing",
        })
        for lid, line in expected.items():
            if norm_speech(line["text"]) not in norm_speech(body):
                aud.note("N_LINE_MISSING", loc, f"{lid} not verbatim: {line['text']!r}")
        for q in quoted(body):
            if not any(norm_speech(q) == norm_speech(l["text"]) for l in expected.values()):
                aud.note("N_LINE_INVENTED", loc, f"quoted speech not in plan: {q!r}")

        # 2 face readable — only for lines spoken on screen; a voiceover or an
        # off-screen speaker must NOT be forced to show a moving mouth. Whether the
        # frame really reads is a review judgement; a keyword miss is only a note.
        onscreen = [l for l in expected.values()
                    if (l.get("vocal_mode") or ("on_screen_dialogue" if l.get("face_visible", True)
                                                 else "off_screen_dialogue")) == "on_screen_dialogue"]
        if onscreen and not re.search(r"\b(face|eyes|jaw|cheek|mouth)\b", body, re.I):
            aud.note("N_FACE_NOT_READABLE", loc,
                     "有画内台词但正文没有出现脸/眼/嘴等词；是否可读交独立评审")

        # 5 sound layering: the two sound fields are required, and the sound
        # contract (voiceover / device / off-screen / sentence budgets) is checked
        for sec in ("overall_soundscape:", "non_diegetic_music:"):
            if sec not in body:
                aud.error("E_SOUND_FIELD_MISSING", loc, f"missing {sec} block")
        audit_sound(body, sc, expected, aud, loc)

        # 6 voice tags: count distinct sounding characters, not line count
        speakers = len({l.get("character_id") for l in expected.values() if l.get("character_id")})
        tags = set(re.findall(r"\(S(\d+)\)", body))
        if tags and max(int(t) for t in tags) > max(speakers, 1):
            aud.note("N_VOICE_UNASSIGNED", loc, f"{len(tags)} voice tags for {speakers} speaker(s)")

        # 7 handoff anchors
        hi = (job.get("handoff_in") or {}).get("prompt_anchor", "")
        ho = (job.get("handoff_out") or {}).get("prompt_anchor", "")
        if not hi or not ho:
            aud.note("N_HANDOFF_ANCHOR", loc, "handoff_in/out must carry prompt_anchor")
        else:
            region = body.split("detailed_description:", 1)[-1] if "detailed_description:" in body else body
            region = region.split("[Shot 1]", 1)[0]
            if hi not in region:
                opening = " ".join(region.split())[:120]
                aud.note("N_HANDOFF_IN", loc,
                         f"开场没找到 handoff_in 锚点原文；锚点 {hi!r}；正文开场 {opening!r}；"
                         "机检只比对文本，不判断姿态/朝向是否真的接住——不要为了清零机械复制锚点句")
            tail = body.split("SEGMENT ENDING", 1)[-1] if "SEGMENT ENDING" in body else body[-500:]
            if ho not in tail:
                closing = " ".join(tail.split())[-120:]
                aud.note("N_HANDOFF_OUT", loc,
                         f"结尾没找到 handoff_out 锚点原文；锚点 {ho!r}；正文结尾 {closing!r}；"
                         "机检只比对文本，不判断状态是否保留——不要为了清零机械复制锚点句")

        # 8 residue — only design ids. Style vocabulary is a directorial choice, not a format error.
        for rx in RESIDUE:
            m = re.search(rx, body, re.I)
            if m:
                aud.error("E_PLANNING_RESIDUE", loc, f"residue {m.group(0)!r}")

    audit_template_stamp(jobs_bodies, aud)

    if a.json:
        print(json.dumps({"errors": aud.errors, "notes": aud.notes}, ensure_ascii=False, indent=2))
    else:
        for f in aud.errors:
            print(f"ERROR {f['code']} [{f['loc']}] {f['msg']}")
        for f in aud.notes:
            print(f"note  {f['code']} [{f['loc']}] {f['msg']}")
        print(f"\n{len(aud.errors)} error(s), {len(aud.notes)} note(s) over {len(jobs)} job(s)")
        if aud.notes:
            print("注：note 是审计线索，不是返修命令——可逐条解释为何不采纳，"
                  "不必为清零而牺牲提示词。")
    if a.report:
        p = root / a.report
        p.parent.mkdir(parents=True, exist_ok=True)
        rows = ["# 提示词艺术自检（§9.1 机检）", "",
                f"- 工程：`{root}`", f"- 计划：`{plan_p}`", f"- 覆盖：{len(jobs)} 个 Job", ""]
        fmt_codes = ("E_SECTION_MISSING", "E_SECTION_ORDER", "E_MODE_FIELD_MIX",
                     "E_SHOT_SYNTAX", "E_SHOT_SEQUENCE", "E_SHOT_COUNT",
                     "E_SUMMARY_NO_TASK_PREFIX", "E_STYLE_OPENING_MISSING",
                     "E_DESC_TOO_THIN", "E_DIALOGUE_NOT_IN_D",
                     "E_SPEAKER_ID_MISSING", "E_TEMPLATE_STAMP")
        fmt_pass = not any(f["code"] in fmt_codes for f in aud.errors)
        rows += ["## 十条清单", "",
                 "| # | 检查 | 执行方 | 结果 |", "|---|---|---|---|",
                 f"| 0 | Ref2VA 六段结构（§2） | 机检 | {'PASS' if fmt_pass else 'FAIL'} |",
                 f"| 0c | Ref2VA craft：summary 前缀 / 画风开场 / 词量 / <d> 标签 / (Sx) 说话人 / 跨段盖章（guide §3/§5/§6） | 机检 | {'PASS' if not any(f['code'] in ('E_SUMMARY_NO_TASK_PREFIX', 'E_STYLE_OPENING_MISSING', 'E_DESC_TOO_THIN', 'E_DIALOGUE_NOT_IN_D', 'E_SPEAKER_ID_MISSING', 'E_TEMPLATE_STAMP') for f in aud.errors) else 'FAIL'} |",
                 "| 0b | 参考关系词（§4） | 机检 note | "
                 f"{'OK' if not any(f['code'].startswith('N_RETENTION') for f in aud.notes) else 'CHECK'} |",
                 f"| 1 | 台词逐字、无编造（提醒） | 机检 note | {'OK' if not any(f['code'].startswith('N_LINE') for f in aud.notes) else 'CHECK'} |",
                 "| 2 | 说话者脸部可读 | 独立评审（语义） | 待评审 |",
                 "| 3 | 听者不抢口型 | 独立评审（语义） | 待评审 |",
                 "| 4 | 反应三件套 | 独立评审（语义） | 待评审 |",
                 "| 5 | 声音三层 | 机检（note） | "
                 f"{'PASS' if not any(f['code'] in ('N_VOICEOVER_PHRASE', 'N_VOICEOVER_LIPS', 'N_AUDIO_SOURCE', 'N_OFFSCREEN_SOURCE') for f in aud.notes) else 'CHECK'} |",
                 "| 6 | 无未分配声音（提醒） | 机检 note | "
                 f"{'OK' if not any(f['code'] == 'N_VOICE_UNASSIGNED' for f in aud.notes) else 'CHECK'} |",
                 "| 7 | 交接锚点原文出现在开头/结尾（提示） | 机检 note（不判状态是否保留） | "
                 f"{'OK' if not any(f['code'].startswith('N_HANDOFF') for f in aud.notes) else 'CHECK'} |",
                 "| 8 | 无规划残留（设计编号） | 机检 | "
                 f"{'PASS' if not any(f['code'] == 'E_PLANNING_RESIDUE' for f in aud.errors) else 'FAIL'} |",
                 "| 9 | 美术通道落地且跨 Job 连续 | 独立评审（语义）；机检只查已声明通道的关键词 | 待评审 |",
                 "| 10 | 台词不替画面说废话 | 独立评审（语义） | 待评审 |", ""]
        rows += ["## 逐 Job 覆盖", "",
                 "| Job | Scene | 台词 | line_id | 美术通道命中/声明 | Scene 基调键/5 | 交接锚点 |",
                 "|---|---|---|---|---|---|---|"]
        rows += [f"| {s['job']} | {s['scene']} | {s['lines']} | {s['line_ids']} | "
                 f"{s['channels']} | {s['art']} | {s['anchors']} |" for s in stats]
        rows += ["", "## 发现", "",
                 "| 结果 | 代码 | 位置 | 说明 |", "|---|---|---|---|"]
        rows += [f"| ERROR | `{f['code']}` | {f['loc']} | {f['msg']} |" for f in aud.errors]
        rows += [f"| note | `{f['code']}` | {f['loc']} | {f['msg']} |" for f in aud.notes]
        rows += ["", f"**结论：{len(aud.errors)} 个错误、{len(aud.notes)} 条提示；"
                     "语义项 3/4/10 交独立评审，机检不替代评审。**",
                 "",
                 "**note 不是返修命令：** 它是审计线索，可逐条解释为何不采纳。"
                 "为了清零而机械复制交接锚点、堆关键词，比留着 note 更伤提示词。"]
        p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    if a.warn_only and aud.errors:
        print("ADVISORY: 上述问题不阻断构建，但会在 run_all.py 预检/出片前阻断")
        return 0
    return 1 if aud.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
