"""Types of what the agent controller creates and its parts share."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable
    from pathlib import Path

    import numpy as np

    from scientific_raw.auth.manager import KnowledgeAuthManager
    from scientific_raw.batch.manager import BatchJobManager
    from scientific_raw.gui.preview_service import PreviewResult, PreviewService
    from scientific_raw.measurement.catalog import Catalog
    from scientific_raw.measurement.cgats import CgatsTable
    from scientific_raw.measurement.chart_geometry import PatchRegion
    from scientific_raw.measurement.reference_color import LabReference


class ControllerAttributes:
    """Declarations only: ``ScientificRawAgentController`` assigns and defines them.

    Without this, a part cannot check its use of the state and helpers it shares.
    """

    if TYPE_CHECKING:
        session: Any
        preview_service: PreviewService
        auth_manager: KnowledgeAuthManager | None
        batch_manager: BatchJobManager
        _ui_sync_callback: Callable[[str, dict[str, Any]], None] | None
        _ui_highlight_callback: Callable[[dict[str, Any]], dict[str, Any]] | None
        _ui_list_elements_callback: Callable[[str | None], list[dict[str, str]]] | None
        _ui_window_provider: Callable[[], Any] | None

        _headless_catalog: Catalog | None
        _headless_chart_id: str | None
        _headless_orientation: int
        _headless_corners: np.ndarray | None
        _headless_cgats_path: Path | None
        _headless_cgats_table: CgatsTable | None
        _headless_preview: PreviewResult | None
        _headless_loupe: Any
        _headless_hfp: Any
        _headless_hfp_revision: int | None
        _headless_hfp_diagnostic: dict[str, Any] | None
        _headless_patches: tuple[PatchRegion, ...]
        _headless_measurements: list[tuple[str, dict[str, Any], dict[str, Any]]] | None
        _headless_reference: LabReference | None
        _headless_neutral_ids: tuple[str, ...]
        _headless_wb_candidate: tuple[float, float, float] | None
        _headless_wb_evidence: dict[str, Any] | None
        _headless_tone_candidate: Any
        _headless_tone_evidence: dict[str, Any] | None
        _headless_tone_model: Literal["pchip", "scalar_gain"]
        _headless_color_space: Literal["srgb", "adobe_rgb", "prophoto"]
        _last_export_report: dict[str, Any] | None
        _last_batch_audit: tuple[Path, Any] | None
        _headless_noise_token: Any
        _headless_noise_generation: int
        _noise_lock: threading.RLock
        _headless_detail_token: Any
        _detail_lock: threading.RLock

        def __init__(self, session: Any | None = None, **options: Any) -> None: ...
        def _window(self) -> Any | None: ...
        def _notify_ui(self, action: str, payload: dict[str, Any] | None = None) -> None: ...
        def _envelope(
            self,
            *,
            action: str,
            stage: str,
            summary: str,
            data: dict[str, Any] | None = None,
            warnings: tuple[str, ...] | list[str] = (),
            ok: bool = True,
        ) -> dict[str, Any]: ...
        def _get_catalog(self) -> Catalog: ...
        def _record_log(self, message: str) -> None: ...
        def _color_source(self) -> str: ...
        def _has_color_inputs(self) -> bool: ...
        def _invalidate_headless_noise(self) -> None: ...
