# ADR-011: aplicar la óptica por pestaña

- **Estado:** aceptada (2026-12-30).
- **Contexto:** un solo interruptor (`optics_apply`) aplicaba aberración, distorsión y viñeteado. El panel pasa a la lógica Estimate/Apply + Reset de Balance de blancos y Tono, independiente en cada pestaña.
- **Decisión:**
  1. `optics_apply` se separa en `aberration_apply` y `distortion_apply`, en la sesión, el lote, la receta y MCP.
  2. La aberración de los datos de lente (componente `chromatic`) depende de `aberration_apply`, aunque la calcule el mismo paso que la distorsión; se sigue remuestreando una sola vez.
  3. Receta 1.5.0. `optics_apply` de recetas anteriores pasa a los dos. Por MCP se mantiene como atajo de entrada.
  4. La aberración automática no se analiza en la ventana hasta pedir la estimación o aplicarla. El lote y el MCP sin ventana no cambian.
- **Consecuencias:** una versión anterior no lee recetas 1.5.0; `optics_selection` añade `aberration_applied` y `distortion_applied`.
