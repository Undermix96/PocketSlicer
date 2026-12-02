"""Option schema and value validation for parameter overrides (pure, D24).

The schema is generated from the PrusaSlicer source (`pocketslicer.tools.option_schema_gen`);
this module only interprets it. Do not break (R13, docs/ENGINE.md §3.6): the engine accepts some
invalid values with exit 0 (`temperature = abc` becomes 0 and turns the heater off), so every
override must pass `valid_value` before it reaches a job config.

Accepted forms are the ones PrusaSlicer writes when it saves a config, which is stricter than what
it reads. Cross-parameter rules (layer height vs nozzle) stay with the engine (R11).
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

# Longest accepted override value. Custom G-code fields are the longest real values.
MAX_VALUE_LENGTH = 16384  # D55 (was 65536)

# Do not break: ASCII digits only. Python's float() reads Unicode digits ("٢٠٠"), which the
# engine reads as 0 (heater off, found by the independent review 2026-11-30).
_NUM = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_INT = re.compile(r"[+-]?[0-9]+", re.ASCII)
_FLOAT = re.compile(_NUM, re.ASCII)
_PERCENT = re.compile(rf"({_NUM})%?", re.ASCII)
_POINT = re.compile(rf"({_NUM})x({_NUM})", re.ASCII)
_POINT3 = re.compile(rf"{_NUM},{_NUM},{_NUM}", re.ASCII)
_OPEN_ENUM = re.compile(r"[A-Za-z0-9_\-]+", re.ASCII)
# PrusaSlicer stores ints as 32-bit; larger values make the engine fail.
_INT_MIN, _INT_MAX = -(2**31), 2**31 - 1
# Characters that end a line for any reader of the job config (the engine splits on LF only, but
# Python's splitlines() also on these). TAB is allowed: PrusaSlicer writes it as is in G-code.
_LINE_BREAKS = frozenset(
    {chr(c) for c in range(0x20) if c != 0x09} | {"\x7f", "\x85", chr(0x2028), chr(0x2029)}
)

_VECTOR_BASE = {
    "bools": "bool",
    "ints": "int",
    "floats": "float",
    "percents": "percent",
    "floats_or_percents": "float_or_percent",
    "enums": "enum",
    "points": "point",
}
SCALAR_TYPES = frozenset(
    {
        "bool",
        "int",
        "float",
        "percent",
        "float_or_percent",
        "enum",
        "string",
        "strings",
        "point",
        "point3",
    }
)


@dataclass(frozen=True)
class OptionSpec:
    type: str
    nullable: bool = False
    min: float | None = None
    max: float | None = None
    enum: frozenset[str] | None = None

    @property
    def is_vector(self) -> bool:
        return self.type in _VECTOR_BASE


@dataclass(frozen=True)
class OptionSchema:
    options: Mapping[str, OptionSpec]
    preset_keys: Mapping[str, frozenset[str]]


class SchemaFormatError(ValueError):
    """The schema data does not have the expected shape."""


def parse_schema(data: Mapping[str, Any]) -> OptionSchema:
    """Schema object from the generated JSON data."""
    try:
        options = {}
        for key, raw in data["options"].items():
            spec_type = raw["type"]
            if spec_type not in SCALAR_TYPES and spec_type not in _VECTOR_BASE:
                raise SchemaFormatError(f"unknown type {spec_type}")
            enum = raw.get("enum")
            options[key] = OptionSpec(
                type=spec_type,
                nullable=bool(raw.get("nullable", False)),
                min=None if raw.get("min") is None else float(raw["min"]),
                max=None if raw.get("max") is None else float(raw["max"]),
                enum=None if enum is None else frozenset(str(v) for v in enum),
            )
        preset_keys = {t: frozenset(keys) for t, keys in data["preset_keys"].items()}
    except (KeyError, TypeError, AttributeError) as exc:
        raise SchemaFormatError(type(exc).__name__) from exc
    return OptionSchema(options=options, preset_keys=preset_keys)


def is_single_line(value: str) -> bool:
    """No line break or control character but TAB: a value can never start a new `.ini` line
    (D23), for the engine or for any other reader. Lone surrogates (not valid UTF-8, so not
    writable) are refused too."""
    return not any(c in _LINE_BREAKS or 0xD800 <= ord(c) <= 0xDFFF for c in value)


def _in_range(spec: OptionSpec, number: float) -> bool:
    if not math.isfinite(number):
        return False
    if spec.min is not None and number < spec.min:
        return False
    return not (spec.max is not None and number > spec.max)


def _valid_scalar(spec: OptionSpec, kind: str, value: str) -> bool:
    match kind:
        case "bool":
            return value in ("0", "1")
        case "int":
            if _INT.fullmatch(value) is None or not _INT_MIN <= int(value) <= _INT_MAX:
                return False
            return _in_range(spec, float(value))
        case "float":
            return _FLOAT.fullmatch(value) is not None and _in_range(spec, float(value))
        case "percent" | "float_or_percent":
            m = _PERCENT.fullmatch(value)
            return m is not None and _in_range(spec, float(m.group(1)))
        case "enum":
            if spec.enum is None:  # open enum: values are suggestions only
                return _OPEN_ENUM.fullmatch(value) is not None
            return value in spec.enum
        case "point":
            m = _POINT.fullmatch(value)
            return m is not None and all(math.isfinite(float(g)) for g in m.groups())
        case "point3":
            return _POINT3.fullmatch(value) is not None
        case "string" | "strings":
            return True  # any single line; PrusaSlicer's own escaping is kept as written
    return False


def valid_value(spec: OptionSpec, value: str) -> bool:
    """True if `value` is a valid serialized value for the option."""
    if len(value) > MAX_VALUE_LENGTH or not is_single_line(value):
        return False
    if not spec.is_vector:
        if value == "nil" and spec.nullable:
            return True
        return _valid_scalar(spec, spec.type, value)
    base = _VECTOR_BASE[spec.type]
    # Do not break: strip ASCII blanks only. str.strip() also removes Unicode spaces (NBSP), and the
    # engine reads "<NBSP>215" as 0 (heater off; independent review 2026-11-30). An empty value is
    # refused too: the engine replaces an empty `temperature` with its default (ENGINE.md §3.6).
    items = [item.strip(" \t") for item in value.split(",")]
    for item in items:
        if item == "nil" and spec.nullable:
            continue
        if not item or not _valid_scalar(spec, base, item):
            return False
    return True
