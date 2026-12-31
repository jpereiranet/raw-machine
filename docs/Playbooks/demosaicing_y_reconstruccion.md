# Demosaicing Bayer y reconstrucción multiframe {#demosaicing_and_reconstruction}

## 1. Propósito y alcance {#panel_overview}

Este manual cubre la reconstrucción espacial del mosaico CFA Bayer (`normalized_linear_cfa`) a imagen RGB de cámara (`linear_camera_rgb`). Abarca los 10 algoritmos de demosaicing Bayer de un único fotograma integrados en el motor, sus parámetros dinámicos en interfaz y línea de comandos, el manejo de resolución mitad en modo superpíxel, el procesamiento automático por tiles para imágenes grandes en `malvar2004`, la comparación localizada entre métodos sobre parches CFA y el módulo de reconstrucción multiframe por pixel-shift (4 fases y 16 disparos).

La preparación radiométrica previa se describe en [decodificación RAW y radiometría](decodificacion_raw_y_radiometria.md) y la transformación colorimétrica posterior en [calibración JSON, DCP y color](calibracion_json_dcp_y_color.md).

## 2. Prerrequisitos e insumos {#prerequisites}

1. Mosaico CFA linealizado, con negro sustraído y normalizado por plano en dominio `normalized_linear_cfa` con disposición `bayer` y matriz `visible_pattern` explícita (`R`, `G1`, `G2`, `B`).
2. Precisión de cálculo declarada (`float64` para referencia o `float32`), manteniendo la política de cero recorte interno para conservar muestras `< 0` y `> 1`.
3. En la utilidad localizada de comparación por parche sobre CFA (`compare_patch_from_cfa`), los datos deben declararse explícitamente lineales (`already_linear=True`) y no presentar muestras inválidas ni saturadas dentro de la vecindad de soporte del algoritmo.

## 3. Referencia de controles y parámetros {#ui_controls_reference}

### Algoritmos de demosaicing disponibles en GUI, CLI y MCP {#demosaicing_catalog}

| Identificador / opción en UI | Familia matemática y comportamiento | Escala | Linealidad | Parámetros específicos en sección `4. Demosaicing` (valor por defecto) |
|---|---|---|---|---|
| `malvar2004` (`Malvar-He-Cutler (2004) — Lineal 5×5`) | Convolución lineal `5×5` basada en gradientes de luminancia | `1.0×` | Lineal | Ninguno configurable en GUI (en API acepta `memmap_path`; con `>= 25 MP` ejecuta por tiles `1024×1024`, `halo=8`) |
| `bilinear` (`Bilineal — Lineal simple por plano`) | Interpolación bilineal independiente por plano CFA | `1.0×` | Lineal | Ninguno |
| `superpixel` (`Superpíxel 2×2 — Referencia radiométrica 0.5x`) | Agrupa cada celda `2×2` sin interpolación espacial; promedia los dos verdes (`0.5*(G1+G2)`) | `0.5×` | Lineal | `Modo estricto (invalid si falla algún plano)` (`strict`, casilla marcada = `True`) |
| `menon2007` (`Menon (2007) — DDFAPD direccional`) | Estimación direccional DDFAPD y refinado opcional | `1.0×` | No lineal | `Refinar crominancia (refining)` (`refining`, casilla marcada = `True`) |
| `mlri` (`MLRI — Minimized-Laplacian Residual`) | Interpolación residual minimizando laplaciano guiado | `1.0×` | No lineal | `Radio:` (`radius`: `1..8`, por defecto `2`); `Regularización:` (`regularization`: `0..1`, por defecto `1e-10`) |
| `dlmmse2005` (`DLMMSE (2005) — Direccional LMMSE`) | Estimación LMMSE direccional adaptable | `1.0×` | No lineal | `Sigma:` (`sigma`: `0.1..10.0`, por defecto `2.0`); `Estimar el ruido de la imagen` (casilla marcada por defecto: `noise_variance` ausente); al desmarcarla, `Varianza de ruido:` (`noise_variance`: `0..1`, parte de `1e-4`) |
| `ari` (`ARI — Adaptive Residual Interpolation`) | Combinación iterativa adaptativa de estimaciones residuales | `1.0×` | No lineal | `Iteraciones:` (`iterations`: `1..20`, por defecto `2`); `Regularización:` (`regularization`: `0..1`, por defecto `1e-10`) |
| `dcb` (`DCB — Directional Color Blending (float64)`) | Mezcla direccional de color en `float64` con pasadas de mejora | `1.0×` | No lineal | `Iteraciones:` (`iterations`: `0..10`, por defecto `1`) |
| `ahd` (`AHD — Adaptive Homogeneity-Directed`) | Elección direccional horizontal/vertical por homogeneidad CIELAB auxiliar; a igual homogeneidad promedia ambas (1.0.1) | `1.0×` | No lineal | Utiliza en GUI los valores por defecto explícitos `DEFAULT_AUXILIARY_RGB_TO_XYZ` y `DEFAULT_AUXILIARY_WHITE_XYZ` (configurables vía API como `auxiliary_matrix` y `auxiliary_white`) |
| `vng4` (`VNG4 — Variable Number of Gradients (G1/G2)`) | Gradientes variables en 8 direcciones separando explícitamente `G1` y `G2` | `1.0×` | No lineal | `k1:` (`k1`: `0.1..10`, por defecto `1.5`); `k2:` (`k2`: `0..10`, por defecto `0.5`) |

## 4. Flujo operativo paso a paso {#operational_workflow}

### Selección y ejecución en revelado monocaptura {#single_frame_workflow}

1. Abrir la sección `4. Demosaicing` en el panel derecho. Al seleccionar un algoritmo en el desplegable, el área de `Parámetros del algoritmo` reconstruye dinámicamente los controles específicos permitidos para ese operador (o muestra la nota informativa cuando el método no requiere parámetros adicionales).
2. Tener en cuenta que cambiar el algoritmo de demosaicing en la sección `4` configura el pipeline de exportación completa, pero **no** cambia la vista previa rápida en pantalla, la cual utiliza siempre el superpíxel `2×2` en `float32` para garantizar agilidad visual y separación de dominios.
3. Si se desea exportar con otro método desde la CLI sin usar la interfaz gráfica, pasar `--demosaicing <algoritmo>` en `scientific-raw develop`.
4. Durante la ejecución del operador:
   - Todos los operadores validan que `visible_pattern` sea un patrón Bayer `2×2` completo (`R`, `G1`, `G2`, `B`).
   - En `superpixel`, la geometría de salida se reduce exactamente a la mitad (`w_out = w_in // 2`, `h_out = h_in // 2`), las coordenadas pasan al sistema reconstruido y, en modo `strict=True`, una celda `2×2` se marca como inválida si cualquiera de sus 4 muestras CFA es inválida o no finita.
   - En los algoritmos de resolución completa (`1.0×`), las máscaras `saturated`, `invalid` y `near_saturated` del CFA se propagan al búfer RGB de salida recalculando la máscara `negative` por bloques de 512 filas (`np.any(rgb < 0.0, axis=-1)`).
   - Específicamente en `malvar2004`, cuando la matriz CFA alcanza o supera `25.000.000` píxeles, el operador cambia automáticamente al ejecutor por tiles de `1024×1024` con `halo = 8` píxeles (soportando `memmap_path` en disco cuando se especifica vía parámetro).

### Comparación localizada sobre parches CFA (`compare_patch_from_cfa`) {#localized_comparison_workflow}

1. La biblioteca de medición incluye funciones de comparación localizada sobre la geometría exacta del parche (`PatchRegion`), restringidas a `superpixel`, `bilinear`, `malvar2004` y `menon2007`.
2. Recorta un bloque de contexto con origen par (`x0 // 2 * 2`, `y0 // 2 * 2`) y margen `halo = 12` para `menon2007` o `halo = 2` para el resto, rechazando la comparación si existe saturación (`>= white[c]`) o muestras no válidas dentro de dicho contexto ampliado.
3. Normaliza ese recorte, ejecuta tanto el superpíxel como el algoritmo elegido y compara las medias sobre exactamente las mismas celdas `2×2` válidas, marcando el resultado como `measured_not_validated`.

### Flujo programático de reconstrucción Pixel-Shift (`reconstruction.pixel_shift`) {#pixel_shift_workflow}

1. El motor proporciona un operador especializado para secuencias de múltiples tomas (`RawSequence`) bajo dos protocolos definidos en memoria:
   - `generic_bayer_4phase_v1`: 4 fotogramas con desplazamientos enteros `(0,0)`, `(1,0)`, `(0,1)`, `(1,1)` en unidades de píxel nativo (`output_scale = 1`).
   - `gfx100_16shot_synthetic_v1`: 16 fotogramas con desplazamientos en rejilla fina `(dx, dy)` en `[0..3]×[0..3]` (`output_scale = 2`).
2. Antes de acumular muestras, comprueba la estabilidad fotométrica máxima (`max_photometric_drift`, por defecto `0.02`) y detecta movimiento local a partir de la varianza entre muestras acumuladas por fase (`motion_std_threshold`, por defecto `0.02`).
3. Acumula cada plano (`R`, `G1`, `G2`, `B`) en su posición de destino sin recorte y combina los canales verdes mediante media igual `0.5 * (G1 + G2)` cuando ambos son válidos, según cinco políticas seleccionables (`full_color`, `high_resolution`, `strict_scientific`, `masked_scientific`, `hybrid`).

## 5. Resultados y visualizaciones {#outputs_and_visualizations}

- **Dominio de salida:** `linear_camera_rgb` (`layout = linear_rgb`, canales `("R", "G", "B")`, `coordinate_system = reconstructed`, `white_balance_state = unbalanced`), listo para entrar al evaluador de color DCP.
- **Diagnósticos en el sidecar `<nombre>.json`:** cada ejecución registra `scale` (`0.5` en superpíxel, `1.0` en interpolación completa) y los hiperparámetros realmente resueltos (por ejemplo `refining`, `radius`, `regularization`, `sigma`, `noise_variance`, `iterations`, `k1`, `k2`, `tiled`, `tile_count` o `g1_g2_separate`).
- **Trazabilidad pixel-shift (vía API):** devuelve `rgb`, máscaras booleanas `valid_mask`, `motion_mask`, `interpolated_mask`, mapas de cobertura por plano CFA, informe fotométrico y fracción medida (`measured_fraction`).

## 6. Criterios de decisión e interpretación {#decision_criteria}

1. **Cuándo usar `superpixel`:** ideal como referencia radiométrica pura sin mezcla espacial ni artefactos de interpolación de bordes, aceptando la reducción a mitad de resolución lineal.
2. **Cuándo usar `malvar2004` o `bilinear`:** recomendables cuando se exige un operador estrictamente lineal, determinista y rápido sin decisiones discontinuas de gradiente (por ejemplo en análisis MTF o pruebas de linealidad estricta; `malvar2004` es el valor por defecto del sistema).
3. **Cuándo elegir métodos direccionales o residuales (`menon2007`, `mlri`, `dlmmse2005`, `ari`, `dcb`, `ahd`, `vng4`):** preferibles en texturas finas, tramas textiles o grabados para mitigar aliasing y falso color; no obstante, al ser operadores no lineales y adaptativos en gradiente, pequeñas perturbaciones o variaciones de ruido pueden modificar decisiones direccionales locales.
4. **Elección de modo en Pixel-Shift:** utilizar `strict_scientific` si cualquier deriva fotométrica o ausencia de cobertura debe invalidar o abortar la reconstrucción; usar `masked_scientific` cuando convenga propagar máscaras explícitas de movimiento/invalidez y `hybrid` únicamente cuando se admita relleno mediante `fallback_demosaic_fn` en zonas marcadas como interpoladas.

## 7. Errores frecuentes y resolución {#troubleshooting}

| Código / síntoma | Causa probable | Solución |
|---|---|---|
| `[INVALID_PARAMETER] Unknown demosaicing algorithm` | Se solicitó por CLI o MCP un nombre fuera de los 10 identificadores válidos | Verificar la ortografía exacta entre `malvar2004`, `bilinear`, `superpixel`, `menon2007`, `mlri`, `dlmmse2005`, `ari`, `dcb`, `ahd`, `vng4` |
| La comparación localizada sobre parche falla por saturación o píxeles inválidos | Aunque el núcleo interior del parche parezca limpio, el margen de soporte (`halo = 2` o `halo = 12` en `menon2007`) toca píxeles saturados o no finitos | Reducir la ROI o ajustar exposición de captura de la carta para evitar saturación en las proximidades |
| Error en Pixel-Shift por número de fotogramas o escala incompatible | `mode='full_color'` se usó con un protocolo de escala `>= 2`, `mode='high_resolution'` con protocolo `1×`, o faltan fotogramas respecto a `protocol.shifts` | Verificar concordancia entre protocolo (4 o 16 tomas), modo seleccionado y longitud de la secuencia |
| Las dimensiones del TIFF exportado miden la mitad que el sensor RAW | Se encontraba seleccionado el algoritmo `superpixel` | Seleccionar cualquiera de los otros 9 algoritmos de escala `1.0×` si se precisa resolución nativa completa |

## 8. Automatización, alcance y limitaciones {#automation_and_limitations}

### Automatización disponible {#automation_scope}

- **CLI:** `--demosaicing <nombre>` en `scientific-raw develop`. El subcomando CLI actual no expone banderas individuales por cada parámetro avanzado (`sigma`, `k1`, etc.), utilizando los valores por defecto de cada operador.
- **MCP:** `update_parameters(demosaicing=..., demosaicing_params={...})` configura el algoritmo y sus opciones y sincroniza la ventana. `get_parameters` devuelve `demosaicing_options` (tipo, rango y valor por defecto de cada método, iguales en la ventana, MCP y CLI) y `effective_demosaicing_options` (lo que usará el motor). Un nombre que el método no admite o un valor fuera de rango se rechaza; al cambiar de método se descartan las opciones del anterior; una actualización parcial conserva las demás y `null` devuelve `noise_variance` o las matrices de `ahd` al valor del motor. Al elegir un método por MCP sin opciones, la ventana muestra los valores que usará el motor. Las recetas guardadas con otros valores (por ejemplo `regularization=1e-4` o `noise_variance=0`) los conservan.
- **API programática:** la función `reconstruct()` y el operador `reconstruction.pixel_shift@1.0.0` permiten ejecutar los algoritmos individualmente o fusionar secuencias multiframe con validación de protocolo y lectura de DNG combinado del fabricante (`inspect_combined_dng_bytes`).

### Comportamiento verificado, elementos pendientes y limitaciones {#verified_and_limits}

- **Comportamiento verificado:** los 10 algoritmos Bayer de un fotograma preservan fases CFA sin clipping interno; `malvar2004` soporta ejecución por tiles automática a partir de `25 MP` con halo preservador de fase; las pruebas unitarias y numéricas de biblioteca y comparador localizado verifican la convergencia en patrones sintéticos y reales.
- **Pendientes y limitaciones conocidas:**
  - **Pixel-Shift no integrado en GUI ni CLI:** `reconstruction.pixel_shift@1.0.0` y las utilidades de alineación fotométrica y detección de movimiento están probados sobre fixtures sintéticos en el núcleo de biblioteca, pero todavía no cuentan con selector de secuencia múltiple en la interfaz gráfica ni subcomando en CLI; asimismo, no se ha validado un protocolo real de cámara fuera de los protocolos sintéticos declarados (`synthetic_reference`).
  - **Comparación localizada limitada a 4 algoritmos:** la función de comparación localizada sobre parche (`compare_patch_from_cfa`) solo admite `superpixel`, `bilinear`, `malvar2004` y `menon2007`.
  - **Parámetros auxiliares de AHD en GUI:** la interfaz de usuario fija los parámetros de `ahd` a su matriz auxiliar y blanco por defecto sin editores de matriz 3×3 en pantalla.
  - **Licenciamiento externo:** antes de cualquier distribución binaria comercial debe respetarse la auditoría de licencias sobre dependencias externas (`colour-demosaicing` BSD-3-Clause e implementaciones de referencia IPOL/DCB).
