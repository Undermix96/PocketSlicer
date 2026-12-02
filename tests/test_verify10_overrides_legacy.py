"""Independent verification (2026-12-01) of D30/D31 and the comment-stripping schema generator.
Invented data only."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from test_api import BUNDLE, IDS, Env, authed, form, submit, wait_final, wait_ready

from pocketslicer.api import create_app
from pocketslicer.domain.presets import PresetType, parse_bundle, validate_overrides
from pocketslicer.option_schema import load_schema
from pocketslicer.tools.option_schema_gen import strip_comments

SECRET = "invented-octoprint-secret-9f3"
LEGACY = ("octoprint_apikey", "octoprint_host", "octoprint_cafile")


def _client(e: Env) -> TestClient:
    return authed(create_app(e.settings, e.engine, e.printer, e.store))


def _inject(e: Env, lines: list[str]) -> None:
    path = e.profiles / BUNDLE
    text = path.read_text(encoding="utf-8")
    head = "[print:Invented 0.20mm]\n"
    assert head in text
    path.write_text(text.replace(head, head + "\n".join(lines) + "\n"), encoding="utf-8")


def _err(r: Response) -> dict[str, Any]:
    assert r.status_code == 400, r.text
    body: dict[str, Any] = r.json()
    return body


def _code(key: str, value: str, avail: list[str] | None = None) -> str:
    with pytest.raises(Exception) as ei:
        validate_overrides({key: value}, [key] if avail is None else avail, load_schema())
    return str(ei.value.code.value)  # type: ignore[attr-defined]


# ---- strip_comments ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("src", "out"),
    [
        ('a "x // y" b // c\nd', 'a "x // y" b     \nd'),
        ('a "x /* y */ z" b', 'a "x /* y */ z" b'),
        ("a '\"' // c\nb", "a '\"'     \nb"),
        ("a '\\'' // c\nb", "a '\\''     \nb"),
        ('a "q\\" // still string" // c\nb', 'a "q\\" // still string"     \nb'),
        ("a /* x\ny */ b", "a     \n     b"),
        ("a // /* x\nb */ c", "a        \nb */ c"),
        ("a /* x", "a     "),
        ("a /* x // y */ b", "a              b"),
        ("a /**/ b", "a      b"),
        ("a /*/ b */ c", "a          c"),
        ("a // x", "a     "),
        ("a //", "a   "),
        ("a /", "a /"),
    ],
)
def test_strip_comments_cases(src: str, out: str) -> None:
    got = strip_comments(src)
    assert got == out
    assert len(got) == len(src) and got.count("\n") == src.count("\n")


@pytest.mark.parametrize(
    "src",
    [
        'x = "unterminated // not a comment\ny // c\n',
        "x = '\n// c\n",
        "// only\n/* only */\n",
        # Raw strings now stop the generator instead (S10, D55): tests/test_limits.py.
    ],
)
def test_strip_comments_keeps_line_structure(src: str) -> None:
    got = strip_comments(src)
    assert len(got) == len(src)
    assert [len(x) for x in got.split("\n")] == [len(x) for x in src.split("\n")]


def test_strip_comments_stray_quote_does_not_hide_next_line_comment() -> None:
    got = strip_comments("a = it's;\nb // 'c\nd\n")
    assert "'c" not in got


# ---- denied legacy keys ------------------------------------------------------------------------


@pytest.mark.parametrize("key", LEGACY)
def test_bundle_drops_legacy_keys_with_blank_variants(key: str) -> None:
    text = (
        f"[print:X]\nlayer_height = 0.2\n{key} = {SECRET}\n  {key}\t=\t{SECRET}  \n"
        f"{key}={SECRET}\r\n"
    )
    (p,) = parse_bundle(text, "f").presets
    assert p.type is PresetType.PRINT
    assert key not in p.values
    assert SECRET not in json.dumps(dict(p.values))
    assert p.values["layer_height"] == "0.2"


@pytest.mark.parametrize("key", LEGACY)
def test_override_of_legacy_key_refused_even_when_absent(key: str) -> None:
    assert _code(key, "x", []) == "parameter_not_allowed"
    assert _code(key, "x", [key]) == "parameter_not_allowed"


@pytest.mark.parametrize("key", LEGACY)
def test_api_legacy_keys_never_returned_written_or_logged(
    tmp_path: Path, key: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    e = Env(tmp_path)
    _inject(e, [f"{key} = {SECRET}", f"  {key}  =  {SECRET}  "])
    q = {"printer": IDS["printer"], "filament": IDS["filament"], "print": IDS["print"]}
    with _client(e) as c:
        v = c.get("/api/profiles/values", params=q)
        assert v.status_code == 200
        assert SECRET not in v.text and key not in v.text
        assert SECRET not in c.get("/api/profiles").text
        r = submit(c, ["a.stl"], overrides={key: "x"})
        assert _err(r) == {"error": "parameter_not_allowed", "parameter": key}
        r = submit(c, ["a.stl"])
        assert r.status_code == 202, r.text
        job = wait_final(c, r.json()["id"])
        assert SECRET not in json.dumps(job)
        cfg = e.store.config(job["id"]).read_text(encoding="utf-8")
        assert SECRET not in cfg and "octoprint" not in cfg
        jid = submit(c, ["a.stl"]).json()["id"]
        wait_ready(c, jid)
        put = c.put(f"/api/jobs/{jid}/config", json={**IDS, "overrides": {key: "x"}})
        assert _err(put) == {"error": "parameter_not_allowed", "parameter": key}
    assert SECRET not in caplog.text


# ---- fill_density and rewritten values ---------------------------------------------------------


@pytest.mark.parametrize("value", ["1", "0.2", "20", "0", "100", "1 ", " 20%", "20% ", "%", "20%%"])
def test_fill_density_requires_percent(value: str) -> None:
    assert _code("fill_density", value) == "invalid_parameter_value"


@pytest.mark.parametrize("value", ["0%", "1%", "20%", "15.5%", "100%"])
def test_fill_density_percent_accepted(value: str) -> None:
    out = validate_overrides({"fill_density": value}, ["fill_density"], load_schema())
    assert out == {"fill_density": value}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("perimeter_acceleration", "25"),
        ("infill_acceleration", "50"),
        ("skirt_height", "-1"),
        ("perimeter_acceleration", " 25"),
        ("perimeter_acceleration", "25 "),
        ("perimeter_acceleration", "\t25"),
        ("infill_acceleration", "50\t"),
        ("skirt_height", " -1"),
        ("skirt_height", "-1 "),
        ("skirt_height", "-1\v"),
        ("skirt_height", "-1\f"),
    ],
)
def test_rewritten_values_refused_incl_blank_variants(key: str, value: str) -> None:
    assert _code(key, value) == "invalid_parameter_value"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("perimeter_acceleration", "26"),
        ("perimeter_acceleration", "24"),
        ("perimeter_acceleration", "25.5"),
        ("perimeter_acceleration", "250"),
        ("perimeter_acceleration", "0"),
        ("infill_acceleration", "49"),
        ("infill_acceleration", "51"),
        ("infill_acceleration", "500"),
        ("skirt_height", "0"),
        ("skirt_height", "1"),
        ("skirt_height", "3"),
    ],
)
def test_neighbouring_values_accepted(key: str, value: str) -> None:
    assert validate_overrides({key: value}, [key], load_schema()) == {key: value}


@pytest.mark.parametrize(
    ("key", "value"),
    [("perimeter_acceleration", "25"), ("skirt_height", "-1"), ("fill_density", "1")],
)
def test_api_refuses_rewritten_values_on_post_and_put(tmp_path: Path, key: str, value: str) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = submit(c, ["a.stl"], overrides={key: value})
        assert _err(r) == {"error": "invalid_parameter_value", "parameter": key}
        jid = submit(c, ["a.stl"]).json()["id"]
        wait_ready(c, jid)
        put = c.put(f"/api/jobs/{jid}/config", json={**IDS, "overrides": {key: value}})
        assert _err(put) == {"error": "invalid_parameter_value", "parameter": key}
        assert c.get(f"/api/jobs/{jid}").json()["overrides"] == {}


def test_api_accepts_neighbours_and_machine_limits(tmp_path: Path) -> None:
    e = Env(tmp_path)
    q = {"printer": IDS["printer"], "filament": IDS["filament"], "print": IDS["print"]}
    with _client(e) as c:
        v = c.get("/api/profiles/values", params=q).json()["values"]
        ov = {"perimeter_acceleration": "26", "infill_acceleration": "51", "fill_density": "25%"}
        if "skirt_height" in v:
            ov["skirt_height"] = "0"
        limits = [k for k in v if k.startswith("machine_max_")]
        if limits:
            ov[limits[0]] = v[limits[0]]
        r = submit(c, ["a.stl"], overrides=ov)
        assert r.status_code == 202, r.text


def test_legacy_key_spelling_variants_are_not_a_bypass(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        for k in ("OCTOPRINT_APIKEY", "octoprint_apikey ", " octoprint_host", "octoprint-host"):
            r = c.post(
                "/api/jobs",
                data={**form(), "overrides": json.dumps({k: "x"})},
                files=[("files", ("a.stl", b"solid x\n"))],
            )
            assert r.status_code == 400
            assert r.json() == {"error": "invalid_overrides"}


# ---- generator output --------------------------------------------------------------------------


def test_schema_has_no_commented_out_options() -> None:
    s = load_schema()
    assert "infill_only_where_needed" not in s.options and "pad_edge_radius" not in s.options
    for k in ("support_material_contact_distance", "support_material_bottom_contact_distance"):
        assert s.options[k].min is None
