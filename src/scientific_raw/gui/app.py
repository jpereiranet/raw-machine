"""PySide6 + PyQtGraph application bootstrapper for Scientific RAW."""

from __future__ import annotations

import sys
from collections.abc import Sequence

import pyqtgraph as pg  # type: ignore[import-untyped]
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.i18n import get_translation_manager
from scientific_raw.mcp.schemas import McpServerConfig


def _apply_dark_fusion_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(36, 36, 38))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(235, 235, 235))
    palette.setColor(QPalette.ColorRole.Base, QColor(25, 25, 27))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(42, 42, 46))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(235, 235, 235))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(25, 25, 27))
    palette.setColor(QPalette.ColorRole.Text, QColor(235, 235, 235))
    palette.setColor(QPalette.ColorRole.Button, QColor(50, 50, 54))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(235, 235, 235))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(42, 130, 218))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    app.setPalette(palette)


def launch_gui(
    argv: Sequence[str] | None = None,
    *,
    start_mcp: bool = False,
    mcp_host: str = "127.0.0.1",
    mcp_port: int = 8766,
    lang: str | None = None,
) -> int:
    """Launch the Scientific RAW PySide6 + PyQtGraph desktop workbench."""
    pg.setConfigOptions(antialias=True, imageAxisOrder="row-major")
    args = list(sys.argv if argv is None else argv)
    app = QApplication.instance()
    created = False
    if not isinstance(app, QApplication):
        app = QApplication(args)
        created = True
    _apply_dark_fusion_theme(app)
    tm = get_translation_manager()
    target_lang = tm.resolve_initial_language(lang)
    tm.apply_language(target_lang, app, persist=False, require_qm=False)
    mcp_cfg = McpServerConfig(host=mcp_host, port=mcp_port)
    window = ScientificRawMainWindow(mcp_config=mcp_cfg, start_mcp=start_mcp)
    window.show()
    if created:
        return int(app.exec())
    return 0
