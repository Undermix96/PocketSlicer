"""Upload, disk and parser limits of P7 (D55): 3MF size checks, MAX_DATA_MB, stale viewer files,
the XML item rewrite and the schema generator's raw strings. Invented data only."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from test_api import Env, authed, submit, wait_final, wait_ready
from test_plate import TWO_CUBES, model_xml

from pocketslicer import plates
from pocketslicer.api import create_app
from pocketslicer.config import load_settings
from pocketslicer.domain.plate import IDENTITY, parse_model, translated, with_transforms
from pocketslicer.tools.option_schema_gen import SchemaError, strip_comments


def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


# --- 3MF uploads ----------------------------------------------------------------------------


def test_3mf_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "a.3mf"
    path.write_bytes(_zip({"3D/3dmodel.model": b"0" * 5000}))
    assert plates.upload_within_limits(path)
    monkeypatch.setattr(plates, "MAX_UPLOAD_3MF_BYTES", 4999)
    assert not plates.upload_within_limits(path)  # the declared unpacked size counts
    monkeypatch.setattr(plates, "MAX_UPLOAD_3MF_BYTES", 1 << 20)
    path.write_bytes(_zip({f"f{i}": b"" for i in range(12)}))
    monkeypatch.setattr(plates, "MAX_UPLOAD_3MF_ENTRIES", 11)
    assert not plates.upload_within_limits(path)
    path.write_bytes(b"not a zip")
    assert plates.upload_within_limits(path)  # the engine reports it with its own reason


def test_a_zip_bomb_upload_is_refused_before_the_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    e = Env(tmp_path)
    monkeypatch.setattr(plates, "MAX_UPLOAD_3MF_BYTES", 100_000)
    bomb = _zip({"3D/3dmodel.model": b"\0" * 200_000})  # a few hundred bytes packed
    assert len(bomb) < 2000
    with authed(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        r = submit(c, ["a.3mf"], bomb)
        assert r.status_code == 400 and r.json() == {"error": "model_too_complex"}
        assert e.engine.calls == []
        assert not list((e.settings.data_dir / "jobs").iterdir())  # no job folder left
        assert submit(c, ["a.stl"]).status_code == 202  # STL is not a zip: not checked


# --- MAX_DATA_MB ----------------------------------------------------------------------------


def test_storage_cap_refuses_new_jobs_and_slices(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with authed(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job = submit(c, ["a.stl"]).json()["id"]
        assert wait_ready(c, job)["state"] == "ready"
        full = e.settings.max_data_mb * 1024 * 1024
        e.store.usage_bytes = lambda: full  # type: ignore[method-assign]
        r = submit(c, ["b.stl"])
        assert r.status_code == 507 and r.json() == {"error": "storage_full"}
        r = c.post(f"/api/jobs/{job}/slice")
        assert r.status_code == 507 and r.json() == {"error": "storage_full"}
        e.store.usage_bytes = lambda: full - 1  # type: ignore[method-assign]
        assert c.post(f"/api/jobs/{job}/slice").status_code == 202


def test_usage_counts_job_files(tmp_path: Path) -> None:
    e = Env(tmp_path)
    e.store.reset_disk()
    assert e.store.usage_bytes() == 0
    with authed(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job = submit(c, ["a.stl"]).json()["id"]
        wait_final(c, job)
        assert e.store.usage_bytes() >= sum(
            p.stat().st_size for p in e.store.folder(job).rglob("*") if p.is_file()
        )


def test_max_data_mb_setting(tmp_path: Path) -> None:
    assert load_settings({"MAX_DATA_MB": "2048"}).max_data_mb == 2048
    bad = load_settings({"MAX_DATA_MB": "1"})
    assert bad.max_data_mb == 5120 and "max_data_mb_invalid" in bad.warnings


# --- stale viewer files (S8) ----------------------------------------------------------------


def test_sweep_keeps_only_the_current_generation(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with authed(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job = submit(c, ["a.stl"]).json()["id"]
        wait_final(c, job)
        assert c.get(f"/api/jobs/{job}/plate").status_code == 200
        current = {e.store.mesh(job).name}
        folder = e.store.folder(job)
        for name in ("plate-999.mesh", "preview-998.bin", "plate-1.mesh"):
            (folder / name).write_bytes(b"old")
        (folder / "x.tmp").write_bytes(b"being written")
        removed = e.store.sweep_stale_views()
        names = {p.name for p in folder.iterdir()}
        assert current <= names
        assert not names & {"plate-999.mesh", "preview-998.bin"} - current
        assert "x.tmp" in names  # a write in progress is never touched
        assert removed >= 2
        assert c.get(f"/api/jobs/{job}/plate").status_code == 200


# --- XML item rewrite (S9) ------------------------------------------------------------------


def test_items_in_comments_and_cdata_are_not_rewritten() -> None:
    from test_plate import NS, cube_mesh

    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<model xmlns="{NS}">'
        '<!-- <item objectid="1" transform="9 9 9 9 9 9 9 9 9 9 9 9"/> -->'
        f'<resources><object id="1" type="model">{cube_mesh(10)}</object></resources>'
        '<metadata name="n"><![CDATA[<item objectid="1"/>]]></metadata>'
        '<build><item objectid="1" note="a > b" transform="1 0 0 0 1 0 0 0 1 0 0 0"/></build>'
        "</model>"
    ).encode()
    out = with_transforms(xml, [translated(IDENTITY, 5, 6, 0)])
    assert b'<!-- <item objectid="1" transform="9 9 9 9 9 9 9 9 9 9 9 9"/> -->' in out
    assert b'<![CDATA[<item objectid="1"/>]]>' in out
    assert b'note="a > b"' in out
    assert parse_model(out).items[0].transform[9:11] == (5.0, 6.0)


def test_items_of_another_namespace_are_left_alone() -> None:
    xml = TWO_CUBES.replace(
        b"<build>", b'<build><x:item xmlns:x="urn:invented" objectid="1" transform="2 0 0"/>'
    )
    new = [translated(IDENTITY, 1, 1, 0), translated(IDENTITY, 2, 2, 0)]
    out = with_transforms(xml, new)
    assert b'<x:item xmlns:x="urn:invented" objectid="1" transform="2 0 0"/>' in out


def test_doctype_and_broken_xml_are_refused() -> None:
    doctype = TWO_CUBES.replace(b"<model", b'<!DOCTYPE model [<!ENTITY a "aaaa">]>\n<model', 1)
    with pytest.raises(ValueError, match="document type"):
        with_transforms(doctype, [IDENTITY, IDENTITY])
    with pytest.raises(ValueError):
        with_transforms(TWO_CUBES[:-20], [IDENTITY, IDENTITY])


def test_rewrite_still_counts_transforms() -> None:
    xml = model_xml("", '<item objectid="1" printable="1"/>')
    with pytest.raises(ValueError):
        with_transforms(xml, [])
    with pytest.raises(ValueError):
        with_transforms(xml, [IDENTITY, IDENTITY])


# --- schema generator raw strings (S10) -----------------------------------------------------


@pytest.mark.parametrize("prefix", ["R", "u8R", "uR", "UR", "LR"])
def test_raw_strings_fail_loudly(prefix: str) -> None:
    with pytest.raises(SchemaError):
        strip_comments(f'auto x = {prefix}"(a "quoted" // not a comment)";')


@pytest.mark.parametrize(
    "source",
    ['def->label = L("R");', "char c = 'R'; auto s = \"R\";", 'FOO_R "x"', '/* R"(x)" */ a;'],
)
def test_ordinary_text_with_r_is_not_a_raw_string(source: str) -> None:
    strip_comments(source)
