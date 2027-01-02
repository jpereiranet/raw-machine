"""Append-only recorder of one run. The file is the source of truth; consoles only view it."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import threading
import time
import traceback
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from metron_evidence.crate import Report, write_package
from metron_evidence.otlp import Severity, encode_line, key_values
from metron_evidence.reader import RUN_ENDED, RUN_STARTED, Record
from metron_evidence.redaction import Redactor

Listener = Callable[[Record], None]

_ORIGINS = ("gui", "mcp", "core", "system")


def file_digest(path: Path) -> tuple[int, str]:
    """Size and SHA-256 of a file."""
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return size, digest.hexdigest()


class Operation:
    """A started operation. Finish it once, possibly from a later callback or another thread."""

    def __init__(
        self,
        recorder: EvidenceRecorder,
        name: str,
        *,
        block: str | None,
        origin: str,
    ) -> None:
        self.recorder = recorder
        self.name = name
        self.block = block
        self.origin = origin
        self.trace_id = uuid.uuid4().hex
        self.span_id = uuid.uuid4().hex[:16]
        self._started = time.monotonic_ns()
        self._finished = False

    def succeed(self) -> None:
        self._finish("success", Severity.INFO)

    def cancel(self) -> None:
        self._finish("cancelled", Severity.INFO)

    def hand_over(self) -> None:
        """Close it here because the work goes on in the next run."""
        self._finish("continued", Severity.INFO)

    def fail(self, error: BaseException | str, *, expected: bool = False) -> None:
        """Record why the operation failed and close it."""
        if self._finished:
            return
        event = f"{self.name}.exception"
        severity = Severity.WARN if expected else Severity.ERROR
        if isinstance(error, BaseException):
            self.recorder.exception(
                event,
                error,
                handled=expected,
                block=self.block,
                origin=self.origin,
                operation=self,
            )
        else:
            self.recorder.log(
                event,
                severity,
                error,
                category="exception",
                block=self.block,
                origin=self.origin,
                operation=self,
            )
        self._finish("failure", severity)

    def _finish(self, outcome: str, severity: Severity) -> None:
        if self._finished:
            return
        self._finished = True
        self.recorder.log(
            f"{self.name}.finished",
            severity,
            f"Operation {self.name} finished: {outcome}.",
            category="operation",
            block=self.block,
            origin=self.origin,
            operation=self,
            attributes={
                "metron.operation.outcome": outcome,
                "metron.operation.duration_ms": (time.monotonic_ns() - self._started) // 1_000_000,
            },
        )


class EvidenceRecorder:
    """Write every event of one run to ``<directory>/<run id>/console.jsonl`` as it happens.

    No recording method raises: a lost record leaves a gap in the sequence, marks the run as
    incomplete and is reported through ``on_failure``.
    """

    def __init__(
        self,
        directory: str | Path,
        *,
        app: str,
        app_version: str,
        commit: str | None = None,
        path_roots: Iterable[str | Path] = (),
        on_failure: Callable[[str], None] | None = None,
        clock: Callable[[], int] = time.time_ns,
    ) -> None:
        self.app = app
        self.app_version = app_version
        self.commit = commit
        self.run_id = str(uuid.uuid4())
        self.incomplete = False
        self.ended = False
        # Whether the run read or wrote any file: what tells a process from a mere opening.
        self.has_files = False
        self.path = Path(directory) / self.run_id / "console.jsonl"
        self._clock = clock
        self._on_failure = on_failure
        self._redactor = Redactor(path_roots)
        self._lock = threading.RLock()
        self._seq = 0
        self._listeners: list[Listener] = []
        self._outputs: dict[str, Path] = {}
        self._current: ContextVar[Operation | None] = ContextVar(
            f"metron_evidence_{self.run_id}", default=None
        )
        resource: dict[str, Any] = {
            "service.name": app,
            "service.version": app_version,
            "os.type": platform.system().lower(),
            "process.runtime.version": platform.python_version(),
        }
        if commit:
            resource["metron.build.commit"] = commit
        self._resource = key_values(resource, self._redactor)
        # A run that cannot be opened is a configuration error, so this does raise.
        self.path.parent.mkdir(parents=True, exist_ok=False)
        self._file = self.path.open("ab")
        self.log(RUN_STARTED, Severity.INFO, "Run started.", category="run", origin="system")

    # ------------------------------------------------------------------ recording

    @property
    def record_count(self) -> int:
        return self._seq

    def subscribe(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def log(
        self,
        event: str,
        severity: Severity,
        body: str,
        *,
        params: Mapping[str, Any] | None = None,
        block: str | None = None,
        origin: str = "gui",
        category: str = "state",
        ui_message: str | None = None,
        operation: Operation | None = None,
        legacy: bool = False,
        attributes: Mapping[str, Any] | None = None,
        occurred_at_ns: int | None = None,
        documents: Mapping[str, Any] | None = None,
    ) -> None:
        """Record one event. ``body`` is English; ``ui_message`` is what the user read."""
        try:
            self._emit(
                event,
                Severity(severity),
                body,
                params=params,
                block=block,
                origin=origin,
                category=category,
                ui_message=ui_message,
                operation=operation or self._current.get(),
                legacy=legacy,
                attributes=attributes,
                occurred_at_ns=occurred_at_ns,
                documents=documents,
            )
        except Exception as exc:  # noqa: BLE001 - recording never stops the computation
            self._report_failure(f"Evidence record lost: {type(exc).__name__}: {exc}")

    def warning(self, event: str, body: str, **kwargs: Any) -> None:
        kwargs.setdefault("category", "alert")
        self.log(event, Severity.WARN, body, **kwargs)

    def exception(
        self,
        event: str,
        exc: BaseException,
        *,
        handled: bool = True,
        fatal: bool = False,
        block: str | None = None,
        origin: str = "gui",
        operation: Operation | None = None,
        severity: Severity | None = None,
        body: str | None = None,
        params: Mapping[str, Any] | None = None,
        ui_message: str | None = None,
    ) -> None:
        if severity is None:
            severity = Severity.FATAL if fatal else Severity.WARN if handled else Severity.ERROR
        try:
            if not event.endswith(".exception"):
                event = f"{event}.exception"
            details = {
                "exception.type": type(exc).__qualname__,
                "exception.message": str(exc),
                "exception.stacktrace": "".join(traceback.format_exception(exc)),
            }
            body = body or f"{type(exc).__qualname__}: {exc}"
        except Exception as failure:  # noqa: BLE001 - a broken __str__ must not escape
            self._report_failure(f"Evidence record lost: {type(failure).__name__}")
            return
        self.log(
            event,
            severity,
            body,
            category="exception",
            block=block,
            origin=origin,
            operation=operation,
            params=params,
            ui_message=ui_message,
            attributes=details,
        )

    def start_operation(
        self,
        name: str,
        *,
        params: Mapping[str, Any] | None = None,
        block: str | None = None,
        origin: str = "gui",
    ) -> Operation:
        operation = Operation(self, name, block=block, origin=origin)
        self.log(
            f"{name}.started",
            Severity.INFO,
            f"Operation {name} started.",
            params=params,
            category="operation",
            block=block,
            origin=origin,
            operation=operation,
        )
        return operation

    @contextmanager
    def operation(
        self,
        name: str,
        *,
        params: Mapping[str, Any] | None = None,
        block: str | None = None,
        origin: str = "gui",
    ) -> Iterator[Operation]:
        """Record start, outcome and duration; records made inside share its ``traceId``."""
        current = self.start_operation(name, params=params, block=block, origin=origin)
        token = self._current.set(current)
        try:
            yield current
        except Exception as exc:
            current.fail(exc)
            raise
        except BaseException:
            current.cancel()
            raise
        else:
            current.succeed()
        finally:
            self._current.reset(token)

    def input_loaded(self, event: str, path: str | Path, **kwargs: Any) -> str | None:
        """Return the recorded SHA-256, or ``None`` if the file could not be read."""
        return self._record_file(event, Path(path), "input", **kwargs)

    def output_written(self, event: str, path: str | Path, **kwargs: Any) -> None:
        self._record_file(event, Path(path), "output", **kwargs)

    def end(self, outcome: str = "success", error: str | None = None) -> None:
        """Close the run. Anything recorded afterwards is rejected."""
        attributes: dict[str, Any] = {"metron.run.outcome": outcome}
        if error:
            attributes["metron.run.error"] = error
        with self._lock:
            if self.ended:
                return
            self.log(
                RUN_ENDED,
                Severity.INFO if outcome == "success" else Severity.ERROR,
                f"Run ended: {outcome}.",
                category="run",
                origin="system",
                attributes=attributes,
            )
            self.ended = True
            try:
                self._file.close()
            except OSError as exc:
                self._report_failure(f"Evidence file could not be closed: {exc}")

    # ------------------------------------------------------------------ export

    def export(
        self,
        destination: str | Path,
        *,
        license_text: str = "License not specified.",
        operator: str | None = None,
        include_outputs: bool = True,
        report: Report | None = None,
    ) -> Path:
        """Write the RO-Crate package of this run; a run still open gives a snapshot."""
        with self._lock:
            data = self.path.read_bytes()
            outputs = dict(self._outputs) if include_outputs else {}
            live = not self.ended
            incomplete = self.incomplete
        return write_package(
            data,
            destination,
            license_text=license_text,
            operator=self._redactor.text(operator) if operator else None,
            output_files=outputs,
            live=live,
            incomplete=incomplete,
            report=report,
        )

    # ------------------------------------------------------------------ internals

    def _record_file(self, event: str, path: Path, role: str, **kwargs: Any) -> str | None:
        try:
            size, digest = file_digest(path)
        except OSError as exc:
            self.exception(event, exc, block=kwargs.get("block"))
            return None
        name = path.name
        if role == "output":
            with self._lock:
                self._outputs[digest] = path
        self.has_files = True
        self.log(
            event,
            Severity.INFO,
            f"{role.capitalize()} {name} ({size} bytes).",
            attributes={
                "metron.file.role": role,
                "metron.file.name": name,
                "metron.file.size": size,
                "metron.file.sha256": digest,
            },
            **kwargs,
        )
        return digest

    def _emit(
        self,
        event: str,
        severity: Severity,
        body: str,
        *,
        params: Mapping[str, Any] | None,
        block: str | None,
        origin: str,
        category: str,
        ui_message: str | None,
        operation: Operation | None,
        legacy: bool,
        attributes: Mapping[str, Any] | None,
        occurred_at_ns: int | None,
        documents: Mapping[str, Any] | None,
    ) -> None:
        if origin not in _ORIGINS:
            raise ValueError(f"unknown origin '{origin}'")
        if not event.startswith(("metron.", f"{self.app}.")):
            event = f"{self.app}.{event}"
        extra: dict[str, Any] = {}
        if block:
            extra["metron.ui.block"] = block
        if ui_message:
            extra["metron.ui.message"] = ui_message
        if operation is not None:
            extra["metron.operation.name"] = operation.name
        if legacy:
            extra["metron.event.legacy"] = True
        extra.update(attributes or {})
        extra.update({f"metron.param.{key}": value for key, value in (params or {}).items()})

        with self._lock:
            if self.ended:
                raise RuntimeError(f"the run has ended; '{event}' arrived late")
            # Numbered before writing: a failed write leaves a visible gap.
            self._seq += 1
            observed = self._clock()
            record: dict[str, Any] = {
                "timeUnixNano": str(occurred_at_ns or observed),
                "observedTimeUnixNano": str(observed),
                "severityNumber": int(severity),
                "severityText": severity.name,
                "eventName": event,
                "body": {"stringValue": self._redactor.text(body)},
                "attributes": key_values(
                    {
                        "metron.run.id": self.run_id,
                        "metron.record.seq": self._seq,
                        "metron.category": category,
                        "metron.origin": origin,
                        **extra,
                    },
                    self._redactor,
                ),
            }
            # Redacted before being written as JSON text: redacting the text would break it.
            record["attributes"] += [
                {
                    "key": key,
                    "value": {
                        "stringValue": json.dumps(
                            self._redactor.tree(value), ensure_ascii=False, default=str
                        )
                    },
                }
                for key, value in (documents or {}).items()
            ]
            if operation is not None:
                record["traceId"] = operation.trace_id
                record["spanId"] = operation.span_id
            line = encode_line(self._resource, record)
            self._file.write(line.encode("utf-8", errors="replace") + b"\n")
            self._file.flush()
            # Alerts and the end of the run must also survive a power cut.
            if severity >= Severity.WARN or event == RUN_ENDED:
                os.fsync(self._file.fileno())

        if self._listeners:
            seen = Record.from_otlp(
                json.loads(line)["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
            )
            for listener in list(self._listeners):
                try:
                    listener(seen)
                except Exception as exc:  # noqa: BLE001 - a broken view loses no evidence
                    self._notify(f"Console listener failed: {type(exc).__name__}: {exc}")

    def _report_failure(self, message: str) -> None:
        self.incomplete = True
        self._notify(message)

    def _notify(self, message: str) -> None:
        if self._on_failure is not None:
            try:
                self._on_failure(message)
            except Exception:  # noqa: BLE001
                return
