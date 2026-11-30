"""Config bundles in the profiles folder (D22): reading, caching, warnings.

Every `.ini` file directly in PROFILES_DIR is read as a PrusaSlicer config bundle. Files are
re-read only when their size or modification time changes. Problems never crash the app (D16):
they become warning codes shown in the page. Logs hold counts only, never preset names or values.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path

from pocketslicer.domain.options import is_single_line
from pocketslicer.domain.presets import Bundle, Preset, PresetType, parse_bundle

log = logging.getLogger(__name__)

# Larger files are skipped with a warning: real bundles are tens to hundreds of KB.
MAX_BUNDLE_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class ProfileScan:
    presets: dict[str, Preset] = field(default_factory=dict)  # by id
    warnings: tuple[str, ...] = ()

    def of_type(self, preset_type: PresetType) -> list[Preset]:
        found = [p for p in self.presets.values() if p.type is preset_type]
        return sorted(found, key=lambda p: (p.name.casefold(), p.source))

    def get(self, preset_id: str, preset_type: PresetType) -> Preset | None:
        preset = self.presets.get(preset_id)
        return preset if preset is not None and preset.type is preset_type else None


class ProfileLibrary:
    def __init__(self, profiles_dir: Path) -> None:
        self._dir = profiles_dir
        self._cache: dict[str, tuple[tuple[int, int], Bundle | str]] = {}
        self._lock = threading.Lock()

    def scan(self) -> ProfileScan | None:
        """Presets of every bundle; None if the folder cannot be read. Thread-safe: the API
        runs it in a worker thread so a cold read never blocks the event loop."""
        with self._lock:
            return self._scan()

    def _scan(self) -> ProfileScan | None:
        try:
            files = sorted(
                p for p in self._dir.iterdir() if p.is_file() and p.suffix.lower() == ".ini"
            )
        except OSError:
            return None
        presets: dict[str, Preset] = {}
        warnings: set[str] = set()
        seen: set[str] = set()
        for path in files:
            seen.add(path.name)
            result = self._read(path)
            if isinstance(result, str):
                warnings.add(result)
                continue
            if not result.is_bundle:
                warnings.add("profile_file_not_bundle")
            for preset in result.presets:
                presets[preset.id] = preset
                if not all(is_single_line(v) for v in preset.values.values()):
                    # Jobs with it get preset_invalid; say so up front.
                    warnings.add("profile_preset_invalid")
        for name in set(self._cache) - seen:
            del self._cache[name]
        types = {p.type for p in presets.values()}
        if any(t not in types for t in PresetType):
            # One printer, one filament and one print preset are all needed for a job.
            warnings.add("profiles_none_found")
        return ProfileScan(presets=presets, warnings=tuple(sorted(warnings)))

    def _read(self, path: Path) -> Bundle | str:
        """The parsed bundle, or a warning code."""
        try:
            stat = path.stat()
        except OSError:
            return "profile_file_unreadable"
        key = (stat.st_size, stat.st_mtime_ns)
        cached = self._cache.get(path.name)
        if cached is not None and cached[0] == key:
            return cached[1]
        result: Bundle | str
        if stat.st_size > MAX_BUNDLE_BYTES:
            result = "profile_file_too_large"
        else:
            try:
                with path.open("rb") as fh:
                    raw = fh.read(MAX_BUNDLE_BYTES + 1)  # the file may grow after stat()
                if len(raw) > MAX_BUNDLE_BYTES:
                    result = "profile_file_too_large"
                else:
                    result = parse_bundle(raw.decode("utf-8"), path.name)
            except (OSError, UnicodeDecodeError) as exc:
                log.warning("profile file not readable: %s", type(exc).__name__)
                result = "profile_file_unreadable"
        if isinstance(result, Bundle):
            log.info("profile file read: presets=%d", len(result.presets))
        self._cache[path.name] = (key, result)
        return result
