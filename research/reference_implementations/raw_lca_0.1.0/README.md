# raw-lca 0.1.0 — registro cromático lateral en CFA

Prototipo integrable de Python para Bayer (RGGB, BGGR, GRBG y GBRG). No lee RAW ni ejecuta demosaicing: recibe el mosaico lineal de nuestro revelador y devuelve el mismo tipo de mosaico, sin alterar las muestras verdes. No se requieren cartas normalizadas. El simulador incluido es únicamente un banco de regresión sintético.

## Instalación

Desde el directorio descomprimido, en el entorno Python 3.10+ del revelador:

```powershell
python -m pip install -e ".[fast,plots,test]"
python -m pytest -q
python examples/demo.py --output demo_output
```

Dependencias esenciales: NumPy y SciPy. Opcionales: Numba (`backend="numba"`), Matplotlib (exportación gráfica), pytest. Si ya hay un entorno CuPy/CUDA compatible, `backend="cuda"` habilita el remuestreo por bloques mediante CuPy; no se instala automáticamente una versión de CUDA. El backend CUDA no se ha ejecutado en el entorno de validación. El backend automático de medición es CPU para todos los casos.

## Contrato de entrada

```python
from raw_lca import Frame, Config, process, export_report

frame = Frame(mosaic=raw_linear_float32, cfa="RGGB",
              valid=valid_mask, white_level=1.0)
result = process(frame, mode="auto", backend="numba")
if result.applied:
    corrected_cfa = result.correction.mosaic
else:
    corrected_cfa = frame.mosaic
valid_out = result.correction.valid
export_report(result, "diagnostics/lca")
```

- `mosaic`: matriz bidimensional NumPy `float32` o `float64`, lineal, con nivel negro ya sustraído y correcciones radiométricas necesarias ya realizadas. No presupone rango [0,1] salvo que se declare `white_level=1.0`. No aplica balance de blancos, gamma, matrices de color, clipping ni demosaicing.
- `cfa`: patrón de los cuatro fotositos iniciales del área activa, en orden por filas. No es el patrón del sensor bruto con márgenes si la fase cambia al eliminar éstos. Las dos fases verdes deben estar radiométricamente conciliadas antes de llamar a la librería. No se aplica ecualización interna.
- `valid`: máscara booleana opcional; excluye muestras defectuosas, no disponibles o que no deban entrar en el remuestreo. Si hay niveles blancos distintos por fase, la aplicación puede construir una máscara específica. `white_level` escalar sólo excluye zonas casi saturadas de la medición; no modifica ni invalida por sí solo el remuestreo. Si se desconoce, la detección de saturación es incompleta.
- Entrada: área activa completa, no rotada ni recortada geométricamente. Las coordenadas de ROI se refieren a esta misma matriz (x derecha, y abajo, centros de fotosito enteros, origen 0). No debe activarse otra TCA ni aplicarse antes una corrección de distorsión.
- Salida: dimensiones, patrón y tipo flotante conservados. G bit a bit intacto, salvo que el sistema anfitrión lo procese después. No hay modificación in-place. La máscara señala resultados cuyo soporte de interpolación es válido. En coordenadas sin soporte válido se conserva el valor original como respaldo, **pero queda marcado como inválido**: no debe interpretarse como valor corregido. El consumidor debe decidir recorte común, relleno controlado o propagación de máscara. El demosaicing puede extender la influencia de muestras inválidas a los vecinos.

## Modos

| Modo | Entrada | Comportamiento |
|---|---|---|
| `disabled` | frame | copia sin intervención |
| `auto` | frame | detecta bordes en todo el campo, ajusta y valida |
| `auto_roi` | frame, `roi=(x0,y0,x1,y1)` | limita la estimación a ROI; la aplicación siempre es global |
| `manual` | frame, Profile | aplica parámetros explícitos; diagnóstico opcional |
| `profile` | frame, Profile | aplica perfil previo; diagnóstico opcional |

Un ROI pequeño no permite inferir un modelo óptico no lineal global. Cuando la cobertura resulta insuficiente, se estima como máximo una escala lineal por canal y se devuelve `ROI_EXTRAPOLATION_REQUIRED`, sin modificar el mosaico. Se puede autorizar explícitamente la extrapolación mediante `Config(allow_roi_extrapolation=True)`. En ese caso, si se verifica la reducción local, el estado es `CORRECTION_APPLIED_LOCAL_EVIDENCE`, no una certificación global. Para una única transición centrada, es posible seleccionar una ROI de 48×48 (tamaño por defecto), con margen a ambos lados; las ROI menores necesitan reducir `Config.roi_size` (mínimo 24, par). La geometría jamás se renormaliza al ROI.

```python
roi = (3500, 100, 3700, 300)  # extremos exclusivos
r = process(frame, mode="auto_roi", roi=roi,
            config=Config(allow_roi_extrapolation=False))
# Si se desea aceptar expresamente la hipótesis radial lineal:
r = process(frame, mode="auto_roi", roi=roi,
            config=Config(allow_roi_extrapolation=True), backend="numba")
```

### Ajuste manual

```python
from raw_lca import manual_profile
p = manual_profile(frame.geometry, red_px=+1.25, blue_px=-0.80)
r = process(frame, mode="manual", profile=p, diagnose=False, backend="numba")
```

`red_px` y `blue_px` son desplazamientos radiales **observados en el origen** respecto al verde en el radio de referencia (esquina más alejada). Signo positivo: el canal aberrado presenta una magnificación superior, por lo que la corrección consulta muestras más exteriores. No es el desplazamiento visual del contenido corregido, que tiene signo contrario. Se admiten además `red_xy=(dx,dy)` y `blue_xy=(dx,dy)` en píxeles de sensor como ajustes manuales de traslación, no como modelo físico de LCA radial. La interfaz anfitriona puede imponer límites de control. Para una previsualización, aplicar siempre al original, no al resultado de la intervención precedente.

### Perfil previo

```python
from raw_lca import Profile
p = Profile.load("optical_lca.json")
r = process(frame, mode="profile", profile=p, diagnose=False, backend="numba")
```

`Profile` contiene geometría, patrón CFA, centro óptico, coeficientes radiales, traslación opcional, procedencia y metadatos. `p.save(...)`, `Profile.from_dict(...)` y `p.to_dict()` permiten intercambio JSON versionado. Los perfiles no se reescalan automáticamente ni se aplican si no coincide la geometría y patrón. La aplicación anfitriona debe comprobar identidad cámara/objetivo, focal, enfoque, iluminante y condiciones de validez. Sólo se guarda como perfil calibrado reutilizable un resultado aceptado y cuya transferibilidad haya sido validada. Los resultados rechazados pueden contener un **perfil candidato** que no debe activarse automáticamente.

### Lensfun

Se define `ExternalTCA` en `profiles.py`. Un adaptador futuro proporcionará una función `mapper(channel, x, y)` que devuelve coordenadas de origen de cada punto de salida en píxeles del área activa, TCA exclusivamente, G identidad. `profile_from_external_mapper` ajusta un perfil radial interno y comprueba la discrepancia máxima sobre una segunda malla intercalada (tolerancia por defecto 0,05 px). Si no es representable, rechaza la importación. Esta prueba discreta no demuestra una cota continua. No se incluye lectura XML, selección de lente, enlace con Lensfun ni conversión directa de sus coeficientes. Los modelos `poly3` y `acm` no necesariamente son representables por nuestra familia par. La integración debe utilizar una versión concreta de Lensfun, respetar su factor de recorte/normalización y aplicar sólo TCA. No aplicar doble TCA.

## Modelo y procedimiento

En coordenadas de sensor completo, para cada canal c=R,B: `T(p)=p+(p-center)*(k0+k1*r²+k2*r⁴)+translation`, donde `r=norm(p-center)/Rmax`. Es un mapeo salida→origen. El centro es fijo en la estimación automática, por defecto centro geométrico del área activa. El perfil permite fijar otro centro. Los modelos lineal/cúbico/quíntico contienen 1/2/3 términos y verifican positividad de autovalores radiales y tangenciales del jacobiano en el dominio. No se estima un campo arbitrario, descentramiento tangencial ni centro libre.

La estimación `measure_lca` sigue estas etapas:

1. Proxy verde reducido 2× construido a partir de las dos fases G. Gradientes Sobel (en vez de Scharr, decisión de este prototipo) y tensor de estructura, candidatos por teselas, prioridad radial y reparto por sectores/anillos.
2. ROI nativas, no solapadas entre observaciones aceptadas. Ajuste de ESF gaussiana integrada (erf) a posiciones reales de fotositos. Normal del borde refinada en G y fijada para R/B; amplitud, fondo, posición y anchura por canal. SciPy `least_squares`, pérdida soft-L1 y jacobiano analítico. No hay proyección variable ni SI en esta versión.
3. Rechazo de regiones por saturación (si se conoce nivel blanco), soporte, contraste, SNR, consistencia de cromaticidad, error del modelo, insuficiencia de fases subpíxel, límite de desplazamiento o incertidumbre aproximada. La prueba cromática compara la relación oscuro/claro de cada canal, independiente de ganancias constantes; no certifica que los materiales sean acromáticos.
4. `fit_lca`: IRLS ponderado Huber sobre desplazamientos proyectados, sin dividir por el coseno del ángulo. Selección de grado mediante partición interna del conjunto de ajuste cuando hay suficientes muestras; conjunto de verificación externo a ajuste/selección de orden. Magnitud y significación mínimas, control de condicionamiento y cobertura. Valores de `Config` son heurísticos provisionales, no normativos.
5. `apply_lca`: remuestreo exclusivo R/B en sus subretículas, con fase CFA explícita. Bilineal, Catmull-Rom (por defecto), Lanczos-3 normalizado. Backend NumPy por bloques, Numba CPU fusionado/paralelo opcional o CuPy por bloques (experimental). Sin mapas completos de desplazamientos.
6. `process` vuelve a medir las mismas regiones de verificación sobre el CFA candidato. Compara RMS proyectado, exige reducción relativa por canal seleccionado y una tasa mínima de re-medición. Si falla, devuelve mosaico original. El conjunto externo también sirve a la decisión de aceptación, por lo que no equivale a una evaluación independiente final de generalización. En ROI pequeña la verificación es local y no independiente del ajuste.

## Diagnóstico

`Result` contiene `status`, `applied`, `profile`, `statistics`, `observations`, `after` y `correction`. `to_dict()` es serializable en JSON. Las observaciones incluyen coordenadas, motivos de rechazo, desplazamientos firmados, errores estándar aproximados, ESF binned para visualización y parámetros de ajuste. `export_report` genera `diagnostic.json`, `roi.png`, `radial.png` y hasta seis gráficos ESF antes/después, cuando existen datos. Las gráficas de candidatos rechazados se deben interpretar como intentos, no imágenes finales aplicadas. El intervalo de la curva es ±2 errores estándar condicionales aproximados, no incertidumbre metrológica calibrada. Los residuos son desplazamientos **proyectados sobre normales de borde**, no errores vectoriales 2D ni una medición ISO.

Estados: `DISABLED`, `IDENTITY`, `INSUFFICIENT_FEATURES`, `INSUFFICIENT_COVERAGE`, `MODEL_ILL_CONDITIONED`, `MODEL_NOT_CONFIRMED`, `NO_SIGNIFICANT_LCA`, `ROI_EXTRAPOLATION_REQUIRED`, `VALIDATION_FAILED`, `CORRECTION_APPLIED`, `CORRECTION_APPLIED_LOCAL_EVIDENCE`, `CORRECTION_APPLIED_UNVERIFIED` (manual/perfil, incluso si hay observaciones descriptivas). Los estados negativos indican falta de evidencia o limitación del modelo, no garantizan ausencia física de aberración. La anchura sigma antes/después sirve como indicador diagnóstico de dispersión; no implementa medición normativa de MTF ni un umbral de protección MTF. No se corrige LoCA ni purple fringing. No hay dependencia de algoritmos demosaicing concretos.

## Integración con demosaicing propio

```python
r = process(frame, mode="auto", backend="numba")
# Usar las dimensiones y la fase CFA originales. Propagar la máscara.
rgb = own_demosaicing(r.correction.mosaic, pattern=frame.cfa)
```

La firma de `own_demosaicing` es ilustrativa. El contrato permite MHC (Malvar–He–Cutler), Menon/DDFAPD, AHD y otros demosaicers Bayer. La compatibilidad es de formato, no una prueba realizada sobre nuestras implementaciones propietarias. Cada motor debe admitir float32/64 o contar con un adaptador de rango explícito; no convertir a 8 bits, no repetir la sustracción del negro y no aplicar otra corrección de LCA. El orden relativo con denoise, balance de blancos y recuperación de luces altas se debe validar; el remuestreo correlaciona el ruido y puede generar valores fuera del rango físico con kernels de lóbulos negativos. No se recortan automáticamente dichos valores.

## Límites y próximos pasos

Este paquete es una primera implementación independiente, no un producto metrológico validado ni un sustituto certificado de un revelador comercial. La estimación automática CPU todavía necesita optimización y un banco de RAW reales (incluidas obras cromáticas, bordes muy nítidos/aliasing y ópticas descentradas). La familia radial no cubre toda LCA; el ajuste erf presupone una LSF aproximadamente simétrica. La incertidumbre es condicional y no incorpora sistemáticamente sesgos, correlación espacial, errores de normal ni cobertura espectral. El simulador genera bordes analíticos con blur y ruido gaussiano, no una simulación óptica completa. Numba se prueba en CPU; CuPy no. No se implementa todavía SI de Petersson, registro de discos, perfiles Lensfun nativos ni protección cuantitativa MTF/NPS. No se han usado cartas normalizadas para el funcionamiento de la librería. La validación empírica futura puede usar datos sintéticos y capturas reales con transiciones conocidas, sin exigir cartas comerciales.

Fuentes conceptuales: Petersson, Grahn y Rasmusson (2021), DOI 10.1109/ACCESS.2021.3096201 (corrección sobre Bayer, no reproducción de su algoritmo SI); Mallon y Whelan (2007), Pattern Recognition Letters 28, 125–135 (modelo geométrico); Rudakova y Monasse (2014), DOI 10.1007/978-3-642-53842-1_2 (registro geométrico de alta precisión, sin integrar discos); Wang, Pedersen y Thomas (2014), DOI 10.1109/EUVIP.2014.7018410 (interacción CA/demosaicing). El código es una implementación propia a partir de los principios discutidos, no una copia de RawTherapee/Darktable. Revisar licencias de dependencias y establecer licencia de distribución del proyecto antes de empaquetar un producto comercial.
