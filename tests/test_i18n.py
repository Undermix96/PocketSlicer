"""Every code the backend can return has a translation in every language (D18)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pocketslicer.config import DEFAULTS
from pocketslicer.domain.jobs import JobState, SliceError
from pocketslicer.domain.plate import PlateError
from pocketslicer.domain.presets import OverrideError
from pocketslicer.ports import SendError

ROOT = Path(__file__).parents[1]
I18N = ROOT / "frontend" / "i18n"
SRC = ROOT / "src" / "pocketslicer"


def _load(lang: str) -> dict[str, str]:
    data: dict[str, str] = json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))
    return data


def _api_error_codes() -> set[str]:
    text = (SRC / "api.py").read_text(encoding="utf-8")
    return set(re.findall(r'error\(\d{3}, "([a-z_]+)"\)', text))


def _warning_codes() -> set[str]:
    text = (SRC / "config.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'warnings\.append\("([a-z_]+)"\)', text))
    codes |= {f"{key.lower()}_invalid" for key in DEFAULTS}
    codes |= set(re.findall(r'warnings\.append\("([a-z_]+)"\)', (SRC / "api.py").read_text()))
    codes.add("profiles_dir_unreadable")
    profiles = (SRC / "profiles.py").read_text(encoding="utf-8")
    codes |= set(re.findall(r'"(profiles?_[a-z_]+)"', profiles))
    codes.add("server_unreachable")  # produced by the frontend itself
    return codes


def test_languages_have_the_same_keys() -> None:
    assert set(_load("en")) == set(_load("it"))


def test_no_empty_translations() -> None:
    for lang in ("en", "it"):
        assert all(v.strip() for v in _load(lang).values()), lang


def test_every_backend_code_is_translated() -> None:
    errors = _api_error_codes() | {e.value for e in SliceError} | {e.value for e in SendError}
    errors |= {e.value for e in OverrideError} | {e.value for e in PlateError}
    errors |= {"server_unreachable", "unknown_error"}
    assert len(errors) > 10
    for lang in ("en", "it"):
        keys = set(_load(lang))
        missing = {f"error_{c}" for c in errors} - keys
        missing |= {f"warning_{c}" for c in _warning_codes()} - keys
        assert not missing, (lang, sorted(missing))


def test_every_job_state_is_translated() -> None:
    for lang in ("en", "it"):
        missing = {f"state_{s.value}" for s in JobState} - set(_load(lang))
        assert not missing, (lang, sorted(missing))


def test_every_viewer_type_has_a_label_and_a_colour() -> None:
    # P5: the legend shows a translated name (never colour alone) and a colour token per type.
    gcode = (ROOT / "frontend" / "viewer" / "gcode.js").read_text(encoding="utf-8")
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    table = gcode.split("const TYPE_SLUGS")[1].split("};")[0]
    slugs = set(re.findall(r':\s*"([a-z_]+)",?\n', table))
    slugs.add("other")
    assert len(slugs) > 10
    for lang in ("en", "it"):
        missing = {f"type_{slug}" for slug in slugs} - set(_load(lang))
        assert not missing, (lang, sorted(missing))
    assert not {s for s in slugs if f"--viewer-type-{s}:" not in css}


def test_placeholders_match() -> None:
    en, it = _load("en"), _load("it")
    for key, text in en.items():
        assert set(re.findall(r"\{\w+\}", text)) == set(re.findall(r"\{\w+\}", it[key])), key


def test_frontend_uses_only_known_static_keys() -> None:
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    used = set(re.findall(r'data-i18n(?:-label)?="([a-z_]+)"', html))
    used |= set(re.findall(r'tr\("([a-z_]+)"', js))
    for viewer in sorted((ROOT / "frontend" / "viewer").glob("*.js")):
        used |= set(re.findall(r'tr\("([a-z_]+)"', viewer.read_text(encoding="utf-8")))
    keys = set(_load("en"))
    assert used and used <= keys, sorted(used - keys)


def test_ui_parameters_are_translated_and_exist_in_the_schema() -> None:
    # P4 (D23, D24): every parameter the page offers is a real preset key with a label, and every
    # select option is an allowed value with a label.
    from pocketslicer.option_schema import load_schema

    schema = load_schema()
    preset_keys = set().union(*schema.preset_keys.values())
    params = json.loads((ROOT / "frontend" / "params.json").read_text(encoding="utf-8"))
    assert params["parameters"]
    for lang in ("en", "it"):
        keys = set(_load(lang))
        for param in params["parameters"]:
            key = param["key"]
            assert key in preset_keys, key
            assert f"param_{key}" in keys, (lang, key)
            spec = schema.options[key]
            for value in param.get("options", []):
                assert spec.enum is not None and value in spec.enum, (key, value)
                assert f"{key}_{value}" in keys, (lang, key, value)
            for bound in ("min", "max"):
                if bound in param:
                    assert getattr(spec, bound) == param[bound], (key, bound)
