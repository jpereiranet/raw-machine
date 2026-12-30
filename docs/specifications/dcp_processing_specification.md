# Motor de aplicación de perfiles DCP

ID: SR-SPEC-DCP | v0.3.0 | H05/H07 | Alcance inicial: tres componentes, un iluminante, matrices, curva identidad, sin LUT. Referencia normativa: Adobe DNG Specification 1.7.1.0 (documentación oficial https://www.adobe.com/support/downloads/dng/dng_sdk.html); formulación matricial contrastada con cap. 6 de DNG 1.6.0.0, https://www.paulbourke.net/dataformats/dng/dng_spec_1_6_0_0.pdf. Antes de declarar conformidad, contrastar todos los detalles con la edición objetivo y validar contra implementación independiente. No se pretende clonar Adobe Camera Raw.

## 1. Inspector independiente del evaluador

DCP-000: dos adaptadores alimentan un `ProfileDefinition` común, inmutable y sin dependencias de UI: `ManifestProfileAdapter` (prioritario) y `BinaryDcpAdapter` (interoperabilidad). El primero consume valores serializados en `profile` y contexto del manifiesto, sin fabricar ni requerir un DCP en disco; puede delegar lectura de `embedded_dcp_base64` verificado al mismo adaptador binario. El segundo conserva etiquetas/racionales originales y su interpretación. Si ambos están presentes, validar hash y equivalencia semántica antes de elegir la definición. No confundir identidad del binario con identidad de la transformación efectiva. Las estructuras requeridas deben estar completas para el modo solicitado; una tabla declarada presente con dimensiones pero sin datos no es ejecutable desde JSON. Véase `calibration_integration_specification.md`.

La ruta `dcp_only` aplica un perfil estándar con metadatos del RAW actual y políticas explícitas; no hereda neutral, curvas residuales ni dominio verificado de un manifiesto ausente. El grado de exactitud queda por demostrar, incluso si el DCP es personalizado.

DCP-001: leer cabecera/IFD del archivo de perfil, validar offsets, tipos, recuentos, byte order, dimensiones y límites de memoria. Inventariar etiquetas conocidas y desconocidas, valores racionales exactos, orientación de matrices y condiciones de aplicación. Registrar SHA-256 y nombre/modelo; no sustituir un perfil inválido por valores genéricos sin autorización. Distinguir etiquetas de DCP de las que pertenecen al DNG de entrada (`AnalogBalance`, `CameraCalibration`, `AsShotNeutral`, `AsShotWhiteXY`, `BaselineExposure`, firmas). Verificar `ProfileCalibrationSignature` frente a `CameraCalibrationSignature` cuando aplique. Un DCP de tres componentes no transforma cuatro fases CFA directamente.

## 2. Ruta matemática de referencia

Usar vectores columna; en arrays de píxeles por filas, `rgb @ M.T`. No confundir `color_characterization.vector_convention=row` (ajuste interno) con `profile.matrices.*.vector_convention=column` (DCP). Sean C=ColorMatrix, F=ForwardMatrix, AB diagonal de AnalogBalance, CC matriz de CameraCalibration compatible por firma y w blanco de escena en XYZ (Y=1). En la ruta de tres componentes:

$$P=AB\,CC,\quad XYZtoCamera=P\,C.$$

Si la selección de blanco se expresa como xy/XYZ, se obtiene `n = P @ C @ w`; si se expresa como camera neutral, se utiliza la coordenada en el dominio correcto y se determina el blanco de acuerdo con la especificación. La elección de escala de n afecta la exposición; la representación del neutral y su anclaje deben ser explícitos. Con F presente:

$$n_r=P^{-1}n,\qquad M=F\operatorname{diag}(1/n_r)P^{-1},\qquad XYZ_{D50}=M\,RGB_{camera}.$$

DCP-002: no aplicar CAT Bradford adicional después de F, que tiene salida D50. No invertir C y aplicar F como dos transformaciones sucesivas. Si F no está disponible, ruta distinta: para n=3 y matriz no singular, obtener XYZ de cámara mediante inversa de P C y adaptar el blanco seleccionado a D50 según especificación (Bradford lineal como referencia). Resolver normalización y blancos según modo; no aplicar también una diagonal de WB sin justificación. Matrices singulares, neutral con componentes no positivas, dimensiones incompatibles: error. Validar `F @ ones` frente a blanco D50 con tolerancia de serialización; no renormalizar silenciosamente.

## 3. Caso real: fixture Nikon D90

El DCP descrito en el JSON es de un iluminante D65, curva identidad, sin HueSatMap ni LookTable. `BaselineExposureOffset=0`, `default_black_render=1`. AB/CC se serializan ahora en `profile.evaluator_context` como identidad, con fuentes `evaluator_default_identity`. El DCP embebido de 404 bytes confirma las matrices exportadas. La siguiente ecuación reproduce los siete vectores con los valores serializados; no valida el archivo RAW ni la exactitud física:

```python
import numpy as np

C = np.array([[0.5265, -0.1021, -0.0321], [-0.4442, 0.9813, 0.1862], [-0.0849, 0.1467, 0.6037]])
F = np.array([[0.7999, 0.1977, -0.0333], [0.3568, 0.885, -0.2418], [0.0164, -0.133, 0.9418]])
w = np.array([0.9504559270516716, 1.0, 1.0890577507598784])
n = C @ w
M = F @ np.diag(1 / n)
rgb = np.array([0.3276138638929202, 0.6823822422777053, 0.6147132165826785])
xyz = M @ rgb
# [0.8699905998456902, 0.9088965476275371, 0.6958880268985755]
```

DCP-003: preservar el neutral efectivo [0.36335629179331297,0.7618900303951368,0.7234704559270517] para el ensayo. El neutral medido [0.4782569099056281,1,0.9082634040674264] NO es equivalente ni por escala ni por cromaticidad. Un blanco normalizado a G=1 sin mantener escala modifica Y. No utilizar `camera_declared_gains` como neutral, ni la inversa de ganancias sin registrar anclaje. Para otros RAW, selección de blanco de toma, de sesión confirmada o manual; registrar fuente y vector efectivo y, cuando sea necesario, resolver su correspondencia con C y P. Los vectores no autorizan reutilizar el neutral de la D90 para otra cámara.

DCP-004: los datos de entrenamiento se prepararon mediante aproximación Bradford D50→D65, mientras que los vectores del evaluador están en XYZ D50. La adaptación de la referencia durante el perfilado no se reaplica al RGB reconstruido. El SPD no está medido; el perfil no garantiza exactitud espectral general. XYZ relativos a blanco D50, no valores de luminancia absoluta.

## 4. Modos y alcance progresivo

| Modo | Semántica |
|---|---|
| `evaluator_reproduction` | Usa contexto explícito del productor y ejecuta exactamente las operaciones de los vectores; sin curva/offset si estos los excluyen |
| `colorimetric` | Aplica caracterización autorizada, neutral explícito y sin componentes estéticos; declara exclusiones |
| `matrix_only` | Aísla matrices; no afirma aplicar íntegramente un perfil con LUT |
| `dcp_specification` | Objetivo posterior de conformidad de estructuras soportadas; no se publicita como completo en H05 |

DCP-005: un perfil con etiquetas relevantes no implementadas se rechaza para reproducción estricta; inspección y modo parcial deben identificar explícitamente lo omitido. Priorizar: DCP simple de nuestro productor, después ruta sin F, después doble iluminante (interpolación en temperatura recíproca conforme a versión), y perfiles triples/custom más adelante. Registrar selección y ponderación de matrices y tablas. Evitar extrapolación no definida. Doble iluminante implementado para matrices según `docs/adr/ADR-007-dual-illuminant-interpolation.md`; tablas y perfiles triples siguen pendientes.

DCP-006: HueSatMap no es necesariamente estética; puede formar parte del ajuste colorimétrico y su omisión invalidar el perfil. Implementar conforme a DNG: transformación a RGB de primarias de referencia ProPhoto/ROMM, HSV, codificación de valor según tags, interpolación y retorno; definir fuera de rango y negativos, tratamiento cíclico del tono. Verificar orden exacto respecto a exposición, LookTable y curva en versión objetivo; no modelar estas estructuras como LUT RGB 3D genérica. LookTable y ProfileToneCurve no se activan en científico por defecto si son de representación. Curva identidad del ejemplo no demuestra que otro revelador externo no aplique compensaciones.

DCP-007: `BaselineExposureOffset` y `BaselineExposure` (archivo) se registran por separado y su eventual aplicación pertenece a una ruta documentada. `DefaultBlackRender` no es nivel de negro del sensor; no introducir un ajuste de sombras opaco. Ganancia residual del manifiesto se resuelve en módulo de calibración y se aplica después de caracterización solo si autorizada. En el fixture se conserva identidad y k=1 por defecto; los vectores de k=1.02244833 prueban cálculo, no autorización.

## 5. Validación y aceptación

| ID | Caso | Criterio |
|---|---|---|
| DCP-T01 | 7 vectores RGB→XYZ del JSON actualizado | Error absoluto ≤1e-9 float64, misma escala de neutral |
| DCP-T02 | 5 vectores XYZ→XYZ con ganancia | Error ≤1e-9; preservación xy cuando definido |
| DCP-T03 | Blanco, primarias, grises, negativos, HDR | Resultados finitos en dominio válido; no clipping implícito |
| DCP-T04 | F presente vs ausente, AB/CC no identidad, firmas | Fixtures independientes, comparación con fórmula normativa |
| DCP-T05 | Lectura del DCP real (fixture comparativo) | Hash y etiquetas seleccionadas coinciden con el binario embebido; añadir prueba de DCP externo y parser general |
| DCP-T06 | Interpolación de iluminantes, HueSatMap y curva | Pruebas posteriores con perfiles dedicados; no usar el D90 como prueba suficiente |
| DCP-T07 | Comparación con productor y DNG SDK | Equivalencia por etapa; distinguir diferencias deliberadas del modo científico |
| DCP-T08 | Matrices transpuestas, mal condicionadas, neutral duplicado | Detección, errores o advertencias explícitas |

H05 no requiere DCP universal ni equivalencia visual con ACR. Su entrega mínima es el adaptador JSON autónomo, un inspector binario y un evaluador matricial común compatible con perfiles de un iluminante. Verificar con vectores y, con el binario embebido y, cuando se obtenga, un binario externo como fixture comparativo; no exigir binario para ejecutar un JSON suficiente. H07 requiere además exportación lineal y evaluación sobre una captura real. Bibliografía adicional: Karaimer y Brown (2016), *A Software Platform for Manipulating the Camera Imaging Pipeline*; Akkaynak et al. (2014), DOI 10.1364/JOSAA.31.000312.

## 6. Contexto efectivo del productor y completitud JSON

Fuente: `calibration_json_technical_reference.md` §4, `profiles/dcp/renderer.py` (`evaluate_dcp_profile`), `characterization_manifest/dcp_bridge.py` (`evaluate_dcp_scientific`). El contexto científico del productor fija `apply_hue_sat_map=True`, `apply_look_table=False`, `apply_tone_curve=False`, `apply_baseline_exposure_offset=False`. AB/CC identidad en ausencia de contexto explícito; si se suministra `ProfileContext.camera_neutral`, prevalece, en otro caso n=AB·CC·CM1·Wsrc. Mantener escala original del neutral y utilizar la ecuación de §2. No normalizar a G=1 por conveniencia. No asumir identidad para perfiles de terceros o versiones/contextos desconocidos. El RAW actual puede tener AB/CC distintos; eso exige resolución compatible, no sobrescritura silenciosa.

La escritura del productor usa SRATIONAL con denominador 10000 (cuantización típica máxima ≈5e-5 por coeficiente con redondeo). Para reproducción emplear valores exportados, no matriz continua del ajuste; comparar racionales/valores del binario cuando exista. `F @ ones` puede diferir ligeramente del blanco D50 por cuantización; no corregirlo silenciosamente. La escala XYZ de referencia es Yw=1 y el RGB nominal normalizado conserva negativos y >1. F ausente: Bradford de blanco fuente a D50 por inversa de AB·CC·CM; validar elección de blanco y condicionamiento.

| Estructura | Requisito para JSON autónomo |
|---|---|
| Matrices e iluminantes | Valores completos por iluminante, dirección, convención y selección/interpolación soportadas |
| Contexto | AB/CC efectivos y firmas cuando correspondan, neutral/blanco y escala, flags de evaluación y versión; identidad documentada solo dentro del contrato conocido |
| HueSatMap | Si activo, dimensiones, codificación y todos los datos por iluminante, orden y límites HSV; no basta `present=true` |
| LookTable y curva | Datos completos cuando se activen; exclusión explícita para modo científico, identidad comprobable |
| Exposición/negro de representación | Offset y flags; separar BaselineExposure del RAW, no usar DefaultBlackRender como negro electrónico |
| Evidencia | Vectores por ruta y referencia de perfil; hash binario verificado si embebido o externo, solo declarado si no hay bytes |

Los campos anteriores son requisitos del consumidor, no afirmaciones de que todos estén actualmente exportados. Para el ejemplar D90 actualizado la ruta JSON es suficiente para reproducir siete casos y conserva íntegramente los 404 bytes del DCP embebido, verificados por hash. Para otros perfiles, la autonomía depende de integridad, completitud y soporte efectivo; todavía falta probar mapas activos. El binario embebido puede aportar etiquetas que no se duplican en JSON. En HueSatMap los límites en HSV son parte del algoritmo y pueden acotar valores fuera de gamut, a diferencia de la ruta matricial sin clipping.

DCP-T09: verificar JSON-only, binario-only y par coincidente con mismo contexto; pruebas adicionales para AB/CC no identidad, mapas activos sin payload, perfiles de otros iluminantes y casos RGB negativos/1/>1. Los cinco vectores reales se complementan ahora con dos vectores sintéticos del productor (<0 y >1); falta RGB exactamente 1 y LUT activa. Los tests sintéticos propios no se etiquetan como evidencia del productor.


## 7. Inspección del DCP embebido y contexto efectivo (revisión 0.3.0)

DCP-008: separar el adaptador de bytes DCP de su origen (archivo externo o base64). Para `embedded_base64`, validar antes de interpretar según CAL-015/016. El fixture presenta cabecera little endian `II`, magic 0x4352, IFD en offset 8 y diez etiquetas. El parser de producción debe manejar offsets, tamaños, tipos y endianness de la especificación, no asumir esta estructura concreta. La auditoría limitada verificó matrices SRATIONAL 10000, iluminante D65 (21), nombre/modelo, curva [(0,0),(1,1)], offset 0, DefaultBlackRender=1 y ausencia de HueSatMap/LookTable. El inventario incluye también 50941 y 50942 (metadatos de perfil); no confundir cobertura de etiquetas relevantes con equivalencia semántica de todas las etiquetas. `ifd_tag_inventory=[]` y `structural_status=null` del productor no sustituyen inspección. SHA-256 coincide con todas las referencias; no autentica al productor.

DCP-009: preferir contexto efectivo serializado, no reconstruir AB/CC por inferencia si ya se aportan. Verificar n y blanco con los vectores; en contexto de reproducción la fuente de neutral es `derived_from_color_matrix_1_and_reference_white`. Con `ProfileContext` explícito, no exigir n=PCw si el contrato usa neutral suministrado. La prueba actual no demuestra soporte de AB/CC no identidad, firmas, multi-iluminante ni LUT activa.

`profile.hue_sat_map` ahora declara `axis_order=[value,hue,saturation,component]`, `components=[hue_shift_degrees,saturation_scale,value_scale]`, `maps=[]`, dims/encoding=null y present=false. Estos campos documentan la estructura potencial, no un mapa activo. Para una LUT presente, comprobar dimensionalidad, payload por iluminante, codificación, orden, valores finitos y consistencia con el binario; si solo se conserva en binario verificado, obtenerla de él. Exigir fixtures reales y algoritmo DNG contrastado antes de activarla. Un mapa presente que no pueda evaluarse impide declarar reproducción completa.

DCP-T10: incluir los dos casos de borde del productor: RGB [-0.05,0.1,0.2] → XYZ [-0.0933280278746753,0.0002162097955274019,0.2406428484690664]; RGB [1.2,0.8,0.4] → XYZ [2.830882391927106,1.9739265856735493,0.43522136327808175]. Error absoluto float64 ≤1e-9, sin clipping. Añadir tests locales para RGB=1, LUT fuera de rango y contextos no identidad; distinguirlos de evidencia exportada.
