# Exportación científica, formatos e informes de procedencia {#export_formats_provenance}

La exportación TIFF o JPEG no escribe una imagen auxiliar de máscara. El informe registra `invalid_fraction` y `invalid_mask_exported=false`; el TIFF incluye estos datos en su descripción. Se advierte si existen píxeles inválidos. La fracción no identifica sus posiciones; la máscara se mantiene durante el procesamiento. Véase [óptica](optica_ruido_y_ejecucion_por_tiles.md#lca).

## 1. Propósito y alcance {#panel_overview}

Este manual documenta la etapa final del pipeline (`10. Salida y Exportación`): la escritura de archivos TIFF/BigTIFF científicos o JPEG derivados para visualización, las políticas de cuantización y notificación de clipping, la generación del sidecar de metadatos `<nombre>.json` con huella SHA-256 canónica de receta y fuentes, y las reglas deterministas que prohíben dobles correcciones o cambios silenciosos de dominio.

Para la configuración de los espacios cromáticos de destino, consúltese [calibración JSON, DCP y color](calibracion_json_dcp_y_color.md); para las opciones de línea de comandos y herramientas MCP de exportación, véase [CLI, servidor MCP y base de conocimiento](cli_mcp_y_base_de_conocimiento.md).

## 2. Prerrequisitos e insumos {#prerequisites}

1. Contar con una imagen RAW Bayer `2×2` cargada y validada conforme al modo activo (`strict` o `standard`).
2. Para exportar `JPEG`, haber seleccionado en `Espacio de color:` un espacio RGB (`srgb`, `srgb_linear`, `adobe_rgb`, `adobe_rgb_linear`, `prophoto` o `prophoto_linear`), nunca `xyz_d50`.
3. Disponer de ruta de destino con permisos de escritura. En caso de exportar TIFF superiores a `3.5 GiB`, disponer de espacio en disco suficiente para BigTIFF automático.

En la GUI, los espacios RGB de salida requieren un JSON de calibración o un DCP. Si no se ha seleccionado ninguno, la exportación se detiene antes de pedir el destino y muestra una advertencia sin traza. Para exportar un TIFF sin calibración se puede seleccionar `XYZ D50`: en ese caso el resultado permanece en RGB de cámara sin calibrar, no en XYZ calibrado. La presencia de un archivo no garantiza que el perfil sea válido o compatible; el servicio sigue verificándolo.

## 3. Referencia de controles y parámetros {#ui_controls_reference}

### Sección `10. Salida y Exportación` {#export_section_controls}

| Control | Tipo y opciones | Valor por defecto | Regla y comportamiento |
|---|---|---|---|
| `Formato:` | `TIFF Científico (tiff)` / `JPEG Derivado (jpeg)` | `tiff` | Selecciona el escritor final y restringe dinámicamente las codificaciones de bits y espacios válidos |
| `Espacio de color:` | `XYZ D50 (Científico lineal)` (`xyz_d50`), `sRGB lineal` (`srgb_linear`), `sRGB (TRC display)` (`srgb`), `Adobe RGB lineal` (`adobe_rgb_linear`), `Adobe RGB (TRC)` (`adobe_rgb`), `ProPhoto lineal` (`prophoto_linear`), `ProPhoto (TRC)` (`prophoto`) | `xyz_d50` | En `xyz_d50`, exporta directamente desde `color.dcp_transform`; en los demás ejecuta `color.xyz_to_working_rgb` |
| `Codificación:` | Para TIFF: `float32 (sin clipping, recomendado)` (`float32`), `uint16 (cuantizado [0..1])` (`uint16`). Para JPEG: `uint8 (8 bits display)` (`uint8`) | `float32` (en TIFF) | Cambiar a `jpeg` fuerza `uint8` y desactiva temporalmente `xyz_d50`; volver a `tiff` restaura `float32`/`uint16` |
| `Calidad JPEG:` | Entero `1` a `100` | `95` | Habilitado únicamente cuando `Formato` es `jpeg`; se guarda sin submuestreo cromático (`subsampling=0`) |
| `Procesar y Exportar...` | Botón de ejecución | Habilitado tras cargar RAW | Comprueba compatibilidad `JPEG + xyz_d50`, solicita ruta de guardado, ejecuta el revelado completo en hilo secundario y escribe siempre el sidecar `<nombre>.json` junto a la imagen |

### Contrato de campos del sidecar de metadatos (`<nombre>.json`) {#processing_report_schema}

El sidecar es el archivo de metadatos que describe la imagen exportada y lleva su mismo nombre. Su contenido sigue el esquema `ProcessingReport`, igual en GUI, MCP, CLI y lote.

| Campo raíz | Significado |
|---|---|
| `recipe_sha256` | Hash SHA-256 canónico de la `ProcessingRecipe` completa (orden de claves estable) |
| `source_raw` | RAW de origen: `file_name` (sin ruta) y `sha256` |
| `mode` | Modo real de ejecución (`"strict"` o `"standard"`) |
| `status` | Estado final (`"success"` o `"failed"`) |
| `steps` | Lista ordenada de pasos ejecutados con `step_id`, `operator_id`, `version`, `input_domain`, `output_domain`, `shape`, `dtype`, `duration_ms`, `resolved_params`, `diagnostics`, `warnings`, `invalid_fraction` y `applied_correction_id` |
| `applied_corrections` | Tupla de correcciones aplicadas una sola vez (`apply_once=True`) |
| `manifest_sha256` / `profile_sha256` | Hashes SHA-256 del manifiesto JSON y del perfil DCP cuando existen |
| `warnings` | Advertencias emitidas por los operadores o políticas durante la ejecución |
| `chart_calibration` | Bloque con evidencia y metadatos verificados si se aplicó WB o ajuste tonal de carta |
| `recipe_transfer` | Autorización explícita vinculada por SHA-256 si la receta se transfirió a otra captura |
| `capture` | Metadatos de captura, en toda exportación: `camera_make`, `camera_model`, `lens_model`, `focal_length_mm`, `focal_length_35mm`, `aperture_f_number`, `exposure_time_s`, `iso`, `focus_distance_m`, `timestamp_local`, `utc_offset`, `timestamp_utc` y `sources` (origen de cada campo). Lo que el RAW no declara queda en `null`; véase [fecha y hora de captura](#capture_time) |
| `radiometry` | *(GUI, MCP, CLI y lote)* `ev100`, `is_radiometrically_linear`, `camera_neutral_effective`, `raw_saturated_fraction`, fracciones `< 0`/`> 1` y `channel_stats` (`min`, `max`, `p01`, `p99` calculados por bloques acotados y afinamiento de cuantiles por histograma sin copiar todo el búfer a `float64`, sujetos a `MemoryBudget` y cancelación) |
| `artifacts` | *(GUI, MCP, CLI y lote)* Rutas relativas al sidecar, `sha256`, `dimensions`, `icc_profile` y recorte para `master` y `proxy` (`coordinate_mapping`: `pixel_exact_1to1` o `scaled`) |
| `proxy_steps` | *(Opcional / salida dual)* Tupla ordenada de `StepExecutionRecord` ejecutados en la rama proxy (`proxy_downsample`, `proxy_srgb`, `proxy_export`) con sus dominios, formas, parámetros resueltos, tiempos y diagnósticos |

### Fecha y hora de captura {#capture_time}

Son los datos que escribe la cámara en el RAW, no las fechas del archivo en disco. Para ordenar secuencias:

- `timestamp_local`: reloj de la cámara, sin zona. Los decimales solo aparecen si la cámara graba fracciones de segundo (`SubSecTimeOriginal`); sin ellos, dos tomas de una ráfaga pueden compartir hora.
- `utc_offset` y `timestamp_utc`: solo cuando el RAW declara el desfase. Sin él quedan en `null`; la hora local nunca se presenta como UTC.
- `sources`: `tiff_exif`, `rawpy_libraw`, `embedded_jpeg_exif` (miniatura JPEG, usada cuando el contenedor no es TIFF, como RAF o CR3) o `unknown`.

Para comprobar que varias tomas comparten condiciones, comparar `camera_model`, `lens_model`, `focal_length_mm`, `aperture_f_number`, `exposure_time_s` e `iso`. Coincidir en estos campos no demuestra que la iluminación fuera la misma.

### Orientación de la salida {#output_orientation}

El revelado (GUI, CLI, lotes y MCP) construye el TIFF, el JPEG y el proxy ya girados según la orientación de captura más los giros del usuario (`rotate_quarter_turns` en sesión y receta, `--rotate 90|180|270` en la CLI `develop`), sin etiqueta EXIF de orientación pendiente. Es un giro de 90° o 180° (o reflejo), sin interpolación: paso `geometry.framing` del informe, después del enfoque y antes del reescalado, por lo que ancho, alto y `dimensions` se refieren a la imagen derecha. Las tomas sin giro no añaden el paso. No hay una opción para exportar en orientación de sensor. En lote, el giro de la receta se suma a la orientación de cada toma; la auditoría indica `capture_orientation` por archivo y avisa si difieren. No hay giro a otros ángulos.

El recorte (`8. Recortar y girar`, parámetros `crop_*` o `develop --crop X,Y,ANCHO,ALTO` en píxeles de sensor) se aplica sobre el sensor, antes de girar, y no interpola. Es un conjunto de coordenadas de **una** imagen: con una receta se aplica a la captura sobre la que se dibujó. Para otra hace falta pedirlo (casilla al cargar la receta, `apply_crop` en MCP; en lote `Aplicar el recorte de la receta a otras capturas del mismo tamaño de sensor`, `--apply-crop-to-others` o `policy.apply_crop_to_other_captures`) y el sensor debe tener el mismo tamaño; si no, se omite con el aviso `CROP_OMITTED_OTHER_CAPTURE` o `CROP_OMITTED_OTHER_SENSOR_SIZE`. Los giros sí se transfieren siempre.

## 4. Flujo operativo paso a paso {#operational_workflow}

1. **Verificación previa de formato y espacio cromático:** comprobar que `Formato` y `Espacio de color` sean compatibles (la GUI advierte y bloquea `JPEG + xyz_d50`; el servicio y la CLI también rechazan esta combinación).
2. **Construcción declarativa y validación atómica (`RecipeExecutor`):**
   - Antes de procesar píxeles, el ejecutor construye la receta ordenada (`linearize -> subtract_black -> normalize -> demosaic -> [color.dcp_transform] -> [tone.chart_curve | tone.exposure_gain] -> [color.xyz_to_working_rgb] -> export`).
   - Si existe evidencia de carta activa (`chart_wb_evidence` o `chart_tone_evidence`), el servicio recalcula el hash canónico de los datos sensibles antes de incorporarlos al grafo para impedir alteraciones no autorizadas entre medición y revelado.
   - Si `mode == "strict"` y existe candidato de carta activo o resolución de calibración incompatible (`binding_status == "incompatible"`), aborta antes de ejecutar con `[CORRECTION_NOT_AUTHORIZED]`.
   - `validate_and_plan` comprueba secuencialmente todos los contratos de entrada/salida y la regla `apply_once` simulando toda la cadena antes de tocar datos reales.
3. **Ejecución del exportador científico TIFF (`export_scientific_tiff`):**
   - **Comprobación de finitud:** rechaza explícitamente (`INVALID_NUMERICAL_DOMAIN`) cualquier muestra `NaN` o `Inf` (incluido el desbordamiento al convertir `float64 -> float32`) antes de escribir el archivo, evitando sustituciones silenciosas por `0` o `65535`, y registra `non_finite_fraction: 0.0` en metadatos.
   - **En `float32`:** convierte sin recorte (`copy=False`) y recorre bloques de 512 filas para medir exactamente las fracciones de muestras `< 0.0` (`out_of_range_below_zero_fraction`) y `> 1.0` (`out_of_range_above_one_fraction`) con `clipped_low_fraction = 0.0` y `clipped_high_fraction = 0.0`.
   - **En `uint16`:** multiplica por `65535.0` por bloques de 512 filas, mide tanto fracciones fuera de `[0, 1]` como fracciones realmente recortadas al cuantizar y redondea con `np.rint` antes de restringir a `[0, 65535]`.
   - Determina automáticamente `bigtiff=True` si `out_arr.nbytes >= 3.5 GiB` (`3.5 * 1024^3 bytes`).
   - Embebe metadatos JSON en la etiqueta TIFF `ImageDescription` declarando dominio, disposición, canales, estado de balance de blancos, codificación, escala `uint16`, métricas de fuera de rango/clipping, `non_finite_fraction`, `icc_profile` y lista `applied_operations`, y embebe el [perfil ICC](#icc_profiles) del espacio en que están los datos.
   - Escribe de forma atómica mediante un archivo temporal en el mismo directorio (`fsync` + `os.replace`), de modo que un fallo de escritura no deje un TIFF truncado ni sobrescriba uno previo.
4. **Ejecución del exportador derivado JPEG (`export_derived_jpeg`):**
   - Exige búfer RGB de 3 canales `(H, W, 3)` y `quality` en `[1..100]`, y rechaza explícitamente muestras no finitas (`NaN`/`Inf`) con `INVALID_NUMERICAL_DOMAIN` antes de cuantizar o escribir en disco.
   - Calcula fracciones `< 0.0` y `> 1.0` previas, cuantiza `arr * 255.0` con `np.rint` y recorte `[0, 255]` a `uint8`, y guarda de forma atómica (temporal en el mismo directorio + `os.replace`) mediante `Pillow` con `subsampling=0`, con su [perfil ICC](#icc_profiles) embebido, registrando `derived_display_export: true`, `non_finite_fraction: 0.0` e `icc_profile`.
5. **Escritura del sidecar `<nombre>.json`:** siempre en la GUI y en la CLI `develop`; serializa el `ProcessingReport` completo con sangría de 2 espacios y lo escribe atómicamente. Un sidecar anterior con el mismo nombre se sobrescribe (también si dos exportaciones solo difieren en la extensión; `artifacts.master` indica a qué imagen corresponde).
6. **Protección de las entradas** *(GUI, MCP, CLI y lote)*: el máster, el proxy y el informe se rechazan con `INVALID_PARAMETER`, antes de revelar, si apuntan al RAW, al `.cal`, a la receta o al DCP del revelado (también a través de un enlace), si dos salidas comparten ruta o si la salida tiene extensión de RAW (`.dng`, `.nef`, `.cr2`, `.cr3`, `.arw`, `.raf`, `.orf`, `.rw2`, `.pef`, `.srw`, `.3fr`, `.fff`, `.iiq`), de modo que tampoco se escribe sobre otra captura.

## 5. Resultados y visualizaciones {#outputs_and_visualizations}

### Perfil ICC embebido {#icc_profiles}

Todo archivo exportado en un espacio estándar lleva su perfil ICC dentro (etiqueta TIFF 34675 o
segmento ICC del JPEG), para que otras aplicaciones lo interpreten. No hay control para
desactivarlo. Vale para la GUI, la CLI, MCP y los lotes, incluido el proxy JPEG.

| `Espacio de color:` | Perfil embebido (matriz y curva) |
|---|---|
| `xyz_d50` con calibración | CIE XYZ D50 lineal |
| `srgb` / `srgb_linear` | sRGB (IEC 61966-2-1) / primarios sRGB lineales |
| `adobe_rgb` / `adobe_rgb_linear` | Compatible con Adobe RGB (1998), gamma 563/256 / lineal |
| `prophoto` / `prophoto_linear` | ProPhoto RGB (ROMM), gamma 1,8 con tramo lineal / lineal |

Los perfiles son ICC v2 generados por scientific-raw con las mismas matrices y curvas que
producen los píxeles (`color/icc.py`); no se redistribuyen perfiles de terceros. El informe
registra `icc_profile` en el diagnóstico del paso de exportación y en `artifacts.master` y
`artifacts.proxy`: `embedded`, `name`, `color_space`, `transfer` y `sha256`; si no se embebe,
`embedded: false` y `reason`:

- `NOT_A_STANDARD_COLOR_SPACE`: RGB de cámara sin calibrar o datos CFA. Declarar un espacio
  estándar sería falso, así que un visor los mostrará mal.
- `NONSTANDARD_UINT16_SCALE`: TIFF `uint16` escrito por la API con una escala distinta de
  `65535`.

Las PNG para pantalla (vista previa, HFP y lupa por MCP, y la imagen del análisis de detalle)
llevan el perfil sRGB; la vista previa sin calibración no, porque es RGB de cámara.

Los archivos exportados antes de este cambio no llevan perfil: hay que volver a exportarlos.

Un perfil matriz/curva no conserva en todas las aplicaciones los valores `< 0` o `> 1` de un
TIFF `float32`: el archivo los guarda, pero el programa que convierta de color puede
recortarlos. **Verificado:** colorimetría de cada perfil contra el pipeline, en coma flotante y
con littleCMS, con datos sintéticos. **Pendiente:** apertura en Photoshop, GIMP, visores de
Windows u otras aplicaciones con RAW reales.

### Metadatos embebidos y trazabilidad en disco {#embedded_and_disk_outputs}

- **Archivo TIFF:** conserva 3 canales (`photometric="rgb"`) o un canal (`photometric="minisblack"`) con etiqueta `ImageDescription` JSON completa. En `float32`, preserva íntegramente los valores negativos y `> 1.0` generados en el pipeline lineal sin pérdida por cuantización entera.
- **Archivo JPEG:** marcado explícitamente en metadatos de retorno como artefacto derivado de visualización (`derived_display_export=True`, codificación `uint8`, `subsampling=0`), no apto como salida radiométrica primaria.
- **Sidecar `<nombre>.json`:** permite auditar posteriormente qué archivo RAW exacto (`sha256`), qué calibración (`manifest_sha256`, `profile_sha256`), qué operadores y versiones, qué tiempo por etapa (`duration_ms`) y qué parámetros efectivos produjeron la imagen.
- **Consola científica en GUI:** al concluir la exportación, escribe una línea por paso en `Registro de ejecución` indicando operador, versión, transición de dominio, parámetros resueltos y `dtype`, y envía a `Advertencias científicas` los avisos del informe.

## 6. Criterios de decisión e interpretación {#decision_criteria}

1. **Elección de formato y codificación primaria:** utilizar `TIFF` + `float32` + `xyz_d50` (valores por defecto) siempre que el resultado sea un producto científico intermedio o final sujeto a inspección colorimétrica o metrología posterior. Reservar `uint16` para compatibilidad con herramientas que no leen TIFF flotante (verificando `clipped_*` en el informe) y `JPEG` exclusivamente para entrega visual derivada.
2. **Interpretación de `out_of_range_*` vs `clipped_*`:** en `TIFF float32`, un valor positivo en `out_of_range_below_zero_fraction` confirma que existieron muestras negativas reales (por ejemplo colores fuera de gamut o ruido bajo negro) y que **fueron preservadas** (`clipped_low_fraction == 0.0`). En `uint16` o `JPEG`, cualquier fracción positiva en `clipped_low_fraction` o `clipped_high_fraction` cuantifica el porcentaje exacto de muestras truncadas permanentemente por el formato.
3. **Diferencia frente a revelado sin perfil (`none`):** si no se cargó manifiesto JSON ni DCP, el pipeline omite `color.dcp_transform` y `color.xyz_to_working_rgb`, exportando directamente el mosaico reconstruido en `linear_camera_rgb` (solo válido en `TIFF`; la exportación `JPEG` sin calibración queda bloqueada o limitada al dominio RGB resultante si se solicita espacio compatible).

## 7. Errores frecuentes y resolución {#troubleshooting}

| Síntoma o error | Causa probable | Solución |
|---|---|---|
| Diálogo `Espacio incompatible: JPEG requiere un espacio RGB, no XYZ D50` | Se seleccionó `Formato = JPEG` manteniendo `Espacio de color = xyz_d50` | Elegir `srgb`, `adobe_rgb`, `prophoto` o sus variantes lineales antes de pulsar `Procesar y Exportar...` |
| Error `[CORRECTION_NOT_AUTHORIZED] Chart adjustment requires mode='standard'` | Se exportó en modo `strict` existiendo `chart_neutral`, `chart_tone_nodes` o `chart_exposure_gain` activos en sesión | Pulsar `Reset WB` / `Reset Tonal` en las secciones `2` y `3` para volver a calibración pura, o cambiar a `standard` |
| Error `[PROFILE_HASH_MISMATCH]` o discrepancia en evidencia de carta al exportar | Los datos en memoria de `chart_wb_evidence` o `chart_tone_evidence` no coinciden con el SHA-256 calculado al diagnosticar | Repetir `Medir CFA` y la estimación correspondiente para regenerar la evidencia íntegra |
| Archivo TIFF de salida muy grande no abre en visores básicos antiguos | La imagen superó `3.5 GiB` y activó automáticamente `BigTIFF`, o se guardó en `float32` | Verificar soporte de `float32` / `BigTIFF` en el visor destino, o exportar una copia de revisión en `uint16` / `JPEG` |

## 8. Automatización, alcance y limitaciones {#automation_and_limitations}

### Automatización disponible {#automation_scope}

- **CLI:** `scientific-raw develop <raw> --output <ruta> [--manifest ... --profile ... --demosaicing ... --encoding float32|uint16 --precision float64|float32 --wb evaluator|measured|camera --color-space ... --mode strict|standard --report <report.json>]`. El informe se imprime por la salida estándar y se guarda siempre: en `<salida>.json` (la salida sin su extensión de imagen) o en la ruta de `--report`. Con otra carpeta, `artifacts.master.relative_path` se calcula respecto a ella.
- **MCP:** `develop_and_export(output_path=..., report_path=..., save_report_json=...)` ejecuta la cadena completa y devuelve rutas, calibración e informe completo en JSON. El sidecar se escribe salvo que la llamada pida `save_report_json=false`; `export_report_json` de `update_parameters` se acepta por compatibilidad y no tiene efecto. Con `report_path` en otra carpeta, `artifacts.master.relative_path` se calcula respecto a ella. Con la GUI abierta, al terminar se actualizan los pasos, avisos, diagnóstico de ruido y estado igual que tras una exportación manual.

### Comportamiento verificado, elementos pendientes y limitaciones {#verified_and_limits}

- **Comportamiento verificado:** exportación atómica (temporal + `os.replace`) de TIFF `float32` sin clipping y `uint16` cuantizada por bloques, BigTIFF automático a partir de `3.5 GiB`, JPEG `uint8` `subsampling=0` con métricas explícitas de recorte, sidecars `<nombre>.json` atómicos, hashes canónicos SHA-256 de receta y comprobación atómica previa `validate_and_plan` con prevención de dobles correcciones (`apply_once`).
- **Pendientes y limitaciones conocidas:**
  - **Ruido CFA:** GUI y MCP transmiten las opciones de ruido al revelado. La pestaña Ruido permite ensayar los parches neutrales antes de exportar; el informe registra fuente, decisiones, parámetros y backend. En la exportación GUI, el botón de cancelación sigue restringido a exportaciones con ruido activo; en el servicio y en lotes (`CancellationToken`), la cancelación cooperativa se comprueba al inicio, entre pasos de `RecipeExecutor`, en tiles/bloques paralelos de demosaicing (`bilinear`/`malvar2004`), color, cuantización y exportación sin dejar salidas parciales. La vista previa no muestra el denoising. El manifiesto debe pertenecer al mismo RAW por SHA-256.
  - **CLI limitado a TIFF:** la bandera `--encoding` del subcomando CLI actual `scientific-raw develop` admite únicamente `float32` y `uint16` (la exportación a formato `JPEG` está expuesta en GUI, MCP, CLI `batch` y API `develop_raw_service`).
  - **Metadatos de RAF y CR3:** la lectura desde la miniatura JPEG solo está probada con datos sintéticos; falta comprobarla con archivos reales. Una miniatura sin EXIF (posible en CR3) deja cámara, modelo y desfase en `null`.
  - **Restricción de origen:** solo admite entrada RAW Bayer `2×2` en el servicio unificado actual.

## 9. Procesamiento por lotes (Batch), salida dual y reescalado lineal {#batch_processing}

### Flujo por lotes y salida dual (`TIFF` + `Proxy JPEG`) {#batch_dual_output}

1. **Especificación declarativa (`BatchJobSpec`):** define `recipe_path` (`.recipe`), `input` (`directory`, `recursive`, `extensions`), `output` (`directory`, `format`, `color_space`, `encoding`, `jpeg_quality`, `collision_policy`: `skip` | `overwrite` | `suffix`), `resample` (`enabled`, `mode`: `factor` | `max_edge`, `value`, `method`: `area` | `lanczos3` | `bilinear`), `proxy` (`enabled`, `subfolder`, `resolution_mode`: `match_1to1` | `max_edge` | `factor`, `jpeg_quality`, `embed_basic_exif`), `policy` (`accept_capture_deviations`, `on_mismatch`, `manifest_noise_policy`) y `execution` (`max_workers`, de 1 a 16, más `memory_budget_mb` opcional repartido equitativamente entre archivos concurrentes).
2. **Pre-auditoría (`audit_batch`) y fijación de receta:** `load_and_validate_batch_recipe` lee y verifica la receta `.recipe` (y sus recursos CAL/DCP embebidos) una sola vez al inicio, fijando su `payload_sha256` (garantía de integridad frente a corrupción, no de autenticidad criptográfica ante edición intencional y recálculo del hash) y reutilizando en memoria el `ResolvedBatchRecipe` resultante en cada imagen del lote sin releer el archivo ni mezclar cambios en disco a mitad de lote. La pre-auditoría inspecciona las cabeceras sin materializar píxeles (`raw_image_visible`), aísla fallos de inspección o metadatos por archivo registrándolos con `audit_status="error"` sin abortar el resto de la auditoría, y clasifica cada RAW respecto al `source_capture`, modelo de cámara y política de ruido `MANIFEST` (`reject` | `fallback_auto` | `disable`); cuando el `BatchAuditReport` generado se pasa a `run_batch` / `BatchJobManager` (también reutilizado automáticamente entre `audit_batch_job` y `start_batch_job` en MCP para la misma carpeta), `run_batch` reutiliza cada inspección cacheada mientras coincidan tamaño y `mtime_ns` en disco, evitando recalcular múltiples SHA-256 por captura. Con una receta sin CAL, otra cámara se omite o aborta (`CAMERA_MISMATCH`) con cualquier política, y el informe no lleva `manifest_sha256`. En ejecución individual (`develop_raw_service`/`develop_frame_service`/`validate_calibration_service`), el paquete `.recipe` también se carga y verifica una única vez mediante `LoadedRecipe`.
3. **Reescalado lineal (`transform.downsample`):** operador post-demosaicing en `float64` de referencia (filtros `area`, `lanczos3`, `bilinear`), sin upscaling y con propagación conservadora de máscaras `invalid`, `saturated` y `near_saturated`.
   Reduce el máster (TIFF o JPEG) después del demosaicing, el recorte y el giro. Verificado en el flujo completo con datos sintéticos y con una captura Nikon D90 (factor 0,5, filtro `area`); los filtros `lanczos3` y `bilinear` solo se prueban sobre el operador.
4. **Decodificación única con salida dual (*single-decode, dual-output*):** tanto `resample_options` como `proxy_options` exigen un diccionario válido y toman por defecto `enabled=False` con validación booleana estricta de `enabled` y de claves permitidas antes de ejecutar el pipeline. Cuando se habilita `proxy` (`enabled=True`) junto a un máster `TIFF` calibrado, el servicio decodifica y revela una sola vez hasta `XYZ D50`, exporta el máster `TIFF` y bifurca en memoria mediante pasos finales ejecutados una sola vez (`OperatorResult.resolved_params` sin doble planificación) y con comprobación cooperativa de cancelación antes y después de cada paso hacia `color.xyz_to_working_rgb` (`srgb` con TRC) y `export.jpeg` con etiquetas EXIF básicas (`Make`, `Model`, `LensModel`, `FocalLength`, `FNumber`, `ExposureTime`, `ISOSpeedRatings`, `DateTimeOriginal` en hora de la cámara y, si constan, `OffsetTimeOriginal` y `SubSecTimeOriginal`).
5. **Artefactos y portabilidad:** escribe `<stem>.json` por cada imagen de forma atómica al finalizarla, con rutas relativas en `artifacts`, y actualiza `batch_manifest.json` de forma incremental en la carpeta de salida. Tanto en GUI como en MCP (`start_batch_job`), los archivos temporales de trabajo (p. ej. memmaps de Malvar) utilizan `ScratchSession.directory` (y si el directorio temporal configurado y el predeterminado resultan inaccesibles, se notifica explícitamente al usuario/agente antes de recurrir a la carpeta de salida). Con varios archivos en paralelo (`max_workers > 1`), las rutas de salida se reservan de forma exclusiva bajo bloqueo (normalizadas por sistema de ficheros) antes de revelar: `suffix` asigna sufijos distintos sin colisión entre RAW con el mismo nombre base, y `skip` solo omite una captura si existen todos sus artefactos esperados (máster, proxy JPEG cuando está activado y `<stem>.json`). Con `skip` u `overwrite`, las capturas de una misma carpeta que comparten nombre (p. ej. `IMG.dng` e `IMG.nef`) añaden su extensión a todas sus salidas (`IMG_dng`, `IMG_nef`): la auditoría lo advierte y cada entrada del manifiesto lleva `OUTPUT_NAME_SHARED_RENAMED`. Si más tarde se añade a la carpeta otra extensión de un nombre ya procesado, esa captura se vuelve a revelar con el nombre ampliado; las salidas anteriores no se tocan. Si una interrupción previa dejó salidas huérfanas o incompletas sin su sidecar JSON, la captura se regenera y reemplaza atómicamente bajo `skip`. En la GUI (`Herramientas -> Procesamiento por lotes...` o botón `Procesamiento por lotes...` en Sección `10`), la ejecución corre en segundo plano (`BatchJobManager`) sin bloquear la apertura ni previsualización de imágenes individuales en el visor.

### Archivos en paralelo {#batch_parallel}

El control **Archivos en paralelo** del diálogo de lotes admite `Auto` (valor inicial) o de 1 a 8. `Auto` mira la RAM libre y el tamaño del primer RAW, reserva unos 160 bytes por píxel y archivo, y no pasa de 4 ni de la mitad de los hilos de la CPU; si no puede leer el primer RAW o la RAM, usa 1. El número resuelto es el que se guarda al exportar el trabajo en JSON. CLI (`--workers`, 1 por defecto) y MCP (`execution.max_workers` en `start_batch_job`) reciben un número explícito. Con varios archivos a la vez, los hilos de cálculo se reparten entre ellos.

La estimación de memoria procede de un revelado con proxy de un RAW de 24 MP; no se ha medido con reducción de ruido, LCA, otros demosaicers ni sensores mayores. Un número manual alto puede agotar la memoria.

### Alcance verificado y límites del modo batch {#batch_limits}

- **Verificado en pruebas sintéticas:** validación estricta de `BatchJobSpec`, precisión `float64` de `transform.downsample` y propagación de máscaras, salida dual con EXIF en proxy `JPEG`, transferencia autorizada por cámara (`RecipeCaptureAuthorization`), políticas de colisión y cancelación cooperativa entre pasos y tiles (clasificando como `cancelled` sin dejar archivos parciales).
- **Pendiente / limitaciones:** falta validación con lotes reales de cámaras en disco; la transferencia de una receta a otra captura no demuestra equivalencia física de iluminación ni de unidad. Por defecto, el modo por lotes parte de `accept_capture_deviations=True`, `on_mismatch="authorize_same_camera"` y `manifest_noise_policy="disable"` (desactivando el denoising de manifiesto en otras tomas hasta definir una política validada de extrapolación del ruido).

## Exportación en GPU o CPU {#export_engine}

La exportación de una imagen y los lotes usan el
[dispositivo de cálculo](espacio_de_trabajo_y_previsualizacion.md#compute_device) elegido en
`Opciones`. En un trabajo batch, `execution.backend` admite `auto` (inicial: la preferencia
del equipo), `cpu` o `gpu`; por CLI, `develop --backend` y `batch --backend` admiten los
mismos valores. No forma parte de la receta ni de su hash; las recetas antiguas que
guardaban el motor de ruido se leen ignorándolo.

Con GPU se reduce el ruido CFA, se corrigen la aberración cromática y el objetivo, y se demosaica con Menon,
DCB, MLRI, ARI, VNG4, DLMMSE o AHD con cualquier precisión; el demosaico bilineal o Malvar, la matriz de
color y la conversión al espacio de trabajo con su curva solo con float32. Como la reducción
de ruido exige float64, con ella activa esos últimos pasos se calculan en CPU. El resto
(decodificación, normalización, ajustes de carta, estadísticas y escritura
TIFF/JPEG) sigue en CPU. Los pasos calculados en GPU lo registran en el informe
(`diagnostics.backend`); el ruido añade el aviso `NOISE_GPU_FLOAT32_SYNTHETIC_VALIDATION_ONLY`.
Con float32, superpíxel se demosaica en CPU y el informe lo avisa con
`GPU_NOT_IMPLEMENTED_RAN_ON_CPU`.

Menon, DCB, MLRI, ARI y VNG4 ejecutan en GPU el mismo código que en CPU, por bloques con
solape. **Verificado** en una RTX 3060 Laptop con un NEF de 24 MP sin perfil, en float64 y
float32: resultado idéntico en Menon, DCB y VNG4, y diferencia máxima de 3e-8 en MLRI y ARI.
El paso de demosaico baja de 8–73 s a 1,1–3,5 s.

DLMMSE mide primero, con la imagen entera, la varianza de ruido automática y la usa en todos
los bloques. Con el mismo NEF el paso baja de 12 s a 2,5 s, con una diferencia máxima de 8e-9.

AHD (versión 1.0.1) baja de 30–36 s a 1,9–3,6 s, sin diferencia con la CPU. La 1.0.1 trata como
empate los conteos de homogeneidad iguales, por lo que no coincide exactamente con TIFF
exportados con la 1.0.0: en el NEF de prueba cambia el 0,9 % de los píxeles en más de 0,001
(valores lineales de 0 a 1), con un máximo de 0,03.

El enfoque calcula en GPU los filtros, las medianas del ruido y la ganancia, y aplica la ganancia
en CPU. Con el mismo NEF el paso baja de 2,8 s a 1,2–1,5 s, con una diferencia máxima de 5e-7.
La tabla de ruido interpola por claridad: si salta mucho entre claridades casi iguales, el
redondeo float32 se amplifica (hasta 1e-4 en una imagen sintética mitad lisa, mitad ruido).

La corrección de objetivo usa en GPU las mismas ecuaciones de `optics_core` y el mismo
remuestreo cúbico. **Verificado** con el mismo NEF y una distorsión manual: el paso baja de
12,9 s a 1,5–1,8 s, sin diferencia en float64 y con 9e-8 como máximo en float32. **Pendiente:**
perfiles reales de catálogo y CAL sobre GPU.

**Verificado** en una RTX 3060 Laptop con un NEF de 24 MP y perfil: diferencia máxima de 1,3e-6 en el resultado float32, 1 código en TIFF uint16 y 4 niveles en menos del 0,01 % de las muestras del JPEG; máscaras idénticas. **Pendiente:** otras GPU, sensores mayores, memoria insuficiente real y lotes largos.

## Evidencia del proceso

La ventana registra una ejecución por sesión: mensajes de consola, advertencias, parámetros cambiados, tareas supervisadas y ficheros leídos y escritos. **Archivo → Exportar evidencia del proceso…** crea un paquete RO-Crate con el registro OpenTelemetry en JSON Lines, las imágenes exportadas, un PDF y un sello que conviene guardar fuera del paquete. Al cerrar la ventana, si la ejecución tuvo ficheros, el paquete se guarda también en `%LOCALAPPDATA%/MetronLab/RawMachine/evidence/packages`.

Limitaciones: la CLI, el modo sin interfaz y los lotes no generan paquetes propios, y no hay herramienta MCP para exportar la evidencia.
