"""Independent verification (2026-11-30): whitespace around vector items.

Measured on pocketslicer-engine:2.9.7-test (`--load` then `--save`, exit 0):
`temperature = <NBSP>215` is saved as `temperature = 0`, `retract_length = <U+3000>0.8` as 0,
`temperature = 200,<NBSP>210` as `200,0`, `bed_shape = 0x0,<NBSP>200x0,...` as `0x0,0x0,...`.
The engine trims only C isspace around items; `200,<TAB>210` and `0x0, 1x1` are read correctly.
"""

from __future__ import annotations

import pytest

from pocketslicer.domain.options import valid_value
from pocketslicer.option_schema import load_schema

UNICODE_SPACES = [chr(c) for c in (0xA0, 0x1680, 0x2000, 0x2009, 0x200A, 0x202F, 0x205F, 0x3000)]


@pytest.mark.parametrize("space", UNICODE_SPACES)
@pytest.mark.parametrize(
    ("key", "template"),
    [
        ("temperature", "{s}215"),
        ("temperature", "200,{s}210"),
        ("retract_length", "{s}0.8"),
        ("bed_shape", "0x0,{s}200x0,200x200,0x200"),
        ("wipe", "1,{s}0"),
        ("filament_retract_length", "{s}nil"),
    ],
)
def test_unicode_space_before_vector_item_is_refused(key: str, template: str, space: str) -> None:
    spec = load_schema().options[key]
    assert not valid_value(spec, template.format(s=space))


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("temperature", "200, 210"),
        ("temperature", "200,\t210"),
        ("temperature", "200 ,210"),
        ("bed_shape", "0x0, 200x0,200x200,0x200"),
        ("retract_length", "0.8,\t0.8"),
    ],
)
def test_ascii_blanks_around_vector_items_are_accepted(key: str, value: str) -> None:
    assert valid_value(load_schema().options[key], value)
