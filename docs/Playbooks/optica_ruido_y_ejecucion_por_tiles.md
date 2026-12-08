# Óptica, reducción de ruido CFA, precisión y ejecución por tiles {#optics_noise_precision_tiles}

## 1. Propósito y alcance {#panel_overview}

Este manual detalla tres subsistemas de acondicionamiento y rendimiento de Scientific RAW: la corrección paramétrica de aberración cromática lateral (`LCA`), la reducción de ruido consciente del modelo Poisson-Gaussiano manteniendo separadas las fases CFA, y las políticas de precisión numérica (`float64` / `float32`) junto con la ejecución por tiles con preservación de fase y soporte `memmap` para sensores de muy alta resolución (`100–400 MP`).

Además, documenta con precisión qué controles están ya disponibles en la ventana principal frente a qué operadores requieren invocación programática directa mediante receta (`RecipeExecutor`) o ejecución interna del motor. Para la selección de demosaicing previa o posterior véase [demosaicing y reconstrucción](demosaicing_y_reconstruccion.md), y para la exportación final [exportación, formatos y trazabilidad](exportacion_formatos_y_provenance.md).

## 2. Prerrequisitos e insumos {#prerequisites}

1. **Para corrección óptica (`optics.lca_cfa` / `optics.lca_rgb`):** modelo explícito `LateralCaParameters` con coeficientes radiales y desplazamientos subpíxel `(dx, dy, k1, k2)` independientes para rojo (`R`) y azul (`B`) respecto a verde (`G`), centro óptico opcional `center_xy` y orden de interpolación (`1` bilineal o `3` bicúbico).
2. **Para denoising CFA (`noise.denoise_cfa`):** búfer en `normalized_linear_cfa`, modelo `PoissonGaussianModel` (`a >= 0`, `b >= 0`) leído del manifiesto (`noise_statistics.model_fit`) o suministrado explícitamente, más autorización explícita (`authorized=True`) y modo `standard` cuando el modelo tenga política `diagnostic_only`.
3. **Para ejecución por tiles (`execute_tiled_bayer_to_rgb`):** dimensiones de bloque `tile_size` pares y positivas (por defecto `(1024, 1024)`), `halo` par no negativo (por defecto `8`), presupuesto de memoria opcional (`MemoryBudget`) y ruta temporal `memmap` si se procesan cientos de megapíxeles sin volcar todo el RGB en RAM.

## 3. Referencia de controles y parámetros {#ui_controls_reference}

### Controles visibles en interfaz gráfica (secciones `5`, `6` y `7`) {#gui_optics_noise_precision}

| Sección | Control | Rango / opciones | Valor por defecto | Estado de cableado actual |
|---|---|---|---|---|
| `5. Óptica` | `Activar corrección de aberración cromática lateral (LCA)` | Marcado / Desmarcado | Desmarcado (`False`) | Almacena preferencia en estado GUI/MCP (`lca_enabled`); véanse limitaciones abajo sobre exportación GUI |
| `5. Óptica` | `Dominio de aplicación:` | `En mosaico CFA (antes de demosaicing)` (`cfa`) / `En RGB lineal reconstruido` (`rgb`) | `cfa` | Almacena preferencia en estado GUI/MCP (`lca_domain`); véanse limitaciones abajo |
| `6. Ruido` | `Activar denoising consciente de ruido CFA` | Marcado / Desmarcado | Desmarcado (`False`) | Almacena preferencia en estado GUI/MCP (`denoise_enabled`); véanse limitaciones abajo |
| `6. Ruido` | `Radio espacial (misma fase):` | Entero `1` a `5` | `1` | Almacena preferencia en estado GUI/MCP (`denoise_radius`) |
| `6. Ruido` | `Fuerza (multiplicador sigma):` | Decimal `0.1` a `5.0` (paso `0.1`, 2 decimales) | `1.00` | Almacena preferencia en estado GUI/MCP (`denoise_strength`) |
| `7. Precisión y Ejecución` | `Precisión interna:` | `Referencia float64 (máxima fidelidad)` (`float64`) / `Producción rápida float32` (`float32`) | `float64` | **Propagado integralmente** al pipeline de revelado GUI, CLI (`--precision`) y MCP |

### Parámetros de operadores y ejecución por tiles en API del motor {#api_optics_noise_tiled}

| Componente | Parámetros principales | Restricciones matemáticas y de dominio |
|---|---|---|
| `optics.lca_cfa` (`v1.0.0`) | `visible_pattern`, `lca_params` (`r_model`, `b_model`, `center_xy`, `interpolation_order`), `target_dtype` | Solo actúa sobre los subplanos `R` y `B`; deja `G1` y `G2` intactos; coordenadas normalizadas por semidiagonal `hypot(w*0.5, h*0.5)` |
| `optics.lca_rgb` (`v1.0.0`) | `lca_params`, `target_dtype` | Remuestrea únicamente canales `R` y `B` (`0` y `2`) sobre `linear_camera_rgb` dejando el canal verde `G` intacto |
| `noise.denoise_cfa` (`v1.0.0`) | `visible_pattern`, `noise_model`, `radius`, `strength`, `authorized`, `target_dtype` | Filtro bilateral con paso `step = 2` (exclusivamente vecinos de la misma fase Bayer); varianza `Var(c) = a * max(c, 0) + b` |
| `execute_tiled_bayer_to_rgb` | `tile_size=(1024,1024)`, `halo=8`, `dtype`, `budget`, `cancel_token`, `memmap_output_path` | Orígenes de núcleo siempre pares para invarianza de fase Bayer; fronteras interiores leen vecinos reales del halo sin padding |

## 4. Flujo operativo paso a paso {#operational_workflow}

### Selección de precisión interna (`float64` frente a `float32`) {#precision_workflow}

1. Mantener `float64` en `7. Precisión y Ejecución` para verificación de vectores de manifiesto, análisis colorimétrico, ajustes y capturas estándar donde la memoria disponible permita mantener la imagen completa o por tiles.
2. Cambiar a `float32` (`--precision float32` en CLI o `target_dtype="float32"` en MCP/GUI) únicamente cuando se haya comprobado que la pérdida numérica es aceptable frente a las tolerancias del proceso (`1e-9` en `float64` frente a `~1.57e-7` en casos matriciales probados en `float32`) o se necesite reducir a la mitad el consumo de RAM.
3. No se utilizan nunca `float16`, `TF32` ni modos matemáticos aproximados no deterministas.

### Corrección óptica de aberración cromática lateral (vía `RecipeExecutor`) {#lca_workflow}

1. Para cada canal cromático (`R`, `B`), el modelo evalúa la coordenada origen del píxel destino `(x, y)` relativa al centro `(cx, cy)`:
   `r^2 = ((x - cx)/half_diag)^2 + ((y - cy)/half_diag)^2`, `escala = 1 + k1*r^2 + k2*r^4`, `src = c + (p - c)*escala + desplazamiento`.
2. Si se ejecuta `optics.lca_cfa` sobre CFA, convierte las coordenadas origen a la subrejilla de paso `2` del plano `R` o `B` correspondiente (`(src - offset) * 0.5`) y remuestrea mediante `scipy.ndimage.map_coordinates` con `order = 1` o `3`.
3. Toda muestra cuya coordenada origen cae fuera del rango válido de la subrejilla o imagen se agrega a la máscara booleana `invalid` mediante unión lógica con las máscaras previas, evitando presentar muestras extrapoladas en el borde como medidas válidas.

### Reducción de ruido CFA consciente del modelo Poisson-Gaussiano {#denoising_workflow}

1. Leer o definir `PoissonGaussianModel(a, b, signal_domain)`. Si la señal se ha reescalado por un factor `k > 0` (`s' = k * s`), transformar obligatoriamente parámetros mediante `model.rescale(k)`: `a' = k * a` y `b' = k^2 * b`.
2. Verificar autorización: si `model.application_policy != "verified"`, `noise.denoise_cfa` exige `mode == "standard"` y `authorized=True` explícito (en `strict` o sin autorización rechaza con `CORRECTION_NOT_AUTHORIZED`).
3. Ejecutar `denoise_cfa_same_phase_bilateral`: recorre desplazamientos `(-radius..radius) * 2` sobre el plano de la misma fase sin mezclar jamás muestras `R`, `G1`, `G2` o `B`, ponderando distancia espacial gaussiana y diferencia de intensidad normalizada por `Var(c) * strength^2`. Preserva valores `< 0` y `> 1` sin recorte.

### Ejecución automática por tiles y control de recursos {#tiled_execution_workflow}

1. En `malvar2004`, cualquier mosaico CFA igual o superior a `25.000.000` píxeles activa internamente `execute_tiled_bayer_to_rgb` con `tile_size = (1024, 1024)` y `halo = 8`.
2. `compute_bayer_tiles` garantiza que `core_y0` y `core_x0` sean múltiplos de `2`, conservando exactamente la fase CFA de cada tile respecto a la ejecución en cuadro completo.
3. Si se proporciona `MemoryBudget`, comprueba antes de asignar memoria que la salida en RAM (o el búfer triple de un único tile cuando existe `memmap_output_path`) quepa dentro del presupuesto.
4. Si se pasa `CancellationToken`, comprueba entre tiles si el usuario ha cancelado; en caso de cancelación aborta con `[CANCELLED]` y limpia el archivo temporal `memmap` registrado para no dejar salidas parciales tratadas como válidas.

## 5. Resultados y visualizaciones {#outputs_and_visualizations}

- **Métricas de ejecución por tiles (`ExecutionMetrics`):** registra `duration_ms`, `megapixels`, `megapixels_per_sec`, `peak_traced_mb`, `tiled` (`bool`), `tile_count` y `backend` (`cpu_numpy_tiled` o `cpu_numpy_memmap`).
- **Propagación de máscaras:** `optics.lca_cfa` y `optics.lca_rgb` añaden píxeles fuera de frontera a `masks.invalid` y marcan `apply_once=True` bajo `correction_id="lateral_chromatic_aberration"`; `noise.denoise_cfa` actualiza `masks.negative` y registra `correction_id="cfa_denoising"`.

## 6. Criterios de decisión e interpretación {#decision_criteria}

1. **Conservación de señal sin recorte previo:** tanto `lca` como `denoise_cfa` operan en dominio lineal y conservan valores negativos (`< 0`) y superiores a `1.0`. En `PoissonGaussianModel`, si el valor de señal `s` es negativo, `variance(s)` evalúa `a * max(s, 0.0) + b` para no generar varianzas negativas ni `NaN`.
2. **Limitación interpretativa de `single_capture_patch_variance_fit`:** cuando `noise_statistics` procede de un ajuste sobre parches de una única captura en el manifiesto (`temporal_noise_isolated = False`), se trata de una estimación provisional (`diagnostic_only`) que no sustituye la caracterización temporal ni permite inferir ISO general sin ensayo independiente.
3. **Equivalencia por tiles en bordes:** los bordes internos entre tiles leen píxeles reales del halo de entrada; por tanto, las pequeñas discrepancias frente a ejecución de cuadro completo se limitan exclusivamente a operadores que usen soporte efectivo mayor que el `halo` asignado. Para cálculos globales (como `b_max(c)` en sustracción de negro), la política prohíbe calcular el máximo por tile.

## 7. Errores frecuentes y resolución {#troubleshooting}

| Código / síntoma | Causa probable | Solución |
|---|---|---|
| `[CORRECTION_NOT_AUTHORIZED]` en `noise.denoise_cfa` | Se intentó aplicar denoising en modo `strict` o con `authorized=False` sobre un modelo no verificado | Mantener denoising desactivado en flujo `strict` o pasar `mode='standard'` y `authorized=True` en receta autorizada |
| Los ajustes cambiados en `5. Óptica` o `6. Ruido` en la GUI no aparecen reflejados en el TIFF ni en `.report.json` | El servicio unificado `develop_raw_service` llamado por GUI/CLI/MCP aún no conecta los controles de LCA ni denoising CFA al grafo de revelado estándar | Si se requiere aplicar `optics.lca_*` o `noise.denoise_cfa`, ejecutar una receta explícita mediante `RecipeExecutor` proporcionando `LateralCaParameters` o `PoissonGaussianModel` |
| `[INSUFFICIENT_MEMORY]` durante `execute_tiled_bayer_to_rgb` | El array RGB de salida completo excede el `MemoryBudget` configurado en modo RAM | Activar `memmap_output_path` para respaldar la salida en disco o cambiar la precisión a `float32` |
| `[INVALID_PARAMETER]` en `compute_bayer_tiles` | Se especificó un `tile_size` o `halo` impar o no positivo | Garantizar siempre enteros positivos pares en `tile_size` y entero par `>= 0` en `halo` |

## 8. Automatización, alcance y limitaciones {#automation_and_limitations}

### Automatización disponible {#automation_scope}

- **CLI:** `--precision float64|float32` en `scientific-raw develop`.
- **MCP:** `update_parameters` acepta `target_dtype`, `denoise_enabled`, `denoise_radius`, `denoise_strength`, `lca_enabled` y `lca_domain` sincronizando la interfaz gráfica.
- **API programática:** los operadores `optics.lca_cfa@1.0.0`, `optics.lca_rgb@1.0.0` y `noise.denoise_cfa@1.0.0` están registrados en el registro por defecto y ejecutables mediante `RecipeExecutor`, junto con `execute_tiled_bayer_to_rgb`, `MemoryBudget` y `CancellationToken`.

### Comportamiento verificado, elementos pendientes y limitaciones {#verified_and_limits}

- **Comportamiento verificado:** invariancia de fase CFA en remuestreo subpíxel R/B, filtro bilateral misma-fase sin mezcla entre planos `R/G1/G2/B`, escalado de unidades `k` / `k^2` en `PoissonGaussianModel`, partición de tiles con orígenes pares, uso de `np.memmap` en salidas grandes y cancelación cooperativa con limpieza de temporales.
- **Pendientes y limitaciones conocidas:**
  - **Desconexión entre paneles `5`/`6` y exportación estándar (`develop_raw_service`):** los checkboxes/spinboxes de `5. Óptica` y `6. Ruido` en la GUI y los parámetros correspondientes en `update_parameters` de MCP actualizan el estado de sesión pero **no se transmiten** actualmente al servicio unificado `develop_raw_service` ni al `cli` de exportación (en parte porque `optics.lca_*` requiere además coeficientes radiales `(dx, dy, k1, k2)` no expuestos como campos numéricos en la sección `5`, y `noise.denoise_cfa` exige un `PoissonGaussianModel` explícito).
  - **Ejecución por tiles selectiva:** en los operadores de demosaicing integrados, solo `malvar2004` invoca automáticamente `execute_tiled_bayer_to_rgb` a partir de `25 MP`; los restantes algoritmos no lineales procesan el cuadro completo en RAM o requieren ser envueltos manualmente en `execute_tiled_bayer_to_rgb`.
  - **Sin backend GPU en esta revisión:** el ejecutor está implementado exclusivamente sobre CPU (`numpy` / `scipy`), sin compilación de kernels CUDA/OpenCL activos.
