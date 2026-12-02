"""Every code the backend can return has a translation in every language (D18).

The texts live in `frontend/src/i18n/`; the checks that need the app's own code (reasons, dialogs,
used keys) are in `frontend/src/i18n/i18n.test.ts`.
"""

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
I18N = ROOT / "frontend" / "src" / "i18n"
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
    # Built with f-strings in config._secret (D52).
    for key in ("auth_username", "auth_password"):
        codes |= {f"{key}_conflict", f"{key}_file_unreadable"}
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


def test_every_job_state_is_known_to_the_frontend() -> None:
    # The state names the frontend's job logic switches on (frontend/src/core/api.ts JobState).
    api_ts = (ROOT / "frontend" / "src" / "core" / "api.ts").read_text(encoding="utf-8")
    declared = set(
        re.findall(r'"([a-z]+)"', api_ts.split("export type JobState =")[1].split(";")[0])
    )
    assert declared == {s.value for s in JobState}


def test_every_viewer_type_has_a_label_and_a_colour() -> None:
    # P5: the legend shows a translated name (never colour alone) and a colour token per type.
    types = (ROOT / "frontend" / "src" / "viewer" / "types.ts").read_text(encoding="utf-8")
    css = (ROOT / "frontend" / "src" / "ui" / "tokens.css").read_text(encoding="utf-8")
    table = types.split("TYPE_SLUGS")[1].split("};")[0]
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
