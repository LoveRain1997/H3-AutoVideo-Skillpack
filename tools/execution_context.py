# -*- coding: utf-8 -*-
"""One-shot execution context for a single CLI stage cycle.

The cache only lives while a ``with execution_context.activate()`` block is
running (currently ``h3av task advance``).  There is no process-global cache
and no file on disk: every lookup re-checks the file's stat signature so an
edit made during the same cycle invalidates the previous read/parse result.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import os
from pathlib import Path

_CURRENT = contextvars.ContextVar("h3av_execution_context", default=None)


class ExecutionContext:
    def __init__(self) -> None:
        self._cache: dict[tuple, tuple[tuple, object]] = {}
        self.files_read = 0
        self.bytes_read = 0
        self.reused_reads = 0
        self.memo_hits = 0

    @staticmethod
    def _signature(path: Path) -> tuple | None:
        try:
            st = os.stat(path)
        except OSError:
            return None
        return (st.st_size, st.st_mtime_ns, st.st_ino)

    def read_bytes(self, path: Path) -> bytes:
        path = Path(path)
        resolved = path.resolve()
        sig = self._signature(resolved)
        if sig is None:
            raise FileNotFoundError(str(path))
        key = ("bytes", str(resolved))
        cached = self._cache.get(key)
        if cached is not None and cached[0] == sig:
            self.reused_reads += 1
            return cached[1]  # type: ignore[return-value]
        data = resolved.read_bytes()
        self._cache[key] = (sig, data)
        self.files_read += 1
        self.bytes_read += len(data)
        return data

    def normalized(self, path: Path) -> tuple[bytes, tuple]:
        """CRLF-normalized bytes plus the stat signature they were read under."""
        path = Path(path)
        resolved = path.resolve()
        sig = self._signature(resolved)
        if sig is None:
            raise FileNotFoundError(str(path))
        key = ("normalized", str(resolved))
        cached = self._cache.get(key)
        if cached is not None and cached[0] == sig:
            self.reused_reads += 1
            return cached[1], sig  # type: ignore[return-value]
        data = resolved.read_bytes().replace(b"\r\n", b"\n")
        self._cache[key] = (sig, data)
        self.files_read += 1
        self.bytes_read += len(data)
        return data, sig

    def digest(self, path: Path, *, normalized: bool = False) -> str:
        resolved = Path(path).resolve()
        sig = self._signature(resolved)
        if sig is None:
            raise FileNotFoundError(str(path))
        key = ("digest", str(resolved), bool(normalized))
        cached = self._cache.get(key)
        if cached is not None and cached[0] == sig:
            self.reused_reads += 1
            return cached[1]  # type: ignore[return-value]
        if normalized:
            data = self.read_bytes(resolved).replace(b"\r\n", b"\n")
        else:
            data = self.read_bytes(resolved)
        digest = hashlib.sha256(data).hexdigest()
        self._cache[key] = (sig, digest)
        return digest

    def memo(self, key, dependencies, producer):
        """Memoize ``producer`` until any dependency's stat signature changes."""
        deps = tuple(str(Path(p).resolve()) for p in dependencies)
        sigs = tuple(self._signature(Path(p)) for p in deps)
        full_key = ("memo", key, deps)
        cached = self._cache.get(full_key)
        if cached is not None and cached[0] == sigs:
            self.memo_hits += 1
            self.reused_reads += 1
            return cached[1]
        value = producer()
        self._cache[full_key] = (sigs, value)
        return value

    def stats(self) -> dict:
        return {
            "context_files_read": self.files_read,
            "context_bytes_read": self.bytes_read,
            "context_reused_reads": self.reused_reads,
            "context_memo_hits": self.memo_hits,
        }


@contextlib.contextmanager
def activate():
    ctx = ExecutionContext()
    token = _CURRENT.set(ctx)
    try:
        yield ctx
    finally:
        _CURRENT.reset(token)


def current() -> ExecutionContext | None:
    return _CURRENT.get()


def read_bytes(path: Path) -> bytes:
    ctx = current()
    return ctx.read_bytes(Path(path)) if ctx is not None else Path(path).read_bytes()


def normalized(path: Path) -> bytes:
    ctx = current()
    if ctx is not None:
        data, _ = ctx.normalized(Path(path))
        return data
    return Path(path).read_bytes().replace(b"\r\n", b"\n")


def digest(path: Path, *, normalized: bool = False) -> str:
    ctx = current()
    if ctx is not None:
        return ctx.digest(Path(path), normalized=normalized)
    data = Path(path).read_bytes()
    if normalized:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()