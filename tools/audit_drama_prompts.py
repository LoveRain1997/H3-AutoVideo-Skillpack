#!/usr/bin/env python3
"""Machine audit of the drama pre-final checklist (h3-multimodal-prompt §9.1).

  python tools/audit_drama_prompts.py --root . [--plan task/drama/drama-plan.json] [--json]

Checks the parts of §9.1 that can be decided from files:

  1  every spoken line is verbatim from the plan, same speaker, no invented line
  2  a speaking role's face is readable in the body
  5  dialogue / overall_soundscape / non_diegetic_music stay layered
  6  no voice tag beyond the job's declared speakers
  7  open repeats handoff_in.prompt_anchor, close repeats handoff_out.prompt_anchor
  8  no planning residue (rule ids, numeric angles, generic style filler)
  9  scene art_direction has five channels and the body carries them

Semantic items (listener lip-sync, reaction trio, lines doing scenery) stay for
the independent review; they are reported as notes, not hard errors.

Exit 0 = pass, 1 = errors, 2 = usage/data error.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

STYLE_BANNED = [
    "cinematic", "cinematic look", "high-end texture", "高级质感", "电影感",
    "氛围感", "aesthetic", "moody lighting", "film-like", "hollywood",
]
RESIDUE = [r"\bDR-\d", r"\bDC-\d\d", r"\b\d{1,3}\s*(?:°|deg|degrees)\b", r"\bdecision card\b"]
ART_KEYS = ("lighting", "color", "depth", "texture", "mood")
CHANNEL_TOKENS = {
    "lighting": re.compile(r"\b(lamp|window|drugstore|light|glow|flare|backlight)\b", re.I),
    "softness": re.compile(r"\b(hard|soft|diffused|direct|rim|silhouette)\b", re.I),
    "color": re.compile(r"\b(warm|cool|blue|sodium|white|amber|grey|gray|palette)\b", re.I),
    "depth": re.compile(r"\b(focus|depth|sharp|blurred|defocused|falls off)\b", re.I),
    "texture": re.compile(r"\b(grain|wet|specular|reflection|sheen|damp|rain-lit)\b", re.I),
    "medium": re.compile(r"\b(rain|drizzle|mist|smoke|steam|wind)\b", re.I),
}


class Audit:
    def __init__(self) -> None:
        self.errors: list[dict] = []
        self.notes: list[dict] = []

    def error(self, code: str, loc: str, msg: str) -> None:
        self.errors.append({"code": code, "loc": loc, "msg": msg})

    def note(self, code: str, loc: str, msg: str) -> None:
        self.notes.append({"code": code, "loc": loc, "msg": msg})


def norm_speech(s: str) -> str:
    """Ignore wrapping punctuation a body may keep inside the quote ('Good night, sir,')"""
    return s.strip().strip(" ,.;:!?—–-").lower()


def quoted(text: str) -> list[str]:
    return re.findall(r'"([^"\n]{2,})"', text)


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

    jobs = [(sc, jb) for sc in plan.get("scenes", []) for jb in sc.get("jobs", [])]
    scenes = proj.get("scenes", [])
    if len(scenes) != len(jobs):
        aud.error("E_JOB_COUNT", "project.json",
                  f"{len(scenes)} generated segments vs {len(jobs)} plan jobs")
    for idx, (sc, job) in enumerate(jobs):
        jid = job.get("job_id")
        body = scenes[idx].get("prompt", "") if idx < len(scenes) else ""
        loc = f"prompts[{idx}] {jid}"
        seg = scenes[idx] if idx < len(scenes) else {}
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
            if "[Shot 1]" not in body:
                aud.error("E_SHOT_SYNTAX", loc, "正文没有 [Shot 1]（Job 内唯一镜头）")
            if re.search(r"\[Shot\s*[2-9]\d*\]", body):
                aud.error("E_SHOT_MULTI", loc, "一个 Job 只能有一个真实镜头，不得出现 [Shot 2+]")
            block = ""
            if "retention_analysis:" in body:
                block = body.split("retention_analysis:", 1)[-1].split("detailed_description:", 1)[0]
            head = body.split("subject_definitions:", 1)[-1].split("summary:", 1)[0]
            refs = sorted(set(re.findall(r"<Picture \d+>", head)),
                          key=lambda x: int(re.search(r"\d+", x).group()))
            for r in refs:
                line = next((l for l in block.splitlines() if r in l), "")
                if not line:
                    aud.error("E_RETENTION_MISSING", loc, f"{r} 没有在 retention_analysis 里给出关系")
                elif not re.search(r"(fully_preserved|partially_preserved|transferred|weak_reference)", line):
                    aud.error("E_RETENTION_LABEL", loc, f"{r} 的关系行没有关系词")
        # 9 scene art
        art = sc.get("art_direction") or {}
        for k in ART_KEYS:
            if not str(art.get(k) or "").strip():
                aud.error("E_ART_MISSING", f"{sc.get('scene_id')}.art_direction.{k}",
                          "scene must declare this art channel")
        for ch, rx in CHANNEL_TOKENS.items():
            if not rx.search(body):
                aud.error("E_ART_UNREALIZED", loc, f"body has no visible evidence for channel {ch}")

        # 1 dialogue verbatim
        expected = {e["line_id"]: lines[e["line_id"]] for e in job.get("timeline", {}).get("dialogue_events", [])
                    if e.get("line_id") in lines}
        stats.append({
            "job": jid,
            "scene": sc.get("scene_id"),
            "lines": len(expected),
            "line_ids": ",".join(expected) or "—",
            "channels": sum(1 for rx in CHANNEL_TOKENS.values() if rx.search(body)),
            "art": sum(1 for k in ART_KEYS if str(art.get(k) or "").strip()),
            "anchors": "in/out" if (job.get("handoff_in") or {}).get("prompt_anchor")
                       and (job.get("handoff_out") or {}).get("prompt_anchor") else "missing",
        })
        for lid, line in expected.items():
            if norm_speech(line["text"]) not in norm_speech(body):
                aud.error("E_LINE_MISSING", loc, f"{lid} not verbatim: {line['text']!r}")
        for q in quoted(body):
            if not any(norm_speech(q) == norm_speech(l["text"]) for l in expected.values()):
                aud.error("E_LINE_INVENTED", loc, f"quoted speech not in plan: {q!r}")

        # 2 face readable
        if expected and not re.search(r"\b(face|eyes|jaw|cheek|mouth)\b", body, re.I):
            aud.error("E_FACE_NOT_READABLE", loc, "speaking job never shows a readable face")

        # 5 sound layering
        for sec in ("overall_soundscape:", "non_diegetic_music:"):
            if sec not in body:
                aud.note("N_SOUND_LAYER", loc, f"missing {sec} block")

        # 6 voice tags
        speakers = len(expected)
        tags = set(re.findall(r"\(S(\d+)\)", body))
        if tags and max(int(t) for t in tags) > max(speakers, 1):
            aud.error("E_VOICE_UNASSIGNED", loc, f"{len(tags)} voice tags for {speakers} speaker(s)")

        # 7 handoff anchors
        hi = (job.get("handoff_in") or {}).get("prompt_anchor", "")
        ho = (job.get("handoff_out") or {}).get("prompt_anchor", "")
        if not hi or not ho:
            aud.error("E_HANDOFF_ANCHOR", loc, "handoff_in/out must carry prompt_anchor")
        else:
            region = body.split("detailed_description:", 1)[-1] if "detailed_description:" in body else body
            region = region.split("[Shot 1]", 1)[0]
            if hi not in region:
                aud.error("E_HANDOFF_IN", loc, f"opening does not repeat anchor: {hi!r}")
            tail = body.split("SEGMENT ENDING", 1)[-1] if "SEGMENT ENDING" in body else body[-500:]
            if ho not in tail:
                aud.error("E_HANDOFF_OUT", loc, f"closing does not repeat anchor: {ho!r}")

        # 8 residue
        for rx in RESIDUE:
            m = re.search(rx, body, re.I)
            if m:
                aud.error("E_PLANNING_RESIDUE", loc, f"residue {m.group(0)!r}")
        low = body.lower()
        for w in STYLE_BANNED:
            if w in low:
                aud.error("E_STYLE_WORD", loc, f"unexecutable style word {w!r}")

    if a.json:
        print(json.dumps({"errors": aud.errors, "notes": aud.notes}, ensure_ascii=False, indent=2))
    else:
        for f in aud.errors:
            print(f"ERROR {f['code']} [{f['loc']}] {f['msg']}")
        for f in aud.notes:
            print(f"note  {f['code']} [{f['loc']}] {f['msg']}")
        print(f"\n{len(aud.errors)} error(s), {len(aud.notes)} note(s) over {len(jobs)} job(s)")
    if a.report:
        p = root / a.report
        p.parent.mkdir(parents=True, exist_ok=True)
        rows = ["# 提示词艺术自检（§9.1 机检）", "",
                f"- 工程：`{root}`", f"- 计划：`{plan_p}`", f"- 覆盖：{len(jobs)} 个 Job", ""]
        fmt_codes = ("E_SECTION_MISSING", "E_SECTION_ORDER", "E_MODE_FIELD_MIX",
                     "E_SHOT_SYNTAX", "E_SHOT_MULTI", "E_RETENTION_MISSING", "E_RETENTION_LABEL")
        fmt_pass = not any(f["code"] in fmt_codes for f in aud.errors)
        rows += ["## 十条清单", "",
                 "| # | 检查 | 执行方 | 结果 |", "|---|---|---|---|",
                 f"| 0 | Ref2VA 六段结构（§2）/ 参考关系词（§4） | 机检 | {'PASS' if fmt_pass else 'FAIL'} |",
                 f"| 1 | 台词逐字、无编造 | 机检 | {'PASS' if not any(f['code'].startswith('E_LINE') for f in aud.errors) else 'FAIL'} |",
                 "| 2 | 说话者脸部可读 | 机检 | "
                 f"{'PASS' if not any(f['code'] == 'E_FACE_NOT_READABLE' for f in aud.errors) else 'FAIL'} |",
                 "| 3 | 听者不抢口型 | 独立评审（语义） | 待评审 |",
                 "| 4 | 反应三件套 | 独立评审（语义） | 待评审 |",
                 "| 5 | 声音三层 | 机检（note） | "
                 f"{'PASS' if not any(f['code'] == 'N_SOUND_LAYER' for f in aud.notes) else 'CHECK'} |",
                 "| 6 | 无未分配声音 | 机检 | "
                 f"{'PASS' if not any(f['code'] == 'E_VOICE_UNASSIGNED' for f in aud.errors) else 'FAIL'} |",
                 "| 7 | 开头结尾复述交接 | 机检 | "
                 f"{'PASS' if not any(f['code'].startswith('E_HANDOFF') for f in aud.errors) else 'FAIL'} |",
                 "| 8 | 无规划残留 / 风格空话 | 机检 | "
                 f"{'PASS' if not any(f['code'] in ('E_PLANNING_RESIDUE', 'E_STYLE_WORD') for f in aud.errors) else 'FAIL'} |",
                 "| 9 | 美术通道落地且跨 Job 连续 | 机检 | "
                 f"{'PASS' if not any(f['code'].startswith('E_ART') for f in aud.errors) else 'FAIL'} |",
                 "| 10 | 台词不替画面说废话 | 独立评审（语义） | 待评审 |", ""]
        rows += ["## 逐 Job 覆盖", "",
                 "| Job | Scene | 台词 | line_id | 美术通道命中/6 | Scene 基调键/5 | 交接锚点 |",
                 "|---|---|---|---|---|---|---|"]
        rows += [f"| {s['job']} | {s['scene']} | {s['lines']} | {s['line_ids']} | "
                 f"{s['channels']} | {s['art']} | {s['anchors']} |" for s in stats]
        rows += ["", "## 发现", "",
                 "| 结果 | 代码 | 位置 | 说明 |", "|---|---|---|---|"]
        rows += [f"| ERROR | `{f['code']}` | {f['loc']} | {f['msg']} |" for f in aud.errors]
        rows += [f"| note | `{f['code']}` | {f['loc']} | {f['msg']} |" for f in aud.notes]
        rows += ["", f"**结论：{len(aud.errors)} 个错误、{len(aud.notes)} 条提示；"
                     "语义项 3/4/10 交独立评审，机检不替代评审。**"]
        p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    if a.warn_only and aud.errors:
        print("ADVISORY: 上述问题不阻断构建，但会在 run_all.py 预检/出片前阻断")
        return 0
    return 1 if aud.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
