"""PySide6 + PyQtGraph application bootstrapper for Scientific RAW."""

from __future__ import annotations

import sys
from collections.abc import Sequence

import pyqtgraph as pg  # type: ignore[import-untyped]
from PySide6.QtWidgets import QApplication

from scientific_raw.gui.error_hook import UnhandledErrorReporter
from scientific_raw.gui.evidence import start_evidence
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.gui.resources.theme import apply_dark_fusion_theme
from scientific_raw.i18n import get_translation_manager
from scientific_raw.mcp.schemas import McpServerConfig


def _apply_dark_fusion_theme(app: QApplication) -> None:
    apply_dark_fusion_theme(app)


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
    evidence = start_evidence(window) if created else None
    window.show()
    if created:
        reporter = UnhandledErrorReporter(window._on_error)
        reporter.install()
        try:
            return int(app.exec())
        finally:
            reporter.uninstall()
            if evidence is not None:
                evidence.close()
    return 0
