# Ruido E6–E7: evidencia y límites

Estado: implementación experimental parcial. La integración de raw-machine permite configurar CFA-NLM, seleccionar CPU o GPU, ejecutar por tiles y consultar el diagnóstico de carta tras exportación. El resultado previo se invalida al cambiar los datos o parámetros relevantes. El cálculo de comparación usa las mismas muestras y máscaras en cada fase; mide variación espacial, que puede incluir textura y no separa el ruido temporal. Camera-calibration aún necesita la interfaz de comparación antes/después, y los presets, mapas de residuos y la validación física independiente siguen pendientes. No se cierran los gates E2, E3, E6 ni E7 con esta evidencia sintética.

La GPU requiere explícitamente CuPy CUDA 12, disponible mediante el extra `noise-gpu`. No existe sustitución silenciosa por CPU. El núcleo limita el tamaño de salida y de tile, comprueba el presupuesto de VRAM y usa un pool CUDA por llamada con límite explícito; la cancelación se comprueba durante el denoising. El presupuesto no es una garantía de la memoria total consumida por todo el proceso o por otros programas. La vista previa no aplica denoising. Con las fuentes actuales no validadas, AUTO conserva la imagen; el modelo manual y su rango de señal son responsabilidad del usuario. La CLI actualmente no aporta evidencia independiente ni modelo manual, por lo que su resolución automática termina en bypass.

## Pruebas ejecutadas

Entorno `raw-machine`, Python 3.11.18 de Conda, NumPy 2.4.6, SciPy 1.17.1, pytest 9.2.0 y GUI Qt fuera de pantalla:

```text
python -m pytest packages/sensor-noise-core/tests tests/unit/test_noise_gui.py tests/integration/test_noise_nlm_pipeline.py tests/unit/test_noise_resolution_adapter.py tests/unit/test_gui_skeleton.py tests/unit/test_mcp_server_and_gui.py -q
103 passed, 15 subtests passed

python -m pytest tests/numerical/test_noise_gpu.py -q
8 passed
```

En el entorno `camcal`, `python -m pytest tests/unit/sampling/test_noise_chart_adapter.py -q`: 7 passed. Ambos entornos usan el wheel `sensor-noise-core==0.5.0.dev0` verificado mediante `requirements-wheel.txt`. Estas pruebas no sustituyen la validación con cámaras reales. Las incidencias preexistentes del productor se detallan en [E3](ruido_e3_evidencia.md).

## Ensayo sintético CPU/GPU

GPU NVIDIA RTX 4500 Ada, controlador 573.48, CuPy 14.0.1. Comando por tamaño: `python packages/sensor-noise-core/benchmarks/benchmark_nlm_large.py --mp <24|45|61|100>`. Datos pseudoaleatorios con semilla fija; tiles de 1024 × 1024, halo RAW de 8, radio de búsqueda 4, intensidad 0,5, límite de salida 1 GiB y presupuesto de VRAM 512 MiB. Comparación de salida CPU float64 y GPU con operaciones float32: `atol=2e-6`, `rtol=1e-5`. La reserva máxima observada del pool CUDA por tile fue 155.672.064 bytes.

| Tamaño | Forma | CPU (s) | GPU (s) | Error absoluto máximo | Comparación |
|---|---|---:|---:|---:|---|
| 24 MP | 4000 × 6000 | 37,37 | 1,44 | 1,24 × 10⁻⁷ | Superada |
| 45 MP | 5500 × 8182 | 72,43 | 2,39 | 1,22 × 10⁻⁷ | Superada |
| 61 MP | 6400 × 9532 | 93,35 | 3,22 | 1,19 × 10⁻⁷ | Superada |
| 100 MP | 10000 × 10000 | 157,08 | 4,95 | 1,29 × 10⁻⁷ | Superada |

Los tiempos corresponden exclusivamente a esta máquina, configuración y datos sintéticos; no representan una garantía de rendimiento. Durante el ensayo de 100 MP coincidieron tareas de preparación del paquete, por lo que ese tiempo no es una medición aislada. El radio de ensayo no cubre todas las configuraciones ni demuestra calidad en imágenes reales. Sigue pendiente medir escenarios representativos de captura y herramientas de validación física y visual.
