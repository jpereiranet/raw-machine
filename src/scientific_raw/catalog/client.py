"""Cache-first client of the camera-profile API, shared by every catalogue lookup.

Cached responses are encrypted for the current Windows user (DPAPI); on other systems they are stored
as plain JSON, and plain files written earlier are still read.

Order: a valid cached response, then the service, then an error. A cached response does not expire:
it is replaced only when an update is requested. Offline mode never opens a connection. Only the
camera make and model and the catalogue lens id are sent.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scientific_raw.catalog import protection

DEFAULT_URL = "https://c-profiles.labs.jpereira.net"
URL_VARIABLE = "SCIENTIFIC_RAW_PROFILES_URL"
CACHE_VARIABLE = "SCIENTIFIC_RAW_PROFILES_CACHE"
OFFLINE_VARIABLE = "SCIENTIFIC_RAW_PROFILES_OFFLINE"
CONTRACT = "camera-profile-bundle/0.2"
LENS_CONTRACT = "camera-lens-calibration/0.2"
CAMERA_PATH = "/v1/characterizations"
_MAX_BYTES = 32 * 1024 * 1024

_offline: bool | None = None
_ENCRYPTED = b"SRDPAPI1"


class CatalogUnavailable(Exception):
    """The reason code is the exception message."""


@dataclass(frozen=True, slots=True)
class CatalogDocument:
    document: dict[str, Any]
    origin: str  # "cache" or "network"
    downloaded_at: str  # ISO 8601, UTC


def set_offline(value: bool | None) -> None:
    """Forbid connections for this process; ``None`` returns to the environment setting."""
    global _offline
    _offline = value


def is_offline() -> bool:
    if _offline is not None:
        return _offline
    return os.environ.get(OFFLINE_VARIABLE, "").strip().lower() in ("1", "true", "yes")


def cache_directory() -> Path:
    configured = os.environ.get(CACHE_VARIABLE)
    return (
        Path(configured)
        if configured
        else Path.home() / ".cache" / "scientific_raw" / "camera_profiles"
    )


def _url(path: str, query: dict[str, str], base_url: str | None) -> str:
    base = (base_url or os.environ.get(URL_VARIABLE) or DEFAULT_URL).rstrip("/")
    if urllib.parse.urlsplit(base).scheme not in ("http", "https"):
        raise CatalogUnavailable("CATALOG_URL_INVALID")
    return f"{base}{path}?{urllib.parse.urlencode(query)}"


def _cache_path(url: str, cache_dir: Path | None) -> Path:
    return (cache_dir or cache_directory()) / f"{hashlib.sha256(url.encode()).hexdigest()}.json"


def _parse(payload: bytes, contract: str) -> dict[str, Any]:
    document = json.loads(payload.decode("utf-8"))
    if not isinstance(document, dict) or document.get("contract") != contract:
        raise CatalogUnavailable("CATALOG_CONTRACT_UNSUPPORTED")
    return document


def _timestamp(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds")


def _cached(path: Path, contract: str) -> CatalogDocument | None:
    try:
        payload = path.read_bytes()
        if payload.startswith(_ENCRYPTED):
            payload = protection.unprotect(payload[len(_ENCRYPTED) :])
        document = _parse(payload, contract)
        return CatalogDocument(document, "cache", _timestamp(path.stat().st_mtime))
    except (OSError, ValueError, CatalogUnavailable):
        return None


def _store(path: Path, payload: bytes) -> None:
    """Best effort: a read-only cache must not stop the development."""
    try:
        if protection.available():
            payload = _ENCRYPTED + protection.protect(payload)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            stream.write(payload)
        os.replace(stream.name, path)
    except OSError:
        pass


def fetch(
    path: str,
    query: dict[str, str],
    contract: str,
    *,
    base_url: str | None = None,
    cache_dir: Path | None = None,
    timeout: float = 30.0,
    refresh: bool = False,
) -> CatalogDocument:
    """One catalogue response. ``refresh`` asks the service again; a failure keeps the cached copy."""
    url = _url(path, query, base_url)
    cache = _cache_path(url, cache_dir)
    if not refresh:
        found = _cached(cache, contract)
        if found is not None:
            return found
    if is_offline():
        raise CatalogUnavailable("CATALOG_OFFLINE" if refresh else "CATALOG_OFFLINE_NOT_CACHED")
    try:
        request = urllib.request.Request(
            url, headers={"Accept": "application/json", "User-Agent": "scientific-raw"}
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - scheme checked
            payload = response.read(_MAX_BYTES + 1)
        if len(payload) > _MAX_BYTES:
            raise CatalogUnavailable("CATALOG_RESPONSE_TOO_LARGE")
        document = _parse(payload, contract)
    except urllib.error.HTTPError as exc:
        reason = "CATALOG_NOT_FOUND" if exc.code == 404 else "CATALOG_UNREACHABLE"
        raise CatalogUnavailable(reason) from exc
    except (OSError, ValueError) as exc:
        raise CatalogUnavailable("CATALOG_UNREACHABLE") from exc
    _store(cache, payload)
    return CatalogDocument(document, "network", _timestamp(datetime.now(UTC).timestamp()))


def camera_query(make: str, model: str) -> dict[str, str]:
    return {"manufacturer": make, "model": model}


def camera_status(
    make: str, model: str, *, base_url: str | None = None, cache_dir: Path | None = None
) -> dict[str, Any]:
    """What is already downloaded for a camera. Never opens a connection."""
    found = _cached(
        _cache_path(_url(CAMERA_PATH, camera_query(make, model), base_url), cache_dir), CONTRACT
    )
    return {
        "cached": found is not None,
        "downloaded_at": found.downloaded_at if found else None,
        "offline": is_offline(),
    }


def update_camera(
    make: str,
    model: str,
    *,
    lens_id: str | None = None,
    base_url: str | None = None,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Download the camera data again, with every lens already downloaded for it and ``lens_id``."""
    if lens_id in ("cal", "manual"):
        lens_id = None
    query = camera_query(make, model)
    options: dict[str, Any] = {"base_url": base_url, "cache_dir": cache_dir}
    camera = fetch(CAMERA_PATH, query, CONTRACT, refresh=True, **options)
    wanted = [lens_id] if lens_id else []
    for lens in camera.document.get("lens", {}).get("lenses", ()):
        path = f"{CAMERA_PATH}/lenses/{lens['id']}"
        if lens["id"] != lens_id and _cache_path(_url(path, query, base_url), cache_dir).is_file():
            wanted.append(lens["id"])
    for identifier in wanted:
        fetch(f"{CAMERA_PATH}/lenses/{identifier}", query, LENS_CONTRACT, refresh=True, **options)
    return {"downloaded_at": camera.downloaded_at, "lenses_updated": len(wanted)}
