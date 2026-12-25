# Lente medida del CAL

- La corrección de objetivo puede usar la lente que trae el CAL (`lens_calibration`, escrita por camera-calibrations): «Del CAL» en la GUI, `--lens-id cal` en CLI y `lens_id="cal"` en MCP, sin red. Tiene prioridad sobre el catálogo en lo que contiene, y solo se aplica si coinciden cámara, tamaño y focal.

---

# Selección de perfiles de ruido del catálogo (2026-12-24)

- Con varios perfiles candidatos se usa el de dominio compatible y tamaño más próximo; los duplicados con iguales coeficientes dejan de ser ambiguos. Los que discrepan siguen sin aplicarse.

---

# Escritura y estadísticas en paralelo (2026-12-23)

- Exportación un 30 a 35 % más rápida, en CPU y en GPU, con archivos y estadísticas idénticos.

---

# GPU en exportación y batch, fase 2 (2026-12-23)

- Motor de exportación CPU/GPU en GUI, batch, CLI (`--backend`) y MCP (`export_backend`, `execution.backend`): demosaico bilineal/Malvar, matriz y curvas en float32. No cambia las recetas.

---

# GPU en la previsualización, fase 1 (2026-12-23)

- Motor de previsualización seleccionable CPU/GPU (GUI y MCP); extra opcional `gpu` con CuPy y CUDA 12.1.
- La escritura temporal de la preview usa varios hilos en Windows.
- El reductor CFA-NLM en GPU deja de fallar al compilar cuando hay un CUDA Toolkit de sistema más nuevo que el driver.

---

# Aceleración en CPU, fase 0 (2026-12-23)

- Demosaicing bilineal y Malvar por tiles en hasta 8 hilos y curva de salida multihilo; mismos valores que antes.
- La preview reutiliza la RGB de cámara al mover controles; el batch inspecciona cada RAW una sola vez.
- Nuevo control de archivos en paralelo en el diálogo de lotes (`Auto` según RAM libre).
- Corregido: revelar con perfil a sRGB, Adobe RGB o ProPhoto fallaba con `DOMAIN_MISMATCH` porque la conversión de color se añadía dos veces.

---

# Fase 0 — Organización del repositorio e integración documental (2026-12-03)

- Promovido el paquete `scientific_raw_H00/` a la estructura raíz del proyecto (`docs/`, `tools/`, `README.md`, `ARCHITECTURE.md`, `AGENTS.md`, `CHANGELOG.md`).
- Integrado el contrato oficial del consumidor en `docs/contracts/calibration_json_consumer_contract.md` y la referencia técnica en `docs/analysis/calibration_json_technical_reference.md`.
- Ubicado el fixture primario `calibration_raw.json` en `tests/fixtures/manifests/calibration_raw.json` y verificada su auditoría con `tools/audit_manifest.py` (15/15 vectores, 24/24 parches, DCP embebido de 404 bytes verificado).
- Creados los esqueletos de directorios (`src/scientific_raw/`, `tests/`, `inventory/`, `schemas/`, `research/`, `third_party/`), `pyproject.toml`, `.gitignore`, `THIRD_PARTY_NOTICES.md` y los cuatro ADR iniciales en `docs/adr/` (`ADR-001` a `ADR-004`).

---

# H00 — Revisión documental 0.3.0 (2026-12-03)

Fuente nueva: `calibration_raw.json`. Se mantiene esquema del productor 1.0.0. Se integran DCP embebido, contexto explícito de evaluación, referencias por parche, geometría, recorte, vectores extendidos y campos de adquisición opcionales. Se preserva la arquitectura modular, roadmap y catálogo de algoritmos.

Actualizados README, AGENTS, ARCHITECTURE, auditoría, especificaciones RAW, DCP, integración de calibración, reconstrucción, pixel-shift, operadores y políticas de validación/precisión. Se amplía `tools/audit_manifest.py` y se actualiza `audit_results.json`, conservando el resultado histórico. Inventario de algoritmos y política de licencias permanecen sin cambios. No se cambia el formato del productor.

Verificado: 404 bytes DCP, hashes, etiquetas relevantes, 15 vectores float64, 24 referencias/mediciones y recortes por plano. Pendiente: RAW original y verificación física, mapas activos, modos de captura no nulos, esquema oficial. El DCP externo deja de ser requisito de contraste para este fixture.

---

# H00 — Revisión documental 0.2.0 (2026-12-03)

Fuentes: `camcal.calibration.json` (1.0.0) y `calibration_json_technical_reference.md`, aportados por el responsable de camera-calibrations. Se han integrado las doce aclaraciones y el cambio de arquitectura solicitado: JSON suficiente como entrada principal, DCP opcional y DCP-only como alternativa sin verificación de transferencia. No se ha revisado directamente el repositorio del productor ni sus enlaces locales. No se modifica el manifiesto ni su esquema.

## Documentos modificados

- `docs/specifications/raw_domain_specification.md`
- `docs/specifications/calibration_integration_specification.md`
- `docs/specifications/dcp_processing_specification.md`
- `docs/analysis/calibration_manifest_audit.md`
- `README.md`
- `ARCHITECTURE.md`
- `AGENTS.md`
- `docs/specifications/operator_specification.md`
- `docs/specifications/reconstruction_specification.md`
- `docs/specifications/pixel_shift_specification.md`
- `docs/policies/validation_strategy.md`
- `docs/policies/numerical_precision.md`

Se conservan sin cambios el inventario general de algoritmos, política de licencias, script de auditoría y resultado histórico; las nuevas comprobaciones de hashes se consignan en la auditoría revisada. Los archivos no modificados mantienen su revisión.

## Pendientes

- Esquema y contrato oficiales del productor; fixtures reales desiguales y otros modos de cámara.
- ROI, trimming efectivo, XYZ/Lab de referencia y datos completos de perfiles con mapas activos y contexto no identidad.
- DCP binario para prueba comparativa (no para ejecutar el JSON matricial), RAW, CGATS y validación física.
- Documentos de ejecución, procedencia y compatibilidad avanzada ya previstos en H00.
