# Auditoría general de la aplicación (2026-12-30, sobre `b6a3c68`)

## Alcance y método

- Revisión dirigida, no exhaustiva: revelado (`workflows/pipeline.py`), lotes, controlador y servidor MCP,
  vista previa, exportación, estado de la GUI y parte de la CLI.
- **No revisado a mano** (solo tests y análisis estático): `measurement/`, `color/`, `radiometry/`, algoritmos de
  demosaicing, `detail/`, matemática de óptica, `auth/`, `catalog/`, `sensor-noise-core`, `optics-core`.
- La GUI no se ha probado visualmente.
- `pytest`: 759 superados. `i18n.build --check`: correcto (950 `ui_id`).

Evidencia: **[R]** reproducido con datos sintéticos; **[L]** deducido por lectura de código.

## Críticos (pérdida de datos o seguridad)

- [x] **A1 [R] El revelado puede sobrescribir el RAW original.** Con `output_path` igual al RAW,
  `develop_raw_service` termina sin error y el DNG queda reemplazado por el TIFF. Afecta a CLI y MCP
  (en GUI, si se elige ese nombre en el diálogo). `workflows/pipeline.py:2074`.
  *Arreglo:* rechazar en `develop_raw_service` toda salida (maestro, proxy, informe) que sea el mismo fichero
  que el RAW, el CAL, el DCP o la receta (`os.path.samefile` o ruta normalizada). Añadir test.
  **Corregido** (`core/output_guard.py`, `tests/unit/test_output_guard.py`).
- [x] **A2 [R] El servidor MCP HTTP acepta peticiones de cualquier web.** Un POST con `Content-Type: text/plain`
  y `Origin` ajeno ejecutó `update_parameters`. Una página abierta en el navegador podría lanzar
  `develop_and_export`, lotes o cambiar el directorio temporal (combinado con A1, destruir ficheros).
  `mcp/server.py`, `do_POST`. *Arreglo:* rechazar `Origin` no local, validar `Host`, exigir
  `application/json` y, preferiblemente, un token publicado en el fichero de descubrimiento.
  **Corregido** salvo el token (`tests/unit/test_mcp_http_origin.py`): otro proceso local puede conectarse.
- [x] **A3 [R] Lotes con `overwrite`: dos RAW con el mismo nombre base se pisan.** `IMG_1.dng` e `IMG_1.nef`
  van ambos a `IMG_1.tif`; el manifiesto da los dos por correctos. Con `skip`, el segundo no se procesa.
  `batch/runner.py:663`. *Arreglo:* detectar la colisión dentro del propio lote en la auditoría y usar sufijo.
  **Corregido** para `overwrite` y `skip` (`IMG_dng`, `IMG_nef`).

## Bugs e incoherencias

- [x] **B1 [L] MCP compara nombres de tarea traducidos.** `get_preview_data` y `get_chart_measurements` buscan
  "Generando vista previa" y "Midiendo carta"; con la interfaz en inglés el nombre es "Generating preview", no se
  devuelve `TASK_BUSY` y pueden entregarse datos antiguos o un error engañoso.
  `mcp/controller.py:1618` y `:2677`. *Arreglo:* identificador de tipo de tarea independiente del idioma.
  **Corregido** con el campo `kind` (`tests/unit/test_task_kinds.py`).
- [x] **B2 [R/L] La reducción de ruido no respeta el modo `strict` en CLI ni en el motor.** GUI, MCP y lotes la
  omiten en `strict`; `develop --denoise` (modo por defecto `strict`) incluye el paso `noise.cfa_nlm`. En la
  prueba quedó en `bypass` por falta de modelo; no hay comprobación de modo que impida filtrar si lo hay.
  `workflows/pipeline.py:1531`, `noise/nlm_operator.py:41`. *Arreglo:* exigir `standard` en el motor.
  **Corregido**: `CORRECTION_NOT_AUTHORIZED` en `strict`. Los mensajes de enfoque y BaselineExposure llaman
  "calibrated" a `standard`, al revés que la interfaz ("Calibrated (scientific)" es `strict`); sin cambiar.
- [x] **B3 [R] La CLI muestra la traza de Python ante errores de E/S.** Solo captura `ScientificRawError`;
  p. ej. una salida que es un directorio produce `PermissionError` sin JSON. `cli/main.py:616`.
  **Corregido**: JSON `IO_ERROR` y código 2 (`tests/unit/test_cli_io_errors.py`).
- [x] **B4 [L] Sidecar distinto según la vía.** GUI y MCP escriben `.report.json` por defecto; `develop` solo con
  `--report`. `cli/main.py:581`.
  **Corregido**: la CLI escribe siempre el sidecar.
- [x] **B5 [L] Exportación lanzada por MCP con GUI abierta no actualiza la interfaz como una exportación manual**
  (no se emite `export_completed`: diagnósticos de ruido y registro de pasos). `mcp/controller.py:3038`.
  **Corregido** (`tests/unit/test_mcp_server_and_gui.py`).
- [x] **B6 [L] El selector de RAW de la GUI no incluye `.pef` ni `.srw`**, que los lotes sí admiten.
  `gui/sections/input_calibration.py:336`.
  **Corregido**: usa la misma lista que los lotes.
- [x] **B7 [L, sin reproducir] Patrón Bayer RGGB supuesto** si el decodificador no da patrón visible, contra la
  regla de no inventar constantes. `gui/preview_service.py:362`, `workflows/pipeline.py:2162`.
  **Corregido**: `UNSUPPORTED_INPUT` sin patrón visible (`tests/unit/test_audit_b4_b7.py`).

## Usabilidad

- [x] **U1 [L] Cada vista previa abre un diálogo modal "Working".** Se muestra sin retardo en todo cambio de
  parámetro, también al arrastrar deslizadores. *Arreglo:* indicador no modal para la vista previa, o mostrar
  el diálogo solo si la tarea pasa de ~500 ms. `gui/main_window.py:1176`, `:2964`.
  **Corregido**: el diálogo espera 500 ms.
- [x] **U2 [L] La rueda del ratón puede cambiar valores al desplazar el panel lateral.** No hay filtro de rueda
  en combos, spinboxes ni deslizadores dentro del acordeón desplazable. `gui/widgets/accordion.py:104`.
  **Corregido**: la rueda solo cambia el control con foco.
- [x] **U3 [L] Cerrar la ventana no pide confirmación** con exportación o lote en curso; el lote se cancela y se
  espera solo 2 s. `gui/main_window.py:3237`.
  **Corregido**: pide confirmación.
- [x] **U4 [L] Faltan atajos de teclado, arrastrar y soltar, archivos recientes y recordar geometría de ventana.**
  **Corregido** (`tests/unit/test_gui_usability.py`).

## Idioma (regla 8 de `AGENTS.md`)

- [x] **I1 [L] Textos fijos en español visibles con la interfaz en inglés:** `gui/main_window.py`,
  nombres de tarea y avisos en `mcp/controller.py`, consejos de WB y tono de `measurement/plot_data.py`.
  `i18n.build --check` no los detectaba.
  **Corregido:** pasan por `tr_ui` (`gui/agent_texts.py` para lo que nace fuera de `gui/`), con su traducción.
- [x] **I2 [L] Mensajes en español en `raise` y en el resto del paquete** (`mcp`, `measurement`, `workflows`…).
  **Corregido:** el inglés es el idioma por defecto de todo texto sin traducción; la guardia
  `tests/unit/test_english_default_texts.py` lo comprueba. Con la interfaz en español, los errores del núcleo
  se muestran en inglés.

## Mantenimiento

- [x] **M1 La puerta de lint no es utilizable:** `ruff check .` daba 2707 avisos con la configuración del proyecto
  (1739 de longitud de línea). `mypy`, ejecutado con opciones relajadas, daba 388 errores. No había CI.
  **Hecho:** `ruff check` y `ruff format --check` sin avisos (formato mecánico, `E501` desactivada, `research/`
  excluido); puerta de tipos `tools/mypy_gate.py` que solo falla ante errores nuevos; CI en
  `.github/workflows/ci.yml`. **Queda:** los 462 errores de `mypy` estricto de la línea base
  (`tools/mypy_baseline.json`) no están corregidos. La CI queda con arranque manual y no se ha completado
  ninguna ejecución en GitHub: la única se canceló durante las pruebas, con instalación, lint, formato, tipos y
  traducciones ya superados.
- [x] **M2 `optics/lca_engine/` es una copia casi literal de `research/reference_implementations/raw_lca_0.1.0`**,
  con código muy compactado (varias sentencias por línea). **Hecho:** código del paquete formateado; ese es el
  código de producto y `research/` queda como referencia congelada. Las dos copias siguen existiendo.
- [x] **M3 Ruedas antiguas de `sensor-noise-core` (0.3.0) versionadas** mientras el paquete es 0.6.1.
  **Hecho:** retiradas y `*.whl` ignorado.
- [x] **M4 Ficheros muy grandes:** `mcp/controller.py` (3416 líneas), `gui/main_window.py` (3459),
  `workflows/pipeline.py` (2217). El controlador y la GUI repiten la preparación de parámetros de exportación,
  fuente probable de divergencias como B5. **Hecho:** una sola función (`session_develop_arguments`, en
  `gui/state.py`) prepara la exportación de ventana y MCP, HFP, lupa y análisis de detalle; controlador, ventana
  y pipeline divididos por áreas sin cambiar el código de las funciones. **Queda:** `develop_frame_service`
  (unas 1000 líneas) no se ha dividido; CLI y lotes construyen sus parámetros por su cuenta porque no parten de
  una sesión; las llamadas entre partes de ventana y controlador no se comprueban en tipos de argumentos.

## Orden propuesto

1. A1, A2, A3.
2. B1, B2, B3.
3. U1, U2, U3 (con prueba visual).
4. I1, B4–B7.
5. M1–M4 y una segunda pasada por los módulos no revisados.
