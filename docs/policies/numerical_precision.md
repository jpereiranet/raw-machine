# Política de precisión numérica

ID: SR-POL-NUM | v0.3.0 | H01–H15 | Propuesta de requisitos; umbrales de ingeniería provisionales.

## 1. Representaciones y tolerancias

| Datos | Tipo |
|---|---|
| CFA decodificada | Tipo entero original o float de origen, inmutable |
| Cálculo radiométrico de referencia, DCP, ajuste y vectores | float64 |
| Imágenes de producción | float32 cuando se demuestre equivalencia |
| Acumuladores grandes, medias, varianza y ajuste | float64 o algoritmo estable con error acotado |
| Máscaras | bool/bitmask |
| Recuentos | uint16/uint32 según límite demostrado |

NUM-001: no utilizar float16 ni TF32 por defecto; no habilitar `fast_math` sin prueba y versión diferenciada. Convertir antes de restar negro; no almacenar intermedios en uint16 salvo exportación explícita. Los coeficientes serializados se conservan; las operaciones de inversión y solución se realizan con control de rango, singularidad y condición. Evitar inversión explícita cuando una solución lineal estable resulte equivalente. 

NUM-002: tolerancias del manifiesto real: 1e-10 RAW y 1e-9 XYZ en float64. No relajarlas para obtener un resultado positivo. En la auditoría, la ruta DCP float64 reproduce los siete casos actualizados, pero float32 da un error máximo aproximado 1.574e-7 (4.70e-8 en el fixture histórico de cinco casos); el vector RAW 0.98 difiere 1.91e-8 en float32. Por ello, separación obligatoria entre equivalencia del modelo de referencia y equivalencia del backend de producción. No confundir discrepancia numérica con error colorimétrico físico.

| Grupo | Tolerancia inicial propuesta | Observación |
|---|---|---|
| Vectores float64 del productor | `atol` del vector, `rtol=0` | Requisito de interoperabilidad |
| Operaciones float32 lineales bien condicionadas, escala de orden 1 | `atol=2e-6`, `rtol=2e-6` | Cota inicial; ajustar por operador/condición antes de producción |
| CPU/GPU y tiles | Tolerancia específica de operador sobre máximo, RMSE y percentiles | No utilizar una cota universal en algoritmos adaptativos |
| ΔE00 entre rutas numéricas sobre parches válidos | máximo provisional 0.01 | No reemplaza pruebas en RGB y XYZ ni validación absoluta |
| Máscaras, índices, fases, conteos | Igualdad exacta | Sin tolerancias flotantes |

NUM-003: especificar tolerancia absoluta + relativa (o modelo de error) con unidad y rango. Cerca de cero evitar dividir por una señal insignificante. Registrar error máximo, RMS y localización. Comparar valores finitos, NaN e infinito de forma explícita; una tolerancia no debe aceptar NaN. No introducir epsilons arbitrarios: declarar unidades, escala, origen y efecto; regularización en unidades de varianza escala por k² ante cambio de señal k. Para algoritmos adaptativos, registrar sensibilidad a decisiones discontinuas.

## 2. Rango, saturación y transformaciones

NUM-004: conservar valores negativos y >1 en dominios compatibles. Nunca sustituir NaN por cero en silencio. Si un operador requiere dominio positivo o acotado, rechazar, enmascarar o aplicar variante autorizada y documentada; no imponer un clipping de entrada global. Máscaras de saturación se calculan sobre la señal previa, no sobre XYZ final. Para calcular Lab/ΔE00 usar blanco, escala y política de valores fuera de dominio explícitos; excluir o reportar inválidos sin esconder su fracción.

NUM-005: ganancia escalar positiva aplicada a XYZ completo conserva cromaticidad cuando X+Y+Z≠0; puede cambiar L*, ΔE00 y producir valores >1. Una curva luminancia Y'=f(Y) solo se aplica a Y>0 bajo semántica y límites declarados; caso Y=0, negativos y extrapolación requieren política propia. Prohibido aplicar una curva no lineal por canal como sustituto silencioso.

## 3. Reproducibilidad y memoria

NUM-006: registrar dtype real de entrada, cálculo y salida, versión CPU/GPU, librerías, dispositivo, flags, hilos y parámetros. Mismo backend y entorno deben reproducir resultados dentro de tolerancias; no prometer hashes idénticos entre dispositivos. Fijar semillas de simulaciones y usar reducciones de orden conocido si se necesita reproducibilidad bit a bit. Hash de archivos no sustituye comparación numérica.

NUM-007: 150 MP RGB float32 ≈1.8 GB; 400 MP ≈4.8 GB, sin buffers. Declarar presupuesto de memoria y tamaño de tile; probar recortes impares y halo suficiente derivado de soporte total de filtros/iteraciones. Los bordes internos no reciben padding como bordes físicos. Los operadores globales deben ejecutar reducción global o declarar que la estrategia tiled es aproximada. No cambiar algoritmo silenciosamente por falta de VRAM; fallback explícito, misma receta o nueva receta autorizada. Registrar pico de RAM/VRAM.

## 4. Pruebas y aceptación

NUM-T01: los 15 casos del manifiesto actualizado (3+7+5), además de los 13 históricos se validan en float64. NUM-T02: pruebas float32 con condición, rango y tolerancias propios. NUM-T03: negativos, blanco, saturación, divisiones por cero y finitud. NUM-T04: equivalencia de tiles y CPU/GPU en superficies, rampas, bordes y patrones. NUM-T05: cuantificación de TIFF entero, salida float y redondeo explícitos. NUM-T06: recursos acotados, cancelación y ausencia de archivo parcial presentado como válido. La política no establece umbrales universales de exactitud metrológica; estos se definen en el protocolo de validación.

NUM-007: conservar valores de matrices DCP serializados por el productor (SRATIONAL denominador 10000 según aclaración); no recomputar desde CCM continuo ni redondear nuevamente el JSON. Separar error de cuantización del perfil, error de evaluación y error físico. Comparar adaptadores JSON/binario sobre la misma definición y neutral efectivos. El cálculo de máximos de negro por fase para normalización es global a su región de aplicación; no recalcular por tile. Comparar los hashes conforme a la canonicalización de Python, no mediante conversión de dtype de valores originales.


NUM-008: conservar precisión de SRATIONAL al leer bytes embebidos y contrastar con los valores JSON sin segundo redondeo. La extensión de rango de los dos vectores sintéticos aumenta el error máximo absoluto float32; no relajar 1e-9 del productor para el backend de referencia. Establecer tolerancias de producción dependientes de magnitud y condicionamiento; no usar la máxima diferencia observada como garantía universal. Validar proporciones efectivas de trimming en float64; k se calcula como entero por fase y debe reproducirse exactamente. Para coordenadas ROI preservar precisión de vértices hasta rasterización documentada.
