# Arquitectura inicial de Scientific RAW

Versión 0.3.0 | H00/H01 | Estado: propuesta. Aplicación de escritorio con núcleo independiente, CLI primero y servicios API/MCP posteriores. La aplicación `camera-calibrations` produce el DCP interoperable y el manifiesto; no es una dependencia de ejecución. El JSON suficiente será la entrada preferente del revelador; el binario puede venir embebido en el JSON o aportarse solo como alternativa; el externo es opcional. ImageQA es consumidor de imágenes/informes y validador externo.

## 1. Capas y dependencias

```text
CLI / GUI / API / MCP
           ↓
  application services / workflows
           ↓
  pipeline planner + operator registry + execution
           ↓
  decoders → radiometry → reconstruction → color → tone → export
     ↑             ↑             ↑             ↑
    core types, masks, calibration contract, numerical policy
           ↕
  provenance, validation, inventory
```

La flecha expresa invocación o flujo de datos, no dependencias de importación entre operadores. Los operadores dependen de interfaces de núcleo y librerías científicas, no de GUI, MCP ni de base de datos. El planificador conoce contratos; cada etapa desconoce el resto de la receta salvo estado declarado. No usar estado global de perfil/blanco. Los servicios materializan recetas y recursos; la política de compatibilidad se evalúa antes de ejecutar. Una salida lineal RGB de fabricante toma la ruta bypass de demosaicing después de verificar dominio. Un RAW monocromo no se convierte implícitamente a RGB.

## 2. Organización del repositorio

```text
src/scientific_raw/
  core/           # Domain, Layout, ImageBuffer, RawFrame, RawSequence, geometry
  decoders/       # rawpy adapter, metadata readers, decoder capabilities
  radiometry/     # linearize, black, normalize, masks, optional corrections
  reconstruction/ # single-frame, pixel-shift, protocol registry
  calibration/    # manifest loader, embedded resource resolver, compatibility, correction resolver
  color/          # manifest/binary profile adapters, ProfileDefinition, shared evaluator
  tone/           # gain, luminance curve (explicit authorization)
  export/         # TIFF/BigTIFF, encoding, metadata
  registry/       # typed operators and capabilities
  execution/      # planner, CPU, budgets, cancellation, future GPU/tile
  provenance/     # recipes, resolved plan, reports, hashes
  validation/     # synthetic and external-reference harness
  workflows/      # use cases and service facade
  cli/            # first interface
  gui/ api/ mcp/  # later, no duplicated numerical code
inventory/        # YAML methods/operators/sources/evidence/cameras/dependencies
schemas/          # versioned contracts
research/         # reference studies, benchmarks, notebooks (not production)
tests/            # unit, numerical, integration, camera, regression
third_party/      # audited reusable source if vendored
```

ARCH-001: preferir monorepo Python instalable con `pyproject.toml` y `src` layout; NumPy/SciPy y rawpy; Pydantic para metadata/recetas (no copiar arrays grandes por validación), pytest, tifffile; ExifTool opcional en subprocess sin shell con límites y parámetros controlados. Versiones fijadas y licencias auditadas. Mantener adaptadores a librerías, no llamar rawpy directamente desde GUI ni color. Cualquier backend optimizado debe conservar la interfaz y semántica. Usar I/O seguro, límites de archivos y manejo de errores; no ejecutar datos del manifiesto.

ARCH-002: exportar un máster científico con dominio explícito, perfil de salida apropiado si RGB codificado, escala y metadatos. Para XYZ/Float32 no etiquetar falsamente como sRGB; elegir formato y metadata adecuados al consumidor. La exportación TIFF UInt16 requiere escala, cuantificación y clipping documentados; conservar reporte de valores fuera de rango y, cuando se requiera, máster float. No aplicar curva estética ni autoexposición por defecto. Preview es otra ruta y no referencia cuantitativa.

## 3. Ruta crítica y entregas

| Hito | Resultado y dependencia |
|---|---|
| H00 | Especificaciones y ADR iniciales; resolver P0 del manifiesto |
| H01 | Tipos, registro, validación de recetas y trazabilidad mínima |
| H02/H03 | Decodificador, estado radiométrico, masks, vectores RAW |
| H04 | Superpixel, bilinear, MHC y DDFAPD |
| H05/H06 | adaptadores JSON y DCP, evaluador matricial común y contrato real; pruebas float64 |
| H07 | CLI `inspect/develop/validate`, exportación lineal, prueba real con perfil propio |
| H08 | MLRI, DLMMSE, ARI, DCB, AHD y VNG4 por evidencia |
| H09 | Ruido y óptica controlados |
| H10 | GFX pixel-shift nativo y 16 frames según modelo; iniciar fixtures en H04 |
| H11 | Optimizar CPU/GPU, tiles y memoria hasta 150/400 MP |
| H12 | Inventario transversal desde H01 y exportador de conocimiento |
| H13/H14 | Escritorio y operación API/MCP sobre servicios existentes |
| H15 | Validación profesional, distribución y auditoría final |

H08/H09/H10 pueden avanzar en paralelo tras H07. No esperar H10 para obtener secuencias GFX de prueba; desarrollar el contrato y test sintético de 4 fases en H01/H04, activar producción tras validación. Evitar microservicios, base de datos y GUI antes de verificar dominio y color. Hitos son entregables, no estimaciones de duración.

## 4. Decisiones iniciales a registrar como ADR

Usar rawpy/LibRaw solo para decodificar; JSON autónomo preferente con estructuras completas, DCP interoperable alternativo y verificación del par; priorizar dominio RAW explícito y float64 de referencia/float32 validado; evitar clipping y WB ocultos; reconstrucción single/multi-frame independiente; política de licencias para producto propietario; inventario con evidencia desde primer operador. Cada ADR debe incluir contexto, alternativas, decisión, consecuencias, estado y referencias. El detalle de `execution_backend_specification.md`, `provenance_specification.md` y `camera_compatibility_specification.md` queda para el siguiente bloque documental; los requisitos mínimos ya definidos en los otros documentos son vinculantes para H01.

## 5. Resolución de perfiles (ADR a formalizar)

```text
ManifestProfileAdapter (JSON) ──┐
                               ├─> ProfileDefinition ─> evaluador común ─> XYZ D50
BinaryDcpAdapter (opcional) ────┘             ↑
                                     CalibrationContext
                           (RAW actual, neutral, compatibilidad, correcciones)
```

El planificador resuelve `profile_source`, completitud de estructuras, huellas de recursos, compatibilidad y flags antes de la ejecución. El evaluador no depende de la existencia de un archivo DCP. El resolver verifica base64, tamaño, hash y equivalencia semántica con el bloque estructurado, delegando al BinaryDcpAdapter la lectura en memoria de bytes embebidos o externos. Si ambos recursos se aportan, validar coincidencia; si solo DCP, ejecutar con parámetros del RAW y convenciones explícitas sin reclamar equivalencia con la caracterización. JSON incompleto no activa una degradación automática. Mantener separado `binary_integrity` de la equivalencia matemática y de la validez colorimétrica física. El registro de correcciones no se ejecuta en el adaptador de perfil.


ARCH-003: en el manifiesto actualizado, `ManifestProfileAdapter` utiliza el bloque estructurado más el contexto efectivo y puede recuperar estructuras del DCP interno verificado mediante `BinaryDcpAdapter`. No mantener dos motores de color. La validación consume `PatchEvidence` con geometría y estadísticas, `ReferenceTarget` con referencias originales y preparadas según contexto, y vectores. Separar carga y verificación de recursos, resolución de compatibilidad, ejecución de color y validación. El JSON único cubre el suministro de calibración; el RAW continúa siendo entrada independiente.
