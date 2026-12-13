# Óptica, reducción de ruido CFA, precisión y ejecución por tiles {#optics_noise_precision_tiles}

## Corrección LCA {#lca}

En `5. Óptica`, active el botón **Corrección LCA Automatica**, desactivado inicialmente. El análisis se ejecuta en el mosaico Bayer normalizado, después de la radiometría y antes del demosaicing, y conserva las dos fases verdes. La pestaña **LCA**, situada después de WB, representa los desplazamientos proyectados sobre las normales de bordes aceptados; los marcadores de después corresponden a regiones que pudieron volver a medirse. Una línea horizontal destacada señala el cero, ausencia de desplazamiento proyectado en esa dirección. Las tarjetas muestran estado, recuento y RMS anterior y posterior de la verificación. La vista previa utiliza float32; el revelado recalcula el ajuste con la precisión seleccionada y su resultado puede diferir.

Al activar o desactivar el botón, la preview se actualiza desde el RAW original. Si la estimación acepta el ajuste, superpixel reconstruye el CFA corregido en la misma operación; la barra de estado indica `LCA aplicada`, o `LCA no aplicada` con el motivo cuando no se acepta. El resultado previo puede seguir visible mientras se calcula el nuevo. La evidencia local se indica expresamente. Esta vista rápida no certifica que el demosaicing y la precisión elegidos para la exportación produzcan exactamente la misma imagen.

La exportación con LCA requiere bilineal o Malvar, cuyos soportes de propagación de invalidez están implementados. Los otros demosaicers se rechazan hasta verificar sus soportes. Se necesitan niveles negros y blancos explícitos por plano, área visible Bayer completa y fases verdes radiométricamente comparables. La etapa no ecualiza verdes. El operador selecciona y valida un modelo radial a partir de bordes; si no hay evidencia suficiente o falla la verificación, conserva los datos y registra el motivo. El conjunto de verificación participa en la aceptación y no es una validación independiente final.

Para `INSUFFICIENT_COVERAGE`, la pestaña indica el número de bordes, sectores de la imagen, radio máximo normalizado a la esquina más alejada y sensibilidad radial máxima. En el modo global se requieren al menos 12 bordes por defecto, 4 de 8 sectores y sensibilidad 0.12. Un radio máximo inferior a 0.65 genera `LOW_RADIAL_COVERAGE` en vez de bloquear: se limita el modelo a escala lineal por canal y la extrapolación se identifica como evidencia local. La aceptación sigue requiriendo las comprobaciones del modelo y la verificación posterior. Los puntos del gráfico son mediciones aceptadas, no garantía de cobertura: una carta concentrada cerca del centro puede aportar muchos bordes sin describir la lente en el resto del encuadre.

La máscara de invalidez se conserva y propaga durante el procesamiento, pero no se exporta como imagen auxiliar. El informe de exportación incluye la fracción inválida y advierte si es no nula; el TIFF científico también registra la fracción en sus metadatos. Esa estadística no permite recuperar la localización de los píxeles afectados. Los valores originales usados como respaldo donde falta soporte se marcan inválidos en memoria. El modelo anterior CFA/RGB se ha retirado sin migración; no existe corrección RGB en esta versión.

La API `optics.lca_cfa@2.0.0` admite modos `auto`, `auto_roi`, `manual` y `profile`, interpoladores `bilinear`, `catmull_rom` y `lanczos3`, perfil explícito y configuración del estimador. En ROI limitada la extrapolación requiere `allow_roi_extrapolation=True` y solo proporciona evidencia local. La GUI ofrece el modo automático global; los demás modos requieren API. La medición usa un proxy float32 incluso con entrada float64. Una captura real se ha ensayado de forma exploratoria; GPU y una campaña física independiente siguen sin validar. No corrige aberración longitudinal ni purple fringing. El análisis y sus resultados están en [integración LCA](../analysis/analisis_integracion_lca_0.1.0.md).

## Ruido CFA {#noise}

La reducción se configura y autoriza en `6. Ruido`. Cuando la GUI valida un
CAL con un modelo de ruido reconocido, selecciona el origen Manifiesto; la
corrección requiere marcar `Autorizar CFA-NLM`. La ventana de espera no incluye
un botón de cancelación. MCP conserva `get_export_status` y
`cancel_export_noise` para solicitar la cancelación cooperativa de la etapa de
ruido de una exportación GUI; esto no activa ni desactiva el filtro.

Los selectores de origen y backend se adaptan al ancho disponible del panel;
sus opciones y valores siguen siendo accesibles en el desplegable.

En `6. Ruido`, seleccione origen, intensidad, radio par, tamaño de parche, h y CPU o GPU. Al cargar un manifiesto que contiene modelo de ruido se selecciona Manifiesto y se representa su curva; el RAW debe coincidir con `source_capture.sha256`. El modelo se utiliza sin exigir evidencia adicional, dentro de su rango utilizable. Los campos sigma son para el origen manual. La corrección está inicialmente desactivada y requiere la autorización explícita del control.

Los valores manuales se agrupan bajo **Sigmas** en dos columnas (R, G1, G2 y B) y bajo **Señal** (Mínima y Máxima). El control **Autorizar CFA-NLM** habilita la reducción; **Radio** debe ser par y **Bloque** impar.

El diagnóstico de ruido requiere el paquete local `sensor-noise-core`. Si no está instalado, la pestaña Ruido y el estado MCP indican el error; la medición CFA, los demás paneles y la selección del histograma continúan disponibles. Desde la raíz del repositorio se puede instalar con `python -m pip install -e packages/sensor-noise-core` en el entorno de la aplicación.

La pestaña **Ruido**, después de LCA, muestra el modelo y las mediciones de la secuencia neutral del catálogo. Sitúe la carta y pulse Medir CFA para obtener la medición base; active la reducción y pulse **Evaluar en carta** para comparar las mismas máscaras antes y después. Se filtran recortes locales con halo, no la imagen completa. La tabla muestra media, sigma y ΔSNR espacial por fase; no mide ruido temporal aislado ni acredita preservación de detalle o rango dinámico físico. Los cambios de datos o parámetros invalidan la evaluación. La vista previa no aplica denoising; el revelado sí lo aplica a la imagen completa cuando está autorizado.

Los modelos `estimated` de manifiestos anteriores se usan para la misma captura dentro de su rango observado si no existe rango utilizable; el informe identifica ese caso como `OBSERVED_RANGE_USED`. El historial de decodificación RAW se admite antes de la normalización, pero las correcciones anteriores a la medición siguen rechazándose.

La referencia CPU usa float64; GPU CUDA es opcional, explícita y usa operaciones float32 con salida float64. No existe cambio automático de backend. El procesado por tiles conserva fases y máscaras mediante halo, con límites explícitos de salida, píxeles por tile y VRAM. Las comparaciones CPU/GPU se han ensayado con datos sintéticos, no acreditan precisión física ni todas las cámaras. Véase [evidencia E6–E7](../analysis/ruido_e6_e7_evidencia.md).

## Precisión y tiles {#precision_tiles}

La sección `7. Precisión` selecciona float64 o float32 para revelado. `execute_tiled_bayer_to_rgb` acepta dimensiones de tile pares y positivas, halo par no negativo, `MemoryBudget`, cancelación y salida `memmap` opcional. En demosaicing integrado, Malvar usa tiles automáticamente a partir de 25 MP; otros algoritmos no tienen esa garantía. El remuestreo LCA se divide en bloques, pero la estimación completa no tiene todavía presupuesto de memoria ni cancelación integrados. No se debe extrapolar el rendimiento sintético a sensores grandes. El backend de producción conectado es CPU; CUDA no está verificado.

## Automatización y errores {#automation}

La API de revelado acepta `lca_enabled` y `lca_options`; GUI y MCP transmiten ese estado. MCP acepta únicamente `lca_domain="cfa"`: `get_lca_diagnostics` devuelve el último resultado de preview y `analyze_lca` ejecuta un análisis independiente sin modificar la sesión, con modo, ROI, perfil, configuración, interpolador y precisión explícitos. `develop_and_export` acepta `lca_options` para aplicar esos modos en una exportación concreta; una ROI limitada requiere autorización de extrapolación. `select_gui_tab` admite `lca`. La CLI existente no ofrece aún un interruptor LCA. El informe de receta incluye el estado, parámetros, observaciones y fracción inválida. `UNSUPPORTED_INPUT` al combinar LCA con otro demosaicer requiere seleccionar bilineal o Malvar. `INSUFFICIENT_FEATURES`, `INSUFFICIENT_COVERAGE` o `VALIDATION_FAILED` indican que no se ha aplicado el ajuste, no que la lente carezca de aberración. Para el flujo de salida véase [exportación y procedencia](exportacion_formatos_y_provenance.md).
