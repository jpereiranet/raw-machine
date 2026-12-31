# Trazabilidad y procedencia de playbooks — Scientific RAW (`raw-machine`)

División de ficheros (2026-12-30): lo que las entradas anteriores sitúan en `mcp/controller.py` puede estar ahora en `mcp/controller_{parameters,inputs,recipes,preview,chart,optics,export,view}.py` o `mcp/session_state.py`; lo de `gui/main_window.py`, en `gui/window_parts/`; y lo de `workflows/pipeline.py`, en `workflows/{inputs,statistics}.py`. Los flujos, controles y herramientas MCP de los playbooks no cambian. La preparación común de parámetros del motor (`session_develop_arguments`, `gui/state.py`) se verifica en `tests/unit/test_session_develop_arguments.py`.

Compatibilidad de modelo RAW frente a `UniqueCameraModel` DCP: `src/scientific_raw/calibration/compatibility.py` (`_match_camera_model`) admite además del alias registrado de Nikon D90 la composición `<camera_make> <camera_model>` cuando ambos campos están presentes (`CAMERA_MODEL_MAKE_MODEL_MATCH`), manteniendo `binding_status="conditional"` y exigiendo `camera_make`. Pruebas en `tests/unit/test_calibration_manifest.py` y documentación en `docs/specifications/calibration_integration_specification.md` y `docs/Playbooks/calibracion_json_dcp_y_color.md`.

Valores por defecto de política en modo batch (`BatchPolicySpec`, `BatchConfigDialog`, CLI `batch`): `accept_capture_deviations=True`, `on_mismatch="authorize_same_camera"` y `manifest_noise_policy="disable"`, documentados en `docs/Playbooks/exportacion_formatos_y_provenance.md`. El sidecar JSON por imagen en batch se escribe como `<stem>.json` (`src/scientific_raw/batch/runner.py`).

Directorio temporal: `src/scientific_raw/scratch.py`, GUI, MCP y pipeline; contrato
en `docs/adr/directorio_temporal.md`, pruebas previstas `tests/unit/test_scratch.py`.
Bloqueo entre procesos, limpieza, preferencias GUI y MCP verificados en el
entorno Conda con `tests/unit/test_scratch.py`; detalles y límites en el ADR.
Malvar por bloques y `memmap` se verificó también con un NEF Bayer real de
24,31 MP y con 25 MP sintéticos; la activación automática del pipeline con RAW
real de al menos 25 MP sigue pendiente. La equivalencia de bordes se cubre en
`tests/numerical/test_tiled_execution_h11.py`.
La preview rápida almacena sus arrays en mapas de lectura compartidos en GUI y
MCP; `tests/unit/test_scratch.py` cubre su vida útil, cierre, error y cambio de
directorio. La HFP usa `src/scientific_raw/gui/hfp_service.py` y
`src/scientific_raw/gui/display_color.py`; `tests/unit/test_hfp.py` y
`tests/numerical/test_display_color.py` verifican integración sintética,
obsolescencia y conversión a sRGB supuesto. El perfil ICC no se consulta.
Evidencia y límites: `docs/adr/preview_alta_fidelidad.md`. El botón HFP ocupa
una columna de funciones a la derecha de la columna de carta; ambas comparten
la mitad de la franja superior, frente al histograma.
El visor HFP desactiva el menú contextual de PyQtGraph para evitar temporizadores
de Qt creados por ese menú al iniciar; el menú de Preview sigue disponible.
Los selectores de tono y ruido usan una política de tamaño adaptable; en Qt
6.12.1 sobre Windows esto evita seis avisos de temporizador observados al
configurar su tamaño al arrancar. La selección y valores conservan su contrato.

Observabilidad MCP: `src/scientific_raw/mcp/{controller,tools,resources,qt_bridge}.py`, `src/scientific_raw/gui/{state,main_window}.py`, `src/scientific_raw/noise/chart_evaluation.py` y `src/scientific_raw/gui/sections/export_output.py` conectan resultados, procedencia, ROI, preview e informes de exportación. Los contornos de neutros del catálogo y `catalog_neutral` se trazan mediante `gui/widgets/preview_canvas.py`, `gui/main_window.py`, `mcp/controller.py`, `tests/unit/test_gui_skeleton.py` y `tests/unit/test_mcp_observability.py`; la validación visual con capturas reales está pendiente. Ver [playbook de cartas](../docs/Playbooks/medicion_cartas_cgats_y_ajuste_experimental.md) y [playbook MCP](../docs/Playbooks/cli_mcp_y_base_de_conocimiento.md).

Maquetación de ajuste fino tonal y WB: `src/scientific_raw/gui/sections/fine_tuning.py` y `tests/unit/test_tone_source.py`; altura dependiente de la fuente, verificada con Qt sin pantalla. La inspección visual en pantallas y escalados reales queda pendiente. En `gui/sections/tone.py` el aviso de fuente y los botones quedan fuera del `QFormLayout` para que un aviso de varias líneas no los recorte; el rótulo de la sección pasa a `3. Tone-OECF`.

Recuperación ante exposición base de catálogo ambigua: `src/scientific_raw/gui/main_window.py`, `src/scientific_raw/catalog/snapshot.py`, `tests/unit/test_gui_skeleton.py` y `tests/unit/test_rendering_layers.py`; estado efectivo consultable mediante MCP. Ver [calibración y color](../docs/Playbooks/calibracion_json_dcp_y_color.md). Pendiente comprobación con la captura afectada.

Evidencia de esta recuperación: Python 3.11.18, Windows AMD64, Intel Family 6 Model 151, Qt `offscreen`, temporales en el proyecto: `python -m pytest tests/unit/test_task_coordinator.py tests/unit/test_gui_skeleton.py -q` (64 aprobadas); `python -m pytest tests/unit/test_rendering_layers.py -k "not test_database_baseline_needs_one_value_and_travels_in_the_recipe and not test_cache_is_encrypted_and_plain_files_are_still_read" -q` (4 aprobadas). En la ejecución completa de este último archivo fallaron esas dos pruebas porque no se escribió el archivo de caché protegida en este entorno; no se ha verificado allí DPAPI. No hay tolerancia numérica aplicable a la recuperación de GUI.

La pestaña Ruido y el ensayo local de la secuencia neutral se implementan en `src/scientific_raw/gui/widgets/analysis_tabs.py`, `src/scientific_raw/gui/main_window.py` y `src/scientific_raw/noise/chart_evaluation.py`; referencia y límites en el playbook de óptica y `docs/adr/ruido_manifiesto_misma_captura.md`. Pruebas: `tests/unit/test_noise_chart_evaluation.py`, `tests/unit/test_noise_gui.py` y `packages/sensor-noise-core/tests/test_resolve.py`. El productor y consumidor usan manifiesto 1.2 y ruido 1.1; falta validación con datos reales.

La dependencia opcional ausente se comunica en el estado de ruido GUI/MCP sin interrumpir medición e histograma; regresión sintética en `tests/unit/test_gui_skeleton.py`.

Corrección de procedencia RAW: `src/scientific_raw/noise/adapters.py` admite la decodificación anterior a la cadena radiométrica sin aceptar otras correcciones. El resolver admite además modelos `estimated` de la misma captura dentro del rango observado. Pruebas en `tests/unit/test_noise_resolution_adapter.py` y `packages/sensor-noise-core/tests/test_resolve.py`; el playbook de ruido describe el comportamiento.

E1 de ruido: el playbook de óptica y ruido documenta `packages/sensor-noise-core/`, su extra opcional fijado en ambos proyectos y `docs/contracts/noise_statistics_v1.md`; evidencia de instalación y pruebas sintéticas en `docs/analysis/ruido_e1_evidencia.md`, pruebas en `packages/sensor-noise-core/tests/test_e1.py` e inventario en `inventory/algorithms/noise.sensor_noise_core.yaml`. Esta entrada describe el estado inicial E1; las etapas posteriores añaden integración y filtrado experimental. La validación física sigue pendiente.

E2 parcial: el analizador experimental `packages/sensor-noise-core/src/sensor_noise_core/chart.py`, `tests/test_chart.py` y el ensayo `benchmarks/noise_block_quality.py` se documentan en `docs/analysis/ruido_e2_evidencia.md`; el rechazo estructural opcional no tiene umbral validado y faltan ROI reales y aplicación en ambos programas. No se habilita uso automático.

E3 parcial: la generación de manifiesto del productor utiliza `characterization_manifest/noise_chart.py` y su esquema 1.1; el lector de raw-machine admite explícitamente 1.1.x. El ensayo sintético de equivalencia de muestras está en `tests/unit/sampling/test_noise_chart_adapter.py` del productor y la regresión del consumidor en `tests/unit/test_calibration_manifest.py`. En E3 no se había conectado el denoise ni validado con capturas reales.

El playbook de calibración registra la lectura de manifiestos 1.1.x y su límite: `src/scientific_raw/calibration/manifest.py` reconoce la versión, y el revelado posterior resuelve el modelo bajo las condiciones de autorización documentadas.

E4: la API `packages/sensor-noise-core/src/sensor_noise_core/{resolve,blind}.py` y `src/scientific_raw/noise/adapters.py` se documenta en el playbook de ruido y en `docs/analysis/ruido_e4_evidencia.md`. Pruebas: `packages/sensor-noise-core/tests/test_resolve.py` y `tests/unit/test_noise_resolution_adapter.py`. E5 conecta el resolver al revelado; la GUI y las ROI actuales se conectan en E6; los estimadores de carta y ciego no autorizan aplicación automática.

E5 parcial: `packages/sensor-noise-core/src/sensor_noise_core/restoration.py`, `src/scientific_raw/noise/nlm_operator.py`, el pipeline y los argumentos CLI se trazan a los playbooks de ruido y CLI. Pruebas y restricciones: `docs/analysis/ruido_e5_evidencia.md`; sin validación física; interfaz, tiles y GPU se añadieron posteriormente.

Actualización LCA: el operador CFA 2.0.0, GUI, exportación y MCP están conectados. `get_lca_diagnostics`, `analyze_lca` y `develop_and_export` con `lca_options` se implementan en `src/scientific_raw/mcp/{tools,controller}.py`; los criterios y alerta de cobertura están en `src/scientific_raw/optics/lca_engine/estimate.py`. Pruebas: `tests/numerical/test_lca_adapter.py`, `tests/unit/test_mcp_server_and_gui.py`, `tests/unit/test_gui_skeleton.py` e `tests/integration/test_h07_end_to_end.py`. Se ha ensayado una captura real concreta; falta validación independiente y más cámaras, y los controles manuales de GUI siguen pendientes.

La exportación ya no crea archivos de máscara espacial: `src/scientific_raw/export/{validity,tiff,jpeg}.py` conservan la fracción inválida y la advertencia en el diagnóstico; la máscara permanece en memoria. `tests/integration/test_h07_end_to_end.py` verifica que no se genera el TIFF auxiliar.

La actualización de preview LCA y su estado visible se verifican en `tests/numerical/test_lca_adapter.py` y `tests/unit/test_gui_skeleton.py`; la ruta usa `gui/preview_service.py` antes de superpixel y presenta el resultado en `gui/main_window.py`.

El botón LCA, la referencia cero de la gráfica y la eliminación del selector visual de dominio se trazan a `src/scientific_raw/gui/sections/optics.py`, `src/scientific_raw/gui/widgets/analysis_tabs.py`, `src/scientific_raw/gui/agent_highlighter.py` y `src/scientific_raw/mcp/qt_bridge.py`; se verifican en `tests/unit/test_gui_skeleton.py` y `tests/unit/test_mcp_server_and_gui.py`. El dominio MCP permanece limitado a CFA.

- **Repositorio origen:** `raw-machine` (`scientific_raw`)
- **Commit de referencia verificado:** `b5cbdf0` (`mcp lunes noche`)
- **Guía de autoría aplicada:** `metron-csk/docs/governance/04_imageqa_evo_playbook_authoring_guide.md`
- **Directorio de playbooks generados:** `docs/Playbooks/` (8 documentos operativos modulares, sin rutas locales ni identificadores reservados CSK en el cuerpo operativo)
- **Entorno Python/Conda declarado:** `raw-machine` (`F:\anaconda3\envs\raw-machine\python.exe`)

## 1. Mapa de playbooks y cobertura de código fuente

Indicador `Zoom: N%` (`zoom_bar.zoom_level_label`) en la barra de zoom: `zoom_bar.py` y `preview_canvas.py`; verificado en `test_gui_skeleton.py::test_zoom_bar_shows_current_zoom_level` (Qt `offscreen`, sin prueba manual con rueda física). MCP ya expone `zoom_percent` de la pestaña Preview; el zoom de HFP y detalle no tiene campo MCP.

Actualización de controles de carta, muestreo puntual Lab, advertencia de preview rápida y altura de la franja superior: `chart_controls.py`, `preview_canvas.py`, `zoom_bar.py`, `main_window.py` y `mcp/controller.py`; pruebas previstas en `test_gui_skeleton.py`. Verificación de ejecución pendiente por indisponibilidad del entorno Conda en este equipo.

| Playbook (`docs/Playbooks/`) | Subsistemas / paneles cubiertos | Módulos fuente verificados | Especificaciones, políticas y contratos contrastados |
|---|---|---|---|
| [espacio_de_trabajo_y_previsualizacion.md](../docs/Playbooks/espacio_de_trabajo_y_previsualizacion.md) | Ventana principal (`1360×860`), histograma lineal/log (`<0`/`>1`, alcance de parches), visor `PreviewCanvas` 1:1, `ZoomBar`, `AccordionContainer`, consola inferior y menús `Vista` / `Agente IA (MCP)` | `src/scientific_raw/gui/main_window.py`, `src/scientific_raw/gui/state.py`, `src/scientific_raw/gui/preview_service.py`, `src/scientific_raw/gui/widgets/{preview_canvas,zoom_bar,histogram_widget,accordion}.py`, `src/scientific_raw/gui/agent_highlighter.py` | `README.md`, `ARCHITECTURE.md` |

La geometría de la columna lateral y el espacio reservado para su barra se
comprueban en `tests/unit/test_gui_skeleton.py`; el desplazamiento horizontal
puede ser necesario con fuentes o escalas de pantalla grandes. Es una disposición
visual sin parámetros ni resultados de procesamiento nuevos para MCP.
La barra de zoom compartida por Preview y HFP dispone de márgenes verticales
simétricos; es un ajuste visual sin cambios en el estado MCP.
El histograma HFP se calcula en `gui/hfp_service.py` sobre RGB codificado del
espacio de exportación, se muestra en `gui/widgets/histogram_widget.py` y se
expone también sin GUI mediante `get_high_fidelity_preview`; estado visual y
selección se exponen en `get_preview_data` y `set_preview_view`. Evidencia
sintética: `tests/unit/test_hfp.py`; sin validación física con RAW real.
El fallback de incompatibilidad strict vuelve a Preview en GUI y expone las
comprobaciones mediante `get_high_fidelity_preview` también sin GUI; cubierto
con pruebas sintéticas en `tests/unit/test_hfp.py`, pendiente de caso real.
El alias registrado de modelo Nikon D90 se documenta en el playbook de
calibración y se comprueba en `tests/unit/test_calibration_manifest.py`; la
sesión real confirmó la resolución condicional, sin validar un revelado HFP.
El tiempo de exposición del resumen de entrada se presenta en formato compacto
solo en GUI; MCP mantiene los segundos originales. Cobertura de formato en
`tests/unit/test_exposure_display.py`.
El resumen de Entrada separa identidad por SHA-256, compatibilidad de cámara y
recuento de metadatos; los mismos checks se exponen en MCP/CLI mediante
`validate_calibration_service`. Evidencia sintética en
`tests/unit/test_capture_metadata_audit.py`; la identidad no valida iluminación.
La búsqueda del CAL homónimo se comparte entre GUI y MCP; la ruta, selección y
validación se exponen mediante `load_raw_file` y `get_session_overview`.
Cobertura sintética en `tests/unit/test_adjacent_cal.py`; sin prueba física de
revelado completo. Ver `docs/analysis/analisis_autocarga_cal_junto_raw.md`.
| [decodificacion_raw_y_radiometria.md](../docs/Playbooks/decodificacion_raw_y_radiometria.md) | Sección `1` carga RAW, desempaquetado `rawpy`/LibRaw sin `postprocess()`, patrones Bayer `R/G1/G2/B`, `raw.linearize_table`, `raw.subtract_black`, `raw.normalize_per_plane`, `raw_domain.id` | `src/scientific_raw/decoders/{rawpy_adapter,cfa}.py`, `src/scientific_raw/radiometry/{operators,normalization,domain_id}.py`, `src/scientific_raw/core/{domains,buffers,errors,metadata}.py` | `docs/specifications/raw_domain_specification.md`, `docs/contracts/calibration_json_consumer_contract.md`, `inventory/operators/raw.*.yaml` |
| [calibracion_json_dcp_y_color.md](../docs/Playbooks/calibracion_json_dcp_y_color.md) | Sección `1` carga JSON/DCP y validación de compatibilidad (`strict`/`standard`; la GUI muestra `calibrated` para `standard`), sección `2` origen WB y capas DCP, `ManifestProfileAdapter`, `BinaryDcpAdapter`, evaluador común `float64`, `color.xyz_to_working_rgb` | `src/scientific_raw/calibration/{manifest,compatibility}.py`, `src/scientific_raw/color/{dcp_parser,evaluator,profile,operators,transforms}.py`, `src/scientific_raw/gui/sections/{input_calibration,color_wb}.py`, `src/scientific_raw/workflows/pipeline.py` | `docs/contracts/calibration_json_consumer_contract.md`, `docs/analysis/calibration_manifest_audit.md`, `docs/specifications/calibration_integration_specification.md`, `docs/specifications/dcp_processing_specification.md`, `inventory/operators/color.*.yaml` |
| [demosaicing_y_reconstruccion.md](../docs/Playbooks/demosaicing_y_reconstruccion.md) | Sección `4. Demosaicing` (10 algoritmos Bayer + parámetros dinámicos), `malvar2004` con tiling automático `>= 25 MP`, comparación localizada por parche (`compare_patch_from_cfa`) y reconstrucción multiframe `reconstruction.pixel_shift@1.0.0` | `src/scientific_raw/reconstruction/demosaicing/{operators,patterns}.py`, `src/scientific_raw/gui/sections/demosaicing.py`, `src/scientific_raw/measurement/reconstruction_comparison.py`, `src/scientific_raw/reconstruction/pixel_shift/{operators,accumulator,protocol,dng_combined}.py` | `docs/specifications/reconstruction_specification.md`, `docs/specifications/pixel_shift_specification.md`, `docs/policies/software_license_policy.md`, `inventory/algorithms/*.yaml`, `inventory/camera_protocols/gfx100_16shot_synthetic_v1.yaml` |
| [medicion_cartas_cgats_y_ajuste_experimental.md](../docs/Playbooks/medicion_cartas_cgats_y_ajuste_experimental.md) | Barra de carta, catálogo de 16 cartas, ROI y autodetección Classic, lector CGATS (`<= 8 MB`, D50/2°), `measure_cfa`, pestañas `Mediciones`, `Delta-E`, `OECF`, `WB`, ajuste fino experimental WB (`soft_l1`) y tonal (`Cauchy L*` / `PCHIP` con cola proporcional) | `src/scientific_raw/gui/widgets/{chart_controls,measurements_table,analysis_tabs}.py`, `src/scientific_raw/gui/sections/fine_tuning.py`, `src/scientific_raw/measurement/{card_catalog.json,catalog,cgats,chart_detection,chart_geometry,color_readings,plot_data,radiometric_samples,reference_color,regions,tonal,tone_chart,tone_curve,wb_chart,white_balance}.py`, `src/scientific_raw/tone/operators.py` | `docs/policies/validation_strategy.md`, `docs/contracts/calibration_json_consumer_contract.md`, `inventory/operators/tone.*.yaml` |
| [optica_ruido_y_ejecucion_por_tiles.md](../docs/Playbooks/optica_ruido_y_ejecucion_por_tiles.md) | Secci?n 5 y pesta?a LCA, ruido CFA, precisi?n y tiles | `src/scientific_raw/optics/`, `src/scientific_raw/gui/sections/optics.py`, `src/scientific_raw/gui/widgets/analysis_tabs.py`, `src/scientific_raw/workflows/pipeline.py`, `src/scientific_raw/export/validity.py` | `inventory/algorithms/optics.lca_engine.yaml`, `docs/analysis/analisis_integracion_lca_0.1.0.md` |
| [exportacion_formatos_y_provenance.md](../docs/Playbooks/exportacion_formatos_y_provenance.md) | Sección `8. Salida y Exportación`, advertencia GUI por perfil ausente, `export.tiff` (`float32`/`uint16`, BigTIFF `>= 3.5 GiB`, metadatos JSON), `export.jpeg` (`uint8` `1..100`), `ProcessingRecipe`, `ProcessingReport` (sidecar `<nombre>.json`), `RecipeExecutor` y prevención de dobles correcciones | `src/scientific_raw/gui/sections/export_output.py`, `src/scientific_raw/export/{tiff,jpeg}.py`, `src/scientific_raw/provenance/{recipe,executor,hashing}.py`, `src/scientific_raw/workflows/pipeline.py` | `docs/policies/numerical_precision.md`, `inventory/operators/export.tiff.yaml`, `tests/unit/test_gui_skeleton.py` |
| [cli_mcp_y_base_de_conocimiento.md](../docs/Playbooks/cli_mcp_y_base_de_conocimiento.md) | CLI `scientific-raw` (`inspect`, `validate`, `develop`, `mcp`, `gui`), servidor JSON-RPC 2.0 HTTP/stdio (`bridge`/`standalone`), `GuiMcpBridge`, 24 herramientas locales + 9 `knowledge_*`, 7 recursos, 2 prompts, `AgentUiHighlighter` y diálogo `KnowledgeAuthDialog` | `src/scientific_raw/cli/main.py`, `src/scientific_raw/mcp/{server,controller,tools,knowledge_tools,qt_bridge,resources,prompts,registry,schemas,exceptions}.py`, `src/scientific_raw/gui/{knowledge_auth_dialog,agent_highlighter}.py`, `src/scientific_raw/auth/{manager,knowledge_client,schemas,store,exceptions}.py` | `AGENTS.md`, `README.md` |

Fuente externa de ruido y estimador robusto: `packages/sensor-noise-core/src/sensor_noise_core/{external,resolve,restoration,gpu,chart}.py` y `src/scientific_raw/noise/nlm_operator.py` se trazan al playbook de óptica y ruido. Pruebas: `packages/sensor-noise-core/tests/test_external.py`, `test_resolve.py`, `tests/integration/test_noise_nlm_pipeline.py` y, en el productor, `tests/unit/sampling/test_noise_chart_adapter.py`. Evidencia y límites en `docs/analysis/ruido_fuente_externa_evidencia.md`; la base de datos de perfiles y los controles GUI/MCP no existen todavía.

E6–E7 parcial: `src/scientific_raw/gui/sections/{noise,export_output}.py`, `src/scientific_raw/gui/state.py`, `src/scientific_raw/noise/nlm_operator.py`, `packages/sensor-noise-core/src/sensor_noise_core/{restoration,gpu,diagnostics}.py` y MCP se trazan a los playbooks de ruido, exportación y CLI. Ensayos y límites: `docs/analysis/ruido_e6_e7_evidencia.md`; pruebas en `tests/unit/test_noise_gui.py`, `tests/integration/test_noise_nlm_pipeline.py` y `tests/numerical/test_noise_gpu.py`. Falta validación física y completar la interfaz del productor.

La disposición compacta de Tono y Ruido y los valores manuales se comprueban en `tests/unit/test_noise_gui.py`; es un cambio visual sin parámetros MCP nuevos.
La cancelación de exportación durante ruido se expone por `get_export_status` y
`cancel_export_noise`; no activa la corrección y no se muestra en la GUI. Pruebas sintéticas en
`tests/unit/test_noise_gui.py`.
El coordinador y diálogo cubren inspección RAW, validación CAL, preview, HFP,
detección y medición de carta, WB, tono, ruido y exportación GUI. Las
remediciones y las llamadas MCP equivalentes usan workers; `get_task_status`
expone estado y `TASK_BUSY` bloquea escrituras durante estas tareas. MCP sin
GUI serializa tareas modificadoras. Los lotes y algunas operaciones de recetas
siguen pendientes. Pruebas sintéticas en `tests/unit/test_task_coordinator.py`,
`tests/unit/test_gui_skeleton.py` y `tests/unit/test_mcp_server_and_gui.py`.

## 2. Discrepancias y brechas observadas entre GUI/MCP y `develop_raw_service` (commit `b5cbdf0`)

Durante la auditoría del código fuente para garantizar que ningún playbook atribuya como conectado lo que aún no está propagado de extremo a extremo, se verificaron explícitamente las siguientes diferencias reales en el estado actual:

1. **Controles de `5. Óptica` y `6. Ruido` (`DevelopParameters` vs `develop_raw_service`):**
   - `OpticsSection`, `NoiseSection` y `McpCapabilityRegistry` (`update_parameters`) almacenan `lca_enabled`, `lca_domain`, `denoise_radius` y `denoise_strength` en `DevelopParameters`.
   - GUI y MCP transmiten LCA y las opciones de denoising al servicio de revelado. La correcci?n LCA exige bilineal o Malvar y exporta la m?scara auxiliar si se aplica.
2. **Casillas de capas DCP (`ColorWbSection`) y exposición (`ToneSection.ev_spin`; la casilla de autorización se retiró):**
   - `apply_hue_sat_map`, `apply_look_table`, `apply_tone_curve` y `apply_baseline_exposure` llegan a previsualización, exportación, HFP, lote, MCP y CLI; la ganancia de carta sigue controlada por `chart_exposure_gain` o `chart_tone_nodes`.
3. **Pixel-Shift multiframe (`reconstruction.pixel_shift@1.0.0`):**
   - El acumulador de 4 fases / 16 disparos, la detección de movimiento, el control de deriva fotométrica y el inspector de DNG combinado están implementados y registrados en biblioteca sobre protocolos sintéticos (`GENERIC_BAYER_4PHASE_V1`, `GFX100_16SHOT_SYNTHETIC_V1`), sin interfaz GUI ni subcomando CLI integrado todavía.
4. **Exportación JPEG en CLI:**
   - `scientific-raw develop` expone `--encoding float32|uint16` para salida TIFF; la exportación a `JPEG` (`uint8`) está expuesta en GUI (`8. Salida y Exportación`), MCP (`update_parameters(output_format="jpeg")` + `develop_and_export`) y API (`develop_raw_service(output_format="jpeg")`).

## 3. Verificación y comprobaciones ejecutadas

| Comprobación | Resultado observado | Observaciones y limitaciones |
|---|---|---|
| Ejecución de `pytest` sobre `tests/` en `F:\anaconda3\envs\raw-machine\python.exe` | **No ejecutado (`No module named pytest`)** | En el entorno Conda `raw-machine` están instalados los paquetes runtime/GUI (`rawpy 0.28.0`, `PySide6 6.12.1`, `pyqtgraph 0.14.0`, `colour-demosaicing 0.2.7`, `colour-checker-detection 0.2.3`, `numpy 2.4.6`, `scipy 1.17.1`, `ruff 0.17.6`), pero `pytest` no figura instalado en dicho entorno en esta máquina. Se deja constancia explícita sin atribuir resultados de suite pytest en esta sesión. |
| Inspección estática `ruff check src tests` (`raw-machine` env) | **Ejecutado** (`478` avisos preexistentes en estilo/orden de imports de código fuente y tests, 0 archivos de código modificados) | Ningún archivo bajo `src/`, `tests/` o `tools/` fue alterado al redactar los playbooks. |
| Validación estructural automatizada de `docs/Playbooks/*.md` | Verificada tras la redacción final | Tamaño `> 1,500 bytes` en los 8 archivos, anclas `{#...}` en inglés únicas y en `snake_case` sobre todos los encabezados `##`, enlaces relativos cruzados válidos, 0 encabezados YAML falsos, 0 IDs reservados CSK y 0 rutas locales/archivos de mantenimiento en el cuerpo de los playbooks. |

El selector de calibración usa `.cal` para el manifiesto JSON; la lectura de archivos históricos sigue disponible. Véanse `src/scientific_raw/gui/sections/input_calibration.py`, `src/scientific_raw/mcp/tools.py` y el playbook de calibración.

Las etiquetas de entrada `CAL` y selección de referencia `Usar CAL` se definen en `src/scientific_raw/gui/sections/input_calibration.py` y `src/scientific_raw/gui/widgets/chart_controls.py`; los nombres de controles MCP se actualizan en `src/scientific_raw/gui/agent_highlighter.py`.

## Recetas de revelado y condiciones de captura

- Implementación propia: `decoders/capture_metadata.py`, `calibration/{capture_audit,recipe_audit}.py`, `provenance/{develop_recipe,recipe_adjustments}.py`, `workflows/pipeline.py`, GUI y MCP. Sin dependencias nuevas ni copia de código del productor con licencia pendiente.
- Pruebas: `tests/unit/test_recipe_preparation.py`, `test_recipe_profile_inputs.py`, `test_recipe_adjustments.py`, `test_recipe_transfer_authorization.py`, `test_develop_recipe.py`, `test_recipe_audit.py`, HFP y GUI. Cubren integridad, aceptación, cancelación, controles, WB, HFP y exposición sintéticos. La comparación de exposición usa tolerancias relativas y absolutas de 1e-12.
- Resultado: en Windows, CPU AMD64 Family 25 Model 68, Python 3.11.18 y NumPy 2.4.6, `python -m pytest tests/unit tests/integration/test_h07_end_to_end.py tests/numerical/test_tiled_execution_h11.py -q -p no:cacheprovider --basetemp=<temporal aislado>` produjo 243 pruebas aprobadas en 25,91 s. La suite completa del repositorio no se ejecutó.
- Playbooks: `espacio_de_trabajo_y_previsualizacion.md`, `cli_mcp_y_base_de_conocimiento.md`, `calibracion_json_dcp_y_color.md`; ADR: `docs/adr/autorizacion_transferencia_receta.md`. La aceptación se vincula a receta y RAW y se invalida al cambiar de captura.
- Limitaciones: no se ha validado con RAW reales; las LUT DCP activas no implementadas y ruido MANIFEST de otra captura impiden la carga. Una referencia CGATS externa no viaja en la receta y se advierte. La iluminación y la identidad de unidad no quedan verificadas.

Lectura de manifiestos 1.3.x: `src/scientific_raw/calibration/manifest.py` admite el esquema con `manifest_stage: "final"` y rechaza el intercambio de colorimetría; documentado en `calibracion_json_dcp_y_color.md` y en el contrato del consumidor. Pruebas en `tests/unit/test_calibration_manifest.py`. Verificado con `.cal` generados por el productor a partir de dos capturas: los modelos matriciales cargan y reproducen sus vectores; los perfiles con `HueSatMap` activa cargan pero no se evalúan. Sin interpolación de dos iluminantes.

Doble iluminante: `color/illuminants.py` y `color/evaluator.py` interpolan las dos matrices según el neutro de la toma; decisión en `docs/adr/ADR-007-dual-illuminant-interpolation.md` y comportamiento en `calibracion_json_dcp_y_color.md`. Pruebas sintéticas en `tests/numerical/test_dual_illuminant.py`. Contrastado con un perfil dual del productor (A y D50): misma temperatura inferida y misma matriz. Sin validación con una captura bajo luz intermedia ni presentación en GUI o MCP.

## Aceleración en CPU (fase 0)

- Implementación propia: `execution/{parallel,workers,cpu_executor}.py`, `reconstruction/demosaicing/operators.py`, `color/transforms.py`, `gui/{preview_service,batch_dialog}.py`, `decoders/rawpy_adapter.py`, `batch/runner.py`. Sin dependencias nuevas.
- Playbooks: `optica_ruido_y_ejecucion_por_tiles.md`, `exportacion_formatos_y_provenance.md`. Medidas y alcance en `docs/analysis/plan_aceleracion_gpu.md`.
- MCP: sin herramientas nuevas; el paralelismo de lotes ya se expone como `execution.max_workers`.
- Pruebas: `tests/unit/test_cpu_acceleration.py` (igualdad exacta entre tiles e imagen completa, TRC, caché de preview, control de lotes e inspección caducada).

## GPU en la previsualización (fase 1)

- Implementación propia: `execution/backend.py`, `gui/preview_gpu.py`, `gui/{preview_service,state,main_window}.py`, `gui/sections/precision_exec.py`, MCP (`preview_backend`).
- Dependencias opcionales (extra `gpu`): CuPy (MIT), librerías CUDA 12.1 de NVIDIA (EULA propietaria), véase `THIRD_PARTY_NOTICES.md`.
- Playbooks: `espacio_de_trabajo_y_previsualizacion.md` (hoy `#compute_device`), `optica_ruido_y_ejecucion_por_tiles.md`.
- Pruebas: `tests/unit/test_gpu_preview.py` (NumPy siempre; CuPy si hay GPU), `tests/numerical/test_noise_gpu.py`, `tests/conftest.py`.

## GPU en la exportación y el batch (fase 2)

- Implementación propia: `execution/gpu_kernels.py`, operadores de demosaico y color, `workflows/pipeline.py`, `batch/{schemas,runner}.py`, CLI (`--backend`), MCP (`export_backend`), GUI (`precision.export_backend_combo`, `batch.backend_combo`). Sin dependencias nuevas.
- Playbook: `exportacion_formatos_y_provenance.md#export_engine`.
- Pruebas: `tests/unit/test_gpu_export.py`, `tests/integration/test_batch_dual_output_and_runner.py` (variante GPU).
- Fase 3, demosaico: Menon, DCB, MLRI, ARI y VNG4 comparten código NumPy/CuPy (`reconstruction/demosaicing/{operators.py,algorithms/}`, `execution/gpu_kernels.py`), en float64. Pruebas: `tests/unit/test_gpu_demosaic_tiles.py`. DLMMSE se suma después, con la estimación de ruido sobre toda la imagen. AHD pasa a GPU con la versión 1.0.1 (empates exactos). Superpíxel sigue en CPU.
- Fase 4, enfoque: `detail/sharpen.py` y `execution/backend.py` (`array_modules`). Pruebas: `tests/unit/test_gpu_sharpen.py`.
- Fase 3, objetivo: `optics/lens_operator.py`, `gui/preview_service.py` y `packages/optics-core/src/optics_core/model.py` (las ecuaciones aceptan arrays CuPy). Pruebas: `tests/unit/test_gpu_lens.py`.

Perfiles de ruido de cámara: `src/scientific_raw/noise/profile_catalog.py`, `src/scientific_raw/workflows/pipeline.py`, `src/scientific_raw/noise/{nlm_operator,chart_evaluation}.py`, `src/scientific_raw/gui/{state,sections/noise}.py`, `src/scientific_raw/batch/runner.py`, `src/scientific_raw/cli/main.py` y `src/scientific_raw/mcp/{controller,tools,qt_bridge}.py` se trazan al apartado `#noise_catalog` del playbook de óptica y ruido. Pruebas: `tests/unit/test_noise_profile_catalog.py`. Sin validación física ni revisión visual de la GUI.

HueSatMap DCP: `src/scientific_raw/color/{hue_sat_map,evaluator,operators,dcp_parser}.py`, `src/scientific_raw/calibration/manifest.py`, `src/scientific_raw/execution/gpu_kernels.py`, `src/scientific_raw/gui/{preview_service,preview_gpu,sections/color_wb}.py`, `src/scientific_raw/workflows/pipeline.py` y `src/scientific_raw/measurement/` se trazan a `calibracion_json_dcp_y_color.md#hue_sat_map`. Pruebas: `tests/unit/test_hue_sat_map.py`. Contrastado con los vectores y el evaluador de camera-calibrations; sin revisión visual de la GUI.

## Corrección de objetivo por perfil de catálogo

- Implementación: `packages/optics-core`, `src/scientific_raw/optics/{lens_catalog,lens_operator}.py`, `workflows/pipeline.py`, `gui/{sections/optics,preview_service,main_window}.py`, CLI `lens-list` y `develop --lens-id`, MCP `list_lens_profiles`, batch.
- Playbooks: `optica_ruido_y_ejecucion_por_tiles.md#lens_profile`, `cli_mcp_y_base_de_conocimiento.md`. Inventario: `inventory/algorithms/optics.lens_profile.yaml`.
- Verificado: `tests/unit/test_optics_core.py`, `tests/unit/test_lens_correction.py`; recorrido con una captura D90 por GUI sin pantalla, CLI y MCP.
- Pendiente: comparación con la librería Lensfun, medición del objetivo, GPU, opcodes DNG.
- Lente del CAL (`lens_calibration`): `optics/cal_lens.py`; verificado con `tests/unit/test_cal_lens.py` (datos sintéticos). Pendiente: una captura RAW real con su CAL medido.

## Datos de cámara: caché primero y receta 1.2.0

- Implementación: `src/scientific_raw/catalog/{client,snapshot}.py`, `noise/{profile_catalog,chart_evaluation}.py`, `optics/lens_catalog.py`, `provenance/develop_recipe.py`, `workflows/pipeline.py`, `gui/{sections/input_calibration,sections/optics,main_window,preview_service,agent_highlighter}.py`, CLI `profiles` y `--offline-profiles`, MCP `get_camera_data_status`, `update_camera_data`, `set_catalog_offline`.
- Playbooks: `optica_ruido_y_ejecucion_por_tiles.md#camera_data`, `#recipe_camera_data`, `cli_mcp_y_base_de_conocimiento.md`. Decisiones: `docs/adr/ADR-008-origen-color-catalogo-y-receta.md`.
- Pruebas: `tests/unit/test_catalog_cache_and_snapshot.py`, `test_noise_profile_catalog.py`, `test_develop_recipe.py`.
- Receta sin CAL: `provenance/develop_recipe.py`, `workflows/pipeline.py`, `calibration/{capture_audit,recipe_audit}.py`, `batch/{runner,schemas}.py`, `gui/{batch_dialog,main_window}.py`, `mcp/controller.py`, CLI `develop`. Playbooks: `espacio_de_trabajo_y_previsualizacion.md`, `exportacion_formatos_y_provenance.md#batch_processing`. Pruebas: `tests/unit/test_recipe_without_cal.py`; lote y carga con RAW Nikon D90 y D610.
- Pendiente: revisión visual de la GUI.

## Color de la base de perfiles de cámara y selector de origen

- Implementación: `src/scientific_raw/color/catalog_profile.py`, `catalog/snapshot.py`, `calibration/compatibility.py`; tablas servidas por `api-camera-profile` (`hue_sat_maps`).
- Selector: `gui/{state,hfp_service,main_window,preview_service,sections/input_calibration,sections/export_output}.py`, `workflows/pipeline.py`, `provenance/develop_recipe.py`, `batch/runner.py`, CLI `--color-source`, MCP `update_parameters(color_source)` y `get_camera_data_status`.
- Playbook: `calibracion_json_dcp_y_color.md#catalog_color`, `#color_source`.
- Verificado: `tests/unit/test_catalog_color.py`, `test_color_source_selection.py`; un RAW Nikon D90 con los tres orígenes (vista previa y exportación MCP sin interfaz); comparación con cuatro DCP Adobe Standard.
- Pendiente: despliegue de la API, codificación de las tablas con varias divisiones en valor, validación del efecto de `CameraCalibration`.

Capas opcionales y caché cifrada: `src/scientific_raw/color/rendering.py`, `src/scientific_raw/catalog/{protection,client,snapshot}.py`, `src/scientific_raw/workflows/pipeline.py`, `inventory/operators/color.profile_look.yaml`; pruebas en `tests/unit/test_rendering_layers.py`.

## Selección de perfiles de ruido con varios candidatos (2026-12-24)

- Código: `src/scientific_raw/noise/profile_catalog.py`; pruebas: `tests/unit/test_noise_profile_catalog.py`.
- Playbooks: `optica_ruido_y_ejecucion_por_tiles.md#noise_catalog`. Sin cambios de controles, parámetros ni herramientas MCP.
- Pendiente: comprobación en la GUI con capturas reales.

## Origen de ruido: disponibilidad y AUTO

- Archivos: `src/scientific_raw/noise/{source_status,profile_catalog}.py`, `src/scientific_raw/gui/sections/noise.py`, `gui/{state,main_window}.py`, `batch/runner.py`, `catalog/snapshot.py`.
- Controles: desaparece `noise.catalog_check`; nuevo `noise.source_status`. MCP: `get_parameters` expone `noise_sources`; `denoise_catalog` pasa a permitir la descarga en AUTO.
- Playbooks: `optica_ruido_y_ejecucion_por_tiles.md`.
- Verificado: `tests/unit/test_noise_source.py` (datos sintéticos). Pendiente: comparación física; la disponibilidad del CAL comprueba captura y contrato, no el dominio CFA completo.

## Origen de la lente: automático, CAL y base de datos

- Archivos: `src/scientific_raw/optics/{source_status,lens_catalog}.py`, `gui/sections/optics.py`, `gui/{state,main_window,preview_service}.py`, `workflows/pipeline.py`, `batch/runner.py`, `provenance/develop_recipe.py`.
- Controles: `optics.lens_source`, `optics.source_status`. Parámetro `lens_source` (GUI, lote, MCP, receta 1.3.0); MCP `get_parameters` expone `lens_sources`. `lens_enabled` pasa a estar desactivado por defecto.
- Playbooks: `optica_ruido_y_ejecucion_por_tiles.md#lens_source`.
- Verificado: `tests/unit/test_lens_source.py` (datos sintéticos). Pendiente: validación con una lente medida de una cámara y RAW reales.

## LCA manual

- Archivos: `src/scientific_raw/optics/lca_manual.py`, `optics/lca_engine/resample.py` (parámetro `window`), `gui/sections/lca_controls.py`, `gui/{state,preview_service}.py`, `workflows/pipeline.py`, `batch/runner.py`.
- Controles: `optics.lca_mode`, `optics.lca_estimate`, `optics.lca_reset`, `optics.lca_advanced`, `optics.lca_corner`, `optics.lca_loupe`, `optics.lca_status`; desaparece `optics.lca_check` y la casilla de TCA. MCP: `lca_method`, coeficientes y `estimate_manual_lca`.
- Playbooks: `optica_ruido_y_ejecucion_por_tiles.md#lca_manual`.
- Verificado: `tests/unit/test_lca_manual.py` (datos sintéticos). Pendiente: validación con aberración real; la lupa no se expone por MCP.

## Geometría y viñeteado manuales

- Archivos: `packages/optics-core/src/optics_core/{manual,providers}.py`, `src/scientific_raw/optics/{lens_manual,lens_catalog,lens_operator,source_status}.py`, `gui/sections/{lens_manual_controls,optics}.py`, `gui/widgets/preview_canvas.py`, `gui/{state,preview_service,main_window}.py`, `workflows/pipeline.py`, `batch/runner.py`.
- Controles: `optics.manual_grid`, `optics.manual_reset`, `optics.manual_copy_cal`, `optics.manual_copy_catalog`; opción `manual` en `optics.lens_source`. MCP: parámetros `lens_*` y `copy_manual_lens`.
- Playbooks: `optica_ruido_y_ejecucion_por_tiles.md#lens_manual`.
- Verificado: `tests/unit/test_lens_manual.py` (datos sintéticos). Pendiente: validación con un objetivo real; cuadrícula y borrador sin MCP.

## Reorganización del panel Óptica

- Sustituye a lo anterior sobre controles: desaparecen `optics.lens_source`, `optics.lens_enabled`, la lupa (`optics.lca_loupe`, `optics.lca_corner`) y sus opciones de origen; nuevos `optics.tabs`, `optics.distortion_source`, `optics.apply`, `optics.lca_copy_profile`, `optics.lca_copy_cal`.
- Parámetros nuevos: `tca_source`, `optics_apply`. Playbook: `optica_ruido_y_ejecucion_por_tiles.md#lca_manual`.
- Verificado: `tests/unit/test_{lca_manual,lens_manual,lens_source}.py`. Pendiente: uso interactivo y objetivo real.

## Selector único de origen tonal

- Control `tone.tone_source_combo` (sustituye a `tone.tone_model_combo` y `color_wb.tone_check`); playbooks: `espacio_de_trabajo_y_previsualizacion.md#tone_source`, `calibracion_json_dcp_y_color.md`, `medicion_cartas_cgats_y_ajuste_experimental.md`.
- Código: `color/tone_source_status.py`, `gui/sections/tone.py`. Pruebas: `tests/unit/test_tone_source.py`.
- Pendiente: validación visual sobre distintas capturas.

- Un CAL o un DCP por sesión: `src/scientific_raw/calibration/source_pairing.py`, GUI `input_calibration.py`, MCP `controller.py` / `qt_bridge.py`; pruebas `tests/unit/test_source_pairing.py`; playbook `calibracion_json_dcp_y_color.md#cal_or_dcp`. La CLI y `validate_calibration` no aplican la regla.

## Exportación atómica y reanudación `skip` en lotes (M0-1)

- Implementación: `src/scientific_raw/core/atomic_io.py` (`atomic_write_target`, `atomic_write_text`), `src/scientific_raw/export/{tiff,jpeg}.py`, `src/scientific_raw/batch/runner.py` (`_resolve_target_paths`, `_atomic_write_json`), `src/scientific_raw/cli/main.py`, `src/scientific_raw/gui/sections/export_output.py` y `src/scientific_raw/mcp/controller.py` (sidecars `<nombre>.json`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/exportacion_formatos_y_provenance.md` (secciones 4, 8 y 9).
- Pruebas sintéticas: `tests/unit/test_atomic_export_and_skip.py` (fallo simulado en TIFF/JPEG/texto preservando integridad previa y sin temporales residuales; regeneración de salidas parciales bajo `collision_policy="skip"`). Pendiente: pruebas de fallo en disco real/saturado con RAW de gran formato.

## Rechazo explícito de muestras no finitas en buffers y exportación (M0-2)

- Implementación: `src/scientific_raw/core/buffers.py` (`ImageBuffer.__post_init__` rechaza `NaN` e `Inf`), `src/scientific_raw/export/validity.py` (`quantize_float_block`, `ensure_all_finite`), `src/scientific_raw/export/{tiff,jpeg}.py` (detección de `NaN`/`Inf` y desbordamiento `float64 -> float32` antes de escribir, registrando `non_finite_fraction: 0.0`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/exportacion_formatos_y_provenance.md` (sección 4).
- Pruebas sintéticas: `tests/unit/test_non_finite_export.py` y `tests/unit/test_core_domains_and_buffers.py` (rechazo explícito de `NaN`/`+Inf`/`-Inf` y overflow `float32` sin `RuntimeWarning` ni escritura en disco).

## Aislamiento y limpieza del `memmap` de Malvar (M0-3)

- Implementación: `src/scientific_raw/core/buffers.py` (`find_memmap_root`, `close_array_memmap`), `src/scientific_raw/execution/cpu_executor.py`, `src/scientific_raw/provenance/executor.py`, `src/scientific_raw/workflows/pipeline.py` (ruta única con `tempfile.mkstemp`, exclusión de `memmap_path` del hash `recipe_sha256`, cierre de `_mmap` y aviso explícito si falla el borrado), `src/scientific_raw/gui/hfp_service.py` y `keep_output_buffer=False` en `batch/runner.py`, `cli/main.py`, `gui/sections/export_output.py` y `mcp/controller.py`. Sin dependencias nuevas.
- Playbook: `docs/Playbooks/optica_ruido_y_ejecucion_por_tiles.md#precision_tiles`.
- Pruebas sintéticas: `tests/unit/test_malvar_memmap_isolation.py`, `tests/unit/test_execution_budget_cancel.py`, `tests/numerical/test_tiled_execution_h11.py` y `tests/unit/test_scratch.py` (concurrencia simultánea con mismo stem y `Barrier`, limpieza en Windows sin perfil ni tras fallo posterior, cancelación de tiles). Pendiente: prueba con RAW real >= 25 MP.

## Reserva exclusiva de rutas de salida en lotes paralelos (M0-4)

- Implementación: `src/scientific_raw/batch/runner.py` (`_target_key`, `_resolve_target_paths`, `_process_single_item`, `run_batch` con reserva de rutas para `suffix`/`skip` y serialización vía `Condition` para `overwrite`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/exportacion_formatos_y_provenance.md` (sección 9).
- Pruebas sintéticas: `tests/unit/test_batch_path_reservation.py` (`Barrier(2)` sobre dos RAW con igual stem y distinta capitalización bajo `suffix`, `skip` y `overwrite`).

## Limpieza tolerante a fallos en `ScratchSession` (M0-5)

- Implementación: `src/scientific_raw/scratch.py` (`_collect`, `lease`, `status` con captura de `OSError`, reintento diferido de carpetas retiradas, preservación de `_OWNER_FILE` mientras queden entradas bloqueadas en sesión y reporte en `cleanup_errors`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/espacio_de_trabajo_y_previsualizacion.md#workspace_preview_overview`.
- Pruebas sintéticas: `tests/unit/test_scratch.py` (fallo simulado `PermissionError` en `rmtree` / `unlink` dentro de `lease().__exit__` y `close()`, verificación de no enmascaramiento de excepciones y limpieza completa en reintento).

## Propagación de cancelación cooperativa en pipeline y lotes (M0-6)

- Implementación: `src/scientific_raw/execution/cancellation.py` (`active_cancellation_token`, `current_cancellation_token`), `src/scientific_raw/execution/parallel.py` (`run_tiles` comprueba token y cancela pendientes), `src/scientific_raw/provenance/executor.py` (`RecipeExecutor.execute`), `src/scientific_raw/reconstruction/demosaicing/operators.py` (`_demosaic_tiled`), `src/scientific_raw/workflows/pipeline.py` (`cancellation_token` en `develop_frame_service`/`develop_raw_service` y `_execute_step_tail`) y `src/scientific_raw/batch/runner.py` (clasificación `status="cancelled"` cuando `ErrorCode.CANCELLED`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/exportacion_formatos_y_provenance.md` (secciones 8 y 9).
- Pruebas sintéticas: `tests/unit/test_pipeline_cancellation.py`, `tests/integration/test_noise_nlm_pipeline.py` y `tests/unit/test_execution_budget_cancel.py` (cancelación en demosaicing, entre ramas máster/proxy y en lote sin dejar archivos parciales ni marcar `failed`).

## Fase CFA visible con márgenes impares de decodificación (M1-1)

- Implementación: `src/scientific_raw/decoders/cfa.py` (`shift_bayer_pattern`), `src/scientific_raw/decoders/__init__.py` y `src/scientific_raw/decoders/rawpy_adapter.py` (`RawPyDecoder.inspect` y `_extract_bayer_levels` alineando `raw_pattern` con `(left_margin % 2, top_margin % 2)` y registrando `cfa_phase_offset_raw_full`). Verificada la semántica de `raw_pattern`/`raw_colors_visible` en `rawpy._rawpy.pyx`. Sin dependencias nuevas.
- Playbook: `docs/Playbooks/decodificacion_raw_y_radiometria.md`.
- Pruebas sintéticas: `tests/unit/test_decoders_cfa.py` (combinaciones de paridad `(0,0)`, `(1,0)`, `(0,1)`, `(1,3)` con niveles distintos por canal, normalización y demosaicing Malvar). Pendiente: fixture RAW real con márgenes impares.

## Validación estricta de pares `ForwardMatrix` en perfiles duales (M1-2)

- Implementación: `src/scientific_raw/color/evaluator.py` (`_mixed` y `compute_camera_to_xyz_d50_matrix` rechazan con `ErrorCode.INCOMPLETE_PROFILE_PAYLOAD` pares asimétricos de `ForwardMatrix1`/`ForwardMatrix2` durante mezcla de doble iluminante o cuando falta `ForwardMatrix1` con `ForwardMatrix2` presente). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/calibracion_json_dcp_y_color.md` (secciones 4 y 7).
- Pruebas sintéticas: `tests/numerical/test_dual_illuminant.py` (`test_incomplete_forward_matrix_pair_is_rejected`).

## Aviso explícito al ignorar DCP externo incompatible en origen `cal` (M1-3)

- Implementación: `src/scientific_raw/workflows/pipeline.py` (`_cal_profile`, `_resolve_profile_inputs`, `develop_frame_service` propagando `CompatibilityCheck(id="external_dcp_companion", status="conditional", ...)` y `report.warnings`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/calibracion_json_dcp_y_color.md#color_source`.
- Pruebas sintéticas: `tests/unit/test_color_source_selection.py` (`test_each_source_can_be_chosen_while_the_cal_stays_loaded` y `test_cal_source_propagates_ignored_external_dcp_warning_to_develop_report`).

## Validación estricta de `measured_neutral` y ganancias `camera` en WB (M1-4)

- Implementación: `src/scientific_raw/workflows/pipeline.py` (`_parse_positive_triple` y `_resolve_wb_neutral`, rechazando `<= 0`, `NaN`, `Inf`, booleanos y no numéricos con `ErrorCode.INVALID_NUMERICAL_DOMAIN`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/calibracion_json_dcp_y_color.md` (sección 4, paso 4).
- Pruebas sintéticas: `tests/numerical/test_working_rgb_and_wb.py` (`test_resolve_wb_neutral_rejects_invalid_measured_and_camera_values`).


## Estadísticas de canal por bloques acotados y `MemoryBudget` (M1-5)

- Implementación: `src/scientific_raw/workflows/pipeline.py` (`_compute_channel_stats` y helpers `_iter_array_blocks`, `_scan_channel_extrema`, `_run_quantile_pass`, procesando bloques de filas/columnas acotados sin conversión `float64` completa del búfer, aplicando afinamiento de cuantiles por histograma de 8192 bins con respaldo discreto ULP y comprobación `check_memory_budget` / `CancellationToken`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/exportacion_formatos_y_provenance.md#processing_report_schema`.
- Pruebas sintéticas: `tests/unit/test_channel_stats.py` (equivalencia exacta frente a `np.percentile` en `float32`/`float64` con extremos `-1e307..1e307`, empates/ULP adyacentes, fila ancha, `memmap` `float32` bajo `tracemalloc`, `MemoryBudget` insuficiente y cancelación cooperativa).


## Consulta de `MemoryBudget` en pipeline principal y lotes (M1-6)

- Implementación: `src/scientific_raw/execution/memory_budget.py` (`current_memory_budget`, `active_memory_budget`), `src/scientific_raw/workflows/pipeline.py` (`_estimate_pipeline_peak_bytes`, `memory_budget` en `develop_frame_service`/`develop_raw_service` validado antes de crear temporales `memmap` y ejecutar CFA-NLM/demosaicing/color), `src/scientific_raw/provenance/executor.py`, `src/scientific_raw/reconstruction/demosaicing/operators.py` (`_demosaic_tiled` y estimación con `memmap_path`), y `src/scientific_raw/batch/runner.py` (reparto de `execution.memory_budget_mb` por archivo concurrente). Sin dependencias nuevas.
- Playbooks: `docs/Playbooks/optica_ruido_y_ejecucion_por_tiles.md#precision_tiles` y `docs/Playbooks/exportacion_formatos_y_provenance.md#batch_dual_output`.
- Pruebas sintéticas: `tests/unit/test_execution_budget_cancel.py` (`test_develop_frame_checks_budget_before_demosaic_and_nlm`, `test_develop_frame_rejects_oversized_nlm_before_running`, `test_develop_frame_malvar_memmap_fits_tighter_budget_than_in_memory_bilinear`, `test_batch_runner_forwards_memory_budget_mb_per_concurrent_worker`).


## Reutilización en memoria de `.recipe` verificado y fijación de hash (M2-1)

- Implementación: `src/scientific_raw/provenance/develop_recipe.py` (`LoadedRecipe`, `load_recipe_payload`), `src/scientific_raw/workflows/pipeline.py` (`resolved_recipe` en `_resolve_profile_inputs`, `resolve_recipe_profile_inputs`, `resolve_authorized_recipe_inputs`, `validate_calibration_service`, `develop_frame_service`, `develop_raw_service`), y `src/scientific_raw/batch/runner.py` (`ResolvedBatchRecipe` pasando `dcp_bytes`, `loaded_recipe` y el propio objeto verificado a `develop_raw_service`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/exportacion_formatos_y_provenance.md#batch_dual_output`.
- Pruebas sintéticas: `tests/unit/test_recipe_profile_inputs.py` (`test_single_develop_and_validate_read_recipe_only_once` y `test_batch_run_reads_recipe_once_and_pins_hash_against_midrun_disk_mutation`).


## Eliminación de triple SHA-256 por RAW y materialización de píxeles en `inspect()` (M2-2)

- Implementación: `src/scientific_raw/decoders/rawpy_adapter.py` (`RawPyDecoder.inspect()` clasificando `raw_type` sin tocar `raw_image_visible`; `RawPyDecoder.decode(..., verify_hash=...)`), `src/scientific_raw/workflows/pipeline.py` (`verify_inspection` en `develop_raw_service`), `src/scientific_raw/batch/schemas.py` (`BatchAuditReport._inspections`), `src/scientific_raw/batch/runner.py` (`audit_batch` + `run_batch(..., audit_report=...)` con validación por tamaño/`mtime_ns`), `src/scientific_raw/batch/manager.py` y `src/scientific_raw/mcp/controller.py` (paso de `audit_report` en herramientas MCP). Sin dependencias nuevas.
- Playbooks: `docs/Playbooks/decodificacion_raw_y_radiometria.md` y `docs/Playbooks/exportacion_formatos_y_provenance.md#batch_dual_output`.
- Pruebas sintéticas: `tests/unit/test_decoders_cfa.py` (`test_rawpy_decoder_inspect_never_materializes_raw_image_visible` y `test_audit_then_run_batch_hashes_and_inspects_each_raw_once`) y `tests/unit/test_cpu_acceleration.py` (`test_decode_rejects_stale_inspection`).


## Aislamiento de excepciones por archivo en `audit_batch` (M2-3)

- Implementación: `src/scientific_raw/batch/runner.py` (`audit_batch` captura `Exception` por archivo ante fallos de lectura/metadatos como `KeyError` o `AttributeError`, registrándolos como `audit_status="error"` sin cachear la inspección ni abortar los demás archivos). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/exportacion_formatos_y_provenance.md#batch_dual_output`.
- Pruebas sintéticas: `tests/unit/test_batch_schemas_and_metadata.py` (`test_audit_batch_isolates_per_file_metadata_exceptions`).


## Estado final explícito en `TaskCoordinator.finish` (M2-4)

- Implementación: `src/scientific_raw/execution/tasks.py` (`TaskFinalStatus`, `TaskCoordinator.finish(..., status=...)` sin inferencia sobre `"[CANCELLED]"` o `"Cancelada"`), `src/scientific_raw/gui/workers.py` (`FunctionWorker.cancelled`), `src/scientific_raw/gui/main_window.py`, `src/scientific_raw/gui/sections/export_output.py`, `src/scientific_raw/gui/sections/input_calibration.py`, `src/scientific_raw/mcp/controller.py` y `src/scientific_raw/mcp/registry.py`. Sin dependencias nuevas.
- Playbook: `docs/Playbooks/cli_mcp_y_base_de_conocimiento.md#cli_mcp_knowledge_db`.
- Pruebas sintéticas: `tests/unit/test_task_coordinator.py` (`test_task_coordinator_finish_requires_explicit_cancelled_status` y `test_function_worker_marks_cancelled_on_cancelled_error`).


## Validación y valor por defecto coherente en `resample_options` y `proxy_options` (M2-5)

- Implementación: `src/scientific_raw/workflows/pipeline.py` (`_resolve_options_dict` para validar diccionario, `enabled` booleano estricto con valor por defecto `False` en ambos y claves permitidas antes de ejecutar). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/exportacion_formatos_y_provenance.md#batch_dual_output`.
- Pruebas sintéticas: `tests/unit/test_batch_schemas_and_metadata.py` (`test_develop_frame_rejects_invalid_resample_and_proxy_options` y `test_proxy_options_defaults_enabled_to_false_consistently`).


## Ejecución sin doble planificación y con cancelación en `_execute_step_tail` (M2-6)

- Implementación: `src/scientific_raw/registry/contracts.py` (`OperatorResult.resolved_params`), `src/scientific_raw/export/resample.py`, `src/scientific_raw/color/transforms.py`, `src/scientific_raw/export/tiff.py`, `src/scientific_raw/export/jpeg.py` y `src/scientific_raw/workflows/pipeline.py` (`_execute_step_tail` reutiliza `result.resolved_params` sin volver a llamar a `op.plan()` y comprueba `cancel_token` antes y después de cada paso). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/exportacion_formatos_y_provenance.md#batch_dual_output`.
- Pruebas sintéticas: `tests/unit/test_pipeline_cancellation.py` (`test_execute_step_tail_plans_once_and_checks_cancellation`).


## Registro de pasos de la rama proxy en `ProcessingReport` (M2-7)

- Implementación: `src/scientific_raw/provenance/recipe.py` (`ProcessingReport.proxy_steps: tuple[StepExecutionRecord, ...] | None = None`) y `src/scientific_raw/workflows/pipeline.py` (incluye `proxy_records` en `report.proxy_steps` al habilitar `proxy_options` conservando `report.steps` del máster intacto). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/exportacion_formatos_y_provenance.md#processing_report_schema`.
- Pruebas sintéticas: `tests/integration/test_batch_dual_output_and_runner.py` (`test_develop_frame_single_decode_dual_output_and_exif` y `test_batch_audit_and_run_end_to_end_with_transfer_and_collisions`) y `tests/unit/test_batch_schemas_and_metadata.py`.


## Cancelación de futuras MCP pendientes al vencer el timeout (M3-1)

- Implementación: `src/scientific_raw/mcp/qt_bridge.py` (`QtMainThreadDispatcher.run_on_main_thread` llama a `fut.cancel()` al expirar o abortar la espera, y `_execute_slot` usa `fut.cancelled()` + `fut.set_running_or_notify_cancel()` para omitir llamadas expiradas y evitar `InvalidStateError` si ya estaban en curso). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/cli_mcp_y_base_de_conocimiento.md#bridge_workflow`.
- Pruebas sintéticas: `tests/unit/test_mcp_server_and_gui.py` (`test_qt_dispatcher_cancels_queued_call_on_timeout_and_skips_execution` y `test_qt_dispatcher_in_flight_timeout_does_not_corrupt_future_state`).


## Aislamiento por hilo de la atribución de herramienta MCP en `GuiMcpBridge` (M3-2)

- Implementación: `src/scientific_raw/mcp/qt_bridge.py` (`GuiMcpBridge` protege `_last_tool_name` con `threading.Lock` y vincula el nombre de herramienta activo por hilo mediante `threading.local()` entre `_handle_tool_started`, `_dispatch_mcp_call` y `_handle_tool_finished`, evitando atribución cruzada entre peticiones HTTP concurrentes o reemisión en lecturas de recursos). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/cli_mcp_y_base_de_conocimiento.md#bridge_workflow`.
- Pruebas sintéticas: `tests/unit/test_mcp_server_and_gui.py` (`test_gui_mcp_bridge_attributes_concurrent_tool_activity_per_thread`).


## Snapshot `/health` tolerante a bloqueo del hilo GUI (M3-3)

- Implementación: `src/scientific_raw/mcp/qt_bridge.py` (`GuiMcpBridge._build_health_snapshot` realiza una sonda breve sobre Qt de `0.25 s` y, si vence por diálogo modal o tarea larga, responde `200 ok` con `gui_responsive=False` usando el último estado cacheado bajo `threading.Lock` actualizado por las señales `raw_loaded`/`params_changed`/`calibration_updated` más el estado vivo thread-safe de `auth_manager.get_snapshot()`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/cli_mcp_y_base_de_conocimiento.md#verified_and_limits`.
- Pruebas sintéticas: `tests/unit/test_mcp_server_and_gui.py` (`test_gui_health_endpoint_succeeds_even_when_gui_thread_is_blocked`).


## Fallback seguro ante preferencias temporales corruptas o directorio ausente (M3-4)

- Implementación: `src/scientific_raw/scratch.py` (`configured_directory()` y `save_directory()` toleran JSON corrupto o ilegible, `_resolve_usable_directory()` recurre con aviso a `default_directory()` si el directorio configurado falta o no es escribible, `ScratchSession.status()` expone `effective_directory` y `fallback_warning`), `src/scientific_raw/mcp/controller.py` (`get_scratch_settings()` propaga `warnings` y `effective_directory`) y `src/scientific_raw/gui/main_window.py` (muestra `consume_fallback_warning()` al arrancar). Sin dependencias nuevas.
- Playbooks: `docs/Playbooks/espacio_de_trabajo_y_previsualizacion.md` y `docs/Playbooks/cli_mcp_y_base_de_conocimiento.md`.
- Pruebas sintéticas: `tests/unit/test_scratch.py` (`test_corrupt_preferences_fall_back_to_default_with_warning_and_repair` y `test_missing_configured_directory_falls_back_to_default_for_sessions_and_gui`).


## Sondeo no bloqueante `LK_NBLCK` en el bloqueo Windows de `scratch.py` (M3-5)

- Implementación: `src/scientific_raw/scratch.py` (`_lock_file` reemplaza `msvcrt.LK_LOCK` por sondeo no bloqueante `msvcrt.LK_NBLCK` con backoff adaptativo hasta `timeout=30.0 s`, propagando de inmediato `OSError` ajenos a contención y lanzando `TimeoutError` si expira el plazo). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/espacio_de_trabajo_y_previsualizacion.md`.
- Pruebas sintéticas: `tests/unit/test_scratch.py` (`test_lock_file_contention_retries_with_lk_nblck_and_times_out_cleanly`).


## Sincronización completa sin cascadas de señal en `_sync_widgets_from_params` (M3-6)

- Implementación: `src/scientific_raw/mcp/qt_bridge.py` (`_sync_widgets_from_params` aplica `QSignalBlocker` con `ExitStack` sobre todos los controles interactivos de las 8 secciones —incluidos `precision_section.backend_combo`/`export_backend_combo`, `tone_source_combo`, `color_source_combo`, `optics_section` y `noise_section`— y llama a `w.noise_section.sync_mode()` para sincronizar `mode_hint` y habilitación completa junto con `apply_tone_curve` vía `tone_section.sync_from_state()`). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/cli_mcp_y_base_de_conocimiento.md#verified_and_limits`.
- Pruebas sintéticas: `tests/unit/test_mcp_server_and_gui.py` (`test_gui_mcp_sync_widgets_prevents_signal_cascades_and_syncs_tone_noise_backends`).


## Resolución explícita de directorio temporal en lotes GUI y MCP (M3-7)

- Implementación: `src/scientific_raw/scratch.py` (añadida propiedad `ScratchSession.directory` —inexistente antes, lo que provocaba `AttributeError` silencioso— y helper `resolve_batch_scratch_directory()`), `src/scientific_raw/gui/main_window.py` (`_open_batch_dialog`) y `src/scientific_raw/mcp/controller.py` (`start_batch_job`: elimina `except Exception: scratch_dir = None` silencioso, transmite la ruta temporal válida y emite avisos explícitos en consola GUI / `ToolResultEnvelope.warnings` cuando falta o cae al directorio de salida). Sin dependencias nuevas.
- Playbooks: `docs/Playbooks/exportacion_formatos_y_provenance.md#batch_dual_output` y `docs/Playbooks/cli_mcp_y_base_de_conocimiento.md`.
- Pruebas sintéticas: `tests/unit/test_batch_cli_and_mcp.py` (`test_batch_scratch_directory_propagates_and_warns_on_fallback_in_mcp_and_gui`).


## Cierre seguro del puente Qt-MCP y cancelación de esperas al cerrar ventana (M3-8)

- Implementación: `src/scientific_raw/mcp/qt_bridge.py` (verificado `stop_server()` en `ScientificRawMainWindow.closeEvent()`; añadidos `_DispatcherState` con cancelación inmediata de futuros en espera ante `close()`/`destroyed` y `reopen()` para reinicio interactivo, además de guardas `_is_closing()` y `_emit_safe()` en `GuiMcpBridge` para no emitir señales ni sincronizar widgets sobre un `QObject` destruido). Sin dependencias nuevas.
- Playbook: `docs/Playbooks/cli_mcp_y_base_de_conocimiento.md#verified_and_limits`.
- Pruebas sintéticas: `tests/unit/test_mcp_server_and_gui.py` (`test_gui_close_stops_mcp_server_cancels_waiting_dispatch_and_guards_qobject`).


## Higiene, registro de excepciones silenciosas y alcance de integridad `.recipe` (M4)

- Implementación: `src/scientific_raw/batch/manager.py` (`BatchJobManager._notify` registra con `_logger.warning(..., exc_info=True)` los fallos de listeners sin detener el resto) y `src/scientific_raw/mcp/server.py` (`BridgeHttpClient.resolve_endpoint` acota excepciones de I/O y JSON y registra aviso antes de usar `config.http_url`). Verificado que `.gitignore` excluye `__pycache__/`, `*.py[cod]` y `*.egg-info/` sin artefactos compilados ni `egg-info` rastreados por Git (`src/scientific_raw/scratch.py` se mantiene en su ruta estable para compatibilidad de importación).
- Playbooks: `docs/Playbooks/espacio_de_trabajo_y_previsualizacion.md`, `docs/Playbooks/cli_mcp_y_base_de_conocimiento.md` y `docs/Playbooks/exportacion_formatos_y_provenance.md#batch_dual_output` (aclaración explícita de que `payload_sha256` verifica integridad estructural y no autenticidad criptográfica).
- Pruebas sintéticas: `tests/unit/test_batch_cli_and_mcp.py` (`test_batch_job_manager_logs_listener_failures_and_continues_notifying`) y `tests/unit/test_mcp_server_and_gui.py` (`test_bridge_http_client_logs_warning_on_corrupt_discovery_and_falls_back`), además de la cobertura ampliada en M0-M3 para márgenes impares (`test_decoders_cfa.py`), no finitos/uint16 (`test_non_finite_export.py`), colisiones paralelas (`test_batch_path_reservation.py`), cancelación (`test_pipeline_cancellation.py`) y timeout MCP (`test_mcp_server_and_gui.py`).

## Orientación de la carta (0/90/180/270) y botón `Situar`

- Implementación: `src/scientific_raw/measurement/chart_geometry.py` (`orient_corners`, `footprint_needs_transpose`), `gui/widgets/{chart_controls,preview_canvas}.py`, `gui/main_window.py`, `gui/agent_highlighter.py` (`chart.orientation_combo`), `mcp/{tools,controller}.py`. Convención horaria igual a la de `camera-calibrations` (`target/orientation.py`), reimplementada.
- Playbooks: `medicion_cartas_cgats_y_ajuste_experimental.md#chart_orientation` y `cli_mcp_y_base_de_conocimiento.md`.
- Corrección asociada: la colocación por MCP sin interfaz fallaba con `TypeError` al pasar un diccionario a `rotated_chart_regions`; ahora usa tres esquinas y respeta las esquinas detectadas.
- Pruebas sintéticas: `tests/unit/test_chart_orientation.py`. Pendiente: comprobación con capturas reales de cartas giradas.

## Pestaña Detail: análisis de detalle

- Implementación: `src/scientific_raw/detail/{engine,service,render}.py`, `gui/widgets/detail_tab.py`, `gui/{main_window,state,agent_highlighter}.py`, `mcp/{controller,tools}.py`, `cli/main.py`. Inventario: `inventory/detail_analysis.md`. Sin dependencias nuevas.
- Playbooks: `docs/Playbooks/analisis_de_detalle.md`, `espacio_de_trabajo_y_previsualizacion.md` y `cli_mcp_y_base_de_conocimiento.md`.
- Pruebas sintéticas: `tests/numerical/test_detail_engine.py` y `tests/unit/test_detail_service.py`. Ejecución en el entorno Conda `raw-machine` con `python -m pytest` y `QT_QPA_PLATFORM=offscreen`, excluyendo `test_lens_manual.py` y `test_optics_core.py`: 686 superadas, 1 omitida y 9 fallos de `test_cal_lens.py`; los 9 fallos y los 2 módulos excluidos se deben a que falta `optics_core` en ese entorno. El intérprete aborta de forma intermitente al cerrarse, después de terminar las pruebas, también sin la pestaña Detail (3 de 5 ejecuciones). `python -m scientific_raw.i18n.build --check`: 0. Pendiente: validación con capturas reales, memoria en 100 MP y tiempo de la etapa revelada.

## Bloque Sharpness: enfoque multiescala y lupa

- Implementación: `src/scientific_raw/detail/{sharpen,noise_model,loupe}.py`, `workflows/pipeline.py`, `gui/sections/sharpness.py`, `gui/widgets/loupe_dialog.py`, `gui/{main_window,state,hfp_service,batch_dialog,agent_highlighter}.py`, `gui/sections/export_output.py`, `batch/runner.py`, `provenance/develop_recipe.py`, `mcp/{controller,tools,qt_bridge}.py`, `cli/main.py`. Inventario: `inventory/detail_analysis.md` y `inventory/operators/detail.sharpen.yaml`. ADR-009. Sin dependencias nuevas.
- Playbooks: `docs/Playbooks/enfoque_sharpness.md` (nuevo), `espacio_de_trabajo_y_previsualizacion.md`, `cli_mcp_y_base_de_conocimiento.md`, `exportacion_formatos_y_provenance.md`, `calibracion_json_dcp_y_color.md` y `optica_ruido_y_ejecucion_por_tiles.md` (las secciones laterales pasan a 8 y 9).
- Pruebas sintéticas: `tests/numerical/test_sharpen.py`, `tests/unit/test_sharpen_{pipeline,recipe,mcp}.py`. Pendiente: validación con capturas reales, coste en 100 MP y comparación antes/después en la pestaña Detail.
- Resultados (2026-12-29, Conda `raw-machine`, `QT_QPA_PLATFORM=offscreen`, excluyendo `test_lens_manual.py` y `test_optics_core.py`): 710 superadas, 1 omitida y 9 fallos de `test_cal_lens.py` por la falta de `optics_core`. `python -m scientific_raw.i18n.build --check`: 0. `mcp manifest --output`: 72 herramientas.
- Tiempos en este equipo con un RAW sintético de 24 MP: revelado 1,9 s sin enfoque y 4,6 s con él; primera apertura de la lupa 3,0 s; recorte posterior 40 ms.
- Sobreimpulso con cantidad 1 y valores iniciales: 0,4 % del escalón en el borde suave del ensayo (límite fijado 2 %) y 4,7 % en un borde muy nítido.

## Lupa de enfoque: progreso y cancelación

`enfoque_sharpness.md` (Lupa 100 %). Verificado: la cancelación libera la sesión
(`test_loupe_shows_it_is_working_and_can_be_cancelled`) y detiene el filtro de
ruido CFA en CPU en 0,1 s. Tiempos medidos con un RAW sintético de 4310×2868:
100,7 s con reducción de ruido en CPU (99,0 s del operador `noise.cfa_nlm`),
3,9 s en GPU y 1,7 s con intensidad 0. Pendiente: medir con capturas reales y
comparar numéricamente GPU y CPU en este flujo.

## Dispositivo de cálculo global (GPU o CPU)

- Implementación: `execution/device.py`; `workflows/pipeline.py`, `batch/{schemas,runner}.py`, `cli/main.py`, `detail/service.py`, `gui/{main_window,state,hfp_service,preview_service,batch_dialog}.py`, `gui/sections/{precision_exec,noise,export_output,lca_controls}.py`, `noise/nlm_operator.py`, `optics/{lca_adapter,lca_manual,lca_operator}.py`, `mcp/{controller,tools,qt_bridge}.py`. ADR-010. Sin dependencias nuevas.
- Sustituye a `preview_backend`, `export_backend` y `denoise_backend` y a sus cuatro selectores (`precision.backend_combo`, `precision.export_backend_combo`, `noise.backend`, `batch.backend_combo`). Las secciones anteriores de este documento los citan como estaban entonces.
- Playbooks: `espacio_de_trabajo_y_previsualizacion.md#compute_device`, `exportacion_formatos_y_provenance.md#export_engine`, `cli_mcp_y_base_de_conocimiento.md`, `enfoque_sharpness.md` y `optica_ruido_y_ejecucion_por_tiles.md`.
- Resultados (2026-12-29, Conda `raw-machine`, `QT_QPA_PLATFORM=offscreen`, RTX 4500 Ada; excluyendo `test_lens_manual.py`, `test_optics_core.py` y `test_cal_lens.py` por la falta de `optics_core`): pruebas en `tests/unit/test_compute_device.py` (GPU contra CPU: ruido con tolerancia absoluta 1e-4 en XYZ, aberración cromática 1e-12) y suite completa. `python -m scientific_raw.i18n.build --check`: 0. Tiempos en el playbook.
- Pendiente: kernels GPU para enfoque, análisis Detail, objetivo y demosaicos distintos de bilineal y Malvar; ruido en GPU con capturas reales; equipos con varias tarjetas.

## Maquetación de la lupa y deslizadores de Sharpness

- Implementación: `gui/widgets/loupe_dialog.py` (área oscura, indicador animado, navegador con la vista previa, botón visible solo cuando hace falta; nuevo `loupe.hint`), `gui/sections/sharpness.py` (deslizador y número por parámetro), `gui/main_window.py`. Sin parámetros nuevos ni cambios en MCP o recetas.
- Playbook: `docs/Playbooks/enfoque_sharpness.md` (`Controles` y `Lupa 100 %`).
- Pruebas sintéticas: `tests/unit/test_sharpen_pipeline.py`; capturas en modo `offscreen` de la lupa cargando, lista y desactualizada. Pendiente: comprobación con escalado de pantalla distinto del 100 %.

## Sidecar con metadatos de captura en toda exportación

- Implementación: `decoders/capture_metadata.py` (fecha local, desfase, UTC y fracciones; `datetime` de rawpy; objetivo de LibRaw; EXIF de la miniatura JPEG para contenedores no TIFF), `core/metadata.py`, `provenance/recipe.py` (`source_raw`), `workflows/pipeline.py` (`source_raw` y `capture` siempre), `export/jpeg.py`, `gui/sections/export_output.py` (sidecar siempre; se retira la casilla oculta `export.report_check`), `gui/{state,agent_highlighter}.py`, `mcp/{controller,tools,qt_bridge}.py`, `cli/main.py`. Sin dependencias nuevas.
- Playbooks: `docs/Playbooks/exportacion_formatos_y_provenance.md#capture_time`, `cli_mcp_y_base_de_conocimiento.md` y `espacio_de_trabajo_y_previsualizacion.md`.
- Cambio de significado: `timestamp_utc` es `null` si el RAW no declara desfase; antes podía contener la hora local.
- Pruebas sintéticas: `tests/unit/test_export_sidecar.py` y `test_noise_gui.py`. Ejecución (2026-12-29, Conda `raw-machine`, `QT_QPA_PLATFORM=offscreen`, excluyendo `test_lens_manual.py` y `test_optics_core.py`): 726 superadas, 1 omitida y 9 fallos de `test_cal_lens.py` por la falta de `optics_core`. `python -m scientific_raw.i18n.build --check`: 0. `mcp manifest`: 72 herramientas.
- Pendiente: RAF, CR3 y NEF reales.

## Protección de entradas, origen de peticiones MCP y nombres repetidos en lote

- Implementación: `core/output_guard.py`, `workflows/pipeline.py`, `cli/main.py`, `mcp/{controller,server}.py`, `batch/{runner,schemas}.py`. Sin dependencias, herramientas MCP ni textos de GUI nuevos.
- Playbooks: `docs/Playbooks/exportacion_formatos_y_provenance.md` y `cli_mcp_y_base_de_conocimiento.md`.
- Cambio de comportamiento: con `skip`, dos capturas con el mismo nombre ya no se reducen a una.
- Pruebas sintéticas: `tests/unit/test_output_guard.py`, `test_mcp_http_origin.py` y `test_batch_path_reservation.py`. Auditoría: `docs/analysis/auditoria_general_2026-12-30.md` (A1–A3).
- Pendiente: comprobar con clientes MCP externos reales por HTTP directo.

## Tipo de tarea MCP, reducción de ruido en strict y errores de E/S de la CLI

- Implementación: `execution/tasks.py`, `mcp/{controller,registry}.py`, `gui/main_window.py`, `workflows/pipeline.py`, `cli/main.py`. Sin textos de GUI nuevos.
- Playbooks: `docs/Playbooks/cli_mcp_y_base_de_conocimiento.md` y `optica_ruido_y_ejecucion_por_tiles.md`.
- Pruebas sintéticas: `tests/unit/test_task_kinds.py`, `test_task_coordinator.py`, `test_cli_io_errors.py` y `tests/integration/test_noise_nlm_pipeline.py`. Auditoría B1–B3.
- Pendiente: los nombres de tarea de balance de blancos y tono siguen en español (auditoría I1).

## Sidecar de la CLI, aviso de exportación MCP, extensiones RAW y patrón Bayer

- Implementación: `workflows/pipeline.py` (`write_report_sidecar`), `cli/main.py`, `mcp/controller.py`, `gui/{preview_service,sections/input_calibration}.py`. Sin textos de GUI ni herramientas MCP nuevos.
- Playbooks: `exportacion_formatos_y_provenance.md`, `cli_mcp_y_base_de_conocimiento.md` y `decodificacion_raw_y_radiometria.md`.
- Pruebas sintéticas: `tests/unit/test_audit_b4_b7.py` y `test_mcp_server_and_gui.py`. Auditoría B4–B7.
- Pendiente: probar a mano la exportación MCP con la GUI abierta y abrir archivos `.pef`/`.srw` reales.

## Espera, rueda, cierre, menú Archivo y arrastrar y soltar

- Implementación: `gui/{main_window,window_settings}.py`, `gui/widgets/accordion.py`, `gui/sections/export_output.py`, `execution/tasks.py`, `mcp/controller.py`; traducciones `.ts`/`.qm`.
- Playbooks: `docs/Playbooks/espacio_de_trabajo_y_previsualizacion.md`.
- Pruebas: `tests/unit/test_gui_usability.py` (Qt `offscreen`). Auditoría U1–U4.
- Limitación: archivos recientes, geometría y arrastrar y soltar no tienen equivalente MCP.
- Pendiente: probar a mano en la ventana real (rueda, arrastrar y soltar, atajos y cierre).

## Inglés por defecto en textos sin traducción

- Implementación: literales del paquete `src/scientific_raw/`, `gui/agent_texts.py` (nuevo), `gui/{main_window,widgets/analysis_tabs}.py`, `mcp/{controller,prompts,qt_bridge,tools,resources}.py`; catálogo `.ts`/`.qm`. Regla en `AGENTS.md` (8) y `docs/architecture/ui_i18n_standard.md`.
- Paridad MCP: sin herramientas, parámetros ni `ui_id` de control nuevos; cambian a inglés descripciones, resúmenes, errores, recursos y prompts. Los códigos de error no cambian.
- Playbooks: `espacio_de_trabajo_y_previsualizacion.md`, `cli_mcp_y_base_de_conocimiento.md` y `medicion_cartas_cgats_y_ajuste_experimental.md`.
- Pruebas: `tests/unit/test_english_default_texts.py` y expectativas actualizadas en la batería existente. Auditoría I1–I2.
- Limitaciones: la guardia de idioma es heurística; con la interfaz en español los errores del núcleo aparecen en inglés; los nombres de tareas iniciadas desde la ventana se guardan en el idioma de la interfaz.
- Pendiente: recorrer a mano la ventana en ambos idiomas.

## Origen del color en la sección de color y fila BD de datos de cámara

- Implementación: `gui/sections/{color_wb,input_calibration}.py`, `gui/{main_window,agent_highlighter}.py`, `mcp/qt_bridge.py`; catálogo `.ts`/`.qm`.
- Paridad MCP: sin herramientas ni parámetros nuevos; `input.color_source_combo` conserva su `ui_id` y el resaltado abre la sección `color_wb`. `ui_id` nuevos para textos y la línea de error: `input.summary_source_catalog`, `input.db_lbl`, `input.catalog_status.tooltip` e `input.catalog_error`; `input.catalog_status` pasa de etiqueta a campo de solo lectura.
- Playbooks: `calibracion_json_dcp_y_color.md`, `espacio_de_trabajo_y_previsualizacion.md` y `optica_ruido_y_ejecucion_por_tiles.md`.
- Limitación: el manifiesto deduce la etapa del prefijo del `ui_id`, así que este control sigue figurando en `input`.
- Pruebas sintéticas: `tests/unit/test_gui_color_source_placement.py`.
- Limitación: la línea de error de la descarga no tiene equivalente propio en `get_camera_data_status`.
- Pendiente: probar a mano con un RAW cargado, una descarga real y una fallida.
- Opciones no disponibles en gris: regla `QComboBox:disabled` de `gui/resources/theme.py`, válida para todos los desplegables. Solo cambia el aspecto (sin parámetros, textos ni MCP). Prueba: `tests/unit/test_gui_disabled_combo_items.py`; comprobado en render `offscreen` en Windows, pendiente en la ventana real.

## 2026-12-30 — Óptica: origen → revisar → aplicar, y análisis LCA sin aplicar

- Playbook: `docs/Playbooks/optica_ruido_y_ejecucion_por_tiles.md` (`#lca`, `#lca_manual`).
- Controles nuevos: `optics.summary`, `optics.lca_result`, `optics.lca_analyze`, `optics.lca_adjust`, `optics.lca_view`. `optics.apply` queda deshabilitado sin origen elegido.
- MCP: `optics_selection` en `get_parameters`, herramienta `analyze_manual_lca`, `in_image` y `analyzing` en `get_lca_diagnostics`.
- Código: `optics/selection.py`, `gui/preview_service.py`, `gui/sections/optics.py`, `gui/sections/lca_controls.py`.
- Pruebas: `tests/unit/test_optics_flow.py`; recorrido sin pantalla con un Bayer sintético (rojo +2 px, azul −1,5 px), con capturas en inglés y español.
- Pendiente: sin revisión con un RAW real ni con una aberración medida; `analyze_manual_lca` no tiene cancelación ni barra de progreso (como `estimate_manual_lca`).

## 2026-12-30 — Paridad MCP de los paneles laterales

- Playbooks: `demosaicing_y_reconstruccion.md`, `optica_ruido_y_ejecucion_por_tiles.md`, `cli_mcp_y_base_de_conocimiento.md`.
- Código: `reconstruction/demosaicing/options.py`, `color/color_source_status.py`, `optics/selection.py`, `mcp/controller_parameters.py`, `mcp/controller_preview.py`, `mcp/tools.py`.
- Pruebas: `tests/unit/test_mcp_parity.py` (tabla control → herramienta MCP).
- Valores por defecto de demosaicing iguales en ventana y motor (`mlri`/`ari` `regularization` 1e-10; `dlmmse2005` ruido estimado, control `demosaicing.noise_auto`).
- Solo vista, sin MCP: pestañas de Óptica, filtro de lentes por focal, términos avanzados de LCA y cuadrícula manual.
- Pendiente: el modelo de ruido resuelto (sigmas en AUTO) solo se ve en el informe de exportación; sin probar con un cliente MCP externo.

## 2026-12-30 — Óptica: Estimar/Aplicar por pestaña

- Playbook: `optica_ruido_y_ejecucion_por_tiles.md#lca_manual`. Decisión: `docs/adr/ADR-011-aplicar-optica-por-pestana.md`.
- Controles nuevos: `optics.aberration_apply`, `optics.aberration_reset`, `optics.distortion_apply`, `optics.distortion_reset`. Retirados: `optics.apply`, `optics.lca_estimate`, `optics.lca_adjust`, `optics.lca_reset`, `optics.manual_reset`.
- Parámetros: `aberration_apply`, `distortion_apply` (`optics_apply` queda como atajo MCP). Receta 1.5.0.
- Código: `optics/selection.py`, `gui/state.py`, `gui/sections/{optics,lca_controls,lens_manual_controls,fine_tuning}.py`, `batch/runner.py`, `provenance/develop_recipe.py`, `mcp/`.
- Pruebas: `tests/unit/test_optics_flow.py`, `tests/unit/test_mcp_parity.py`; capturas sin pantalla del panel.
- Pendiente: sin revisión con un RAW real en la ventana.

## 2026-12-30 — Aviso de disco lleno sin traza

- Playbook: `espacio_de_trabajo_y_previsualizacion.md`.
- Código: `gui/workers.py` (`ENOSPC` y errores Windows 39/112); texto `worker.err_disk_full`.
- MCP: en modo ventana el estado de la tarea recibe el mismo texto; sin interfaz se mantiene `PREVIEW_ERROR` con el mensaje del sistema.
- Pruebas: `tests/unit/test_task_coordinator.py`.
- Pendiente: sin reproducir con un disco lleno real.

## 2026-12-30 — Errores no capturados visibles en la ventana

- Playbook: `espacio_de_trabajo_y_previsualizacion.md#troubleshooting`.
- Código: `gui/error_hook.py`, `gui/app.py`. Sin textos ni controles nuevos.
- MCP: sin herramientas nuevas; el error queda en la consola que lee `get_console_logs` (sin probar con un cliente MCP).
- Pruebas: `tests/unit/test_gui_error_hook.py`; suite 839 superadas (Conda `raw-machine`, `QT_QPA_PLATFORM=offscreen`).
- Pendiente: sin comprobar el diálogo en una ventana real.

## 2026-12-30 — Cancelar tareas y cierre forzado

- Playbooks: `espacio_de_trabajo_y_previsualizacion.md#cancel_task`, `cli_mcp_y_base_de_conocimiento.md#mcp_local_tools`.
- Controles: `task_dialog.cancel`, `task_dialog.force_quit`. MCP: `cancel_task`; el cierre forzado no se expone.
- Código: `execution/{cancellation,tasks}.py`, `core/atomic_io.py`, `gui/{task_dialog,force_quit,workers,hfp_service}.py`, `gui/window_parts/`, `workflows/pipeline.py`, `mcp/`.
- Pruebas: `tests/unit/test_task_cancellation.py` (incluye cierre forzado en un subproceso con un hilo colgado y cancelación desde la ventana); suite 846 superadas antes de añadir la última.
- Pendiente: sin probar en una ventana real ni con un cuelgue real; inspección RAW, validación de CAL y detección de carta no tienen puntos de parada intermedios.

## 2026-12-31 — Perfil ICC embebido en las exportaciones

- Playbook: `exportacion_formatos_y_provenance.md#icc_profiles`.
- Código: `color/icc.py` (nuevo), `export/{tiff,jpeg}.py`, `workflows/pipeline.py` (`artifacts.*.icc_profile`), `detail/render.py`, `mcp/controller_preview.py`. Sin controles ni parámetros nuevos; MCP devuelve `icc_profile` dentro del informe de `develop_and_export`.
- Pruebas: `tests/unit/test_export_icc.py`, `tests/integration/test_batch_dual_output_and_runner.py`.
- Pendiente: comprobar con RAW reales en aplicaciones externas.

## Nombre EXIF de la cámara en la compatibilidad (2026-12-31)

- Playbook: `calibracion_json_dcp_y_color.md`.
- Código: `decoders/{capture_metadata,rawpy_adapter}.py`, `core/metadata.py`, `calibration/{compatibility,capture_audit}.py`, `optics/cal_lens.py`, `workflows/pipeline.py`, `batch/runner.py`, `mcp/controller_inputs.py`, `gui/sections/input_calibration.py`. Sin controles ni herramientas nuevos.
- Pruebas: `tests/unit/test_camera_model_match.py` (CR3 sintético); comprobado con un CR3 y su CAL privados (fuera del repositorio).
- Pendiente: probar otros modelos renombrados por LibRaw; los datos de cámara descargados y las recetas sin CAL siguen usando solo el nombre de LibRaw.

## Orientación de captura en pantalla y en el revelado (2026-12-31)

- Playbooks: `espacio_de_trabajo_y_previsualizacion.md#capture_orientation`, `exportacion_formatos_y_provenance.md#output_orientation`, `medicion_cartas_cgats_y_ajuste_experimental.md#chart_portrait`, `cli_mcp_y_base_de_conocimiento.md#framing_coordinates`.
- Código: `core/framing.py` y `export/framing.py` (nuevos), `workflows/pipeline.py`, `gui/widgets/{preview_canvas,loupe_dialog,detail_tab}.py`, `gui/window_parts/{preview,chart,analysis}.py`, `gui/{main_window,hfp_service}.py`, `detail/{service,loupe}.py`, `mcp/{controller_preview,controller_chart,tools}.py`. Sin controles, textos de interfaz ni herramientas MCP nuevos.
- Pruebas: `tests/unit/test_framing.py`, `tests/unit/test_framing_gui.py`, `tests/integration/test_h07_end_to_end.py::test_develop_turns_the_output_as_the_capture_says` (todas con datos sintéticos).
- Comprobado con un RAW privado (Nikon D200, `flip` 6, SHA-256 `f3ed2c30be9f0ad58731bcf96f727d617fb5eb0205753822c02ed3f650bdf8de`): quien usa la aplicación informa de que funciona correctamente en la interfaz; aparte, la vista previa sale derecha y `Auto` sitúa los 24 parches, con `270°`, en ventana (sin pantalla) y MCP.
- Corrección derivada: `measurement/chart_geometry.py::fit_detected_orientation` (carta de lado dentro del encuadre), usada por GUI y MCP; prueba en `tests/unit/test_framing_gui.py`.
- Pendiente: otras cámaras y códigos de orientación con RAW reales; giro libre y recorte (la transformación ya los representa; el operador los rechaza).

## Giros de 90° del usuario, módulo 8 (2026-12-31, ADR-012)

- Playbooks: `espacio_de_trabajo_y_previsualizacion.md#user_rotation` (y numeración 8–10), `exportacion_formatos_y_provenance.md#output_orientation`, `cli_mcp_y_base_de_conocimiento.md#framing_coordinates`; numeración en `calibracion_json_dcp_y_color.md` y `optica_ruido_y_ejecucion_por_tiles.md`.
- Controles: `section.framing.title`, `framing.rotate_left`, `framing.rotate_right`, `framing.turn`, `framing.size`, `framing.note`. Parámetro `rotate_quarter_turns` (sesión, receta 1.6.0, lote, MCP) y CLI `develop --rotate`.
- Código: `core/framing.py`, `gui/sections/framing.py`, `gui/{state,main_window,batch_dialog}.py`, `gui/window_parts/preview.py`, `workflows/pipeline.py`, `provenance/develop_recipe.py`, `batch/{runner,schemas}.py`, `cli/main.py`, `mcp/{tools,qt_bridge,controller_*}.py`.
- Pruebas: `tests/unit/test_user_rotation.py`, `tests/unit/test_framing.py` (datos sintéticos; MCP sin ventana, CLI y lote exportan los mismos píxeles).
- Pendiente: probar los botones con un RAW real en la ventana; exportación lanzada desde el botón de la ventana no comparada píxel a píxel (usa los mismos argumentos de sesión); recorte.

## Recorte del usuario, módulo 8 (2026-12-31, ADR-012)

- Playbooks: `espacio_de_trabajo_y_previsualizacion.md#user_crop`, `exportacion_formatos_y_provenance.md#output_orientation`, `cli_mcp_y_base_de_conocimiento.md#framing_coordinates`.
- Controles: `framing.edit_crop`, `framing.edit_crop.tooltip`, `framing.aspect_label`, `framing.aspect_combo` (y `.free`, `.original`), `framing.swap`, `framing.remove_crop`, `framing.note`, `batch.apply_crop_chk`, `recipe.load.apply_crop`, `recipe.audit.crop_other_size`. Parámetros `crop_enabled`, `crop_left`, `crop_top`, `crop_width`, `crop_height`, `apply_crop`, `apply_crop_to_other_captures`; CLI `--crop`, `--apply-crop-to-others`.
- Código: `core/{crop,framing}.py`, `export/framing.py`, `gui/widgets/{crop_overlay,preview_canvas,loupe_dialog}.py`, `gui/sections/framing.py`, `gui/{state,main_window,batch_dialog,preview_service,hfp_service}.py`, `gui/window_parts/{preview,recipes,analysis}.py`, `workflows/pipeline.py`, `provenance/develop_recipe.py`, `batch/{runner,schemas}.py`, `cli/main.py`, `mcp/{tools,qt_bridge,controller_*}.py`.
- Pruebas: `tests/unit/test_crop.py` (datos sintéticos; MCP sin ventana, CLI y lote exportan el mismo corte; arrastre con sucesos de ratón en Qt sin pantalla).
- RAW real (parcial): Nikon D90, `docs/analysis/recorte_giro_evidencia_raw_reales.md`, con `tools/validate_framing_raw.py`; incluye el botón de exportar y la corrección de lente manual.
- Pendiente: las demás cámaras; revisión visual por una persona; recorte con reescalado en otras cámaras; las proporciones predefinidas no tienen equivalente MCP.

## Reescalado del máster en el flujo de revelado (2026-12-31)

- Playbook: `exportacion_formatos_y_provenance.md#batch_processing`.
- Defecto: la planificación de la receta daba el mosaico a `transform.downsample` y todo archivo con reescalado fallaba. Código: `provenance/executor.py`.
- Verificado: `tests/unit/test_master_resample.py` (TIFF y JPEG, Malvar y superpixel, con recorte, con proxy, demosaicing en disco y lote; datos sintéticos) y una captura Nikon D90 a factor 0,5.
- Pendiente: `lanczos3` y `bilinear` a través del flujo completo; capturas grandes reales.
