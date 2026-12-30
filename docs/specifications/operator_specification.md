# Contratos de operadores y recetas de procesamiento

ID: SR-SPEC-OPS | v0.3.0 | H01 | Dependencias: RAW, precisión, integración DCP/manifest y reconstrucción. Especificación conceptual; nombres adaptables a la implementación real sin modificar semántica.

## 1. Objetivo

OPS-001: desacoplar operaciones científicas de CLI/GUI/MCP. Cada operador tiene ID estable, versión, esquema de parámetros, tipos y dominios de entrada y salida, requisitos de estado, garantías, limitaciones, política de máscaras, precisión, capacidad de ejecución por bloques y referencia de inventario. Las decisiones del agente se limitan a elegir operadores/recetas autorizadas. No se ejecutan expresiones Python arbitrarias ni se cargan módulos indicados por el manifiesto.

## 2. Contratos internos

```python
@dataclass(frozen=True)
class SignalDescriptor:
    domain: Domain
    layout: Layout
    channels: tuple[str, ...]
    unit: str
    encoding: str
    white_balance_state: str
    normalization_id: str | None
    coordinate_system: str
    geometry: Geometry
    dtype: str


class Operator(Protocol):
    descriptor: OperatorDescriptor

    def validate(self, inputs, params, context) -> ValidationReport: ...
    def plan(self, inputs, params, context) -> ExecutionPlan: ...
    def execute(self, inputs, params, context) -> OperatorResult: ...
```

Los arrays, máscaras y metadatos de un `ImageBuffer` poseen ownership declarado. Descriptor inmutable; ningún operador muta los datos de entrada sin contrato explícito de reutilización exclusiva. `OperatorResult` devuelve buffers, diagnósticos, transformaciones geométricas, máscaras y registro; no depende de widgets. `RawFrame`, `RawSequence` y `PatchTable` son tipos diferentes; las tablas de ajuste no son imágenes. Esquemas JSON describen metadatos/recetas, no serializan arrays masivos en JSON.

OPS-002: separar compatibilidad de tipos de compatibilidad científica. Un RGB 3 canales puede ser sRGB gamma, camera RGB balanceado o cámara sin balancear: no basta con shape. Verificar blanco, observador, unidades, política de normalización, estado de correcciones, máscaras, saturación y fase. Un operador debe declarar si modifica muestras registradas o estimaciones, remuestrea, es lineal, adaptativo, iterativo, global o local, y qué presupuestos de recursos necesita.

## 3. Registro y ejecución

| Operador | Entrada → salida | Reglas |
|---|---|---|
| `raw.decode` | archivo → CFA/RGB/sequence tipado | no postprocess |
| `raw.linearize_table` | DN → DN lineal | una vez si pendiente |
| `raw.subtract_black` | DN lineal → DN corregido | niveles actuales en dominio correcto |
| `raw.normalize_per_plane` | DN corregido → CFA normalizada | política explícita y compatible |
| `reconstruction.superpixel/malvar2004/...` | CFA normalizada → RGB cámara | sin WB/color implícitos |
| `reconstruction.pixel_shift` | secuencia normalizada → RGB cámara | protocolo y mapas de cobertura |
| `color.dcp_transform` | RGB cámara → XYZ D50 | neutral, perfil y modo resueltos |
| `tone.exposure_gain` | XYZ D50 → XYZ D50 escalado | candidato autorizado y una vez |
| `tone.luminance_curve` | XYZ D50 → XYZ D50 corregido | semántica, dominio y conflictos |
| `export.tiff` | dominio soportado → archivo | codificación, perfil, cuantificación declarados |

OPS-003: en H01 el ejecutor puede ser una secuencia tipada con ramas para entrada multi-frame; no construir un sistema de grafos distribuido prematuramente. Reservar un DAG para flujos con múltiples entradas/ramas; validar ciclos, conexiones y dependencia de máscaras. Construir plan completo antes de ejecutar. Resolver alias de versión e IDs, no permitir que parámetros desconocidos cambien comportamiento. El registro de software declara capacidades reales; el inventario científico no habilita por sí solo un método experimental.

OPS-004: mantener registro de operaciones realizadas y correcciones por ID, dominio y hash del recurso. `processing_history` del productor se conserva como evidencia, no se reejecuta. Validar `apply_once`, `depends_on`, `conflicts_with`, `already_incorporated_in` y estado de autorización de `corrections`. Prohibir doble WB, nivel negro, tabla de linealización, ganancia o adaptación. Si una receta experimental requiere repetición, debe ser otro operador/ensayo explícitamente etiquetado, no bypass silencioso.

## 4. Receta e informe

```json
{
  "schema_version":"0.1.0",
  "mode":"strict",
  "inputs":[{"id":"capture","path":"example.NEF"}],
  "calibration":{"profile_source":"manifest","manifest":"example.calibration.json"},
  "steps":[
    {"id":"decode","operator":"raw.decode","version":"1.0.0","params":{}},
    {"id":"prepare","operator":"radiometry.prepare","version":"1.0.0","params":{"domain_policy":"verified_manifest"}},
    {"id":"reconstruct","operator":"reconstruction.malvar2004","version":"1.0.0","params":{}},
    {"id":"color","operator":"color.dcp_transform","version":"1.0.0","params":{"mode":"colorimetric"}}
  ]
}
```

Ejemplo no ejecutable todavía: `radiometry.prepare` es un compuesto de operadores elementales registrados, no una caja negra. Las versiones son propuestas. El plan materializado debe resolver versiones, hashes, parámetros efectivos, orden, dtype/backend, política de recursos y autorizaciones. `calibration.profile` es opcional en ruta manifest; `dcp_only` requiere binario y no manifiesto; `manifest_verified_binary` incluye ambos y verificación. `manifest_plus_binary` permite completar estructuras faltantes con binario coincidente. Registrar fuente de cada parámetro, hash del manifiesto, hash binario declarado/verificado por separado, origen embebido/externo y equivalencia de estructuras, hash de definición efectiva, modo de evaluación y neutral. No inferir fuente por nombre de archivo. No depender de defaults cambiantes sin materializarlos. Guardar informe con tiempos, dominios, shape, dtype, advertencias, fracción de inválidos, estados y hashes, fuente de neutral, decisiones de compatibilidad y omisiones justificadas. Registrar error y resultados parciales por separado, nunca presentar un archivo incompleto como éxito. No incluir rutas privadas ni números de serie en informes públicos por defecto.

## 5. Errores y control de recursos

Códigos estables: `UNSUPPORTED_INPUT`, `DOMAIN_MISMATCH`, `DECODER_STATE_UNKNOWN`, `PROFILE_HASH_MISMATCH`, `MISSING_CALIBRATION_CONTEXT`, `INCOMPLETE_PROFILE_PAYLOAD`, `PROFILE_SEMANTIC_MISMATCH`, `CORRECTION_NOT_AUTHORIZED`, `DUPLICATE_CORRECTION`, `UNSUPPORTED_PROFILE_TAG`, `INVALID_NUMERICAL_DOMAIN`, `INSUFFICIENT_MEMORY`, `CANCELLED`. Advertencias no reemplazan errores bloqueantes. Cancelación cooperativa y limpieza de temporales; exponer progreso sin modificar la matemática. Plan de ejecución estima buffers, tile, halo, RAM/VRAM; cambios de backend deben registrarse y respetar tolerancias.

## 6. Criterios de aceptación

OPS-T01: composición válida e inválida por dominio; OPS-T02: parámetros desconocidos y valores inválidos; OPS-T03: registros de versión e IDs únicos; OPS-T04: políticas del manifiesto y doble aplicación; OPS-T05: reconstrucción multi-frame y bypass RGB lineal; OPS-T06: cancelación/memoria; OPS-T07: reproducir una receta a partir de informe con recursos originales; OPS-T08: verificar que CLI, GUI y MCP invocan la misma capa de servicios sin modificar defaults. El inventario y los tests son parte del requisito de incorporación, no tareas posteriores.

OPS-T09: receta JSON-only y par coincidente deben materializar la misma transformación efectiva bajo el mismo contexto; DCP-only no incorpora correcciones de sesión. Verificar que un mapa activo sin coeficientes o un par incoherente se rechaza antes de ejecutar y que la ausencia opcional de bytes binarios no invalida un JSON histórico suficiente; corrupción de bytes embebidos sí bloquea. Los identificadores de receta son propuestas del consumidor, no cambios al esquema 1.0.0.


OPS-019: el resolver de perfiles debe emitir `profile_source`, origen efectivo por estructura, `binary_integrity`, estado de equivalencia semántica, contexto/flags/neutral efectivos y hash del JSON. El binario embebido se carga como bytes validados, no como archivo ejecutable o ruta. El operador de color recibe `ProfileDefinition` resuelto, no base64 ni dos perfiles a aplicar. Las pruebas de equivalencia semántica del binario se realizan antes de materializar la receta. Los nuevos datos ROI y referencias se consumen por el servicio de validación, no como operaciones de ajuste automáticas.
