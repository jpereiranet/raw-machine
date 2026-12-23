# Proyecto de implantación: datos predeterminados de cámara

Estado: **propuesta, sin implementar**. Fecha: 2026-12-23. Objetivo: descargar datos básicos de una cámara, conservarlos en caché cifrada y permitir aplicar explícitamente color, ajustes ópticos y ruido en raw-machine. La API prevista está en `https://c-profiles.labs.jpereira.net/`; la URL será configurable. Esta propuesta no modifica el orden de hitos científicos ni declara aprobados H03/H05/H06/H07.

## 1. Situación verificada y dependencias

- Los botones existentes `Save recipe` y `Load recipe` están en `gui/widgets/chart_controls.py`. La sección de ruido dispone de `AUTO`, `MANIFEST` y `MANUAL`; el operador tiene una vía experimental para perfiles externos, todavía sin control GUI/MCP. Su contrato exige comprobaciones de identidad, ISO y dominio; no equivale a admitir cualquier perfil.
- El playbook de óptica documenta LCA y un modo de perfil mediante API, pero no demuestra compatibilidad con los modelos ópticos de la base ni una corrección geométrica integrada. La aplicación no debe presentar como aplicados parámetros que el núcleo no consuma.
- El OpenAPI guardado y la respuesta real de la Nikon D610 documentan `camera-profile-bundle/0.1`: la primera respuesta contiene cuerpo, catálogo de lentes y `optical_profiles`, pero **no hay endpoint de detalle de lente**. En el ejemplo D610 hay 1.019 lentes, cero perfiles de color, cero de ruido y cero ópticos; la cobertura está filtrada. Eso no prueba que la cámara carezca de perfiles en la base. El servidor actual no proporciona radiometría y su cobertura depende de derechos; no se puede prometer datos aplicables para todas las cámaras.
- `raw-machine` consume `.cal` final con validación y vinculación de captura. El bundle no es un `.cal`: debe tener adaptador, validación y política de aplicación propios. No inventar captura, neutral, vectores, historial, identidades ni sustituir metadatos de la fotografía.
- La guía de caché portable es el diseño de referencia, no evidencia de compatibilidad real de macOS o Nuitka. Debe verificarse en ambos sistemas antes de la distribución.

## 2. Interacción propuesta

### Carga y aplicación de datos básicos

1. Añadir bajo la fila de recetas un botón `Load default data` y, a su lado, `Apply default data`. Usar textos canónicos ingleses, `ui_id` estables y traducción en vivo. Ambos empiezan deshabilitados.
2. Tras cargar un RAW, habilitar la carga únicamente si se han leído fabricante y modelo no vacíos de sus metadatos. Mostrar identidad detectada; si falta o es ambigua, explicar el estado y no iniciar una búsqueda especulativa. Capturar ISO, modo, CFA, metadatos de lente y geometría cuando estén realmente disponibles, conservando desconocidos como tales.
3. Al pulsar `Load default data`, consultar la caché y, si falta o caducó, obtener asíncronamente el bundle básico: perfiles de color y ruido y catálogo de lentes. Informar `loading`, origen caché/red, ausencia, error o éxito; permitir cancelar sin bloquear la GUI. La descarga **no aplica** color, reducción de ruido ni correcciones de lente. No hacer peticiones automáticas por el mero hecho de abrir una imagen.
4. Habilitar `Apply default data` solo cuando haya un perfil de color inequívoco, compatible y autorizado, y exista un evaluador que consuma todos sus datos necesarios. Al pulsarlo, activar el perfil de color seleccionado e indicar qué se aplicó y sus limitaciones. Si existen varios candidatos elegibles, ofrecer selección explícita o definir una política determinista validada; nunca elegir por orden arbitrario. Si faltan contexto, matriz, payload requerido, autorización o adaptación, mantenerlo deshabilitado y mostrar el motivo.
5. Una carga iniciada para un RAW anterior nunca debe instalar resultados sobre otro: asociar cada trabajo al identificador de sesión/captura, cancelar o descartar respuestas tardías al cambiar de imagen, y limpiar el estado aplicable al sustituirla.

La precedencia entre CAL/DCP manuales y datos predeterminados requiere una decisión explícita de producto. Propuesta: conservar la fuente activa hasta que el usuario pulse aplicar; mostrar el cambio de fuente y permitir volver a la anterior. La coincidencia del modelo no convierte un perfil genérico en calibración de esa unidad. Mantener por separado modo de validación y fuente seleccionada.

### Lentes

1. En el bloque de ajustes de lente mostrar un desplegable con el catálogo completo descargado, con búsqueda por texto para catálogos grandes; conservar identificadores opacos en `UserRole`. Señalar por separado disponibilidad geométrica y cromática y no confundir compatibilidad por montura con calibración aplicable. Si hay una identificación EXIF inequívoca se puede proponer, pero no aplicar silenciosamente.
2. Al elegir lente, ofrecer sus perfiles o ajustes disponibles y la selección independiente `Geometric`, `Chromatic`, ambos o ninguno. Un perfil con cobertura insuficiente debe explicar qué falta; el viñeteo queda fuera de estos dos controles hasta disponer de una opción explícita.
3. Al pulsar `Apply`, buscar el detalle completo en caché; si falta, efectuar una segunda consulta con una ventana emergente de progreso cancelable y después validar y aplicar. Si está en caché, aplicar desde ella sin ventana que sugiera una descarga. La consulta debe recibir identificador de lente/perfil y el contexto pertinente de la captura: focal, distancia, apertura, dimensiones y modo RAW cuando procedan. Distinguir valores ausentes de cero y no extrapolar ni interpolar sin política y soporte verificados.
4. Antes de aplicar, comprobar el modelo geométrico o cromático, geometría, dirección, unidades, coordenadas, interpolación y disponibilidad del operador; preservar máscara y transformaciones previas, evitar doble corrección y registrar lo solicitado y lo efectivamente aplicado. Sin implementación compatible, mostrar `unsupported` y no activar el control como aplicado.

### Ruido

Añadir `Default database data` a `Source`, con valor interno estable distinto de `AUTO`, `MANIFEST` y `MANUAL`. La elección usa únicamente el ruido ya descargado en la consulta principal: no requiere una nueva llamada de lente o ruido. Aplicar solo con reducción de ruido habilitada y un perfil compatible con cámara, ISO, CFA/canales, dominio y modo; respetar validez, rango de señal y política de aplicación. La dispersión de parches no equivale a un modelo temporal. Si hay varias fuentes/candidatos, resolver de forma explícita y reproducible sin mostrar proveedores; si faltan datos o no hay correspondencia exacta validada, informar y no aplicar. No transformar coeficientes sin demostrar equivalencia de dominio y mosaico. Registrar fuente genérica, identificador público, selección y resultado real.

## 3. Contrato y cambios previos de API

Diseñar conjuntamente una versión estable del contrato con JSON Schema, ejemplos sintéticos y pruebas de compatibilidad. La respuesta principal debe proporcionar identidad canónica, perfiles básicos, ruido y catálogo de lentes, con estados de cobertura, política y completitud. Los identificadores deben ser estables y no revelar proveedores. Un catálogo truncado necesita paginación y señal de continuación: el cliente reúne todas las páginas antes de declararlo completo. Las listas vacías son ausencia en la respuesta, no valores identidad.

Añadir una **segunda operación de detalle por identificador opaco** que devuelva perfiles ópticos, parámetros nativos o armonizados autorizados, cobertura, condiciones y error de conversión. Definir si se devuelven nodos o una resolución contextual y cómo se tratan los casos ambiguos. El endpoint de la lente debe existir y estar probado antes de activar la funcionalidad GUI; el bundle 0.1 no permite asumirlo. No descargar ni almacenar contenido incompleto como detalle completo.

Color necesita matrices con dirección, forma, iluminantes, rango, autorización y el contexto realmente disponible para su evaluador; el contrato debe indicar si faltan AB/CC, neutral, LUT o curvas. Ruido necesita ISO, canales, coeficientes o mediciones, unidades, dominio, condiciones de ajuste, validez y estado; una lista de mediciones no se convierte automáticamente en modelo. Las observaciones de negro/blanco de otra captura nunca sustituyen los niveles del RAW actual. Los datos no deben revelar la plataforma de origen ni directa ni indirectamente; conservar trazabilidad y derechos internamente, servir solo datos cuya publicación esté autorizada y revisar identificabilidad de nombres, códigos, identificadores y payloads. Si la privacidad impide transmitir un campo científicamente necesario, marcar el perfil incompatible y no aplicar.

Definir revisión de catálogo y ETag o equivalente, errores `404`/`409`/`422`, límites de respuesta y paginación, versión de contrato y política de compatibilidad. Mantener HTTPS con verificación de certificados; no incorporar credenciales ni datos de sesión al JSON. La versión existente es preliminar y no se debe congelar como contrato definitivo sin resolver estas carencias.

## 4. Arquitectura y caché

GUI y MCP usan un mismo servicio de aplicación, independiente de Qt: cliente HTTP → validadores y adaptadores → repositorio cache-aside → estado de sesión → núcleo científico. El repositorio consulta LRU en memoria, SQLCipher en disco y después API; solo escribe respuestas validadas y completas. No introducir HTTP, caché ni claves dentro de operadores deterministas. Timeouts de conexión y lectura, tamaño máximo, reintentos acotados solo para fallos transitorios y cancelación cooperativa; limitar concurrencia y unir solicitudes idénticas. No registrar respuestas completas, secretos ni rutas de RAW.

- SQLCipher mediante una distribución compatible con cada plataforma; generar 32 bytes aleatorios por instalación, sin implementar criptografía propia. En Windows proteger la clave con DPAPI por usuario; en macOS usar explícitamente el llavero de macOS. Nunca persistir una clave en claro ni usar SQLite normal como sustituto.
- Abrir con la clave antes de cualquier consulta y comprobar `cipher_version`; usar conexiones acotadas por hilo, transacciones, esquema versionado, escrituras atómicas y pruebas sobre los archivos auxiliares de SQLCipher. Si no está disponible el almacén seguro o falla la apertura, informar y operar únicamente en memoria; no reemplazar claves ilegibles ni borrar bases dañadas. Ofrecer cuarentena o limpieza explícita.
- Ubicación en las carpetas de caché del usuario, no junto al RAW o al ejecutable. La caché es prescindible y no contiene recetas ni datos únicos de usuario. Aislar por URL normalizada, `anonymous` y época local; una actualización del servidor que cambie identificadores exige invalidación o revisión fiable.
- Guardar bundle por identidad canónica y versión, catálogo/páginas con completitud y detalle por identificadores de lente/perfil y versión. Guardar contexto de consulta solo si el detalle ya está resuelto para esa focal y condiciones; no reutilizarlo para otra configuración. Conservar fecha, caducidad, revisión, tamaño y último acceso. La selección de ruido requiere además ISO y dominio, aunque el catálogo completo se cachee por cámara.
- Políticas `prefer_cache`, `offline`, `refresh` y `bypass`; por defecto `prefer_cache`, sin red con `offline`. Propuesta inicial: catálogo 24 h, detalle 30 días; memoria hasta 512 entradas/64 MiB y disco 512 MiB con expulsión LRU. Son parámetros de diseño ajustables tras medir. Una entrada caducada no se aplica en silencio; el modo offline informa cuando no hay datos válidos.
- Si una descarga llega mientras cambia la imagen, almacenar solo si pasó validación y pertenece a su clave original; no aplicar a la nueva sesión. Proporcionar limpieza de caché y estado de disponibilidad sin borrar archivos de usuario.

## 5. Integración y trazabilidad

Modificar el modelo de estado de sesión para separar datos descargados, candidatos, selección, aplicabilidad, operación solicitada y resultado efectivo. El pipeline debe aceptar una fuente genérica tipada y validada, no ejecutar `processing_history` ni convertir un bundle en manifiesto inventado. Aplicar con estado y procedencia neutral en la receta/informe; definir el comportamiento de recetas reabiertas, batch y disponibilidad sin red, sin guardar secretos ni afirmar reproducibilidad si no existen los datos o la versión utilizada.

MCP y ejecución sin interfaz deben permitir cargar/refrescar, consultar estado y seleccionar/aplicar color, lente y fuente de ruido con los mismos validadores, límites, cancelación y resultados que la GUI. Actualizar esquemas, `TOOL_TO_UI_TARGET`, `ui_catalog`, `ui_element_ids`, manifest Metron CSK v2 y pruebas. Los cambios de GUI exigen literales `tr_ui`, `bind_ui_id`, `retranslate_ui`, `LanguageChange`, TS español completo, compilación QM y `python -m scientific_raw.i18n.build --check`. Actualizar playbooks correspondientes y `inventory/playbooks_trazabilidad.md` en el mismo cambio de funcionalidad, con evidencia real y limitaciones.

Nuitka: fijar y documentar dependencias y binarios nativos SQLCipher para Windows y macOS, inclusión del backend macOS de `keyring` y bibliotecas de plataforma, arquitectura y firma. Probar el artefacto distribuible, no solo el entorno Conda. Verificar instalación, primera ejecución, reinicio, permisos, actualización, migración y desinstalación; documentar comportamiento del llavero al cambiar firma. La guía consultada advierte que su rama macOS y compilación Nuitka no están probadas en equipo real: aquí permanecen pendientes hasta contar con evidencia propia.

## 6. Hitos y criterios de aceptación

| Hito | Entrega | Puerta de aceptación |
|---|---|---|
| P0 Contrato y API | Versión estable del bundle, catálogo completo y endpoint de detalle, derechos y privacidad revisados | Fixtures y esquemas validan ejemplos completos, parciales y errores; no se filtran proveedores; endpoint de detalle realmente disponible. |
| P1 Caché y cliente | Cliente sin UI, repositorio, SQLCipher/llaves y políticas | Segunda lectura sin red, persistencia tras reinicio, aislamiento por URL/época, datos caducados y parciales rechazados, cancelación y fallo seguro solo memoria. |
| P2 Datos básicos/color | Botones, estado y adaptador de color | Cambio de RAW durante descarga no aplica al otro; datos ausentes y perfiles ambiguos no se aplican; vectores y contexto del evaluador pasan pruebas con tolerancias propias y evidencia de derechos. |
| P3 Lentes | Catálogo, selector, detalle, controles y operadores compatibles | Segunda consulta solo si falta detalle válido; progreso/cancelación; geometría y cromática independientemente probadas, máscaras y estados de aplicación correctos; no prometer modelos no implementados. |
| P4 Ruido | Fuente adicional y adaptador al operador existente | Sin segunda consulta; ISO, dominio, CFA, validez y política verificados; perfiles de parche o incompatibles rechazados; comparación numérica con referencias sintéticas. |
| P5 Paridad y distribución | MCP/headless, recetas, playbooks y Nuitka | Manifest y traducciones pasan comprobaciones; ejecutables reales Windows/macOS ensayan persistencia cifrada, llavero, recuperación y operación offline. |

Pruebas transversales: red inaccesible, 404/409/422/5xx, JSON inválido, tamaño excesivo, duplicados, páginas incompletas, cambio de versión, carrera de peticiones, corrupción, clave errónea y limpieza. Verificar con SQLite normal que no pueda abrir la base y que datos conocidos no aparezcan en base ni archivos auxiliares; pruebas de concurrencia y límite de recursos. Las pruebas sintéticas no sustituyen validación física con RAW independientes. Registrar comando, entorno, tolerancias, hardware, resultados y pendientes; no incorporar RAW privados ni secretos en fixtures.

## 7. Decisiones y dependencias abiertas

1. Acordar contrato del endpoint de detalle, revisión de datos y tratamiento de perfiles existentes actualmente filtrados; no asumir que la ausencia en la D610 sea definitiva.
2. Acordar la precedencia exacta y selección cuando coexistan CAL, DCP y varios perfiles genéricos; la propuesta de aplicación explícita preserva el estado hasta la elección.
3. Confirmar modelos ópticos, ruido y color realmente compatibles, unidades y autorización por perfil; adaptar o implementar operadores con especificación y pruebas antes de habilitarlos.
4. Confirmar plataformas, arquitecturas y dependencias SQLCipher para los binarios Nuitka. No declarar soporte macOS ni protección efectiva hasta ensayar en hardware real.

Referencias examinadas: guía `cache_cifrada_guia_portable.md` de spectral-labs; `contracts/openapi.json` y `contracts/nikon_d610.json` de la API; `gui/widgets/chart_controls.py`, `gui/sections/noise.py`, `gui/state.py`, `mcp/` y `docs/Playbooks/optica_ruido_y_ejecucion_por_tiles.md` de raw-machine. No se ha ejecutado una integración ni un test físico como parte de esta propuesta.
