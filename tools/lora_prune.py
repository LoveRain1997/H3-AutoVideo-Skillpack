#!/usr/bin/env python3
"""受控 LoRA 剪枝（lora-derivation/v1）。

只允许删除用户明确确认舍弃的目标层；保留张量必须 byte-identical；
原始文件永不覆盖。用标准库解析 safetensors 头，不依赖 torch。
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

SCHEMA = "lora-derivation/v1"


class PruneError(ValueError):
    pass


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_header(path: str | Path) -> tuple[dict, int]:
    p = Path(path)
    with p.open("rb") as fh:
        raw = fh.read(8)
        if len(raw) != 8:
            raise PruneError("不是合法 safetensors：文件头不足 8 字节")
        (length,) = struct.unpack("<Q", raw)
        if length <= 0 or length > p.stat().st_size - 8:
            raise PruneError("不是合法 safetensors：header 长度越界")
        header = json.loads(fh.read(length).decode("utf-8"))
    if not isinstance(header, dict):
        raise PruneError("不是合法 safetensors：header 不是对象")
    return header, 8 + length


def _tensors(header: dict) -> dict:
    return {k: v for k, v in header.items()
            if k != "__metadata__" and isinstance(v, dict) and "data_offsets" in v}


def _matches(pattern: str, name: str) -> bool:
    if pattern.endswith("*"):
        return name.startswith(pattern[:-1])
    return name == pattern or name.startswith(pattern + ".")


def tensor_names(path: str | Path) -> list[str]:
    header, _ = read_header(path)
    return sorted(_tensors(header))


def prune(source: str | Path, derived: str | Path, remove_targets: list[str], *,
          user_confirmed: bool = False, reason: str = "") -> dict:
    src = Path(source)
    dst = Path(derived)
    if not user_confirmed:
        raise PruneError("E_PRUNE_NOT_CONFIRMED: 剪枝必须显式 user_confirmed=true")
    if not remove_targets:
        raise PruneError("E_PRUNE_NO_TARGET: 没有要删除的目标层")
    if dst.resolve() == src.resolve():
        raise PruneError("E_PRUNE_OVERWRITE_SOURCE: 派生文件不得覆盖原始文件")
    if dst.exists():
        raise PruneError("E_PRUNE_DEST_EXISTS: 派生文件已存在，不覆盖")

    header, data_start = read_header(src)
    tensors = _tensors(header)
    removed = sorted(n for n in tensors if any(_matches(p, n) for p in remove_targets))
    retained = sorted((n for n in tensors if n not in removed),
                      key=lambda n: tensors[n]["data_offsets"][0])
    if not removed:
        raise PruneError("E_PRUNE_NO_MATCH: 目标层在 LoRA 中不存在")

    new_header: dict = {}
    if "__metadata__" in header:
        new_header["__metadata__"] = header["__metadata__"]
    offset = 0
    layout = []
    for name in retained:
        item = dict(tensors[name])
        start, end = item["data_offsets"]
        size = int(end) - int(start)
        item["data_offsets"] = [offset, offset + size]
        new_header[name] = item
        layout.append((name, int(start), int(end), offset))
        offset += size

    raw_header = json.dumps(new_header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    pad = (-len(raw_header)) % 8
    raw_header += b" " * pad

    src_hash = file_sha256(src)
    retained_before = {}
    with src.open("rb") as sf, dst.open("wb") as df:
        df.write(struct.pack("<Q", len(raw_header)))
        df.write(raw_header)
        for name, start, end, _ in layout:
            sf.seek(data_start + start)
            chunk = sf.read(end - start)
            retained_before[name] = hashlib.sha256(chunk).hexdigest()
            df.write(chunk)

    # 回读并逐张量比对，绝不假定复制成功
    out_header, out_start = read_header(dst)
    out_tensors = _tensors(out_header)
    if set(out_tensors) != set(retained):
        raise PruneError("E_PRUNE_READBACK: 派生文件张量集合不一致")
    with dst.open("rb") as df:
        for name in retained:
            start, end = out_tensors[name]["data_offsets"]
            df.seek(out_start + start)
            if hashlib.sha256(df.read(end - start)).hexdigest() != retained_before[name]:
                raise PruneError(f"E_PRUNE_INTEGRITY: 保留张量 {name} 不是 byte-identical")

    return {
        "schema": SCHEMA,
        "source": {"path": str(src), "sha256": src_hash, "tensor_count": len(tensors)},
        "derived": {"path": str(dst), "sha256": file_sha256(dst), "tensor_count": len(retained)},
        "removed_targets": list(remove_targets),
        "removed_tensor_count": len(removed),
        "retained_tensor_count": len(retained),
        "retained_tensor_integrity": "byte_identical",
        "compatible_runtime": [],
        "reason": reason,
        "user_confirmed": True,
        "removed_tensor_names": removed,
    }
