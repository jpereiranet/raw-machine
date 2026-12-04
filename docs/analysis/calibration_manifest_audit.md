# Auditoría actualizada del manifiesto de camera-calibrations — v0.3.0

Fecha: 2026-12-03. Fuente primaria actual: `calibration_raw.json`, `cm-7d6702a85449`, esquema 1.0.0, single_capture/basic. Comparado con `camcal.calibration.json` y la referencia técnica complementaria. Los apartados históricos se conservan al final exclusivamente como evidencia de la revisión anterior; sus pendientes no prevalecen sobre los siguientes resultados. No se ha inspeccionado el código fuente del productor ni ejecutado el revelador RAW.

## A. Estado de las ampliaciones solicitadas

| Solicitud de v0.2.0 | Evidencia actual | Estado y limitación |
|---|---|---|
| Coeficientes HueSatMap | `profile.hue_sat_map.axis_order`, `components`, `maps=[]`; DCP embebido completo | Infraestructura presente; mapa ausente, fixture activo aún necesario |
| Contexto efectivo AB/CC | `profile.evaluator_context` incluye matrices, fuentes, blanco, CCT y flags | Resuelto para identidad; no se ha ensayado contexto no identidad |
| Geometría ROI | `patch_measurements[].geometry` en los 24 parches | Exportada; máscara bit a bit y rasterización pendientes de verificar |
| Recorte efectivo | `sampling_estimator`, `trim_proportion_per_tail`, `effective_trim_proportion_per_tail` | Exportado y comprobado en 96 planos |
| XYZ/Lab | `reference_target.patches[]`, 24 registros, XYZ relativo y original, Lab, incertidumbres y campos originales | Exportados; fuente UNKNOWN e incertidumbre null; distinguir referencia y objetivo preparado |
| Vectores RGB negativos y >1 | `synthetic_negative_rgb`, `synthetic_above_one_rgb` | Exportados y reproducidos; falta caso exactamente 1 y LUT activa |
| Modo sensor | `acquisition.sensor_readout_mode` | Campo presente, null |
| Bits y compresión | `acquisition.raw_bit_depth`, `raw_compression` | Campos presentes, null; no inferir por white level |
| Sesión/unidad | `acquisition.session_id`, `device.unit_id` | Ambos null; no acreditar equivalencia de sesión |

Adición importante no limitada a la lista: `profile.storage=embedded_base64`, `embedded_dcp_base64`. `profile.file=embedded.dcp` es lógico. Se han decodificado 404 bytes y comprobado SHA-256 `be826501d0cd17b9282579d996a8323aaa2fe3eed85cb15a41f4b66938d305d6`, coincidente con el perfil, aplicabilidad y vectores. El hash anterior era distinto aunque las matrices son idénticas. No asociar el DCP histórico al nuevo manifiesto. El script ha inspeccionado diez etiquetas IFD y contrastado matrices, nombre, modelo, iluminante, curva, offset, negro de representación y ausencia de mapas. Los bytes internos permiten utilizar un único archivo de calibración y recuperar estructuras no duplicadas cuando estén soportadas. No se requiere generar un archivo DCP temporal. No se ha comprobado el parser general ni el soporte de todos los tags de intercambio.

## B. Pruebas numéricas realizadas

| Prueba | Resultado |
|---|---|
| RAW→canónico, 3 casos | Error máximo float64 0; float32 1.90735e-8 |
| Camera RGB→XYZ, 7 casos | Error máximo float64 0; float32 1.57359e-7 |
| XYZ→XYZ con ganancia, 5 casos | Error máximo float64 0 |
| Total | 15/15 casos dentro de tolerancias float64 del productor |
| `fit_rgb` desde cuatro planos | 24/24 exactos |
| Trim efectivo | 96/96 exactos según floor(n·p)/n; p=0.05 |
| Recuentos | 24/24 sumas de count_total coinciden con área; 372527 píxeles en suma de ROI; bbox dentro de tamaño visible |
| Referencias | 24/24 asociadas con alias A01→A1, etc., sin colisión; Y tras Bradford D50→D65 coincide exactamente en cálculo float64 |
| raw_domain.id / processing_fingerprint | Recalculados, coincidencia exacta |
| config_hash | Coincide empíricamente con canonicalización Python |

El nuevo contexto explícito fija AB=CC=I, blanco fuente D65, neutral efectivo [0.36335629179331297,0.7618900303951368,0.7234704559270517], HueSatMap true (ausente), LookTable/curva/offset false. La matriz efectiva no cambia respecto al ejemplo histórico. La ganancia sigue siendo 1.0224483329457223, no autorizada automáticamente; los resultados V2/V3 de ΔE00 medio 1.041374→1.064805 y RMSE Y 0.005059→0.014294 sustentan la política conservadora anterior. `tone_correction.nodes_xy` y `nodes` son null. No hay validación independiente. El manifiesto declara las mismas convenciones y fingerprint que antes; esos identificadores no cubren todos los datos nuevos.

La asociación de IDs se ha comprobado específicamente para esta carta mediante correspondencia biyectiva y Y preparado. No es una regla general de normalización de identificadores. Las referencias incluyen campos espectrales originales (380–730 nm cada 10 nm); preservarlos sin atribuirles incertidumbre o condiciones espectrales no declaradas. La adaptación de referencia D50 a D65 es aproximación Bradford, no reintegración bajo SPD medida. La geometría no demuestra equivalencia de máscara sin el RAW original. El negro es cero y denominadores iguales a 3827 en los cuatro planos; siguen sin probarse casos reales de negro espacial y denominadores diferentes.

## C. Requisitos pendientes actuales

P0 para implementación general: esquema/contrato oficial del productor y parser DCP seguro; fixtures con mapas activos, AB/CC no identidad y perfiles multi-iluminante; ejemplos RAW discriminantes con negros y blancos diferentes, tablas/deltas y modos conocidos. P1 para transferencia física: NEF original, reglas exactas de rasterización/exclusiones y referencia original para contrastar procedencia, verificación de cámara/sesión, capturas independientes y GFX multiframe. P2: caracterización específica del ruido temporal, campo plano, aberración y linealidad intrínseca. Ninguno impide comenzar el núcleo matricial, pero restringe las declaraciones de soporte y exactitud. No exigir más un DCP externo al nuevo JSON; su integridad interna ya es verificable. No se han distribuido los manifiestos originales ni el DCP extraído, por contener datos de usuario y porque no se solicitaron como entregable.

Reproducción: `python tools/audit_manifest.py /ruta/calibration_raw.json`. Resultados en `audit_results.json`; script de alcance limitado, no valida esquema general ni archivos RAW. La prueba histórica queda en `audit_results_v0.1_historical.json`.

---

# Anexo histórico — auditoría v0.2.0 (superada por A–C en caso de discrepancia)

# Auditoría del manifiesto real de camera-calibrations

Estado: análisis reproducible de un ejemplar, 2026-12-03. No equivale a una auditoría del repositorio ni a la validación del perfil binario. Fuente primaria: `camcal.calibration.json`, esquema 1.0.0, aplicación 0.1.0, modo `basic`, `single_capture`. Se ha inspeccionado el JSON completo y se han recalculado operaciones con NumPy en float64. No se distribuye una copia del manifiesto (incluye una ruta local).

## 1. Evidencia disponible

| Ruta en JSON | Observación | Uso en el revelador |
|---|---|---|
| `/profile` | DCP de 396 bytes, Nikon D90, un iluminante D65, ColorMatrix1 y ForwardMatrix1, curva identidad, sin HueSatMap ni LookTable, BaselineExposureOffset 0 | Identificación, contrato de evaluación y comprobación del DCP real |
| `/raw_domain` | GBRG con fases G1/B y R/G2; visible 4310 × 2868 (ancho/alto confirmado en la referencia técnica); rawpy 0.28.0 / LibRaw 0.22.2; negro 0 y blanco 3827 para las cuatro fases; denominador común 3827; `dng_per_plane_max_black`; negativos preservados | Reproducir la convención, no copiar niveles de una toma a otra |
| `/processing_history` | 7 pasos; no se aplica tabla DNG explícita; se sustrae negro, normaliza y muestrea CFA con media recortada, se fusionan verdes con igual peso, se adapta referencia Bradford D50→D65, se ajusta CCM sin WB previo | Contrato del ajuste y control de doble aplicación |
| `/patch_measurements` | 24 parches, todos incluidos, medias CFA, desviaciones, recuentos, saturación, gradiente, `detrended_std`, `fit_rgb`, pesos, referencia Y | Referencia radiométrica agregada; no contiene píxeles ni geometría ROI |
| `/reference_target` | ColorChecker Classic M0, observador CIE 1931 2°, blanco D50, XYZ relativo Y=1, fuente UNKNOWN | Referencia de color; identidad por hash, procedencia no acreditada |
| `/color_characterization` | Modelo LINEAR_MATRIX, convención fila, destino XYZ relativo D65; aproximación Bradford; sin demosaicing | No confundir matriz de ajuste con etiquetas DCP |
| `/white_balance` | Neutral medido, ganancias de cámara y estimaciones multipunto; ganancias del ajuste unidad; requiere confirmación | Proponer blanco de sesión, no multiplicar canales automáticamente |
| `/exposure_normalization` | Ganancia 1.0224483329457223, +0.03202794 EV, después del DCP; no reutilizable en otras capturas | Candidato, desactivado por defecto |
| `/tonal_response` | Series CFA y Y tras DCP, identidad, ganancia, afín y potencial; PCHIP no solicitado | Diagnóstico y selección experimental |
| `/tone_correction` y `/radiometric_linearization` | Respectivamente `not_required/forbidden` y `not_established/diagnostic_only` | No ejecutar correcciones |
| `/green_balance` | Mediana G1-G2 relativa −0.157254%; máximo absoluto 0.271142% | Diagnóstico, no equilibrado automático |
| `/noise_statistics`, `/spatial_diagnostics` | `not_requested`; ruido temporal no aislado | No hay modelo de ruido ni flat-field aplicable |
| `/validation` | V1 modelo, V2 DCP, V3 DCP+ganancia, V4 no requerido, V5 no disponible | Resultados sobre entrenamiento, no validación independiente |
| `/test_vectors` | 3 casos RAW, 5 RGB→XYZ, 5 XYZ→XYZ corregido | Pruebas numéricas de interoperabilidad |
| `/corrections`, `/applicability`, `/provenance` | Aplicar una vez, dependencias, conflictos, hashes, política desconocido=no autoaplicar | Motor de autorización y trazabilidad |

## 2. Reconstrucción de la ruta colorimétrica declarada

Con columnas, C=ColorMatrix1, F=ForwardMatrix1, w=blanco D65 con Y=1. Se ha comprobado que n=Cw=(0.36335629179331297, 0.7618900303951368, 0.7234704559270517). Con AB=CC=I (hipótesis del análisis inicial, ahora aclarada por el productor para el contexto por defecto), los cinco vectores se reproducen mediante `A = F @ diag(1/n)` y `XYZ = A @ RGB`. No es preciso estimar una matriz alternativa. El error absoluto máximo calculado en float64 con la misma operación matricial por lote es 0 a la precisión de los números serializados; con matriz y datos float32 fue aproximadamente 4.70e-8. Esto verifica coherencia interna, no conformidad universal con el SDK ni corrección del DCP binario. F·[1,1,1] = [0.9643,1,0.8252], ligeramente distinto del blanco D50 de referencia [0.9642956764,1,0.8251046025]. Conservar valores serializados en reproducción; cualquier renormalización necesita una política distinta y nuevos vectores. Condiciones 2-norma de C≈2.846 y F≈2.286.

La neutralidad del evaluador NO es el neutral medido. Normalizado a G=1, el primero es [0.47691435,1,0.94957333], el segundo [0.47825691,1,0.90826340]. El blanco declarado por la cámara es otro candidato. Las ganancias relativas derivadas del neutral del evaluador son [2.09681254,1,1.05310455], frente a las medidas [2.09092640,1,1.10100219]. Además, normalizar n a G=1 antes de invertirlo cambia la escala absoluta de XYZ por el factor 0.76189003. No sustituir el neutral ni su escala durante una prueba de equivalencia; utilizar una política explícita para otras capturas. El blanco de referencia D50 no es el iluminante de captura D65; el SPD no fue medido y el conjunto de referencia se adaptó por Bradford, no por reintegración espectral.

Los 24 `fit_rgb` reproducen R, (G1+G2)/2 y B de `cfa_mean` exactamente con los números del JSON. Falta, sin embargo, especificar la fracción de recorte y las coordenadas de las ROI para repetir la extracción desde el NEF. El perfil reporta ΔE00 medio 1.041374 y máximo 2.552502 (V2), con diferencia modelo/DCP media 0.014807 y máxima 0.039753. V1 y `color_characterization.training_metrics` usan contextos distintos de evaluación; no mezclar sus cifras. El roundtrip de 27 puntos del inspector es una prueba de inversión interna; no mide exactitud de color real.

## 3. Hallazgo tonal que cambia el diseño

| Métrica en seis neutrales | Identidad | Ganancia propuesta | Afín (diagnóstico) |
|---|---:|---:|---:|
| RMSE Y | 0.00505917 | 0.01429449 | 0.00271036 |
| RMSE L* | 0.703331 | 0.848644 | 0.216599 |
| Error máximo L* | 1.424886 | 1.277904 | 0.368264 |

La ganancia mejora el objetivo ponderado relativo (suma ponderada de residuos cuadrados: 0.01436885 → 0.01148213), pero empeora RMSE Y sin ponderar 2.83 veces y empeora el error de color global V2→V3 (ΔE00 medio 1.041374→1.064805; máximo 2.552502→2.971255). El ajuste por mínimos cuadrados sin ponderación produciría k≈0.99370819, y el estimador de mediana logarítmica del manifiesto da 1.00276309. No es un fallo algebraico del WLS; sí una razón para no equiparar `selected_model` a una mejora general ni a autorización. El ajuste afín no demuestra error de negro electrónico. En esta muestra, conservar el resultado DCP sin ganancia ni curva externa como valor predeterminado; permitir comparación explícita, no cambiar las decisiones de la aplicación productora. El umbral `identity_max_abs_l_star=1.0` no se satisface en esta toma; identidad predeterminada no significa conformidad con un objetivo metrológico.

## 4. Resolución de los doce puntos tras la aclaración técnica

Fuente adicional: `calibration_json_technical_reference.md` (documento aportado por el responsable del productor; referencias a rutas y líneas de su implementación). Se ha contrastado la descripción con el JSON recibido, no se han abierto los archivos fuente enlazados ni el esquema/contrato hermano. Se conserva la auditoría histórica de las secciones 1–3 y se actualizan sus pendientes. La identidad AB/CC queda documentada para el contexto por defecto, no universalmente.

| Punto | Estado actualizado | Trabajo pendiente |
|---|---|---|
| 1 Normalización desigual | Fórmula aclarada: LUT pendiente, negro base + deltas, Dp=Wp−max negro por plano, saturación L(d)≥Wp, sin clipping | Fixture real con deltas, blancos distintos y estados de decodificador; implementar RAW-RAD-004 |
| 2 ID dominio | Canonicalización Python SHA-256[:8] documentada y comprobada en D90 | Exportar radiometric_mode explícito si necesario; no tratar ID como garantía de cámara |
| 3 Fingerprint | Payload exacto documentado y comprobado en D90 | Esquema oficial, canonicalización formal de config_hash (coincide en ejemplo, no documentada en aclaración) |
| 4 Evaluador DCP | AB/CC identidad por defecto, ecuaciones, escala, flags y cuantización SRATIONAL 10000 aclarados | Serializar contexto efectivo si difiere, firmas, blanco/neutral y flags; probar más perfiles |
| 5 Golden RAW | Generador usa niveles efectivos de cada toma, 0.25, 0.98, b−2 | El fixture recibido tiene negro cero y denominadores iguales; solicitar real desigual y pruebas de W y W+1, deltas y LUT |
| 6 ROI | Geometría disponible en MeasurementDataset; RAW_VISIBLE (x,y), visible_origin (ox,oy), visible_size (W,H); conversión RAW_FULL | Exportar geometry, máscara/rasterización, erosión, convención de límites del bbox y exclusiones; fase completa y mapping por decoder |
| 7 Trimmed mean | Default 0.05 por cola; k=floor(n·p), fallback media simple si k=0 o 2k≥n; estimator por defecto mean | Serializar proporción efectiva; default no acredita el valor de una toma |
| 8 XYZ/Lab | Solo reference_y en JSON; tripletes en datasets del productor | Exportar fuente y destino XYZ, blanco/observador/escala, Lab D50 y hash CGATS; no reconstruir XYZ a partir de Y |
| 9 Corrección tonal | Reglas identidad/ganancia/PCHIP y estados documentados | No regresión multivariable sigue siendo política del revelador; no confundir candidato con permiso |
| 10 Golden DCP | Cinco parches reales; ruta matricial sin clipping | Vectores sintéticos RGB<0, =1, >1 y LUT; validar contra evaluador real |
| 11 Modo RAW | raw_mode es formato, metadatos parciales | Exportar raw_type, num_colors, color_desc, compresión, modo lectura, bits efectivos; no inferir bits solo de W |
| 12 Sesión/unidad | Campos de captura disponibles; unit_id null por privacidad; desconocido=no autoaplicar | Identificador opcional pseudonimizado, sesión verificable e iluminación; respetar reusable_for_other_captures=false |

P0 restante: recibir esquema oficial y contrato de consumidor, fixtures reales discriminantes, contexto efectivo de perfiles no matriciales y definición del mapping CFA completo. P1: geometría ROI, estadístico efectivo, referencias completas y metadatos de sesión. P2: ruido temporal, dark/flat, linealidad intrínseca, aberración y validación independiente (requieren adquisición específica). No bloquear implementación de la ruta matricial inicial por estos datos, pero bloquear las afirmaciones que dependan de ellos.

## 5. Evaluación de autonomía del JSON

El ejemplo incluye ambas matrices, un iluminante, curva identidad y mapas declarados ausentes. Con el contexto documentado puede evaluarse directamente sin binario, como ya demuestra §2. El DCP será opcional para la ruta principal y seguirá admitiéndose solo o junto al JSON. Si el binario está presente, su hash y etiquetas deben coincidir. Sin él, `profile.sha256` es una referencia declarada; no una comprobación realizada. Un manifiesto con LUT activa debe contener sus coeficientes completos y contexto; el ejemplo no demuestra que esa exportación exista. `ifd_tag_inventory=[]` y `structural_status=null` no certifican cobertura. Solicitar al productor ejemplos de exportación con HueSatMap, LookTable y multi-iluminante, y, si faltan, incluir arrays y flags efectivos antes de declarar JSON autónomo para esos casos. No reconstruir un DCP binario ni afirmar equivalencia byte a byte. El DCP-only no implica por definición perfil promedio: puede ser personalizado, pero carece de evidencia de transferencia y parámetros complementarios.

## 6. Comprobaciones adicionales reproducidas

Con Python y el ejemplar original se recalcularon los dos hashes descritos en la aclaración:

- ID: `bayer_normalized_linear_common_denominator_4497be84_v1` (coincide).
- Fingerprint: `75a68a15aecbfc3dad216b6d52a348ca44e9c1691f56b22f65d4f0f3530f9be2` (coincide).
- SHA-256 de la config con la misma canonicalización: `4a4d4074449ce5be78d7eb6c0c0d0cd6bd7d2244a01d7945be5036830eec9bc8` (coincide; comprobación empírica, no regla normativa confirmada).

El fingerprint no cubre todos los datos del manifiesto ni es firma criptográfica de autenticidad. No se han recibido DCP, RAW ni CGATS, por lo que siguen pendientes integridad binaria, reproducción de extracción y exactitud independiente. Los resultados históricos de auditoría numérica permanecen sin cambios. Esta revisión no ejecuta el revelador ni certifica conformidad DNG.
