# Interfaz CLI, servidor MCP, puente GUI y base de conocimiento {#cli_mcp_knowledge_db}

`get_task_status` y `get_session_overview.task_status` muestran la tarea
supervisada activa y la última terminada (`completed`, `failed` o `cancelled` asignado explícitamente por `TaskCoordinator.finish(..., status=...)` sin inferencia por subcadenas del error). `get_task_status(task_id=...)`
consulta una de las últimas 32 tareas, o `requested=null` si ya no está en el
historial. Mientras una de las tareas GUI
integradas está activa, el registro MCP rechaza operaciones de escritura con
`TASK_BUSY`; las lecturas y cancelaciones existentes permanecen disponibles. Las lecturas de vista previa y de carta también responden `TASK_BUSY` mientras se calcula su dato, sea cual sea el idioma de la interfaz y también sin GUI: la tarea lleva un campo `kind` (`preview`, `chart_measure`, `chart_wb`, `chart_tone` o `null`) que no se traduce, mientras que `name` es solo el rótulo.
En modo sin GUI, las herramientas MCP modificadoras se serializan; el ensayo
de ruido conserva la reserva hasta que finaliza su hilo. La cobertura de
operaciones de recetas y otras acciones GUI todavía no es global.

Con GUI, carga e inspección RAW, validación CAL, preview, exportación,
medición de carta, detección automática y diagnóstico WB/tono pueden devolver
`status=running` y `task_id`. Espere a la terminación antes de consultar la
herramienta `result_tool` indicada. `get_chart_diagnostics` devuelve los
candidatos y su evidencia; `get_chart_measurements` devuelve las mediciones.
Los datos de inspección y validación independientes se guardan en
`get_task_status(task_id=...).requested.result`. La carga RAW puede iniciar
después validación y preview como tareas independientes: espere también a que
no haya tarea activa. Véase [ADR](../adr/tareas_carta_mcp_asincronas.md).

`load_raw_file` busca el CAL homónimo junto al RAW tanto con GUI como sin ella.
Su respuesta y `get_session_overview` incluyen `cal_discovery`: `status` es
`found`, `not_found` o `error`; `path`, `validation` y `error` detallan la
selección y validación. Un CAL hallado no se considera validado por su nombre.
Si falla la validación se conserva el RAW cargado, se informa el error y no se
genera preview calibrada hasta corregir la selección.

`validate_calibration` y el resumen de sesión exponen en `calibration.checks`
la coincidencia SHA-256 de captura y el estado por metadato cuando se validan
un CAL y un RAW. `compatible`, `incompatible` y `unverified` reflejan la
evidencia disponible; no autorizan transferir una calibración por sí solos.

`render_high_fidelity_preview` inicia HFP en GUI (asíncrono) o la ejecuta en
modo standalone (síncrono). `get_high_fidelity_preview` consulta `running`,
`ready`, `stale`, `error` o `unavailable`, los hashes de procedencia disponibles,
espacio de trabajo y pantalla, y opcionalmente PNG limitado por `max_dimension`.
Ante un vínculo incompatible en strict, `diagnostic` contiene código,
comprobaciones, acción y `fallback`; el estado es `error`. En standalone no se
crea una imagen alternativa. Una HFP anterior se identifica como obsoleta.
También devuelve el histograma HFP en GUI y standalone: 256 recuentos por canal
y luminosidad, espacio RGB codificado, píxeles, fracciones fuera de rango y
estado de obsolescencia. `get_preview_data` describe además el ámbito visible en
la GUI y `set_preview_view` permite seleccionarlo con `histogram_scope`.
La pantalla supone sRGB sin consultar el perfil ICC del monitor. `select_gui_tab`
admite `hfp` cuando esa pestaña existe. La ejecución no ofrece cancelación y no
equivale a validación física o coincidencia de compresión de exportación.

`get_scratch_settings` consulta la preferencia del directorio temporal, `effective_directory` activo cuando hay fallback, espacio libre cuando es accesible, `fallback_warning` en `warnings` y trabajos de la sesión. `set_scratch_directory`
establece una carpeta existente y escribible; rechaza cambios con trabajos
activos. El memmap de Malvar en revelado GUI y MCP la utiliza. Al comenzar un
trabajo se recuperan sesiones abandonadas marcadas. `render_preview` y
`get_preview_data` informan `storage: scratch_memmap`; `get_scratch_settings`
incluye el número de `active_previews`. La generación aún utiliza RAM temporal.

LCA: `get_lca_diagnostics` devuelve el resultado completo de la última preview; `analyze_lca` analiza el RAW sin modificar la sesión, admite `auto`, `auto_roi`, `manual`, `profile`, ROI, perfil, configuración, interpolador y precisión; `develop_and_export` acepta `lca_options` para aplicar esos parámetros en una exportación concreta. `select_gui_tab` admite `lca`. Los avisos y la extrapolación se describen en [óptica](optica_ruido_y_ejecucion_por_tiles.md#lca).

## Idioma de los mensajes {#message_language}

La CLI y el servidor MCP responden siempre en inglés: errores, resúmenes, avisos, descripciones de herramientas y parámetros, recursos y prompts. Para reaccionar a un fallo conviene usar el campo `code`, no el texto del mensaje. La excepción son los nombres de tareas iniciadas desde la ventana, que aparecen en el idioma de la interfaz.

## 1. Propósito y alcance {#panel_overview}

Este manual documenta las interfaces programáticas y de agente de Scientific RAW: la herramienta de línea de comandos (`scientific-raw`), el servidor MCP JSON-RPC 2.0 (en transporte Streamable HTTP sobre GUI en vivo o transporte `stdio` en modos `bridge` y `standalone`), el puente seguro sobre hilos Qt (`GuiMcpBridge`) con resaltado visual no destructivo en la ventana, y la integración federada autenticada con la base de conocimiento científica remota Metron CSK.

Para los flujos científicos manipulados por estas interfaces, véanse [espacio de trabajo y previsualización](espacio_de_trabajo_y_previsualizacion.md), [calibración JSON, DCP y color](calibracion_json_dcp_y_color.md) y [medición de cartas, CGATS y ajuste experimental](medicion_cartas_cgats_y_ajuste_experimental.md).

## 2. Prerrequisitos e insumos {#prerequisites}

1. Entorno Python/Conda con el paquete `scientific-raw` instalado ejecutándose en modo CLI o GUI.
2. Para el modo `bridge` sobre una ventana abierta, haber activado el servidor HTTP local en la GUI (`Agente IA (MCP) -> Activar servidor MCP local` o arranque con `scientific-raw gui --mcp`).
3. Para consultar las herramientas federadas remotas (`knowledge_*`), disponer de conectividad de red hacia el servidor API Metron CSK (por defecto `https://csk.labs.jpereira.net`) y credenciales válidas introducidas mediante `Agente IA (MCP) -> Autenticación Knowledge DB...`.

## 3. Referencia de controles y parámetros {#ui_controls_reference}

### Subcomandos de línea de comandos (`scientific-raw`) {#cli_subcommands}

| Comando | Parámetros principales (y defecto) | Códigos de salida |
|---|---|---|
| `scientific-raw inspect <raw_path>` | Ruta al RAW/DNG | `0`: JSON `RawInspectionReport` completo; `2`: error de lectura/dominio; `1`: error inesperado |
| `scientific-raw validate` | `--manifest <json>`, `--profile <dcp>`, `--raw <raw>`, `--mode strict|standard` (`strict`) | `0`: `CalibrationResolution` JSON; `2`: error de validación o falta de fuentes |
| `scientific-raw develop <raw_path> --output <tif>` | `--demosaicing` (`malvar2004`), `--manifest`, `--profile`, `--report`, `--encoding float32|uint16` (`float32`), `--precision float64|float32` (`float64`), `--denoise`, `--denoise-strength` (`0.3`), `--backend auto|cpu|gpu` (`auto`), `--denoise-backend auto|cpu|gpu` (`auto`: el de `--backend`), `--denoise-source AUTO|MANIFEST|EXTERNAL` (`AUTO`), `--denoise-catalog`, `--sharpen 0..1` (con `--sharpen-radius`, `--sharpen-threshold`, `--sharpen-halo`; exige `--mode standard` y perfil, véase [enfoque](enfoque_sharpness.md)), `--lens-id`, `--lens-components`, `--wb evaluator|measured|camera` (`evaluator`), `--color-space` (`xyz_d50`), `--mode strict|standard` (`strict`) | `0`: informe JSON, también escrito en `<salida>.json` (o en `--report`); `2`: error científico o de entrada/salida |
| `scientific-raw detail <raw_path>` | `--stage capture|developed` (`capture`), `--window 64|128|256` (`128`), `--demosaicing`, `--manifest`, `--profile`, `--color-source`, `--mode`, `--wb`, `--noise-source`, `--denoise-catalog`, `--output <json>`, `--map`, `--overwrite`; véase [análisis de detalle](analisis_de_detalle.md) | `0`: informe JSON; `2`: error científico o ficheros existentes |
| `scientific-raw batch` | `--spec <job.json>` o `<recipe> --input-dir <dir> --output-dir <dir>` con `--recursive`, `--format tiff|jpeg`, `--color-space`, `--encoding`, `--quality`, `--collision skip|overwrite|suffix`, `--scale` / `--max-edge`, `--resample-method`, `--proxy-1to1` / `--proxy-max-edge` / `--proxy-factor`, `--accept-deviations`, `--on-mismatch`, `--manifest-noise-policy`, `--workers`, `--audit-only` | `0`: `BatchAuditReport` o `BatchManifest` JSON; `2`: error de contrato o lote abortado/fallido |
| `scientific-raw gui` | `--mcp`, `--mcp-host` (`127.0.0.1`), `--mcp-port` (`8766`) | `0` al cerrar ventana |
| `scientific-raw mcp serve` | `--transport stdio|http` (`stdio`), `--mode bridge|standalone` (`bridge`), `--host` (`127.0.0.1`), `--port` (`8766`) | `0` o `2` |
| `scientific-raw mcp config` | `--host` (`127.0.0.1`), `--port` (`8766`), `--mode bridge|standalone` (`bridge`) | Imprime bloque JSON `mcpServers` para copiar en clientes MCP |
| `scientific-raw mcp status` | `--host` (`127.0.0.1`), `--port` (`8766`) | `0` si el servidor GUI HTTP responde en `127.0.0.1:8766`; `1` si no está activo |

`scientific-raw lens-list <raw_path>` muestra los objetivos del catálogo compatibles con el nombre EXIF (`--search`, `--all`). `develop --lens-id <id>` autoriza su corrección; `--lens-components distortion,chromatic,vignetting` la limita. En MCP: `list_lens_profiles` y los parámetros `lens_id`, `lens_enabled`, `lens_distortion`, `lens_tca`, `lens_vignetting`. Véase [corrección de objetivo](optica_ruido_y_ejecucion_por_tiles.md#lens_profile).

`scientific-raw profiles <raw_path>` muestra qué datos de cámara hay descargados; `--update` (con `--lens-id` opcional) los descarga de nuevo. `develop`, `lens-list` y `profiles` admiten `--offline-profiles`. En MCP: `get_camera_data_status`, `update_camera_data` y `set_catalog_offline`. Véase [datos de cámara](optica_ruido_y_ejecucion_por_tiles.md#camera_data).

Los errores se escriben en `stderr` como JSON (`error`, `message`, `details`); los del sistema de ficheros, p. ej. una salida que es un directorio o sin permiso, llevan `error` = `IO_ERROR`.

`--denoise` autoriza explícitamente CFA-NLM y exige `--mode standard` (en `strict`, el modo por defecto, responde `CORRECTION_NOT_AUTHORIZED` sin revelar); se calcula en el [dispositivo de cálculo](espacio_de_trabajo_y_previsualizacion.md#compute_device) del equipo o en el que indiquen `--backend` y `--denoise-backend`. Por MCP, `update_parameters(compute_device="gpu"|"cpu")` sustituye a `preview_backend`, `export_backend` y `denoise_backend`. La resolución automática utiliza el modelo del manifiesto de la misma captura y el informe identifica aplicación o bypass; la CLI no acepta modelo manual. Un manifiesto con huella RAW ausente o distinta se rechaza. `--denoise-catalog` o `--denoise-source EXTERNAL` consultan los [perfiles de cámara](optica_ruido_y_ejecucion_por_tiles.md#noise_catalog), enviando solo marca y modelo.

El ensayo MCP de ruido es asíncrono: tras `evaluate_noise_chart`, consultar `get_noise_diagnostics` hasta `completed`, `error`, `cancelled` o `stale`. La respuesta conserva valores sin redondear, máscara y huella de captura, opciones y revisión; no equivale a validación física. `get_parameters.parameter_effects` identifica ajustes de preview y casillas que el revelado todavía no consume. `get_export_status` no inventa progreso; la cancelación de ruido no promete cancelar el resto del flujo y no cubre `develop_and_export` iniciado por MCP. Esta exportación es asíncrona con GUI y síncrona sin interfaz.

Si una preview GUI encuentra `CATALOG_BASELINE_EXPOSURE_UNAVAILABLE`, desactiva la corrección y comunica la recuperación; `get_parameters` refleja `apply_baseline_exposure=false`. En modo headless una petición explícita sigue fallando cuando falta un valor único, sin inventar uno.

### Catálogo de herramientas MCP locales {#mcp_local_tools}

| Categoría | Herramienta MCP | Tipo | Efecto resumido |
|---|---|---|---|
| Sesión y estado | `get_session_overview` | Lectura | Devuelve resumen completo de RAW, calibración, parámetros, preview, carta y Metron CSK |
| Sesión y estado | `get_parameters` | Lectura | Devuelve parámetros activos y por defecto (`defaults`), dominios válidos, disponibilidad y motivo de cada origen (`color_sources`, `tone_sources`, `noise_sources`, `lens_sources`), `optics_selection` y opciones de demosaicing |
| Sesión y estado | `update_parameters` | Escritura | Actualiza cualquier parámetro de la sesión (`mode`, `color_source`, `wb_mode`, capas DCP, `demosaicing`, `demosaicing_params`, `denoise_*`, `sharpen_*`, `aberration_source`, `distortion_source`, `lca_*`, `lens_*`, `tca_source`, `aberration_apply`, `distortion_apply`, `optics_apply`, `exposure_ev`, `target_dtype`, `output_format`, `color_space`, `encoding`, `jpeg_quality`, `compute_device`) sincronizando la GUI; `export_report_json` se acepta sin efecto |
| Sesión y estado | `list_operators` | Lectura | Lista operadores científicos registrados, versiones, dominios y parámetros |
| Entrada y calibración | `inspect_raw` | Lectura | Inspecciona un RAW sin alterar la sesión |
| Entrada y calibración | `load_raw_file` | Escritura | Carga RAW/DNG, revalida calibración y opcionalmente genera preview (`render_preview=True`) |
| Entrada y calibración | `load_calibration_manifest` | Escritura | Carga y valida manifiesto JSON (`*.calibration.json`) |
| Entrada y calibración | `load_dcp_profile` | Escritura | Carga y valida binario `.dcp` externo |
| Entrada y calibración | `clear_calibration_sources` | Escritura | Limpia JSON y/o DCP de la sesión |
| Entrada y calibración | `validate_calibration` | Lectura | Ejecuta validación formal JSON/DCP/RAW sin exportar |
| Entrada y calibración | `get_camera_data_status` | Lectura | Datos de cámara descargados, fecha y modo sin red; no conecta |
| Entrada y calibración | `update_camera_data` | Escritura | Vuelve a descargar los datos de cámara y objetivos en uso; no aplica nada |
| Entrada y calibración | `set_catalog_offline` | Escritura | Activa o desactiva el modo sin red de la sesión |
| Vista previa y cartas | `render_preview` | Escritura | Recalcula preview rápida `float32` e histograma |
| Vista previa y cartas | `get_preview_data` | Lectura | Devuelve estadísticas, curvas visibles del histograma y, opcionalmente, PNG de preview con límite de dimensión |
| Vista previa y cartas | `set_preview_view` | Escritura/UI | Configura canal, escala y ámbito (`full`, `selection`, `hfp`) del histograma, zoom y visibilidad de carta; requiere GUI. HFP fija la escala a su espacio de generación |
| Vista previa y cartas | `measure_preview_point` | Lectura | Mide una celda superpixel y su soporte CFA de 2×2, con coordenadas de preview |
| Vista previa y cartas | `list_chart_catalog` | Lectura | Devuelve catálogo de 16 cartas disponibles y versión/SHA-256 |
| Vista previa y cartas | `select_chart_and_place_roi` | Escritura | Selecciona `chart_id` y sitúa, rota (`angle`), orienta los parches (`orientation` 0/90/180/270), aplica `corners` o autodetecta `classic` (`auto_detect=True`) |
| Vista previa y cartas | `load_cgats_reference` | Escritura | Carga CGATS o restablece referencia del manifiesto (`use_manifest=True`) |
| Vista previa y cartas | `measure_chart_cfa` | Escritura | Mide DN CFA y RGB/Lab/ΔE00 provisionales de todos los parches |
| Vista previa y cartas | `get_chart_measurements` | Lectura | Devuelve mediciones actuales por parche y estadísticos ΔE00 |
| Vista previa y cartas | `get_chart_regions` | Lectura | Devuelve carta, límites, polígonos, huellas y `catalog_neutral` según la secuencia explícita del catálogo; `include_masks` añade máscaras empaquetadas con presupuesto explícito |
| Vista previa y cartas | `get_chart_analysis` | Lectura | Devuelve series actuales y base de OECF/WB/ΔE y diagnósticos candidatos disponibles |
| Ruido | `evaluate_noise_chart` / `get_noise_diagnostics` / `cancel_noise_chart` | Escritura/lectura | Inicia, consulta y cancela el ensayo local; resultado numérico completo y procedencia, también en modo sin GUI |
| Ajuste experimental | `diagnose_chart_wb` | Escritura | Estima propuesta experimental de neutral WB sobre carta medida |
| Ajuste experimental | `apply_chart_wb` | Escritura | Activa, desactiva o restablece candidato WB (activar exige modo `standard`) |
| Ajuste experimental | `diagnose_chart_tone` | Escritura | Estima candidato tonal `pchip` o `scalar_gain` |
| Ajuste experimental | `apply_chart_tone` | Escritura | Activa, desactiva o restablece ajuste tonal (activar exige modo `standard`) |
| Enfoque | `render_sharpness_loupe` | Lectura/UI | Recorte al 100 % del revelado de exportación con el enfoque de la sesión; puede responder `running` con la interfaz abierta. Véase [enfoque](enfoque_sharpness.md#mcp) |
| Exportación | `develop_and_export` | Escritura | Ejecuta pipeline científico completo (`TIFF` o `JPEG`) y escribe el sidecar de metadatos `<nombre>.json` (solo `save_report_json=false` lo omite) |
| Exportación | `get_export_status` / `cancel_export_noise` | Lectura/escritura | Consulta informe y estado GUI; solicita cancelar únicamente la etapa de ruido de una exportación iniciada en GUI |
| Sesión | `cancel_task` | Escritura | Pide parar la tarea en curso, como **Cancelar** del diálogo de espera; no se bloquea con `TASK_BUSY`. Cooperativa: la tarea acaba en su siguiente punto de parada. El cierre forzado no se expone a agentes |
| Lotes (Batch) | `audit_batch_job` | Lectura | Audita un `BatchJobSpec` sobre el directorio de entrada sin decodificar píxeles |
| Lotes (Batch) | `start_batch_job` | Escritura | Inicia un lote `BatchJobSpec` en segundo plano (`BatchJobManager`, independiente de `TaskCoordinator`), resolviendo el directorio temporal (`warnings` si recurre al directorio por defecto o de salida) |
| Lotes (Batch) | `get_batch_status` | Lectura | Consulta el progreso del lote activo o último lote y conteos de `batch_manifest.json` |
| Lotes (Batch) | `cancel_batch_job` | Escritura | Solicita cancelación cooperativa del lote en curso sin quedar bloqueado por `TASK_BUSY` |

La interfaz no muestra ese control durante la ventana de espera. La herramienta
MCP conserva la cancelación cooperativa; cancelar no modifica la autorización ni
los parámetros del filtro.
| Análisis de detalle | `analyze_detail` / `cancel_detail_analysis` | Escritura | Inicia o cancela el análisis espectral de la etapa `capture` o `developed` |
| Análisis de detalle | `get_detail_analysis` / `export_detail_analysis` | Lectura / Escritura | Estado (incluido `stale`), informe, ventana o mapa; exporta JSON, NPZ y PNG. Véase [análisis de detalle](analisis_de_detalle.md) |
| Asistencia en GUI | `select_gui_tab` | Lectura/UI | Cambia pestaña (`preview`, `measurements`, `delta_e`, `oecf`, `wb`, `lca`, `noise`, `detail`) o expande sección lateral |
| Asistencia en GUI | `get_console_logs` | Lectura/UI | Lee últimas líneas (`1..500`, por defecto `80`) de registro y advertencias |
| Asistencia en GUI | `highlight_ui_elements` / `clear_ui_highlights` | Lectura/UI | Resalta (`review` ámbar, `warning` rojo, `active` cian, `ok` verde, con pulso opcional y nota tooltip) o limpia controles en Qt |

### Recursos de solo lectura (`raw-machine://`) y plantillas de prompt {#mcp_resources_and_prompts}

| Recurso / prompt | Identificador | Propósito |
|---|---|---|
| Recurso | `raw-machine://session/overview` | Estado en tiempo real de sesión |
| Recurso | `raw-machine://session/parameters` | Configuración activa y dominios |
| Recurso | `raw-machine://catalog/operators` | Catálogo completo de operadores |
| Recurso | `raw-machine://catalog/charts` | Catálogo de cartas de color/tono |
| Recurso | `raw-machine://measurements/current` | Mediciones actuales de carta |
| Recurso | `raw-machine://measurements/noise` | Estado y estadísticas de la evaluación local CFA |
| Recurso | `raw-machine://measurements/chart-analysis` | Series y métricas de carta, OECF y WB |
| Recurso | `raw-machine://ui/elements` | Identificadores semánticos (`element_id`) resaltables en Qt |
| Recurso | `raw-machine://session/logs` | Consola científica y advertencias |
| Recurso | `raw-machine://batch/status` | Estado en tiempo real del procesamiento por lotes |
| Prompt | `scientific_raw_develop_workflow` | Guía paso a paso reproducible para revelar con parámetros (`output_path`, `color_space`, `demosaicing`) |
| Prompt | `diagnose_chart_and_profile` | Diagnóstico completo de mediciones de carta, ΔE00, OECF y WB |

### Herramientas federadas Metron CSK (9 herramientas `knowledge_*`) y autenticación {#mcp_knowledge_tools}

| Herramienta | Función | Parámetros / comportamiento |
|---|---|---|
| `knowledge_auth_status` | Consulta si existe sesión autenticada y vigente | Nunca expone contraseña ni JWT; indica si requiere inicio de sesión en menú GUI |
| `knowledge_search_scientific` | Búsqueda semántica/RAG científica bilingüe | `query`, `query_language` (`auto`/`es`/`en`), `queries` (máx. 4), `limit` (`1..25`), `channel` (`staging`/`production`) |
| `knowledge_get_entity_context` | Ficha y grafo de relaciones (1–2 saltos) | `entity_id`, `hops` (`1` o `2`), `channel` |
| `knowledge_get_document_section` | Recuperación de documento o sección por ancla | `document_id`, `anchor` sin `#`, `language`, `channel` |
| `knowledge_get_ui_help` | Enlaza un panel/widget Qt con su documentación | `panel_id`, `widget_name`, `app_id="scientific_raw"`, `channel` |
| `knowledge_recommend_protocol` | Recomendación determinista de protocolos | `app_id`, `conditions`, `channel` |
| `knowledge_validate_plan` | Validación determinista de plan de ejecución JSON | `plan_json`, `channel` |
| `knowledge_audit_compliance` | Auditoría normativa (ISO 19264-1 / FADGI / Metamorfoze) | `standard_id`, `metrics`, `metadata`, `validated_plan_hash`, `channel` |
| `knowledge_infer_diagnostics` | Inferencia diagnóstica a partir de síntomas | `symptoms` (lista), `channel` |

## 4. Flujo operativo paso a paso {#operational_workflow}

### Operación en modo puente con GUI en vivo (`bridge`) {#bridge_workflow}

1. Abrir la GUI de Scientific RAW (`scientific-raw gui --mcp`, o activar `Agente IA (MCP) -> Activar servidor MCP local` dentro de la ventana). El servidor HTTP escucha en `http://127.0.0.1:8766` soportando versiones de protocolo MCP `2025-03-26` y `2024-11-05`.
   El servidor HTTP solo atiende a clientes locales: responde `403` si la cabecera `Host` u `Origin` no es local (`127.0.0.1`, `localhost`, `::1` o la dirección indicada en `--host`) y `415` si un `POST` no declara `Content-Type: application/json`. Así una página web abierta en el navegador no puede invocar herramientas. No hay token: cualquier proceso del equipo puede conectarse. Con `--host 0.0.0.0` se acepta cualquier `Host` y el servidor queda expuesto a la red sin autenticación. Un cliente que envíe un `Origin` propio no local (p. ej. `null`) se rechaza.
2. Usar `Agente IA (MCP) -> Copiar configuración JSON para cliente MCP` (o `scientific-raw mcp config`) e incorporarla al cliente MCP externo; por defecto apunta a `scientific-raw mcp serve --transport stdio --mode bridge --host 127.0.0.1 --port 8766`.
3. Todas las llamadas mutadoras o de UI despachan de forma segura al hilo principal Qt (`QtMainThreadDispatcher`, timeout `120 s`; si vence el tiempo antes de iniciar la ejecución en cola, se cancela el futuro y la ranura Qt omite ejecutar la tarea tardía), actualizan los widgets y la consola (`Registro de ejecución` + `Agente`), y aplican automáticamente el resaltado visual (`active` cian durante ejecución o `ok`/`warning`/`review` según configuración).
4. Si `Seguir al agente` está activado en el menú, cuando el agente actúa o resalta un control (`input.*`, `color_wb.*`, `tone.*`, `demosaicing.*`, `export.*`, `chart.*`), el acordeón expande automáticamente la sección correspondiente.

### Autenticación contra Metron CSK (`Autenticación Knowledge DB...`) {#knowledge_auth_workflow}

1. Abrir `Agente IA (MCP) -> Autenticación Knowledge DB...`.
2. Introducir servidor API (`https://csk.labs.jpereira.net`), usuario, contraseña y canal preferido (`Auto`, `staging` o `production`), pudiendo verificar conectividad previa con `Comprobar servidor` (`/v1/health`).
3. Configurar la política de retención:
   - Casilla `Mantener token persistente en disco entre sesiones de la aplicación` (activada por defecto).
   - `Caducidad local opcional`: `Sin límite local (según JWT del servidor)`, `Caducar tras N horas` o `Caducar tras N días` (`0.5` a `3650.0`), modificable posteriormente sobre la sesión activa mediante `Aplicar política de retención a la sesión actual`.
4. Pulsar `Iniciar sesión`. La sesión muestra usuario, rol, `client_id`, entorno, vista previa enmascarada del token y fecha UTC de caducidad efectiva.
5. Las consultas `knowledge_*` sanean automáticamente las claves internas de auditoría (`provenance`, `review`, `release_id`) antes de devolver resultados al agente.

## 5. Resultados y visualizaciones {#outputs_and_visualizations}

- **Sobre de respuesta uniforme MCP (`ToolResultEnvelope`):** toda herramienta devuelve `ok`, `action`, `stage`, `summary`, `data`, `warnings` y estado de sesión sincronizado.
- **Retroalimentación visual en Qt (`AgentUiHighlighter`):** aplica marcos iluminados codificados por color (`active` azul cian, `review` ámbar, `warning` rojo, `ok` verde), animación de halo opcional (`pulse=True`) y notas contextuales añadidas al tooltip del control hasta ser limpiadas por el usuario o mediante `clear_ui_highlights`.

## 6. Criterios de decisión e interpretación {#decision_criteria}

1. **Cuándo usar `bridge` frente a `standalone`:** utilizar `bridge` (por defecto) siempre que el operador desee ver e inspeccionar en vivo los cambios de parámetros, histograma, carta y gráficos en la ventana abierta. Usar `standalone` en automatizaciones por lotes sin interfaz gráfica (`inspect_raw`, `load_raw_file`, `validate_calibration`, `update_parameters`, `develop_and_export`), teniendo en cuenta que `diagnose_chart_*` y `apply_chart_*` nuevos dependen de sesión GUI.
2. **Regla estricta de no exposición de credenciales y metadatos internos:** nunca leer ni transcribir tokens completos ni contraseñas; respecto a las respuestas devueltas por `knowledge_*`, las referencias internas de la base remota deben utilizarse como soporte de razonamiento técnico sin exponerse innecesariamente fuera de auditorías autorizadas.

## 7. Errores frecuentes y resolución {#troubleshooting}

| Síntoma / código | Causa probable | Solución |
|---|---|---|
| `McpBridgeConnectionError` o `scientific-raw mcp status` devuelve código `1` | El puente stdio intentó conectarse a `127.0.0.1:8766` pero la GUI no está abierta o el servidor MCP embebido no está activado | Abrir Scientific RAW y marcar `Agente IA (MCP) -> Activar servidor MCP local` (o lanzar con `--mcp`) |
| `KNOWLEDGE_AUTH_ERROR` al invocar `knowledge_search_scientific` | No se ha iniciado sesión en Knowledge DB o caducó el JWT / TTL local | Abrir `Agente IA (MCP) -> Autenticación Knowledge DB...`, pulsar `Verificar token` o volver a iniciar sesión |
| `McpPreconditionError: missing_prerequisite='gui_session'` al usar `diagnose_chart_wb` | Se invocó diagnóstico o activación experimental de carta bajo servidor MCP `standalone` sin ventana GUI | Trabajar conectado en modo `bridge` contra la ventana Qt activa tras ejecutar `measure_chart_cfa` |
| Error de JSON-RPC `-32602` o `McpParameterError` en `update_parameters` | Se pasó un identificador fuera de dominio (por ejemplo un nombre de demosaicing o `color_space` inexistente) | Consultar `get_parameters` o `raw-machine://session/parameters` para leer los dominios válidos exactos |

## 8. Automatización, alcance y limitaciones {#automation_and_limitations}

### Automatización disponible {#automation_scope}

- **CLI completo:** inspección, validación de compatibilidad, revelado batch TIFF e infraestructura MCP (`serve`, `config`, `status`, `gui --mcp`).
- **Ecosistema MCP completo:** 33 herramientas registradas (24 locales + 9 federadas a Metron CSK), 7 recursos en tiempo real `raw-machine://` y 2 prompts guiados compatibles con clientes MCP estándar vía `stdio` o Streamable HTTP.

### Comportamiento verificado, elementos pendientes y limitaciones {#verified_and_limits}

- **Comportamiento verificado:** despacho multihilo seguro hacia Qt con timeout de `120 s`, cancelación preventiva de llamadas en cola tras expirar el timeout (`set_running_or_notify_cancel` / `fut.cancel`) y al cerrar la ventana (`closeEvent` llama a `stop_server()` y cancela de inmediato futuros pendientes evitando esperas de `120 s` o emisiones sobre `QObject` destruidos), aislamiento por hilo de la atribución de actividad de herramientas MCP bajo peticiones HTTP concurrentes, endpoint `/health` tolerante a bloqueos del hilo GUI (sonda corta con respaldo en caché protegido por lock y `gui_responsive`), sincronización bidireccional de controles y pestañas GUI mediante `QSignalBlocker` por sección (incluidos `tone_source_combo` para `apply_tone_curve`, habilitación de ruido según `mode`, motores de backend y formato), comunicación HTTP/stdio JSON-RPC 2.0, persistencia y caducidad local TTL del token Knowledge DB y saneamiento de claves de auditoría interna en respuestas remotas.
- **Pendientes y limitaciones conocidas:**
  - En modo `standalone` (sin Qt), las herramientas de estimación/aplicación de carta (`diagnose_chart_wb`, `apply_chart_wb(apply=True)`, `diagnose_chart_tone`, `apply_chart_tone(apply=True)`) no operan al depender de los manejadores de pestañas de la ventana principal; únicamente permiten limpiar/desactivar en estado headless.
  - `lca_enabled` se transmite a `develop_and_export` y admite únicamente `lca_domain="cfa"`; con LCA se requiere demosaicing bilineal o Malvar. Los controles `denoise_*` se transmiten al revelado; incluyen fuente, backend, intensidad, radio, parche, h, sigma por fase y rango manual. Las fuentes diagnósticas no autorizan la aplicación. La exposición y capas DCP mantienen sus limitaciones propias.
  - El servidor HTTP local embebido enlaza por defecto en interfaz local `127.0.0.1` sin capa TLS ni autenticación propia de red local; no debe exponerse a interfaces públicas no confiables.
# Auditoría de condiciones de captura

`inspect_raw` incluye `capture`, `camera_make`, `camera_model` y
`capture_metadata_sources`. Los valores provienen de rawpy/LibRaw y, si no
están disponibles, de TIFF/EXIF; `unknown` indica ausencia, no coincidencia.
`audit_capture_conditions` recibe un objeto de manifiesto CAL en `manifest`
y opcionalmente `raw_path`; compara marca, modelo, ISO, tiempo y apertura y
devuelve cada valor y estado. La comparación numérica usa tolerancia relativa
1e-6. No valida el manifiesto, la identidad de la unidad ni la iluminación y
no autoriza ninguna corrección. La confirmación queda pendiente incluso con
valores coincidentes, porque la unidad y la iluminación no están verificadas.
La lectura depende de los metadatos expuestos por el formato y las bibliotecas;
hay pruebas sintéticas ejecutadas; falta validación con RAW reales.

## Recetas de revelado

`save_develop_recipe` guarda la receta, con el CAL o sin él (color de un DCP o de la base de datos); si se omite la ruta usa el nombre del RAW y no sobrescribe la ruta predeterminada existente. `inspect_develop_recipe` verifica el documento y `audit_develop_recipe` compara la receta con el RAW y CAL de sesión sin modificarla. La auditoría devuelve los hashes, las diferencias y los desconocidos (`payload_sha256` comprueba integridad estructural, no autenticidad criptográfica ni autoría: cualquiera que modifique el JSON y recalcule el hash produce una receta estructuralmente válida).

`load_develop_recipe` requiere `recipe_path`, `accepted_recipe_sha256`, `accepted_capture_sha256`, `accepted_current_manifest_sha256` (o null) y `accept_deviations=true`. La aceptación debe corresponder a la auditoría que el usuario haya revisado. La herramienta verifica de nuevo los recursos y restaura la sesión; el estado y los informes incluyen la autorización y la evidencia. La GUI agrupa auditoría y confirmación en un único botón.

La autorización deja de valer al cambiar el RAW. Las capas DCP activas aún no implementadas y un modelo de ruido MANIFEST de otra captura impiden la carga. Una referencia CGATS externa no se incluye en la receta y se advierte mediante `external_reference_not_embedded`. La exposición manual se exporta igual que se previsualiza, en modo Calibrated (scientific) y Fine Tuning; las recetas antiguas con `exposure_authorized` se cargan ignorando ese campo. No puede combinarse con el ajuste tonal de carta. La evidencia disponible es sintética; no demuestra equivalencia física entre capturas.

## Orientación y coordenadas {#framing_coordinates}

Las coordenadas (`corners`, `x`, `y`, cajas de la lupa) y las imágenes PNG que devuelven `get_preview_data`, `get_high_fidelity_preview` y `render_sharpness_loupe` están en orientación de sensor, aunque la ventana las muestre derechas. `render_preview`, `get_preview_data` y la lupa incluyen `framing` (código `flip` de LibRaw, giro horario, reflejo y `upright_size`); HFP incluye `orientation_flip_code`. `develop_and_export` y la CLI `develop` escriben la salida derecha, con los giros añadidos: `update_parameters(rotate_quarter_turns=0|1|2|3)` (horario; con ventana, gira las vistas sin recalcular) y `develop --rotate 0|90|180|270`. `get_parameters` devuelve el valor y `framing` incluye `rotate_quarter_turns`; `upright_size` ya lo tiene en cuenta. No cambian las coordenadas ni las imágenes de sensor. Vuelve a 0 al cargar otro RAW. `highlight_elements` admite `framing.rotate_left` y `framing.rotate_right` (sección `framing`). Recorte: `update_parameters(crop_left, crop_top, crop_width, crop_height)` en fracciones del **sensor** (enviar cualquiera lo activa) y `crop_enabled=false` para quitarlo; `framing` devuelve `crop_sensor_pixels` (x, y, ancho, alto) y `upright_size` ya recortado. `get_preview_data` da las fracciones de clipping de la zona recortada, pero su imagen y las coordenadas siguen sin recortar. Las proporciones predefinidas son una ayuda de la ventana: por MCP se calcula el rectángulo. `load_develop_recipe(apply_crop=true)` toma el recorte dibujado sobre otra captura del mismo tamaño; `audit_develop_recipe` informa en `crop`. `highlight_elements` admite además `framing.edit_crop`, `framing.aspect_combo`, `framing.swap` y `framing.remove_crop`. CLI: `develop --crop X,Y,ANCHO,ALTO` (píxeles de sensor) y `batch --apply-crop-to-others`; la auditoría indica `crop_applied` por archivo.
