# ADR-004: Política de licencias para núcleo propietario

- **Estado:** Aceptada (H00 / Fase 0)
- **Contexto:** `scientific-raw` está concebido para permitir distribución comercial de un núcleo propietario (`TEC-12`), apoyándose en librerías científicas estándar y algoritmos publicados (IPOL, Colour Science).
- **Alternativas:**
  1. Incorporar implementaciones GPL/AGPL (p. ej. ciertos paquetes de demosaicing de terceros) directamente en el núcleo.
  2. Restringir el núcleo a dependencias permisivas (MIT, BSD-2/3-Clause, Apache-2.0) y aislar cualquier referencia GPL externa únicamente a benchmarking fuera de distribución, manteniendo un inventario de dependencias y licencias desde H01.
- **Decisión:** Adoptar la alternativa 2. No se copiará código GPL, AGPL, NC o sin licencia al núcleo propietario ni se usará traducción automática para eludir licencias. Cada dependencia y algoritmo incorporado debe quedar registrado en `inventory/dependencies/` y `THIRD_PARTY_NOTICES.md`.
- **Consecuencias:** Permite incorporar `colour-science`, `colour-demosaicing` (BSD-3-Clause), `rawpy` (MIT) e implementaciones IPOL BSD-2-Clause (MLRI/ARI en H08). Requiere auditoría específica de `DCB` y de la distribución binaria de LibRaw (LGPL/CDDL sin paquetes GPL).
- **Referencias:** `docs/policies/software_license_policy.md`, `THIRD_PARTY_NOTICES.md`, `AGENTS.md`.
