# Límites y comportamiento de los ajustes finos de WB y respuesta tonal

Este documento recoge los límites físicos, geométricos y numéricos observados al intentar corregir mediante carta desviaciones muy pequeñas de balance de blancos (WB) y exposición/tono, así como las mejoras matemáticas implementadas y los criterios de uso recomendados.

## 1. Acoplamiento entre WB y ajuste tonal

En la canalización colorimétrica (`compute_camera_to_xyz_d50_matrix`), cambiar el neutral de cámara (`camera_neutral`) modifica la matriz completa de cámara a `XYZ_D50`, incluida la luminancia relativa $Y$ de los parches. Por este motivo:

- Aplicar un nuevo WB de carta invalida el candidato tonal previo (`_drop_chart_tone` en `gui/main_window.py`) para evitar aplicar una ganancia o curva calculada sobre un estado colorimétrico distinto.
- El orden operativo correcto es **evaluar/aplicar primero el WB** (o conservar el del perfil/cámara si su ajuste es despreciable) y **estimar después el ajuste tonal**.

---

## 2. Balance de blancos (WB) con pocos parches

### Límites observados
- Sobre cartas como ColorChecker Classic solo se dispone de **6 parches neutrales** (`D06..D01`).
- Con desviaciones iniciales muy pequeñas, un ajuste L2 sin atenuación amplifica ruido o *flare* en los parches oscuros (`D06`, $Y \approx 0.03$) o queda sesgado por ligeras variaciones locales, pudiendo reducir mínimamente el error medio mientras eleva el `ΔE00` máximo o empeora algún parche cromático.

### Mejoras implementadas
- **Cálculo radiométrico en `float64` sobre CFA** (`estimate_chart_wb` en `measurement/wb_chart.py`), excluyendo individualmente parches saturados o con muestras inválidas.
- **Ponderación atenuada en sombras** (`clip(Y_ref / 0.18, 0.1, 1.0)`) y **pérdida robusta `soft_l1` (`f_scale=1.0`)** en coordenadas perceptuales `(a*, b*)` (`fit_profile_neutral` en `measurement/white_balance.py`).
- **Predicción global previa** (`predict_wb_delta_e_impact`) evaluando el cambio esperado de `ΔE00` medio y máximo sobre todos los parches de referencia disponibles, con aviso **`NO RECOMENDADO`** si empeora la media global.

---

## 3. Ajuste tonal (OECF) ante variaciones pequeñas (`≲ 0.10 EV`)

### Por qué un ajuste tonal muy fino puede empeorar el `ΔE00` medio global

Incluso con métricas radiométricas correctas, cuando la captura ya parte cerca de su exposición óptima (por ejemplo `|ΔEV| ≲ 0.07–0.10 EV` y `ΔE00` medio entre `1.0` y `1.5`), intentar forzar un ajuste tonal puede incrementar el `ΔE00` medio global (`p. ej. 1.54 → 2.04` o `1.5 → 1.6`). Se debe a cuatro causas estructurales:

1. **Asimetría espacial de muestreo (6 parches frente a 24):**
   Tanto la ganancia escalar como la curva PCHIP se ajustan **únicamente con la secuencia neutral** (`D06..D01`, ubicada en la fila inferior `D` de la ColorChecker Classic), mientras que el `ΔE00` global evalúa los **24 parches** (incluidos los 18 cromáticos de las filas `A–C`). Un gradiente de iluminación de apenas un 3–5 % entre la fila inferior y el centro de la carta hace que cuadrar la fila `D` desplace la luminancia de los 18 parches cromáticos y suba el `ΔE00` medio en `~0.3–0.5` unidades.
2. **Sobreajuste local de la interpolación PCHIP:**
   `build_tone_candidate` interpola exactamente cada nodo `(measured_y, reference_y)`. Con variaciones pequeñas entre grises (`±2–4 %` por ruido o iluminación no uniforme), la derivada local $dY_{\text{out}}/dY_{\text{in}}$ oscila entre nodos y perturba la luminancia de los parches cromáticos intermedios (comportamiento observado en pruebas iniciales con `1.5 → 1.6` ante un desvío de `0.07 EV`).
3. **Dominancia de $Y^2$ en mínimos cuadrados lineales (`fit_exposure`):**
   Minimizar $\sum_i (g Y_{m,i} - Y_{r,i})^2$ equivale a ponderar la razón de exposición de cada parche por $Y_{m,i}^2$. Así, `D01` ($Y \approx 0.90$) pesa ~22× más que `D04` ($Y \approx 0.19$) y ~900× más que `D06` ($Y \approx 0.03$). En el fixture `tests/fixtures/manifests/calibration_raw.json` (`0.00 EV`), el ajuste lineal sin ponderar empeoraba el `ΔE00` medio (`1.0428 → 1.0659`), y la ponderación `1/Y^2` (`V3` del manifiesto) elevaba el `ΔE00` máximo (`2.55 → 2.97`). Cualquier ligero viñeteo, brillo especular o compresión en `D01` arrastra toda la ganancia global en sentido opuesto al resto de la carta.
4. **Régimen de residuos no exposicionales:**
   Sobre `calibration_raw.json`, variaciones puras de `±0.07 EV` ya desplazan el `ΔE00` medio entre `1.0428` (`0.00 EV`), `1.3100` (`+0.07 EV`) y `1.5241` (`-0.07 EV`). En el entorno de `ΔE00 ≈ 1.0–1.5`, los errores dominantes provienen de la matriz colorimétrica del perfil, el croma o la iluminación local; una corrección 1D de exposición o tono no puede compensar errores matriciales y puede descompensar parches cromáticos que ya estaban equilibrados en $L^*$.

### Mejoras implementadas
- **Selector explícito `Modelo tonal:`** (`gui/widgets/chart_controls.py`) con **`Ganancia escalar (EV uniforme)`** (`ExposureGainOperator` / `tone.exposure_gain`) como opción por defecto y `Curva PCHIP por parches` disponible como opción explícita.
- **Estimador perceptual robusto `fit_perceptual_exposure`** (`measurement/tonal.py`), usado por `estimate_chart_tone` (`measurement/tone_chart.py`):
  - Optimiza $\log(g)$ en **CIE $L^*(Y)$** con pérdida redescendente **`cauchy`** (`f_scale=1.0`, escala ~1 JND), inicializada en la mediana de razones positivas.
  - Equilibra la influencia entre sombras, medios tonos y altas luces en la misma métrica perceptual que `ΔE00` y rechaza outliers aislados en `D01` o *flare* en `D06` (mejorando `calibration_raw.json` a `1.0428 → 1.0402` y evitando inversiones de ganancia cuando `D01` presenta sesgo).
- **Predicción global previa `predict_tone_delta_e_impact`** (`measurement/plot_data.py`): calcula el `ΔE00` global esperado sobre todos los parches antes de aplicar el ajuste y marca **`NO RECOMENDADO`** en la pestaña `OECF` si la media global empeora.

---

## 4. Criterios prácticos de uso

- **No aplicar ajuste tonal ni WB** cuando la desviación estimada sea despreciable (`RMSE Y < 0.01`, `|ΔEV| ≲ 0.10 EV`, `RMS ΔC*ab < 0.8`) o cuando la tarjeta `ΔE00 global` indique **`NO RECOMENDADO`**. En ese régimen, el perfil ya está operando dentro del margen de incertidumbre espacial y matricial de la captura.
- **Aplicar `Ganancia escalar (EV uniforme)`** cuando exista un desplazamiento exposicional claro y homogéneo (`|ΔEV| ≥ 0.15 EV`) con mejora neta predicha en verde.
- **Reservar `Curva PCHIP por parches`** (modo `experimental`) para casos con no linealidad tonal marcada (`No linealidad máx.` apreciable y suficiente número de niveles bien distribuidos) donde la ganancia escalar no baste y la predicción global `ΔE00` mejore.

---

## 5. Líneas abiertas para futuras investigaciones

1. **Verificación y compensación de iluminación espacial en la carta:** estimar un modelo suave de campo plano (gradiente 2D sobre la carta o referencia de blanco uniforme) antes de decidir si la fila neutral `D` es representativa de las filas `A–C`.
2. **Diagnóstico desacoplado exposición vs matriz:** reportar por separado el `ΔE00` explicado por $\Delta L^*$ global frente al error residual cromático ($\Delta a^*, \Delta b^*$) para distinguir si un fallo procede de exposición o de caracterización del perfil.
3. **Curvas regularizadas:** estudiar splines monótonos penalizados hacia ganancia escalar (evitando que 6 nodos sobreajusten ruido de medida) cuando se requiera corregir no linealidades suaves.
