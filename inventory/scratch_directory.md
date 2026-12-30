# Directorio temporal

- Implementación original del proyecto: `src/scientific_raw/scratch.py`.
- Interfaz y adaptadores: `gui/main_window.py`, `gui/state.py`,
  `gui/sections/export_output.py`, `gui/preview_service.py`, `gui/window_parts/`, `mcp/controller*.py`,
  `mcp/tools.py`.
- Integración de memmap: `workflows/pipeline.py`.
- Pruebas sintéticas: `tests/unit/test_scratch.py` (7 pruebas aprobadas en Conda);
  pruebas de regresión GUI, MCP y H07 sintético detalladas en el ADR.
- Licencia: código propio del proyecto; usa exclusivamente biblioteca estándar.
- Decisión y límites: `docs/adr/directorio_temporal.md`.

Preparación de HFP: `src/scientific_raw/gui/display_color.py` contiene una
conversión de RGB codificado a pantalla asumida sRGB; `tests/numerical/test_display_color.py`
comprueba la equivalencia para sRGB, Adobe RGB y ProPhoto RGB con tolerancia
absoluta 1e-12. Código propio; solo usa NumPy y transformaciones del proyecto.
Se utiliza en HFP; no aplica un perfil ICC de monitor. La implementación de HFP
es código propio en `src/scientific_raw/gui/hfp_service.py`, con pruebas en
`tests/unit/test_hfp.py` y sin nuevas dependencias.
