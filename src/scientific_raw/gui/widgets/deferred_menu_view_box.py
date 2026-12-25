"""PyQtGraph view box that builds its context menu on first use.

Why this exists: ``ViewBoxMenu`` holds two ``AdjustToContents`` combo boxes, and each
one starts a 20 ms ``QComboBox`` size timer as soon as it is filled. Qt treats timers
of 20 ms or less as precise, which on Windows means ``timeSetEvent``, limited to 16
timers per process. No event loop runs while the main window is being built, so the
timers of all the plot menus stay pending together and the 17th one fails with
``QEventDispatcherWin32Private::registerTimer: Failed to create a precise timer``.
Creating the menu on the first right click keeps those timers out of start-up.
"""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg  # type: ignore[import-untyped]


class DeferredMenuViewBox(pg.ViewBox):  # type: ignore[misc]
    """A ``ViewBox`` whose menu is enabled but not created until it is asked for."""

    def __init__(self, *args: Any, enableMenu: bool = True, **kwargs: Any) -> None:
        super().__init__(*args, enableMenu=False, **kwargs)
        self.state["enableMenu"] = enableMenu

    def getMenu(self, ev: Any) -> Any:
        self._build_menu()
        return self.menu

    def getContextMenus(self, event: Any) -> Any:
        # Asked by the scene when an item inside this view is right clicked.
        self._build_menu()
        return super().getContextMenus(event)

    def _build_menu(self) -> None:
        if self.menu is None and self.menuEnabled():
            self.setMenuEnabled(True)
