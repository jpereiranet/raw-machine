# ADR-002: Resolución de perfiles mediante JSON autónomo preferente y DCP opcional

- **Estado:** Aceptada (H00 / Fase 0)
- **Contexto:** `camera-calibrations` produce un manifiesto JSON (`*.calibration.json`, esquema 1.0.0) que puede incluir el DCP embebido en Base64 (`profile.storage == "embedded_base64"`) o acompañar a un `.dcp` externo, además de permitir uso independiente de `.dcp` en modo estándar DNG.
- **Alternativas:**
  1. Exigir siempre un archivo `.dcp` externo junto al JSON y mantener motores separados.
  2. Usar el JSON como entrada preferente (con soporte para DCP embebido o externo opcional) y unificar ambos adaptadores (`ManifestProfileAdapter` y `BinaryDcpAdapter`) hacia una misma `ProfileDefinition` y un único evaluador común.
- **Decisión:** Adoptar la alternativa 2. El evaluador común no depende de un archivo `.dcp` en disco ni genera temporales para `embedded_dcp_base64`. Si coexisten JSON y binario (embebido o externo), se verifica SHA-256 y coherencia semántica antes de autorizar correcciones. El modo DCP-only se admite explícitamente, pero sin acreditar equivalencia científica con la caracterización ni usar parámetros de sesión no verificados.
- **Consecuencias:** Evita duplicación de motores de color, garantiza trazabilidad de `evaluator_context` y bloquea silencios ante discrepancias o estructuras DCP no soportadas.
- **Referencias:** `ARCHITECTURE.md` (§5), `docs/contracts/calibration_json_consumer_contract.md`, `docs/specifications/calibration_integration_specification.md`, `docs/specifications/dcp_processing_specification.md`.
