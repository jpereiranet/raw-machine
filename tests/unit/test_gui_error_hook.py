"""An exception raised in a Qt slot must reach the window, not only the terminal."""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from scientific_raw.gui.error_hook import UnhandledErrorReporter


class _Button(QObject):
    clicked = Signal()


def _fail() -> None:
    raise ModuleNotFoundError("No module named 'optics_core'")


def test_slot_exception_is_shown_once_and_again_after_delivery(monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    printed: list[BaseException] = []
    monkeypatch.setattr(sys, "excepthook", lambda _t, exc, _tb: printed.append(exc))
    previous = sys.excepthook
    shown: list[str] = []
    reporter = UnhandledErrorReporter(shown.append)
    button = _Button()
    button.clicked.connect(_fail)
    reporter.install()
    try:
        button.clicked.emit()
        button.clicked.emit()
        app.processEvents()
        assert len(shown) == 1
        assert shown[0].startswith("ModuleNotFoundError: No module named 'optics_core'\n")
        button.clicked.emit()
        app.processEvents()
        assert len(shown) == 2
        assert len(printed) == 3  # the terminal keeps every traceback
    finally:
        reporter.uninstall()
    assert sys.excepthook is previous
