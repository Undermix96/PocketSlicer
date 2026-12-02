"""Configuration loading never crashes and turns bad values into warnings (D16)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pocketslicer.config import load_settings


def test_defaults_without_env() -> None:
    s = load_settings({})
    assert s.retention_hours == 24
    assert s.max_upload_mb == 100
    assert s.slice_threads is None
    assert not s.printer_configured
    assert s.warnings == ("auth_not_configured", "moonraker_url_missing")


def test_full_valid_env(tmp_path: Path) -> None:
    s = load_settings(
        {
            "MOONRAKER_URL": "http://printer.example.lan:7125/",
            "MOONRAKER_API_KEY": "invented-key",
            "MOONRAKER_UPLOAD_PATH": "/pocketslicer/jobs/",
            "RETENTION_HOURS": "48",
            "SLICE_THREADS": "4",
            "LOG_LEVEL": "DEBUG",
            "DATA_DIR": str(tmp_path),
            "AUTH_USERNAME": "invented-user",
            "AUTH_PASSWORD": "invented-password-1234",
        }
    )
    assert s.auth_configured
    assert s.moonraker_url == "http://printer.example.lan:7125"
    assert s.moonraker_api_key == "invented-key"
    assert s.moonraker_upload_path == "pocketslicer/jobs"
    assert s.retention_hours == 48 and s.slice_threads == 4 and s.log_level == "debug"
    assert s.printer_configured and s.warnings == ()


@pytest.mark.parametrize(
    ("key", "value", "warning"),
    [
        ("MOONRAKER_URL", "printer:7125", "moonraker_url_invalid"),
        ("MOONRAKER_URL", "ftp://x", "moonraker_url_invalid"),
        ("MOONRAKER_URL", "http://p.example.lan:99999", "moonraker_url_invalid"),
        ("MOONRAKER_URL", "http://p.example.lan:abc", "moonraker_url_invalid"),
        ("MOONRAKER_URL", "http://user:pw@p.example.lan:7125", "moonraker_url_has_credentials"),
        ("RETENTION_HOURS", "abc", "retention_hours_invalid"),
        ("RETENTION_HOURS", "-1", "retention_hours_invalid"),
        ("MAX_UPLOAD_MB", "0", "max_upload_mb_invalid"),
        ("PORT", "70000", "port_invalid"),
        ("SLICE_THREADS", "0", "slice_threads_invalid"),
        ("LOG_LEVEL", "loud", "log_level_invalid"),
        ("MOONRAKER_UPLOAD_PATH", "../etc", "moonraker_upload_path_invalid"),
    ],
)
def test_invalid_values_warn_and_fall_back(key: str, value: str, warning: str) -> None:
    s = load_settings({"MOONRAKER_URL": "http://p.example.lan", key: value})
    assert warning in s.warnings
    defaults = load_settings({})
    if key == "RETENTION_HOURS":
        assert s.retention_hours == defaults.retention_hours
    if key == "MOONRAKER_URL":
        assert not s.printer_configured


def test_retention_zero_is_allowed() -> None:
    assert load_settings({"RETENTION_HOURS": "0"}).retention_hours == 0


def test_api_key_file(tmp_path: Path) -> None:
    key = tmp_path / "key"
    key.write_text("from-file\n", encoding="utf-8")
    s = load_settings({"MOONRAKER_API_KEY_FILE": str(key), "MOONRAKER_API_KEY": "ignored"})
    assert s.moonraker_api_key == "from-file"


def test_api_key_file_unreadable(tmp_path: Path) -> None:
    s = load_settings({"MOONRAKER_API_KEY_FILE": str(tmp_path / "missing")})
    assert s.moonraker_api_key is None
    assert "moonraker_api_key_file_unreadable" in s.warnings
