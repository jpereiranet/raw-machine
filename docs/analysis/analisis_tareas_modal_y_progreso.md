# Análisis: indicador modal y coordinación de tareas

## Objetivo

Mostrar una única ventana informativa mientras la aplicación realiza una tarea,
con un indicador animado y una descripción comprensible de lo que está
haciendo. El usuario debe esperar a que finalice antes de iniciar otra tarea o
modificar una sesión que esté siendo procesada. El mismo modelo de estado
debe servir a GUI y MCP y admitir, más adelante, el progreso de lotes.

Estado: el coordinador y el diálogo cubren carga, preview, HFP, medición,
remedición, detección, WB, tono, ruido y exportación GUI; las llamadas MCP
equivalentes con GUI usan workers y las modificadoras sin GUI se serializan.
Algunas operaciones de recetas y el motor de lotes siguen pendientes. El
contrato MCP asíncrono se describe en `docs/adr/tareas_carta_mcp_asincronas.md`.

## Situación actual

| Operación | Ejecución actual | Estado observable y limitación |
|---|---|---|
| Inspección RAW y validación de CAL | `FunctionWorker` y `QThreadPool` en Entrada | Estado parcial en controles; son operaciones consecutivas y la detección del CAL forma parte del flujo de carga. |
| Preview rápida | Worker lanzado mediante temporizador | Puede solicitarse de nuevo por cambios de parámetros; se usa una generación para descartar resultados antiguos. No comunica porcentaje. |
| High-Fidelity Preview | Worker, revelado y TIFF temporal | Existe estado `running` y consulta MCP; no se publica progreso cuantitativo ni cancelación general. |
| Detección automática de carta | Worker | Se desactiva el botón y se comprueba que la preview y la carta no hayan cambiado. |
| Medición CFA y actualización de análisis | Cálculos en el hilo de interfaz en `_measure_chart_cfa` | Incluye medidas y actualización de gráficos, entre ellos OECF; una ventana animada no puede responder si el hilo de interfaz está ocupado. |
| Diagnóstico WB y tonal | Trabajo en el hilo de interfaz en `_diagnose_wb` y `_diagnose_tonal` | Hay validaciones, estimación y actualizaciones Qt mezcladas; requieren separar cálculo y aplicación del resultado. |
| Ensayo local de ruido | Worker en GUI; hilo propio en MCP sin GUI | Dispone de estado, revisión y cancelación cooperativa. Los resultados obsoletos se descartan. |
| Revelado y exportación GUI | Worker | El estado MCP indica ejecución; no ofrece porcentaje general. Solo la etapa de ruido tiene un token de cancelación conectado. |
| Autenticación de Knowledge DB | Worker propio del diálogo | Tiene su propio ciclo y no es una operación científica de imagen; evaluar su integración sin bloquear diálogos de credenciales. |

Las herramientas MCP también pueden iniciar o modificar operaciones: una
ventana modal de Qt por sí sola no serializa llamadas MCP ni protege el estado
compartido. El servicio MCP sin GUI no tiene ventana, pero debe respetar la
misma exclusión de operaciones incompatibles.

## Diseño propuesto

### Coordinador único, independiente de Qt

Crear un coordinador de tareas de sesión, sin dependencias de interfaz ni del
núcleo científico, y un adaptador Qt para presentarlo. Debe ser la única puerta
de entrada para las operaciones que modifican la sesión o consumen sus datos
mutables. Una adquisición atómica del permiso de ejecución evita carreras
entre clics, temporizadores y llamadas MCP. El coordinador no ejecuta la
matemática ni concede autorizaciones científicas.

Registro propuesto, serializable:

- identificador efímero, tipo y descripción de la tarea;
- origen (`gui`, `mcp` o futuro `batch`), estado (`running`, `completed`,
  `failed`, `cancelled`) y hora de inicio/fin;
- fase actual opcional y progreso opcional con unidad y total conocidos;
- error estructurado y resultado o referencia al resultado cuando existan;
- información de cancelabilidad real y, para lotes futuros, identificador
  padre y avance por elementos.

Las transiciones deben ser atómicas y la liberación ocurrir siempre, incluso
si fallan la preparación, el worker, la entrega del resultado o el cierre de
la ventana. Las señales Qt y la actualización de controles se realizan en el
hilo principal. No usar `processEvents()` como sustituto de un worker, ni
actualizar widgets desde un hilo de cálculo.

### Ventana de espera

Utilizar un diálogo modal respecto a la ventana principal, mostrado sin ejecutar
un bucle anidado bloqueante. Presentar un título concreto, por ejemplo «Midiendo
carta», «Calculando balance de blancos», «Calculando OECF», «Detectando carta»,
«Generando High-Fidelity Preview» o «Exportando imagen». Cuando no se conozca
el avance real, mostrar un indicador indeterminado, sin porcentaje ni tiempo
restante inventados. Al terminar, cerrar el diálogo y mostrar el resultado o el
error correspondiente; un fallo no debe aparecer como éxito.

La medición puede abarcar varias fases en una sola tarea visible: medir CFA y
actualizar OECF/otros resultados. Nombrar la fase efectiva, no anunciar un
cálculo independiente si no existe. No abrir ventanas modales encadenadas para
cada función interna del mismo flujo. Los diálogos de selección de archivo,
confirmación o error se abren fuera del período de espera correspondiente para
evitar bloqueos o ventanas ocultas detrás del modal.

La instrucción es esperar a terminar: no ofrecer un botón genérico de
cancelación si una operación no puede detenerse de manera segura. Conservar
los mecanismos cooperativos existentes y su paridad MCP; si se decide mostrar
cancelación en una fase posterior, solo habilitarla cuando esté soportada e
indicar claramente si cancela toda la tarea. No eliminar la limpieza de
temporales ni la propagación de `CANCELLED`. El botón actual de cancelar ruido
de exportación no debe confundirse con desactivar el filtro; su sustitución
visual debe planificarse junto con la política de cancelación real.

### Serialización de flujos y preview automática

Considerar una carga RAW y su validación CAL como una tarea compuesta. Sus
fases pueden ser «Inspeccionando RAW», «Validando calibración» y «Generando
preview» si esta se solicita. Una tarea interna no intenta adquirir de nuevo el
permiso de su propia tarea padre. Del mismo modo, una medición puede incluir
el cálculo de sus gráficos sin abrir diálogos adicionales.

Los cambios de controles que programan una preview rápida deben agruparse:
conservar solo la última solicitud pendiente mientras se ejecuta una tarea,
sin iniciar procesos en paralelo. Iniciarla al quedar libre el coordinador,
si sus datos siguen vigentes; aplicar el mismo diálogo de espera cuando la
preview realmente empieza. Mantener las comprobaciones de revisión/hash, ya
que el bloqueo visual no reemplaza la validación de procedencia.

El diálogo modal bloquea acciones interactivas incompatibles. Ante una nueva
solicitud MCP incompatible, devolver un error estructurado `busy` con la tarea
activa; no ponerla en cola implícitamente ni esperar indefinidamente. Permitir
lecturas de estado y, si el contrato lo permite, solicitudes de cancelación.
Definir explícitamente cuáles lecturas devuelven instantáneas y cuáles deben
rechazarse durante una mutación. Los rechazos no deben confundirse con errores
del procesamiento científico.

### Preparación para lotes

Una tarea de lote futura será propietaria del permiso durante todo el lote y
publicará subfases o elementos, sin que estos adquieran de nuevo el bloqueo.
Se podrá mostrar `elementos completados / total` solo si el total es conocido y
el recuento refleja trabajo realmente terminado; el progreso interno de una
imagen seguirá siendo indeterminado si no hay medición disponible. Registrar
por elemento éxito, error y cancelación, y preservar las rutas/huellas y
procedencia necesarias sin publicar datos privados innecesarios. No diseñar
aquí políticas de reintento o de continuación ante errores como si ya estuvieran
acordadas o implementadas.

## Integración y alcance de implementación

1. Añadir el coordinador y sus estados, adaptador modal y recursos/herramientas
   MCP para consultar tarea activa y resultado; documentar esquema y códigos.
2. Integrar primero un flujo worker existente, incluida limpieza en éxito y
   error, y verificar que una operación competidora GUI/MCP se rechaza.
3. Migrar medición CFA, WB y tono a funciones de cálculo sin acceso a widgets;
   capturar entradas inmutables, aplicar resultados solo en el hilo Qt y
   comprobar revisiones y procedencia antes de mostrarlos.
4. Integrar detección de carta, ruido, HFP, carga RAW/CAL, preview y exportación,
   con sus flujos compuestos y particularidades de cancelación. Conservar las
   APIs existentes de resultados y su paridad sin GUI.
5. Actualizar los playbooks, inventario de trazabilidad y documentación MCP en
   el mismo cambio. No declarar disponible el progreso por lotes hasta que el
   motor y sus pruebas existan.

## Casos de prueba y criterios de aceptación

- Éxito, excepción, rechazo de entrada, worker que termina inmediatamente y
  cancelación cooperativa: el estado termina una vez, se cierra el modal y se
  libera el permiso. Ningún fallo debe dejar una ventana bloqueada.
- Dos solicitudes simultáneas desde GUI y MCP, incluidas solicitudes headless:
  como máximo una tarea modificadora; la otra recibe `busy`. Las consultas de
  estado siguen disponibles sin bloquear el hilo Qt.
- Verificar que la animación y el procesamiento de eventos siguen activos en
  detección, medición, WB, OECF, HFP y exportación con cálculos simulados
  controlados; comprobar las conexiones y afinidad del hilo principal.
- Pruebas de carga RAW/CAL compuesta, preview aplazada/coalescida, cambios de
  revisión, cierre de ventana y señales tardías. Un resultado antiguo no puede
  sobrescribir una sesión nueva; no iniciar una preview con CAL pendiente.
- Probar que el porcentaje permanece ausente para operaciones sin medición,
  que las fases no se declaran completadas antes de tiempo y que el modelo de
  lote admite totales desconocidos y errores por elemento.
- Comprobar el ciclo de `get_*`/recursos MCP para GUI y sin GUI, el estado
  `busy`, integridad de resultados parciales y procedencia. No usar tiempos de
  espera arbitrarios como prueba de exclusión ni un mock como prueba física.

## Límites y decisiones por concretar

El alcance exacto de cancelación segura de cada operador y el efecto de cerrar
la aplicación durante una escritura deben verificarse antes de ofrecer esos
controles. También habrá que medir el impacto de mostrar un modal para previews
automáticas frecuentes y, si resulta molesto, revisar la presentación con el
usuario sin permitir tareas simultáneas incompatibles. Actualmente no hay
progreso cuantitativo fiable para HFP ni exportación general; el indicador
propuesto deberá ser indeterminado en ambos casos.
