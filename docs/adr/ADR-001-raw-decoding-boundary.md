# ADR-001: Límite de decodificación RAW con LibRaw/rawpy

- **Estado:** Aceptada (H00 / Fase 0)
- **Contexto:** `scientific-raw` requiere un ISP científico determinista y auditable, evitando transformaciones implícitas (balance de blancos, demosaicing opaco, curvas tonales o clipping) en la ruta principal.
- **Alternativas:**
  1. Usar `rawpy.postprocess()` como pipeline principal.
  2. Usar `rawpy`/LibRaw exclusivamente para extraer la matriz CFA cruda, metadatos de sensor/captura, niveles de negro/blanco y área activa, ejecutando todo el procesamiento radiométrico, de reconstrucción y de color en el motor propio.
- **Decisión:** Adoptar la alternativa 2. En la ruta científica principal, `rawpy`/LibRaw actúa únicamente como decodificador (`RAW_ENCODED` → `DECODED_CFA_DN`). `raw.postprocess()` queda restringido a pruebas comparativas experimentales explícitas.
- **Consecuencias:** Control total sobre linealización, sustracción de negro por plano, preservación de negativos y valores `> 1`, y trazabilidad completa por operador. Requiere documentar cualquier corrección interna que LibRaw aplique por formato/modelo.
- **Referencias:** `ARCHITECTURE.md`, `docs/specifications/raw_domain_specification.md`, `master_plan.md` (§10).
