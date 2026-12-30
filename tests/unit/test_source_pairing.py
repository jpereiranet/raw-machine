"""A session holds a CAL or a DCP, except for a CAL that needs the DCP it was made with."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from scientific_raw.calibration.source_pairing import (
    accept_discovered_cal,
    add_manifest,
    add_profile,
)


def _files(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    own, other = tmp_path / "own.dcp", tmp_path / "other.dcp"
    own.write_bytes(b"own profile")
    other.write_bytes(b"other profile")
    sha = hashlib.sha256(own.read_bytes()).hexdigest()
    complete, needs_file = tmp_path / "complete.cal", tmp_path / "needs_file.cal"
    needs_file.write_text(json.dumps({"profile": {"sha256": sha}}), encoding="utf-8")
    complete.write_text(
        json.dumps(
            {
                "profile": {
                    "sha256": sha,
                    "embedded_dcp_base64": base64.b64encode(own.read_bytes()).decode(),
                }
            }
        ),
        encoding="utf-8",
    )
    return complete, needs_file, own, other


def _session(
    manifest: Path | None = None, profile: Path | None = None, source: str = "auto", lens: str = ""
):
    return SimpleNamespace(
        manifest_path=manifest,
        profile_path=profile,
        cal_discovery=None,
        params=SimpleNamespace(color_source=source, lens_id=lens),
    )


def test_a_complete_cal_and_a_dcp_never_stay_together(tmp_path: Path) -> None:
    complete, _, own, other = _files(tmp_path)

    session = _session(complete)
    assert add_profile(session, own) == "included"
    assert (session.manifest_path, session.profile_path) == (complete, None)

    session = _session(complete, source="cal", lens="cal")
    assert add_profile(session, other) == "replaced"
    assert (session.manifest_path, session.profile_path) == (None, other)
    assert (session.params.color_source, session.params.lens_id) == ("auto", "")

    session = _session(profile=other, source="dcp")
    assert add_manifest(session, complete) == "replaced"
    assert (session.manifest_path, session.profile_path, session.params.color_source) == (
        complete,
        None,
        "auto",
    )


def test_a_cal_without_its_profile_keeps_only_that_dcp(tmp_path: Path) -> None:
    _, needs_file, own, other = _files(tmp_path)

    session = _session(needs_file)
    assert add_profile(session, own) == "companion"
    assert (session.manifest_path, session.profile_path) == (needs_file, own)

    session = _session(needs_file)
    assert add_profile(session, other) == "replaced"
    assert session.manifest_path is None


def test_a_cal_found_beside_the_raw_does_not_take_the_place_of_a_loaded_dcp(tmp_path: Path) -> None:
    complete, needs_file, own, other = _files(tmp_path)

    def found(path: Path) -> dict:
        return {"status": "found", "path": str(path), "validation": "pending"}

    discovery = found(complete)
    session = _session(profile=other)
    assert accept_discovered_cal(session, discovery) is None
    assert (discovery["status"], session.profile_path) == ("skipped", other)

    session = _session(profile=own)
    assert accept_discovered_cal(session, found(complete)) == complete
    assert session.profile_path is None

    session = _session(profile=own)
    assert accept_discovered_cal(session, found(needs_file)) == needs_file
    assert session.profile_path == own
