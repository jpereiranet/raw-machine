"""Declarative MCP tools exposing Scientific RAW inspection, measurement, preview, and export."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from scientific_raw.mcp.controller import ScientificRawAgentController, inspect_operator_catalog
from scientific_raw.mcp.registry import McpCapabilityRegistry


class _CopyLensArgs(BaseModel):
    source: Literal["cal", "catalog"]
    target: Literal["distortion", "aberration"] = "distortion"


class _EmptyArgs(BaseModel):
    pass


class _GetTaskStatusArgs(BaseModel):
    task_id: str | None = Field(default=None, description="Optional ID of a recent task")


class _ScratchDirectoryArgs(BaseModel):
    directory: str = Field(description="Existing, writable temporary directory")


class _ListLensArgs(BaseModel):
    search: str | None = Field(
        default=None, max_length=100, description="Words the name must contain."
    )
    only_exif_matches: bool = Field(
        default=True, description="Only the ones compatible with the EXIF name."
    )
    limit: int = Field(default=50, ge=1, le=200)


class _CatalogOfflineArgs(BaseModel):
    offline: bool = Field(
        description="true: use only data already downloaded, without connections."
    )


class _UpdateCameraDataArgs(BaseModel):
    lens_id: str | None = Field(
        default=None,
        max_length=64,
        description="Lens to download in addition to those already downloaded.",
    )


class _AnalyzeLcaArgs(BaseModel):
    mode: Literal["auto", "auto_roi", "manual", "profile"] = "auto"
    roi: tuple[int, int, int, int] | None = Field(
        default=None, description="CFA ROI (x0,y0,x1,y1), end coordinates exclusive."
    )
    profile: dict[str, Any] | None = Field(
        default=None, description="Complete LCA profile and explicit geometry for manual/profile."
    )
    config: dict[str, Any] | None = Field(
        default=None,
        description="Explicit Config settings; ROI extrapolation requires authorization in allow_roi_extrapolation.",
    )
    interpolation: Literal["bilinear", "catmull_rom", "lanczos3"] = "catmull_rom"
    dtype: Literal["float64", "float32"] = "float64"


class _InspectRawArgs(BaseModel):
    raw_path: str | None = Field(
        default=None,
        description="Path of the RAW file to inspect (the loaded RAW if omitted).",
    )


class _AuditCaptureArgs(BaseModel):
    manifest: dict[str, Any] = Field(description="CAL manifest with device and acquisition")
    raw_path: str | None = Field(default=None, description="Target RAW; the loaded one by default")


class _RecipePathArgs(BaseModel):
    recipe_path: str = Field(description="Path of the .recipe document")


class _SaveRecipeArgs(BaseModel):
    recipe_path: str | None = Field(
        default=None, description=".recipe path; by default, the name and folder of the RAW"
    )


class _LoadRecipeArgs(_RecipePathArgs):
    accepted_recipe_sha256: str = Field(description="Recipe hash shown by the accepted audit")
    accepted_capture_sha256: str = Field(description="RAW hash shown by the accepted audit")
    accepted_current_manifest_sha256: str | None = Field(
        description="Hash of the reviewed session CAL, or null"
    )
    accept_deviations: bool = Field(
        default=False, description="Explicit acceptance of conditions and discrepancies"
    )
    apply_crop: bool = Field(
        default=False,
        description=(
            "Take the recipe crop even if it was drawn on another capture of the same sensor "
            "size. Its own capture always gets it; otherwise it is left out."
        ),
    )


class _LoadRawArgs(BaseModel):
    raw_path: str = Field(description="Path of the RAW/DNG file to load into the session.")
    render_preview: bool = Field(
        default=True,
        description="If True, builds the fast preview right after loading.",
    )


class _LoadManifestArgs(BaseModel):
    manifest_path: str = Field(description="Path of the calibration JSON file (*.cal).")


class _LoadDcpArgs(BaseModel):
    profile_path: str = Field(description="Path of the external DCP file (*.dcp).")


class _ClearCalibrationArgs(BaseModel):
    clear_manifest: bool = Field(default=True, description="Clear the calibration JSON.")
    clear_profile: bool = Field(default=True, description="Clear the external DCP.")


class _ValidateCalibrationArgs(BaseModel):
    manifest_path: str | None = Field(default=None, description="Optional JSON path.")
    profile_path: str | None = Field(default=None, description="Optional DCP path.")
    raw_path: str | None = Field(default=None, description="Optional RAW path.")
    mode: Literal["strict", "standard"] | None = Field(
        default=None, description="Validation mode ('strict' or 'standard')."
    )


class _EvaluateNoiseArgs(BaseModel):
    baseline_only: bool = Field(
        default=False, description="Measure the chart without applying noise reduction."
    )


class _GetPreviewDataArgs(BaseModel):
    include_image: bool = Field(
        default=False,
        description=(
            "Include the preview PNG encoded in base64. It is in sensor orientation, like every "
            "coordinate; 'framing' says how the GUI shows it."
        ),
    )
    max_dimension: int = Field(
        default=1024, ge=1, le=4096, description="Maximum dimension of the returned image."
    )


class _GetHfpArgs(BaseModel):
    include_image: bool = False
    max_dimension: int = Field(default=1024, ge=1, le=4096)


class _SharpnessLoupeArgs(BaseModel):
    x: int | None = Field(
        default=None, ge=0, description="Column of the crop centre; the image centre by default."
    )
    y: int | None = Field(default=None, ge=0, description="Row of the crop centre.")
    size: int = Field(default=512, ge=16, le=2048, description="Side of the crop in image pixels.")
    original: bool = Field(
        default=False, description="Return the crop without sharpening for comparison."
    )
    include_image: bool = True


class _GetChartRegionsArgs(BaseModel):
    include_masks: bool = Field(default=False, description="Include binary masks packed as base64.")


class _MeasurePreviewPointArgs(BaseModel):
    x: int = Field(ge=0, description="X coordinate in the superpixel preview.")
    y: int = Field(ge=0, description="Y coordinate in the superpixel preview.")
    color_space: Literal["srgb", "adobe_rgb", "prophoto"] = "srgb"


class _SetPreviewViewArgs(BaseModel):
    histogram_channel: Literal["luminance", "rgb", "r", "g", "b"] | None = None
    histogram_scale: Literal["srgb", "adobe_rgb", "prophoto", "gamma_2_2", "linear"] | None = None
    selected_patches: bool | None = None
    histogram_scope: Literal["full", "selection", "hfp"] | None = None
    zoom_percent: float | None = Field(default=None, ge=20, le=300)
    fit: bool = False
    chart_hidden: bool | None = None


class _UpdateParametersArgs(BaseModel):
    mode: Literal["strict", "standard"] | None = Field(
        default=None, description="Execution mode ('strict' or 'standard')."
    )
    wb_mode: Literal["evaluator", "measured", "camera"] | None = Field(
        default=None, description="White balance source."
    )
    color_source: Literal["auto", "cal", "dcp", "catalog"] | None = Field(
        default=None,
        description="Color source: auto (CAL, then DCP; without them and outside strict mode, the downloaded database), cal, dcp or catalog (camera data already downloaded).",
    )
    apply_hue_sat_map: bool | None = Field(default=None, description="Apply the profile HueSatMap.")
    apply_look_table: bool | None = Field(default=None, description="Apply the DCP LookTable.")
    apply_tone_curve: bool | None = Field(
        default=None,
        description="'profile' tone source: profile curve (.cal/DCP). Excludes the chart tone adjustment.",
    )
    apply_baseline_exposure: bool | None = Field(
        default=None,
        description="Apply BaselineExposure (DNG or database) and the profile offset; standard mode.",
    )
    demosaicing: str | None = Field(
        default=None,
        description="Demosaicing algorithm ('malvar2004', 'bilinear', 'superpixel', 'menon2007', 'mlri', 'dlmmse2005', 'ari', 'dcb', 'ahd', 'vng4').",
    )
    demosaicing_params: dict[str, Any] | None = Field(
        default=None,
        description="Options of the demosaicing method; see demosaicing_options in get_parameters. Unknown names are rejected, options of another method are dropped and null restores the engine default.",
    )
    denoise_radius: int | None = Field(
        default=None, ge=0, le=18, description="Even RAW search radius [0..18]."
    )
    denoise_strength: float | None = Field(
        default=None, ge=0.0, le=1.0, description="Blend strength [0..1]."
    )
    denoise_h: float | None = Field(default=None, ge=0.1, le=4, description="Selectividad CFA-NLM.")
    denoise_patch_size: int | None = Field(
        default=None, ge=1, le=31, description="Odd RAW patch size."
    )
    denoise_source: Literal["AUTO", "MANIFEST", "MANUAL", "EXTERNAL"] | None = Field(
        default=None,
        description="Noise source: AUTO (compatible CAL, then the database already downloaded), MANIFEST (CAL only), EXTERNAL (database only) or MANUAL.",
    )
    denoise_catalog: bool | None = Field(
        default=None,
        description="In AUTO, also allows downloading missing camera data (only make and model are sent to the service).",
    )
    denoise_sigma_r: float | None = Field(default=None, ge=0, le=1)
    denoise_sigma_g1: float | None = Field(default=None, ge=0, le=1)
    denoise_sigma_g2: float | None = Field(default=None, ge=0, le=1)
    denoise_sigma_b: float | None = Field(default=None, ge=0, le=1)
    denoise_signal_min: float | None = Field(default=None, ge=0, le=16)
    denoise_signal_max: float | None = Field(default=None, ge=0, le=16)
    sharpen_amount: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Multiscale sharpening: amount; 0 leaves the image untouched. Standard mode only; not shown in the fast preview.",
    )
    crop_enabled: bool | None = Field(
        default=None,
        description=(
            "Crop what is shown and exported; false returns to the whole image. Sending any "
            "crop_* rectangle field turns it on."
        ),
    )
    crop_left: float | None = Field(
        default=None,
        ge=0,
        lt=1,
        description="Left edge of the crop as a fraction of the sensor width (not of the turned image).",
    )
    crop_top: float | None = Field(
        default=None, ge=0, lt=1, description="Top edge as a fraction of the sensor height."
    )
    crop_width: float | None = Field(
        default=None, gt=0, le=1, description="Width as a fraction of the sensor width."
    )
    crop_height: float | None = Field(
        default=None,
        gt=0,
        le=1,
        description=(
            "Height as a fraction of the sensor height. At least 16 sensor pixels per side. "
            "Aspect ratio presets are a GUI aid: compute the rectangle from get_parameters "
            "or the framing block."
        ),
    )
    rotate_quarter_turns: int | None = Field(
        default=None,
        ge=0,
        le=3,
        description=(
            "Clockwise quarter turns added to the capture orientation: 0, 1 (90), 2 (180) or "
            "3 (270). Affects what the window shows and what is exported; data, coordinates and "
            "measurements stay on the sensor. Back to 0 when another RAW is loaded."
        ),
    )
    sharpen_method: Literal["multiscale"] | None = Field(
        default=None, description="Sharpening method."
    )
    sharpen_radius: float | None = Field(
        default=None, ge=0.5, le=2, description="Radius of the detail to reinforce (px)."
    )
    sharpen_noise_threshold: float | None = Field(
        default=None,
        ge=0,
        le=5,
        description="Leaves untouched any detail below this multiple of the noise.",
    )
    sharpen_halo_limit: float | None = Field(
        default=None, ge=0, le=1, description="Overshoot control at edges; 1 allows none."
    )
    compute_device: Literal["gpu", "cpu"] | None = Field(
        default=None,
        description="Compute device for every process in this session: GPU (NVIDIA CUDA, default) or CPU. Not saved in recipes and does not change the user's saved preference. On the GPU: preview, CFA noise reduction and chromatic aberration; bilinear/Malvar demosaicing and color only with target_dtype=float32.",
    )
    lca_enabled: bool | None = Field(default=None, description="Enable LCA correction.")
    lca_domain: Literal["cfa"] | None = Field(default=None, description="Dominio LCA CFA.")
    lca_method: Literal["auto", "manual"] | None = Field(
        default=None, description="LCA estimated from the image or with the manual coefficients."
    )
    lca_red_1: float | None = Field(
        default=None,
        ge=-20,
        le=20,
        description="Manual LCA of red: displacement at the corner, r term (px).",
    )
    lca_red_3: float | None = Field(
        default=None, ge=-20, le=20, description="Red, r^3 term (px at the corner)."
    )
    lca_red_5: float | None = Field(
        default=None, ge=-20, le=20, description="Red, r^5 term (px at the corner)."
    )
    lca_blue_1: float | None = Field(
        default=None, ge=-20, le=20, description="Manual LCA of blue: r term (px at the corner)."
    )
    lca_blue_3: float | None = Field(
        default=None, ge=-20, le=20, description="Blue, r^3 term (px at the corner)."
    )
    lca_blue_5: float | None = Field(
        default=None, ge=-20, le=20, description="Blue, r^5 term (px at the corner)."
    )
    aberration_source: Literal["off", "auto", "profile", "cal", "manual"] | None = Field(
        default=None,
        description="Chromatic aberration source, as the selector of the Optics panel. Changing it turns that correction off unless aberration_apply is given.",
    )
    distortion_source: Literal["off", "profile", "cal", "manual"] | None = Field(
        default=None,
        description="Distortion and vignetting source, as the selector of the Optics panel. Changing it turns that correction off unless distortion_apply is given.",
    )
    lens_enabled: bool | None = Field(
        default=None, description="Authorize the lens correction (disabled until requested)."
    )
    lens_source: Literal["auto", "cal", "catalog", "manual"] | None = Field(
        default=None,
        description="Lens source: auto (CAL per component and the rest from the chosen lens), cal (CAL only) or catalog (database only).",
    )
    lens_id: str | None = Field(
        default=None,
        max_length=64,
        description="Catalog ID (see list_lens_profiles), or 'cal' for the lens of the loaded CAL.",
    )
    lens_k1: float | None = Field(
        default=None,
        ge=-0.5,
        le=0.5,
        description="Manual lens: r^2 radial distortion (radius normalized by the half diagonal; <0 corrects barrel).",
    )
    lens_k2: float | None = Field(
        default=None, ge=-0.5, le=0.5, description="Manual lens: r^4 radial distortion."
    )
    lens_k3: float | None = Field(
        default=None, ge=-0.5, le=0.5, description="Manual lens: r^6 radial distortion."
    )
    lens_p1: float | None = Field(
        default=None, ge=-0.1, le=0.1, description="Manual lens: tangential decentring p1."
    )
    lens_p2: float | None = Field(
        default=None, ge=-0.1, le=0.1, description="Manual lens: tangential decentring p2."
    )
    lens_center_x: float | None = Field(
        default=None,
        ge=-0.2,
        le=0.2,
        description="Manual lens: horizontal shift of the optical centre (half diagonals).",
    )
    lens_center_y: float | None = Field(
        default=None,
        ge=-0.2,
        le=0.2,
        description="Manual lens: vertical shift of the optical centre (half diagonals).",
    )
    lens_scale: float | None = Field(
        default=None,
        ge=0.7,
        le=1.3,
        description="Manual lens: scale of the corrected image (>1 magnifies).",
    )
    lens_vig_1: float | None = Field(
        default=None,
        ge=-0.45,
        le=0.45,
        description="Manual lens: r^2 vignetting of the light falloff (<0 brightens the corners).",
    )
    lens_vig_2: float | None = Field(
        default=None,
        ge=-0.45,
        le=0.45,
        description="Manual lens: r^4 vignetting of the light falloff.",
    )
    lens_distortion: bool | None = Field(default=None, description="Correct distortion.")
    lens_tca: bool | None = Field(default=None, description="Correct lateral chromatic aberration.")
    tca_source: Literal["lens_source", "auto", "cal", "catalog"] | None = Field(
        default=None,
        description="Source of the profile aberration; lens_source follows the geometry.",
    )
    optics_apply: bool | None = Field(
        default=None,
        description="Shortcut that sets aberration_apply and distortion_apply together.",
    )
    aberration_apply: bool | None = Field(
        default=None, description="Apply the aberration source (Aberration tab), LCA included."
    )
    distortion_apply: bool | None = Field(
        default=None, description="Apply distortion and vignetting (Distortion tab)."
    )
    lens_vignetting: bool | None = Field(default=None, description="Correct vignetting.")
    exposure_ev: float | None = Field(
        default=None,
        ge=-4.0,
        le=4.0,
        description="Exposure [-4..4 EV]: linear gain 2^EV in preview and export.",
    )
    target_dtype: Literal["float64", "float32"] | None = Field(
        default=None, description="Internal precision ('float64' or 'float32')."
    )
    output_format: Literal["tiff", "jpeg"] | None = Field(
        default=None, description="Export format ('tiff' or 'jpeg')."
    )
    color_space: (
        Literal[
            "xyz_d50",
            "srgb_linear",
            "srgb",
            "adobe_rgb_linear",
            "adobe_rgb",
            "prophoto_linear",
            "prophoto",
        ]
        | None
    ) = Field(default=None, description="Output color space.")
    encoding: Literal["float32", "uint16", "uint8"] | None = Field(
        default=None, description="Output bit encoding."
    )
    jpeg_quality: int | None = Field(
        default=None, ge=1, le=100, description="Calidad JPEG [1..100]."
    )
    export_report_json: bool | None = Field(
        default=None,
        description="Obsolete, accepted for compatibility and has no effect: the sidecar is always written.",
    )


class _SelectChartRoiArgs(BaseModel):
    chart_id: str | None = Field(
        default=None,
        description="Chart ID in the catalog (e.g. 'classic', 'colorchecker_sg', 'gs').",
    )
    auto_detect: bool = Field(
        default=False,
        description="If True, tries to detect a ColorChecker Classic automatically.",
    )
    corners: list[list[float]] | None = Field(
        default=None,
        description=(
            "Optional list of 4 corners [[x,y], ...] (TL, TR, BR, BL of the chart) in preview "
            "coordinates, which are those of the sensor even when the GUI shows the image turned."
        ),
    )
    angle: float | None = Field(
        default=None,
        description="Optional clockwise angle of the ROI, as seen on the upright image.",
    )
    orientation: Literal[0, 90, 180, 270] | None = Field(
        default=None,
        description=(
            "Clockwise orientation of the chart inside the ROI (reassigns patches). If omitted, the "
            "current one is kept, except that auto_detect turns it a quarter when the chart lies "
            "sideways. If it is the only change, the existing ROI is rotated without placing it again."
        ),
    )


class _LoadCgatsArgs(BaseModel):
    cgats_path: str | None = Field(
        default=None, description="Path of the CGATS file (*.txt, *.cgats, *.ti3, *.it8)."
    )
    use_manifest: bool = Field(
        default=False,
        description="If True, goes back to the Lab references of the calibration JSON.",
    )


class _MeasureChartArgs(BaseModel):
    color_space: Literal["srgb", "adobe_rgb", "prophoto"] | None = Field(
        default=None, description="Provisional linear RGB space for the measurement table."
    )
    switch_tab: bool = Field(
        default=True, description="Switch to the Measurements tab in the GUI automatically."
    )


class _ApplyToggleArgs(BaseModel):
    apply: bool = Field(
        default=True, description="Enable (True) or disable (False) the adjustment."
    )
    reset: bool = Field(default=False, description="If True, discards the candidate and resets.")


class _DiagnoseToneArgs(BaseModel):
    tone_model: Literal["pchip", "scalar_gain"] | None = Field(
        default=None, description="Tone model ('pchip' or 'scalar_gain')."
    )


class _DevelopExportArgs(BaseModel):
    output_path: str = Field(description="Output path of the TIFF or JPEG file.")
    report_path: str | None = Field(
        default=None, description="Optional path of the metadata sidecar (default: <output>.json)."
    )
    save_report_json: bool | None = Field(
        default=None,
        description="The metadata sidecar (<output>.json) is always written; only False skips it in this call.",
    )
    lca_options: dict[str, Any] | None = Field(
        default=None,
        description="Explicit LCA options for this export: mode, roi, profile, config and interpolation; enables LCA without changing the session.",
    )


class _BatchSpecArgs(BaseModel):
    job_spec: dict[str, Any] = Field(
        description="Declarative BatchJobSpec (recipe_path, input, output, resample, proxy, policy, execution)."
    )


class _BatchIdArgs(BaseModel):
    batch_id: str | None = Field(
        default=None,
        description="Optional batch identifier; if omitted, queries or cancels the active or most recent batch.",
    )


_DetailMap = Literal[
    "fine_band_energy", "very_fine", "fine", "medium", "coarse", "hfer", "centroid", "state"
]


class _AnalyzeDetailArgs(BaseModel):
    stage: Literal["capture", "developed"] = Field(
        default="capture",
        description="capture: camera green after demosaicing, without noise reduction, optics or profile. developed: linear luminance after all current adjustments. Their values are not comparable.",
    )
    window: Literal[64, 128, 256] = Field(
        default=128, description="Window side in pixels; step of half a window."
    )


class _GetDetailArgs(BaseModel):
    window_row: int | None = Field(
        default=None, ge=0, description="Row of the window to detail (together with window_column)."
    )
    window_column: int | None = Field(
        default=None, ge=0, description="Column of the window to detail."
    )
    map_name: _DetailMap | None = Field(
        default=None, description="Numeric map to return; values that cannot be assessed are null."
    )


class _ExportDetailArgs(BaseModel):
    output_path: str = Field(
        description="Path of the .json report; the .npz and .png are written next to it."
    )
    map_name: _DetailMap = Field(default="fine_band_energy", description="Map drawn in the PNG.")
    scale_low: float | None = Field(
        default=None,
        description="Lower limit of a fixed scale (with scale_high); if omitted, the scale is relative to the image.",
    )
    scale_high: float | None = Field(default=None, description="Upper limit of a fixed scale.")
    opacity: float = Field(
        default=0.65, ge=0.0, le=1.0, description="Opacity of the map over the image."
    )
    overwrite: bool = Field(default=False, description="Allow replacing existing files.")


class _SelectGuiTabArgs(BaseModel):
    preview_tab: (
        Literal["preview", "hfp", "measurements", "delta_e", "oecf", "wb", "lca", "noise", "detail"]
        | None
    ) = Field(default=None, description="Main tab of the preview/analysis area.")
    accordion_section: str | None = Field(
        default=None,
        description="Key of the sidebar section to expand ('input', 'color_wb', 'tone', 'demosaicing', 'optics', 'noise', 'sharpness', 'framing', 'precision', 'export').",
    )


class _GetConsoleLogsArgs(BaseModel):
    max_lines: int = Field(default=80, ge=1, le=500, description="Maximum number of lines.")


class _HighlightUiElementsArgs(BaseModel):
    element_ids: list[str] = Field(
        default_factory=list,
        description="List of semantic element_id values (see the raw-machine://ui/elements resource).",
    )
    mode: str = Field(
        default="review",
        description="Highlight style: 'review' (amber), 'warning' (red), 'active' (cyan), 'ok' (green) or 'clear'.",
    )
    section_key: str | None = Field(
        default=None, description="Accordion section to expand if 'Follow agent' is enabled."
    )
    note: str | None = Field(default=None, description="Note added to the control tooltip.")
    clear_previous: bool = Field(default=False, description="Clear previous highlights.")
    pulse: bool = Field(default=True, description="Show an animated halo on the control.")


class _ClearUiHighlightsArgs(BaseModel):
    element_ids: list[str] | None = Field(
        default=None, description="Optional list of element_id to clear (None = all)."
    )


def register_default_tools(
    registry: McpCapabilityRegistry,
    controller: ScientificRawAgentController,
) -> None:
    """Register all Scientific RAW tools on the MCP capability registry."""

    registry.register_tool(
        name="get_task_status",
        description="Returns the active supervised task and the last finished one.",
        args_model=_GetTaskStatusArgs,
        handler=lambda args: controller._envelope(
            action="get_task_status",
            stage="session",
            summary="Task status",
            data=controller.session.tasks.snapshot(args.get("task_id")),
        ),
        stage="session",
        read_only=True,
        tags=("session", "task"),
    )
    registry.register_tool(
        name="get_chart_diagnostics",
        description="Returns the WB and tone candidates and evidence of the chart.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_chart_diagnostics(),
        stage="chart",
        read_only=True,
        tags=("chart", "diagnostics"),
    )

    registry.register_tool(
        name="render_high_fidelity_preview",
        description="Builds the HFP with the export parameters.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.render_high_fidelity_preview(),
        stage="preview",
        read_only=False,
        tags=("preview", "hfp"),
    )
    registry.register_tool(
        name="get_high_fidelity_preview",
        description="Returns the HFP status, data and optional PNG.",
        args_model=_GetHfpArgs,
        handler=lambda args: controller.get_high_fidelity_preview(**args),
        stage="preview",
        read_only=True,
        tags=("preview", "hfp"),
    )

    registry.register_tool(
        name="render_sharpness_loupe",
        description="100 % crop of the export development with the session sharpening (sharpen_*). The first call develops the whole image; with the window open it may answer 'running' and must be repeated. Requires standard mode and a profile.",
        args_model=_SharpnessLoupeArgs,
        handler=lambda args: controller.render_sharpness_loupe(**args),
        stage="detail",
        read_only=False,
        tags=("detail", "sharpen", "preview"),
    )

    registry.register_tool(
        name="get_scratch_settings",
        description="Returns the temporary directory and the active jobs.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_scratch_settings(),
        stage="session",
        read_only=True,
        tags=("scratch",),
    )
    registry.register_tool(
        name="set_scratch_directory",
        description="Sets the persistent temporary directory.",
        args_model=_ScratchDirectoryArgs,
        handler=lambda args: controller.set_scratch_directory(**args),
        stage="session",
        read_only=False,
        tags=("scratch",),
    )

    registry.register_tool(
        name="get_session_overview",
        description=(
            "Returns the complete state of the current Scientific RAW session: RAW file, manifest/DCP, "
            "calibration resolution, parameters, preview, chart and Metron CSK."
        ),
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_session_overview(),
        stage="session",
        read_only=True,
        tags=("session", "overview"),
    )

    registry.register_tool(
        name="get_parameters",
        description="Reads the active processing/export parameters and their valid domains.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_parameters(),
        stage="parameters",
        read_only=True,
        tags=("parameters",),
    )

    registry.register_tool(
        name="update_parameters",
        description=(
            "Updates processing and export parameters (strict/standard mode, wb_mode, DCP layers, "
            "demosaicing, noise, LCA, exposure, float64/float32 precision, TIFF/JPEG format, color "
            "space) and synchronizes the GUI."
        ),
        args_model=_UpdateParametersArgs,
        handler=lambda args: controller.update_parameters(**args),
        stage="parameters",
        read_only=False,
        tags=("parameters", "config"),
    )

    registry.register_tool(
        name="list_operators",
        description="Lists every registered scientific operator, with its domains and parameters.",
        args_model=_EmptyArgs,
        handler=lambda _args: {"operators": inspect_operator_catalog()},
        stage="catalog",
        read_only=True,
        tags=("catalog", "operators"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="inspect_raw",
        description="Inspects the metadata and CFA layout of a RAW file without changing the session.",
        args_model=_InspectRawArgs,
        handler=lambda args: controller.inspect_raw(**args),
        stage="input",
        read_only=True,
        tags=("input", "raw"),
    )

    registry.register_tool(
        name="audit_capture_conditions",
        description="Compares the conditions of a CAL with a RAW without authorizing corrections.",
        args_model=_AuditCaptureArgs,
        handler=lambda args: controller.audit_capture_conditions(**args),
        stage="input",
        read_only=True,
        tags=("input", "raw", "calibration"),
    )

    registry.register_tool(
        name="save_develop_recipe",
        description="Saves the adjustments in a .recipe, with the CAL or without it (color from a DCP or from the database).",
        args_model=_SaveRecipeArgs,
        handler=lambda args: controller.save_develop_recipe(**args),
        stage="calibration",
        read_only=False,
        tags=("recipe", "calibration"),
    )
    registry.register_tool(
        name="inspect_develop_recipe",
        description="Verifies and describes a recipe without applying it.",
        args_model=_RecipePathArgs,
        handler=lambda args: controller.inspect_develop_recipe(**args),
        stage="calibration",
        read_only=True,
        tags=("recipe", "calibration"),
    )
    registry.register_tool(
        name="audit_develop_recipe",
        description="Compares a verified recipe with the current RAW and CAL without applying it.",
        args_model=_RecipePathArgs,
        handler=lambda args: controller.audit_develop_recipe(**args),
        stage="calibration",
        read_only=True,
        tags=("recipe", "calibration", "audit"),
    )

    registry.register_tool(
        name="load_develop_recipe",
        description="Loads a recipe after the audit and its hashes are explicitly accepted.",
        args_model=_LoadRecipeArgs,
        handler=lambda args: controller.load_develop_recipe(**args),
        stage="calibration",
        read_only=False,
        tags=("recipe", "calibration"),
    )

    registry.register_tool(
        name="load_raw_file",
        description="Loads a RAW/DNG, finds and validates the CAL of the same name and builds the preview if possible.",
        args_model=_LoadRawArgs,
        handler=lambda args: controller.load_raw_file(**args),
        stage="input",
        read_only=False,
        tags=("input", "raw"),
    )

    registry.register_tool(
        name="load_calibration_manifest",
        description="Loads and validates a calibration JSON manifest (*.cal). Removes the loaded DCP, except the one a .cal without an embedded profile needs.",
        args_model=_LoadManifestArgs,
        handler=lambda args: controller.load_calibration_manifest(**args),
        stage="calibration",
        read_only=False,
        tags=("input", "calibration", "json"),
    )

    registry.register_tool(
        name="load_dcp_profile",
        description=(
            "Loads and validates a binary DCP profile (*.dcp). Removes the loaded CAL, unless it is a "
            ".cal without an embedded profile made with this DCP. Not loaded if the CAL already carries "
            "that same profile."
        ),
        args_model=_LoadDcpArgs,
        handler=lambda args: controller.load_dcp_profile(**args),
        stage="calibration",
        read_only=False,
        tags=("input", "calibration", "dcp"),
    )

    registry.register_tool(
        name="clear_calibration_sources",
        description="Clears the JSON manifest and/or the DCP profile of the active session.",
        args_model=_ClearCalibrationArgs,
        handler=lambda args: controller.clear_calibration_sources(**args),
        stage="calibration",
        read_only=False,
        tags=("input", "calibration"),
    )

    registry.register_tool(
        name="validate_calibration",
        description="Runs the formal JSON/DCP/RAW compatibility validation without exporting.",
        args_model=_ValidateCalibrationArgs,
        handler=lambda args: controller.validate_calibration(**args),
        stage="calibration",
        read_only=True,
        tags=("calibration", "validation"),
    )

    registry.register_tool(
        name="render_preview",
        description="Builds or refreshes the fast preview (superpixel float32) and the histogram.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.render_preview(),
        stage="preview",
        read_only=False,
        tags=("preview",),
    )

    registry.register_tool(
        name="measure_preview_point",
        description="Measures a preview point and its native CFA cell.",
        args_model=_MeasurePreviewPointArgs,
        handler=lambda args: controller.measure_preview_point(**args),
        stage="preview",
        read_only=True,
        tags=("preview", "measurement"),
    )
    registry.register_tool(
        name="set_preview_view",
        description="Sets the histogram, zoom and chart visibility in the GUI.",
        args_model=_SetPreviewViewArgs,
        handler=lambda args: controller.set_preview_view(**args),
        stage="preview",
        read_only=False,
        tags=("preview", "histogram", "ui"),
    )
    registry.register_tool(
        name="get_preview_data",
        description="Returns the preview statistics, histogram and optional PNG.",
        args_model=_GetPreviewDataArgs,
        handler=lambda args: controller.get_preview_data(**args),
        stage="preview",
        read_only=True,
        tags=("preview", "histogram"),
    )
    registry.register_tool(
        name="get_chart_regions",
        description="Returns the chart ROI, polygons and optional masks.",
        args_model=_GetChartRegionsArgs,
        handler=lambda args: controller.get_chart_regions(**args),
        stage="chart",
        read_only=True,
        tags=("chart", "roi", "masks"),
    )
    registry.register_tool(
        name="get_chart_analysis",
        description="Returns the OECF, WB and ΔE series of the measured chart.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_chart_analysis(),
        stage="chart",
        read_only=True,
        tags=("chart", "oecf", "wb"),
    )
    registry.register_tool(
        name="evaluate_noise_chart",
        description="Starts the local noise test on the neutral chart.",
        args_model=_EvaluateNoiseArgs,
        handler=lambda args: controller.evaluate_noise_chart(**args),
        stage="noise",
        read_only=False,
        tags=("noise", "chart", "analysis"),
    )
    registry.register_tool(
        name="get_noise_diagnostics",
        description="Returns the status and full results of the noise test.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_noise_diagnostics(),
        stage="noise",
        read_only=True,
        tags=("noise", "diagnostics"),
    )
    registry.register_tool(
        name="cancel_noise_chart",
        description="Cancels the running local noise test.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.cancel_noise_chart(),
        stage="noise",
        read_only=False,
        tags=("noise", "cancellation"),
    )
    registry.register_tool(
        name="analyze_detail",
        description="Starts the spectral detail analysis (energy per band in windows, with validity states) of the loaded RAW. It does not measure focus or modify the image.",
        args_model=_AnalyzeDetailArgs,
        handler=lambda args: controller.analyze_detail(**args),
        stage="detail",
        read_only=False,
        tags=("detail", "analysis"),
    )
    registry.register_tool(
        name="get_detail_analysis",
        description="Returns the status (including 'stale'), the versioned report and, if requested, a window or a numeric map of the detail analysis.",
        args_model=_GetDetailArgs,
        handler=lambda args: controller.get_detail_analysis(**args),
        stage="detail",
        read_only=True,
        tags=("detail", "diagnostics"),
    )
    registry.register_tool(
        name="cancel_detail_analysis",
        description="Cancels the running detail analysis.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.cancel_detail_analysis(),
        stage="detail",
        read_only=False,
        tags=("detail", "cancellation"),
    )
    registry.register_tool(
        name="export_detail_analysis",
        description="Exports the detail analysis to JSON, NPZ and PNG without overwriting unless requested.",
        args_model=_ExportDetailArgs,
        handler=lambda args: controller.export_detail_analysis(**args),
        stage="detail",
        read_only=False,
        tags=("detail", "export"),
    )

    registry.register_tool(
        name="list_lens_profiles",
        description="Lists the catalog lenses for the camera of the loaded RAW (only make and model are sent). The choice is applied with lens_id and lens_enabled.",
        args_model=_ListLensArgs,
        handler=lambda args: controller.list_lens_profiles(**args),
        stage="optics",
        read_only=True,
        tags=("optics", "lens", "catalog"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="get_camera_data_status",
        description="Reports which camera data are downloaded for the loaded RAW, their date and whether offline mode is on. Does not connect.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_camera_data_status(),
        stage="input",
        read_only=True,
        tags=("catalog", "cache"),
    )
    registry.register_tool(
        name="update_camera_data",
        description="Downloads again the camera data and the lenses in use (only make, model and lens ID are sent). Applies nothing; a loaded recipe keeps its data.",
        args_model=_UpdateCameraDataArgs,
        handler=lambda args: controller.update_camera_data(**args),
        stage="input",
        read_only=False,
        tags=("catalog", "cache"),
        run_on_main_thread=False,
    )
    registry.register_tool(
        name="set_catalog_offline",
        description="Turns the offline mode of the camera data on or off for this session.",
        args_model=_CatalogOfflineArgs,
        handler=lambda args: controller.set_catalog_offline(**args),
        stage="input",
        read_only=False,
        tags=("catalog", "cache"),
    )

    registry.register_tool(
        name="copy_manual_lens",
        description="Copies to the manual controls, from the CAL lens or the chosen catalog lens, the geometry and vignetting (profiles other than Adobe rectilinear are fitted approximately) or the chromatic aberration (approximate).",
        args_model=_CopyLensArgs,
        handler=lambda args: controller.copy_manual_lens(**args),
        stage="optics",
        read_only=False,
        tags=("optics", "lens"),
    )

    registry.register_tool(
        name="estimate_manual_lca",
        description="Estimates the LCA of the loaded RAW and, if valid, writes it into the manual coefficients.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.estimate_manual_lca(),
        stage="optics",
        read_only=False,
        tags=("optics", "lca"),
    )

    registry.register_tool(
        name="analyze_manual_lca",
        description="Measures the edges of the loaded RAW before and after the current manual LCA coefficients, applied or not. In the window it runs in the background: read get_lca_diagnostics until analyzing is false.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.analyze_manual_lca(),
        stage="optics",
        read_only=False,
        tags=("optics", "lca", "diagnostics"),
    )

    registry.register_tool(
        name="get_lca_diagnostics",
        description="Reads the full LCA diagnostics of the last available preview, including profile and observations.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_lca_diagnostics(),
        stage="optics",
        read_only=True,
        tags=("optics", "lca", "diagnostics"),
    )

    registry.register_tool(
        name="analyze_lca",
        description="Analyzes the loaded RAW without changing the session or exporting: auto, auto_roi, manual or profile modes; returns observations, profile and verification.",
        args_model=_AnalyzeLcaArgs,
        handler=lambda args: controller.analyze_lca(**args),
        stage="optics",
        read_only=True,
        tags=("optics", "lca", "analysis"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="list_chart_catalog",
        description="Lists the charts available in the internal measurement catalog.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.list_chart_catalog(),
        stage="chart",
        read_only=True,
        tags=("chart", "catalog"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="select_chart_and_place_roi",
        description="Selects a chart from the catalog and places, rotates or autodetects its ROI on the preview.",
        args_model=_SelectChartRoiArgs,
        handler=lambda args: controller.select_chart_and_place_roi(**args),
        stage="chart",
        read_only=False,
        tags=("chart", "roi"),
    )

    registry.register_tool(
        name="load_cgats_reference",
        description="Loads a CGATS file as reference or restores the reference of the JSON manifest.",
        args_model=_LoadCgatsArgs,
        handler=lambda args: controller.load_cgats_reference(**args),
        stage="chart",
        read_only=False,
        tags=("chart", "cgats"),
    )

    registry.register_tool(
        name="measure_chart_cfa",
        description="Measures the CFA DN and provisional RGB/Lab/ΔE00 of every patch of the chart.",
        args_model=_MeasureChartArgs,
        handler=lambda args: controller.measure_chart_cfa(**args),
        stage="chart",
        read_only=False,
        tags=("chart", "measurement"),
    )

    registry.register_tool(
        name="get_chart_measurements",
        description="Returns the current measurements per patch and the ΔE00 statistics summary.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_chart_measurements(),
        stage="chart",
        read_only=True,
        tags=("chart", "measurement"),
    )

    registry.register_tool(
        name="diagnose_chart_wb",
        description="Estimates an experimental neutral WB proposal from the measured chart.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.diagnose_chart_wb(),
        stage="color_wb",
        read_only=False,
        tags=("chart", "wb"),
    )

    registry.register_tool(
        name="apply_chart_wb",
        description="Applies, disables or resets the chart WB candidate (requires 'standard' mode).",
        args_model=_ApplyToggleArgs,
        handler=lambda args: controller.apply_chart_wb(**args),
        stage="color_wb",
        read_only=False,
        tags=("chart", "wb"),
    )

    registry.register_tool(
        name="diagnose_chart_tone",
        description="Estimates a PCHIP curve or an experimental scalar tone gain on the measured chart.",
        args_model=_DiagnoseToneArgs,
        handler=lambda args: controller.diagnose_chart_tone(**args),
        stage="tone",
        read_only=False,
        tags=("chart", "tone"),
    )

    registry.register_tool(
        name="apply_chart_tone",
        description="Applies, disables or resets the chart tone adjustment (requires 'standard' mode).",
        args_model=_ApplyToggleArgs,
        handler=lambda args: controller.apply_chart_tone(**args),
        stage="tone",
        read_only=False,
        tags=("chart", "tone"),
    )

    registry.register_tool(
        name="get_export_status",
        description="Returns the status and report of the last GUI or MCP export.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_export_status(),
        stage="export",
        read_only=True,
        tags=("export", "status"),
    )
    registry.register_tool(
        name="cancel_task",
        description=(
            "Asks the running task to stop. Cancellation is cooperative: the task ends at its "
            "next checkpoint, and one that has already published its output completes."
        ),
        args_model=_EmptyArgs,
        handler=lambda _args: controller.cancel_task(),
        stage="session",
        read_only=False,
        tags=("task", "cancellation"),
        run_on_main_thread=False,
    )
    registry.register_tool(
        name="cancel_export_noise",
        description="Requests cancellation of the noise stage of a GUI export.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.cancel_export_noise(),
        stage="export",
        read_only=False,
        tags=("export", "noise", "cancellation"),
    )
    registry.register_tool(
        name="develop_and_export",
        description=(
            "Runs the complete scientific pipeline (linearize → subtract_black → normalize → "
            "demosaicing → DCP → working RGB → TIFF/JPEG export + JSON report)."
        ),
        args_model=_DevelopExportArgs,
        handler=lambda args: controller.develop_and_export(**args),
        stage="export",
        read_only=False,
        tags=("develop", "export"),
    )

    registry.register_tool(
        name="audit_batch_job",
        description="Audits a BatchJobSpec batch against the RAW files of the directory without decoding pixels.",
        args_model=_BatchSpecArgs,
        handler=lambda args: controller.audit_batch_job(**args),
        stage="export",
        read_only=True,
        tags=("batch", "audit"),
        run_on_main_thread=False,
    )
    registry.register_tool(
        name="start_batch_job",
        description="Starts a BatchJobSpec batch in the background without blocking the GUI session.",
        args_model=_BatchSpecArgs,
        handler=lambda args: controller.start_batch_job(**args),
        stage="export",
        read_only=False,
        tags=("batch", "export"),
        run_on_main_thread=False,
    )
    registry.register_tool(
        name="get_batch_status",
        description="Returns the progress and counts of the active batch or the last one run.",
        args_model=_BatchIdArgs,
        handler=lambda args: controller.get_batch_status(**args),
        stage="export",
        read_only=True,
        tags=("batch", "status"),
        run_on_main_thread=False,
    )
    registry.register_tool(
        name="cancel_batch_job",
        description="Requests cooperative cancellation of the running batch.",
        args_model=_BatchIdArgs,
        handler=lambda args: controller.cancel_batch_job(**args),
        stage="export",
        read_only=False,
        tags=("batch", "cancellation"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="select_gui_tab",
        description="Switches the analysis/preview tab or expands an accordion section in the GUI.",
        args_model=_SelectGuiTabArgs,
        handler=lambda args: controller.select_gui_tab(**args),
        stage="ui",
        read_only=True,
        tags=("ui", "navigation"),
    )

    registry.register_tool(
        name="get_console_logs",
        description="Reads the last lines of the execution log and the scientific warnings of the console.",
        args_model=_GetConsoleLogsArgs,
        handler=lambda args: controller.get_console_logs(**args),
        stage="ui",
        read_only=True,
        tags=("ui", "logs"),
    )

    registry.register_tool(
        name="highlight_ui_elements",
        description=(
            "Highlights specific controls in the PySide6 GUI (border, tooltip and pulse) to guide the "
            "user without changing scientific data."
        ),
        args_model=_HighlightUiElementsArgs,
        handler=lambda args: controller.highlight_ui_elements(**args),
        stage="ui",
        read_only=True,
        tags=("ui", "highlight"),
    )

    registry.register_tool(
        name="clear_ui_highlights",
        description="Clears the visual highlights applied by the agent in the GUI.",
        args_model=_ClearUiHighlightsArgs,
        handler=lambda args: controller.clear_ui_highlights(**args),
        stage="ui",
        read_only=True,
        tags=("ui", "highlight"),
    )
