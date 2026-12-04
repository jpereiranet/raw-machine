# Plan de desarrollo del revelador RAW científico

## 1. Definición del proyecto

El objetivo es desarrollar un motor de revelado RAW orientado a la fotografía científica, la digitalización del patrimonio cultural y otras aplicaciones en las que la imagen constituye un instrumento de documentación y medición.

A diferencia de los reveladores fotográficos convencionales, el sistema estará orientado a preservar la información registrada por el sensor y maximizar la exactitud radiométrica, tonal, espacial y colorimétrica, evitando transformaciones estéticas, automatismos opacos y modificaciones no justificadas de la señal.

El proyecto se integrará en nuestro ecosistema de aplicaciones independientes, interoperables y operadas mediante agentes de IA.

| Aplicación | Responsabilidad |
|---|---|
| `camera-calibrations` | Caracterización cromática, generación de perfiles DCP y manifiestos de calibración. |
| `scientific-raw` | Reconstrucción y revelado controlado de imágenes RAW. |
| `imageQA` | Evaluación objetiva de la calidad de imagen. |
| `scientific-knowledge-base` | Almacenamiento del conocimiento científico y las evidencias experimentales. |
| Agentes de IA | Selección, configuración, ejecución y justificación de los procedimientos. |

Utilizaré provisionalmente `scientific-raw` como nombre técnico del proyecto.

**El núcleo del revelador será una librería de procesamiento determinista, independiente de la interfaz gráfica, de los agentes de IA y de la infraestructura de conocimiento.**

Esto permitirá desarrollar, probar, auditar y sustituir individualmente cada componente.

---

# 2. Objetivos del proyecto

## 2.1. Objetivos científicos

| ID | Objetivo |
|---|---|
| OBJ-01 | Preservar la relación entre los datos registrados y la señal radiométrica de la escena. |
| OBJ-02 | Maximizar la exactitud colorimétrica mediante perfiles DCP personalizados. |
| OBJ-03 | Garantizar la coherencia entre los dominios de caracterización y revelado. |
| OBJ-04 | Maximizar la recuperación de detalle espacial real. |
| OBJ-05 | Minimizar falsos colores, aliasing, muaré y artefactos de reconstrucción. |
| OBJ-06 | Caracterizar los efectos de cada algoritmo sobre la señal original. |
| OBJ-07 | Evitar modificaciones tonales y cromáticas no autorizadas. |
| OBJ-08 | Garantizar la reproducibilidad de los resultados. |
| OBJ-09 | Evaluar la incertidumbre y las limitaciones de las transformaciones. |
| OBJ-10 | Generar conocimiento experimental sobre los algoritmos de revelado. |

## 2.2. Objetivos tecnológicos

| ID | Objetivo |
|---|---|
| TEC-01 | Utilizar LibRaw/rawpy como infraestructura inicial de decodificación. |
| TEC-02 | Desarrollar un ISP propio e independiente del procesamiento de LibRaw. |
| TEC-03 | Trabajar internamente con datos en coma flotante. |
| TEC-04 | Disponer de algoritmos intercambiables de demosaicing. |
| TEC-05 | Implementar un motor propio de aplicación de perfiles DCP. |
| TEC-06 | Consumir los manifiestos JSON de `camera-calibrations`. |
| TEC-07 | Soportar reconstrucciones pixel-shift. |
| TEC-08 | Procesar imágenes de formato medio de hasta 150 MP y reconstrucciones de aproximadamente 400 MP. |
| TEC-09 | Permitir aceleración CPU y GPU. |
| TEC-10 | Facilitar la operación mediante CLI, API y MCP. |
| TEC-11 | Mantener un inventario científico y tecnológico de todos los operadores. |
| TEC-12 | Facilitar la distribución comercial de un núcleo propietario. |

---

# 3. Principios fundamentales de diseño

Establecería los siguientes principios como requisitos transversales del proyecto.

| Principio | Implicación técnica |
|---|---|
| *Non-destructive processing* | El archivo RAW original nunca se modifica. |
| *Scene-referred processing* | Se conserva un dominio lineal relacionado con la señal de la escena hasta las etapas de representación. |
| *Explicit transformations* | Ninguna operación relevante se ejecuta de manera implícita. |
| *Calibration consistency* | Las transformaciones deben ser compatibles con el dominio utilizado durante la caracterización. |
| *Deterministic processing* | Las mismas entradas y condiciones de ejecución producen resultados reproducibles dentro de tolerancias conocidas. |
| *Algorithm interchangeability* | Los algoritmos pueden sustituirse sin modificar el pipeline completo. |
| *Scientific traceability* | Cada resultado puede vincularse con sus parámetros, versiones y referencias científicas. |
| *Evidence-based selection* | La selección de algoritmos se fundamenta en evidencias experimentales. |
| *Separation of concerns* | Decodificación, reconstrucción, colorimetría, representación y validación constituyen componentes independientes. |
| *Commercial compatibility* | Las dependencias deben disponer de condiciones de licencia compatibles con la estrategia comercial. |

El agente de IA podrá decidir qué procedimiento ejecutar, pero no sustituirá los algoritmos matemáticos ni podrá concatenar operaciones incompatibles.

---

# 4. Arquitectura general del motor

La arquitectura debería evolucionar desde el concepto tradicional de revelador RAW hacia un motor multimodal de reconstrucción de imagen.

```text
                    INPUT DATA
                         │
          ┌──────────────┼────────────────┐
          │              │                │
       RAW CFA       RAW SEQUENCE     LINEAR RAW
          │              │                │
          └──────────────┼────────────────┘
                         ▼
                 DECODING ENGINE
                   LibRaw/rawpy
                         │
                         ▼
                  RAW DATA MODEL
                         │
                         ▼
              RADIOMETRIC PROCESSING
                         │
               ┌─────────┴─────────┐
               ▼                   ▼
     SINGLE FRAME ENGINE    MULTIFRAME ENGINE
               │                   │
        Demosaicing            Pixel-shift
        Superpixel             Sample fusion
               │                   │
               └─────────┬─────────┘
                         ▼
                 LINEAR CAMERA RGB
                         │
                         ▼
                COLOR ENGINE
                         │
              DCP + Calibration JSON
                         │
                         ▼
                    CIE XYZ
                         │
                         ▼
             TONAL CORRECTION ENGINE
                         │
                         ▼
              SCIENTIFIC MASTER IMAGE
                         │
          ┌──────────────┼───────────────┐
          ▼              ▼               ▼
     Scientific       Output           ImageQA
       Export        Rendering        Validation
```

Transversalmente a todas estas etapas existirán cuatro servicios:

| Servicio | Responsabilidad |
|---|---|
| Processing Registry | Inventario y registro de operadores. |
| Provenance Engine | Trazabilidad y reproducción de procedimientos. |
| Execution Engine | Gestión de CPU, GPU, memoria y procesamiento por bloques. |
| Validation Engine | Evaluación matemática, radiométrica, espacial y cromática. |

---

# 5. Arquitectura modular del repositorio

Propondría inicialmente un único repositorio, organizado mediante módulos con responsabilidades claramente diferenciadas. No comenzaría creando microservicios ni múltiples paquetes que compliquen innecesariamente el desarrollo.

```text
scientific-raw/
│
├── pyproject.toml
├── README.md
├── AGENTS.md
├── CHANGELOG.md
├── THIRD_PARTY_NOTICES.md
│
├── src/
│   └── scientific_raw/
│       │
│       ├── core/
│       ├── decoders/
│       ├── radiometry/
│       ├── reconstruction/
│       │   ├── demosaicing/
│       │   ├── pixel_shift/
│       │   └── multiframe/
│       │
│       ├── optics/
│       ├── noise/
│       ├── color/
│       │   ├── white_balance/
│       │   ├── adaptation/
│       │   ├── dcp/
│       │   ├── icc/
│       │   └── transforms/
│       │
│       ├── tone/
│       ├── calibration/
│       ├── rendering/
│       ├── export/
│       ├── execution/
│       ├── backends/
│       ├── registry/
│       ├── provenance/
│       ├── validation/
│       ├── workflows/
│       ├── cli/
│       ├── api/
│       ├── mcp/
│       └── gui/
│
├── inventory/
│   ├── algorithms/
│   ├── operators/
│   ├── sources/
│   ├── dependencies/
│   └── camera_protocols/
│
├── schemas/
│   ├── processing_recipe.schema.json
│   ├── algorithm.schema.json
│   ├── calibration_manifest.schema.json
│   └── processing_report.schema.json
│
├── research/
│   ├── bibliography/
│   ├── reference_implementations/
│   ├── notebooks/
│   └── experiments/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── numerical/
│   ├── regression/
│   ├── camera_compatibility/
│   └── scientific_validation/
│
├── benchmarks/
├── datasets/
├── third_party/
└── docs/
```

El código situado en `research/` no formará parte automáticamente del núcleo de producción.

Esto permitirá incorporar implementaciones experimentales, estudiar bibliografía y evaluar nuevos algoritmos sin comprometer la estabilidad de la aplicación.

---

# 6. Modelo de datos interno

Antes de implementar algoritmos complejos, debemos definir las estructuras que circularán por el motor.

No utilizaría exclusivamente matrices NumPy sin información contextual. Cada matriz debe tener un significado físico y matemático inequívoco.

## 6.1. Dominios de procesamiento

| Dominio | Descripción |
|---|---|
| `RAW_ENCODED` | Datos codificados en el archivo original. |
| `DECODED_CFA_DN` | Mosaico decodificado en unidades digitales. |
| `LINEAR_CFA_DN` | Mosaico linealizado en unidades digitales. |
| `BLACK_CORRECTED_CFA` | CFA con el nivel de negro corregido. |
| `NORMALIZED_LINEAR_CFA` | CFA lineal bajo una convención de normalización definida. |
| `LINEAR_CAMERA_RGB` | RGB reconstruido en el dominio nativo de cámara. |
| `BALANCED_CAMERA_RGB` | RGB de cámara con balance de blancos aplicado. |
| `XYZ_SCENE_REFERRED` | Valores XYZ relativos a las condiciones de la escena. |
| `XYZ_D50` | Valores XYZ adaptados al blanco D50. |
| `WORKING_LINEAR_RGB` | RGB lineal en un espacio de trabajo conocido. |
| `OUTPUT_ENCODED_RGB` | RGB codificado para visualización o distribución. |

No todas las recetas tendrán que atravesar necesariamente todos estos dominios.

Por ejemplo, un perfil DCP puede integrar determinadas operaciones relacionadas con la adaptación cromática y el balance de blancos.

## 6.2. Estructuras fundamentales

| Clase propuesta | Contenido |
|---|---|
| `RawFrame` | Datos CFA y metadatos de una captura. |
| `RawSequence` | Conjunto de capturas relacionadas. |
| `ImageBuffer` | Matriz de imagen y descripción de su dominio. |
| `SensorMetadata` | Patrón CFA, geometría, niveles digitales y propiedades del sensor. |
| `CaptureMetadata` | ISO, exposición, objetivo y condiciones de adquisición. |
| `CalibrationContext` | Perfil DCP, manifiesto y condiciones de aplicabilidad. |
| `ProcessingContext` | Parámetros globales de ejecución. |
| `ProcessingOperator` | Operación matemática independiente. |
| `ProcessingRecipe` | Secuencia o grafo validado de operaciones. |
| `ProcessingResult` | Imagen resultante y productos auxiliares. |
| `ProcessingReport` | Registro de operaciones y resultados. |
| `ValidationResult` | Evidencias y métricas de validación. |

Cada `ImageBuffer` debería incorporar información sobre dimensiones, unidades, canales, espacio cromático, codificación, precisión numérica, estado radiométrico, transformaciones aplicadas y sistema de coordenadas espaciales.

---

# 7. Planificación general por hitos

Organizaría el desarrollo en quince hitos, con entregables verificables y criterios de aceptación.

| Hito | Denominación | Prioridad |
|---|---|---|
| H00 | Especificación científica y tecnológica | Crítica |
| H01 | Infraestructura y modelo de datos | Crítica |
| H02 | Decodificación RAW | Crítica |
| H03 | Procesamiento radiométrico | Crítica |
| H04 | Demosaicing de referencia | Crítica |
| H05 | Motor DCP inicial | Crítica |
| H06 | Integración del manifiesto de calibración | Crítica |
| H07 | Validación del revelador mínimo | Crítica |
| H08 | Demosaicing avanzado | Muy alta |
| H09 | Corrección óptica y ruido | Alta |
| H10 | Pixel-shift Fujifilm GFX | Muy alta |
| H11 | Optimización CPU/GPU y formato medio | Muy alta |
| H12 | Inventario y base de conocimiento | Transversal |
| H13 | Aplicación de escritorio | Alta |
| H14 | API, MCP y operación agéntica | Alta |
| H15 | Validación profesional y distribución | Final |

La prioridad inicial será completar H00–H07. Estos hitos producirán un revelador funcional capaz de aplicar nuestros perfiles de cámara y comenzar a evaluar experimentalmente la exactitud del sistema.

---

# 8. H00 — Especificación científica y tecnológica

Este hito debe establecer las reglas de ingeniería del proyecto.

## Objetivos

Definir formalmente los dominios matemáticos, los requisitos de procesamiento y las responsabilidades de cada módulo antes de comenzar la implementación.

| Tarea | Resultado |
|---|---|
| Definir el dominio RAW canónico | `raw_domain_specification.md` |
| Definir las modalidades de reconstrucción | `reconstruction_specification.md` |
| Definir los contratos de operadores | `operator_specification.md` |
| Definir la estrategia DCP | `dcp_processing_specification.md` |
| Definir la política de precisión numérica | `numerical_precision.md` |
| Definir la política de licencias | `software_license_policy.md` |
| Definir los criterios de validación | `validation_strategy.md` |
| Definir la arquitectura | `ARCHITECTURE.md` |
| Definir las instrucciones para agentes de desarrollo | `AGENTS.md` |

## Criterio de aceptación

La arquitectura deberá poder explicar inequívocamente qué significado tiene una imagen en cualquier punto del pipeline y qué transformaciones son compatibles con ella.

Este hito incluirá también la revisión del manifiesto de `camera-calibrations` que hemos especificado previamente, adaptándolo a las estructuras reales que produzca la aplicación.

---

# 9. H01 — Infraestructura del núcleo

## Objetivo

Construir la infraestructura de procesamiento antes de incorporar los algoritmos científicos.

| Componente | Implementación propuesta |
|---|---|
| Modelos de datos | Dataclasses y Pydantic para metadatos y contratos |
| Procesamiento matricial | NumPy |
| Operaciones científicas | SciPy |
| Registro de operadores | Registry propio |
| Configuración | JSON |
| Validación de esquemas | JSON Schema |
| Pruebas | pytest |
| Registro de ejecución | Logging estructurado |
| Hashes | SHA-256 |
| Gestión del proyecto | pyproject.toml |
| Calidad de código | Ruff y comprobación de tipos |

## Interfaz de operadores

Todos los operadores deberán implementar una interfaz común.

```python
class ProcessingOperator:

    operator_id: str
    version: str
    input_domain: str
    output_domain: str

    def validate(self, image, context):
        ...

    def execute(self, image, context):
        ...

    def describe(self):
        ...
```

Esta estructura es conceptual. El diseño definitivo podrá utilizar protocolos, clases abstractas o composición según resulte más adecuado.

## Criterio de aceptación

El motor deberá ser capaz de registrar, ejecutar y auditar un operador de prueba, rechazando automáticamente entradas cuyo dominio sea incompatible.

---

# 10. H02 — Motor de decodificación RAW

## Objetivo

Utilizar LibRaw/rawpy exclusivamente para extraer los datos originales y los metadatos necesarios.

La llamada a `raw.postprocess()` se reservará para pruebas comparativas, no para el pipeline científico principal.

## Funcionalidades

| ID | Funcionalidad |
|---|---|
| DEC-01 | Apertura de archivos RAW. |
| DEC-02 | Extracción CFA. |
| DEC-03 | Identificación del patrón Bayer. |
| DEC-04 | Identificación de R, G1, G2 y B. |
| DEC-05 | Extracción del nivel de negro. |
| DEC-06 | Extracción del nivel de saturación declarado. |
| DEC-07 | Identificación del área activa. |
| DEC-08 | Conservación de orientación y geometría. |
| DEC-09 | Extracción de metadatos de captura. |
| DEC-10 | Identificación de imágenes RGB no mosaicas. |
| DEC-11 | Identificación de archivos multiframe. |
| DEC-12 | Registro de las operaciones conocidas del decodificador. |

## Cámaras iniciales

Priorizaría los formatos NEF y RAF, utilizando nuestras cámaras Nikon y Fujifilm como equipos iniciales de desarrollo. Después incorporaría CR2, CR3, ARW, DNG, Hasselblad 3FR/FFF y Phase One IIQ.

La compatibilidad deberá registrarse por modelo de cámara, modalidad RAW y versión del decodificador, no exclusivamente por extensión de archivo.

## Dependencias

`rawpy` utiliza licencia MIT, mientras que LibRaw mantiene sus propias condiciones LGPL/CDDL. Las distribuciones oficiales de rawpy no incorporan los paquetes adicionales de demosaicing GPL. [GitHub](https://github.com/letmaik/rawpy?utm_source=chatgpt.com)

## Criterio de aceptación

Extracción reproducible de CFA y metadatos, comparación con herramientas independientes y verificación de que no se aplica accidentalmente una transformación de color, balance de blancos o procesamiento tonal.

Este hito deberá documentar también las correcciones que LibRaw pueda realizar internamente durante la decodificación de determinados formatos.

---

# 11. H03 — Motor radiométrico

## Objetivo

Transformar los datos extraídos del archivo RAW al dominio canónico utilizado por nuestro ecosistema.

| Operador | Función | Prioridad |
|---|---|---|
| `raw.linearize` | Linealización de codificación, cuando proceda | Crítica |
| `raw.subtract_black` | Sustracción del nivel de negro | Crítica |
| `raw.normalize` | Normalización de señal | Crítica |
| `raw.detect_saturation` | Identificación de muestras saturadas | Crítica |
| `raw.validity_mask` | Identificación de muestras válidas | Crítica |
| `raw.green_equilibration` | Tratamiento de G1/G2 | Alta |
| `raw.defective_pixels` | Enmascarado o corrección de píxeles defectuosos | Alta |
| `raw.flat_field` | Corrección de campo plano | Posterior |
| `raw.dark_frame` | Corrección mediante referencias oscuras | Posterior |

Una formulación inicial podría ser:

\[
C_p=\frac{L(DN_p)-B_p}{S_p}
\]

Donde \(S_p\) representa el factor de normalización definido por nuestro dominio canónico.

La decisión entre utilizar una escala común o una normalización específica por canal deberá proceder de la metodología real de `camera-calibrations`, no de una convención arbitraria.

## Productos auxiliares

El motor generará máscaras de saturación, valores negativos, muestras inválidas y correcciones aplicadas.

No se ejecutará clipping automático.

## Criterio de aceptación

Los datos producidos por el motor radiométrico deberán coincidir, dentro de tolerancias numéricas justificadas, con los valores empleados durante la caracterización cromática para un mismo archivo RAW.

Este será el primer punto de integración científica real entre nuestras aplicaciones.

---

# 12. H04 — Demosaicing de referencia

No comenzaría implementando todos los algoritmos seleccionados.

Los primeros deben permitir comprobar el funcionamiento del pipeline completo y establecer referencias matemáticas.

## Selección inicial

| Orden | Algoritmo | Procedencia | Finalidad |
|---:|---|---|---|
| 1 | Superpixel | Implementación propia | Referencia cromática sin interpolación convencional |
| 2 | Bilinear | Propia o Colour Demosaicing | Referencia matemática |
| 3 | Malvar–He–Cutler | Colour Demosaicing | Reconstrucción lineal |
| 4 | Menon DDFAPD | Colour Demosaicing | Reconstrucción adaptativa generalista |

Colour Demosaicing proporciona implementaciones de Bilinear, MHC y Menon bajo licencia BSD-3-Clause. [GitHub](https://github.com/colour-science/colour-demosaicing?utm_source=chatgpt.com)

## Organización

```text
reconstruction/demosaicing/
│
├── interface.py
├── registry.py
├── patterns.py
├── masks.py
├── boundaries.py
│
├── algorithms/
│   ├── superpixel.py
│   ├── bilinear.py
│   ├── malvar2004.py
│   └── menon2007.py
│
└── tests/
```

## Validación inicial

| Prueba | Finalidad |
|---|---|
| Campo constante RGB | Preservación de colores constantes |
| Impulso espacial | Caracterización del operador |
| Rampa tonal | Preservación de gradientes |
| Cambio de exposición | Homogeneidad radiométrica |
| Cambio de patrón Bayer | Coherencia entre orientaciones |
| Valores negativos | Estabilidad numérica |
| Valores superiores a uno | Ausencia de clipping inadvertido |
| Consistencia CFA | Preservación de muestras registradas |
| Bordes | Caracterización de artefactos |
| Procesamiento por bloques | Equivalencia espacial |

## Criterio de aceptación

Disponibilidad de cuatro modalidades de reconstrucción completamente funcionales, con contratos de entrada y salida, pruebas unitarias, documentación científica e identificación de su procedencia.

MHC constituirá nuestra primera referencia científica a resolución completa.

---

# 13. H05 — Motor de transformación DCP

Este hito debe tener una prioridad equivalente a la del demosaicing.

El verdadero objetivo del revelador no es simplemente obtener una imagen RGB a partir del mosaico, sino aplicar correctamente nuestras calibraciones.

## H05.1. Inspector de perfiles DCP

Antes de aplicar perfiles, desarrollaría un inspector capaz de identificar su contenido.

| Estructura | Función |
|---|---|
| `UniqueCameraModel` | Identificación de cámara compatible |
| `CalibrationIlluminant` | Condiciones de calibración |
| `ColorMatrix` | Caracterización XYZ hacia cámara de referencia |
| `ForwardMatrix` | Transformación hacia XYZ D50 |
| `CameraCalibration` | Ajustes de calibración cuando estén presentes en los metadatos correspondientes |
| `ProfileHueSatMap` | Correcciones cromáticas adicionales |
| `ProfileLookTable` | Transformaciones de apariencia |
| `ProfileToneCurve` | Representación tonal |
| `BaselineExposureOffset` | Compensación adicional de exposición |

El inspector deberá distinguir las etiquetas del perfil DCP de los metadatos del RAW/DNG necesarios para interpretarlo.

La referencia normativa de implementación será la especificación DNG de Adobe. [Adobe](https://www.adobe.com/support/downloads/dng/dng_sdk.html?utm_source=chatgpt.com)

## H05.2. Motor matricial

Implementación prioritaria de perfiles matriciales:

```text
Linear Camera RGB
        │
        ▼
Camera Calibration / Analog Balance
        │
        ▼
White Balance and DCP Transform
        │
        ▼
      XYZ D50
```

El orden y la combinación exactos deberán ajustarse a las rutas de transformación definidas por la especificación.

## H05.3. Perfiles avanzados

Posteriormente incorporaremos interpolación entre iluminantes, tablas HueSatMap, LookTable, curvas tonales y compensaciones de exposición.

## Modalidades de aplicación

| Modalidad | Comportamiento |
|---|---|
| `colorimetric` | Aplica las estructuras autorizadas de caracterización cromática. |
| `dcp_specification` | Ejecuta todas las estructuras soportadas conforme a la especificación. |
| `matrix_only` | Aísla la transformación matricial para investigación. |
| `experimental` | Permite estudiar individualmente las estructuras del perfil. |

La modalidad `colorimetric` será la predeterminada para nuestro revelador científico.

## Criterio de aceptación

Reproducción de los vectores de prueba generados por `camera-calibrations`, con identificación de cualquier estructura DCP no soportada.

No se considerará que un perfil se ha aplicado correctamente si alguna estructura relevante se ha ignorado silenciosamente.

---

# 14. H06 — Integración del manifiesto de calibración

## Objetivo

Utilizar el JSON generado por `camera-calibrations` como contrato de interoperabilidad científica.

```text
camera-calibrations
        │
        ├── calibration.dcp
        │
        └── calibration.json
                  │
                  ▼
           scientific-raw
                  │
                  ▼
        Compatibility Validator
```

## Bloques de información

| Bloque del manifiesto | Utilización |
|---|---|
| Identificación de cámara | Comprobar compatibilidad |
| Condiciones de adquisición | Determinar aplicabilidad |
| Dominio RAW | Reproducir la normalización |
| Nivel de negro | Verificar convenciones y correcciones |
| Linealización | Evitar duplicidades |
| Estadísticas CFA | Validar la reconstrucción |
| G1/G2 | Diagnosticar discrepancias |
| Balance de blancos | Estimar o reproducir el blanco |
| Normalización de exposición | Ajustar intensidad cuando proceda |
| Respuesta tonal | Evaluar correcciones necesarias |
| Modelo de ruido | Configurar algoritmos compatibles |
| Mediciones por parche | Verificar transferencia de calibración |
| Validación cromática | Establecer resultados de referencia |
| Vectores de prueba | Comprobar la equivalencia matemática |
| Provenance | Identificar versiones y procedimientos |

## Sistema de compatibilidad

Cada parámetro tendrá un estado de aplicación.

| Estado | Significado |
|---|---|
| `compatible` | Puede aplicarse bajo las condiciones actuales. |
| `conditional` | Requiere comprobar determinadas condiciones. |
| `incompatible` | No puede aplicarse. |
| `unverified` | No existen evidencias suficientes. |
| `already_applied` | La operación ya ha sido incorporada. |
| `diagnostic_only` | Información que no constituye una corrección. |
| `unavailable` | Parámetro no proporcionado. |

Este sistema impedirá, por ejemplo, utilizar automáticamente la compensación de exposición calculada para una sesión diferente o sustraer por segunda vez el nivel de negro.

## Criterio de aceptación

El revelador podrá consumir tanto perfiles DCP independientes como perfiles acompañados de nuestro manifiesto, proporcionando un nivel superior de control cuando disponga de este último.

---

# 15. H07 — Primer revelador científico funcional

Este será el primer gran entregable del proyecto.

## Scientific RAW Core v0.1

```text
RAW
 │
 ▼
LibRaw/rawpy
 │
 ▼
Radiometric processing
 │
 ▼
Superpixel / Bilinear / MHC / Menon
 │
 ▼
Linear Camera RGB
 │
 ▼
DCP + Calibration Manifest
 │
 ▼
XYZ / Working RGB
 │
 ▼
Exposure normalization
 │
 ▼
Scientific TIFF
```

## Funcionalidades disponibles

| Funcionalidad | Estado esperado |
|---|---|
| Apertura NEF y RAF | Operativa |
| Extracción CFA | Operativa |
| Corrección radiométrica | Operativa |
| Cuatro modalidades de demosaicing | Operativas |
| Balance de blancos explícito | Operativo |
| DCP matricial | Operativo |
| Manifiesto JSON | Operativo |
| Normalización de exposición | Operativa |
| Corrección tonal básica | Operativa |
| TIFF lineal | Operativo |
| Registro de operaciones | Operativo |
| Validación mediante cartas | Operativa |
| Interfaz CLI | Operativa |

La primera interfaz debe ser una CLI, no una interfaz gráfica.

Por ejemplo:

```bash
scientific-raw inspect image.NEF
```

```bash
scientific-raw develop image.NEF \
    --demosaicing malvar2004 \
    --profile camera.dcp \
    --manifest camera.calibration.json \
    --output image.tiff \
    --report processing.json
```

```bash
scientific-raw validate image.NEF \
    --profile camera.dcp \
    --manifest camera.calibration.json
```

Estas llamadas representan la futura interfaz, no comandos actualmente implementados.

## Criterio de aceptación

Capacidad de revelar imágenes reales utilizando nuestros perfiles DCP y comprobar cuantitativamente la reproducción de sus referencias cromáticas.

A partir de este punto comenzará la investigación comparativa de algoritmos.

---

# 16. H08 — Motor avanzado de demosaicing

Una vez validado el revelador mínimo, incorporaría el resto de los algoritmos seleccionados.

## Orden de implementación

| Orden | Algoritmo | Estrategia | Justificación |
|---:|---|---|---|
| 1 | MLRI | Adaptación de IPOL | Calidad avanzada con coste moderado |
| 2 | DLMMSE | Implementación independiente | Robustez estadística |
| 3 | ARI | Adaptación de IPOL | Candidato de máxima fidelidad |
| 4 | DCB | Auditoría y adaptación de código | Detalle fino |
| 5 | AHD | Implementación compatible | Referencia histórica |
| 6 | VNG4 | Investigación e implementación | Particularidades de sensores |

MLRI y ARI cuentan con implementaciones de referencia en el trabajo de Jin et al. (2021), cuyo software está publicado bajo licencia BSD-2-Clause. [ipol.im](https://www.ipol.im/pub/art/2021/358/?utm_source=chatgpt.com)

DCB dispone de componentes de código con licencia de tipo BSD identificados en el inventario de LibRaw, aunque será necesario auditar su procedencia y dependencias concretas antes de incorporarlos. [GitHub](https://github.com/LibRaw/LibRaw/blob/master/COPYRIGHT?utm_source=chatgpt.com)

## Catálogo objetivo

| Algoritmo | Función dentro del revelador |
|---|---|
| Superpixel | Medición cromática conservadora |
| Bilinear | Referencia y previsualización |
| MHC | Referencia científica lineal |
| DDFAPD | Reconstrucción general |
| MLRI | Reconstrucción avanzada |
| DLMMSE | Robustez frente al ruido |
| ARI | Reconstrucción adaptativa avanzada |
| DCB | Detalle fino |
| AHD | Referencia de compatibilidad |
| VNG4 | Reconstrucción especializada |

AMaZE y RCD permanecerán inicialmente como referencias externas de benchmarking.

## Criterio de aceptación

Cada algoritmo deberá tener una ventaja funcional o científica identificable frente a las alternativas.

No es necesario incorporar a producción todos los métodos implementados experimentalmente.

---

# 17. H09 — Correcciones ópticas y modelización del ruido

## H09.1. Aberraciones cromáticas

Priorizaría las correcciones de aberración cromática lateral basadas en parámetros previamente caracterizados.

| Operador | Prioridad |
|---|---|
| Desplazamiento intercanal | Alta |
| Modelo radial por canal | Alta |
| Corrección directamente sobre CFA | Alta |
| Corrección posterior a demosaicing | Alta |
| Estimación automática de aberración | Media |
| Corrección de aberración longitudinal | Investigación |

La documentación científica de Petersson et al. que tenemos incorporada al proyecto será una referencia fundamental para la corrección sobre CFA.

## H09.2. Ruido

Diferenciaría explícitamente modelización y reducción de ruido.

```text
noise/
├── statistics.py
├── poisson_gaussian.py
├── covariance.py
├── propagation.py
├── estimation.py
└── denoising/
```

| Funcionalidad | Prioridad |
|---|---|
| Estadísticas de ruido | Alta |
| Lectura del modelo proporcionado por el manifiesto | Alta |
| Modelo Poisson-Gaussiano | Alta |
| Propagación de covarianzas | Alta |
| Reducción de ruido CFA | Media |
| Reducción de ruido RGB | Media |
| Reducción de ruido conjunta con demosaicing | Experimental |
| Mapas de incertidumbre | Experimental |

La reducción de ruido estará desactivada por defecto en el modo científico.

## Criterio de aceptación

Toda corrección deberá poder evaluarse independientemente, conservando el acceso al estado anterior y posterior de la imagen.

---

# 18. H10 — Reconstrucción Pixel-Shift Fujifilm GFX

Considero que debemos dar una prioridad elevada a este hito, dado que disponemos de una cámara Fujifilm GFX y podemos generar nuestros propios datos experimentales.

No obstante, los modos exactos dependen del modelo. La GFX100 original dispone de secuencias de 16 capturas, mientras que la GFX100 II documenta modalidades de 4 y 16 capturas. [fujifilm-dsc.com](https://fujifilm-dsc.com/en/manual/gfx100ii//taking_photo/pixel-shift/?utm_source=chatgpt.com)

## H10.1. Lectura de DNG combinados

Como primera etapa, estudiaríamos los archivos DNG generados mediante Fujifilm Pixel Shift Combiner.

El software oficial permite combinar las capturas RAW y producir un DNG de alta resolución. [Fujifilm X](https://www.fujifilm-x.com/global/products/software/pixel-shift-combiner/?utm_source=chatgpt.com)

Nuestro motor deberá identificar si sus datos corresponden a RGB lineal de cámara y si son compatibles con nuestros perfiles, sin realizar un segundo demosaicing.

## H10.2. Motor genérico multiframe

```text
reconstruction/multiframe/
│
├── sequence.py
├── sequence_detector.py
├── sequence_validator.py
├── registration.py
├── photometric_alignment.py
├── sample_accumulator.py
├── coverage_maps.py
└── motion_detection.py
```

## H10.3. Reconstrucción de cuatro fases cromáticas

Implementación de un motor de acumulación directa de muestras con desplazamientos conocidos.

El objetivo será obtener RGB completo a resolución nativa siempre que el protocolo de adquisición lo permita.

## H10.4. Reconstrucción Fujifilm de 16 capturas

Implementación de los protocolos correspondientes a desplazamientos enteros y fraccionarios.

| Funcionalidad | Resultado |
|---|---|
| Identificación de secuencias RAF | Agrupación automática |
| Verificación de metadatos | Validación de integridad |
| Reconstrucción de desplazamientos nominales | Primera fusión |
| Registro espacial | Verificación de posicionamiento |
| Estabilidad fotométrica | Detección de variaciones entre capturas |
| Acumulación de muestras | RGB reconstruido |
| Mapas de cobertura | Identificación de muestras disponibles |
| Detección de movimiento | Identificación de regiones problemáticas |
| Superresolución | Reconstrucción sobre rejilla de mayor densidad |

## H10.5. Modos operativos

| Modo | Comportamiento |
|---|---|
| `full_color` | RGB completo a resolución nativa cuando sea posible. |
| `high_resolution` | Reconstrucción de mayor densidad espacial. |
| `strict_scientific` | Rechazo de secuencias incompatibles. |
| `masked_scientific` | Reconstrucción con mapas de fiabilidad. |
| `hybrid` | Demosaicing localizado en regiones no reconstruibles. |

Inicialmente, no utilizaría el modo híbrido como opción automática.

## H10.6. Laboratorio de validación

La tecnología pixel-shift tendrá una segunda función: construir referencias experimentales para evaluar los algoritmos de demosaicing.

```text
Escena estática
       │
       ├── RAW individual → Demosaicing
       │
       └── RAW multiframe → Pixel-shift
                              │
                              ▼
                       RGB de referencia
                              │
                              ▼
                       Comparación objetiva
```

Esto permitirá evaluar el error de reconstrucción sobre materiales reales, reduciendo nuestra dependencia de imágenes sRGB remosaicadas artificialmente.

## Criterio de aceptación

Reconstrucción independiente de secuencias de nuestra Fujifilm GFX, comparación con el software oficial y validación de la transferencia del DCP al resultado multiframe.

La disponibilidad de muestras RGB mediante pixel-shift no se interpretará como una referencia libre de error: también deberán evaluarse el ruido, el registro y las limitaciones ópticas.

---

# 19. H11 — Optimización y soporte de formato medio

La aplicación debe diseñarse desde el principio para manejar imágenes grandes, aunque las optimizaciones se implementen progresivamente.

## Estrategia tecnológica

| Tecnología | Función |
|---|---|
| NumPy | Implementación matemática de referencia |
| SciPy | Operaciones científicas |
| Numba | Optimización CPU |
| CuPy | Aceleración GPU |
| C++ | Optimización selectiva de operadores |
| NumPy memmap | Buffers de gran tamaño |
| Zarr | Almacenamiento intermedio por bloques |
| tifffile | Exportación TIFF y BigTIFF |

## Gestión de memoria

Una imagen reconstruida de 400 MP en RGB Float32 ocupa aproximadamente 4,8 GB por sí sola. Un algoritmo con varios acumuladores y buffers temporales puede superar fácilmente los recursos de una GPU convencional.

Por ello, implementaría:

```text
execution/
├── memory_budget.py
├── tile_scheduler.py
├── halo_manager.py
├── buffer_pool.py
├── cpu_executor.py
├── gpu_executor.py
├── cancellation.py
└── resource_monitor.py
```

## Requisitos

| Requisito | Finalidad |
|---|---|
| Presupuesto máximo de RAM | Evitar agotamiento de memoria |
| Presupuesto máximo de VRAM | Garantizar estabilidad GPU |
| Procesamiento por bloques | Escalabilidad |
| Gestión de halo | Evitar discontinuidades |
| Reutilización de buffers | Reducir consumo |
| Cancelación de procesos | Seguridad operativa |
| Fallback CPU | Independencia de CUDA |
| Medición de rendimiento | Benchmark reproducible |

Los algoritmos globales o iterativos requerirán estrategias específicas. No debemos asumir que todos los operadores pueden dividirse en bloques arbitrariamente.

## Criterio de aceptación

| Escenario | Objetivo |
|---|---|
| RAW DSLR 24 MP | Procesamiento estable |
| RAW 45–60 MP | Procesamiento estable |
| RAW GFX 100 MP | Procesamiento estable |
| RAW formato medio 150 MP | Procesamiento dentro de un presupuesto configurable |
| Pixel-shift 400 MP | Procesamiento con memoria acotada |
| Equipo sin GPU NVIDIA | Procesamiento mediante CPU |

---

# 20. H12 — Inventario científico de algoritmos

Este hito es transversal. No debería comenzar después del desarrollo de los algoritmos, sino desde H01.

La incorporación de cualquier operador al proyecto deberá ir acompañada de su correspondiente registro.

## 20.1. Inventario documental

```text
inventory/
│
├── algorithms/
│   ├── reconstruction.malvar2004.yaml
│   ├── reconstruction.menon2007.yaml
│   ├── reconstruction.mlri.yaml
│   ├── reconstruction.ari.yaml
│   └── reconstruction.pixel_shift.yaml
│
├── operators/
│   ├── radiometry.subtract_black.yaml
│   ├── color.dcp_forward_matrix.yaml
│   ├── color.white_balance.yaml
│   └── tone.exposure_gain.yaml
│
├── sources/
├── dependencies/
└── camera_protocols/
```

## 20.2. Ejemplo de registro

```yaml
schema_version: "1.0"

algorithm_id: reconstruction.malvar2004
name: Malvar-He-Cutler Demosaicing
category: demosaicing
family: linear_interpolation
version: "1.0.0"

scientific_reference:
  authors:
    - Henrique S. Malvar
    - Li-wei He
    - Ross Cutler
  year: 2004
  title: High-quality linear interpolation for demosaicing
  doi: "10.1109/ICASSP.2004.1326587"

implementation:
  origin: colour-demosaicing
  license: BSD-3-Clause
  upstream_repository: colour-science/colour-demosaicing
  upstream_commit: null
  modified: false

domains:
  input: NORMALIZED_LINEAR_CFA
  output: LINEAR_CAMERA_RGB

properties:
  linear_operator: true
  adaptive: false
  iterative: false
  deterministic: true
  spatially_local: true

constraints:
  supported_patterns:
    - RGGB
    - BGGR
    - GBRG
    - GRBG

  requires_positive_values: false

processing:
  clipping: false
  resolution_scale: 1

backends:
  cpu: true
  gpu: false

validation:
  mathematical_status: pending
  radiometric_status: pending
  colorimetric_status: pending
  spatial_status: pending

knowledge:
  intended_applications: []
  known_limitations: []
  supporting_evidence: []
```

## 20.3. Información que debe contener cada registro

| Categoría | Contenido |
|---|---|
| Identificación | ID estable, nombre, versión |
| Bibliografía | Autores, publicaciones, DOI |
| Formulación matemática | Descripción y ecuaciones |
| Implementación | Procedencia y modificaciones |
| Licencias | Código, pesos y datos cuando proceda |
| Parámetros | Nombre, unidades, valores y restricciones |
| Dominios | Entradas y salidas compatibles |
| Propiedades | Linealidad, adaptabilidad, iteraciones |
| Requisitos | Patrones CFA y condiciones radiométricas |
| Limitaciones | Escenarios problemáticos |
| Rendimiento | Tiempo, RAM, VRAM |
| Validación | Pruebas y resultados experimentales |
| Aplicabilidad | Tipos de imágenes y condiciones |
| Evidencias | Referencias a estudios y benchmarks |

Estos archivos YAML actuarán como fuente estructurada para generar documentación científica y alimentar posteriormente la base de conocimiento.

## 20.4. Integración con la base de conocimiento

```text
Algorithm Inventory
        │
        ├── Bibliografía
        ├── Formulaciones
        ├── Implementaciones
        ├── Restricciones
        └── Evidencias experimentales
                    │
                    ▼
            Knowledge Extraction
                    │
                    ▼
           PostgreSQL + pgvector
                    │
                    ▼
                API / MCP
                    │
                    ▼
               Agent Engine
```

El inventario será la fuente de verdad respecto a las funcionalidades implementadas.

La base de conocimiento ampliará esa información mediante bibliografía, relaciones científicas, hipótesis y evidencias.

No delegaría en un LLM la generación de afirmaciones sobre la calidad de un algoritmo sin vincularlas a resultados publicados o experimentales.

---

# 21. Motor de validación científica

Aunque figure como un módulo independiente, deberá desarrollarse paralelamente a todos los hitos.

## 21.1. Niveles de validación

| Nivel | Finalidad |
|---|---|
| V1 — Unitario | Verificar operaciones elementales. |
| V2 — Numérico | Comparar resultados con referencias matemáticas. |
| V3 — Radiométrico | Verificar la preservación de señal y respuesta tonal. |
| V4 — Colorimétrico | Evaluar la exactitud del perfil aplicado. |
| V5 — Espacial | Evaluar resolución y artefactos. |
| V6 — Compatibilidad | Verificar diferentes cámaras y modalidades RAW. |
| V7 — Rendimiento | Medir escalabilidad y recursos. |
| V8 — Reproducibilidad | Verificar estabilidad de resultados. |

## 21.2. Métricas prioritarias

| Área | Métrica |
|---|---|
| Colorimetría | ΔE00 medio |
| Colorimetría | ΔE00 P95 |
| Colorimetría | ΔE00 máximo |
| Colorimetría | ΔE00 espacial |
| Radiometría | Sesgo por canal |
| Radiometría | Error de respuesta tonal |
| Radiometría | Error de homogeneidad respecto a exposición |
| Reconstrucción | Consistencia de muestras CFA |
| Resolución | MTF50 |
| Resolución | MTF10 |
| Resolución cromática | MTF por canal |
| Artefactos | Falsos colores |
| Artefactos | Aliasing y muaré |
| Artefactos | Overshoot y undershoot |
| Ruido | SNR |
| Ruido | NPS |
| Rendimiento | Megapíxeles por segundo |
| Rendimiento | RAM y VRAM máximas |

## 21.3. Conjuntos de datos

| Dataset | Finalidad |
|---|---|
| CFA sintética constante | Validación matemática |
| ColorChecker sintética | Preservación cromática |
| Escalas densitométricas | Respuesta tonal |
| Slanted-edge | MTF |
| Siemens star | Resolución y aliasing |
| Patrones sinusoidales | Respuesta frecuencial |
| Bordes isoluminantes | Reconstrucción cromática |
| Kodak/McMaster | Comparación con bibliografía |
| PixelShift200 | Referencias RAW multiframe |
| Fujifilm GFX propio | Validación real |
| Materiales patrimoniales | Aplicabilidad profesional |
| RAW multiformato | Compatibilidad del decodificador |

El laboratorio deberá distinguir las imágenes utilizadas para desarrollar u optimizar los algoritmos de las imágenes utilizadas para su validación independiente.

---

# 22. Motor de trazabilidad y recetas

La aplicación deberá permitir reproducir un revelado sin depender de un estado interno de la interfaz gráfica.

Cada procesamiento generará una receta y un informe.

```json
{
  "recipe_version": "1.0",
  "input": "image.RAF",
  "calibration": {
    "dcp": "camera.dcp",
    "manifest": "camera.calibration.json"
  },
  "operations": [
    {
      "operator": "raw.decode"
    },
    {
      "operator": "radiometry.subtract_black"
    },
    {
      "operator": "radiometry.normalize"
    },
    {
      "operator": "reconstruction.malvar2004"
    },
    {
      "operator": "color.dcp_transform",
      "mode": "colorimetric"
    },
    {
      "operator": "tone.exposure_gain",
      "source": "verified_manifest"
    },
    {
      "operator": "export.tiff"
    }
  ]
}
```

Cada operación deberá registrar sus parámetros efectivos, versión, backend, tiempo de ejecución, dominio de entrada y salida, advertencias y estado de validación.

Además, el informe deberá identificar mediante hashes los archivos RAW, el DCP, el manifiesto y la receta.

Esto será fundamental tanto para la reproducción científica como para la operación mediante agentes.

---

# 23. H13 — Aplicación de escritorio

La interfaz gráfica comenzará cuando el núcleo sea suficientemente estable.

Utilizaría PySide6 como tecnología inicial, manteniendo toda la lógica científica fuera de la interfaz.

## Módulos funcionales

| Módulo | Funcionalidad |
|---|---|
| RAW Inspector | Inspección del archivo y metadatos |
| CFA Inspector | Visualización de muestras y planos cromáticos |
| Pipeline Editor | Configuración del revelado |
| Calibration Manager | Gestión de DCP y manifiestos |
| Demosaicing Lab | Comparación de algoritmos |
| Pixel-Shift Workspace | Gestión de secuencias multiframe |
| Color Inspector | Visualización de transformaciones |
| Tone Inspector | Respuesta tonal y normalización |
| Image Comparison | Comparación de resultados |
| Processing History | Trazabilidad |
| Scientific Report | Evidencias y métricas |
| Batch Processing | Revelado masivo |

## Diferencia respecto a un revelador convencional

La interfaz debería estar más próxima a una herramienta de instrumentación científica que a una aplicación de edición estética.

No priorizaría controles de claridad, textura, intensidad, estilos fotográficos o ajustes creativos.

La interfaz debería mostrar qué operación se está aplicando, sobre qué dominio, con qué parámetros y qué implicaciones tiene.

---

# 24. H14 — API, MCP y operación mediante agentes

La infraestructura agéntica utilizará directamente los servicios del motor.

```text
          AGENT
            │
            ▼
           MCP
            │
            ▼
       Service Layer
            │
            ▼
     Processing Engine
            │
            ▼
  Deterministic Operators
```

## Herramientas MCP propuestas

| Herramienta | Función |
|---|---|
| `inspect_raw` | Analizar un archivo RAW |
| `inspect_cfa` | Consultar las características CFA |
| `list_algorithms` | Consultar el catálogo disponible |
| `describe_algorithm` | Consultar propiedades y restricciones |
| `inspect_dcp` | Analizar estructuras de un perfil |
| `validate_calibration` | Verificar el manifiesto |
| `create_recipe` | Construir una receta |
| `validate_recipe` | Verificar compatibilidad matemática |
| `develop_raw` | Ejecutar revelado |
| `compare_demosaicing` | Comparar reconstrucciones |
| `inspect_pixel_shift` | Verificar una secuencia |
| `reconstruct_pixel_shift` | Ejecutar reconstrucción |
| `get_processing_report` | Obtener trazabilidad |
| `get_validation_results` | Consultar métricas |

El agente podrá consultar adicionalmente la base de conocimiento para justificar la selección de los procedimientos.

El motor no deberá permitir que una respuesta del LLM genere directamente código arbitrario o modifique las estructuras internas sin pasar por operadores autorizados.

---

# 25. H15 — Validación profesional y distribución

Este último hito consolidará el proyecto como producto comercial.

| Área | Requisito |
|---|---|
| Compatibilidad | Matriz de cámaras y formatos verificados |
| Estabilidad | Procesamiento de grandes lotes |
| Exactitud | Resultados cromáticos contrastados |
| Rendimiento | Benchmarks por tipo de hardware |
| Reproducibilidad | Recetas e informes completos |
| Licencias | Auditoría de dependencias |
| Seguridad | Tratamiento robusto de archivos y manifiestos |
| Distribución | Instaladores y ejecutables |
| Documentación | Manual técnico y científico |
| Operación agéntica | API y MCP documentados |

La denominación de revelador científico no deberá basarse exclusivamente en sus funcionalidades, sino en las evidencias de validación que seamos capaces de aportar.

---

# 26. Dependencias tecnológicas previstas

| Tecnología | Responsabilidad | Incorporación |
|---|---|---|
| rawpy / LibRaw | Decodificación | Inicial |
| NumPy | Procesamiento matricial | Inicial |
| SciPy | Operaciones científicas | Inicial |
| Colour Science | Colorimetría | Inicial |
| Colour Demosaicing | Demosaicing | Inicial |
| Pydantic | Modelos y validación | Inicial |
| jsonschema | Contratos de interoperabilidad | Inicial |
| pytest | Validación | Inicial |
| tifffile | Exportación | Inicial |
| ExifTool | Metadatos complementarios | Inicial |
| IPOL RI | Demosaicing avanzado | H08 |
| Little CMS | Gestión ICC | H05 o posterior |
| Numba | Optimización CPU | H11 |
| CuPy | Optimización GPU | H11 |
| Zarr | Procesamiento de grandes imágenes | H11 |
| PySide6 | Interfaz de escritorio | H13 |
| FastMCP u otra infraestructura MCP | Operación agéntica | H14 |

Todas las versiones deberán fijarse y registrarse en un inventario de dependencias. La auditoría de licencias deberá formar parte de los criterios de incorporación de cualquier código externo.

---

# 27. Versiones previstas del producto

| Versión | Hitos principales | Resultado |
|---|---|---|
| v0.1 — Scientific Core | H00–H07 | Revelador RAW científico funcional mediante CLI |
| v0.2 — Advanced Reconstruction | H08 | Catálogo avanzado de demosaicing |
| v0.3 — Scientific Corrections | H09 | Correcciones ópticas y tratamiento del ruido |
| v0.4 — Multi-Shot Imaging | H10 | Reconstrucción Pixel-Shift |
| v0.5 — High Resolution | H11 | Optimización y soporte de formato medio |
| v0.6 — Scientific Knowledge | H12 | Inventario consolidado y conexión al conocimiento |
| v0.7 — Desktop | H13 | Aplicación gráfica |
| v0.8 — Agentic RAW | H14 | API y MCP |
| v1.0 — Professional | H15 | Producto profesional validado |

Estas versiones representan hitos funcionales, no estimaciones temporales.

El inventario, las pruebas, la documentación y la trazabilidad deberán estar presentes desde v0.1, aunque su infraestructura se complete progresivamente.

---

# 28. Diagrama de dependencias entre hitos

```text
H00  Especificación
  │
H01  Infraestructura
  │
H02  Decodificación RAW
  │
H03  Radiometría
  │
  ├──────────────────────────┐
  ▼                          ▼
H04 Demosaicing           H05 Motor DCP
  │                          │
  └─────────────┬────────────┘
                ▼
H06  Calibration Manifest
                │
                ▼
H07  Scientific Core v0.1
                │
      ┌─────────┼───────────┐
      ▼         ▼           ▼
    H08       H09          H10
 Demosaicing  Optics     Pixel-shift
 avanzado     Noise
      │         │           │
      └─────────┼───────────┘
                ▼
H11  Optimización y escalabilidad
                │
                ▼
H13  Desktop
                │
                ▼
H14  Agentic API / MCP
                │
                ▼
H15  Professional Release


TRANSVERSAL DESDE H01:

H12  Algorithm Inventory
     Scientific Documentation
     Validation
     Provenance
     License Auditing
     Knowledge Base Integration
```

---

# 29. Primer bloque de desarrollo para Codex

Para comenzar el proyecto sin dispersar los esfuerzos, reduciría todo el desarrollo inicial a doce tareas concretas.

| Tarea | Entregable |
|---|---|
| DEV-001 | Crear repositorio y estructura modular. |
| DEV-002 | Redactar las especificaciones arquitectónicas. |
| DEV-003 | Implementar los modelos de datos y dominios. |
| DEV-004 | Implementar el registro de operadores. |
| DEV-005 | Implementar el adaptador rawpy. |
| DEV-006 | Implementar el inspector RAW y extracción CFA. |
| DEV-007 | Implementar sustracción de negro y normalización. |
| DEV-008 | Implementar Superpixel y Bilinear. |
| DEV-009 | Integrar MHC y Menon. |
| DEV-010 | Implementar inspector y motor matricial DCP. |
| DEV-011 | Integrar el manifiesto de `camera-calibrations`. |
| DEV-012 | Ejecutar las primeras pruebas colorimétricas y radiométricas. |

El resultado esperado será el siguiente procedimiento completamente operativo:

```text
Nikon NEF / Fujifilm RAF
           │
           ▼
       Extraer CFA
           │
           ▼
 Reproducir dominio RAW
 de camera-calibrations
           │
           ▼
     MHC o Menon
           │
           ▼
   Aplicar nuestro DCP
           │
           ▼
 Normalización radiométrica
           │
           ▼
       TIFF lineal
           │
           ▼
      Validar ImageQA
```

Una vez alcanzado este resultado tendremos una plataforma funcional sobre la que realizar experimentos científicos sin esperar al desarrollo del resto de la aplicación.

---

# 30. Decisión estratégica final

Considero que deberíamos priorizar tres líneas de desarrollo sobre todas las demás.

| Prioridad | Línea | Justificación |
|---:|---|---|
| 1 | Coherencia entre caracterización y revelado | Constituye la base de nuestra exactitud colorimétrica. |
| 2 | Reconstrucción espacial mediante algoritmos contrastados | Permite maximizar la fidelidad de detalle y color. |
| 3 | Pixel-shift Fujifilm GFX | Proporciona una modalidad de producción y un instrumento experimental de validación. |

No dedicaría inicialmente recursos a implementar AMaZE, redes neuronales, reconstrucción de altas luces, reducción avanzada de ruido o una interfaz gráfica sofisticada.

El primer producto que necesitamos es un motor capaz de recibir un RAW, reconstruirlo sin modificaciones ocultas, aplicar correctamente nuestro perfil DCP, utilizar el manifiesto de calibración y demostrar cuantitativamente la calidad del resultado.

A partir de ese núcleo, cada ampliación podrá justificarse mediante evidencias.

Las decisiones arquitectónicas, los identificadores de módulos y la secuencia de versiones de esta planificación son propuestas de ingeniería. Queda pendiente auditar el código existente de `camera-calibrations`, verificar el modelo concreto de nuestra Fujifilm GFX y realizar los primeros benchmarks sobre archivos reales.

La orientación general del proyecto podría sintetizarse como un *Scientific RAW Processing and Reconstruction Engine*: una infraestructura modular de reconstrucción de imagen, gestión del color y procesamiento radiométrico, diseñada para aplicaciones metrológicas y operable mediante agentes de inteligencia artificial.