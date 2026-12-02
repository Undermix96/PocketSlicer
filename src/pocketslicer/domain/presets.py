"""Presets from PrusaSlicer config bundles, job config merge and overrides (pure, D22-D24).

Bundle format and preset contents: docs/research/2026-11-30-p4-profiles.md; measured behaviour:
docs/ENGINE.md §3.6.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from enum import StrEnum

from pocketslicer.domain.options import OptionSchema, is_single_line, valid_value

# Do not break (D23): these keys never reach a job config. `post_process` runs programs inside
# the container; the print host keys can hold credentials. Dropped on read, refused as overrides,
# never returned by the API and never logged. Tied to the pinned engine (D3): review on upgrade.
# The `octoprint_*` names are legacy aliases the engine still maps to the print host keys
# (`handle_legacy` in PrintConfig.cpp, 2.9.7): an old bundle can carry an API key under them (D30).
DENIED_KEYS = frozenset(
    {
        "post_process",
        "host_type",
        "print_host",
        "octoprint_apikey",
        "octoprint_host",
        "octoprint_cafile",
    }
)
DENIED_PREFIXES = ("printhost_",)
# Do not break (D25): values the app needs whatever the presets say. Klipper reads only plain-text
# G-code, and the statistics are parsed from text. Set last in every job config; never overridable.
FIXED_VALUES = {"binary_gcode": "0"}

# Do not break (D30): the engine reads these values without "%" as fractions and multiplies them
# by 100 (`handle_legacy`, 2.9.7): `fill_density = 1` would print solid. Overrides need the "%".
PERCENT_SIGN_REQUIRED = frozenset({"fill_density"})
# Do not break (D30): exact values the engine silently rewrites (`handle_legacy`, 2.9.7), refused
# as overrides so the G-code never differs from what was asked. Other legacy rewrites are already
# refused by the schema (closed enums, unknown keys); tests/test_backend_bugs_b1_b4.py checks it.
# Values with blanks around them are already refused by valid_value.
REWRITTEN_VALUES = frozenset(
    {("perimeter_acceleration", "25"), ("infill_acceleration", "50"), ("skirt_height", "-1")}
)

MAX_OVERRIDES = 500  # D55 (was 1000)

_SECTION = re.compile(r"\[(?P<type>[a-z_]+):(?P<name>.+)\]")
_KEY = re.compile(r"[a-z0-9_]+", re.ASCII)
# What the engine's ini reader trims around keys and values (C isspace).
_BLANKS = " \t\r\v\f"


class PresetType(StrEnum):
    """FFF preset types, in merge order (D22)."""

    PRINTER = "printer"
    FILAMENT = "filament"
    PRINT = "print"


MERGE_ORDER = (PresetType.PRINTER, PresetType.FILAMENT, PresetType.PRINT)
_TYPES = frozenset(t.value for t in PresetType)


def is_denied(key: str) -> bool:
    return key in DENIED_KEYS or key.startswith(DENIED_PREFIXES)


@dataclass(frozen=True)
class Preset:
    id: str
    type: PresetType
    name: str
    source: str
    values: Mapping[str, str]


@dataclass(frozen=True)
class Bundle:
    """Presets read from one file. `is_bundle` is False for a file with no FFF preset section,
    such as a P2 single-file profile ("Export Config"), which gets a warning instead (D22)."""

    presets: tuple[Preset, ...]
    is_bundle: bool


def preset_id(source: str, preset_type: PresetType, name: str) -> str:
    """Stable id of a preset: same file, type and name give the same id across restarts."""
    digest = hashlib.sha256(f"{source}\0{preset_type.value}\0{name}".encode()).hexdigest()
    return digest[:16]


def parse_bundle(text: str, source: str) -> Bundle:
    """FFF presets of a config bundle. SLA, physical printer and `[presets]` sections are
    ignored; denied keys are dropped (D23). A later section with the same type and name wins."""
    sections: dict[tuple[PresetType, str], dict[str, str]] = {}
    current: dict[str, str] | None = None
    # Do not break: split on LF only, like the engine. str.splitlines() would also split on
    # U+2028 and other separators inside a value and let it inject keys (independent review).
    for raw in text.removeprefix("﻿").split("\n"):
        line = raw.strip(_BLANKS)
        if not line or line[0] in "#;":
            continue
        if line.startswith("["):
            current = None
            m = _SECTION.fullmatch(line)
            name = m.group("name").strip(_BLANKS) if m else ""
            if m and m.group("type") in _TYPES and name:
                section = (PresetType(m.group("type")), name)
                current = sections[section] = {}
            continue
        if current is None or "=" not in line:
            continue
        key, value = (part.strip(_BLANKS) for part in line.split("=", 1))
        if _KEY.fullmatch(key) and not is_denied(key):
            current[key] = value
    presets = tuple(
        Preset(preset_id(source, t, name), t, name, source, values)
        for (t, name), values in sections.items()
    )
    return Bundle(presets=presets, is_bundle=bool(sections))


def merge(
    printer: Mapping[str, str],
    filament: Mapping[str, str],
    print_: Mapping[str, str],
    overrides: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Merged presets: printer, filament, print, overrides; later wins (D22). No denied keys."""
    config: dict[str, str] = {}
    for layer in (printer, filament, print_, overrides or {}):
        config.update(layer)
    return {k: v for k, v in config.items() if not is_denied(k)}


def job_config(merged: Mapping[str, str], overrides: Mapping[str, str]) -> dict[str, str]:
    """The config a job is sliced with: merged presets, overrides, then the fixed values (D25)."""
    config = {**merged, **overrides, **FIXED_VALUES}
    return {k: v for k, v in config.items() if not is_denied(k)}


class OverrideError(StrEnum):
    """Why overrides were refused. Stable codes: the UI translates them (D18)."""

    INVALID = "invalid_overrides"
    UNKNOWN_PARAMETER = "unknown_parameter"
    NOT_ALLOWED = "parameter_not_allowed"
    INVALID_VALUE = "invalid_parameter_value"


class OverrideRejectedError(Exception):
    def __init__(self, code: OverrideError, key: str | None = None) -> None:
        super().__init__(code.value)
        self.code = code
        self.key = key


def validate_overrides(
    raw: object, available: Collection[str], schema: OptionSchema
) -> dict[str, str]:
    """Overrides as `{key: value}` strings, checked against the selected presets and the schema.

    Raises OverrideRejectedError with the first offending key. A key must exist in the merged
    presets (`available`) and in the schema, must not be denied, and its value must be valid (D23,
    D24). Values must be JSON strings: numbers are refused so their text form is never guessed.
    """
    if not isinstance(raw, dict) or len(raw) > MAX_OVERRIDES:
        raise OverrideRejectedError(OverrideError.INVALID)
    result: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise OverrideRejectedError(OverrideError.INVALID)
        if not _KEY.fullmatch(key):
            # Not a PrusaSlicer key: refused without echoing it (it may not even be valid UTF-8).
            raise OverrideRejectedError(OverrideError.INVALID)
        if is_denied(key) or key in FIXED_VALUES:
            raise OverrideRejectedError(OverrideError.NOT_ALLOWED, key)
        spec = schema.options.get(key)
        if spec is None or key not in available:
            raise OverrideRejectedError(OverrideError.UNKNOWN_PARAMETER, key)
        if (
            not valid_value(spec, value)
            or (key in PERCENT_SIGN_REQUIRED and not value.endswith("%"))
            or (key, value) in REWRITTEN_VALUES
        ):
            raise OverrideRejectedError(OverrideError.INVALID_VALUE, key)
        result[key] = value
    return result


def render_ini(config: Mapping[str, str]) -> str:
    """The job config file passed to the engine with a single `--load` (D22)."""
    lines = ["# Job config generated by PocketSlicer (D22). Not a user file."]
    for key, value in config.items():
        # Defensive: preset values come from line-based parsing, overrides from validate_overrides.
        if not _KEY.fullmatch(key) or not is_single_line(value) or is_denied(key):
            raise ValueError("unsafe config line")
        lines.append(f"{key} = {value}")
    return "\n".join(lines) + "\n"
