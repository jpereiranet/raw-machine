# Motor de reconstrucción: demosaicing y rutas multimodales

ID: SR-SPEC-REC | v0.3.0 | H04/H08/H10 | Dependencias: [RAW](raw_domain_specification.md), [pixel-shift](pixel_shift_specification.md), [precisión](../policies/numerical_precision.md).

## 1. Objeto y diseño

El motor transforma CFA lineal normalizada en RGB lineal nativo de cámara, conservando el dominio de ajuste del DCP. La reconstrucción debe ser independiente del color de salida. Se distingue mosaico de una captura, secuencia multiframe, RGB lineal ya reconstruido y monocromo; no se aplica demosaicing a RGB lineal. La primera versión solo certificará Bayer convencional de tres colores con cuatro fases; cualquier otro sensor se clasifica y se rechaza explícitamente si no soportado.

REC-001: el motor recibe `ImageBuffer` con CFA, fase, escala, máscaras, geometría, dtype y contexto. Devuelve RGB, máscara por canal de validez y soporte, mapa opcional de muestras medidas/reconstruidas, transformación geométrica, registro y diagnósticos. No aplica WB, matrices DCP, curvas, autoexposición, sharpening, reducción de ruido ni clipping implícitos. Si un método incorpora filtrado o modificación de muestras como parte matemática, declararlo. No considerar el método equivalente a su publicación si se modifica una etapa sustantiva sin versión propia.

REC-002: separar implementación de referencia de adaptadores/optimizaciones. Interfaz propuesta:

```python
result = reconstruct(
    cfa_buffer,
    algorithm_id="reconstruction.malvar2004",
    parameters={},
    backend="numpy",
    policy="strict",
)
```

La llamada no recibe un perfil DCP para la ruta general. Si AHD necesita una representación auxiliar de homogeneidad perceptual, declarará la matriz y blanco auxiliares y demostrará que no modifican el dominio de salida. La selección de algoritmo no puede alterar los parámetros efectivos de calibración.

## 2. Catálogo priorizado

| ID | Hito | Papel | Implementación / condición |
|---|---|---|---|
| `reconstruction.superpixel` | H04 | Referencia de medida | Propia, media igual G1/G2, escala 1/2 |
| `reconstruction.bilinear` | H04 | Baseline independiente por canal | Propia o Colour, bordes verificados |
| `reconstruction.malvar2004` | H04 | Referencia lineal multicanal | Colour Demosaicing BSD-3-Clause |
| `reconstruction.menon2007` | H04 | Candidato generalista adaptativo | Colour Demosaicing BSD-3-Clause |
| `reconstruction.mlri` | H08.1 | Residual avanzado de coste moderado | IPOL BSD-2-Clause, adaptar escala |
| `reconstruction.dlmmse2005` | H08.2 | Estimación estadística / ruido | Implementación independiente de Zhang y Wu |
| `reconstruction.ari` | H08.3 | Candidato de alta fidelidad | IPOL BSD-2-Clause, revisar memoria e iteraciones |
| `reconstruction.dcb` | H08.4 | Detalle fino / ausencia OLPF | Archivos BSD de LibRaw, auditoría de dependencias y adaptación float |
| `reconstruction.ahd` | H08.5 | Referencia histórica | Implementación independiente o compatible; matriz auxiliar explícita |
| `reconstruction.vng4` | H08.6 | Especializado G1/G2 | Investigar implementación compatible y tratamiento de cuatro fases |
| AMaZE / RCD | Investigación | Comparadores externos | No integrar código GPL al núcleo propietario sin licencia adecuada |

No se presupone una jerarquía universal de calidad. MHC es referencia de ingeniería, DDFAPD candidato inicial generalista; MLRI, ARI y DCB se comparan sobre GFX y sensores sin OLPF. DLMMSE se evalúa con ruido real y simulado. No seleccionar un algoritmo por marca de cámara sin evidencia. HA, RI, GBTF y MLRI+wei pueden permanecer como referencias del laboratorio, sin exponerlos todos en producción. Métodos neuronales y frecuenciales posteriores, con licencias de código/pesos/datos separadas y validación RAW lineal.

## 3. Especificación matemática inicial

### Superpixel (REC-010)

Para cada celda Bayer completa, tomar R y B en sus posiciones y G=(G1+G2)/2. No promediar ponderando por número de muestras global. Definir origen, centro geométrico de celda y recorte explícito de filas/columnas incompletas; salida H//2 × W//2 para origen de fase elegido. La media verde se corresponde con el criterio `EQUAL_CHANNEL_MEAN` de camera-calibrations para una celda válida, no necesariamente con la media recortada sobre un parche. No confundir con RGB a resolución completa; las muestras proceden de puntos distintos. Si falta uno de los verdes, el modo estricto invalida la celda para la medida; política alternativa explícita.

### Bilinear (REC-011)

Interpolación por canal con máscaras CFA y pesos lineales. Estimar muestras faltantes con vecindad del mismo color: G en R/B usa cruz axial, R/B en color opuesto usa diagonales, R/B en G usa dirección correspondiente al patrón. Conservar muestras conocidas. En borde usar soporte real renormalizado o padding de fase probado; no multiplicar por pesos de ceros sin normalizar. Declarar el tratamiento de máscara no válida. Probar campo constante de color en todo el soporte válido, incluido borde según política.

### MHC (REC-012)

Filtros 5×5 lineales con correcciones de segundo orden entre canales, dependientes de posición CFA. Ejemplo de G en R/B:

$$K_G=\frac18\begin{bmatrix}0&0&-1&0&0\\0&0&2&0&0\\-1&2&4&2&-1\\0&0&2&0&0\\0&0&-1&0&0\end{bmatrix}.$$

Implementar todos los filtros y máscaras a partir de la referencia licenciada, no solo el anterior. Radio de influencia interior 2 para la convolución; política de borde explícita, sin confundir `reflect` con preservación de fase. Las posiciones originales se restauran exactamente si esa es la especificación de la variante. No recortar valores negativos ni superiores a uno. Para el análisis de ruido, un operador lineal A permite calcular Σout=AΣinAᵀ sobre una vecindad, incluyendo covarianza entre canales y posiciones si procede. La respuesta es periódicamente variante por fase, no una convolución global única para todos los píxeles.

### DDFAPD (REC-013)

Usar implementación Menon 2007, con etapa de estimaciones direccionales, decisión a posteriori y refinamiento. Registrar si se activa refinamiento; analizar sensibilidad a escala, patrones, valores negativos y límites. No imponer linealidad: decisiones adaptativas pueden cambiar ante ganancias por canal y ruido. Validar conservación de muestras y comportamiento de borde en la versión efectiva, no solo por descripción del artículo.

### MLRI, ARI, DLMMSE, DCB (REC-020)

MLRI se basa en interpolación de residuos respecto a estimaciones guiadas y criterio laplaciano; ARI combina variantes/direcciones adaptativamente e iteraciones. Implementar primero el código de referencia con versión y licencia fijadas, reproducir benchmark reducido y adaptar parámetros a unidades normalizadas. Jin et al. (2021), tabla 4, reportan 0.6100 s para MLRI y 17.1670 s para ARI en 500×500 en su CPU; no extrapolar tiempos a GFX. DLMMSE debe reproducir estimaciones direccionales de diferencias cromáticas, estadísticas locales y fusión LMMSE de Zhang y Wu; las variantes de RawTherapee no son el mismo contrato. DCB exige verificar código BSD exacto y los supuestos de aritmética entera, clipping, escalado y refinamiento. Para todos, declarar número de iteraciones, radio de dependencia, unidades de regularización y posibles alteraciones de muestras. No portarlos todos a GPU hasta medir su beneficio.

## 4. Fase, máscaras y bordes

REC-030: soportar RGGB, BGGR, GRBG, GBRG mediante mapping real. Mantener etiquetas G1/G2 hasta la fusión; no deducir etiquetas a partir de orden RGB. El manifiesto de D90 usa GBRG; un ROI desplazado una fila cambia la fase. Las máscaras deben generarse usando origen global del tile. El patrón físico no depende de la orientación EXIF de visualización.

REC-031: diferenciar saturación, muestra inválida, muestra corregida y estimación. No usar saturados como referencia de calibración; para reconstrucción definir por algoritmo si se conservan, enmascaran o se aplica una variante. La primera versión no reconstruye altas luces. Un algoritmo externo que no acepta máscaras debe registrar su limitación y propagar un indicador conservador de soporte afectado; no declarar todos los píxeles válidos por ser finitos. Para el interior de un campo constante, exigir preservación por canal si esa propiedad está especificada. El borde físico puede tener contrato distinto, pero no se excluye del informe.

REC-032: `green_balance` del JSON es diagnóstico. Las diferencias del D90 (−0.157% mediana, 0.271% máximo abs.) no justifican equilibrar automáticamente. Verificar efectos de fases desiguales sobre promedios, artefactos periódicos y transferencia del perfil. Si se corrige G1/G2, versionar operación, ancla y efecto radiométrico; comparar con el ajuste original. En formato medio con desplazamiento óptico investigar VNG4/otros métodos, no imponerlos.

## 5. Relación con la calibración y WB

REC-040: el perfil se ajustó con CFA normalizada y media recortada de parches, sin WB previo. Por defecto reconstruir en `LINEAR_CAMERA_RGB` sin ganancias cromáticas previas y entregar al DCP con neutral explícito. Para estudios pre-WB vs post-WB, registrar receta experimental; si se prebalancea, devolver al dominio esperado mediante inversa de ganancias antes de aplicar DCP, sin pretender que la reconstrucción adaptativa sea idéntica (no conmutatividad). No duplicar WB dentro del evaluador.

REC-041: para reproducir extracción de carta, utilizar exactamente las mismas ROI de sensor, máscara y estadístico, con erosión adicional documentada para excluir soporte de bordes del algoritmo. El JSON actualizado contiene `fit_rgb`, `cfa_mean`, estadísticas, ROI y trimming efectivo; según la aclaración, las ROI son polígonos [x,y] RAW_VISIBLE con origen (ox,oy) hacia RAW_FULL; `trimmed_mean` usa k=floor(n·p) y descarta k valores de cada cola, p por parche (0.05 en el fixture actualizado). Si k=0 o 2k≥n se usa media simple. Excluir saturados antes del estimador. Sin geometría y configuración efectiva no afirmar identidad de medidas. Informar sesgo absoluto y relativo entre RGB de CFA y reconstruido, y ΔE00 tras la misma transformación; diferenciar T(media RGB) de media T(RGB) para LUT y no linealidades. Utilizar referencias independientes para exactitud real.

REC-042: la ganancia residual del manifiesto se sitúa tras DCP, no como ajuste de la CFA. El perfil D90 de ejemplo y sus vectores no autorizan la aplicación de la ganancia ni una curva de linealización. No elegir algoritmos optimizando solo ΔE00 medio de los 24 parches de ajuste.

## 6. Ejecución y selección

REC-050: implementar primero NumPy/SciPy y adaptadores Colour. Un kernel float64 de referencia precede a la optimización float32/Numba/CuPy. El registro indica precisión, backend, halo derivado de dependencia y prueba de equivalencia de tiles. Para ARI/otros iterativos, el halo se deriva del soporte acumulado y de cualquier dependencia global, no de un filtro elemental. Presupuesto de memoria desde H04; pruebas de 100/150 MP en H11. Fallback no cambia algoritmo en silencio.

REC-051: el selector solo puede recomendar métodos basados en propiedades validadas y condiciones de captura. Por defecto provisional MHC para referencia y DDFAPD para exploración general; no anunciar `maximum fidelity` sin evidencia. Para la producción, selección por receta e identificación de versión. Un agente puede consultar inventario y solicitar comparación en ROI, pero la decisión no depende de una salida visual generada por el LLM.

## 7. Aceptación y pruebas

| ID | Ensayo | Requisito |
|---|---|---|
| REC-T01 | Campos constantes de diferentes colores, fases y niveles | Error dentro de tolerancia; medir sesgo interior y borde |
| REC-T02 | Remosaicar RGB de interpoladores que preservan muestras | Igualdad de muestras originales válidas dentro de precisión; no usar como única medida |
| REC-T03 | Rampa, impulso, escala de exposición, negativos y >1 | Documentar respuesta, homogeneidad y rangos; no clipping oculto |
| REC-T04 | Patrones impares, crops, tiles | Fase correcta, equivalencia espacial y máscaras |
| REC-T05 | Ruido Poisson-Gaussiano, saturados, defectos | Sesgo, dispersión, propagación y artefactos |
| REC-T06 | Bordes cromáticos, Siemens, textiles y tramas | MTF, aliasing, falso color y overshoot |
| REC-T07 | DCP y carta de calibración, misma ruta/ROI | Sesgo RGB y ΔE de transferencia; ROI y estadístico disponibles; pendiente RAW y rasterización; JSON suficiente o DCP contrastado |
| REC-T08 | Escenas GFX pixel-shift, capturas independientes | Error RAW lineal y post-DCP, referencia registrada y validada |
| REC-T09 | Rendimiento, pico RAM/VRAM, 24–150 MP | Cumplir presupuesto declarado, sin cambiar calidad silenciosamente |

H04 requiere cuatro modalidades iniciales registradas y tests; H08 promueve solo variantes que superen gates de calidad/recursos; no se exige que todas mejoren sobre todas las métricas. Ver [validación](../policies/validation_strategy.md).

## 8. Bibliografía y código

- Malvar, He y Cutler (2004), *High-quality linear interpolation for demosaicing of Bayer-patterned color images*, DOI 10.1109/ICASSP.2004.1326587 (PDF del proyecto). Menon, Andriani y Calvagno (2007), DOI 10.1109/TIP.2006.884928 (PDF del proyecto). Código: https://github.com/colour-science/colour-demosaicing (BSD-3-Clause, confirmar versión fijada).
- Zhang y Wu (2005), *Color demosaicking via directional linear minimum mean square-error estimation*, DOI 10.1109/TIP.2005.857260 (PDF del proyecto). Kiku et al. (2016), *Beyond Color Difference: Residual Interpolation for Color Image Demosaicking* (PDF del proyecto).
- Jin, Guo, Morel y Facciolo (2021), *A Mathematical Analysis and Implementation of Residual Interpolation Demosaicking Algorithms*, DOI 10.5201/ipol.2021.358 (article.pdf); https://www.ipol.im/pub/art/2021/358/ (software BSD-2-Clause).
- Dubois (2005), *Frequency-domain methods for demosaicking of Bayer-sampled color images*; Guo et al. (2024), *How to Best Combine Demosaicing and Denoising?*; Tedla et al. (2025), *Examining Joint Demosaicing and Denoising for Single-, Quad-, and Nona-Bayer Patterns* (PDFs del proyecto). DCB: https://github.com/LibRaw/LibRaw/blob/master/COPYRIGHT (auditoría individual pendiente).

REC-060: los algoritmos no dependen de la fuente física del perfil. Validar transferencia utilizando la misma definición cromática efectiva, procedente del JSON autónomo preferente o de un DCP, con contexto fijado. Para comparar medias de ROI conservar estadísticos del productor y declarar cualquier erosión o diferencia de soporte. No sustituir la ausencia de XYZ/Lab de referencia por valores inferidos de Y.


## 12. Reproducción del muestreo del productor

REC-061: usar geometría y estadístico por parche del manifiesto actualizado. `sampling_polygon` está en RAW_VISIBLE según la referencia técnica del productor; preservar vértices flotantes, no redondear prematuramente. `bounding_box` delimita la región y `sampling_area_pixels` el recuento previo a separar planos. Confirmar con el productor convención de inclusividad, rasterización, centro de píxel y máscaras de exclusión: los polígonos no son máscaras bit a bit. Verificar `count_total` por fase, `count_valid`, saturación y recuentos; discrepancias bloquean afirmar igualdad exacta del muestreo. No usar la ROI de calibración sobre otra captura sin registro geométrico y comprobación de identidad.

Para `trimmed_mean`, ordenar muestras válidas no saturadas por fase, k=floor(n·p), recortar k por cada cola si k>0 y 2k<n; en otro caso media simple. Leer p por parche, no fijar 0.05 salvo default explícito de versiones históricas marcado no verificado. Comprobar `effective_trim_proportion_per_tail`=k/n cuando se recorta, y 0 cuando no. El fixture actual presenta p=0.05 en 24 parches; las 96 fracciones coinciden con los recuentos. `fit_rgb=[mean_R,(mean_G1+mean_G2)/2,mean_B]` reproduce todos los parches; `cfa_mean` representa el estimador seleccionado. No fusionar verdes ponderando por número de píxeles. Conservar máscaras y coordenadas.

REC-062: separar tres ensayos: (1) repetición exacta de estadísticas CFA del productor, (2) comparación CFA vs demosaicing en soporte espacial común, (3) ΔE00 frente a referencia colorimétrica. Para (2), documentar erosión por halo, exclusiones y estimador aplicado a RGB; recalcular CFA en la misma región erosionada y no comparar directamente con `fit_rgb` de otra ROI. Para (3), mapear IDs de forma biyectiva y usar XYZ/Lab en el blanco y escala adecuados; referencia original D50 y valores preparados D65 son distintos. En el fixture A01↔A1, etc., mapeo validado por Y tras Bradford; no asumir universalmente ese patrón. Para transformaciones no lineales evaluar T(estadístico RGB) y estadístico T(RGB) separadamente.

REC-T12: validar 24 geometrías, recuentos, trimming y asociación a referencias; comprobar la rasterización contra el NEF cuando esté disponible. La auditoría actual verifica coherencia de agregados (372527 píxeles en suma de ROI), no los píxeles originales ni un algoritmo de demosaicing ejecutado.
