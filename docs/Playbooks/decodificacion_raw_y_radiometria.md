# Decodificación RAW y radiometría lineal {#raw_decoding_radiometry}

## 1. Propósito y alcance {#panel_overview}

Este documento detalla la fase inicial del pipeline científico de Scientific RAW: la inspección de metadatos y estructura CFA sin revelado comercial, la linealización explícita mediante tabla LUT cuando procede, la sustracción de negro por plano o espacialmente variable y la normalización por plano CFA según la convención de Adobe DNG 1.7.1.0 conservando valores negativos y superiores a la unidad sin recorte silencioso.

Para conocer cómo el perfil JSON/DCP consume el dominio normalizado resultante, consúltese el manual de [calibración JSON, DCP y color](calibracion_json_dcp_y_color.md); para las transformaciones espaciales posteriores sobre el mosaico Bayer, consúltese [demosaicing y reconstrucción](demosaicing_y_reconstruccion.md).

## 2. Prerrequisitos e insumos {#prerequisites}

1. Archivo RAW de cámara o DNG legible mediante `rawpy` / LibRaw sin invocar `postprocess()`.
2. Para ejecutar el pipeline completo de revelado y exportación (`develop_raw_service` desde GUI, CLI o MCP), la captura debe poseer disposición Bayer `2×2` con los cuatro planos completos (`R`, `G1`, `G2`, `B`). Los sensores X-Trans o monocromos pueden inspeccionarse mediante la utilidad de inspección, pero están bloqueados en el flujo completo de revelado Bayer.
3. Los niveles de negro (`black_level_per_channel`) y saturación (`white_level` o `camera_white_level_per_channel`) deben proporcionar denominadores efectivos estrictamente positivos en todos los planos (`W_c - b_max(c) > 0`).

## 3. Referencia de controles y parámetros {#ui_controls_reference}

### Parámetros de entrada y modo en la sección `1. Entrada y Calibración` {#input_controls}

| Control / campo | Ubicación en GUI / CLI | Valores posibles y valor por defecto | Efecto sobre decodificación y radiometría |
|---|---|---|---|
| `Cargar RAW...` | Sección `1. Entrada y Calibración` (o argumento posicional en CLI) | Ruta a RAW/DNG legible por LibRaw; el diálogo lista las mismas extensiones que el lote (`.dng`, `.nef`, `.cr2`, `.cr3`, `.arw`, `.raf`, `.orf`, `.rw2`, `.pef`, `.srw`) y «All files» | Ejecuta inspección de cabecera (`inspect`) extrayendo geometría, patrón CFA 2×2 y niveles sin materializar `raw_image_visible` hasta la decodificación |
| `Modo:` | Desplegable en `1. Entrada y Calibración` (`--mode` en CLI) | `strict (científico)` (por defecto) / `calibrated` (valor interno y CLI: `standard`) | Regula la autorización de correcciones y el rechazo ante incompatibilidades; no altera las ecuaciones base de sustracción y normalización |
| `Inspección RAW` / `scientific-raw inspect` | Botón de inspección y salida JSON en CLI | Solo lectura (`raw_path`) | Reporta SHA-256 del archivo, versiones `rawpy`/`LibRaw`, tipo de mosaico (`layout`), `color_desc`, geometría visible y completa, y niveles por plano |

### Operadores y parámetros del núcleo radiométrico {#radiometry_operators}

| Operador | Dominio de entrada → salida | Parámetros admitidos | Regla clave |
|---|---|---|---|
| `raw.linearize_table` (`v1.0.0`) | `decoded_cfa_dn` → `linear_cfa_dn` | `lut` (vector 1D finito), `already_linear` (`bool`) | Requiere tabla `lut` explícita o `already_linear=True` explícito; rechaza DN enteros negativos para evitar indexación circular de Python |
| `raw.subtract_black` (`v1.0.0`) | `decoded_cfa_dn` o `linear_cfa_dn` → `black_corrected_cfa_dn` | `visible_pattern`, `black_per_plane`, `white_per_plane`, `delta_h`, `delta_v`, `phase_offset`, `target_dtype` | Sustrae negro por plano y deltas espaciales H/V; construye máscara de saturación previa `DN >= W_c` y máscara `negative` (`< 0.0`) sin recortar |
| `raw.normalize_per_plane` (`v1.0.0`) | `black_corrected_cfa_dn` → `normalized_linear_cfa` | `visible_pattern`, `white_per_plane`, `b_max_per_plane`, `phase_offset`, `target_dtype` | Divide cada plano por `D_c = W_c - b_max(c)` sin clipping; emite el identificador canónico de dominio normalizado |

## 4. Flujo operativo paso a paso {#operational_workflow}

1. **Inspección de cabecera sin decodificar píxeles y desempaquetado CFA nativo:** `RawPyDecoder.inspect()` lee geometría, `raw_type` (`Flat`/`Stack`), `raw_pattern` y niveles desde las cabeceras de LibRaw sin acceder a `raw_image_visible`, y calcula el SHA-256 una sola vez. Posteriormente, al ejecutar `RawPyDecoder.decode(report=..., verify_hash=...)`, lee `raw_image_visible` conservando el tipo de dato nativo entero o flotante original, sin ejecutar demosaicing, balance de blancos, curva gamma ni recorte interno de LibRaw; en `develop_raw_service` y en `run_batch`, las inspecciones recién verificadas se reutilizan sin recalcular un doble o triple SHA-256 salvo si cambian tamaño o marca temporal del archivo en disco.
2. **Clasificación explícita de disposición y patrón Bayer:** el detector de disposición distingue `bayer` (`2×2` con canales `R`, `G`, `B`), `xtrans` (`6×6`), `monochrome` (`num_colors == 1`) y `linear_rgb`. Sobre patrón `2×2`, al leer `raw_pattern` (referido al origen completo `RAW_FULL`), el adaptador aplica el desplazamiento de paridad `(left_margin % 2, top_margin % 2)` para alinear `cfa_pattern_visible` con el origen del mosaico `raw_image_visible` (`RAW_VISIBLE`) y registra `cfa_phase_offset_raw_full`. Los dos píxeles verdes se asignan explícitamente a `G1` y `G2` en orden por filas (`row-major`) del área visible sin suponer un índice fijo en `color_desc`. Si no hay patrón visible, no se supone `RGGB`: la vista previa y el revelado responden `UNSUPPORTED_INPUT`.
3. **Extracción de niveles de negro y blanco por plano:** el adaptador mapea `black_level_per_channel` y `camera_white_level_per_channel` (o `white_level` escalar si los valores por canal no están definidos o son no positivos) a los cuatro planos visibles `R`, `G1`, `G2` y `B` siguiendo el patrón desplazado al área visible.
4. **Linealización explícita (`raw.linearize_table`):**
   - Si se suministra una tabla LUT 1D finita y la señal de entrada es entera no negativa, aplica `L(d) = LUT[min(d, len(LUT) - 1)]`.
   - En el flujo estándar de servicio (`develop_raw_service`), actualmente se invoca el operador con `already_linear=True` al no extraerse automáticamente tablas de linealización desde el RAW desempaquetado.
5. **Sustracción de negro (`raw.subtract_black`):**
   - Antes de sustraer negro, evalúa sobre la señal linealizada la máscara booleana de saturación por plano (`DN >= W_c`).
   - Convierte al tipo numérico objetivo (`float64` por defecto o `float32`) y resta el negro correspondiente a cada plano CFA teniendo en cuenta el desplazamiento de fase `(phase_x, phase_y)`.
   - Si existen `delta_h` (longitud igual al ancho) o `delta_v` (longitud igual al alto), los sustrae por filas o columnas y calcula el máximo efectivo global `b_max(c)` de cada plano para toda la imagen (no por tile individual).
   - Marca la máscara `negative` donde el resultado es `< 0.0`, manteniendo esos valores sin recortar a cero.
6. **Normalización por plano (`raw.normalize_per_plane`):**
   - Calcula para cada plano `c` en `{R, G1, G2, B}` el denominador efectivo `D_c = W_c - b_max(c)`. Si algún denominador es no finito o `<= 0`, aborta la operación con error de dominio numérico.
   - Si los cuatro denominadores coinciden (dentro de tolerancia flotante relativa/absoluta muy estricta), clasifica la normalización como `common_denominator`; si difieren entre planos, la clasifica como `per_plane_denominator`.
   - Divide cada muestra CFA por el denominador de su plano, dejando la imagen en el dominio adimensional lineal `normalized_linear_cfa` lista para demosaicing o filtrado CFA.

## 5. Resultados y visualizaciones {#outputs_and_visualizations}

### Salidas de inspección (`inspect_raw_service` / `scientific-raw inspect`) {#inspect_outputs}

| Campo devuelto | Significado | Ejemplo / formato típico |
|---|---|---|
| `file_sha256` | Huella SHA-256 exacta del archivo RAW de entrada | Cadena hexadecimal de 64 caracteres |
| `rawpy_version` / `libraw_version` | Versiones reales de la librería y motor nativo cargados | Cadenas de versión del entorno |
| `layout` / `cfa_pattern_string` | Tipo de mosaico y código de 4 caracteres | `"bayer"`, por ejemplo `"GBRG"` o `"RGGB"` |
| `cfa_pattern_visible` | Matriz `2×2` explícita diferenciando los dos verdes | `(('G1', 'B'), ('R', 'G2'))` |
| `geometry` | Tamaño visible `(W, H)`, origen visible respecto a sensor completo `(ox, oy)`, tamaño completo y orientación | `visible_size`, `visible_origin`, `full_size`, `orientation` |
| `black_level_per_plane` / `white_level_per_plane` | Diccionarios completos con los niveles extraídos por plano | Claves `R`, `G1`, `G2`, `B` en DN nativos |
| `camera_whitebalance` / `daylight_whitebalance` | Multiplicadores declarados en cabecera del archivo RAW si existen | Tuplas numéricas informativas |

### Identificador canónico de dominio (`raw_domain.id`) {#raw_domain_id_output}

El paso de normalización emite un identificador determinista derivado de los parámetros canónicos de convención (`source_kind="RAW"`, `channel_layout="CFA"`, `decoder="rawpy"`, `normalization_policy="dng_per_plane_max_black"`, `normalization_type`, `radiometric_mode="NORMALIZED_LINEAR"`, `negative_clipping=False`, `green_merge="EQUAL_CHANNEL_MEAN"`, `fit_input_domain="linear_camera_rgb_unbalanced"`), empleado para comprobar la compatibilidad frente al bloque `raw_domain.id` de los manifiestos de calibración JSON.

## 6. Criterios de decisión e interpretación {#decision_criteria}

1. **Por qué se conservan los valores negativos y superiores a 1.0:** el ruido electrónico oscuro alrededor del nivel de negro genera muestras por debajo de `b_c` cuya eliminación introduciría un sesgo positivo artificial en sombras profundas; igualmente, canales cercanos a saturación con denominadores dispares pueden rebasar `1.0` tras la transformación sin que deban recortarse hasta la cuantización final de exportación si procede.
2. **Importancia del orden `linearize -> subtract_black -> normalize`:** nunca debe sustraerse el negro antes de aplicar una tabla LUT no lineal de cámara, ni normalizar calculando `b_max(c)` localmente por bloque (tile), ya que cambiaría el denominador global entre zonas de la misma fotografía.
3. **Verificación previa con `inspect`:** cuando se procese un modelo de cámara nuevo, ejecutar `scientific-raw inspect` antes de revelar para confirmar que los niveles de negro y blanco por plano son positivos (`W_c > b_max(c)`), que el patrón `2×2` distingue correctamente `G1` y `G2` y que el origen visible no implica un desplazamiento de fase inesperado.

## 7. Errores frecuentes y resolución {#troubleshooting}

| Código / síntoma | Causa más habitual | Solución |
|---|---|---|
| `[UNSUPPORTED_INPUT] Full develop workflow currently requires Bayer 2x2 layout` | Se intentó revelar un archivo monocromo, lineal RGB de 3 canales o X-Trans `6×6` mediante el flujo principal de revelado Bayer | Utilizar `scientific-raw inspect` para confirmar la disposición; actualmente solo el revelado Bayer `2×2` está habilitado de extremo a extremo |
| `[INVALID_NUMERICAL_DOMAIN] Invalid denominator D_... (must be > 0)` | El nivel blanco (`W_c`) es menor o igual que el negro máximo (`b_max(c)`) según los metadatos leídos por LibRaw | Inspeccionar `black_level_per_plane` y `white_level_per_plane` con `inspect`; revisar si el archivo está corrupto o mal etiquetado por el decodificador |
| `[DECODER_STATE_UNKNOWN] Either 'lut' or explicit 'already_linear=True' is required` | Invocación programática directa de `raw.linearize_table` sin declarar si los datos ya son lineales ni pasar tabla LUT | Aportar la LUT `1D` DNG correspondiente o confirmar `already_linear=True` cuando el RAW ya contenga DN lineales |
| `[DUPLICATE_CORRECTION]` | Se intentó aplicar por segunda vez `raw.subtract_black`, `raw.normalize_per_plane` o `raw.linearize_table` dentro de la misma receta | Cada operador de corrección marcada como aplicación única (`apply_once=True`) solo puede ejecutarse una vez por flujo |

## 8. Automatización, alcance y limitaciones {#automation_and_limitations}

### Automatización disponible {#automation_scope}

- **CLI:** `scientific-raw inspect <ruta_raw>` devuelve la inspección completa en JSON estructurado y valida lectura sin efectos secundarios.
- **MCP:** `inspect_raw` (solo lectura) y `load_raw_file` (carga en sesión y genera vista previa) permiten automatizar la verificación de geometría CFA y niveles antes de calibrar.

### Comportamiento verificado, elementos pendientes y limitaciones {#verified_and_limits}

- **Comportamiento verificado:** extracción CFA sin `postprocess()`, alineación de patrón visible y niveles por plano con márgenes pares o impares `(left_margin % 2, top_margin % 2)` (verificada sobre `rawpy` sintético; pendiente validación con RAW real de márgenes impares), distinción de los cuatro planos `R/G1/G2/B` con orden de fase y `phase_offset`, cálculo global de `b_max(c)`, deltas espaciales `delta_h`/`delta_v` en el operador radiométrico, generación determinista de `raw_domain.id` y reproducción exacta de vectores RAW `float64`.
- **Pendientes y limitaciones conocidas:**
  - El flujo principal de servicio (`develop_raw_service`) asume actualmente `already_linear=True` y `delta_h=None, delta_v=None` salvo que un consumidor programático utilice los operadores radiométricos directamente con una tabla `lut` o mapas espaciales extraídos manualmente.
  - Los formatos X-Trans y monocromos se detectan correctamente en `inspect`, pero carecen de pipeline completo de reconstrucción en el servicio unificado.
  - Si un decodificador infiere niveles por defecto mediante LibRaw (`libraw_inferred`) en formatos propietarios (NEF/CR3/ARW/RAF), su exactitud respecto a especificaciones del fabricante debe auditarse archivo por archivo.
