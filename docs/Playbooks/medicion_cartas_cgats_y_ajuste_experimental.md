# Medición de cartas CFA, CGATS y ajuste experimental {#chart_measurement_tuning}

## 1. Propósito y alcance {#panel_overview}

El selector de modelo tonal se adapta al ancho del panel sin modificar los
modelos disponibles ni su comportamiento de aplicación.

Este documento describe el flujo completo de metrología sobre cartas de color y tono integrado en Scientific RAW: selección de carta desde el catálogo de 16 plantillas, posicionamiento manual o detección automática de ROI sobre la vista previa, carga de referencias CGATS o del manifiesto JSON, medición CFA directa por parches, análisis en las pestañas `Mediciones`, `Delta-E`, `OECF` y `WB`, y estimación/aplicación controlada de candidatos experimentales de balance de blancos y curva tonal PCHIP bajo autorización en modo `standard`.

La configuración general del visor y del histograma de parches se describe en [espacio de trabajo y previsualización](espacio_de_trabajo_y_previsualizacion.md), mientras que los requisitos de calibración y autorización de exportación se detallan en [calibración JSON, DCP y color](calibracion_json_dcp_y_color.md) y [exportación, formatos y trazabilidad](exportacion_formatos_y_provenance.md).

En la GUI, el modo `strict` se presenta como `Calibrated (scientific)` y el modo `standard` como `Fine Tuning`; los valores internos y de CLI siguen siendo `strict` y `standard`.

## 2. Prerrequisitos e insumos {#prerequisites}

1. Archivo RAW cargado con su vista previa rápida ya generada en la pestaña `Preview`.
2. Para convertir las mediciones CFA a `XYZ D50`, `Lab` y `ΔE00` o estimar candidatos WB/tonales, disponer de una fuente de calibración cargada (manifiesto JSON o `.dcp`) y de una referencia `Lab` asociada (incluida en el manifiesto bajo `D50 / CIE 1931 2°`, o cargada desde un archivo CGATS compatible).
3. Para el diagnóstico (`Estimar WB` / `Estimar Tonal`), el control visual de exposición `EV` en `3. Tono-OECF` debe encontrarse exactamente en `0.00 EV`.
4. Para aplicar a la sesión los candidatos calculados (`Aplicar WB a sesión` / `Aplicar Tonal a sesión`), el modo de ejecución debe cambiarse explícitamente a `standard`; en `strict` permanece bloqueado.

## 3. Referencia de controles y parámetros {#ui_controls_reference}

### Barra de controles de carta y catálogo {#chart_toolbar_and_catalog}

| Control | Ubicación / opciones | Comportamiento |
|---|---|---|
| `Carta:` | Desplegable de selección (16 cartas del catálogo interno) | Define la rejilla, relación de aspecto, permiso de rotación, margen de recorte (`inset`) y análisis elegibles |
| `Situar` | Botón a la derecha del selector `Carta:` | Inserta sobre la pestaña `Preview` un ROI ámbar proporcional (con tiradores de escala y rotación si la carta la admite), ya vertical si la orientación es `90°` o `270°` |
| Orientación (sin rótulo) | Desplegable `0°`, `90°`, `180°`, `270°` entre `Auto` y `Medir CFA` | Giro horario de la carta física dentro del ROI; ver [orientación de la carta](#chart_orientation) |
| `Auto` | Botón en barra de carta | Ejecuta segmentación automática exclusivamente para `ColorChecker Classic` (`classic`) vía `colour-checker-detection` y alinea el ROI con las 4 esquinas detectadas (`TL, TR, BR, BL`) |
| `CGATS…` | Selector (`*.txt`, `*.cgats`, `*.ti3`, `*.it8`) | Lee una tabla CGATS (`<= 8.000.000 bytes`); para utilizar Lab exige D50, observador 2° y columnas `LAB_L`, `LAB_A`, `LAB_B` |
| `Usar CAL` | Botón en barra de carta | Restablece como referencia colorimétrica el bloque `reference_target` del manifiesto JSON cargado |
| `Ocultar carta` / `Mostrar carta` | Botón conmutador | Oculta o muestra el marco y los contornos sin borrar la geometría |
| `Muestra` / `Borrar muestras` | Botón conmutador junto a la visibilidad | Activa el muestreo puntual o borra la lista y desactiva el modo |
| `Medir CFA` | Botón de medición | Transforma cada ROI de parche a soporte CFA entero (`raw_support()`), calcula medias y desviaciones por plano `R/G1/G2/B` y actualiza tablas y gráficos |
| `Borrar ROI` | Botón de limpieza | Elimina el ROI y los contornos de parches en `Preview`, vaciando mediciones y gráficos asociados |
| Selector de espacio en `Mediciones` | Desplegable superior en pestaña `Mediciones` (`srgb`, `adobe_rgb`, `prophoto`) | Elige el espacio RGB lineal provisional mostrado en las columnas `RGB` de la tabla |

#### Cartas incluidas en el catálogo (`revision` y cuadrícula) {#chart_catalog_list}

| Identificador | Etiqueta visible | Cuadrícula (cols × filas) | Análisis elegibles |
|---|---|---|---|
| `classic` | `ColorChecker Classic` | `6 × 4` | `delta_e` |
| `colorchecker_sg` | `Colorchecker SG` | `14 × 10` | `delta_e` |
| `gs` | `Gray Scale Colorchecker Classic` | `6 × 1` | `oecf`, `snr` |
| `kodak_q13` | `Kodak Q-13 Grayscale` | `20 × 1` | `dynamic_range_iso21550`, `oecf`, `snr` |
| `cmp_mini_3` | `CMP mini 3` | `9 × 14` | `delta_e` |
| `cmp_ultimate` | `CMP Ultimate` | `38 × 26` | `delta_e` |
| `dt_nexus_trans` | `DT Nexus Trans` | `13 × 10` | `delta_e` |
| `dt_ng_v2` | `DT NG v2` | `13 × 10` | `delta_e` |
| `it8_full` | `IT8 Full` | `22 × 13` | `delta_e` |
| `it8_gs` | `IT8 GS` | `24 × 1` | `oecf`, `snr` |
| `it8_mini` | `IT8 Reduced` | `19 × 13` | `delta_e` |
| `it8_iso19641_2` | `IT8 ISO19641-2` | `36 × 24` | `delta_e` |
| `q13_color` | `Kodak Q13 Color` | `9 × 2` | `delta_e` |
| `sg_grayscale` | `ColorChecker SG Grayscale` | `6 × 2` | `oecf`, `snr` |
| `spyderchekr_double` | `SpyderCHECKR Double` | `8 × 6` | `delta_e` |
| `spyderchekr_single` | `SpyderCHECKR Single` | `6 × 4` | `delta_e` |

### Controles de ajuste fino en secciones `2` y `3` {#fine_tuning_controls}

| Sección | Control | Opciones / estado | Función |
|---|---|---|---|
| `2. Balance de Blancos y Color` | `Estimar WB` / `Aplicar WB a sesión` | Botón de dos fases + `Reset WB` | Calcula un neutral candidato desde los parches neutros válidos y permite aplicarlo en modo `standard` |
| `3. Tono-OECF` | `Origen tonal:` | `Carta: curva PCHIP monótona` (`pchip`) / `Carta: ganancia escalar (1 parám.)` (`scalar_gain`) | Activa el ajuste tonal de carta, con curva monótona nodal o factor escalar único; excluye la curva del perfil |
| `3. Tono-OECF` | `Estimar Tonal` / `Aplicar Tonal a sesión` | Botón de dos fases + `Reset Tonal` | Estima la relación tonal frente a `Y` de referencia y permite activarla en modo `standard` |

#### Orientación de la carta {#chart_orientation}

El desplegable reasigna los parches dentro del contorno ya colocado (a mano o con `Auto`) para que cada identificador siga a su parche físico: con `90°`, la esquina superior izquierda canónica de la carta está arriba a la derecha del ROI; con `180°`, abajo a la derecha; con `270°`, abajo a la izquierda. El contorno no se mueve, salvo al pasar entre `0°/180°` y `90°/270°` cuando su proporción encaja mejor girada: entonces intercambia ancho y alto alrededor del centro. El ángulo libre del ROI (tirador de giro) es independiente. Cambiar la orientación invalida las mediciones, que deben repetirse. La selección se mantiene al cambiar de carta o de imagen. No hay detección automática de la orientación: compruébela con las marcas cian de los neutros.

#### Cartas en tomas verticales {#chart_portrait}

`Situar` y `Auto` colocan el ROI derecho **tal como se ve en pantalla**, y el desplegable de orientación se refiere a lo que se ve. Si la carta está de lado respecto a la orientación elegida, `Auto` cambia el desplegable un cuarto de vuelta y elige entre las dos opciones comparando la cromaticidad de los parches neutros; si la forma ya coincide, lo respeta, y no distingue `0°` de `180°`. Con perspectiva fuerte o dominantes desiguales sobre los neutros, comprobar la numeración. Las esquinas (`corners`) y las regiones siguen expresadas en píxeles de la vista previa en orientación de sensor; el `angle` de MCP es horario sobre la imagen derecha.

## 4. Flujo operativo paso a paso {#operational_workflow}

Los controles de carta ocupan la columna izquierda del bloque: selector, acciones, referencia y conmutador de visibilidad. `Ocultar carta` esconde el marco y los contornos de parches; `Mostrar carta` los recupera conservando su geometría. El botón azul indica la referencia seleccionada: `Usar CAL` cuando hay un manifiesto activo y no se ha seleccionado CGATS, o `CGATS` cuando se carga una referencia externa. Sin manifiesto ni CGATS, ningún botón aparece activo. La visibilidad no modifica las mediciones.

Para examinar la escena, active `Muestra` y pulse sobre la imagen: cada clic mide una celda CFA de 2 × 2 píxeles RAW mediante la misma conversión Lab D50 provisional de la preview que las mediciones de carta. Requiere una preview calibrada y rechaza celdas inválidas. La lista flotante admite hasta 20 muestras; `Borrar muestras` la elimina y sale del modo. Los cambios que solicitan una nueva preview eliminan la lista para evitar valores obsoletos. La validación interactiva y con capturas reales queda pendiente.

1. **Situar o detectar la carta sobre `Preview`:**
   - Seleccionar la carta adecuada en `Carta:`. Si es `ColorChecker Classic`, puede pulsarse `Auto` (si la detección devuelve exactamente un candidato, coloca y gira automáticamente el ROI ámbar ajustado a las 4 esquinas); para cualquier carta o ajuste manual, pulsar `Situar` y arrastrar/rotar el rectángulo sobre los parches. Si la carta aparece girada en la escena, elegir `90°`, `180°` o `270°` en el desplegable de orientación.
   - El visor muestra en cian los contornos exteriores de los parches incluidos explícitamente en `neutral_sequence` y en blanco los demás; el polígono interior amarillo indica el área de muestreo. Use la ubicación de los neutros como ayuda visual para comprobar la orientación. Una secuencia ausente no produce marcas cian; esta indicación no verifica automáticamente la orientación ni sustituye la comprobación visual.
   - `get_chart_regions` expone `chart_id` y `catalog_neutral` por región en GUI y headless, según la secuencia explícita del catálogo. La comprobación de orientación con capturas reales queda pendiente.
2. **Asociar referencia colorimétrica (opcional para lectura CFA, necesaria para Lab/ΔE00 y OECF):**
   - Si el manifiesto JSON contiene `reference_target` coincidente con el `chart_id`, D50 y observador 2°, `Referencia JSON` asocia las referencias automáticamente.
   - Alternativamente, cargar un archivo externo con `Cargar CGATS`; los parches se emparejan por identificador explícito normalizado (`001`, `019`, o coordenadas `A1..D6` en Classic), nunca por mero orden posicional.
3. **Medir directamente sobre CFA (`Medir CFA`):**
   - Cada región de muestreo en coordenadas de vista previa se proyecta a celdas completas `2×2` en `RAW_VISIBLE` (`x0*2..x1*2`, `y0*2..y1*2`) mediante `measure_cfa`, excluyendo muestras no finitas o marcadas en máscara inválida.
   - Si existe perfil activo, los valores medios normalizados por plano (`R`, `0.5*(G1+G2)`, `B`) se convierten en `float64` mediante el evaluador común DCP a `XYZ D50`, `Lab`, RGB lineal del espacio elegido y `CIEDE2000`.
   - Al terminar, habilita en el histograma superior el conmutador `Solo parches medidos`.
4. **Diagnosticar y aplicar candidato experimental WB (en `2. Balance de Blancos y Color`):**
   - Confirmar que `EV == 0.00` y pulsar `Estimar WB`. La optimización (`least_squares` con pérdida `soft_l1` sobre residuos `(a*, b*)` ponderados por `clip(ref_Y / 0.18, 0.1, 1.0)`) requiere al menos `2` parches neutros válidos no saturados.
   - Inspeccionar el gráfico resultante en la pestaña `WB` (cambio de ganancias `R/G` y `B/G` en porcentaje, RMS de cromaticidad antes/después y predicción de impacto global `ΔE00` medio y máximo sobre toda la carta).
   - Solo si el análisis justifica su uso y se trabaja en modo `standard`, pulsar `Aplicar WB a sesión`.
5. **Diagnosticar y aplicar candidato tonal experimental (en `3. Tono-OECF`):**
   - Confirmar `EV == 0.00`, elegir en `Origen tonal:` `Carta: curva PCHIP monótona` (`pchip`) o `Carta: ganancia escalar` (`scalar_gain`) y pulsar `Estimar Tonal`.
   - Los botones de estimación y reinicio reservan altura según la fuente de interfaz; el mismo control se comparte con el ajuste WB. Si el panel no cabe en la ventana, desplácese por la barra lateral.
   - El modelo `scalar_gain` ajusta ganancia escalar en `CIE L*` con pérdida robusta `Cauchy` ponderada uniforme; el modelo `pchip` requiere al menos `6` niveles neutros crecientes válidos para construir el interpolador monótono sobre el intervalo observado `[Y_min, Y_max]`.
   - Inspeccionar la pestaña `OECF` (curva frente a identidad `1:1`) y, bajo modo `standard`, pulsar `Aplicar Tonal a sesión` si se decide activar su uso experimental en vista previa y exportación.

## 5. Resultados y visualizaciones {#outputs_and_visualizations}

### Columnas de la pestaña `Mediciones` (13 columnas) {#measurements_columns}

| Columna | Contenido y unidades |
|---|---|
| `Parche` | Identificador canónico (`001`..`NNN`) |
| `Válidos` | Recuento de píxeles CFA válidos / total seleccionados por plano |
| `CFA R`, `CFA G1`, `CFA G2`, `CFA B` | Media muestreada sobre CFA en unidades del dominio medido (`format: .4f`) |
| `R`, `G`, `B` | Valor en RGB lineal del espacio seleccionado (`srgb`, `adobe_rgb` o `prophoto`) |
| `L*`, `a*`, `b*` | Coordenadas `CIELAB D50 / 2°` obtenidas en `float64` (`L*` y `a*/b*`) |
| `ΔE00` | Diferencia de color `CIEDE2000` (`kL = kC = kH = 1`) respecto a la referencia; vacío si no hay referencia o está fuera de dominio |

### Pestañas gráficas analíticas (`Delta-E`, `OECF`, `WB`) {#chart_plot_tabs}

- **`Delta-E`:** gráfico de barras por parche coloreado con la referencia sRGB estimada, mostrando las tarjetas numéricas `Media`, `Mediana`, `P95` y `Máximo` junto con el origen de referencia y advertencias sobre límites no normativos.
- **`OECF`:** diagrama `L*` medido frente a `L*` de referencia (y escala logarítmica de luminancia) con línea de referencia identidad `1:1` y superposición de los nodos PCHIP o de la curva ajustada por ganancia escalar cuando se estima candidato tonal.
- **`WB`:** curvas `(Δa*, Δb*)` a lo largo de la secuencia de grises observada (`Y` de referencia) antes y después del neutral candidato, mostrando tarjetas `Δ Ganancia R/G (%)`, `Δ Ganancia B/G (%)`, `RMS Δab antes`, `RMS Δab después`, y aviso explícito cuando el ajuste mejora los grises pero empeora el `ΔE00` medio o máximo del conjunto completo de parches.

## 6. Criterios de decisión e interpretación {#decision_criteria}

1. **Separación entre diagnóstico y corrección aplicada:** la mera estimación (`Estimar WB`, `Estimar Tonal`) tiene carácter estrictamente diagnóstico (`application_policy = "diagnostic_only"`). No modifica el revelado de exportación mientras el usuario no cambie a `standard` y pulse explícitamente `Aplicar ... a sesión`.
2. **Alarma por empeoramiento global en WB (`worsens_global`):** si optimizar los parches neutros provoca un aumento del `ΔE00` medio (`> +1e-4`) o del máximo (`> +0.02` sin mejora media suficiente), la pestaña `WB` marca el candidato como **no recomendado** y aconseja conservar el perfil o neutral original.
3. **Política experimental en los extremos de la curva tonal (`PCHIP`):** dentro del rango observado `[Y_min, Y_max]`, la curva aplica interpolación cúbica monótona `PCHIP`; fuera de ese intervalo, la extrapolación diagnóstica pura está prohibida, mientras que el operador experimental de exportación (`tone.chart_curve`) aplica extrapolación proporcional constante de extremos (`y[0]/x[0]` abajo y `y[-1]/x[-1]` arriba) conservando la razón cromática `XYZ * T(Y) / Y` sin clipping. Por ello, los valores extremos extrapolados son una política de renderizado experimental y no respuesta observada del sensor.
4. **Uso en una sola captura:** los candidatos de carta calculados se vinculan por trazabilidad SHA-256 (`chart_evidence`) a la sesión y captura donde fueron medidos y no deben reutilizarse ciegamente sobre otras tomas o condiciones de iluminación sin nueva verificación.

## 7. Errores frecuentes y resolución {#troubleshooting}

| Síntoma o mensaje | Causa probable | Solución |
|---|---|---|
| `La detección automática solo está disponible para 'classic'` o encuentra `0` o `>1` cartas | Se intentó usar `Auto` con otra carta distinta de Classic, o el encuadre contiene reflejos, fuerte perspectiva o varias cartas | Seleccionar manualmente `Situar`, alinear las 4 esquinas sobre la carta real y volver a medir |
| `The CGATS must declare ILLUMINATION_NAME D50 and OBSERVER_ANGLE 2` | El archivo CGATS cargado corresponde a otro iluminante (`D65`, `A`) u observador (`10°`), o supera `8 MB` | Exportar o convertir la tabla CGATS a `D50` con observador `2°` y columnas `LAB_L`, `LAB_A`, `LAB_B` |
| `Modo «Calibrated (científico)» activo` al intentar pulsar `Aplicar WB` o `Aplicar Tonal` | Protección científica activa impidiendo mutar la calibración base del perfil | Si se desea probar el ajuste experimental de carta, seleccionar `Fine Tuning` en `1. Entrada y Calibración` |
| `Pon la exposición en 0.00 EV antes de diagnosticar` | Se movió el deslizador `EV` de la vista previa antes de lanzar `Estimar WB` o `Estimar Tonal` | Restablecer `EV = 0.00` en `3. Tono-OECF` antes de estimar cualquier candidato |
| `The WB adjustment reached a search limit` o `Fewer than two valid neutral patches` | La secuencia neutra presenta saturación en los parches claros o derivas extremas fuera de los límites de razón permitidos | Comprobar exposición sin saturación en la captura, revisar la posición exacta del ROI y verificar las referencias cargadas |

## 8. Automatización, alcance y limitaciones {#automation_and_limitations}

### Automatización disponible {#automation_scope}

- **MCP (sesión GUI o headless parcial):** `list_chart_catalog`, `select_chart_and_place_roi` (con `auto_detect=True` o `corners=[[x,y],...]`, y `orientation` = `0|90|180|270`; enviado solo, gira el ROI ya situado; `get_chart_regions`, `get_chart_analysis` y `get_session_overview` devuelven la orientación vigente), `load_cgats_reference`, `measure_chart_cfa`, `get_chart_measurements`, `diagnose_chart_wb`, `apply_chart_wb`, `diagnose_chart_tone` y `apply_chart_tone`. En exportación verifica la integridad SHA-256 de la evidencia calculada (`chart_calibration`).

### Comportamiento verificado, elementos pendientes y limitaciones {#verified_and_limits}

- **Comportamiento verificado:** proyección exacta a soporte CFA `2×2`, lectura estricta CGATS (`<= 8 MB`, D50/2°), cálculo CIEDE2000 en `float64`, optimización WB `soft_l1`, estimador perceptual tonal `Cauchy L*`, construcción PCHIP monótona con rechazo de duplicados/no monotonía y verificación SHA-256 de evidencia en el servicio de exportación.
- **Pendientes y limitaciones conocidas:**
  - La detección automática solo soporta `ColorChecker Classic`; las otras 15 cartas del catálogo exigen posicionamiento por coordenadas o ajuste manual del ROI interactivo.
  - En modo MCP `headless` (sin ventana Qt activa), `apply_chart_wb` y `apply_chart_tone` permiten desactivar o restablecer candidatos, pero **estimar y activar un nuevo candidato** desde carta requiere sesión GUI activa con medición previa.
  - Las lecturas `Mediciones` y gráficos (`Delta-E`, `OECF`, `WB`) calculados sobre superpíxel CFA representan mediciones provisionales dependientes de la calibración activa; los propios gráficos incluyen avisos explícitos indicando que la calibración con carta única es experimental y no constituye certificación ISO 19264-1, FADGI ni Metamorfoze.
