"""Statistics written by PrusaSlicer in the G-code comments (pure).

Exact lines measured on 2.9.7: docs/ENGINE.md §3.3. Values are recomputed from the G-code on
each request, never stored (derived data).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_TIME = re.compile(r"^; estimated printing time \(normal mode\) = (.+)$")
_FILAMENT = re.compile(r"^; filament used \[(mm|g|cm3)\] = (.+)$")
_DURATION_PART = re.compile(r"(\d+)\s*([dhms])")
_SECONDS = {"d": 86400, "h": 3600, "m": 60, "s": 1}


@dataclass(frozen=True)
class GcodeStats:
    print_time_s: int | None = None
    filament_mm: float | None = None
    filament_g: float | None = None
    filament_cm3: float | None = None


def parse_duration(text: str) -> int | None:
    """'1d 2h 3m 4s' style durations to seconds; None if nothing matches."""
    parts = _DURATION_PART.findall(text)
    if not parts:
        return None
    return sum(int(value) * _SECONDS[unit] for value, unit in parts)


def _sum_values(text: str) -> float | None:
    """One value per extruder, comma separated; returns their sum."""
    total = 0.0
    found = False
    for raw in text.split(","):
        raw = raw.strip()
        if not raw:
            continue
        try:
            total += float(raw)
        except ValueError:
            return None
        found = True
    return total if found else None


def parse_stats(lines: list[str]) -> GcodeStats:
    """Reads the statistics comments from the end of a G-code file."""
    time_s: int | None = None
    values: dict[str, float | None] = {}
    for line in lines:
        line = line.rstrip("\r\n")
        if time_s is None and (m := _TIME.match(line)):
            time_s = parse_duration(m.group(1))
        elif m := _FILAMENT.match(line):
            values.setdefault(m.group(1), _sum_values(m.group(2)))
    return GcodeStats(
        print_time_s=time_s,
        filament_mm=values.get("mm"),
        filament_g=values.get("g"),
        filament_cm3=values.get("cm3"),
    )
