"""Read-only shot board. Draw authored intent alongside the available evidence."""

import argparse
from functools import lru_cache
import io
import json
import os
from pathlib import Path
import subprocess
import sys

import drama_binding as binding
from build_drama_job_context import _job_shot_ids, _job_timeline, job_visibility
from h3_rules.prompt_contract import parse_prompt
from storyboard_preview import shot_blocks, safe_id

SIZES = {
    "wide_shot": "全景",
    "insert_close_up": "插入特写",
    "close_up": "近景",
    "medium_shot": "中景",
    "extreme_close_up": "大特写",
    "medium_close_up": "中近景",
    "medium_two_shot": "双人中景",
    "over_the_shoulder": "越肩",
}
INK = "#142838"
TEAL = "#086c68"
RUST = "#b84024"


def local(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"文件超出工程范围 {name}")
    return path


def collect(root):
    plan = binding.read_plan(root)
    project = local(root, "project.json")
    doc = (
        json.loads(project.read_text(encoding="utf-8-sig")) if project.exists() else {}
    )
    compiled = {s["id"]: s for s in doc.get("scenes", [])}
    projected, errors = binding.preview(root, plan)
    lines = {line["line_id"]: line for line in plan.get("dialogue_lines", [])}
    jobs = []
    for scene in plan["scenes"]:
        shots = {s["shot_id"]: s for s in scene["shots"]}
        for job in scene["jobs"]:
            jid = safe_id(job["job_id"])
            actual = compiled.get(jid)
            source = local(root, f"prompts/job{len(jobs) + 1:02}.md")
            body = ""
            if source.is_file():
                raw = source.read_text(encoding="utf-8-sig")
                parsed = parse_prompt(raw)
                body = (parsed.body if parsed.marker_style else raw).strip()
            slots = projected.get(jid, [])
            files = [r["file"] for r in slots]
            inputs = (
                (actual.get("ref_assets") or []) + (actual.get("ref_files") or [])
                if actual
                else None
            )
            flags = []
            if not body:
                flags.append("缺原稿")
            if actual and body != (actual.get("prompt") or "").strip():
                flags.append("正文差异")
            if inputs is not None and inputs != files:
                flags.append("实参与计划不同")
            diagnostics = binding.dialogue_errors(scene, job, lines, body)
            if diagnostics:
                flags.append("台词错位")
            if job.get("h3_mode") == "Ref2VA":
                missing = binding.picture_errors(body, len(slots), slots)
                if missing:
                    flags.append("图槽不符")
                diagnostics += missing
            try:
                blocks = shot_blocks(body)[1]
            except ValueError as exc:
                blocks = {}
                diagnostics.append(str(exc))
            a, b = job["scene_time_range"]
            sequence = [shots[id_] for id_ in _job_shot_ids(job)]
            if len(blocks) != len(sequence):
                flags.append("镜数不符")
            tracks = _job_timeline(scene, job, a, b)[0]
            vis = job_visibility(sequence, tracks, a, b)
            items = []
            for n, s in enumerate(sequence, 1):
                sid = s["shot_id"]
                lo = max(0, s.get("scene_start", a) - a)
                hi = min(b - a, s.get("scene_end", b) - a)
                if hi <= lo:
                    raise ValueError(f"{jid}/{sid} 时间不相交")
                events = [
                    dict(e, line=lines[e["line_id"]])
                    for e in tracks.get("dialogue_events", [])
                    if e["start"] < hi and e["end"] > lo
                ]
                items.append(
                    dict(
                        shot_id=sid,
                        number=n,
                        start=lo,
                        end=hi,
                        scene_start=a + lo,
                        scene_end=a + hi,
                        visible=list(
                            dict.fromkeys(
                                x
                                for r in vis
                                if r["shot_id"] == sid
                                for x in r["frame_subjects"]
                            )
                        ),
                        purpose=s.get("audience_purpose"),
                        camera=s.get("camera_design") or {},
                        composition=s.get("composition") or {},
                        dialogue=events,
                        prompt=blocks.get(n, {}).get("source"),
                    )
                )
            jobs.append(
                dict(
                    job=jid,
                    scene=scene["scene_id"],
                    slots=slots,
                    compiled_inputs=inputs,
                    authored_prompt=body,
                    compiled_prompt=actual.get("prompt") if actual else None,
                    file=(actual or {}).get("file"),
                    flags=flags,
                    diagnostics=diagnostics,
                    pictures=sorted(set(binding.positive_picture_refs(body))),
                    shots=items,
                )
            )
    if not jobs or not all(j["shots"] for j in jobs):
        raise ValueError("需要有 Shot 的 v2 短剧计划")
    return dict(
        project=plan.get("project_id", root.name),
        spec=doc.get("output", {}),
        issues=errors,
        jobs=jobs,
    )


@lru_cache(None)
def font(size, bold=False):
    from PIL import ImageFont

    names = [
        os.environ.get("H3_BOARD_FONT"),
        "msyhbd.ttc" if bold else "msyh.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for name in names:
        if name:
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                pass
    raise ValueError("请通过 H3_BOARD_FONT 指定中文字体")


def text(draw, x, y, value, width, size=23, color=INK, lines=1, bold=False):
    f = font(size, bold)
    row = ""
    result = []
    for ch in " ".join(str(value or "—").split()):
        if f.getlength(row + ch) > width:
            result.append(row)
            row = ""
            if len(result) == lines:
                result[-1] = result[-1][:-2] + "…"
                break
        row += ch
    if row:
        result.append(row)
    for i, t in enumerate(result):
        draw.text((x, y + i * (size + 8)), t, font=f, fill=color, anchor="lt")


def preview(path, second=None):
    from PIL import Image

    try:
        src = path
        if second is not None:
            data = subprocess.check_output(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-ss",
                    str(second),
                    "-i",
                    str(path),
                    "-frames:v",
                    "1",
                    "-f",
                    "image2pipe",
                    "-c:v",
                    "png",
                    "-",
                ],
                timeout=30,
            )
            src = io.BytesIO(data)
        with Image.open(src) as im:
            if min(im.size) <= 1:
                return None
            return im.convert("RGB")
    except (OSError, subprocess.SubprocessError):
        return None


def place(page, img, x, y, w, h):
    if img is not None:
        img.thumbnail((w, h))
        page.paste(img, (x + (w - img.width) // 2, y + (h - img.height) // 2))


def card(page, d, root, job, s, x, y, rendered, stills):
    w = 740
    d.rounded_rectangle((x, y, x + w, y + 666), radius=14, fill="#ffffff")
    c = s["composition"]
    cam = s["camera"]
    size = c.get("shot_size")
    text(
        d, x + 20, y + 20, job["job"] + "  /  " + s["shot_id"], 330, 26, INK, bold=True
    )
    text(
        d,
        x + 365,
        y + 21,
        f"场内 {s['scene_start']:g} – {s['scene_end']:g} 秒",
        342,
        23,
        TEAL,
    )
    d.rectangle((x + 20, y + 68, x + 244, y + 459), fill="#142838")
    still = stills / f"{job['job']}-shot{s['number']:02}.png" if stills else None
    img = preview(still) if still and still.is_file() else None
    tag = "预演静帧"
    if img is None and rendered and job["file"]:
        time = (s["start"] + s["end"]) / 2
        img = preview(local(root, job["file"]), time)
        tag = f"出片抽样  +{time:g}s"
    if img is None:
        tag = "构图层次示意"
        for i, (name, desc) in enumerate(
            [
                ("远景层", c.get("background")),
                ("焦点层", c.get("visual_hierarchy")),
                ("近景层", c.get("foreground")),
            ]
        ):
            top = y + 69 + 130 * i
            d.rectangle(
                (x + 21, top, x + 243, top + 128),
                fill=["#35485f", "#0b716f", "#223246"][i],
            )
            text(d, x + 31, top + 10, name, 196, 19, "#ace1d4")
            text(d, x + 31, top + 40, desc, 199, 20, "white", 3)
    else:
        place(page, img, x + 20, y + 68, 224, 391)
    s["view"] = tag
    text(d, x + 20, y + 473, tag, 223, 19, TEAL)
    text(
        d,
        x + 264,
        y + 70,
        SIZES.get(size, size or "景别待定")
        + "   ·   "
        + ("固定机位" if cam.get("mode") == "locked" else "运动机位"),
        450,
        24,
        TEAL,
        bold=True,
    )
    pos = cam.get("start_position", {})
    text(
        d,
        x + 264,
        y + 112,
        pos.get("position") if isinstance(pos, dict) else pos,
        450,
        22,
        INK,
        2,
    )
    text(
        d,
        x + 264,
        y + 182,
        "构图   "
        + str(cam.get("final_composition") or c.get("visual_hierarchy") or "—"),
        450,
        22,
        INK,
        3,
    )
    text(d, x + 264, y + 282, "意图   " + str(s["purpose"] or "—"), 450, 22, INK, 3)
    speech = " / ".join(
        ("内心 " if e["line"].get("vocal_mode") == "voiceover" else "")
        + e["line"]["text"]
        for e in s["dialogue"]
    )
    text(d, x + 264, y + 382, speech or "无计划台词", 450, 22, "#875526", 3)
    text(d, x + 264, y + 473, "入画  " + ", ".join(s["visible"]), 450, 19, TEAL)
    d.line((x + 20, y + 508, x + 720, y + 508), fill="#d7e0df")
    for i, ref in enumerate(job["slots"][:5]):
        left = x + 20 + 69 * i
        pending = ref.get("status") == "pending"
        d.rectangle((left, y + 520, left + 62, y + 604), fill="#e5edee")
        if not pending:
            place(page, preview(local(root, ref["file"])), left, y + 520, 62, 84)
        else:
            text(d, left + 8, y + 549, "待取", 54, 19, RUST)
        text(d, left + 13, y + 615, f"P{i + 1}", 50, 19, TEAL, bold=True)
    actual = (
        len(job["compiled_inputs"]) if job["compiled_inputs"] is not None else "未构建"
    )
    text(
        d, x + 380, y + 523, f"计划图 {len(job['slots'])}    编译输入 {actual}", 335, 21
    )
    text(
        d, x + 380, y + 559, "原稿图号  " + "/".join(map(str, job["pictures"])), 335, 20
    )
    text(
        d,
        x + 380,
        y + 596,
        " · ".join(job["flags"]) or "待导演复核",
        335,
        19,
        RUST if job["flags"] else TEAL,
        2,
        True,
    )


def generate(root, out, rendered=False, stills=None):
    from PIL import Image, ImageDraw

    report = collect(root)
    rows = [(j, s) for j in report["jobs"] for s in j["shots"]]
    count = (len(rows) + 8) // 9
    out.mkdir(parents=True, exist_ok=False)
    for n in range(count):
        page = Image.new("RGB", (2332, 2270), "#eaf0f0")
        d = ImageDraw.Draw(page)
        d.rectangle((0, 0, page.width, 124), fill=INK)
        text(
            d,
            36,
            24,
            "导演分镜   /   " + report["project"],
            1670,
            39,
            "white",
            bold=True,
        )
        text(
            d,
            36,
            85,
            f"{len(rows)} 镜次   ·   {len(report['jobs'])} 个生成任务   ·   参考图为任务级局部槽序   ·   标红项需返修",
            1840,
            22,
            "#a7dbd0",
        )
        text(d, 2060, 45, f"{n + 1:02}   /   {count:02}", 255, 34, "white", bold=True)
        for i, (job, shot) in enumerate(rows[n * 9 : n * 9 + 9]):
            card(
                page,
                d,
                root,
                job,
                shot,
                36 + (i % 3) * 760,
                148 + (i // 3) * 684,
                rendered,
                stills,
            )
        text(
            d,
            36,
            2210,
            f"参考解析问题 {len(report['issues'])} 项   /   抽样帧仅作定位，不能替代逐镜审片。完整提示词、台词、输入路径和问题见 board.json。",
            2240,
            22,
        )
        page.save(out / f"board-{n + 1:02}.png")
    (out / "board.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--rendered",
        action="store_true",
        help="抽取原始段的计划镜头中点，非自动镜头识别",
    )
    parser.add_argument(
        "--stills", type=Path, help="优先使用已审预演 PNG，例如 S01-shot01.png"
    )
    args = parser.parse_args(argv)
    try:
        count = generate(args.project.resolve(), args.out, args.rendered, args.stills)
        print(f"{count} pages: {args.out}")
        return 0
    except ImportError as exc:
        print(
            f"BLOCKED board: 分镜预览需要 Pillow（{exc}）。请在当前 Python 安装 Pillow 后重试。",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(f"BLOCKED board: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
