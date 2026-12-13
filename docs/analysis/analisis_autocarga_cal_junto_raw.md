# Análisis: detección automática del CAL junto al RAW

## Objetivo y alcance

Al cargar correctamente un RAW, buscar un archivo regular en el mismo
directorio, sustituyendo únicamente la última extensión por `.cal`: por
ejemplo, `imagen.NEF` → `imagen.cal`. Si existe, seleccionarlo y validarlo para
la captura. Si no existe, continuar con el RAW sin aportar un CAL automático.
La búsqueda no es recursiva y el nombre no demuestra que el contenido pertenezca
a la captura. No buscar DCP ni recetas automáticamente.

Implementación: detección compartida, validación y estado de GUI/MCP; las
pruebas sintéticas se documentan en `tests/unit/test_adjacent_cal.py`. No se
ha validado aquí un revelado físico completo.

## Estado actual

- La GUI inspecciona el RAW en segundo plano y, al terminar, actualiza el estado
  y vuelve a validar los recursos de calibración seleccionados. El CAL se
  selecciona por separado. El control de CAL muestra actualmente el nombre del
  archivo, no la ruta completa.
- Cambiar de RAW descarta una receta autorizada, pero una selección CAL/DCP
  normal puede permanecer en la sesión. La validación directa de un CAL exige
  que `source_capture.sha256` coincida con el hash del RAW; también comprueba
  la integridad y semántica del perfil y coteja metadatos disponibles.
- MCP dispone de `load_raw_file`, que inspecciona, actualiza el estado y valida
  la calibración. Tiene un recorrido distinto del de la GUI y debe compartir
  la nueva regla para mantener la paridad en modo gráfico y sin interfaz.

## Comportamiento propuesto

1. Solo tras una inspección RAW satisfactoria, calcular el candidato mediante
   sustitución de la última extensión. No buscar si falla la carga del RAW.
2. Al cambiar de captura, retirar el CAL anterior de la selección activa y su
   resultado de validación. Una receta previa mantiene su regla actual de
   descarte; no se transfiere su autorización. Esto evita que «no encontrado»
   presente un CAL de otra captura como si fuese el asociado.
3. Si no hay archivo candidato, dejar el control CAL vacío y continuar sin CAL;
   la selección manual sigue disponible. La ausencia no es un error.
4. Si hay candidato, someterlo al servicio de validación existente con el RAW
   actual y el DCP externo seleccionado, si lo hay. Aplicar las comprobaciones
   vigentes de hash, semántica, identidad de captura y compatibilidad: nunca
   tratar el nombre coincidente como prueba de identidad ni omitir un DCP
   externo contradictorio. Un resultado incompatible debe quedar explícito;
   no anunciar el CAL como validado ni generar una imagen calibrada con él.
5. Mostrar la ruta completa en el control CAL cuando se haya seleccionado el
   candidato; distinguir «validando», «validado» y «error» en el estado o
   advertencia. Un candidato inválido debe ser visible como tal, sin bloquear
   la carga del RAW ni sustituir silenciosamente la calibración por otra.
6. La selección manual posterior sigue prevaleciendo. La previsualización no
   debe observar temporalmente un CAL viejo ni presentar como válido uno cuya
   comprobación todavía no terminó.

## Sincronización, MCP y decisiones pendientes de implementación

- La búsqueda debe compartir una función pura entre GUI y MCP. El resultado
  estructurado debe distinguir `found`, `not_found` y fallo de acceso, además
  del resultado de validación; incluir ruta solo cuando exista candidato.
  `load_raw_file` y `get_session_overview` deben reflejar la misma selección y
  estado que la GUI. El modo sin interfaz debe comportarse igual.
- Proteger tanto la inspección RAW como la validación CAL frente a resultados
  asíncronos antiguos: si se selecciona otra captura o un CAL manual mientras
  termina una tarea anterior, su resultado no debe sobrescribir la elección
  más reciente. Evitar lanzar una preview con recursos desactualizados.
- El DCP externo se conserva explícitamente como selección del usuario y se
  contrasta con el CAL candidato; ante discrepancia no se descarta para forzar
  un éxito. La GUI y MCP deben indicar la causa y permitir corregir la selección.
- Usar el comportamiento de nombres del sistema de archivos: `.cal` literal,
  sin exploración de variantes ni elección ambigua. En sistemas sensibles a
  mayúsculas, `.CAL` es un nombre distinto; documentar esta limitación.
- Si una comprobación de existencia falla por permisos o E/S, informar como
  error de acceso y no como ausencia. No recorrer carpetas ni inferir rutas del
  contenido del manifiesto.

## Pruebas y documentación previstas

- RAW con CAL homónimo válido; RAW sin CAL; CAL malformado; hash de captura
  diferente; DCP externo incoherente; fallo de lectura; selección manual y
  cambio entre capturas con y sin candidato; receta anterior autorizada.
- Nombres con varios puntos, comparación de mayúsculas según el sistema, y
  tareas asíncronas completadas fuera de orden. Comprobar que una preview no
  use una selección anterior durante el cambio.
- Comprobar la ruta visible y los estados en GUI, `load_raw_file` y resumen MCP,
  con y sin interfaz. Usar fixtures sintéticos y no escribir en el directorio
  del RAW durante la detección.
- Actualizar los playbooks de calibración y MCP y su trazabilidad; documentar
  los resultados reales de las pruebas, sin afirmar validación física.
