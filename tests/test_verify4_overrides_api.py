"""Independent verification (2026-11-30) of the P4 backend fixes: overrides edge cases, D25,
profile warnings. Invented data only."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import BUNDLE, IDS, Env, authed, form, submit, wait_final

from pocketslicer.api import create_app
from pocketslicer.profiles import ProfileLibrary


def _client(e: Env) -> TestClient:
    return authed(create_app(e.settings, e.engine, e.printer, e.store))


def _post_raw(c: TestClient, raw: str):  # type: ignore[no-untyped-def]
    fields = {**form(), "overrides": raw}
    return c.post("/api/jobs", data=fields, files=[("files", ("a.stl", b"solid x\n"))])


def _no_job_folders(e: Env) -> bool:
    jobs = e.settings.data_dir / "jobs"
    return not jobs.exists() or not any(jobs.iterdir())


@pytest.mark.parametrize(
    "raw",
    [
        '{"\\udfff": "0.2"}',
        '{"layer_\\ud800height": "0.2"}',
        '{"layer_height": ' + "9" * 5000 + "}",
        '{"layer_height": 1e999}',
        '{"layer_height": NaN}',
        '{"layer_height": null}',
        '{"layer_height": ["0.2"]}',
        '{"Layer_Height": "0.2"}',
        '{"layer height": "0.2"}',
        '{"layer-height": "0.2"}',
        '{"": "0.2"}',
        '{"layer_height\\n": "0.2"}',
        '{"layer_h\\u0435ight": "0.2"}',  # Cyrillic e
        "null",
        "{}garbage",
    ],
)
def test_malformed_overrides_are_400_without_folder_or_echo(tmp_path: Path, raw: str) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = _post_raw(c, raw)
    assert r.status_code == 400, r.text
    assert r.json() == {"error": "invalid_overrides"}
    assert _no_job_folders(e)
    assert e.engine.calls == []


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("layer_height", "0.2\x00"),
        ("layer_height", "0.2\r"),
        ("layer_height", "0.2" + chr(0x2028)),
        ("layer_height", "0.2\x85"),
        ("layer_height", ""),
        ("layer_height", "-0.2"),
        ("fill_density", "%"),
        ("fill_density", "101%"),
        ("perimeters", "1e3"),
        ("support_material", "2"),
        ("support_material", "true"),
        ("temperature", "210,"),
        ("temperature", ",210"),
        ("fill_pattern", "Gyroid"),
        ("fill_pattern", " gyroid"),
    ],
)
def test_bad_values_name_the_parameter(tmp_path: Path, key: str, value: str) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = submit(c, ["a.stl"], overrides={key: value})
    assert r.status_code == 400, r.text
    assert r.json() == {"error": "invalid_parameter_value", "parameter": key}
    assert _no_job_folders(e)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("fill_density", "15.5%"),
        ("fill_density", "0%"),
        ("fill_density", "100%"),
        ("support_material", "1"),
        ("temperature", "220"),
        ("bed_temperature", "70"),
        ("fill_pattern", "gyroid"),
        ("perimeters", "0"),
    ],
)
def test_values_the_ui_sends_are_accepted(tmp_path: Path, key: str, value: str) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = submit(c, ["a.stl"], overrides={key: value})
        assert r.status_code == 202, r.text
        job = wait_final(c, r.json()["id"])
        lines = e.store.config(job["id"]).read_text(encoding="utf-8").splitlines()
    assert [ln for ln in lines if ln.startswith(f"{key} = ")] == [f"{key} = {value}"]


def test_binary_gcode_fixed_when_preset_lacks_it(tmp_path: Path) -> None:
    e = Env(tmp_path)
    bundle = (e.profiles / BUNDLE).read_text(encoding="utf-8")
    stripped = "\n".join(ln for ln in bundle.splitlines() if not ln.startswith("binary_gcode"))
    (e.profiles / BUNDLE).write_text(stripped + "\n", encoding="utf-8")
    with _client(e) as c:
        job = wait_final(c, submit(c, ["a.stl"]).json()["id"])
        lines = e.store.config(job["id"]).read_text(encoding="utf-8").splitlines()
        r = submit(c, ["a.stl"], overrides={"binary_gcode": "0"})
    assert [ln for ln in lines if ln.startswith("binary_gcode")] == ["binary_gcode = 0"]
    assert r.status_code == 400
    assert r.json() == {"error": "parameter_not_allowed", "parameter": "binary_gcode"}


def test_duplicate_json_keys_last_wins_and_is_validated(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = _post_raw(c, '{"layer_height": "0.15", "layer_height": "abc"}')
    assert r.status_code == 400
    assert r.json() == {"error": "invalid_parameter_value", "parameter": "layer_height"}


def test_too_many_overrides(tmp_path: Path) -> None:
    e = Env(tmp_path)
    raw = "{" + ",".join(f'"k{i}": "1"' for i in range(1001)) + "}"
    with _client(e) as c:
        r = _post_raw(c, raw)
    assert r.status_code == 400 and r.json() == {"error": "invalid_overrides"}


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"printer": IDS["printer"]},
        {**IDS, "printer": IDS["filament"]},  # an id of the wrong type
        {**IDS, "print": ""},
        {**IDS, "print": "%ED%B3%BF"},  # an id that is not a known one
    ],
)
def test_values_endpoint_errors_are_codes(tmp_path: Path, params: dict[str, str]) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = c.get("/api/profiles/values", params=params)
    assert r.status_code == 400
    assert r.json()["error"] in ("invalid_request", "unknown_preset")
    assert set(r.json()) == {"error"}


def test_values_endpoint_wrong_type_id_is_unknown_preset(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = c.get("/api/profiles/values", params={**IDS, "filament": IDS["print"]})
        j = submit(c, ["a.stl"], ids={"filament": IDS["print"]})
    assert r.json() == {"error": "unknown_preset"}
    assert j.status_code == 400 and j.json() == {"error": "unknown_preset"}


def test_missing_each_type_warns(tmp_path: Path) -> None:
    for kept in ("printer", "filament", "print"):
        (tmp_path / kept).mkdir()
        e = Env(tmp_path / kept)
        (e.profiles / BUNDLE).unlink()
        (e.profiles / "one.ini").write_text(f"[{kept}:A]\nlayer_height = 0.2\n", encoding="utf-8")
        with _client(e) as c:
            assert "profiles_none_found" in c.get("/api/config").json()["warnings"], kept


def test_all_types_across_files_do_not_warn(tmp_path: Path) -> None:
    e = Env(tmp_path)
    (e.profiles / BUNDLE).unlink()
    for t in ("printer", "filament", "print"):
        (e.profiles / f"{t}.ini").write_text(f"[{t}:A]\nlayer_height = 0.2\n", encoding="utf-8")
    with _client(e) as c:
        warnings = c.get("/api/config").json()["warnings"]
    assert "profiles_none_found" not in warnings


def test_concurrent_scans_are_consistent(tmp_path: Path) -> None:
    e = Env(tmp_path)
    lib = ProfileLibrary(e.profiles)
    results: list[int] = []
    errors: list[BaseException] = []

    def work() -> None:
        try:
            for _ in range(20):
                scan = lib.scan()
                assert scan is not None
                results.append(len(scan.presets))
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(set(results)) == 1 and results[0] >= 3


def test_override_only_unchanged_value_is_still_accepted(tmp_path: Path) -> None:
    # The UI may send a value equal to the preset's (e.g. "0.20" vs "0.2"): must not fail.
    e = Env(tmp_path)
    with _client(e) as c:
        r = submit(c, ["a.stl"], overrides={"layer_height": "0.20"})
    assert r.status_code == 202, r.text


@pytest.mark.parametrize("raw", ['{"layer_height": "\\ud800"}', '{"layer_height": "0.2\\udc80"}'])
def test_surrogate_in_value_names_the_parameter(tmp_path: Path, raw: str) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = _post_raw(c, raw)
    assert r.status_code == 400
    assert r.json() == {"error": "invalid_parameter_value", "parameter": "layer_height"}
    assert _no_job_folders(e)


def test_empty_overrides_field_means_none(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = _post_raw(c, "")
        assert r.status_code == 202, r.text
        assert wait_final(c, r.json()["id"])["overrides"] == {}
