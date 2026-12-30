"""Crash-safe atomic file writers using same-directory temporary files and os.replace."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from scientific_raw.execution.cancellation import check_cancelled, current_cancellation_token


@contextmanager
def atomic_write_target(target: Path, *, suffix: str = ".tmp") -> Iterator[Path]:
    """Yield a same-directory temporary path; fsync and atomically replace ``target``.

    If the caller raises before returning from the context, ``target`` is left
    untouched and the temporary file is removed.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=suffix,
        dir=target.parent,
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        yield tmp_path
        with tmp_path.open("r+b") as stream:
            stream.flush()
            os.fsync(stream.fileno())
        check_cancelled()
        os.replace(tmp_path, target)
        token = current_cancellation_token()
        if token is not None and hasattr(token, "published"):
            token.published()
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def atomic_write_text(target: Path, text: str, *, encoding: str = "utf-8") -> None:
    """Write ``text`` atomically via a temporary file in ``target.parent``."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding=encoding,
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            tmp_name = stream.name
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, target)
    finally:
        if tmp_name is not None and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
