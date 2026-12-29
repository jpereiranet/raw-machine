# Análisis de detalle

Implementación propia; sin código de terceros ni dependencias nuevas (usa
`numpy` y `scipy`, ya declaradas; `sensor-noise-core` es opcional). La escala de
color interpola diez muestras del mapa `viridis` de Matplotlib (CC0).

- `src/scientific_raw/detail/__init__.py`: exportaciones del motor.
- `src/scientific_raw/detail/engine.py`: energía por bandas con Fourier en
  ventanas Hann, estados de validez y transferencia del ruido por demosaico.
- `src/scientific_raw/detail/service.py`: canales de captura y revelado,
  modelo de ruido y huella de la petición. Compartido por GUI, CLI y MCP.
- `src/scientific_raw/detail/render.py`: mapas en falso color y exportación
  JSON/NPZ/PNG.
- `src/scientific_raw/gui/widgets/detail_tab.py`: pestaña Detail.
- `tests/numerical/test_detail_engine.py`, `tests/unit/test_detail_service.py`:
  pruebas con datos sintéticos generados en el propio test.

Proyecto y criterios de aceptación: `docs/analysis/plan_detalle_y_sharpness.md`
(fases 0 y 1). Uso: `docs/Playbooks/analisis_de_detalle.md`.

## Enfoque multiescala (Sharpness, fase 2)

Implementación propia sobre métodos publicados (wavelet à trous B3, curva de
claridad CIE); sin código de terceros ni dependencias nuevas. Ficha del
operador: `inventory/operators/detail.sharpen.yaml`. Decisión: ADR-009.

- `src/scientific_raw/detail/sharpen.py`: operador `detail.sharpen`.
- `src/scientific_raw/detail/noise_model.py`: modelo de ruido de la captura y su
  propagación por el revelado. Compartido con el análisis de detalle.
- `src/scientific_raw/detail/loupe.py`: recorte al 100 % igual al exportado.
- `src/scientific_raw/gui/sections/sharpness.py`,
  `src/scientific_raw/gui/widgets/loupe_dialog.py`: bloque y lupa.
- `tests/numerical/test_sharpen.py`, `tests/unit/test_sharpen_pipeline.py`,
  `tests/unit/test_sharpen_recipe.py`, `tests/unit/test_sharpen_mcp.py`: pruebas
  con datos sintéticos generados en el propio test.

Uso: `docs/Playbooks/enfoque_sharpness.md`.
