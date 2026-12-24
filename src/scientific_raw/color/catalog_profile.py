"""Color profile of the camera-profile database as a ``ProfileDefinition`` (ADR-008).

The catalogue gives the matrices of a generic profile of the camera model, not a calibration of
the unit. Anything that would have to be guessed is rejected with a ``CATALOG_COLOR_*`` reason.
"""

from __future__ import annotations

import base64
import json
import zlib
from typing import Any

import numpy as np

from scientific_raw.color.hue_sat_map import HueSatTable, make_table
from scientific_raw.color.illuminants import illuminant_cct
from scientific_raw.color.profile import (
    EvaluatorContext,
    Matrix3x3,
    ProfileDefinition,
    identity_3x3,
    is_identity_hue_sat_map,
)
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.provenance.hashing import sha256_hex

_MAX_TABLE_BYTES = 8 * 1024 * 1024
# The only camera calibration applied: the per-model values the Adobe converter writes.
_PER_MODEL_SOURCE = "adobe_dng"


def _reject(code: ErrorCode, reason: str, detail: str) -> ScientificRawError:
    return ScientificRawError(code, f"{reason}: {detail}", details={"reason": reason})


def _matrix(values: Any, name: str) -> Matrix3x3 | None:
    if values is None:
        return None
    flat = np.asarray(values, dtype=np.float64).ravel()
    if flat.size != 9 or not np.all(np.isfinite(flat)):
        raise _reject(
            ErrorCode.UNSUPPORTED_PROFILE_TAG,
            "CATALOG_COLOR_MATRIX_UNSUPPORTED",
            f"{name} no es una matriz 3x3 finita",
        )
    a, b, c, d, e, f, g, h, i = (float(v) for v in flat)
    return ((a, b, c), (d, e, f), (g, h, i))


def _content(profile: dict[str, Any]) -> str:
    """What two records must share to be the same color profile."""
    anchors = sorted(profile.get("anchors") or [], key=lambda a: a["anchor_ordinal"])
    return json.dumps(
        [
            [
                [
                    a.get(key)
                    for key in (
                        "anchor_ordinal",
                        "illuminant_code",
                        "color_matrix",
                        "forward_matrix",
                        "reduction_matrix",
                        "camera_calibration",
                    )
                ]
                for a in anchors
            ],
            profile.get("hue_sat_dims"),
            profile.get("hue_sat_1_sha256"),
            profile.get("hue_sat_2_sha256"),
        ],
        sort_keys=True,
        separators=(",", ":"),
    )


def select_color_profile(profiles: list[dict[str, Any]]) -> dict[str, Any]:
    """The single color profile of the camera; records with identical color data count once."""
    if not profiles:
        raise _reject(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            "CATALOG_COLOR_NOT_AVAILABLE",
            "la base de datos no tiene color para esta cámara",
        )
    if len({_content(p) for p in profiles}) > 1:
        raise _reject(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            "CATALOG_COLOR_AMBIGUOUS",
            f"hay {len(profiles)} perfiles de color distintos para esta cámara",
        )
    return profiles[0]


def _table(profile: dict[str, Any], entry: dict[str, Any]) -> HueSatTable | None:
    """One stored table, checked against its hash; ``None`` when it changes no color."""
    if not entry.get("data") or entry.get("dtype") != "float32" or entry.get("codec") != "zlib":
        raise _reject(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            "CATALOG_COLOR_TABLE_UNAVAILABLE",
            "el servicio no puede entregar una tabla HueSatMap del perfil",
        )
    try:
        decoder = zlib.decompressobj()
        raw = decoder.decompress(base64.b64decode(entry["data"], validate=True), _MAX_TABLE_BYTES)
        if decoder.unconsumed_tail or not decoder.eof:
            raise ValueError("truncated or oversized table")
        values = np.frombuffer(raw, dtype="<f4")
    except (ValueError, zlib.error) as exc:
        raise _reject(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD, "CATALOG_COLOR_TABLE_DAMAGED", str(exc)
        ) from exc
    if sha256_hex(raw) != entry.get("sha256"):
        raise _reject(
            ErrorCode.PROFILE_HASH_MISMATCH,
            "CATALOG_COLOR_TABLE_DAMAGED",
            "la tabla HueSatMap no coincide con su huella",
        )
    if is_identity_hue_sat_map(values):
        return None
    table = make_table(profile.get("hue_sat_dims"), values, 0)
    if table.val_divisions > 1:
        raise _reject(
            ErrorCode.UNSUPPORTED_PROFILE_TAG,
            "CATALOG_COLOR_TABLE_ENCODING_UNKNOWN",
            "la tabla depende de la luminosidad y la base de datos no guarda su codificación",
        )
    return table


def _tables(profile: dict[str, Any]) -> dict[int, HueSatTable]:
    declared = {slot: profile.get(f"hue_sat_{slot}_sha256") for slot in (1, 2)}
    declared = {slot: sha for slot, sha in declared.items() if sha}
    if not declared:
        return {}
    entries = {entry["slot"]: entry for entry in profile.get("hue_sat_maps") or []}
    if set(declared) - set(entries):
        raise _reject(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            "CATALOG_COLOR_TABLES_NOT_DOWNLOADED",
            "los datos descargados no incluyen las tablas HueSatMap; actualice los datos de cámara",
        )
    tables = {}
    for slot, sha in declared.items():
        if entries[slot].get("sha256") != sha:
            raise _reject(
                ErrorCode.PROFILE_HASH_MISMATCH,
                "CATALOG_COLOR_TABLE_DAMAGED",
                "la tabla entregada no es la del perfil",
            )
        table = _table(profile, entries[slot])
        if table is not None:
            tables[slot] = table
    if tables and set(tables) != set(declared):
        raise _reject(
            ErrorCode.UNSUPPORTED_PROFILE_TAG,
            "CATALOG_COLOR_TABLES_INCONSISTENT",
            "solo una de las dos tablas HueSatMap modifica el color",
        )
    return tables


def catalog_profile_definition(
    profile: dict[str, Any], *, camera_name: str | None = None
) -> tuple[ProfileDefinition, tuple[str, ...]]:
    """Convert one ``development.color_profiles`` row; returns the profile and its warnings."""
    anchors = {a["anchor_ordinal"]: a for a in profile.get("anchors") or []}
    if set(anchors) not in ({1}, {1, 2}):
        raise _reject(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            "CATALOG_COLOR_ANCHORS_UNSUPPORTED",
            f"anclas de color no admitidas: {sorted(anchors)}",
        )
    first, second = anchors[1], anchors.get(2)
    if any(a.get("reduction_matrix") for a in anchors.values()):
        raise _reject(
            ErrorCode.UNSUPPORTED_PROFILE_TAG,
            "CATALOG_COLOR_MATRIX_UNSUPPORTED",
            "ReductionMatrix no admitida",
        )
    color_1 = _matrix(first.get("color_matrix"), "ColorMatrix1")
    color_2 = _matrix(second.get("color_matrix"), "ColorMatrix2") if second else None
    if color_1 is None or (second is not None and color_2 is None):
        raise _reject(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            "CATALOG_COLOR_MATRIX_UNSUPPORTED",
            "falta una ColorMatrix",
        )
    if second is not None:
        temperatures = [illuminant_cct(a.get("illuminant_code")) for a in (first, second)]
        if temperatures[0] == temperatures[1]:
            raise _reject(
                ErrorCode.UNSUPPORTED_PROFILE_TAG,
                "CATALOG_COLOR_ILLUMINANT_UNSUPPORTED",
                "los dos iluminantes son iguales",
            )

    calibrations = [
        _matrix(a.get("camera_calibration"), "CameraCalibration") or identity_3x3()
        for a in anchors.values()
    ]
    if any(c != calibrations[0] for c in calibrations):
        raise _reject(
            ErrorCode.UNSUPPORTED_PROFILE_TAG,
            "CATALOG_COLOR_CALIBRATION_DIFFERS",
            "CameraCalibration cambia entre iluminantes",
        )
    calibration, calibration_source, warnings = calibrations[0], "catalog_default_identity", ()
    if calibration != identity_3x3():
        if profile.get("source_kind") == _PER_MODEL_SOURCE:
            calibration_source = "catalog_camera_calibration"
        else:
            # It was read from one unit's file and does not transfer to another unit.
            calibration = identity_3x3()
            warnings = ("CATALOG_COLOR_UNIT_CALIBRATION_IGNORED",)

    tables = _tables(profile)
    definition = ProfileDefinition(
        profile_name=f"Perfil de base de datos · {camera_name}"
        if camera_name
        else "Perfil de base de datos",
        calibration_illuminant_1=first.get("illuminant_code"),
        calibration_illuminant_2=second.get("illuminant_code") if second else None,
        color_matrix_1=color_1,
        forward_matrix_1=_matrix(first.get("forward_matrix"), "ForwardMatrix1"),
        color_matrix_2=color_2,
        forward_matrix_2=_matrix(second.get("forward_matrix"), "ForwardMatrix2")
        if second
        else None,
        evaluator_context=EvaluatorContext(
            camera_calibration=calibration, camera_calibration_source=calibration_source
        ),
        has_hue_sat_map=bool(tables),
        hue_sat_map_payload_present=bool(tables),
        hue_sat_map_1=tables.get(1),
        hue_sat_map_2=tables.get(2),
        has_look_table=bool(profile.get("look_table_sha256")),
        has_non_identity_tone_curve=bool(profile.get("tone_curve_sha256")),
        profile_sha256=sha256_hex(_content(profile).encode("utf-8")),
        payload_source="catalog",
    )
    return definition, warnings
