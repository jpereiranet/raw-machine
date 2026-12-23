# Revisión y plan: aceleración del procesado (CPU y GPU)

Estado: fase 0 (CPU), fase 1 (preview en GPU) y fase 2 (exportación y batch en GPU) implementadas; fases 3 y 4 propuestas. Las secciones 2 y 3 describen la situación anterior a la fase 0.

## 1. Equipo y método

- Ryzen 7 6800H (8 núcleos / 16 hilos), 15,2 GB de RAM.
- NVIDIA RTX 3060 Laptop, 6 GB, driver 531.14. También hay una iGPU AMD.
- Entorno `raw-machine`: NumPy 2.4.6, SciPy 1.17.1, rawpy 0.28.0. No están instalados CuPy, PyTorch, Numba ni PyOpenCL.
- Un NEF de 24,3 MP (6034×4028). Una ejecución por medida, sin repeticiones: valen como orden de magnitud.

## 2. Tiempos medidos (CPU)

| Operación | s |
|---|---|
| `inspect` (incluye SHA-256) / `decode` | 0,42 / 0,76 |
| Previsualización en frío / al mover un control (sin perfil) | 2,13 / 0,86–0,95 |
| Normalización float64 | 0,31 |
| Demosaico bilinear / Malvar / Menon / DLMMSE / MLRI | 3,5 / 2,5–3,8 / 8,7 / 9,3 / 26 |
| AHD, DCB, VNG4, ARI | fallan por falta de memoria, cada uno en proceso aislado |
| Matriz cámara→XYZ, float64 | 2,8 |
| XYZ→sRGB + TRC, float64 | 2,8 |
| Revelado completo sin perfil (Malvar, TIFF float32) | 8,2 |

No se midió un revelado completo con perfil: el DCP local probado (`CAMCAL.dcp`) tiene HueSatMap activo, que aún no está soportado.

Prueba de Malvar por teselas de 512 px con halo 8 (solo en script de medida):

| Variante | float64 | float32 | Resultado |
|---|---|---|---|
| Imagen completa, 1 hilo | 3,33 s | 3,50 s | referencia |
| 8 hilos | 1,05 s | 1,20 s | idéntico (`array_equal`) |
| 16 hilos | 0,84 s | 0,94 s | idéntico |

Corrección posterior: el valor de 2,8 s para la matriz estaba inflado, probablemente por falta de memoria; repetida aislada tarda 0,17 s. La TRC aislada tarda 2,0 s.

## 3. Hallazgos

1. **`float32` no ahorra cálculo.** Demosaico, matriz y conversión de color convierten la entrada a float64 y solo convierten la salida (`malvar2004.py`, `bilinear.py`, `color/evaluator.py`, `color/transforms.py`).
2. **El demosaico usa un solo hilo.** `execution/cpu_executor.py` recorre las teselas en serie.
3. **El batch de la GUI está fijado a `max_workers=1`** (`gui/batch_dialog.py`). CLI y runner sí admiten hilos. Subirlo sin presupuesto de memoria agrava los fallos del punto 6.
4. **El batch inspecciona cada RAW dos veces** (`_process_single_item` y `develop_raw_service`), con su hash.
5. **La previsualización recalcula desde el CFA decodificado** en cada cambio: normalización, superpíxel, matriz, TRC. La TRC sola son ~0,3 s.
6. **Memoria:** cuatro demosaicos no terminan a 24 MP en este equipo. No se ha investigado cuánta memoria había disponible para el proceso ni el pico de cada algoritmo.
7. **GPU ya presente pero inactiva:** el ruido CFA-NLM tiene backend CuPy (`sensor_noise_core/gpu.py`) y la GUI lo ofrece, pero CuPy no está instalado. El motor LCA admite `backend='cuda'`; el adaptador no parece pasarlo (por confirmar).

## 4. Qué puede y qué no puede acelerar la GPU

- Sí: normalización, demosaico, matriz, TRC, curva, exposición, reescalado, estadísticas, NLM, LCA.
- No (con este plan): decodificación LibRaw, SHA-256, escritura TIFF, codificación JPEG.

En el revelado medido, decodificar, inspeccionar, calcular estadísticas y escribir suman unos 3 s que seguirán en CPU. Esto limita la ganancia total por archivo aunque el cálculo en GPU fuese instantáneo. En batch se compensa solapando esas tareas con el cálculo.

## 5. Diseño propuesto

- **Biblioteca: CuPy.** Ya es dependencia opcional (`noise-gpu`), su API es casi la de NumPy e incluye `cupyx.scipy.ndimage`. Solo NVIDIA. Alternativas: PyTorch (más pesado, obliga a reescribir), OpenCL (cubriría la iGPU AMD, más trabajo).
- **`execution/backend.py`:** `backend = cpu | gpu`, detección de capacidad, presupuesto de VRAM.
- **Cadena fusionada en GPU:** subir el CFA una vez, encadenar normalización→demosaico→color→TRC por tesela y bajar el resultado. Transferir en cada operador perdería buena parte de la ganancia. El informe debe seguir registrando cada paso.
- **Sin fallback silencioso** (NUM-007): si la GPU falla, error. En batch, una política explícita `fallback_cpu` puede reintentar en CPU y dejar aviso.
- **Precisión (ADR-003):** GPU solo en float32; float64 sigue siendo la referencia en CPU (en una RTX 3060 el float64 rinde 1/32 del float32). Tolerancias de partida: `atol=2e-6`, `rtol=2e-6` en operaciones lineales y ΔE00 máximo 0,01; por operador en algoritmos adaptativos.
- **Trazabilidad:** backend, dispositivo, versión de CuPy y dtype en el informe (NUM-006).
- **Batch:** hilos de decodificación → un único consumidor de GPU → hilos de escritura y hash, con colas acotadas.

## 6. Fases

| Fase | Contenido | Criterio de salida |
|---|---|---|
| 0. CPU, sin dependencias | Teselas multihilo para bilinear/Malvar; float32 real; caché del CFA normalizado en preview; una sola inspección en batch; hilos en la GUI de batch según RAM | Salida float64 idéntica; tiempos antes/después |
| 1. Infraestructura y preview | Instalar CuPy; `backend.py`; superpíxel, matriz y TRC en GPU | Tolerancias cumplidas; latencia medida |
| 2. Exportación | Bilinear, Malvar, color, curva, reescalado; teselas según VRAM | Equivalencia CPU/GPU en bordes, rampas y RAW real |
| 3. Batch | Canalización decodificar/GPU/escribir, cancelación | Lote real medido; sin archivos parciales |
| 4. Avanzado | Menon, DLMMSE, MLRI; activar NLM y LCA en GPU | Tolerancias por algoritmo |

La fase 0 va primero: mejora también los equipos sin NVIDIA y fija la referencia contra la que se medirá la GPU.

Cada fase debe incluir, según `AGENTS.md`: controles GUI con `ui_id` y traducción, paridad CLI/MCP, playbooks, inventario y licencias, y tests.

## 7. Resultado de la fase 0

Mismo equipo y NEF. Revelado con el manifiesto de pruebas, salida XYZ D50 `uint16`, proxy JPEG y métricas; una ejecución por medida.

| Medida | Antes | Después |
|---|---|---|
| Revelado completo, Malvar | 8,4 s | 6,0–6,5 s |
| Demosaico Malvar / bilineal | 2,5 / 3,0 s | 1,2 / 1,4 s |
| Previsualización en frío / al mover un control | 2,0 / 0,80 s | 1,4 / 0,24 s |
| Pico de memoria del proceso (Malvar) | 4,5 GB | 3,9 GB |

TIFF, JPEG y previsualización son idénticos byte a byte antes y después.

- Hecho: tiles multihilo (máximo 8) para bilineal y Malvar; TRC multihilo; caché de la RGB de cámara en la preview; una sola inspección por RAW en batch (antes tres); control de archivos en paralelo en la GUI de batch.
- Descartado: calcular en float32. `scipy.ndimage.convolve` tarda lo mismo (0,39 frente a 0,38 s), la matriz ya es rápida y en la TRC multihilo solo bajaría de 0,6 a 0,34 s a cambio de alterar valores.
- No medido: un lote real con varios archivos en paralelo.
- Encontrado y corregido después: en `develop_frame_service`, con perfil y espacio de salida RGB, el paso `color.xyz_to_working_rgb` se añade dos veces y el revelado fallaba con `DOMAIN_MISMATCH`. Ocurría igual sin los cambios de la fase 0.

## 8. Resultado de la fase 1

CuPy 14.0.1 con CUDA 12.1 de PyPI. Un `CUDA_PATH` de sistema más nuevo (12.6) rompía la compilación de kernels con el driver 531.14; `execution/backend.py` lo retira del proceso.

| Preview al mover un control (cálculo) | CPU | GPU |
|---|---|---|
| Sin perfil | 0,24 s | 0,05 s |
| Con manifiesto | 0,47 s | 0,07 s |

Diferencia máxima: 4,8e-7 en RGB lineal y 1 nivel en 8 bits.

En la GUI la preview además escribe sus arrays a disco temporal. Corrección: la primera estimación de 0,1 a 0,9 s se midió con poca memoria libre y varias previews retenidas. Repetida diez veces seguidas, la preview en GPU con escritura tardaba 0,135 s en total; con la copia multihilo sobre el archivo mapeado tarda 0,092 s (CPU: 0,33 a 0,29 s). Quedan unos 0,05 s de la primera lectura del mapa por sus consumidores; quitarlos exigiría mantener los arrays en RAM, contra la decisión del directorio temporal.

No se llevó el superpíxel a GPU: queda cacheado y solo pesa al abrir un RAW.

## 9. Resultado de la fase 2

Demosaico bilineal y Malvar, matriz de color y curvas en GPU, por bloques. Exportación completa con perfil y JPEG proxy, mediana de tres ejecuciones con el NEF de 24 MP:

| Salida | CPU | GPU |
|---|---|---|
| XYZ D50 float32 | 6,1 s | 4,5 s |
| sRGB uint16 | 8,5 s | 5,7 s |

Lo que queda es sobre todo CPU: escritura TIFF y JPEG, estadísticas y hashes. Ese es ahora el límite, no el cálculo por píxel. No se llevaron a GPU Menon, superpíxel ni LCA. La reducción de ruido exige float64 y no se combina con esta ruta. No se ha medido el rendimiento de un lote real en paralelo; la GPU se usa de un archivo cada vez.

## 10. Escritura y estadísticas en paralelo

Matriz y curva de color en CPU, máscaras de negativos, cuantización TIFF/JPEG y estadísticas por canal se reparten entre hilos por bloques de filas. Los TIFF, JPEG y estadísticas del informe salen idénticos byte a byte a los anteriores.

| Exportación completa (24 MP) | CPU antes | CPU ahora | GPU antes | GPU ahora |
|---|---|---|---|---|
| XYZ D50 float32 | 6,9 s | 4,5 s | 4,9 s | 3,3 s |
| sRGB uint16 | 8,8 s | 5,6 s | 6,3 s | 4,1 s |

## 11. Pendiente de verificar

- Instalación de `cupy-cuda12x` con sus librerías CUDA y compatibilidad con el driver 531.14.
- Ganancia real en GPU.
- Causa de los fallos de memoria.
- Tamaños grandes (100–400 MP) con 6 GB de VRAM.
