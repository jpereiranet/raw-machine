"""Local persistent storage for Metron CSK Knowledge DB Bearer sessions."""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path

from scientific_raw.auth.schemas import KnowledgeSession

AUTH_FILE_ENV_VAR = "SCIENTIFIC_RAW_AUTH_FILE"


def default_auth_store_path() -> Path:
    """Resolve per-user session file path outside the repository tree."""
    env_override = os.environ.get(AUTH_FILE_ENV_VAR)
    if env_override and env_override.strip():
        return Path(env_override.strip()).expanduser()
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data and local_app_data.strip():
            return Path(local_app_data) / "scientific_raw" / "knowledge_auth.json"
        return Path.home() / ".scientific_raw" / "knowledge_auth.json"
    return Path.home() / ".config" / "scientific_raw" / "knowledge_auth.json"


def save_persisted_session(path: Path, session: KnowledgeSession) -> Path:
    """Atomically persist session JSON (token + expiry metadata, never raw passwords)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(".tmp")
    payload = json.dumps(session.to_storage_dict(), indent=2, ensure_ascii=False) + "\n"
    tmp_path.write_text(payload, encoding="utf-8")
    tmp_path.replace(target)
    if os.name != "nt":
        with contextlib.suppress(OSError):
            os.chmod(target, 0o600)
    return target


def load_persisted_session(path: Path) -> KnowledgeSession | None:
    """Load persisted KnowledgeSession if present and structurally valid."""
    target = Path(path)
    if not target.is_file():
        return None
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    return KnowledgeSession.from_storage_dict(raw)


def delete_persisted_session(path: Path) -> None:
    """Delete any persisted token file cleanly."""
    with contextlib.suppress(OSError):
        Path(path).unlink(missing_ok=True)
