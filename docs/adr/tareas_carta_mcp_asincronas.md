# ADR: tareas de carta asíncronas con GUI

## Decisión

Cuando MCP está conectado a la GUI, las operaciones largas, incluidas
`load_raw_file`, `inspect_raw`, `validate_calibration`, `render_preview`,
`develop_and_export`, detección automática de carta, `measure_chart_cfa`,
`diagnose_chart_wb` y `diagnose_chart_tone`, inician un worker y devuelven `status=running`, `task_id`
y el nombre de la herramienta de resultados. El cliente consulta
`get_task_status(task_id=...)` y, una vez completada la tarea, obtiene los
resultados con `get_chart_measurements` o `get_chart_diagnostics`.

El coordinador conserva hasta 32 tareas terminadas para que un flujo posterior,
como el ensayo de ruido automático, no sustituya inmediatamente el estado de
la medición consultada. Un identificador fuera de ese historial devuelve
`requested=null`. Durante la medición se rechaza la lectura de mediciones para
evitar presentar datos anteriores como recién calculados.

En MCP sin GUI se conserva la medición síncrona existente; los diagnósticos
interactivos WB/tono requieren GUI. La ejecución síncrona sin interfaz se
serializa en el registro MCP. Se conserva la matemática y se verifican hashes
de perfil y manifiesto antes de aplicar el resultado calculado en un worker.
Las evidencias y la validez científica siguen sus contratos existentes.

## Compatibilidad

Esta decisión cambia la respuesta inmediata de esas herramientas con GUI:
el resultado ya no se incluye en la respuesta de inicio. Los clientes deben
esperar el estado final y consultar la herramienta indicada. No cambia el
esquema del productor ni implica progreso cuantitativo o soporte por lotes.
