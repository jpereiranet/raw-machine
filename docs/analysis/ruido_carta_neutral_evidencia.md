# Evaluación local de ruido y captura del manifiesto

La medición de la GUI usa el orden `neutral_sequence` del catálogo, el CFA y las máscaras de la carta. El recorte envolvente conserva un margen para el operador y se limita a cuatro millones de píxeles. La ejecución es en segundo plano y los resultados obsoletos se invalidan. El manifiesto de calibración se acepta solo con `source_capture.sha256` igual al RAW; el bloque de ruido también contiene su propia huella y no requiere una lista de evidencia adicional. La ruta de exportación mantiene la autorización explícita y filtra la imagen completa.

Con Python 3.11.18, NumPy 2.4.6 y pytest 9.2.0, Qt fuera de pantalla, paquete instalado `sensor-noise-core==0.6.0.dev0`:

```text
python -m pytest tests packages/sensor-noise-core/tests -q
324 passed, 15 subtests passed
```

En el entorno `camcal`, `python -m pytest tests/unit/profiles/test_cal_manifest_data.py tests/unit/sampling/test_noise_chart_adapter.py -q`: 10 passed. Tras el ajuste de los controles MCP y del estado de bypass, `python -m pytest tests/unit/test_noise_gui.py tests/unit/test_noise_chart_evaluation.py tests/unit/test_mcp_server_and_gui.py -q`: 14 passed. La prueba local compara la medición obtenida con halo contra el filtrado de la imagen completa, con tolerancia absoluta 1e-14 en el caso sintético, y comprueba normalización y fase del recorte. Las pruebas de identidad comprueban huella coincidente, diferente y ausente.

La revisión GitNexus del repositorio `camera-calibrations` identificó riesgo HIGH en `build_noise_diagnostic`, `build_manifest` y `load_manifest_schema`, con impacto en generación y validación de manifiestos. El índice usado estaba tres commits por detrás; se intentó actualizarlo, pero el análisis quedó truncado y terminó con error, de modo que no constituye una revisión completa del grafo. Las pruebas mencionadas no suplen esa limitación.

No se ha realizado validación física con una captura real ni revisión visual interactiva de la nueva pestaña. No se calcula rango dinámico físico ni se demuestra preservación de textura; ΔSNR describe dispersión espacial en los parches. La futura vista previa de alta resolución y las recetas para otras capturas no están implementadas.

El adaptador del productor convierte los valores normalizados al dominio por fase del manifiesto cuando el blanco es escalar y los negros difieren. El test parametrizado del productor contrasta los valores y denominadores, con origen impar, para blanco escalar y por fase; la comparación usa tolerancia absoluta 1e-14.

Corrección posterior: el decodificador RAW registra `raw.decode` antes de las tres operaciones radiométricas; el adaptador de ruido acepta esa secuencia y sigue rechazando correcciones añadidas. El resolver admite además modelos `estimated` de la misma captura y limita su uso al rango observado. Con `sensor-noise-core==0.6.1.dev0`, las pruebas de núcleo, adaptador, evaluación, integración y GUI dieron 54 passed, 15 subtests passed; las dos suites indicadas de `camcal` dieron 10 passed. Se comprobó adicionalmente un recorte de 100 × 100 de un RAW real con su manifiesto de la misma captura: el modelo se resolvió y el ensayo local contabilizó 2500 muestras por fase. Ese recorte no es una validación de la carta ni de calidad física del filtrado.
