# Proyecto de Desarrollo: Procesamiento por Lotes (Batch) en `raw-machine`

## 1. Visión y Objetivos

Incorporar un subsistema de **procesamiento por lotes desacoplado** que permita aplicar una receta validada (`.recipe`) sobre un directorio de archivos RAW, generando salidas científicas o convencionales de forma reproducible y trazable.

### Capacidades clave
1. **Soporte completo de formatos de salida:**
   - **Convencionales / renderizados:** `TIFF` (`sRGB`, `Adobe RGB`, `ProPhoto`, lineal o TRC, `float32` / `uint16`) y `JPEG` (`uint8`, calidad `1–100`).
   - **Másteres científicos:** `TIFF` en `XYZ D50` (`float32` / `uint16`) con **generación de proxy `JPEG` (`sRGB`) activada por defecto** (misma resolución `1:1` para *stitching*, fotogrametría estéreo y fusión, o reescalada opcional).
2. **Sidecar científico universal (`*.report.json`):** Toda imagen exportada en lote —incluidos `TIFF` en `Adobe RGB`/`sRGB` o `JPEG` sin proxy— genera su sidecar JSON con procedencia, metadatos ópticos/radiométricos y vínculos relativos a sus artefactos.
3. **Manifiesto global de lote (`batch_manifest.json`):** Índice único en la carpeta de salida para que aplicaciones externas (fusión, panoramas, fotogrametría) carguen el lote completo de un vistazo.
4. **Motor independiente de UI:** Diseñado alrededor de una especificación JSON (`BatchJobSpec`) ejecutable indistintamente desde **GUI** (segundo plano sin bloquear la app), **CLI**, **MCP** y la **futura API REST**.

---

## 2. Arquitectura General

El núcleo batch vive separado de Qt y de cualquier framework HTTP, consumiendo únicamente servicios deterministas de `scientific_raw`:

```mermaid
flowchart LR
    GUI["GUI: BatchConfigDialog + BatchMonitor"] --> SPEC["BatchJobSpec (Pydantic StrictModel)"]
    CLI["CLI: scientific-raw batch"] --> SPEC
    MCP["MCP: batch_* tools"] --> SPEC
    REST["Futura API REST: POST /batch/jobs"] --> SPEC

    SPEC --> ENGINE["BatchRunner / batch_develop_service"]
    ENGINE --> AUDIT["Auditoria y Receta (read_recipe + audit_capture)"]
    ENGINE --> PIPE["develop_frame_service (1 decodificacion -> salida dual)"]
    PIPE --> MASTER["Master TIFF / JPEG"]
    PIPE --> PROXY["Proxy JPEG (sRGB 1:1 o reescalado)"]
    ENGINE --> SIDECAR["Sidecar *.report.json + batch_manifest.json"]
```

### Principios de diseño
- **Independencia de sesión GUI:** El batch no lee ni modifica `GuiSessionState` (el RAW abierto en el visor principal sigue intacto).
- **Ejecución en una sola pasada (*single-decode, dual-output*):** Cuando se solicita máster `TIFF XYZ D50` + `Proxy JPEG`, se decodifica y revela una única vez hasta el buffer lineal `XYZ D50` y se bifurca en memoria hacia `export.tiff` y `color.xyz_to_working_rgb -> [downsample] -> export.jpeg`.
- **Determinismo y no ejecución de código:** `BatchJobSpec` es puramente declarativo y validado con `StrictModel` (sin `NaN`/`Inf` ni expresiones ejecutables).

---

## 3. Estructura de Salida en Disco y Contratos de Datos

```text
salida_lote/
├── batch_manifest.json          # Índice global del lote
├── IMG_0001.tif                 # Master (ej. XYZ D50 float32, o Adobe RGB uint16)
├── IMG_0001.report.json         # Sidecar científico único por imagen
├── IMG_0002.tif
├── IMG_0002.report.json
└── proxies/                     # Solo cuando proxy_enabled=True
    ├── IMG_0001.jpg             # Proxy sRGB uint8 (con EXIF básicos incrustados)
    └── IMG_0002.jpg
```

### 3.1. `BatchJobSpec` (Entrada portable para GUI / CLI / MCP / API REST)
Ubicación propuesta: `src/scientific_raw/batch/schemas.py`

| Bloque | Campos principales | Notas |
|---|---|---|
| `recipe_path` | `Path` | Archivo `.recipe` validado por SHA-256 |
| `input` | `directory`, `recursive: bool = False`, `extensions: tuple[str, ...]` | Descubrimiento determinista ordenado por nombre |
| `output` | `directory`, `format`, `color_space`, `encoding`, `jpeg_quality`, `collision_policy` (`skip` \| `overwrite` \| `suffix`) | Valores iniciales heredados de `.recipe` con override explícito |
| `resample` | `enabled: bool = False`, `mode` (`factor` \| `max_edge`), `value: float \| int`, `method` (`area` \| `lanczos3` \| `bilinear`) | Aplicado post-demosaicing en dominio lineal |
| `proxy` | `enabled: bool`, `subfolder: str = "proxies"`, `resolution_mode` (`match_1to1` \| `max_edge` \| `factor`), `max_edge: int \| None`, `scale_factor: float \| None`, `jpeg_quality: int = 85`, `embed_basic_exif: bool = True` | En GUI se activa por defecto cuando `format == "tiff"` y `color_space == "xyz_d50"` |
| `policy` | `accept_capture_deviations: bool = False`, `on_mismatch` (`skip` \| `abort` \| `authorize_same_camera`), `manifest_noise_policy` (`reject` \| `fallback_auto` \| `disable`) | Respeta [autorizacion_transferencia_receta.md](file:///c:/Users/jose/PycharmProjects/GITHUB/raw-machine/docs/adr/autorizacion_transferencia_receta.md) |
| `execution` | `max_workers: int = 1`, `memory_budget_mb: int \| None` | Control de recursos para ejecución en segundo plano |

### 3.2. Sidecar Científico por Imagen (`*.report.json`)
Se amplía [ProcessingReport](file:///c:/Users/jose/PycharmProjects/GITHUB/raw-machine/src/scientific_raw/provenance/recipe.py#L68-L80) con campos opcionales retrocompatibles (por defecto `None`) generados en todo proceso batch:
- **Procedencia existente:** `recipe_sha256`, `manifest_sha256`, `profile_sha256`, `steps`, `applied_corrections`, `warnings`, `recipe_transfer`.
- **`capture`:** `camera_make`, `camera_model`, `lens_model`, `focal_length_mm`, `focal_length_35mm`, `aperture_f_number`, `exposure_time_s`, `iso`, `focus_distance_m`, `timestamp_utc`, más `sources` por campo (sin inventar datos faltantes).
- **`radiometry`:** `ev100`, `is_radiometrically_linear`, `camera_neutral_effective`, `raw_saturated_fraction`, `out_of_range_below_zero_fraction`, `out_of_range_above_one_fraction`, `channel_stats` (`min`, `max`, `p01`, `p99` cuando proceda).
- **`artifacts`:**
  - `master`: `relative_path`, `sha256`, `dimensions` `[W, H]`, `color_space`, `encoding`.
  - `proxy` *(opcional)*: `relative_path`, `sha256`, `dimensions` `[W_p, H_p]`, `scale_factor`, `coordinate_mapping` (`"pixel_exact_1to1"` \| `"scaled"`), `color_space: "srgb"`, `jpeg_quality`, `clipped_low_fraction`, `clipped_high_fraction`.

> [!NOTE]
> Todas las rutas dentro de `artifacts` se guardan **relativas al sidecar**, garantizando portabilidad si la carpeta de salida se mueve de disco o equipo.

### 3.3. Manifiesto Global (`batch_manifest.json`)
Incluye `schema_version`, `batch_id`, `created_utc`, `recipe_sha256`, `manifest_sha256`, `profile_sha256`, `job_spec`, resumen de conteos (`total`, `succeeded`, `skipped`, `failed`) y lista ordenada de entradas (`source_raw`, `source_capture_sha256`, `status`, `report_relative_path`, `master_relative_path`, `proxy_relative_path`, `error`).

---

## 4. Cambios en el Núcleo de Procesamiento

1. **Nuevo operador de reescalado (`transform.downsample`):**
   - Ubicación: `src/scientific_raw/export/resample.py` (registrado en `build_default_registry()`).
   - Regla de dominio: **solo opera tras `demosaic`** (layout `RGB` o `XYZ`), preferiblemente en dominio lineal antes de TRC/cuantización.
   - Propaga o actualiza `invalid_mask` explícitamente y declara `resamples=True` en `OperatorDescriptor`.
2. **Soporte de salida dual en `develop_frame_service`:**
   - Añadir parámetro opcional `proxy_options` en `develop_frame_service` / `develop_raw_service` para bifurcar desde el buffer `XYZ D50` (cuando exista perfil de calibración) ejecutando `color.xyz_to_working_rgb` (`srgb`) → `[transform.downsample]` → `export.jpeg`.
   - Incrustar etiquetas EXIF básicas (`Make`, `Model`, `LensModel`, `FocalLength`, `FNumber`, `ExposureTime`, `ISOSpeedRatings`, `DateTimeOriginal`) en el JPEG proxy mediante `Pillow`/`piexif` (verificando licencia compatible antes de añadir cualquier dependencia).
3. **Motor `BatchRunner` (`src/scientific_raw/batch/runner.py`):**
   - Pre-auditoría (`audit_batch(spec)`): valida `.recipe` una vez, escanea el directorio, inspecciona cada RAW (`inspect_raw_service`) y clasifica coincidencias/desviaciones sin procesar píxeles.
   - Ejecución (`run_batch(spec, cancel_token, on_progress)`): procesa imagen por imagen, construye `RecipeCaptureAuthorization` por captura según la política autorizada, escribe master + proxy + sidecar y actualiza `batch_manifest.json` al finalizar (o de forma incremental).

---

## 5. Diseño de la Interfaz Gráfica (GUI) y Ejecución en Segundo Plano

### 5.1. Puntos de entrada
- **Sección `8. Output & Export`** ([export_output.py](file:///c:/Users/jose/PycharmProjects/GITHUB/raw-machine/src/scientific_raw/gui/sections/export_output.py)): añadir botón secundario **"Batch Process..."** (`export.batch_btn`) debajo de `"Develop and export..."`.
- **Menú superior en `MainWindow`** ([main_window.py](file:///c:/Users/jose/PycharmProjects/GITHUB/raw-machine/src/scientific_raw/gui/main_window.py#L257)): añadir acción **"Batch Processing..."** en un menú dedicado (p. ej. `Tools` o dentro de `Options`), habilitada en todo momento (incluso sin RAW abierto).

### 5.2. Ventana Modal de Configuración (`BatchConfigDialog`)
1. **Selección de Receta (`.recipe`):**
   - Si hay un RAW abierto (`self.state.raw_path`), escanea automáticamente `self.state.raw_path.parent.glob("*.recipe")`:
     - **0 encontradas:** muestra aviso y destaca el botón **"Browse..."**.
     - **1 encontrada:** la preselecciona en el desplegable y carga su resumen.
     - **>1 encontradas:** llena un `QComboBox` con todas las recetas del directorio para elegir rápidamente, manteniendo siempre el botón **"Browse..."** para buscar en otra ruta.
   - Muestra una tarjeta resumen de la receta (cámara origen, tipo de calibración, denoise, formato/espacio originales) y alerta si usa `denoise_source="MANIFEST"`.
2. **Directorio de entrada y salida:**
   - Entrada: selector de carpeta (prefijado con `raw_path.parent` si hay RAW abierto), checkbox `Include subfolders`, política de colisiones (`Skip existing` / `Overwrite` / `Add suffix`) y etiqueta en vivo con el número de RAWs detectados.
   - Salida: selector de carpeta de destino.
3. **Parámetros de salida y Reescalado:**
   - Controles equivalentes a Sección 8 (`Format`, `Color space`, `Bit depth`, `JPEG quality`), precargados desde la `.recipe` pero editables.
   - Bloque opcional **Downsampling** (checkbox + `Factor` / `Max edge px`).
4. **Bloque de Proxy JPEG paralelo:**
   - Checkbox **"Generate JPEG proxies"** (`batch.proxy_check`): se marca **automáticamente por defecto** al seleccionar `TIFF` + `XYZ D50` (y sigue disponible si el usuario quiere activarlo en otros formatos `TIFF`).
   - Opciones: `1:1 (same pixel size)` por defecto vs `Downsampled`, `Proxy JPEG quality` (`85%`), subcarpeta (`proxies`).
5. **Pre-auditoría y acciones:**
   - Botón **"Audit Batch"** (muestra resumen rápido de compatibilidad de cámara/ISO/exposición y política ante desviaciones o `denoise_source="MANIFEST"`).
   - Botón **"Export Job JSON..."** (guarda `BatchJobSpec` para usarlo en CLI o futura API REST).
   - Botón principal **"Run in Background"** y **"Cancel"**.

### 5.3. Ejecución en Segundo Plano sin Bloquear la Aplicación
- **Problema actual:** [TaskCoordinator](file:///c:/Users/jose/PycharmProjects/GITHUB/raw-machine/src/scientific_raw/execution/tasks.py#L11-L63) en `GuiSessionState.tasks` solo permite **1 tarea activa global**, bloqueando la apertura o preview de imágenes mientras corre otra tarea.
- **Solución:**
  - Crear un **`BatchJobManager`** independiente de `GuiSessionState.tasks`, ejecutando `BatchRunner` en un `QThreadPool` propio (o worker dedicado con `max_workers=1` por defecto para no saturar CPU/RAM mientras el usuario trabaja en el visor).
  - Al pulsar **"Run in Background"**, la ventana modal se cierra y aparece un **indicador no bloqueante en la barra de estado** de `MainWindow` (`Batch: 14/80 — IMG_0014.RAF [Details] [Cancel]`) junto a un **diálogo no modal de progreso/log (`BatchProgressDialog`)** que el usuario puede abrir o minimizar en cualquier momento.

---

## 6. Paridad CLI, MCP, i18n y Documentación (`AGENTS.md`)

1. **CLI (`src/scientific_raw/cli/main.py`):**
   - `scientific-raw batch --spec job.json`
   - O por flags: `scientific-raw batch <recipe> --input-dir <dir> --output-dir <dir> [--format tiff|jpeg] [--color-space ...] [--encoding ...] [--quality ...] [--proxy-1to1 | --proxy-max-edge N] [--scale ...] [--accept-deviations]`
2. **MCP (`src/scientific_raw/mcp/`):**
   - Herramientas: `audit_batch_job`, `start_batch_job`, `get_batch_status`, `cancel_batch_job`.
   - Mismo contrato `BatchJobSpec` y respuestas estructuradas.
3. **i18n y `ui_id` (Estándar Metron CSK v2):**
   - Todos los controles nuevos usarán `tr_ui(...)` en inglés canónico, `bind_ui_id(...)`, `retranslate_ui()` y se actualizará `resources/i18n/scientific_raw_es.ts` + `python -m scientific_raw.i18n.build --check`.
4. **Playbooks:**
   - Actualizar [exportacion_formatos_y_provenance.md](file:///c:/Users/jose/PycharmProjects/GITHUB/raw-machine/docs/Playbooks/exportacion_formatos_y_provenance.md) y [cli_mcp_y_base_de_conocimiento.md](file:///c:/Users/jose/PycharmProjects/GITHUB/raw-machine/docs/Playbooks/cli_mcp_y_base_de_conocimiento.md) junto con `inventory/playbooks_trazabilidad.md`.

---

## 7. Plan de Implementación por Hitos

| Hito | Alcance | Entregables principales |
|---|---|---|
| **B1. Núcleo y Esquemas** | Contratos, metadatos adicionales y operador de reescalado | `BatchJobSpec`, ampliación de `ProcessingReport` (`capture`, `radiometry`, `artifacts`), `capture_metadata` extendido, operador `transform.downsample` + tests numéricos |
| **B2. Salida Dual y `BatchRunner`** | Bifurcación en `develop_frame_service` y motor independiente | Soporte `proxy_options` en pipeline, `BatchRunner` (`audit_batch`, `run_batch`), escritura de `batch_manifest.json`, tests sintéticos de lote completo |
| **B3. CLI y MCP** | Automatización headless y paridad agente | Subcomando `scientific-raw batch`, herramientas MCP `batch_*`, tests de paridad y manifiesto MCP |
| **B4. GUI Modal + Segundo Plano** | Diálogo de configuración y gestor no bloqueante | `BatchConfigDialog` (autodescubrimiento `.recipe`, proxy auto en `TIFF XYZ D50`), `BatchJobManager`, barra de progreso en `MainWindow`, `BatchProgressDialog`, traducción `.ts/.qm` |
| **B5. Documentación y Cierre** | Playbooks, inventario y verificación final | Actualización de `docs/Playbooks/`, `inventory/`, suite completa `pytest` y `i18n.build --check` |
