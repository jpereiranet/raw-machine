"""Thread-safe background batch job manager independent of GuiSessionState.tasks."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock, Thread
from typing import Any
from uuid import uuid4

from scientific_raw.batch.runner import load_and_validate_batch_recipe, run_batch
from scientific_raw.batch.schemas import (
    BatchAuditReport,
    BatchJobSpec,
    BatchManifest,
    BatchProgressSnapshot,
)
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.cancellation import CancellationToken

_logger = logging.getLogger(__name__)


class BatchJobManager:
    """Manage background execution of batch jobs without blocking single-frame GUI tasks."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._active_id: str | None = None
        self._active_token: CancellationToken | None = None
        self._active_thread: Thread | None = None
        self._snapshots: dict[str, BatchProgressSnapshot] = {}
        self._manifests: dict[str, BatchManifest] = {}
        self._order: list[str] = []
        self._listeners: list[Callable[[BatchProgressSnapshot], None]] = []

    def add_listener(self, callback: Callable[[BatchProgressSnapshot], None]) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[BatchProgressSnapshot], None]) -> None:
        with self._lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def _notify(self, snapshot: BatchProgressSnapshot) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(snapshot)
            except Exception:
                _logger.warning(
                    "Failed to notify a listener of batch %s",
                    snapshot.batch_id,
                    exc_info=True,
                )

    def start_job(
        self,
        spec: BatchJobSpec,
        *,
        scratch_directory: Path | None = None,
        audit_report: BatchAuditReport | None = None,
    ) -> BatchProgressSnapshot:
        """Validate recipe/spec upfront and launch run_batch in a dedicated daemon thread."""
        # Validate recipe and output combination synchronously before spawning background work.
        load_and_validate_batch_recipe(spec)
        if not spec.input.directory.is_dir():
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"Batch input directory does not exist: {spec.input.directory}",
            )

        with self._lock:
            if self._active_id is not None:
                active = self._snapshots.get(self._active_id)
                if active is not None and active.status == "running":
                    raise ScientificRawError(
                        ErrorCode.INVALID_PARAMETER,
                        f"Batch job {self._active_id} is already running",
                        details={"active_batch_id": self._active_id},
                    )
            batch_id = uuid4().hex
            token = CancellationToken()
            initial = BatchProgressSnapshot(
                batch_id=batch_id,
                status="running",
                started_utc=datetime.now(UTC).isoformat(),
                manifest_path=str(spec.output.directory / "batch_manifest.json"),
            )
            self._active_id = batch_id
            self._active_token = token
            self._snapshots[batch_id] = initial
            self._order.append(batch_id)
            if len(self._order) > 16:
                stale_id = self._order.pop(0)
                self._snapshots.pop(stale_id, None)
                self._manifests.pop(stale_id, None)

        def _on_progress(snap: BatchProgressSnapshot) -> None:
            with self._lock:
                self._snapshots[batch_id] = snap
            self._notify(snap)

        def _worker() -> None:
            final_snap: BatchProgressSnapshot | None = None
            try:
                manifest = run_batch(
                    spec,
                    cancel_token=token,
                    on_progress=_on_progress,
                    scratch_directory=scratch_directory,
                    batch_id=batch_id,
                    audit_report=audit_report,
                )
                with self._lock:
                    self._manifests[batch_id] = manifest
                    final_snap = self._snapshots.get(batch_id)
            except Exception as exc:
                err_snap = BatchProgressSnapshot(
                    batch_id=batch_id,
                    status="failed",
                    started_utc=initial.started_utc,
                    finished_utc=datetime.now(UTC).isoformat(),
                    manifest_path=initial.manifest_path,
                    error=str(exc),
                )
                with self._lock:
                    self._snapshots[batch_id] = err_snap
                final_snap = err_snap
            finally:
                with self._lock:
                    if self._active_id == batch_id:
                        self._active_id = None
                        self._active_token = None
                        self._active_thread = None
                if final_snap is not None:
                    self._notify(final_snap)

        thread = Thread(target=_worker, daemon=True, name=f"batch-{batch_id[:8]}")
        with self._lock:
            self._active_thread = thread
        self._notify(initial)
        thread.start()
        return initial

    def cancel_job(self, batch_id: str | None = None) -> dict[str, Any]:
        """Request cooperative cancellation of the active (or specified) batch job."""
        with self._lock:
            target_id = batch_id or self._active_id
            if target_id is None or target_id != self._active_id or self._active_token is None:
                snap = self._snapshots.get(target_id) if target_id else None
                return {
                    "cancelled": False,
                    "batch_id": target_id,
                    "status": snap.status if snap else "idle",
                }
            self._active_token.cancel()
            snap = self._snapshots.get(target_id)
            return {
                "cancelled": True,
                "batch_id": target_id,
                "status": snap.status if snap else "running",
            }

    def get_status(self, batch_id: str | None = None) -> dict[str, Any]:
        """Return a thread-safe snapshot of active, last, and requested batch jobs."""
        with self._lock:
            active_snap = self._snapshots.get(self._active_id) if self._active_id else None
            last_id = self._order[-1] if self._order else None
            last_snap = self._snapshots.get(last_id) if last_id else None
            req_snap = (
                self._snapshots.get(batch_id)
                if batch_id is not None
                else (active_snap or last_snap)
            )
            req_id = req_snap.batch_id if req_snap is not None else batch_id
            req_manifest = self._manifests.get(req_id) if req_id else None
            return {
                "active": active_snap.model_dump(mode="json") if active_snap else None,
                "last": last_snap.model_dump(mode="json") if last_snap else None,
                "requested": req_snap.model_dump(mode="json") if req_snap else None,
                "manifest_counts": dict(req_manifest.counts) if req_manifest else None,
            }

    def wait_for_done(self, timeout_s: float | None = None) -> bool:
        """Wait for any active background batch thread to complete."""
        with self._lock:
            thread = self._active_thread
        if thread is None:
            return True
        thread.join(timeout=timeout_s)
        return not thread.is_alive()
