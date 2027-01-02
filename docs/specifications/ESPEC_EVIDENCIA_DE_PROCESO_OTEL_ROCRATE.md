# Especificación: evidencia de proceso a partir de la consola (OpenTelemetry JSON Lines + RO-Crate)

- **Versión de la especificación:** 0.1 (borrador)
- **Fecha:** 2027-01-01
- **Ámbito:** camera-calibrations, raw-machine, fusion y futuras herramientas
- **Estado:** fases 1 a 6 del apartado 10 implementadas

Las palabras **DEBE**, **NO DEBE**, **DEBERÍA** y **PUEDE** indican el nivel de exigencia.

---

## 1. Objetivo

Al terminar un proceso, la herramienta DEBE poder entregar una carpeta autocontenida que responda:

1. Qué software y qué versión se ejecutó.
2. Qué se hizo, en qué orden y cuándo (herramientas, alertas, excepciones).
3. Con qué entradas y qué salidas produjo.
4. Si terminó bien, y si los ficheros siguen siendo los originales.

No sustituye al sistema de trazas (`metron_trace`) ni a OCEL 2.0, que sirven para minería de procesos. Esta evidencia es ligera y está siempre activa.

## 2. Fundamentos

| Estándar | Versión consultada | Estado declarado | Uso aquí |
|---|---|---|---|
| [OpenTelemetry Logs Data Model](https://opentelemetry.io/docs/specs/otel/logs/data-model/) | sin número en la página | Stable | Qué contiene cada registro |
| [OTLP, codificación JSON](https://opentelemetry.io/docs/specs/otlp/) | 1.12.0 | Stable para logs | Cómo se serializa |
| [OTLP File Exporter](https://opentelemetry.io/docs/specs/otel/protocol/file-exporter/) | sin número en la página | **Development** | Formato JSON Lines |
| [Excepciones en logs](https://opentelemetry.io/docs/specs/semconv/exceptions/exceptions-logs/) | semconv 1.46.0 | Atributos Stable; nombre de evento y severidad en Development | Excepciones |
| [RO-Crate](https://www.researchobject.org/ro-crate/specification/1.3/root-data-entity.html) | 1.3 | Publicada | Empaquetado y metadatos |
| [Process Run Crate](https://www.researchobject.org/workflow-run-crate/profiles/process_run_crate/) | 0.6 | No indicado | Describir la ejecución |

Puntos que condicionan el diseño:

- En OpenTelemetry casi todos los campos son opcionales. Un fichero puede ser válido y no servir como evidencia, así que este perfil exige más (apartado 5).
- El File Exporter no garantiza el orden ni que las fechas sean crecientes. Por eso se añade un número de secuencia propio.
- `session.id` figura como obsoleto en las convenciones generales y `file.*` está en Development. Se usan atributos propios con prefijo `metron.`.
- Ninguno de estos estándares aporta integridad ni valor probatorio por sí mismo (apartado 8).

## 3. Auditoría de camera-calibrations

### 3.1 Método y límites

Análisis estático de `src/camera_calibration` el 2027-01-01 (recorrido del árbol sintáctico y búsquedas de texto). No se ha ejecutado la aplicación. Las cifras son de puntos de llamada en el código, no de mensajes emitidos, e incluyen algunos reenvíos internos. raw-machine y fusion **no se han revisado**.

### 3.2 Qué llega hoy a la consola inferior

| Pestaña | Origen | Contenido |
|---|---|---|
| Registro de ejecución | `emit_log` / `emit_block_log` ([session.py](../../src/camera_calibration/workflow/session.py)) | Texto libre |
| Advertencias científicas | `add_warnings` (mismo fichero) | Lista de textos sin repetidos |
| Agente | `_record_agent_tool` ([main_window.py](../../src/camera_calibration/interface/main_window.py)) | `[HH:MM:SS] estado: herramienta (etapa)` |

### 3.3 Cifras

- 217 puntos de emisión: 169 `emit_block_log`, 40 `emit_log` y 8 funciones auxiliares.
- 196 en la interfaz y núcleo, 21 en MCP.
- 150 usan una clave de traducción (`tr_ui`), aprovechable como identificador estable. Los otros 67 no.
- 30 son literales escritos en el código (20 de ellos en MCP), sin clave.
- 25 pasan una variable, así que su contenido no se conoce sin seguir el flujo.
- 35 están dentro de un `except`.
- 19 puntos llaman a `add_warnings`.
- Ninguno indica severidad, fecha ni código de evento.
- Hay 28 bloques `except` en `interface`, `mcp` y núcleo que solo hacen `pass` o `continue`. Pueden ser correctos, pero hay que revisarlos uno a uno.

### 3.4 Cumplimiento

| Requisito | Estado | Evidencia |
|---|---|---|
| Fecha y hora de cada registro | **No** | `logs` es `list[str]`; solo la pestaña Agente anota la hora, sin día ni zona |
| Severidad | **No** | No hay parámetro de nivel; se deduce leyendo el texto |
| Identificador de evento | **Parcial** | Existe la clave de traducción, pero se pierde al emitir el texto |
| Cuerpo independiente del idioma | **No** | Se emite el texto ya traducido |
| Atributos estructurados | **No** | Los valores van interpolados en la frase |
| Origen del registro | **Parcial** | Prefijo `[1.1.2]` / `[MCP 1.1.2]`; 40 llamadas usan `emit_log`, y varias llevan prefijos como `[MCP]` o `[Experiments]` |
| Excepciones con tipo y pila | **No** | `_describe` ([workers.py](../../src/camera_calibration/interface/workers.py)) manda la pila a `_LOG.debug` y no se ha encontrado ningún manejador que la guarde |
| Excepciones no capturadas | **No** | No se ha encontrado `sys.excepthook` |
| Registro completo | **No** | Se recorta a 500 líneas y se vacía al cargar una captura nueva (`_reinitialise`) |
| Un solo flujo ordenado | **No** | Tres destinos separados; además hay avisos en cuadros de diálogo |
| Advertencias como eventos | **No** | Sin fecha, etapa ni operación; las repetidas se descartan |
| Llamadas a herramientas con resultado | **Parcial** | El agente anota nombre, etapa y éxito; no parámetros, duración ni error |
| Identificador de ejecución | **No** | No forma parte de la línea |
| Privacidad | **No comprobado** | Algunos mensajes incluyen rutas completas; no hay filtro antes de la consola |

**Conclusión:** el contenido actual **no cumple**. Convertir las cadenas existentes a JSON daría ficheros sintácticamente válidos pero sin severidad, fechas reales ni excepciones, y con huecos. Hay que capturar los datos estructurados en origen.

## 4. Arquitectura común

```
código de la herramienta
        │  recorder.log() / .warning() / .exception() / .operation()
        ▼
  EvidenceRecorder ──► console.jsonl   (escritura inmediata, solo añadir)
        │
        └────────────► consola inferior (vista: traduce y formatea)
```

- Paquete propuesto: `metron_evidence`, sin dependencias de Qt ni de ninguna herramienta. Solo biblioteca estándar; no hace falta el SDK de OpenTelemetry.
- El fichero DEBE ser la fuente de verdad. La consola es una vista: recortarla o limpiarla NO DEBE afectar al fichero.
- Cada registro DEBE escribirse y volcarse al sistema operativo al ocurrir; desde `WARN` y al terminar la ejecución, además, forzarse a disco (`fsync`).
- Las vistas reciben los registros en el hilo que los emite: una interfaz Qt DEBE reenviarlos con una señal.
- DEBE ser seguro entre hilos; la secuencia se asigna dentro del mismo bloqueo que la escritura.
- Un fallo del registrador NO DEBE detener el cálculo, pero DEBE mostrarse al usuario y dejar la ejecución marcada como incompleta.

Interfaz mínima:

```python
recorder = EvidenceRecorder(directory, app="camera-calibration", app_version="0.1.0",
                            commit=None, path_roots=[project_dir], on_failure=show_to_user)
recorder.subscribe(console_view)                    # recibe cada Record
recorder.log(event, Severity.INFO, body, params=None, block="1.1.2", origin="gui")
recorder.warning(event, body)
recorder.exception(event, exc, handled=True)
with recorder.operation(name, params=None):         # inicio, fin, duración y resultado
    ...
op = recorder.start_operation(name)                 # cuando termina en otra llamada o hilo
op.succeed()                                        # o op.fail(exc), op.cancel()
recorder.input_loaded(event, path)                  # nombre, tamaño y SHA-256
recorder.output_written(event, path)
recorder.end("success")
package = recorder.export(destination, operator=None)
seal(package)                                       # suma que se guarda fuera
verify_package(package, expected_seal=None)         # lista vacía si todo cuadra
```

### 4.1 Qué es una ejecución

`write_package` recupera una ejecución interrumpida a partir de su `console.jsonl`.

Una ejecución empieza al arrancar la aplicación o al iniciar un proceso nuevo (en camera-calibrations, sustituir una captura ya cargada) y termina al empezar otro o al cerrar. La primera ejecución incluye el arranque y la primera captura. Cada una tiene su `metron.run.id` (UUID v4) y su fichero. Exportar a mitad genera una instantánea y la ejecución continúa.

Si un fichero no tiene `metron.run.ended`, la ejecución se considera interrumpida.

## 5. Perfil del registro

### 5.1 Fichero

- UTF-8, extensión `.jsonl`, separador `\n`.
- Cada línea DEBE ser un objeto `LogsData` completo (`resourceLogs` → `scopeLogs` → `logRecords`) con **un** registro.
- Claves en `lowerCamelCase`. Enteros de 64 bits como cadena decimal. Enumerados como número. `traceId` (32 hex) y `spanId` (16 hex), no base64.

### 5.2 Campos

| Campo | Exigencia | Contenido |
|---|---|---|
| `timeUnixNano` | DEBE | Momento del hecho, UTC |
| `observedTimeUnixNano` | DEBE | Momento del registro |
| `severityNumber` | DEBE | Ver 5.4 |
| `severityText` | DEBE | `DEBUG`, `INFO`, `WARN`, `ERROR`, `FATAL` |
| `eventName` | DEBE | `<app>.<área>.<hecho>`, estable entre versiones e idiomas |
| `body` | DEBE | Frase en inglés, sin traducir |
| `traceId` | DEBERÍA | Uno por operación, para agrupar sus registros |
| `spanId` | PUEDE | Si aparece, DEBE haber `traceId` |

### 5.3 Atributos

**Resource** (DEBE): `service.name`, `service.version`. DEBERÍA: `metron.build.commit`, `os.type`, `process.runtime.version`.

**Scope** (DEBE): `name` = `metron.evidence`, `version` = versión de esta especificación.

**Registro:**

| Atributo | Exigencia | Valores |
|---|---|---|
| `metron.run.id` | DEBE | UUID v4 |
| `metron.record.seq` | DEBE | Entero desde 1, sin saltos |
| `metron.category` | DEBE | `run`, `operation`, `state`, `alert`, `exception`, `system` |
| `metron.origin` | DEBE | `gui`, `mcp`, `core`, `system` |
| `metron.ui.block` | DEBERÍA | `1.1.2` |
| `metron.ui.message` | PUEDE | Texto que vio el usuario, en su idioma |
| `metron.operation.name` | DEBE en operaciones | `profiles.export` |
| `metron.operation.outcome` | DEBE al finalizar | `success`, `failure`, `cancelled`, `continued` (sigue en la ejecución siguiente) |
| `metron.operation.duration_ms` | DEBERÍA | Entero |
| `metron.param.<nombre>` | PUEDE | Valores de la operación o del mensaje, con su tipo |

Las unidades van en el nombre (`_ms`, `_px`). `NaN` e infinito se escriben como cadena.

### 5.4 Severidad

| `severityNumber` | Cuándo |
|---|---|
| 5 DEBUG | Diagnóstico; no se exporta por defecto |
| 9 INFO | Hecho normal: carga, ajuste, exportación |
| 13 WARN | Advertencia científica, requisito previo no cumplido, excepción prevista |
| 17 ERROR | Una operación falló; excepción no prevista |
| 21 FATAL | La aplicación no puede continuar |

La severidad la decide quien emite. NO DEBE deducirse del texto.

### 5.5 Eventos obligatorios

| `eventName` (sin el prefijo de la app) | Cuándo |
|---|---|
| `metron.run.started` / `metron.run.ended` | Inicio y fin de ejecución (sin prefijo de app) |
| `<área>.input_loaded` | Con nombre, tamaño y SHA-256 de la entrada |
| `<área>.<op>.started` / `.finished` | Toda operación que calcule o escriba |
| `<área>.parameter_changed` | Parámetro que afecte al resultado |
| `<área>.manual_action` | Decisión manual: esquinas, exclusiones, confirmaciones |
| `<área>.warning` | Cada advertencia, aunque se repita |
| `<área>.<op>.exception` | Toda excepción, capturada o no |
| `<área>.output_written` | Con nombre y SHA-256 de la salida |

### 5.6 Excepciones

- Atributos: `exception.type`, `exception.message`, `exception.stacktrace`.
- Severidad: 13 si era prevista, 17 si no, 21 si cierra la aplicación.
- DEBEN capturarse además `sys.excepthook`, `threading.excepthook`, los mensajes de Qt (`qInstallMessageHandler`) y `logging` desde `WARNING`.

### 5.7 Ejemplo

Cada bloque se muestra desplegado; en el fichero ocupa una línea.

```json
{"resourceLogs": [{
  "resource": {"attributes": [
    {"key": "service.name", "value": {"stringValue": "camera-calibration"}},
    {"key": "service.version", "value": {"stringValue": "0.1.0"}}
  ]},
  "scopeLogs": [{
    "scope": {"name": "metron.evidence", "version": "0.1"},
    "logRecords": [{
      "timeUnixNano": "1798797600000000000",
      "observedTimeUnixNano": "1798797600000150000",
      "severityNumber": 17,
      "severityText": "ERROR",
      "eventName": "camera-calibration.profiles.export.exception",
      "body": {"stringValue": "Profile export failed."},
      "traceId": "5b8efff798038103d269b633813fc60c",
      "attributes": [
        {"key": "metron.run.id", "value": {"stringValue": "0f6d2a4e-6c1b-4f43-9a1e-2b7d5c9a8e11"}},
        {"key": "metron.record.seq", "value": {"intValue": "42"}},
        {"key": "metron.category", "value": {"stringValue": "exception"}},
        {"key": "metron.origin", "value": {"stringValue": "gui"}},
        {"key": "metron.ui.block", "value": {"stringValue": "9.1"}},
        {"key": "exception.type", "value": {"stringValue": "ValueError"}},
        {"key": "exception.message", "value": {"stringValue": "Matrix is singular."}},
        {"key": "exception.stacktrace", "value": {"stringValue": "Traceback (most recent call last): ..."}}
      ]
    }]
  }]
}]}
```

### 5.8 Nombres comunes entre herramientas

Convención única para camera-calibration, raw-machine, fusion y lo que consuma Metron. Decisiones de H0 tomadas: prefijos con guion bajo, sin códigos cortos y catálogos en JSON. **Implementada en camera-calibration** (hito H1); raw-machine y fusion, pendientes.

Dos cosas distintas se nombran por separado: **qué ocurrió** (operación y evento) y **qué valor es** (dato). Ninguno de estos nombres depende de la interfaz ni del nombre de una clase o un campo del código.

| Nivel | Forma | Ejemplo | Dónde va |
| --- | --- | --- | --- |
| Operación | `<app>.<área>.<verbo>` | `camera_calibration.raw.load` | `metron.operation.name` |
| Evento | `<app>.<área>.<hecho>` | `fusion.mosaic.poses_solved` | `eventName` |
| Dato | `<área>.<magnitud>[_<unidad>]` | `capture.exposure_time_s` | `metron.param.*`, `metron.result.data` |

Reglas:

1. Minúsculas, `snake_case` y puntos como separador. `<app>` es uno de `camera_calibration`, `raw_machine`, `fusion`.
2. `operation_id` es el identificador que Metron usa para minar procesos: DEBE ser estable. Un mismo hecho en dos herramientas DEBERÍA usar la misma `<área>.<verbo>` (`raw.load`, `profile.export`).
3. Hay una sola notación para todas las herramientas. Ninguna DEBE usar códigos propios (como `SIE-MOS-007`): los eventos se identifican solo por su nombre. Un mismo hecho tiene la misma `<área>.<hecho>` en todas.
4. El nombre de evento describe el hecho, no el control ni el texto que lo muestra. Una clave de traducción PUEDE servir de nombre inicial, pero queda fijada en el catálogo: cambiar el texto o la clave NO DEBE cambiar el evento.
5. Los nombres publicados no se reutilizan ni se renombran; uno que sobra se marca como retirado.
6. Los eventos se declaran en catálogos JSON (formato abajo). Una prueba DEBE fallar si se emite un nombre que no figura.
7. Un dato con unidad la lleva en el nombre (`_s`, `_ev`, `_mm`, `_pct`). Un mismo valor tiene un solo nombre, venga de donde venga.

Datos comunes de partida:

| Nombre | Contenido |
| --- | --- |
| `capture.camera_make`, `capture.camera_model` | Cámara |
| `capture.iso`, `capture.exposure_time_s`, `capture.aperture_f`, `capture.focal_length_mm` | Toma |
| `capture.width_px`, `capture.height_px` | Tamaño |
| `target.layout`, `target.patch_count` | Carta |
| `reference.illuminant`, `reference.observer` | Referencia |
| `dataset.illuminant` | Iluminante usado en el ajuste |
| `validation.delta_e00.{mean,median,p95,max}`, `validation.level` | Validación |
| `model.name`, `model.algorithm` | Modelo ajustado |
| `uniformity.status`, `uniformity.spatial_model`, `uniformity.falloff_pct`, `uniformity.spatial_cv_pct`, `uniformity.correction_recommended` | Diagnóstico de uniformidad |
| `refinement.algorithm`, `refinement.parent_model`, `refinement.delta_e00_before.{mean,p95}`, `refinement.delta_e00_after.{mean,p95}` | Refinamiento |
| `profile.format` (`icc`, `dcp`, `cal`), `profile.model`, `profile.validation_status`, `profile.sha256` | Perfil o calibración exportados |

**Catálogos.** Los nombres que comparten varias herramientas se definen una sola vez en `events.common.json`, dentro de la librería común; cada herramienta añade los suyos en su `events.json`, sin repetir ni redefinir los comunes.

```json
{
  "catalog_version": "1.0.0",
  "application": "fusion",
  "events": [
    {
      "name": "mosaic.poses_solved",
      "severity": "INFO",
      "description": {"en": "Mosaic poses solved", "es": "Posiciones del mosaico resueltas"},
      "data": ["mosaic.verified_count", "mosaic.predicted_count"],
      "status": "active"
    }
  ]
}
```

Cada catálogo declara además `operations` (`<área>.<verbo>`) y `areas`. En un `name`, `{operation}` y `{area}` valen por cualquiera de las declaradas, y `{tool}` y `{source}` por cualquier identificador.

`name` va sin el prefijo de la aplicación, que se añade al emitir; en `events.common.json`, `application` es `common`. `status` es `active` o `retired`.


Correspondencia con lo que existe:

| Herramienta | Hoy | Falta |
| --- | --- | --- |
| camera-calibration | Catálogo `events.json`, un solo prefijo y datos `<área>.<magnitud>` | Los nombres de evento de los mensajes siguen siendo sus claves de origen; los parámetros `metron.param.*` y los datos no comunes conservan el nombre interno tras el área |
| raw-machine | Claves `tr_ui` de la misma forma; consola en texto plano | Operaciones, eventos estructurados y el registrador |
| fusion | `ScientificEvent` con código `SIE-*`, severidad, `operation_id` y detalles | Sustituir los códigos `SIE-*` por nombres comunes (`MOSAIC_POSES_SOLVED` → `mosaic.poses_solved`), también en su consola, y el registrador |

Metron relaciona hoy las trazas por `operation_id` (`metron-csk-v2`, `mining/pipeline.py`). No se ha encontrado que lea `eventName` ni `console.jsonl`.

## 6. Esquema de validación de una línea

JSON Schema (2020-12). Comprueba las exigencias de este perfil; no es el esquema oficial de OTLP.

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "required": ["resourceLogs"],
  "properties": {
    "resourceLogs": {"type": "array", "minItems": 1, "maxItems": 1, "items": {
      "type": "object",
      "required": ["resource", "scopeLogs"],
      "properties": {
        "resource": {"type": "object", "required": ["attributes"], "properties": {
          "attributes": {"$ref": "#/$defs/attributes", "allOf": [
            {"$ref": "#/$defs/hasServiceName"},
            {"$ref": "#/$defs/hasServiceVersion"}
          ]}
        }},
        "scopeLogs": {"type": "array", "minItems": 1, "maxItems": 1, "items": {
          "type": "object",
          "required": ["scope", "logRecords"],
          "properties": {
            "scope": {"type": "object", "required": ["name", "version"]},
            "logRecords": {"type": "array", "minItems": 1, "maxItems": 1, "items": {"$ref": "#/$defs/record"}}
          }
        }}
      }
    }}
  },
  "$defs": {
    "nanos": {"type": "string", "pattern": "^[0-9]+$"},
    "attributes": {"type": "array", "items": {
      "type": "object",
      "required": ["key", "value"],
      "properties": {"key": {"type": "string", "minLength": 1}, "value": {"type": "object"}}
    }},
    "hasServiceName": {"contains": {"properties": {"key": {"const": "service.name"}}}},
    "hasServiceVersion": {"contains": {"properties": {"key": {"const": "service.version"}}}},
    "hasRunId": {"contains": {"properties": {"key": {"const": "metron.run.id"}}}},
    "hasSeq": {"contains": {"properties": {"key": {"const": "metron.record.seq"}}}},
    "hasCategory": {"contains": {"properties": {"key": {"const": "metron.category"}}}},
    "hasOrigin": {"contains": {"properties": {"key": {"const": "metron.origin"}}}},
    "record": {
      "type": "object",
      "required": ["timeUnixNano", "observedTimeUnixNano", "severityNumber", "severityText", "eventName", "body", "attributes"],
      "properties": {
        "timeUnixNano": {"$ref": "#/$defs/nanos"},
        "observedTimeUnixNano": {"$ref": "#/$defs/nanos"},
        "severityNumber": {"type": "integer", "minimum": 1, "maximum": 24},
        "severityText": {"enum": ["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]},
        "eventName": {"type": "string", "pattern": "^[A-Za-z0-9_-]+(\\.[A-Za-z0-9_-]+)+$"},
        "body": {"type": "object", "required": ["stringValue"]},
        "traceId": {"type": "string", "pattern": "^[0-9a-fA-F]{32}$"},
        "spanId": {"type": "string", "pattern": "^[0-9a-fA-F]{16}$"},
        "attributes": {"$ref": "#/$defs/attributes", "allOf": [
          {"$ref": "#/$defs/hasRunId"},
          {"$ref": "#/$defs/hasSeq"},
          {"$ref": "#/$defs/hasCategory"},
          {"$ref": "#/$defs/hasOrigin"}
        ]}
      },
      "dependentRequired": {"spanId": ["traceId"]}
    }
  }
}
```

Las reglas entre líneas (secuencia sin saltos, un solo `metron.run.id`, inicio y fin) se comprueban en código.

## 7. Paquete RO-Crate

```
run-<inicio UTC>-<8 primeros del run.id>/
  ro-crate-metadata.json
  console.jsonl
  outputs/            (opcional: copias de las salidas)
  checksums.sha256
```

Reglas:

- La raíz DEBE tener `name`, `description`, `datePublished` y `license`. La licencia PUEDE ser un texto.
- Todo fichero descrito como dato DEBE estar en `hasPart`, y su `@id` relativo DEBE existir en la carpeta.
- Las entradas grandes (RAW) que no se copien se describen como `CreativeWork` con `@id` local (`#input-…`), nombre y `sha256`.
- `actionStatus` DEBE ser completado o fallido; `error` solo si es fallido. Una instantánea de una ejecución abierta usa `ActiveActionStatus`, porque sin estado se supondría éxito. El perfil recomienda (SHOULD) completado o fallido, así que es una desviación declarada.
- Un paquete con huecos (registros perdidos, salidas cambiadas, registros `legacy`, instantánea o interrupción) DEBE decir `PARTIAL:` y el motivo en `description`.
- `softwareVersion` DEBE tener la versión; DEBERÍA incluirse el commit.
- `agent` DEBERÍA identificar a la persona responsable. El usuario DEBE poder elegir nombre, seudónimo u omitirlo.
- `checksums.sha256` cubre todos los demás ficheros y no se describe en el grafo.

```json
{
  "@context": [
    "https://w3id.org/ro/crate/1.3/context",
    "https://w3id.org/ro/terms/workflow-run/context"
  ],
  "@graph": [
    {"@id": "ro-crate-metadata.json", "@type": "CreativeWork",
     "conformsTo": {"@id": "https://w3id.org/ro/crate/1.3"}, "about": {"@id": "./"}},
    {"@id": "./", "@type": "Dataset",
     "name": "Camera calibration run 0f6d2a4e",
     "description": "Process evidence: console records, inputs and outputs of one run.",
     "datePublished": "2027-01-01T10:12:00Z",
     "license": "All rights reserved by the author.",
     "conformsTo": {"@id": "https://w3id.org/ro/wfrun/process/0.6"},
     "hasPart": [{"@id": "console.jsonl"}, {"@id": "outputs/profile.dcp"}],
     "mentions": {"@id": "#run-0f6d2a4e"}},
    {"@id": "https://w3id.org/ro/wfrun/process/0.6", "@type": "CreativeWork",
     "name": "Process Run Crate", "version": "0.6"},
    {"@id": "#camera-calibration", "@type": "SoftwareApplication",
     "name": "camera-calibration", "softwareVersion": "0.1.0"},
    {"@id": "#operator", "@type": "Person", "name": "Operator A"},
    {"@id": "#run-0f6d2a4e", "@type": "CreateAction",
     "name": "Camera calibration run",
     "instrument": {"@id": "#camera-calibration"},
     "agent": {"@id": "#operator"},
     "startTime": "2027-01-01T10:00:00Z",
     "endTime": "2027-01-01T10:11:00Z",
     "object": [{"@id": "#input-raw"}],
     "result": [{"@id": "outputs/profile.dcp"}, {"@id": "console.jsonl"}],
     "actionStatus": {"@id": "http://schema.org/CompletedActionStatus"}},
    {"@id": "#input-raw", "@type": "CreativeWork", "name": "chart.dng",
     "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    {"@id": "console.jsonl", "@type": "File", "name": "Console records",
     "encodingFormat": "application/jsonl", "contentSize": "18342",
     "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    {"@id": "outputs/profile.dcp", "@type": "File", "name": "Camera profile",
     "encodingFormat": "application/octet-stream", "contentSize": "91234",
     "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}
  ]
}
```

Los `sha256` y tamaños del ejemplo son de relleno. `application/jsonl` es un tipo de uso común; no se ha comprobado que esté registrado en IANA.

## 8. Integridad

- `checksums.sha256` detecta cambios accidentales o parciales.
- Quien edite un fichero puede recalcular las sumas. Para acreditarlo, la suma de `checksums.sha256` DEBE conservarse fuera de la carpeta (cuaderno de laboratorio, repositorio) o sellarse con [RFC 3161](https://www.rfc-editor.org/rfc/rfc3161).
- El sello prueba que el contenido existía en esa fecha, no que lo registrado sea cierto.

## 9. Privacidad

- NO DEBEN registrarse contraseñas, tokens ni claves, tampoco dentro de parámetros o excepciones.
- Las rutas DEBEN escribirse relativas al proyecto o solo con el nombre. Esto incluye las pilas de excepción y `metron.ui.message`.
- El filtro reconoce patrones, no entiende el texto: una ruta con espacios en el último nombre puede quedar a medias y un secreto sin etiqueta no se detecta. Quien emite NO DEBE pasar secretos.
- El filtro se aplica **antes** de escribir: después, cambiar el fichero rompe la integridad.
- `metron_trace` ya tiene `find_exposed_absolute_paths`, reutilizable como comprobación en las pruebas.

## 10. Implantación en camera-calibrations

1. **Paquete `metron_evidence`** con registrador, filtro, exportación y pruebas. **Hecho** (pruebas en `tests/unit/metron_evidence`).
2. **Captura global:** excepciones no capturadas, `logging`, Qt, inicio y fin de ejecución. **Hecho**: `GlobalCapture`, `RunSession` y `metron_evidence.qt`, conectados en `launch_gui`. Los ficheros quedan en `<datos de usuario>/MetronLab/CameraCalibration/evidence/` (`METRON_EVIDENCE_DIR` lo cambia). Solo se registra la interfaz gráfica, no la línea de órdenes ni el servidor MCP sin ventana. Las excepciones que el código captura (entre ellas las de los trabajos en segundo plano) quedan para las fases 4 y 5.
3. **Adaptador:** `emit_log`, `emit_block_log`, `add_warnings` y las herramientas del agente escriben en el registrador. **Hecho** (`ConsoleEvidenceAdapter`).
   - Los mensajes son `<app>.legacy.message` (INFO) y las advertencias `<app>.legacy.warning` (WARN), con `metron.event.legacy = true`. El `body` es el texto mostrado, en el idioma de la interfaz.
   - La severidad no se deduce del texto: un error escrito en la consola figura como INFO hasta la fase 4.
   - Las herramientas del agente ya son operaciones estructuradas (`<app>.agent.<herramienta>`), pero sin los parámetros de la llamada ni el detalle del fallo.
4. **Migración por etapas:** cada mensaje indica evento, severidad, cuerpo en inglés y parámetros. **Hecho**, sin cambiar lo que se ve en pantalla:
   - `tr_ui` devuelve un `UiMessage`: el texto mostrado, más su clave, la plantilla en inglés y los valores. El `eventName` es `<app>.<clave>`. Los textos escritos en el código usan `UiMessage.of`.
   - La severidad se declara por clave en `interface/evidence_severity.py`; una prueba falla si un mensaje no figura.
   - Una excepción activa o pasada como valor se adjunta con tipo y pila, y sube la severidad al menos a WARN. Los fallos capturados de trabajos en segundo plano y de herramientas del agente llegan por `camera_calibration.failures` (`system.worker`, `system.agent_tool`).
   - Las advertencias son `<área>.warning`.
   - Quedan como `legacy` los textos sin clave: los que se obtienen al concatenar o convertir otro texto.
   - Límites: las advertencias que calcula el núcleo y algunos valores (etiquetas de la interfaz, detalles de error) van en el idioma en que se generan, así que `body` no siempre está en inglés. Los hilos del núcleo que capturan sus propios errores no se registran.
5. **Cobertura:** eventos obligatorios, excepciones silenciadas y diálogos. **Hecho** mediante puntos comunes:
   - Operaciones: las que ya declaraban traza (`begin_trace_operation`, `trace_operation`). Su `eventName` usa el `operation_id`. Las que siguen abiertas al cambiar de ejecución se cierran como `continued`.
   - Parámetros: `session.parameter_changed` compara los valores de etapa y de curva tonal al empezar cada operación, no en el momento de editarlos.
   - Decisiones: `session.manual_action` en cada confirmación de la sesión.
   - Ficheros: `<área>.input_loaded` y `<área>.output_written` mediante `note_input` y `note_output`. La huella se calcula en el hilo que lo anota.
   - Diálogos: cada `QMessageBox`, con su texto y el botón pulsado (`system.dialog_shown`, `system.dialog_closed`).
   - Excepciones silenciadas: las que afectan a lo calculado o leído llaman a `camera_calibration.failures`; una prueba falla si aparece otra sin declarar.
   - Límites: no se registran los diálogos propios (`QDialog`) ni las operaciones sin traza (lente, informes, experimentos). La carga de ficheros por herramientas del agente solo queda anotada cuando pasa por la sesión (RAW/TIFF, CGATS, perfiles y manifiestos). No hay prueba que garantice que cada carga o guardado anota su fichero.
6. **Interfaz:** comando de exportación y exportación al terminar el proceso. **Hecho**:
   - *File → Export process evidence...* empaqueta la ejecución en curso en la carpeta elegida y muestra el sello. Es una instantánea: el paquete se declara parcial y activo.
   - Al terminar una ejecución (captura nueva o cierre) que haya leído o escrito ficheros, se crea el paquete en `<carpeta de evidencia>/packages` y su sello se anota en `packages/seals.txt`. Para que el sello pruebe algo debe copiarse a otro lugar.
   - Pendiente: elegir operador y licencia desde la interfaz.
   - El paquete incluye `workflow.pdf` (entradas, pasos, decisiones y salidas en orden temporal, y anexos), descrito en `hasPart` y cubierto por las sumas. Es una vista de `console.jsonl`, que sigue siendo la fuente de verdad. Lo dibuja `metron_evidence/report_qt.py`; si falla, el paquete se crea sin él y lo declara.
   - Resultados: `<app>.session.result` lleva en `metron.result.data` (JSON) un resultado de etapa: `kind`, `name`, `values`, `headline`, `tables` y `derived_from` (resultados anteriores o `file:<sha256>`). Pertenece a la operación abierta al escribirse.
   - RO-Crate: cada operación es un `CreateAction` (cada decisión manual, un `ActivateAction`) con `instrument`, `startTime`, `endTime`, `actionStatus`, sus parámetros como `PropertyValue` en `object` y sus resultados en `result`: un JSON por resultado, un CSV por tabla y un `PropertyValue` por valor. El flujo de datos es la entidad compartida entre el `result` de un paso y el `object` de otro. Perfil: Process Run Crate 0.6; no se declara Provenance Run Crate porque no hay fichero de flujo de trabajo.
   - El PDF dibuja ese flujo de datos y detalla cada resultado. Límite: los pasos sin traza (lente, informes, experimentos) no aparecen como operaciones, y los de lente tampoco registran resultados.

Un paquete con registros `legacy` no es conforme: es útil, pero DEBE declararse como parcial en `description`.

Antes de editar cada símbolo hay que ejecutar el análisis de impacto que exige `CLAUDE.md`.

## 11. Lista de conformidad para cualquier herramienta

- [ ] Cada línea valida contra el esquema del apartado 6.
- [ ] Secuencia sin saltos y un solo `metron.run.id` por fichero.
- [ ] Hay `metron.run.started` y `metron.run.ended`.
- [ ] Toda operación iniciada tiene fin con resultado.
- [ ] Una excepción provocada a propósito (en hilo principal y en segundo plano) aparece con tipo y pila.
- [ ] Cerrar a la fuerza conserva los registros anteriores.
- [ ] Más de 500 registros y cargar una captura nueva no borran nada.
- [ ] El mismo proceso en dos idiomas da los mismos `eventName` y `body`.
- [ ] No hay rutas absolutas ni secretos.
- [ ] Las sumas coinciden y todo fichero de `hasPart` existe.
- [ ] Ningún registro `legacy`.

## 12. Decisiones

Valores aplicados en el paquete, revisables:

| Cuestión | Valor actual |
|---|---|
| Entradas RAW | No se copian; se identifican por nombre y SHA-256 |
| Salidas | Se copian si siguen intactas (`include_outputs=False` lo evita) |
| Licencia | `License not specified.` |
| Operador | Se omite si no se indica |
| Ubicación del paquete | `src/metron_evidence`, independiente de `metron_trace` |
| Retención | No se borra nada |
| Sello RFC 3161 | No implementado; `seal()` da la suma para guardarla fuera |

Pendiente de decidir: cómo se distribuye `metron_evidence` a raw-machine y fusion.

## 13. Hitos de implantación en las herramientas y Metron

Cada hito termina en algo comprobable y no empieza hasta cerrar el anterior. Metron se prueba pronto, con una sola herramienta, para corregir el contrato antes de repetirlo en las demás.

| Hito | Dónde | Contenido | Se da por terminado cuando |
| --- | --- | --- | --- |
| H0. Convención cerrada | Este documento | Prefijos, notación única, datos comunes y formato del catálogo | El apartado 5.8 está aprobado |
| H1. Camera Calibration conforme | camera-calibrations | Un solo prefijo, catálogo con su prueba, nombres de dato comunes | Una ejecución real exporta un paquete sin nombres fuera del catálogo y pasa un validador de RO-Crate |
| H2. Metron lee una herramienta | metron-csk-v2 | Leer `console.jsonl` y el paquete; relacionar por `operation_id` | Metron reconstruye los pasos, datos y resultados de ese paquete |
| H3. Librería común | camera-calibrations | `metron_evidence` autónoma y con versión; cada herramienta lleva una copia hecha con `tools/sync_metron_evidence.py` | Camera Calibration funciona con ella y una copia aislada pasa sus pruebas |
| H4. Fusion | fusion | Adaptar `ScientificEvent`: nombres comunes en lugar de los códigos `SIE-*`, registro y exportación | Metron lee un paquete de Fusion sin cambios específicos |
| H5. raw-machine | raw-machine | Definir operaciones, convertir la consola en eventos estructurados, registro y exportación | Metron lee un paquete de raw-machine sin cambios específicos |
| H6. Proceso entre herramientas | Metron | Encadenar ejecuciones de varias herramientas por el SHA-256 de sus ficheros | Un perfil hecho en una herramienta y usado en otra aparece en el mismo flujo |

Fusion va antes que raw-machine porque ya emite eventos estructurados con código y severidad.

Estado de H1: implementado. El paquete supera los requisitos obligatorios de `process-run-crate-0.6` y RO-Crate 1.3 con `roc-validator` 0.14.0 (`rocrate-validator validate -p process-run-crate-0.6 <paquete>`); quedan avisos de nivel recomendado, sobre todo descripciones de ficheros y acciones, agente e identificadores absolutos. Las aplicaciones se identifican con `urn:metron:software:<app>`, que no es una dirección web. Falta probar desde los paneles la lente y la estimación del iluminante.

### 13.1 La librería común (H3)

camera-calibrations es el original de `metron_evidence`; fusion y raw-machine tendrán **una copia**, no una dependencia. La copia incluye el código, los catálogos, las pruebas y esta especificación.

- Los cambios se hacen solo en camera-calibrations y se sube `__version__`.
- `python tools/sync_metron_evidence.py --update <repositorio>` copia y escribe `vendor/metron_evidence.json` (versión, commit y SHA-256 por fichero).
- `--check <repositorio>` avisa si la copia se editó (1) o si el original ha cambiado (2). Cada copia lleva además una prueba que falla si alguien la edita.
- La copia necesita en su proyecto: incluir `src/metron_evidence` en el paquete instalable y PySide6 solo para `qt.py` y `report_qt.py`.

### 13.2 Estado de Fusion (H4)

Implementado: copia de la librería 1.0.0, catálogo `events.json` con 55 eventos, nombres comunes en lugar de los códigos `SIE-*` (los proyectos guardados con ellos se siguen abriendo), registro de eventos, operaciones del servicio y ficheros, y «Exportar evidencia…» en el menú Archivo. Un paquete de una importación pasa `process-run-crate-0.6` y Metron lo lee sin cambios. Pendiente: resultados numéricos como `session.result`, la línea de órdenes y una prueba con un proceso de mosaico o fusión reales.

### 13.3 Estado de raw-machine (H5)

Implementado: copia de la librería 1.0.0, catálogo `events.json` generado de las claves de los mensajes de consola (una prueba exige que todo mensaje nuevo tenga entrada), operaciones a partir de las tareas supervisadas, ficheros de entrada y salida, y «Exportar evidencia del proceso…» en el menú Archivo. Una carga y exportación de un DNG sintético pasa `process-run-crate-0.6` y Metron la lee sin cambios. Registra como `session.result` la captura, la calibración, la medición de carta (con ΔE00), el ruido y la imagen exportada (con sus pasos de revelado); sin resultados, el informe no puede dibujar el flujo. Probado con una captura NEF y su CAL. Pendiente: CLI, modo sin interfaz, lotes y herramienta MCP.

Desde la versión 1.0.1 de la librería, las rutas con separadores dobles (las de un `repr()`) también quedan reducidas al nombre del fichero; los paquetes anteriores pueden contener la ruta completa.

### 13.4 Estado del encadenado en Metron (H6)

Implementado en `mining/lineage.py` de metron-csk-v2. Dos ejecuciones se unen cuando una escribe un fichero y otra lee **después** un fichero con el mismo SHA-256; no cuentan los nombres ni las carpetas. Los pasos del flujo se ordenan por su hora de inicio, porque dos aplicaciones pueden estar abiertas a la vez. `python -m metron_csk.studio lineage <carpetas>` muestra los flujos.

Probado con datos sintéticos: Camera Calibration exporta un CAL, raw-machine lo usa y exporta un TIFF, y Fusion lo importa; las tres ejecuciones salen en un solo flujo.

Límites: supone que las ejecuciones se registraron con el mismo reloj; un fichero modificado por el camino rompe el enlace; y el minado de métodos solo aprovecha los pasos de Camera Calibration, porque raw-machine y Fusion no declaran todavía capacidades en Metron.

