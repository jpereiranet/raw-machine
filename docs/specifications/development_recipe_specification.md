# Recetas de revelado: especificación inicial

Estado: carga y aplicación implementadas y verificadas con pruebas sintéticas;
pendientes la validación con RAW reales y las limitaciones señaladas abajo. No
modifica el contrato del productor ni acredita compatibilidad entre capturas.

Una receta `.recipe` es un documento JSON versionado que incorpora el manifiesto
de calibración original y los ajustes de revelado y exportación. Su cabecera
identifica el tipo de documento, la versión, la fecha de creación UTC y el
productor. Debe conservar la identidad y los hashes del manifiesto y del DCP,
incluido el binario embebido si existe. El manifiesto sigue vinculado a su
captura original; su historial nunca se ejecuta como receta. No se deben
trasladar los niveles DN de esa captura a otra.

Desde la versión 1.1.0 de receta, `manifest` contiene el CAL como objeto JSON
legible. `manifest_original_json` conserva además su texto original para
comprobar `manifest_sha256` sobre los bytes de origen; se verifica también que
ambas representaciones contienen los mismos datos. La duplicación es necesaria
para comprobar el hash original sin depender de la indentación del objeto.
El DCP binario sigue codificado en base64, también si ya estaba embebido en el
CAL. La lectura de recetas 1.0.0 con CAL en base64 sigue soportada.

La receta debe guardar los ajustes efectivos y su autorización, incluidos WB,
curva o ganancia tonal, ruido, LCA y formato, espacio de color, codificación y
calidad de exportación. También debe distinguir un ajuste aplicado de un
diagnóstico o candidato y conservar su procedencia. No debe afirmar que un
parámetro se aplica si el flujo de revelado no lo consume. Los modelos y
referencias dependientes de regiones o de una captura concreta necesitan una
política explícita de reutilización; no se deben transferir sus coordenadas
como si fueran válidas en otra imagen.

Antes de aplicar la receta a cada imagen, comparar cámara y condiciones de
captura disponibles, al menos ISO, tiempo de exposición y número f. Presentar
los valores de ambas capturas y distinguir discrepancia de dato desconocido.
Un dato ausente no demuestra equivalencia. Una discrepancia o información
insuficiente requiere aceptación explícita, registrada y limitada a la imagen
evaluada; al cambiar de imagen debe comprobarse de nuevo. La coincidencia de
metadatos no demuestra que la iluminación sea la misma.

La inspección RAW incorpora extracción desde rawpy/LibRaw y TIFF/EXIF, con
procedencia por campo y valores desconocidos explícitos. Las pruebas sintéticas
están ejecutadas; la validación con RAW real sigue pendiente. No sustituir los
datos faltantes con los del manifiesto.

Los botones «Guardar receta» y «Cargar receta» deben ocupar una fila a partes
iguales bajo «High-Fidelity Preview». El control «Guardar informe» del panel de
salida se ha retirado del flujo de usuario. El informe de ejecución produce un archivo
`<nombre>.json` con `ProcessingReport`: estado, pasos, parámetros resueltos,
tiempos, advertencias, hashes y diagnósticos; es un registro de ejecución y no
contiene una receta reutilizable completa.

La comprobación y la decisión del usuario forman parte del mismo proceso de
«Cargar receta», sin botón independiente de validación o activación. Primero se
verifica la integridad, se compara la captura y el CAL de sesión y se preparan
los parámetros sin modificar la sesión. Ante discrepancias o datos sin verificar
se muestran los valores y se solicita continuar; rechazar cancela toda la
operación. La confirmación se vincula a la receta y al RAW concretos. Al
aceptar, se restaura la sesión completa de forma transaccional y se asegura la
misma autorización en medición, preview, HFP y exportación. Al cambiar de RAW,
la receta se desactiva y debe cargarse de nuevo. La aceptación no acredita
equivalencia de iluminación. La carga rechaza capas DCP activas aún no
implementadas y ruido MANIFEST vinculado a otra captura; el procesado físico de
un lote de RAW reales no ha sido validado.

La implementación requiere lectura y escritura validadas, comprobación de
integridad, restauración transaccional de controles, verificación repetida al
cambiar de RAW, acceso equivalente desde MCP sin interfaz y documentación de
limitaciones. Las pruebas deben cubrir ida y vuelta, alteración de hashes,
metadatos iguales, diferentes y desconocidos, rechazo y aceptación, cambio de
imagen, parámetros realmente consumidos y paridad GUI/MCP. No ejecutar código u
operadores arbitrarios incluidos en el JSON.

## Receta 1.3.0: origen de la lente

Añade el parámetro `lens_source` (`auto`, `cal`, `catalog`). Las recetas anteriores cargan como `auto`, que es
lo que se hacía. `auto` con `lens_id` vacío aplica solo la lente del CAL si sirve a la captura. El resto del
formato es el de la 1.2.0.

También añade `lca_method` (`auto`, `manual`) y `lca_red_1/3/5`, `lca_blue_1/3/5`: desplazamiento en píxeles en
la esquina. Las recetas anteriores cargan como `auto` con los coeficientes a cero.

`lens_source` admite `manual`, con `lens_k1`…`lens_k3`, `lens_p1`, `lens_p2`, `lens_center_x`, `lens_center_y`,
`lens_scale`, `lens_vig_1` y `lens_vig_2`. El paso de lente guarda el plan con todos los números.

`tca_source` (`lens_source`, `auto`, `cal`, `catalog`) elige el origen de la aberración del perfil y
`optics_apply` activaba todas las correcciones ópticas; las recetas anteriores a él cargan con `lens_source` y `true`.

## Receta 1.6.0: giros del usuario (ADR-012)

Añade `rotate_quarter_turns` (0–3, horario), que se suma a la orientación de captura de cada toma, también en lote.
Añade también `crop_enabled` y `crop_left`, `crop_top`, `crop_width`, `crop_height` (fracciones del sensor) y, en
la raíz, `crop_reference` = `{capture_sha256, sensor_size}` de la imagen donde se dibujó, obligatorio si hay
recorte. El recorte se aplica a esa captura; a otra solo con decisión explícita y mismo tamaño de sensor. Las
recetas anteriores cargan sin giro ni recorte. Una versión anterior del programa no lee recetas 1.6.0.

## Receta 1.5.0: aplicar por pestaña (ADR-011)

`aberration_apply` y `distortion_apply` sustituyen a `optics_apply`. `aberration_apply` cubre la corrección LCA
(automática o manual) y la aberración de los datos de lente; `distortion_apply`, la distorsión y el viñeteado.
`lens_enabled` sigue autorizando los datos de lente. Al leer una receta 1.4.0 o anterior, `optics_apply` pasa
a los dos con su mismo valor, así que revela igual. Una versión anterior del programa no lee recetas 1.5.0.

## Receta 1.2.0: datos de catálogo (ADR-008)

La receta 1.2.0 añade `catalog_snapshot`, `null` cuando el revelado no usa el
catálogo. Las recetas 1.0.0 y 1.1.0 siguen abriendo como antes y no admiten ese
campo.

```text
catalog_snapshot
  camera   {manufacturer, model}                      identidad de la captura
  color    {contract, downloaded_at, profile}          perfil de color con sus tablas
  noise    {contract, downloaded_at, bundle}          o {unavailable: motivo}
  lens     {contract, downloaded_at, lens_id, lens, crop_factor, optical_profiles}
```

- `noise.bundle` conserva todos los perfiles de ruido de la cámara con sus modos
  de sensor y dominios RAW. `lens.optical_profiles` conserva todas las focales y
  aperturas de la lente elegida. No se guarda la lista de lentes.
- Solo se guarda lo que los ajustes usan. Si el catálogo no conoce la cámara, el
  ruido queda como `unavailable` para que la repetición no cambie al aparecer
  datos nuevos. Si no se puede leer el catálogo, la receta no se guarda.
- Cuando la receta trae datos para la cámara (y, en lente, para el mismo
  `lens_id`), el revelado no consulta caché ni red. Con otra cámara u otra lente
  se consulta el catálogo.
- Al volver a guardar una receta cargada se conservan sus datos; actualizar el
  catálogo no los sustituye.
- `payload_sha256` cubre el bloque completo.

- `color.profile` es la fila de `development.color_profiles` usada, con
  `hue_sat_maps`; la huella de cada tabla se comprueba al leer. Se escribe cuando
  el origen de color es `catalog`.
- `parameters.color_source` es `cal`, `dcp`, `catalog` o `auto`; si falta vale
  `auto`. Al guardar se anota el origen efectivo. `dcp` exige el DCP en la receta
  y `catalog` exige `catalog_snapshot.color` de la misma cámara.

## Receta sin CAL

En la 1.2.0 `manifest`, `manifest_original_json` y `manifest_sha256` pueden ser
`null`. Entonces la receta añade `source_capture` (`sha256`, `manufacturer`,
`model`) y cumple:

- `color_source` es `dcp` o `catalog`, nunca `cal` ni `auto`.
- El balance es el de cámara o el de carta; no hay ruido de origen `MANIFEST`.
- Se aplica a su propia captura sin autorización. Otra captura exige el mismo
  fabricante y modelo de cámara (sin distinguir mayúsculas) y aceptación
  explícita; otro modelo se rechaza siempre, también en lote.
- Con CAL, `source_capture` no aparece: la captura la declara el CAL.
- `payload_sha256` cubre `source_capture`.

