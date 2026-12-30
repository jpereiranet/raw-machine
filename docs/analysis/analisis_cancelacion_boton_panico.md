# Análisis: cancelar tareas largas o colgadas

Estado: implementados los niveles 1 y 3; el nivel 2 y los procesos separados, sin implementar.
«Qué ocurre hoy» describe la situación anterior. Revisa la decisión de
`analisis_tareas_modal_y_progreso.md` de no ofrecer cancelación genérica: si una
tarea se cuelga, hoy el usuario tiene que matar el proceso.

## Qué ocurre hoy

- `gui/task_dialog.py`: el diálogo es modal para la ventana principal, no tiene
  botón, oculta la X y `reject()` ignora `Esc`. La ventana principal queda
  bloqueada, así que tampoco se puede cerrar la aplicación.
- **Cerrar no bastaría.** `closeEvent` espera 2 s al pool, pero al salir Qt espera
  a todos sus hilos. Comprobado con un script mínimo (un `QRunnable` que duerme
  20 s): `app.exec()` volvió a los 0,5 s y el proceso terminó a los 21 s. Con un
  hilo colgado no terminaría.
- Python no puede matar un hilo de forma segura. Solo se puede **pedir** que
  pare (cooperativo) o matar el **proceso** que lo contiene.

| Tarea con diálogo modal | Cancelación hoy |
|---|---|
| Carga RAW y validación de CAL | No |
| Vista previa | No |
| HFP | No |
| Detección y medición de carta, WB, tono | No |
| Ensayo de ruido | Token en el núcleo; sin botón en el diálogo |
| Exportación | Token **solo si la reducción de ruido está activa** |
| Lecturas MCP con ventana | No |

El análisis de detalle, la lupa y el lote tienen token propio y no usan este
diálogo.

## Propuesta: tres niveles

### 1. Cancelar (botón y `Esc`)

Pide la parada; el diálogo pasa a «Cancelando…» y se cierra cuando el worker
termina. No deja estado a medias.

- `TaskCoordinator` guarda un `CancellationToken` por tarea y ofrece
  `cancel(task_id)`. Sirve igual a la GUI y al MCP.
- `FunctionWorker.run` ejecuta la función dentro de
  `active_cancellation_token(token)`. `run_tiles` ya consulta ese contexto en
  cada tile, así que gana puntos de parada sin cambiar firmas.
- La exportación crea el token siempre, no solo con ruido. El pipeline ya lo
  comprueba entre etapas.
- Añadir `token.check()` en los bucles que no pasan por `run_tiles` (bloques de
  HFP, carta, demosaicing) y justo antes del `os.replace` de la exportación, para
  que una exportación cancelada no publique el fichero.
- Una cancelación no es un error: sin diálogo rojo, estado `cancelled`.

Límite: una llamada larga dentro de LibRaw, NumPy, SciPy o CUDA no se interrumpe
hasta que vuelve.

### 2. Dejar de esperar

Si tras unos 5 s la tarea no ha parado, el diálogo ofrece **Dejar de esperar**:
libera la ventana y descarta el resultado que llegue después. Sirve para
guardar la receta y los ajustes antes de cerrar.

El hilo **sigue vivo**, y eso obliga a:

- ignorar sus señales (`finished`, `error`) comprobando el identificador de
  tarea, y restaurar banderas como `_hfp_running` o el botón de exportar;
- no confiar en la GPU: un hilo colgado puede retener `GPU_LOCK` y bloquear la
  siguiente tarea;
- avisar de que conviene reiniciar, y bloquear una nueva exportación al mismo
  destino.

### 3. Cerrar la aplicación (el botón de pánico)

Botón **Cerrar la aplicación**, junto al anterior, con confirmación:

1. volcar las pilas de todos los hilos con `faulthandler.dump_traceback` a un
   fichero de registro;
2. guardar la geometría y los ajustes;
3. terminar con `os._exit`.

El volcado es lo más útil a medio plazo: dirá **dónde** se cuelga, que hoy no se
sabe. La escritura atómica (`core/atomic_io.py`) protege el fichero de destino;
pueden quedar temporales `.tmp` junto a él. Las carpetas de scratch las recoge
`recover_abandoned_sessions` en el siguiente arranque.

`Esc` debe activar solo el nivel 1. Un `Esc` repetido nunca debe cerrar la
aplicación.

## Lo que esto no cubre

Si se congela el **hilo de interfaz** (cálculo en el hilo principal, o código
nativo que no suelta el GIL), no responde ningún botón ni `Esc`. Se reconoce
porque el diálogo no se puede ni mover y la barra de progreso se para. Ahí solo
sirve un proceso vigilante externo o el Administrador de tareas. No se ha medido
si alguna tarea actual lo provoca.

## Fase posterior: procesos separados

Ejecutar la exportación (y quizá HFP) en un proceso hijo permite matarla de
verdad y recuperar memoria y GPU sin cerrar la aplicación. Cuesta arranque y
reinicialización de CuPy, serializar los argumentos de revelado y devolver
diagnósticos e imagen. Solo compensa si los volcados del nivel 3 muestran
bloqueos en código que no coopera.

## Orden de implementación

1. Nivel 3 con volcado: pequeño y resuelve el «no puedo cerrar» para todas las
   tareas que dejan viva la interfaz.
2. Nivel 1: token en el coordinador, botón, `Esc`, herramienta MCP `cancel_task`.
3. Nivel 2.
4. Procesos separados, según lo que digan los volcados.

En el mismo cambio: textos con `tr_ui` y catálogo `.ts`/`.qm`, `ui_id` nuevos,
paridad MCP (sin exponer el cierre forzado a agentes), playbook y trazabilidad.

## Pruebas

- Worker bloqueado a propósito: Cancelar, Dejar de esperar y que una señal
  tardía no cambie la sesión.
- Exportación cancelada en cada etapa: sin fichero final ni temporales.
- Cierre forzado en un subproceso de prueba: sale con un worker colgado y deja
  el volcado.
- `Esc` cancela y no cierra.
- Comprobar que `render_hfp_with_fallback` y la vista previa en borrador no
  convierten una cancelación en reintento o error.
