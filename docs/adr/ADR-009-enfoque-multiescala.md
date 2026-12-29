# ADR-009: etapa de enfoque multiescala tras el color y el tono

- **Estado:** Aceptada (2026-12-29)
- **Contexto:** se pide mejorar levemente el detalle y guardarlo en la receta. El
  revelado no tenía ninguna etapa de realce. El proyecto está en
  `docs/analysis/plan_detalle_y_sharpness.md`.
- **Decisiones:**
  1. **Posición:** `detail.sharpen` actúa sobre XYZ D50, después del color, el tono
     y la exposición y antes del remuestreo, de modo que master y proxy coinciden.
  2. **Dominio de trabajo:** claridad CIE de Y, sin recorte; XYZ se escala por
     `Y'/Y`. Se conserva la media local de Y.
  3. **Autorización:** solo en modo `standard`, con perfil y `authorized`, como la
     reducción de ruido. Cantidad 0 no crea el paso.
  4. **Ruido:** el menor entre el medido en zonas lisas y el del modelo de cámara
     propagado con parches grises sintéticos por los mismos pasos. El informe guarda
     el suelo del modelo y la estimación usada.
  5. **Lupa:** se revela la imagen completa una vez con cantidad 0 y se enfoca solo
     el recorte con la estimación de ruido de toda la imagen.
  6. **Receta 1.4.0:** añade cinco parámetros `sharpen_*`; las anteriores se leen
     con cantidad 0. Una versión anterior del programa no lee recetas 1.4.0.
- **Alternativas descartadas:** máscara de enfoque sobre RGB de salida (cambia el
  color y depende del espacio elegido); deconvolución (exige una PSF medida, fuera
  de esta fase); estimar el ruido solo de la imagen (deja sin enfoque las escenas
  con textura en toda la superficie).
- **Consecuencias:** el informe de un revelado con enfoque declara
  `is_linear=false`. La vista previa rápida no muestra el enfoque. No cambia el
  contrato del productor CAL.
- **Relacionado:** ADR-003, `inventory/operators/detail.sharpen.yaml`.
