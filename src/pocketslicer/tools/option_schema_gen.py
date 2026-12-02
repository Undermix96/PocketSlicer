"""Generate the option schema from the PrusaSlicer source at the pinned tag (D24).

The output, `src/pocketslicer/data/option_schema.json`, is generated: never edit it by hand.
Regenerate it, and review the diff, whenever the engine version changes (D3). From the repo root,
with the two source files fetched at the pinned tag (`src/libslic3r/PrintConfig.cpp` and
`src/libslic3r/Preset.cpp` of prusa3d/PrusaSlicer, for example with
`gh api -H "Accept: application/vnd.github.raw"`
`"repos/prusa3d/PrusaSlicer/contents/<path>?ref=<tag>"`):

    uv run python -m pocketslicer.tools.option_schema_gen PrintConfig.cpp Preset.cpp
        --tag version_2.9.7 --out src/pocketslicer/data/option_schema.json

The source is only read as text: nothing is linked or copied into the app (D12). Labels, tooltips
and units are display text and are not copied (D18). Facts behind the rules below:
docs/research/2026-11-30-p4-profiles.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TYPES = {
    "coBool": "bool",
    "coBools": "bools",
    "coInt": "int",
    "coInts": "ints",
    "coFloat": "float",
    "coFloats": "floats",
    "coPercent": "percent",
    "coPercents": "percents",
    "coFloatOrPercent": "float_or_percent",
    "coFloatsOrPercents": "floats_or_percents",
    "coEnum": "enum",
    "coEnums": "enums",
    "coString": "string",
    "coStrings": "strings",
    "coPoint": "point",
    "coPoints": "points",
    "coPoint3": "point3",
}
# Named constants used as limits. `max_temp` is checked against its definition in the file;
# SCALING_FACTOR is defined in libslic3r.h (1e-6 at version_2.9.7).
CONSTANTS = {"max_temp": 1500.0, "SCALING_FACTOR": 0.000001}
# Keys every saved preset carries besides its option list (real bundle, ENGINE.md §3.6).
EXTRA_PRESET_KEYS = {
    "print": ("print_settings_id",),
    "filament": ("filament_settings_id",),
    "printer": ("printer_settings_id",),
}

# A function definition at column 0: optional return type words, then Class::name(.
# Constructors (`PrintConfigDef::PrintConfigDef()`) have no return type.
_FUNC = re.compile(r"^(?:[\w:<>,*& ]+?\s+[*&]?)?(\w+)::(\w+)\(", re.M)
_ADD = re.compile(
    r"(?:auto\s+(?P<var>\w+)\s*=\s*)?def\s*=\s*this->add(?P<nullable>_nullable)?\(\s*"
    r"(?P<key>[^,;]+?)\s*,\s*(?P<type>[\w.>\-]+)\s*\)\s*;"
)
_LIMIT = re.compile(r"def->(?P<which>min|max)\s*=\s*(?P<expr>[^;]+);")
_ENUM_CLOSED = re.compile(r"def->set_enum<[^>]+>\(")
_ENUM_OPEN = re.compile(r"def->set_enum_(?:values|labels)\(\s*ConfigOptionDef::GUIType::\w*_open")
_ENUM_CLONE = re.compile(r"def->enum_def\s*=.*?\b(\w+)->enum_def->clone\(\)")
_CATEGORY = re.compile(r'def->category\s*=\s*L\("([^"]*)"\)')
_STR = re.compile(r'"((?:[^"\\]|\\.)*)"')
_NUM = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?f?")


class SchemaError(Exception):
    """The source does not look as expected: fix the generator, never the output."""


@dataclass
class Option:
    key: str
    type: str
    nullable: bool = False
    min: float | None = None
    max: float | None = None
    enum: list[str] | None = None
    enum_open: bool = False
    category: str | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": self.type}
        if self.nullable:
            out["nullable"] = True
        if self.min is not None:
            out["min"] = self.min
        if self.max is not None:
            out["max"] = self.max
        if self.enum is not None and not self.enum_open:
            out["enum"] = self.enum
        if self.category:
            out["category"] = self.category
        return out


def _raw_string_starts(source: str, quote_at: int) -> bool:
    """True when the quote at quote_at opens a raw string: R", u8R", uR", UR" or LR"."""
    if quote_at == 0 or source[quote_at - 1] != "R":
        return False
    k = quote_at - 2
    for prefix in ("u8", "u", "U", "L"):
        if source[max(0, k - len(prefix) + 1) : k + 1] == prefix:
            k -= len(prefix)
            break
    return k < 0 or not (source[k].isalnum() or source[k] == "_")


def strip_comments(source: str) -> str:
    """C++ source without `//` and `/* */` comments; string and char literals are kept.

    Comments become blanks with their newlines kept, so positions by line stay the same.
    Commented-out options and limits (for example `// def->min = 0;`) must not reach the schema
    (found by an independent check on 2026-12-01).
    """
    out: list[str] = []
    i, n = 0, len(source)
    while i < n:
        c = source[i]
        if c == '"' and _raw_string_starts(source, i):
            # R"(...)" may hold quotes, parentheses and "//": reading it as a normal literal
            # could hide or invent options. None in 2.9.7; fail loudly if one appears (S10).
            raise SchemaError("C++ raw string literals are not supported")
        if c in "\"'":
            j = i + 1
            while j < n and source[j] != c and source[j] != "\n":
                j += 2 if source[j] == "\\" else 1
            out.append(source[i : j + 1])
            i = j + 1
        elif source.startswith("//", i):
            j = source.find("\n", i)
            j = n if j == -1 else j
            out.append(" " * (j - i))
            i = j
        elif source.startswith("/*", i):
            j = source.find("*/", i + 2)
            j = n if j == -1 else j + 2
            out.append("".join(ch if ch == "\n" else " " for ch in source[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _matching_paren(text: str, open_at: int) -> int:
    """Index of the ')' closing the '(' at open_at, skipping string literals."""
    depth, i = 0, open_at
    while i < len(text):
        c = text[i]
        if c == '"':
            m = _STR.match(text, i)
            if m is None:
                raise SchemaError("unterminated string literal")
            i = m.end()
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise SchemaError("unbalanced parentheses")


def print_config_def_body(source: str) -> str:
    """Text of the PrintConfigDef functions that declare options (not handle_legacy, not CLI)."""
    starts = list(_FUNC.finditer(source))
    parts = []
    for n, m in enumerate(starts):
        if m.group(1) == "PrintConfigDef" and not m.group(2).startswith("handle_legacy"):
            end = starts[n + 1].start() if n + 1 < len(starts) else len(source)
            parts.append(source[m.start() : end])
    if not parts:
        raise SchemaError("PrintConfigDef not found")
    return "\n".join(parts)


def _resolve_limit(expr: str) -> float | None:
    """Numeric value of a limit; None when it is copied from the base option of a loop."""
    expr = expr.strip()
    if _NUM.fullmatch(expr):
        return float(expr.rstrip("f"))
    if re.fullmatch(r"it_opt->second\.(min|max)", expr):
        return None
    neg = expr.startswith("-")
    name = expr.lstrip("-").strip()
    if m := re.fullmatch(r"float\((\w+)\)", name):
        name = m.group(1)
    if name in CONSTANTS:
        return -CONSTANTS[name] if neg else CONSTANTS[name]
    raise SchemaError(f"unknown limit expression: {expr}")


def _closed_enum(block: str, source: str) -> list[str]:
    m = _ENUM_CLOSED.search(block)
    if m is None:
        raise SchemaError("closed enum expected")
    open_at = m.end() - 1
    body = block[open_at + 1 : _matching_paren(block, open_at)].strip()
    if names := re.match(r"ConfigOptionEnum<(?:\w+::)*(\w+)>::get_enum_names\(\)", body):
        # Values from the enum's keys map; the list after it holds only labels.
        maps = set(re.findall(r"\bs_keys_map_(\w*" + names.group(1) + r")\b", source))
        if len(maps) != 1:
            raise SchemaError(f"keys map for {names.group(1)} not found or ambiguous")
        decl = re.search(r"\bs_keys_map_" + maps.pop() + r"\s*=\s*\{", source)
        if decl is None:
            raise SchemaError(f"keys map for {names.group(1)} not found")
        body = source[decl.end() - 1 : source.index("};", decl.end())]
        body = re.sub(r"//[^\n]*", "", body)
    elif re.fullmatch(r"\w+", body):
        # A list declared elsewhere, e.g. `set_enum<TiltSpeeds>(tilt_speeds_il)`.
        decl = re.search(r"\b" + body + r"\s*=?\s*\{", source)
        if decl is None:
            raise SchemaError(f"enum list {body} not found")
        body = source[decl.end() - 1 : source.index("};", decl.end())]
    # Strip the outer braces: inside, either {"value", label} pairs or plain "value" literals.
    body = body.strip().removeprefix("{").removesuffix("}")
    values = re.findall(r'\{\s*"((?:[^"\\]|\\.)*)"', body) or _STR.findall(body)
    if not values:
        raise SchemaError("closed enum without values")
    if bad := [v for v in values if not re.fullmatch(r"[A-Za-z0-9_\-]+", v)]:
        raise SchemaError(f"enum values look like labels: {bad}")
    return values


def _preceding_list(body: str, pos: int, opener: str) -> list[str]:
    """String literals of the last `opener ... {...}` initializer before pos."""
    start = body.rfind(opener, 0, pos)
    if start < 0:
        raise SchemaError(f"no '{opener}' before position {pos}")
    brace = body.index("{", start)
    depth, i = 0, brace
    while True:
        if body[i] == "{":
            depth += 1
        elif body[i] == "}":
            depth -= 1
            if depth == 0:
                break
        i += 1
    return _STR.findall(body[brace : i + 1])


def _keys_for(expr: str, body: str, pos: int) -> list[tuple[str, str | None]]:
    """Option keys an add() key expression stands for, each with its base key (loops)."""
    if m := re.fullmatch(r'"([a-z0-9_]+)"', expr):
        return [(m.group(1), None)]
    if m := re.fullmatch(r'"([a-z0-9_]+)"\s*\+\s*axis\.name', expr):
        axes = re.findall(r'\{\s*"([a-z])"\s*,', body[body.rfind("axes {", 0, pos) : pos])
        if not axes:
            raise SchemaError("machine limit axes not found")
        return [(m.group(1) + a, None) for a in axes]
    if m := re.fullmatch(r'std::string\("([a-z0-9_]+)"\)\s*\+\s*opt_key', expr):
        keys = _preceding_list(body, pos, "for (const char *opt_key :")
        return [(m.group(1) + k, k) for k in keys]
    if m := re.fullmatch(r'prefix\s*\+\s*"([a-z0-9_]+)"', expr):
        prefixes = re.findall(r'init_sla_support_params\("([a-z0-9_]*)"\)', body)
        if not prefixes:
            raise SchemaError("SLA support prefixes not found")
        return [(p + m.group(1), None) for p in prefixes]  # e.g. branchingsupport_...
    if re.fullmatch(r'"[a-z0-9_]+-[a-z0-9_-]+"', expr):
        return []  # CLI-only spelling
    raise SchemaError(f"unknown key expression: {expr}")


def parse_options(source: str) -> dict[str, Option]:
    """Every option of PrintConfigDef with type, limits and enum values."""
    for value in re.findall(r"const\s+int\s+max_temp\s*=\s*(\d+)\s*;", source):
        if float(value) != CONSTANTS["max_temp"]:
            raise SchemaError("max_temp changed: update CONSTANTS")
    body = print_config_def_body(source)
    adds = list(_ADD.finditer(body))
    options: dict[str, Option] = {}
    enum_by_var: dict[str, list[str]] = {}
    for n, m in enumerate(adds):
        end = adds[n + 1].start() if n + 1 < len(adds) else len(body)
        block = body[m.end() : end]
        type_expr = m.group("type")
        enum = _closed_enum(block, source) if _ENUM_CLOSED.search(block) else None
        if enum is None and (clone := _ENUM_CLONE.search(block)):
            if clone.group(1) not in enum_by_var:
                raise SchemaError(f"enum cloned from unknown variable {clone.group(1)}")
            enum = enum_by_var[clone.group(1)]
        if m.group("var") and enum is not None:
            enum_by_var[m.group("var")] = enum
        limits = {
            lm.group("which"): _resolve_limit(lm.group("expr")) for lm in _LIMIT.finditer(block)
        }
        category = _CATEGORY.search(block)
        for key, base_key in _keys_for(m.group("key"), body, m.start()):
            base = options.get(base_key) if base_key else None
            if type_expr in TYPES:
                type_name = TYPES[type_expr]
            elif type_expr == "it_opt->second.type" and base is not None:
                type_name = base.type
            else:
                raise SchemaError(f"unknown type for {key}: {type_expr}")
            opt = Option(
                key=key,
                type=type_name,
                nullable=m.group("nullable") is not None,
                enum=enum,
                enum_open=_ENUM_OPEN.search(block) is not None,
                category=category.group(1) if category else None,
            )
            for which, value in limits.items():
                if value is None:
                    if base is None:
                        raise SchemaError(f"{key}: limit copied from an unknown option")
                    value = getattr(base, which)
                setattr(opt, which, value)
            if opt.type in ("enum", "enums") and opt.enum is None and not opt.enum_open:
                raise SchemaError(f"{key}: enum without values")
            options[key] = opt
    return options


def preset_keys(preset_source: str, config_source: str) -> dict[str, list[str]]:
    """Keys of each FFF preset type, as PrusaSlicer saves them (Preset.cpp option lists)."""

    def lst(name: str) -> list[str]:
        pattern = r"static std::vector<std::string> " + name + r"\s*\{(.*?)\};"
        m = re.search(pattern, preset_source, re.S)
        if m is None:
            raise SchemaError(f"{name} not found")
        return _STR.findall(m.group(1))

    m = re.search(r"m_extruder_option_keys\s*=\s*\{(.*?)\};", config_source, re.S)
    if m is None:
        raise SchemaError("m_extruder_option_keys not found")
    nozzle = _STR.findall(m.group(1))
    out = {
        "print": lst("s_Preset_print_options"),
        "filament": lst("s_Preset_filament_options"),
        "printer": lst("s_Preset_printer_options")
        + lst("s_Preset_machine_limits_options")
        + nozzle,
    }
    return {t: sorted(set(keys) | set(EXTRA_PRESET_KEYS[t])) for t, keys in out.items()}


def build_schema(config_source: str, preset_source: str, tag: str) -> dict[str, Any]:
    config_code, preset_code = strip_comments(config_source), strip_comments(preset_source)
    options = parse_options(config_code)
    presets = preset_keys(preset_code, config_code)
    missing = sorted({k for keys in presets.values() for k in keys} - options.keys())
    if missing:
        raise SchemaError(f"preset keys without a definition: {missing}")
    return {
        "generated": "Generated by pocketslicer.tools.option_schema_gen. Do not edit (D24).",
        "source": {
            "repository": "prusa3d/PrusaSlicer",
            "tag": tag,
            "print_config_cpp_sha256": hashlib.sha256(config_source.encode()).hexdigest(),
            "preset_cpp_sha256": hashlib.sha256(preset_source.encode()).hexdigest(),
        },
        "preset_keys": presets,
        "options": {k: options[k].to_json() for k in sorted(options)},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the option schema (D24).")
    parser.add_argument("print_config_cpp", type=Path)
    parser.add_argument("preset_cpp", type=Path)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        schema = build_schema(
            args.print_config_cpp.read_text(encoding="utf-8"),
            args.preset_cpp.read_text(encoding="utf-8"),
            args.tag,
        )
    except SchemaError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(schema, indent=1, ensure_ascii=False) + "\n"
    args.out.write_bytes(text.encode("utf-8"))
    print(f"{len(schema['options'])} options written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
