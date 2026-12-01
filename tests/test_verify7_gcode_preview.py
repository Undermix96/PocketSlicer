"""Independent verification of the G-code preview (D28): edge cases and invariants.

All G-code here is invented. Tests that fail here show real bugs; none is skipped on purpose.
"""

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
LAYER = [";LAYER_CHANGE", ";Z:0.2", ";HEIGHT:0.2"]


def round_trip(lines: list[str]) -> GcodePreview:
    preview = parse_preview(lines)
    decode_preview(encode_preview(preview))  # raises on trailing bytes or a short buffer
    return preview


def coords(preview: GcodePreview, layer: int = 0, path: int = 0) -> list[tuple[float, float]]:
    c = preview.layers[layer].paths[path].coords
    return [(round(c[k], 4), round(c[k + 1], 4)) for k in range(0, len(c), 2)]


# --- robustness: finite but out-of-range numbers must not crash the encoder ------------------


@pytest.mark.parametrize(
    "body",
    [
        ["G1 X0 Y0", "G1 X1e39 Y0 E1"],  # beyond float32: stored as inf
        ["G1 X-1e308 Y0", "G1 X1e308 Y0 E1"],  # span overflows to inf
        ["G1 X0 Y0", "G2 X1 Y0 I1e308 J1e308 E1"],  # arc length overflows
        ["G92 X1e39", "G1 X1e39 Y1 E1"],
    ],
    ids=["x_beyond_f32", "span_overflow", "arc_huge_ij", "g92_huge"],
)
def test_huge_coordinates_never_crash(body: list[str]) -> None:
    round_trip([*HEADER, *LAYER, *body])


@pytest.mark.parametrize("comment", [";Z:1e39", ";HEIGHT:1e39"])
def test_huge_layer_comments_never_crash(comment: str) -> None:
    round_trip([*HEADER, ";LAYER_CHANGE", comment, "G1 X0 Y0", "G1 X1 E1"])


def test_huge_z_without_layer_comments_never_crash() -> None:
    round_trip([*HEADER, "G1 X0 Y0 Z1e39", "G1 X1 E1"])


def test_odd_but_finite_input_never_crashes() -> None:
    lines = [
        *HEADER,
        *LAYER,
        "",
        "   ",
        ";",
        "*12",
        "N",
        "N10",
        "N10 *5",
        "G1 X Y E",
        "G2",
        "G3 I0 J0 E1",
        "G2 X1 Y1 R5 E1",
        "G1 X-0 Y-0 E-0",
        ";WIDTH:nan",
        ";WIDTH:-1",
        ";WIDTH:1e9",
        ";HEIGHT:inf",
        ";TYPE:\x00\x7f\xff",
        "G1 X1e-300 Y1e-300 E1e-300",
        "G28 X Y Z E",
        "G92 E",
    ]
    round_trip(lines)


def test_empty_input() -> None:
    d = decode_preview(encode_preview(parse_preview([])))
    assert d.layers == []
    assert d.types == []


def test_crlf_and_cr_line_endings() -> None:
    body = [*HEADER, *LAYER, ";TYPE:Perimeter", "G1 X0 Y0", "G1 X10 Y0 E1"]
    plain = parse_preview(body)
    crlf = parse_preview([line + "\r\n" for line in body])
    assert coords(crlf) == coords(plain)
    assert crlf.types == plain.types


# --- semantics --------------------------------------------------------------------------------


def test_bare_g92_zeroes_all_axes_like_klipper() -> None:
    # Klipper: G92 without arguments sets X, Y, Z and E to 0 at the current position.
    p = parse_preview(["G90", "M82", *LAYER, "G1 X0 Y0", "G1 X10 E5", "G92", "G1 X5 E1"])
    # After G92, X5 E1 is +1 mm of filament from the new X0: a second extruding path is drawn.
    assert sum(path.vertex_count for path in p.layers[0].paths) == 4


def test_g92_xyz_mid_path_splits_and_moves_the_frame() -> None:
    p = parse_preview([*HEADER, *LAYER, "G1 X0 Y0", "G1 X10 E1", "G92 X0", "G1 X5 E1"])
    assert [coords(p, 0, k) for k in range(len(p.layers[0].paths))] == [
        [(0, 0), (10, 0)],
        [(0, 0), (5, 0)],
    ]


def test_m83_then_g90_order_does_not_matter() -> None:
    body = [*LAYER, "G1 X0 Y0", "G1 X10 E1", "G1 X20 E1"]
    a = parse_preview(["M83", "G90", *body])
    b = parse_preview(["G90", "M83", *body])
    assert coords(a) == coords(b) == [(0, 0), (10, 0), (20, 0)]


def test_arc_segments_are_at_most_half_a_millimetre() -> None:
    # Spec: arcs linearized with segments <= 0.5 mm of arc (r = 100 mm fits a 220 mm bed).
    p = parse_preview([*HEADER, *LAYER, "G1 X0 Y0", "G3 X0 Y0 I100 J0 E1"])
    pts = coords(p)
    longest = max(math.dist(a, b) for a, b in itertools.pairwise(pts))
    assert longest <= 0.5 + 1e-6


def test_arc_segments_are_at_most_ten_degrees() -> None:
    p = parse_preview([*HEADER, *LAYER, "G1 X1 Y0", "G3 X-1 Y0 I-1 J0 E1"])  # half circle, r=1
    assert p.layers[0].paths[0].vertex_count - 1 >= 18


def test_relative_arc_in_g91() -> None:
    p = parse_preview(["G91", "M83", *LAYER, "G1 X10 Y0", "G3 X-20 Y0 I-10 J0 E1"])
    pts = coords(p)
    assert pts[0] == (10, 0)
    assert pts[-1] == (-10, 0)
    assert all(abs(math.hypot(x, y) - 10) < 1e-3 for x, y in pts)
    assert all(y >= -1e-6 for _, y in pts)  # counter-clockwise from +X goes through +Y


def test_vase_mode_z_rising_inside_a_layer_stays_one_layer() -> None:
    body = [*HEADER, *LAYER, ";TYPE:External perimeter", "G1 X0 Y0"]
    body += [f"G1 X{10 * (i % 2)} Y{i} Z{0.2 + i * 0.01:.3f} E1" for i in range(1, 30)]
    p = parse_preview(body)
    assert len(p.layers) == 1
    assert len(p.layers[0].paths) == 1


def test_negative_coordinates_and_centre_origin_bed() -> None:
    body = [*HEADER, *LAYER, "G1 X-110 Y-110", "G1 X110 Y-110 E1", "G1 X110 Y110 E1"]
    p = parse_preview(body)
    d = decode_preview(encode_preview(p))
    assert d.bounds == pytest.approx((-110, -110, 110, 110))
    assert d.layers[0].paths[0].points[0] == pytest.approx((-110, -110), abs=STEP_MM / 2)


@pytest.mark.parametrize("width", [655.34, 655.35, 655.36, 2000.0])
def test_step_boundary_near_655_35(width: float) -> None:
    p = parse_preview([*HEADER, *LAYER, "G1 X0 Y0", f"G1 X{width} Y0 E1"])
    d = decode_preview(encode_preview(p))
    assert d.step >= STEP_MM - 1e-9
    end = d.layers[0].paths[0].points[-1]
    assert abs(end[0] - p.layers[0].paths[0].coords[2]) <= d.step / 2 + 1e-4


def test_width_over_65_mm_is_clamped_not_wrapped() -> None:
    p = parse_preview([*HEADER, *LAYER, ";WIDTH:70", "G1 X0 Y0", "G1 X10 E1"])
    assert decode_preview(encode_preview(p)).layers[0].paths[0].width_mm == pytest.approx(65.535)


def test_negative_width_is_ignored() -> None:
    p = parse_preview([*HEADER, *LAYER, ";WIDTH:0.4", ";WIDTH:-1", "G1 X0 Y0", "G1 X10 E1"])
    assert p.layers[0].paths[0].width_mm == pytest.approx(0.4)


def test_unknown_listed_only_if_used_by_an_empty_type_name() -> None:
    p = parse_preview([*HEADER, *LAYER, ";TYPE:", ";TYPE:Perimeter", "G1 X0 Y0", "G1 X1 E1"])
    assert p.types == ["Perimeter"]


def test_unknown_listed_only_if_used_after_type_overflow() -> None:
    lines = [*HEADER, *LAYER, "G1 X0 Y0"]
    for i in range(MAX_TYPES + 20):
        lines += [f";TYPE:T{i}"]  # no extrusion follows the overflowing types
    lines += [";TYPE:T0", "G1 X1 E1"]
    p = parse_preview(lines)
    assert UNKNOWN_TYPE not in p.types


def test_type_overflow_maps_to_unknown_and_fits_a_byte() -> None:
    lines = [*HEADER, *LAYER, "G1 X0 Y0"]
    for i in range(400):
        lines += [f";TYPE:T{i}", f"G1 X{i + 1} E1"]
    p = parse_preview(lines)
    d = decode_preview(encode_preview(p))
    assert len(d.types) <= MAX_TYPES
    assert d.types[-1] == UNKNOWN_TYPE
    assert d.layers[0].paths[-1].type_name == UNKNOWN_TYPE


# --- invariants on random G-code ------------------------------------------------------------


def random_gcode(seed: int) -> tuple[list[str], int]:
    rng = random.Random(seed)  # noqa: S311 - test data
    lines = ["G90", rng.choice(["M82", "M83"]), "G92 E0"]
    abs_e = lines[1] == "M82"
    e = 0.0
    changes = 0
    ox, oy = rng.uniform(-300, 300), rng.uniform(-300, 300)
    size = rng.choice([50.0, 220.0, 655.0, 700.0, 1500.0])
    for z in range(rng.randint(0, 6)):
        lines += [";LAYER_CHANGE", f";Z:{0.2 * (z + 1):.2f}", ";HEIGHT:0.2"]
        changes += 1
        for _ in range(rng.randint(0, 40)):
            kind = rng.random()
            x, y = ox + rng.uniform(0, size), oy + rng.uniform(0, size)
            if kind < 0.1:
                lines.append(f";TYPE:{rng.choice(['Perimeter', 'Solid infill', 'Skirt/Brim'])}")
            elif kind < 0.15:
                lines.append(f";WIDTH:{rng.uniform(0.2, 0.8):.3f}")
            elif kind < 0.3:
                lines.append(f"G1 X{x:.3f} Y{y:.3f} F9000")
            elif kind < 0.35:
                lines.append(f"G2 X{x:.3f} Y{y:.3f} I{rng.uniform(-5, 5):.3f} "
                             f"J{rng.uniform(-5, 5):.3f} E0.5")  # fmt: skip
            else:
                e += 0.1
                lines.append(f"G1 X{x:.3f} Y{y:.3f} E{e if abs_e else 0.1:.5f}")
    return lines, changes


@pytest.mark.parametrize("seed", range(40))
def test_invariants_on_random_gcode(seed: int) -> None:
    lines, changes = random_gcode(seed)
    p = parse_preview(lines)
    data = encode_preview(p)
    d = decode_preview(data)  # decode consumes all bytes
    assert len(p.layers) == changes
    assert len(d.layers) == changes
    total = sum(path.vertex_count for layer in p.layers for path in layer.paths)
    assert sum(len(path.points) for layer in d.layers for path in layer.paths) == total
    assert all(path.vertex_count >= 2 for layer in p.layers for path in layer.paths)
    min_x, min_y, max_x, max_y = d.bounds
    for dl, pl in zip(d.layers, p.layers, strict=True):
        for dp, pp in zip(dl.paths, pl.paths, strict=True):
            assert dp.type_name == p.types[pp.type_index]
            for k, (x, y) in enumerate(dp.points):
                assert min_x - d.step <= x <= max_x + d.step
                assert min_y - d.step <= y <= max_y + d.step
                assert abs(x - pp.coords[2 * k]) <= d.step / 2 + 1e-4
                assert abs(y - pp.coords[2 * k + 1]) <= d.step / 2 + 1e-4
    # Size: header + types + layers + paths + 4 bytes per vertex.
    expected = 4 + 2 + 28 + 1 + sum(1 + len(t) for t in p.types) + 4
    expected += sum(12 + sum(7 + 4 * path.vertex_count for path in la.paths) for la in p.layers)
    assert len(data) == expected
