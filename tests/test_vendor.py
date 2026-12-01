"""Vendored frontend files are unchanged copies of the checked release (D29, R16)."""

from __future__ import annotations

import hashlib
from pathlib import Path

VENDOR = Path(__file__).parents[1] / "frontend" / "vendor" / "three"


def test_vendored_three_matches_its_checksums() -> None:
    listed = {}
    for line in (VENDOR / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        listed[name] = digest
    assert set(listed) == {
        "three.module.js",
        "three.core.js",
        "LICENSE",
        "addons/controls/OrbitControls.js",
    }
    for name, digest in listed.items():
        assert hashlib.sha256((VENDOR / name).read_bytes()).hexdigest() == digest, name


def test_no_unlisted_files() -> None:
    present = {
        p.relative_to(VENDOR).as_posix()
        for p in VENDOR.rglob("*")
        if p.is_file() and p.name not in ("SHA256SUMS", "README.md")
    }
    listed = {
        line.split("  ", 1)[1]
        for line in (VENDOR / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    }
    assert present == listed
