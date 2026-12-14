# -*- coding: utf-8 -*-
"""把 prompts/segNN.md 同步进 project.json 的 scenes[].prompt，并刷新 prompt-audit.md 的审计 SHA256。

工程里提示词的落地只有这一条路：人写 prompts/segNN.md → 本脚本 → project.json。
任何生成器都不许直接写 prompts/，否则模板里的外观枚举（脸、发型、衣服细节、图外道具）
会把正文覆盖回"把图当白名单"的旧模型。

用法：
    python sync_prompts.py --root <工程根>
    python sync_prompts.py                # 当前目录
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

HEADER = "## H3 BODY"


def body_of(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if text.startswith(HEADER):
        text = text[len(HEADER):]
    return text.strip("\n")


def prompt_digest(root: Path) -> str:
    """与 contract_lint._prompt_digest 同算法：相对路径 + 去 CRLF 正文。"""
    h = hashlib.sha256()
    for p in sorted((root / "prompts").glob("seg*.md")):
        rel = p.relative_to(root).as_posix().encode("utf-8")
        h.update(rel + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".", help="工程根目录")
    root = Path(ap.parse_args().root).resolve()

    cfg_path = root / "project.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    changed = []
    for scene in cfg["scenes"]:
        rel = scene.get("prompt_file") or f"prompts/seg{int(scene['id'][1:]):02d}.md"
        body = body_of(root / rel)
        if scene.get("prompt") != body:
            scene["prompt"] = body
            changed.append(scene["id"])
    if changed:
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    digest = prompt_digest(root)
    audit = root / "task" / "prompt-audit.md"
    if audit.exists():
        text = audit.read_text(encoding="utf-8")
        new_text, n = re.subn(r"审计对象 SHA256：([0-9a-f]{64})",
                              f"审计对象 SHA256：{digest}", text)
        if n and new_text != text:
            audit.write_text(new_text, encoding="utf-8")
    print(f"SYNC OK digest={digest[:12]} changed={len(changed)} {','.join(changed)}")


if __name__ == "__main__":
    main()