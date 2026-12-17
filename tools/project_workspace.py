#!/usr/bin/env python3
"""项目工作区生命周期工具（P0 Workspace Open）。

统一项目目录的识别/新建/沿用、命名（YYYYMMDD_<mode>_<slug>_vNN）、
manifest 读写、输入登记（SHA-256，只读快照）、用户确认记录。
标准库实现；禁止把项目产物写入共享输入目录。

用法:
  python tools/project_workspace.py init --mode dance --slug duo_mv --root <projects_root>
      [--display-name "..."]           # 新建（同名自动递增 vNN）
  python tools/project_workspace.py identify <dir>
      # 识别：读 manifest / 旧项目骨架分类，不改文件
  python tools/project_workspace.py register <dir> --input <file> --role music
      [--copy]                          # 登记 SHA-256；--copy 快照进 inputs/
  python tools/project_workspace.py status <dir> --status planning
  python tools/project_workspace.py confirm <dir> --kind workspace --note "..."
退出码: 0 成功；2 参数/状态错误；3 路径错误。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

MODES = ("dance", "drama", "motion_transfer", "galgame", "image_only")
STATUSES = ("initialized", "inputs_indexed", "planning", "awaiting_confirmation",
            "prompts_ready", "execution_ready", "running", "completed", "blocked",
            "failed", "needs_review")
NAME_RE = re.compile(r"^(\d{8})_(dance|drama|motion_transfer|galgame|image_only)_([a-z0-9_]+)_v(\d{2})$")
MANIFEST = "project.manifest.json"
MEDIA_DIRS = {"image": "images", "audio": "audio", "video": "video",
              "document": "documents", "other": "documents"}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def media_type(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"):
        return "image"
    if ext in (".mp3", ".wav", ".flac", ".m4a", ".ogg"):
        return "audio"
    if ext in (".mp4", ".mov", ".webm", ".avi", ".mkv"):
        return "video"
    if ext in (".txt", ".md", ".srt", ".docx", ".pdf"):
        return "document"
    return "other"


def load_manifest(d: Path) -> dict | None:
    f = d / MANIFEST
    if f.is_file():
        return json.loads(f.read_text(encoding="utf-8"))
    return None


def save_manifest(d: Path, m: dict) -> None:
    m["updated_at"] = now()
    (d / MANIFEST).write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")


def classify_legacy(d: Path) -> str:
    """旧项目骨架分类（W1-4）。"""
    if (d / "galgame.json").is_file():
        return "legacy_galgame"
    if (d / "project.json").is_file() and (d / "run_all.py").is_file():
        return "legacy_video_project"
    if (d / "prompts").is_dir():
        return "legacy_prompt_only"
    return "unrecognized"


def next_name(root: Path, date: str, mode: str, slug: str) -> str:
    base = f"{date}_{mode}_{slug}"
    version = 1
    while (root / f"{base}_v{version:02d}").exists():
        version += 1
    return f"{base}_v{version:02d}"


def write_agent_guide(root: Path, mode: str, repo: Path) -> bool:
    guide = root / "AGENTS.md"
    if guide.exists() or mode not in ("dance", "drama", "motion_transfer"):
        return False
    guide.write_text(
        f"# H3 工程 · {mode}\n\n"
        f"Skillpack 位于 `{repo}`。移动后按 H3_SKILLPACK_ROOT 定位。"
        "开始前读仓库根 SKILL.md，核对本工程的 project.manifest.json。\n\n"
        f'在工程根目录用 `python "{repo / "scripts/h3av.py"}" inspect --project .` 查看路线和阶段。'
        "以下子命令使用同一脚本。以 task next . --json 查询当前步骤及已声明交付范围。\n\n"
        "1. 用 reading plan 和 reading page 取当前阶段原文，按 next_cursor 补读。用 reading open --project . --stage 阶段 登记来源。"
        "登记只证明来源身份，不证明理解。\n"
        "2. 按用户要求写设计和能力请求，核对实际引擎、模型、输入与每个 Job 的能力解析。"
        "用 check --project . --stage design 核对交付。\n"
        "3. 按 templates/prompt-audit.template.md 完成独立审核，在 G1/G2/G3 正文写实际审核范围、原文/设计依据及修复；不另填步骤台账。"
        "用 check --project . --stage prompts 验证。失败按错误码修复，不得代填 PASS。\n"
        "4. 查看用 inspect，编译用 build，预检用 run --preflight-only，均带 --project .。"
        "用户授权实际生成后才用 project run .。报告实际配置、未满足项和产物位置。\n",
        encoding="utf-8")
    return True


def cmd_init(a) -> int:
    if a.mode not in MODES:
        print(f"mode 必须是 {'/'.join(MODES)}")
        return 2
    if not re.fullmatch(r"[a-z0-9_]+", a.slug or ""):
        print("slug 只能是小写 ASCII 字母、数字、下划线")
        return 2
    root = Path(a.root)
    if not root.exists():
        print(f"项目根不存在（不自动创建）：{root}")
        return 3
    if not root.is_dir():
        print(f"项目根不是目录：{root}")
        return 3
    if not _writable(root):
        print(f"项目根不可写：{root}")
        return 3
    date = datetime.now().strftime("%Y%m%d")
    name = next_name(root, date, a.mode, a.slug)
    d = root / name
    if a.mode in ("dance", "drama", "motion_transfer"):
        # One video scaffold implementation; standalone Galgame/image projects remain separate.
        from project_cli import cmd_project_create
        return cmd_project_create(argparse.Namespace(template=a.mode, name=a.display_name or name,
            dir=str(d), projects_home=None, force=False, no_register=False, json=True,
            scope=a.scope, engine=a.engine, accept_route=False))
    d.mkdir(parents=True)
    for sub in ("inputs/images", "inputs/audio", "inputs/video", "inputs/documents",
                "reference", "task", "reports", "assets", "segments", "output", "runs"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    if a.mode == "galgame":
        (d / "saves").mkdir(exist_ok=True)
    manifest = {
        "manifest_version": 1,
        "entry_preparation_required": a.mode in ("dance", "drama"),
        "delivery_scope": a.scope,
        "project_id": name,
        "display_name": a.display_name or name,
        "mode": a.mode,
        "created_at": now(),
        "updated_at": now(),
        "project_root": name,
        "status": "initialized",
        "source_inputs": [],
        "artifacts": [],
        "current_stage": "P0",
        "last_run_id": None,
        "parent_project_id": None,
        "user_confirmations": [],
    }
    save_manifest(d, manifest)
    write_agent_guide(d, a.mode, Path(__file__).resolve().parents[1])
    print(json.dumps({"project_id": name, "dir": str(d), "mode": a.mode,
                      "status": "initialized"}, ensure_ascii=False))
    return 0


def _writable(d: Path) -> bool:
    probe = d / ".workspace_probe"
    try:
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def cmd_identify(a) -> int:
    d = Path(a.dir)
    if not d.exists():
        print(f"路径不存在：{d}")
        return 3
    if not d.is_dir():
        print(f"路径不是目录：{d}")
        return 3
    m = load_manifest(d)
    if m is not None:
        print(json.dumps({"kind": "manifest_project", "project_id": m.get("project_id"),
                          "mode": m.get("mode"), "status": m.get("status"),
                          "source_inputs": len(m.get("source_inputs", []))},
                         ensure_ascii=False))
        return 0
    kind = classify_legacy(d)
    print(json.dumps({"kind": kind, "manifest": False,
                      "note": "旧项目或无法确定；未做任何修改，需用户决定导入或新建"},
                     ensure_ascii=False))
    return 0


def _check_project(a) -> tuple[Path, dict] | tuple[None, None]:
    d = Path(a.dir)
    if not d.is_dir():
        print(f"路径不是目录：{d}")
        return None, None
    m = load_manifest(d)
    if m is None:
        print(f"目录没有 {MANIFEST}（先 init 或由用户确认导入）")
        return None, None
    return d, m


def cmd_register(a) -> int:
    d, m = _check_project(a)
    if d is None:
        return 2
    src = Path(a.input)
    if not src.is_file():
        print(f"输入文件不存在：{src}")
        return 3
    mt = media_type(src)
    entry = {"source_path": str(src), "filename": src.name, "media_type": mt,
             "size": src.stat().st_size, "sha256": sha256(src), "role": a.role,
             "copied": bool(a.copy), "readonly": True}
    if a.copy:
        sub = d / "inputs" / MEDIA_DIRS[mt]
        sub.mkdir(parents=True, exist_ok=True)
        dst = sub / src.name
        if dst.exists():
            print(f"inputs 内已存在同名文件，不覆盖：{dst}")
            return 2
        shutil.copyfile(src, dst)
        entry["project_path"] = str(dst.relative_to(d))
    for e in m["source_inputs"]:
        if e["sha256"] == entry["sha256"] and e.get("role") == entry["role"]:
            print(f"同一文件已登记（sha256 相同、role 相同），跳过：{e['filename']}")
            return 0
    m["source_inputs"].append(entry)
    if m["status"] == "initialized":
        m["status"] = "inputs_indexed"
    save_manifest(d, m)
    print(json.dumps({"registered": entry["filename"], "sha256": entry["sha256"][:16],
                      "copied": entry["copied"]}, ensure_ascii=False))
    return 0


def cmd_status(a) -> int:
    d, m = _check_project(a)
    if d is None:
        return 2
    if a.status not in STATUSES:
        print(f"status 必须是 {'/'.join(STATUSES)}")
        return 2
    m["status"] = a.status
    save_manifest(d, m)
    print(json.dumps({"project_id": m["project_id"], "status": a.status},
                     ensure_ascii=False))
    return 0


def cmd_confirm(a) -> int:
    d, m = _check_project(a)
    if d is None:
        return 2
    m.setdefault("user_confirmations", []).append(
        {"kind": a.kind, "at": now(), "note": a.note or ""})
    save_manifest(d, m)
    print(json.dumps({"confirmed": a.kind}, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="新建项目（同名自动递增版本）")
    p.add_argument("--mode", required=True)
    p.add_argument("--slug", required=True)
    p.add_argument("--root", required=True)
    p.add_argument("--display-name")
    p.add_argument("--scope", choices=("design_only", "prompts", "build", "generate"), default="prompts")
    p.add_argument("--engine", choices=("auto", "comfyui", "tela"), default="auto")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("identify", help="识别目录（manifest/旧骨架/无法确定）")
    p.add_argument("dir")
    p.set_defaults(fn=cmd_identify)

    p = sub.add_parser("register", help="登记输入文件（SHA-256；--copy 快照进 inputs/）")
    p.add_argument("dir")
    p.add_argument("--input", required=True)
    p.add_argument("--role", default="reference")
    p.add_argument("--copy", action="store_true")
    p.set_defaults(fn=cmd_register)

    p = sub.add_parser("status", help="更新项目状态")
    p.add_argument("dir")
    p.add_argument("--status", required=True)
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("confirm", help="记录用户确认")
    p.add_argument("dir")
    p.add_argument("--kind", required=True)
    p.add_argument("--note")
    p.set_defaults(fn=cmd_confirm)

    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
