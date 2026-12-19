# -*- coding: utf-8 -*-
"""Shared time conversion boundaries for deterministic checks and compilation.

Three quantities are kept distinct and converted in one place:
- audio measurement values (seconds from real analysis, kept as Decimal)
- video frames (integer frame index with an exact rational fps)
- H3 prompt timecodes (`MM:SS.mmm`, integer milliseconds)

Audio analysis precision is not rounded to milliseconds inside the fact store;
only the final H3 serialization formats to milliseconds.
"""
from __future__ import annotations

import re
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from fractions import Fraction

_CLOCK = re.compile(r"(?:At\s+)?(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?")


def to_decimal(value, *, field: str = "value") -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be numeric, not bool")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, Fraction):
        return Decimal(value.numerator) / Decimal(value.denominator)
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            return Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError(f"{field} is not a decimal number: {value!r}") from exc
    raise ValueError(f"{field} is not numeric: {type(value).__name__}")


def parse_fps(value) -> Fraction:
    """Accept 24, 23.976, '24000/1001', Fraction — always an exact rational."""
    if isinstance(value, bool):
        raise ValueError("fps must be numeric, not bool")
    if isinstance(value, Fraction):
        return value
    if isinstance(value, int):
        return Fraction(value, 1)
    if isinstance(value, str) and "/" in value:
        num, den = value.split("/", 1)
        return Fraction(int(num.strip()), int(den.strip()))
    dec = to_decimal(value, field="fps")
    return Fraction(dec)


def seconds_to_ms(seconds) -> int:
    """Round an audio/video seconds value to the nearest integer millisecond."""
    ms = to_decimal(seconds, field="seconds") * Decimal(1000)
    return int(ms.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def ms_to_seconds(ms) -> Decimal:
    return Decimal(int(ms)) / Decimal(1000)


def frame_to_ms(frame, fps) -> int:
    """Frame index → milliseconds without binary float drift."""
    if isinstance(frame, bool) or int(frame) != frame:
        raise ValueError("frame must be an integer frame index")
    rate = parse_fps(fps)
    return seconds_to_ms(Decimal(int(frame)) * Decimal(rate.denominator) / Decimal(rate.numerator))


def ms_to_frame(ms, fps, *, rounding: str = "floor") -> int:
    rate = parse_fps(fps)
    exact = Decimal(int(ms)) * Decimal(rate.numerator) / (Decimal(1000) * Decimal(rate.denominator))
    if rounding == "floor":
        return int(exact // 1)
    return int(exact.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_clock_ms(text: str) -> int | None:
    """Parse `MM:SS.mmm` (optionally prefixed with `At `) into milliseconds."""
    if not isinstance(text, str):
        return None
    m = _CLOCK.search(text)
    if not m:
        return None
    minutes, seconds, milli = m.group(1), m.group(2), m.group(3) or "0"
    if int(seconds) >= 60:
        return None
    return (int(minutes) * 60 + int(seconds)) * 1000 + int(milli.ljust(3, "0"))


def format_h3_ms(ms) -> str:
    """Serialization boundary: integer ms → `MM:SS.mmm`."""
    value = int(ms)
    if value < 0:
        raise ValueError("negative timecode cannot be serialized for H3")
    minutes, rem = divmod(value, 60000)
    seconds, milli = divmod(rem, 1000)
    return f"{minutes:02d}:{seconds:02d}.{milli:03d}"


def within_window(value_ms, start_ms, end_ms, *, eps_ms: int = 0) -> bool:
    """Single interval legality check shared by compilers and validators."""
    return int(start_ms) - eps_ms <= int(value_ms) <= int(end_ms) + eps_ms