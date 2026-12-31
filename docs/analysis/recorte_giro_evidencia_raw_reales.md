# Evidencia: recorte y giros con RAW reales (ADR-012, fase 3)

Fecha: 2026-12-31. Estado: **parcial**. Completa en una Nikon D90; en las demás cámaras la ejecución se
detuvo a petición del usuario. Son comprobaciones de geometría (mismos píxeles), no de color ni de
exactitud radiométrica.

## Entorno

- Base `1b7f6c8` más los cambios de recorte y giros sin confirmar en git.
- Python 3.11.18, NumPy 2.4.6, rawpy 0.28.0, LibRaw 0.22.2.
- Windows 10, cálculo en GPU (NVIDIA RTX 4500 Ada). La CPU no se probó con RAW reales.
- Datos de cámara solo desde la caché local (`SCIENTIFIC_RAW_PROFILES_OFFLINE=1`).

## Comando

```powershell
python tools/validate_framing_raw.py --cases cases.json --workdir DIR --result result.json
```

`cases.json` queda fuera del repositorio porque nombra capturas privadas; su formato está en el
propio guion. La referencia es la exportación sin recortar. El resultado esperado se construye solo
con NumPy (deshacer la orientación de cámara, cortar el rectángulo de sensor, volver a girar), sin
usar la geometría de la aplicación. Salida comparada: TIFF sRGB de 16 bits.

Comandos de la CLI ejecutados en la D90 (`<raw>` y `<cal>` sustituyen rutas; `<cal>` es el CAL
`tests/fixtures/manifests/calibration_raw.json`, ligado a esa captura por hash):

```text
scientific-raw develop <raw> --output <plain>.tif --backend auto --color-space srgb --encoding uint16 --manifest <cal> --color-source cal
scientific-raw develop <raw> --output <inner>.tif  ...mismos ajustes... --crop 863,409,2155,957
scientific-raw develop <raw> --output <square>.tif ...mismos ajustes... --crop 2875,1433,1435,1435 --rotate 90
```

## Nikon D90

Captura `acd70bbbabd0` (SHA-256, 12 primeros), 4310 × 2868, orientación 0, color por CAL.

| Vía | Comprobación | Resultado |
|---|---|---|
| CLI | Recorte en posiciones impares (2155 × 957) igual al corte | Bit a bit |
| CLI | El informe de exportación registra el rectángulo de sensor | Correcto |
| CLI | Cuadrado en la esquina opuesta más 90° (1435 × 1435) | Bit a bit |
| MCP sin ventana | Mismos píxeles que la CLI | Bit a bit |
| Lote | Mismos píxeles que la CLI | Bit a bit |
| Ventana | Botón de exportar: mismos píxeles que la CLI | Bit a bit |
| Ventana | Vista rápida recortada (717,5 × 717,5) frente a la exportación | Dentro de 1 px; mejor ajuste a (-1, 0) px, correlación 0,9915 |
| Ventana | El histograma de la HFP cuenta solo el recorte | 2 059 225 px de 2 059 225 |
| Lote, otra captura D90 `131bfac1bf8f` (vertical, orientación 5) | Sin pedirlo, el recorte se omite (`CROP_OMITTED_OTHER_CAPTURE`) | Bit a bit con esa captura entera |
| Lote, misma captura vertical | Pidiéndolo, se aplica (`CROP_APPLIED_TO_OTHER_CAPTURE`) | Bit a bit con su corte |
| MCP, corrección de lente y enfoque | El recorte es el corte de la imagen ya corregida (957 × 2155) | Bit a bit |
| Lote con reescalado 0,5 (`area`) | Es el reescalado del corte de la imagen sin recortar (718 × 718) | Diferencia máxima 2,5·10⁻⁸, tras corregir el fallo de abajo |

Primera ronda: 20 comprobaciones correctas y 1 fallo (el reescalado). Tras corregirlo se repitió solo el caso de
reescalado con esta captura: sus 2 comprobaciones y las 4 de CLI y MCP que lo acompañan pasan.

En el caso de lente y enfoque los coeficientes de distorsión y viñeteo fueron manuales y arbitrarios
(la caché no tenía el perfil del objetivo): comprueba el orden de las operaciones, no la corrección.
Los operadores ejecutados incluyeron `noise.cfa_nlm`, `optics.lens_profile` y `detail.sharpen`.

## Fallo encontrado y corregido: reescalado del máster

`transform.downsample` fallaba con `UNSUPPORTED_INPUT ... got (2868, 4310)`, también sin recorte ni giro:
se reprodujo con un DNG sintético en la versión `1b7f6c8`, anterior a estos cambios.
`RecipeExecutor.validate_and_plan` entregaba a todos los operadores el mosaico inicial al planificar, y el
reescalado exige tres canales. Ahora, tras el demosaicing, la planificación entrega una vista de ceros de
tres canales que no reserva memoria; el tamaño real se vuelve a comprobar al ejecutar. Pruebas:
`tests/unit/test_master_resample.py`.

## No ejecutado

| Cámara | Estado |
|---|---|
| Nikon D850 vertical | Detenida a mitad: el recorte impar por CLI (4145 × 1841) y el rectángulo del informe fueron correctos; el resto no llegó a ejecutarse |
| Nikon D610, orientación 6 | No ejecutada |
| Canon EOS R5 Mark II | No ejecutada |
| Sony ILCE-7M4 | No ejecutada |
| Fujifilm GFX100S II | No ejecutada |
| Fujifilm X-T5 (X-Trans) | No ejecutada; no se sabe si el flujo la admite |

Tampoco se hizo una revisión visual por una persona. La orientación 6 queda cubierta solo con datos
sintéticos.
