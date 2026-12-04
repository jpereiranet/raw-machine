# Inventario científico de algoritmos y operadores

ID: SR-SPEC-INV | v0.1.0 | Transversal H01–H15. Objetivo: una fuente estructurada de conocimiento sobre el código real, apta para documentación y posterior importación a PostgreSQL/pgvector, sin depender de un LLM para afirmar capacidades.

INV-001: cada operador y variante de algoritmo debe tener un ID estable, versión y ficha YAML validada. Separar método científico (concepto), implementación (software/commit y modificaciones), backend y evidencia. Un método puede tener varias implementaciones con distinta licencia y comportamiento. Un operador elemental (sustracción de negro, ganancia, conversión) también se inventaría. `planned`, `implemented`, `numerically_verified`, `scientifically_validated`, `production_approved`, `deprecated` son estados distintos; `planned` no debe aparecer como ejecutable en el registro runtime.

## 1. Campos mínimos

```yaml
schema_version: '0.1.0'
algorithm_id: reconstruction.malvar2004
method_id: demosaicing.mhc
implementation_version: '0.1.0'
status: planned
category: reconstruction
family: linear_multichannel_interpolation
sources:
  - source_id: malvar_2004
    role: mathematical_basis
    doi: '10.1109/ICASSP.2004.1326587'
implementation:
  origin: colour-demosaicing
  upstream: https://github.com/colour-science/colour-demosaicing
  license_spdx: BSD-3-Clause
  commit: null
  audit_status: pending
  modifications: []
contracts:
  input_domain: NORMALIZED_LINEAR_CFA
  output_domain: LINEAR_CAMERA_RGB
  layouts: [BAYER]
  patterns: [RGGB, BGGR, GRBG, GBRG]
  linear_operator: true
  deterministic: true
  internal_clipping: false
  sample_preservation: pending_validation
  halo_native_px: 2
parameters: []
backends:
  - id: numpy_reference
    status: planned
validation:
  requirement_ids: [REC-012, REC-T01, REC-T02]
  evidence_ids: []
claims:
  - statement: 'Candidato a referencia lineal a resolución completa'
    kind: design_hypothesis
    evidence_ids: []
limitations:
  - 'Respuesta espacial dependiente de fase CFA; validar bordes y máscaras'
```

Ejemplo de ficha planificada; no afirma que exista el código. Los campos booleanos sobre la formulación requieren confirmación de la variante concreta. Halo 2 para MHC interior; no prueba equivalencia de bordes.

INV-002: parámetros incluyen unidades, dominio, tipo, restricciones, valor predeterminado y procedencia científica; regularización y escalado son explícitos. Incluir reglas de máscaras, posición en pipeline, compatibilidad de WB y DCP, clipping, tratamiento de negativos, saturación, condiciones de validez y limitaciones. Para pixel-shift vincular protocolos de cámara y evidencia de desplazamientos. Para DCP vincular versión de especificación y tags soportadas. Registrar tanto referencia científica como software utilizado (SPDX y commit, hash, avisos legales y estado de auditoría).

INV-003: separar fuente bibliográfica, afirmación, hipótesis, evidencia y recomendación. Una recomendación debe vincularse a cámara/modo/escena, versión, dominio, métrica, incertidumbre y limitaciones. No convertir afirmaciones de publicaciones en evidencia de nuestro software. Resultados contradictorios se conservan; no deducir ranking universal. Licencia de artículo, código, dataset y pesos se registran independientemente. No redistribuir PDFs del proyecto sin autorización.

## 2. Organización e integración

`inventory/algorithms/`, `inventory/operators/`, `inventory/camera_protocols/`, `inventory/dependencies/`, `inventory/sources/`, `inventory/evidence/`; esquemas en `schemas/`. Documentación generada a partir de fichas e informes de validación, con Markdown legible y referencias DOI/URL. Importador futuro a PostgreSQL: entidades methods, implementations, operators, parameters, sources, evidence, compatibility, claims, relations. Claves estables y upsert versionado; no reemplazar evidencia anterior sin conservar su versión. Índice vectorial complementa, no sustituye, filtros estructurados de dominio, estado, versión y licencia.

INV-004: CI valida esquema, IDs, referencias, coherencia con registro runtime, requisitos y tests. Un PR de algoritmo exige ficha, origen/licencia, test, documentación y resultado de auditoría; código de referencia experimental separado del núcleo de distribución. Para una recomendación agéntica, devolver IDs de evidencia y condiciones junto a método y parámetros. Si no existe evidencia suficiente, responder `unverified` y proponer ensayo, no selección ficticia.

Referencias iniciales: inventario de [reconstrucción](reconstruction_specification.md), IPOL https://www.ipol.im/pub/art/2021/358/ ; Colour Demosaicing https://github.com/colour-science/colour-demosaicing ; rawpy https://github.com/letmaik/rawpy ; LibRaw COPYRIGHT https://github.com/LibRaw/LibRaw/blob/master/COPYRIGHT . La política jurídica detallada se desarrollará en `software_license_policy.md`; hasta entonces no introducir código GPL/NC/sin licencia en el núcleo propietario, ni asumir que LGPL/CDDL carecen de obligaciones de distribución.
