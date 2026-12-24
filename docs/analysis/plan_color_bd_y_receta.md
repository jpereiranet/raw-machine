# Plan: color desde la BD de perfiles, caché y receta

Estado: **F0 a F6 implementadas** (F3: API sin desplegar; revisión visual de la interfaz pendiente). Fecha: 2026-12-24.

Continúa `proyecto_datos_predeterminados_api.md` (2026-12-23). Aquel documento describe el contrato
`camera-profile-bundle/0.1`, sin detalle de lente; el servicio ya sirve la versión 0.2 con detalle, y ruido
y lente están integrados. En lo que difieran, este plan se refiere al estado actual del código.

## 1. Objetivo

1. Elegir el origen del color: CAL, DCP o base de datos (BD).
2. Guardar en la receta los datos descargados que se usan, para repetir el revelado sin red.
3. No volver a descargar lo que ya está en caché.

## 2. Punto de partida (leído en el código, no ejecutado)

- La respuesta principal ya trae `development.color_profiles` (matrices y iluminantes) junto al ruido.
- Ruido y lente van primero a la red; la caché solo se usa si falla.
- La receta guarda `lens_id` y `denoise_catalog`, no los coeficientes.
- La receta y el lote exigen un CAL. El lote exige además su `source_capture.sha256`.
- Con un CAL cargado, un DCP externo tiene que coincidir con él.
- La BD guarda las tablas `HueSatMap`, `LookTable` y la curva tonal en `evidence.payloads`
  (float32 comprimido con zlib; esquema en `profiles_database`), pero la API solo devuelve sus huellas.
- El esquema no guarda la codificación de las tablas (lineal o sRGB).
- `raw-machine` ya aplica `HueSatMap` de CAL y DCP.
- El punto común de resolución del color es `_resolve_profile_inputs` (`workflows/pipeline.py`).

## 3. Decisiones tomadas (2026-12-24)

| # | Decisión |
|---|---|
| D1 | Caché en los ficheros JSON actuales, sin cifrar por ahora |
| D2 | No mostrar el proveedor: "Perfil de base de datos · <cámara>", también en el panel de óptica |
| D3 | Selector manual de origen. Por defecto CAL, después DCP, después BD en caché |
| D4 | Aplicar `HueSatMap` de la BD: el motor ya lo soporta. Requiere que la API sirva las tablas (F3) |
| D5 | BD permitida en `strict` si la elige el usuario, con vínculo `conditional` |

## 4. Fases

Cada fase incluye sus pruebas, paridad MCP, traducciones (`scientific_raw.i18n.build --check`) y playbook,
según `AGENTS.md`.

### F0. Contratos

- ADR-008: origen de color seleccionable y fuente `catalog`.
- Actualizar `specifications/development_recipe_specification.md` con la receta 1.2.0.

Hecho cuando ADR-008 y la especificación recogen D1–D5.

### F1. Caché primero

- Módulo único `scientific_raw/catalog/client.py` que sustituya las dos descargas de
  `noise/profile_catalog.py` y `optics/lens_catalog.py`.
- Orden: caché válida, red, error. Acción explícita "actualizar". Modo sin red.
- Sin caducidad automática: los datos solo cambian cuando se pide actualizar.
- Guardar fecha de descarga y mostrarla.

Hecho cuando una segunda lectura no abre conexión, "actualizar" sí, y un fichero corrupto se vuelve a pedir.

### F2. Receta autocontenida para ruido y lente

- Bloque nuevo `catalog_snapshot` en la receta: un recorte de las respuestas, con su contrato,
  `content_hash` y fecha.
  - Todos los perfiles de ruido de la cámara (todos los modos de sensor e ISO).
  - `optical_profiles` de la lente elegida (todas las focales y aperturas).
  - Sin la lista de lentes.
- Así los selectores actuales (`select_noise_profile`, `optics_core.select`) funcionan igual sobre el
  recorte, también con otra toma de distinto ISO o focal.
- Si la receta trae recorte, el pipeline no consulta caché ni red.
- Las recetas 1.0.0 y 1.1.0 siguen abriendo como hoy.

Hecho cuando una receta guardada se revela con la caché vacía y sin red, con el mismo resultado.

### F3. Perfil de color desde la BD

En `api-camera-profile`:

- Añadir a cada perfil de color las tablas `HueSatMap` 1 y 2 leídas de `evidence.payloads`. Campo
  nuevo, sin cambiar `camera-profile-bundle/0.2`, para no romper clientes. Corregir el README.
- Comprobar en la BD real que las tablas están. Si una huella no tiene datos, decirlo.
- Tablas con más de una división en valor necesitan la codificación: añadirla en `profiles_database`
  y reimportar. Hasta entonces, rechazarlas. La de la D610 (90×30×1) no la necesita.

En `raw-machine`:

- Construir las tablas con `hue_sat_map.make_table` y comprobar la huella tras descomprimir.
- Una copia en caché anterior al cambio no trae tablas: pedir "actualizar".
- `color/catalog_profile.py`: convierte `color_profiles[].anchors` en `ProfileDefinition`.
- Valores nuevos `catalog` en `ProfileSourceMode` y `payload_source`.
- Rechazar con motivo: ningún perfil o más de uno, matriz que no sea 3×3, iluminante no admitido,
  `camera_calibration` distinta entre anclas.
- Sin neutral efectivo: balance de cámara o de carta, nunca `evaluator` ni `measured` del CAL sin aviso.
- El color, con sus tablas, entra en `catalog_snapshot`.

Hecho cuando las matrices de la BD dan, en float64, el mismo resultado que un DCP sintético con esos
valores. Comparación adicional con el DCP Adobe de la D610, que tiene `HueSatMap`, si está instalado,
como evidencia aparte.

Resultado (2026-12-24): con la BD real y sin `CameraCalibration`, el resultado en float64 es idéntico
al de los DCP Adobe Standard de D90, D610, EOS R5 e ILCE-7M3. Con la `CameraCalibration` de la base,
R5 e ILCE-7M3 difieren (máx. 0,009 y 0,030 en XYZ, datos sintéticos, neutral 0,5/1/0,65). Cambios
respecto a lo previsto: varios registros con el mismo contenido de color cuentan como uno; la
`CameraCalibration` se ignora si no procede del conversor de Adobe. Las tablas con varias divisiones
en valor se rechazan; falta guardar su codificación en `profiles_database` y reimportar.

### F4. Selector de origen

- `GuiSessionState.color_source` (`cal`, `dcp`, `catalog`) y `_resolve_profile_inputs` recibe la fuente.
- El CAL puede seguir cargado (referencia de carta, vínculo de captura) aunque no dé el color.
- En la sección 1: fila `BD` con descargar y actualizar, y "Color activo". Acceso adicional bajo los
  botones de receta si se quiere.
- Descargar no aplica. Abrir un RAW no descarga. Una respuesta de un RAW anterior se descarta.
- Al cambiar de fuente: desactivar ajustes de carta (neutral, tono, exposición) y avisar.
- CLI `--color-source`; herramientas MCP para descargar, consultar y seleccionar.
- D2: quitar el nombre del proveedor del estado de óptica y de los textos "(Adobe)" de ruido.
- Vista previa, HFP y exportación usan la misma resolución.

Hecho cuando se alterna entre las tres fuentes y vista previa y exportación coinciden en cada una.

Implementado así: `auto` es CAL, DCP y, fuera del modo estricto, la base de datos descargada (D3 y D5).
El vínculo del CAL con su captura se mantiene con cualquier origen.

### F5. Receta y lote sin CAL

- `manifest` opcional en la receta 1.2.0; guardar `color_source` y, si es DCP, el binario.
- Sin CAL no hay `source_capture`: la transferencia a otra toma exige mismo modelo de cámara y
  confirmación. Actualizar `adr/autorizacion_transferencia_receta.md`.
- Adaptar `batch/runner.py` y `batch/schemas.py`, que hoy dependen de `manifest_sha256`.

Hecho cuando una receta con fuente BD se guarda, se recarga y se procesa en lote sin CAL, y otro modelo
de cámara se rechaza.

### F6. Opcionales

`baseline_exposure` (desactivado por defecto), opcodes, `LookTable` y curva tonal (`raw-machine` aún no
las aplica), caché cifrada.

Resultado: `BaselineExposure`, `LookTable` y curva tonal aplicados (las dos capas solo desde DCP) y caché
cifrada con DPAPI. No aplicados: opcodes (sin identificación de objetivo) y `LookTable` de la BD (falta su
codificación: reimportar y servir los datos).

## 5. Riesgos

- El color BD es genérico: no equivale a la calibración de la unidad.
- F2 y F5 cambian el formato de receta: conviene publicar la 1.2.0 una sola vez, con `manifest` opcional
  ya previsto en F2.
- La API devuelve datos sin filtrar por derechos; revisarlo antes de distribuir recetas que los incluyan.
