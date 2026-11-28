"""Unicode range helpers.

Config files express coverage as human readable strings such as
``U+0000-02FF`` or ``U+002D``.  Internally everything is a sorted list of
inclusive ``(start, end)`` intervals.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

_RANGE_RE = re.compile(r"^U\+([0-9A-Fa-f]{1,6})(?:-([0-9A-Fa-f]{1,6}))?$")


def parse_range(spec: str) -> tuple[int, int]:
    spec = spec.strip()
    m = _RANGE_RE.match(spec)
    if not m:
        raise ValueError(f"invalid codepoint range {spec!r}; expected e.g. 'U+0000-02FF'")
    start = int(m.group(1), 16)
    end = int(m.group(2), 16) if m.group(2) else start
    if end < start:
        raise ValueError(f"invalid codepoint range {spec!r}: end < start")
    if end > 0x10FFFF:
        raise ValueError(f"invalid codepoint range {spec!r}: beyond U+10FFFF")
    return start, end


@dataclass(frozen=True)
class RangeSet:
    intervals: tuple[tuple[int, int], ...]

    @classmethod
    def parse(cls, specs: Iterable[str]) -> RangeSet:
        parsed = sorted(parse_range(s) for s in specs)
        merged: list[list[int]] = []
        for start, end in parsed:
            if merged and start <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        return cls(tuple((a, b) for a, b in merged))

    def __contains__(self, cp: int) -> bool:
        lo, hi = 0, len(self.intervals) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            start, end = self.intervals[mid]
            if cp < start:
                hi = mid - 1
            elif cp > end:
                lo = mid + 1
            else:
                return True
        return False

    def __bool__(self) -> bool:
        return bool(self.intervals)

    def filter(self, codepoints: Iterable[int]) -> set[int]:
        return {cp for cp in codepoints if cp in self}

    def as_specs(self) -> list[str]:
        out = []
        for start, end in self.intervals:
            out.append(f"U+{start:04X}" if start == end else f"U+{start:04X}-{end:04X}")
        return out

    def subtract(self, other: RangeSet) -> RangeSet:
        if not other:
            return self
        out: list[tuple[int, int]] = []
        for start, end in self.intervals:
            cursor = start
            for o_start, o_end in other.intervals:
                if o_end < cursor:
                    continue
                if o_start > end:
                    break
                if o_start > cursor:
                    out.append((cursor, min(end, o_start - 1)))
                cursor = max(cursor, o_end + 1)
                if cursor > end:
                    break
            if cursor <= end:
                out.append((cursor, end))
        return RangeSet(tuple(out))
