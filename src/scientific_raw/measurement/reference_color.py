"""Read and compare patch references without assuming ordering or illuminants."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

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


def _hue_degrees(a: float, b: float) -> float:
    if a == 0.0 and b == 0.0:
        return 0.0
    return math.degrees(math.atan2(b, a)) % 360.0


def ciede2000(measured_lab: np.ndarray, reference_lab: np.ndarray) -> float:
    """Compute CIEDE2000 colour difference (kL=kC=kH=1) in float64.

    Pure-Python implementation of Sharma, Wu & Dalal (2005) adapted from
    imageqa_evo (analysis/color/delta_e.py) to avoid importing colour-science.
    """
    l1, a1_in, b1 = float(measured_lab[0]), float(measured_lab[1]), float(measured_lab[2])
    l2, a2_in, b2 = float(reference_lab[0]), float(reference_lab[1]), float(reference_lab[2])
    c1 = math.hypot(a1_in, b1)
    c2 = math.hypot(a2_in, b2)
    mean_c = 0.5 * (c1 + c2)
    mean_c7 = mean_c**7
    g = 0.5 * (1.0 - math.sqrt(mean_c7 / (mean_c7 + 25.0**7)))
    a1 = (1.0 + g) * a1_in
    a2 = (1.0 + g) * a2_in
    c1_prime = math.hypot(a1, b1)
    c2_prime = math.hypot(a2, b2)
    h1 = _hue_degrees(a1, b1)
    h2 = _hue_degrees(a2, b2)
    delta_l = l2 - l1
    delta_c = c2_prime - c1_prime
    delta_hue = h2 - h1
    if c1_prime * c2_prime == 0.0:
        delta_hue = 0.0
    elif delta_hue > 180.0:
        delta_hue -= 360.0
    elif delta_hue < -180.0:
        delta_hue += 360.0
    delta_h = 2.0 * math.sqrt(c1_prime * c2_prime) * math.sin(math.radians(0.5 * delta_hue))
    mean_l = 0.5 * (l1 + l2)
    mean_c_prime = 0.5 * (c1_prime + c2_prime)
    if c1_prime * c2_prime == 0.0:
        mean_hue = h1 + h2
    elif abs(h1 - h2) <= 180.0:
        mean_hue = 0.5 * (h1 + h2)
    elif h1 + h2 < 360.0:
        mean_hue = 0.5 * (h1 + h2 + 360.0)
    else:
        mean_hue = 0.5 * (h1 + h2 - 360.0)
    t = (
        1.0
        - 0.17 * math.cos(math.radians(mean_hue - 30.0))
        + 0.24 * math.cos(math.radians(2.0 * mean_hue))
        + 0.32 * math.cos(math.radians(3.0 * mean_hue + 6.0))
        - 0.20 * math.cos(math.radians(4.0 * mean_hue - 63.0))
    )
    delta_theta = 30.0 * math.exp(-(((mean_hue - 275.0) / 25.0) ** 2))
    mean_c_prime7 = mean_c_prime**7
    r_c = 2.0 * math.sqrt(mean_c_prime7 / (mean_c_prime7 + 25.0**7))
    s_l = 1.0 + (0.015 * (mean_l - 50.0) ** 2) / math.sqrt(20.0 + (mean_l - 50.0) ** 2)
    s_c = 1.0 + 0.045 * mean_c_prime
    s_h = 1.0 + 0.015 * mean_c_prime * t
    r_t = -math.sin(math.radians(2.0 * delta_theta)) * r_c
    lightness_term = delta_l / s_l
    chroma_term = delta_c / s_c
    hue_term = delta_h / s_h
    delta_e_sq = (
        lightness_term**2
        + chroma_term**2
        + hue_term**2
        + r_t * chroma_term * hue_term
    )
    return math.sqrt(max(0.0, delta_e_sq))


def delta_e_for_xyz(xyz: np.ndarray, reference_lab: np.ndarray, white: np.ndarray) -> float:
    reference_lab = np.asarray(reference_lab, dtype=np.float64)
    if reference_lab.shape != (3,) or not np.isfinite(reference_lab).all():
        raise ValueError("Lab de referencia no válido")
    return float(ciede2000(xyz_to_lab(xyz, white), reference_lab))
