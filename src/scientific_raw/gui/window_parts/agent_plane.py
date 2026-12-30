"""Main window: MCP server, agent activity and knowledge login."""

from __future__ import annotations

import json
import sys
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QAction,
)
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QSplitter,
)

from scientific_raw.auth import KnowledgeAuthManager, KnowledgeAuthSnapshot
from scientific_raw.gui.agent_highlighter import (
    AGENT_HIGHLIGHT_QSS,
    AgentUiHighlighter,
    register_workbench_elements,
)
from scientific_raw.gui.knowledge_auth_dialog import KnowledgeAuthDialog
from scientific_raw.gui.window_parts.attributes import WindowAttributes
from scientific_raw.i18n import (
    bind_ui_id,
    tr_ui,
)
from scientific_raw.mcp.qt_bridge import GuiMcpBridge
from scientific_raw.mcp.schemas import McpServerConfig

_CTX = "MainWindow"


class AgentPlane(WindowAttributes):
    """Main window: MCP server, agent activity and knowledge login."""

    def _build_mcp_agent_plane(
        self,
        *,
        splitter: QSplitter,
        mcp_config: McpServerConfig | None,
        start_mcp: bool,
        auth_manager: KnowledgeAuthManager | None,
    ) -> None:
        self.auth_manager = auth_manager or KnowledgeAuthManager()
        self.agent_highlighter = AgentUiHighlighter(self)
        for sec_key, sec_widget in self._accordion_sections.items():
            self.agent_highlighter.register_section(sec_key, sec_widget)
        register_workbench_elements(self.agent_highlighter, self)
        splitter.setStyleSheet(AGENT_HIGHLIGHT_QSS)

        self.mcp_bridge = GuiMcpBridge(self, config=mcp_config, auth_manager=self.auth_manager)
        mcp_menu = self.menuBar().addMenu(tr_ui(_CTX, "menu.agent", "AI Agent (MCP)"))
        bind_ui_id(mcp_menu, "menu.agent")
        self.mcp_menu = mcp_menu

        self.mcp_toggle_action = QAction(
            tr_ui(_CTX, "menu.agent.mcp_toggle", "Enable local MCP server"), self
        )
        bind_ui_id(self.mcp_toggle_action, "menu.agent.mcp_toggle")
        self.mcp_toggle_action.setCheckable(True)
        self.mcp_toggle_action.toggled.connect(self._on_toggle_mcp_server)
        mcp_menu.addAction(self.mcp_toggle_action)

        self.follow_agent_action = QAction(tr_ui(_CTX, "menu.agent.follow", "Follow agent"), self)
        bind_ui_id(self.follow_agent_action, "menu.agent.follow")
        self.follow_agent_action.setCheckable(True)
        self.follow_agent_action.setChecked(True)
        self.follow_agent_action.toggled.connect(self.agent_highlighter.set_follow_agent)
        mcp_menu.addAction(self.follow_agent_action)

        self.clear_highlights_action = QAction(
            tr_ui(_CTX, "menu.agent.clear_highlights", "Clear agent highlights"), self
        )
        bind_ui_id(self.clear_highlights_action, "menu.agent.clear_highlights")
        self.clear_highlights_action.triggered.connect(
            lambda: self.agent_highlighter.clear_highlights()
        )
        mcp_menu.addAction(self.clear_highlights_action)

        self.copy_cfg_action = QAction(
            tr_ui(_CTX, "menu.agent.copy_config", "Copy MCP client JSON configuration"), self
        )
        bind_ui_id(self.copy_cfg_action, "menu.agent.copy_config")
        self.copy_cfg_action.triggered.connect(self._copy_mcp_client_config)
        mcp_menu.addAction(self.copy_cfg_action)

        mcp_menu.addSeparator()
        self.kb_auth_action = QAction(
            tr_ui(_CTX, "menu.agent.kb_auth", "Knowledge DB Authentication..."), self
        )
        bind_ui_id(self.kb_auth_action, "menu.agent.kb_auth")
        self.kb_auth_action.triggered.connect(self._open_knowledge_auth_dialog)
        mcp_menu.addAction(self.kb_auth_action)

        self.kb_logout_action = QAction(
            tr_ui(_CTX, "menu.agent.kb_logout", "Sign out of Knowledge DB"), self
        )
        bind_ui_id(self.kb_logout_action, "menu.agent.kb_logout")
        self.kb_logout_action.triggered.connect(self._logout_knowledge_db)
        mcp_menu.addAction(self.kb_logout_action)

        self.kb_status_label = QLabel()
        self.mcp_status_label = QLabel(tr_ui(_CTX, "status.mcp.inactive", "MCP: Inactive"))
        self._build_batch_status_bar()
        self.statusBar().addPermanentWidget(self.batch_status_widget)
        self.statusBar().addPermanentWidget(self.kb_status_label)
        self.statusBar().addPermanentWidget(self.mcp_status_label)

        self.mcp_bridge.server_state_changed.connect(self._on_mcp_state_changed)
        self.mcp_bridge.agent_activity.connect(self._on_mcp_agent_activity)
        self.mcp_bridge.tool_started.connect(self.agent_highlighter.on_tool_started)
        self.mcp_bridge.tool_finished.connect(self.agent_highlighter.on_tool_finished)
        self.mcp_bridge.tool_started.connect(self._on_agent_tool_started)
        self.mcp_bridge.tool_finished.connect(self._on_agent_tool_finished)
        self._kb_auth_changed_signal.connect(
            self._apply_kb_auth_snapshot, Qt.ConnectionType.QueuedConnection
        )
        self._kb_auth_listener = self._on_knowledge_auth_event
        self.auth_manager.add_listener(self._kb_auth_listener)
        self._apply_kb_auth_snapshot(self.auth_manager.get_snapshot())

        self._batch_progress_dialog = None
        self._last_batch_snapshot = None
        self._batch_progress_signal.connect(
            self._on_batch_progress_ui, Qt.ConnectionType.QueuedConnection
        )
        self._batch_listener = self._on_batch_manager_event
        self.mcp_bridge.controller.batch_manager.add_listener(self._batch_listener)

        if start_mcp:
            self.mcp_toggle_action.setChecked(True)

    def _on_agent_tool_started(self, tool_name: str, stage: str) -> None:
        key = (tool_name, stage)
        self._active_agent_tools[key] = self._active_agent_tools.get(key, 0) + 1
        self._record_agent_tool(tr_ui(_CTX, "agent.status.started", "Started"), tool_name, stage)

    def _on_agent_tool_finished(self, tool_name: str, stage: str, succeeded: bool) -> None:
        key = (tool_name, stage)
        count = self._active_agent_tools.get(key, 0)
        if count > 1:
            self._active_agent_tools[key] = count - 1
        else:
            self._active_agent_tools.pop(key, None)
        status_text = (
            tr_ui(_CTX, "agent.status.finished", "Finished")
            if succeeded
            else tr_ui(_CTX, "agent.status.failed", "Failed")
        )
        self._record_agent_tool(status_text, tool_name, stage)

    def _record_agent_tool(self, status: str, tool_name: str, stage: str) -> None:
        active = [
            f"{name} ({task_stage})" + (f" ×{count}" if count > 1 else "")
            for (name, task_stage), count in self._active_agent_tools.items()
        ]
        self.agent_current_label.setText(
            tr_ui(_CTX, "agent.active_tasks", "Active tasks: {tasks}").format(
                tasks=", ".join(active) or tr_ui(_CTX, "agent.none", "none")
            )
        )
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.agent_history_view.appendPlainText(f"[{timestamp}] {status}: {tool_name} ({stage})")

    def _on_toggle_mcp_server(self, enabled: bool) -> None:
        if enabled:
            try:
                self.mcp_bridge.start_server()
            except Exception as exc:  # noqa: BLE001
                self._log(
                    tr_ui(
                        _CTX, "mcp.start_error", "[MCP Error] Could not start MCP server: {exc}"
                    ).format(exc=exc)
                )
                self.mcp_toggle_action.blockSignals(True)
                self.mcp_toggle_action.setChecked(False)
                self.mcp_toggle_action.blockSignals(False)
        else:
            self.mcp_bridge.stop_server()

    def _on_mcp_state_changed(self, running: bool, url: str) -> None:
        self.mcp_status_label.setText(
            tr_ui(_CTX, "status.mcp.active", "MCP: Active ({url})").format(url=url)
            if running
            else tr_ui(_CTX, "status.mcp.inactive", "MCP: Inactive")
        )

    def _on_mcp_agent_activity(self, tool_name: str) -> None:
        if self.mcp_bridge.is_running:
            self.mcp_status_label.setText(
                tr_ui(
                    _CTX,
                    "status.mcp.active_tool",
                    "MCP: Active ({url}) · Last action: {tool_name}",
                ).format(url=self.mcp_bridge.http_url, tool_name=tool_name)
            )

    def _open_knowledge_auth_dialog(self) -> None:
        dlg = KnowledgeAuthDialog(self.auth_manager, parent=self)
        dlg.exec()
        self._apply_kb_auth_snapshot(self.auth_manager.get_snapshot())

    def _logout_knowledge_db(self) -> None:
        snap = self.auth_manager.logout(clear_persisted=True)
        self._apply_kb_auth_snapshot(snap)
        self._log(tr_ui(_CTX, "kb.signed_out", "[Knowledge DB] Signed out."))

    def _on_knowledge_auth_event(self, snap: KnowledgeAuthSnapshot) -> None:
        self._kb_auth_changed_signal.emit(snap)

    def _apply_kb_auth_snapshot(self, snap: KnowledgeAuthSnapshot) -> None:
        if snap.authenticated:
            self.kb_status_label.setText(f"KB: {snap.username} ({snap.default_channel})")
            self.kb_status_label.setToolTip(
                tr_ui(
                    _CTX,
                    "kb.tooltip.authenticated",
                    "Server: {server}\nRole: {role} | Visibilities: {vis}\nExpires: {expires}",
                ).format(
                    server=snap.server_url,
                    role=snap.role,
                    vis=", ".join(snap.allowed_visibilities),
                    expires=snap.effective_expires_at_utc
                    or tr_ui(_CTX, "kb.expires_never", "no limit"),
                )
            )
            self.kb_logout_action.setEnabled(True)
        elif snap.status == "expired":
            self.kb_status_label.setText(tr_ui(_CTX, "status.kb.expired", "KB: Session expired"))
            self.kb_status_label.setToolTip(
                snap.expired_reason
                or tr_ui(
                    _CTX,
                    "kb.tooltip.expired",
                    "Token has expired; sign in again.",
                )
            )
            self.kb_logout_action.setEnabled(True)
        else:
            self.kb_status_label.setText(
                tr_ui(_CTX, "status.kb.unauthenticated", "KB: Not authenticated")
            )
            self.kb_status_label.setToolTip(
                tr_ui(
                    _CTX,
                    "kb.tooltip.unauthenticated",
                    "Sign in via AI Agent (MCP) -> Knowledge DB Authentication...",
                )
            )
            self.kb_logout_action.setEnabled(False)

    def _copy_mcp_client_config(self) -> None:
        snippets = self.mcp_bridge.config.build_client_config_snippets(
            python_executable=sys.executable
        )
        text = json.dumps(snippets, indent=2, ensure_ascii=False)
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self._log(
            tr_ui(
                _CTX,
                "mcp.config_copied",
                "[MCP] Client configuration copied to clipboard:\n{text}",
            ).format(text=text)
        )
