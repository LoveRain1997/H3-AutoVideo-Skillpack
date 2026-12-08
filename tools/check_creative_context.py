"""输入完整性硬门（CREATIVE_CONTEXT_CHECK）。

用法: python -I -X utf8 -B tools/check_creative_context.py <项目根>

只认可核验证据：
- Skill 必须 full（哈希与行数与磁盘一致）
- 图片必须 inspected 且写清看见了什么
- 音频必须 listened 且写清听到了什么
- 歌词与歌词分析必须在案
- 编舞与分镜必须在案，合同必须是 CONTRACT_PASS
不通过 → CONTEXT_INCOMPLETE，不许编舞、不许写母稿、不许写分段。
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REGISTRY_REL = "core/quality/route-units.json"
MIN_NOTE = 30


def load_registry(root: Path) -> dict:
    import json as _json
    candidates = [Path(__file__).resolve().parent.parent / REGISTRY_REL, root / REGISTRY_REL]
    for path in candidates:
        if path.is_file():
            return _json.loads(path.read_text(encoding="utf-8"))
    raise SystemExit(f"缺 {REGISTRY_REL}：路线单位表不在，无法判定必备项")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def lines(path: Path) -> int:
    try:
        return len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
    except OSError:
        return -1


def _check_hash(root: Path, rel: str, want: str | None, label: str, errs: list[str]) -> Path | None:
    path = (root / rel)
    if not path.is_absolute():
        path = root / rel
    if not path.is_file():
        errs.append(f"{label}: 文件不存在 {rel}")
        return None
    if want and sha256(path) != want:
        errs.append(f"{label}: 哈希与磁盘不一致（文件被改过或记录是编的）")
    return path


def check(root: Path) -> tuple[bool, list[str]]:
    errs: list[str] = []
    ctx_path = root / "task" / "creative_context.json"
    if not ctx_path.is_file():
        return False, ["缺 task/creative_context.json：输入完整性没有记录，视为未注入"]
    try:
        ctx = json.loads(ctx_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return False, [f"creative_context.json 不是合法 JSON: {exc}"]

    skills = ctx.get("skills") or {}
    route = ctx.get("route")
    try:
        registry_meta = load_registry(root)
    except SystemExit as exc:
        return False, [str(exc)]
    registry = registry_meta.get("routes") or {}
    if route not in registry:
        return False, [f"route={route!r} 不在 route-units.json（dance/drama/motion_transfer/galgame）"]
    spec = registry[route]
    required_skills = spec.get("skills") or []
    for name in required_skills:
        entry = skills.get(name)
        if not isinstance(entry, dict):
            errs.append(f"skill {name}: 未记录")
            continue
        rel = entry.get("path")
        if not rel:
            errs.append(f"skill {name}: 缺 path")
            continue
        path = _check_hash(root, rel, entry.get("sha256"), f"skill {name}", errs)
        if path is None:
            continue
        if entry.get("read") != "full":
            errs.append(f"skill {name}: read 不是 full（只读摘要/开头不算）")
        want_lines = entry.get("total_lines")
        if not isinstance(want_lines, int) or lines(path) != want_lines:
            errs.append(f"skill {name}: total_lines 与磁盘行数不符（{want_lines} vs {lines(path)}）")

    assets = ctx.get("materials") or ctx.get("assets") or {}
    images = assets.get("images") or []
    if not images:
        errs.append("assets.images: 一张图都没记录")
    for i, img in enumerate(images, 1):
        rel = img.get("path")
        path = _check_hash(root, rel, img.get("sha256"), f"image {rel or i}", errs) if rel else None
        if path is None:
            errs.append(f"image {i}: 缺 path")
            continue
        if img.get("inspected") is not True:
            errs.append(f"image {rel}: inspected != true")
        if len(str(img.get("what_i_saw") or "").strip()) < MIN_NOTE:
            errs.append(f"image {rel}: what_i_saw 太短，等于没看（要写清图里实际有什么）")

    audio = assets.get("audio") or {}
    if "audio" in (spec.get("materials") or []):
      if not audio:
        errs.append("assets.audio: 未记录")
      else:
        _check_hash(root, audio.get("path"), audio.get("sha256"), "audio", errs) if audio.get("path") else errs.append("audio: 缺 path")
        if audio.get("listened") is not True:
            errs.append("audio: listened != true")
        if len(str(audio.get("what_i_heard") or "").strip()) < MIN_NOTE:
            errs.append("audio: what_i_heard 太短，等于没听")

    for key in spec.get("materials") or []:
        if key in ("images", "audio", "user_constraints"):
            continue
        entry = assets.get(key)
        if isinstance(entry, list):
            if not entry:
                errs.append(f"materials.{key}: 未记录")
            for j, item in enumerate(entry, 1):
                if not isinstance(item, dict) or not item.get("path"):
                    errs.append(f"materials.{key}[{j}]: 缺 path")
                else:
                    _check_hash(root, item.get("path"), item.get("sha256"), f"{key}[{j}]", errs)
            continue
        if not entry:
            errs.append(f"materials.{key}: 未记录")
        elif not entry.get("path"):
            errs.append(f"materials.{key}: 缺 path")
        else:
            _check_hash(root, entry.get("path"), entry.get("sha256"), key, errs)

    for item in assets.get("user_constraints") or []:
        if not item.get("text"):
            errs.append("user_constraints: 有空条目")
    if not (assets.get("user_constraints") or []):
        errs.append("user_constraints: 未记录用户明确约束")

    design = ctx.get("design") or {}
    plans = registry_meta.get("plan_contracts") or {}
    for key in spec.get("design") or []:
        entry = design.get(key) or {}
        default = (plans.get(key) or {}).get("path")
        rel = entry.get("path") or default
        if not rel:
            errs.append(f"design.{key}: 未生成（也没有默认路径）")
            continue
        if entry.get("path") and default:
            declared = Path(entry["path"])
            if not declared.is_absolute():
                declared = root / declared
            if declared.resolve() != (root / default).resolve():
                errs.append(f"design.{key}: 路径 {entry['path']!r} 与路线表默认 {default!r} 不一致")
        path = _check_hash(root, rel, entry.get("sha256"), f"design.{key}", errs)
        if path is not None and entry.get("path") is None:
            errs.append(f"design.{key}: 只找到默认路径文件，manifest 里未记录（请补 path 与 sha256）")
        contract = plans.get(key) or {}
        if contract.get("validator") and not (Path(__file__).resolve().parent.parent / contract["validator"].split()[0]).exists():
            errs.append(f"design.{key}: 路线表登记的校验器 {contract['validator'].split()[0]} 不存在")

    gate = (ctx.get("gate") or {}).get("contract") or {}
    if gate.get("status") != "CONTRACT_PASS":
        errs.append(f"gate.contract: status={gate.get('status')!r}，必须是 CONTRACT_PASS")
    gate_file = gate.get("file")
    if gate_file:
        gp = root / gate_file
        if not gp.is_file():
            errs.append(f"gate.contract.file: {gate_file} 不存在")
        else:
            try:
                payload = json.loads(gp.read_text(encoding="utf-8")) or {}
            except Exception as exc:  # noqa: BLE001
                payload = {}
                errs.append(f"gate.contract.file: 读不出（{exc}）")
            state = payload.get("state") or (payload.get("contract") or {}).get("state")
            if state is None:
                errs.append(f"gate.contract.file: {gate_file} 里没有 state/contract.state，不能当合同通过证据")
            elif state != "CONTRACT_PASS":
                errs.append(f"gate.contract.file: state={state!r}，与 manifest 声明的 CONTRACT_PASS 不符")

    return (not errs), errs


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("用法: check_creative_context.py <项目根>")
        return 2
    root = Path(argv[1]).expanduser().resolve()
    ok, errs = check(root)
    if ok:
        print("CREATIVE-CONTEXT OK 本单元输入完整，可以进入整体设计")
        return 0
    print("CREATIVE-CONTEXT INCOMPLETE")
    for e in errs:
        print("  - " + e)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
