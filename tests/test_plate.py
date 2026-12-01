"""Plate: engine 3MF parsing, arrangement, transforms, viewer mesh (D27, D28). Invented data."""

from __future__ import annotations

import itertools
import math
import random
import struct

import pytest

from pocketslicer.domain.plate import (
    DEFAULT_SPACING_MM,
    IDENTITY,
    Box,
    PlateError,
    PlateRejectedError,
    arrange,
    encode_mesh,
    item_box,
    multiply,
    parse_bed_shape,
    parse_model,
    spacing_mm,
    translated,
    with_transforms,
)

NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
SQUARE_BED = parse_bed_shape("0x0,220x0,220x220,0x220")


def cube_mesh(size: float, offset: float = 0.0) -> str:
    """A cube mesh with corners from offset to offset + size (8 vertices, 12 triangles)."""
    corners = [
        (offset + size * x, offset + size * y, offset + size * z)
        for z in (0, 1)
        for y in (0, 1)
        for x in (0, 1)
    ]
    faces = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
             (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]  # fmt: skip
    vertices = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in corners)
    triangles = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces)
    return f"<mesh><vertices>{vertices}</vertices><triangles>{triangles}</triangles></mesh>"


def model_xml(objects: str, items: str) -> bytes:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
        f'xmlns="{NS}"><resources>{objects}</resources><build>{items}</build></model>'
    ).encode()


TWO_CUBES = model_xml(
    f'<object id="1" type="model">{cube_mesh(20)}</object>'
    f'<object id="2" type="model">{cube_mesh(15, offset=-7.5)}</object>',
    '<item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0" printable="1"/>'
    '<item objectid="2" transform="0 1 0 -1 0 0 0 0 1 142.5 167.5 7.5" printable="1"/>',
)


# --- parsing -------------------------------------------------------------------------------


def test_parse_items_and_boxes() -> None:
    model = parse_model(TWO_CUBES)
    assert [i.object_id for i in model.items] == ["1", "2"]
    assert item_box(model, model.items[0]) == Box(0, 0, 0, 20, 20, 20)
    box = item_box(model, model.items[1])
    assert (box.min_x, box.min_y, box.min_z) == pytest.approx((135, 160, 0))
    assert (box.max_x, box.max_y, box.max_z) == pytest.approx((150, 175, 15))


def test_non_printable_items_are_skipped() -> None:
    xml = model_xml(
        f'<object id="1" type="model">{cube_mesh(5)}</object>',
        '<item objectid="1" printable="0"/><item objectid="1"/>',
    )
    assert len(parse_model(xml).items) == 1


def test_components_follow_their_transforms() -> None:
    xml = model_xml(
        f'<object id="1" type="model">{cube_mesh(10)}</object>'
        '<object id="2" type="model"><components>'
        '<component objectid="1" transform="1 0 0 0 1 0 0 0 1 5 0 0"/>'
        '<component objectid="1" transform="1 0 0 0 1 0 0 0 1 30 0 0"/>'
        "</components></object>",
        '<item objectid="2" transform="1 0 0 0 1 0 0 0 1 0 100 0"/>',
    )
    model = parse_model(xml)
    assert item_box(model, model.items[0]) == Box(5, 100, 0, 40, 110, 10)


@pytest.mark.parametrize(
    "xml",
    [
        b"<model",
        model_xml(f'<object id="1">{cube_mesh(5)}</object>', ""),
        model_xml(f'<object id="1">{cube_mesh(5)}</object>', '<item objectid="9"/>'),
        model_xml(
            '<object id="1"><mesh><vertices><vertex x="0" y="0" z="0"/></vertices>'
            '<triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh></object>',
            '<item objectid="1"/>',
        ),
        model_xml(
            '<object id="1"><mesh><vertices><vertex x="nan" y="0" z="0"/></vertices>'
            '<triangles><triangle v1="0" v2="0" v3="0"/></triangles></mesh></object>',
            '<item objectid="1"/>',
        ),
        model_xml(
            f'<object id="1">{cube_mesh(5)}</object>', '<item objectid="1" transform="1 2"/>'
        ),
        model_xml(
            '<object id="1"><components><component objectid="1"/></components></object>',
            '<item objectid="1"/>',
        ),
    ],
)
def test_invalid_models_are_refused(xml: bytes) -> None:
    with pytest.raises(PlateRejectedError) as err:
        parse_model(xml)
    assert err.value.code is PlateError.MODEL_INVALID


def test_multiply_applies_inner_first() -> None:
    rotate = (0.0, 1.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)  # +90° about Z
    move = translated(IDENTITY, 10, 0, 0)
    both = multiply(rotate, move)  # rotate, then move
    assert both[9:] == (10.0, 0.0, 0.0)
    assert multiply(move, rotate)[9:] == pytest.approx((0.0, 10.0, 0.0))


# --- bed and arrangement --------------------------------------------------------------------


@pytest.mark.parametrize("text", ["", "0x0,10x0", "0x0,10x0,20x0", "a,b,c", "0x0,1x1,nanx2"])
def test_invalid_bed_shapes(text: str) -> None:
    with pytest.raises(PlateRejectedError) as err:
        parse_bed_shape(text)
    assert err.value.code is PlateError.BED_INVALID


def test_one_part_is_centred_and_rests_on_the_bed() -> None:
    (move,) = arrange([Box(5, 5, -3, 25, 45, 7)], SQUARE_BED, 6, 250)
    assert move == pytest.approx((95, 85, 3))  # box 20 x 40 centred on (110, 110)


def test_parts_never_overlap_and_stay_on_the_bed() -> None:
    rng = random.Random(7)  # noqa: S311 - test data
    for _ in range(300):
        boxes = []
        for _ in range(rng.randint(1, 9)):
            x, y = rng.uniform(-50, 200), rng.uniform(-50, 200)
            boxes.append(Box(x, y, 0, x + rng.uniform(1, 90), y + rng.uniform(1, 90), 10))
        spacing = rng.choice([0.0, 6.0, 15.0])
        try:
            moves = arrange(boxes, SQUARE_BED, spacing, 0)
        except PlateRejectedError as err:
            assert err.code in (PlateError.PLATE_FULL, PlateError.MODEL_TOO_LARGE)
            continue
        assert moves == arrange(boxes, SQUARE_BED, spacing, 0)  # deterministic
        placed = [
            Box(b.min_x + dx, b.min_y + dy, b.min_z + dz, b.max_x + dx, b.max_y + dy, b.max_z + dz)
            for b, (dx, dy, dz) in zip(boxes, moves, strict=True)
        ]
        for b in placed:
            assert b.min_z == pytest.approx(0)
            assert b.min_x >= -1e-6 and b.max_x <= 220 + 1e-6
            assert b.min_y >= -1e-6 and b.max_y <= 220 + 1e-6
        for a, b in itertools.combinations(placed, 2):
            gap_x = max(b.min_x - a.max_x, a.min_x - b.max_x)
            gap_y = max(b.min_y - a.max_y, a.min_y - b.max_y)
            assert max(gap_x, gap_y) >= spacing - 1e-6


def test_too_large_too_tall_and_full_plates() -> None:
    with pytest.raises(PlateRejectedError) as err:
        arrange([Box(0, 0, 0, 230, 10, 10)], SQUARE_BED, 6, 250)
    assert err.value.code is PlateError.MODEL_TOO_LARGE
    with pytest.raises(PlateRejectedError) as err:
        arrange([Box(0, 0, 0, 10, 10, 251)], SQUARE_BED, 6, 250)
    assert err.value.code is PlateError.MODEL_TOO_TALL
    with pytest.raises(PlateRejectedError) as err:
        arrange([Box(0, 0, 0, 100, 100, 10)] * 5, SQUARE_BED, 6, 250)
    assert err.value.code is PlateError.PLATE_FULL
    # max_print_height 0 means "not set".
    assert arrange([Box(0, 0, 0, 10, 10, 999)], SQUARE_BED, 6, 0)


def test_round_bed_keeps_corners_inside() -> None:
    circle = [(100 * math.cos(a / 32 * 2 * math.pi), 100 * math.sin(a / 32 * 2 * math.pi))
              for a in range(32)]  # fmt: skip
    (move,) = arrange([Box(0, 0, 0, 120, 120, 5)], circle, 6, 0)
    assert move[:2] == pytest.approx((-60, -60))
    with pytest.raises(PlateRejectedError) as err:
        arrange([Box(0, 0, 0, 190, 190, 5)], circle, 6, 0)
    assert err.value.code is PlateError.MODEL_TOO_LARGE


def test_spacing_includes_brims_and_clearance() -> None:
    assert spacing_mm({}) == DEFAULT_SPACING_MM
    assert spacing_mm({"brim_type": "outer_only", "brim_width": "5"}) == 16
    assert spacing_mm(
        {"brim_type": "outer_only", "brim_width": "5", "brim_separation": "0.5"}
    ) == pytest.approx(17)
    assert spacing_mm({"brim_type": "inner_only", "brim_width": "5"}) == DEFAULT_SPACING_MM
    assert spacing_mm({"brim_width": "abc"}) == DEFAULT_SPACING_MM
    assert spacing_mm({"complete_objects": "1", "extruder_clearance_radius": "45"}) == 45


# --- transforms in the 3MF ------------------------------------------------------------------


def test_with_transforms_changes_only_item_tags() -> None:
    model = parse_model(TWO_CUBES)
    boxes = [item_box(model, i) for i in model.items]
    moves = arrange(boxes, SQUARE_BED, 6, 250)
    new = [translated(i.transform, *m) for i, m in zip(model.items, moves, strict=True)]
    xml = with_transforms(TWO_CUBES, new)
    assert xml.split(b"<build>")[0] == TWO_CUBES.split(b"<build>")[0]
    again = parse_model(xml)
    for item, matrix in zip(again.items, new, strict=True):
        assert item.transform == pytest.approx(matrix, abs=1e-5)
    # The rotation of the second part is kept.
    assert again.items[1].transform[:9] == (0, 1, 0, -1, 0, 0, 0, 0, 1)


def test_with_transforms_adds_a_missing_attribute_and_skips_non_printable() -> None:
    xml = model_xml(
        f'<object id="1">{cube_mesh(5)}</object>',
        '<item objectid="1" printable="0" transform="1 0 0 0 1 0 0 0 1 9 9 9"/>'
        '<item objectid="1"/>',
    )
    out = with_transforms(xml, [translated(IDENTITY, 1, 2, 3)])
    assert b'printable="0" transform="1 0 0 0 1 0 0 0 1 9 9 9"' in out
    assert parse_model(out).items[0].transform[9:] == (1, 2, 3)
    with pytest.raises(ValueError, match="fewer"):
        with_transforms(xml, [])
    with pytest.raises(ValueError, match="more"):
        with_transforms(xml, [IDENTITY, IDENTITY])


# --- viewer mesh ---------------------------------------------------------------------------


def test_mesh_is_in_world_coordinates() -> None:
    model = parse_model(TWO_CUBES)
    data = encode_mesh(model)
    assert data[:4] == b"PSPM"
    version, parts = struct.unpack_from("<HI", data, 4)
    assert (version, parts) == (1, 2)
    pos = 10
    boxes = []
    for _ in range(parts):
        vertex_count, triangle_count = struct.unpack_from("<II", data, pos)
        pos += 8
        xyz = struct.unpack_from(f"<{vertex_count * 3}f", data, pos)
        pos += vertex_count * 12
        tri = struct.unpack_from(f"<{triangle_count * 3}I", data, pos)
        pos += triangle_count * 12
        assert max(tri) < vertex_count
        boxes.append((min(xyz[0::3]), min(xyz[1::3]), max(xyz[0::3]), max(xyz[1::3])))
    assert pos == len(data)
    assert boxes[1] == pytest.approx((135, 160, 150, 175))
