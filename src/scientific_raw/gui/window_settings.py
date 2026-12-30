"""What the window remembers between sessions: its geometry and the recent RAW files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QSettings

_ORG, _APP = "MetronLab", "ScientificRaw"
GEOMETRY_KEY = "window/geometry"
_RECENT_KEY = "window/recent_raw_files"
MAX_RECENT = 10


def load(key: str) -> Any:
    return QSettings(_ORG, _APP).value(key)


def save(key: str, value: Any) -> None:
    QSettings(_ORG, _APP).setValue(key, value)


def recent_raw_files() -> list[str]:
    """Most recent first."""
    stored = load(_RECENT_KEY) or []
    if isinstance(stored, str):  # QSettings returns a list of one item as a string
        stored = [stored]
    return [str(item) for item in stored][:MAX_RECENT]


def add_recent_raw_file(path: Path | str) -> None:
    text = str(Path(path).absolute())
    save(_RECENT_KEY, [text, *(p for p in recent_raw_files() if p != text)][:MAX_RECENT])


def remove_recent_raw_file(path: str) -> None:
    save(_RECENT_KEY, [p for p in recent_raw_files() if p != path])


def clear_recent_raw_files() -> None:
    save(_RECENT_KEY, [])
