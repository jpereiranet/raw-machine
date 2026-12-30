"""Read an explicitly supplied chart catalogue without executing its contents."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Chart:
    id: str
    label: str
    revision: int
    analyses: tuple[str, ...]
    sample_pattern: dict
    aspect_ratio: float | None = None
    rotation_allowed: bool = False
    fixed_aspect_ratio: bool = False
    neutral_sequence: tuple[str, ...] = ()


@dataclass(frozen=True)
class Catalog:
    version: int
    sha256: str
    charts: tuple[Chart, ...]


def neutral_patch_ids(chart: Chart, patch_ids: tuple[str, ...]) -> tuple[str, ...]:
    """Use explicit sequence, or all samples of explicitly grayscale-only cards."""
    if chart.neutral_sequence:
        return chart.neutral_sequence
    # These three catalog entries describe only the grayscale section, not a
    # complete color target. This does not imply the samples are perfectly neutral.
    if chart.id in {"gs", "it8_gs", "sg_grayscale"} and "oecf" in chart.analyses:
        return patch_ids
    return ()


def load_catalog(path: Path) -> Catalog:
    """Load only entries eligible for colour or OECF analysis."""
    if path.stat().st_size > 4_000_000:
        raise ValueError("The catalog exceeds the size limit")
    data = path.read_bytes()
    if len(data) > 4_000_000:
        raise ValueError("The catalog exceeds the size limit")
    document = json.loads(data.decode("utf-8-sig"))
    if not isinstance(document, dict) or not isinstance(document.get("version"), int):
        raise ValueError("Invalid catalog version")
    cards = document.get("cards")
    if not isinstance(cards, list):
        raise ValueError("Missing chart list")
    charts = []
    seen = set()
    for card in cards:
        if not isinstance(card, dict):
            raise ValueError("Invalid chart entry")
        analyses = card.get("eligible_analyses", [])
        if not isinstance(analyses, list) or not all(isinstance(a, str) for a in analyses):
            raise ValueError("Invalid chart analyses")
        if not {a.lower() for a in analyses}.intersection({"delta_e", "oecf"}):
            continue
        ident, label, revision = card.get("id"), card.get("label"), card.get("revision")
        if (
            not isinstance(ident, str)
            or not ident
            or not isinstance(label, str)
            or not isinstance(revision, int)
        ):
            raise ValueError("Invalid chart identity")
        if ident in seen:
            raise ValueError("Duplicate chart ID")
        seen.add(ident)
        pattern = card.get("sample_pattern", {})
        if not isinstance(pattern, dict):
            raise ValueError("Invalid chart pattern")
        roi = card.get("roi", {})
        if not isinstance(roi, dict) or not isinstance(roi.get("restrictions", {}), dict):
            raise ValueError("Invalid ROI constraints")
        ratio = roi.get("aspect_ratio")
        if ratio is not None and (
            isinstance(ratio, bool) or not isinstance(ratio, (float, int)) or not 0 < ratio < 1000
        ):
            raise ValueError("Invalid chart aspect ratio")
        rotation = roi.get("rotation_allowed", False)
        fixed = roi.get("restrictions", {}).get("fixed_aspect_ratio", False)
        if type(rotation) is not bool or type(fixed) is not bool or (fixed and ratio is None):
            raise ValueError("Invalid ROI constraints")
        neutral = card.get("neutral_sequence", [])
        if (
            not isinstance(neutral, list)
            or not all(isinstance(p, str) and p for p in neutral)
            or len(set(neutral)) != len(neutral)
        ):
            raise ValueError("Invalid neutral sequence")
        charts.append(
            Chart(
                ident,
                label,
                revision,
                tuple(analyses),
                pattern,
                ratio,
                rotation,
                fixed,
                tuple(neutral),
            )
        )
    return Catalog(document["version"], hashlib.sha256(data).hexdigest(), tuple(charts))
