# Proyecto: análisis del detalle y bloque Sharpness

Estado: propuesta, sin implementar. Basada en `INFORME_MEJORA_DETALLE_Y_RESTAURACION_RAW.md`,
`PROYECTO_ANALISIS_DETALLE_Y_ENFOQUE_RAW.md` y la inspección del código actual. Los parámetros
numéricos son valores de partida que hay que calibrar, no resultados medidos.

## 1. Qué se propone

| Entrega | Contenido | Dónde |
|---|---|---|
| **Detail** | Mapa en falso color de la energía de detalle, máscara de validez y estadísticas | Pestaña nueva después de *Noise* |
| **Sharpness** | Mejora leve y controlada del detalle, guardada en la receta | Bloque nuevo tras *6. Noise*; *Precision* y *Output* pasan a 8 y 9 |

Las dos comparten un núcleo sin dependencias de interfaz, y Detail sirve para comprobar lo que hace
Sharpness: el antes y el después de una misma captura coinciden píxel a píxel, sin registro.

## 2. Lo que condiciona el diseño

| Hecho del código actual | Consecuencia |
|---|---|
| La preview usa demosaico superpixel, a media resolución (`gui/preview_service.py`) | Ni el análisis ni el enfoque pueden apoyarse en ella |
| HFP y exportación comparten `develop_raw_service` (`gui/hfp_service.py`) | Un solo operador sirve a HFP, exportación, lotes, CLI y MCP |
| La reducción de ruido es CFA-NLM, antes del demosaico, y solo en *Fine Tuning* | Sharpness sigue la misma regla: nunca actúa en modo *Calibrated (scientific)* |
| El `.cal` aporta un modelo de ruido; no he encontrado datos PSF, MTF ni SFR | No hay restauración con PSF medida |
| Hay diez algoritmos de demosaico | La fase de comparación del informe de restauración está en gran parte cubierta; Detail ayudará a medirlos |
| `_StrictRecipeParams` (`batch/runner.py`) usa `extra="forbid"` | Todo parámetro nuevo necesita valor por defecto y alta también en lotes |
| Las dependencias declaradas incluyen SciPy, no OpenCV | Se implementa con NumPy y SciPy |

## 3. Valoración de los dos informes

**Análisis de detalle.** Es implementable casi tal cual. Se adoptan la FFT local por bandas, las
ventanas de 128 px con paso de 64, la máscara de validez, `null` con motivo y la ausencia de
etiquetas «enfocado/desenfocado». Se ajusta:

- **Ruido.** No disponemos de NPS. Propuesta propia: simular ruido del modelo del `.cal`, pasarlo por
  el mismo demosaico y medir cuánta energía deja en cada banda. Sin modelo, `noise_status=unknown`.
- **Banda muy fina.** El verde Bayer no muestrea todas las frecuencias altas diagonales, así que esta
  banda depende del demosaico. Solo se comparan mapas hechos con el mismo, salvo que se esté
  comparando demosaicos a propósito.
- **Comparación antes/después.** El informe la sitúa al final por el problema del registro. Para una
  misma captura no existe, así que se adelanta. La comparación entre dos capturas queda para después.

**Restauración.** Es un programa de investigación más amplio que el objetivo de mejorar levemente el
detalle. Se adoptan la separación entre acentuación y restauración, el trabajo en datos sin recortar,
la protección de saturación y halos y la trazabilidad. Se aplazan la reconstrucción conjunta
CFA+PSF, la deconvolución TV (riesgo de borrar craquelado y pincelada), la acentuación antes del
demosaico, la PSF variable, la trepidación, la multicaptura y el aprendizaje automático.

## 4. Módulo Detail

### 4.1 Qué señal se analiza

| Etapa | Cadena | Canal | Para qué |
|---|---|---|---|
| **Capture** (por defecto) | Negro, normalización y demosaico de resolución completa; sin ruido, óptica ni Sharpness | Verde de cámara | Juzgar la toma. No exige perfil |
| **Developed** | Receta completa, antes de codificar para pantalla y sin remuestreo de salida | Y lineal de XYZ | Juzgar el revelado y el efecto de Sharpness |

Los valores de una etapa no se comparan con los de la otra. Etapa, canal, demosaico y ventana quedan
registrados en cada resultado.

### 4.2 Cálculo

- FFT local con ventana de Hann, 128 px y paso 64 (opciones 64 y 256), normalizada por `sum(w²)`.
- Cuatro bandas en ciclos/px: muy fina 0,25–0,5; fina 0,125–0,25; media 0,0625–0,125; gruesa
  0,0156–0,0625.
- Métricas por ventana: energía por banda, `fine_band_energy` (las dos superiores), HFER y centroide.
- Estados: `VALID`, `LOW_CONFIDENCE`, `INSUFFICIENT_STRUCTURE`, `BELOW_NOISE_FLOOR`, `CLIPPED`.
- Procesado por teselas, con cancelación y presupuesto de memoria.

### 4.3 Pestaña

- Controles en la propia pestaña: etapa, mapa, ventana, opacidad, escala y botón *Analyze*. El cálculo
  va en segundo plano, como la evaluación de ruido.
- Visor propio con la imagen analizada y el mapa superpuesto (viridis), tramado donde no es evaluable
  y barra de color con unidades. La escala automática se rotula como contraste relativo.
- Tarjetas: detalle fino (mediana e IQR), HFER, cobertura válida y estado del ruido. Tabla por banda.
- Al pasar el cursor: valores, estado y espectro de la ventana.
- Exportación: JSON (sin NaN), NPZ con los mapas numéricos y PNG.
- El resultado queda obsoleto si cambia el RAW o un parámetro que afecte a la etapa.

### 4.4 Ampliaciones

SML para navegación rápida; anchura de bordes `W10–90` por ajuste ESF sobre bordes válidos, con su
cuadrícula; y comparación entre dos capturas registradas. Ninguna es necesaria para la primera
versión útil.

## 5. Bloque Sharpness

### 5.1 Posición en la cadena

```text
CFA → ruido → LCA → demosaico → óptica → color (XYZ D50) → tono y exposición
    → [Sharpness] → remuestreo → espacio de salida → exportación
```

Va después del tono para que la curva no amplifique los halos, y antes de la bifurcación del proxy
(`pre_branch_count` en `workflows/pipeline.py`) para que máster y proxy coincidan. Si se exporta
reducido, el remuestreo suaviza de nuevo; un enfoque de salida queda fuera de este proyecto.

Actúa solo sobre la luminancia: `XYZ' = XYZ · Y'/Y`. Así no cambia la cromaticidad ni crea colores
falsos. Requiere perfil, igual que HFP.

### 5.2 Primer método: multiescala con protección de ruido

1. Codificar Y con una curva perceptual reversible, sin recortar.
2. Separar dos escalas finas con una transformada *à trous* (spline B3, sin diezmar).
3. Reforzar cada banda solo donde supera `k·σ` del ruido; la ganancia nunca baja de 1.
4. Limitar la sobreoscilación al mínimo y máximo locales.
5. No tocar saturados, su vecindad ni valores de Y casi nulos.
6. Volver a lineal y aplicar la razón `Y'/Y`.

σ sale del modelo del `.cal` propagado como en 3; si falta, de una estimación robusta en zonas lisas.
La receta registra cuál se usó.

### 5.3 Segundo método: deconvolución leve

Richardson–Lucy amortiguado sobre Y lineal, PSF gaussiana de radio 0,4–1,2 px, pocas iteraciones
fijas y máscara de contraste. Se rotula como estimación bajo PSF supuesta, no como recuperación. La
anchura de borde medida en Detail puede sugerir el radio, sin presentarlo como la PSF del objetivo.
Entra cuando supere los mismos ensayos que el primer método. Se implementa desde la formulación
publicada, sin copiar código GPL de otros reveladores.

### 5.4 Controles y receta

| Parámetro | Rango de partida | Por defecto |
|---|---|---|
| `sharpen_amount` | 0–1 | **0** (no se aplica) |
| `sharpen_method` | `multiscale` (luego `deconvolution`) | `multiscale` |
| `sharpen_radius` | 0,5–2 px | 1,0 |
| `sharpen_noise_threshold` | 0–5 σ | 2 |
| `sharpen_halo_limit` | 0–1 | 0,8 |

Receta 1.4.0. Las anteriores cargan con `sharpen_amount = 0` y revelan igual que hoy.

### 5.5 Cómo se ve

La preview a media resolución no puede mostrarlo. Se verá en HFP, en la exportación y en una **lupa
100 %**: un recorte de unos 512 px revelado a resolución completa mientras se mueven los controles.
La lupa debe coincidir con el mismo recorte de la exportación, comprobado por prueba. El bloque lo
dirá en pantalla para que no parezca que el control no hace nada.

## 6. Integración

```text
src/scientific_raw/detail/     luminance, bands, validity, noise_floor, sharpen, compare
gui/widgets/detail_tab.py      pestaña Detail
gui/sections/sharpness.py      bloque Sharpness
```

| Área | Ficheros a tocar |
|---|---|
| Cadena y memoria | `workflows/pipeline.py`, operador `detail.sharpen` en el registro |
| Sesión y receta | `gui/state.py`, `provenance/develop_recipe.py`, `batch/runner.py` |
| Consumidores | `gui/hfp_service.py`, `gui/sections/export_output.py`, `gui/batch_dialog.py`, `cli/main.py` |
| Ventana | `gui/main_window.py`, `gui/agent_highlighter.py` |
| MCP | `mcp/tools.py`, `mcp/controller.py`, `mcp/qt_bridge.py`, manifiesto |
| Obligatorio por `AGENTS.md` | i18n `.ts`/`.qm`, `docs/Playbooks/`, `inventory/`, un ADR para la etapa nueva |

## 7. Fases y criterios de aceptación

| Fase | Entrega | Se acepta si |
|---|---|---|
| 0 | Confirmar los cambios pendientes del árbol; núcleo común y banco sintético | Sinusoides en su banda correcta; teselado igual a imagen completa |
| 1 | Detail: motor, pestaña, estadísticas, exportación, CLI y MCP | Imagen constante: no evaluable. Ruido puro: bajo el suelo de ruido. Desenfoque creciente: energía fina decreciente |
| 2 | Sharpness multiescala en receta, HFP, exportación, lotes, MCP y lupa | Cantidad 0: salida idéntica. Medias y cromaticidad conservadas. Halo y ruido en zonas lisas bajo límites fijados antes del ensayo. Recetas antiguas sin cambios |
| 3 | Comparación antes/después en Detail (ΔE por banda, en dB) | Par idéntico: 0 dB en ventanas válidas |
| 4 | Anchura de bordes (ESF) y SML | Error frente a bordes sintéticos publicado por rango |
| 5 | Deconvolución leve | Mejora frente al método multiescala sin más halo ni ruido |

Las fases 0–3 cubren las dos mejoras pedidas. 4 y 5 son ampliaciones.

La validación final de 1 y 2 necesita RAW propios: una carta con borde inclinado, varias aperturas e
ISO y alguna obra con textura fina. Las pruebas sintéticas no acreditan el comportamiento físico.

## 8. Decisiones pendientes

| Decisión | Recomendación |
|---|---|
| Primer método de Sharpness | Multiescala: no supone PSF y es más robusto |
| Sharpness en modo *Calibrated (scientific)* | No, igual que la reducción de ruido |
| Etapa de análisis por defecto | *Capture* |
| Orden de entrega | Detail antes que Sharpness, para medir lo que se implementa |
| Colores | El «mapa de gradientes» es una escala continua de energía, no la derivada de la imagen |
