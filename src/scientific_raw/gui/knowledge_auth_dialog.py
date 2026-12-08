"""PySide6 login and session-retention dialog for the remote Metron CSK Knowledge DB."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QThreadPool, Signal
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
        self.setWindowTitle("Autenticación — Metron CSK (API)")
        self.setMinimumWidth(520)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        intro = QLabel(
            "Inicia sesión contra la API de Metron CSK para autorizar a la aplicación y a su "
            "agente MCP local a consultar fundamentos científicos, protocolos, auditorías "
            "normativas, ayuda de interfaz y reglas de diagnóstico."
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        creds_group = QGroupBox("Credenciales del servidor")
        creds_form = QFormLayout(creds_group)

        self.server_url_edit = QLineEdit()
        self.server_url_edit.setPlaceholderText("https://csk.labs.jpereira.net")
        creds_form.addRow("Servidor API Metron CSK:", self.server_url_edit)

        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText("usuario")
        creds_form.addRow("Usuario:", self.username_edit)

        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("contraseña")
        creds_form.addRow("Contraseña:", self.password_edit)

        self.channel_combo = QComboBox()
        self.channel_combo.addItem("Auto (según usuario)", None)
        self.channel_combo.addItem("staging", "staging")
        self.channel_combo.addItem("production", "production")
        creds_form.addRow("Canal preferido:", self.channel_combo)

        root.addWidget(creds_group)

        retention_group = QGroupBox("Persistencia y caducidad del token")
        retention_layout = QVBoxLayout(retention_group)

        self.persist_checkbox = QCheckBox(
            "Mantener token persistente en disco entre sesiones de la aplicación"
        )
        self.persist_checkbox.setChecked(True)
        retention_layout.addWidget(self.persist_checkbox)

        ttl_row = QHBoxLayout()
        ttl_row.addWidget(QLabel("Caducidad local opcional:"))
        self.ttl_mode_combo = QComboBox()
        self.ttl_mode_combo.addItem("Sin límite local (según JWT del servidor)", "server")
        self.ttl_mode_combo.addItem("Caducar tras N horas", "hours")
        self.ttl_mode_combo.addItem("Caducar tras N días", "days")
        self.ttl_value_spin = QDoubleSpinBox()
        self.ttl_value_spin.setRange(0.5, 3650.0)
        self.ttl_value_spin.setDecimals(1)
        self.ttl_value_spin.setValue(7.0)
        self.ttl_value_spin.setEnabled(False)
        ttl_row.addWidget(self.ttl_mode_combo, 1)
        ttl_row.addWidget(self.ttl_value_spin)
        retention_layout.addLayout(ttl_row)

        self.apply_retention_btn = QPushButton("Aplicar política de retención a la sesión actual")
        self.apply_retention_btn.clicked.connect(self._on_apply_retention)
        retention_layout.addWidget(self.apply_retention_btn)

        root.addWidget(retention_group)

        status_group = QGroupBox("Estado de la sesión")
        status_layout = QVBoxLayout(status_group)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.details_label = QLabel()
        self.details_label.setWordWrap(True)
        status_layout.addWidget(self.status_label)
        status_layout.addWidget(self.details_label)
        root.addWidget(status_group)

        btn_row = QHBoxLayout()
        self.health_btn = QPushButton("Comprobar servidor")
        self.login_btn = QPushButton("Iniciar sesión")
        self.login_btn.setDefault(True)
        self.verify_btn = QPushButton("Verificar token")
        self.logout_btn = QPushButton("Cerrar sesión")
        self.close_btn = QPushButton("Cerrar")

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
        self._load_snapshot(self.auth_manager.get_snapshot())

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

        if snap.authenticated:
            self.status_label.setText(
                f"Conectado como '{snap.username}' "
                f"(rol: {snap.role}, cliente: {snap.client_id}, entorno: {snap.default_channel})."
            )
            ttl_txt = (
                f"{snap.local_ttl_hours:g} h" if snap.local_ttl_hours is not None else "según JWT"
            )
            exp_txt = snap.effective_expires_at_utc or "sin límite"
            self.details_label.setText(
                f"Token: {snap.token_preview} | "
                f"Expira: {exp_txt} (política local: {ttl_txt})"
            )
        elif snap.status == "expired":
            self.status_label.setText(f"Sesión caducada para '{snap.username or '-'}'.")
            self.details_label.setText(
                snap.expired_reason or "Vuelve a introducir la contraseña para renovar el token."
            )
        else:
            self.status_label.setText("No autenticado.")
            self.details_label.setText(
                "El agente MCP local no podrá consultar Knowledge DB hasta iniciar sesión."
            )
        self._sync_button_states(snap)

    @staticmethod
    def _first_line(error_text: str) -> str:
        return error_text.strip().splitlines()[0] if error_text.strip() else "Error desconocido."

    def _run_async(self, fn: Any, on_done: Any, on_error: Any) -> None:
        worker = FunctionWorker(fn, signals_parent=self)
        worker.signals.finished.connect(on_done)
        worker.signals.error.connect(on_error)
        self._pool.start(worker)

    def _on_check_health(self) -> None:
        url = self.server_url_edit.text().strip()
        ch_data = self.channel_combo.currentData()
        channel: ChannelName = ch_data if ch_data in ("staging", "production") else "production"
        self._set_busy(True, "Comprobando conectividad con /v1/health...")

        def _done(res: dict[str, Any]) -> None:
            self._set_busy(False)
            env_name = res.get("env") or res.get("channel")
            self.details_label.setText(
                f"Servidor OK | entorno={env_name} | release={res.get('active_release_id')}"
            )

        def _err(msg: str) -> None:
            self._set_busy(False)
            self.details_label.setText(f"Error al comprobar servidor: {self._first_line(msg)}")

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
            self.details_label.setText("Introduce usuario y contraseña antes de iniciar sesión.")
            return

        ch_data = self.channel_combo.currentData()
        channel: ChannelName | None = ch_data if ch_data in ("staging", "production") else None
        persist = self.persist_checkbox.isChecked()
        ttl_hours = self.selected_local_ttl_hours()
        self._set_busy(True, "Autenticando en /v1/auth/login...")

        def _done(snap: KnowledgeAuthSnapshot) -> None:
            self.password_edit.clear()
            self._set_busy(False)
            self._load_snapshot(snap)
            self.auth_updated.emit(snap)

        def _err(msg: str) -> None:
            self._set_busy(False)
            self.details_label.setText(f"Fallo de autenticación: {self._first_line(msg)}")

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
        self._set_busy(True, "Verificando token contra /v1/auth/me...")

        def _done(res: dict[str, Any]) -> None:
            self._set_busy(False)
            snap = self.auth_manager.get_snapshot()
            self._load_snapshot(snap)
            uname = res.get("subject") or res.get("username") or snap.username
            cid = res.get("client_id") or snap.client_id
            env_name = res.get("default_env") or res.get("default_channel") or snap.default_channel
            self.details_label.setText(
                f"Token válido en servidor (/v1/auth/me): usuario={uname} "
                f"| cliente={cid} | entorno={env_name}"
            )

        def _err(msg: str) -> None:
            self._set_busy(False)
            self._load_snapshot(self.auth_manager.get_snapshot())
            self.details_label.setText(f"Verificación fallida: {self._first_line(msg)}")

        self._run_async(self.auth_manager.verify_session, _done, _err)

    def _on_logout(self) -> None:
        snap = self.auth_manager.logout(clear_persisted=True)
        self.password_edit.clear()
        self._load_snapshot(snap)
        self.auth_updated.emit(snap)
