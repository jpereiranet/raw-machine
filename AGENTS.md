# Instrucciones de desarrollo para agentes

Estado: primera versión H00, actualizar al completar las especificaciones restantes. Aplicar desde la raíz del repositorio. Antes de modificar un módulo, leer su especificación y requisitos asociados en `docs/`. La planificación y las pruebas prevalecen sobre decisiones implícitas del agente. Si existe conflicto, documentarlo y no resolverlo alterando el dominio silenciosamente.

## Entorno de desarrollo

- Usar el entorno Conda `raw-machine` para ejecutar el proyecto y sus pruebas. Rutas conocidas del intérprete: `F:\anaconda3\envs\raw-machine\python.exe` y, como alternativa en este equipo, `C:\Users\jose\anaconda3\envs\raw-machine\python.exe`; en otros equipos, localizar el entorno por su nombre.
- El paquete está en `src/`. Si aún no está instalado en el entorno, instalarlo desde la raíz con `python -m pip install -e ".[gui,dev]"` según las dependencias necesarias. Para iniciar la interfaz, usar `python -m scientific_raw.gui`.

## Principios obligatorios

- Núcleo científico determinista, modular e independiente de UI/LLM. No ejecutar código generado por un agente dentro de recetas ni cargar operadores arbitrarios desde JSON.
- LibRaw/rawpy solo decodifica en la ruta principal. `postprocess()` se reserva a referencia experimental explícita.
- Conservar CFA, fase, R/G1/G2/B, máscaras, geometría, unidades, dtype y estado de correcciones. No aplicar WB, gamma, exposición, denoising o clipping en silencio. No copiar los niveles DN de otra captura.
- JSON suficiente como entrada preferente; DCP opcional, solo o junto al JSON. Ambos adaptadores comparten modelo y evaluador. Verificar hashes internos, hash del JSON y binario si existe (embebido o externo). No exigir DCP para JSON matricial suficiente; no inventar LUTs ni aceptar un par incoherente. DCP-only no implica equivalencia científica. Comprobar contrato y autorización. `selected_model` no autoriza aplicar una ganancia. No confundir neutral medido y efectivo ni normalizarlo arbitrariamente. No ejecutar `processing_history` como receta.
- Implementación float64 de referencia para vectores; float32/GPU solo con tolerancias propias y pruebas. No relajar tolerancias del productor para pasar tests. Declarar límites de recursos y cancelación.
- No afirmar compatibilidad o exactitud para una cámara, algoritmo o perfil que no se ha probado. Los datos de entrenamiento, tests numéricos y validación independiente son evidencias distintas.

## Procedimiento de trabajo

1. Identificar hito y requisitos; inspeccionar código, esquemas, tests y fichas existentes. Evitar duplicar módulos o cambiar contratos compartidos sin ADR.
2. Definir caso de prueba reproducible, datos sintéticos, referencias y comportamiento de error. Implementar la versión más simple compatible con el dominio; después adaptar u optimizar.
3. Incorporar ficha de inventario y origen/licencia por archivo/dependencia. No copiar código GPL, AGPL, NC o sin licencia al núcleo propietario; no utilizar traducción por IA como método para eludir licencia. Mantener avisos y revisar patentes cuando corresponda.
4. Ejecutar tests relevantes y documentar resultados reales (comando, versión, hardware, tolerancia y fallos). No inventar resultados ni usar un mock como prueba física. Documentar decisiones y actualizar inventario/README.
5. Entregar cambios pequeños con trazabilidad requisito→implementación→test→evidencia. Preservar datos originales, evitar subir RAW, rutas privadas, seriales o PDFs sin autorización. Mantener fixtures redistribuibles o sintéticos; los archivos privados se referencian mediante hash o rutas de configuración externas.
6. **Actualización continua de playbooks (`docs/Playbooks/`):** cada vez que se añadan nuevas funciones o se modifiquen controles de GUI, parámetros, algoritmos, comandos CLI, herramientas/recursos MCP o flujos existentes, actualizar en el mismo cambio el playbook correspondiente en `docs/Playbooks/` (sin rutas locales ni IDs reservados CSK) y su trazabilidad en `inventory/playbooks_trazabilidad.md`, separando lo verificado de lo pendiente o limitado.
7. **Paridad continua con MCP:** cuando se incorporen o modifiquen funciones, controles, parámetros, métricas, estadísticas, resultados o flujos, exponer sus entradas, estado y salidas estructuradas mediante herramientas o recursos MCP en el mismo cambio, tanto en GUI como en modo sin interfaz cuando corresponda. Documentar explícitamente cualquier limitación, mantener procedencia y validez de resultados, actualizar esquemas, pruebas y playbooks, y evitar anunciar como aplicado un parámetro que el procesamiento no consume.
8. **Soporte multilenguaje, `ui_id` canónicos y manifiesto MCP (estándar Metron CSK v2):**
   - **Inglés canónico en código:** todo texto visible en GUI (`QLabel`, botones, menús, tabs, tooltips, placeholders, diálogos, encabezados de tabla, títulos de gráficos, mensajes de estado y advertencias) se escribe en inglés canónico mediante `tr_ui(context, ui_id, en_text, **kwargs)` con literales estáticos para `ui_id` y `en_text` (sin wrappers dinámicos ni bucles sobre tuplas que oculten argumentos al extractor AST).
   - **Inglés por defecto en todo lo demás:** cualquier texto sin traducción, sea cual sea el motivo (mensajes de `raise`, avisos del núcleo, errores de la CLI, descripciones, resúmenes y recursos MCP, registros), se escribe en inglés. El español vive solo en el catálogo `.ts`. Un texto producido fuera de `gui/` que la ventana deba mostrar traducido se reconstruye en `gui/agent_texts.py`, sin que el núcleo importe Qt. `tests/unit/test_english_default_texts.py` detecta literales en español dentro del paquete (heurística: acentos y palabras frecuentes; no sustituye la revisión).
   - **Identificadores `ui_id` estables y `bind_ui_id`:** nunca renombrar o reutilizar un `ui_id` existente para otro control sin actualizar `TOOL_TO_UI_TARGET`, los playbooks y el manifiesto. Asociar widgets/acciones clave con `bind_ui_id(widget, ui_id)` y almacenar valores internos/enums en `Qt.ItemDataRole.UserRole` (`itemData`) sin traducir.
   - **Retraducción en vivo:** todo componente con rótulos visibles debe implementar `retranslate_ui()` y responder a `QEvent.Type.LanguageChange` en `changeEvent()`, conservando el estado seleccionado.
   - **Sincronización obligatoria `.ts` / `.qm`:** tras añadir o modificar cualquier texto de interfaz, actualizar `resources/i18n/scientific_raw_es.ts` (traducción al español completa, conservando placeholders `{...}`, unidades y tokens de dominio), recompilar `src/scientific_raw/resources/i18n/scientific_raw_es.qm` ejecutando `python -m scientific_raw.i18n.build`, y comprobar que `python -m scientific_raw.i18n.build --check` devuelve código `0` (`unfinished=0`).
   - **Manifiesto MCP (`ui_catalog` + `ui_element_ids`):** al añadir herramientas MCP o cambiar `TOOL_TO_UI_TARGET` / `ui_id`, verificar la exportación `scientific-raw mcp manifest` y su compatibilidad con el esquema de Metron CSK v2. Ver `docs/architecture/ui_i18n_standard.md`.

## Orden inicial

H01: núcleo, tipos, registry, CLI de inspección mínima; H02/H03: decodificar y pasar vectores radiométricos; H04: superpixel, bilinear, MHC, Menon; H05/H06: JSON autónomo matricial, DCP-only y equivalencia de fuentes, test de vectores; H07: revelado y validación real. No desarrollar el catálogo avanzado ni UI completa antes de ese gate. Priorizar en paralelo pruebas sintéticas pixel-shift y colección de RAF GFX.

## Definition of done

Código revisable, tests ejecutados, errores y máscaras explícitos, documentación de requisitos, inventario/ licencias, no duplicidad de operaciones, evidencia de equivalencia según nivel de validación. Si faltan archivos o metadatos, declarar `unverified` y mantener bloqueado el gate correspondiente. No resolver pendientes de investigación mediante constantes inventadas. Actualizar estado de hitos solo con evidencia.

## Revisión 0.2.0 — contrato del productor

Antes de implementar radiometría, usar la fórmula por plano y canonicalización documentadas en RAW. Para reproducir la ruta científica del productor, preservar neutral y escala efectivos, AB/CC explícitos o identidad documentada, flags de HueSatMap/LookTable/curva/offset. No convertir una aclaración de disponibilidad en un campo realmente presente. El nuevo manifiesto contiene ROI, proporción efectiva de trimming y referencias XYZ/Lab; usar esos campos, sin afirmar rasterización exacta ni referencia independiente. Los payloads de LUT activa requieren fixtures adicionales. Ejecutar pruebas de cobertura y completitud por fuente; no exigir binario ausente para los vectores del JSON, pero declarar integridad binaria no comprobada solo si no existen bytes embebidos ni externos. No modificar el esquema del productor sin versionar y acordar el contrato.


En v0.3.0 usar `calibration_raw.json` como fixture primario, conservar el histórico para regresión. `embedded.dcp` es nombre lógico: no abrir una ruta ni escribir un temporal para evaluar. Verificar `embedded_dcp_base64`, tamaño, hashes y discrepancias semánticas; no ignorar un binario interno corrupto. Consumir `evaluator_context` explícito. Reproducir 15 vectores y validar recuentos/aliases de parches, no introducir defaults para metadatos null. El script de auditoría es limitado y no sustituye pruebas de producción. No declarar resuelto H03/H05/H06/H07 solo con datos serializados.
