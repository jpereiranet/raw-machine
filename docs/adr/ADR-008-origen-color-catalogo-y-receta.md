# ADR-008: origen de color seleccionable, fuente `catalog` y datos de catálogo en la receta

- **Estado:** Aceptada (2026-12-24)
- **Contexto:** hay tres orígenes posibles de color (CAL, DCP y la base de datos de perfiles de cámara, `catalog`). El ruido y la lente ya se toman del catálogo, pero la receta solo guardaba la petición (`lens_id`, `denoise_catalog`) y la caché solo se usaba sin red, así que un revelado repetido podía cambiar.
- **Decisiones:**
  1. **Caché (D1):** ficheros JSON sin cifrar. Se usa la copia válida; la red solo si falta o si se pide actualizar. No caduca sola. Existe un modo sin red.
  2. **Proveedor (D2):** la interfaz no muestra el proveedor de un perfil. Se presenta como «Perfil de base de datos · <cámara>». La receta conserva las filas servidas tal como llegan, incluidos sus campos de procedencia, porque la selección las necesita.
  3. **Origen de color (D3):** selector manual. Por defecto CAL, después DCP, después catálogo ya descargado. Seleccionar no descarga y descargar no aplica. En modo estricto el catálogo solo se usa si se elige.
  4. **`HueSatMap` (D4):** las tablas del catálogo se aplican igual que las de CAL y DCP. Requiere que la API las sirva.
  5. **Modo `strict` (D5):** el perfil de catálogo se admite si lo elige el usuario, con vínculo `conditional`.
  6. **Receta 1.2.0:** incorpora `catalog_snapshot`, el recorte de respuestas necesario para repetir el revelado sin caché ni red.
- **Alternativas descartadas:** caché cifrada en esta fase (aplazada); guardar solo identificadores en la receta (no reproducible); guardar solo el perfil seleccionado (no sirve para otra toma con distinto ISO o focal).
- **Consecuencias:** `ProfileSourceMode` y `payload_source` admitirán `catalog` al implementar el color (F3 del plan). Las recetas 1.2.0 no las lee una versión anterior. El contrato del productor CAL no cambia.
- **Relacionado:** ADR-002, `docs/specifications/development_recipe_specification.md`, `docs/analysis/plan_color_bd_y_receta.md`.

## Revisión F6 (2026-12-24)

- La caché se cifra en Windows con DPAPI (sustituye a D1). Las copias planas se siguen leyendo.
- `BaselineExposure`, `LookTable` y curva tonal: opcionales, desactivados y solo en modo `calibrated`. Capas solo desde DCP, porque la base no guarda `ProfileLookTableEncoding` ni la API sirve los datos.
- Opcodes de la base de datos: descartados por no identificar el objetivo.
