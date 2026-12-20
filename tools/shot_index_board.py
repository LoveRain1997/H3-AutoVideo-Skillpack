#!/usr/bin/env python3
"""成片分章镜头索引板：真实成片截图 + 镜头号 + 镜头名 + 时间码 + 源 take + 章标题/页码。

只读交付物（review / delivery 侧），与 `storyboard_preview.py pack` 的"纯图、无文字"预演宫格合同
分开：本工具用于成片之后的复盘索引，不写 reference-map / project.json / 首帧，不参与模型输入。

输入 `--index` 为 UTF-8 JSON（schema `shot-index/v1`）：

{
  "schema": "shot-index/v1",
  "title": "作品名",
  "chapters": [
    {"title": "城市遇袭", "shots": [
      {"no": "01", "name": "巨兽的热束横扫海湾", "timecode": "00:10",
       "source_take": "shot 0001 take 001",
       "frame_file": "review/frames/S01_0010.png"},
      {"no": "02", "name": "机甲升空", "timecode": "00:24",
       "source_take": "shot 0002 take 003",
       "file": "segments/S01.mp4", "time": 24.0}
    ]}
  ]
}

每个镜头二选一：
  - `frame_file`：已有的真实成片截图（相对 --project 根或索引文件目录）；
  - `file`（成片/片段视频）+ `time`（秒）或 `timecode`（MM:SS / HH:MM:SS），由 ffmpeg 抽帧到临时目录。
`timecode` 只作画面标注；给了 `time` 但没给 `timecode` 时按 MM:SS 生成标注。缺字体/缺 ffmpeg 如实报错，不伪造。

用法：
  python tools/shot_index_board.py --project PROJECT --index PROJECT/task/shot-index.json \\
      --out-dir PROJECT/review/shot-index
产物：`board-01.png`…、`board.json`（schema `shot-index-board/v1`，逐页记录章标题、页码、文件哈希与每格元数据）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCHEMA = "shot-index/v1"
BOARD_SCHEMA = "shot-index-board/v1"
DEFAULT_PER_PAGE = 12
DEFAULT_COLUMNS = 4
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
FONT_CANDIDATES = (
    r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simsun.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
)

BG = "#10141a"
PANEL = "#171d26"
TEXT = "#f2f5f8"
MUTED = "#9aa7b4"
ACCENT = "#e8b64c"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_font(size: int):
    try:
        from PIL import ImageFont
    except ImportError as exc:
        raise SystemExit("镜头索引板需要 Pillow。请在当前 Python 环境安装 Pillow。") from exc
    for cand in FONT_CANDIDATES:
        p = Path(cand)
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def parse_timecode(value) -> float:
    text = str(value or "").strip()
    parts = text.split(":")
    if not 1 <= len(parts) <= 3 or any(not re.fullmatch(r"\d+(?:\.\d+)?", p) for p in parts):
        raise ValueError(f"invalid timecode {value!r} (expected MM:SS or HH:MM:SS)")
    nums = [float(p) for p in parts]
    total = 0.0
    for n in nums:
        total = total * 60 + n
    return total


def format_timecode(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    m, s = divmod(seconds, 60)
    h, m = divmod(int(m), 60)
    if h:
        return f"{h:02d}:{m:02d}:{int(s):02d}"
    return f"{m:02d}:{int(s):02d}"


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise SystemExit("ERROR: 需要 ffmpeg 在 PATH 中（镜头索引板从视频抽帧）")
    return exe


def _extract_frame(video: Path, seconds: float, dest: Path) -> None:
    if seconds < 0:
        raise ValueError("shot time must be >= 0")
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [_ffmpeg(), "-v", "error", "-y", "-ss", f"{seconds:.3f}", "-i", str(video),
           "-frames:v", "1", str(dest)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not dest.is_file() or dest.stat().st_size == 0:
        raise ValueError(f"ffmpeg could not extract a frame at {seconds:.3f}s from {video}: "
                         f"{(proc.stderr or '').strip()[:300]}")


def _resolve_asset(root: Path, index_dir: Path, value: str) -> Path:
    p = Path(value)
    if p.is_absolute():
        return p
    cand = root / p
    if cand.is_file():
        return cand
    return index_dir / p


def load_index(path: Path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"shot index not found: {path}")
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError(f"shot index schema must be {SCHEMA!r}")
    chapters = doc.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        raise ValueError("shot index needs a non-empty chapters list")
    for ci, chapter in enumerate(chapters, 1):
        if not isinstance(chapter, dict):
            raise ValueError(f"chapter {ci} is not an object")
        if not str(chapter.get("title") or "").strip():
            raise ValueError(f"chapter {ci} needs a title")
        shots = chapter.get("shots")
        if not isinstance(shots, list) or not shots:
            raise ValueError(f"chapter {ci} ({chapter.get('title')}) has no shots")
        for si, shot in enumerate(shots, 1):
            if not isinstance(shot, dict):
                raise ValueError(f"chapter {ci} shot {si} is not an object")
            if not str(shot.get("no") or "").strip():
                raise ValueError(f"chapter {ci} shot {si} needs a shot number 'no'")
            if not str(shot.get("name") or "").strip():
                raise ValueError(f"chapter {ci} shot {si} needs a shot 'name'")
            has_frame = bool(str(shot.get("frame_file") or "").strip())
            has_video = bool(str(shot.get("file") or "").strip())
            if not has_frame and not has_video:
                raise ValueError(f"chapter {ci} shot {shot.get('no')} needs frame_file or file")
            if has_video:
                if shot.get("time") is None and not shot.get("timecode"):
                    raise ValueError(f"chapter {ci} shot {shot.get('no')}: video shots need time or timecode")
                if shot.get("time") is not None:
                    try:
                        float(shot["time"])
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f"chapter {ci} shot {shot.get('no')}: time must be a number") from exc
                elif shot.get("timecode"):
                    parse_timecode(shot["timecode"])
    return doc


def _chunk(rows: list, size: int) -> list[list]:
    return [rows[i:i + size] for i in range(0, len(rows), size)]


def _fit_caption(draw, text: str, font, max_width: int) -> str:
    text = str(text or "")
    if draw.textlength(text, font=font) <= max_width:
        return text
    ell = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if draw.textlength(text[:mid] + ell, font=font) <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + ell


def _compose_page(title: str, chapter: str, page_no: int, page_total: int,
                  cells: list[dict], columns: int, out_file: Path) -> tuple[int, int]:
    try:
        from PIL import Image, ImageDraw, ImageOps
    except ImportError as exc:
        raise SystemExit("镜头索引板需要 Pillow。请在当前 Python 环境安装 Pillow。") from exc
    columns = max(1, min(int(columns), len(cells)))
    rows = (len(cells) + columns - 1) // columns
    cell_w = 460
    img_h = int(round(cell_w * 9 / 16))
    cap_h = 74
    gap = 18
    pad = 28
    header_h = 86
    footer_h = 30
    page_w = pad * 2 + columns * cell_w + (columns - 1) * gap
    page_h = pad * 2 + header_h + rows * (img_h + cap_h) + (rows - 1) * gap + footer_h
    if page_w > 4096 or page_h > 4096:
        scale = 4096 / max(page_w, page_h)
        cell_w = int(cell_w * scale)
        img_h = int(img_h * scale)
        cap_h = int(cap_h * scale)
        gap = max(6, int(gap * scale))
        pad = max(10, int(pad * scale))
        header_h = int(header_h * scale)
        footer_h = int(footer_h * scale)
        page_w = pad * 2 + columns * cell_w + (columns - 1) * gap
        page_h = pad * 2 + header_h + rows * (img_h + cap_h) + (rows - 1) * gap + footer_h
    board = Image.new("RGB", (page_w, page_h), BG)
    draw = ImageDraw.Draw(board)
    f_title = _load_font(max(16, int(header_h * 0.44)))
    f_chapter = _load_font(max(12, int(header_h * 0.24)))
    f_page = _load_font(max(12, int(header_h * 0.24)))
    f_no = _load_font(max(12, int(cap_h * 0.30)))
    f_meta = _load_font(max(10, int(cap_h * 0.21)))
    # Header: title left, chapter + page right
    x0, y0 = pad, pad
    draw.text((x0, y0 + 2), _fit_caption(draw, title, f_title, page_w - pad * 2 - 260),
              font=f_title, fill=TEXT)
    draw.rectangle([x0, y0 + header_h - 12, x0 + 64, y0 + header_h - 9], fill=ACCENT)
    right = _fit_caption(draw, chapter, f_chapter, page_w - pad * 2 - 200)
    rw = draw.textlength(right, font=f_chapter)
    draw.text((page_w - pad - rw, y0 + 6), right, font=f_chapter, fill=TEXT)
    page_label = f"{page_no:02d} / {page_total:02d}"
    pw = draw.textlength(page_label, font=f_page)
    draw.text((page_w - pad - pw, y0 + header_h * 0.48), page_label, font=f_page, fill=ACCENT)
    # Cells
    top = pad + header_h
    for i, cell in enumerate(cells):
        cx = pad + (i % columns) * (cell_w + gap)
        cy = top + (i // columns) * (img_h + cap_h + gap)
        draw.rectangle([cx, cy, cx + cell_w - 1, cy + img_h - 1], fill=PANEL)
        with Image.open(cell["frame"]) as im:
            tile = ImageOps.exif_transpose(im).convert("RGB")
            tile.thumbnail((cell_w, img_h), Image.Resampling.LANCZOS)
            board.paste(tile, (cx + (cell_w - tile.width) // 2, cy + (img_h - tile.height) // 2))
        head = f"{cell['no']}  {cell['name']}"
        draw.text((cx + 4, cy + img_h + 6),
                  _fit_caption(draw, head, f_no, cell_w - 8), font=f_no, fill=TEXT)
        meta = "  ".join(x for x in (cell.get("timecode") or "", cell.get("source_take") or "") if x)
        if meta:
            draw.text((cx + 4, cy + img_h + 6 + int(cap_h * 0.42)),
                      _fit_caption(draw, meta, f_meta, cell_w - 8), font=f_meta, fill=MUTED)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_file)
    return board.size


def build_board(root: Path, index_path: Path, out_dir: Path, *, per_page: int = DEFAULT_PER_PAGE,
                columns: int = DEFAULT_COLUMNS, title: str | None = None) -> Path:
    """Compose annotated chapter index boards; returns the path of board.json."""
    root = Path(root).resolve()
    index_path = Path(index_path).resolve()
    out_dir = Path(out_dir).resolve()
    if per_page < 1 or per_page > 24:
        raise ValueError("--per-page must be 1..24")
    if columns < 1 or columns > 8:
        raise ValueError("--columns must be 1..8")
    if out_dir.exists():
        raise FileExistsError(out_dir)
    doc = load_index(index_path)
    board_title = str(title or doc.get("title") or "").strip()
    if not board_title:
        raise ValueError("shot index needs a title (or pass --title)")
    index_dir = index_path.parent
    out_dir.mkdir(parents=True, exist_ok=False)
    pages = []
    page_counter = 0
    with tempfile.TemporaryDirectory(prefix="h3-index-board-") as temp:
        tmp = Path(temp)
        for ci, chapter in enumerate(doc["chapters"], 1):
            chunks = _chunk(chapter["shots"], per_page)
            for pi, chunk in enumerate(chunks, 1):
                page_counter += 1
                cells = []
                for si, shot in enumerate(chunk, 1):
                    no = str(shot["no"]).strip()
                    name = str(shot["name"]).strip()
                    timecode = str(shot.get("timecode") or "").strip()
                    seconds = None
                    if shot.get("time") is not None:
                        seconds = float(shot["time"])
                        if not timecode:
                            timecode = format_timecode(seconds)
                    elif timecode:
                        seconds = parse_timecode(timecode)
                    source_take = str(shot.get("source_take") or "").strip()
                    frame_file = str(shot.get("frame_file") or "").strip()
                    if frame_file:
                        frame = _resolve_asset(root, index_dir, frame_file)
                        if frame.suffix.lower() not in IMAGE_EXTS or not frame.is_file():
                            raise ValueError(f"chapter {ci} shot {no}: frame_file missing or not an image: {frame_file}")
                    else:
                        video = _resolve_asset(root, index_dir, str(shot["file"]))
                        if not video.is_file():
                            raise ValueError(f"chapter {ci} shot {no}: video file missing: {shot['file']}")
                        frame = tmp / f"c{ci}_p{page_counter}_s{si}.png"
                        _extract_frame(video, float(seconds or 0.0), frame)
                    cells.append({"no": no, "name": name, "timecode": timecode,
                                  "source_take": source_take, "frame": frame,
                                  "source": frame_file or str(shot.get("file"))})
                page_file = out_dir / f"board-{page_counter:02d}.png"
                pages.append({"chapter": str(chapter["title"]),
                              "chapter_index": ci,
                              "page_in_chapter": pi,
                              "pages_in_chapter": len(chunks),
                              "page": page_counter,
                              "file": page_file.name,
                              "cells": cells})
        total = len(pages)
        for page in pages:
            size = _compose_page(board_title, page["chapter"], page["page"], total,
                                 page["cells"], columns, out_dir / page["file"])
            page["width"], page["height"] = size
            page["sha256"] = sha(out_dir / page["file"])
            page["shots"] = [{
                "no": c["no"], "name": c["name"], "timecode": c["timecode"],
                "source_take": c["source_take"], "frame_sha256": sha(c["frame"]),
                "source": c["source"],
            } for c in page["cells"]]
            page.pop("cells")
    manifest = {"schema": BOARD_SCHEMA, "title": board_title, "source_index": str(index_path),
                "source_index_sha256": sha(index_path), "per_page": per_page, "columns": columns,
                "pages": pages}
    manifest_path = out_dir / "board.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", type=Path, default=None,
                    help="Project root for resolving relative frame/video paths (default: index file directory)")
    ap.add_argument("--index", required=True, type=Path, help="shot-index/v1 JSON file")
    ap.add_argument("--out-dir", required=True, type=Path, help="New output directory for boards + board.json")
    ap.add_argument("--per-page", type=int, default=DEFAULT_PER_PAGE, help="Cells per board page (1-24, default 12)")
    ap.add_argument("--columns", type=int, default=DEFAULT_COLUMNS, help="Grid columns per page (1-8, default 4)")
    ap.add_argument("--title", help="Override board title")
    a = ap.parse_args(argv)
    root = a.project.resolve() if a.project else a.index.resolve().parent
    manifest = build_board(root, a.index, a.out_dir, per_page=a.per_page,
                           columns=a.columns, title=a.title)
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    print(f"shot index boards: {len(doc['pages'])} page(s) -> {manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())