# Plan: módulo «8. Crop & Rotate» (recorte y giro de 90°)

Estado: **fases 1 (giros) y 2 (recorte) implementadas; fase 3 (RAW reales) parcial: solo Nikon D90**
(`recorte_giro_evidencia_raw_reales.md`). Fecha: 2026-12-31. Decisión en
ADR-012.

## 1. Alcance

Incluye:

- recorte mediante un ROI rectangular, con proporción libre o predefinida;
- botones de girar 90° a la izquierda y a la derecha;
- ambos ajustes en la receta, el lote, la CLI y el MCP.

Fuera de alcance: **girar a ángulos distintos de 90° (enderezar)**. Exige interpolar; se deja para otra
herramienta. Tampoco entran los volteos.

Consecuencia: **no se interpola nada**. El resultado es, bit a bit, un trozo de la imagen sin recortar,
girado. El RAW y todo lo medido sobre él siguen en coordenadas de sensor (RAW-DOM-002).

Numeración: el módulo nuevo es el 8; «Precision & Execution» pasa a 9 y «Output & Export» a 10. Los
`ui_id` existentes no cambian, solo su texto.

## 2. Modelo de datos

El recorte se define sobre el **sensor** y el giro va aparte:

```text
sensor ──► cortar rectángulo ──► orientar (captura + giros del usuario) ──► salida
```

| Parámetro | Significado |
|---|---|
| `rotate_quarter_turns` | 0–3, horarios, sumados a la orientación de captura |
| `crop_enabled` | Activa el recorte |
| `crop_left`, `crop_top`, `crop_width`, `crop_height` | Rectángulo en fracciones del sensor |

- Girar 90° no toca el recorte: sigue sobre el mismo contenido y gira con la imagen.
- Las fracciones valen para la vista reducida y para el revelado completo. Al revelar se convierten a
  píxeles enteros. La interfaz ajusta el ROI a píxeles enteros del sensor, no de la vista reducida.

Cambios en `Framing`: se elimina `angle_degrees` y `crop` pasa a referirse al sensor, no al lienzo
girado. Ninguno de los dos está en recetas ni salidas, así que no hay compatibilidad que conservar.
Sigue siendo un contrato compartido: **ADR-012** breve y actualizar RAW-DOM-002a. El ángulo de la carta
(`sensor_angle`) no se toca.

## 3. Procesado

```text
demosaico → lente/LCA → color → tono → nitidez → encuadre → reescalado → RGB de trabajo → exportación
```

- Un solo operador, `geometry.framing` (versión 1.1.0): corta y orienta, sin remuestrear. Las máscaras
  se cortan y giran igual que la imagen.
- **Nunca** se recorta el mosaico CFA: un origen impar cambia la fase Bayer, y el demosaico, el ruido y
  la nitidez usan los píxeles de alrededor. Por eso recortar no acelera el revelado.
- El reescalado (`factor`, `max_edge`) pasa a referirse al tamaño recortado. El JPEG proxy hereda el
  mismo encuadre.
- Permitido en `strict` y en `standard`, porque no altera valores.
- No se escribe etiqueta EXIF `Orientation`: los píxeles ya salen girados.

## 4. Interfaz

| Control | Comportamiento |
|---|---|
| `Rotate 90° left` / `Rotate 90° right` | Siempre disponibles, con o sin recorte |
| `Edit crop` (conmutador) | Entra y sale de la edición del ROI |
| `Aspect ratio` | `Free`, `Original`, `1:1`, `3:2`, `4:3`, `5:4`, `16:9` |
| `Swap width/height` | Cambia la proporción del marco, p. ej. 3:2 ↔ 2:3 |
| `Remove crop` | Vuelve a la imagen completa |
| Tamaño de salida | Ancho × alto en píxeles |

Girar y `Swap` son cosas distintas: girar rota la foto; `Swap` permite un encuadre vertical dentro de
una foto horizontal sin rotarla.

ROI:

- siempre recto, sin tirador de giro, y limitado al interior de la imagen;
- en `Free`, ocho tiradores (esquinas y lados); con proporción fija, las cuatro esquinas la conservan;
- al cambiar de proporción se mantiene el centro y se ajusta dentro de la imagen;
- tamaño mínimo de 16 × 16 px;
- `Enter` aplica y `Esc` deshace los cambios de esa edición.

Lienzo:

- **Editando:** imagen completa y orientada, exterior atenuado.
- **Sin editar:** solo el recorte, encajado en la vista.
- Mientras se edita se ocultan la carta y el muestreo de píxeles, para que no compitan los clics.
- La proporción elegida no va en la receta: el revelado consume el rectángulo, no la proporción.
  Al cargar se deduce del rectángulo si coincide con una predefinida.

Recortar o girar **no recalcula la vista rápida**: hace falta una señal propia en lugar de
`params_changed`.

## 5. Qué ve cada parte del programa

| Función | Comportamiento |
|---|---|
| Cartas, WB y tono | Sobre el sensor. La carta puede quedar **fuera** del recorte: se mide y no se exporta |
| Herramientas de carta y auto-detección | Muestran la imagen completa mientras se usan |
| Ruido, MTF/SFR, LCA | Sin cambios; imagen completa |
| Histograma y fracciones de clipping | Solo la zona recortada |
| HFP | Girar solo gira lo mostrado. Cambiar el recorte la deja obsoleta, por su histograma |
| Lupa de nitidez | El 100 % sigue siendo idéntico a lo exportado; la vista general marca el recorte |
| Pestaña Detalle | Giros sí, recorte no |

Trampa concreta: la colocación manual de la carta (GUI y MCP) usa `framing.output_size`. Debe usar el
encuadre **sin recorte**, o colocaría la carta dentro del recorte.

## 6. Receta, lote, CLI y MCP

**Receta 1.6.0.** Añade los parámetros de la sección 2 y el tamaño del sensor de referencia. Las
recetas anteriores cargan sin giro ni recorte. Hay que tocar a la vez:

- `DevelopParameters` y `session_develop_arguments` (`gui/state.py`);
- `provenance/develop_recipe.py`: versión y `_CATALOG_VERSIONS` (si falta 1.6.0 ahí, se rechazan las
  recetas con datos de catálogo);
- valores por defecto de recetas antiguas (`mcp/controller_recipes.py` y carga en GUI);
- esquema de parámetros del lote (`batch/runner.py`, `extra="forbid"`);
- `_UpdateParametersArgs` (`mcp/tools.py`) y CLI (`--rotate`, `--crop`).

**Otras capturas.** La especificación de recetas prohíbe dar por válidas coordenadas de una imagen en
otra. Propuesta:

- los giros se transfieren con la receta;
- el recorte se aplica en su captura original; en otra, solo con opción explícita (casilla al cargar y
  en el lote) y mismo tamaño de sensor; si no, se omite con aviso;
- al abrir otro RAW, recorte y giros vuelven a cero.

**Orientación en lote.** Los giros se suman a la orientación de cada toma. Con cámara cenital la marca
EXIF puede variar; el informe debe listar la orientación de cada archivo y avisar si difieren.

**MCP.** Parámetros por `update_parameters`; `get_parameters` y el bloque `framing` devuelven el
recorte en píxeles y el tamaño resultante. Las imágenes y coordenadas de la vista rápida siguen en
sensor, sin recortar. Actualizar `TOOL_TO_UI_TARGET`, el manifiesto, i18n y playbooks.

## 7. Fases

Cada fase queda utilizable y completa (GUI, receta, lote, CLI, MCP, i18n y playbooks).

| Fase | Contenido | Criterio de salida |
|---|---|---|
| 0 | Confirmar el trabajo de orientación; ADR-012 | Pruebas actuales en verde |
| 1 | Módulo 8, renumeración, giros de 90°, receta 1.6.0 | 4 giros = identidad; mismo hash por GUI, CLI, MCP y lote |
| 2 | ROI libre y proporciones | Salida bit a bit igual al corte de la imagen sin recortar |
| 3 | Validación con RAW reales | Informe con cámara, comando y resultado |

La receta 1.6.0 de la fase 1 solo lleva el giro: la fase 2 añade los campos del recorte a la misma
versión, con «sin recorte» por defecto. Así no se guardan parámetros que el revelado no consume.

Pruebas mínimas: ida y vuelta de coordenadas en las 8 orientaciones; máscaras; proporciones exactas
(1:1 con lados iguales); ROI fuera de la imagen rechazado; vista reducida y revelado coinciden dentro
de 1 píxel; recetas antiguas sin cambios de resultado; carta fuera del recorte que sigue midiendo.
`test_free_angle_and_crop_map_coordinates_but_do_not_resample` se sustituye por las pruebas del recorte.

## 8. Decisiones pendientes

| Decisión | Recomendación |
|---|---|
| Recorte en otras capturas | Solo con opción explícita (sección 6) |
| `Swap width/height` además de los dos giros | Incluirlo |

## 9. Limitaciones de este análisis

Basado en lectura del código; no se ha ejecutado nada ni se ha prototipado el ROI en el lienzo.
