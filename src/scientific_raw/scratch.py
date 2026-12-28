"""Per-user scratch preference and isolated, lock-protected work sessions."""

from __future__ import annotations

import atexit
import errno
import json
import logging
import os
import shutil
import tempfile
import threading
import time
import uuid
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_NAMESPACE = "scientific-raw-scratch-v1"
_SESSION_PREFIX = "session-"
_OWNER_FILE = ".scientific-raw-owner.lock"
_logger = logging.getLogger(__name__)
_warning_lock = threading.Lock()
_last_fallback_warning: str | None = None


def _emit_scratch_warning(message: str, *, stacklevel: int = 3) -> None:
    global _last_fallback_warning
    with _warning_lock:
        _last_fallback_warning = message
    _logger.warning("%s", message)
    warnings.warn(message, RuntimeWarning, stacklevel=stacklevel)


def consume_fallback_warning() -> str | None:
    """Return and clear the most recent scratch preference/fallback warning, if any."""
    global _last_fallback_warning
    with _warning_lock:
        msg = _last_fallback_warning
        _last_fallback_warning = None
        return msg


_LOCK_CONTENTION_ERRNOS = frozenset({errno.EACCES, errno.EAGAIN, errno.EDEADLK})
_LOCK_DEFAULT_TIMEOUT_S = 30.0


def _is_windows_lock_contention(exc: OSError) -> bool:
    return exc.errno in _LOCK_CONTENTION_ERRNOS or getattr(exc, "winerror", None) == 33


def _lock_file(
    stream: object,
    *,
    blocking: bool,
    timeout: float = _LOCK_DEFAULT_TIMEOUT_S,
) -> bool:
    """Lock a byte for the lifetime of a session, across processes."""
    stream.seek(0)  # type: ignore[attr-defined]
    if os.name == "nt":
        import msvcrt

        if not blocking:
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
                return True
            except OSError as exc:
                if _is_windows_lock_contention(exc):
                    return False
                raise

        deadline = time.monotonic() + max(0.0, float(timeout))
        delay = 0.005
        while True:
            stream.seek(0)  # type: ignore[attr-defined]
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
                return True
            except OSError as exc:
                if not _is_windows_lock_contention(exc):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    raise TimeoutError(
                        f"Tiempo de espera agotado ({timeout:.1f} s) esperando bloqueo "
                        "de archivo temporal."
                    ) from exc
                time.sleep(min(delay, remaining))
                delay = min(delay * 1.5, 0.05)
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
    base, _ = _resolve_usable_directory()
    namespace = base / _NAMESPACE
    namespace.mkdir(exist_ok=True)
    if namespace.is_symlink():
        raise ValueError("El directorio interno temporal no puede ser un enlace")
    with _namespace_guard(namespace):
        return _recover_abandoned(namespace)


def default_directory() -> Path:
    return Path(tempfile.gettempdir()) / "scientific-raw-scratch"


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


def _read_configured_directory_with_warning() -> tuple[Path, str | None]:
    fallback = default_directory()
    path = settings_path()
    if path.exists():
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError("El archivo de preferencias no es un objeto JSON")
            raw_dir = value.get("scratch_directory")
            if raw_dir is not None:
                if not isinstance(raw_dir, str) or not raw_dir.strip():
                    raise ValueError("La ruta 'scratch_directory' no es una cadena válida")
                return Path(raw_dir).expanduser(), None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
            msg = (
                f"Preferencias temporales corruptas o ilegibles ({path}: {exc}); "
                f"usando directorio por defecto '{fallback}'."
            )
            return fallback, msg
    return fallback, None


def configured_directory() -> Path:
    directory, warning = _read_configured_directory_with_warning()
    if warning is not None:
        _emit_scratch_warning(warning)
    return directory


def validate_directory(path: Path) -> dict[str, int | str]:
    path = path.expanduser().resolve(strict=True)
    if not path.is_dir():
        raise ValueError("El directorio temporal no es una carpeta")
    with tempfile.TemporaryFile(dir=path) as probe:
        probe.write(b"scientific-raw")
        probe.flush()
    space = shutil.disk_usage(path)
    return {"directory": str(path), "free_bytes": space.free, "total_bytes": space.total}


def _resolve_usable_directory(*, emit_warning: bool = True) -> tuple[Path, str | None]:
    fallback = default_directory()
    # Respect monkeypatching of configured_directory() in tests while also
    # capturing preference warnings when reading corrupt settings.json.
    if configured_directory is _ORIGINAL_CONFIGURED_DIRECTORY:
        base, pref_warning = _read_configured_directory_with_warning()
        if pref_warning is not None and emit_warning:
            _emit_scratch_warning(pref_warning)
    else:
        base = configured_directory()
        pref_warning = None

    if base == fallback:
        base.mkdir(parents=True, exist_ok=True)
        validate_directory(base)
        return base, pref_warning
    try:
        validate_directory(base)
        return base, pref_warning
    except (OSError, ValueError) as exc:
        msg = (
            f"El directorio temporal configurado '{base}' no está disponible ({exc}); "
            f"usando directorio por defecto '{fallback}'."
        )
        if emit_warning:
            _emit_scratch_warning(msg)
        fallback.mkdir(parents=True, exist_ok=True)
        validate_directory(fallback)
        return fallback, msg


_ORIGINAL_CONFIGURED_DIRECTORY = configured_directory


def save_directory(path: Path) -> dict[str, int | str]:
    info = validate_directory(path)
    target = settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, object] = {}
    if target.exists():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
            else:
                _emit_scratch_warning(
                    f"Preferencias temporales inválidas en '{target}'; se sobrescribirán."
                )
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            _emit_scratch_warning(
                f"Preferencias temporales corruptas en '{target}' ({exc}); se sobrescribirán."
            )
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
        self._effective_directory: Path | None = None
        self._fallback_warning: str | None = None
        self._recovery_errors: list[str] = []
        self._pending_cleanup_errors: dict[Path, str] = {}
        atexit.register(self.close)

    @property
    def directory(self) -> Path:
        """Return the active or resolved usable base scratch directory."""
        with self._lock:
            if self._effective_directory is not None:
                return self._effective_directory
            base, warning = _resolve_usable_directory(emit_warning=True)
            self._effective_directory = base
            if warning is not None:
                self._fallback_warning = warning
            return base

    def _ensure(self) -> None:
        if self._closing:
            raise RuntimeError("La sesión temporal está cerrada")
        if self._root is None:
            base, warning = _resolve_usable_directory(emit_warning=True)
            self._effective_directory = base
            self._fallback_warning = warning
            namespace = base / _NAMESPACE
            namespace.mkdir(exist_ok=True)
            if namespace.is_symlink():
                raise ValueError("El directorio interno temporal no puede ser un enlace")
            with _namespace_guard(namespace):
                self._recovery_errors = _recover_abandoned(namespace)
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
            if self._leases.get(path, 0) > 0:
                continue
            if not path.exists():
                self._retired.discard(path)
                self._leases.pop(path, None)
                self._pending_cleanup_errors.pop(path, None)
                continue
            try:
                shutil.rmtree(path)
            except OSError as exc:
                # Keep path in _retired so subsequent cycles retry cleanup without
                # masking active job outcomes or exceptions in lease().__exit__.
                self._pending_cleanup_errors[path] = f"{path.name}: {exc}"
            else:
                self._retired.discard(path)
                self._leases.pop(path, None)
                self._pending_cleanup_errors.pop(path, None)

        if self._closing and self._root is not None and not self._retired:
            root = self._root
            if not root.exists():
                self._pending_cleanup_errors.pop(root, None)
                self._root = None
                return
            owner_file = root / _OWNER_FILE
            try:
                entries = list(root.iterdir())
            except OSError as exc:
                self._pending_cleanup_errors[root] = f"{root.name}: {exc}"
                return
            for entry in entries:
                if entry == owner_file:
                    continue
                try:
                    if entry.is_dir() and not entry.is_symlink():
                        shutil.rmtree(entry)
                    else:
                        entry.unlink()
                except OSError as exc:
                    self._pending_cleanup_errors[entry] = f"{entry.name}: {exc}"
                    return
                self._pending_cleanup_errors.pop(entry, None)

            with _namespace_guard(root.parent):
                if self._owner_stream is not None:
                    _unlock_file(self._owner_stream)
                    self._owner_stream.close()
                    self._owner_stream = None
                try:
                    shutil.rmtree(root)
                except OSError as exc:
                    self._pending_cleanup_errors[root] = f"{root.name}: {exc}"
                else:
                    self._pending_cleanup_errors.pop(root, None)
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
                try:
                    if work.exists():
                        shutil.rmtree(work)
                except OSError as exc:
                    self._pending_cleanup_errors[work] = f"{work.name}: {exc}"
                else:
                    self._pending_cleanup_errors.pop(work, None)
                self._leases[capture] = max(0, self._leases.get(capture, 1) - 1)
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
            if self._effective_directory is not None:
                effective = self._effective_directory
                fallback_warning = self._fallback_warning
            else:
                try:
                    effective, fallback_warning = _resolve_usable_directory(emit_warning=False)
                except (OSError, ValueError):
                    effective = directory
                    fallback_warning = self._fallback_warning
            if fallback_warning is None:
                _, pref_warn = _read_configured_directory_with_warning()
                if pref_warn is not None and configured_directory is _ORIGINAL_CONFIGURED_DIRECTORY:
                    fallback_warning = pref_warn
            return {
                "directory": str(directory),
                "effective_directory": str(effective),
                "fallback_warning": fallback_warning,
                "session_directory": str(self._root) if self._root else None,
                "capture_directory": str(self._current) if self._current else None,
                "active_jobs": self._active_jobs,
                "active_previews": self._active_previews,
                "generation": self._generation,
                "cleanup_errors": [
                    *self._recovery_errors,
                    *self._pending_cleanup_errors.values(),
                ],
            }


def resolve_batch_scratch_directory(
    scratch_session: ScratchSession | None,
) -> tuple[Path | None, list[str]]:
    """Resolve scratch base directory for batch jobs, returning any explicit fallback warnings."""
    if scratch_session is None:
        return None, []
    try:
        path = scratch_session.directory
    except (OSError, ValueError) as exc:
        msg = (
            f"Directorio temporal no disponible ({exc}); el lote usará "
            "el directorio de salida para archivos temporales."
        )
        _logger.warning("%s", msg)
        warnings.warn(msg, RuntimeWarning, stacklevel=2)
        return None, [msg]
    warn = consume_fallback_warning()
    if warn is None and isinstance(getattr(scratch_session, "_fallback_warning", None), str):
        warn = scratch_session._fallback_warning
    return path, ([warn] if warn else [])
