# Integración de DCP y manifiesto de camera-calibrations

ID: SR-SPEC-CAL | v0.3.0 | H05/H06 | Base: manifiesto real 1.0.0, single_capture/basic. La aplicación productora permanece independiente; no importar su implementación ni exigir una conexión al servicio. Referencias: [auditoría](../analysis/calibration_manifest_audit.md), [dominio RAW](raw_domain_specification.md), [DCP](dcp_processing_specification.md).

## 1. Interfaz de intercambio

CAL-001: el recurso preferente es `*.calibration.json` autónomo, siempre que contenga todas las estructuras cromáticas efectivamente necesarias y el contexto de evaluación soportado. El bloque `profile` se adapta al mismo modelo tipado `ProfileDefinition` que el lector DCP binario; no se genera un DCP temporal. El DCP estándar sigue siendo un formato interoperable alternativo. Cuando el binario está embebido o se aporta externamente, es un recurso de contraste; verificar SHA-256 contra todas las referencias y comparar etiquetas/valores semánticos antes de ejecutar. Una contradicción bloquea el par, nunca se elige silenciosamente uno. El nombre no demuestra identidad. No ejecutar código, rutas externas o URLs del manifiesto; `source_capture.path` solo informativo. Resolver recursos relativos únicamente dentro de directorio autorizado.

| Entrada | Modo de suministro `profile_source` | Política |
|---|---|---|
| JSON completo compatible, sin DCP | `manifest` | Ruta científica principal; hash del JSON real y verificación de vectores; verificar el binario embebido si existe; si no existe, hash binario solo declarado |
| JSON + DCP coincidentes | `manifest_verified_binary` | Misma ruta, más evidencia de integridad y equivalencia de estructuras |
| DCP sin JSON | `dcp_only` | Ruta estándar; convenciones RAW de la toma y neutral explícito; calibración de transferencia no verificada |
| JSON incompleto o incompatible | `manifest` con estado bloqueante | Inspeccionar; pedir campos/recursos; no degradar silenciosamente a DCP-only |
| JSON sin estructuras activas completas + DCP coincidente que las completa | `manifest_plus_binary` | Resolver origen de cada estructura; verificar hash y contexto; no declarar autonomía JSON |
| Sin perfil | `none` | Inspección/reconstrucción camera RGB; no declarar XYZ calibrado |

La autonomía se evalúa por perfil y modalidad, no por extensión ni versión del manifiesto. En D90 `ColorMatrix1`, `ForwardMatrix1`, iluminante, neutral efectivo, curva identidad y ausencia explícita de mapas permiten reproducir la transformación matricial. La presencia de un mapa con solo `dims` y `encoding` no proporciona sus coeficientes: para HueSatMap/LookTable activos exigir todos los datos, orden, dimensiones, codificación, iluminantes y flags correspondientes. `ifd_tag_inventory=[]` no acredita cobertura de todas las etiquetas. Si falta la representación estructurada de un mapa activo, el DCP embebido íntegro puede completarla en memoria, si el parser y el evaluador soportan el mapa; la fuente sigue siendo `manifest`, con origen `embedded_binary` por estructura. Sin binario embebido, un DCP externo coincidente puede completar las estructuras (`manifest_plus_binary`). Ninguna de estas rutas autoriza correcciones. Un mapa estético desactivado no bloquea la ruta científica si su exclusión está explícita y es válida. El JSON no sustituye al RAW de entrada.

`profile.sha256`, `applicability.profile_sha256` y `test_vectors[].dcp_sha256` son referencias al binario original, no hashes del JSON. Verificar coherencia cruzada interna incluso sin binario; registrar `binary_integrity=not_checked` únicamente si tampoco existe binario embebido. Hash SHA-256 de los bytes del manifiesto, versiones, identificador y hash de la definición efectiva de perfil se registran por separado. Sin firma externa un hash no autentica el productor.

CAL-002: validar JSON con esquema y límites (tamaño, profundidad, arrays, números finitos, dimensiones matrices, duplicados, enumeraciones). Mantener el original inmutable y una representación tipada. Versiones desconocidas: inspección posible, ejecución bloqueada si afectan semántica. Campos opcionales ausentes no equivalen a cero/identidad/true. `null`, `not_requested`, `unavailable`, `not_established`, `not_required` y `estimated` se distinguen. La falta de `warnings` no autoriza correcciones. El esquema definitivo debe obtenerse del productor; no convertir un ejemplo en especificación general.

## 2. Modelo interno y mapeo

| Ruta de productor | Destino | Clase de información |
|---|---|---|
| `schema_version`, `manifest_id`, `generation_mode` | ManifestIdentity | Identidad/versionado |
| `profile`, `applicability.profile_sha256` | ProfileBinding | Integridad y contrato colorimétrico |
| `device`, `acquisition`, `source_capture` | CaptureEvidence | Condiciones observadas |
| `reference_target` | ReferenceTarget | Identidad, blanco, escala, observador, referencias por parche y campos originales |
| `raw_domain`, `processing_history`, `processing_fingerprint` | DomainContract | Convención efectiva y registro del ajuste |
| `patch_measurements` | PatchEvidence[] | Datos agregados, geometría, estimador, recorte y control de calidad |
| `color_characterization` | FitEvidence | Modelo, contexto y métricas de entrenamiento |
| `white_balance` | NeutralCandidates | Ganancias, neutrales, procedencia y política |
| `exposure_normalization` | CorrectionCandidate | Ganancia residual después de DCP |
| `tonal_response` | TonalDiagnostics | Series, modelos, métricas |
| `tone_correction`, `radiometric_linearization` | CorrectionCandidate/Diagnostic | Estado y límites |
| `green_balance`, `noise_statistics`, `spatial_diagnostics` | SensorDiagnostics | No autorizar tratamiento por estimación aislada |
| `validation`, `test_vectors` | ValidationEvidence | Equivalencia y entrenamiento |
| `corrections` | CorrectionPolicy[] | Dependencias, conflictos, una aplicación |
| `provenance`, `warnings` | Provenance | Versiones, config, advertencias |

CAL-003: conservar rutas JSON y valores originales junto a los valores interpretados; distinguir `part_of_dcp_fit` de `already_incorporated_in`: una etapa del ajuste no es necesariamente una corrección ya absorbida. `processing_history` registra el productor, no es una receta ejecutable. `corrections` es una lista de candidatos, no instrucciones de código. No confundir `white_balance` con un operador multiplicativo genérico.

## 3. Verificación de compatibilidad

El resultado será una colección de comprobaciones con estado `compatible`, `conditional`, `incompatible`, `unverified`, `not_applicable`, evidencia y motivos. Política de aplicación separada: `permitted`, `requires_confirmation`, `diagnostic_only`, `forbidden`, `already_applied`, `unavailable`. Ninguna coincidencia de hash convierte una corrección diagnosticada en permitida.

CAL-004: orden de verificación:

1. Resolver fuente de perfil y completitud semántica; verificar referencias internas, vectores y, si existe binario, su hash y etiquetas observables. Contradicción bloquea cualquier uso del par.
2. Identidad de cámara: modelo exacto o alias registrado, unidad si disponible, sensor y modo de lectura, CFA/layout, compresión y condiciones de decodificación. No transferir Nikon D90→GFX; `unit_id=null` no acredita unidad.

Alias registrado y composición fabricante + modelo: fabricante RAW `NIKON CORPORATION` y modelo RAW `NIKON D90`
corresponden al `UniqueCameraModel` DCP `NIKON CORPORATION NIKON D90`, y de forma general cuando están presentes tanto el fabricante (`camera_make`) como el modelo (`camera_model`), la composición `<camera_make> <camera_model>` se admite frente al `UniqueCameraModel` DCP equivalente (p. ej. `NIKON CORPORATION NIKON D850`). Esta
coincidencia solo vincula el modelo de forma condicional; no acredita unidad ni
equivalencia de dominio. Sin el fabricante exacto no se aplica el alias ni la composición.
3. Convención RAW: método de linealización, negros/blancos y normalización del RAW actual, fase y estado de ganancias, contexto DCP. Recalcular `raw_domain.id` y `processing_fingerprint` conforme a la especificación RAW cuando los campos necesarios estén disponibles. No copiar los niveles DN de la captura de calibración a otras imágenes. Comparar semántica, no valores accidentales.
4. Iluminación: distinguir D50 de referencia, D65 nominal de captura y neutral de evaluación. SPD no medida; no garantizar equivalencia entre dos LED de la misma CCT. Registrar evidencias disponibles y limitaciones.
5. Compatibilidad de reconstrucción: tipo de entrada, fase G1/G2, operaciones opcionales, sensor mode. Pixel-shift o DNG lineal combinado requieren comprobación propia.
6. Correcciones de sesión: coincidencias comprobadas de configuración, exposición e iluminante; el JSON de ejemplo no tiene `session_id` y marca ganancia `reusable_for_other_captures=false`. No permitir su reutilización en otra captura dentro de la política estándar. Cualquier ensayo alternativo debe ser una receta experimental separada.

CAL-005: modos `strict` (bloquear transformaciones cuya compatibilidad necesaria no se pueda establecer), `standard` (JSON compatible o DCP independiente con advertencias, sin correcciones no autorizadas), `experimental` (ensayos explícitos y marcados). Ninguno permite ignorar hash incorrecto de un par declarado. En DCP-only no existe evidencia del ajuste ni del dominio del productor: no inventar promedios, usar parámetros de la toma o defaults explícitos y justificar el blanco. Un DCP de terceros puede ser personalizado o genérico; su exactitud no está garantizada ni necesariamente es inferior. `strict` no equivale a certificar exactitud absoluta. Un agente solo puede solicitar operaciones admitidas por estos controles.

## 4. Resolución del blanco y de la exposición

CAL-006: distinguir neutral efectivo del evaluador (`profile.evaluator_effective_camera_neutral`, confirmado por los vectores), neutral medido y ganancias medidas (`white_balance`), WB declarado por cámara y neutral de una toma de destino. Para reproducir la captura de calibración usar exactamente el neutral efectivo y su escala. Para nueva toma resolver blanco con política del motor DCP y evidencia; el neutral medido del manifiesto es candidato condicionado, no reemplazo implícito. Almacenarlo como entrada al evaluador una sola vez. No balancear primero la CFA y volver a invertir el neutral dentro de ForwardMatrix.

CAL-007: `exposure_normalization.input_domain=xyz_d50_relative`, `stage=after_dcp_characterization_before_external_tone`. Aplicar k a X,Y,Z solo con autorización, antes de curva externa; verificar que no está incorporado, no duplicar BaselineExposureOffset ni combinar con una curva que sustituya la ganancia. Registrar ID `exposure_gain_residual` y dependencia `dcp_characterization`. Para la muestra real: omitir por defecto (k=1), dado el empeoramiento de RMSE Y y ΔE00. La comparación ponderada no se invalida, pero no basta para decidir automáticamente. El valor observado no puede exportarse como ajuste permanente del dispositivo.

CAL-007 se refiere a la ganancia `k` del manifiesto. La exposición que el usuario fija en EV es un ajuste de revelado distinto: se aplica en modo strict y standard, en vista previa y exportación, sin autorización adicional, y queda registrada en la receta.

CAL-008: `tone_correction` del ejemplo está prohibida; `radiometric_linearization`, `green_balance`, `tonal_response` son diagnósticos; `noise_statistics` y `spatial_diagnostics` no solicitados. No sintetizar una LUT a partir de las series ni estimar un modelo Poisson-Gaussiano como si el productor lo hubiera validado. Si un manifiesto futuro proporciona corrección no lineal, exigir nodos, unidad, dominio, dirección, interpolación, extrapolación, composición y autorización explícita; no cambiar de semántica por defecto.

## 5. Contrato de salida de la resolución

```json
{
  "manifest_id": "cm-7d6702a85449",
  "mode": "strict",
  "profile_source": "manifest",
  "profile_semantics": "matrix_reproducible",
  "binding_status": "unverified",
  "binary_integrity": "verified",
  "checks": [{"id": "profile_hash", "status": "compatible", "reason": "EMBEDDED_BINARY_HASH_MATCH"}],
  "resolved_neutral": null,
  "authorized_corrections": [],
  "skipped_corrections": [{"id": "exposure_gain_residual", "reason": "NOT_AUTHORIZED_AND_METRIC_REGRESSION"}],
  "claims": {"domain_equivalence": false, "independent_color_validation": false}
}
```

Ejemplo de resolución de los materiales disponibles en este análisis, no salida de una aplicación existente. El binario embebido se ha verificado; un JSON matricial histórico sin binario también puede evaluarse si es suficiente; el RAW no disponible impide afirmar compatibilidad de captura. El plan autorizado se guarda antes de ejecutar; el informe efectivo registra lo aplicado y el motivo de cada omisión. Mantener el original y un hash del manifiesto. IDs de corrección ya ejecutados se conservan en el historial del buffer, incluso si se reanuda desde checkpoint.

## 6. Requisitos al productor y pruebas

Integrar las doce aclaraciones en la [auditoría actualizada](../analysis/calibration_manifest_audit.md). El nuevo ejemplar aporta ROI, trimming efectivo, XYZ/Lab de referencia, contexto y DCP embebido. Solicitar esquema oficial, fixtures de negros/denominadores distintos y mapas activos; verificar convenciones de rasterización y mapping de referencias. Mantener compatibilidad con los ejemplares 1.0.0 históricos. Distinguir campos definidos por el productor de datos efectivamente presentes.

| ID | Aceptación |
|---|---|
| CAL-T01 | Leer el ejemplar 1.0.0 y preservar sus 24 parches y 15 vectores (13 en el fixture histórico); sin inventar campos |
| CAL-T02 | DCP alterado, hash cruzado o perfil de otra cámara: bloqueo explícito |
| CAL-T03 | RAW distinto, ISO/modo diferente, sesión desconocida: no aplicar ganancias de sesión automáticamente |
| CAL-T04 | Estado diagnostic_only/forbidden/not_requested: ningún operador correctivo ejecutado |
| CAL-T05 | Intento de doble WB, doble exposición o curva conflictiva: rechazo antes de ejecutar |
| CAL-T06 | Vectores correctos y mismo perfil: equivalencia matemática; no afirmar validación independiente |
| CAL-T07 | JSON inválido, valores no finitos, referencias a rutas no autorizadas: error controlado |
| CAL-T08 | DCP sin sidecar: modo estándar, informe de limitaciones; sin afirmar equivalencia con ajuste |

H06 exige ruta JSON autónoma matricial, DCP-only y verificación del par cuando exista; el binario es fixture de equivalencia de fuentes, no requisito de cada revelado. H07 requiere RAW real y referencia. La auditoría aporta coherencia interna, no certificación del productor.

## 7. Reglas de corrección y alcance de sesión aclarados

La referencia técnica §9 describe la selección determinista en `analyze_objective_tonal_response`: neutros válidos C*ab≤8, Yref>1e-4, no saturados, mínimo 3. Evaluación sin curva ni LookTable. Identidad si RMSE_Y≤0.008 y max|ΔL*|≤1.0; ganancia si falla identidad y RMSE_Y≤0.015 y max|ΔL*|≤1.8 después de aplicar k. WLS al origen con pesos 1/max(Yref,0.02)^2 por defecto o Huber IRLS. Ganancia `requires_confirmation`, no reutilizable en otras capturas. En modo extended/experimental, si ambas fallan, PCHIP monótono candidato con PAVA si procede, ≥6 niveles distintos, rango Y≥0.15, x_max/x_min≥2 y mejora ≥25% frente a ganancia según LOOCV interior o entrenamiento. No añadir anclas (0,0)/(1,1); el candidato sustituye la ganancia, no se compone con ella. Los valores citados son defaults del productor; utilizar `provenance.config` efectivo para reproducir una selección. No confundir mejora de entrenamiento con validación cruzada ni con independencia.

El revelador consume la decisión, no reajusta por defecto. Identidad seleccionada implica prohibición de corrección; `candidate` no equivale a permiso de producción, solo evaluación explícita. Exigir dominio, nodos, interpolación y política fuera de rango antes de habilitar PCHIP. Si se autoriza corrección de luminancia, multiplicar XYZ por f(Y)/Y para Y>0 en el soporte autorizado; definir tratamiento de Y<=0 y extrapolación, no recortar en silencio. Si faltan condiciones de sesión (incluidos ISO, exposición, apertura o `unit_id`), no se infiere equivalencia. Confirmación no convierte en reutilizable una corrección que declara `reusable_for_other_captures=false`; cualquier otro ensayo es experimental y trazado. Los defaults de ganancia no garantizan no regresión de otras métricas; conservar las métricas antes/después.

## 8. Pruebas de las tres rutas de perfil

| ID | Aceptación |
|---|---|
| CAL-T09 | JSON D90 actualizado: reproducir 7 vectores XYZ en float64 y verificar DCP embebido; fixture histórico sin bytes: 5 vectores, binary_integrity=not_checked |
| CAL-T10 | JSON con LUT presente pero sin coeficientes: error explícito para ruta que la necesita; si binario embebido o externo coincidente la completa, declarar origen |
| CAL-T11 | JSON y DCP válidos: mismo `ProfileDefinition` semántico y contexto, mismos XYZ dentro de tolerancia; hash inconsistente bloquea |
| CAL-T12 | DCP-only: ningún parámetro de sesión del JSON ni afirmación de equivalencia con ajuste; diferenciar metadatos actuales de defaults |
| CAL-T13 | Referencias de hash incoherentes aun sin binario, versión desconocida o neutral inválido: bloqueo |
| CAL-T14 | Verificar ID de dominio, fingerprint y dependencias de corrección; hash de JSON independiente del hash DCP |

La disponibilidad del esquema oficial `characterization-manifest-1.0.schema.json` y del contrato `calibration_json_consumer_contract.md` se indica en el documento aportado; aún no se han recibido sus contenidos. No asumir campos adicionales ya implementados.


## 9. Extensión observada del contrato 1.0.0: perfil autocontenido

Fuente primaria: `calibration_raw.json`, manifest_id `cm-7d6702a85449`, creado 2026-12-03. No se ha recibido una nueva versión formal del esquema. Detectar capacidades por presencia, valor y validación de campos, no por asumir que todo 1.0.0 tiene las extensiones.

**CAL-015 — Resolución de recursos:** `profile.storage="embedded_base64"`, `profile.embedded_dcp_base64`, `profile.size_bytes`, `profile.sha256`. `profile.file="embedded.dcp"` es nombre lógico, no ruta que abrir. Decodificar base64 estrictamente con presupuesto configurable de bytes; comprobar longitud, SHA-256 y referencias `applicability.profile_sha256` y `test_vectors[].dcp_sha256`. Rechazar contenido inválido o discrepancias, incluso si las matrices JSON parecen correctas. Parsear en memoria con el adaptador binario acotado; evitar escritura temporal, acceso a rutas y carga de código. Si también se aporta DCP externo, exigir hash coincidente para usarlo como el mismo perfil. Un perfil distinto requiere una selección explícita sin mezclar manifiestos. Para almacenamiento histórico externo, aceptar JSON suficiente con hash declarado no verificado, manteniendo el nivel de evidencia correspondiente. Un archivo JSON autónomo no incluye los datos RAW de la imagen.

**CAL-016 — Dos representaciones de un mismo perfil:** el modelo interno debe distinguir `profile_source=manifest` (recurso suministrado), `profile_payload_source` por estructura (`structured_json`, `embedded_binary`, `external_binary`), `binary_integrity` (`verified`, `not_checked`, `failed`) y estado de equivalencia semántica. Comparar valores estructurados con etiquetas binarias, sin exigir que el JSON replique todos los metadatos de intercambio del DCP. Si contradicen, bloquear; si falta un dato estructurado, recuperarlo del binario verificado solo cuando la semántica esté soportada, dejando registro. El binario no contiene por sí mismo el contexto de evaluación ni la autorización tonal. `ifd_tag_inventory=[]` no equivale a ausencia de etiquetas; inspeccionar bytes. No degradar silenciosamente a DCP-only.

**CAL-017 — Contexto:** consumir `profile.evaluator_context` (AB, CC como matrices 3×3; sus fuentes; blanco fuente, CCT nullable, flags) y `profile.evaluator_effective_camera_neutral`. Contrastar con vectores y `color_characterization`. En el fixture AB=CC=I, CCT=null, HueSatMap=true como flag pero mapa ausente, LookTable/curva/offset=false. Para otra toma no imponer esos valores si su contexto no coincide. Aplicar una sola transformación con el neutral efectivo sin reanclar escala.

**CAL-018 — Referencias y muestreo:** consumir `reference_target.patches[]` (XYZ relativo, Lab, XYZ original y escala, incertidumbre, `source_row`, `original_fields`), `patch_measurements[].geometry`, `sampling_estimator`, `trim_proportion_per_tail`, `effective_trim_proportion_per_tail` y recuentos. Conservar IDs originales; en este fixture A01↔A1 hasta D06↔D6 constituye un alias biyectivo comprobado, no una regla universal. Exigir mapping explícito o una política validada de layout, rechazar colisiones. Distinguir referencia D50 y `reference_y` preparado para D65; seguir `color_characterization.preparation_steps`. No sustituir XYZ objetivo por valores originales sin adaptación. Los campos espectrales originales se preservan como evidencia, no equivalen a SPD del iluminante ni implican recalcular perfiles. `source=UNKNOWN`, incertidumbres nulas y SPD no medida limitan inferencias metrológicas. Ver detalles en reconstrucción y auditoría.

**CAL-019 — Metadatos opcionales:** `acquisition.sensor_readout_mode`, `raw_bit_depth`, `raw_compression` existen pero son null, igual que `session_id`, `device.unit_id`, `lens_model` en este ejemplo. No inferir bits de 3827 DN ni identidad de unidad de modelo. Mantener correcciones de sesión desactivadas salvo autorización y condiciones verificadas; `tone_correction.nodes_xy=null` y `nodes=null` no son una curva. La ganancia sigue no reutilizable en otra toma.

| Prueba | Criterio adicional |
|---|---|
| CAL-T15 | JSON como único archivo de calibración: verificar tamaño, hash y semántica del DCP interno y reproducir vectores sin abrir `embedded.dcp` en disco |
| CAL-T16 | Base64 alterado, longitud/hash incorrecto, contradicción matriz JSON/binario o DCP externo distinto: rechazo controlado |
| CAL-T17 | Contexto AB/CC y flags explícitos, neutral discrepante o campo obligatorio no válido: validar antes de ejecutar |
| CAL-T18 | Join de referencias/mediciones sin duplicados, escala y blanco correctos; comparar trimming y recuentos, registrar rasterización no comprobada |
| CAL-T19 | Leer manifiesto histórico sin extensiones, sin rellenar null ni atribuir evidencia nueva a archivos anteriores |
