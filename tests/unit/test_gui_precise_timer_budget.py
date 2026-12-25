"""Start-up must stay within the Windows limit of 16 precise timers per process."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import QAbstractEventDispatcher, QObject, QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from scientific_raw.gui.main_window import ScientificRawMainWindow  # noqa: E402
from scientific_raw.gui.widgets.deferred_menu_view_box import DeferredMenuViewBox  # noqa: E402

_WINDOWS_TIMER_LIMIT = 16


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _pending_precise_timers(root: QObject) -> int:
    """Timers of 1..20 ms: Qt runs them as precise, each taking one Windows slot."""
    dispatcher = QAbstractEventDispatcher.instance()
    return sum(
        1
        for obj in [root, *root.findChildren(QObject)]
        for timer in dispatcher.registeredTimers(obj)
        if 0 < timer.interval <= 20
    )


def test_window_construction_leaves_precise_timer_slots_free(app: QApplication) -> None:
    window = ScientificRawMainWindow()
    try:
        # No event loop has run yet, so every timer started while building is still pending.
        assert _pending_precise_timers(window) <= _WINDOWS_TIMER_LIMIT // 2
    finally:
        window.close()
        window.deleteLater()


def test_plot_menu_is_built_on_first_request(app: QApplication) -> None:
    view = DeferredMenuViewBox()
    assert view.menuEnabled()
    assert view.menu is None
    assert view.getMenu(None) is view.menu is not None


def test_item_context_menu_request_builds_the_view_menu(app: QApplication) -> None:
    view = DeferredMenuViewBox()

    class _Event:
        def screenPos(self) -> QPointF:
            return QPointF()

    assert view.getContextMenus(_Event())
    assert view.menu is not None


def test_disabled_plot_menu_is_never_built(app: QApplication) -> None:
    view = DeferredMenuViewBox(enableMenu=False)
    assert view.getMenu(None) is None
    assert view.getContextMenus(None) == []
