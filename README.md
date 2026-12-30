# Scientific RAW — H00 / Fase 0 · Paquete de especificaciones e infraestructura inicial

La interfaz permite guardar y cargar recetas `.recipe` con el CAL y los ajustes
de revelado. Al cargar se comparan las condiciones y se solicita aceptación
explícita; la autorización se limita al RAW revisado y se invalida al cambiar
de captura. La implementación tiene pruebas sintéticas; quedan pendientes la
validación con RAW reales y las limitaciones de LUT DCP y ruido indicadas en el
[playbook](docs/Playbooks/espacio_de_trabajo_y_previsualizacion.md).

El directorio temporal se configura en **Opciones → Preferencias…** y mediante
MCP; los temporales de Malvar y los datos de la preview rápida se aíslan por
sesión y trabajo. Véase el [playbook](docs/Playbooks/espacio_de_trabajo_y_previsualizacion.md).

**High-Fidelity Preview** ofrece una pestaña independiente basada en el revelado
de exportación. La visualización supone un monitor sRGB; no consulta perfiles ICC.
La integración se ha probado con datos sintéticos, no con fidelidad física real.

El núcleo compartido de ruido se encuentra en `packages/sensor-noise-core/`; camera-calibration caracteriza cartas y exporta el [contrato de ruido](docs/contracts/noise_statistics_v1.md). El revelado admite CFA-NLM bajo autorización explícita, en GPU CUDA (por defecto si se detecta) o CPU float64, con tiles. La pestaña Ruido permite evaluar localmente la escala neutral antes de exportar. El manifiesto conserva el vínculo con su captura RAW; una receta puede transferir ajustes con aceptación explícita. La validación física sigue pendiente.

La sección **5. Óptica** ofrece LCA automática sobre Bayer y la pestaña **LCA** muestra el diagnóstico. El revelado admite esta corrección con demosaicing bilineal o Malvar y registra estadísticas de muestras inválidas sin exportar su máscara espacial. La validación física independiente sigue pendiente; consulte el [playbook de óptica](docs/Playbooks/optica_ruido_y_ejecucion_por_tiles.md#lca).

La interfaz (`python -m scientific_raw.gui`) incorpora una consola inferior desacoplable
con registro de parámetros, actividad y advertencias de calibración. Puede ocultarse y
recuperarse desde **Vista**; **Borrar consola** vacía ambas pestañas. El registro es
temporal y describe la actividad comunicada por la interfaz, no es una receta ni una
traza científica completa de las operaciones internas.

La zona de carta utiliza un catálogo interno y puede cargar un CGATS y situar una ROI
con proporción nominal y rotación. La pestaña Mediciones muestra CFA en DN decodificados
y RGB/Lab provisionales de preview: con perfil se ofrece RGB de trabajo lineal y Lab D50;
sin perfil se indica RGB de cámara y Lab no disponible. No se excluye saturación.
Con referencia Lab D50/2° compatible, Mediciones muestra ΔE00 provisional por parche
y media, máximo y mínimo de los parches asociados. La asociación explícita por coordenadas
de parche `A1`–`D6` se admite para Classic; otras cartas requieren IDs `sample-*`.
Para un CGATS cuyos IDs numéricos correspondan al número de parche del catálogo,
esa asociación puede activarse explícitamente en la interfaz.
La pestaña Gráficos representa ΔE00 con colores de referencia aproximados en sRGB y,
cuando el catálogo declara una secuencia neutral asociable, Y relativa medida frente a
Y de referencia derivada de L*, junto a la línea ideal. No es una medición de densidad.
Los candidatos de tono y WB pueden aplicarse explícitamente en modo experimental a la
preview y a la exportación; se invalidan cuando cambian sus datos de entrada. La curva
usa extrapolación proporcional en los extremos (ADR-006). La comparación localizada
con superpixel, bilinear, Malvar y Menon informa diferencias sin afirmar equivalencia física. La
linealización RAW, otros algoritmos y la validación física siguen pendientes; véase
`docs/analysis/plan_medicion_carta_tono_balance.md`.

Versión 0.3.1 — 2026-12-03. Documentación prescriptiva e infraestructura base del proyecto, integrada en la raíz del repositorio (`pyproject.toml`, `src/scientific_raw/`, `docs/`, `tools/`, `tests/`). Incorpora el contrato oficial del consumidor (`docs/contracts/calibration_json_consumer_contract.md`), la referencia técnica complementaria (`docs/analysis/calibration_json_technical_reference.md`) y el fixture primario `tests/fixtures/manifests/calibration_raw.json` (1.0.0, `single_capture/basic`). El nombre técnico provisional del paquete es `scientific_raw`.

## Orden recomendado

| Orden | Documento | Resultado |
|---:|---|---|
| 0 | [Contrato del consumidor](docs/contracts/calibration_json_consumer_contract.md) | Contrato normativo de lectura de `*.calibration.json` |
| 1 | [Referencia técnica del manifiesto](docs/analysis/calibration_json_technical_reference.md) | Aclaraciones de implementación del productor |
| 2 | [Auditoría del manifiesto](docs/analysis/calibration_manifest_audit.md) | Hallazgos reales, verificaciones y campos pendientes |
| 3 | [Dominio RAW](docs/specifications/raw_domain_specification.md) | Contrato CFA y radiometría |
| 4 | [Precisión numérica](docs/policies/numerical_precision.md) | Dtypes, tolerancias y límites |
| 5 | [Integración de calibración](docs/specifications/calibration_integration_specification.md) | JSON autónomo preferente, DCP opcional y políticas de aplicación |
| 6 | [Procesamiento DCP](docs/specifications/dcp_processing_specification.md) | Evaluador matricial y alcance |
| 7 | [Reconstrucción](docs/specifications/reconstruction_specification.md) | Demosaicing priorizado |
| 8 | [Pixel-shift](docs/specifications/pixel_shift_specification.md) | GFX y ruta multiframe |
| 9 | [Operadores](docs/specifications/operator_specification.md) | Contratos y recetas |
| 10 | [Validación](docs/policies/validation_strategy.md) | Pruebas y gates |
| 11 | [Inventario](docs/specifications/algorithm_inventory_specification.md) | Evidencia y conocimiento |
| 12 | [Licencias](docs/policies/software_license_policy.md) | Distribución propietaria |
| 13 | [ADRs iniciales](docs/adr/) | Decisiones arquitectónicas registradas |
| 14 | [Arquitectura](ARCHITECTURE.md) | Estructura y ruta crítica |
| 15 | [Agentes](AGENTS.md) | Instrucciones iniciales de implementación |

## Primer experimento reproducible

`python tools/audit_manifest.py tests/fixtures/manifests/calibration_raw.json` (NumPy). Comprueba la coherencia de los datos serializados del ejemplo matricial single-illuminant con AB/CC explícitos, 15 vectores, hash e inspección limitada del DCP embebido, geometría y recuentos agregados. No valida el RAW ni es parser universal. El resultado `docs/analysis/audit_results.json` se generó con el ejemplar recibido. No imprime la ruta de captura. Los vectores de ganancia son pruebas numéricas, no autorización de aplicar la corrección.

## Comprobaciones antes de confirmar cambios

Las mismas que ejecuta la CI (`.github/workflows/ci.yml`, de arranque manual), desde la raíz y con el entorno `raw-machine`:

La óptica y el ruido necesitan los paquetes locales; sin `optics-core`, las correcciones de lente fallan con `No module named 'optics_core'`:

```powershell
python -m pip install -e packages/sensor-noise-core -e packages/optics-core -e ".[gui,dev]"
```

```powershell
ruff check .
ruff format --check .
python tools/mypy_gate.py
python -m scientific_raw.i18n.build --check
python -m pytest -q
python -m pytest -q packages/sensor-noise-core/tests
```

`mypy_gate.py` falla solo ante errores de tipos que no estén en la línea base. Al corregir errores, o al subir una versión de `tools/ci-constraints.txt`, regenerarla con `python tools/mypy_gate.py --update` y revisar la diferencia.

## Gates y pendientes

- Incorporadas las 12 aclaraciones de `calibration_json_technical_reference.md`: fórmula RAW, canonicalización, hashes comprobados, evaluador y política tonal. Pendiente esquema oficial, fixtures reales discriminantes, mapping completo y contexto/payload de perfiles avanzados.
- Obtener RAW de la toma, CGATS original para contrastar procedencia y reglas de rasterización/mascarado. ROI/estadístico y referencias se exportan ya; el DCP binario está embebido y verificado. Obtener perfiles con LUT activa y modos RAW no nulos. Obtener fixtures de otras cámaras y modos. Verificar el modelo GFX concreto, generar secuencias RAF y DNG oficial combinado.
- Comenzar H01 con interfaces y tests sintéticos sin esperar investigación avanzada. No dar por superados H03/H05/H06/H07 sin evidencias correspondientes.
- Segundo bloque documental: especificaciones detalladas de ejecución CPU/GPU, procedencia e interoperabilidad de recetas, compatibilidad por cámara, ADR individuales y esquemas JSON formalizados. Las reglas iniciales ya se encuentran en estos documentos.

## Decisiones clave respecto al manifiesto recibido

Se conserva la política de no clipping y la caracterización CFA sin WB previo. Para reproducir los vectores, usar neutral efectivo del evaluador con su escala original, no neutral medido. No aplicar por defecto la ganancia residual ni la curva externa: el caso de prueba presenta regresión tonal global pese a mejora ponderada, y el manifiesto restringe la corrección a confirmación. No afirmar validación independiente. El JSON completo es la fuente preferente del perfil y de su contexto; el DCP externo es opcional y el nuevo JSON contiene los bytes DCP. Si faltan coeficientes activos de una LUT, se pueden recuperar del DCP interno verificado si el evaluador los soporta; si falta contexto indispensable, no se declara autonomía. Sin JSON se permite DCP-only con precisión de transferencia no verificada.

## Revisión 0.3.0

Se han actualizado los contratos afectados, manteniendo los algoritmos y hitos ya acordados. El esquema del productor sigue siendo 1.0.0; 0.3.0 es la revisión de la documentación, no un cambio de formato. Los documentos no afectados conservan su revisión original. Véase `CHANGELOG_H00.md`.


La revisión 0.3.0 integra las ampliaciones efectivamente presentes, sin cambiar prioridades ni catálogo de demosaicing. La auditoría registra limitaciones del fixture y diferencias respecto al histórico. Véase `docs/analysis/audit_results.json` y `audit_results_v0.1_historical.json`. El esquema oficial aún no se ha recibido; mantener compatibilidad por capacidad con versiones 1.0.0 anteriores.
