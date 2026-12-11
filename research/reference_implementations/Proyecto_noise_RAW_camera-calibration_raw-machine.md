# Proyecto de implementación: caracterización del ruido y restauración RAW

**Aplicaciones:** `camera-calibration` y `raw-machine`  
**Versión del pliego:** 1.0 · 11 de diciembre de 2026  
**Estado:** especificación técnica para desarrollo; valores iniciales sujetos a validación.  
**Ámbito:** fotografía científica, reproducción y digitalización del patrimonio cultural.

## 0. Mandato para el desarrollo

Implementar una etapa común de caracterización del ruido en el dominio CFA lineal y un motor de restauración RAW capaz de utilizar los resultados de esa caracterización o estimarlos automáticamente. El mismo código de análisis de cartas debe ejecutarse en ambas aplicaciones. El manifiesto de calibración será el único mecanismo de persistencia y transporte de los modelos reutilizables en esta fase; no se desarrollará una base de datos de perfiles.

El agente de desarrollo deberá inspeccionar primero los repositorios existentes: estructuras de dominio RAW, decodificador, máscaras CFA, detección de cartas, extracción de ROI, estadísticos, esquemas JSON, operadores de revelado, interfaz gráfica y pruebas. Los nombres de módulos y firmas propuestos en este documento son contratos conceptuales; deberán adaptarse a las convenciones del código real. No se autoriza una reescritura de los subsistemas de color, tonalidad, WB o detección de cartas para introducir esta funcionalidad.

La primera entrega debe funcionar de extremo a extremo con una sola captura. No confundir la estimación espacial de ruido de una captura con una medición aislada de ruido temporal. No afirmar conformidad EMVA 1288 ni ISO 15739 por ejecutar esta metodología. No tratar los resultados de una regresión sobre los datos existentes como perfiles validados de sensor.

### 0.1. Alcance acordado y prioridades

| ID | Entrega | Prioridad |
|---|---|---|
| N-01 | Núcleo compartido de análisis estadístico, modelo de varianza, dominio y serialización | Obligatoria |
| N-02 | Estimación sobre ROI de carta detectada en camera-calibration; una captura | Obligatoria |
| N-03 | Exportación automática de `noise_statistics` junto al perfil de color | Obligatoria |
| N-04 | Resolución del modelo en raw-machine: manifiesto → carta actual → estimación ciega | Obligatoria |
| N-05 | Denoise CFA-NLM consciente de fase y varianza; intensidad configurable | Obligatoria |
| N-06 | Diagnóstico antes/después, mismo muestreo de carta y registro del revelado | Obligatoria |
| N-07 | Validación cuantitativa, comparación CPU/GPU, controles de seguridad | Obligatoria |
| N-08 | GAT + CFA-BM3D como segundo algoritmo de alta calidad | Ampliación dentro de la línea clásica, después de N-01 a N-07 y revisión de licencia |
| N-09 | Wavelet perfilada RGB lineal como etapa posterior alternativa/experimental | Ampliación después de validar propagación del ruido |

Quedan fuera de la primera entrega: capturas múltiples como entrada de la calibración, bases de datos externas o locales de perfiles, interpolación de perfiles entre ISO, caracterización de PRNU/DSNU, corrección de banding, redes neuronales, JDD extremo a extremo, CFA no Bayer y optimización de todos los demosaicers. Se podrán usar capturas repetidas en el banco de pruebas, no como requisito del flujo de usuario.

## 1. Arquitectura funcional definitiva

```text
camera-calibration                         raw-machine
------------------                         -----------
RAW + carta detectada                      RAW + perfil de color requerido
          |                                            |
          v                                            v
Decodificación / dominio CFA                 Decodificación / dominio CFA
          |                                            |
          v                                            v
Detección + ROI existentes                  Resolución del modelo de ruido
          |                                    |      |       |
          v                                    |      |       +-- C. Sin carta:
Muestreo CFA nativo                            |      |           estimación ciega
          |                                    |      +-- B. Carta en el RAW actual:
          v                                    |          mismas ROI y mismo analizador
Analizador compartido                          +-- A. Manifiesto compatible
          |                                             |
          +--> Diagnóstico de ruido                     v
          +--> Modelo Poisson-Gaussiano         ResolvedNoiseModel
          |                                             |
          v                                             v
Manifiesto JSON (DCP + noise_statistics) ---> Mapa de varianza + política de fuerza
                                                        |
                                                        v
                                                 Denoise CFA
                                                        |
                                                        v
                                                 Demosaicing existente
                                                        |
                                                        v
                                              WB / DCP / correcciones existentes
                                                        |
                                                        v
                                              Imagen + informe del revelado
```

El perfil cromático es requisito del revelador, según nuestra arquitectura. La ausencia de nuestro manifiesto no elimina dicho requisito: el usuario podrá utilizar otro perfil de color que raw-machine admita, pero no dispondrá necesariamente del modelo de ruido embebido. La política de selección de color y la de selección del ruido deben ser independientes.

En ambos programas, las estadísticas de ruido de entrada siempre se calculan sobre el CFA original, nunca sobre la previsualización, la imagen restaurada o el RGB demosaificado. El análisis del resultado será una rama posterior, sin retroalimentar automáticamente el ajuste del modelo de ruido.

### 1.1. Tres escenarios de revelado

| Escenario | Fuente del ruido | Comportamiento |
|---|---|---|
| A. Manifiesto propio con modelo utilizable | `manifest` | Reutilizar automáticamente tras validar compatibilidad, calidad y rango de señal. No exigir carta en la imagen. |
| B. Sin modelo utilizable; carta detectada en el RAW actual | `chart_current` | Ejecutar el mismo analizador de camera-calibration con las ROI ya existentes. No es necesario regenerar el DCP. |
| C. Sin modelo ni carta apta | `blind_current` | Estimar ruido a partir de bloques homogéneos del mosaico. Aplicar por defecto una restauración mínima; permitir configuración de algoritmo e intensidad. |

Si la estimación no es fiable, el modo automático conserva las muestras originales y registra el motivo. El término «automático» no equivale a filtrar todas las imágenes obligatoriamente. Si el usuario selecciona una fuente de forma explícita, no cambiarla silenciosamente por otra: mostrar su estado y permitir elegir AUTO o confirmar una alternativa.

### 1.2. Principios de diseño

- Un único núcleo matemático para los dos programas. No duplicar estimadores ni copiar funciones con pequeñas modificaciones divergentes.
- Separar modelo del ruido, política de restauración y algoritmo de denoise. El modelo no incluye preferencias estéticas ni intensidad de filtrado.
- Procesar en lineal, antes de operaciones cromáticas o tonales, sin cuantización intermedia a 8/16 bits.
- No alterar las mediciones del perfil de color. La rama de caracterización cromática se mantiene libre de denoise en la primera versión.
- Preservar el RAW de entrada y permitir reproducir el resultado a partir de sus parámetros, versiones y procedencia.
- No realizar corrección implícita de defectos, banding, WB, exposición o contraste dentro del denoiser.

## 2. Contrato con los datos existentes

El ejemplo `_DSC3537.json`, schema `1.0.0`, contiene un manifiesto de una Nikon D90 a ISO 200 y exposición aproximada 1/125 s. La geometría de carta está definida en coordenadas `RAW_VISIBLE` y la sección `raw_domain` documenta el patrón visible `GBRG`, el orden de planos `R,G1,G2,B`, la normalización por denominador común de 3827 DN y la preservación de negativos. El patrón visible está representado por la matriz `[[G1,B],[R,G2]]`. Estos valores son los de ese archivo, no constantes de todas las Nikon D90.

La sección `patch_measurements` contiene 24 mediciones con los siguientes campos útiles:

| Campo | Reutilización |
|---|---|
| `geometry.sampling_polygon` | Máscara de muestreo en RAW_VISIBLE |
| `geometry.local_subcells` | Geometría auxiliar y diagnóstico de heterogeneidad; sus medias no sustituyen los píxeles individuales |
| `cfa_mean`, `cfa_std`, `detrended_std` | Estadísticos previos para diagnóstico y comparación |
| `count_total`, `count_valid` | Recuento por fase CFA; verificar semántica y filtros aplicados |
| `gradient_magnitude` | Indicador auxiliar de tendencia |
| `saturated_fraction`, `near_saturation_fraction`, `negative_fraction` | Detección de censura y regiones problemáticas |
| `quality_status`, `quality_issues` | Evidencias existentes; aceptación colorimétrica no implica aceptación para ruido |
| `sample_domain`, `sampling_source`, `plane_order` | Control del dominio y la correspondencia CFA |
| `reference_y` | Identificación de nivel tonal de referencia; no usar como variable explicativa de la NLF |

`noise_statistics` existe con estado `not_requested`, `application_policy=diagnostic_only` y `temporal_noise_isolated=false`. Debe ampliarse sin invalidar los manifiestos antiguos. Ya aparecen parámetros `min_noise_fit_levels=5`, `min_noise_patch_pixels=16`, `max_noise_fit_heterogeneity=0.25` en `provenance.config`; auditar la implementación real y documentar cualquier migración. No asumir que dichos umbrales ya se aplican o son suficientes para el nuevo estimador.

El primer parche tiene 13 928 muestras CFA, unas 3 482 por fase. La detección usa `sampling_fraction=0.6`. Es una base adecuada para medir estadísticos locales, siempre que los píxeles originales estén disponibles y se apliquen controles específicos de ruido. La media recortada existente (`trimmed_mean`, 5 % por cola en el ejemplo) se utiliza para color; no reutilizar sin comprobar cómo se calcula la desviación. Un recorte de colas aplicado a ruido gaussiano reduce la dispersión y puede sesgar la calibración.

### 2.1. Auditoría previa requerida

1. Localizar la implementación real de `cfa_mean`, `cfa_std` y `detrended_std`: máscara, recorte, grados de libertad, unidad, eliminación de tendencias y posible fusión de verdes.
2. Localizar la función que construye `raw_domain` y su identificador, junto con el código que interpreta `processing_history` y `processing_fingerprint`.
3. Verificar cómo se mapean identificadores de parches de detección (`001`–`024`) a identificadores de referencia (`A1`–`D6`) y cómo afectan giros/inversiones; utilizar el mapeo resuelto, nunca asumir que la última fila es neutra para cualquier carta.
4. Localizar la etapa de raw-machine que recibe un CFA flotante antes del demosaicing. Si actualmente solo existe `rawpy.postprocess()`, construir una interfaz que acepte el mosaico restaurado sin aplicar otra vez normalización, WB, clipping o filtros implícitos. No reinyectar el resultado en un buffer entero como solución por defecto.
5. Revisar la interfaz de análisis de cartas de raw-machine. Reutilizar sus detecciones y ROI, pero acceder a las muestras CFA originales en coordenadas del sensor.
6. Preservar `profile.sha256`, que identifica el DCP, y las validaciones de color existentes. No mezclar el estado de validez de ruido con el del perfil cromático.

Si no se dispone de las muestras CFA (p. ej., manifiesto antiguo cargado sin su RAW), ofrecer solo un ajuste exploratorio sobre estadísticos existentes, marcado `diagnostic_only`. No inventar datos de ROI o incertidumbres.

## 3. Fundamento físico y representación del modelo

### 3.1. Función de nivel de ruido (NLF)

Para cada fase CFA c ∈ {R, G1, G2, B}, modelar la varianza condicional mediante:

$$v_c(x)=a_c x+b_c, \quad a_c\ge0,\ b_c\ge0.$$

$$\sigma_c(x)=\sqrt{v_c(x)}.$$

En condiciones ideales, $Y=a_c P+N$, $P\sim\mathrm{Poisson}(x/a_c)$ y $N\sim\mathcal{N}(0,b_c)$, por lo que la media esperada es x y la varianza es $a_cx+b_c$. En este caso a es el coeficiente asociado al ruido dependiente de la señal y b el de ruido independiente. Para una sola captura de carta, son coeficientes **efectivos estimados espacialmente**, no mediciones separadas de shot noise y read noise. [B01, B02]

Se conservarán los cuatro planos. La semejanza de G1 y G2 será un diagnóstico, no una restricción de igualdad. El motor deberá admitir también `gaussian_local` o `gaussian_constant` para la estimación ciega cuando no sea posible identificar a y b. No persistir esos modelos genéricos como calibración de cámara.

No introducir un término cuadrático de PRNU en v1: con una única captura puede absorber textura, gradientes y no uniformidades que no debemos eliminar. Registrar sospecha de ruido estructurado o de contaminación, no intentar corregirla dentro del modelo independiente Poisson-Gaussiano.

### 3.2. Dominio de señal

Para una muestra lineal decodificada en DN, d, con nivel negro B_c y denominador D_c:

$$s=d-B_c,\qquad x=s/D_c.$$

La variable x es la señal de cámara no balanceada, sin DCP, gamma, ajuste de exposición ni demosaicing. El denominador puede ser común, como en el ejemplo, o por fase si las aplicaciones lo soportan. No usar la señal máxima observada en la imagen como denominador.

Si se estima en DN corregido de negro:

$$a_{norm}=a_{DN}/D_c,\qquad b_{norm}=b_{DN}/D_c^2.$$

Para un cambio de unidades o ganancia lineal positiva $x'=g_c x$:

$$a'_c=g_c a_c,\qquad b'_c=g_c^2 b_c.$$

El rango validado también se transforma por g_c. Para una transformación afín $x'=gx+t$, la función formal es $v'(x')=ga(x'-t)+g^2b$; no interpretar el término independiente resultante como ruido de lectura si t no es cero. En v1, exigir que la corrección del negro sea compatible y no transferir offsets arbitrarios.

Si se aplica un flat field por píxel con ganancia conocida, el mapa de varianza se escala por $g(i)^2$ bajo la hipótesis de ganancia determinista. No transferir el modelo por simple factor ISO: cambios de ganancia electrónica, doble ganancia, compresión y modos de lectura pueden cambiar el proceso de ruido. Si hay no linealidades del decodificador, linealización pendiente o datos ya procesados, declarar dominio no soportado o implementar y validar explícitamente la transformación.

### 3.3. Negativos, clipping y mínimos numéricos

Preservar las observaciones negativas después de sustraer el negro. Solo la estimación piloto de la señal esperada utilizada para evaluar v se limita a valores físicamente no negativos. No sustituir los negativos por cero en la imagen.

La saturación y el clipping del negro son censura de observaciones; no asumir que la dispersión observada representa el ruido no censurado. Obtener máscaras del decodificador y de la adquisición, y excluir las regiones afectadas del ajuste. Un `black_level=0` inferido por el decodificador no demuestra ausencia de clipping en origen.

Utilizar un epsilon positivo dependiente de la escala únicamente para evitar divisiones por cero. No elevar b mediante un valor arbitrario y presentarlo como medido. Para a=b=0, b en frontera o ausencia de evidencia de sombras, limitar el rango de uso y aplicar la política de confianza; un intercepto nulo no significa que la cámara carezca de ruido de lectura.

## 4. Núcleo de datos compartido (`sensor_noise_core`)

Se propone un paquete Python local, versionado, reutilizado mediante dependencia normal de ambos repositorios (wheel privado o dependencia de un commit/release). No requiere servidor, plugin remoto ni base de datos. No debe depender de PySide6 ni de raw-machine/camera-calibration. Adaptar el nombre a la convención existente si ya hay una librería común.

```text
sensor_noise_core/
  domain.py             # RawDomain, CfaLayout, máscaras, conversiones
  types.py              # entradas/salidas y códigos de estado
  roi_stats.py          # extracción, subbloques y estadísticos por fase
  noise_estimators.py   # detrending, MAD, diferencias Haar
  quality.py            # aceptación de bloques y cobertura
  fit.py                # ajuste robusto NLF, incertidumbre
  chart.py              # caracterización de carta ya detectada
  blind.py              # estimación ciega (mismo ajuste)
  variance.py           # mapa de varianza y soporte
  compatibility.py      # verificación de aplicabilidad
  serialization.py      # contrato noise_statistics y migración
  diagnostics.py        # comparativas de señales, métricas y mapas
  transforms.py         # GAT, inversa, en fase posterior
  tests/
```

### 4.1. Tipos y firmas conceptuales

```python
@dataclass(frozen=True)
class RawNoiseInput:
    mosaic: NDArray  # H x W, float lineal normalizado; solo lectura
    cfa_layout: CfaLayout
    raw_domain: RawDomain
    acquisition: AcquisitionMetadata
    valid_mask: NDArray  # H x W, bool
    saturation_mask: NDArray
    defect_mask: NDArray | None
    capture_id: str

@dataclass(frozen=True)
class PatchROI:
    patch_id: str
    reference_id: str | None
    is_neutral: bool | None
    sampling_polygon: NDArray  # coordenadas RAW_VISIBLE, (x,y)
    quality_status: str

@dataclass(frozen=True)
class PlaneNoiseModel:
    a: float
    b: float
    signal_min: float
    signal_max: float
    parameter_covariance: NDArray | None
    confidence: str

# Nombres de interfaz, no código ejecutable definitivo
characterize_chart(raw: RawNoiseInput, rois: Sequence[PatchROI],
                   config: NoiseFitConfig) -> NoiseCharacterization
estimate_blind(raw: RawNoiseInput,
               config: BlindNoiseConfig) -> NoiseCharacterization
check_compatibility(model: NoiseModel, raw: RawNoiseInput,
                    policy: CompatibilityPolicy) -> CompatibilityResult
resolve_noise_model(raw, manifest, current_rois, options) -> ResolvedNoiseModel
make_variance_map(raw, model, pilot, policy) -> VarianceResult
compare_noise(before, after, rois, config) -> NoiseComparison
```

`RawNoiseInput` es un contrato: las aplicaciones adaptan sus objetos internos sin replicar los datos innecesariamente. Las máscaras deben conservar la geometría y los motivos de invalidez. La salida `VarianceResult` contiene `variance`, `supported_mask`, `pilot_info` y avisos. Un modelo que falle la validación nunca se devuelve como si fuera operativo.

## 5. Caracterización de ruido sobre carta (algoritmo CC-NLF-01)

La misma función `characterize_chart` se invocará desde las dos aplicaciones. Recibe el mosaico y las ROI ya disponibles; no detecta cartas, no realiza demosaicing, no necesita XYZ/Lab salvo para identificar neutros mediante la referencia y el mapeo existente. Su salida incluye observaciones por ROI, curva ajustada por fase, incertidumbre y estado de aplicabilidad. [B01, B02, B03]

### 5.1. Extracción en CFA nativo

1. Comprobar la correspondencia de `capture_id`, dimensión y sistema de coordenadas de la detección y el RAW. La orientación de la vista no altera por sí misma la orientación del sensor.
2. Rasterizar el `sampling_polygon` en la retícula RAW_VISIBLE nativa usando centros de píxel. Erosionar un margen inicial de 2 píxeles RAW si fuera necesario para evitar contaminación de bordes; no rectificar mediante homografía, rotar interpolando ni remuestrear el mosaico.
3. Intersectar la máscara del parche con las máscaras válidas y las de cada fase. Mantener el origen CFA absoluto durante cada recorte o tile. No asumir RGGB fijo.
4. Extraer R, G1, G2 y B sin fusionar verdes. Utilizar las posiciones declaradas por el decodificador; no identificar G1 y G2 únicamente por etiqueta de color si el decodificador las agrupa.
5. Detectar saturación y proximidad a los límites antes del ajuste. Excluir bloques con clipping apreciable, contaminación por reflejos o defectos. No eliminar todos los negativos no censurados.
6. Generar subbloques no solapados dentro de cada plano (punto de partida 12×12 muestras de fase = 24×24 píxeles RAW), manteniendo solo los soportes suficientemente interiores. La cuadrícula 5×5 existente puede reutilizarse si cumple estas condiciones. Un píxel no debe contarse varias veces como evidencia independiente.

### 5.2. Estimadores de señal y varianza local

Para cada bloque homogéneo k de una fase, calcular la media de señal $\mu_k$ en muestras válidas sin recorte rutinario de colas, además de media robusta como diagnóstico. Ajustar un plano local $f(u,v)=\beta_0+\beta_1u+\beta_2v$ por mínimos cuadrados o ajuste robusto con máscara de outliers documentada. Formar residuales $r=y-f$.

Estimador primario, si se utiliza OLS con soporte fijo completo:

$$\widehat v_{OLS}=\frac{\sum r_i^2}{n-3}.$$

El divisor n−3 corresponde a tres coeficientes ajustados; para diseños de rango inferior usar n−rank(X). Si se emplea regresión robusta, estimar la corrección o calibrar por simulación; no asumir que el mismo divisor elimina todo sesgo. No confundir la varianza de las medias de subceldas con la varianza de las muestras del sensor.

Estimadores complementarios:

$$\widehat\sigma_{MAD}=\frac{\mathrm{median}(|r-\mathrm{median}(r)|)}{0.67448975}.$$

Para un bloque 2×2 del plano de fase, el detalle diagonal de Haar normalizado es

$$h=(y_{00}-y_{01}-y_{10}+y_{11})/2.$$

En ruido independiente de varianza v aproximadamente constante dentro de ese soporte, $\mathrm{Var}(h)=v$; para ruido correlacionado o varianza cambiante esta identidad requiere corrección. Haar/MAD constituye un contraste de alta frecuencia, no un detector infalible de ruido. También se puede contrastar la varianza de diferencias entre muestras de fase adyacentes dividida por dos, pero las diferencias solapadas no son observaciones independientes. [B01, B02]

Evaluar cada estimador bajo condiciones sintéticas conocidas. No promediar indiscriminadamente estimadores incompatibles. Guardar discrepancias y escoger OLS detrended como referencia primaria cuando la homogeneidad y la ausencia de censura estén justificadas.

### 5.3. Filtros de calidad del bloque

Los umbrales siguientes son valores iniciales de ingeniería, configurables y registrados. No son criterios publicados de conformidad ni resultados validados. Ajustarlos con el banco de pruebas antes de habilitar uso automático de modelos de carta en producción.

| Parámetro inicial | Propuesta |
|---|---|
| `block_size_plane` | 12 muestras por lado |
| `min_valid_samples_block` | 96 (y cobertura ≥ 80 %; aplicar la condición más estricta) |
| `min_valid_samples_patch_plane` | 256 |
| `min_blocks_patch_plane` | 3 |
| `max_saturated_fraction` | 0.001 |
| `max_near_saturation_fraction` | 0.01 |
| `max_robust_scale_disagreement` | 0.35 entre sigma OLS y MAD, relativo a su mayor valor |
| `max_between_block_scale_cv` | 0.25 como aviso, evaluar después de ajustar por señal |
| `min_distinct_signal_levels` | 5 efectivos por fase |
| `min_signal_span` | 0.10 en dominio normalizado como referencia de identificabilidad |
| `bootstrap_replicates` | 200 para diagnóstico inicial, aumentar si se requieren intervalos estables |

La homogeneidad se evalúa con gradiente/tendencia, contenido estructural de baja frecuencia, coherencia entre subbloques y autocorrelación del residual en lags cortos. Calibrar límites de autocorrelación y gradiente con simulaciones de ruido; no descartar regiones por una sola métrica ruidosa. Rechazar máscaras insuficientes, regiones recortadas o con textura claramente identificable. Registrar todo rechazo: `INSUFFICIENT_SUPPORT`, `CLIPPING`, `STRUCTURE`, `NONUNIFORMITY`, `ESTIMATOR_DISAGREEMENT`, `INVALID_DOMAIN`.

Evitar seleccionar únicamente los bloques con varianza mínima: ese criterio favorece realizaciones aleatorias de bajo ruido. La selección de homogeneidad se realizará preferentemente con información de tendencia y componentes de baja frecuencia distintas de la usada para estimar la dispersión; comprobar sesgo de selección con ruido simulado. No seleccionar parches por el valor de R² que producen.

### 5.4. Selección de niveles y ajuste

Utilizar neutros como conjunto inicial porque proporcionan una secuencia tonal ordenada. Incorporar parches cromáticos válidos si amplían la cobertura por fase o aportan evidencia comparable. Los cromáticos tienen diferentes respuestas R/G/B y permiten cubrir niveles que los neutros no siempre alcanzan. Usar sus medias RAW, no reflectancia teórica, Y o L*.

La unidad primaria de evidencia será el parche (o un grupo espacial independiente) y sus bloques, no cada fotodiodo tratado como nivel de exposición distinto. Agregar varianzas de bloques comparables por fase con pesos por soporte efectivo, y evitar que un parche grande domine el ajuste. Los grupos de señal deben ser realmente distintos; el recuento de cinco parches casi idénticos no cumple cinco niveles efectivos.

Inicializar con mínimos cuadrados no negativos sobre (mu, v). Después realizar un ajuste robusto ponderado en escala relativa:

$$\min_{a,b\ge 0}\sum_k w_k\,\rho\left(\frac{v_k-(a\mu_k+b)}{s_k}\right),$$

con pérdida Huber o `soft_l1` y $s_k$ que aproxime la incertidumbre de la varianza. En el caso gaussiano independiente, $\mathrm{SE}(\widehat v)\simeq v\sqrt{2/\nu}$, donde nu son grados de libertad efectivos. En datos reales usar estimaciones por grupos o bootstrap, y un suelo de incertidumbre para evitar pesos extremos. Balancear la contribución de parches y limitar el peso de grupos redundantes. No usar ciegamente ponderación inversa de varianza observada sin estabilizarla; puede sesgar hacia valores pequeños.

La regresión final debe registrar el método, pesos, parámetros, escala, restricciones activas, observaciones incluidas y excluidas. Para un cromático que discrepa del modelo inicial, investigar primero homogeneidad y cobertura; no eliminar observaciones solo para mejorar el ajuste. Mostrar discrepancias, probar ajuste robusto y declarar no aplicable si existen desviaciones sistemáticas.

### 5.5. Evaluación del modelo y rango válido

Calcular por fase: número de parches y bloques, niveles efectivos, señal mínima y máxima de grupos aceptados, R² de diagnóstico, RMSE de varianza, error relativo (mediana y P90), parámetros en frontera, intervalos bootstrap, error de predicción leave-one-patch-out y concordancia entre estimadores. R² no es criterio único: es insensible a sesgos importantes de sombra cuando las luces dominan.

Para el bootstrap, remuestrear grupos de parches/subbloques no solapados con semilla fija; conservar estratos de señal cuando sea posible. Registrar el número de ajustes válidos y la proporción de intervalos no identificables. Reportar intervalos como incertidumbre condicional al muestreo espacial y modelo; no como incertidumbre completa del ruido temporal. Si hay demasiado pocos grupos, informar `null`, no inventar intervalos.

Criterios iniciales propuestos para `spatial_usable`: cuatro fases válidas, ≥5 niveles efectivos por fase, cobertura suficiente, ausencia de fallos críticos, error relativo mediano ≤25 % y P90 ≤50 % en validación por parche, estabilidad de la curva de varianza en el rango observado y verificación previa del método en el banco de pruebas. Si los criterios no se cumplen, el modelo queda `diagnostic_only`. Un b en frontera obliga a declarar sombra no caracterizada; solo puede permitirse uso dentro de un rango observado estable, no extrapolar al negro. Cuando la validación cruzada deja rangos sin cobertura, declararla como extrapolación y no confundir con validación interpolada.

Estos límites deben revisarse tras ensayos; no representan una garantía de exactitud. La etiqueta `spatial_usable` expresa aptitud limitada para restauración conservadora, no aislamiento de ruido temporal. Los estados de modelo (estimado, utilizable, insuficiente, inválido) se separan de los de compatibilidad con el RAW actual.

### 5.6. Resultado verificable con nuestro archivo existente

Se ha repetido un ajuste exploratorio NNLS sin ponderar de `detrended_std²` contra `cfa_mean`, con NumPy/SciPy y los seis últimos parches del ejemplo (`019`–`024`, correspondientes a la fila tonal de la carta en esta captura). Todos los parches tienen `quality_status=ACCEPTED` para color; no implica que sean válidos para ruido.

| Fase | a (6 neutros) | b (6 neutros) | R² 6 neutros | R² 24 parches | Rango observado (6 neutros) |
|---|---:|---:|---:|---:|---|
| R | 3.7681812e-5 | 5.8970220e-7 | 0.998739 | 0.773310 | 0.011214–0.327603 |
| G1 | 5.0342383e-5 | 1.9563334e-6 | 0.890078 | 0.426429 | 0.022947–0.682349 |
| G2 | 4.9500039e-5 | 2.6062523e-6 | 0.895857 | 0.415633 | 0.023020–0.682872 |
| B | 5.6294591e-5 | 0 | 0.932191 | 0.583263 | 0.022039–0.615204 |

En particular, G1 pasa de una desviación aproximada 0.001909 en el parche 023 a 0.002918 en el 024 a pesar de disminuir la señal; merece inspección de la ROI. El ajuste empeora con la inclusión indiscriminada de cromáticos y b de B alcanza la restricción cero. No conocemos la implementación exacta de `detrended_std` ni tenemos las muestras NEF originales en este análisis. Este ejemplo debe permanecer como fixture diagnóstico, no como calibración lista para producción.

Código de regresión para reproducir únicamente esta comprobación:

```python
import json
import numpy as np
from scipy.optimize import nnls

with open('_DSC3537.json', encoding='utf-8') as f:
    manifest = json.load(f)
for c in manifest['raw_domain']['plane_order']:
    for subset in (manifest['patch_measurements'][-6:], manifest['patch_measurements']):
        x = np.array([p['cfa_mean'][c] for p in subset], dtype=np.float64)
        v = np.array([p['detrended_std'][c] ** 2 for p in subset], dtype=np.float64)
        (a, b), _ = nnls(np.column_stack((x, np.ones_like(x))), v)
        pred = a * x + b
        r2 = 1 - np.sum((v - pred)**2) / np.sum((v - v.mean())**2)
        print(c, len(subset), a, b, r2)
```

No implementar la selección por `[-6:]` como regla general; solo reproduce este fixture conocido.

## 6. Manifiesto de calibración: contrato de interoperabilidad

### 6.1. Extensión compatible de `noise_statistics`

No introducir los coeficientes en el binario DCP. El DCP sigue siendo el perfil colorimétrico; el manifiesto JSON transporta la caracterización adicional. Conservar los campos existentes y extenderlos con una versión propia del subesquema. Si el esquema principal prohíbe propiedades adicionales, modificar su versión y sus validadores conforme a la política real del proyecto; no imponer un número de versión sin revisar los consumidores.

Ejemplo abreviado de estructura (los coeficientes son los del ajuste exploratorio anterior; no autorizan la aplicación):

```json
{
  "noise_statistics": {
    "schema_version": "1.0.0",
    "status": "estimated",
    "evidence_scope": "observed_capture",
    "application_policy": "diagnostic_only",
    "temporal_noise_isolated": false,
    "measurement": {
      "method": "single_capture_chart_summary_fit",
      "algorithm_id": "CC_NLF_SUMMARY_NNLS",
      "algorithm_version": "1.0.0",
      "source_capture_id": "acd70bbbabd0b109",
      "patch_ids": ["019", "020", "021", "022", "023", "024"],
      "variance_estimator": "existing_detrended_std_squared",
      "independent_capture": false
    },
    "models": [
      {
        "model_id": "example_spatial_nlf_001",
        "model_type": "poisson_gaussian",
        "variance_equation": "a * signal + b",
        "signal_domain": {
          "raw_domain_ref": "/raw_domain",
          "domain_id": "bayer_normalized_linear_common_denominator_4497be84_v1",
          "unit": "normalized_linear",
          "black_corrected": true,
          "white_balance_applied": false,
          "demosaicing_applied": false,
          "denominator_dn": 3827.0
        },
        "acquisition_conditions": {
          "device_ref": "/device",
          "iso": 200.0,
          "sensor_readout_mode": null,
          "raw_bit_depth": null,
          "raw_compression": null,
          "exposure_time_s": 0.00800000037997961
        },
        "channels": {
          "R": {"a": 3.7681812e-5, "b": 5.8970220e-7, "observed_signal_range": [0.011214, 0.327603], "r2": 0.998739},
          "G1": {"a": 5.0342383e-5, "b": 1.9563334e-6, "observed_signal_range": [0.022947, 0.682349], "r2": 0.890078},
          "G2": {"a": 4.9500039e-5, "b": 2.6062523e-6, "observed_signal_range": [0.023020, 0.682872], "r2": 0.895857},
          "B": {"a": 5.6294591e-5, "b": 0.0, "observed_signal_range": [0.022039, 0.615204], "r2": 0.932191}
        },
        "validation": {
          "status": "provisional",
          "parameter_uncertainty": null,
          "validated_signal_ranges": null,
          "warnings": ["TEMPORAL_NOISE_NOT_ISOLATED", "SUMMARY_STATISTICS_ONLY", "BLUE_INTERCEPT_AT_BOUNDARY", "NO_INDEPENDENT_VALIDATION"]
        },
        "applicability": {
          "transfer_scope": "same_capture_only",
          "iso_policy": "exact_match",
          "unknown_condition_policy": "do_not_auto_apply",
          "extrapolation_policy": "do_not_filter"
        }
      }
    ]
  }
}
```

La producción incorporará también `fit_config` o referencia inequívoca a su configuración, hash de parámetros, versiones, método de selección de ROI, recuentos, observaciones de ajuste y motivos de rechazo. Almacenar intervalos y rango utilizable por fase dentro de `validation` cuando estén disponibles. No almacenar matrices de varianza por píxel en el manifiesto; son derivadas de la imagen que se está revelando. Exportar las tablas extensas como diagnóstico opcional, con referencias verificables si se utilizan ficheros separados. El modelo operativo mínimo debe ser autosuficiente dentro del JSON.

### 6.2. Reglas de validación y migración

- Manifiesto antiguo sin `noise_statistics` o con `status=not_requested`: válido para color; fuente de ruido no disponible.
- `estimated`, `insufficient_data`, `invalid`, versión no soportada, falta de dominio o coeficientes inválidos: conservar evidencia, pero no aplicar automáticamente.
- `spatial_usable` con `application_policy=auto_conservative`: candidato a aplicación, siempre que supere la compatibilidad con el RAW actual.
- Las claves desconocidas no deben convertir un perfil de ruido en válido por defecto. Un modelo malformado no invalida el DCP si su contrato de color sigue siendo válido.
- Validar números finitos, a/b no negativos, rangos ordenados, unidad, layout, referencias, coherencia de estados y requisitos de aplicación. Rechazar NaN/Inf en JSON; utilizar `null` para magnitudes no estimables.
- La referencia al dominio debe identificar la convención y la normalización exacta usadas para ajustar los parámetros. Si se exportan varios modelos futuros, cada uno debe documentar su propio dominio y condiciones. En v1, exportar un solo modelo operativo con las cuatro fases; mantener `models` como array para no impedir una futura evolución.
- Calcular una huella canónica del modelo, incluyendo dominio, parámetros, alcance, evidencia y versiones. No cambiar el hash del DCP por añadir ruido. Aplicar escritura atómica y no sobrescribir el manifiesto de entrada desde raw-machine.

### 6.3. Compatibilidad con otras imágenes

El análisis de carta v1 se estima en una única captura; la reutilización entre capturas es una hipótesis que se debe validar, no una consecuencia automática del ajuste. Habilitar `same_conditions` solo después de comprobar el método en capturas independientes del banco de pruebas y documentar el ámbito permitido. Mientras no exista esa evidencia, el resultado puede servir en la propia captura y como diagnóstico en otras, pero no como perfil universal de la cámara.

| Comprobación | Regla |
|---|---|
| Identidad de captura | Si coincide el identificador/hash, no exige deducir coincidencia entre cámaras distintas; sí exige dominio correcto. |
| Modelo y unidad de cámara | Mismo modelo; si hay identificador de unidad y difiere, rechazar un perfil específico de unidad. Unidad desconocida: condición no verificada; uso entre capturas solo dentro de una política explícitamente validada. |
| ISO y modo de lectura | Coincidencia exacta. No interpolar ni escalar por ISO. |
| CFA | Correspondencia inequívoca de fases y origen. Se puede remapear un recorte si la transformación de coordenadas es exacta. |
| Profundidad, compresión y decodificación | Mismo régimen de adquisición/linealización o equivalencia demostrada. |
| Negro y normalización | Verificar el dominio actual; convertir por ganancia solo si es matemáticamente equivalente. |
| Exposición y temperatura | Dentro del régimen validado; no extender a largas exposiciones sin evidencia. |
| Señal | Aplicación limitada al intervalo utilizable de cada fase. |

Los campos desconocidos no se consideran coincidencias. La política estricta dará lugar a estimación en el RAW actual cuando falte evidencia de compatibilidad; permitir una política relajada únicamente tras confirmación explícita, con advertencias y restauración conservadora. Puede existir una política de equivalencia documentada para un modelo de cámara que carezca de determinados metadatos, pero no se deben ocultar esas carencias. La Nikon D90 del manifiesto de ejemplo tiene `unit_id`, `sensor_readout_mode`, `raw_bit_depth` y `raw_compression` sin informar; es necesario mejorar su recuperación donde sea posible.

## 7. Implementación en camera-calibration

### 7.1. Integración en el flujo actual

En el flujo general, después de obtener el CFA lineal normalizado y las ROI válidas, abrir dos ramas independientes: la caracterización de color existente y la caracterización de ruido CC-NLF-01. El análisis se ejecutará por defecto cuando haya carta y muestras válidas, incluso si no se solicita denoise. El análisis y la exportación no deben requerir modificar la imagen.

```python
raw_input = existing_raw_pipeline.noise_input()
rois = adapt_existing_chart_detection(existing_detection)
noise_result = characterize_chart(raw_input, rois, noise_fit_config)
manifest = existing_color_calibration_export(...)
manifest['noise_statistics'] = noise_result.to_manifest_dict()
```

No reabrir el RAW innecesariamente si ya está en memoria; respetar la política actual `allow_raw_reopen`. Si la rama no puede acceder a los píxeles individuales, registrar la limitación. No utilizar el resumen de 24 parches como sustituto silencioso del análisis nativo.

### 7.2. Panel de caracterización

Añadir un panel «Ruido del sensor / estimación espacial». Debe mostrar curvas por fase de varianza vs. media RAW y sigma vs. media, señal en DN o unidades normalizadas, SNR vs. nivel, puntos incluidos/excluidos, rango utilizable, tabla de coeficientes y advertencias. Permitir inspeccionar cada ROI y consultar los subbloques. Mostrar el origen de la estimación y el estado de validez. El usuario podrá revisar la selección de parches y ejecutar de nuevo el ajuste; toda exclusión manual quedará registrada.

### 7.3. Ensayo de denoise en la carta

Añadir una acción separada «Evaluar restauración» que utilice el mismo operador CFA que raw-machine, importado desde el paquete común de restauración. Debe procesar una copia de la imagen completa o una ROI con halo de contexto suficiente; nunca filtrar los polígonos de la carta aisladamente como si fueran imágenes independientes. Comparar antes/después en las mismas ROI nativas, con idéntico dominio y máscaras de comparación. Si se utiliza una ROI recortada, etiquetar el resultado como ensayo local y no equivalente a la imagen completa hasta validar el halo.

El informe incluye: media y sigma por fase y parche, SNR, reducción de varianza, desplazamiento de medias, coherencia G1/G2, residuos y, si está disponible el revelado existente, métricas cromáticas y tonales de una pareja de RGB procesados de forma idéntica excepto por el denoise. El ensayo no alimenta el ajuste de ruido ni modifica las matrices DCP existentes. Guardar `restoration_evaluation` como resultado separado o como sección diagnóstica explícita; no sustituir el modelo por estadísticas de la imagen ya filtrada.

## 8. Implementación en raw-machine: resolución del ruido

### 8.1. Fuentes y prioridades

```python
if not options.enabled or options.strength == 0:
    return bypass('DISABLED')
if options.source == 'AUTO':
    candidate = try_compatible_manifest_model(raw, manifest)
    if not candidate.usable and current_chart_rois:
        candidate = characterize_chart(raw, current_chart_rois, common_config)
    if not candidate.usable:
        candidate = estimate_blind(raw, blind_config)
else:
    candidate = resolve_explicit_source(options.source, raw, manifest, current_chart_rois)
    # informar del fallo; no cambiar de fuente sin política/confirmación explícita
if not candidate.usable:
    return bypass('NO_RELIABLE_NOISE_MODEL')
return apply_restoration(raw, candidate, options)
```

Si hay carta, utilizar exclusivamente ROI de la captura actual. No emplear las coordenadas del ColorChecker almacenadas en el manifiesto de otra fotografía. La detección de cartas de raw-machine debe ocurrir sobre el original o una previsualización independiente de la restauración, evitando dependencias circulares. No forzar detección automática de carta cada vez que se mueve el control de intensidad; reutilizar el resultado válido ya disponible.

La decisión debe retornar `source_attempts` con orden, estado y motivos. Una excepción de lectura de ruido se registra como fallo del módulo, no como fallo colorimétrico salvo que exista un problema común de dominio. No desarrollar registro externo de perfiles, búsqueda en Internet ni descarga automática de calibraciones.

### 8.2. Estimación ciega genérica (BLIND-NLF-01)

Fundamentada en los trabajos de Foi et al. sobre estimación a partir de una sola imagen [B01, B02]. La implementación inicial será una variante propia simplificada y no debe identificarse como una reproducción exacta de su algoritmo de máxima verosimilitud ni afirmar equivalencia con él.

1. Separar fases sin interpolar. Tomar bloques no solapados de 16×16 o 32×32 muestras por fase, distribuidos por toda la imagen (malla determinista y límite inicial de 2048 bloques por fase). No redimensionar para estimar ruido.
2. Rechazar clipping, defectos y bordes estructurados. Estimar tendencia y energía de componentes bajas/medias; utilizar estadísticas de alta frecuencia independientes en lo posible, como los detalles Haar diagonales, para estimar sigma. Evitar el sesgo de elegir los bloques de menor varianza observada.
3. Calcular medias y escalas robustas. Agrupar por intensidad en 8–16 intervalos adaptativos; conservar evidencia suficiente por intervalo, equilibrar los pesos. Usar `fit.py` común para ajustar a y b. Registrar discrepancias entre fases y la posible correlación residual.
4. Aplicar las comprobaciones de rango, incertidumbre y validación descritas para la carta, adaptadas a grupos espaciales e intensidad. Validar umbrales específicos de la estimación ciega con simulaciones y datos reales; no reutilizar automáticamente los límites de la carta sin evaluación.
5. Si el rango tonal es insuficiente para separar a/b, estimar una varianza constante por fase en el rango local respaldado por bloques homogéneos. Etiquetar `gaussian_constant` o `gaussian_local`; en v1 preferir constante por rango y evitar inferir mapas locales de ruido a partir de texturas. No aplicar el valor constante en regiones de señal sin evidencia.
6. Si ni el ajuste global ni el constante son fiables (textura dominante, imagen recortada, clipping, pocos bloques, dominio incompatible), devolver `insufficient_data` y no filtrar automáticamente. Permitir un modo manual explícito con parámetros de varianza válidos, marcado `user_supplied`, sin afirmar que constituyen calibración.

La salida genérica utiliza el mismo contrato operativo que un modelo de carta, pero su alcance es `current_capture_only`, y no debe persistir como perfil de cámara. Una estimación automática no se refina reiteradamente sobre la salida ya denoised.

## 9. Motor de restauración compartido: Noise-Aware CFA-NLM

### 9.1. Ubicación y API

Proponer un segundo paquete `raw_noise_restore`, dependiente de `sensor_noise_core`, reutilizado para el ensayo de camera-calibration y para el revelado. Alternativamente alojar ambos como subpaquetes de un único wheel local si resulta más simple mantenerlos. La interfaz expone `denoise_cfa(raw, variance_result, options) -> DenoiseResult`; no conoce cartas ni perfiles de color. `DenoiseResult` contiene el mosaico restaurado, parámetros efectivos, estado y diagnósticos opcionales. En modo OFF la salida debe ser idéntica a la entrada.

El algoritmo prioritario `CFA_NLM_01` es una adaptación propia de Non-Local Means [B04, B05] a la retícula CFA y a la NLF [B01]. La restricción de fase se inspira en el tratamiento cross-color de BM3D [B07]. No presentarlo como un algoritmo publicado con esos mismos parámetros.

### 9.2. Mapa de varianza

Construir una estimación piloto $\tilde x(i)$ de la media subyacente a partir de muestras del mismo plano (p. ej., filtro local suave o mediana 3×3 en plano de fase para la primera implementación, contrastado con el valor observado en bordes). La imagen piloto no reemplaza la señal. Calcular $V_i=a_{c(i)}\max(\tilde x(i),0)+b_{c(i)}$. Para modelo constante, utilizar v estimada por fase en su rango respaldado.

Crear una máscara de soporte basada en dominio, rangos y fiabilidad. Fuera del rango utilizable, conservar el original: no extrapolar automáticamente el modelo. Cerca de los límites puede utilizarse una transición suave hacia fuerza cero dentro del intervalo, definida y registrada, para evitar discontinuidades. Las observaciones saturadas o defectuosas no sirven como candidatos y no se reconstruyen en esta etapa. Su tratamiento pertenece a otros operadores.

### 9.3. Comparación de bloques

Para un píxel i buscar candidatos j tales que el desplazamiento sea par en ambos ejes: $j-i=(2u,2v)$. En el mosaico completo, comparar bloques P alrededor de sus centros; deben contener la misma fase en cada posición relativa. No comparar R con G ni confundir G1 con G2. Los bloques pueden contener todas las fases de Bayer; así se aprovecha la estructura cross-color sin cambiar de dominio.

Definir, para posiciones válidas comunes K:

$$d(i,j)=\frac{1}{|K|}\sum_{k\in K}\frac{(y(i+k)-y(j+k))^2}{V(i+k)+V(j+k)+\epsilon}.$$

Con bloques subyacentes iguales, ruido independiente y varianzas conocidas, la esperanza es aproximadamente uno; no es exacta con estimación piloto ruidosa o correlaciones. El desplazamiento cero se trata por separado. Exigir un soporte mínimo (80 % de posiciones del bloque en el prototipo). No permitir que una única fase dominante o una máscara escasa determine la similitud; si fuera necesario, normalizar por fase y equilibrar pesos, como extensión validada.

Definir distancia corregida y peso:

$$d_s(i,j)=\max(d(i,j)-1,0),\qquad w(i,j)=\exp(-d_s(i,j)/h^2).$$

h es adimensional y controla selectividad. No altera los coeficientes físicos. Usar peso propio w(i,i)=1 en la referencia inicial y documentar cualquier variante. Conservar la muestra si no existe soporte suficiente o los candidatos no aportan evidencia útil. La versión de referencia puede registrar número efectivo de vecinos $(\sum w)^2/\sum w^2$ como diagnóstico, sin interpretarlo como grados de libertad exactos.

### 9.4. Reconstrucción e intensidad

$$\widehat x(i)=\frac{\sum_j w(i,j)y(j)}{\sum_j w(i,j)},\qquad x_{out}(i)=y(i)+\alpha(i)(\widehat x(i)-y(i)).$$

La fuerza alpha ∈ [0,1] se obtiene del control de usuario, multiplicado por una confianza espacial o un límite conservador documentado. La salida no debe recortarse a [0,1] en el motor. La mezcla de fuerza cero debe evitar ejecutar el filtro y conservar identidad bit a bit. La interpolación con alpha es un control de intervención, no un porcentaje de ruido eliminado ni una modificación de a/b.

| Opción | Valor inicial propuesto |
|---|---|
| `patch_size_raw` | 5×5 (impar) |
| `search_radius_raw` | 10 (ventana 21×21; desplazamientos pares) |
| `h` | 0.8, a calibrar mediante ensayos |
| `strength` | perfil/carta 0.30; ciego 0.15; manual configurable |
| `auto_strength_cap` | 0.50 para perfil espacial/carta, 0.25 para estimación ciega |
| `min_patch_support` | 0.80 |
| `border_policy` | solo soporte real o máscara coherente de padding; nunca mezclar fases |
| `precision` | float32 para imagen, float64 en ajuste estadístico |

Los límites de fuerza son propuestas iniciales de seguridad, no valores universales. Si el usuario solicita una agresividad mayor que el límite automático, permitir solo en modo personalizado explícito y dentro de un modelo utilizable; registrar solicitada y efectiva. No convertir una estimación inválida en utilizable por aumentar la fuerza.

### 9.5. Implementación eficiente

Para cada desplazamiento par, construir la imagen de diferencias cuadráticas normalizadas y una máscara de soporte válido. Usar suma local mediante filtro de caja o integral para computar todas las distancias de bloque sin extraer todos los parches. Acumular numerador, denominador y soporte por desplazamiento en buffers H×W. Esto evita crear arrays H×W×N_candidatos×N_muestras.

La referencia CPU deberá ser fácil de verificar, con una implementación directa de tamaño pequeño y otra optimizada NumPy/SciPy o Numba. Añadir CuPy/CUDA después de comprobar concordancia. Usar tiles alineados a fase CFA, con halo de al menos radio de búsqueda + radio de bloque + soporte de la estimación piloto (para las cifras propuestas, radio 10 + 2 + soporte piloto en RAW); ajustar al algoritmo real. Escribir solo el interior de cada tile, sin promediar bordes artificiales de tiles. El resultado debe ser consistente con procesar el mosaico completo; no tratar los límites internos como bordes de imagen.

## 10. Algoritmos adicionales y registro de capacidades

### 10.1. CFA-BM3D con estabilización de varianza (N-08)

Esta ampliación ofrecerá un algoritmo de calidad avanzada, condicionado a validación y licencia. BM3D agrupa bloques similares, aplica transformadas colaborativas, reduce coeficientes y agrega las estimaciones superpuestas [B06]. Danielyan et al. restringen el agrupamiento a bloques con idéntica configuración CFA y demuestran la utilidad de la estabilización para ruido dependiente de señal [B07].

1. Aplicar Generalized Anscombe Transform por fase al modelo Poisson-Gaussiano en el dominio normalizado, con a > 0:

$$T_c(y)=\frac{2}{a_c}\sqrt{\max(a_c y+3a_c^2/8+b_c,0)}.$$

2. Trabajar con sigma aproximadamente uno en el dominio transformado. Si a=0, utilizar la transformación gaussiana lineal y su inversa; si b=0 o la señal está cerca del negro, aplicar controles de validez. Con a y b nulos o modelo no fiable no utilizar GAT como atajo.
3. Seleccionar bloques 8×8 RAW, búsqueda inicial 33×33 y grupos de potencia de dos hasta 16 bloques. Restringir origen de bloques a la misma fase de Bayer. Rechazar grupos con datos no válidos. Utilizar DCT 2D y Haar 1D (configuración de referencia); aplicar hard thresholding y agregación ponderada. La segunda etapa usa la estimación básica para el block matching y pesos Wiener. Documentar la normalización de transformadas y la varianza efectiva de sus coeficientes.
4. Aplicar inversa de Mäkitalo–Foi, preferentemente implementación numérica o LUT verificada con la referencia [B08]. La inversa de la esperanza de T no garantiza que el denoiser completo sea insesgado; medir el sesgo de salida. No usar la inversa algebraica como opción científica predeterminada.
5. Volver a CFA lineal, aplicar la mezcla alpha y conservar máscaras y fase. No demosaificar en el dominio Anscombe.

Los parámetros anteriores no reproducen exactamente cada ajuste de Danielyan et al. El agrupamiento CFA y las transformaciones por fase pueden alterar contrastes relativos dentro de los bloques; validar artefactos de tablero y sesgo cromático. No llamar `CFA_BM3D` a cuatro invocaciones independientes de BM3D gris. Si se implementa este último para comparar, llamarlo `BM3D_INDEPENDENT_PLANES` y marcarlo experimental. El paquete Python oficial `bm3d` no es una implementación CFA phase-aware por defecto y declara restricción a uso no comercial; la implementación IPOL tiene licencia GPL-3.0-or-later [T04, T05]. No integrarlas en el producto cerrado sin resolver sus licencias.

### 10.2. Denoise RGB lineal perfilado (N-09)

Reservar una interfaz `denoise_rgb_linear` para después del demosaicing y antes de WB/DCP/tonalidad. La literatura no establece que denoise primero sea universalmente óptimo; Guo et al. comparan DN–DM, DM–DN y DN–DM–DN y hallan ventajas de DM–DN ajustado para ruido moderado en sus condiciones [B10]. El factor experimental 1.5 de sus comparaciones no es un multiplicador universal de la varianza de cámara.

Para un demosaicer lineal D, la covarianza se propaga como $\Sigma_{RGB}=D\Sigma_{CFA}D^T$. Para uno adaptativo, utilizar una aproximación local o estimación Monte Carlo con múltiples realizaciones sintéticas. Si se aplica denoise previo, caracterizar el ruido residual de la cadena completa, no asumir que conserva la NLF original. No utilizar la diagonal CFA como mapa RGB sin esta transformación.

La alternativa inicial será una wavelet no diezmada (SWT o à trous), con transformación lineal opcional a una componente acromática auxiliar L y dos diferencias cromáticas. Calcular umbrales por escala a partir de la varianza de los coeficientes (covarianza propagada o estimada), no de un sigma CFA sin transformar. Aplicar soft thresholding y reconstrucción; mantener control de fuerza independiente de las diferencias cromáticas y de L. L no debe denominarse luminancia CIE Y si se obtiene por combinación arbitraria de RGB de cámara. Comparar preservación de texturas puramente cromáticas. CBM3D correlacionado queda como alternativa posterior [B09]. Esta etapa permanecerá desactivada por defecto hasta disponer de evidencia.

## 11. Integración y controles de raw-machine

El orden de ejecución efectivo será el ya establecido por el motor para decodificar/linealizar/restar negro/normalizar, seguido de máscaras y correcciones de sensor compatibles; resolver el modelo de ruido; estimar V en el dominio correcto; denoise CFA; demosaicing; denoise RGB opcional; y la cadena existente de WB, color y tono. Si el demosaicer actual exige WB previo, adaptar el mapa/coeficientes al dominio correspondiente o situar el denoise antes de las ganancias. Evitar filtros internos de LibRaw/rawpy y del demosaicer que dupliquen la restauración; si no se pueden desactivar, documentarlos y comparar contra el mismo pipeline sin denoise explícito.

| Control de usuario | Semántica |
|---|---|
| Estado | OFF / AUTO / PERSONALIZADO |
| Origen | AUTO / MANIFEST / CHART / BLIND / MANUAL |
| Algoritmo | CFA_NLM_01 inicial; CFA_BM3D_GAT_01 cuando esté implementado y validado |
| Agresividad | Ligera / media / alta o slider 0–100; internamente alpha de mezcla |
| Preservación de detalle | h o preset de selectividad independiente, en panel avanzado |
| Ventana y tamaño de bloque | Panel avanzado con límites y validación |
| Diagnóstico | Curva, mapa sigma, antes/después, residual, tabla de regiones |
| Denoise RGB | Opción experimental solo tras N-09 |

AUTO resuelve la fuente y el algoritmo según disponibilidad, capacidad y confianza; permite seleccionar algoritmo y fuerza sin renunciar a la resolución automática del modelo. La fuerza sugerida depende de la fuente; si se solicita manualmente, se registra el valor efectivo y cualquier límite aplicado. En ausencia de carta/perfil, la fuerza predeterminada es mínima (0.15 propuesto); si la estimación ciega falla, la salida automática será sin restauración y con estado explícito. No proporcionar controles de algoritmos no implementados.

Usar un registro de operadores con identificador estable, versión, capacidades, dominios soportados, límites, disponibilidad CPU/GPU y licencia. Exponer estas mismas operaciones a CLI/API y, si ya existe, a la interfaz de agentes. Los parámetros no se deducen de texto libre; utilizar un esquema tipado y validado. La UI presenta un resumen, la API retorna la decisión completa.

## 12. Informes y diagnóstico de restauración (ambas aplicaciones)

Los mapas básicos son sigma esperada $\sqrt V$, máscara de soporte, fuerza efectiva y residual $r=y-x_{out}$. El residual normalizado $r/\sqrt{V+\epsilon}$ es un diagnóstico de la magnitud de intervención; no es un mapa de error verdadero ni se puede interpretar automáticamente como normal estándar. En CFA, analizar por fase (un mapa residual completo puede visualizar la periodicidad del mosaico). No calcular una NPS de mosaico como si todos los píxeles midiesen la misma banda espectral.

Medir por parche y fase antes/después usando la misma máscara y el mismo estimador espacial:

$$\Delta\mu=\mu_{out}-\mu_{in},\quad\Delta SNR=20\log_{10}\left(\frac{\mu_{out}/\sigma_{out}}{\mu_{in}/\sigma_{in}}\right),$$

$$R_v=1-\frac{v_{out}}{v_{in}}.$$

Declarar SNR no definida si las medias no son positivas o la varianza no es evaluable; no generar infinitos JSON. La reducción de dispersión dentro de una carta no implica reducción equivalente de ruido temporal. Conservar valores negativos de R_v cuando el resultado empeore. La NPS con referencia se calculará siguiendo una normalización documentada (tamaño, ventana, frecuencia en ciclos/píxel, corrección de energía); indicar si se usa fase a paso de dos RAW o la retícula RGB completa. Incluir sesgo de señal, desviación entre fases verdes y estimación de detalle únicamente donde haya patrón apropiado. No deducir MTF o preservación de textura a partir de un parche uniforme.

### 12.1. Registro operativo

```json
{
  "operator_id": "raw.denoise.cfa_nlm",
  "operator_version": "1.0.0",
  "input_domain": "linear_cfa_normalized",
  "output_domain": "linear_cfa_normalized",
  "source_attempts": [
    {"source": "manifest", "status": "rejected", "reason": "DIAGNOSTIC_ONLY"},
    {"source": "chart_current", "status": "unavailable", "reason": "NO_CHART"},
    {"source": "blind_current", "status": "accepted"}
  ],
  "resolved_model_ref": "resolved_noise_model",
  "parameters_requested": {"algorithm": "AUTO", "strength": 0.15},
  "parameters_effective": {"algorithm": "CFA_NLM_01", "strength": 0.15, "h": 0.8, "patch_size_raw": 5, "search_radius_raw": 10},
  "status": "applied",
  "warnings": ["SINGLE_IMAGE_NOISE_ESTIMATE"]
}
```

El objeto `resolved_noise_model` del informe incluirá realmente los coeficientes o varianzas usados, rango, origen, hash, versión y condiciones, incluso si el modelo es ciego. Los manifiestos de entrada no se modifican. Registrar fracción procesada, bypass por rango/máscara, tiempo, backend, precisión, tamaño de tile y versiones. Guardar el modelo estimado en la receta/informe de esa imagen para reproducibilidad sin convertirlo en biblioteca de perfiles. Identificar salida no aplicada, cancelada o fallida sin confundirlas con éxito. Las métricas serán opcionales según nivel de informe; el procesamiento principal no requiere guardar mapas completos.

## 13. Plan de validación científica y pruebas de aceptación

### 13.1. Generador de casos de prueba

Usar un RGB lineal conocido mosaificado en distintos CFA. Simular Poisson-Gaussiano exactamente con Poisson de media x/a, escala a y ruido normal de desviación sqrt(b); para a=0 usar solo componente gaussiana. Añadir negro, cuantización y clipping cuando corresponda al decoder de prueba. Incluir R/G1/G2/B con parámetros distintos, intensidades negativas observadas, gradientes, textura, PRNU/DSNU y ruido de filas como casos fuera de hipótesis. No simular únicamente AWGN sobre sRGB. Fijar semillas de simulación, separar imágenes de ajuste y evaluación.

Banco mínimo: campos planos a 12–20 niveles; carta de 24 parches sintética; escalas tonales; slanted-edge en varias direcciones y fases CFA; texturas Dead Leaves; sinusoidales acromáticas y cromáticas; tipografía, tejidos, papel y superficies pictóricas; casos de exposición baja y clipping. Incorporar, para validación externa y sin cambiar el flujo de captura único de producto, referencias obtenidas con promediado de capturas repetidas o RAW de referencia de SIDD/DND si las condiciones y licencias son compatibles. El promedio reduce ruido pero no elimina automáticamente patrones fijos. Para color y detalle RGB, mantener fija toda la cadena excepto el operador evaluado.

### 13.2. Ensayos obligatorios y puertas de aceptación

| ID | Ensayo | Criterio inicial |
|---|---|---|
| T01 | OFF, alpha=0, modelo no utilizable | Identidad exacta del CFA; sin dobles correcciones |
| T02 | Fases RGGB/BGGR/GBRG/GRBG, offsets y dimensiones impares | Correspondencia exacta de fases y de máscara; no intercambio de colores |
| T03 | Cambio de denominador y ganancia | Varianza transformada conforme a fórmulas; prueba analítica en float64 |
| T04 | Campos sintéticos ideales | Error relativo mediano de NLF ≤15 % en intervalo caracterizado; P90 ≤30 % como objetivo preliminar |
| T05 | Textura, gradiente, clipping, carta pequeña | Rechazo o degradación explícita del modelo; medir falsos aceptados y sesgo de selección |
| T06 | Rango estrecho y b en frontera | No inventar intercepto ni extrapolar; fallback/bypass correcto |
| T07 | Manifiesto antiguo, versión desconocida, valores inválidos, ISO incompatible | Resolver fuente alternativa en AUTO sin invalidar color |
| T08 | Perfil válido, carta actual, ausencia de ambos | Orden de resolución y trazabilidad; mismo resultado del analizador en las dos apps |
| T09 | ROI de carta bajo distinta orientación de preview | Mismas muestras nativas que el muestreo original |
| T10 | CFA constante y patrones cromáticos sin ruido | Sin mezclar fases ni generar tablero; varianza cero implica bypass si no se justifica restauración |
| T11 | RAW sintético con verdad de referencia | Disminución de RMSE en regiones homogéneas; comparar con ausencia de denoise y variantes por plano |
| T12 | CPU vs GPU, tile vs imagen completa | Igualdad dentro de tolerancia float32 fijada tras ensayo; objetivo inicial atol 2e-6, rtol 1e-5 en dominio normalizado |
| T13 | Conservación de la media, color y MTF | Evaluar criterios de la sección siguiente; bloquear configuración automática si incumple |
| T14 | Imágenes de gran tamaño, cancelación, falta de VRAM | Memoria acotada; resultado cancelado/fallido no se presenta como final válido |
| T15 | Regresión de perfil de color | Mismas matrices, métricas y valores de ajuste con el análisis de ruido activado/desactivado |

T04 exige cobertura y supuestos ideales; para separar a y b, simular niveles cercanos al negro. En condiciones reales, contrastar la curva predicha con varianzas temporales obtenidas en un banco de prueba independiente. El sistema podrá realizar ese ensayo fuera del flujo de usuario. Para declarar `same_conditions` comprobar transferencia entre capturas bajo las condiciones compatibles, no solo buen ajuste dentro de una carta.

### 13.3. Objetivos conservadores de restauración

Los siguientes son umbrales de ingeniería propuestos para configurar un preset mínimo; no son tolerancias ISO/FADGI ni garantías de rendimiento. Revisar a partir de simulación y del contexto de uso. Evaluar el conjunto y su incertidumbre, no aprobar por promedio si fallan regiones críticas.

| Dimensión | Objetivo inicial |
|---|---|
| SNR de campos planos | Mejora positiva, objetivo ≥1 dB cuando el ruido es medible y la fuerza lo permite |
| Sesgo radiométrico de medias | En parches de referencia, incremento absoluto de error ≤0.001 en escala normalizada como límite inicial; examinar también error relativo en sombras |
| Color | Incremento medio de DeltaE00 vs referencia ≤0.25, máximo por parche ≤1 como objetivo inicial; comparar con medición sin denoise |
| MTF50 | Pérdida relativa ≤5 % en el preset conservador; documentar direcciones y ruido de medición |
| Textura | Pérdida de potencia/contraste en banda de interés ≤5 % cuando se disponga de referencia, separando ruido de textura real |
| NPS y aliasing | No introducir picos periódicos o estructuras nuevas atribuibles al patrón CFA |

Si ninguna fuerza cumple simultáneamente las restricciones, seleccionar OFF o una fuerza inferior y reportar la limitación. Comparar la reducción del ruido a igualdad de preservación del detalle y no solo por PSNR/SSIM. El resultado de carta por sí solo no certifica que un algoritmo preserve la textura de una obra. En v1 no ejecutar búsqueda de hiperparámetros costosa para cada imagen; calibrar presets offline y mantener decisiones deterministas.

## 14. Tecnología, rendimiento y licencias

| Componente | Tecnología propuesta |
|---|---|
| Lectura RAW | Reutilizar rawpy/LibRaw y el adaptador de dominio existente |
| Estadísticos y NLF | NumPy float64, SciPy optimize (`nnls`, `least_squares`) y herramientas de regresión robusta |
| Geometría ROI | Rasterizador nativo existente; OpenCV/NumPy si ya son dependencias |
| Filtrado CPU | NumPy/SciPy de referencia; Numba opcional |
| GPU | CuPy y kernels CUDA propios; evitar dependencia GPU obligatoria |
| Wavelets | PyWavelets en ampliación |
| Contrato | dataclasses/validadores existentes o Pydantic/JSON Schema, según repositorio |
| Testing | pytest, fixtures JSON, pruebas sintéticas con semillas y benchmarks |

Verificar versiones instaladas y compatibilidad real antes de fijarlas; revisar las licencias de cada distribución, componentes nativos, fuentes de referencia y datos. No incorporar código GPL a un producto propietario sin evaluar sus obligaciones; la GPL permite el uso comercial bajo sus términos, no equivale a una prohibición comercial. BM3D oficial declara uso no comercial. Una implementación propia basada en artículos no resuelve automáticamente eventuales derechos de patente; efectuar revisión jurídica antes de distribuir. Mantener SBOM, avisos de licencia y registro de procedencia.

En GPU (plataforma de trabajo prevista: RTX 4500 Ada), no cargar todos los grupos de bloques simultáneamente. Diseñar para imágenes de 24, 45, 61 y 100 MP; medir memoria, tiempo, escalabilidad y equivalencia CPU/GPU en máquinas disponibles. No prometer objetivos de tiempo sin medirlos. La previsualización reducida no puede usarse para estimar los coeficientes de ruido; procesar una región a resolución nativa o utilizar un modelo ya resuelto. Cachear por hash de RAW, dominio, ROI y configuración del estimador. Invalidar al cambiar entrada o ROI; mover la fuerza solo invalida el filtrado, no el ajuste de ruido.

## 15. Plan de trabajo y entregables para el agente de desarrollo

| Etapa | Trabajo y entregable | Cierre verificable |
|---|---|---|
| E0 | Auditoría de los dos repositorios, `ADR_noise_architecture.md`, inventario de interfaces y riesgos de dominio | Identificar punto CFA previo a DM y contratos existentes |
| E1 | Núcleo compartido, tipos, conversiones, máscaras, esquema y estados | T01–T03, fixtures y compatibilidad JSON |
| E2 | Analizador de carta CC-NLF-01, ROI nativa, estimadores, ajuste robusto y diagnóstico | T04–T06, T09, reproducción exploratoria del ejemplo |
| E3 | Integración y exportación automática en camera-calibration, panel de ruido | Manifiestos antiguos y nuevos; T15 |
| E4 | Adaptador de cartas de raw-machine, resolver de fuentes y BLIND-NLF-01 | T07–T09; resultados idénticos para mismas entradas |
| E5 | CFA-NLM CPU referencia y optimizado, API/CLI, integración previa al DM | T10–T11, bypass, informe operativo |
| E6 | Ensayo antes/después en ambos programas, controles y validación de presets | T12–T15, banco de datos sintéticos y reales |
| E7 | Aceleración GPU, tiles y optimización | Benchmark reproducible y control de memoria |
| E8 | GAT + CFA-BM3D, evaluación/licencias | Ensayos de sesgo y comparación; activación solo si apto |
| E9 | Wavelet RGB y comparación de orden de procesamiento | Evidencia de propagación y utilidad antes de activación |

Cada entrega incluirá código, tests, documentación de API, configuración serializable, registro de versiones y resultados medidos. Separar cambios por commits coherentes. No declarar completados E8/E9 por disponer únicamente de un placeholder o wrapper no consciente del dominio. No introducir nuevos perfiles de color ni modificar DCP existentes. El criterio de finalización del MVP es que el revelado funcione en los tres escenarios, con modelo aceptado o bypass trazable, y que la misma rutina de análisis de carta opere en ambas herramientas.

## 16. Bibliografía y referencias de implementación

### Bibliografía científica prioritaria

| ID | Referencia | Uso en este proyecto |
|---|---|---|
| B01 | Foi, A.; Trimeche, M.; Katkovnik, V.; Egiazarian, K. (2008). *Practical Poissonian-Gaussian Noise Modeling and Fitting for Single-Image Raw-Data*. IEEE TIP 17(10), 1737–1754. https://doi.org/10.1109/TIP.2008.2001399 | NLF, ruido dependiente de señal, estimación ciega y clipping. |
| B02 | Foi, A.; Alenius, S.; Katkovnik, V.; Egiazarian, K. (2007). *Noise Measurement for Raw Data of Digital Imaging Sensors by Automatic Segmentation of Nonuniform Targets*. IEEE Sensors Journal 7(10). https://doi.org/10.1109/JSEN.2007.904864 | Estimación espacial con niveles de señal diferentes y selección de regiones. |
| B03 | Zhang, L.; Lukac, R.; Wu, X.; Zhang, D. (2009). *PCA-Based Spatially Adaptive Denoising of CFA Images for Single-Sensor Digital Cameras*. IEEE TIP 18(4). https://doi.org/10.1109/TIP.2008.2011384 | Necesidad de aprovechar correlaciones espaciales y espectrales del CFA. Fuente del proyecto: `CFA_Denoising.pdf`, pp. 1–2. |
| B04 | Buades, A.; Coll, B.; Morel, J.-M. (2005). *A Review of Image Denoising Algorithms, with a New One*. Multiscale Modeling & Simulation 4(2), 490–530. https://doi.org/10.1137/040616024 | Fundamentos de Non-Local Means y análisis del residual. |
| B05 | Buades, A.; Coll, B.; Morel, J.-M. (2011). *Non-Local Means Denoising*. IPOL 1, 208–212. https://doi.org/10.5201/ipol.2011.bcm_nlm | Referencia reproducible de NLM; no es la variante CFA heterocedástica aquí propuesta. |
| B06 | Dabov, K.; Foi, A.; Katkovnik, V.; Egiazarian, K. (2007). *Image Denoising by Sparse 3-D Transform-Domain Collaborative Filtering*. IEEE TIP 16(8), 2080–2095. https://doi.org/10.1109/TIP.2007.901238 | BM3D y filtrado colaborativo. |
| B07 | Danielyan, A.; Vehviläinen, M.; Foi, A.; Katkovnik, V.; Egiazarian, K. (2009). *Cross-Color BM3D Filtering of Noisy RAW Data*. LNLA, 125–129. https://doi.org/10.1109/LNLA.2009.5278395 | Restricción de fase, cross-color, estabilización de varianza. Fuente del proyecto: `LNLA2009-BM3D_CFA_denoising.pdf`, sección 2.1, figura 2 y tabla 1. |
| B08 | Mäkitalo, M.; Foi, A. (2013). *Optimal Inversion of the Generalized Anscombe Transformation for Poisson-Gaussian Noise*. IEEE TIP 22(1). https://doi.org/10.1109/TIP.2012.2202675 | GAT, inversión y control del sesgo. Fuente: `OptGenAnscombeInverse-doublecolumn-preprint.pdf`, secciones II–III. |
| B09 | Mäkinen, Y.; Azzari, L.; Foi, A. (2020). *Collaborative Filtering of Correlated Noise: Exact Transform-Domain Variance for Improved Shrinkage and Patch Matching*. IEEE TIP 29. https://doi.org/10.1109/TIP.2020.3014721 | Extensión futura al ruido correlacionado. |
| B10 | Guo, Y.; Jin, Q.; Morel, J.-M.; Facciolo, G. (2024). *How to Best Combine Demosaicing and Denoising?* Inverse Problems and Imaging 18(3), 571–599. https://doi.org/10.3934/ipi.2023044 | Comparación de secuencias DN–DM, DM–DN y DN–DM–DN. Fuente: `2408.06684v1.pdf`, secciones 5–6; el manuscrito tiene conclusiones en pp. 25–26. |
| B11 | Hirakawa, K.; Parks, T. W. (2006). *Joint Demosaicing and Denoising*. IEEE TIP 15(8), 2146–2157. https://doi.org/10.1109/TIP.2006.875241 | Contexto de restauración conjunta y ruido del sensor. Fuente PDF del proyecto. |
| B12 | Davy, A.; Ehret, T. (2021). *GPU Acceleration of NL-Means, BM3D and VBM3D*. Journal of Real-Time Image Processing 18, 57–74. https://doi.org/10.1007/s11554-020-00945-4 | Estrategias de aceleración GPU. |

### Referencias técnicas, estándares y recursos

- **T01** RawPy API: https://letmaik.github.io/rawpy/api/rawpy.RawPy.html ; parámetros de revelado: https://letmaik.github.io/rawpy/api/rawpy.Params.html . Comprobar `raw_image_visible`, `raw_colors_visible`, patrón y niveles de negro/blanco; reutilizar el contrato del decoder propio.
- **T02** Foi, recursos sobre modelización y estimación: https://webpages.tuni.fi/foi/sensornoise.html . Consultar la formulación y tratamiento de clipping antes de ampliar el estimador simplificado.
- **T03** Mäkitalo–Foi, inversión Anscombe: https://webpages.tuni.fi/foi/invansc/ . Material de contraste para la fase GAT; revisar licencias.
- **T04** Lebrun, M. (2012). *An Analysis and Implementation of the BM3D Image Denoising Method*. IPOL. https://doi.org/10.5201/ipol.2012.l-bm3d . Código de referencia GPL-3.0-or-later indicado por IPOL: https://www.ipol.im/pub/art/2012/l-bm3d/ .
- **T05** Paquete BM3D (ruido estacionario correlacionado): https://pypi.org/project/bm3d/ . Uso no comercial declarado; no dependencia de distribución por defecto.
- **T06** Darktable: https://darktable-org.github.io/dtdocs/en/module-reference/processing-modules/denoise-profiled/ y https://docs.darktable.org/usermanual/development/en/module-reference/processing-modules/raw-denoise/ . Precedentes de denoise perfilado y de operación temprana RAW, no especificación de nuestro algoritmo.
- **T07** EMVA 1288 Release 4.0: https://www.emva.org/standards-technology/emva-1288/ . Referencia conceptual para separar ruido temporal y no uniformidades; el método de una captura de carta no equivale a este estándar.
- **T08** ISO 15739:2023, *Photography — Electronic still-picture imaging — Noise measurements*: https://www.iso.org/standard/82233.html . Contexto normativo de medición del ruido; no reclamar conformidad sin aplicar el protocolo correspondiente.
- **T09** Fuentes internas: `ideas.md`, `_DSC3537.json`, y los PDF de CFA denoising, BM3D, GAT y combinación denoise/demosaicing enumerados arriba. Conservar la trazabilidad del ajuste exploratorio por parche. No reutilizar afirmaciones bibliográficas de `ideas.md` sin comprobar el artículo cuando se aborden extensiones futuras.

## 17. Decisión final y limitaciones

El proyecto se concentra en un modelo NLF espacial reutilizable, un analizador de cartas común y un denoiser CFA-NLM parametrizado por varianza. El valor diferencial no es aumentar la agresividad del filtrado, sino adaptar su selectividad al comportamiento estadístico medido de la captura y documentar el efecto sobre la señal.

Este pliego ha sido elaborado a partir de la arquitectura descrita y del manifiesto aportado, no de una inspección de los repositorios de ambas aplicaciones. No se dispone del NEF original para comprobar el cálculo de las ROI ni aislar el ruido temporal. Se ha verificado el ajuste exploratorio con los datos del JSON, pero los coeficientes no constituyen una calibración aplicable automáticamente. Nombres de paquetes, umbrales, configuración de filtros y objetivos de aceptación son decisiones propuestas para la primera implementación, pendientes de contrastar con el código existente y con el banco experimental. La ampliación BM3D y el denoise RGB deberán superar sus pruebas propias y las condiciones de distribución antes de habilitarse.
