# Plan: Source común en ruido y óptica, y ajuste manual de lente

Estado: **F0 a F3 implementadas**; sin validar con un objetivo real. Fecha: 2026-12-25.

Las afirmaciones sobre el código actual salen de leerlo; lo ejecutado se indica como tal.

## 1. Objetivo

- Elegir en ruido y óptica de dónde salen los datos: automático, `.cal`, base de perfiles de cámara o manual.
- Ofrecer solo lo que puede aplicarse a la captura abierta, y decir por qué no lo demás.
- Ajustar a mano la aberración cromática lateral (LCA) y la geometría viendo el resultado.

## 2. F0. Ruido (implementada)

Selector `Automatic / .cal / Camera profile database / Manual`, fuentes no disponibles deshabilitadas con
motivo y Automatic con datos ya descargados. Detalle en la adenda de `docs/adr/ADR_noise_architecture.md`.
Ejecutado: suite completa (538 pruebas) y resolución del modelo con un RAW y su CAL. Pendiente: revelado de la
imagen completa y prueba de la ventana a mano.

## 3. Reglas comunes a F1–F3

- Orden sin cambios: ruido → LCA (CFA) → demosaico → lente (un solo remuestreo) → color.
- La LCA se corrige en el CFA **o** con el perfil de lente, nunca en ambos.
- Ninguna consulta conecta sin que se pida.
- **Recetas:** la carga exige exactamente los parámetros de sesión (`mcp/controller.py`,
  `load_develop_recipe`). Cada parámetro nuevo necesita valor por defecto ahí, en `batch/runner.py` y en
  `mcp/tools.py`, con una prueba que cargue una receta anterior. El valor por defecto reproduce el
  comportamiento de hoy. Una versión anterior de raw-machine no leerá las recetas nuevas: subir a 1.3.0.
- Cada fase incluye en el mismo cambio MCP, `ui_id`, traducciones, playbook y trazabilidad.

## 4. F1. Source en óptica

Parámetro nuevo `lens_source`: `auto` (por defecto), `cal`, `catalog` (`manual` llega en F3).

| `lens_source` | Qué se aplica |
|---|---|
| `auto` | Lo que traiga el `.cal`, por componente; el resto, del objetivo elegido en la base. Es lo que se hace hoy. |
| `cal` | Solo el `.cal` |
| `catalog` | Solo el objetivo elegido, ignorando el `.cal` |

Cambios:

1. `optics/source_status.py` (nuevo): disponibilidad por fuente y componentes de cada una, sin red. Para el
   `.cal` reutiliza `cal_lens.rejection` sobre el informe de inspección.
2. `lens_catalog.list_lenses`: conservar `geometric_available`, `chromatic_available` y
   `vignetting_available`, que hoy se descartan, y permitir listar solo desde caché.
3. `lens_options_from_parameters`, `batch/runner._lens_options`, `_lens_step` y la vista previa: pasar la
   fuente; con `catalog` no se entrega el bloque del `.cal`.
4. GUI: selector `Source`; el desplegable de objetivos solo con `auto` o `catalog` y sin la entrada
   «From the CAL»; checks habilitados según los componentes disponibles.
5. MCP: `lens_source` y `lens_sources` en `get_parameters`. `lens_id="cal"` sigue valiendo.

Hecho cuando: con un CAL de otra cámara, `.cal` sale deshabilitado con motivo; con un CAL sin viñeteado y un
objetivo elegido, `auto` combina ambos y `cal` no; una receta anterior carga y produce el mismo plan.

F1 implementada el 2026-12-25 con D1 y D2 según la propuesta; probada con datos sintéticos. El CLI no tiene `--lens-source`.

## 5. F2. LCA manual

Selector **Chromatic aberration**, sobre los parámetros que ya existen:

| Opción | `lens_tca` | `lca_enabled` |
|---|---|---|
| Off | no | no |
| From source (si la fuente la trae) | sí | no |
| Automatic | no | sí |
| Manual | no | sí |

Parámetros nuevos: `lca_method` (`auto`, `manual`), y para rojo y azul tres coeficientes en píxeles de
desplazamiento en la esquina (términos r, r³ y r⁵). En la GUI, el primero a la vista y los otros en
«avanzado». Automatic y Manual valen con cualquier Source. Siguen exigiendo demosaico bilineal o Malvar.

El motor ya admite `mode="manual"` con un `Profile`. Falta:

1. Construir el `Profile` en el revelado a partir de la geometría de la captura: la receta guarda píxeles, no
   el perfil.
2. Vista previa: aplicar el perfil con `apply_lca`, sin la medición de diagnóstico que hace `process`, e
   incluir los coeficientes en la clave de caché.
3. Botón **Estimate**: ejecuta el análisis automático, rellena los campos y pasa a Manual. Si la estimación no
   es válida, no rellena y muestra el estado.
4. Lupa al 100 % en una esquina: la vista previa superpixel va a media resolución.

Hecho cuando: con un mosaico sintético de LCA conocida, los coeficientes estimados copiados a Manual dan la
misma salida que Automatic; en cero, la salida no cambia; la vista previa y el revelado usan los mismos
valores.

## 6. F3. Geometría y viñeteado manuales

`lens_source="manual"`. Parámetros: `k1`, `k2`, `k3`, `p1`, `p2`, desplazamiento del centro, escala y dos
términos de viñeteado. Radios normalizados por la semidiagonal, para que no dependan del objetivo. `k1 < 0`
corrige barril.

1. `optics_core`: fuente `manual` con la convención Adobe y un término de escala opcional (`RadialMap.e` ya
   existe, pero la distorsión `acm` no lo recibe). No se reutiliza `user`, que la GUI presenta como «medido en
   el CAL».
2. El plan se construye directamente, sin `select`, que exige focal; el operador y la receta no cambian.
3. GUI: deslizadores con campo numérico, restablecer, cuadrícula sobre la vista previa y **Copy from** (`.cal`
   o base). Solo se copian perfiles `acm`, reescalando cada término a la semidiagonal; los Lensfun usan otro
   modelo.
4. Vista previa: **medir primero** el tiempo de `correct_lens`. Si no permite arrastrar, interpolación bilineal
   mientras se mueve y cúbica al soltar.
5. Con una carta colocada la vista previa oculta la geometría: avisarlo en el panel.

Hecho cuando: una distorsión sintética conocida se deshace con los coeficientes inversos dentro de una
tolerancia declarada; con todo a cero la salida es idéntica; la receta se repite sin CAL ni red.

## 7. Decisiones pendientes

| # | Cuestión | Propuesta |
|---|---|---|
| D1 | Con `auto`, ¿se aplica la lente del `.cal` al cargarlo? Hoy «Apply lens correction» viene marcado y no hace nada hasta elegir objetivo. | No: traerlo desmarcado, porque un CAL cargado no autoriza una corrección. Coste: también habrá que marcarlo tras elegir un objetivo de la base. |
| D2 | ¿Un Source para toda la óptica o uno por componente? | Uno; `auto` ya combina por componente. |

## 8. Límites y dependencias

- No hay todavía una lente medida válida para validar el camino `.cal` con un RAW real. El CAL revisado trae
  la de otra cámara (un teléfono, medida con JPG) y marcada `application_policy: forbidden`. Conviene revisar
  en camera-calibrations cómo llegó ahí y medir la lente de la cámara con RAW.
- Las pruebas de F2 y F3 son numéricas sobre datos sintéticos; no acreditan exactitud óptica.
- `optics_core` es un paquete propio: el cambio de F3 es solo aditivo.
