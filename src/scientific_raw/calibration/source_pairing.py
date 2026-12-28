"""Which of a CAL and a DCP a session keeps when the user brings both.

A session holds a ``.cal`` or a DCP. The one exception is a ``.cal`` that does not carry its own
profile (a DCP+CAL export made before the profile was embedded) and the DCP it was made with.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

DcpRelation = Literal["companion", "included", "other"]
PairingOutcome = Literal["added", "companion", "replaced", "included"]


def dcp_relation(manifest_path: Path, profile_path: Path) -> DcpRelation:
    """How a DCP relates to a CAL: the file it needs, a copy of what it carries, or another profile."""
    if manifest_path.suffix.lower() == ".recipe":
        return "other"
    try:
        profile = json.loads(manifest_path.read_text(encoding="utf-8-sig"))["profile"]
        if profile["sha256"] != hashlib.sha256(profile_path.read_bytes()).hexdigest():
            return "other"
        return "included" if profile.get("embedded_dcp_base64") else "companion"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "other"


def _drop_profile(session: Any) -> None:
    session.profile_path = None
    if session.params.color_source == "dcp":
        session.params.color_source = "auto"


def _drop_manifest(session: Any) -> None:
    session.manifest_path = None
    session.cal_discovery = None
    if session.params.color_source == "cal":
        session.params.color_source = "auto"
    if session.params.lens_id == "cal":  # that lens was read from the CAL
        session.params.lens_id = ""


def add_manifest(session: Any, path: Path) -> PairingOutcome:
    """Load a CAL chosen by the user; a DCP that is not the file it needs leaves."""
    outcome: PairingOutcome = "added"
    if session.profile_path is not None:
        if dcp_relation(path, session.profile_path) == "companion":
            outcome = "companion"
        else:
            _drop_profile(session)
            outcome = "replaced"
    session.manifest_path = path
    return outcome


def add_profile(session: Any, path: Path) -> PairingOutcome:
    """Load a DCP chosen by the user; a CAL it does not belong to leaves.

    ``included`` means the loaded CAL already carries this very profile, so nothing changes.
    """
    outcome: PairingOutcome = "added"
    if session.manifest_path is not None:
        relation = dcp_relation(session.manifest_path, path)
        if relation == "included":
            return "included"
        if relation == "companion":
            outcome = "companion"
        else:
            _drop_manifest(session)
            outcome = "replaced"
    session.profile_path = path
    return outcome


def accept_discovered_cal(session: Any, discovery: dict[str, Any] | None) -> Path | None:
    """The CAL found beside a RAW, unless a DCP the user loaded is using its place.

    A skipped CAL is recorded in ``discovery``; the user's DCP wins over a file they did not pick.
    """
    if not discovery or not discovery.get("path"):
        return None
    path = Path(discovery["path"])
    if session.profile_path is not None:
        relation = dcp_relation(path, session.profile_path)
        if relation == "other":
            discovery.update(status="skipped", validation="not_applied")
            return None
        if relation == "included":
            _drop_profile(session)
    return path
