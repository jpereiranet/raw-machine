"""Per-user scratch preference and isolated, lock-protected work sessions."""

from __future__ import annotations

import atexit
import json
import os
import shutil
import tempfile
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_NAMESPACE = "scientific-raw-scratch-v1"
_SESSION_PREFIX = "session-"
_OWNER_FILE = ".scientific-raw-owner.lock"


def _lock_file(stream: object, *, blocking: bool) -> bool:
    """Lock a byte for the lifetime of a session, across processes."""
    stream.seek(0)  # type: ignore[attr-defined]
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
        except OSError:
            if blocking:
                raise
            return False
    else:
        import fcntl

        try:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))  # type: ignore[attr-defined]
        except BlockingIOError:
            return False
    return True


def _unlock_file(stream: object) -> None:
    stream.seek(0)  # type: ignore[attr-defined]
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]
    else:
        import fcntl

        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)  # type: ignore[attr-defined]


@contextmanager
def _namespace_guard(namespace: Path) -> Iterator[None]:
    with (namespace / ".guard.lock").open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"1")
            stream.flush()
        _lock_file(stream, blocking=True)
        try:
            yield
        finally:
            _unlock_file(stream)


def _recover_abandoned(namespace: Path) -> list[str]:
    """Remove only marked, unlocked session folders while holding the guard."""
    failures: list[str] = []
    for candidate in namespace.iterdir():
        if (
            not candidate.name.startswith(_SESSION_PREFIX)
            or candidate.is_symlink()
            or not candidate.is_dir()
        ):
            continue
        marker = candidate / _OWNER_FILE
        if marker.is_symlink() or not marker.is_file():
            continue
        try:
            with marker.open("r+b") as stream:
                if not _lock_file(stream, blocking=False):
                    continue
                _unlock_file(stream)
            shutil.rmtree(candidate)
        except OSError as exc:
            failures.append(f"{candidate.name}: {exc}")
    return failures


def recover_abandoned_sessions() -> list[str]:
    base = configured_directory()
    if base == Path(tempfile.gettempdir()) / "scientific-raw-scratch":
        base.mkdir(parents=True, exist_ok=True)
    validate_directory(base)
    namespace = base / _NAMESPACE
    namespace.mkdir(exist_ok=True)
    if namespace.is_symlink():
        raise ValueError("El directorio interno temporal no puede ser un enlace")
    with _namespace_guard(namespace):
        return _recover_abandoned(namespace)


def settings_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_CONFIG_HOME")
    return (
        (
            Path(base)
            if base
            else Path.home() / (".scientific_raw" if os.name == "nt" else ".config")
        )
        / "scientific_raw"
        / "settings.json"
    )


def configured_directory() -> Path:
    path = settings_path()
    if path.exists():
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("El archivo de preferencias no es un objeto JSON")
        if value.get("scratch_directory"):
            return Path(value["scratch_directory"]).expanduser()
    return Path(tempfile.gettempdir()) / "scientific-raw-scratch"


def validate_directory(path: Path) -> dict[str, int | str]:
    path = path.expanduser().resolve(strict=True)
    if not path.is_dir():
        raise ValueError("El directorio temporal no es una carpeta")
    with tempfile.TemporaryFile(dir=path) as probe:
        probe.write(b"scientific-raw")
        probe.flush()
    space = shutil.disk_usage(path)
    return {"directory": str(path), "free_bytes": space.free, "total_bytes": space.total}


def save_directory(path: Path) -> dict[str, int | str]:
    info = validate_directory(path)
    target = settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    if not isinstance(data, dict):
        raise ValueError("El archivo de preferencias no es un objeto JSON")
    data["scratch_directory"] = info["directory"]
    fd, name = tempfile.mkstemp(prefix=".settings-", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return info


class ScratchSession:
    """Creates private work folders; active leases defer their deletion."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._generation = 0
        self._leases: dict[Path, int] = {}
        self._active_jobs = 0
        self._active_previews = 0
        self._retired: set[Path] = set()
        self._root: Path | None = None
        self._current: Path | None = None
        self._closing = False
        self._owner_stream = None
        self._cleanup_errors: list[str] = []
        atexit.register(self.close)

    def _ensure(self) -> None:
        if self._closing:
            raise RuntimeError("La sesión temporal está cerrada")
        if self._root is None:
            base = configured_directory()
            if base == Path(tempfile.gettempdir()) / "scientific-raw-scratch":
                base.mkdir(parents=True, exist_ok=True)
            validate_directory(base)
            namespace = base / _NAMESPACE
            namespace.mkdir(exist_ok=True)
            if namespace.is_symlink():
                raise ValueError("El directorio interno temporal no puede ser un enlace")
            with _namespace_guard(namespace):
                self._cleanup_errors = _recover_abandoned(namespace)
                self._root = Path(tempfile.mkdtemp(prefix=_SESSION_PREFIX, dir=namespace))
                marker = self._root / _OWNER_FILE
                self._owner_stream = marker.open("w+b")
                self._owner_stream.write(b"1")
                self._owner_stream.flush()
                _lock_file(self._owner_stream, blocking=True)
        if self._current is None:
            self._current = self._root / ("capture-" + uuid.uuid4().hex)
            self._current.mkdir()

    def rotate(self) -> None:
        with self._lock:
            self._generation += 1
            if self._current is not None:
                self._retired.add(self._current)
                self._current = None
            self._collect()

    def _collect(self) -> None:
        for path in tuple(self._retired):
            if self._leases.get(path, 0) == 0:
                shutil.rmtree(path)
                self._retired.remove(path)
        if self._closing and self._root is not None and not self._retired:
            root = self._root
            with _namespace_guard(root.parent):
                if self._owner_stream is not None:
                    _unlock_file(self._owner_stream)
                    self._owner_stream.close()
                    self._owner_stream = None
                shutil.rmtree(root)
                self._root = None

    @contextmanager
    def lease(self, *, kind: str = "job") -> Iterator[Path]:
        if kind not in ("job", "preview"):
            raise ValueError("Tipo de trabajo temporal no válido")
        with self._lock:
            self._ensure()
            assert self._current is not None
            capture = self._current
            work = capture / ("job-" + uuid.uuid4().hex)
            work.mkdir()
            self._leases[capture] = self._leases.get(capture, 0) + 1
            if kind == "job":
                self._active_jobs += 1
            else:
                self._active_previews += 1
        try:
            yield work
        finally:
            with self._lock:
                shutil.rmtree(work, ignore_errors=True)
                self._leases[capture] -= 1
                if kind == "job":
                    self._active_jobs -= 1
                else:
                    self._active_previews -= 1
                self._collect()

    def retire_for_reconfiguration(self) -> None:
        """Stop accepting work; existing preview mappings may finish later."""
        with self._lock:
            if self._active_jobs:
                raise ValueError("Hay trabajos temporales activos")
            self.close()

    def close(self) -> None:
        with self._lock:
            self._closing = True
            self.rotate()

    def reset(self) -> None:
        with self._lock:
            if sum(self._leases.values()):
                raise ValueError("Hay trabajos temporales activos")
            self.close()
            self._closing = False

    def status(self) -> dict[str, object]:
        with self._lock:
            directory = configured_directory()
            return {
                "directory": str(directory),
                "session_directory": str(self._root) if self._root else None,
                "capture_directory": str(self._current) if self._current else None,
                "active_jobs": self._active_jobs,
                "active_previews": self._active_previews,
                "generation": self._generation,
                "cleanup_errors": list(self._cleanup_errors),
            }
