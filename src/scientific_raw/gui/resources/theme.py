"""Sistema de diseño Dark Fusion compartido con `fusion`."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

WORKBENCH_QSS = """
QMainWindow, QDialog {
    background-color: #242426;
    color: #ebebeb;
}
QMenuBar {
    background-color: #242426;
    color: #ebebeb;
    border-bottom: 1px solid #3e3e44;
    padding: 2px 4px;
}
QMenuBar::item {
    background: transparent;
    padding: 4px 10px;
    border-radius: 4px;
}
QMenuBar::item:selected {
    background-color: #3e3e44;
}
QMenu {
    background-color: #2a2a2e;
    color: #ebebeb;
    border: 1px solid #46464c;
}
QMenu::item:selected {
    background-color: #2a82da;
    color: #ffffff;
}
QToolBar {
    background-color: #242426;
    border-bottom: 1px solid #3e3e44;
    spacing: 4px;
    padding: 3px 6px;
}
QToolButton {
    background-color: transparent;
    color: #ebebeb;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 4px 8px;
}
QToolButton:hover {
    background-color: #3e3e44;
    border-color: #5a5a64;
}
QToolButton:pressed, QToolButton:checked {
    background-color: #2a82da;
    color: #ffffff;
}
QDockWidget {
    color: #ebebeb;
    border: none;
}
QDockWidget::title {
    background-color: #222225;
    border: none;
    border-bottom: 1px solid #1a1a1c;
    padding: 4px 8px;
    font-weight: 600;
    text-align: left;
}
QTabWidget::pane {
    border: none;
    background-color: #2c2c2f;
}
QTabBar {
    background-color: #222225;
    border: none;
}
QTabBar::tab {
    background: transparent;
    color: #9c9ca4;
    border: none;
    padding: 6px 12px;
    margin: 0px;
    font-weight: 500;
}
QTabBar::tab:hover:!selected {
    background: #27272a;
    color: #e4e4e8;
}
QTabBar::tab:selected {
    background-color: #2c2c2f;
    color: #f0f0f4;
    border: none;
    font-weight: 600;
}
QPushButton {
    background-color: #323236;
    color: #ebebeb;
    border: 1px solid #52525a;
    border-radius: 4px;
    padding: 4px 10px;
}
QPushButton:hover {
    background-color: #3e3e44;
    border-color: #8c8c94;
}
QPushButton:pressed {
    background-color: #2a82da;
    border-color: #2a82da;
    color: #ffffff;
}
QPushButton:disabled {
    color: #72727a;
    border-color: #3a3a40;
}
QComboBox, QLineEdit {
    background-color: #19191b;
    color: #ebebeb;
    border: 1px solid #46464c;
    border-radius: 4px;
    padding: 3px 6px;
}
QComboBox:focus, QLineEdit:focus {
    border-color: #2a82da;
}
/* Also greys the unavailable items of a drop-down list, not only a disabled box. */
QComboBox:disabled {
    color: #72727a;
}
QTreeWidget, QTableWidget, QListWidget, QPlainTextEdit, QTextEdit {
    background-color: #1e1e20;
    alternate-background-color: #262629;
    color: #ebebeb;
    border: none;
}
QHeaderView::section {
    background-color: #262629;
    color: #d0d0d6;
    border: none;
    border-bottom: 1px solid #343438;
    padding: 4px 6px;
    font-weight: 600;
}
QListWidget::item {
    background-color: #28282b;
    border: 1px solid #343438;
    border-radius: 4px;
    padding: 6px;
}
QListWidget::item:selected {
    background-color: #2a82da;
    border-color: #60a5fa;
    color: #ffffff;
}
QStatusBar {
    background-color: #242426;
    color: #e0e0e4;
    border-top: 1px solid #3e3e44;
}
QStatusBar::item {
    border: none;
}
QToolTip {
    background-color: #222226;
    color: #e4e4e8;
    border: 1px solid #46464c;
    padding: 4px 6px;
}
"""


def apply_dark_fusion_theme(app: QApplication) -> None:
    """Aplica la paleta Dark Fusion + QSS unificado."""
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(36, 36, 38))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(235, 235, 235))
    palette.setColor(QPalette.ColorRole.Base, QColor(25, 25, 27))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(42, 42, 46))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(34, 34, 38))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(228, 228, 232))
    palette.setColor(QPalette.ColorRole.Text, QColor(235, 235, 235))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(155, 155, 160))
    palette.setColor(QPalette.ColorRole.Button, QColor(50, 50, 54))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(235, 235, 235))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(42, 130, 218))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    app.setPalette(palette)
    app.setStyleSheet(WORKBENCH_QSS)
