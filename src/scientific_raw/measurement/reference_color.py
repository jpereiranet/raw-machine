"""Read and compare patch references without assuming ordering or illuminants."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from colour.difference import delta_E_CIE2000

from scientific_raw.color import D50_WHITE_XYZ
from scientific_raw.measurement.cgats import CgatsTable


@dataclass(frozen=True)
class LabReference:
    labs: dict[str, np.ndarray]
    white_xyz: np.ndarray
    description: str


def _patch_id(ident: str, chart_id: str) -> str | None:
    ident = ident.strip()
    if re.fullmatch(r"sample-\d{3,}", ident):
        return ident
    # Classic's explicit row/column coordinates: A1..D6; no numeric ordering assumption.
    match = re.fullmatch(r"([A-Da-d])0?([1-6])", ident) if chart_id == "classic" else None
    if match:
        row, col = ord(match.group(1).upper()) - ord("A"), int(match.group(2)) - 1
        return f"sample-{row * 6 + col + 1:03d}"
    return None


def _make_labs(rows: list[tuple[str, object]], chart_id: str) -> dict[str, np.ndarray]:
    labs: dict[str, np.ndarray] = {}
    for ident, value in rows:
        key = _patch_id(str(ident), chart_id)
        if key is None or value is None:
            continue
        try:
            lab = np.asarray(value, dtype=np.float64)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Lab de referencia inválido para {ident}") from exc
        if lab.shape != (3,) or not np.isfinite(lab).all():
            raise ValueError(f"Lab de referencia inválido para {ident}")
        if key in labs:
            raise ValueError(f"Identificadores de referencia duplicados para {key}")
        labs[key] = lab
    if not labs:
        raise ValueError("No hay identificadores de parche asociables a la carta")
    return labs


def manifest_reference(path: Path, chart_id: str) -> LabReference:
    if path.stat().st_size > 16_000_000:
        raise ValueError("Manifiesto demasiado grande")
    target = json.loads(path.read_text(encoding="utf-8-sig")).get("reference_target", {})
    if target.get("catalog_card_id") != chart_id:
        raise ValueError("La carta seleccionada no corresponde a la referencia JSON")
    if target.get("illuminant") != "D50" or target.get("observer") != "CIE_1931_2":
        raise ValueError("La referencia JSON requiere iluminante D50 y observador CIE 1931 de 2°")
    white = np.asarray(target.get("white_point"), dtype=np.float64)
    if white.shape != (3,) or not np.isfinite(white).all() or np.any(white <= 0):
        raise ValueError("Blanco de referencia JSON no disponible")
    patches = target.get("patches")
    if not isinstance(patches, list):
        raise ValueError("Parches de referencia ausentes")
    labs = _make_labs([(p.get("patch_id", ""), p.get("lab")) for p in patches], chart_id)
    return LabReference(labs, white, "JSON: Lab D50, observador 2°")


def cgats_reference(table: CgatsTable, chart_id: str, *, numeric_sample_ids: bool = False) -> LabReference:
    headers: dict[str, list[str]] = {}
    for header in table.headers:
        if len(header) >= 2:
            headers.setdefault(header[0].upper(), []).append(" ".join(header[1:]).strip().upper())
    illum = headers.get("ILLUMINATION_NAME", [])
    observer = headers.get("OBSERVER_ANGLE", [])
    if not illum or set(illum) != {"D50"} or not observer or set(observer) != {"2"}:
        raise ValueError("El CGATS debe declarar ILLUMINATION_NAME D50 y OBSERVER_ANGLE 2")
    if not {"LAB_L", "LAB_A", "LAB_B"}.issubset(table.fields):
        raise ValueError("El CGATS no contiene LAB_L, LAB_A y LAB_B")
    rows = []
    for row in table.rows:
        name = row.get("SAMPLE_NAME", "")
        sample_id = row.get("SAMPLE_ID", "")
        name_id, direct_id = _patch_id(name, chart_id), _patch_id(sample_id, chart_id)
        if direct_id is None and numeric_sample_ids and re.fullmatch(r"[1-9]\d*", sample_id):
            direct_id = f"sample-{int(sample_id):03d}"
        if name_id is not None and direct_id is not None and name_id != direct_id:
            raise ValueError("SAMPLE_NAME y SAMPLE_ID identifican parches diferentes")
        ident = name if name_id else (direct_id or sample_id)
        rows.append((ident, [row["LAB_L"], row["LAB_A"], row["LAB_B"]]))
    mapping = "; IDs numéricos asociados por selección explícita" if numeric_sample_ids else ""
    return LabReference(_make_labs(rows, chart_id), D50_WHITE_XYZ.copy(),
                        "CGATS: Lab D50, observador 2°; blanco D50 del evaluador" + mapping)


def xyz_to_lab(xyz: np.ndarray, white: np.ndarray) -> np.ndarray:
    xyz = np.asarray(xyz, dtype=np.float64)
    white = np.asarray(white, dtype=np.float64)
    if any(v.shape != (3,) or not np.isfinite(v).all() for v in (xyz, white)) or np.any(white <= 0):
        raise ValueError("Datos de color no válidos")
    t = xyz / white
    d = 6 / 29
    f = np.where(t > d**3, np.cbrt(t), t / (3*d**2) + 4/29)
    return np.array([116*f[1]-16, 500*(f[0]-f[1]), 200*(f[1]-f[2])])


def delta_e_for_xyz(xyz: np.ndarray, reference_lab: np.ndarray, white: np.ndarray) -> float:
    reference_lab = np.asarray(reference_lab, dtype=np.float64)
    if reference_lab.shape != (3,) or not np.isfinite(reference_lab).all():
        raise ValueError("Lab de referencia no válido")
    return float(delta_E_CIE2000(xyz_to_lab(xyz, white), reference_lab))
