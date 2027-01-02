"""Global capture: uncaught exceptions, ``logging`` and the boundaries of each run."""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Callable
from types import TracebackType
from typing import Any

from metron_evidence.otlp import Severity
from metron_evidence.recorder import EvidenceRecorder

CurrentRecorder = Callable[[], "EvidenceRecorder | None"]


class RunSession:
    """The recorder of the run in progress, replaced when a new process begins."""

    def __init__(
        self,
        factory: Callable[[], EvidenceRecorder],
        on_end: Callable[[EvidenceRecorder], None] | None = None,
    ) -> None:
        self._factory = factory
        self._on_end = on_end
        self._lock = threading.Lock()
        self._recorder: EvidenceRecorder | None = factory()

    def current(self) -> EvidenceRecorder | None:
        return self._recorder

    def new_run(
        self,
        before_end: Callable[[EvidenceRecorder, EvidenceRecorder], None] | None = None,
    ) -> None:
        """End the run and open another; a run that holds only its start is kept."""
        with self._lock:
            previous = self._recorder
            if previous is None or previous.record_count <= 1:
                return
            # Opened before the old one closes, so a failure leaves the old run recording.
            following = self._recorder = self._factory()
        if before_end is not None:
            before_end(previous, following)
        previous.end()
        if self._on_end is not None:
            self._on_end(previous)

    def end(self, outcome: str = "success", error: str | None = None) -> None:
        with self._lock:
            previous, self._recorder = self._recorder, None
        if previous is not None:
            previous.end(outcome, error)
            if self._on_end is not None:
                self._on_end(previous)


class _LoggingHandler(logging.Handler):
    def __init__(self, capture: GlobalCapture) -> None:
        super().__init__(logging.WARNING)
        self._capture = capture

    def emit(self, record: logging.LogRecord) -> None:
        self._capture.log_record(record)
        # With a handler installed Python no longer prints unhandled records; keep doing it.
        if logging.lastResort is not None and not self._has_other_handler(record.name):
            logging.lastResort.handle(record)

    def _has_other_handler(self, name: str) -> bool:
        logger: logging.Logger | None = logging.getLogger(name)
        while logger is not None:
            if any(handler is not self for handler in logger.handlers):
                return True
            logger = logger.parent if logger.propagate else None
        return False


class GlobalCapture:
    """Send what escapes the application code to the recorder, keeping the previous behaviour."""

    def __init__(self, current: CurrentRecorder) -> None:
        self._current = current
        self._handler = _LoggingHandler(self)
        self._busy = threading.local()
        self._installed = False

    def install(self) -> None:
        if self._installed:
            return
        self._excepthook = sys.excepthook
        self._threading_hook = threading.excepthook
        self._unraisable_hook = sys.unraisablehook
        sys.excepthook = self._on_uncaught
        threading.excepthook = self._on_thread
        sys.unraisablehook = self._on_unraisable
        logging.getLogger().addHandler(self._handler)
        self._installed = True

    def uninstall(self) -> None:
        if not self._installed:
            return
        sys.excepthook = self._excepthook
        threading.excepthook = self._threading_hook
        sys.unraisablehook = self._unraisable_hook
        logging.getLogger().removeHandler(self._handler)
        self._installed = False

    def log_record(self, record: logging.LogRecord) -> None:
        severity = (
            Severity.FATAL
            if record.levelno >= logging.CRITICAL
            else Severity.ERROR
            if record.levelno >= logging.ERROR
            else Severity.WARN
        )
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - badly formatted arguments
            message = str(record.msg)
        params = {"logger": record.name}
        error = record.exc_info[1] if record.exc_info else None
        if error is not None:
            self._record_exception(
                "system.logging", error, severity=severity, body=message, params=params
            )
            return
        recorder = self._current()
        if recorder is not None and self._enter():
            try:
                recorder.log(
                    "system.logging",
                    severity,
                    message,
                    params=params,
                    origin="system",
                    category="system",
                )
            finally:
                self._busy.active = False

    def _enter(self) -> bool:
        # Reporting a failure may itself log: never record from inside a record.
        if getattr(self._busy, "active", False):
            return False
        self._busy.active = True
        return True

    def _record_exception(self, event: str, error: BaseException, **kwargs: Any) -> None:
        recorder = self._current()
        if recorder is None or not self._enter():
            return
        try:
            recorder.exception(event, error, handled=False, origin="system", **kwargs)
        finally:
            self._busy.active = False

    def _on_uncaught(
        self,
        kind: type[BaseException],
        value: BaseException,
        trace: TracebackType | None,
    ) -> None:
        if not issubclass(kind, KeyboardInterrupt):
            self._record_exception("system.uncaught", value.with_traceback(trace))
        self._excepthook(kind, value, trace)

    def _on_thread(self, args: threading.ExceptHookArgs) -> None:
        if args.exc_value is not None and not issubclass(args.exc_type, SystemExit):
            name = args.thread.name if args.thread else "unknown"
            self._record_exception(
                "system.thread",
                args.exc_value.with_traceback(args.exc_traceback),
                params={"thread": name},
            )
        self._threading_hook(args)

    def _on_unraisable(self, unraisable: sys.UnraisableHookArgs) -> None:
        if unraisable.exc_value is not None:
            self._record_exception(
                "system.unraisable",
                unraisable.exc_value.with_traceback(unraisable.exc_traceback),
            )
        self._unraisable_hook(unraisable)
