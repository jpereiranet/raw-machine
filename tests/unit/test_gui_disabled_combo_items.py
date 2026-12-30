"""Unavailable items of a drop-down list are painted grey by the workbench theme."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from collections.abc import Iterator

import pytest
from PySide6.QtWidgets import QApplication, QComboBox

from scientific_raw.gui.resources.theme import apply_dark_fusion_theme


@pytest.fixture
def app() -> Iterator[QApplication]:
    """The application with the workbench theme, restored afterwards for the other tests."""
    instance = QApplication.instance() or QApplication([])
    style, palette, sheet = instance.style().name(), instance.palette(), instance.styleSheet()
    apply_dark_fusion_theme(instance)
    try:
        yield instance
    finally:
        instance.setStyle(style)
        instance.setPalette(palette)
        instance.setStyleSheet(sheet)


def test_disabled_item_is_greyer_than_an_available_one(app: QApplication) -> None:
    combo = QComboBox()
    combo.addItems(["Automatic", "Camera database", "Camera database"])
    combo.model().item(2).setEnabled(False)
    combo.resize(220, 26)
    combo.show()
    combo.showPopup()
    app.processEvents()
    view = combo.view()
    image = view.viewport().grab().toImage()

    def brightest(row: int) -> int:
        rect = view.visualRect(combo.model().index(row, 0)).intersected(image.rect())
        return max(
            image.pixelColor(x, y).lightness()
            for x in range(rect.left(), rect.right() + 1)
            for y in range(rect.top(), rect.bottom() + 1)
        )

    # Rows 1 and 2 share their text; only their availability differs.
    available, unavailable = brightest(1), brightest(2)
    combo.close()
    if available < 150:
        pytest.skip("this Qt platform has no fonts to render the item text")
    assert unavailable < available - 60
