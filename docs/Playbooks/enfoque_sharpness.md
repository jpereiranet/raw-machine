# Enfoque multiescala (Sharpness) {#sharpness_overview}

## 1. Propósito y alcance {#panel_overview}

El bloque **Sharpness** (`7. Nitidez`) mejora levemente el detalle fino de la
imagen revelada y se guarda en la receta con el resto de ajustes. No es una
deconvolución ni recupera información perdida por desenfoque o movimiento.

Con `Amount` 0 (valor inicial) la imagen queda exactamente como sin el bloque.

## 2. Prerrequisitos {#prerequisites}

1. Modo `Ajuste fino` (`standard`). En `Calibrated (scientific)` (`strict`) los
   controles quedan desactivados y no se aplica.
2. Un perfil de color (CAL, DCP o datos de cámara).
3. Opcional, pero recomendable en escenas con textura en toda la superficie
   (lienzos, tejidos, papel): un modelo de ruido de la cámara disponible según
   la sección `6. Ruido` y el paquete `sensor-noise-core`.

## 3. Controles {#ui_controls_reference}

| Control | `ui_id` | Rango (inicial) | Efecto |
|---|---|---|---|
| `Amount` | `sharpen.amount` | 0–1 (0) | Intensidad del realce |
| `Radius (px)` | `sharpen.radius` | 0,5–2 (1) | Menor que 1 refuerza solo lo más fino; mayor, detalle más grueso |
| `Noise threshold (σ)` | `sharpen.noise_threshold` | 0–5 (2) | El detalle por debajo de ese múltiplo del ruido no se toca; 0 desactiva la protección |
| `Halo limit` | `sharpen.halo_limit` | 0–1 (0,8) | Contiene el sobreimpulso junto a los bordes; 1 no permite ninguno en la claridad antes de conservar la media |
| `Loupe 100%` | `sharpen.loupe_button` | | Abre la lupa |

Cada valor tiene un deslizador y una caja numérica que se mueven juntos: el
deslizador ajusta a 0,01 y la caja admite escribir la cifra. El método disponible
es `multiscale`.

## 4. Qué hace {#method}

Actúa después del color y del tono, antes del remuestreo y del espacio de salida:

```
demosaico → óptica → color (XYZ D50) → tono y exposición → enfoque → remuestreo → salida
```

* Trabaja solo sobre la luminancia Y, codificada con la curva de claridad CIE, y
  escala XYZ por igual: la cromaticidad no cambia.
* Refuerza dos escalas finas (wavelet à trous B3) solo donde superan el umbral
  de ruido. La ganancia nunca es menor que 1.
* Conserva la media local de Y y no recorta los valores.
* No actúa en píxeles saturados, casi saturados o inválidos ni en su entorno, ni
  en negro.

### Origen del ruido {#noise_estimate}

El ruido usado es el menor de dos límites superiores:

* el medido en las zonas lisas de la propia imagen;
* el del modelo de ruido de la cámara, llevado por el mismo demosaico, color y
  tono (calculado sobre grises neutros).

El sidecar de metadatos (`<nombre>.json`, paso `detail.sharpen`) registra cuál se usó en
`noise_estimate.source`. Sin modelo de cámara aparece el aviso
`SHARPEN_NOISE_FROM_IMAGE_ONLY`: en una imagen sin zonas lisas, la textura se
confunde con ruido y el enfoque apenas actúa. No es un fallo de la imagen.

El modelo de cámara se toma de los ajustes de `6. Ruido`; nunca se conecta solo
por activar el enfoque.

## 5. Dónde se ve {#where_visible}

| Salida | Muestra el enfoque |
|---|---|
| Vista previa rápida (`Preview`) | **No** |
| Lupa 100 % | Sí |
| HFP (`High-Fidelity Preview`) | Sí |
| Exportación, lotes y proxy | Sí |
| Pestaña `Detalle`, etapa `Developed` | Sí (mide la imagen ya enfocada) |

### Lupa 100 % {#loupe}

La ventana tiene a la izquierda un navegador con la imagen de la vista previa,
disponible al abrir, y a la derecha el área oscura donde aparece el recorte. La
primera apertura revela la imagen completa y tarda como una HFP: mientras tanto
gira un indicador, se cuentan los segundos y `Cancelar` (o cerrar la ventana)
detiene el cálculo. Mientras dura no se pueden lanzar otras tareas; el aviso dice
cuál ocupa la sesión. Si todavía no hay vista previa, el navegador se rellena al
terminar el revelado.

Casi todo el tiempo puede irse en la reducción de ruido, que en `Ajuste fino`
actúa si hay modelo de cámara. En un ensayo sintético de 12 Mpx (CPU de 20
hilos, GPU RTX 4500 Ada):

| Reducción de ruido | Revelado completo |
|---|---|
| En CPU | 100,7 s |
| En GPU (valor inicial, si se detecta) | 3,9 s |
| Intensidad 0 | 1,7 s |

Los mismos tiempos valen para la HFP y la exportación. El
[dispositivo de cálculo](espacio_de_trabajo_y_previsualizacion.md#compute_device) se elige en
`Opciones`. Después,
al mover los controles de enfoque solo se recalcula el recorte de 512 × 512 px,
igual al que escribe la exportación con los mismos ajustes. Un píxel de imagen
ocupa un píxel de pantalla y se muestra en sRGB.

* Clic en la miniatura o arrastre sobre el recorte para moverse.
* `Mostrar sin enfoque` para comparar.
* `Revelar de nuevo` (`loupe.update_button`) solo aparece cuando hace falta:
  si cambia un ajuste del revelado que no es de enfoque (exposición, ruido,
  color…), tras cancelar o tras un error. Hasta pulsarlo, el recorte sigue
  mostrando el revelado anterior.
* `Cancelar` (`loupe.cancel_button`) es solo de la interfaz; no hay herramienta
  MCP equivalente.

## 6. Receta, lotes y CLI {#recipe_batch_cli}

La receta (versión 1.4.0) guarda `sharpen_amount`, `sharpen_method`,
`sharpen_radius`, `sharpen_noise_threshold` y `sharpen_halo_limit`. Las recetas
anteriores cargan sin enfoque y revelan como antes. El modo lotes aplica lo que
diga la receta.

Por CLI, `--sharpen` autoriza el paso y exige `--mode standard` y un perfil:

```bash
scientific-raw develop captura.nef --output salida.tif --manifest captura.cal \
  --mode standard --sharpen 0.4 --sharpen-radius 1.0 --sharpen-threshold 2 --sharpen-halo 0.8
```

## 7. MCP {#mcp}

* `update_parameters`: `sharpen_amount`, `sharpen_method`, `sharpen_radius`,
  `sharpen_noise_threshold`, `sharpen_halo_limit`.
* `get_parameters`: valores y `parameter_effects` (no afecta a la vista previa
  rápida, sí a la exportación).
* `render_sharpness_loupe(x, y, size, original, include_image)`: recorte PNG
  sRGB, diagnósticos, estimación de ruido y avisos. Con la interfaz abierta abre
  la lupa y puede responder `running`; hay que repetir la llamada. Sin interfaz
  responde al terminar el revelado.

## 8. Errores y límites {#limitations}

| Situación | Comportamiento |
|---|---|
| Pedido explícito en modo `strict` | `CORRECTION_NOT_AUTHORIZED` |
| Sin perfil de color | `MISSING_CALIBRATION_CONTEXT` |
| Parámetro fuera de rango | `INVALID_PARAMETER` |

* Verificado solo con datos sintéticos; falta evaluarlo con capturas reales.
* Con bordes muy nítidos el sobreimpulso crece: en los ensayos, con `Amount` 1 y
  los demás valores iniciales, fue de 0,4 % del escalón en un borde suave y de
  4,7 % en uno muy nítido. Subir `Halo limit` lo reduce.
* El ruido del modelo se calcula para grises; en colores saturados puede diferir.
* La lupa conserva en la carpeta temporal una copia de la imagen revelada
  (unos 12 bytes por píxel) mientras está en uso.
