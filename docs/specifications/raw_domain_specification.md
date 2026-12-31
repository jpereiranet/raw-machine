# Especificación del dominio RAW canónico

ID: SR-SPEC-RAW | Versión 0.3.0 | H00/H02/H03 | Estado: propuesta prescriptiva, compatibilidad v1.0.0 del manifiesto en revisión. Dependencias: [precisión numérica](../policies/numerical_precision.md), [integración de calibración](calibration_integration_specification.md), [operadores](operator_specification.md).

## 1. Objeto y alcance

El motor debe transformar datos decodificados en una representación lineal de cámara compatible con el dominio empleado para ajustar el DCP. El dominio canónico es una especificación de operaciones, unidades, geometría, escala y estado de procesamiento, no un espacio RGB estándar ni una promesa de radiometría absoluta. Se admite Bayer convencional como primer objetivo; DNG RGB lineal, multiframe y sensores especiales se identifican explícitamente. No se tratará un X-Trans, monocromo o RGB lineal como Bayer.

El manifiesto real establece `raw_domain.id=bayer_normalized_linear_common_denominator_4497be84_v1`, `decoded_sample_unit=DN`, `decoder_linearization_state=libraw_unpacked_native_codes`, `fit_input_domain=linear_camera_rgb_unbalanced`. Se adopta su semántica cuando está demostrada, sin generalizar los números de la Nikon D90 al resto de cámaras. Ver [auditoría](../analysis/calibration_manifest_audit.md).

## 2. Estados y convenciones

| ID interno propuesto | Alias del manifiesto | Unidad y estado |
|---|---|---|
| FILE_BYTES | file_bytes | Bytes originales, inmutables |
| DECODED_CFA_DN | decoded_cfa_dn | Código de muestra entregado por decodificador |
| LINEAR_CFA_DN | linear_cfa_dn | DN con codificación invertida si procede |
| BLACK_CORRECTED_CFA_DN | linear_cfa_black_corrected_dn | DN con negro sustraído |
| NORMALIZED_LINEAR_CFA | linear_cfa_normalized; NORMALIZED_LINEAR (con layout CFA) | Adimensional, sin clipping ni WB |
| LINEAR_CAMERA_RGB | linear_camera_rgb_unbalanced | RGB nativo reconstruido o muestra de parche (distinto tipo de dato) |
| DCP_INPUT_CAMERA_RGB | dcp_input_camera_rgb | RGB con contrato de referencia del evaluador, explícito |
| XYZ_D50 | xyz_d50_relative | XYZ relativo, blanco D50 |

RAW-DOM-001: el tipo de datos (mosaico H×W, RGB H×W×3 o tabla N×3), dominio, escala, estado de balance, máscara y geometría deben declararse separadamente. No se etiqueta el RGB de cámara con sRGB/ProPhoto. `xyz_scene_relative` exige blanco e iluminante adicionales; no es alias de XYZ_D50. No transformar mayúsculas/minúsculas por heurísticas: usar tabla de alias versionada.

RAW-DOM-002: coordenadas internas `(y,x)` y forma `(H,W)`; vectores de desplazamiento externos requieren ejes explícitos. Las coordenadas de sensor completo, área visible, ROI, orientación de visualización y mosaico de salida serán distintos sistemas relacionados mediante transformaciones registradas. Mantener el sensor sin rotar hasta después de reconstrucción o transformar simultáneamente fase, máscaras y metadatos. Un recorte impar cambia la fase Bayer.

RAW-DOM-002a (encuadre): la transformación entre sensor y visualización/salida es única (`core/framing.py`): orientación de captura (código `flip` de LibRaw, `Geometry.orientation`, 0 = sin giro) seguida de los giros de 90° del usuario, compuestos en un solo código (ADR-012). No hay giro a otros ángulos. La vista previa la aplica solo al dibujar; el revelado la aplica como último paso geométrico (`geometry.framing`), antes del reescalado. Coordenadas, máscaras, cartas, perfiles de lente y evidencias siguen en el sistema del sensor. Antes de orientar puede recortarse un rectángulo definido en fracciones del sensor, después de todas las operaciones que usan vecindad. Ambos pasos son sin pérdida.

## 3. Decodificación mediante rawpy/LibRaw

RAW-DEC-001: usar `rawpy.imread` y copiar el array antes de cerrar el contexto si su vida útil lo requiere. No usar `postprocess()` en la ruta principal. Inspeccionar `raw_type`, `raw_image_visible`, `raw_colors_visible` (si existe mosaico), `raw_pattern`, `color_desc`, `sizes`, `black_level_per_channel`, `white_level`, `camera_white_level_per_channel`, WB y metadatos disponibles. Complementar con lector DNG/ExifTool cuando la API no exponga información necesaria. No presuponer `color_desc == RGBG` ni un índice fijo de verde.

RAW-DEC-002: conservar mapping de índices originales a R/G1/G2/B, fase del área visible, origen y dimensiones completas. Si dos fases verdes comparten índice de color, distinguirlas geométricamente y registrar cómo se asignaron. En el caso D90 la matriz de fase visible es `[[G1,B],[R,G2]]` (GBRG); orden de planos del contrato `[R,G1,G2,B]`. La referencia técnica confirma `visible_size=(W,H)` y `visible_origin=(ox,oy)`; el ejemplo es W=4310, H=2868. Los polígonos son [x,y] en RAW_VISIBLE, se suman los offsets para recuperar RAW_FULL antes de determinar la fase. Confirmar semántica exacta de `cfa_phase_offset_raw_full` e índices de cada decodificador mediante fixtures. No usar esa fase para otros RAW.

RAW-DEC-003: registrar versiones efectivas, flags/build cuando disponibles, formato, modo RAW, compresión, área activa y transformaciones del decodificador conocidas. La extracción no garantiza códigos físicamente intactos: ciertos formatos implican descompresión, tablas y correcciones propias. Si el estado de linealización o las correcciones obligatorias son desconocidos, marcar `unverified`; no emitir una declaración de equivalencia científica. Mantener matriz de compatibilidad por cámara, modo y versión. No convertir una matriz RGB ya combinada a CFA artificial para revelarla.

## 4. Preprocesamiento radiométrico

Para muestra p de fase c, código d, tabla pendiente L, negro efectivo b y denominador positivo q:

$$u_p=L(d_p)-b(p),\qquad z_p=u_p/q_c.$$

RAW-RAD-001: `raw.linearize_table` solo si la tabla existe y está pendiente en el dominio declarado. Si no se aplica, registrar no-op (alias de estado lineal únicamente si el decodificador y formato han sido verificados). Una tabla de codificación no es una curva de exposición ni la curva DCP. No emplear `raw.tone_curve` automáticamente. Para DNG, verificar índices, tipo, límite y semántica de negro/blanco en el dominio lineal; aplicar la tabla exactamente una vez.

RAW-RAD-002: determinar negro por captura, canal y posición cuando proceda. DNG puede incluir `BlackLevelRepeatDim`, `BlackLevelDeltaH/V`, área activa. No reducir a cuatro constantes si hay variación relevante sin documentar pérdida. Cast a float/signed antes de restar. En D90 `declared_dn=effective_dn=0` y `origin=libraw_inferred`: no demuestra negro físico cero ni autoriza copiar cero a otra cámara. `future_policy=prefer_compatible_current_capture_metadata` prevalece para nuevas tomas. No usar el parche oscuro como negro.

RAW-RAD-003: distinguir blanco declarado/efectivo, umbral de saturación, denominador y máximo observado. Registrar máscara de saturación en dominio DN antes del reescalado (`L(d)>=W_c`, conforme a la aclaración del productor). Conservar negativos y valores superiores a uno, registrar por separado `near_saturated`, defectos y no finitos. Un valor >1 no prueba saturación si hubo corrección de campo o exposición posterior. Umbral cercano a saturación debe venir de configuración explícita, no deducirse del nombre de un vector.

RAW-RAD-004: implementar la política del productor `dng_per_plane_max_black`, aclarada en `normalize_sensor_codes` (`src/camera_calibration/raw/normalization.py`, líneas 118–178, referencia técnica aportada). Para coordenadas del dominio de negro definido por el RAW:

$$b(y,x)=b_{base}(y\bmod R_y,x\bmod R_x)+\Delta_H(x)+\Delta_V(y),\quad b_{max}(c)=\max_{p\in\Omega_c} b(p).$$

$$D_c=W_c-b_{max}(c)>0,\qquad z_p=\frac{L(d_p)-b(p)}{D_c},\qquad sat_p=[L(d_p)\ge W_c].$$

El máximo se calcula sobre toda la región de normalización correspondiente al plano/fase, no sobre un tile ni ROI. Para Bayer del productor se resuelve por R/G1/G2/B, incluso cuando el archivo almacena un único mosaico; no generalizar a otros layouts DNG sin fixture. Sin deltas, el máximo por fase coincide con su negro constante. `effective_denominator_per_plane_dn` es el diccionario operativo; para la misma toma comprobarlo contra el cálculo y para otras tomas recalcularlo con sus propios metadatos compatibles. `common_denominator` si existen las cuatro fases y max(D)−min(D) ≤ 1e-9 DN; `per_plane_denominator` en caso contrario; el escalar común es null en este último. Nunca sustituir por el máximo observado, 4095 o W−b(p). Con tabla DNG pendiente: L(d)=LUT[min(d,len(LUT)−1)] para índices enteros no negativos; entradas fuera del dominio inferior, tabla inválida o estado desconocido se rechazan, no se permite indexación negativa de Python. La convención procede del documento técnico del productor, no de una verificación independiente del código ni de conformidad universal DNG.

RAW-RAD-005: la política de negativos preservados del manifiesto es una desviación deliberada del clipping del procesamiento de referencia DNG; no declarar conformidad completa de esa etapa. Clipping de representación solo en exportación autorizada. Mantener máscaras para distinguir mediciones inválidas de valores finitos extrapolados. No ocultar operaciones del decodificador que no puedan evitarse.

RAW-RAD-006: G1/G2 separados hasta reconstrucción. `EQUAL_CHANNEL_MEAN` significa media aritmética de las estimaciones de ambos verdes al muestrear parches, no equilibrado automático. No cambiar ganancia/offset de verdes usando el diagnóstico de una sola captura. Flat-field/dark/defectos ópticos: operadores opcionales en coordenadas físicas y unidades definidas, antes de fusión cuando corresponda. Si no participaron en el ajuste, su aplicación exige evaluación de transferencia; no son pasos predeterminados.

## 5. Contrato con camera-calibrations

RAW-CAL-001: para la misma toma, reproducir los pasos 1–5 de `processing_history` hasta la CFA normalizada y la extracción de muestras. El paso `patch.sample_cfa` no es demosaicing: produce datos agregados de ajuste. No repetir Bradford D50→D65 sobre la imagen: esa operación del paso 6 actúa sobre las referencias de entrenamiento. El paso de ajuste del modelo tampoco se ejecuta en cada revelado.

RAW-CAL-002: conservar el ID de dominio del productor y recalcularlo cuando se disponga de todos sus campos, conforme a §7. El ID identifica convenciones, no números de negro/blanco, cámara, fase, versión de LibRaw ni exposición. Su coincidencia es necesaria para el contrato exacto, pero no suficiente; comprobar además geometría, estado de decodificación, metadatos y modo de lectura. Mantener huellas independientes de ejecución. Niveles efectivos distintos pueden ser compatibles si preservan la convención y respuesta relativa; un cambio de tipo de normalización requiere validación/conversión explícita. Para la misma toma exigir igualdad verificable.

RAW-CAL-003: la normalización de exposición del JSON es posterior al DCP y no sustituye esta normalización de códigos. Ganancias de WB medidas no se aplican aquí para reproducir el caso observado. `effective_fit_gains=[1,1,1]` documenta ajuste sin WB previo. La elección de neutral se delega al motor DCP.

## 6. Casos de prueba y criterios de aceptación

| ID | Prueba | Criterio |
|---|---|---|
| RAW-T01 | Vectores reales: 956.75 DN, 3750.46 DN, −2 DN | 0.25, 0.98, −2/3827; todos no saturados; tolerancia 1e-10 en float64 |
| RAW-T02 | Saturación exacta y superior; negro no nulo | Máscaras correctas; sin underflow de enteros |
| RAW-T03 | Cuatro fases, offsets impares, tamaños impares | Mapping y máscaras coincidentes con referencia sintética |
| RAW-T04 | Tabla pendiente vs ya aplicada, fixture de identidad | Prohibición de doble linealización |
| RAW-T05 | Denominadores diferentes y negro espacial | Aplicar fórmula aclarada; probar máximos espaciales, deltas H/V, fase y denominadores desiguales; solicitar fixture real discriminante |
| RAW-T06 | Misma toma de calibración | Repetir medias y `fit_rgb` con las ROI/estadístico exactos; geometría/recorte exportados; bloqueado sin NEF y verificación de rasterización |
| RAW-T07 | Otro RAW del mismo equipo y un RAF GFX | Compatibilidad por método y valores actuales; no copiar metadatos de D90 |
| RAW-T08 | Monocromo, X-Trans, RGB lineal, DNG con opcodes desconocidos | Clasificación correcta o error explícito; sin demosaicing incorrecto |

H02 se completa con adaptador de decodificación e inspector; H03 con tests sintéticos y vectores float64. La validación científica por cámara requiere archivos de muestra reales y revisión de semántica. Referencias: Adobe, Digital Negative Specification, capítulos 5–7, https://www.adobe.com/support/downloads/dng/dng_sdk.html ; rawpy API https://letmaik.github.io/rawpy/api/rawpy.RawPy.html ; Burggraaff et al. (2019), *Standardized spectral and radiometric calibration of consumer cameras*, DOI 10.1364/OE.27.019075 (PDF del proyecto); Akkaynak et al. (2014), DOI 10.1364/JOSAA.31.000312; Karaimer y Brown (2016), PDF del proyecto.

## 7. Identificador de dominio y huella de calibración

Fuente: `calibration_json_technical_reference.md`, §§2–3, que documenta `characterization_manifest/raw_domain.py`. Canonicalización Python exacta:

```python
import hashlib, json


def canonical_hash(obj):
    return hashlib.sha256(
        json.dumps(
            obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    ).hexdigest()


convention = {
    "source_kind": source_kind,  # RAW o TIFF
    "channel_layout": channel_layout,
    "decoder": "rawpy" if source_kind == "RAW" else "tifffile",
    "normalization_policy": "dng_per_plane_max_black",
    "normalization_type": norm_type,
    "radiometric_mode": rad_mode,
    "negative_clipping": False,
    "green_merge": green_merge,
    "fit_input_domain": "linear_camera_rgb_unbalanced",
}
layout_tag = "bayer" if channel_layout == "CFA" else channel_layout.lower()
raw_domain_id = f"{layout_tag}_{rad_mode.lower()}_{norm_type}_{canonical_hash(convention)[:8]}_v1"
```

Sin captura RAW en contexto, `unavailable_raw_domain_v1`. No adivinar `rad_mode` si no puede reconstruirse inequívocamente. `allow_nan=False` es una restricción de seguridad del consumidor; para datos finitos no cambia los bytes del productor. La serialización de floats debe preservar el comportamiento de Python (no sustituir por RFC 8785). El hash abreviado no es firma ni garantía de identidad. En el fixture D90 se ha recalculado `4497be84` y coincide.

Para `processing_fingerprint` usar el SHA-256 completo del objeto formado por `raw_domain_id`, `black_level`, `white_level`, `normalization`, `processing_history` (orden original), `reference_id` (ID de la referencia o null) y `model_id` (ID del modelo o null). No incluye toda la sesión ni bytes RAW/DCP: no es prueba de integridad global. Comparar por separado los hashes de recursos disponibles. En el fixture coincide `75a68a15aecbfc3dad216b6d52a348ca44e9c1691f56b22f65d4f0f3530f9be2`.

## 8. Ejemplo desigual y compatibilidad sin manifiesto

Negros [512,514,514,520], blancos [16383,16000,16000,15800] dan D=[15871,15486,15486,15280]. DN=[4479.75,4385.5,4385.5,4340] da 0.25 en cada fase; DN=b−2 da −2/D. Los vectores del productor se generan con los niveles de cada captura; los del D90 no discriminan esta política. Añadir tests locales para W exacto, W+1, negro espacial y tabla pendiente; no etiquetarlos como vectores exportados por el productor. El rango de normalización no equivale a clipping ni a profundidad efectiva de bits.

Sin manifiesto, aplicar una política radiométrica explícita derivada del RAW actual, identificada como `unverified`; no presentar las convenciones del productor como verificadas para un DCP externo. La presencia de un JSON completo permite la misma ruta RAW sin DCP externo; la revisión actual incluye el binario embebido. Véase integración de calibración.


## 9. Nuevos datos de captura y muestreo

RAW-DOM-006: en `calibration_raw.json` se conservan las convenciones radiométricas y los IDs anteriores; no cambia el dominio canónico. La nueva evidencia `patch_measurements[].geometry` contiene polígonos (x,y) RAW_VISIBLE, bounding box y área. Para reproducir fase usar `visible_origin` (ox,oy), `cfa_phase_offset_raw_full` y mapa CFA del decodificador; no aplicar dos desplazamientos de fase. Orientación solo después de reconstrucción o con transformación explícita. El fixture tiene origen (0,0), 4310×2868, GBRG; no cubre recortes impares. Para estadísticas exactas ver REC-061.

RAW-DOM-007: `acquisition.sensor_readout_mode`, `raw_bit_depth`, `raw_compression` son campos nuevos pero null en este NEF. No derivar modo o profundidad de white_level=3827. Registrar datos actuales y procedencia por campo; null es desconocido, no prueba de compatibilidad. `unit_id` y `session_id` siguen sin valor. El dominio y fingerprint recalculados coinciden, pero no cubren las nuevas referencias, geometrías, contexto ni bytes del DCP; conservar hash de manifiesto completo. Los tres vectores RAW siguen con negros cero y denominadores iguales: conservar fixtures sintéticos y solicitar casos reales discriminantes.
