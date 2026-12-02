"""Independent verification of the P4 backend (presets, overrides; D22-D24), round 3.

Edge cases written by a reviewer that did not see how the change was implemented.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import BUNDLE, IDS, STL, Env, authed, form, submit, wait_final

from pocketslicer.api import create_app
from pocketslicer.domain.presets import PresetType, preset_id
from pocketslicer.profiles import ProfileLibrary


def _client(e: Env) -> TestClient:
    return authed(create_app(e.settings, e.engine, e.printer, e.store))


def _job_dirs(e: Env) -> list[Path]:
    root = e.settings.data_dir / "jobs"
    return sorted(root.iterdir()) if root.exists() else []


def _post_raw_overrides(c: TestClient, raw: str, names: tuple[str, ...] = ("a.stl",)):  # type: ignore[no-untyped-def]
    data = {**IDS, "overrides": raw}
    files = [("files", (n, STL, "application/octet-stream")) for n in names]
    return c.post("/api/jobs", data=data, files=files)


# --- Overrides: malformed JSON must be a 400 invalid_overrides, never a 500 ------------------


@pytest.mark.parametrize(
    "raw",
    [
        "null",
        "[]",
        '"x"',
        "1",
        "true",
        "NaN",
        '{"layer_height": null}',
        '{"layer_height": 0.2}',
        '{"layer_height": true}',
        '{"layer_height": ["0.2"]}',
        '{"layer_height": {"v": "0.2"}}',
        "[" * 100000,
        "{" * 100000,
        "",
        "   ",
    ],
)
def test_malformed_overrides_are_400(tmp_path: Path, raw: str) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = _post_raw_overrides(c, raw)
        # An empty field may be read as the default "{}" (a valid empty override set).
        if raw.strip() == "" and r.status_code == 202:
            return
        assert r.status_code == 400, r.text
        assert r.json() in ({"error": "invalid_overrides"}, {"error": "invalid_request"})
        assert _job_dirs(e) == []


def test_huge_integer_in_overrides_is_400_not_500(tmp_path: Path) -> None:
    # json.loads raises a plain ValueError (not JSONDecodeError) for integers longer than
    # sys.get_int_max_str_digits(): it must still be invalid_overrides.
    e = Env(tmp_path)
    with _client(e) as c:
        r = _post_raw_overrides(c, '{"layer_height": ' + "1" * 5000 + "}")
        assert r.status_code == 400, r.text
        assert r.json() == {"error": "invalid_overrides"}


def test_lone_surrogate_value_is_refused_and_leaves_no_folder(tmp_path: Path) -> None:
    # JSON "\ud800" decodes to a str that cannot be encoded as UTF-8.
    e = Env(tmp_path)
    with _client(e) as c:
        r = _post_raw_overrides(c, '{"notes": "\\ud800"}')
        assert _job_dirs(e) == [], "orphan job folder"
        assert r.status_code == 400, r.text
        assert r.json().get("error") in ("invalid_parameter_value", "invalid_overrides")


def test_lone_surrogate_key_is_refused_cleanly(tmp_path: Path) -> None:
    # The offending key is echoed as "parameter": it must not break the JSON response.
    e = Env(tmp_path)
    with _client(e) as c:
        r = _post_raw_overrides(c, '{"\\ud800": "1"}')
        assert r.status_code == 400, r.text
        assert r.json().get("error") in ("unknown_parameter", "invalid_overrides")


def test_duplicate_json_keys_last_wins_and_is_validated(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = _post_raw_overrides(c, '{"temperature": "215", "temperature": "abc"}')
        assert r.status_code == 400
        assert r.json() == {"error": "invalid_parameter_value", "parameter": "temperature"}


def test_huge_overrides_field_is_refused_without_crash(tmp_path: Path) -> None:
    e = Env(tmp_path)
    big = json.dumps({"notes": "x" * 60000, **{f"k{i}": "1" for i in range(2000)}})
    with _client(e) as c:
        r = _post_raw_overrides(c, big)
        assert r.status_code in (400, 413), r.text
        assert "error" in r.json()
        assert _job_dirs(e) == []


def test_override_for_key_of_another_preset_type_is_accepted(tmp_path: Path) -> None:
    # temperature lives in the filament preset, layer_height in print, bed_shape in printer.
    e = Env(tmp_path)
    with _client(e) as c:
        r = submit(c, ["a.stl"], overrides={"temperature": "222", "layer_height": "0.15"})
        assert r.status_code == 202, r.text
        job = wait_final(c, r.json()["id"])
        assert job["overrides"] == {"temperature": "222", "layer_height": "0.15"}
        text = (e.store.config(job["id"])).read_text(encoding="utf-8")
        lines = [
            ln for ln in text.splitlines() if ln.startswith(("temperature =", "layer_height ="))
        ]
        assert lines == ["layer_height = 0.15", "temperature = 222"] or sorted(lines) == sorted(
            ["layer_height = 0.15", "temperature = 222"]
        )


@pytest.mark.parametrize("key", ["post_process", "print_host", "host_type", "printhost_apikey"])
def test_denied_overrides_are_refused_even_if_valid_strings(tmp_path: Path, key: str) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = submit(c, ["a.stl"], overrides={key: "/bin/true"})
        assert r.status_code == 400
        assert r.json() == {"error": "parameter_not_allowed", "parameter": key}
        assert _job_dirs(e) == []


# --- Ordering of validation vs upload --------------------------------------------------------


def test_unknown_preset_with_oversized_upload_never_creates_a_folder(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        big = b"x" * (1024 * 1024 + 10)  # MAX_UPLOAD_MB is 1
        r = submit(c, ["a.stl"], data=big, ids={"printer": "0" * 16})
        assert r.status_code in (400, 413)
        assert r.json()["error"] in ("unknown_preset", "upload_too_large")
        assert _job_dirs(e) == []


def test_invalid_override_with_oversized_upload(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        big = b"x" * (1024 * 1024 + 10)
        r = submit(c, ["a.stl"], data=big, overrides={"temperature": "abc"})
        assert r.status_code in (400, 413)
        assert _job_dirs(e) == []


def test_unknown_preset_with_empty_file_part(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = c.post(
            "/api/jobs",
            data=form(ids={"print": "nope"}),
            files=[("files", ("", b"", "application/octet-stream"))],
        )
        assert r.status_code == 400
        assert r.json()["error"] in ("unknown_preset", "no_files", "invalid_request")
        assert _job_dirs(e) == []


def test_preset_of_wrong_type_is_unknown(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        swapped = {"printer": IDS["print"], "print": IDS["printer"]}
        assert submit(c, ["a.stl"], ids=swapped).json() == {"error": "unknown_preset"}
        r = c.get("/api/profiles/values", params={**IDS, **swapped})
        assert r.status_code == 400 and r.json() == {"error": "unknown_preset"}


def test_values_with_repeated_query_params(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        url = (
            f"/api/profiles/values?printer=bogus&printer={IDS['printer']}"
            f"&filament={IDS['filament']}&print={IDS['print']}"
        )
        r = c.get(url)
        assert r.status_code in (200, 400)
        assert "error" in r.json() or "values" in r.json()


def test_values_missing_param_is_invalid_request(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = c.get("/api/profiles/values", params={"printer": IDS["printer"]})
        assert r.status_code == 400 and r.json() == {"error": "invalid_request"}


# --- Profile folder edge cases ----------------------------------------------------------------


def test_uppercase_ini_suffix_is_read(tmp_path: Path) -> None:
    e = Env(tmp_path)
    (e.profiles / "UPPER.INI").write_text("[print:Upper]\nlayer_height = 0.1\n", encoding="utf-8")
    with _client(e) as c:
        names = [p["name"] for p in c.get("/api/profiles").json()["print"]]
        assert "Upper" in names


def test_directory_named_ini_is_ignored(tmp_path: Path) -> None:
    e = Env(tmp_path)
    (e.profiles / "folder.ini").mkdir()
    (e.profiles / "folder.ini" / "inner.ini").write_text("[print:Inner]\n", encoding="utf-8")
    with _client(e) as c:
        cfg = c.get("/api/config").json()
        assert cfg["warnings"] == []
        assert "Inner" not in [p["name"] for p in c.get("/api/profiles").json()["print"]]


def test_symlinks(tmp_path: Path) -> None:
    e = Env(tmp_path)
    try:
        (e.profiles / "dangling.ini").symlink_to(tmp_path / "missing.ini")
        (e.profiles / "dirlink.ini").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not permitted on this system")
    with _client(e) as c:
        assert c.get("/api/config").status_code == 200
        assert c.get("/api/profiles").status_code == 200


def test_odd_preset_names(tmp_path: Path) -> None:
    e = Env(tmp_path)
    names = ["Ünïcødé ✓ 0.2", "With ] bracket", "a = b", "x:y:z", "[nested]"]
    text = "".join(f"[print:{n}]\nlayer_height = 0.25\n" for n in names)
    (e.profiles / "odd.ini").write_text(text, encoding="utf-8")
    with _client(e) as c:
        listed = {p["name"]: p["id"] for p in c.get("/api/profiles").json()["print"]}
        for n in names:
            assert n in listed, n
            assert listed[n] == preset_id("odd.ini", PresetType.PRINT, n)
        r = submit(c, ["a.stl"], ids={"print": listed["With ] bracket"]})
        assert r.status_code == 202, r.text
        job = wait_final(c, r.json()["id"])
        assert job["presets"]["print"] == "With ] bracket"
        config = e.store.config(job["id"]).read_text(encoding="utf-8")
        assert "With ] bracket" not in config
        assert "layer_height = 0.25" in config.splitlines()


def test_same_name_in_two_files_selects_the_right_one(tmp_path: Path) -> None:
    e = Env(tmp_path)
    (e.profiles / "zz.ini").write_text(
        "[print:Invented 0.20mm]\nlayer_height = 0.33\n", encoding="utf-8"
    )
    with _client(e) as c:
        other = preset_id("zz.ini", PresetType.PRINT, "Invented 0.20mm")
        v1 = c.get("/api/profiles/values", params=IDS).json()["values"]
        v2 = c.get("/api/profiles/values", params={**IDS, "print": other}).json()["values"]
        assert v1["layer_height"] == "0.2"
        assert v2["layer_height"] == "0.33"


def test_file_replaced_with_same_size_is_read_again(tmp_path: Path) -> None:
    lib_dir = tmp_path / "p"
    lib_dir.mkdir()
    f = lib_dir / "b.ini"
    f.write_text("[print:A]\nlayer_height = 0.1\n", encoding="utf-8")
    lib = ProfileLibrary(lib_dir)
    scan = lib.scan()
    assert scan is not None and [p.name for p in scan.presets.values()] == ["A"]
    st = f.stat()
    f.write_text("[print:B]\nlayer_height = 0.1\n", encoding="utf-8")
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    scan = lib.scan()
    assert scan is not None and [p.name for p in scan.presets.values()] == ["B"]


def test_concurrent_scans_while_files_change(tmp_path: Path) -> None:
    lib_dir = tmp_path / "p"
    lib_dir.mkdir()
    lib = ProfileLibrary(lib_dir)
    stop = threading.Event()
    errors: list[BaseException] = []

    def writer() -> None:
        i = 0
        while not stop.is_set():
            path = lib_dir / f"f{i % 5}.ini"
            try:
                if i % 3 == 0 and path.exists():
                    path.unlink()
                else:
                    path.write_text(f"[print:P{i}]\nlayer_height = 0.{i % 9 + 1}\n" * (i % 7 + 1))
            except OSError:
                pass
            i += 1

    def scanner() -> None:
        try:
            while not stop.is_set():
                lib.scan()
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=writer)] + [
        threading.Thread(target=scanner) for _ in range(4)
    ]
    for t in threads:
        t.start()
    time.sleep(1.5)
    stop.set()
    for t in threads:
        t.join()
    assert errors == []
    final = lib.scan()
    assert final is not None


# --- Job config file ----------------------------------------------------------------------------


def test_job_config_encoding_and_contents(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = submit(c, ["a.stl"], overrides={"notes": "Ünïcødé ✓ text = with ; # [x]"})
        assert r.status_code == 202, r.text
        job = wait_final(c, r.json()["id"])
        raw = e.store.config(job["id"]).read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        assert b"\r" not in raw
        text = raw.decode("utf-8")
        assert "notes = Ünïcødé ✓ text = with ; # [x]" in text.splitlines()
        for line in text.splitlines()[1:]:
            key = line.split(" = ", 1)[0]
            assert key not in ("post_process", "host_type", "print_host")
            assert not key.startswith("printhost_")
        # notes appears exactly once (no duplicated keys in the merged file)
        keys = [ln.split(" = ", 1)[0] for ln in text.splitlines()[1:]]
        assert len(keys) == len(set(keys))


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_job_config_not_world_writable(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        r = submit(c, ["a.stl"])
        job = wait_final(c, r.json()["id"])
        mode = e.store.config(job["id"]).stat().st_mode
        assert not mode & 0o002


def test_no_preset_names_or_values_in_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    e = Env(tmp_path)
    (e.profiles / "odd.ini").write_text(
        "[print:SecretPresetName]\nlayer_height = 0.25\nnotes = SecretNoteValue\n",
        encoding="utf-8",
    )
    (e.profiles / "bad.ini").write_bytes(b"[print:SecretBad]\nnotes = \xff\n")
    with caplog.at_level(logging.DEBUG), _client(e) as c:
        c.get("/api/config")
        listed = {p["name"]: p["id"] for p in c.get("/api/profiles").json()["print"]}
        r = submit(
            c,
            ["SecretModel.stl"],
            ids={"print": listed["SecretPresetName"]},
            overrides={"notes": "SecretOverride"},
        )
        wait_final(c, r.json()["id"])
        submit(c, ["a.stl"], overrides={"SecretUnknownKey": "1"})
    text = caplog.text
    for secret in ("Secret", "odd.ini", "bad.ini", BUNDLE):
        assert secret not in text, secret
