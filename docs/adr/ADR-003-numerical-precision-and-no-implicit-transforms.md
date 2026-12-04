# ADR-003: Precisión numérica de referencia y prohibición de transformaciones implícitas

- **Estado:** Aceptada (H00 / Fase 0)
- **Contexto:** La reproducibilidad científica frente a los vectores de `camera-calibrations` y la preservación de la señal radiométrica exigen una política numérica estricta desde H01.
- **Alternativas:**
  1. Operar directamente en `float32` o enteros reescalados con clipping preventivo.
  2. Mantener implementación de referencia en `float64` para validación de vectores y pruebas numéricas, admitiendo `float32`/GPU únicamente con tolerancias propias validadas, y prohibiendo clipping, balance de blancos, exposición o denoising implícitos.
- **Decisión:** Adoptar la alternativa 2. Los valores negativos tras la sustracción del negro y los valores `> 1` se preservan en el array de señal; la saturación se representa mediante máscara booleana explícita (`L(d) >= W_p`). Ninguna corrección diagnóstica (`diagnostic_only`) o ganancia residual (`reusable_for_other_captures = false`) se aplica sin autorización explícita.
- **Consecuencias:** Reproducción exacta en `float64` de los 15 vectores del manifiesto de referencia (`calibration_raw.json`). Las optimizaciones posteriores en `float32` o GPU (H11) deberán demostrar equivalencia dentro de tolerancias documentadas.
- **Referencias:** `docs/policies/numerical_precision.md`, `docs/policies/validation_strategy.md`, `docs/contracts/calibration_json_consumer_contract.md` (§2–3).
