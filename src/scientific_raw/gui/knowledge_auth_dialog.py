"""PySide6 login and session-retention dialog for the remote Metron CSK Knowledge DB."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QSignalBlocker, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.auth.manager import KnowledgeAuthManager
from scientific_raw.auth.schemas import ChannelName, KnowledgeAuthSnapshot
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "KnowledgeAuthDialog"


class KnowledgeAuthDialog(QDialog):
    """Modal authentication dialog for Metron CSK (/v1/auth/login + persistent token TTL)."""

    auth_updated = Signal(object)

    def __init__(
        self,
        auth_manager: KnowledgeAuthManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.auth_manager = auth_manager
        self._busy = False
        self._pool = QThreadPool.globalInstance()
        self.setMinimumWidth(520)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        self.intro_label = bind_ui_id(QLabel(), "auth_dialog.intro_label")
        self.intro_label.setWordWrap(True)
        root.addWidget(self.intro_label)

        self.creds_group = bind_ui_id(QGroupBox(), "auth_dialog.creds_group")
        creds_form = QFormLayout(self.creds_group)

        self.server_url_edit = bind_ui_id(QLineEdit(), "auth_dialog.server_url_edit")
        self.server_url_edit.setPlaceholderText("https://csk.labs.jpereira.net")
        self.server_url_label = QLabel()
        creds_form.addRow(self.server_url_label, self.server_url_edit)

        self.username_edit = bind_ui_id(QLineEdit(), "auth_dialog.username_edit")
        self.username_label = QLabel()
        creds_form.addRow(self.username_label, self.username_edit)

        self.password_edit = bind_ui_id(QLineEdit(), "auth_dialog.password_edit")
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_label = QLabel()
        creds_form.addRow(self.password_label, self.password_edit)

        self.channel_combo = bind_ui_id(QComboBox(), "auth_dialog.channel_combo")
        self.channel_combo.addItem("", None)
        self.channel_combo.addItem("staging", "staging")
        self.channel_combo.addItem("production", "production")
        self.channel_label = QLabel()
        creds_form.addRow(self.channel_label, self.channel_combo)

        root.addWidget(self.creds_group)

        self.retention_group = bind_ui_id(QGroupBox(), "auth_dialog.retention_group")
        retention_layout = QVBoxLayout(self.retention_group)

        self.persist_checkbox = bind_ui_id(QCheckBox(), "auth_dialog.persist_chk")
        self.persist_checkbox.setChecked(True)
        retention_layout.addWidget(self.persist_checkbox)

        ttl_row = QHBoxLayout()
        self.ttl_mode_label = QLabel()
        ttl_row.addWidget(self.ttl_mode_label)
        self.ttl_mode_combo = bind_ui_id(QComboBox(), "auth_dialog.ttl_mode_combo")
        self.ttl_mode_combo.addItem("", "server")
        self.ttl_mode_combo.addItem("", "hours")
        self.ttl_mode_combo.addItem("", "days")
        self.ttl_value_spin = bind_ui_id(QDoubleSpinBox(), "auth_dialog.ttl_value_spin")
        self.ttl_value_spin.setRange(0.5, 3650.0)
        self.ttl_value_spin.setDecimals(1)
        self.ttl_value_spin.setValue(7.0)
        self.ttl_value_spin.setEnabled(False)
        ttl_row.addWidget(self.ttl_mode_combo, 1)
        ttl_row.addWidget(self.ttl_value_spin)
        retention_layout.addLayout(ttl_row)

        self.apply_retention_btn = bind_ui_id(
            QPushButton(), "auth_dialog.apply_retention_btn"
        )
        self.apply_retention_btn.clicked.connect(self._on_apply_retention)
        retention_layout.addWidget(self.apply_retention_btn)

        root.addWidget(self.retention_group)

        self.status_group = bind_ui_id(QGroupBox(), "auth_dialog.status_group")
        status_layout = QVBoxLayout(self.status_group)
        self.status_label = bind_ui_id(QLabel(), "auth_dialog.status_label")
        self.status_label.setWordWrap(True)
        self.details_label = bind_ui_id(QLabel(), "auth_dialog.details_label")
        self.details_label.setWordWrap(True)
        status_layout.addWidget(self.status_label)
        status_layout.addWidget(self.details_label)
        root.addWidget(self.status_group)

        btn_row = QHBoxLayout()
        self.health_btn = bind_ui_id(QPushButton(), "auth_dialog.health_btn")
        self.login_btn = bind_ui_id(QPushButton(), "auth_dialog.login_btn")
        self.login_btn.setDefault(True)
        self.verify_btn = bind_ui_id(QPushButton(), "auth_dialog.verify_btn")
        self.logout_btn = bind_ui_id(QPushButton(), "auth_dialog.logout_btn")
        self.close_btn = bind_ui_id(QPushButton(), "auth_dialog.close_btn")

        self.health_btn.clicked.connect(self._on_check_health)
        self.login_btn.clicked.connect(self._on_login)
        self.verify_btn.clicked.connect(self._on_verify)
        self.logout_btn.clicked.connect(self._on_logout)
        self.close_btn.clicked.connect(self.accept)

        btn_row.addWidget(self.health_btn)
        btn_row.addWidget(self.verify_btn)
        btn_row.addWidget(self.logout_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self.login_btn)
        btn_row.addWidget(self.close_btn)
        root.addLayout(btn_row)

        self.ttl_mode_combo.currentIndexChanged.connect(self._on_ttl_mode_changed)
        self.password_edit.returnPressed.connect(self._on_login)
        self.retranslate_ui()
        self._load_snapshot(self.auth_manager.get_snapshot())

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(
            tr_ui(_CTX, "auth_dialog.window_title", "Authentication — Metron CSK (API)")
        )
        self.intro_label.setText(
            tr_ui(
                _CTX,
                "auth_dialog.intro_label",
                "Sign in to the Metron CSK API to authorize the application and its local MCP "
                "agent to query scientific foundations, protocols, regulatory audits, UI help, "
                "and diagnostic rules.",
            )
        )
        self.creds_group.setTitle(
            tr_ui(_CTX, "auth_dialog.creds_group", "Server credentials")
        )
        self.server_url_label.setText(
            tr_ui(_CTX, "auth_dialog.server_url_label", "Metron CSK API server:")
        )
        self.username_label.setText(tr_ui(_CTX, "auth_dialog.username_label", "Username:"))
        self.username_edit.setPlaceholderText(
            tr_ui(_CTX, "auth_dialog.placeholder_username", "username")
        )
        self.password_label.setText(tr_ui(_CTX, "auth_dialog.password_label", "Password:"))
        self.password_edit.setPlaceholderText(
            tr_ui(_CTX, "auth_dialog.placeholder_password", "password")
        )
        self.channel_label.setText(
            tr_ui(_CTX, "auth_dialog.channel_label", "Preferred channel:")
        )
        with QSignalBlocker(self.channel_combo):
            self.channel_combo.setItemText(
                0, tr_ui(_CTX, "auth_dialog.channel_combo.opt_auto", "Auto (per user)")
            )
        self.retention_group.setTitle(
            tr_ui(_CTX, "auth_dialog.retention_group", "Token persistence and expiry")
        )
        self.persist_checkbox.setText(
            tr_ui(
                _CTX,
                "auth_dialog.persist_chk",
                "Keep persistent token on disk across application sessions",
            )
        )
        self.ttl_mode_label.setText(
            tr_ui(_CTX, "auth_dialog.ttl_mode_label", "Optional local expiry:")
        )
        with QSignalBlocker(self.ttl_mode_combo):
            self.ttl_mode_combo.setItemText(
                0,
                tr_ui(
                    _CTX,
                    "auth_dialog.ttl_mode_combo.opt_server",
                    "No local limit (per server JWT)",
                ),
            )
            self.ttl_mode_combo.setItemText(
                1, tr_ui(_CTX, "auth_dialog.ttl_mode_combo.opt_hours", "Expire after N hours")
            )
            self.ttl_mode_combo.setItemText(
                2, tr_ui(_CTX, "auth_dialog.ttl_mode_combo.opt_days", "Expire after N days")
            )
        self.apply_retention_btn.setText(
            tr_ui(
                _CTX,
                "auth_dialog.apply_retention_btn",
                "Apply retention policy to current session",
            )
        )
        self.status_group.setTitle(
            tr_ui(_CTX, "auth_dialog.status_group", "Session status")
        )
        self.health_btn.setText(tr_ui(_CTX, "auth_dialog.health_btn", "Check server"))
        self.login_btn.setText(tr_ui(_CTX, "auth_dialog.login_btn", "Sign in"))
        self.verify_btn.setText(tr_ui(_CTX, "auth_dialog.verify_btn", "Verify token"))
        self.logout_btn.setText(tr_ui(_CTX, "auth_dialog.logout_btn", "Sign out"))
        self.close_btn.setText(tr_ui(_CTX, "auth_dialog.close_btn", "Close"))
        if not self._busy:
            self._render_snapshot_labels(self.auth_manager.get_snapshot())

    def _on_ttl_mode_changed(self) -> None:
        mode = self.ttl_mode_combo.currentData()
        self.ttl_value_spin.setEnabled(mode in ("hours", "days"))
        if mode == "hours" and self.ttl_value_spin.value() == 7.0:
            self.ttl_value_spin.setValue(24.0)
        elif mode == "days" and self.ttl_value_spin.value() == 24.0:
            self.ttl_value_spin.setValue(7.0)

    def selected_local_ttl_hours(self) -> float | None:
        """Compute local TTL in hours from UI controls (None = server JWT expiry only)."""
        mode = self.ttl_mode_combo.currentData()
        val = float(self.ttl_value_spin.value())
        if mode == "hours":
            return val
        if mode == "days":
            return val * 24.0
        return None

    def _set_busy(self, busy: bool, message: str | None = None) -> None:
        self._busy = busy
        for btn in (
            self.health_btn,
            self.login_btn,
            self.verify_btn,
            self.logout_btn,
            self.apply_retention_btn,
        ):
            btn.setEnabled(not busy)
        if message:
            self.details_label.setText(message)
        if not busy:
            self._sync_button_states(self.auth_manager.get_snapshot())

    def _sync_button_states(self, snap: KnowledgeAuthSnapshot) -> None:
        has_token = snap.authenticated
        self.verify_btn.setEnabled(not self._busy and has_token)
        self.logout_btn.setEnabled(not self._busy and (has_token or snap.status == "expired"))
        self.apply_retention_btn.setEnabled(not self._busy and has_token)

    def _load_snapshot(self, snap: KnowledgeAuthSnapshot) -> None:
        self.server_url_edit.setText(snap.server_url)
        if snap.username and not self.username_edit.text().strip():
            self.username_edit.setText(snap.username)
        self.persist_checkbox.setChecked(snap.persist_token)

        if snap.local_ttl_hours is not None and snap.local_ttl_hours > 0:
            if snap.local_ttl_hours >= 24.0 and abs(snap.local_ttl_hours % 24.0) < 1e-6:
                self.ttl_mode_combo.setCurrentIndex(self.ttl_mode_combo.findData("days"))
                self.ttl_value_spin.setValue(snap.local_ttl_hours / 24.0)
            else:
                self.ttl_mode_combo.setCurrentIndex(self.ttl_mode_combo.findData("hours"))
                self.ttl_value_spin.setValue(snap.local_ttl_hours)
        else:
            self.ttl_mode_combo.setCurrentIndex(self.ttl_mode_combo.findData("server"))
        self._on_ttl_mode_changed()

        self._render_snapshot_labels(snap)
        self._sync_button_states(snap)

    def _render_snapshot_labels(self, snap: KnowledgeAuthSnapshot) -> None:
        if snap.authenticated:
            self.status_label.setText(
                tr_ui(
                    _CTX,
                    "auth_dialog.status_connected",
                    "Signed in as '{username}' (role: {role}, client: {client_id}, env: {channel}).",
                ).format(
                    username=snap.username,
                    role=snap.role,
                    client_id=snap.client_id,
                    channel=snap.default_channel,
                )
            )
            ttl_txt = (
                f"{snap.local_ttl_hours:g} h"
                if snap.local_ttl_hours is not None
                else tr_ui(_CTX, "auth_dialog.msg_per_jwt", "per JWT")
            )
            exp_txt = snap.effective_expires_at_utc or tr_ui(
                _CTX, "auth_dialog.msg_no_limit", "unlimited"
            )
            self.details_label.setText(
                tr_ui(
                    _CTX,
                    "auth_dialog.msg_token_details",
                    "Token: {token_preview} | Expires: {expires} (local policy: {ttl})",
                ).format(
                    token_preview=snap.token_preview,
                    expires=exp_txt,
                    ttl=ttl_txt,
                )
            )
        elif snap.status == "expired":
            self.status_label.setText(
                tr_ui(
                    _CTX,
                    "auth_dialog.status_expired",
                    "Session expired for '{username}'.",
                ).format(username=snap.username or "-")
            )
            self.details_label.setText(
                snap.expired_reason
                or tr_ui(
                    _CTX,
                    "auth_dialog.msg_reenter_password",
                    "Re-enter your password to renew the token.",
                )
            )
        else:
            self.status_label.setText(
                tr_ui(_CTX, "auth_dialog.status_unauthenticated", "Not signed in.")
            )
            self.details_label.setText(
                tr_ui(
                    _CTX,
                    "auth_dialog.msg_unauthenticated_hint",
                    "The local MCP agent cannot query Knowledge DB until you sign in.",
                )
            )

    @staticmethod
    def _first_line(error_text: str) -> str:
        return (
            error_text.strip().splitlines()[0]
            if error_text.strip()
            else tr_ui(_CTX, "auth_dialog.err_unknown", "Unknown error.")
        )

    def _run_async(self, fn: Any, on_done: Any, on_error: Any) -> None:
        worker = FunctionWorker(fn, signals_parent=self)
        worker.signals.finished.connect(on_done)
        worker.signals.error.connect(on_error)
        self._pool.start(worker)

    def _on_check_health(self) -> None:
        url = self.server_url_edit.text().strip()
        ch_data = self.channel_combo.currentData()
        channel: ChannelName = ch_data if ch_data in ("staging", "production") else "production"
        self._set_busy(
            True,
            tr_ui(
                _CTX,
                "auth_dialog.status_checking_health",
                "Checking connectivity to /v1/health...",
            ),
        )

        def _done(res: dict[str, Any]) -> None:
            self._set_busy(False)
            env_name = res.get("env") or res.get("channel")
            self.details_label.setText(
                tr_ui(
                    _CTX,
                    "auth_dialog.status_server_ok",
                    "Server OK | env={env} | release={release_id}",
                ).format(env=env_name, release_id=res.get("active_release_id"))
            )

        def _err(msg: str) -> None:
            self._set_busy(False)
            self.details_label.setText(
                tr_ui(
                    _CTX,
                    "auth_dialog.err_server_check",
                    "Server check error: {detail}",
                ).format(detail=self._first_line(msg))
            )

        self._run_async(
            lambda: self.auth_manager.check_health(base_url=url, channel=channel),
            _done,
            _err,
        )

    def _on_login(self) -> None:
        url = self.server_url_edit.text().strip()
        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        if not username or not password:
            self.details_label.setText(
                tr_ui(
                    _CTX,
                    "auth_dialog.err_missing_credentials",
                    "Enter username and password before signing in.",
                )
            )
            return

        ch_data = self.channel_combo.currentData()
        channel: ChannelName | None = ch_data if ch_data in ("staging", "production") else None
        persist = self.persist_checkbox.isChecked()
        ttl_hours = self.selected_local_ttl_hours()
        self._set_busy(
            True,
            tr_ui(
                _CTX,
                "auth_dialog.status_authenticating",
                "Authenticating against /v1/auth/login...",
            ),
        )

        def _done(snap: KnowledgeAuthSnapshot) -> None:
            self.password_edit.clear()
            self._set_busy(False)
            self._load_snapshot(snap)
            self.auth_updated.emit(snap)

        def _err(msg: str) -> None:
            self._set_busy(False)
            self.details_label.setText(
                tr_ui(
                    _CTX,
                    "auth_dialog.err_auth_failed",
                    "Authentication failed: {detail}",
                ).format(detail=self._first_line(msg))
            )

        self._run_async(
            lambda: self.auth_manager.login(
                username,
                password,
                base_url=url,
                persist_token=persist,
                local_ttl_hours=ttl_hours,
                channel=channel,
            ),
            _done,
            _err,
        )

    def _on_apply_retention(self) -> None:
        snap = self.auth_manager.update_retention_policy(
            persist_token=self.persist_checkbox.isChecked(),
            local_ttl_hours=self.selected_local_ttl_hours(),
        )
        self._load_snapshot(snap)
        self.auth_updated.emit(snap)

    def _on_verify(self) -> None:
        self._set_busy(
            True,
            tr_ui(
                _CTX,
                "auth_dialog.status_verifying",
                "Verifying token against /v1/auth/me...",
            ),
        )

        def _done(res: dict[str, Any]) -> None:
            self._set_busy(False)
            snap = self.auth_manager.get_snapshot()
            self._load_snapshot(snap)
            uname = res.get("subject") or res.get("username") or snap.username
            cid = res.get("client_id") or snap.client_id
            env_name = res.get("default_env") or res.get("default_channel") or snap.default_channel
            self.details_label.setText(
                tr_ui(
                    _CTX,
                    "auth_dialog.status_token_valid",
                    "Token valid on server (/v1/auth/me): user={user} | client={client} | env={env}",
                ).format(user=uname, client=cid, env=env_name)
            )

        def _err(msg: str) -> None:
            self._set_busy(False)
            self._load_snapshot(self.auth_manager.get_snapshot())
            self.details_label.setText(
                tr_ui(
                    _CTX,
                    "auth_dialog.err_verify_failed",
                    "Verification failed: {detail}",
                ).format(detail=self._first_line(msg))
            )

        self._run_async(self.auth_manager.verify_session, _done, _err)

    def _on_logout(self) -> None:
        snap = self.auth_manager.logout(clear_persisted=True)
        self.password_edit.clear()
        self._load_snapshot(snap)
        self.auth_updated.emit(snap)
