# Análisis de integración de raw-lca 0.1.0

Estado: integración automática inicial; validación física y funciones adicionales pendientes. La referencia examinada está en `research/reference_implementations/raw_lca_0.1.0/`.

## Alcance y resultados

El prototipo registra R y B respecto a verde en Bayer lineal, antes del demosaicing. Conserva los dos verdes y ofrece estimación automática global o por ROI, perfiles manuales y tres interpoladores. Su modelo radial de salida a origen admite traslación; la estimación automática utiliza bordes, ajuste robusto y una partición espacial para selección y comprobación. La comprobación interviene en la aceptación, por lo que no es una validación independiente final. Una ROI limitada exige autorización explícita para extrapolar; los perfiles manuales se identifican como no verificados. No corrige aberración longitudinal ni purple fringing.

La referencia declara pruebas sintéticas en Linux y un benchmark puntual, pero ninguna validación con RAW reales o CUDA. No se debe trasladar esa evidencia como validación del producto. En Windows AMD64 se ejecutó la suite con el Python del entorno `raw-machine`, Python 3.11.18, NumPy 2.4.6 y SciPy 1.17.1, usando pytest 9.2.0 del entorno base porque el entorno indicado no lo contiene y desactivando la carga automática de plugins. Resultado: 22 pruebas aprobadas y tres fallos de paridad Numba porque el Numba del entorno base requiere NumPy <=1.26; no se ha probado Numba compatible. Las tolerancias son las propias de la suite del prototipo. Comando PowerShell:

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
& 'F:\anaconda3\envs\raw-machine\python.exe' -c "import sys; sys.path.append(r'C:\Users\jose\anaconda3\Lib\site-packages'); sys.path.insert(0, r'research\reference_implementations\raw_lca_0.1.0'); import pytest; sys.exit(pytest.main(['-q', 'research/reference_implementations/raw_lca_0.1.0/tests']))"
```

## Condiciones previas

- **Procedencia:** el usuario ha indicado que el prototipo es un desarrollo propio y ha solicitado su incorporación a raw-machine. No contiene licencia de distribución identificada; registrar titularidad, autorización y dependencias en el inventario antes de distribuirlo. El README recomienda establecer la licencia del proyecto.
- El prototipo requiere área activa completa sin rotación ni recorte, patrón visible correcto y verdes radiométricamente conciliados. Deben comprobarse las garantías reales del flujo y rechazar entradas que no cumplan el contrato, sin inventar metadatos ni ecualizar verdes silenciosamente.
- El punto candidato en `workflows/pipeline.py` es después de `raw.normalize_per_plane` y antes de demosaicing. Se debe demostrar la equivalencia de unidades y la validez de la normalización por plano para la medición. No activar corrección por defecto ni aplicar dos veces.
- El remuestreo conserva como respaldo los valores originales sin soporte y los marca inválidos. El adaptador debe convertir la máscara de validez en `MaskSet.invalid`, considerar máscaras de saturación y conservar unidades, fase, precisión y operaciones aplicadas. Los demosaicers de resolución completa actualmente propagan la máscara en la misma posición; eso no refleja necesariamente la influencia espacial del soporte de interpolación. Hay que corregir o restringir ese contrato antes de afirmar que los píxeles RGB vecinos son válidos.
- El código experimental usa `float32` para el proxy de detección incluso con entrada `float64`; no se puede presentar toda la estimación como referencia float64 sin analizar y probar sus efectos. La memoria, el rendimiento, cancelación y resultados en imágenes grandes necesitan pruebas propias; el procesamiento en bloques del remuestreo no cubre por sí solo toda la estimación.
- El usuario ha decidido descartar completamente el modelo anterior de `optics.lca_*` sin compatibilidad ni migración. Se sustituyeron registro y fichas. El prototipo no proporciona corrección RGB.
- Conectar sección 5, previsualización, exportación y vías CLI/MCP que correspondan a través de un único contrato; guardar modo, perfil, geometría, interpolación, estado y diagnósticos en la procedencia. Una estimación fallida debe dejar la imagen sin modificar y comunicar el motivo. El estado actual de GUI no conecta LCA al servicio de revelado.

## Pruebas necesarias antes de habilitar

Instalar las dependencias de desarrollo en el entorno autorizado y ejecutar la suite experimental; añadir pruebas de integración propias para los cuatro patrones, fases y geometrías, valores negativos y superiores a uno, precisión, soporte y propagación de máscaras, rechazo y cancelación, perfil y aplicación única, reproducibilidad y paridad de backend cuando corresponda. Comprobar GUI, previsualización, exportación y reporte sobre el flujo real. Ensayar escenas sintéticas con parámetros conocidos y capturas reales autorizadas, incluyendo bordes cromáticos y falta de cobertura; registrar tolerancias y límites sin considerar la simulación prueba física. Validar por separado compatibilidad con cada demosaicer. CUDA y perfiles externos permanecen no verificados mientras no se prueben.

Las pruebas físicas, demás demosaicers y funciones adicionales siguen pendientes. No se cambia el estado de los hitos científicos por este análisis.

## Desarrollo iniciado

El motor se ha copiado como `scientific_raw.optics.lca_engine` y dispone de un adaptador de `ImageBuffer`. El adaptador excluye máscaras de invalidez y saturación de la medición y del remuestreo; el nivel blanco permanece desconocido salvo las máscaras disponibles.

El operador `optics.lca_cfa@2.0.0` está registrado y conectado al revelado, previsualización, GUI y MCP. El modelo anterior se ha retirado. Bilineal y Malvar propagan la invalidez en sus soportes respectivos de 3×3 y 5×5; otros métodos se rechazan con LCA. Las exportaciones registran la fracción inválida, sin escribir la máscara espacial. La pestaña LCA presenta mediciones y resumen de ajuste; la GUI solo ofrece el modo automático global. En Windows, con el intérprete Conda y pytest del entorno base descritos arriba, la suite `tests` pasó 242 pruebas; posteriormente la suite LCA pasó 10 pruebas tras añadir la comprobación de rechazo de modelos anteriores y doble corrección. Incluyen perfil manual por API, soporte inválido, ajuste automático sintético y pruebas históricas de exportación. No constituyen validación física; falta una campaña amplia con RAW reales y control de recursos/cancelación del análisis.

## Cobertura radial limitada y MCP

El usuario autorizó relajar el límite de radio para el modo global. Por debajo de 0.65 se mantiene el ajuste lineal, el holdout y la validación posterior, con aviso `LOW_RADIAL_COVERAGE` y estado de evidencia local si se aplica. No se relajan el número de bordes, sectores ni sensibilidad; en ROI restringida se mantiene la autorización explícita de extrapolación.

En la captura privada identificada por SHA-256 `b4240cf8880d4a46c9621c62d3f66f2903ce5d3f3744d2d10072a9a9a5ce1a87`, un análisis independiente por el registro MCP nuevo, float64, reportó radio 0.4703, 29 bordes aceptados y 7 regiones de verificación. RMS proyectado R 0.08628→0.03621 px y B 0.03845→0.01763 px, `CORRECTION_APPLIED_LOCAL_EVIDENCE` y aviso `LOW_RADIAL_COVERAGE`. No se escribió ni modificó la captura. La verificación participa en la decisión y no prueba exactitud en las esquinas ni constituye validación física independiente. Windows AMD64, Intel Family 6 Model 151, Python 3.11.18, NumPy 2.4.6 y SciPy 1.17.1. La suite `tests` pasó 250 pruebas usando el intérprete Conda y pytest del entorno base con plugins automáticos desactivados, como en el comando anterior.
