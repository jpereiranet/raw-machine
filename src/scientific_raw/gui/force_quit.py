"""Last resort for a task that does not stop: record where it hangs and end the process.

Qt and the interpreter both wait for their threads on a normal exit, so a hung worker keeps
the application alive. Ending the process is the only way out.
"""

from __future__ import annotations

import faulthandler
import logging
import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMessageBox, QWidget

from scientific_raw.gui import window_settings
from scientific_raw.i18n import tr_ui
from scientific_raw.scratch import settings_path

_CTX = "ForceQuit"
_logger = logging.getLogger(__name__)


def dump_directory() -> Path:
    return settings_path().parent / "logs"


def write_stack_dump(directory: Path) -> Path:
    """Write what every thread is doing right now."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"force-quit-{datetime.now():%Y%m%d-%H%M%S}.txt"
    with path.open("w", encoding="utf-8") as stream:
        faulthandler.dump_traceback(file=stream, all_threads=True)
    return path


def confirm(parent: QWidget) -> bool:
    buttons = QMessageBox.StandardButton
    answer = QMessageBox.question(
        parent,
        tr_ui(_CTX, "force_quit.title", "Close application"),
        tr_ui(
            _CTX,
            "force_quit.question",
            "The running task will be cut off and unsaved settings will be lost. "
            "A diagnostic record is saved in {directory}.\n\nClose now?",
        ).format(directory=dump_directory()),
        buttons.Yes | buttons.No,
        buttons.No,
    )
    return answer == buttons.Yes


def force_quit(window: QWidget) -> None:
    """Record the stacks, keep the window geometry and end the process without waiting."""
    try:
        _logger.warning("Forced quit; stacks in %s", write_stack_dump(dump_directory()))
        window_settings.save(window_settings.GEOMETRY_KEY, window.saveGeometry())
        QSettings().sync()
        logging.shutdown()
    finally:
        os._exit(1)
