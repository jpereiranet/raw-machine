# ADR-012: recorte y giros de 90° del usuario

- **Estado:** aceptada (2026-12-31). Giros y recorte implementados; validados con RAW reales solo en Nikon D90 (`docs/analysis/recorte_giro_evidencia_raw_reales.md`).
- **Contexto:** hace falta girar y recortar lo que se exporta sin alterar el RAW. `Framing` admitía un ángulo libre que ningún paso aplicaba y medía el recorte sobre el lienzo girado.
- **Decisión:**
  1. No hay giro a ángulos distintos de 90°: exige interpolar y queda para otra herramienta. Se elimina `angle_degrees`.
  2. El giro del usuario es `rotate_quarter_turns` (0–3, horario), relativo a la orientación de captura. Se compone con ella en un solo código `flip` de LibRaw, así que operador, visores y coordenadas no cambian.
  3. El recorte es un rectángulo `(izquierda, arriba, ancho, alto)` en fracciones del sensor, anterior a la orientación. La anchura en píxeles no depende de la posición, para que 1:1 dé lados iguales. Nunca se recorta el mosaico CFA.
  4. Datos, máscaras, cartas, perfiles de lente y coordenadas de agentes siguen en el sistema del sensor.
  5. Receta 1.6.0 añade `rotate_quarter_turns`; las anteriores cargan con 0. Incluye también `crop_enabled` y `crop_left/top/width/height`, con «sin recorte» por defecto, y `crop_reference` (hash de la captura y tamaño del sensor donde se dibujó).
  6. Al cargar otra captura, giros y recorte se quitan. La receta y el lote transfieren los giros; el recorte solo a su captura o, pidiéndolo, a otras del mismo tamaño de sensor. La captura del CAL no sirve de referencia: suele ser la de la carta.
- **Consecuencias:** una versión anterior no lee recetas 1.6.0. Girar o recortar no recalcula la vista rápida ni deja obsoletas la lupa o los análisis. La HFP solo queda obsoleta al cambiar el recorte, por su histograma.
