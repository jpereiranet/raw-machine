# Espacio de trabajo y previsualización {#workspace_preview_overview}

La ventana de espera modal, que solo se abre si la tarea dura más de medio segundo, supervisa actualmente la inspección RAW, validación
CAL, preview rápida, HFP, detección y medición de carta, diagnósticos WB y tono,
ensayo de ruido y exportación iniciadas en GUI. Las remediciones automáticas
también usan el worker de medición. No muestra porcentaje si no existe progreso
medido; el componente admite recuentos reales, pero todavía no existe un motor
de lotes. La preview automática solicitada durante una tarea supervisada se
aplaza hasta que esta termina. Las operaciones de recetas y otras acciones
breves no están integradas todavía en esta ventana.

El histograma ocupa la mitad de la franja superior; la otra mitad se divide en
una columna de controles de carta y otra de botones de funciones. El botón
**High-Fidelity Preview**, alineado con el selector de Carta, genera
en segundo plano un revelado con los parámetros
activos de exportación y abre la pestaña **HFP**, después de Preview. Requiere
un RAW Bayer, un perfil JSON o DCP, un demosaicing de resolución completa y
el espacio codificado sRGB, Adobe RGB o ProPhoto RGB en Exportación. Los
espacios lineales y XYZ se rechazan con un aviso. El resultado utiliza TIFF
float temporal y una representación de pantalla uint8 mapeada en scratch;
no crea una exportación final. Los recortes de gamut son solo de pantalla.

Si el vínculo de calibración es incompatible en `strict`, HFP se bloquea y
la interfaz vuelve a la preview existente, que no es una HFP equivalente. La
advertencia incluye las comprobaciones incompatibles; seleccione una
calibración compatible. No se cambia el modo ni se aplica el perfil por este
fallback. Si no había preview disponible, no se genera una nueva.

La conversión de pantalla asume sRGB: el perfil ICC del monitor no se consulta
en esta versión. La imagen no garantiza coincidencia con un monitor calibrado
ni con la cuantización o compresión de una exportación JPEG o TIFF entero. El
deslizador EV de preview y otros controles no consumidos por el pipeline de
exportación tampoco se aplican aquí. Al cambiar controles o captura, HFP se
marca obsoleta; si el cambio ocurre durante el cálculo, el resultado también
se marca obsoleto. En HFP se deshabilitan Situar carta, Auto, Medir CFA y Muestra;
el visor HFP no crea el menú contextual de PyQtGraph. El zoom
solo actúa sobre su visor. Las mediciones siguen usando la preview y el RAW.
No se ofrece cancelación ni límite global de memoria para HFP. Solo se ha
verificado su integración con datos sintéticos, no su fidelidad física.

**Opciones → Preferencias…** permite seleccionar un directorio temporal existente
y escribible. Se guarda como preferencia de usuario. Si el archivo de preferencias está corrupto o el directorio configurado dejó de existir, `ScratchSession`, la recuperación al inicio y los flujos de previsualización/exportación recurren automáticamente al directorio temporal por defecto del sistema emitiendo un aviso (sin bloquear la aplicación), y guardar una nueva preferencia repara el archivo. La aplicación crea carpetas aisladas por sesión, captura y trabajo; al cambiar de captura aplaza la limpieza de trabajos activos hasta su finalización. Si un bloqueo del sistema de ficheros impide eliminar una carpeta retirada o temporal al finalizar un trabajo, el error se registra en `cleanup_errors` sin enmascarar la operación en curso y el borrado se reintenta en ciclos posteriores. No borra otros archivos del directorio.
Si el disco se llena durante un trabajo, la ventana muestra solo el aviso de espacio insuficiente, sin la traza del código. Hay que liberar espacio o elegir otro directorio temporal y repetir la operación.
No se cambia la ubicación mientras haya trabajos de cálculo activos. Una preview
visible puede seguir usando la ubicación anterior hasta que se libere. La ruta y el espacio
libre pueden consultarse por MCP con `get_scratch_settings`; se configura con
`set_scratch_directory`. La selección no limita por sí sola el uso de RAM.
La preview rápida conserva sus arrays de pantalla, RGB lineal y XYZ disponible en
mapas de memoria dentro de ese directorio; visor, histograma y mediciones los
mantienen disponibles mientras los usan. La copia inicial y otras operaciones
siguen consumiendo RAM. Malvar también usa el directorio en revelados grandes.
Al iniciar la GUI o crear un trabajo se recuperan
sesiones interrumpidas marcadas, preservando sesiones bloqueadas activas (en Windows, la coordinación del namespace temporal utiliza sondeo no bloqueante `LK_NBLCK` con reintento acotado hasta `30 s` en lugar de `LK_LOCK`, evitando fallos tras `10 s` de contención). La
pruebas del gestor, preferencias GUI, MCP y revelado H07 sintético pasaron en el
entorno Conda. El memmap de Malvar en capturas de 25 MP o mayores sigue sin
verificación con una imagen real.

La pestaña **LCA**, después de WB, muestra el diagnóstico automático CFA de la previsualización cuando se activa en `5. Óptica`; sus limitaciones y estadísticas de validez se describen en [óptica](optica_ruido_y_ejecucion_por_tiles.md#lca).

Al cambiar el botón LCA se recalcula la vista rápida desde el RAW original; la barra de estado indica si la corrección se aplicó antes de superpixel o si fue rechazada. La gráfica destaca la referencia de desplazamiento proyectado cero.

## 1. Propósito y alcance {#panel_overview}

Este documento describe la arquitectura visual, la navegación y los controles globales del entorno de escritorio de Scientific RAW. Su objetivo es permitir al operador cargar archivos RAW sin revelado implícito, inspeccionar el histograma lineal o logarítmico, revisar fracciones de señal fuera del rango `[0, 1]`, alternar entre modos de ejecución `strict` y `standard`, y navegar por el visor de previsualización, las pestañas analíticas, el acordeón lateral de ocho etapas y la consola científica inferior.

Para el detalle de los flujos ejecutados dentro de cada bloque del acordeón lateral o sobre cartas de control, consúltense los manuales de [decodificación RAW y radiometría](decodificacion_raw_y_radiometria.md), [calibración JSON, DCP y color](calibracion_json_dcp_y_color.md), [demosaicing y reconstrucción](demosaicing_y_reconstruccion.md), [medición de cartas, CGATS y ajuste experimental](medicion_cartas_cgats_y_ajuste_experimental.md), [óptica, ruido y ejecución por tiles](optica_ruido_y_ejecucion_por_tiles.md), [exportación, formatos y trazabilidad](exportacion_formatos_y_provenance.md) y [CLI, servidor MCP y base de conocimiento](cli_mcp_y_base_de_conocimiento.md).

## 2. Prerrequisitos e insumos {#prerequisites}

1. Disponer de una instalación del paquete con soporte de interfaz gráfica (`PySide6` y `pyqtgraph`), ejecutable mediante `scientific-raw-gui` o `scientific-raw gui`.
2. Contar con un archivo RAW o DNG legible por el adaptador de decodificación (`rawpy` / LibRaw) y, opcionalmente, con un manifiesto de calibración JSON (`*.calibration.json`) o un perfil binario DCP (`*.dcp`).
3. Para aprovechar las capacidades opcionales de agente asistido en la interfaz gráfica, haber iniciado la sesión de servidor MCP local desde la línea de comandos o desde el menú `Agente IA (MCP)`.

## 3. Referencia de controles y parámetros {#ui_controls_reference}

### Distribución principal de la ventana {#layout_areas}

La ventana principal presenta un tamaño inicial de `1360 × 860` píxeles dividido mediante divisores interactivos:

| Zona | Proporción / ubicación | Contenido principal |
|---|---|---|
| Área central izquierda | ~75 % del ancho (`3/4`) | Histograma superior, barra de carta de control, pestañas de visualización/análisis y barra de zoom inferior |
| Panel lateral derecho | ~25 % del ancho (`1/4`) | Área desplazable con el acordeón de 8 secciones numeradas |
| Panel inferior acoplable | Dock inferior (`Consola científica y advertencias`) | Pestañas `Registro de ejecución`, `Advertencias científicas (N)`, `Agente` y botón `Borrar consola` |

### Barra de menús y consola científica {#menus_and_console}

| Menú / control | Acción / comportamiento | Valores o estado inicial |
|---|---|---|
| `Archivo` → `Abrir RAW…` | Igual que el botón de carga de RAW | `Ctrl+O` |
| `Archivo` → `RAW recientes` | Vuelve a cargar uno de los 10 últimos RAW; `Vaciar lista` la borra. Un archivo que ya no existe se avisa y se quita | Desactivado sin historial |
| `Archivo` → `Cargar receta…` / `Guardar receta…` | Igual que los botones de receta | `Ctrl+Shift+O` / `Ctrl+S` |
| `Archivo` → `Procesar y exportar…` | Igual que el botón de exportación; no actúa si está desactivado | `Ctrl+E` |
| `Archivo` → `Salir` | Cierra la ventana | `Ctrl+Q` |
| `Herramientas` → `Procesamiento por lotes...` | Abre el diálogo de lote | `Ctrl+B` |
| `Opciones` → `Preferencias…` | Abre las preferencias | `Ctrl+,` |
| `Vista` → `Consola científica y advertencias` | Muestra u oculta el dock inferior de consola | Visible por defecto |
| `Agente IA (MCP)` → `Activar servidor MCP local` | Inicia o detiene el servidor MCP HTTP embebido en la GUI | Desactivado salvo lanzamiento con `--mcp` |
| `Agente IA (MCP)` → `Seguir al agente` | Expande automáticamente la sección del acordeón enfocada por el agente | Activado (marcado) |
| `Agente IA (MCP)` → `Limpiar resaltados del agente` | Elimina los halos visuales, bordes de color y notas de tooltip aplicadas por herramientas MCP | Acción puntual |
| `Agente IA (MCP)` → `Copiar configuración JSON para cliente MCP` | Copia al portapapeles la configuración `mcpServers` (`command`, `args` en modo `bridge`) para clientes externos | Acción puntual |
| `Agente IA (MCP)` → `Autenticación Knowledge DB...` | Abre el diálogo modal de autenticación remota contra Metron CSK | Desconectado o sesión persistida |
| `Agente IA (MCP)` → `Cerrar sesión Knowledge DB` | Cierra la sesión autenticada remota si existe token activo | Acción puntual |
| `Consola científica` → `Registro de ejecución` | Bitácora cronológica `[HH:MM:SS]` de cargas, validaciones, mediciones y exportaciones | Solo lectura |
| `Consola científica` → `Advertencias científicas (N)` | Lista de avisos sobre compatibilidad, recortes o modos experimentales; el contador `(N)` se actualiza en el título de la pestaña | Contador inicial `0` |
| `Consola científica` → `Agente` | Registro `[HH:MM:SS]` específico de actividad del servidor MCP y ejecución de herramientas | Solo lectura |
| `Borrar consola` | Vacía los cuadros de texto de registro, advertencias y actividad de agente y reinicia el contador de advertencias a `0` | Botón en esquina superior derecha del dock |

### Comportamiento de la ventana {#window_behaviour}

- **Arrastrar y soltar:** soltar un único archivo RAW sobre la ventana, también sobre la imagen o las gráficas, lo carga. Otros archivos o varios a la vez se rechazan.
- **Rueda en el panel lateral:** desplaza el panel. Solo cambia el valor de una lista, casilla numérica o deslizador en el que se haya hecho clic.
- **Cierre:** con una exportación o un lote en curso se pide confirmación (`No` por defecto). Al cerrar, el lote se cancela; la exportación puede quedar sin terminar.
- **Se recuerda entre sesiones**, solo en las preferencias locales del equipo: el tamaño y posición de la ventana y las rutas de los RAW recientes.

### Cancelar una tarea en curso {#cancel_task}

El diálogo de espera tiene dos botones:

- **Cancelar** (o `Esc`): pide la parada. El diálogo indica que está cancelando y se cierra cuando la tarea llega a un punto donde puede parar. Una llamada larga de decodificación, cálculo o GPU no se interrumpe hasta que vuelve, y una tarea sin más puntos de parada termina normalmente. Una exportación cancelada antes de publicar el fichero no lo escribe; si el fichero ya está en su sitio, termina.
- **Cerrar la aplicación:** para una tarea colgada. Pide confirmación (`No` por defecto), guarda las pilas de todos los hilos en `logs/force-quit-<fecha>.txt`, en la carpeta de preferencias que muestra la confirmación, y termina el proceso. Se pierden los ajustes sin guardar y pueden quedar ficheros `.tmp`. Enviar ese registro al informar del cuelgue.

`Esc` nunca cierra la aplicación. Si la propia ventana no responde (no se puede mover el diálogo), ninguno de los dos botones funcionará y hay que terminar el proceso desde el sistema. Los diálogos de lupa y detalle y el lote conservan sus propios botones de cancelación.

### Histograma superior y barra de zoom {#histogram_and_zoom}

Los controles de zoom de Preview y HFP tienen un margen vertical simétrico
para mantenerlos separados de los bordes de la barra.

El histograma ofrece **Imagen completa**, **Selección** (tras medir la carta) y
**HFP** cuando existe una vista de alta fidelidad. Al abrir HFP se selecciona
su histograma automáticamente; se puede volver a los otros ámbitos. HFP usa
todos los píxeles RGB codificados del revelado en el espacio de exportación
capturado al generarla, antes de la conversión a sRGB para pantalla. El selector
de espacio queda fijado mientras se muestra HFP. Los valores fuera de [0, 1]
se contabilizan en los indicadores y se agrupan en los extremos del histograma;
la luminosidad es la combinación ponderada de los canales codificados, no una
medida fotométrica. Si cambia la configuración, **HFP (obsoleta)** identifica
que tanto la vista como su histograma corresponden a la configuración anterior.

La vista rápida superpixel muestra una advertencia amarilla junto a su rótulo inferior; al mantener el cursor sobre ella se indica que utiliza ajustes mínimos. Validación interactiva pendiente.

La franja superior del histograma y los controles de carta mantiene una altura fija. El mensaje de carta reserva dos líneas; si el texto queda recortado, puede leerse completo al mantener el cursor sobre él.

| Control | Ubicación | Opciones y unidades | Función |
|---|---|---|---|
| Selector de canal del histograma | Cabecera del histograma | `Luminosidad`, `RGB`, `R`, `G`, `B` | Selecciona la curva lineal (o multicanal RGB) trazada en 256 bins entre `0` y `255` sobre los datos de vista previa `float32` antes de la compresión visual final |
| `Imagen completa` / `Solo parches medidos` | Botón conmutable en cabecera del histograma | Desactivado hasta medir una carta; al activarse muestra el subconjunto muestreado en parches y marcadores verticales de media por parche | Alterna el alcance del histograma entre toda la imagen y los parches medidos |
| Lectura `<0` y `>1` | Etiqueta informativa (`<0: X.XX%  |  >1: Y.YY%`) | Porcentaje de muestras lineales `< 0.0` y `> 1.0` | Advierte si existen valores negativos tras sustracción/matriz o altas luces por encima de `1.0` en vista previa |
| `Log` | Casilla de verificación en cabecera del histograma | Marcado / Desmarcado (por defecto desmarcado) | Aplica transformación `log10(conteo + 1)` en el eje vertical del histograma |
| Texto `Zoom: N%` | Barra inferior de zoom | Solo lectura; `Zoom: —` sin imagen | Muestra el zoom actual de la imagen (rueda del ratón, arrastre de zoom, botones, selector, redimensionado o MCP). El porcentaje se refiere a píxeles de la imagen mostrada: en `Preview` rápida (superpixel) no son píxeles del RAW. Presente en `Preview`, `HFP` y detalle |
| Botón `-` (`Reducir zoom`) | Barra inferior de zoom | Escalones predefinidos (`20%` a `300%`) | Reduce el zoom un paso respecto al porcentaje actual |
| Selector de zoom | Desplegable en barra inferior | `Ajustar`, `20%`, `30%`, `40%`, `50%`, `60%`, `70%`, `80%`, `90%`, `100%`, `125%`, `150%`, `175%`, `200%`, `250%`, `300%` | Fija el nivel de aumento respecto a píxeles de pantalla (`100%` = relación 1:1) |
| Botón `+` (`Ampliar zoom`) | Barra inferior de zoom | Escalones predefinidos (`20%` a `300%`) | Incrementa el zoom un paso respecto al porcentaje actual |
| `100%` | Botón de acceso directo | `100%` | Centra la vista a escala 1:1 |
| `Ajustar` | Botón de acceso directo | Encuadre completo (`padding = 0.02`) | Ajusta la imagen completa al visor rectangular con proporción bloqueada 1:1 |

### Pestañas centrales y secciones del acordeón lateral {#tabs_and_accordion}

Si falta el paquete opcional de ruido, la medición CFA sigue actualizando los
paneles de color y el histograma; la pestaña Ruido informa de la dependencia
ausente. Véase el playbook de óptica y ruido para instalarla.

La columna derecha tiene un ancho fijo de 340 píxeles lógicos y reserva espacio
para la barra vertical, que permite recorrer las secciones desplegadas sin tapar
sus controles. La barra permanece visible cuando no es necesaria. Si la fuente o
la escala de pantalla requieren más ancho, aparece desplazamiento horizontal.

| Elemento | Etiqueta visible | Función principal |
|---|---|---|
| Pestaña 1 | `Preview` | Lienzo interactivo con relación de aspecto bloqueada 1:1, eje Y invertido (origen superior izquierdo), zoom con rueda/arrastre, inspección por clic y ROI interactivo de carta |
| Pestaña 2 | `Mediciones` | Tabla de 13 columnas por parche medido sobre CFA y conversión RGB/Lab/ΔE00 provisional |
| Pestaña 3 | `Delta-E` | Gráfico de barras CIEDE2000 por parche coloreado con referencia sRGB y resumen estadístico |
| Pestaña 4 | `OECF` | Curvas tonales experimentales (`L*` medido frente a referencia o `log10 Y`), modelo perceptual y comparación de nodos PCHIP |
| Pestaña 5 | `WB` | Desviación de cromaticidad `(Δa*, Δb*)` en parches neutros antes y después del candidato WB |
| Pestaña tras `Ruido` | `Detalle` | Mapa en falso color y estadísticas de energía de detalle; véase [análisis de detalle](analisis_de_detalle.md) |
| Sección 1 | `1. Entrada y Calibración` | Carga de RAW, manifiesto JSON y perfil DCP; modo `strict` / `standard`; datos de cámara (fila `BD:`); validación e inspección |
| Sección 2 | `2. Balance de Blancos y Color` | Origen del color, selección de origen WB (`Evaluador del manifiesto`, `WB medido de carta`, `WB de cámara`), capas DCP y ajuste fino WB de carta |
| Sección 3 | `3. Tono-OECF` | Compensación visual de exposición (`EV`) y `Origen tonal:` (ninguno, curva del perfil o ajuste desde la carta), véase `#tone_source` |
| Sección 4 | `4. Demosaicing` | Selección del algoritmo de interpolación Bayer entre 10 métodos y sus parámetros avanzados dinámicos |
| Sección 5 | `5. Óptica` | Controles de activación y dominio (`CFA` / `RGB`) para aberración cromática lateral (véase alcance en la sección de limitaciones) |
| Sección 6 | `6. Ruido` | Controles de activación, radio y fuerza de reducción de ruido CFA (véase alcance en la sección de limitaciones) |
| Sección 7 | `7. Nitidez` | Enfoque multiescala leve con lupa al 100 %; la vista previa rápida no lo muestra. Véase [enfoque](enfoque_sharpness.md) |
| Sección 8 | `8. Recortar y girar` | Recorte rectangular y giros de 90° de la vista previa y de los archivos exportados. Véase `#user_crop` y `#user_rotation` |
| Sección 9 | `9. Precisión y Ejecución` | Selección de tipo numérico interno de referencia (`float64` o `float32`) |
| Sección 10 | `10. Salida y Exportación` | Formato (`TIFF` / `JPEG`), espacio de color de salida, codificación (`float32` / `uint16` / `uint8`), calidad JPEG; el sidecar de metadatos `<nombre>.json` se escribe siempre |

### Orientación de la toma {#capture_orientation}

La vista previa, `HFP`, `Detalle` y la lupa muestran la imagen **derecha**, según la orientación que la cámara escribió en el RAW. Es automático y no tiene control. El giro es solo de pantalla: los datos, las máscaras, las regiones de carta, los clics y las coordenadas de MCP siguen en orientación de sensor. Si la imagen sale tumbada, la toma no declara su orientación o la declara mal (por ejemplo, cámara apuntando hacia abajo); se corrige con los giros de `8. Recortar y girar`.

### Giros del usuario {#user_rotation}

`8. Recortar y girar` tiene dos botones, `Girar 90° izquierda` y `Girar 90° derecha`, activos con un RAW cargado. El giro se **suma** a la orientación de la toma y vale para la vista previa, `HFP`, `Detalle`, la lupa y los archivos exportados. No se interpola ningún píxel. El panel indica el giro añadido y el tamaño encuadrado antes del reescalado.

Girar no revela ni mide nada de nuevo: la `HFP`, la lupa, los análisis y las mediciones siguen vigentes, y la carta colocada gira con la imagen. El giro se guarda en la receta. Al cargar **otro** RAW vuelve a 0; al recargar el mismo se conserva. No hay giro a otros ángulos ni volteo.

### Recorte {#user_crop}

1. Pulsar `Editar recorte`. La vista rápida muestra la imagen completa, con lo que queda fuera atenuado.
2. Arrastrar los tiradores o el interior del rectángulo. Arrastrar fuera de él desplaza la vista.
3. `Intro` o volver a pulsar `Editar recorte` conserva el resultado; `Esc` deshace los cambios de esa edición.

`Proporción` ofrece `Libre`, `Original`, `1:1`, `3:2`, `4:3`, `5:4` y `16:9`. La proporción sigue la forma que ya tiene el rectángulo (apaisado o vertical); `Intercambiar ancho/alto` la cambia sin girar la foto. En `Libre` hay ocho tiradores; con proporción, las cuatro esquinas. El tamaño mínimo es 16 × 16 px de sensor. `Quitar recorte` vuelve a la imagen completa.

Qué cambia y qué no:

| Función | Con recorte |
|---|---|
| Exportación (TIFF, JPEG, proxy) | Solo el recorte, píxel a píxel igual que en la imagen sin recortar, sin interpolar. El reescalado se refiere al tamaño recortado |
| Vista rápida y `HFP` | Solo el recorte. Con una carta en pantalla se ve la imagen completa con el exterior atenuado |
| Histograma y fracciones de clipping | Solo la zona recortada |
| `HFP` generada antes de cambiar el recorte | Queda obsoleta, porque su histograma contaba otra zona |
| Lupa de nitidez | Llega a toda la imagen; la vista general marca el recorte con línea discontinua |
| Cartas, WB, tono, ruido, MTF/SFR, LCA y pestaña `Detalle` | Sin cambios: imagen completa. Una carta fuera del recorte se mide y no se exporta |

Recortar no revela ni mide nada de nuevo ni acelera el revelado. Al cargar **otro** RAW se quita el recorte. La proporción elegida no se guarda: la receta guarda el rectángulo.

## 4. Flujo operativo paso a paso {#operational_workflow}

1. Abrir la ventana principal ejecutando `scientific-raw-gui` (o `scientific-raw gui`). Por defecto, la aplicación inicia en modo `strict` con demosaicing `malvar2004`, precisión interna `float64`, formato `tiff`, espacio `xyz_d50` y codificación `float32`.
2. Cargar un archivo RAW desde `1. Entrada y Calibración`. Tras cargar el archivo, el sistema ejecuta automáticamente la inspección RAW, actualiza las validaciones de compatibilidad disponibles y programa la vista previa rápida en un hilo secundario.
3. Esperar a que finalice el renderizado rápido (aplicado con retardo anti-rebote de `120 ms` al modificar parámetros de vista previa como EV o WB). Comprobar la resolución en la parte izquierda de la barra inferior y el porcentaje de zoom (`Zoom: N%`) junto a los botones de zoom.
4. Revisar en la cabecera del histograma los indicadores `<0: ...% | >1: ...%` para confirmar si la escena contiene valores negativos (producto de sustracción de negro o transformaciones matriciales) o señales por encima de la unidad antes de la compresión de pantalla.
5. Si se requiere analizar una carta de color o tonos, utilizar la barra de herramientas de carta situada entre el histograma y las pestañas centrales, alternando entre `Preview`, `Mediciones`, `Delta-E`, `OECF` y `WB`.
6. Revisar continuamente la pestaña `Advertencias científicas (N)` en la consola inferior para verificar si existen incompatibilidades de cámara/dominio, falta de manifiesto o bloqueos debidos al modo `strict`.
7. Configurar la salida en `10. Salida y Exportación` y lanzar el revelado completo de producción, que ejecuta el grafo científico completo en segundo plano y genera el informe de procedencia si está marcado.

## 5. Resultados y visualizaciones {#outputs_and_visualizations}

### Vista previa rápida frente a revelado completo {#fast_preview_vs_develop}

| Propiedad | Vista previa rápida en visor (`Preview`) | Revelado completo de exportación |
|---|---|---|
| Precisión y algoritmo | `float32` sobre superpíxel Bayer 2×2 (resolución mitad en ancho y alto) | `float64` (por defecto) o `float32`, usando el algoritmo de demosaicing seleccionado |
| Rango numérico y clipping | Calcula porcentajes reales `< 0.0` y `> 1.0` sobre lineal sRGB antes de recortar para pantalla `uint8` sRGB | Sin clipping interno en pipeline ni en exportación TIFF `float32`; clipping documentado solo en exportación entera (`uint16` / `JPEG uint8`) |
| Efecto del deslizador `EV` | Multiplica por `2^EV` en la vista previa visual (`Preview` e histograma) | No altera el balance numérico ni la ganancia del revelado científico completo de exportación |
| Recortes y diagnóstico | Si hay `WB medido` o `Tonal` de carta aplicado en sesión, los aplica en la vista previa en `standard` | Aplica el candidato WB o tonal de carta únicamente si está activo en sesión bajo modo `standard` y supera las comprobaciones SHA-256 |

### Coordenadas e interacción en el visor {#canvas_interaction}

- Al hacer clic izquierdo sobre el lienzo `Preview`, si existe una imagen cargada, la consola registra el píxel pulsado en coordenadas de la vista previa (superpíxel `2×2`), siempre en orientación de sensor aunque la imagen se muestre derecha.
- La rueda del ratón y el arrastre permiten desplazarse con relación de aspecto `1:1`; la barra de zoom sincroniza automáticamente el porcentaje real de ampliación calculado sobre el ancho visible del visor.

## 6. Criterios de decisión e interpretación {#decision_criteria}

1. **Interpretación del modo `strict` frente a `standard`:** mantener `strict` cuando se exija reproducibilidad científica conservadora; este modo impide aplicar ajustes experimentales de balance o curva tonal procedentes de carta y rechaza combinaciones de calibración incompatibles en el revelado completo. Cambiar a `standard` solo cuando se autorice de forma consciente evaluar o exportar ajustes experimentales o diagnósticos.
2. **Lectura de `<0` y `>1` en el histograma:** valores reducidos cercanos a `0.00%` en `<0` pueden deberse al ruido de lectura alrededor del nivel de negro tras sustraer negro sin recorte, o a colores muy saturados fuera del gamut sRGB lineal al transformar desde XYZ D50. Un porcentaje elevado en `>1` puede indicar altas luces sin comprimir en el archivo RAW o una ganancia de previsualización positiva excesiva.
3. **Verificación del alcance del histograma:** antes de interpretar distribuciones modales tras medir una carta, comprobar si el botón conmutable de la cabecera indica `Imagen completa` o `Solo parches medidos`, pues este último muestra exclusivamente las muestras de los parches válidos junto con líneas verticales correspondientes a su media.

## 7. Errores frecuentes y resolución {#troubleshooting}

| Síntoma observable | Causa probable | Acción de resolución |
|---|---|---|
| La pestaña `Preview` muestra imagen vacía o el zoom marca `Sin imagen` | No se ha cargado todavía ningún archivo RAW válido o falló la decodificación inicial | Verificar en `Registro de ejecución` o en el cuadro de advertencias si el formato del archivo es soportado por `rawpy`; recargar en `1. Entrada y Calibración` |
| El botón `Imagen completa` del histograma está deshabilitado con el mensaje de realizar medición CFA primero | Todavía no se ha ejecutado `Medir CFA` sobre una carta posicionada en la vista previa | Situar o detectar una carta de control y pulsar `Medir CFA` antes de cambiar el alcance del histograma |
| El visor muestra ruido o color verdoso/sin calibrar pese a haber cargado un RAW | No hay manifiesto JSON ni DCP cargado, por lo que la vista previa muestra RGB de cámara normalizado sin transformación colorimétrica | Cargar el manifiesto `*.calibration.json` o el perfil `.dcp` correspondiente en `1. Entrada y Calibración` |
| La ventana bloquea o retrasa brevemente la vista previa al mover el control `EV` | Cada cambio reinicia un temporizador anti-rebote de `120 ms` y recalcula el superpíxel en hilo secundario | Esperar `~0.2 s` a que finalice la tarea en segundo plano tras soltar el control |
| Aparece `Scientific RAW Error` con `ModuleNotFoundError: No module named 'optics_core'` al usar Óptica | El entorno no tiene instalado el paquete local `optics-core` | Desde la raíz del repositorio: `python -m pip install -e packages/optics-core` y reiniciar la aplicación |

Un error inesperado al accionar un control se muestra en un diálogo, en la barra de estado y en la consola (con la traza); la terminal lo conserva también. Antes solo aparecía en la terminal.

## 8. Automatización, alcance y limitaciones {#automation_and_limitations}

El inglés es el idioma por defecto. Con la interfaz en español se traducen los controles, diálogos de espera, avisos y consejos de WB y tono; los mensajes de error que proceden del procesamiento, y cualquier texto sin traducción, aparecen en inglés.

### Automatización disponible {#automation_scope}

- El lanzamiento desde terminal admite `scientific-raw gui --mcp --mcp-host 127.0.0.1 --mcp-port 8766` para arrancar la interfaz con el puente MCP HTTP activo desde el inicio.
- Mediante MCP, un cliente conectado puede consultar `raw-machine://ui/elements`, enfocar secciones del acordeón o pestañas de visualización con `select_gui_tab`, leer el registro de consola con `get_console_logs` y resaltar controles concretos mediante `highlight_ui_elements` sin modificar parámetros científicos.

### Comportamiento verificado, elementos pendientes y limitaciones {#verified_and_limits}

- **Comportamiento verificado:** la vista previa rápida funciona en `float32` por superpíxel `2×2` sin alterar los datos en disco, calcula fracciones `< 0` y `> 1` antes del recorte sRGB `uint8` y sincroniza bidireccionalmente los parámetros con la sesión GUI y el puente MCP cuando está activo.
- **Limitaciones conocidas:**
  - Los archivos recientes, la geometría de la ventana y el arrastrar y soltar son comodidades de la GUI sin herramienta MCP; por MCP se carga con `load_raw_file` indicando la ruta.
  - Las imágenes en pantalla están limitadas a `8 bits` por canal en sRGB para visualización; las métricas radiométricas exactas deben leerse en `Mediciones`, en los gráficos o en el archivo TIFF exportado.
  - Los parámetros de LCA y ruido se propagan a exportación con las restricciones de sus operadores. Las capas DCP activas aún no implementadas impiden cargar una receta que las solicite; no se anuncian como aplicadas.

## Metadatos y recetas de revelado

El resumen de entrada muestra ISO, tiempo y apertura cuando están disponibles. El tiempo se presenta de forma compacta (por ejemplo, `1/250s` o `1s`); si no corresponde aproximadamente a un recíproco entero, se muestra en segundos decimales. Es solo formato visual: MCP conserva `exposure_time_s` en segundos. «Guardar receta» propone el nombre del RAW y permite cambiarlo; el `.recipe` incorpora el CAL como JSON, su texto original para verificar el hash y, si existe, el DCP binario. Sin CAL se puede guardar si el [origen del color](calibracion_json_dcp_y_color.md#color_source) es un DCP o la base de datos: la receta anota entonces el RAW de origen y la cámara.

Al cargar un RAW, Entrada selecciona y valida automáticamente el `.cal` homónimo
de la misma carpeta si existe, y muestra su ruta completa. La ausencia no impide
cargar el RAW; una validación fallida se muestra como error y no produce preview
calibrada hasta corregirla.

«Cargar receta» verifica integridad, compara captura y CAL de sesión y muestra las discrepancias y datos desconocidos. La ventana pide aceptación explícita antes de reemplazar los ajustes de sesión. El campo `payload_sha256` garantiza únicamente integridad estructural frente a corrupción o alteraciones accidentales, no autenticidad criptográfica: cualquiera que edite el archivo `.recipe` y recalcule el hash puede producir un documento válido para carga manual. La autorización se limita a la receta y al RAW revisados; al cambiar de RAW se desactiva y hay que volver a cargar la receta. Los niveles DN siempre proceden del RAW de destino. La coincidencia de metadatos no verifica la iluminación ni la identidad de la unidad. Una receta sin CAL solo puede comparar el modelo de cámara: se rechaza en otro modelo.

La preview, HFP y exportación usan la autorización y los ajustes de carta restaurados. La exposición manual se aplica igual en la vista previa y en la exportación, en modo Calibrated (scientific) y Fine Tuning, sin autorización adicional; requiere un perfil de cámara y no se combina con curva o ganancia tonal de carta. El modelo de ruido del CAL no se transfiere automáticamente a otra captura; el modo MANIFEST en esa situación se rechaza. Si una receta solicita una LUT o curva DCP activa que el revelado todavía no implementa, se rechaza la carga. Una referencia CGATS externa no se incluye en la receta: si la evidencia de carta no apunta al CAL, la ventana lo advierte y los gráficos utilizan la referencia del CAL. El informe de ejecución ya no se ofrece en el panel de salida; MCP mantiene su opción explícita.

Verificado con pruebas sintéticas; la aplicación a imágenes reales y la equivalencia física de distintas capturas siguen sin verificar.

## Dispositivo de cálculo (GPU o CPU) {#compute_device}

`Opciones > Dispositivo de cálculo` (`menu.options.compute`) elige una vez para todos los
procesos: vista previa, HFP, lupa, pestaña Detail, exportación y lotes. El valor inicial es
la GPU; el menú muestra el modelo y la memoria de la tarjeta detectada (la primera de CUDA).
Sin GPU compatible la opción aparece deshabilitada, con el motivo al pasar el ratón, y se
trabaja en CPU. La elección se guarda para las siguientes sesiones y la comparten la
interfaz, la CLI y el servidor MCP del mismo usuario. No forma parte de las recetas ni de
su hash. El registro indica el dispositivo al iniciar y al cambiarlo.

| Etapa | Con GPU |
|---|---|
| Vista previa superpixel: color, exposición y curva | GPU (float32). Con curva tonal de carta o capas `LookTable`/curva del perfil, CPU |
| Reducción de ruido CFA-NLM | GPU (cálculo float32, resultado float64), con cualquier precisión |
| Aberración cromática lateral | GPU (float64), con cualquier precisión |
| Corrección de objetivo por perfil, CAL o manual (exportación y vista previa) | GPU (float64), con cualquier precisión |
| Demosaico Menon, DCB, MLRI, ARI, VNG4, DLMMSE o AHD | GPU (cálculo float64, como en CPU), con cualquier precisión |
| Demosaico bilineal o Malvar, matriz de color y curva de salida | GPU solo con precisión float32; con float64, CPU |
| Enfoque al exportar (ruido y ganancia), con cualquier precisión | GPU; el recorte de la lupa se calcula en CPU |
| Demosaico superpíxel, análisis Detail, medición de cartas y escritura de archivos | CPU (sin implementación en GPU) |

Para otra ejecución sin cambiar la preferencia: variable de entorno
`SCIENTIFIC_RAW_DEVICE=cpu|gpu`, `--backend` en la [CLI](cli_mcp_y_base_de_conocimiento.md)
o `update_parameters(compute_device=...)` por MCP, que vale para el proceso en curso y se
consulta en `get_parameters` (`compute`: preferencia, dispositivo en uso y GPU detectada).

Instalación opcional: `python -m pip install -e ".[gpu]"`, y `".[noise-gpu]"` para el ruido.
Requiere una GPU NVIDIA con driver compatible con CUDA 12.1. Un fallo durante el cálculo en
GPU (por ejemplo, falta de memoria de vídeo) se muestra como error; no se repite en CPU.

**Verificado** en una RTX 4500 Ada con un RAW sintético de 4310×2868, Malvar y reducción de
ruido con modelo manual: exportación float64 en 103,3 s en CPU y 5,1 s en GPU (ruido 100,2 s
y 2,0 s), con diferencia máxima de 4,7e-7 en sRGB codificado. La lupa abre en 3,8 s y la HFP
tarda 5,8 s. Aberración cromática: 3,46 s en CPU y 0,24 s en GPU una vez compilado el
kernel, diferencia máxima 7e-16. La vista previa float32 se había ensayado antes en una RTX
3060 Laptop con un NEF de 24 MP (diferencia máxima 4,8e-7 en RGB lineal). **Pendiente:**
otras GPU y drivers, equipos con varias tarjetas, capturas reales para el ruido en GPU,
sensores mayores y memoria de vídeo insuficiente.

## Origen tonal {#tone_source}

`3. Tono-OECF` → `Origen tonal:` decide de dónde sale el único ajuste tonal del revelado. Las opciones se excluyen entre sí.

| Opción | Valor | Comportamiento |
|---|---|---|
| `Ninguna` | `off` | Sin curva ni ganancia. Valor por defecto |
| `Curva del perfil (.cal / DCP)` | `profile` | Aplica la `ProfileToneCurve` del origen de color activo (parámetro `apply_tone_curve`). Requiere modo Fine Tuning |
| `Carta: curva PCHIP monótona` | `pchip` | Muestra `Estimar Tonal` / `Aplicar` para ajustar la curva con la carta de esta captura |
| `Carta: ganancia escalar (1 parám.)` | `scalar_gain` | Igual, con un único factor |

- `Curva del perfil` se desactiva, con su motivo, si el perfil no tiene curva, el origen de color no entrega sus datos o no se puede leer.
- Elegirla descarta el ajuste de carta aplicado; aplicar un ajuste de carta desactiva la curva del perfil.
- La curva del `.cal` se ajustó con una captura concreta: en otra con distinta exposición o velo puede no ser adecuada.
- MCP: `get_parameters` informa `tone_source` y `tone_sources`; `update_parameters(apply_tone_curve=true)` elige la curva del perfil; `diagnose_chart_tone` selecciona la fuente de carta, sustituyendo a la del perfil.
- Verificado con pruebas automáticas; pendiente la validación visual sobre distintas capturas.
