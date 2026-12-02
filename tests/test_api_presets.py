"""API for presets from config bundles and parameter overrides (D22-D24), with fake engine."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import BUNDLE, IDS, Env, authed, form, submit, wait_final

from pocketslicer import profiles as profiles_module
from pocketslicer.api import create_app
from pocketslicer.domain.presets import PresetType, parse_bundle, preset_id

SECRETS = ("invented-not-a-key", "invented-not-a-password", "/invented/script.sh")


def _client(e: Env) -> TestClient:
    return authed(create_app(e.settings, e.engine, e.printer, e.store))


def _values(c: TestClient, **ids: str) -> dict[str, str]:
    r = c.get("/api/profiles/values", params={**IDS, **ids})
    assert r.status_code == 200, r.text
    values: dict[str, str] = r.json()["values"]
    return values


# --- Listing and warnings ------------------------------------------------------------------


def test_presets_from_several_bundles_are_kept_apart(tmp_path: Path) -> None:
    e = Env(tmp_path)
    other = "[filament:Invented PLA]\ntemperature = 199\n[print:Other]\nlayer_height = 0.3\n"
    (e.profiles / "other.ini").write_text(other, encoding="utf-8")
    with _client(e) as c:
        listed = c.get("/api/profiles").json()
        names = [p["name"] for p in listed["filament"]]
        assert names == ["Invented PLA", "Invented PLA"]  # same name, two files, two ids
        assert len({p["id"] for p in listed["filament"]}) == 2
        assert [p["name"] for p in listed["print"]] == ["Invented 0.20mm", "Other"]
        assert c.get("/api/config").json()["warnings"] == []


@pytest.mark.parametrize(
    ("content", "warning"),
    [
        (b"layer_height = 0.2\n", "profile_file_not_bundle"),
        (b"[print:A]\nnotes = \xff\xfe\n", "profile_file_unreadable"),
    ],
)
def test_bad_files_give_a_warning_and_are_ignored(
    tmp_path: Path, content: bytes, warning: str
) -> None:
    e = Env(tmp_path)
    (e.profiles / "bad.ini").write_bytes(content)
    with _client(e) as c:
        assert warning in c.get("/api/config").json()["warnings"]
        assert len(c.get("/api/profiles").json()["print"]) == 1


def test_too_large_file_is_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    e = Env(tmp_path)
    monkeypatch.setattr(profiles_module, "MAX_BUNDLE_BYTES", 10)
    with _client(e) as c:
        cfg = c.get("/api/config").json()
        assert "profile_file_too_large" in cfg["warnings"]
        assert "profiles_none_found" in cfg["warnings"]


def test_empty_folder_warns_and_jobs_are_refused(tmp_path: Path) -> None:
    e = Env(tmp_path)
    (e.profiles / BUNDLE).unlink()
    with _client(e) as c:
        assert "profiles_none_found" in c.get("/api/config").json()["warnings"]
        assert c.get("/api/profiles").json() == {"printer": [], "filament": [], "print": []}
        r = submit(c, ["a.stl"])
        assert r.status_code == 400 and r.json() == {"error": "unknown_preset"}


def test_changed_file_is_read_again(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        assert len(c.get("/api/profiles").json()["print"]) == 1
        extra = "\n[print:Invented 0.30mm]\nlayer_height = 0.3\n"
        with (e.profiles / BUNDLE).open("a", encoding="utf-8") as fh:
            fh.write(extra)
        assert len(c.get("/api/profiles").json()["print"]) == 2
        (e.profiles / BUNDLE).unlink()
        assert c.get("/api/profiles").json()["print"] == []


# --- Values --------------------------------------------------------------------------------


def test_values_are_the_merged_presets_without_denied_keys(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        values = _values(c)
    presets = {
        p.type: p.values
        for p in parse_bundle((e.profiles / BUNDLE).read_text(encoding="utf-8"), BUNDLE).presets
    }
    assert values["layer_height"] == presets[PresetType.PRINT]["layer_height"]
    assert values["temperature"] == presets[PresetType.FILAMENT]["temperature"]
    assert values["bed_shape"] == presets[PresetType.PRINTER]["bed_shape"]
    for key in ("post_process", "host_type", "print_host", "printhost_apikey"):
        assert key not in values


@pytest.mark.parametrize(
    ("params", "status", "code"),
    [
        ({"printer": "nope"}, 400, "unknown_preset"),
        ({"print": IDS["printer"]}, 400, "unknown_preset"),
    ],
)
def test_values_errors(tmp_path: Path, params: dict[str, str], status: int, code: str) -> None:
    with _client(Env(tmp_path)) as c:
        r = c.get("/api/profiles/values", params={**IDS, **params})
        assert r.status_code == status and r.json() == {"error": code}


def test_values_need_all_three_presets(tmp_path: Path) -> None:
    with _client(Env(tmp_path)) as c:
        r = c.get("/api/profiles/values", params={"printer": IDS["printer"]})
        assert r.status_code == 400 and r.json() == {"error": "invalid_request"}


# --- Jobs with overrides -------------------------------------------------------------------


def _config_lines(e: Env, job_id: str) -> list[str]:
    return e.store.config(job_id).read_text(encoding="utf-8").splitlines()


def test_job_config_is_merged_with_overrides_last(tmp_path: Path) -> None:
    e = Env(tmp_path)
    overrides = {"layer_height": "0.15", "temperature": "222", "fill_pattern": "gyroid"}
    with _client(e) as c:
        r = submit(c, ["a.stl"], overrides=overrides)
        assert r.status_code == 202, r.text
        job = wait_final(c, r.json()["id"])
        lines = _config_lines(e, job["id"])
    assert job["state"] == "done"
    assert job["presets"] == {
        "printer": "Invented Printer 220",
        "filament": "Invented PLA",
        "print": "Invented 0.20mm",
    }
    assert job["overrides"] == overrides
    for key, value in overrides.items():
        assert [line for line in lines if line.startswith(f"{key} = ")] == [f"{key} = {value}"]
    assert not [line for line in lines if line.split(" = ")[0] in ("post_process", "host_type")]
    assert not [line for line in lines if line.startswith("printhost_")]


def test_job_without_overrides(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        job = wait_final(c, submit(c, ["a.stl"]).json()["id"])
    assert job["state"] == "done" and job["overrides"] == {}


@pytest.mark.parametrize(
    ("overrides", "code", "parameter"),
    [
        ({"temperature": "abc"}, "invalid_parameter_value", "temperature"),
        ({"fill_pattern": "nope"}, "invalid_parameter_value", "fill_pattern"),
        ({"layer_height": "0.2\npost_process = x"}, "invalid_parameter_value", "layer_height"),
        ({"post_process": "/bin/sh"}, "parameter_not_allowed", "post_process"),
        ({"printhost_apikey": "x"}, "parameter_not_allowed", "printhost_apikey"),
        ({"foo_unknown_key": "1"}, "unknown_parameter", "foo_unknown_key"),
        ({"layer_height": 0.2}, "invalid_overrides", None),
    ],
)
def test_override_errors(
    tmp_path: Path, overrides: dict[str, object], code: str, parameter: str | None
) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = submit(c, ["a.stl"], overrides=overrides)
    expected = {"error": code} if parameter is None else {"error": code, "parameter": parameter}
    assert r.status_code == 400 and r.json() == expected
    assert not any((e.settings.data_dir / "jobs").iterdir())
    assert e.engine.calls == []


@pytest.mark.parametrize("raw", ["not json", "[1, 2]", "[" * 100000 + "]" * 100000, '"x"'])
def test_malformed_override_field(tmp_path: Path, raw: str) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        fields = {**form(), "overrides": raw}
        r = c.post("/api/jobs", data=fields, files=[("files", ("a.stl", b"solid x\n"))])
    assert r.status_code == 400 and r.json() == {"error": "invalid_overrides"}


def test_preset_with_unsafe_value_is_refused(tmp_path: Path) -> None:
    e = Env(tmp_path)
    unsafe = "[printer:P]\nprinter_notes = a" + chr(0x2028) + "b\n[filament:F]\n[print:S]\n"
    (e.profiles / "unsafe.ini").write_text(unsafe, encoding="utf-8")
    ids = {
        t.value: preset_id("unsafe.ini", t, n)
        for t, n in ((PresetType.PRINTER, "P"), (PresetType.FILAMENT, "F"), (PresetType.PRINT, "S"))
    }
    with _client(e) as c:
        r = submit(c, ["a.stl"], ids=ids)
    assert r.status_code == 400 and r.json() == {"error": "preset_invalid"}


# --- Privacy -------------------------------------------------------------------------------


def test_secrets_and_names_never_leak(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    e = Env(tmp_path)
    with caplog.at_level(logging.DEBUG), _client(e) as c:
        texts = [c.get(p).text for p in ("/api/config", "/api/profiles")]
        texts.append(c.get("/api/profiles/values", params=IDS).text)
        job = wait_final(c, submit(c, ["a.stl"]).json()["id"])
        texts.append(str(job))
        texts.append(e.store.config(job["id"]).read_text(encoding="utf-8"))
    for text in texts:
        for secret in SECRETS:
            assert secret not in text
    # Logs hold counts only: no preset names, no values (owner rule).
    assert "Invented" not in caplog.text
    assert "invented-not" not in caplog.text


# --- Review of the P4 backend (2026-11-30) ---------------------------------------------------


def test_binary_gcode_is_always_off_and_not_overridable(tmp_path: Path) -> None:
    # D25: Klipper needs plain-text G-code, whatever the presets say.
    e = Env(tmp_path)
    bundle = (e.profiles / BUNDLE).read_text(encoding="utf-8")
    (e.profiles / BUNDLE).write_text(
        bundle.replace("binary_gcode = 0", "binary_gcode = 1"), encoding="utf-8"
    )
    with _client(e) as c:
        r = submit(c, ["a.stl"], overrides={"binary_gcode": "1"})
        assert r.status_code == 400
        assert r.json() == {"error": "parameter_not_allowed", "parameter": "binary_gcode"}
        job = wait_final(c, submit(c, ["a.stl"]).json()["id"])
        lines = _config_lines(e, job["id"])
    assert [line for line in lines if line.startswith("binary_gcode")] == ["binary_gcode = 0"]


def test_missing_preset_type_gives_a_warning(tmp_path: Path) -> None:
    e = Env(tmp_path)
    (e.profiles / BUNDLE).unlink()
    (e.profiles / "only-print.ini").write_text("[print:A]\nlayer_height = 0.2\n", encoding="utf-8")
    with _client(e) as c:
        assert "profiles_none_found" in c.get("/api/config").json()["warnings"]


def test_preset_with_unusable_value_gives_a_warning(tmp_path: Path) -> None:
    e = Env(tmp_path)
    unsafe = "[print:S]\nnotes = a" + chr(0x2028) + "b\n"
    (e.profiles / "unsafe.ini").write_text(unsafe, encoding="utf-8")
    with _client(e) as c:
        assert "profile_preset_invalid" in c.get("/api/config").json()["warnings"]


def test_file_growing_past_the_limit_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    e = Env(tmp_path)
    size = (e.profiles / BUNDLE).stat().st_size
    monkeypatch.setattr(profiles_module, "MAX_BUNDLE_BYTES", size - 1)
    real_stat = Path.stat

    def small_stat(self: Path, *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        result = real_stat(self, *args, **kwargs)  # type: ignore[arg-type]
        if self.name == BUNDLE:
            import os

            values = list(result)
            values[6] = 10  # st_size as seen before the file grew
            return os.stat_result(values)
        return result

    monkeypatch.setattr(Path, "stat", small_stat)
    with _client(e) as c:
        assert "profile_file_too_large" in c.get("/api/config").json()["warnings"]
