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
`.report.json` con `ProcessingReport`: estado, pasos, parámetros resueltos,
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
