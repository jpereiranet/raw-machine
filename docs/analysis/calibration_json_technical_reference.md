# Referencia Técnica Complementaria del Manifiesto `*.calibration.json`

**Propósito:** Aclarar los 12 puntos críticos, altos y medios solicitados para el diseño e interoperabilidad del futuro procesador RAW externo, contrastados exactamente contra la implementación vigente de `camera-calibrations`.  
**Documento hermano:** [`calibration_json_consumer_contract.md`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/docs/contracts/calibration_json_consumer_contract.md)  
**Esquema JSON:** [`characterization-manifest-1.0.schema.json`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/schemas/characterization-manifest-1.0.schema.json)

---

## Resumen de disponibilidad actual en el JSON

| Prioridad | Tema | Estado en `*.calibration.json` (v1.0.0) |
| :--- | :--- | :--- |
| **Crítica** | Normalización con negros y denominadores desiguales | **Exportado y aplicado** en [`normalization.py`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/raw/normalization.py#L148-L166) y `raw_domain.normalization` |
| **Crítica** | Generación de `raw_domain.id` | **Exportado** en [`raw_domain.py`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/raw_domain.py#L173-L190) |
| **Crítica** | Cálculo de `processing_fingerprint` | **Exportado** en [`raw_domain.py`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/raw_domain.py#L249-L260) |
| **Crítica** | Contexto efectivo del evaluador DCP (`AB`, `CC`, escala) | **Parcial**: `CameraNeutral` y matrices en `profile`; `AB`/`CC` son identidad $I_3$ en ajuste (`CameraCalibration1/2` no se serializan en DCP) |
| **Crítica** | Vectores *golden* con negros $\neq 0$ y denominadores desiguales | **Implementado** en `test_vectors` (`raw_to_canonical`) |
| **Alta** | Coordenadas y máscaras ROI por parche | **En sesión (`MeasurementDataset`), no copiado aún al JSON** (`patch_measurements[]`) |
| **Alta** | Fracción de recorte de `trimmed_mean` | **Fijo por defecto (`0.05` por cola en `SamplingConfig`), no serializado aún al JSON** |
| **Alta** | `XYZ` y `Lab` de referencia completos por parche | **Solo `reference_y` en `patch_measurements[]`; `XYZ`/`Lab` completos residen en `ReferenceDataset`/`PreparedCalibrationDataset`** |
| **Alta** | Criterios de selección y autorización tonal | **Implementado y exportado** en [`tonal_response.py`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/tonal_response.py) + `corrections` |
| **Alta** | Vectores DCP para negativos, saturados y $>1.0$ | **Parcial**: `raw_to_canonical` incluye negativos y `0.98`; `camera_rgb_to_xyz` usa parches reales de la carta |
| **Media** | Modo de lectura, profundidad efectiva y compresión RAW | **Parcial**: `acquisition.raw_mode` guarda `file_format` (`NEF`/`DNG`/etc.); `raw_type`/compresión viven en `LibRawMetadata` pero no se exportan aún |
| **Media** | Condiciones de sesión e identificador de unidad de cámara | **Parcial**: `iso`, `exposure_time_s`, `aperture_f_number`, `focal_length_mm`, `lens_model`, `session_id`, `illuminant`; `device.unit_id` es `null` |

---

## Prioridad Crítica

### 1. Fórmula exacta de normalización cuando los denominadores y negros difieren entre canales

Implementación normativa en [`normalize_sensor_codes`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/raw/normalization.py#L118-L178) siguiendo **Adobe DNG 1.7.1.0 (p. 99)**:

1. **Linealización previa (si existe `LinearizationTable` DNG):**
   $$L(d_{y,x}) = \text{LUT}[\min(d_{y,x},\, \text{len}(\text{LUT}) - 1)]$$
   En RAW nativos vía `rawpy`/LibRaw sin tabla DNG, $L(d_{y,x}) = d_{y,x}$.
2. **Negro efectivo por píxel $(y, x)$:**
   $$b_{y,x} = b_{\text{base}}(y \bmod R_y,\, x \bmod R_x) + \Delta_H(x) + \Delta_V(y)$$
   donde $b_{\text{base}}$ es escalar o matriz $2\times 2$ repetida (`BlackLevelRepeatDim`), y $\Delta_H, \Delta_V$ corresponden a `BlackLevelDeltaH` y `BlackLevelDeltaV` (cuando existen).
3. **Máximo de negro por plano CFA:**
   Para cada posición de repetición del patrón `WhiteLevel` (típicamente $2\times 2$ para Bayer `R, G1, G2, B`):
   $$b_{\max}(p) = \max_{(y, x) \in \text{plano}(p)} b_{y,x}$$
   Si `black_level_delta_h` y `black_level_delta_v` son nulos, $b_{\max}(p) = b_p$ directamente.
4. **Denominador efectivo por plano (`raw_domain.normalization.effective_denominator_per_plane_dn`):**
   $$D_p = W_p - b_{\max}(p)$$
   con la condición obligatoria $D_p > 0$.
5. **Señal lineal normalizada sin recorte inferior (`negative_clipping: false`):**
   $$u_{y,x} = \frac{L(d_{y,x}) - b_{y,x}}{W_{\text{plano}(y,x)} - b_{\max}(\text{plano}(y,x))}$$
   - Los valores $u_{y,x} < 0$ (ruido por debajo del negro) **se conservan** (`clip_high=False` por defecto en muestreo científico).
   - Los valores $u_{y,x} > 1$ **no se recortan** en el array de señal; la máscara booleana de saturación se mantiene aparte:
     $$\text{saturated}_{y,x} \iff L(d_{y,x}) \ge W_{\text{plano}(y,x)}$$

- **Criterio de `type` en `raw_domain.normalization`:**
  - `"common_denominator"` si los 4 planos `["R", "G1", "G2", "B"]` existen y $\max_p D_p - \min_p D_p \le 10^{-9}$. En ese caso `common_denominator_dn` contiene ese valor escalar y `is_common_denominator: true`.
  - `"per_plane_denominator"` si los denominadores difieren entre planos (`common_denominator_dn: null`, `is_common_denominator: false`). El revelador debe usar **siempre** el diccionario `effective_denominator_per_plane_dn` plano por plano.

---

### 2. Especificación exacta de cómo se genera `raw_domain.id`

Definido en [`audit_raw_domain`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/raw_domain.py#L173-L190).  
**Importante:** `raw_domain.id` depende **únicamente de las convenciones del pipeline**, **no** de los valores numéricos concretos de negro/blanco de una toma ni del número de serie/archivo. Así, dos capturas procesadas bajo el mismo contrato comparten `raw_domain.id`.

1. Se construye el diccionario `canonical_convention`:
   ```python
   canonical_convention = {
       "source_kind": source_kind.value,               # "RAW" o "TIFF"
       "channel_layout": cap.channel_layout,           # p.ej. "CFA" o "RGB"
       "decoder": "rawpy" if RAW else "tifffile",
       "normalization_policy": "dng_per_plane_max_black",
       "normalization_type": norm_type,                # "common_denominator" | "per_plane_denominator" | "unknown"
       "radiometric_mode": rad_mode,                   # "NORMALIZED_LINEAR" | "BLACK_SUBTRACTED" | "RAW_DN"
       "negative_clipping": False,
       "green_merge": green_merge,                     # p.ej. "EQUAL_CHANNEL_MEAN"
       "fit_input_domain": "linear_camera_rgb_unbalanced",
   }
   ```
2. Se serializa en JSON canónico UTF-8 (`sort_keys=True, separators=(",", ":"), ensure_ascii=False`) y se calculan los primeros 8 caracteres hexadecimales del SHA-256:
   $$\text{conv\_digest} = \text{SHA256}(\text{canonical\_json}(\text{canonical\_convention}))[:8]$$
3. Se forma la etiqueta de layout:
   `layout_tag = "bayer"` si `channel_layout == "CFA"`, o `channel_layout.lower()` en otro caso.
4. Resultado:
   ```text
   <layout_tag>_<radiometric_mode.lower()>_<norm_type>_<conv_digest>_v1
   ```
   Ejemplo: `bayer_normalized_linear_common_denominator_a1b2c3d4_v1`.  
   Si no hay `raw_capture` en el contexto, `raw_domain.id` vale `"unavailable_raw_domain_v1"`.

---

### 3. Procedimiento de cálculo de `processing_fingerprint`

Definido en [`raw_domain.py`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/raw_domain.py#L248-L260).  
A diferencia de `raw_domain.id`, `processing_fingerprint` es la **huella SHA-256 completa (64 hex)** de la instancia exacta de calibración (incluyendo niveles efectivos, historial de pasos, referencia y modelo ajustado):

```python
fp_payload = {
    "raw_domain_id": raw_domain_id,
    "black_level": raw_domain["black_level"],
    "white_level": raw_domain["white_level"],
    "normalization": raw_domain["normalization"],
    "processing_history": history,
    "reference_id": reference_dataset.reference_id if reference_dataset else None,
    "model_id": fitted_model.model_id if fitted_model else None,
}
processing_fingerprint = hashlib.sha256(
    json.dumps(fp_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
).hexdigest()
```

El revelador puede usar `processing_fingerprint` para verificar reproducibilidad exacta de la sesión, y `raw_domain.id` para verificar compatibilidad de arquitectura del pipeline entre capturas distintas.

---

### 4. Contexto efectivo del evaluador DCP: `AnalogBalance`, `CameraCalibration` y convenciones de escala

El evaluador normativo de referencia es [`evaluate_dcp_profile`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/profiles/dcp/renderer.py#L102-L183) (DNG 1.7.1.0, Cap. 6, pp. 99–104), invocado desde [`evaluate_dcp_scientific`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/dcp_bridge.py#L235-L250) con:
- `apply_hue_sat_map = True`
- `apply_look_table = False`
- `apply_tone_curve = False`
- `apply_baseline_exposure_offset = False`

**Ecuaciones matriciales exactas (vectores columna en DNG):**
1. **`XYZtoCamera` (`dng_xyz_to_camera`):**
   $$\mathbf{XYZtoCamera} = \mathbf{AB} \cdot \mathbf{CC} \cdot \mathbf{CM}$$
2. **Neutro efectivo (`dng_camera_neutral`):**
   - Si se suministra `ProfileContext.camera_neutral`, se usa directamente (`evaluator_camera_neutral_source: "profile_context"`).
   - En caso contrario (caso estándar en exportación), se calcula a partir de `ColorMatrix1` y del blanco fuente efectivo (`source_white_xyz`, normalmente `fitted_model.reference_white_xyz` o D50):
     $$\mathbf{CameraNeutral} = \mathbf{AB} \cdot \mathbf{CC} \cdot \mathbf{CM}_1 \cdot \mathbf{W}_{\text{src}}$$
3. **Transformación `CameraToXYZ_D50` (`dng_camera_to_xyz_d50_matrix`):**
   - **Con `ForwardMatrix` (el caso estándar de los DCP exportados por `camera-calibrations`):**
     $$\mathbf{ReferenceNeutral} = (\mathbf{AB} \cdot \mathbf{CC})^{-1} \cdot \mathbf{CameraNeutral}$$
     $$D = \operatorname{diag}\!\left(\frac{1}{\text{ReferenceNeutral}_R},\, \frac{1}{\text{ReferenceNeutral}_G},\, \frac{1}{\text{ReferenceNeutral}_B}\right)$$
     $$\mathbf{CameraToXYZ\_D50} = \mathbf{FM} \cdot D \cdot (\mathbf{AB} \cdot \mathbf{CC})^{-1}$$
   - **Sin `ForwardMatrix` (fallback):**
     $$\mathbf{CameraToXYZ\_D50} = \mathbf{CA}_{\text{Bradford}}(\mathbf{W}_{\text{src}} \to \mathbf{W}_{D50}) \cdot (\mathbf{AB} \cdot \mathbf{CC} \cdot \mathbf{CM})^{-1}$$
4. **Aplicación a `RGB` de cámara en formato fila ($N\times 3$):**
   $$\widehat{\mathbf{XYZ}}_{D50} = \mathbf{RGB}_{\text{cam}} \cdot (\mathbf{CameraToXYZ\_D50})^T$$

**Valores efectivos de `AB` y `CC` en `camera-calibrations`:**
- En [`ProfileExporter`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/profiles/exporter.py) y [`evaluate_dcp_scientific`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/dcp_bridge.py#L235-L250), tanto **`AnalogBalance` (`AB`)** como **`CameraCalibration` (`CC`)** se fijan a la identidad **$I_3$** cuando no se pasan explícitamente en `ProfileContext` / `DCPProfile` (el escritor de DCP actual no serializa tags `CameraCalibration1/2`, por lo que `dcp.camera_calibration_1` es `None` y equivale a $I_3$).
- **Convención de escala:** los valores `RGB` de entrada están en escala normalizada $[0, 1]$ relativa al nivel blanco (`W_p - b_max(p)`), y los `XYZ` de salida están en escala relativa $Y_{\mathbf{W}_{D50}} = 1.0$ (`D50_WHITE_XYZ ≈ [0.9642, 1.0, 0.8249]`), cumpliendo $\mathbf{FM} \cdot [1, 1, 1]^T = \mathbf{W}_{D50}$.
- **Nota importante de cuantización DCP:** al escribir el `.dcp` en disco ([`writer.py`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/profiles/dcp/writer.py)), las matrices se codifican como `SRATIONAL` con denominador `10000`, introduciendo una cuantización máxima de $\sim 5 \times 10^{-5}$ por coeficiente respecto al modelo continuo en `float64`.

---

### 5. Vectores de prueba con niveles de negro distintos de cero y denominadores desiguales

En [`validation.py`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/validation.py#L286-L332), el nivel 1 (`raw_to_canonical`) genera automáticamente vectores a partir de `raw_domain.black_level.effective_dn` y `raw_domain.normalization.effective_denominator_per_plane_dn` en orden `["R", "G1", "G2", "B"]`:
- **`mid_signal_nominal`:** $d_p = b_p + 0.25\,D_p \implies u_p = 0.25$
- **`near_saturation`:** $d_p = b_p + 0.98\,D_p \implies u_p = 0.98$
- **`negative_under_black_domain_edge`:** $d_p = b_p - 2.0 \implies u_p = -2.0 / D_p$

**Ejemplo numérico ilustrativo con negros y denominadores desiguales:**
Supongamos `black_level.effective_dn = {"R": 512, "G1": 514, "G2": 514, "B": 520}` y `white_level.effective_dn = {"R": 16383, "G1": 16000, "G2": 16000, "B": 15800}`:
- Denominadores: `D_R = 15871`, `D_G1 = 15486`, `D_G2 = 15486`, `D_B = 15280` (`normalization.type = "per_plane_denominator"`).
- Vector `mid_signal_nominal`:
  - `input_decoded_cfa_dn`: `[4479.75, 4385.5, 4385.5, 4340.0]`
  - `expected_linear_cfa_normalized`: `[0.25, 0.25, 0.25, 0.25]`
- Vector `negative_under_black_domain_edge` ($d_p = b_p - 2$):
  - `input_decoded_cfa_dn`: `[510.0, 512.0, 512.0, 518.0]`
  - `expected_linear_cfa_normalized`: `[-2/15871, -2/15486, -2/15486, -2/15280] ≈ [-0.00012602, -0.00012915, -0.00012915, -0.00013089]`

---

## Prioridad Alta

### 6. Coordenadas y máscaras ROI utilizadas para medir cada parche

En la etapa de muestreo ([`sampler.py`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/sampling/sampler.py#L226-L241) y [`geometry`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/sampling/sampler.py#L378-L382)):
- El detector de carta proyecta polígonos de muestreo en el sistema **`RAW_VISIBLE`** (`target_detection.coordinate_system == CoordinateSpace.RAW_VISIBLE`).
- Cada parche almacena en `PatchMeasurement.geometry`:
  - `sampling_polygon`: lista de vértices `[[x, y], ...]` en coordenadas `RAW_VISIBLE`.
  - `bounding_box`: `[x_min, y_min, x_max, y_max]` recortado al tamaño visible `visible_size = (W, H)`.
  - `sampling_area_pixels`: número de píxeles dentro de la máscara poligonal antes de separar planos CFA.
- Al extraer muestras, `extract_masked_pixels` suma `visible_origin = (ox, oy)` para convertir de `RAW_VISIBLE` a **`RAW_FULL`**, y `extract_patch_channel_samples` clasifica cada píxel según `(y % 2, x % 2)` con el `CfaLayout` alineado a `RAW_FULL`.
- **Estado en el JSON actual:** `builder.py` no copia todavía `geometry` dentro de cada entrada de `patch_measurements[]` (sí usa internamente `item.geometry` para las correlaciones espaciales de `green_balance` en modo `extended`). Si tu revelador necesita replicar la ROI exacta sobre la imagen RAW para pruebas de $\Delta \mathbf{c}_D = \overline{\mathbf{c}}_{\text{demosaic}} - \overline{\mathbf{c}}_{\text{CFA}}$, habría que añadir `"geometry": item.geometry` en `_build_patch_measurements` (junto con `visible_origin`, ya presente en `raw_domain.visible_origin`).

---

### 7. Fracción de recorte empleada en el estadístico `trimmed_mean`

En [`SamplingConfig`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/sampling/schemas.py#L48-L51) y [`trimmed_mean`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/sampling/robust.py#L48-L60):
- El valor por defecto es **`trim_proportion = 0.05`** (recorte simétrico bilateral: **5 % inferior y 5 % superior**, es decir, 10 % total descartado tras ordenar los píxeles válidos no saturados del canal).
- Fórmula exacta: $k = \lfloor n \cdot p \rfloor$; si $k = 0$ o $2k \ge n$, devuelve la media simple; en caso contrario devuelve la media del segmento ordenado `arr[k : n - k]`.
- Por defecto `SamplingConfig.estimator` es `"mean"` (media simple tras excluir saturados). Si se selecciona `"trimmed_mean"`, `raw_domain.sampling_estimator` lo refleja como `"trimmed_mean"`, aunque `trim_proportion` no se serializa como campo numérico separado en el JSON actual.

---

### 8. Valores `XYZ` y `Lab` de referencia completos por parche

- En el JSON actual (`patch_measurements[]`), cada parche exporta únicamente **`reference_y`** (luminancia relativa `Y` en el espacio objetivo de `prepared_dataset`, típicamente `D50_ADAPTED_XYZ` con $Y_W = 1.0$).
- Los tripletes completos **`XYZ` de referencia** (`prepared_dataset.xyz_matrix` y `source_xyz_matrix`) viven en `PreparedCalibrationDataset` y `ReferenceDataset`, y se utilizan en memoria dentro de [`validation.py`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/validation.py) para calcular $\Delta E_{00}$, $\Delta E_{76}$, $\Delta L^*$, `V1`–`V5` y vectores *golden* `camera_rgb_to_xyz`.
- Los valores **`Lab` de referencia** no se almacenan en la tabla `patch_measurements[]` del manifiesto; se derivan al vuelo mediante `xyz_to_lab(xyz_d50, D50_WHITE_XYZ)` usando el blanco D50 de `profiles.dcp.matrices.D50_WHITE_XYZ` (observador CIE 1931 $2^\circ$, escala $Y=1.0$).

---

### 9. Criterios de selección y autorización de correcciones tonales

Implementados de forma determinista en [`analyze_objective_tonal_response`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/tonal_response.py#L553-L645) usando únicamente muestras acromáticas válidas ($C^*_{ab} \le 8.0$, no saturadas, $Y_{\text{ref}} > 10^{-4}$, mínimo `min_neutral_patches = 3`):

1. **Evaluación previa obligatoria sin TRC del perfil:** el DCP se evalúa con `apply_tone_curve=False` y `apply_look_table=False`.
2. **Regla de intervención mínima suficiente:**
   - **`identity`** si simultáneamente $\text{RMSE}_Y \le 0.008$ (`identity_max_abs_y_rmse`) **y** $\max |\Delta L^*| \le 1.0$ (`identity_max_abs_l_star`). En este caso `exposure_normalization` queda `status="not_required"`, `application_policy="forbidden"`.
   - **`scalar_gain`** ($f(x) = k\,x$, ajuste por mínimos cuadrados ponderados al origen $w_i = 1 / \max(Y_i, 0.02)^2$, o Huber IRLS si `gain_weighting="huber"`) si no cumple identidad pero tras aplicar $k$ cumple $\text{RMSE}_Y \le 0.015$ (`gain_max_abs_y_rmse`) **y** $\max |\Delta L^*| \le 1.8$ (`gain_max_abs_l_star`). En este caso `exposure_normalization` toma `status="estimated"` y `application_policy="requires_confirmation"`, con `reusable_for_other_captures=false`.
   - **Curva monótona candidata (`pchip_monotone_candidate`, solo en modo `extended` / `experimental`):** si ni `identity` ni `scalar_gain` cumplen los umbrales anteriores, se intenta ajustar un `PchipInterpolator` monótono (con proyección isotónica PAVA si hay inversiones locales) siempre que:
     - existan al menos `min_curve_levels = 6` niveles neutros distintos (agrupando duplicados por luminancia),
     - el rango dinámico cumpla $Y_{\max} - Y_{\min} \ge 0.15$ y $x_{\max}/x_{\min} \ge 2.0$,
     - y la curva reduzca el error en validación cruzada interior (LOOCV) o entrenamiento al menos un **25 %** (`curve_min_improvement_fraction = 0.25`) respecto a `scalar_gain`.
   - Si cumple todo, `tone_correction` recibe `status="estimated"`, `application_policy="candidate"` (sin inventar nodos `(0, 0)` ni `(1, 1)`), y en `corrections` se autoriza únicamente `full_tone_curve_replacing_exposure_gain` mientras `exposure_normalization.application_policy` pasa a `"forbidden"` (regla anti-doble-corrección).

---

### 10. Vectores DCP adicionales para valores negativos, saturados y superiores a uno

Estado actual en [`build_golden_vectors`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/validation.py#L276-L430):
- El **Nivel 1 (`raw_to_canonical`)** ya incluye explícitamente un caso borde negativo (`negative_under_black_domain_edge`: $b_p - 2.0$) y un caso próximo a saturación (`0.98`), comprobando que no haya clipping negativo ni saturación prematura.
- El **Nivel 2 (`camera_rgb_to_xyz`)** selecciona actualmente hasta 5 parches reales representativos del `prepared_dataset` (neutro más oscuro, neutro más claro y cromáticos más saturados). **No genera todavía** vectores sintéticos específicos con componentes `RGB < 0`, `RGB == 1.0` o `RGB > 1.0` para el evaluador DCP.
- **Comportamiento esperado del evaluador DCP (`evaluate_dcp_profile`)** si el revelador desea probar esos casos borde por su cuenta:
  - La transformación matricial lineal $\mathbf{RGB}_{\text{cam}} \cdot (\mathbf{CameraToXYZ\_D50})^T$ **no recorta** entradas negativas ni $> 1.0$ (es puramente lineal).
  - Si existe `HueSatMap`, las coordenadas HSV de ProPhoto RGB sí aplican protección numérica en la conversión RGB→HSV (los canales negativos o fuera de gamut pueden quedar acotados en saturación/valor según tabla HSV).

---

## Prioridad Media

### 11. Identificación del modo de lectura, profundidad efectiva y compresión RAW

- En el JSON actual, `acquisition.raw_mode` registra `CaptureMetadata.file_format` (por ejemplo `"NEF"`, `"DNG"`, `"CR2"`, `"ARW"`), no una cadena de profundidad/compresión como `"bayer_14bit_lossless"`.
- Sin embargo, la profundidad efectiva y el tipo de decodificación sí se reflejan indirectamente en:
  - `raw_domain.white_level.effective_dn` (p. ej. `16383` → 14 bits efectivos; `4095` → 12 bits efectivos; `65535` → 16 bits o reescalado),
  - `raw_domain.decoder` (`rawpy` / `libraw_version`),
  - `raw_domain.decoder_linearization_state` (`"linear_unless_table_required"`, `"linearization_table_applied_in_norm"`, `"libraw_unpacked_native_codes"`),
  - `raw_domain.dng_opcodes_uninterpreted`.
- Los campos de [`LibRawMetadata`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/raw/libraw_backend.py#L72-L105) (`raw_type`, `num_colors`, `color_desc`) ya existen en `RawCapture.libraw_metadata`, aunque aún no se serializan explícitamente dentro de `acquisition`.

---

### 12. Condiciones de sesión e identificación de la unidad de cámara

- **Campos actualmente exportados en `device` y `acquisition`** ([`builder.py`](file:///c:/Users/jose/PycharmProjects/GITHUB/camera-calibrations/src/camera_calibration/characterization_manifest/builder.py#L46-L86)):
  - `device`: `manufacturer` (`Make`), `model` (`Model`), `unique_camera_model` (tag DNG `UniqueCameraModel` si existe), `unit_id` (actualmente `null`: no se extrae número de serie EXIF de cuerpo/cámara por defecto para evitar exposición involuntaria de identificadores sensibles).
  - `acquisition`: `iso`, `exposure_time_s`, `aperture_f_number`, `focal_length_mm`, `lens_model`, `orientation`, `raw_mode`, `capture_datetime`, `session_id` y `illuminant` (`label`, `spd_measured`).
- **Política para reutilización en el revelador (`applicability`):** `session_corrections_require_verified_conditions` es siempre `true` y `unknown_condition_policy` es `"do_not_auto_apply"`. Cualquier dato ausente (`null`) en `iso`, `exposure_time_s`, `aperture_f_number` o `unit_id` impide verificar equivalencia de sesión entre capturas, por lo que las correcciones de sesión (`exposure_normalization`, `tone_correction`) requieren confirmación explícita o verificación externa del usuario.
