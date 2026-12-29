# Análisis de detalle {#detail_analysis_overview}

## 1. Propósito y alcance {#panel_overview}

La pestaña **Detail** (`Detalle`), después de **Noise**, representa en falso color
cuánta energía de detalle hay en cada zona de una captura y resume esas medidas.
Es un diagnóstico: no modifica la imagen, la receta ni la exportación.

No mide enfoque ni nitidez del objetivo. La energía de alta frecuencia depende de
la textura de la escena, el ruido y el demosaico; un valor bajo no demuestra
desenfoque y ningún mapa afirma que una zona esté enfocada.

## 2. Prerrequisitos e insumos {#prerequisites}

1. Un RAW Bayer cargado. Superpixel no se admite: se necesita un demosaico de
   resolución completa (el de la sección `4. Demosaicing`).
2. Etapa `Developed`: además, un perfil de color (CAL, DCP o datos de cámara).
3. Suelo de ruido (solo etapa `Capture`): el paquete `sensor-noise-core` y un
   modelo de ruido disponible según `Noise source` de la sección `6. Noise`.

## 3. Referencia de controles y parámetros {#ui_controls_reference}

| Control | `ui_id` | Valores (defecto) | Efecto |
|---|---|---|---|
| `Stage` | `detail.stage_combo` | `Capture (demosaic only)`, `Developed (current settings)` (captura) | Elige el canal analizado |
| `Window` | `detail.window_combo` | 64, 128, 256 px (128) | Lado de la ventana; paso de media ventana |
| `Analyze` / `Cancel` | `detail.analyze_btn`, `detail.cancel_btn` | | Cálculo en segundo plano, cancelable |
| `Export…` | `detail.export_btn` | | JSON, NPZ y PNG |
| `Map` | `detail.map_combo` | detalle fino, cuatro bandas, HFER, centroide, fiabilidad de la medida (detalle fino) | Mapa dibujado sobre la imagen |
| Escala | `detail.scale_combo`, `detail.scale_low`, `detail.scale_high` | automática o fija (automática) | Límites del color |
| `Overlay` | `detail.opacity` | 0–100 % (65 %) | Opacidad del mapa |

### Etapas {#stages}

* **Capture**: resta de negro, normalización y demosaico; se analiza el verde de
  cámara. No aplica reducción de ruido, óptica, balance ni perfil.
* **Developed**: revelado completo con los ajustes actuales; se analiza la
  luminancia lineal Y de XYZ D50.

Los valores de una etapa **no son comparables** con los de la otra.

### Magnitudes {#metrics}

Cada ventana se pondera con Hann y se transforma por Fourier. La energía de una
banda es su contribución a la varianza de la señal (una sinusoide de amplitud A
aporta A²/2); en pantalla se expresa en dB.

| Banda | ciclos/px | Periodo |
|---|---|---|
| Muy fina | 0,25–0,5 | 2–4 px |
| Fina | 0,125–0,25 | 4–8 px |
| Media | 0,0625–0,125 | 8–16 px |
| Gruesa | 0,015625–0,0625 | 16–64 px |

`Fine detail` es la suma de muy fina y fina. `HFER` es su porcentaje sobre las
cuatro bandas. El centroide es la frecuencia media ponderada por potencia.

### Fiabilidad de la medida {#validity_states}

El mapa `Measurement reliability` no mide detalle ni nitidez: indica en qué
ventanas se puede confiar en los demás mapas. Su leyenda da el porcentaje de
ventanas de cada color (`<1 %` o `>99 %` cuando redondear ocultaría que hay
algunas). Las estadísticas usan solo las ventanas válidas.

`Baja confianza` y `Bajo el suelo de ruido` solo pueden aparecer en la etapa
Captura con un modelo de ruido disponible. Sin suelo de ruido, la leyenda avisa
de que ahí no se distingue el ruido del detalle.

| Estado | Criterio |
|---|---|
| Válida | Señal utilizable |
| Baja confianza | Energía por encima del suelo de ruido, pero menos del doble |
| Sin estructura | Energía total prácticamente nula (área uniforme sin ruido) |
| Bajo el suelo de ruido | Energía no distinguible del ruido modelado |
| Recortada | Más del 0,1 % de la ventana al 99 % del blanco o cerca |
| Datos no válidos | Más del 0,1 % de muestras no finitas o inválidas |

## 4. Flujo operativo paso a paso {#operational_workflow}

1. Cargar el RAW y elegir demosaico.
2. Abrir **Detail**, elegir etapa y ventana y pulsar `Analyze`.
3. Revisar primero el mapa de fiabilidad y la tarjeta `Noise floor`.
4. Elegir un mapa. Apuntar a una ventana para ver sus valores y su espectro radial.
5. Para comparar capturas, usar escala fija y los mismos ajustes y etapa.
6. Exportar si se necesita conservar la evidencia.

Al cambiar un ajuste que afecta a la etapa analizada, el resultado se marca como
desfasado. Al cargar otro RAW se descarta.

## 5. Resultados y visualizaciones {#outputs_and_visualizations}

* Mapa superpuesto sin interpolar: una celda por ventana. Trama gris donde no es
  evaluable; trama oscura en baja confianza. Los bordes sin celda no se evalúan.
* Tarjetas: detalle fino (mediana e intervalo intercuartílico), HFER, cobertura
  válida y estado del suelo de ruido.
* La pestaña se divide en dos columnas iguales, como las demás de análisis: mapa
  a la izquierda y datos a la derecha.
* Bajo las cuatro cifras, dos pestañas: `Gráfico de frecuencias` (espectro
  radial y datos de la ventana apuntada) y `Tabla de estadísticas` (por banda,
  de toda la imagen).
* Las estadísticas usan **solo ventanas válidas**.
* Exportación: `<nombre>.json` (versión de esquema, procedencia, resumen, avisos;
  los valores no definidos son `null`), `<nombre>.npz` (mapas numéricos) y
  `<nombre>.png` (mapa visible). No sobrescribe sin confirmación.

## 6. Criterios de decisión e interpretación {#decision_criteria}

* La escala automática muestra contraste relativo dentro de una imagen: dos mapas
  automáticos no se comparan por sus colores.
* Con suelo de ruido `Unknown`, el ruido puede aparecer como detalle fino, sobre
  todo en ISO alto y sombras.
* `Approximate` indica un demosaico no lineal: la transferencia del ruido se
  estima con ruido sintético y no es exacta.
* El demosaico cambia la energía muy fina; comparar capturas con el mismo.

## 7. Errores frecuentes y resolución {#troubleshooting}

| Síntoma | Causa | Resolución |
|---|---|---|
| `The developed stage needs a calibration profile` | No hay CAL, DCP ni datos de cámara | Cargar un perfil o usar `Capture` |
| `Detail analysis needs a full-resolution demosaicing` | Superpixel seleccionado | Elegir otro demosaico |
| Casi todo `Below noise floor` | Zona uniforme o ISO alto | Es el resultado: no hay detalle medible |
| Suelo `Unknown` | Falta el paquete o el modelo de ruido | El motivo figura en `provenance.noise.reason` del JSON |

## 8. Automatización, alcance y limitaciones {#automation_and_limitations}

### Automatización disponible {#automation_scope}

CLI:

```bash
scientific-raw detail captura.raf --window 128 --output detalle.json
```

Opciones: `--stage capture|developed`, `--demosaicing`, `--manifest`, `--profile`,
`--color-source`, `--mode`, `--wb`, `--noise-source`, `--denoise-catalog`, `--map`,
`--overwrite`. Sin `--output` solo imprime el informe. En `developed`, la CLI
**no** aplica objetivo, LCA ni reducción de ruido.

MCP: `analyze_detail`, `get_detail_analysis` (estado, informe, una ventana con
`window_row`/`window_column` y un mapa con `map_name`), `cancel_detail_analysis`
y `export_detail_analysis`. Funcionan con GUI y sin ella, con los ajustes de la
sesión. `select_gui_tab` admite `detail`.

### Comportamiento verificado, elementos pendientes y limitaciones {#verified_and_limits}

* Verificado con datos sintéticos: sinusoides en su banda, energía de ruido
  blanco, imagen constante, recortes, desenfoque creciente, suelo de ruido a
  través del demosaico bilineal, DNG sintético en ambas etapas, CLI, MCP y
  pestaña sin pantalla.
* Tiempo medido en la etapa `Capture` con Malvar y suelo de ruido, sobre DNG
  sintéticos: unos 5 s en 24 MP y 22 s en 100 MP (un solo equipo y ejecución).
* Pendiente: validación con capturas reales (RAF GFX), umbrales de baja
  confianza y suelo de ruido con datos físicos, memoria máxima y tiempo de la
  etapa `Developed`.
* La etapa `Developed` no propaga el modelo de ruido (estado `Unknown`).
* Cancelar no interrumpe un paso ya iniciado (decodificación o demosaico).
* La receta no guarda ajustes de esta pestaña: es un diagnóstico.
