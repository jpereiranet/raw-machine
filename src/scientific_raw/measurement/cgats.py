"""Bounded CGATS table reader: retains original fields without interpreting units."""

from __future__ import annotations

import hashlib
import shlex
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CgatsTable:
    sha256: str
    fields: tuple[str, ...]
    rows: tuple[dict[str, str], ...]
    headers: tuple[tuple[str, ...], ...]


def read_cgats(path: Path) -> CgatsTable:
    """Read a single CGATS data table; do not infer scale or illuminant."""
    if path.stat().st_size > 8_000_000:
        raise ValueError("CGATS supera el límite de tamaño")
    data = path.read_bytes()
    if len(data) > 8_000_000:
        raise ValueError("CGATS supera el límite de tamaño")
    lines = data.decode("utf-8-sig").splitlines()
    fields: list[str] = []
    rows: list[dict[str, str]] = []
    headers: list[tuple[str, ...]] = []
    mode = "header"
    format_seen = False
    data_seen = False
    for line in lines:
        tokens = shlex.split(line, comments=True, posix=True)
        if not tokens:
            continue
        key = tokens[0].upper()
        if key == "BEGIN_DATA_FORMAT" and mode == "header" and not format_seen:
            mode = "format"
            format_seen = True
        elif key == "END_DATA_FORMAT" and mode == "format":
            mode = "header"
        elif key == "BEGIN_DATA" and mode == "header" and format_seen and not data_seen:
            mode = "data"
            data_seen = True
        elif key == "END_DATA" and mode == "data":
            mode = "done"
        elif mode == "format":
            fields.extend(tokens)
        elif mode == "data":
            if len(tokens) != len(fields):
                raise ValueError("Número de campos CGATS incompatible")
            rows.append(dict(zip(fields, tokens, strict=True)))
        elif mode == "header":
            headers.append(tuple(tokens))
        else:
            raise ValueError("Contenido inesperado después de la tabla CGATS")
    if mode != "done" or not fields or not rows or len(set(fields)) != len(fields):
        raise ValueError("Tabla CGATS incompleta o con campos duplicados")
    for header in headers:
        if len(header) == 2 and header[0].upper() in {"NUMBER_OF_FIELDS", "NUMBER_OF_SETS"}:
            expected = len(fields) if header[0].upper() == "NUMBER_OF_FIELDS" else len(rows)
            if int(header[1]) != expected:
                raise ValueError("Recuento CGATS incoherente")
    return CgatsTable(hashlib.sha256(data).hexdigest(), tuple(fields), tuple(rows), tuple(headers))
