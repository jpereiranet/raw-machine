# ADR-010: un único dispositivo de cálculo, GPU por defecto

- **Estado:** Aceptada (2026-12-29)
- **Contexto:** había cuatro selectores de GPU (vista previa, exportación, ruido y
  lotes), todos en CPU. La lupa, la HFP, la exportación con ruido y los lotes tardaban
  minutos en equipos con GPU. Se pide una opción global, con GPU por defecto y
  detección de la tarjeta.
- **Decisiones:**
  1. **Preferencia del equipo**, en `execution/device.py`: `Opciones > Dispositivo de
     cálculo`. No va en recetas ni en su hash. Orden: elección del proceso, variable
     `SCIENTIFIC_RAW_DEVICE`, preferencia guardada, GPU.
  2. **Núcleo explícito:** los servicios siguen recibiendo `backend`; interfaz, CLI,
     MCP y lotes lo resuelven. Sin GPU detectada se usa la CPU y se indica.
  3. **Precisión intacta:** la preferencia no cambia `target_dtype`. El demosaico y
     el color solo tienen kernels float32; con float64 siguen en CPU. El ruido y la
     aberración cromática usan la GPU con cualquier precisión.
  4. **Ruido en GPU con revelado float64:** calcula en float32. Queda declarado en
     el informe (`backend`, aviso `NOISE_GPU_FLOAT32_SYNTHETIC_VALIDATION_ONLY`).
  5. **Recetas:** `denoise_backend` deja de guardarse; las que lo llevan se leen
     ignorándolo. Una versión anterior del programa, que lo exige en lotes, no lee
     las recetas nuevas.
- **Alternativas descartadas:** pasar a float32 por defecto para llevar más etapas a
  la GPU (cambia la referencia científica sin pedirlo); float64 en GPU para demosaico
  y color (sin kernels ni evidencia); repetir en CPU tras un fallo de GPU (oculta el
  dispositivo que produjo el resultado).
- **Consecuencias:** en un equipo con GPU los resultados con reducción de ruido
  difieren de los de CPU dentro de la precisión float32. No cambia el contrato del
  productor CAL.
- **Relacionado:** ADR-003, ADR_noise_architecture.
