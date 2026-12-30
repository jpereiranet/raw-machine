"""Busy dialog delay, wheel over the sidebar, close confirmation and File menu (audit U1 to U4)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QMessageBox, QSpinBox, QVBoxLayout, QWidget

from scientific_raw import scratch
from scientific_raw.execution.tasks import EXPORT, PREVIEW
from scientific_raw.gui import window_settings
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.gui.widgets.accordion import AccordionContainer, AccordionSection


@pytest.fixture
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app: QApplication, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator:
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    win = ScientificRawMainWindow(start_mcp=False)
    try:
        yield win
    finally:
        active = win.state.tasks.snapshot()["active"]
        if active is not None:
            win.state.tasks.finish(active["id"])
        win.close()


def test_busy_dialog_opens_only_for_a_long_task(window) -> None:
    task = window.state.tasks.begin("Generating preview", kind=PREVIEW)
    window._show_task(task, "Generating preview…")
    assert not window._task_dialog.isVisible()
    window._finish_task(task, None)
    assert not window._task_dialog_delay.isActive()

    task = window.state.tasks.begin("Exporting image")
    window._show_task(task, "Exporting image…")
    window._task_dialog_delay.timeout.emit()
    assert window._task_dialog.isVisible()
    window._finish_task(task, None)
    assert not window._task_dialog.isVisible()


def _wheel(widget: QWidget) -> None:
    """Through the window system: Qt does not propagate wheel events sent by ``sendEvent``."""
    window = widget.window()
    position = QPointF(widget.mapTo(window, widget.rect().center()))
    QTest.wheelEvent(window.windowHandle(), position, QPoint(0, -120))
    QApplication.processEvents()


def test_wheel_scrolls_the_sidebar_until_a_control_is_focused(app: QApplication) -> None:
    container = AccordionContainer()
    section = AccordionSection("Section", icon_name="folder-open")
    body = QWidget()
    layout = QVBoxLayout(body)
    combo = QComboBox()
    combo.addItems(["a", "b", "c"])
    layout.addWidget(combo)
    for _ in range(20):
        layout.addSpacing(40)
    section.set_content_widget(body)
    container.add_section(section)
    late = QSpinBox()  # created after the section was added
    layout.insertWidget(1, late)  # near the top, inside the visible part
    container.resize(300, 200)
    container.show()
    app.processEvents()
    try:
        bar = container.verticalScrollBar()
        for control, value in ((combo, combo.currentIndex), (late, late.value)):
            assert control.focusPolicy() == Qt.FocusPolicy.StrongFocus
            bar.setValue(0)
            before = value()
            _wheel(control)
            assert value() == before and bar.value() > 0
        bar.setValue(0)  # the combo back in view
        container.activateWindow()
        combo.setFocus()
        app.processEvents()
        assert combo.hasFocus()
        _wheel(combo)
        assert combo.currentIndex() == 1
    finally:
        container.close()


def test_closing_during_an_export_asks_first(window, monkeypatch: pytest.MonkeyPatch) -> None:
    answers = []

    def question(*args: object) -> QMessageBox.StandardButton:
        answers.append(args[2])
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", question)
    task = window.state.tasks.begin("Exporting image", kind=EXPORT)
    assert not window.close()
    assert not window._closed
    assert "export is running" in answers[0]
    window.state.tasks.finish(task)

    monkeypatch.setattr(
        window.mcp_bridge.controller.batch_manager,
        "get_status",
        lambda: {"active": {"status": "running"}},
    )
    assert not window.close()
    assert "batch is running" in answers[1]
    monkeypatch.setattr(
        window.mcp_bridge.controller.batch_manager, "get_status", lambda: {"active": None}
    )
    assert window.close()
    assert len(answers) == 2
    assert window_settings.load(window_settings.GEOMETRY_KEY) is not None


def test_recent_files_are_listed_newest_first_and_forgotten_when_gone(
    window, tmp_path: Path
) -> None:
    present = tmp_path / "here.nef"
    present.write_bytes(b"x")
    gone = tmp_path / "gone.nef"
    for path in (present, gone, present, gone):
        window_settings.add_recent_raw_file(path)
    assert window_settings.recent_raw_files() == [str(gone), str(present)]
    window._fill_recent_menu()
    actions = [a for a in window.recent_menu.actions() if not a.isSeparator()]
    assert [a.text() for a in actions] == [str(gone), str(present), "Clear list"]
    actions[0].trigger()
    assert window_settings.recent_raw_files() == [str(present)]
    assert "no longer exists" in window.warnings_view.toPlainText()


def test_menu_shortcuts_are_unique(window) -> None:
    actions = (
        window.open_raw_action,
        window.load_recipe_action,
        window.save_recipe_action,
        window.export_action,
        window.quit_action,
        window.batch_action,
        window.preferences_action,
    )
    keys = [a.shortcut().toString() for a in actions]
    assert all(keys) and len(set(keys)) == len(keys)
    assert window.menuBar().actions()[0].menu() is window.file_menu


@pytest.mark.parametrize(("name", "accepted"), [("shot.CR3", True), ("notes.txt", False)])
def test_dropping_a_raw_file_loads_it(
    window, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, accepted: bool
) -> None:
    loaded = []
    monkeypatch.setattr(window.input_section, "start_raw_path", loaded.append)
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(tmp_path / name))])
    arguments = (
        Qt.DropAction.CopyAction,
        data,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    enter = QDragEnterEvent(QPoint(5, 5), *arguments)
    enter.setAccepted(False)
    window.dragEnterEvent(enter)
    assert enter.isAccepted() is accepted
    window.dropEvent(QDropEvent(QPointF(5, 5), *arguments, QEvent.Type.Drop))
    assert loaded == ([tmp_path / name] if accepted else [])
    # Nothing over the image keeps the file from reaching the window.
    assert not any(child.acceptDrops() for child in window.preview_canvas.findChildren(QWidget))
