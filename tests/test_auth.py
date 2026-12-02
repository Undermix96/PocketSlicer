"""Single-user login (D52) and request hardening (D55): invariants, with invented credentials."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import PASSWORD, USERNAME, Env, FakeEngine, FakePrinter, authed

from pocketslicer.api import create_app
from pocketslicer.config import Settings, load_settings
from pocketslicer.domain.auth import (
    MAX_SESSIONS,
    SESSION_LIFETIME,
    LoginLock,
    Sessions,
    credentials_match,
)
from pocketslicer.security import (
    SESSION_COOKIE,
    came_over_https,
    host_allowed,
    is_cross_origin,
)
from pocketslicer.store import JobStore

T0 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
LOGIN = {"username": USERNAME, "password": PASSWORD}
# Every data endpoint of the API; none may answer without a session.
PROTECTED = [
    ("GET", "/api/config"),
    ("GET", "/api/profiles"),
    ("GET", "/api/profiles/values?printer=a&filament=b&print=c"),
    ("GET", "/api/jobs/abc"),
    ("PUT", "/api/jobs/abc/config"),
    ("POST", "/api/jobs/abc/slice"),
    ("GET", "/api/jobs/abc/plate"),
    ("GET", "/api/jobs/abc/preview"),
    ("GET", "/api/jobs/abc/gcode"),
    ("POST", "/api/jobs/abc/send"),
    ("POST", "/api/jobs"),
    ("GET", "/api/unknown"),
]


def _client(e: Env) -> TestClient:
    return TestClient(create_app(e.settings, e.engine, e.printer, e.store))


def _call(c: TestClient, method: str, path: str) -> int:
    body = b"{}" if method in ("POST", "PUT") else None
    headers = {"content-type": "application/json"} if body else {}
    return int(c.request(method, path, content=body, headers=headers).status_code)


# --- domain ---------------------------------------------------------------------------------


def test_credentials_need_both_values() -> None:
    assert credentials_match("u", "p", "u", "p")
    assert not credentials_match("u", "p", "u", "x")
    assert not credentials_match("u", "p", "x", "p")
    assert not credentials_match("u", "p", "", "")
    assert not credentials_match("u", "pp", "u", "p")
    assert credentials_match("ü", "pässwörd", "ü", "pässwörd")


def test_lock_opens_after_five_and_doubles_to_the_cap() -> None:
    lock = LoginLock()
    for _ in range(5):
        assert lock.remaining(T0) == timedelta(0)
        lock.failed(T0)
    assert lock.remaining(T0) == timedelta(0)
    lock.failed(T0)
    assert lock.remaining(T0) == timedelta(seconds=30)
    lock.failed(T0)
    assert lock.remaining(T0) == timedelta(seconds=60)
    for _ in range(40):
        lock.failed(T0)
    assert lock.remaining(T0) == timedelta(minutes=15)
    assert lock.remaining(T0 + timedelta(minutes=15)) == timedelta(0)
    lock.succeeded()
    lock.failed(T0)
    assert lock.remaining(T0) == timedelta(0)


def test_sessions_expire_end_and_are_capped() -> None:
    sessions = Sessions()
    token = sessions.create(T0)
    assert sessions.valid(token, T0 + SESSION_LIFETIME - timedelta(seconds=1))
    assert not sessions.valid(token, T0 + SESSION_LIFETIME)
    assert not sessions.valid(token, T0)  # an expired token is forgotten
    other = sessions.create(T0)
    sessions.end(other)
    assert not sessions.valid(other, T0)
    assert not sessions.valid(None, T0) and not sessions.valid("", T0)
    tokens = [sessions.create(T0 + timedelta(seconds=i)) for i in range(MAX_SESSIONS + 5)]
    assert len(sessions) == MAX_SESSIONS
    assert not sessions.valid(tokens[0], T0 + timedelta(minutes=1))
    assert sessions.valid(tokens[-1], T0 + timedelta(minutes=1))
    assert len(set(tokens)) == len(tokens)


# --- configuration --------------------------------------------------------------------------


def test_credentials_from_files_lose_only_the_line_ending(tmp_path: Path) -> None:
    (tmp_path / "u").write_text("invented-user\n", encoding="utf-8")
    (tmp_path / "p").write_bytes(b" invented secret with spaces \r\n")
    s = load_settings(
        {"AUTH_USERNAME_FILE": str(tmp_path / "u"), "AUTH_PASSWORD_FILE": str(tmp_path / "p")}
    )
    assert s.auth_username == "invented-user"
    assert s.auth_password == " invented secret with spaces "
    assert not any(w.startswith("auth_") for w in s.warnings)


@pytest.mark.parametrize(
    ("env", "warning"),
    [
        ({}, "auth_not_configured"),
        ({"AUTH_USERNAME": "u"}, "auth_not_configured"),
        ({"AUTH_PASSWORD": "invented-password-1234"}, "auth_not_configured"),
        (
            {"AUTH_USERNAME": "u", "AUTH_USERNAME_FILE": "/x", "AUTH_PASSWORD": "p" * 12},
            "auth_username_conflict",
        ),
        (
            {"AUTH_USERNAME": "u", "AUTH_PASSWORD": "p" * 12, "AUTH_PASSWORD_FILE": "/x"},
            "auth_password_conflict",
        ),
        (
            {"AUTH_USERNAME": "u", "AUTH_PASSWORD_FILE": "/does/not/exist"},
            "auth_password_file_unreadable",
        ),
        ({"AUTH_USERNAME": "   ", "AUTH_PASSWORD": "p" * 12}, "auth_username_invalid"),
        ({"AUTH_USERNAME": "a\nb", "AUTH_PASSWORD": "p" * 12}, "auth_username_invalid"),
        ({"AUTH_USERNAME": "u", "AUTH_PASSWORD": "p\x00" * 6}, "auth_password_invalid"),
        ({"AUTH_USERNAME": "u", "AUTH_PASSWORD": "p" * 1025}, "auth_password_invalid"),
    ],
)
def test_bad_credentials_block_with_a_reason(env: dict[str, str], warning: str) -> None:
    s = load_settings(env)
    assert not s.auth_configured
    assert s.auth_username is None and s.auth_password is None
    assert warning in s.warnings


def test_short_password_only_warns() -> None:
    s = load_settings({"AUTH_USERNAME": "u", "AUTH_PASSWORD": "short"})
    assert s.auth_configured and "auth_password_short" in s.warnings
    s = load_settings({"AUTH_USERNAME": "u", "AUTH_PASSWORD": "x" * 12})
    assert "auth_password_short" not in s.warnings


def test_password_never_in_repr() -> None:
    s = load_settings({"AUTH_USERNAME": "invented-user", "AUTH_PASSWORD": "invented-secret-xyz"})
    assert "invented-secret-xyz" not in repr(s) and "invented-user" not in repr(s)


def test_allowed_hosts_parsing() -> None:
    s = load_settings({"ALLOWED_HOSTS": " Slicer.example.lan , 192.168.1.10:8080 ,"})
    assert s.allowed_hosts == ("slicer.example.lan", "192.168.1.10:8080")
    s = load_settings({"ALLOWED_HOSTS": "a/b"})
    assert s.allowed_hosts == () and "allowed_hosts_invalid" in s.warnings


# --- header rules ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("headers", "cross"),
    [
        ({}, False),
        ({"sec-fetch-site": "same-origin"}, False),
        ({"sec-fetch-site": "none"}, False),
        ({"sec-fetch-site": "same-site"}, True),
        ({"sec-fetch-site": "cross-site"}, True),
        # Fetch Metadata wins over a matching Origin.
        ({"sec-fetch-site": "cross-site", "origin": "http://h", "host": "h"}, True),
        ({"origin": "http://h:8080", "host": "h:8080"}, False),
        ({"origin": "http://evil.example", "host": "h:8080"}, True),
        ({"origin": "null", "host": "h"}, True),
        (
            {"origin": "https://slicer.lan", "host": "app:8080", "x-forwarded-host": "slicer.lan"},
            False,
        ),
    ],
)
def test_cross_origin_rules(headers: dict[str, str], cross: bool) -> None:
    assert is_cross_origin(headers) is cross


def test_host_rules() -> None:
    allowed = ("slicer.lan", "[::1]", "10.0.0.2:8080")
    assert host_allowed({"host": "anything"}, ())
    assert host_allowed({"host": "slicer.lan:8080"}, allowed)
    assert host_allowed({"host": "SLICER.LAN"}, allowed)
    assert host_allowed({"host": "[::1]:8080"}, allowed)
    assert host_allowed({"host": "10.0.0.2:8080"}, allowed)
    assert not host_allowed({"host": "10.0.0.2:9090"}, allowed)
    assert not host_allowed({"host": "evil.example"}, allowed)
    assert not host_allowed({}, allowed)


def test_https_detection() -> None:
    assert came_over_https("https", {})
    assert came_over_https("http", {"x-forwarded-proto": "https"})
    assert came_over_https("http", {"x-forwarded-proto": "HTTPS, http"})
    assert not came_over_https("http", {})
    assert not came_over_https("http", {"x-forwarded-proto": "http"})


# --- API ------------------------------------------------------------------------------------


def test_every_data_endpoint_needs_a_session(tmp_path: Path) -> None:
    c = _client(Env(tmp_path))
    for method, path in PROTECTED:
        r = c.request(
            method,
            path,
            content=b"{}" if method in ("POST", "PUT") else None,
            headers={"content-type": "application/json"},
        )
        assert r.status_code == 401, (method, path)
        assert r.json() == {"error": "auth_required"}
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/session").json() == {"state": "login"}


def test_login_logout_and_cookie_attributes(tmp_path: Path) -> None:
    c = _client(Env(tmp_path))
    r = c.post("/api/session", json=LOGIN)
    assert r.status_code == 200 and r.json() == {"state": "ok"}
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    for attribute in ("HttpOnly", "SameSite=strict", "Path=/", "Max-Age=2592000"):
        assert attribute.lower() in cookie.lower(), attribute
    assert "secure" not in cookie.lower()  # plain HTTP: a Secure cookie would be dropped
    assert c.get("/api/session").json() == {"state": "ok"}
    assert c.get("/api/config").status_code == 200
    out = c.delete("/api/session")
    assert out.status_code == 200 and out.json() == {"state": "login"}
    assert c.get("/api/config").status_code == 401


def test_logged_out_token_stays_invalid(tmp_path: Path) -> None:
    c = _client(Env(tmp_path))
    c.post("/api/session", json=LOGIN)
    token = c.cookies[SESSION_COOKIE]
    c.delete("/api/session")
    replay = _client_with_cookie(c, token)
    assert replay.get("/api/config").status_code == 401


def _client_with_cookie(c: TestClient, token: str) -> TestClient:
    c.cookies.clear()
    c.cookies.set(SESSION_COOKIE, token)
    return c


def test_secure_cookie_behind_an_https_proxy(tmp_path: Path) -> None:
    c = _client(Env(tmp_path))
    r = c.post("/api/session", json=LOGIN, headers={"x-forwarded-proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()


def test_wrong_credentials_and_lock(tmp_path: Path) -> None:
    e = Env(tmp_path)
    c = _client(e)
    wrong = {"username": USERNAME, "password": "wrong"}
    for _ in range(5):
        r = c.post("/api/session", json=wrong)
        assert r.status_code == 401 and r.json() == {"error": "login_failed"}
        assert "set-cookie" not in r.headers
    assert c.post("/api/session", json=wrong).status_code == 401  # sixth failure locks
    locked = c.post("/api/session", json=LOGIN)  # even the right password waits
    assert locked.status_code == 429 and locked.json() == {"error": "login_locked"}
    assert locked.headers["retry-after"] == "30"
    e.clock.now += timedelta(seconds=31)
    assert c.post("/api/session", json=LOGIN).status_code == 200


def test_login_body_must_be_strings(tmp_path: Path) -> None:
    c = _client(Env(tmp_path))
    bodies: list[object] = [{"username": USERNAME}, {"username": 1, "password": 2}, [], "x"]
    for body in bodies:
        assert c.post("/api/session", json=body).status_code == 400
    huge = {"username": USERNAME, "password": "x" * 5000}
    assert c.post("/api/session", json=huge).status_code == 400


def test_missing_credentials_block_everything(tmp_path: Path) -> None:
    e = Env(tmp_path, {"AUTH_USERNAME": "", "AUTH_PASSWORD": ""})
    c = _client(e)
    state = c.get("/api/session").json()
    assert state == {"state": "blocked", "problems": ["auth_not_configured"]}
    assert c.post("/api/session", json=LOGIN).json() == {"error": "auth_not_configured"}
    for method, path in PROTECTED:
        assert _call(c, method, path) == 503, (method, path)
    assert c.get("/api/health").status_code == 200


def test_blocked_reason_names_the_variable(tmp_path: Path) -> None:
    e = Env(tmp_path, {"AUTH_PASSWORD_FILE": str(tmp_path / "missing")})
    state = _client(e).get("/api/session").json()
    assert state["state"] == "blocked"
    assert "auth_password_conflict" in state["problems"]


def test_cross_origin_writes_are_refused_before_anything(tmp_path: Path) -> None:
    c = authed(create_app(*_parts(Env(tmp_path))))
    for site in ("cross-site", "same-site"):
        r = c.post("/api/jobs/abc/send", json={"print": True}, headers={"sec-fetch-site": site})
        assert r.status_code == 403 and r.json() == {"error": "cross_origin"}
    r = c.post(
        "/api/session", json=LOGIN, headers={"origin": "http://evil.example", "host": "testserver"}
    )
    assert r.status_code == 403
    r = c.delete("/api/session", headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403
    assert c.get("/api/session").json() == {"state": "ok"}  # not logged out
    # Reads are not refused: a cross-site page cannot read the answer (no CORS).
    assert c.get("/api/config", headers={"sec-fetch-site": "cross-site"}).status_code == 200
    same = c.post("/api/jobs/abc/slice", headers={"sec-fetch-site": "same-origin"})
    assert same.status_code == 404  # reached the handler


def _parts(e: Env) -> tuple[Settings, FakeEngine, FakePrinter, JobStore]:
    return (e.settings, e.engine, e.printer, e.store)


def test_allowed_hosts(tmp_path: Path) -> None:
    e = Env(tmp_path, {"ALLOWED_HOSTS": "slicer.example.lan"})
    c = TestClient(create_app(*_parts(e)), base_url="http://evil.example")
    assert c.get("/api/session").json() == {"error": "host_not_allowed"}
    assert c.get("/").status_code == 400
    assert c.get("/api/health").status_code == 200  # the container healthcheck
    ok = TestClient(create_app(*_parts(e)), base_url="http://slicer.example.lan:8080")
    assert ok.get("/api/session").json() == {"state": "login"}


def test_security_headers_on_every_answer(tmp_path: Path) -> None:
    frontend = tmp_path / "web"
    frontend.mkdir()
    (frontend / "index.html").write_text("<!doctype html>", encoding="utf-8")
    e = Env(tmp_path)
    c = TestClient(create_app(*_parts(e), frontend))
    for path in ("/", "/api/health", "/api/config", "/api/session", "/missing.js"):
        r = c.get(path)
        csp = r.headers.get("content-security-policy", "")
        assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp, path
        assert "unsafe-inline" not in csp and "unsafe-eval" not in csp, path
        assert r.headers["x-content-type-options"] == "nosniff", path
        assert r.headers["x-frame-options"] == "DENY", path
        assert r.headers["referrer-policy"] == "no-referrer", path


def test_json_bodies_are_capped(tmp_path: Path) -> None:
    c = authed(create_app(*_parts(Env(tmp_path))))
    big = b'{"x": "' + b"a" * (1 << 20) + b'"}'
    r = c.put("/api/jobs/abc/config", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json() == {"error": "request_too_large"}
    r = c.post("/api/session", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_new_login_replaces_the_old_session(tmp_path: Path) -> None:
    c = _client(Env(tmp_path))
    c.post("/api/session", json=LOGIN)
    first = c.cookies[SESSION_COOKIE]
    c.post("/api/session", json=LOGIN)
    second = c.cookies[SESSION_COOKIE]
    assert first != second
    c.cookies.clear()
    c.cookies.set(SESSION_COOKIE, first)
    assert c.get("/api/config").status_code == 401


def test_restart_logs_out(tmp_path: Path) -> None:
    e = Env(tmp_path)
    c = authed(create_app(*_parts(e)))
    token = c.cookies[SESSION_COOKIE]
    again = TestClient(create_app(*_parts(e)))  # a new process: sessions are in memory
    again.cookies.set(SESSION_COOKIE, token)
    assert again.get("/api/config").status_code == 401
