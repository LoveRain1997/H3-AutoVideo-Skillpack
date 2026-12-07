#!/usr/bin/env python3
"""从 ComfyUI 导出的 PNG 里取回内嵌工作流（tEXt / zTXt / iTXt 元数据）。

这不是图片反推：不调用视觉模型、不猜测画面内容，只读取 PNG 文件里**原本就写着**的
`prompt`（API 格式工作流）与 `workflow`（界面格式工作流）文本块。

输出纪律（契约见 references/workflow-preflight-contract.md）:
- 两种格式分别识别，不混为一谈；块名与实际结构不一致时以结构为准并告警；
- 记录每个结果的来源（块名 / 编码方式）与解析状态；
- 数据损坏时明确报告，不伪造完整工作流；
- 提取结果只作为待审查输入，不自动执行、不自动写 project.json。

用法:
  python tools/read_comfy_png.py shot.png                 # 打印摘要
  python tools/read_comfy_png.py shot.png --json          # 机器可读
  python tools/read_comfy_png.py shot.png --out-dir task/ # 落盘 api / ui 两份 json
  python tools/read_comfy_png.py shot.png --out-dir task/ --force   # 覆盖已存在文件

退出码: 0 至少恢复一份可解析工作流；1 无元数据或全部损坏；2 不是 PNG / 读不了。
"""
from __future__ import annotations

import argparse
import json
import zlib
from pathlib import Path

PNG_SIG = b"\x89PNG\r\n\x1a\n"
# ComfyUI 写的是小写；个别工具用大写，统一按小写比对
WORKFLOW_KEYS = ("prompt", "workflow")
FOREIGN_KEYS = ("parameters", "Comment", "Description")   # A1111 / 其他工具
TEXT_CHUNKS = ("tEXt", "zTXt", "iTXt")


def iter_chunks(data: bytes):
    if not data.startswith(PNG_SIG):
        raise ValueError("不是 PNG 文件（缺 89 50 4E 47 签名）")
    i, n = 8, len(data)
    while i + 8 <= n:
        length = int.from_bytes(data[i:i + 4], "big")
        ctype = data[i + 4:i + 8].decode("latin-1")
        body = data[i + 8:i + 8 + length]
        if len(body) != length:
            raise ValueError(f"数据块 {ctype} 被截断（声明 {length} 字节，实际 {len(body)}）")
        yield ctype, body
        i += 12 + length


def decode_text_chunks(data: bytes) -> tuple[dict[str, str], list[str], list[str]]:
    """返回 (texts, duplicated, warnings)。"""
    texts: dict[str, str] = {}
    duplicated: list[str] = []
    warnings: list[str] = []
    for ctype, body in iter_chunks(data):
        if ctype not in TEXT_CHUNKS:
            continue
        try:
            if ctype == "tEXt":
                raw_key, _, raw_val = body.partition(b"\x00")
                key, val = raw_key.decode("latin-1"), raw_val.decode("latin-1")
            elif ctype == "zTXt":
                raw_key, _, rest = body.partition(b"\x00")
                if not rest:
                    warnings.append("zTXt 块缺压缩标记，已跳过")
                    continue
                method, payload = rest[0], rest[1:]
                if method != 0:
                    warnings.append(f"zTXt 压缩方式 {method} 不支持，已跳过")
                    continue
                key = raw_key.decode("latin-1")
                val = zlib.decompress(payload).decode("latin-1")
            else:  # iTXt
                raw_key, _, rest = body.partition(b"\x00")
                if len(rest) < 2:
                    warnings.append("iTXt 块头不完整，已跳过")
                    continue
                compressed, _, rest = rest[0], rest[1], rest[2:]
                _lang, _, rest = rest.partition(b"\x00")
                _tkey, _, payload = rest.partition(b"\x00")
                val = zlib.decompress(payload) if compressed else payload
                key = raw_key.decode("latin-1")
                val = val.decode("utf-8", "replace")
        except (zlib.error, UnicodeDecodeError) as e:
            warnings.append(f"{ctype} 块解码失败：{e}")
            continue
        if key in texts and texts[key] != val:
            duplicated.append(key)
        texts.setdefault(key, val)
    return texts, duplicated, warnings


def detect_format(obj) -> str:
    if isinstance(obj, dict) and isinstance(obj.get("nodes"), list):
        return "ui"
    if (isinstance(obj, dict) and obj
            and all(isinstance(v, dict) and "class_type" in v for v in obj.values())):
        return "api"
    return "unknown"


def parse_block(raw: str) -> dict:
    try:
        obj = json.loads(raw)
    except ValueError as e:
        return {"present": True, "parsed": False, "format": "unknown",
                "reason": f"JSON 解析失败：{e}"}
    fmt = detect_format(obj)
    info = {"present": True, "parsed": fmt != "unknown", "format": fmt}
    if fmt == "api":
        info["node_count"] = len(obj)
        info["output_classes"] = sorted({v.get("class_type") for v in obj.values()
                                         if v.get("class_type") in
                                         ("SaveVideo", "SaveImage", "VHS_VideoCombine",
                                          "CreateVideo")})
    elif fmt == "ui":
        info["node_count"] = len(obj.get("nodes") or [])
    else:
        info["reason"] = "结构既不是 API（{id:{class_type}}）也不是界面格式（nodes/links）"
    return info


def extract(path: Path) -> dict:
    data = path.read_bytes()
    texts, duplicated, warnings = decode_text_chunks(data)
    lowered = {k.lower(): (k, v) for k, v in texts.items()}

    result: dict = {"file": str(path), "png": True, "chunks": sorted(texts.keys()),
                    "trust": "untrusted_input", "warnings": list(warnings)}
    if duplicated:
        result["warnings"].append(f"重复文本块（同名不同内容）：{', '.join(duplicated)}")

    for key in WORKFLOW_KEYS:
        hit = lowered.get(key)
        if not hit:
            result[key] = {"present": False}
            continue
        real_key, raw = hit
        info = parse_block(raw)
        info["source_chunk"] = real_key
        info["bytes"] = len(raw.encode("utf-8"))
        expected = "api" if key == "prompt" else "ui"
        if info.get("parsed") and info.get("format") != expected:
            result["warnings"].append(
                f"块 {real_key!r} 的结构是 {info['format']}，与块名预期 {expected} 不一致；"
                f"以结构为准，未混用")
        result[key] = info
        result[key]["raw"] = raw

    for key in FOREIGN_KEYS:
        hit = lowered.get(key.lower())
        if hit:
            result["warnings"].append(
                f"发现非 ComfyUI 元数据块 {hit[0]!r}（可能来自 A1111 等工具），未解析")

    recovered = [k for k in WORKFLOW_KEYS
                 if result.get(k, {}).get("present") and result.get(k, {}).get("parsed")]
    result["recovered"] = recovered
    if not recovered:
        result["warnings"].append("没有可用的 ComfyUI 工作流元数据"
                                  "（块缺失或全部解析失败）")
    return result


def write_outputs(result: dict, out_dir: Path, force: bool) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(result["file"]).stem
    written: list[Path] = []
    for key, suffix in (("prompt", "api"), ("workflow", "ui")):
        info = result.get(key) or {}
        if not info.get("present") or not info.get("parsed"):
            continue
        target = out_dir / f"{stem}.{suffix}.json"
        if target.exists() and not force:
            result["warnings"].append(f"{target} 已存在，未覆盖（需 --force）")
            continue
        try:
            obj = json.loads(info["raw"])
        except ValueError:
            continue
        target.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        written.append(target)
    return written


def summarize(result: dict, written: list[Path]) -> str:
    lines = [f"文件: {Path(result['file']).name}",
             f"文本块: {', '.join(result['chunks']) or '（无）'}"]
    for key, label in (("prompt", "API 工作流 (prompt)"), ("workflow", "界面工作流 (workflow)")):
        info = result.get(key) or {}
        if not info.get("present"):
            lines.append(f"- {label}: 缺失")
        elif not info.get("parsed"):
            lines.append(f"- {label}: 解析失败（{info.get('reason', '未知原因')}）")
        else:
            extra = f"，{info.get('node_count')} 节点" if info.get("node_count") is not None else ""
            lines.append(f"- {label}: 已恢复（{info.get('format')}{extra}，"
                         f"来源块 {info.get('source_chunk')}）")
    if written:
        lines.append("落盘: " + ", ".join(str(p) for p in written))
    lines.append("提醒：提取结果是待审查输入，不会自动执行；"
                 "使用前先跑 tools/verify_workflow_inputs.py")
    for w in result.get("warnings", []):
        lines.append(f"WARN: {w}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", help="ComfyUI 导出的 PNG")
    ap.add_argument("--out-dir", help="把恢复出的工作流写到这里（<stem>.api.json / .ui.json）")
    ap.add_argument("--force", action="store_true", help="允许覆盖已存在的输出文件")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON（不外泄 raw）")
    ap.add_argument("--keep-raw", action="store_true", help="--json 时保留 raw 文本")
    a = ap.parse_args()

    path = Path(a.image)
    try:
        result = extract(path)
    except (OSError, ValueError) as e:
        print(f"ERROR: {path} 读取失败：{e}")
        return 2

    written: list[Path] = []
    if a.out_dir:
        written = write_outputs(result, Path(a.out_dir), a.force)

    if a.json:
        payload = {k: v for k, v in result.items()
                   if k not in ("prompt", "workflow")}
        for key in ("prompt", "workflow"):
            info = dict(result.get(key) or {})
            if not a.keep_raw:
                info.pop("raw", None)
            payload[key] = info
        payload["written"] = [str(p) for p in written]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(summarize(result, written))

    return 0 if result["recovered"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
