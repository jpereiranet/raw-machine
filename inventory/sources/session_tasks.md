# Coordinación de tareas de sesión

- `src/scientific_raw/execution/tasks.py`: implementación propia del
  coordinador de sesión; biblioteca estándar de Python (`threading`, `uuid`,
  `datetime`); no contiene procesamiento científico.
- `src/scientific_raw/gui/task_dialog.py`: implementación propia del diálogo
  indeterminado con PySide6, dependencia existente del proyecto.
- `tests/unit/test_task_coordinator.py`: pruebas sintéticas propias de exclusión
  y consulta MCP.
- `docs/analysis/analisis_tareas_modal_y_progreso.md`: análisis propio del
  diseño y sus límites actuales.
- `docs/adr/tareas_carta_mcp_asincronas.md`: decisión propia de compatibilidad
  para los resultados MCP asíncronos con interfaz.

El inventario de trazabilidad y los playbooks identifican las operaciones
integradas y las pendientes. No se acredita cobertura global ni lotes.

## Evidencia de ejecución

- `QT_QPA_PLATFORM=offscreen python -m pytest tests/unit -q --tb=short`:
  255 pruebas aprobadas en 17,63 s. Python 3.11.18, PySide6 6.12.1,
  Windows 10 19045, CPU Intel64 familia 6 modelo 151. Son pruebas sintéticas
  de funcionalidad, no validación física ni medición de rendimiento de cámara.
- Tras añadir una comprobación adicional de progreso visual:
  `QT_QPA_PLATFORM=offscreen python -m pytest tests/unit/test_task_coordinator.py -q`:
  7 pruebas aprobadas. No se han definido tolerancias numéricas nuevas.
