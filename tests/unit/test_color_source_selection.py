"""Choice of the color source between CAL, DCP and the camera database (ADR-008)."""

import hashlib
import json
from pathlib import Path

import pytest
from test_catalog_color import _dcp, _row

from scientific_raw.catalog import client
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.core.metadata import SensorMetadata
from scientific_raw.provenance.develop_recipe import create_recipe, read_recipe, write_recipe
from scientific_raw.workflows.pipeline import _resolve_profile_inputs, session_color_source

MANIFEST = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
SENSOR = SensorMetadata(camera_make="Make", camera_model="Model")


@pytest.fixture
def downloaded(tmp_path, monkeypatch):
    """Camera data already in the cache; nothing may connect."""
    monkeypatch.setenv(client.CACHE_VARIABLE, str(tmp_path / "cache"))
    monkeypatch.setenv(client.OFFLINE_VARIABLE, "1")
    document = {"contract": client.CONTRACT, "development": {"color_profiles": [_row()]}}
    url = client._url(client.CAMERA_PATH, client.camera_query("Make", "Model"), None)
    path = client._cache_path(url, None)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(document), encoding="utf-8")


def _resolve(**options):
    options.setdefault("sensor", SENSOR)
    return _resolve_profile_inputs(
        options.pop("manifest", None), options.pop("dcp", None), **options
    )


def test_database_color_without_files_needs_a_choice_in_strict_mode(downloaded):
    assert _resolve()[2] is None
    for options in ({"mode": "standard"}, {"mode": "strict", "color_source": "catalog"}):
        _, _, profile, resolution = _resolve(**options)
        assert profile.payload_source == "catalog" and resolution.profile_source == "catalog"
    session = {"manifest_path": None, "profile_path": None, "make": "Make", "model": "Model"}
    assert session_color_source("auto", mode="strict", **session) == "none"
    assert session_color_source("auto", mode="standard", **session) == "catalog"
    assert session_color_source("auto", mode="standard", **{**session, "model": "Other"}) == "none"


def test_each_source_can_be_chosen_while_the_cal_stays_loaded(downloaded, tmp_path):
    dcp = tmp_path / "other.dcp"
    dcp.write_bytes(_dcp())
    cal = _resolve(manifest=MANIFEST, color_source="cal", dcp=dcp)
    assert cal[3].profile_source == "manifest"
    ignored_checks = [c for c in cal[3].checks if c.id == "external_dcp_companion"]
    assert len(ignored_checks) == 1
    assert ignored_checks[0].status == "conditional"
    assert ignored_checks[0].reason.startswith("EXTERNAL_DCP_IGNORED_NOT_CAL_COMPANION:")

    # When external DCP matches the CAL's own embedded DCP, no ignored warning is emitted.
    embedded_b64 = json.loads(MANIFEST.read_text(encoding="utf-8"))["profile"][
        "embedded_dcp_base64"
    ]
    import base64

    own_dcp = tmp_path / "own.dcp"
    own_dcp.write_bytes(base64.b64decode(embedded_b64))
    cal_own = _resolve(manifest=MANIFEST, color_source="cal", dcp=own_dcp)
    assert not any(c.id == "external_dcp_companion" for c in cal_own[3].checks)

    for source, expected in (("dcp", "dcp_only"), ("catalog", "catalog")):
        manifest, sha, _, resolution = _resolve(manifest=MANIFEST, dcp=dcp, color_source=source)
        assert manifest is not None and resolution.profile_source == expected
        assert resolution.manifest_sha256 == sha
    for source in ("cal", "dcp"):
        with pytest.raises(ScientificRawError):
            _resolve(color_source=source)
    with pytest.raises(ScientificRawError, match="CATALOG_COLOR_NOT_DOWNLOADED"):
        _resolve(
            sensor=SensorMetadata(camera_make="Make", camera_model="Other"), color_source="catalog"
        )


@pytest.mark.parametrize("source", ["dcp", "catalog"])
def test_recipe_replays_its_color_source_without_cache(downloaded, tmp_path, monkeypatch, source):
    manifest_bytes = MANIFEST.read_bytes()
    snapshot = (
        {
            "camera": {"manufacturer": "Make", "model": "Model"},
            "color": {
                "contract": client.CONTRACT,
                "downloaded_at": "2026-12-24",
                "profile": _row(),
            },
        }
        if source == "catalog"
        else None
    )
    recipe = create_recipe(
        manifest_bytes,
        {"color_source": source},
        {},
        catalog_snapshot=snapshot,
        dcp_bytes=_dcp() if source == "dcp" else None,
    )
    path = tmp_path / "x.recipe"
    write_recipe(path, recipe)
    assert read_recipe(path)[0].parameters["color_source"] == source

    monkeypatch.setenv(client.CACHE_VARIABLE, str(tmp_path / "empty"))
    _, sha, profile, resolution = _resolve(manifest=path)
    assert sha == hashlib.sha256(manifest_bytes).hexdigest()
    assert resolution.profile_source == {"dcp": "dcp_only", "catalog": "catalog"}[source]
    if source == "catalog":
        with pytest.raises(ScientificRawError, match="another camera"):
            _resolve(manifest=path, sensor=SensorMetadata(camera_make="Make", camera_model="Other"))


def test_recipe_without_the_color_it_names_is_refused():
    with pytest.raises(ValueError):
        create_recipe(MANIFEST.read_bytes(), {"color_source": "catalog"}, {})


def test_cal_source_propagates_ignored_external_dcp_warning_to_develop_report(tmp_path):
    import numpy as np

    from scientific_raw.core.buffers import ImageBuffer, RawFrame
    from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
    from scientific_raw.core.metadata import Geometry, SignalDescriptor
    from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, remosaic_rgb_to_bayer
    from scientific_raw.workflows.pipeline import develop_frame_service

    manifest_data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    source_sha = manifest_data["source_capture"]["sha256"]
    other_dcp = tmp_path / "other.dcp"
    other_dcp.write_bytes(_dcp())

    cfa = remosaic_rgb_to_bayer(
        np.full((8, 8, 3), 0.4 * 3827.0, dtype=np.float64),
        BAYER_PATTERNS["GBRG"],
    )
    frame = RawFrame(
        buffer=ImageBuffer(
            data=cfa,
            descriptor=SignalDescriptor(
                domain=Domain.DECODED_CFA_DN,
                layout=Layout.BAYER,
                channels=("R", "G1", "G2", "B"),
                unit="DN",
                encoding="raw_native",
                white_balance_state=WhiteBalanceState.UNBALANCED,
                coordinate_system=CoordinateSystem.RAW_VISIBLE,
                geometry=Geometry(visible_size=(8, 8)),
                dtype="float64",
            ),
        ),
        sensor=SensorMetadata(
            camera_make="NIKON CORPORATION",
            camera_model="NIKON D90",
            cfa_pattern="GBRG",
            cfa_planes=("R", "G1", "G2", "B"),
            black_level_per_plane={"R": 0.0, "G1": 0.0, "G2": 0.0, "B": 0.0},
            white_level_per_plane={"R": 3827.0, "G1": 3827.0, "G2": 3827.0, "B": 3827.0},
        ),
        source_sha256=source_sha,
    )

    _, report, resolution = develop_frame_service(
        frame,
        "GBRG",
        output_path=tmp_path / "out.tif",
        manifest_path=MANIFEST,
        profile_path=other_dcp,
        color_source="cal",
        demosaicing="bilinear",
    )
    assert resolution.profile_source == "manifest"
    assert any(w.startswith("EXTERNAL_DCP_IGNORED_NOT_CAL_COMPANION:") for w in report.warnings)
