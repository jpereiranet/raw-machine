"""Remove secrets and local directory names before anything reaches the evidence file."""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

REDACTED = "[redacted]"

_SECRET_KEY_RE = re.compile(
    r"(?i)(password|passwd|secret|api[_-]?key|authorization|cookie|credential"
    r"|(^|[_.-])token($|[_.-]))"
)
_BEARER_RE = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}")
_ASSIGNMENT_RE = re.compile(
    r"(?i)\b((?:access_|refresh_)?token|password|passwd|secret|api[_-]?key|authorization)"
    r"(\"?\s*[=:]\s*\"?)(?!bearer\b)([^\s\"',;&}]+)"
)

# Directory segments may contain spaces ("C:\Users\Ana Ruiz\x.dng"); the last segment may not.
_WINDOWS_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/]+|\\\\+)"
    r"(?:[^\\/:*?\"'<>|\r\n]+[\\/]+)*[^\\/:*?\"'<>|\s,;)\]]*"
)
# At least one directory, and no match inside URLs, relative paths or arithmetic.
_POSIX_PATH_RE = re.compile(r"(?<![\w./:\\~-])/(?=[^\s/])(?:[^/\r\n\"':]+/)+[^/\s\"':,;)\]]*")


def is_secret_key(key: str) -> bool:
    return _SECRET_KEY_RE.search(key) is not None


def _basename(match: re.Match[str]) -> str:
    parts = [part for part in re.split(r"[\\/]+", match.group(0)) if part]
    if not parts or parts[-1].endswith(":"):
        return "."
    return parts[-1]


class Redactor:
    """Relativise paths under ``roots``, cut other paths to their name and mask credentials."""

    def __init__(self, roots: Iterable[str | Path] = (), *, home: Path | None = None) -> None:
        # Longest first, so the innermost of two nested roots wins.
        ordered = sorted((str(Path(root)) for root in roots), key=len, reverse=True)
        self._roots = [
            re.compile(self._literal(root) + r"(?![\w.-])([\\/]+)?", re.IGNORECASE)
            for root in ordered
            if len(Path(root).parts) > 1
        ]
        # The home directory itself names the user; paths below it are reduced like any other.
        user_home = home or Path.home()
        self._home = (
            re.compile(self._literal(str(user_home)) + r"(?![\w.\\/-])", re.IGNORECASE)
            if len(user_home.parts) > 1
            else None
        )

    @staticmethod
    def _literal(path: str) -> str:
        parts = [re.escape(part) for part in re.split(r"[\\/]+", path.rstrip("\\/"))]
        # Either separator, also doubled as in repr() and JSON text.
        return r"[\\/]+".join(parts)

    def tree(self, value: Any) -> Any:
        """Redact every string of a JSON-like structure, and the values under secret names."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {
                str(k): REDACTED if is_secret_key(str(k)) else self.tree(v)
                for k, v in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self.tree(v) for v in value]
        return value

    def text(self, value: str) -> str:
        for root in self._roots:
            value = root.sub(lambda match: "" if match.group(1) else ".", value)
        if self._home is not None:
            value = self._home.sub("~", value)
        value = _WINDOWS_PATH_RE.sub(_basename, value)
        value = _POSIX_PATH_RE.sub(_basename, value)
        value = _BEARER_RE.sub(rf"\1 {REDACTED}", value)
        return _ASSIGNMENT_RE.sub(rf"\1\2{REDACTED}", value)
