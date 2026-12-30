# Óptica, reducción de ruido CFA, precisión y ejecución por tiles {#optics_noise_precision_tiles}

## Corrección LCA {#lca}

En `5. Óptica`, active el botón **Corrección LCA Automatica**, desactivado inicialmente. El análisis se ejecuta en el mosaico Bayer normalizado, después de la radiometría y antes del demosaicing, y conserva las dos fases verdes. La pestaña **LCA**, situada después de WB, representa los desplazamientos proyectados sobre las normales de bordes aceptados; los marcadores de después corresponden a regiones que pudieron volver a medirse. Una línea horizontal destacada señala el cero, ausencia de desplazamiento proyectado en esa dirección. Las tarjetas muestran estado, recuento y RMS anterior y posterior de la verificación. La vista previa utiliza float32; el revelado recalcula el ajuste con la precisión seleccionada y su resultado puede diferir.

Al activar o desactivar el botón, la preview se actualiza desde el RAW original. Si la estimación acepta el ajuste, superpixel reconstruye el CFA corregido en la misma operación; la barra de estado indica `LCA aplicada`, o `LCA no aplicada` con el motivo cuando no se acepta. El resultado previo puede seguir visible mientras se calcula el nuevo. La evidencia local se indica expresamente. Esta vista rápida no certifica que el demosaicing y la precisión elegidos para la exportación produzcan exactamente la misma imagen.

La exportación con LCA requiere bilineal o Malvar, cuyos soportes de propagación de invalidez están implementados. Los otros demosaicers se rechazan hasta verificar sus soportes. Se necesitan niveles negros y blancos explícitos por plano, área visible Bayer completa y fases verdes radiométricamente comparables. La etapa no ecualiza verdes. El operador selecciona y valida un modelo radial a partir de bordes; si no hay evidencia suficiente o falla la verificación, conserva los datos y registra el motivo. El conjunto de verificación participa en la aceptación y no es una validación independiente final.

Para `INSUFFICIENT_COVERAGE`, la pestaña indica el número de bordes, sectores de la imagen, radio máximo normalizado a la esquina más alejada y sensibilidad radial máxima. En el modo global se requieren al menos 12 bordes por defecto, 4 de 8 sectores y sensibilidad 0.12. Un radio máximo inferior a 0.65 genera `LOW_RADIAL_COVERAGE` en vez de bloquear: se limita el modelo a escala lineal por canal y la extrapolación se identifica como evidencia local. La aceptación sigue requiriendo las comprobaciones del modelo y la verificación posterior. Los puntos del gráfico son mediciones aceptadas, no garantía de cobertura: una carta concentrada cerca del centro puede aportar muchos bordes sin describir la lente en el resto del encuadre.

La máscara de invalidez se conserva y propaga durante el procesamiento, pero no se exporta como imagen auxiliar. El informe de exportación incluye la fracción inválida y advierte si es no nula; el TIFF científico también registra la fracción en sus metadatos. Esa estadística no permite recuperar la localización de los píxeles afectados. Los valores originales usados como respaldo donde falta soporte se marcan inválidos en memoria. El modelo anterior CFA/RGB se ha retirado sin migración; no existe corrección RGB en esta versión.

La API `optics.lca_cfa@2.0.0` admite modos `auto`, `auto_roi`, `manual` y `profile`, interpoladores `bilinear`, `catmull_rom` y `lanczos3`, perfil explícito y configuración del estimador. En ROI limitada la extrapolación requiere `allow_roi_extrapolation=True` y solo proporciona evidencia local. La GUI ofrece el modo automático global; los demás modos requieren API. La medición usa un proxy float32 incluso con entrada float64. Una captura real se ha ensayado de forma exploratoria; GPU y una campaña física independiente siguen sin validar. No corrige aberración longitudinal ni purple fringing. El análisis y sus resultados están en [integración LCA](../analysis/analisis_integracion_lca_0.1.0.md).

## Panel Óptica: perfil de lente, Aberración y Distorsión {#lca_manual}

En `5. Óptica`, arriba, lo común: el selector elige el objetivo y el icono de base de datos a su lado (**Cargar perfiles de lente**) descarga o lee los de la cámara del RAW. Debajo, una línea dice si el `.cal` trae una lente utilizable. Las dos pestañas eligen su origen por separado, y **Aplicar correcciones ópticas** (botón, apagado al empezar) activa todo lo elegido, incluida la LCA automática. Con él apagado se puede seguir ajustando.

**Aberración**: Desactivada, **Automática** (estimada de la imagen), **Perfil de lente**, **.cal** o **Manual**. Perfil de lente y .cal solo se habilitan si traen la corrección. Automática y Manual actúan sobre el mosaico y exigen demosaico bilineal o Malvar.

En Manual, **Rojo** y **Azul** son el desplazamiento radial en la esquina más alejada; **Términos avanzados** añade r³ y r⁵ (entre -20 y 20). **Estimar** rellena los campos con el análisis automático; si no hay estimación válida no cambia nada. **Cargar perfil** / **Cargar .cal** los rellenan a partir del perfil: es una aproximación, porque el perfil corrige después del demosaico y el ajuste manual antes. La vista previa va a media resolución: un halo inferior a un píxel solo se aprecia en la imagen exportada.

**Distorsión** (incluye el viñeteado): Desactivada, **Perfil de lente**, **.cal** o **Manual**, con las casillas **Distorsión** y **Viñeteado** (ver [Manual](#lens_manual)).

MCP: `lens_id`, `lens_source` (geometría), `tca_source` (aberración del perfil; `lens_source` sigue a la geometría), `lca_enabled`, `lca_method`, `lca_red_1/3/5`, `lca_blue_1/3/5`, `optics_apply`, `estimate_manual_lca` y `copy_manual_lens` (`target`: `distortion` o `aberration`). Pedir `lca_enabled` o `lens_enabled` por MCP activa `optics_apply`. La receta guarda los números. Sin validación con una aberración medida en un objetivo real.

## Geometría y viñeteado a mano {#lens_manual}

En la pestaña **Distorsión**, origen **Manual**. No pide objetivo, focal ni conexión.

- **Distorsión k1, k2, k3** (r², r⁴, r⁶): `k1 < 0` corrige barril. **Tangencial p1, p2**, **Centro X/Y** y **Escala** (>1 amplía). El centro solo actúa si hay otro término.
- **Caída r², r⁴**: viñeteado; bajo cero aclara las esquinas. Una combinación que anule la luz en las esquinas se rechaza con `MANUAL_VIGNETTING_TOO_STRONG`.
- Radios relativos a la semidiagonal. Con todo a cero no se aplica nada.
- **Mostrar cuadrícula** es solo visual. Al arrastrar un deslizador la vista previa es un borrador (media resolución, bilineal).
- **Cargar .cal** / **Cargar perfil** parten de un perfil. Los Adobe rectilíneos se convierten término a término; los Lensfun y ojo de pez se ajustan y el aviso `APPROXIMATED_MAX_ERROR_…_PX` dice cuánto se desvían como máximo en píxeles. El término r⁶ del viñeteado se descarta (`VIGNETTING_R6_TERM_DROPPED`).
- Con una carta colocada la vista previa muestra solo el viñeteado y el panel lo avisa.

Los valores se borran al abrir un RAW de otra cámara u objetivo. La cuadrícula y el borrador no se exponen por MCP. Ajustar a ojo no es una calibración.

## Corrección de objetivo por perfil {#lens_profile}

**Origen de la lente** {#lens_source}. Cada pestaña elige su origen (ver [el panel](#lca_manual)). Los que no sirven a la captura aparecen deshabilitados y el motivo se escribe bajo el selector de objetivo (CAL sin lente, de otra cámara, tamaño o focal, no medido en RAW; datos de cámara sin descargar). MCP y lote: `lens_source` (`auto`, `cal`, `catalog`, `manual`) y `tca_source`; MCP `get_parameters` informa `lens_sources`.

En `5. Óptica`: pulse **Cargar objetivos del catálogo** y elija su objetivo; el selector es también el buscador (escriba varias palabras en cualquier orden, p. ej. `micro 105`). No hay objetivo preseleccionado: varios comparten el mismo nombre EXIF, así que la elección es suya. **Aplicar corrección del objetivo** está desactivado hasta que lo marque: cargar un CAL o elegir un objetivo no corrige nada. Sirve también para comparar con la imagen capturada.

Solo aparecen objetivos con datos para la cámara y, con **Solo objetivos para N mm** activado, los que por su nombre admiten la focal de la toma. El estado indica cuánto cambia la toma completa (desplazamiento máximo en píxeles y aclarado máximo) o avisa en ámbar de que la imagen no se ha corregido. Cambios de pocos píxeles solo se ven ampliando la vista. Si cambia la cámara o el nombre EXIF del objetivo al abrir otro RAW, la elección se borra.

Los perfiles proceden de la base de datos (Adobe y, si no lo hay para esa focal, Lensfun; el informe JSON indica cuál); el estado de la sección dice qué correcciones se aplicaron y por qué falta alguna. La focal se interpola entre puntos calibrados y nunca se extrapola. Sin distancia de enfoque en el EXIF se usa la calibración más lejana (`FOCUS_DISTANCE_UNKNOWN_FARTHEST_USED`). La apertura fuera de rango se mantiene en el extremo (`APERTURE_HELD_AT_END`).

La corrección se hace después del demosaico y antes del color, con un solo remuestreo. Los píxeles cuyo origen cae fuera de la toma quedan en negro y marcados como inválidos; no hay autoescalado. No se combina la TCA del perfil con la corrección LCA automática (`DUPLICATE_CORRECTION`). No se leen ni aplican opcodes DNG.

Mientras haya una carta colocada, la vista previa no aplica distorsión ni TCA, porque las posiciones de la carta se leen en el RAW. El primer intento de colocar o detectar una carta con la corrección visible la oculta; repita la acción. La exportación corrige siempre.

La consulta envía solo marca y modelo de cámara e id del objetivo; las respuestas se guardan y se reutilizan sin volver a conectar (véase [datos de cámara](#camera_data)). La receta conserva todas las calibraciones del objetivo elegido, así que se puede repetir sin caché ni red.

**Lente medida del CAL.** Si el CAL cargado trae la lente medida en camera-calibrations, se usa con el origen **Automático** o **.cal**, sin cargar el catálogo y sin red. En Automático, con un objetivo del catálogo elegido, lo que trae el CAL (la distorsión y, si se midió en RAW, la aberración cromática) tiene prioridad y el resto sigue viniendo del catálogo; sin red se aplica solo lo del CAL. Se usa únicamente si coinciden cámara, tamaño de imagen y focal (±2 %); si no, se indica el motivo (`CAL_LENS_OTHER_CAMERA`, `CAL_LENS_OTHER_SIZE`, `CAL_LENS_OTHER_FOCAL`, `FOCAL_LENGTH_UNKNOWN`, `CAL_LENS_NOT_FOR_RAW` si se ajustó con JPEG o TIFF). `LENS_NAME_DIFFERS_FROM_EXIF` avisa de que el nombre del objetivo no coincide con el EXIF; compruebe que es el mismo. Sigue valiendo que un CAL solo se aplica a su captura, salvo receta con autorización. CLI: `develop --manifest x.cal --lens-id cal`. MCP: `lens_id="cal"`; `list_lens_profiles` informa `cal_lens`. La receta guarda las calibraciones aplicadas.

Limitaciones: comprobado contra las ecuaciones publicadas, no contra la librería Lensfun ni el software de Adobe, ni contra mediciones del objetivo; Adobe y Lensfun pueden diferir varios píxeles en un mismo objetivo. Solo CPU: unos 15 s en 12 Mpx a float64.

## Datos de cámara descargados {#camera_data}

Los perfiles de ruido y de objetivo se descargan una vez y se reutilizan: solo se conecta si falta la copia o está dañada, o si se pide actualizar. La copia no caduca. En `1. Entrada y Calibración`, junto a **Origen del color** hay dos iconos: la base de datos (**Descargar** / **Actualizar**, según haya copia) y la base de datos con aspa (**Sin red**, resaltado cuando está activo). Debajo se muestra la fecha de descarga. **Actualizar** vuelve a descargar los datos de la cámara y los de los objetivos ya usados, y si falla conserva la copia anterior. **Sin red** impide cualquier conexión durante la sesión; para fijarlo, `SCIENTIFIC_RAW_PROFILES_OFFLINE=1`. Sin red y sin copia, el ruido queda sin perfil de catálogo y la corrección de objetivo indica `CATALOG_OFFLINE_NOT_CACHED`. Descargar o actualizar no aplica nada. En Windows la copia se guarda cifrada para el usuario actual (DPAPI), sin claves que gestionar; las copias en JSON plano anteriores se siguen leyendo. No protege frente a programas del mismo usuario, las recetas siguen en claro y en otros sistemas la caché no se cifra.

CLI: `scientific-raw profiles <raw>` muestra el estado y con `--update` (y `--lens-id`) descarga de nuevo; `develop` y `lens-list` admiten `--offline-profiles`. MCP: `get_camera_data_status`, `update_camera_data` y `set_catalog_offline`.

### Datos en la receta {#recipe_camera_data}

Al guardar una receta (1.4.0; guarda también `lens_source`) se incluyen los datos que usan los ajustes: todos los perfiles de ruido de la cámara si la reducción toma el catálogo, y todas las calibraciones del objetivo elegido. Al cargarla, se usan esos datos sin consultar caché ni red, también en otra toma de la misma cámara con distinto ISO, focal o apertura. **Actualizar** no los sustituye: para usar datos nuevos, parta del CAL y guarde otra receta. Si se cambia de objetivo, el nuevo se consulta en el catálogo. Si el catálogo no se puede leer al guardar, la receta no se guarda. Si el [origen del color](calibracion_json_dcp_y_color.md#color_source) es la base de datos, la receta incluye también ese perfil y no necesita un CAL.

Verificado con respuestas sintéticas; sin revisión visual de estos controles.

## Ruido CFA {#noise}

La reducción se configura en `6. Ruido` y la gobierna el modo de `1. Entrada y Calibración`: en
**Fine Tuning** se aplica al revelar y en **Calibrated (scientific)** no se aplica nunca (un aviso lo indica y los
controles quedan deshabilitados). La GUI, MCP y los lotes la omiten en ese modo; la CLI y el motor rechazan la petición con `CORRECTION_NOT_AUTHORIZED` (en la CLI, **Fine Tuning** es `--mode standard`). No hay casilla de autorización; **Intensidad** 0 deja los datos sin
tocar. Cuando la GUI valida un CAL con un modelo de ruido reconocido, selecciona el origen Manifiesto.
La ventana de espera no incluye
un botón de cancelación. MCP conserva `get_export_status` y
`cancel_export_noise` para solicitar la cancelación cooperativa de la etapa de
ruido de una exportación GUI; esto no activa ni desactiva el filtro.

Los selectores de origen y backend se adaptan al ancho disponible del panel;
sus opciones y valores siguen siendo accesibles en el desplegable.

En `6. Ruido`, seleccione origen, intensidad, radio par, tamaño de parche y h. CPU o GPU se elige para toda la aplicación en `Opciones > Dispositivo de cálculo` (véase [dispositivo](espacio_de_trabajo_y_previsualizacion.md#compute_device)). El **Origen** ofrece **Automático** (por defecto), **.cal**, **Base de perfiles de cámara** y **Manual**. Al cargar un CAL no cambia el origen elegido; si su modelo de ruido es de la captura abierta se representa su curva. Las opciones que no pueden servir a la captura aparecen deshabilitadas y el motivo se escribe bajo el selector (CAL de otra captura o sin modelo, datos de cámara sin descargar, sin perfil para el ISO o el modo de sensor). El modelo se utiliza sin exigir evidencia adicional, dentro de su rango utilizable. Los campos sigma son para el origen manual. La corrección se aplica solo en modo calibrated.

Los valores manuales se agrupan bajo **Sigmas** en dos columnas (R, G1, G2 y B) y bajo **Señal** (Mínima y Máxima). Las cajas van en dos columnas; **Radio** debe ser par y **Bloque** impar.

El diagnóstico de ruido requiere el paquete local `sensor-noise-core`. Si no está instalado, la pestaña Ruido y el estado MCP indican el error; la medición CFA, los demás paneles y la selección del histograma continúan disponibles. Desde la raíz del repositorio se puede instalar con `python -m pip install -e packages/sensor-noise-core` en el entorno de la aplicación.

La pestaña **Ruido**, después de LCA, muestra el modelo y las mediciones de la secuencia neutral del catálogo. Sitúe la carta y pulse Medir CFA para obtener la medición base; en modo Fine Tuning pulse **Evaluar en carta** para comparar las mismas máscaras antes y después. Se filtran recortes locales con halo, no la imagen completa. La tabla muestra media, sigma y ΔSNR espacial por fase; no mide ruido temporal aislado ni acredita preservación de detalle o rango dinámico físico. Los cambios de datos o parámetros invalidan la evaluación. La vista previa no aplica denoising; el revelado sí lo aplica a la imagen completa en modo Fine Tuning.

Los modelos `estimated` de manifiestos anteriores se usan para la misma captura dentro de su rango observado si no existe rango utilizable; el informe identifica ese caso como `OBSERVED_RANGE_USED`. El historial de decodificación RAW se admite antes de la normalización, pero las correcciones anteriores a la medición siguen rechazándose.

Fuente externa (perfil genérico DNG/Adobe): en AUTO el orden es manifiesto compatible → perfil externo → bypass. El perfil (marca, modelo, ISO, denominador DNG, canales `S`/`O`, reducción de ruido aplicada, equivalencia del mosaico) lo aporta la base de datos de perfiles de cámara (véase [Perfiles de cámara](#noise_catalog)) y queda escrito en la receta como `external_profile`. Se transporta con `a=S·g` y `b=O·g²`, `g=D_dng/D_ours`; se rechaza si la marca, el modelo o el ISO no coinciden exactamente, si hubo reducción de ruido o si el mosaico no es equivalente, y los datos opcionales desconocidos se registran como advertencia. El informe lo identifica como `external_adobe` y `EXTERNAL_NOT_MEASURED_ON_CAPTURE`; no es una medición de la captura. Si el CAL trae `NOISE_B_NOT_IDENTIFIED:<fase>` y hay perfil externo, solo `b` de esas fases se toma del perfil (`manifest_mixed`, `B_FROM_EXTERNAL_ADOBE`); sin perfil se usa el modelo medido en su rango observado (`B_NOT_IDENTIFIED_NO_EXTERNAL`). Evidencia y límites: `docs/analysis/ruido_fuente_externa_evidencia.md`.

### Perfiles de cámara {#noise_catalog}

En **Automático**, la GUI, el lote y MCP usan los datos de cámara ya descargados (o los que trae la receta) sin conectar. La descarga se hace con **Descargar datos de cámara**. Permitir además que el revelado los descargue, o usar solo la base, se pide así: en CLI, `develop --mode standard --denoise --denoise-catalog` o `--denoise-source EXTERNAL` (sin `--denoise-catalog`, la CLI no consulta la base en AUTO); en lote, los parámetros `denoise_catalog` y `denoise_source` de la receta; en MCP, los mismos nombres en la actualización de parámetros. Al servicio solo se envían la marca y el modelo de la cámara.

El origen **.cal** usa solo el CAL: si no identifica `b`, no se toma de la base. En Automático, el CAL de la misma captura sigue mandando y el perfil solo aporta `b` en las fases que no lo identifican; sin CAL aplicable se usa el perfil completo. Si hay varios candidatos, se consideran los de dominio compatible y tamaño más próximo al de la captura; solo se usa uno si todos dan los mismos coeficientes y denominador. No se interpola entre ISO: sin una única respuesta para el modo de sensor y el ISO exactos no se aplica ninguno y el informe indica el motivo en `catalog.reason` (aviso `NOISE_CATALOG_PROFILE_UNAVAILABLE`). La profundidad de bits se toma de la captura o, si falta, se deduce del nivel de blanco (`bit_depth_source`). La respuesta descargada se reutiliza sin conectar (`origin = cache`; `network` al descargarla y `recipe` cuando procede de la receta cargada).

La dirección se cambia con `SCIENTIFIC_RAW_PROFILES_URL` y la caché con `SCIENTIFIC_RAW_PROFILES_CACHE`. Los perfiles proceden de Adobe DNG Converter, no de una medición de la cámara, y no tienen validación física. No se lee todavía el `NoiseProfile` incluido en un DNG.

La referencia CPU usa float64; la GPU CUDA usa operaciones float32 con salida float64 y es el dispositivo por defecto cuando se detecta (véase [dispositivo](espacio_de_trabajo_y_previsualizacion.md#compute_device)); sin ella se calcula en CPU. Un fallo durante el cálculo en GPU no se repite en CPU. El procesado por tiles conserva fases y máscaras mediante halo, con límites explícitos de salida, píxeles por tile y VRAM. Las comparaciones CPU/GPU se han ensayado con datos sintéticos, no acreditan precisión física ni todas las cámaras. Véase [evidencia E6–E7](../analysis/ruido_e6_e7_evidencia.md).

## Precisión y tiles {#precision_tiles}

La sección `8. Precisión` selecciona float64 o float32 para revelado. `execute_tiled_bayer_to_rgb` acepta dimensiones de tile pares y positivas, halo par no negativo, `MemoryBudget`, cancelación y salida `memmap` opcional. `develop_frame_service` y `develop_raw_service` aceptan `memory_budget` (o usan el `MemoryBudget` por defecto) y comprueban la memoria pico estimada antes de reservar archivos `memmap` o ejecutar CFA-NLM, demosaicing y transformaciones de color, propagando el presupuesto por contexto (`active_memory_budget`) al ejecutor y a `_demosaic_tiled`. En demosaicing integrado, bilineal y Malvar se calculan siempre por tiles de 512 px repartidos en hasta 8 hilos de CPU, con resultado idéntico al de imagen completa; a partir de 25 MP la API de revelado escribe además la salida de Malvar en un archivo `memmap` único por ejecución (`mkstemp`, excluido del hash `recipe_sha256`), cerrando el descriptor subyacente antes de eliminarlo cuando deja de ser necesario o ante fallo/cancelación. Los demás algoritmos siguen en un solo hilo y sin tiles. La curva de salida (TRC) de imágenes grandes también se reparte entre hilos. El remuestreo LCA se divide en bloques, pero la estimación completa no tiene todavía presupuesto de memoria ni cancelación integrados. No se debe extrapolar el rendimiento sintético a sensores grandes. Qué etapas usan la GPU en vista previa, exportación y lotes se indica en [dispositivo de cálculo](espacio_de_trabajo_y_previsualizacion.md#compute_device).

## Automatización y errores {#automation}

La API de revelado acepta `lca_enabled` y `lca_options`; GUI y MCP transmiten ese estado. MCP acepta únicamente `lca_domain="cfa"`: `get_lca_diagnostics` devuelve el último resultado de preview y `analyze_lca` ejecuta un análisis independiente sin modificar la sesión, con modo, ROI, perfil, configuración, interpolador y precisión explícitos. `develop_and_export` acepta `lca_options` para aplicar esos modos en una exportación concreta; una ROI limitada requiere autorización de extrapolación. `select_gui_tab` admite `lca`. La CLI existente no ofrece aún un interruptor LCA. El informe de receta incluye el estado, parámetros, observaciones y fracción inválida. `UNSUPPORTED_INPUT` al combinar LCA con otro demosaicer requiere seleccionar bilineal o Malvar. `INSUFFICIENT_FEATURES`, `INSUFFICIENT_COVERAGE` o `VALIDATION_FAILED` indican que no se ha aplicado el ajuste, no que la lente carezca de aberración. Para el flujo de salida véase [exportación y procedencia](exportacion_formatos_y_provenance.md).
