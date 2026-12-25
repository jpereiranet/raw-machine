# ADR: caracterización y restauración de ruido RAW

**Estado:** decisiones de arquitectura para E0; implementación y validación pendientes  
**Fecha:** 2026-12-11  
**Ámbito:** camera-calibration y raw-machine  
**Fuente:** `research/reference_implementations/Proyecto_noise_RAW_camera-calibration_raw-machine.md`, versión 1.0, y aclaración posterior del usuario.

## Alcance y precedencia

Se desarrollará el proceso definitivo de caracterización y restauración CFA descrito por N-01–N-07. N-08 (GAT/BM3D) y N-09 (wavelet RGB) son posteriores. Una captura es suficiente como entrada del flujo; las capturas repetidas se reservan al banco de validación.

La instrucción posterior del usuario sustituye las disposiciones del pliego que exigían compatibilidad con los contratos anteriores de ruido o conservar el denoiser bilateral: **los prototipos existentes de caracterización y denoise se sustituirán**, sin migración ni compatibilidad obligatorias para sus campos, algoritmos, controles o resultados. Esto no autoriza a alterar silenciosamente los contratos de color, DCP, radiometría, detección o revelado no relacionados con ruido. La sustitución del contrato de ruido se versionará y coordinará entre productor y consumidor. La decisión no implica que deban aplicarse modelos antiguos o que una ausencia de ruido deba invalidar la parte de color.

La información de una captura de carta es una estimación espacial efectiva; no separa el ruido temporal de textura y no uniformidades. No se afirma conformidad EMVA/ISO ni validez de sensor a partir del ajuste. H03/H05/H06/H07 no se consideran completados por este ADR ni por datos serializados.

## Auditoría de interfaces existentes

| Área | Evidencia inspeccionada | Consecuencia para el diseño |
|---|---|---|
| Productor RAW y ROI | `camera-calibrations/src/camera_calibration/sampling/sampler.py` usa `RawCapture`, `sampling_polygon_raw`, máscaras locales y extracción CFA nativa; puede conservar muestras por fase si se configura. | Adaptar la captura, geometría y máscara existentes al analizador común. Las listas de valores por fase no conservan por sí solas la disposición espacial necesaria para subbloques. No sustituir el CFA original por estadísticas resumidas. |
| Productor de manifiesto | `characterization_manifest/builder.py` invoca `analyze_noise_statistics`; `diagnostics.py` utiliza estadísticas por parche y ajuste exploratorio; `serialization.py` impone la política diagnóstica al ajuste existente. | Sustituir ese flujo y su validación por el nuevo contrato coordinado. El ajuste anterior no es evidencia de validez del nuevo estimador. Revisar llamadas y pruebas antes de retirar interfaces. |
| Reapertura y disponibilidad RAW | `characterization_manifest/contracts.py` declara `allow_raw_reopen=False` y el contexto admite `raw_capture` y `raw_path`; `adapter.py` recibe estos datos de la sesión. No se ha demostrado una ruta efectiva de reapertura controlada por dicha opción. | Preferir el CFA ya disponible; auditar y hacer cumplir la política en el flujo real. Si los píxeles no están disponibles y no se autoriza su reapertura, registrar indisponibilidad, no inventar un modelo operativo. |
| Consumidor y operación CFA | `scientific_raw/workflows/pipeline.py` construye la receta con normalización y demosaicing; el registry registra `noise.denoise_cfa`. `noise/denoising.py` implementa un bilateral por fase de prueba. | Insertar el nuevo operador después de normalizar y antes del demosaicing, respetando las demás correcciones CFA y su orden documentado. Retirar o sustituir el prototipo y sus referencias, no tratarlo como NLM. |
| Representación | `core/buffers.py` define `ImageBuffer`, máscaras y operaciones aplicadas; `core/metadata.py` incluye geometría, origen, dominio, niveles y condiciones de captura opcionales. | Los adaptadores deben transportar explícitamente datos, fase visible, coordenadas, máscaras, unidades y metadatos desconocidos. No inferir identidad de condiciones desde `null`. |
| Previsualización | `gui/preview_service.py` tiene una ruta separada de normalización y previsualización reducida; puede usar niveles de respaldo cuando no exige niveles explícitos. | No estimar ruido desde la miniatura ni tratar niveles de respaldo como metadatos medidos. Usar región CFA nativa y dominio comprobado; verificar equivalencia con el revelado. |
| Cartas en consumidor | `measurement/chart_detection.py` detecta candidatos desde imagen RGB de previsualización; `chart_geometry.py`, `regions.py` y `radiometric_samples.py` participan en la medición. Este último admite negro escalar por fase y exige declaración de linealidad. | Auditar transformaciones de orientación y mapeo de ROI a RAW visible; comparar píxeles seleccionados con el muestreo original. La detección RGB no es entrada de ruido. No declarar equivalencia de rasterización sin prueba. |
| GUI | `gui/sections/noise.py` y `gui/state.py` exponen controles y estado del prototipo; `develop_frame_service` no tiene parámetros de denoise ni añade el operador a su receta actual. | Sustituir controles y conectar análisis, resolución, filtrado y diagnóstico; verificar la ruta efectiva hasta el servicio final y previsualización. |
| Recursos | `scientific_raw/execution/` contiene scheduler, presupuesto y cancelación; NumPy/SciPy figuran en ambos proyectos; rawpy también. | Reutilizar mecanismos cuando su contrato lo permita. GPU/CuPy es opcional, con implementación y tolerancias propias; disponibilidad real y versiones aún no verificadas. |
| Pruebas actuales | En raw-machine existen `tests/numerical/test_optics_and_noise.py`, pruebas de manifiesto, carta y radiometría; en camera-calibration existen pruebas de muestreo y manifiesto. | Actualizar o reemplazar las pruebas específicas de ruido anteriores. Mantener regresiones independientes de color/radiometría; las pruebas existentes no validan el nuevo proceso. |

La auditoría se ha realizado sobre el árbol de trabajo disponible, que contiene modificaciones preexistentes, especialmente en el pipeline y la previsualización de raw-machine. No se ha certificado el estado de una revisión publicada ni ejecutado el flujo con RAW real.

## Decisiones

### D1. Núcleo común

Crear un paquete Python independiente y versionado `sensor_noise_core`, con una única fuente en raw-machine. Contendrá tipos de dominio, estadísticos espaciales, calidad y ajuste, estimación ciega, evaluación de varianza y CFA-NLM de referencia. No dependerá de GUI, LLM ni de ninguna de las aplicaciones. Sus adaptadores se alojarán en las aplicaciones. En E1 se aloja la única distribución fuente en `packages/sensor-noise-core/` de raw-machine, que sigue consumiéndolo como dependencia normal.

**Revisión 2026-12-18 (distribución).** Al no existir publicación del paquete, camera-calibrations deja de depender de un wheel y **incorpora una copia sin modificar** en `src/sensor_noise_core/`, para poder instalarse de forma independiente. Esto sustituye a "ambas aplicaciones instalarán la misma distribución" y a "no se copiará el núcleo en dos árboles". La fuente de verdad no cambia: el núcleo solo se modifica aquí, en raw-machine. La copia se mantiene con `tools/sync_vendored_core.py` de camera-calibrations (`--check` y `--update`), que registra el commit de origen y un SHA-256 por archivo en `vendor/sensor_noise_core.json`; un test falla si la copia se edita a mano. Todo cambio del núcleo exige ejecutar `--update` en camera-calibrations y confirmar ambos repositorios en la misma versión del contrato. Queda pendiente la publicación versionada con hash, que permitiría volver a la dependencia normal.

### D2. Dominio y conservación

La señal de entrada será CFA Bayer lineal, corregida de negro, sin WB, exposición, gamma, DCP ni demosaicing. Identificar fase R/G1/G2/B, origen, normalización, unidades, máscaras y estado de correcciones. Para cada fase, `v(x)=a*x+b`, con `a,b >= 0`; conservar negativos observados y limitar solo la señal piloto usada para evaluar la varianza. Excluir censura conocida, saturación e inválidos del ajuste. Valores no disponibles o dominio no demostrado producen estado explícito y no aplicación automática.

Las conversiones para `x'=g*x` exigen `a'=g*a` y `b'=g²*b`; no transferir por ISO ni copiar niveles DN entre capturas. Cualquier flat field espacial requiere propagación por el cuadrado de su ganancia y validación del orden con las correcciones existentes. El tratamiento de máscaras durante el filtrado y el halo de tiles se fijarán mediante pruebas antes de activar la implementación.

### D3. Contrato productor–consumidor

Definir un nuevo contrato de ruido versionado dentro del manifiesto, autosuficiente para un modelo operativo y separado del contrato de color. Debe representar como mínimo dominio, cuatro fases y coeficientes, rango observado y utilizable, método y versión, configuración, identificación de captura, condiciones conocidas/desconocidas, calidad, alcance de transferencia, advertencias, política de aplicación y huella canónica. Rechazar coeficientes no finitos o negativos, referencias inconsistentes y estados contradictorios; no serializar NaN/Inf. No cambiar el hash del DCP por añadir ruido y preservar las verificaciones de integridad existentes del manifiesto y DCP.

La aplicación automática exige modelo aceptado y compatibilidad demostrada con la captura. El análisis de una captura no autoriza por sí solo transferencia `same_conditions`; falta validación independiente. Un modelo ausente, inválido o incompatible debe permitir resolver otra fuente o bypass, sin invalidar un contrato de color válido. No ejecutar el historial de procesamiento como receta ni aceptar operadores arbitrarios del JSON. El esquema concreto, versión y cálculo del hash se definirán conjuntamente en E1 antes de cambiar productor y consumidor.

**E3 parcial, 2026-12-11:** el productor usa manifiesto 1.1.0, con `noise_statistics` versionado y `noise_diagnostics` separado; raw-machine acepta explícitamente 1.1.x para color. No resuelve ni aplica todavía el modelo de ruido. La integración usa las máscaras OpenCV del muestreador del productor: esta regla incluye bordes y difiere de la rasterización por centros propuesta en el pliego. El núcleo acepta máscaras externas para preservar las muestras efectivamente usadas; la equivalencia se ha probado con geometría sintética y falta verificarla en capturas reales y en el adaptador de raw-machine. La limitación actual de memoria y los fallos de regresión de identificadores se documentan en `docs/analysis/ruido_e3_evidencia.md`.

### D4. Resolución y restauración

En AUTO: modelo del manifiesto compatible → carta de la captura actual → estimación ciega → bypass explícito si no existe modelo utilizable. Registrar fuente, rechazos, dominio, rangos, versión y decisiones. Una política relajada de compatibilidad requiere autorización explícita y advertencias; no equivale a validación científica.

CFA-NLM comparará bloques en la misma fase con distancias informadas por varianza y una intensidad configurable. OFF, intensidad cero y modelo no utilizable deben dar identidad exacta y evitar doble corrección. La referencia será CPU `float64`; float32/GPU y tiles necesitarán tolerancias y pruebas propias. Preservar el control de autorización de correcciones del modo estricto; no aplicar denoise silenciosamente. Análisis antes/después: mismas muestras, máscaras y dominio; ROI recortada con halo se declara ensayo local hasta verificar equivalencia.

## Plan de ejecución y puertas

| Etapa | Entrega | Evidencia mínima |
|---|---|---|
| E1 | Núcleo compartido, dominio y nuevo contrato coordinado | Fases/orígenes, conversiones analíticas, validación de contrato y casos inválidos. |
| E2 | Analizador de carta con CFA y ROI nativos | Simulación reproducible y T04–T06/T09; estimadores, selección y causas de rechazo. |
| E3 | Productor, exportación y panel | Regresión de resultados de color con análisis activado/desactivado; errores de disponibilidad de píxeles. |
| E4 | Adaptador de carta, resolución y estimación ciega | Orden de fuentes y bypass; mismas entradas y resultados en ambas aplicaciones. |
| E5 | CFA-NLM CPU y conexión al revelado | Identidad, cuatro Bayer, ruido sintético con verdad y conservación de fases. |
| E6–E7 | Diagnóstico, controles, tiles, GPU y banco de validación | Medidas de detalle/color/ruido, cancelación, memoria y equivalencia CPU/GPU. |

El pliego sitúa comparación CPU/GPU dentro de N-07, aunque su calendario separa GPU en E7: un flujo CPU puede entregarse con esa limitación explícita, pero N-07 no se declara completo sin la comparación requerida. Los umbrales del pliego son objetivos iniciales, no garantías ni tolerancias que puedan relajarse para aprobar pruebas. Los resultados deben registrar comandos, versiones, hardware, tolerancias y fallos reales.

La validación debe incluir campos planos a múltiples niveles, carta y escenas sintéticas con semilla, gradientes, textura, clipping, rango estrecho, ruido estructurado, cuatro patrones y recortes, además de referencias independientes cuando estén disponibles. Verificar sesgo, SNR, color, MTF/textura y artefactos, no solo reducción de varianza. Sin RAW y referencias independientes, transferencia y rendimiento físico real siguen `unverified`.

## Trabajo transversal

- Inventariar archivos, dependencias, procedencia, licencias y revisión de patentes antes de distribuir; no incorporar código GPL/AGPL/NC al núcleo propietario. El `pyproject.toml` de camera-calibration declara actualmente `License pending`; la situación de distribución del nuevo paquete requiere revisión. BM3D y sus licencias se evalúan solo en su etapa.
- Documentar requisito → implementación → prueba → evidencia, actualizar README e inventario; al cambiar controles, algoritmos o flujos, actualizar el playbook aplicable y `inventory/playbooks_trazabilidad.md` en el mismo cambio.
- No guardar RAW privados, seriales o rutas personales en fixtures, documentación o informes; usar sintéticos redistribuibles o referencias externas por hash.
- No se ha ejecutado ningún test en E0: esta decisión documenta inspección estática, no prueba de ejecución, exactitud ni rendimiento.

## Adenda: fuente externa en la resolución AUTO

El orden AUTO implementado es `MANIFEST → EXTERNAL`; `CHART` y `BLIND` permanecen como orígenes explícitos y de solo diagnóstico (el código anterior ya solo probaba `MANIFEST`, lo que discrepaba de D4). `EXTERNAL` es un perfil genérico DNG transportado al dominio CFA; no es una medición de la captura y no entra en el manifiesto (no cambia el contrato 1.1). Con `NOISE_B_NOT_IDENTIFIED:<fase>` en el manifiesto, la resolución puede sustituir solo `b` por el del perfil externo (`manifest_mixed`). Detalle y evidencia: `docs/analysis/ruido_fuente_externa_evidencia.md`.

## Adenda: datos ya descargados en AUTO (GUI, lote y MCP)

`AUTO` consulta el perfil de cámara ya descargado o guardado en la receta, sin conectar, también en modo `strict`: la reducción de ruido exige autorización propia y el origen usado queda en el informe. Difiere del color (ADR-008, D3) porque sin esa consulta un CAL que no identifica `b` no puede completarse en el modo por defecto. `denoise_catalog=true` permite además descargar. `MANIFEST` usa solo el CAL. La API de revelado y la CLI no cambian si no se pide. Una receta guardada en AUTO sin datos descargados lo registra (`CATALOG_NOT_DOWNLOADED`) para que al repetirla no se usen; una receta anterior, sin ese registro, puede usar los datos que tenga el equipo. Cargar un CAL ya no cambia el origen elegido.
