"""Thread-safe session task state, independent of the GUI and processing math."""

from __future__ import annotations

from datetime import UTC, datetime
from threading import Lock
from typing import Any, Literal
from uuid import uuid4

from scientific_raw.execution.cancellation import CancellationToken

TaskFinalStatus = Literal["completed", "failed", "cancelled"]
_VALID_FINAL_STATUSES: tuple[str, ...] = ("completed", "failed", "cancelled")

# Task kinds that readers wait for. A task name is display text and may be translated.
PREVIEW = "preview"
CHART_MEASURE = "chart_measure"
CHART_WB = "chart_wb"
CHART_TONE = "chart_tone"
EXPORT = "export"  # closing the window asks first


class TaskCoordinator:
    def __init__(self) -> None:
        self._lock = Lock()
        self._active: dict[str, Any] | None = None
        self._last: dict[str, Any] | None = None
        self._history: list[dict[str, Any]] = []
        self._token: CancellationToken | None = None  # of the active task

    def begin(self, name: str, *, origin: str = "gui", kind: str | None = None) -> str | None:
        with self._lock:
            if self._active is not None:
                return None
            ident = uuid4().hex
            self._token = CancellationToken(commit_on_publish=True)
            self._active = {
                "id": ident,
                "name": name,
                "kind": kind,
                "origin": origin,
                "status": "running",
                "started_at": datetime.now(UTC).isoformat(),
                "finished_at": None,
                "phase": None,
                "progress": None,
                "error": None,
                "cancel_requested": False,
            }
            return ident

    def token(self, ident: str) -> CancellationToken | None:
        """Cancellation token of the running task ``ident``."""
        with self._lock:
            if self._active is None or self._active["id"] != ident:
                return None
            return self._token

    def bind(self, ident: str, token: CancellationToken) -> None:
        """Let a task that already has its own token be cancelled through the coordinator."""
        with self._lock:
            if self._active is not None and self._active["id"] == ident:
                self._token = token

    def cancel(self, ident: str | None = None) -> bool:
        """Ask the running task to stop. It ends when it reaches a point where it can."""
        with self._lock:
            if self._active is None or self._token is None:
                return False
            if ident is not None and self._active["id"] != ident:
                return False
            self._active["cancel_requested"] = True
            self._token.cancel()
            return True

    def active_name(self) -> str | None:
        """Name of the running task, or ``None``."""
        with self._lock:
            return None if self._active is None else str(self._active["name"])

    def update(
        self,
        ident: str,
        *,
        phase: str | None = None,
        completed: int | None = None,
        total: int | None = None,
        unit: str | None = None,
    ) -> bool:
        """Publish measured work counts; unknown totals remain indeterminate."""
        if completed is not None and (isinstance(completed, bool) or completed < 0):
            raise ValueError("The completed progress must be non-negative")
        if total is not None and (
            isinstance(total, bool) or total < 0 or completed is None or completed > total
        ):
            raise ValueError("The total must be valid and not lower than the progress")
        with self._lock:
            if self._active is None or self._active["id"] != ident:
                return False
            self._active["phase"] = phase
            self._active["progress"] = (
                {"completed": completed, "total": total, "unit": unit}
                if completed is not None
                else None
            )
            return True

    def finish(
        self,
        ident: str,
        *,
        status: TaskFinalStatus | None = None,
        error: str | None = None,
        result: dict[str, Any] | None = None,
    ) -> bool:
        if status is not None and status not in _VALID_FINAL_STATUSES:
            raise ValueError(
                f"Unsupported task status {status!r}; expected one of {_VALID_FINAL_STATUSES}"
            )
        with self._lock:
            if self._active is None or self._active["id"] != ident:
                return False
            resolved_status: TaskFinalStatus = (
                status if status is not None else ("failed" if error else "completed")
            )
            self._last = {
                **self._active,
                "status": resolved_status,
                "finished_at": datetime.now(UTC).isoformat(),
                "error": error,
                "result": result,
            }
            self._history.append(self._last)
            self._history = self._history[-32:]
            self._active = None
            self._token = None
            return True

    def snapshot(self, task_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            result = {
                "active": dict(self._active) if self._active else None,
                "last": dict(self._last) if self._last else None,
            }
            if task_id is not None:
                entry = (
                    self._active
                    if self._active and self._active["id"] == task_id
                    else next(
                        (item for item in reversed(self._history) if item["id"] == task_id), None
                    )
                )
                result["requested"] = dict(entry) if entry else None
            return result
