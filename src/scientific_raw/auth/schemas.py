"""Typed schemas for Metron CSK Knowledge DB sessions and retention policies."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

DEFAULT_KNOWLEDGE_SERVER_URL = "https://csk.labs.jpereira.net"
DEFAULT_KNOWLEDGE_CHANNEL: ChannelName = "production"

ChannelName = Literal["staging", "production"]
AuthStatusKind = Literal["unauthenticated", "authenticated", "expired"]


def _utcnow() -> datetime:
    return datetime.now(UTC)


def parse_utc_iso(value: str | None) -> datetime | None:
    """Parse an ISO-8601 UTC timestamp string safely."""
    if not value:
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def format_utc_iso(dt: datetime) -> str:
    """Format a timezone-aware datetime as canonical ISO-8601 UTC string."""
    return dt.astimezone(UTC).replace(microsecond=0).isoformat()


def normalize_server_url(url: str | None) -> str:
    """Normalize base URL for the Knowledge DB API + MCP server."""
    raw = (url or DEFAULT_KNOWLEDGE_SERVER_URL).strip()
    if not raw:
        return DEFAULT_KNOWLEDGE_SERVER_URL
    return raw.rstrip("/")


@dataclass(frozen=True, slots=True)
class KnowledgeSession:
    """Authenticated Knowledge DB session including token and dual expiration metadata."""

    server_url: str
    username: str
    access_token: str = field(repr=False)
    token_type: str = "bearer"
    role: str = "reader"
    client_id: str = "internal_dev"
    allowed_visibilities: tuple[str, ...] = ("public",)
    default_channel: ChannelName = DEFAULT_KNOWLEDGE_CHANNEL
    issued_at_utc: str = ""
    server_expires_in: int | None = None
    server_expires_at_utc: str | None = None
    persist_token: bool = True
    local_ttl_hours: float | None = None
    local_expires_at_utc: str | None = None
    effective_expires_at_utc: str | None = None
    forced_expired: bool = False
    expired_reason: str | None = None

    @property
    def token_preview(self) -> str:
        if len(self.access_token) <= 12:
            return "***"
        return f"{self.access_token[:12]}..."

    def effective_expiry_datetime(self) -> datetime | None:
        return parse_utc_iso(self.effective_expires_at_utc) or parse_utc_iso(
            self.server_expires_at_utc
        )

    def is_expired(self, *, now: datetime | None = None) -> bool:
        if self.forced_expired:
            return True
        if not self.access_token:
            return True
        exp = self.effective_expiry_datetime()
        if exp is None:
            return False
        ref = now or _utcnow()
        return ref >= exp

    def remaining_seconds(self, *, now: datetime | None = None) -> int | None:
        exp = self.effective_expiry_datetime()
        if exp is None:
            return None
        ref = now or _utcnow()
        return max(0, int((exp - ref).total_seconds()))

    def status(self, *, now: datetime | None = None) -> AuthStatusKind:
        if self.forced_expired:
            return "expired"
        if not self.access_token:
            return "unauthenticated"
        if self.is_expired(now=now):
            return "expired"
        return "authenticated"

    def with_retention_policy(
        self,
        *,
        persist_token: bool,
        local_ttl_hours: float | None,
    ) -> KnowledgeSession:
        """Return an updated copy applying a new local persistence / TTL policy."""
        issued_dt = parse_utc_iso(self.issued_at_utc) or _utcnow()
        server_exp_dt = parse_utc_iso(self.server_expires_at_utc)
        local_exp_dt: datetime | None = None
        if local_ttl_hours is not None and local_ttl_hours > 0:
            local_exp_dt = issued_dt + timedelta(hours=float(local_ttl_hours))

        candidates = [d for d in (server_exp_dt, local_exp_dt) if d is not None]
        effective_dt = min(candidates) if candidates else None
        return KnowledgeSession(
            server_url=self.server_url,
            username=self.username,
            access_token=self.access_token,
            token_type=self.token_type,
            role=self.role,
            client_id=self.client_id,
            allowed_visibilities=self.allowed_visibilities,
            default_channel=self.default_channel,
            issued_at_utc=format_utc_iso(issued_dt),
            server_expires_in=self.server_expires_in,
            server_expires_at_utc=format_utc_iso(server_exp_dt) if server_exp_dt else None,
            persist_token=bool(persist_token),
            local_ttl_hours=float(local_ttl_hours) if local_ttl_hours is not None else None,
            local_expires_at_utc=format_utc_iso(local_exp_dt) if local_exp_dt else None,
            effective_expires_at_utc=format_utc_iso(effective_dt) if effective_dt else None,
            forced_expired=self.forced_expired,
            expired_reason=self.expired_reason,
        )

    def to_snapshot(self, *, now: datetime | None = None) -> KnowledgeAuthSnapshot:
        cur_status = self.status(now=now)
        return KnowledgeAuthSnapshot(
            status=cur_status,
            authenticated=(cur_status == "authenticated"),
            server_url=self.server_url,
            mcp_url=f"{self.server_url}/mcp",
            username=self.username,
            role=self.role,
            client_id=self.client_id,
            allowed_visibilities=self.allowed_visibilities,
            default_channel=self.default_channel,
            issued_at_utc=self.issued_at_utc,
            server_expires_at_utc=self.server_expires_at_utc,
            local_ttl_hours=self.local_ttl_hours,
            local_expires_at_utc=self.local_expires_at_utc,
            effective_expires_at_utc=self.effective_expires_at_utc,
            remaining_seconds=self.remaining_seconds(now=now),
            persist_token=self.persist_token,
            token_preview=self.token_preview if cur_status == "authenticated" else None,
            expired_reason=self.expired_reason if cur_status == "expired" else None,
        )

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "server_url": self.server_url,
            "username": self.username,
            "access_token": self.access_token,
            "token_type": self.token_type,
            "role": self.role,
            "client_id": self.client_id,
            "allowed_visibilities": list(self.allowed_visibilities),
            "default_channel": self.default_channel,
            "issued_at_utc": self.issued_at_utc,
            "server_expires_in": self.server_expires_in,
            "server_expires_at_utc": self.server_expires_at_utc,
            "persist_token": self.persist_token,
            "local_ttl_hours": self.local_ttl_hours,
            "local_expires_at_utc": self.local_expires_at_utc,
            "effective_expires_at_utc": self.effective_expires_at_utc,
        }

    @classmethod
    def from_storage_dict(cls, data: dict[str, Any]) -> KnowledgeSession | None:
        token = data.get("access_token")
        username = data.get("username")
        if not isinstance(token, str) or not token.strip():
            return None
        if not isinstance(username, str) or not username.strip():
            return None
        ch_raw = str(data.get("default_channel", DEFAULT_KNOWLEDGE_CHANNEL)).strip().lower()
        channel: ChannelName = "production" if ch_raw == "production" else "staging"
        vis_raw = data.get("allowed_visibilities") or ["public"]
        vis = tuple(str(v) for v in vis_raw) if isinstance(vis_raw, list) else ("public",)
        ttl_raw = data.get("local_ttl_hours")
        local_ttl = float(ttl_raw) if isinstance(ttl_raw, (int, float)) else None
        exp_in_raw = data.get("server_expires_in")
        server_exp_in = int(exp_in_raw) if isinstance(exp_in_raw, int) else None
        raw_url = str(data.get("server_url", DEFAULT_KNOWLEDGE_SERVER_URL))
        normalized_url = normalize_server_url(raw_url)
        if normalized_url == "https://knowledge-mcp-api.labs.jpereira.net":
            return None
        return cls(
            server_url=normalized_url,
            username=username.strip(),
            access_token=token,
            token_type=str(data.get("token_type", "bearer")),
            role=str(data.get("role", "reader")),
            client_id=str(data.get("client_id", "internal_dev")),
            allowed_visibilities=vis,
            default_channel=channel,
            issued_at_utc=str(data.get("issued_at_utc", "")),
            server_expires_in=server_exp_in,
            server_expires_at_utc=(
                str(data["server_expires_at_utc"])
                if data.get("server_expires_at_utc")
                else None
            ),
            persist_token=bool(data.get("persist_token", True)),
            local_ttl_hours=local_ttl,
            local_expires_at_utc=(
                str(data["local_expires_at_utc"]) if data.get("local_expires_at_utc") else None
            ),
            effective_expires_at_utc=(
                str(data["effective_expires_at_utc"])
                if data.get("effective_expires_at_utc")
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class KnowledgeAuthSnapshot:
    """Public, token-free representation of Knowledge DB session status."""

    status: AuthStatusKind = "unauthenticated"
    authenticated: bool = False
    server_url: str = DEFAULT_KNOWLEDGE_SERVER_URL
    mcp_url: str = f"{DEFAULT_KNOWLEDGE_SERVER_URL}/mcp"
    username: str | None = None
    role: str | None = None
    client_id: str | None = None
    allowed_visibilities: tuple[str, ...] = ()
    default_channel: ChannelName = DEFAULT_KNOWLEDGE_CHANNEL
    issued_at_utc: str | None = None
    server_expires_at_utc: str | None = None
    local_ttl_hours: float | None = None
    local_expires_at_utc: str | None = None
    effective_expires_at_utc: str | None = None
    remaining_seconds: int | None = None
    persist_token: bool = True
    token_preview: str | None = None
    expired_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "authenticated": self.authenticated,
            "server_url": self.server_url,
            "mcp_url": self.mcp_url,
            "username": self.username,
            "role": self.role,
            "client_id": self.client_id,
            "allowed_visibilities": list(self.allowed_visibilities),
            "default_channel": self.default_channel,
            "issued_at_utc": self.issued_at_utc,
            "server_expires_at_utc": self.server_expires_at_utc,
            "local_ttl_hours": self.local_ttl_hours,
            "local_expires_at_utc": self.local_expires_at_utc,
            "effective_expires_at_utc": self.effective_expires_at_utc,
            "remaining_seconds": self.remaining_seconds,
            "persist_token": self.persist_token,
            "token_preview": self.token_preview,
            "expired_reason": self.expired_reason,
        }
