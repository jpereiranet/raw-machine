# Fuente externa (perfil genérico DNG/Adobe) y estimador robusto de carta — evidencia

Estado: código y pruebas únicamente. El paquete `sensor-noise-core` NO se ha reconstruido, versionado ni reinstalado
(`0.6.1.dev0` sigue fijado con hashes); las pruebas usan `PYTHONPATH` al código fuente. La base de datos de perfiles
genéricos NO está construida: solo se preparan las interfaces.

## Decisiones de diseño (usuario)

- Darktable se abandona. Se conserva solo el formato DNG `NoiseProfile` (Adobe) como respaldo reutilizable.
- camera-calibrations NO recibe datos de Adobe; solo garantiza coherencia y robustez de los coeficientes empíricos del `.cal`.
- raw-machine usa el `.cal`; sin `.cal` (o con `.cal` rechazado) usa el perfil externo, que vive en la base de datos y
  entra por el parámetro `external_profile` (no viaja en el manifiesto, por lo que el contrato 1.1 no cambia).
- Si el `.cal` mide `a` pero `b` no es identificable, `b` se toma del perfil externo si existe (modelo mixto, señalado
  en el informe); si no existe, se usa el modelo medido en su rango observado.

## Cambios

| Archivo | Cambio |
|---|---|
| `packages/sensor-noise-core/src/sensor_noise_core/external.py` (nuevo) | `transport_external_profile`: `a=S·g`, `b=O·g²`, `g=D_dng/D_ours` por fase; G compartido por G1/G2; precondiciones: marca y modelo, ISO exacto, modo de lectura, reducción de ruido no aplicada, mosaico equivalente; hechos opcionales desconocidos pasan a advertencias, no a aceptación silenciosa. |
| `.../resolve.py` | Fuente `EXTERNAL`; orden AUTO `MANIFEST → EXTERNAL` (antes solo `MANIFEST`); política mixta de `b` (`source="manifest_mixed"`); parámetro `external_profile`. |
| `.../restoration.py`, `gpu.py` | Aceptan `external_adobe` (validado como el modelo manual) y `manifest_mixed`. |
| `.../chart.py` | Estadístico por parche: mediana de la varianza Haar por bloque corregida con la mediana de chi-cuadrado (opción `variance_statistic="residual_mean"` conserva el anterior); cribado `STRUCTURE` por cociente residuo/Haar (umbral inicial 1,5, sin validar); término `p·x²` de molestia (acotado a 2 % relativo, no exportado); `b_identified` conservador y advertencia `NOISE_B_NOT_IDENTIFIED:<fase>`; versión de algoritmo `0.3.0.dev0`. |
| `src/scientific_raw/noise/nlm_operator.py` | Reenvía `external_profile` solo si se proporciona (un núcleo antiguo sigue funcionando); diagnóstico `capture_scope`, avisos `NOISE_EXTERNAL_PROFILE_NOT_MEASURED_ON_CAPTURE` y `NOISE_MIXED_MODEL_B_FROM_EXTERNAL_PROFILE`. |
| camera-calibrations `noise_chart.py` | Si la imagen visible supera el límite (25 Mpx), se analiza el recuadro de la carta + 16 px de margen con origen y tamaño pares (D1). Corrige `NOISE_VISIBLE_IMAGE_RESOURCE_LIMIT` en D850 (45,7 Mpx). |

`external_profile` no está expuesto todavía en GUI ni MCP (es un parámetro del operador); la paridad MCP queda pendiente
hasta que exista el origen de datos.

## Resultados reales

Entorno: Python 3.11, NumPy 2.4.6, SciPy 1.17.1, Windows, entornos Conda `raw-machine` y `camcal`.

- Núcleo, `PYTHONPATH=<src del núcleo>;<tests>`, `python -m unittest discover -s packages/sensor-noise-core/tests`: **56 pruebas correctas** (40 previas + 16 nuevas en `test_external.py`; `test_resolve.py` actualizado al nuevo orden de intentos).
- Aplicación (`tests/integration/test_noise_nlm_pipeline.py`, `tests/unit/test_noise_{chart_evaluation,resolution_adapter,gui}.py`, `tests/numerical/test_noise_gpu.py`): **24 correctas** con el código fuente del núcleo y **24 correctas** con el wheel instalado (compatibilidad hacia atrás). La aserción del orden de intentos se relajó a `[0] == "manifest"`.
- Productor (`tests/unit/sampling/test_noise_chart_adapter.py`): **9 correctas** con núcleo nuevo y con el instalado (2 pruebas nuevas del recorte); 20 pruebas `-k "manifest or noise or characterization"` correctas.
- Análisis GitNexus previo: `prepare_native_chart_input` LOW, `build_noise_diagnostic` HIGH (3 procesos; la firma no cambia). `detect-changes` no se ha ejecutado: no hay commit.

### Estimador robusto sobre datos sintéticos limpios (coste medido)

Seis semillas, ruido iid sin textura ni PRNU, 8 niveles, error medio |a/a_real−1|: heredado 0,9 % (máx. 3,5 %),
mediana Haar 2,8 % (6,4 %), mediana Haar + `p·x²` 4,9 % (14,7 %). **En datos limpios el estimador nuevo es peor**; la
ganancia solo se ha observado en la carta real (abajo). Una prueba con manchas estructuradas sintéticas no mostró ventaja
y no se incluye como prueba de robustez. La cota de la prueba es 20 %.

### Carta real Nikon D850, ISO 100 (`scripts/09_core_chart_new_vs_legacy.py` en investigacion_ruido)

Recorte de 2206×3422 px (7,5 Mpx) de la imagen de 45,7 Mpx. Referencia: perfil DNG transportado con g=1,014 (no es
verdad física). Error de `a` frente a la referencia:

| Fase | Heredado | Nuevo |
|---|---|---|
| R | +5,7 % | −4,1 % |
| G1 | +16,7 % | +0,7 % |
| G2 | +16,1 % | +1,8 % |
| B | +11,6 % | −3,9 % |

`b_identified` es falso en las cuatro fases en ambas configuraciones (el intervalo bootstrap de `b` abarca más de un
orden de magnitud). Con el criterio anterior (límite inferior > 0) saldría verdadero con límites de 1e-30: por eso el
criterio exige intervalo estrecho (superior/inferior ≤ 4) y límite inferior ≥ 2 % de `a·x_min`. El término `p·x²`
ajustó 0,37–0,51 % relativo. Una sola escena de pintura al óleo, un solo ISO y una sola cámara: no es validación general.

## Límites

- Sin validación física independiente; la referencia Adobe es de otro método y de otra medición.
- Umbrales (`max_structure_ratio=1.5`, `b_max_interval_ratio=4`, `b_min_fraction_of_signal_variance=0.02`, `max_prnu_relative=0.02`) son valores iniciales sin calibración.
- El modelo mixto aún no se ha ejercitado con un `.cal` real; los tests usan manifiestos sintéticos.
- El `.cal` ya exportado con la versión anterior no lleva `NOISE_B_NOT_IDENTIFIED`; la política mixta solo actúa con `.cal` nuevos.
- No se ha probado el recorte en D850 de extremo a extremo con `build_noise_diagnostic`; solo el equivalente en el script 09 y pruebas sintéticas.
