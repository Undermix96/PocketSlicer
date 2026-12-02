"""Configuration from environment variables set at container creation (D16).

Invalid or missing values never crash the app: each problem becomes a warning code (shown in the
UI through /api/config), and a safe default or a disabled feature is used instead.
Variables and defaults: .env.example.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urlsplit

DEFAULTS = {
    "RETENTION_HOURS": 24,
    "MAX_UPLOAD_MB": 100,
    "MAX_FILES": 20,
    "SLICE_TIMEOUT_S": 600,
    "MAX_QUEUED_JOBS": 10,
    "MAX_DATA_MB": 5120,
    "PORT": 8080,
}
# D52: shorter passwords only add a warning; longer values are refused as invalid.
PASSWORD_WARN_LENGTH = 12
MAX_USERNAME_LENGTH = 128
MAX_PASSWORD_LENGTH = 1024
LOG_LEVELS = ("debug", "info", "warning", "error")


@dataclass(frozen=True)
class Settings:
    moonraker_url: str | None = None
    moonraker_api_key: str | None = None
    moonraker_upload_path: str | None = None
    retention_hours: int = 24
    max_upload_mb: int = 100
    max_files: int = 20
    slice_timeout_s: int = 600
    max_queued_jobs: int = 10
    max_data_mb: int = 5120
    slice_threads: int | None = None
    port: int = 8080
    log_level: str = "info"
    profiles_dir: Path = Path("/profiles")
    data_dir: Path = Path("/data")
    # D52. Never in repr: a logged Settings object must not show the password.
    auth_username: str | None = field(default=None, repr=False)
    auth_password: str | None = field(default=None, repr=False)
    # D55: empty means any Host header is accepted.
    allowed_hosts: tuple[str, ...] = ()
    warnings: tuple[str, ...] = field(default=())

    @property
    def printer_configured(self) -> bool:
        return self.moonraker_url is not None

    @property
    def auth_configured(self) -> bool:
        return self.auth_username is not None and self.auth_password is not None


def _int(env: Mapping[str, str], key: str, low: int, high: int, warnings: list[str]) -> int:
    default = DEFAULTS[key]
    raw = env.get(key, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        warnings.append(f"{key.lower()}_invalid")
        return default
    if not low <= value <= high:
        warnings.append(f"{key.lower()}_invalid")
        return default
    return value


def _url(raw: str, warnings: list[str]) -> str | None:
    raw = raw.strip()
    if not raw:
        return None
    parts = urlsplit(raw)
    try:
        port_ok = parts.port is None or 1 <= parts.port <= 65535
    except ValueError:
        port_ok = False
    if parts.scheme not in ("http", "https") or not parts.hostname or not port_ok:
        warnings.append("moonraker_url_invalid")
        return None
    if parts.username or parts.password:
        # Credentials in the URL would end up in request logs: use MOONRAKER_API_KEY instead.
        warnings.append("moonraker_url_has_credentials")
        return None
    return raw.rstrip("/")


def _api_key(env: Mapping[str, str], warnings: list[str]) -> str | None:
    key_file = env.get("MOONRAKER_API_KEY_FILE", "").strip()
    if key_file:
        try:
            value = Path(key_file).read_text(encoding="utf-8-sig").strip()
        except OSError, UnicodeDecodeError:
            warnings.append("moonraker_api_key_file_unreadable")
            return None
    else:
        value = env.get("MOONRAKER_API_KEY", "").strip()
    if not value:
        return None
    # Sent as an HTTP header: visible ASCII only, no spaces or line breaks.
    if not all(33 <= ord(c) <= 126 for c in value):
        warnings.append("moonraker_api_key_invalid")
        return None
    return value


def _upload_path(raw: str, warnings: list[str]) -> str | None:
    parts = [p for p in raw.strip().replace("\\", "/").split("/") if p]
    if not parts:
        return None
    if any(p in (".", "..") for p in parts):
        warnings.append("moonraker_upload_path_invalid")
        return None
    return "/".join(parts)


def _secret(env: Mapping[str, str], key: str, warnings: list[str]) -> str | None:
    """A value from KEY or from the file named by KEY_FILE (Docker secrets), never both (D52).

    File contents lose only their line ending; values are otherwise taken as written.
    """
    direct = env.get(key, "")
    file_name = env.get(f"{key}_FILE", "").strip()
    if direct and file_name:
        warnings.append(f"{key.lower()}_conflict")
        return None
    if file_name:
        try:
            value = Path(file_name).read_text(encoding="utf-8-sig").rstrip("\r\n")
        except OSError, UnicodeDecodeError:
            warnings.append(f"{key.lower()}_file_unreadable")
            return None
    else:
        value = direct
    return value or None


def _printable(value: str) -> bool:
    return all(ch.isprintable() for ch in value)


def _credentials(env: Mapping[str, str], warnings: list[str]) -> tuple[str | None, str | None]:
    """Username and password of the single user (D52); (None, None) blocks the app."""
    problems = len(warnings)
    username = _secret(env, "AUTH_USERNAME", warnings)
    password = _secret(env, "AUTH_PASSWORD", warnings)
    if username is not None and (
        len(username) > MAX_USERNAME_LENGTH or not _printable(username) or username.strip() == ""
    ):
        warnings.append("auth_username_invalid")
        username = None
    if password is not None and (len(password) > MAX_PASSWORD_LENGTH or not _printable(password)):
        warnings.append("auth_password_invalid")
        password = None
    if username is None or password is None:
        if len(warnings) == problems:  # nothing wrong was set: the values are just missing
            warnings.append("auth_not_configured")
        return None, None
    if len(password) < PASSWORD_WARN_LENGTH:
        warnings.append("auth_password_short")
    return username, password


def _hosts(raw: str, warnings: list[str]) -> tuple[str, ...]:
    hosts = []
    for part in raw.split(","):
        host = part.strip().lower()
        if not host:
            continue
        if not all(ch.isalnum() or ch in ".-_:[]" for ch in host):
            warnings.append("allowed_hosts_invalid")
            return ()
        hosts.append(host)
    return tuple(hosts)


def load_settings(env: Mapping[str, str]) -> Settings:
    warnings: list[str] = []
    threads_raw = env.get("SLICE_THREADS", "").strip()
    threads: int | None = None
    if threads_raw:
        try:
            threads = int(threads_raw)
            if not 1 <= threads <= 256:
                raise ValueError
        except ValueError:
            warnings.append("slice_threads_invalid")
            threads = None
    log_level = env.get("LOG_LEVEL", "info").strip().lower() or "info"
    if log_level not in LOG_LEVELS:
        warnings.append("log_level_invalid")
        log_level = "info"
    settings = Settings(
        moonraker_url=_url(env.get("MOONRAKER_URL", ""), warnings),
        moonraker_api_key=_api_key(env, warnings),
        moonraker_upload_path=_upload_path(env.get("MOONRAKER_UPLOAD_PATH", ""), warnings),
        retention_hours=_int(env, "RETENTION_HOURS", 0, 24 * 365, warnings),
        max_upload_mb=_int(env, "MAX_UPLOAD_MB", 1, 4096, warnings),
        max_files=_int(env, "MAX_FILES", 1, 200, warnings),
        slice_timeout_s=_int(env, "SLICE_TIMEOUT_S", 10, 24 * 3600, warnings),
        max_queued_jobs=_int(env, "MAX_QUEUED_JOBS", 1, 1000, warnings),
        max_data_mb=_int(env, "MAX_DATA_MB", 100, 10 * 1024 * 1024, warnings),
        slice_threads=threads,
        port=_int(env, "PORT", 1, 65535, warnings),
        log_level=log_level,
        profiles_dir=Path(env.get("PROFILES_DIR", "").strip() or "/profiles"),
        data_dir=Path(env.get("DATA_DIR", "").strip() or "/data"),
        allowed_hosts=_hosts(env.get("ALLOWED_HOSTS", ""), warnings),
        warnings=(),
    )
    username, password = _credentials(env, warnings)
    settings = replace(settings, auth_username=username, auth_password=password)
    if settings.moonraker_url is None and "moonraker_url_invalid" not in warnings:
        warnings.append("moonraker_url_missing")
    return replace(settings, warnings=tuple(warnings))
