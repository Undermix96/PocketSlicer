"""G-code preview parser and binary format (D28). All G-code here is invented."""

from __future__ import annotations

import itertools
import math
import random

import pytest
from preview_codec import decode_preview

from pocketslicer.domain.gcode_preview import (
    MAX_TYPES,
    STEP_MM,
    UNKNOWN_TYPE,
    GcodePreview,
    encode_preview,
    parse_preview,
)

HEADER = ["G90", "M83", "G92 E0"]


def layer(z: float, body: list[str], height: float = 0.2) -> list[str]:
    return [";LAYER_CHANGE", f";Z:{z}", f";HEIGHT:{height}", f"G1 Z{z} F600", *body]


SQUARE = [
    ";TYPE:Perimeter",
    ";WIDTH:0.45",
    "G1 X10 Y10 F9000",
    "G1 X20 Y10 E1",
    "G1 X20 Y20 E1",
    "G1 X10 Y20 E1",
    "G1 X10 Y10 E1",
]


def points(
    preview: GcodePreview, layer_index: int = 0, path_index: int = 0
) -> list[tuple[float, float]]:
    coords = preview.layers[layer_index].paths[path_index].coords
    return [(round(coords[k], 4), round(coords[k + 1], 4)) for k in range(0, len(coords), 2)]


# --- parsing -------------------------------------------------------------------------------


def test_square_is_one_closed_path_with_type_and_width() -> None:
    p = parse_preview([*HEADER, *layer(0.2, SQUARE)])
    assert p.types == ["Perimeter"]
    assert len(p.layers) == 1
    assert p.layers[0].z == pytest.approx(0.2)
    assert p.layers[0].height == pytest.approx(0.2)
    path = p.layers[0].paths[0]
    assert path.width_mm == pytest.approx(0.45)
    assert points(p) == [(10, 10), (20, 10), (20, 20), (10, 20), (10, 10)]


def test_absolute_and_relative_extrusion_give_the_same_paths() -> None:
    absolute = [
        "G90", "M82", "G92 E0", ";LAYER_CHANGE", ";Z:0.2", ";TYPE:Perimeter",
        "G1 X10 Y10", "G1 X20 Y10 E1", "G1 X20 Y20 E2", "G1 E1.2", "G1 X50 Y50",
        "G1 E2", "G1 X60 Y50 E3",
    ]  # fmt: skip
    relative = [
        "G90", "M83", "G92 E0", ";LAYER_CHANGE", ";Z:0.2", ";TYPE:Perimeter",
        "G1 X10 Y10", "G1 X20 Y10 E1", "G1 X20 Y20 E1", "G1 E-0.8", "G1 X50 Y50",
        "G1 E0.8", "G1 X60 Y50 E1",
    ]  # fmt: skip
    a, r = parse_preview(absolute), parse_preview(relative)
    assert [points(a, 0, i) for i in range(2)] == [points(r, 0, i) for i in range(2)]
    assert points(a, 0, 1) == [(50, 50), (60, 50)]


def test_g92_reset_is_not_an_extrusion() -> None:
    p = parse_preview(
        ["G90", "M82", ";LAYER_CHANGE", ";Z:0.2", "G1 X0 Y0", "G1 X5 Y0 E5",
         "G92 E0", "G1 X10 Y0 E1"]
    )  # fmt: skip
    assert points(p) == [(0, 0), (5, 0), (10, 0)]


def test_g91_relative_moves() -> None:
    p = parse_preview(
        ["M83", ";LAYER_CHANGE", ";Z:0.2", "G1 X10 Y10", "G91", "G1 X5 E1", "G1 Y5 E1"]
    )
    assert points(p) == [(10, 10), (15, 10), (15, 15)]


def test_g91_makes_extrusion_relative_even_after_m82() -> None:
    p = parse_preview(["M82", "G91", ";LAYER_CHANGE", "G1 X1 E1", "G1 X1 E1"])
    # Absolute E would read the second move as no extrusion (E stays 1).
    assert points(p) == [(0, 0), (1, 0), (2, 0)]


def test_travel_and_retract_split_paths() -> None:
    p = parse_preview(
        [*HEADER, ";LAYER_CHANGE", ";Z:0.2", "G1 X0 Y0", "G1 X10 Y0 E1",
         "G1 X12 Y0 E-0.5", "G1 X30 Y30", "G1 E0.5", "G1 X40 Y30 E1"]
    )  # fmt: skip
    assert [points(p, 0, i) for i in range(2)] == [[(0, 0), (10, 0)], [(30, 30), (40, 30)]]


def test_extrusion_without_xy_move_keeps_the_path() -> None:
    p = parse_preview([*HEADER, ";LAYER_CHANGE", "G1 X0 Y0", "G1 X1 E1", "G1 E0.1", "G1 X2 E1"])
    assert points(p) == [(0, 0), (1, 0), (2, 0)]


def test_z_hop_is_not_a_new_layer() -> None:
    p = parse_preview(
        [*HEADER, *layer(0.2, [*SQUARE, "G1 Z0.6", "G1 X50 Y50", "G1 Z0.2", "G1 X60 Y50 E1"])]
    )
    assert len(p.layers) == 1
    assert len(p.layers[0].paths) == 2


def test_type_and_width_changes_split_and_continue_from_the_same_point() -> None:
    p = parse_preview(
        [*HEADER, ";LAYER_CHANGE", ";TYPE:Perimeter", "G1 X0 Y0", "G1 X10 Y0 E1",
         ";TYPE:External perimeter", "G1 X10 Y10 E1", ";WIDTH:0.6", "G1 X0 Y10 E1"]
    )  # fmt: skip
    paths = p.layers[0].paths
    assert [p.types[x.type_index] for x in paths] == [
        "Perimeter",
        "External perimeter",
        "External perimeter",
    ]
    assert [points(p, 0, i) for i in range(3)] == [
        [(0, 0), (10, 0)],
        [(10, 0), (10, 10)],
        [(10, 10), (0, 10)],
    ]
    assert paths[2].width_mm == pytest.approx(0.6)


def test_purge_line_before_the_first_layer_goes_to_the_first_layer() -> None:
    p = parse_preview([*HEADER, ";TYPE:Custom", "G1 X0 Y-3", "G1 X60 Y-3 E9", *layer(0.2, SQUARE)])
    assert len(p.layers) == 1
    assert points(p, 0, 0) == [(0, -3), (60, -3)]
    assert len(p.layers[0].paths) == 2


def test_layers_in_order_with_their_z() -> None:
    body = layer(0.2, SQUARE) + layer(0.4, SQUARE) + layer(0.6, SQUARE, height=0.2)
    p = parse_preview([*HEADER, *body])
    assert [round(x.z, 3) for x in p.layers] == [0.2, 0.4, 0.6]


def test_empty_layers_are_kept() -> None:
    p = parse_preview([*HEADER, *layer(0.2, SQUARE), *layer(0.4, []), *layer(0.6, SQUARE)])
    assert [len(x.paths) for x in p.layers] == [1, 0, 1]


def test_without_layer_comments_layers_follow_the_extrusion_z() -> None:
    p = parse_preview(
        ["G90", "M83", "G1 Z0.2", "G1 X0 Y0", "G1 X10 Y0 E1", "G1 Z1", "G1 X20 Y0",
         "G1 Z0.4", "G1 X30 Y0 E1"]
    )  # fmt: skip
    assert [round(x.z, 2) for x in p.layers] == [0.2, 0.4]


@pytest.mark.parametrize(
    ("cmd", "mid"),
    [("G3", (10.0 * math.cos(math.pi / 4), 10.0 * math.sin(math.pi / 4))),
     ("G2", (10.0 * math.cos(-3 * math.pi / 4), 10.0 * math.sin(-3 * math.pi / 4)))],
)  # fmt: skip
def test_arcs_follow_the_circle_in_their_direction(cmd: str, mid: tuple[float, float]) -> None:
    # From (10, 0) to (0, 10) around the origin: G3 goes the short way (counter-clockwise),
    # G2 the long way round (clockwise, three quarters).
    p = parse_preview([*HEADER, ";LAYER_CHANGE", "G1 X10 Y0", f"{cmd} X0 Y10 I-10 J0 E1"])
    pts = points(p)
    assert pts[0] == (10, 0)
    assert pts[-1] == (0, 10)
    for x, y in pts:
        assert math.hypot(x, y) == pytest.approx(10, abs=1e-3)
    assert min(math.dist(pt, mid) for pt in pts) < 0.6
    # Segments are short (<= 0.5 mm of arc, chord slightly shorter).
    assert all(math.dist(a, b) <= 0.51 for a, b in itertools.pairwise(pts))


def test_full_circle_arc() -> None:
    p = parse_preview([*HEADER, ";LAYER_CHANGE", "G1 X5 Y0", "G2 X5 Y0 I-5 J0 E1"])
    pts = points(p)
    length = sum(math.dist(a, b) for a, b in itertools.pairwise(pts))
    assert length == pytest.approx(2 * math.pi * 5, rel=0.01)


def test_line_numbers_checksums_comments_and_case() -> None:
    p = parse_preview(
        [*HEADER, ";LAYER_CHANGE", "N10 G1 X0 Y0*12", "g1 x5 y0 e1 ; inline", "N11 G1 X9 Y0 E1*80"]
    )
    assert points(p) == [(0, 0), (5, 0), (9, 0)]


def test_g28_homes_the_named_axes() -> None:
    p = parse_preview([*HEADER, ";LAYER_CHANGE", "G1 X50 Y50", "G28 X", "G1 X5 E1"])
    assert points(p) == [(0, 50), (5, 50)]


def test_untyped_extrusion_is_unknown() -> None:
    p = parse_preview([*HEADER, ";LAYER_CHANGE", "G1 X1 E1"])
    assert p.types == [UNKNOWN_TYPE]


def test_type_names_are_printable_ascii_and_capped() -> None:
    lines = [*HEADER, ";LAYER_CHANGE"]
    for k in range(MAX_TYPES + 40):
        lines += [f";TYPE:t{k}\x07é", f"G1 X{k + 1} E1"]
    p = parse_preview(lines)
    assert len(p.types) == MAX_TYPES
    assert UNKNOWN_TYPE in p.types
    assert all(name.isascii() and name.isprintable() for name in p.types)
    data = encode_preview(p)
    assert len(decode_preview(data).types) == MAX_TYPES


def test_junk_lines_never_crash() -> None:
    rng = random.Random(5)  # noqa: S311 - test data
    alphabet = "GXYZEIJN0123456789.-;: \t*abcnaninf"
    lines = ["".join(rng.choice(alphabet) for _ in range(rng.randint(0, 30))) for _ in range(3000)]
    lines += ["G1 Xnan Y1 E1", "G1 Xinf E1", "G1 X1e400 E1", "G2 X1 Y1 I0 J0 E1", ";Z:abc"]
    preview = parse_preview([*HEADER, ";LAYER_CHANGE", *lines])
    decode_preview(encode_preview(preview))


# --- binary format --------------------------------------------------------------------------


def test_round_trip_within_half_a_step() -> None:
    body = []
    for z in (0.2, 0.4):
        body += layer(z, [";TYPE:Perimeter", "G1 X-12.345 Y7.891", "G1 X101.234 Y55.555 E1",
                          "G1 X0.004 Y200.006 E1"])  # fmt: skip
    p = parse_preview([*HEADER, *body])
    d = decode_preview(encode_preview(p))
    assert d.version == 1
    assert d.step == pytest.approx(STEP_MM)
    assert d.types == p.types
    assert [round(x.z, 4) for x in d.layers] == [0.2, 0.4]
    for dl, pl in zip(d.layers, p.layers, strict=True):
        for dp, pp in zip(dl.paths, pl.paths, strict=True):
            orig = pp.coords
            assert len(dp.points) == pp.vertex_count
            for k, (x, y) in enumerate(dp.points):
                assert abs(x - orig[2 * k]) <= d.step / 2 + 1e-4
                assert abs(y - orig[2 * k + 1]) <= d.step / 2 + 1e-4
    assert d.bounds == pytest.approx((-12.345, 7.891, 101.234, 200.006), abs=1e-3)


def test_wide_plates_use_a_larger_step() -> None:
    p = parse_preview([*HEADER, ";LAYER_CHANGE", "G1 X0 Y0", "G1 X1000 Y3 E1"])
    d = decode_preview(encode_preview(p))
    assert d.step > STEP_MM
    assert d.layers[0].paths[0].points[-1][0] == pytest.approx(1000, abs=d.step)


def test_empty_preview_encodes() -> None:
    d = decode_preview(encode_preview(parse_preview(["G28", "M104 S200"])))
    assert d.layers == []
    assert d.bounds == (0, 0, 0, 0)
