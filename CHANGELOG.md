# Calibraciones de cámaras que LibRaw renombra

- Un CAL se rechazaba como incompatible en modo Calibrated si LibRaw renombra el modelo: la R5 Mark II pasa a `EOS R5 Mark II` y el perfil dice `Canon EOS R5m2`. Ahora se compara también el nombre que la cámara escribió en el archivo.
- El mensaje de incompatibilidad indica los dos nombres que no coinciden, en la ventana y en MCP.

---

# El nivel de zoom siempre a la vista

- La barra de zoom de Preview, HFP y detalle muestra `Zoom: N%`, también al hacer zoom con la rueda del ratón. Antes, con un zoom fuera de la lista, solo se veía «Ajustar» en el desplegable.

---

# La lupa abre en imágenes grandes

- La lupa y el análisis de detalle del revelado fallaban con `'_Token' object has no attribute 'register_temp_path'` cuando el demosaico Malvar usaba memoria mapeada en disco, es decir, en imágenes grandes.

---

# El sidecar lleva el nombre de la imagen

- **Cambio de comportamiento:** el sidecar de metadatos se llama `<nombre>.json` en la GUI, MCP y `develop`, como ya ocurría en lote. Antes era `<nombre>.report.json`. Los archivos ya escritos no se renombran.
- La exportación de la ventana se rechaza si el sidecar fuera a sobrescribir la calibración JSON que usa el revelado; MCP y `develop` ya lo hacían.

---

# Perfil ICC embebido en las exportaciones

- Los TIFF y JPEG exportados en un espacio estándar (XYZ D50, sRGB, Adobe RGB y ProPhoto, con curva o lineales) llevan su perfil ICC, también el proxy JPEG y los lotes. Antes ningún archivo lo llevaba y otras aplicaciones interpretaban mal los colores.
- El RGB de cámara sin calibrar sigue sin perfil, porque no es un espacio estándar.
- Los archivos ya exportados hay que volver a exportarlos.

---

# Enfoque en GPU

- Con GPU elegida, el enfoque se calcula en ella al exportar: el paso baja de 2,8 s a 1,2–1,5 s en un NEF de 24 MP, con una diferencia máxima de 5e-7 con la CPU.

---

# AHD 1.0.1 y en GPU

- AHD promedia las direcciones horizontal y vertical cuando su homogeneidad empata. Antes el redondeo rompía muchos empates según la posición en la imagen. El resultado cambia ligeramente respecto a la 1.0.0.
- Con GPU elegida se calcula en ella con cualquier precisión: el paso de demosaico de un NEF de 24 MP baja de 30–36 s a 1,9–3,6 s, sin diferencia con la CPU.

---

# DLMMSE en GPU

- Con GPU elegida, DLMMSE se calcula en ella con cualquier precisión. El paso de demosaico de un NEF de 24 MP baja de 12 s a 2,5 s; diferencia máxima de 8e-9 con la CPU.

---

# Corrección de objetivo en GPU

- Con GPU elegida, la corrección de objetivo se calcula en ella, al exportar y en la vista previa, con cualquier precisión. Con distorsión en un NEF de 24 MP el paso baja de 12,9 s a 1,5–1,8 s.
- Mismo resultado que en CPU: idéntico en float64; diferencia máxima de 9e-8 en float32.

---

# Demosaicing en GPU: Menon, DCB, MLRI, ARI y VNG4

- Con GPU elegida, estos cinco algoritmos se calculan en ella con cualquier precisión. El paso de demosaico de un NEF de 24 MP baja de 8–73 s a 1,1–3,5 s.
- Mismo resultado que en CPU: idéntico en Menon, DCB y VNG4; diferencia máxima de 3e-8 en MLRI y ARI.
- AHD, DLMMSE y superpíxel siguen en CPU.

---

# Demosaicing: máscara de negativos en paralelo

- La máscara de negativos tras el demosaicing se calcula con varios hilos; el resultado es idéntico. En una imagen de 24 MP pasa de ~320 ms a ~40 ms (float32) en el equipo de desarrollo.

---

# Óptica: el botón ya no queda cortado

- El bloque de las pestañas reserva su alto aunque esté vacío; los textos de debajo no tapan **Apply aberration**.

---

# Cancelar tareas largas o colgadas

- El diálogo de espera tiene **Cancelar** (también `Esc`) y **Cerrar la aplicación**, que guarda un registro de dónde estaba cada hilo.
- MCP: herramienta `cancel_task`.
- Una exportación cancelada no publica el fichero.

---

# Errores de la ventana visibles

- Una excepción al accionar un control solo salía en la terminal; ahora aparece en un diálogo y en la consola.
- README: instalación de `optics-core`, sin el que las correcciones de lente fallan.

---

# Óptica: Estimar/Aplicar y Reset en cada pestaña

- **Aberration** y **Distortion** tienen su propio botón (verde al aplicar, ✓ en la pestaña) y **Reset**; desaparecen **Apply optics corrections**, **Estimate**, **Adjust by hand** y los Reset internos.
- La aberración automática se calcula al pulsar **Estimate aberration**. Pasar a Manual con los valores a cero parte de la estimación. Cambiar de origen apaga esa corrección.
- **Cambia el contrato:** `optics_apply` se separa en `aberration_apply` y `distortion_apply` (receta 1.5.0, ADR-011). Las recetas anteriores revelan igual.
- MCP: `estimate_manual_lca` y `copy_manual_lens` ya no aplican la corrección por sí solos.

---

# MCP: paridad con los paneles

- Corregido: cambiar de demosaicing por MCP conservaba las opciones del método anterior y el revelado fallaba. Ahora las opciones se validan y se pueden consultar (`demosaicing_options`).
- `aberration_source` y `distortion_source` en `update_parameters`; `optics_apply` mueve también `lens_enabled`.
- `get_parameters` añade `color_sources` y `defaults`; `get_preview_data` y `get_session_overview` informan el resultado de la corrección de lente.
- `tests/unit/test_mcp_parity.py` exige un acceso MCP para cada control nuevo del panel lateral.
- **Cambia el resultado:** la ventana usa ahora los valores por defecto del motor en MLRI y ARI (`regularization` 1e-10, antes 1e-4) y en DLMMSE (ruido estimado de la imagen, antes 0). Nueva casilla **Estimar el ruido de la imagen**. Las recetas guardadas conservan sus valores.

---

# Óptica: elegir origen, revisar y aplicar

- **Aplicar correcciones ópticas** queda deshabilitado mientras ninguna pestaña tenga origen, se apaga al dejar las dos en Desactivada y va precedido de un resumen de lo que se aplicará.
- El análisis LCA se muestra con las correcciones apagadas y la pestaña LCA indica si está en la imagen. En Manual, **Analizar valores** mide el antes y el después; **Ajustar a mano** parte de la estimación automática.
- MCP: `optics_selection` en `get_parameters`, herramienta `analyze_manual_lca` e `in_image` en `get_lca_diagnostics`.

---

# Mantenimiento: puerta de lint y tipos, CI y división de ficheros grandes

- Comprobaciones: `ruff check`, `ruff format --check`, `python tools/mypy_gate.py` (falla solo ante errores de tipos nuevos frente a `tools/mypy_baseline.json`) y CI de arranque manual en `.github/workflows/ci.yml`, con versiones fijadas en `tools/ci-constraints.txt`.
- Exportación desde la ventana y MCP, HFP, lupa y análisis de detalle preparan los parámetros del motor con la misma función.
- `mcp/controller.py`, `gui/main_window.py` y `workflows/pipeline.py` divididos en `mcp/controller_*.py`, `gui/window_parts/`, `workflows/inputs.py` y `workflows/statistics.py`. Sin cambios de comportamiento ni de API MCP o CLI.
- Retiradas las ruedas antiguas de `sensor-noise-core` 0.3.0.

---

# Inglés como idioma por defecto

- **Cambio de comportamiento:** todo texto sin traducción está en inglés: errores, avisos, CLI, informes, registros y todo lo que expone MCP (descripciones, resúmenes, recursos y prompts). Quien comparase esos mensajes en español debe usar el `code` del error o actualizar la comparación.
- Los textos de la ventana que estaban fijos en español siguen ahora el idioma de la interfaz (diálogos de espera, avisos, consejos de WB y tono).
- Los mensajes que piden «calibrated mode» para ajustes de Fine Tuning dicen ahora `standard (Fine Tuning) mode`.

---

# Usabilidad de la ventana

- La ventana de espera solo se abre si la tarea dura más de 500 ms.
- La rueda del ratón desplaza el panel lateral y no cambia controles sin foco.
- Confirmación al cerrar con una exportación o un lote en curso.
- Menú `Archivo` con atajos y RAW recientes, arrastrar y soltar un RAW, y geometría de ventana recordada.

---

# Sidecar en la CLI, exportación MCP, formatos RAW y patrón Bayer

- **Cambio de comportamiento:** `develop` escribe siempre el sidecar (`<salida>.report.json`, o la ruta de `--report`).
- Una exportación pedida por MCP con la GUI abierta actualiza la interfaz como una manual.
- El diálogo de RAW admite también `.pef` y `.srw`.
- Un RAW sin patrón CFA visible se rechaza; ya no se supone `RGGB`.

---

# Tareas MCP, ruido en modo strict y errores de la CLI

- MCP responde `TASK_BUSY` al leer vista previa o carta en curso con la interfaz en cualquier idioma, y también sin GUI. Las tareas exponen un campo `kind`.
- **Cambio de comportamiento:** `develop --denoise` exige `--mode standard`; en `strict` el motor responde `CORRECTION_NOT_AUTHORIZED`.
- La CLI informa los errores de ficheros como JSON `IO_ERROR` (código de salida 2), sin traza de Python.

---

# Protección de datos y del servidor MCP local

- Ninguna exportación puede escribir sobre el RAW, el CAL, la receta o el DCP que usa, ni sobre un fichero con extensión de RAW.
- El servidor MCP HTTP rechaza peticiones con `Host` u `Origin` no locales y los `POST` que no sean `application/json`.
- Lotes: las capturas que comparten nombre (`IMG.dng`, `IMG.nef`) escriben salidas separadas con la extensión en el nombre. Antes, `overwrite` pisaba una con otra y `skip` omitía la segunda.

---

# Un CAL o un DCP

- La interfaz y MCP ya no mezclan un `.cal` con un DCP: al cargar uno se retira el otro, con aviso. Se mantienen juntos solo un `.cal` sin perfil incrustado y el DCP con el que se hizo.
- Un DCP cargado no se sustituye por el `.cal` encontrado junto al RAW si no le corresponde.
- No cambian las recetas, el `.cal`, la CLI ni `validate_calibration`.

---

# Un solo origen para la curva tonal

- El panel 3 (tono) tiene el desplegable **Tone source**: ninguna, curva del perfil (`.cal` / DCP), curva PCHIP de carta o ganancia escalar de carta. Se retiran la casilla **Apply DCP ToneCurve** del panel 2 y el desplegable **Model**.
- La curva del perfil se desactiva, con su motivo, cuando el origen de color no puede entregarla. Elegirla descarta el ajuste de carta y viceversa.
- No cambian las recetas, el `.cal`, CLI ni los parámetros MCP; `get_parameters` añade `tone_source` y `tone_sources`.

---

# Nuevos nombres de los modos

- El modo `strict (scientific)` pasa a mostrarse como **Calibrated (scientific)** y el que se mostraba como `calibrated`, como **Fine Tuning**. Solo cambia el rótulo: los valores `strict` / `standard` de CLI, MCP y recetas son los mismos.
- Se quita el rótulo **Fine Tuning** de los paneles 2 (balance de blancos) y 3 (tono).

---

# La reducción de ruido la decide el modo

- Se retira **Authorize CFA-NLM** y el parámetro `denoise_enabled`. En modo calibrated la reducción se aplica al revelar; en strict no se aplica. Intensidad 0 la anula. Las recetas antiguas siguen cargando: las que la tenían desactivada pasan a intensidad 0; las que la tenían activada en strict ya no la aplican.
- Panel de ruido más compacto: parámetros, sigmas y señal en dos columnas, con la etiqueta junto a la caja.

---

# Sin avisos de temporizador al arrancar (Windows)

- Los menús contextuales de las gráficas se crean al primer clic derecho (`DeferredMenuViewBox`). Antes, sus selectores agotaban durante el arranque los 16 temporizadores precisos que Windows da a cada proceso (`registerTimer: Failed to create a precise timer`).

---

# La exposición se exporta como se ve

- Se retira **Authorize gain** y el parámetro `exposure_authorized`. La exposición manual (ganancia lineal 2^EV) vale en modo strict y calibrated. Las recetas antiguas siguen cargando.

---

# Iconos de datos de cámara

- Cargar perfiles de lente, descargar datos de cámara y trabajar sin red son iconos junto a su selector.

---

# Panel Óptica reorganizado

- Objetivo arriba; pestañas **Aberration** y **Distortion** con origen propio; botón **Apply optics corrections**. Parámetros `tca_source` y `optics_apply`. La lupa de esquina se ha quitado.

---

# Geometría y viñeteado manuales

- **Lens source: Manual** con distorsión, centro, escala y viñeteado, deslizadores, cuadrícula y copia desde `.cal` o base (perfiles Adobe). MCP: `copy_manual_lens`.

---

# Aberración cromática manual

- Selector único: desactivada, del origen de la lente, automática o manual (sustituye al botón de LCA automática y a la casilla de TCA).
- Coeficientes de rojo y azul en píxeles, **Estimate from image** y lupa de esquina. MCP: `estimate_manual_lca`.

---

# Origen de la lente: Automático, .cal y base de datos

- Nuevo selector (`lens_source`); las fuentes y componentes que no sirven a la captura aparecen deshabilitados, con el motivo.
- «Apply lens correction» está desactivado por defecto: cargar un CAL o elegir un objetivo no corrige nada.
- Las recetas pasan a 1.3.0; una versión anterior no las lee. Las anteriores cargan como Automático.

---

# Origen del ruido: Automático, .cal, base de datos y manual

- Cargar un CAL ya no cambia el origen a «manifiesto»; con otra captura el ruido quedaba sin aplicar.
- Automático (GUI, lote, MCP) usa los datos de cámara ya descargados, sin conectar, y completa la ordenada `b` que el CAL no identifica. Desaparece la casilla «Perfiles de cámara».
- Las fuentes que no sirven a la captura aparecen deshabilitadas con el motivo (`noise_sources` en MCP).

---

# Lente medida del CAL

- La corrección de objetivo puede usar la lente que trae el CAL (`lens_calibration`, escrita por camera-calibrations): «Del CAL» en la GUI, `--lens-id cal` en CLI y `lens_id="cal"` en MCP, sin red. Tiene prioridad sobre el catálogo en lo que contiene, y solo se aplica si coinciden cámara, tamaño y focal.

---

# Selección de perfiles de ruido del catálogo (2026-12-24)

- Con varios perfiles candidatos se usa el de dominio compatible y tamaño más próximo; los duplicados con iguales coeficientes dejan de ser ambiguos. Los que discrepan siguen sin aplicarse.

---

# Escritura y estadísticas en paralelo (2026-12-23)

- Exportación un 30 a 35 % más rápida, en CPU y en GPU, con archivos y estadísticas idénticos.

---

# GPU en exportación y batch, fase 2 (2026-12-23)

- Motor de exportación CPU/GPU en GUI, batch, CLI (`--backend`) y MCP (`export_backend`, `execution.backend`): demosaico bilineal/Malvar, matriz y curvas en float32. No cambia las recetas.

---

# GPU en la previsualización, fase 1 (2026-12-23)

- Motor de previsualización seleccionable CPU/GPU (GUI y MCP); extra opcional `gpu` con CuPy y CUDA 12.1.
- La escritura temporal de la preview usa varios hilos en Windows.
- El reductor CFA-NLM en GPU deja de fallar al compilar cuando hay un CUDA Toolkit de sistema más nuevo que el driver.

---

# Aceleración en CPU, fase 0 (2026-12-23)

- Demosaicing bilineal y Malvar por tiles en hasta 8 hilos y curva de salida multihilo; mismos valores que antes.
- La preview reutiliza la RGB de cámara al mover controles; el batch inspecciona cada RAW una sola vez.
- Nuevo control de archivos en paralelo en el diálogo de lotes (`Auto` según RAM libre).
- Corregido: revelar con perfil a sRGB, Adobe RGB o ProPhoto fallaba con `DOMAIN_MISMATCH` porque la conversión de color se añadía dos veces.

---

# Fase 0 — Organización del repositorio e integración documental (2026-12-03)

- Promovido el paquete `scientific_raw_H00/` a la estructura raíz del proyecto (`docs/`, `tools/`, `README.md`, `ARCHITECTURE.md`, `AGENTS.md`, `CHANGELOG.md`).
- Integrado el contrato oficial del consumidor en `docs/contracts/calibration_json_consumer_contract.md` y la referencia técnica en `docs/analysis/calibration_json_technical_reference.md`.
- Ubicado el fixture primario `calibration_raw.json` en `tests/fixtures/manifests/calibration_raw.json` y verificada su auditoría con `tools/audit_manifest.py` (15/15 vectores, 24/24 parches, DCP embebido de 404 bytes verificado).
- Creados los esqueletos de directorios (`src/scientific_raw/`, `tests/`, `inventory/`, `schemas/`, `research/`, `third_party/`), `pyproject.toml`, `.gitignore`, `THIRD_PARTY_NOTICES.md` y los cuatro ADR iniciales en `docs/adr/` (`ADR-001` a `ADR-004`).

---

# H00 — Revisión documental 0.3.0 (2026-12-03)

Fuente nueva: `calibration_raw.json`. Se mantiene esquema del productor 1.0.0. Se integran DCP embebido, contexto explícito de evaluación, referencias por parche, geometría, recorte, vectores extendidos y campos de adquisición opcionales. Se preserva la arquitectura modular, roadmap y catálogo de algoritmos.

Actualizados README, AGENTS, ARCHITECTURE, auditoría, especificaciones RAW, DCP, integración de calibración, reconstrucción, pixel-shift, operadores y políticas de validación/precisión. Se amplía `tools/audit_manifest.py` y se actualiza `audit_results.json`, conservando el resultado histórico. Inventario de algoritmos y política de licencias permanecen sin cambios. No se cambia el formato del productor.

Verificado: 404 bytes DCP, hashes, etiquetas relevantes, 15 vectores float64, 24 referencias/mediciones y recortes por plano. Pendiente: RAW original y verificación física, mapas activos, modos de captura no nulos, esquema oficial. El DCP externo deja de ser requisito de contraste para este fixture.

---

# H00 — Revisión documental 0.2.0 (2026-12-03)

Fuentes: `camcal.calibration.json` (1.0.0) y `calibration_json_technical_reference.md`, aportados por el responsable de camera-calibrations. Se han integrado las doce aclaraciones y el cambio de arquitectura solicitado: JSON suficiente como entrada principal, DCP opcional y DCP-only como alternativa sin verificación de transferencia. No se ha revisado directamente el repositorio del productor ni sus enlaces locales. No se modifica el manifiesto ni su esquema.

## Documentos modificados

- `docs/specifications/raw_domain_specification.md`
- `docs/specifications/calibration_integration_specification.md`
- `docs/specifications/dcp_processing_specification.md`
- `docs/analysis/calibration_manifest_audit.md`
- `README.md`
- `ARCHITECTURE.md`
- `AGENTS.md`
- `docs/specifications/operator_specification.md`
- `docs/specifications/reconstruction_specification.md`
- `docs/specifications/pixel_shift_specification.md`
- `docs/policies/validation_strategy.md`
- `docs/policies/numerical_precision.md`

Se conservan sin cambios el inventario general de algoritmos, política de licencias, script de auditoría y resultado histórico; las nuevas comprobaciones de hashes se consignan en la auditoría revisada. Los archivos no modificados mantienen su revisión.

## Pendientes

- Esquema y contrato oficiales del productor; fixtures reales desiguales y otros modos de cámara.
- ROI, trimming efectivo, XYZ/Lab de referencia y datos completos de perfiles con mapas activos y contexto no identidad.
- DCP binario para prueba comparativa (no para ejecutar el JSON matricial), RAW, CGATS y validación física.
- Documentos de ejecución, procedencia y compatibilidad avanzada ya previstos en H00.
