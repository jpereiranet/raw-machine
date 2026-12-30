"""Refuse an output that would replace a source file."""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from scientific_raw.core.errors import ErrorCode, ScientificRawError

COMMON_RAW_EXTENSIONS: tuple[str, ...] = (
    ".dng",
    ".nef",
    ".cr2",
    ".cr3",
    ".arw",
    ".raf",
    ".orf",
    ".rw2",
    ".pef",
    ".srw",
)
RAW_EXTENSIONS = frozenset((*COMMON_RAW_EXTENSIONS, ".3fr", ".fff", ".iiq"))


def path_key(path: Path | str) -> str:
    """Comparable form of a path: links resolved, case folded where the system ignores it."""
    return os.path.normcase(os.path.realpath(path))


def _same_file(a: Path, b: Path) -> bool:
    if path_key(a) == path_key(b):
        return True
    try:
        return os.path.samefile(a, b)  # hard links and case-insensitive volumes
    except OSError:
        return False


def ensure_outputs_preserve_sources(
    outputs: Iterable[Path | str | None],
    sources: Iterable[Path | str | None] = (),
) -> None:
    """Reject outputs that name a RAW capture, one of ``sources`` or each other.

    ``None`` entries are ignored. Call it before any work is done.
    """
    inputs = [Path(source) for source in sources if source is not None]
    written: list[Path] = []
    for output in outputs:
        if output is None:
            continue
        path = Path(output)
        if path.suffix.lower() in RAW_EXTENSIONS:
            reason = "has a RAW extension; exports never write over RAW captures"
        elif any(_same_file(path, source) for source in inputs):
            reason = "is an input of this development and would be overwritten"
        elif any(_same_file(path, other) for other in written):
            reason = "is used for two different outputs"
        else:
            written.append(path)
            continue
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Output '{path.name}' {reason}",
            details={"path": str(path)},
        )
