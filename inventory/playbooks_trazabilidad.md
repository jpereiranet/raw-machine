# Trazabilidad y procedencia de playbooks — Scientific RAW (`raw-machine`)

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

Observabilidad MCP: `src/scientific_raw/mcp/{controller,tools,resources,qt_bridge}.py`, `src/scientific_raw/gui/{state,main_window}.py`, `src/scientific_raw/noise/chart_evaluation.py` y `src/scientific_raw/gui/sections/export_output.py` conectan resultados, procedencia, ROI, preview e informes de exportación. Pruebas: `tests/unit/test_mcp_observability.py`, `tests/unit/test_mcp_server_and_gui.py`. Ver [playbook MCP](../docs/Playbooks/cli_mcp_y_base_de_conocimiento.md) para estados asíncronos y limitaciones de exportación y capas DCP.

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
| [exportacion_formatos_y_provenance.md](../docs/Playbooks/exportacion_formatos_y_provenance.md) | Sección `8. Salida y Exportación`, advertencia GUI por perfil ausente, `export.tiff` (`float32`/`uint16`, BigTIFF `>= 3.5 GiB`, metadatos JSON), `export.jpeg` (`uint8` `1..100`), `ProcessingRecipe`, `ProcessingReport` (`*.report.json`), `RecipeExecutor` y prevención de dobles correcciones | `src/scientific_raw/gui/sections/export_output.py`, `src/scientific_raw/export/{tiff,jpeg}.py`, `src/scientific_raw/provenance/{recipe,executor,hashing}.py`, `src/scientific_raw/workflows/pipeline.py` | `docs/policies/numerical_precision.md`, `inventory/operators/export.tiff.yaml`, `tests/unit/test_gui_skeleton.py` |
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
- Playbooks: `espacio_de_trabajo_y_previsualizacion.md#preview_engine`, `optica_ruido_y_ejecucion_por_tiles.md`.
- Pruebas: `tests/unit/test_gpu_preview.py` (NumPy siempre; CuPy si hay GPU), `tests/numerical/test_noise_gpu.py`, `tests/conftest.py`.

## GPU en la exportación y el batch (fase 2)

- Implementación propia: `execution/gpu_kernels.py`, operadores de demosaico y color, `workflows/pipeline.py`, `batch/{schemas,runner}.py`, CLI (`--backend`), MCP (`export_backend`), GUI (`precision.export_backend_combo`, `batch.backend_combo`). Sin dependencias nuevas.
- Playbook: `exportacion_formatos_y_provenance.md#export_engine`.
- Pruebas: `tests/unit/test_gpu_export.py`, `tests/integration/test_batch_dual_output_and_runner.py` (variante GPU).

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
