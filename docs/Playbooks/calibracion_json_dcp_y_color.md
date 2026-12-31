# Calibración JSON, perfil DCP y evaluación de color {#calibration_json_dcp_color}

El manifiesto corresponde al RAW que lo produjo. Su uso directo exige que `source_capture.sha256` coincida con la captura. Una receta puede transferir sus ajustes a otra imagen tras comprobación y aceptación explícitas, vinculadas a los hashes de receta, CAL y capturas; esto no acredita que la iluminación sea igual ni permite copiar los niveles DN del origen.

Al cargar un RAW, la aplicación busca en la misma carpeta un archivo con el
mismo nombre y extensión `.cal` (por ejemplo, `foto.NEF` y `foto.cal`). Si
existe, muestra su ruta y lo valida. Si hay un DCP cargado que no corresponde a ese CAL, el CAL no se carga
y se avisa (ver [`#cal_or_dcp`](#cal_or_dcp)).
Un CAL incorrecto queda señalado y no se utiliza para la preview; puede elegirse
otro manualmente. Si no existe, el campo CAL queda vacío. Se busca la extensión
literal `.cal`, con las reglas de mayúsculas del sistema de archivos. Cambiar
de RAW retira el CAL anterior y no transfiere una autorización de receta.

El resumen de Entrada separa el vínculo del modelo de cámara, la identidad de
la captura por SHA-256 y el recuento de metadatos coincidentes, diferentes o
sin verificar (fabricante, modelo, ISO, tiempo y apertura). Una coincidencia de
metadatos por sí sola no identifica una captura; una receta autorizada para
otra imagen se muestra como CAL de otra captura. Al cambiar entradas se limpia
el resultado anterior durante la validación. MCP y CLI reciben las mismas
comprobaciones en `calibration.checks`: `source_capture_sha256` y
`capture_metadata.<campo>`. La comprobación no valida iluminación ni unidad.

## 1. Propósito y alcance {#panel_overview}

Este manual explica cómo Scientific RAW valida e integra fuentes de calibración de cámara: manifiestos estructurados en JSON (`*.calibration.json`, con DCP embebido en Base64 o matrices independientes) y perfiles binarios DNG Camera Profile (`*.dcp`), garantizando compatibilidad geométrica y radiométrica y aplicando la conversión común `Camera RGB -> XYZ D50` y `XYZ D50 -> Espacio de trabajo RGB` en `float64` sin clipping ni dobles correcciones de balance de blancos.

Para la preparación previa del mosaico CFA, véase [decodificación RAW y radiometría](decodificacion_raw_y_radiometria.md). Para estimar un balance de blancos experimental mediante carta de color en la GUI, consúltese [medición de cartas, CGATS y ajuste experimental](medicion_cartas_cgats_y_ajuste_experimental.md).

## 2. Prerrequisitos e insumos {#prerequisites}

1. Imagen RAW cargada (o ruta de archivo RAW cuando se valide mediante CLI o MCP).
2. Al menos una fuente colorimétrica de entre las siguientes:
   - **Manifiesto JSON de calibración (`schema_version` `1.0.x` a `1.3.x`; en `1.3.x` solo `manifest_stage: "final"`):** vía preferida del flujo científico; puede contener el DCP embebido en Base64 (`profile.storage == "embedded_base64"`), ir acompañado de un archivo `.dcp` externo verificable o evaluarse de forma autónoma mediante sus matrices y `evaluator_context`. La versión 1.1 incorpora diagnóstico de ruido, que todavía no se aplica en el revelado.
   - **Perfil binario `.dcp` externo (modo `dcp_only`):** admitido como perfil estándar DNG, aunque sin evidencia declarada de transferencia ni comprobación del identificador de dominio de cámara del manifiesto.
3. Conocer si el flujo exige modo `strict` (bloquea incompatibilidades o modificaciones experimentales no autorizadas) o `standard`.

## 3. Referencia de controles y parámetros {#ui_controls_reference}

### Sección `1. Entrada y Calibración` {#input_calibration_controls}

| Control | Tipo y opciones | Valor por defecto | Función |
|---|---|---|---|
| `Cargar JSON de calibración...` | Selector de archivo (`*.json`) | Sin archivo | Carga y valida el manifiesto JSON, decodifica en memoria cualquier DCP embebido y comprueba coherencia interna de hashes y etiquetas |
| `Cargar perfil DCP opcional...` | Selector de archivo (`*.dcp`) | Sin archivo | Carga un binario `.dcp`. Retira el CAL cargado, salvo en el caso descrito en [`#cal_or_dcp`](#cal_or_dcp) |
| `BD:` | Campo de solo lectura con los botones **Descargar** / **Actualizar** y **Sin red** | Vacío hasta cargar un RAW | Muestra la fecha de descarga de los datos de cámara; descargar no cambia el origen del color (véase [`#color_source`](#color_source)) |
| `Modo:` | `Calibrated (científico)` (valor interno `strict`) / `Fine Tuning` (valor interno `standard`) | `strict` | En `strict`, cualquier incompatibilidad de modelo o `raw_domain.id` bloquea el revelado completo |
| `Validar compatibilidad` | Botón de ejecución manual | — | Ejecuta la comprobación formal entre RAW, manifiesto y DCP y muestra un resumen en el diálogo y en la consola |
| Tarjeta `Estado de calibración` | Resumen dinámico | `Sin archivo RAW` | Resume fuente (`manifest`, `dcp_only`, `none`), estado de vinculación e integridad binaria |

### Un CAL o un DCP {#cal_or_dcp}

La sesión usa **un `.cal` o un DCP**. Al cargar uno se retira el otro, con aviso. Con el `.cal` se van también sus datos de lente y ruido.

| Situación | Qué ocurre |
|---|---|
| CAL con el DCP incrustado y se carga ese mismo DCP | No se carga: el CAL ya lo lleva |
| CAL con el DCP incrustado y se carga otro DCP | Queda solo el DCP |
| CAL sin DCP incrustado (parejas `DCP+CAL` exportadas antes) y se carga su DCP | Quedan los dos: el DCP aporta la curva tonal, la `LookTable` y la verificación del binario |
| Hay un DCP cargado y junto al RAW aparece un CAL que no le corresponde | El CAL no se carga; se avisa (`cal_discovery.status = skipped` en MCP) |

La regla se aplica en la interfaz y en `load_calibration_manifest` / `load_dcp_profile` (campo `source_pairing`). La CLI (`--manifest` y `--profile`) y `validate_calibration` con rutas explícitas no cambian: verifican que ambos ficheros correspondan.

### Sección `2. Balance de Blancos y Color` {#color_wb_controls}

| Control | Opciones | Valor por defecto | Comportamiento verificado |
|---|---|---|---|
| `Origen del color:` | `Automático` (`auto`), `CAL` (`cal`), `DCP` (`dcp`), `Base de cámaras` (`catalog`) | `auto` | Primera fila de la sección: decide de qué perfil salen el color y las capas de debajo (véase [`#color_source`](#color_source)) |
| `Origen WB:` | `Evaluador del manifiesto` (`evaluator`), `WB medido de carta` (`measured`), `WB de cámara` (`camera`) | `evaluator` | Selecciona el vector `camera_neutral` enviado una sola vez al evaluador matricial DCP |
| `Aplicar HueSatMap (perfil)` | Casilla de verificación | Marcado (`True`) | Activa o desactiva la tabla `HueSatMap` del perfil en previsualización y exportación (véase `#hue_sat_map`) |
| `Aplicar LookTable` | Casilla de verificación | Desmarcado (`False`) | Aplica la `LookTable` del DCP en previsualización y exportación (véase `#rendering_layers`) |
| `Aplicar BaselineExposure` | Casilla de verificación | Desmarcado (`False`) | Escala la exposición con el valor del DNG o de la base de datos más el offset del perfil |
| Subsección de ajuste experimental WB | `Estimar WB` / `Aplicar WB a sesión` + `Reset WB` | Desactivado hasta medir carta | Ajusta o restablece el neutral candidato sobre la sesión (detallado en el playbook de cartas) |

La curva tonal del perfil ya no tiene casilla en esta sección: se elige en `3. Tono-OECF` → `Origen tonal:` → `Curva del perfil (.cal / DCP)` (véase [`#tone_source`](espacio_de_trabajo_y_previsualizacion.md#tone_source)).

### Espacio de color de salida (`10. Salida y Exportación` y CLI `--color-space`) {#output_color_space_options}

| Identificador | Punto blanco y transferencia | Uso recomendado |
|---|---|---|
| `xyz_d50` | CIE `XYZ D50` lineal (sin transformación a RGB de trabajo) | Salida científica primaria por defecto en exportación TIFF `float32` |
| `srgb_linear` | sRGB lineal adaptado a D65 (sin curva TRC) | Intercambio lineal en primarios sRGB / Rec.709 |
| `srgb` | sRGB con curva de transferencia piecewise IEC 61966-2-1 | Visualización estándar y obligatorio si se exporta JPEG (o cualquier espacio RGB en JPEG) |
| `adobe_rgb_linear` | Adobe RGB (1998) lineal adaptado a D65 | Archivo amplio lineal para flujos de reproducción |
| `adobe_rgb` | Adobe RGB (1998) con TRC `gamma = 563/256` (`≈ 2.199`) | Intercambio estándar Adobe RGB de archivo |
| `prophoto_linear` | ROMM / ProPhoto RGB lineal nativo en D50 (sin adaptación cromática) | Máxima cobertura cromática lineal sin pérdida por gamut sRGB |
| `prophoto` | ROMM / ProPhoto RGB con TRC `1.8` y tramo lineal por debajo de `1/512` | Intercambio RGB amplio con transferencia ROMM |

## 4. Flujo operativo paso a paso {#operational_workflow}

1. **Carga y validación estructural del manifiesto (`load_manifest_json` + `ManifestProfileAdapter`):**
   - Rechaza archivos superiores a `32 MiB`, constantes JSON no finitas (`NaN`, `Infinity`) y versiones de esquema distintas de `1.0.x` a `1.3.x`. En `1.3.x` exige además `manifest_stage: "final"`: un intercambio de colorimetría (`.col`) no contiene perfil y se rechaza. El bloque `prepared_dataset` de `1.3.x` no interviene en el revelado. Los perfiles con `HueSatMap` (modelos no matriciales del productor) se evalúan tras la matriz (véase `#hue_sat_map`). Si el perfil declara dos iluminantes, las matrices se mezclan según el balance de blancos de la toma (lineal en la inversa de la temperatura de color, sin extrapolar); un iluminante sin temperatura conocida o una pareja incompleta de `ForwardMatrix1`/`ForwardMatrix2` impide evaluar el perfil (`INCOMPLETE_PROFILE_PAYLOAD`). El peso aplicado todavía no se muestra en la interfaz.
   - Comprueba consistencia exacta de hashes SHA-256 entre `profile.sha256`, `applicability.profile_sha256` y los vectores de prueba que declaren `dcp_sha256`.
   - Si `profile.storage == "embedded_base64"`, decodifica en memoria sin escribir archivos temporales (límite `16 MiB`), comprueba `size_bytes` y SHA-256 real y contrasta sus etiquetas IFD con el contenido del JSON: presencia de `ColorMatrix1` (`50721`), `ForwardMatrix1` (`50964`) con tolerancia `1e-12`, `UniqueCameraModel`, `ProfileName`, presencia de `HueSatMap`/`LookTable`, iluminante, `BaselineExposureOffset`, `DefaultBlackRender` e identidad declarada de `ProfileToneCurve` (`[0.0, 0.0, 1.0, 1.0]`).
2. **Carga opcional de `.dcp` binario (`BinaryDcpAdapter`):**
   - Comprueba cabecera TIFF/DNG de DCP (endianness `II` o `MM`, número mágico `0x4352` y límites estrictos de IFD en memoria).
   - Si acompaña a un manifiesto JSON, exige coincidencia exacta del SHA-256 y de equivalencia semántica frente al JSON; de lo contrario falla con código de error explícito sin mezclar recursos de calibraciones distintas.
3. **Resolución de compatibilidad y autorización (`resolve_calibration`):**
   - Cruza `sensor.camera_model` del RAW con `profile.unique_camera_model`, y compara `raw_domain.id` computado en la normalización frente al `raw_domain.id` declarado en el manifiesto.
   - Evalúa los bloques de política (`exposure_normalization`, `tone_correction`, `radiometric_linearization`, `green_balance`, `noise_statistics`, `spatial_diagnostics`): por seguridad, ninguna corrección derivada o diagnóstica se autoriza automáticamente; cualquier bloque declarado como diagnóstico queda excluido (`skipped_corrections`) y el campo `exposure_normalization` permanece como `requires_confirmation` o `forbidden`.
4. **Resolución del balance de blancos sin doble aplicación:**
   - Si hay candidato medido activo en sesión bajo modo `standard` (o en la vista previa si procede), se prioriza dicho vector.
   - En ausencia de override, según `wb_mode`:
     - `evaluator`: utiliza `effective_camera_neutral` del perfil (o lo deriva de `source_white_xyz`).
     - `measured`: lee `white_balance.measured_neutral` del manifiesto JSON (si existe) y valida que los tres componentes sean numéricos finitos y estrictamente positivos (`> 0`) antes de reescalar al anclaje del perfil.
     - `camera`: lee los multiplicadores `camera_whitebalance` del archivo RAW validando tres valores numéricos finitos `> 0` y convirtiéndolos en neutral como `1 / ganancia` normalizado (anclado al canal verde).
5. **Evaluación común `Camera RGB -> XYZ D50` (`color.dcp_transform`):**
   - Exige que el búfer de entrada tenga `white_balance_state` igual a `unbalanced` o `not_applicable` para impedir doble balance de blancos.
   - En convención columna con `P = AnalogBalance @ CameraCalibration`: si el perfil dispone de `ForwardMatrix1`, obtiene `ReferenceNeutral = P^{-1} @ neutral` y construye la matriz `CameraToXYZ_D50 = ForwardMatrix1 @ diag(1 / ReferenceNeutral) @ P^{-1}`. Si falta `ForwardMatrix1`, adapta cromáticamente por Bradford lineal desde `source_white_xyz` (o `D50`) a `D50` sobre `(P @ ColorMatrix1)^{-1}`.
   - Multiplica en `float64` sin aplicar recorte interno.
6. **Conversión opcional a RGB de trabajo (`color.xyz_to_working_rgb`):**
   - Si el destino es `srgb` o `adobe_rgb` (lineal o con TRC), aplica adaptación cromática Bradford lineal desde blanco `D50` (`[0.9642, 1.0, 0.8249]`) a blanco `D65` (`[0.95047, 1.0, 1.08883]`) y la matriz estándar correspondiente. Si es `prophoto`, aplica directamente la matriz `XYZ_D50 -> ProPhoto`.
   - En variantes con TRC (`srgb`, `adobe_rgb`, `prophoto`), recorta valores negativos únicamente para evitar potencias fraccionarias indefinidas en la función de transferencia, manteniendo intactos los dominios lineales cuando no se solicita TRC.

## 5. Resultados y visualizaciones {#outputs_and_visualizations}

### Estados posibles de `CalibrationResolution` {#calibration_resolution_states}

| Campo | Valores posibles | Significado operativo |
|---|---|---|
| `profile_source` | `manifest`, `dcp_only`, `none` | Origen efectivo del perfil utilizado en la sesión o en el sidecar de metadatos `<nombre>.json` |
| `profile_semantics` | `matrix_reproducible`, `complex_profile`, `dcp_standard_only`, `uncalibrated_camera_rgb` | Indica si el perfil es puramente matricial, contiene tablas complejas, procede solo de binario DCP o carece de calibración |
| `binding_status` | `compatible`, `conditional`, `incompatible`, `unverified`, `not_applicable` | En manifiesto con coincidencia de modelo se reporta `conditional` (hasta acreditar escena/unidad física); ante discrepancia de cámara o `raw_domain.id` pasa a `incompatible` |
| `binary_integrity` | `verified`, `not_checked`, `failed` | Confirma si el DCP embebido o externo se verificó byte a byte frente a sus hashes declarados |
| `claims` | `domain_equivalence` (`bool`), `independent_color_validation` (`bool`) | `domain_equivalence` solo es `True` si el `raw_domain.id` coincide exactamente con el del manifiesto |

## 6. Criterios de decisión e interpretación {#decision_criteria}

1. **Cuándo usar modo `evaluator` frente a `measured` o `camera`:** para reproducir exactamente los vectores de verificación del manifiesto JSON o comparar el modelo base del perfil, emplear `evaluator` (no normalizar ni reescalar arbitrariamente `effective_camera_neutral`, pues alteraría la escala absoluta `Y`). Para revelar capturas bajo iluminación diferente a la de referencia o diagnosticar una escena nueva, emplear `camera` o `measured` según la fuente validada disponible.
2. **Interpretación de `binding_status = conditional`:** en calibraciones de una sola captura por cámara sin identificador de unidad o iluminación verificada, el sistema evita sobre-declarar equivalencia absoluta y marca `conditional` aun cuando modelo y `raw_domain.id` coincidan.
3. **Diferencia entre `srgb_linear` y `srgb`:** elegir `*_linear` cuando la salida vaya a someterse a análisis radiométricos o colorimétricos posteriores; elegir `srgb`, `adobe_rgb` o `prophoto` con curva TRC únicamente cuando la imagen esté destinada a visualización directa o exportación `JPEG`.

## 7. Errores frecuentes y resolución {#troubleshooting}

| Código / error observable | Causa probable | Solución |
|---|---|---|
| `[PROFILE_HASH_MISMATCH]` | El archivo `.dcp` externo no corresponde al SHA-256 declarado en `profile.sha256`, o el JSON presenta hashes contradictorios internos | Comprobar que JSON y `.dcp` pertenecen exactamente a la misma exportación de calibración; si el JSON incluye DCP embebido (`embedded_base64`), retirar el `.dcp` externo redundante o incompatible |
| `[PROFILE_SEMANTIC_MISMATCH]` | Una matriz (`ColorMatrix1`, `ForwardMatrix1`), nombre, iluminante, tono o presencia de tablas del `.dcp` binario difiere de lo serializado en el JSON | Regenerar el par manifiesto + DCP desde el mismo proceso origen sin editar manualmente matrices en el JSON |

La vinculación de modelo también reconoce el alias registrado RAW `NIKON
CORPORATION` / `NIKON D90` frente a `NIKON CORPORATION NIKON D90` en el DCP, así como la composición `<camera_make> <camera_model>` frente a `UniqueCameraModel` cuando el fabricante RAW está presente (p. ej. `NIKON CORPORATION` / `NIKON D850`);
el resultado es condicional y no demuestra equivalencia del dominio RAW.
Cada comparación admite los dos nombres de la cámara: el de LibRaw (`camera_model`) y el que la cámara escribió en EXIF (`camera_model_exif`; en CR3 se lee de la caja `CMT1`). LibRaw renombra algunos modelos (`Canon EOS R5m2` pasa a `EOS R5 Mark II`) y la calibración puede llevar cualquiera de los dos (motivo `CAMERA_MODEL_EXIF_NAME_MATCH`). Lo mismo vale para la auditoría de captura y la lente del CAL; el informe de inspección muestra ambos nombres, también por MCP.
El mensaje de rechazo en modo `strict` de la ventana y de MCP añade el motivo, con los dos nombres (`CAMERA_MODEL_MISMATCH (...)`) o los dos `raw_domain.id`.
| `[CORRECTION_NOT_AUTHORIZED] Incompatible calibration in strict mode` | Se intenta exportar en modo `strict` cuando `binding_status == "incompatible"` (por ejemplo distinto modelo de cámara o distinto `raw_domain.id`) | Verificar que RAW y manifiesto corresponden al mismo modelo y convención, o seleccionar explícitamente `Fine Tuning` únicamente para pruebas exploratorias |
| `[UNSUPPORTED_PROFILE_TAG]` en evaluación DCP | Las dos tablas `HueSatMap` de un perfil dual tienen dimensiones distintas o, en el modo estricto de especificación, hay `LookTable` o curva tonal no identidad | Regenerar el perfil con dimensiones iguales, o usar un perfil sin `LookTable` ni curva |
| `[INCOMPLETE_PROFILE_PAYLOAD]` con `HueSatMap` o perfil dual | El perfil declara la tabla sin datos, sus dimensiones no cuadran, falta temperatura de iluminante o aporta solo una `ForwardMatrix` en perfil dual | Volver a exportar la calibración completa |
| `[DUPLICATE_CORRECTION]` | El búfer ya recibió balance de blancos previo antes de entrar en `color.dcp_transform` | Asegurar un único punto de suministro de `camera_neutral` en el evaluador sin multiplicar previamente los canales |

## 8. Automatización, alcance y limitaciones {#automation_and_limitations}

### Automatización disponible {#automation_scope}

- **CLI:** `scientific-raw validate --manifest <json> --profile <dcp> --raw <raw> --mode strict|standard` ejecuta la resolución formal devolviendo `CalibrationResolution` en JSON y código de salida `0` (válido) o `2` (error de compatibilidad). En revelado, `scientific-raw develop ... --wb evaluator|measured|camera --color-space ...`.
- **MCP:** herramientas `load_calibration_manifest`, `load_dcp_profile`, `clear_calibration_sources`, `validate_calibration` y actualización vía `update_parameters` (`color_source`, `wb_mode`, `color_space`). Véase [origen del color](#color_source).

### Comportamiento verificado, elementos pendientes y limitaciones {#verified_and_limits}

- **Comportamiento verificado:** validación estricta de hashes y etiquetas IFD binarias de DCP en memoria, detección automática de DCP embebido en Base64, cálculo matricial común en `float64` (con y sin `ForwardMatrix1`), reproducción de vectores sintéticos y reales negativos o superiores a `1.0`, prevención de doble balance de blancos y transformación exacta a los siete espacios de salida.
- **Pendientes y limitaciones conocidas:**
  - **Capas de presentación:** `LookTable`, curva tonal y `BaselineExposure` están desactivadas por defecto (véase `#rendering_layers`); no se han comparado con el resultado de software de Adobe.

<a id="rendering_layers"></a>
### LookTable, curva tonal y BaselineExposure

- Cambian la colorimetría a propósito: desactivadas por defecto y exportables solo en modo `Fine Tuning`.
- Orden: matriz y `HueSatMap` → exposición (`BaselineExposure` y manual) → `LookTable` → curva tonal.
- La exposición manual es una ganancia lineal de `2^EV` sobre XYZ D50, sin recorte interno, disponible en modo Calibrated (scientific) y Fine Tuning. Con `LookTable` o curva tonal activas, el resultado final deja de ser proporcional a los EV.
- `LookTable` y curva tonal salen del fichero DCP (también del DCP embebido en un `.cal`). La base de datos no entrega sus datos: si el perfil declara la capa y se pide, el revelado se rechaza.
- La curva tonal conserva el tono en ProPhoto lineal; por encima de 1 sigue en proporción al final de la curva, sin recortar.
- `BaselineExposure`: etiqueta 50730 del DNG; si el RAW no la trae, valor de los datos de cámara ya descargados (debe ser único entre modos de sensor). Se suma el `BaselineExposureOffset` del perfil. La receta guarda el valor de la base de datos.
- Si la vista previa GUI encuentra que los datos de cámara no están descargados o no proporcionan un valor único, desactiva esta casilla, informa en advertencias y solicita otra vista previa sin la corrección. La descarga de color sigue siendo independiente. MCP expone el valor efectivo mediante `get_parameters`; en ejecución sin GUI una solicitud explícita con exposición no disponible sigue fallando y no sustituye el valor por cero. La recuperación de GUI se verifica con datos sintéticos; queda pendiente repetirla con la captura afectada.
- La curva tonal y `BaselineExposure` no se combinan con el ajuste tonal de carta.
- CLI: `develop --mode standard --look-table --tone-curve --baseline-exposure`. MCP: `apply_look_table`, `apply_tone_curve`, `apply_baseline_exposure`.
- Los `opcodes` de la base de datos no se aplican: no identifican el objetivo y podrían corregir con los datos de otro.
- Con estas capas la previsualización usa CPU aunque esté elegida la GPU (`LookTable` y curva).

<a id="hue_sat_map"></a>
### HueSatMap

- Se aplica tras la matriz, sobre XYZ D50: ProPhoto lineal → HSV → interpolación trilineal en `(tono, saturación, valor)` → XYZ D50. Implementación en `color/hue_sat_map.py`, portada de la referencia de camera-calibrations (`profiles/dcp/hue_sat_map.py`); vale para CPU y GPU.
- En perfiles de doble iluminante las dos tablas se mezclan con el mismo peso que las matrices.
- El revelado no recorta luces por encima de 1 ni componentes negativos; el modo `evaluator_reproduction` sí recorta, como la referencia, para reproducir sus vectores de prueba. Dentro de rango ambos coinciden.
- Una tabla que no modifica nada `(0°, 1, 1)` se ignora.
- La casilla `Aplicar HueSatMap` llega a previsualización, exportación, HFP, lote y MCP. Las mediciones de carta (balance de blancos y curva tonal) usan siempre la tabla del perfil.
- Con un modelo no matricial del productor (p. ej. RPCC), matriz más tabla es una **aproximación** del modelo ajustado; el error declarado está en `profile.representation.error_vs_model_delta_e00` del `.cal`.
  - **Multi-iluminante:** cuando `target_cct` es `null` o no se interpolan matrices dobles en el evaluador matricial actual, se evalúa el primer conjunto de matrices de calibración (`ColorMatrix1` / `ForwardMatrix1`).


El selector abre por defecto manifiestos `.cal`, cuyo contenido sigue siendo JSON. Los manifiestos JSON anteriores siguen admitidos seleccionando todos los archivos o mediante CLI/MCP.

### Color de la base de perfiles de cámara {#catalog_color}

El motor convierte el perfil de color de la base de datos (matrices, iluminantes y `HueSatMap`) en un perfil equivalente a un DCP, como perfil genérico de la cámara y vinculación `conditional`; no es una calibración de la unidad. No entrega `LookTable` ni curva tonal; `BaselineExposure` es una casilla aparte.

#### Elegir el origen del color {#color_source}

En `2. Balance de Blancos y Color`, **Origen del color** ofrece **Automático**, **CAL**, **DCP** y **Base de cámaras**; solo se activan los disponibles; los demás aparecen en gris y no se pueden elegir. El resumen de `1. Entrada y Calibración` muestra **Color activo**. Vista previa, vista de alta fidelidad, mediciones de carta y exportación usan el mismo origen.

- **Automático** usa el CAL y, si no lo hay, el DCP. Sin ninguno, en modo Fine Tuning usa los datos de cámara descargados; en modo Calibrated (científico) la base de datos solo se usa si se elige.
- **Descargar** / **Actualizar** (icono de la fila **BD:** de `1. Entrada y Calibración`) no cambia el origen. Elegir el origen no descarga. Abrir un RAW no descarga.
- Con **DCP** o **Base de cámaras**, los balances `evaluator` y `measured` pasan a **cámara**, con aviso. Al cambiar de origen se desactivan los ajustes de carta.
- Un CAL cargado sigue vinculado a su captura y sirve de referencia de carta aunque no dé el color: con un CAL de otra captura hay que quitarlo (o usar una receta autorizada) para revelar. Si hay un DCP externo cargado que no corresponde al CAL y se selecciona explícitamente el origen **CAL**, el sistema conserva el perfil propio del CAL y emite una comprobación `conditional` y advertencia `EXTERNAL_DCP_IGNORED_NOT_CAL_COMPANION:<código>` en validación e informes.
- El origen se guarda en la receta, con el color de la base de datos si es el elegido, y se repite sin caché ni red. Las recetas se pueden guardar con CAL o, con `DCP` o base de datos, sin él; sin CAL solo sirven para el mismo modelo de cámara y en otra captura piden confirmación.
- CLI: descargar con `profiles <raw> --update` y revelar con `develop --color-source catalog` (también `validate`); con `dcp` o `catalog` el balance es `camera`.
- MCP: `update_camera_data`, `get_camera_data_status` (`color`, `color_source`, `active_color`) y `update_parameters(color_source=...)`.

Se rechaza con un motivo `CATALOG_COLOR_*`: sin perfil o con varios distintos, matrices que no sean 3×3, `CameraCalibration` distinta entre iluminantes, tablas no descargadas o dañadas y tablas que dependen de la luminosidad (la base no guarda su codificación). Con datos descargados antes de que el servicio entregara las tablas hay que **Actualizar** los datos de cámara. `CameraCalibration` se aplica solo a los valores por modelo del conversor de Adobe; la leída del archivo de una unidad se ignora (`CATALOG_COLOR_UNIT_CALIBRATION_IGNORED`).

Comprobado con un perfil de la base frente al DCP Adobe Standard instalado (Nikon D90, D610, Canon EOS R5, Sony ILCE-7M3): resultado idéntico en float64 sin `CameraCalibration`. En R5 e ILCE-7M3 la base trae una `CameraCalibration` que el DCP no contiene y que cambia el resultado; que deba aplicarse a los RAW nativos no está verificado.
