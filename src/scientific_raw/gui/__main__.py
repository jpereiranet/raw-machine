"""Module entry point for ``python -m scientific_raw.gui``."""

from __future__ import annotations

from scientific_raw.gui.app import launch_gui

if __name__ == "__main__":
    raise SystemExit(launch_gui())
