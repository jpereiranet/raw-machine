"""Thread-safe Knowledge DB authentication manager for Metron CSK."""

from __future__ import annotations

import contextlib
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from scientific_raw.auth.exceptions import KnowledgeAuthError
from scientific_raw.auth.schemas import (
    DEFAULT_KNOWLEDGE_CHANNEL,
    DEFAULT_KNOWLEDGE_SERVER_URL,
    ChannelName,
    KnowledgeAuthSnapshot,
    KnowledgeSession,
    format_utc_iso,
    normalize_server_url,
)
from scientific_raw.auth.store import (
    default_auth_store_path,
    delete_persisted_session,
    load_persisted_session,
    save_persisted_session,
)

AuthChangeListener = Callable[[KnowledgeAuthSnapshot], None]


@dataclass(frozen=True, slots=True)
class HttpResponseData:
    """Lightweight HTTP response returned by the stdlib JSON transport."""

    status_code: int
    body_text: str
    json_data: Any


HttpRequestFn = Callable[
    [str, str, dict[str, Any] | None, dict[str, Any] | None, dict[str, str] | None, float],
    HttpResponseData,
]


def default_http_request(
    method: str,
    url: str,
    params: dict[str, Any] | None,
    json_body: dict[str, Any] | None,
    headers: dict[str, str] | None,
    timeout_seconds: float,
) -> HttpResponseData:
    """Execute a synchronous HTTP JSON request using Python stdlib urllib."""
    target_url = url
    if params:
        filtered = {k: str(v) for k, v in params.items() if v is not None}
        if filtered:
            sep = "&" if "?" in target_url else "?"
            target_url = f"{target_url}{sep}{urllib.parse.urlencode(filtered)}"

    req_headers: dict[str, str] = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)

    data_bytes: bytes | None = None
    if json_body is not None:
        data_bytes = json.dumps(json_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json; charset=utf-8")

    request = urllib.request.Request(
        target_url,
        data=data_bytes,
        headers=req_headers,
        method=method.upper(),
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as resp:
            status = int(getattr(resp, "status", 200))
            body_text = resp.read().decode("utf-8", errors="replace")
            parsed: Any = json.loads(body_text) if body_text.strip() else {}
            return HttpResponseData(status_code=status, body_text=body_text, json_data=parsed)
    except urllib.error.HTTPError as exc:
        body_text = ""
        with contextlib.suppress(Exception):
            body_text = exc.read().decode("utf-8", errors="replace")
        parsed_err: Any = None
        if body_text.strip():
            with contextlib.suppress(ValueError):
                parsed_err = json.loads(body_text)
        return HttpResponseData(
            status_code=int(exc.code), body_text=body_text, json_data=parsed_err
        )


class KnowledgeAuthManager:
    """Manage login, token persistence, local TTL expiration, and remote verification."""

    def __init__(
        self,
        *,
        server_url: str = DEFAULT_KNOWLEDGE_SERVER_URL,
        store_path: Path | None = None,
        auto_load: bool = True,
        timeout_seconds: float = 20.0,
        http_request_fn: HttpRequestFn | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._default_server_url = normalize_server_url(server_url)
        self._store_path = Path(store_path) if store_path is not None else default_auth_store_path()
        self._timeout_seconds = float(timeout_seconds)
        self._http_request_fn: HttpRequestFn = http_request_fn or default_http_request
        self._session: KnowledgeSession | None = None
        self._listeners: list[AuthChangeListener] = []

        if auto_load:
            loaded = load_persisted_session(self._store_path)
            if loaded is not None:
                if loaded.is_expired():
                    self._session = KnowledgeSession(
                        server_url=loaded.server_url,
                        username=loaded.username,
                        access_token=loaded.access_token,
                        token_type=loaded.token_type,
                        role=loaded.role,
                        client_id=loaded.client_id,
                        allowed_visibilities=loaded.allowed_visibilities,
                        default_channel=loaded.default_channel,
                        issued_at_utc=loaded.issued_at_utc,
                        server_expires_in=loaded.server_expires_in,
                        server_expires_at_utc=loaded.server_expires_at_utc,
                        persist_token=loaded.persist_token,
                        local_ttl_hours=loaded.local_ttl_hours,
                        local_expires_at_utc=loaded.local_expires_at_utc,
                        effective_expires_at_utc=loaded.effective_expires_at_utc,
                        forced_expired=True,
                        expired_reason="The saved session has expired; sign in again.",
                    )
                else:
                    self._session = loaded

    @property
    def store_path(self) -> Path:
        return self._store_path

    @property
    def timeout_seconds(self) -> float:
        return self._timeout_seconds

    @property
    def default_server_url(self) -> str:
        with self._lock:
            return self._session.server_url if self._session else self._default_server_url

    def add_listener(self, callback: AuthChangeListener) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_listener(self, callback: AuthChangeListener) -> None:
        with self._lock:
            self._listeners = [cb for cb in self._listeners if cb is not callback]

    def _emit_change(self, snapshot: KnowledgeAuthSnapshot) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for cb in listeners:
            with contextlib.suppress(Exception):
                cb(snapshot)

    def perform_http(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout_seconds: float | None = None,
    ) -> HttpResponseData:
        timeout = self._timeout_seconds if timeout_seconds is None else float(timeout_seconds)
        return self._http_request_fn(method, url, params, json_body, headers, timeout)

    def get_snapshot(self, *, now: datetime | None = None) -> KnowledgeAuthSnapshot:
        with self._lock:
            if self._session is None:
                return KnowledgeAuthSnapshot(
                    status="unauthenticated",
                    authenticated=False,
                    server_url=self._default_server_url,
                    mcp_url=f"{self._default_server_url}/mcp",
                )
            return self._session.to_snapshot(now=now)

    def get_valid_token(self, *, now: datetime | None = None) -> tuple[str, KnowledgeAuthSnapshot]:
        """Return (access_token, snapshot) or raise KnowledgeAuthError if absent/expired."""
        with self._lock:
            if self._session is None:
                raise KnowledgeAuthError(
                    "Knowledge DB session not authenticated. Open 'AI Agent (MCP) -> Knowledge DB "
                    "Authentication...' in the menu and sign in.",
                    code="KNOWLEDGE_NOT_AUTHENTICATED",
                )
            snap = self._session.to_snapshot(now=now)
            if snap.status == "expired":
                reason = snap.expired_reason or (
                    "The Knowledge DB token has expired; sign in again from the menu."
                )
                raise KnowledgeAuthError(reason, code="KNOWLEDGE_TOKEN_EXPIRED")
            if not snap.authenticated:
                raise KnowledgeAuthError(
                    "Knowledge DB session not authenticated.",
                    code="KNOWLEDGE_NOT_AUTHENTICATED",
                )
            return self._session.access_token, snap

    def check_health(
        self,
        *,
        base_url: str | None = None,
        channel: ChannelName = DEFAULT_KNOWLEDGE_CHANNEL,
    ) -> dict[str, Any]:
        target = normalize_server_url(base_url or self.default_server_url)
        url = f"{target}/v1/health"
        try:
            resp = self.perform_http("GET", url, params={"env": channel})
        except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
            raise KnowledgeAuthError(
                f"Could not connect to '{url}': {exc}",
                code="KNOWLEDGE_CONNECTION_ERROR",
            ) from exc
        if resp.status_code >= 400:
            raise KnowledgeAuthError(
                f"The server '{url}' answered HTTP {resp.status_code}.",
                code="KNOWLEDGE_HEALTH_HTTP_ERROR",
                status_code=resp.status_code,
            )
        if not isinstance(resp.json_data, dict):
            raise KnowledgeAuthError(
                "Unexpected response from /v1/health.",
                code="KNOWLEDGE_PROTOCOL_ERROR",
            )
        return resp.json_data

    def login(
        self,
        username: str,
        password: str,
        *,
        base_url: str | None = None,
        persist_token: bool = True,
        local_ttl_hours: float | None = None,
        channel: ChannelName | None = None,
    ) -> KnowledgeAuthSnapshot:
        """Authenticate against POST /v1/auth/login and store Bearer session."""
        clean_user = username.strip()
        if not clean_user or not password:
            raise KnowledgeAuthError(
                "You must enter a user name and a password.",
                code="KNOWLEDGE_INVALID_INPUT",
            )
        if local_ttl_hours is not None and local_ttl_hours <= 0:
            raise KnowledgeAuthError(
                "The local expiry must be greater than 0 hours.",
                code="KNOWLEDGE_INVALID_INPUT",
            )

        target = normalize_server_url(base_url or self.default_server_url)
        login_url = f"{target}/v1/auth/login"
        try:
            resp = self.perform_http(
                "POST",
                login_url,
                json_body={"username": clean_user, "password": password},
            )
        except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
            raise KnowledgeAuthError(
                f"Network error while authenticating at '{target}': {exc}",
                code="KNOWLEDGE_CONNECTION_ERROR",
            ) from exc

        if resp.status_code in (401, 403):
            raise KnowledgeAuthError(
                "Credentials rejected by Knowledge DB (wrong user name or password).",
                code="KNOWLEDGE_INVALID_CREDENTIALS",
                status_code=resp.status_code,
            )
        if resp.status_code >= 400:
            raise KnowledgeAuthError(
                f"HTTP error {resp.status_code} while authenticating at '{login_url}'.",
                code="KNOWLEDGE_LOGIN_HTTP_ERROR",
                status_code=resp.status_code,
            )

        auth_data = resp.json_data
        if not isinstance(auth_data, dict) or not isinstance(auth_data.get("access_token"), str):
            raise KnowledgeAuthError(
                "The /v1/auth/login response does not contain 'access_token'.",
                code="KNOWLEDGE_PROTOCOL_ERROR",
            )

        now_dt = datetime.now(UTC)
        expires_in_raw = auth_data.get("expires_in")
        server_expires_in = int(expires_in_raw) if isinstance(expires_in_raw, int) else None
        server_exp_dt = (
            now_dt + timedelta(seconds=server_expires_in)
            if server_expires_in is not None and server_expires_in > 0
            else None
        )
        local_exp_dt = (
            now_dt + timedelta(hours=float(local_ttl_hours))
            if local_ttl_hours is not None
            else None
        )
        candidates = [d for d in (server_exp_dt, local_exp_dt) if d is not None]
        effective_exp_dt = min(candidates) if candidates else None

        srv_ch = (
            str(
                auth_data.get("default_env")
                or auth_data.get("default_channel")
                or DEFAULT_KNOWLEDGE_CHANNEL
            )
            .strip()
            .lower()
        )
        chosen_ch: ChannelName
        if channel in ("staging", "production"):
            chosen_ch = channel
        elif srv_ch == "staging":
            chosen_ch = "staging"
        else:
            chosen_ch = "production"

        client_id = str(auth_data.get("client_id", "internal_dev")).strip() or "internal_dev"
        vis_raw = auth_data.get("allowed_visibilities") or ["public"]
        vis = tuple(str(v) for v in vis_raw) if isinstance(vis_raw, list) else ("public",)

        session = KnowledgeSession(
            server_url=target,
            username=clean_user,
            access_token=auth_data["access_token"],
            token_type=str(auth_data.get("token_type", "bearer")),
            role=str(auth_data.get("role", "reader")),
            client_id=client_id,
            allowed_visibilities=vis,
            default_channel=chosen_ch,
            issued_at_utc=format_utc_iso(now_dt),
            server_expires_in=server_expires_in,
            server_expires_at_utc=format_utc_iso(server_exp_dt) if server_exp_dt else None,
            persist_token=bool(persist_token),
            local_ttl_hours=float(local_ttl_hours) if local_ttl_hours is not None else None,
            local_expires_at_utc=format_utc_iso(local_exp_dt) if local_exp_dt else None,
            effective_expires_at_utc=format_utc_iso(effective_exp_dt) if effective_exp_dt else None,
        )

        with self._lock:
            self._default_server_url = target
            self._session = session
            if persist_token:
                save_persisted_session(self._store_path, session)
            else:
                delete_persisted_session(self._store_path)
            snapshot = session.to_snapshot(now=now_dt)

        self._emit_change(snapshot)
        return snapshot

    def update_retention_policy(
        self,
        *,
        persist_token: bool,
        local_ttl_hours: float | None,
    ) -> KnowledgeAuthSnapshot:
        """Update persistence / local TTL settings for the active session."""
        if local_ttl_hours is not None and local_ttl_hours <= 0:
            raise KnowledgeAuthError(
                "The local expiry must be greater than 0 hours.",
                code="KNOWLEDGE_INVALID_INPUT",
            )
        with self._lock:
            if self._session is None:
                return self.get_snapshot()
            updated = self._session.with_retention_policy(
                persist_token=persist_token,
                local_ttl_hours=local_ttl_hours,
            )
            self._session = updated
            if persist_token:
                save_persisted_session(self._store_path, updated)
            else:
                delete_persisted_session(self._store_path)
            snapshot = updated.to_snapshot()
        self._emit_change(snapshot)
        return snapshot

    def verify_session(self) -> dict[str, Any]:
        """Verify current Bearer token against GET /v1/auth/me."""
        token, snap = self.get_valid_token()
        url = f"{snap.server_url}/v1/auth/me"
        try:
            resp = self.perform_http(
                "GET",
                url,
                headers={"Authorization": f"Bearer {token}"},
            )
        except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
            raise KnowledgeAuthError(
                f"The session could not be verified at '{url}': {exc}",
                code="KNOWLEDGE_CONNECTION_ERROR",
            ) from exc

        if resp.status_code == 401:
            self.mark_expired("Token rejected by /v1/auth/me (401 Unauthorized).")
            raise KnowledgeAuthError(
                "The session has expired or was revoked on the server (401).",
                code="KNOWLEDGE_TOKEN_EXPIRED",
                status_code=401,
            )
        if resp.status_code >= 400:
            raise KnowledgeAuthError(
                f"HTTP error {resp.status_code} while verifying /v1/auth/me.",
                code="KNOWLEDGE_AUTH_ERROR",
                status_code=resp.status_code,
            )
        if not isinstance(resp.json_data, dict):
            raise KnowledgeAuthError(
                "Unexpected response from /v1/auth/me.",
                code="KNOWLEDGE_PROTOCOL_ERROR",
            )
        return resp.json_data

    def mark_expired(
        self,
        reason: str = "The Knowledge DB token has expired or was rejected (401).",
    ) -> KnowledgeAuthSnapshot:
        """Invalidate the active token due to expiration or 401 response."""
        with self._lock:
            if self._session is None:
                return self.get_snapshot()
            cur = self._session
            self._session = KnowledgeSession(
                server_url=cur.server_url,
                username=cur.username,
                access_token="",
                token_type=cur.token_type,
                role=cur.role,
                client_id=cur.client_id,
                allowed_visibilities=cur.allowed_visibilities,
                default_channel=cur.default_channel,
                issued_at_utc=cur.issued_at_utc,
                server_expires_in=cur.server_expires_in,
                server_expires_at_utc=cur.server_expires_at_utc,
                persist_token=cur.persist_token,
                local_ttl_hours=cur.local_ttl_hours,
                local_expires_at_utc=cur.local_expires_at_utc,
                effective_expires_at_utc=cur.effective_expires_at_utc,
                forced_expired=True,
                expired_reason=reason,
            )
            delete_persisted_session(self._store_path)
            snapshot = self._session.to_snapshot()
        self._emit_change(snapshot)
        return snapshot

    def logout(self, *, clear_persisted: bool = True) -> KnowledgeAuthSnapshot:
        """Clear session in memory and optionally remove persisted session file."""
        with self._lock:
            self._session = None
            if clear_persisted:
                delete_persisted_session(self._store_path)
            snapshot = self.get_snapshot()
        self._emit_change(snapshot)
        return snapshot
