# Estrategia de validación científica y metrológica

ID: SR-POL-VAL | v0.3.0 | Transversal. Esta política define pruebas y criterios iniciales, no una certificación ISO/FADGI ni una afirmación de superioridad frente a otros reveladores.

## 1. Separación de niveles de evidencia

| Nivel interno | Evidencia |
|---|---|
| SV0 | Integridad/contrato de recursos y versiones |
| SV1 | Pruebas matemáticas, vectores y equivalencia de implementaciones |
| SV2 | Pruebas radiométricas y geométricas sintéticas con referencia conocida |
| SV3 | Transferencia de la calibración a la misma captura (entrenamiento) |
| SV4 | Capturas independientes y escenas reales con referencia medible |
| SV5 | Robustez por cámara, modo, ISO, iluminación y contenido |
| SV6 | Rendimiento, reproducibilidad y operación de producción |

Los IDs SV evitan confundir estos niveles con V1–V5 del JSON productor. Allí V1 es modelo interno, V2 DCP exportado, V3 ganancia residual, V4 curva y V5 validación independiente. No convertir training residuals en generalización. La evidencia de un método, versión y dominio no se hereda automáticamente a otros.

## 2. Banco de pruebas

VAL-001: fixtures sintéticos en float64 con RGB constante, niveles cercanos al negro/saturación, rampas, impulsos, bordes acromáticos y cromáticos, patrones sinusoidales y Siemens, mosaico mediante CFA exacta, ruido Poisson-Gaussiano, defectos y desplazamientos conocidos. Documentar PSF, muestreo y modelo de ruido cuando se quiera simular captura; una imagen sRGB remosaicada es benchmark histórico, no medición RAW lineal. Conservar semillas, generador y hashes. Incluir cuatro fases Bayer y recortes impares.

VAL-002: usar la D90 del manifiesto como fixture de interoperabilidad de datos agregados; solicitar NEF y referencia CGATS original si se quiere verificar procedencia; ROI, referencias y estadístico efectivo ya exportados para prueba de extremo a extremo. DCP embebido como fixture disponible para comprobar equivalencia de fuentes, no requisito de evaluación de un JSON suficiente. Utilizar RAF de GFX para validar cámara y pixel-shift, y ampliar a NEF/CR2/CR3/ARW/DNG/3FR/IIQ según muestras reales. Registrar modelo y modo exactos, no aprobar una extensión completa con un archivo. Usar material patrimonial representativo (textiles, pintura, tramas, grabados), referencias independientes y carta medida. Separar datasets de ajuste, optimización, regresión y prueba ciega; registrar licencia y procedencia.

VAL-003: referencia pixel-shift con cobertura, registro, estabilidad fotométrica y evaluación de ruido. No es ground truth absoluto; si una captura pertenece a la fusión y también es entrada del algoritmo bajo prueba, declarar dependencia; preferir capturas independientes. DNG del fabricante solo comparador hasta verificar dominio. Comparar a la misma resolución espacial y con registro explícito; no comparar 400 MP a 100 MP sin metodología documentada.

## 3. Métricas y protocolos

| Familia | Métrica / método | Dominio y precaución |
|---|---|---|
| Equivalencia | error absoluto máximo, RMS, error relativo | CFA/RGB/XYZ; tolerancia por dtype |
| Radiometría | sesgo por canal, conservación de constantes, homogeneidad respecto a exposición | CFA/RGB lineal, lejos de saturación, reportar bordes |
| Transferencia de perfil | diferencia entre medias CFA y RGB reconstruido; ΔE00 tras misma transformación | misma ROI y estadístico, no exactitud absoluta |
| Tonal | OECF efectiva, RMSE Y y L*, sesgo, máximo, sombra/luz | XYZ relativo D50 y referencias; pesos explícitos |
| Color | ΔE00 media, mediana, P95, máximo; ΔL*, ΔC*, residuos por parche | blanco/observador/escala y condiciones declaradas |
| Detalle | MTF50, MTF10, MTF por canal, respuesta al impulso | separar resolución de overshoot; unidades ciclos/píxel nativo y salida |
| Artefactos | sobre/suboscilación, falso color en patrón neutro, energía espectral de alias | referencia y frecuencia de muestreo documentadas |
| Ruido | SNR, NPS, varianza y covarianza | distinguir ruido temporal y espacial; no inferir ISO general de un parche |
| Reconstrucción | RMSE/PSNR/SSIM, error CFA en muestras conocidas | PSNR rango explícito; consistencia CFA no garantiza buena interpolación |
| Operación | MP/s, RAM/VRAM pico, I/O, fallos | hardware, versiones, warmup, n repeticiones y distribución |

VAL-004: medir antes y después de DCP con el mismo neutral y contexto. Diferenciar error respecto a referencia RGB nativa, error colorimétrico respecto a instrumento y desviación entre algoritmos. Para transformaciones no lineales evaluar tanto T(media RGB) como media T(RGB), además de máscara y cobertura. Definir estadístico, erosión de ROI según soporte, alineamiento y exclusiones antes del ensayo. Reportar proporción de píxeles excluidos y resultados por canal. No optimizar solo ΔE00 medio de la carta.

VAL-005: en evaluación tonal, comparar identidad, ganancia y curvas candidatas con métrica objetivo ponderada y métricas de no regresión. El caso real selecciona ganancia 1.02244833 que empeora RMSE Y sin ponderar y ΔE00, aunque mejora objetivo WLS. El valor predeterminado será identidad externa, no una declaración de cumplimiento. Una curva afín ajustada a seis neutrales no identifica negro físico. No aplicar curva ni ganancia automáticamente sin criterio, alcance y evidencia. Ver [auditoría](../analysis/calibration_manifest_audit.md).

## 4. Criterios de aceptación por hito

| Hito | Gate |
|---|---|
| H01–03 | contratos, fase, masks, errores explícitos y 3 vectores RAW float64 |
| H04 | superpixel, bilinear, MHC y Menon: tests matemáticos, numeración de fases, rango y bordes, comparación de referencia |
| H05–06 | 10 vectores de color/ganancia float64, JSON autónomo y política de aplicación; DCP-only y par contrastado mediante fixtures específicos; declarar integridad binaria no comprobada si falta archivo |
| H07 | captura real revelada, misma ROI/estadístico, informe post-DCP y contraste independiente si disponible |
| H08 | algoritmos avanzados con evidencia de ventaja o nicho de uso y licencia auditada |
| H10 | secuencia GFX verificada, cobertura/registro, DCP compatible y validación multiframe |
| H11 | memoria acotada, pruebas de equivalencia tiles/CPU/GPU, 100/150/400 MP según modo |
| H15 | matriz de cámaras verificadas, dataset independiente, documentación y auditoría de distribución |

Los límites de exactitud física se fijarán por caso de uso y protocolo aplicable. Como umbrales de ingeniería provisionales, usar tolerancias del manifiesto para float64; para producción, política numérica y cotas por operador. Para transferencia de parches, proponer objetivo inicial ΔE00 adicional P95 ≤0.1 sobre ROI homogéneas verificadas como prueba de no regresión, no como criterio universal ni tolerancia normativa. Si no se alcanza, registrar efecto y diagnóstico; no recalibrar perfiles para ocultar sesgo. Establecer umbrales de MTF/falso color/ruido mediante campañas independientes, no mediante puntuaciones intuitivas.

## 5. Formato de evidencia

Cada ensayo tendrá ID, requisitos y algoritmo/versiones, dataset/hash, dominio, perfil/manifest/hash, neutral, parámetros, máscaras, métrica y unidad, hardware, repeticiones, resultados brutos, incertidumbre/limitaciones, estado y criterio evaluado. Guardar JSON/CSV de resultados y gráficos en un informe Markdown. El inventario apunta a evidencia inmutable y distingue hipótesis de resultados. ImageQA puede consumir resultados/exportaciones sin que el motor dependa de su interfaz ni de un LLM.

Fuentes del proyecto: Akkaynak et al. (2014), Burggraaff et al. (2019), Foi et al. (2008), Jin et al. (2021), Dubois (2005), Tedla et al. (2025). Complementar con ISO 14524 (OECF), ISO 19264-1 y FADGI según edición y finalidad; no trasladar umbrales de estos documentos sin consultar textos aplicables.

## Validación de interoperabilidad revisada (0.2.0)

VAL-010: separar (a) completitud del perfil y contexto para modo solicitado; (b) coherencia de hashes internos e integridad de recursos disponibles; (c) equivalencia numérica; (d) transferencia real y exactitud independiente. JSON suficiente puede satisfacer (a) y (c) sin binario; el ejemplar actual permite verificar (b) para los bytes embebidos. No afirmar integridad de bytes ausentes ni (d) sin capturas. Verificar JSON-only, DCP-only y par; distinguir perfil genérico de personalizado sin manifiesto, ambos sin garantía de transferencia. Probar LUT declarada presente sin payload, inconsistencia de matrices, AB/CC no identidad, neutral de escala distinta, hashes incoherentes y versiones desconocidas.

VAL-011: repetir los tres vectores RAW de cada manifiesto con sus propios niveles; generar casos sintéticos adicionales para negro espacial, fase, W y W+1, tabla de linealización pendiente, denominadores desiguales y máximos globales frente a tiles. El D90 no es fixture desigual. Validar los hashes de dominio y fingerprint con canonicalización del productor. Registrar que las pruebas sintéticas no proceden de su evaluador. Para ROI, consumir geometría, trimming efectivo y referencias XYZ/Lab ya exportados; verificar rasterización y máscaras con RAW y productor. Evaluar ganancia/curva por métricas múltiples, conservar objetivo ponderado y resultados de no regresión por separado; los defaults de selección del productor no son tolerancias universales de calidad.


## 9. Fixture actualizado: pruebas de interoperabilidad adicionales

VAL-012: `calibration_raw.json` permite validar 15 vectores (3 RAW, 7 RGB→XYZ, 5 ganancia); todos pasan en float64 con la auditoría limitada. Verificar 24 `fit_rgb`, 96 proporciones de recorte, recuentos de ROI y correspondencia de IDs. La adaptación Bradford del blanco de referencia D50 al blanco fuente D65 reproduce los 24 `reference_y` del fixture sin discrepancia numérica en el cálculo realizado. No confundir Y preparado con Y de referencia original. Registrar que la referencia es `UNKNOWN` y la incertidumbre no cuantificada. Comparar ΔE en XYZ/Lab de blanco común, evitando doble CAT.

VAL-013: pruebas negativas de corrupción base64, hash, tamaño, etiquetas/racionales, discrepancia JSON/binario, contexto y neutral, payload de LUT incompleto y perfiles no soportados; ver CAL-T15–19. H05 puede comenzar con este fixture; no afirmar parser general ni conformidad DNG completa por comprobar diez etiquetas. Vectores de ganancia prueban aritmética, no autorización.

VAL-014: para validación física reproducir ROI sobre el RAW identificado por hash, confirmar rasterización, exclusiones, fase y estadístico, y comparar con las referencias y métricas. El binario embebido ya no es un recurso faltante; aún falta NEF y contraste independiente. Obtener ejemplos con negros desiguales, LUT activa, contextos AB/CC no identidad, modo RAW conocido y secuencias GFX. `independent_capture=false` no cambia con el enriquecimiento del manifiesto.
