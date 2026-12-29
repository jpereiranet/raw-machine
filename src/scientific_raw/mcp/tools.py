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
    task_id: str | None = Field(default=None, description="ID opcional de tarea reciente")


class _ScratchDirectoryArgs(BaseModel):
    directory: str = Field(description="Directorio temporal existente y escribible")


class _ListLensArgs(BaseModel):
    search: str | None = Field(default=None, max_length=100, description="Palabras que debe contener el nombre.")
    only_exif_matches: bool = Field(default=True, description="Solo los compatibles con el nombre EXIF.")
    limit: int = Field(default=50, ge=1, le=200)


class _CatalogOfflineArgs(BaseModel):
    offline: bool = Field(description="true: usar solo datos ya descargados, sin conexiones.")


class _UpdateCameraDataArgs(BaseModel):
    lens_id: str | None = Field(default=None, max_length=64,
                                description="Objetivo a descargar además de los ya descargados.")


class _AnalyzeLcaArgs(BaseModel):
    mode: Literal["auto", "auto_roi", "manual", "profile"] = "auto"
    roi: tuple[int, int, int, int] | None = Field(default=None, description="ROI CFA (x0,y0,x1,y1), extremos finales exclusivos.")
    profile: dict[str, Any] | None = Field(default=None, description="Perfil LCA completo y geometría explícita para manual/profile.")
    config: dict[str, Any] | None = Field(default=None, description="Configuración explícita Config; extrapolación ROI requiere autorización en allow_roi_extrapolation.")
    interpolation: Literal["bilinear", "catmull_rom", "lanczos3"] = "catmull_rom"
    dtype: Literal["float64", "float32"] = "float64"


class _InspectRawArgs(BaseModel):
    raw_path: str | None = Field(
        default=None,
        description="Ruta al archivo RAW a inspeccionar (si se omite, usa el RAW cargado).",
    )


class _AuditCaptureArgs(BaseModel):
    manifest: dict[str, Any] = Field(description="Manifiesto CAL con device y acquisition")
    raw_path: str | None = Field(default=None, description="RAW de destino; por defecto el cargado")


class _RecipePathArgs(BaseModel):
    recipe_path: str = Field(description="Ruta del documento .recipe")


class _SaveRecipeArgs(BaseModel):
    recipe_path: str | None = Field(default=None, description="Ruta .recipe; por defecto, nombre y carpeta del RAW")


class _LoadRecipeArgs(_RecipePathArgs):
    accepted_recipe_sha256: str = Field(description="Hash de receta mostrado por la auditoría aceptada")
    accepted_capture_sha256: str = Field(description="Hash del RAW mostrado por la auditoría aceptada")
    accepted_current_manifest_sha256: str | None = Field(description="Hash del CAL de sesión revisado, o null")
    accept_deviations: bool = Field(default=False, description="Aceptación explícita de condiciones y discrepancias")


class _LoadRawArgs(BaseModel):
    raw_path: str = Field(description="Ruta al archivo RAW/DNG a cargar en la sesión.")
    render_preview: bool = Field(
        default=True,
        description="Si es True, genera inmediatamente la vista previa rápida tras cargar.",
    )


class _LoadManifestArgs(BaseModel):
    manifest_path: str = Field(description="Ruta al archivo JSON de calibración (*.cal).")


class _LoadDcpArgs(BaseModel):
    profile_path: str = Field(description="Ruta al archivo DCP externo (*.dcp).")


class _ClearCalibrationArgs(BaseModel):
    clear_manifest: bool = Field(default=True, description="Limpiar el JSON de calibración.")
    clear_profile: bool = Field(default=True, description="Limpiar el DCP externo.")


class _ValidateCalibrationArgs(BaseModel):
    manifest_path: str | None = Field(default=None, description="Ruta opcional a JSON.")
    profile_path: str | None = Field(default=None, description="Ruta opcional a DCP.")
    raw_path: str | None = Field(default=None, description="Ruta opcional a RAW.")
    mode: Literal["strict", "standard"] | None = Field(
        default=None, description="Modo de validación ('strict' o 'standard')."
    )


class _EvaluateNoiseArgs(BaseModel):
    baseline_only: bool = Field(default=False, description="Medir la carta sin aplicar reducción.")


class _GetPreviewDataArgs(BaseModel):
    include_image: bool = Field(default=False, description="Incluir PNG de preview codificado en base64.")
    max_dimension: int = Field(default=1024, ge=1, le=4096, description="Dimensión máxima de la imagen devuelta.")


class _GetHfpArgs(BaseModel):
    include_image: bool = False
    max_dimension: int = Field(default=1024, ge=1, le=4096)


class _SharpnessLoupeArgs(BaseModel):
    x: int | None = Field(default=None, ge=0, description="Columna del centro del recorte; por defecto, el centro de la imagen.")
    y: int | None = Field(default=None, ge=0, description="Fila del centro del recorte.")
    size: int = Field(default=512, ge=16, le=2048, description="Lado del recorte en píxeles de imagen.")
    original: bool = Field(default=False, description="Devolver el recorte sin enfoque para comparar.")
    include_image: bool = True


class _GetChartRegionsArgs(BaseModel):
    include_masks: bool = Field(default=False, description="Incluir máscaras binarias empaquetadas en base64.")


class _MeasurePreviewPointArgs(BaseModel):
    x: int = Field(ge=0, description="Coordenada X en la preview superpixel.")
    y: int = Field(ge=0, description="Coordenada Y en la preview superpixel.")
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
        default=None, description="Modo de ejecución ('strict' o 'standard')."
    )
    wb_mode: Literal["evaluator", "measured", "camera"] | None = Field(
        default=None, description="Origen del balance de blancos."
    )
    color_source: Literal["auto", "cal", "dcp", "catalog"] | None = Field(default=None, description="Origen del color: auto (CAL, después DCP; sin ellos y fuera de strict, la base de datos descargada), cal, dcp o catalog (datos de cámara ya descargados).")
    apply_hue_sat_map: bool | None = Field(default=None, description="Aplicar HueSatMap del perfil.")
    apply_look_table: bool | None = Field(default=None, description="Aplicar LookTable DCP.")
    apply_tone_curve: bool | None = Field(default=None, description="Fuente tonal 'profile': curva del perfil (.cal/DCP). Excluye el ajuste tonal de carta.")
    apply_baseline_exposure: bool | None = Field(
        default=None, description="Aplicar BaselineExposure (DNG o base de datos) y el offset del perfil; modo standard.")
    demosaicing: str | None = Field(
        default=None,
        description="Algoritmo de demosaicing ('malvar2004', 'bilinear', 'superpixel', 'menon2007', 'mlri', 'dlmmse2005', 'ari', 'dcb', 'ahd', 'vng4').",
    )
    demosaicing_params: dict[str, Any] | None = Field(
        default=None, description="Parámetros específicos del algoritmo de demosaicing."
    )
    denoise_radius: int | None = Field(default=None, ge=0, le=18, description="Radio RAW par de búsqueda [0..18].")
    denoise_strength: float | None = Field(
        default=None, ge=0.0, le=1.0, description="Intensidad de mezcla [0..1]."
    )
    denoise_h: float | None = Field(default=None, ge=0.1, le=4, description="Selectividad CFA-NLM.")
    denoise_patch_size: int | None = Field(default=None, ge=1, le=31, description="Tamaño RAW impar del bloque.")
    denoise_source: Literal["AUTO", "MANIFEST", "MANUAL", "EXTERNAL"] | None = Field(default=None, description="Fuente del ruido: AUTO (CAL compatible y luego base de datos ya descargada), MANIFEST (solo CAL), EXTERNAL (solo base de datos) o MANUAL.")
    denoise_catalog: bool | None = Field(default=None, description="En AUTO, permite además descargar los datos de cámara si faltan (envía solo marca y modelo al servicio).")
    denoise_backend: Literal["cpu", "gpu"] | None = Field(default=None, description="Backend de ruido; GPU usa float32 experimental.")
    denoise_sigma_r: float | None = Field(default=None, ge=0, le=1)
    denoise_sigma_g1: float | None = Field(default=None, ge=0, le=1)
    denoise_sigma_g2: float | None = Field(default=None, ge=0, le=1)
    denoise_sigma_b: float | None = Field(default=None, ge=0, le=1)
    denoise_signal_min: float | None = Field(default=None, ge=0, le=16)
    denoise_signal_max: float | None = Field(default=None, ge=0, le=16)
    sharpen_amount: float | None = Field(default=None, ge=0, le=1, description="Enfoque multiescala: intensidad; 0 no toca la imagen. Solo modo standard; no se ve en la vista previa rápida.")
    sharpen_method: Literal["multiscale"] | None = Field(default=None, description="Método de enfoque.")
    sharpen_radius: float | None = Field(default=None, ge=0.5, le=2, description="Radio del detalle a reforzar (px).")
    sharpen_noise_threshold: float | None = Field(default=None, ge=0, le=5, description="Deja intacto el detalle por debajo de este múltiplo del ruido.")
    sharpen_halo_limit: float | None = Field(default=None, ge=0, le=1, description="Contención del sobreimpulso en bordes; 1 no permite ninguno.")
    preview_backend: Literal["cpu", "gpu"] | None = Field(default=None, description="Cálculo de la vista previa: CPU o GPU float32. No afecta a la exportación ni se guarda en recetas.")
    export_backend: Literal["cpu", "gpu"] | None = Field(default=None, description="Cálculo de la exportación de una imagen: CPU, o GPU float32 (requiere target_dtype=float32). En batch usar execution.backend.")
    lca_enabled: bool | None = Field(default=None, description="Activar corrección LCA.")
    lca_domain: Literal["cfa"] | None = Field(default=None, description="Dominio LCA CFA.")
    lca_method: Literal["auto", "manual"] | None = Field(default=None, description="LCA estimada de la imagen o con los coeficientes manuales.")
    lca_red_1: float | None = Field(default=None, ge=-20, le=20, description="LCA manual del rojo: desplazamiento en la esquina, término r (px).")
    lca_red_3: float | None = Field(default=None, ge=-20, le=20, description="Rojo, término r^3 (px en la esquina).")
    lca_red_5: float | None = Field(default=None, ge=-20, le=20, description="Rojo, término r^5 (px en la esquina).")
    lca_blue_1: float | None = Field(default=None, ge=-20, le=20, description="LCA manual del azul: término r (px en la esquina).")
    lca_blue_3: float | None = Field(default=None, ge=-20, le=20, description="Azul, término r^3 (px en la esquina).")
    lca_blue_5: float | None = Field(default=None, ge=-20, le=20, description="Azul, término r^5 (px en la esquina).")
    lens_enabled: bool | None = Field(default=None, description="Autorizar la corrección de objetivo (desactivada hasta pedirla).")
    lens_source: Literal["auto", "cal", "catalog", "manual"] | None = Field(default=None, description="Origen de la lente: auto (CAL por componente y el resto del objetivo elegido), cal (solo CAL) o catalog (solo la base de datos).")
    lens_id: str | None = Field(default=None, max_length=64, description="Id de catálogo (ver list_lens_profiles), o 'cal' para la lente del CAL cargado.")
    lens_k1: float | None = Field(default=None, ge=-0.5, le=0.5, description="Lente manual: Distorsión radial r^2 (radio normalizado por la semidiagonal; <0 corrige barril).")
    lens_k2: float | None = Field(default=None, ge=-0.5, le=0.5, description="Lente manual: Distorsión radial r^4.")
    lens_k3: float | None = Field(default=None, ge=-0.5, le=0.5, description="Lente manual: Distorsión radial r^6.")
    lens_p1: float | None = Field(default=None, ge=-0.1, le=0.1, description="Lente manual: Descentrado tangencial p1.")
    lens_p2: float | None = Field(default=None, ge=-0.1, le=0.1, description="Lente manual: Descentrado tangencial p2.")
    lens_center_x: float | None = Field(default=None, ge=-0.2, le=0.2, description="Lente manual: Desplazamiento horizontal del centro óptico (semidiagonales).")
    lens_center_y: float | None = Field(default=None, ge=-0.2, le=0.2, description="Lente manual: Desplazamiento vertical del centro óptico (semidiagonales).")
    lens_scale: float | None = Field(default=None, ge=0.7, le=1.3, description="Lente manual: Escala de la imagen corregida (>1 amplía).")
    lens_vig_1: float | None = Field(default=None, ge=-0.45, le=0.45, description="Lente manual: Viñeteado r^2 de la caída de luz (<0 aclara las esquinas).")
    lens_vig_2: float | None = Field(default=None, ge=-0.45, le=0.45, description="Lente manual: Viñeteado r^4 de la caída de luz.")
    lens_distortion: bool | None = Field(default=None, description="Corregir distorsión.")
    lens_tca: bool | None = Field(default=None, description="Corregir aberración cromática lateral.")
    tca_source: Literal["lens_source", "auto", "cal", "catalog"] | None = Field(default=None, description="Origen de la aberración del perfil; lens_source sigue a la geometría.")
    optics_apply: bool | None = Field(default=None, description="Interruptor general de las correcciones ópticas, LCA incluida.")
    lens_vignetting: bool | None = Field(default=None, description="Corregir viñeteado.")
    exposure_ev: float | None = Field(
        default=None, ge=-4.0, le=4.0, description="Exposición [-4..4 EV]: ganancia lineal 2^EV en vista previa y exportación."
    )
    target_dtype: Literal["float64", "float32"] | None = Field(
        default=None, description="Precisión interna ('float64' o 'float32')."
    )
    output_format: Literal["tiff", "jpeg"] | None = Field(
        default=None, description="Formato de exportación ('tiff' o 'jpeg')."
    )
    color_space: Literal[
        "xyz_d50",
        "srgb_linear",
        "srgb",
        "adobe_rgb_linear",
        "adobe_rgb",
        "prophoto_linear",
        "prophoto",
    ] | None = Field(default=None, description="Espacio de color de salida.")
    encoding: Literal["float32", "uint16", "uint8"] | None = Field(
        default=None, description="Codificación de bits de salida."
    )
    jpeg_quality: int | None = Field(
        default=None, ge=1, le=100, description="Calidad JPEG [1..100]."
    )
    export_report_json: bool | None = Field(
        default=None, description="Guardar informe de receta (*.report.json)."
    )


class _SelectChartRoiArgs(BaseModel):
    chart_id: str | None = Field(
        default=None,
        description="ID de la carta en el catálogo (p. ej. 'classic', 'colorchecker_sg', 'gs').",
    )
    auto_detect: bool = Field(
        default=False,
        description="Si es True, intenta detectar automáticamente ColorChecker Classic.",
    )
    corners: list[list[float]] | None = Field(
        default=None,
        description="Lista opcional de 4 esquinas [[x,y], ...] (TL, TR, BR, BL) en coordenadas preview.",
    )
    angle: float | None = Field(
        default=None,
        description="Ángulo de rotación opcional en grados para el ROI.",
    )
    orientation: Literal[0, 90, 180, 270] | None = Field(
        default=None,
        description=(
            "Orientación horaria de la carta dentro del ROI (reasigna parches). Omitido: se conserva "
            "la actual. Si es el único cambio, gira el ROI existente sin volver a situarlo."
        ),
    )


class _LoadCgatsArgs(BaseModel):
    cgats_path: str | None = Field(
        default=None, description="Ruta al archivo CGATS (*.txt, *.cgats, *.ti3, *.it8)."
    )
    use_manifest: bool = Field(
        default=False,
        description="Si es True, vuelve a usar las referencias Lab del JSON de calibración.",
    )


class _MeasureChartArgs(BaseModel):
    color_space: Literal["srgb", "adobe_rgb", "prophoto"] | None = Field(
        default=None, description="Espacio RGB lineal provisional para la tabla de mediciones."
    )
    switch_tab: bool = Field(
        default=True, description="Cambiar automáticamente a la pestaña Mediciones en la GUI."
    )


class _ApplyToggleArgs(BaseModel):
    apply: bool = Field(default=True, description="Activar (True) o desactivar (False) el ajuste.")
    reset: bool = Field(default=False, description="Si es True, descarta candidato y restablece.")


class _DiagnoseToneArgs(BaseModel):
    tone_model: Literal["pchip", "scalar_gain"] | None = Field(
        default=None, description="Modelo tonal ('pchip' o 'scalar_gain')."
    )


class _DevelopExportArgs(BaseModel):
    output_path: str = Field(description="Ruta de salida del archivo TIFF o JPEG.")
    report_path: str | None = Field(
        default=None, description="Ruta opcional para el informe JSON (*.report.json)."
    )
    save_report_json: bool | None = Field(
        default=None, description="Sobrescribir exportación del informe JSON."
    )
    lca_options: dict[str, Any] | None = Field(
        default=None, description="Opciones LCA explícitas para esta exportación: mode, roi, profile, config e interpolation; activa LCA sin alterar la sesión."
    )


class _BatchSpecArgs(BaseModel):
    job_spec: dict[str, Any] = Field(
        description="Especificación declarativa BatchJobSpec (recipe_path, input, output, resample, proxy, policy, execution)."
    )


class _BatchIdArgs(BaseModel):
    batch_id: str | None = Field(
        default=None,
        description="Identificador opcional del lote; si se omite consulta/cancela el lote activo o más reciente.",
    )


_DetailMap = Literal["fine_band_energy", "very_fine", "fine", "medium", "coarse", "hfer",
                     "centroid", "state"]


class _AnalyzeDetailArgs(BaseModel):
    stage: Literal["capture", "developed"] = Field(
        default="capture",
        description="capture: verde de cámara tras el demosaico, sin reducción de ruido, óptica ni perfil. developed: luminancia lineal tras todos los ajustes actuales. Sus valores no son comparables.",
    )
    window: Literal[64, 128, 256] = Field(default=128, description="Lado de la ventana en píxeles; paso de media ventana.")


class _GetDetailArgs(BaseModel):
    window_row: int | None = Field(default=None, ge=0, description="Fila de la ventana a detallar (junto con window_column).")
    window_column: int | None = Field(default=None, ge=0, description="Columna de la ventana a detallar.")
    map_name: _DetailMap | None = Field(default=None, description="Mapa numérico a devolver; los valores no evaluables son null.")


class _ExportDetailArgs(BaseModel):
    output_path: str = Field(description="Ruta del informe .json; junto a él se escriben .npz y .png.")
    map_name: _DetailMap = Field(default="fine_band_energy", description="Mapa dibujado en el PNG.")
    scale_low: float | None = Field(default=None, description="Límite inferior de escala fija (con scale_high); si se omiten la escala es relativa a la imagen.")
    scale_high: float | None = Field(default=None, description="Límite superior de escala fija.")
    opacity: float = Field(default=0.65, ge=0.0, le=1.0, description="Opacidad del mapa sobre la imagen.")
    overwrite: bool = Field(default=False, description="Permitir sustituir ficheros existentes.")


class _SelectGuiTabArgs(BaseModel):
    preview_tab: Literal["preview", "hfp", "measurements", "delta_e", "oecf", "wb", "lca", "noise", "detail"] | None = Field(
        default=None, description="Pestaña principal del área de previsualización/análisis."
    )
    accordion_section: str | None = Field(
        default=None,
        description="Clave de sección lateral a expandir ('input', 'color_wb', 'tone', 'demosaicing', 'optics', 'noise', 'precision', 'export').",
    )


class _GetConsoleLogsArgs(BaseModel):
    max_lines: int = Field(default=80, ge=1, le=500, description="Número máximo de líneas.")


class _HighlightUiElementsArgs(BaseModel):
    element_ids: list[str] = Field(
        default_factory=list,
        description="Lista de element_id semánticos (ver recurso raw-machine://ui/elements).",
    )
    mode: str = Field(
        default="review",
        description="Estilo de resaltado: 'review' (ámbar), 'warning' (rojo), 'active' (cian), 'ok' (verde) o 'clear'.",
    )
    section_key: str | None = Field(
        default=None, description="Sección del acordeón a expandir si 'Seguir al agente' está activo."
    )
    note: str | None = Field(default=None, description="Nota añadida al tooltip del control.")
    clear_previous: bool = Field(default=False, description="Limpiar resaltados previos.")
    pulse: bool = Field(default=True, description="Mostrar halo animado sobre el control.")


class _ClearUiHighlightsArgs(BaseModel):
    element_ids: list[str] | None = Field(
        default=None, description="Lista opcional de element_id a limpiar (None = todos)."
    )


def register_default_tools(
    registry: McpCapabilityRegistry,
    controller: ScientificRawAgentController,
) -> None:
    """Register all Scientific RAW tools on the MCP capability registry."""

    registry.register_tool(name="get_task_status", description="Consulta la tarea supervisada activa y la última terminada.",
                           args_model=_GetTaskStatusArgs,
                           handler=lambda args: controller._envelope(action="get_task_status", stage="session",
                               summary="Estado de tarea", data=controller.session.tasks.snapshot(args.get("task_id"))),
                           stage="session", read_only=True, tags=("session", "task"))
    registry.register_tool(name="get_chart_diagnostics", description="Consulta candidatos y evidencia WB y tonal de carta.",
                           args_model=_EmptyArgs, handler=lambda _args: controller.get_chart_diagnostics(),
                           stage="chart", read_only=True, tags=("chart", "diagnostics"))

    registry.register_tool(name="render_high_fidelity_preview", description="Genera HFP con los parámetros de exportación.",
                           args_model=_EmptyArgs, handler=lambda _args: controller.render_high_fidelity_preview(),
                           stage="preview", read_only=False, tags=("preview", "hfp"))
    registry.register_tool(name="get_high_fidelity_preview", description="Consulta estado, datos y PNG opcional de HFP.",
                           args_model=_GetHfpArgs, handler=lambda args: controller.get_high_fidelity_preview(**args),
                           stage="preview", read_only=True, tags=("preview", "hfp"))

    registry.register_tool(
        name="render_sharpness_loupe",
        description="Recorte al 100 % del revelado de exportación con el enfoque de la sesión (sharpen_*). La primera llamada revela la imagen completa; con la interfaz abierta puede responder 'running' y hay que repetirla. Requiere modo standard y perfil.",
        args_model=_SharpnessLoupeArgs, handler=lambda args: controller.render_sharpness_loupe(**args),
        stage="detail", read_only=False, tags=("detail", "sharpen", "preview"),
    )

    registry.register_tool(name="get_scratch_settings", description="Consulta directorio temporal y trabajos activos.",
                           args_model=_EmptyArgs, handler=lambda _args: controller.get_scratch_settings(),
                           stage="session", read_only=True, tags=("scratch",))
    registry.register_tool(name="set_scratch_directory", description="Configura el directorio temporal persistente.",
                           args_model=_ScratchDirectoryArgs, handler=lambda args: controller.set_scratch_directory(**args),
                           stage="session", read_only=False, tags=("scratch",))

    registry.register_tool(
        name="get_session_overview",
        description=(
            "Obtiene el estado completo de la sesión actual de Scientific RAW: archivo RAW, "
            "manifiesto/DCP, resolución de calibración, parámetros, preview, carta y Metron CSK."
        ),
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_session_overview(),
        stage="session",
        read_only=True,
        tags=("session", "overview"),
    )

    registry.register_tool(
        name="get_parameters",
        description="Lee los parámetros activos de procesado/exportación y sus dominios válidos.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_parameters(),
        stage="parameters",
        read_only=True,
        tags=("parameters",),
    )

    registry.register_tool(
        name="update_parameters",
        description=(
            "Actualiza parámetros de procesado y exportación (modo strict/standard, wb_mode, "
            "capas DCP, demosaicing, ruido, LCA, exposición, precisión float64/float32, formato "
            "TIFF/JPEG, espacio de color) sincronizando la GUI."
        ),
        args_model=_UpdateParametersArgs,
        handler=lambda args: controller.update_parameters(**args),
        stage="parameters",
        read_only=False,
        tags=("parameters", "config"),
    )

    registry.register_tool(
        name="list_operators",
        description="Lista todos los operadores científicos registrados, sus dominios y parámetros.",
        args_model=_EmptyArgs,
        handler=lambda _args: {"operators": inspect_operator_catalog()},
        stage="catalog",
        read_only=True,
        tags=("catalog", "operators"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="inspect_raw",
        description="Inspecciona metadatos y layout CFA de un archivo RAW sin alterar la sesión.",
        args_model=_InspectRawArgs,
        handler=lambda args: controller.inspect_raw(**args),
        stage="input",
        read_only=True,
        tags=("input", "raw"),
    )

    registry.register_tool(
        name="audit_capture_conditions",
        description="Compara las condiciones de un CAL con un RAW sin autorizar correcciones.",
        args_model=_AuditCaptureArgs,
        handler=lambda args: controller.audit_capture_conditions(**args),
        stage="input",
        read_only=True,
        tags=("input", "raw", "calibration"),
    )

    registry.register_tool(
        name="save_develop_recipe", description="Guarda los ajustes en un .recipe, con el CAL o sin él (color de un DCP o de la base de datos).",
        args_model=_SaveRecipeArgs, handler=lambda args: controller.save_develop_recipe(**args),
        stage="calibration", read_only=False, tags=("recipe", "calibration"),
    )
    registry.register_tool(
        name="inspect_develop_recipe", description="Verifica y describe una receta sin aplicarla.",
        args_model=_RecipePathArgs, handler=lambda args: controller.inspect_develop_recipe(**args),
        stage="calibration", read_only=True, tags=("recipe", "calibration"),
    )
    registry.register_tool(
        name="audit_develop_recipe",
        description="Compara una receta verificada con el RAW y el CAL actuales sin aplicarla.",
        args_model=_RecipePathArgs, handler=lambda args: controller.audit_develop_recipe(**args),
        stage="calibration", read_only=True, tags=("recipe", "calibration", "audit"),
    )

    registry.register_tool(
        name="load_develop_recipe", description="Carga una receta tras aceptar expresamente la auditoría y sus hashes.",
        args_model=_LoadRecipeArgs, handler=lambda args: controller.load_develop_recipe(**args),
        stage="calibration", read_only=False, tags=("recipe", "calibration"),
    )

    registry.register_tool(
        name="load_raw_file",
        description="Carga RAW/DNG, busca y valida el CAL homónimo y genera la vista previa si es posible.",
        args_model=_LoadRawArgs,
        handler=lambda args: controller.load_raw_file(**args),
        stage="input",
        read_only=False,
        tags=("input", "raw"),
    )

    registry.register_tool(
        name="load_calibration_manifest",
        description="Carga y valida un manifiesto de calibración JSON (*.cal). Retira el DCP cargado, salvo el que un .cal sin perfil incrustado necesita.",
        args_model=_LoadManifestArgs,
        handler=lambda args: controller.load_calibration_manifest(**args),
        stage="calibration",
        read_only=False,
        tags=("input", "calibration", "json"),
    )

    registry.register_tool(
        name="load_dcp_profile",
        description=("Carga y valida un perfil binario DCP (*.dcp). Retira el CAL cargado, salvo si es un .cal sin perfil "
                     "incrustado hecho con este DCP. No se carga si el CAL ya lleva ese mismo perfil."),
        args_model=_LoadDcpArgs,
        handler=lambda args: controller.load_dcp_profile(**args),
        stage="calibration",
        read_only=False,
        tags=("input", "calibration", "dcp"),
    )

    registry.register_tool(
        name="clear_calibration_sources",
        description="Limpia el manifiesto JSON y/o el perfil DCP de la sesión activa.",
        args_model=_ClearCalibrationArgs,
        handler=lambda args: controller.clear_calibration_sources(**args),
        stage="calibration",
        read_only=False,
        tags=("input", "calibration"),
    )

    registry.register_tool(
        name="validate_calibration",
        description="Ejecuta la validación formal de compatibilidad JSON/DCP/RAW sin exportar.",
        args_model=_ValidateCalibrationArgs,
        handler=lambda args: controller.validate_calibration(**args),
        stage="calibration",
        read_only=True,
        tags=("calibration", "validation"),
    )

    registry.register_tool(
        name="render_preview",
        description="Genera o refresca la vista previa rápida (superpixel float32) y el histograma.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.render_preview(),
        stage="preview",
        read_only=False,
        tags=("preview",),
    )

    registry.register_tool(
        name="measure_preview_point", description="Mide un punto de preview y su celda CFA nativa.",
        args_model=_MeasurePreviewPointArgs, handler=lambda args: controller.measure_preview_point(**args),
        stage="preview", read_only=True, tags=("preview", "measurement"),
    )
    registry.register_tool(
        name="set_preview_view", description="Configura histograma, zoom y visibilidad de carta en la GUI.",
        args_model=_SetPreviewViewArgs, handler=lambda args: controller.set_preview_view(**args),
        stage="preview", read_only=False, tags=("preview", "histogram", "ui"),
    )
    registry.register_tool(
        name="get_preview_data", description="Consulta las estadísticas, histograma y PNG opcional de preview.",
        args_model=_GetPreviewDataArgs, handler=lambda args: controller.get_preview_data(**args),
        stage="preview", read_only=True, tags=("preview", "histogram"),
    )
    registry.register_tool(
        name="get_chart_regions", description="Consulta ROI, polígonos y máscaras opcionales de la carta.",
        args_model=_GetChartRegionsArgs, handler=lambda args: controller.get_chart_regions(**args),
        stage="chart", read_only=True, tags=("chart", "roi", "masks"),
    )
    registry.register_tool(
        name="get_chart_analysis", description="Consulta las series OECF, WB y ΔE de la carta medida.",
        args_model=_EmptyArgs, handler=lambda _args: controller.get_chart_analysis(),
        stage="chart", read_only=True, tags=("chart", "oecf", "wb"),
    )
    registry.register_tool(
        name="evaluate_noise_chart", description="Inicia el ensayo local de ruido sobre la carta neutral.",
        args_model=_EvaluateNoiseArgs, handler=lambda args: controller.evaluate_noise_chart(**args),
        stage="noise", read_only=False, tags=("noise", "chart", "analysis"),
    )
    registry.register_tool(
        name="get_noise_diagnostics", description="Obtiene el estado y los resultados completos del ensayo de ruido.",
        args_model=_EmptyArgs, handler=lambda _args: controller.get_noise_diagnostics(),
        stage="noise", read_only=True, tags=("noise", "diagnostics"),
    )
    registry.register_tool(
        name="cancel_noise_chart", description="Cancela el ensayo local de ruido en curso.",
        args_model=_EmptyArgs, handler=lambda _args: controller.cancel_noise_chart(),
        stage="noise", read_only=False, tags=("noise", "cancellation"),
    )
    registry.register_tool(
        name="analyze_detail",
        description="Inicia el análisis espectral de detalle (energía por bandas en ventanas, con estados de validez) del RAW cargado. No mide enfoque ni modifica la imagen.",
        args_model=_AnalyzeDetailArgs, handler=lambda args: controller.analyze_detail(**args),
        stage="detail", read_only=False, tags=("detail", "analysis"),
    )
    registry.register_tool(
        name="get_detail_analysis",
        description="Obtiene el estado (incluido 'stale'), el informe versionado y, si se pide, una ventana o un mapa numérico del análisis de detalle.",
        args_model=_GetDetailArgs, handler=lambda args: controller.get_detail_analysis(**args),
        stage="detail", read_only=True, tags=("detail", "diagnostics"),
    )
    registry.register_tool(
        name="cancel_detail_analysis", description="Cancela el análisis de detalle en curso.",
        args_model=_EmptyArgs, handler=lambda _args: controller.cancel_detail_analysis(),
        stage="detail", read_only=False, tags=("detail", "cancellation"),
    )
    registry.register_tool(
        name="export_detail_analysis",
        description="Exporta el análisis de detalle a JSON, NPZ y PNG sin sobrescribir salvo que se pida.",
        args_model=_ExportDetailArgs, handler=lambda args: controller.export_detail_analysis(**args),
        stage="detail", read_only=False, tags=("detail", "export"),
    )

    registry.register_tool(
        name="list_lens_profiles",
        description="Lista los objetivos del catálogo para la cámara del RAW cargado (envía solo marca y modelo). La elección se aplica con lens_id y lens_enabled.",
        args_model=_ListLensArgs, handler=lambda args: controller.list_lens_profiles(**args),
        stage="optics", read_only=True, tags=("optics", "lens", "catalog"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="get_camera_data_status",
        description="Indica qué datos de cámara hay descargados para el RAW cargado, su fecha y si el modo sin red está activo. No conecta.",
        args_model=_EmptyArgs, handler=lambda _args: controller.get_camera_data_status(),
        stage="input", read_only=True, tags=("catalog", "cache"),
    )
    registry.register_tool(
        name="update_camera_data",
        description="Vuelve a descargar los datos de cámara y de los objetivos en uso (envía solo marca, modelo e id de objetivo). No aplica nada; una receta cargada conserva sus datos.",
        args_model=_UpdateCameraDataArgs, handler=lambda args: controller.update_camera_data(**args),
        stage="input", read_only=False, tags=("catalog", "cache"),
        run_on_main_thread=False,
    )
    registry.register_tool(
        name="set_catalog_offline",
        description="Activa o desactiva el modo sin red de los datos de cámara para esta sesión.",
        args_model=_CatalogOfflineArgs, handler=lambda args: controller.set_catalog_offline(**args),
        stage="input", read_only=False, tags=("catalog", "cache"),
    )

    registry.register_tool(
        name="copy_manual_lens",
        description="Copia a los controles manuales, desde la lente del CAL o el objetivo de catálogo elegido, la geometría y el viñeteado (los perfiles que no son Adobe rectilíneos se ajustan de forma aproximada) o la aberración cromática (aproximada).",
        args_model=_CopyLensArgs, handler=lambda args: controller.copy_manual_lens(**args),
        stage="optics", read_only=False, tags=("optics", "lens"),
    )

    registry.register_tool(
        name="estimate_manual_lca",
        description="Estima la LCA del RAW cargado y, si es válida, la escribe en los coeficientes manuales.",
        args_model=_EmptyArgs, handler=lambda _args: controller.estimate_manual_lca(),
        stage="optics", read_only=False, tags=("optics", "lca"),
    )

    registry.register_tool(
        name="get_lca_diagnostics",
        description="Lee el diagnóstico completo LCA de la última vista previa disponible, incluidos perfil y observaciones.",
        args_model=_EmptyArgs, handler=lambda _args: controller.get_lca_diagnostics(),
        stage="optics", read_only=True, tags=("optics", "lca", "diagnostics"),
    )

    registry.register_tool(
        name="analyze_lca",
        description="Analiza el RAW cargado sin modificar la sesión ni exportar: modos auto, auto_roi, manual o profile; devuelve observaciones, perfil y verificación.",
        args_model=_AnalyzeLcaArgs, handler=lambda args: controller.analyze_lca(**args),
        stage="optics", read_only=True, tags=("optics", "lca", "analysis"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="list_chart_catalog",
        description="Lista las cartas disponibles en el catálogo interno de medición.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.list_chart_catalog(),
        stage="chart",
        read_only=True,
        tags=("chart", "catalog"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="select_chart_and_place_roi",
        description="Selecciona una carta del catálogo y sitúa, rota o autodetecta su ROI sobre la preview.",
        args_model=_SelectChartRoiArgs,
        handler=lambda args: controller.select_chart_and_place_roi(**args),
        stage="chart",
        read_only=False,
        tags=("chart", "roi"),
    )

    registry.register_tool(
        name="load_cgats_reference",
        description="Carga un archivo CGATS como referencia o restablece la referencia del manifiesto JSON.",
        args_model=_LoadCgatsArgs,
        handler=lambda args: controller.load_cgats_reference(**args),
        stage="chart",
        read_only=False,
        tags=("chart", "cgats"),
    )

    registry.register_tool(
        name="measure_chart_cfa",
        description="Mide los DN CFA y RGB/Lab/ΔE00 provisionales de todos los parches de la carta.",
        args_model=_MeasureChartArgs,
        handler=lambda args: controller.measure_chart_cfa(**args),
        stage="chart",
        read_only=False,
        tags=("chart", "measurement"),
    )

    registry.register_tool(
        name="get_chart_measurements",
        description="Devuelve las mediciones actuales por parche y el resumen estadístico de ΔE00.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.get_chart_measurements(),
        stage="chart",
        read_only=True,
        tags=("chart", "measurement"),
    )

    registry.register_tool(
        name="diagnose_chart_wb",
        description="Estima una propuesta experimental de neutral WB a partir de la carta medida.",
        args_model=_EmptyArgs,
        handler=lambda _args: controller.diagnose_chart_wb(),
        stage="color_wb",
        read_only=False,
        tags=("chart", "wb"),
    )

    registry.register_tool(
        name="apply_chart_wb",
        description="Aplica, desactiva o restablece el candidato WB de carta (requiere modo 'standard').",
        args_model=_ApplyToggleArgs,
        handler=lambda args: controller.apply_chart_wb(**args),
        stage="color_wb",
        read_only=False,
        tags=("chart", "wb"),
    )

    registry.register_tool(
        name="diagnose_chart_tone",
        description="Estima una curva PCHIP o ganancia tonal escalar experimental sobre la carta medida.",
        args_model=_DiagnoseToneArgs,
        handler=lambda args: controller.diagnose_chart_tone(**args),
        stage="tone",
        read_only=False,
        tags=("chart", "tone"),
    )

    registry.register_tool(
        name="apply_chart_tone",
        description="Aplica, desactiva o restablece el ajuste tonal de carta (requiere modo 'standard').",
        args_model=_ApplyToggleArgs,
        handler=lambda args: controller.apply_chart_tone(**args),
        stage="tone",
        read_only=False,
        tags=("chart", "tone"),
    )

    registry.register_tool(
        name="get_export_status", description="Consulta estado e informe de la última exportación de GUI o MCP.",
        args_model=_EmptyArgs, handler=lambda _args: controller.get_export_status(),
        stage="export", read_only=True, tags=("export", "status"),
    )
    registry.register_tool(
        name="cancel_export_noise", description="Solicita cancelar la etapa de ruido de una exportación GUI.",
        args_model=_EmptyArgs, handler=lambda _args: controller.cancel_export_noise(),
        stage="export", read_only=False, tags=("export", "noise", "cancellation"),
    )
    registry.register_tool(
        name="develop_and_export",
        description=(
            "Ejecuta el pipeline científico completo (linearize → subtract_black → normalize → "
            "demosaicing → DCP → working RGB → exportación TIFF/JPEG + informe JSON)."
        ),
        args_model=_DevelopExportArgs,
        handler=lambda args: controller.develop_and_export(**args),
        stage="export",
        read_only=False,
        tags=("develop", "export"),
    )

    registry.register_tool(
        name="audit_batch_job",
        description="Audita un lote BatchJobSpec contra los RAW del directorio sin decodificar píxeles.",
        args_model=_BatchSpecArgs,
        handler=lambda args: controller.audit_batch_job(**args),
        stage="export",
        read_only=True,
        tags=("batch", "audit"),
        run_on_main_thread=False,
    )
    registry.register_tool(
        name="start_batch_job",
        description="Inicia un proceso por lotes BatchJobSpec en segundo plano sin bloquear la sesión GUI.",
        args_model=_BatchSpecArgs,
        handler=lambda args: controller.start_batch_job(**args),
        stage="export",
        read_only=False,
        tags=("batch", "export"),
        run_on_main_thread=False,
    )
    registry.register_tool(
        name="get_batch_status",
        description="Consulta el progreso del lote activo o del último lote ejecutado y sus conteos.",
        args_model=_BatchIdArgs,
        handler=lambda args: controller.get_batch_status(**args),
        stage="export",
        read_only=True,
        tags=("batch", "status"),
        run_on_main_thread=False,
    )
    registry.register_tool(
        name="cancel_batch_job",
        description="Solicita la cancelación cooperativa del proceso por lotes en curso.",
        args_model=_BatchIdArgs,
        handler=lambda args: controller.cancel_batch_job(**args),
        stage="export",
        read_only=False,
        tags=("batch", "cancellation"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="select_gui_tab",
        description="Cambia la pestaña de análisis/preview o expande una sección del acordeón en la GUI.",
        args_model=_SelectGuiTabArgs,
        handler=lambda args: controller.select_gui_tab(**args),
        stage="ui",
        read_only=True,
        tags=("ui", "navigation"),
    )

    registry.register_tool(
        name="get_console_logs",
        description="Lee las últimas líneas del registro de ejecución y advertencias científicas de la consola.",
        args_model=_GetConsoleLogsArgs,
        handler=lambda args: controller.get_console_logs(**args),
        stage="ui",
        read_only=True,
        tags=("ui", "logs"),
    )

    registry.register_tool(
        name="highlight_ui_elements",
        description=(
            "Resalta controles específicos en la GUI PySide6 (borde, tooltip y pulso) para guiar "
            "al usuario sin alterar datos científicos."
        ),
        args_model=_HighlightUiElementsArgs,
        handler=lambda args: controller.highlight_ui_elements(**args),
        stage="ui",
        read_only=True,
        tags=("ui", "highlight"),
    )

    registry.register_tool(
        name="clear_ui_highlights",
        description="Limpia los resaltados visuales aplicados por el agente en la GUI.",
        args_model=_ClearUiHighlightsArgs,
        handler=lambda args: controller.clear_ui_highlights(**args),
        stage="ui",
        read_only=True,
        tags=("ui", "highlight"),
    )
