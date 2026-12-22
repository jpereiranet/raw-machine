# Contrato de lectura del manifiesto `*.calibration.json` para el futuro revelador RAW

**Esquema objetivo:** `characterization-manifest-1.0.schema.json` (JSON Schema Draft 2020-12)  
**Ámbito:** Interoperabilidad `camera-calibrations` → revelador RAW externo. El manifiesto puede acompañar a un DCP externo o contener los bytes del DCP evaluado.

---

## 1. Principio rector

El revelador RAW debe poder cargar un `.dcp` sin manifiesto (modo estándar DNG). El manifiesto documenta la evaluación de un DCP, disponible como archivo externo o incorporado en el JSON, y describe:

1. **El dominio exacto** en el que se ajustó el perfil (`raw_domain` y `processing_history`).
2. **Las convenciones reales del proyecto** (normalización por plano CFA, orientación de matrices, espacio de referencia).
3. **Las estimaciones objetivas sobre muestras acromáticas** (`white_balance`, `tonal_response`, `exposure_normalization`), estrictamente separadas de cualquier curva artística o TRC incrustada en el DCP.
4. **Reglas deterministas de aplicabilidad** (`applicability` y `corrections`) para impedir dobles correcciones.

---

## 2. Convenciones exactas exportadas por `camera-calibrations`

### 2.1. Dominio RAW y normalización (`raw_domain`)
El proyecto utiliza por defecto la normalización prescrita por **Adobe DNG 1.7.1.0 (p. 99)**:

$$u_p = \frac{L(d_p) - b_p}{W_{\text{plano}(p)} - \max_{\text{plano}(p)}(b)}$$

- **`raw_domain.normalization.type`**:
  - `"common_denominator"` si los cuatro planos `["R", "G1", "G2", "B"]` comparten el mismo denominador efectivo (`common_denominator_dn`).
  - `"per_plane_denominator"` si `WhiteLevel` o `BlackLevel` difieren entre planos CFA; en ese caso deben leerse las cuatro entradas de `effective_denominator_per_plane_dn`.
- **`raw_domain.negative_clipping`**: `false` en flujo científico; el muestreo conserva valores negativos tras la sustracción del negro.
- **`raw_domain.cfa_phase_offset_raw_full`**: `[phase_x, phase_y]` para alinear `RAW_FULL` con `cfa_pattern_visible` (incluso cuando `visible_origin` tiene desplazamiento impar).
- **`raw_domain.black_level.origin` / `white_level.origin`**: distingue `"file"` (tags DNG), `"libraw_inferred"` (RAW nativos NEF/CR3/ARW/CR2/RAF vía `rawpy`/LibRaw) o `"unknown"`.

### 2.2. Convención de vectores y matrices
- **`color_characterization.vector_convention`**: `"row"` ($\mathbf{XYZ} = \mathbf{RGB}_{\text{fila}} \cdot \mathbf{M}$), propia del ajuste en Etapa 07.
- **`profile.matrices.*`**: `"vector_convention": "column"` según Adobe DNG 1.7.1.0:
  - `ColorMatrix1/2`: $\mathbf{XYZ} \to \mathbf{RGB}_{\text{cam\_ref}}$
  - `ForwardMatrix1/2`: $\mathbf{RGB}_{\text{cam\_ref\_WB}} \to \mathbf{XYZ}_{D50}$ cumpliendo $\mathbf{FM} \cdot [1, 1, 1]^T = \mathbf{W}_{D50}$.

### 2.3. Separación entre `ProfileToneCurve` del DCP y `tonal_response`
- **`profile.tone_curve`**: audita el tag `50940` realmente serializado en el `.dcp` (`present`, `mode`, `identity_verified`, `max_deviation_from_linear`).
- **`tonal_response` / `exposure_normalization`**: se calculan **siempre de forma objetiva sobre los parches acromáticos**, evaluando el `.dcp` **sin** `ProfileToneCurve` ni `ProfileLookTable` (`evaluated_with_profile_tone_curve: false`, `evaluated_with_baseline_exposure_offset: false`).
- De este modo, si un usuario diseña una curva `ACR_DEFAULT` o `SRGB` en el panel de perfil (Etapa 08b), dicha curva nunca contamina la estimación de exposición residual o respuesta acromática del manifiesto.

---

## 3. Reglas de ejecución obligatorias en el revelador

1. **Verificación de identidad del perfil:** Decodificar el DCP incorporado cuando exista, o cargar el DCP externo correspondiente. Comprobar que el SHA-256 de sus bytes coincide exactamente con `profile.sha256` y `applicability.profile_sha256`. Si difiere, rechazar la aplicación de `corrections`.
2. **Compatibilidad de dominio:** Verificar `raw_domain.id` y la cadena `processing_history`. Nunca copiar `black_level.effective_dn` de la carta a una nueva captura sin comprobar compatibilidad de modo/ISO/cámara; usar los metadatos de la nueva captura bajo la misma política (`future_policy`).
3. **Prevención de doble corrección:**
   - **Balance de blancos (`white_balance`):** `application_stage = "supply_neutral_to_dcp_evaluator_once"`. Introducir `measured_neutral` (o el WB medido en la escena) como `CameraNeutral` al evaluar el DCP; **no** multiplicar además los RGB por `measured_gains` si el evaluador ya aplica $D = \operatorname{diag}(\text{ReferenceNeutral})^{-1}$ antes de `ForwardMatrix`.
   - **Exposición residual (`exposure_normalization`):** `reusable_for_other_captures = false`. Solo es aplicable tras verificar condiciones de sesión (`application_policy`), después de la transformación cromática a `xyz_d50_relative` y **una sola vez** (`apply_once: true`), sin duplicar `DCP_BaselineExposureOffset` si figura en `already_incorporated_in`.
   - **No autoaplicar diagnósticos:** Cualquier bloque con `application_policy` igual a `"diagnostic_only"` (`green_balance`, `radiometric_linearization`, `noise_statistics`, `spatial_diagnostics`, ajuste `affine`/`power`) **no** debe ejecutarse como transformación de imagen.
   - **Curva tonal monótona candidata (`tone_correction` en modo `extended`/`experimental`):** si `status == "estimated"`, `nodes_xy` cubre estrictamente el dominio observado `domain_x = [x_min, x_max]` sin inventar extremos `(0, 0)` ni `(1, 1)` (`interpolated_endpoints: false`). Se aplica multiplicando `(X, Y, Z)` por `T(Y)/Y` para conservar la cromaticidad `(x, y)`. Cuando `tone_correction` está activo como candidato (`full_tone_curve_replacing_exposure_gain`), sustituye a `exposure_gain_residual` (nunca aplicar ambos).
   - **Modelo de ruido provisional (`noise_statistics.model_fit` en modo `experimental`):** utiliza el identificador `single_capture_patch_variance_fit` con `temporal_noise_isolated: false` y `application_policy: "diagnostic_only"`. Respeta las unidades de `signal_domain` (`a' = k·a`, `b' = k²·b` bajo reescalado `s' = k·s`) y no debe interpretarse como ruido de lectura temporal verificado.
4. **Valores ausentes:** No sustituir un dato ausente o `null` por `0` ni por identidad. Los bloques de evidencia pueden declarar un `status` (`unavailable`, `insufficient_data`, `not_established`, `not_required`, `not_requested`); los campos individuales no necesariamente lo incluyen. Los documentos anteriores pueden carecer de los campos añadidos a continuación.

---

## 4. Ampliaciones del CAL y lectura de sus campos

El selector **CAL** de `9.1` escribe un único JSON: genera y evalúa un DCP temporal, incorpora sus bytes y elimina el archivo temporal. La exportación DCP independiente y las vías CLI/MCP que generan un manifiesto asociado a un DCP externo mantienen sus propios comportamientos. El esquema sigue siendo `1.0.0`; los campos nuevos no están garantizados en manifiestos anteriores ni en todas las vías de generación.

### 4.0. Versiones de esquema admitidas

El revelador lee `schema_version` `1.0.x`, `1.1.x`, `1.2.x` y `1.3.x`. El esquema `1.3.x` añade `manifest_stage` y `prepared_dataset`. Solo se admite `manifest_stage: "final"` (archivo `.cal`); `"colorimetry"` (archivo `.col`) es un intercambio parcial sin perfil y se rechaza al cargar. `prepared_dataset` se conserva en el documento, pero no se aplica ni se usa para reajustar modelos.

### 4.1. DCP incorporado y tablas HueSatMap

- `profile.storage == "embedded_base64"` identifica la variante con DCP incorporado. `profile.embedded_dcp_base64` contiene los bytes completos codificados en Base64. Decodificarlos y verificar su SHA-256 antes de utilizarlos. `profile.file` y `test_vectors[*].dcp_file` pueden contener el nombre del archivo temporal; en esta variante no indican que exista un archivo junto al JSON.
- `profile.hue_sat_map.present` indica la presencia de la primera tabla. `dims` conserva sus dimensiones en orden `[H, S, V]`; `encoding` es el valor de codificación del perfil y puede ser `null`.
- `profile.hue_sat_map.maps` contiene cada tabla disponible, identificada por `illuminant_slot` (1, 2 o 3). Cada entrada incluye `dimensions_hsv: [H, S, V]`, `encoding` y `values`, un array anidado de forma `[V][H][S][3]`. Los componentes son, en orden, desplazamiento de tono en grados, factor de saturación y factor de valor. `axis_order` y `components` hacen explícito ese orden. Las dimensiones HSV y el orden del array son diferentes.
- Una lista `maps` vacía indica que no se extrajeron tablas; la ausencia de `maps` en archivos antiguos no prueba que el DCP carezca de ellas. Para una reproducción completa, el DCP verificado sigue siendo la referencia de sus bytes y etiquetas.

### 4.2. Contexto efectivo de evaluación

`profile.evaluator_effective_camera_neutral` y `profile.evaluator_camera_neutral_source` registran el neutral y su procedencia. `profile.evaluator_context` registra `source_white_xyz`, `target_cct`, la matriz `analog_balance` y su fuente, la matriz `camera_calibration` y su fuente, además de los indicadores `apply_hue_sat_map`, `apply_look_table`, `apply_tone_curve` y `apply_baseline_exposure_offset`.

En la implementación actual, el evaluador del manifiesto usa `analog_balance` identidad por defecto. La calibración de cámara es `CameraCalibration1` si existe o identidad en caso contrario. `target_cct: null` significa que no se solicitó interpolación por temperatura y se usa el primer conjunto. Estas identidades son valores efectivos explícitos del evaluador, no una inferencia de que los metadatos de la captura sean identidad. El neutral derivado utiliza la calibración de cámara efectiva. La evaluación científica aplica HueSatMap y excluye LookTable, curva tonal y desplazamiento de exposición.

### 4.3. Parches, referencia y recorte

- `patch_measurements[*].geometry` reproduce la geometría guardada por el muestreo; puede incluir `sampling_polygon`, `bounding_box` y `sampling_area_pixels`. Debe interpretarse con la geometría y los espacios de coordenadas de la captura; no se deben deducir regiones ausentes.
- `reference_target.patches` contiene los parches de la referencia original, identificados por `patch_id`. Cada entrada puede incluir `xyz`, `lab`, `xyz_original`, `xyz_scale_original`, incertidumbres y campos originales. La escala de `xyz` se declara en `reference_target.xyz_scale`; el blanco, iluminante y observador se indican en `reference_target`. Los valores pueden ser `null` si la referencia no los proporcionó. No se debe asociar un parche únicamente por su posición en la lista.
- `patch_measurements[*].sampling_estimator` identifica el estimador. `trim_proportion_per_tail` es la proporción configurada por cola; `effective_trim_proportion_per_tail` es un objeto por canal con la fracción realmente retirada por cada cola: `floor(n × proporción) / n`, siendo `n` el número de muestras válidas del canal. Puede ser `null` si no se utilizó `trimmed_mean`, no se registró la proporción o no hay muestras. Las mediciones antiguas no contienen necesariamente el parámetro: no debe suponerse el valor por defecto actual.

### 4.4. Vectores y metadatos de captura

En `test_vectors`, el nivel `camera_rgb_to_xyz` puede incluir los casos sintéticos `synthetic_negative_rgb` y `synthetic_above_one_rgb`, además de parches representativos. Cada caso contiene `input_camera_rgb` y `expected_xyz_d50`; la tolerancia y el contexto de evaluación figuran en el bloque. Estos resultados describen el evaluador registrado, sin probar por sí solos conformidad de otro revelador.

`acquisition.session_id` y `device.unit_id` son identificadores opcionales. La anonimización suprime `unit_id`. `acquisition.sensor_readout_mode`, `raw_bit_depth` y `raw_compression` pueden ser `null`: el contrato actual de captura no garantiza su extracción. `acquisition.raw_mode` describe el formato del archivo y no debe confundirse con el modo de lectura del sensor. Un valor desconocido no demuestra compatibilidad entre capturas.
