"""PocketSlicer: self-hosted web slicer around the PrusaSlicer console engine (D2).

Layout (pure domain core behind thin adapters):
- domain/: rules with no I/O (jobs, CLI arguments, G-code statistics, file names).
- ports.py: interfaces the domain needs (slicer engine, printer host).
- adapters/: one implementation per external system (PrusaSlicer CLI, Moonraker).
- config.py, store.py, worker.py, api.py, main.py: application wiring.
"""

import os

# Set by the release build (Dockerfile APP_VERSION, D19); "dev" for local builds.
__version__ = os.environ.get("POCKETSLICER_VERSION", "dev")
SOURCE_URL = "https://github.com/Undermix96/PocketSlicer"
