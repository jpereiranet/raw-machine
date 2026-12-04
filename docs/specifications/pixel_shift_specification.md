# Reconstrucción multiframe y pixel-shift Fujifilm GFX

ID: SR-SPEC-PS | v0.3.0 | H10, contrato desde H01. Alcance: secuencias estáticas RAW con desplazamientos conocidos, prioridad Fujifilm GFX; DNG combinado como ruta complementaria. Modelo GFX exacto y modo de captura pendientes de confirmar. No se afirma que todas las GFX soporten cuatro exposiciones.

## 1. Rutas funcionales

| Ruta | Resultado | Estado inicial |
|---|---|---|
| DNG combinado de fabricante | RGB de cámara, si se acredita su dominio | Inspector primero; no demosaicing automático |
| Cuatro fases enteras | RGB completo en región común, resolución nativa | Primera implementación genérica |
| Dieciséis exposiciones GFX | Rejilla de muestreo más densa (2× por eje si protocolo lo permite) | Prioridad tras validación de 4 fases |
| Desplazamientos no ideales / movimiento | Reconstrucción aproximada o máscara | Investigación; no ocultar interpolación |

Fujifilm documenta 4 y 16 tomas en GFX100 II y una modalidad de 16 tomas en GFX100 original; consultar modelo/firmware, no deducir orden a partir del número de archivos. Referencias oficiales: https://fujifilm-dsc.com/en/manual/gfx100ii/taking_photo/pixel-shift/ y https://www.fujifilm-x.com/global/support/download/software/pixel-shift-combiner/ ; explicación de fases: https://digitalcamera-support-en.fujifilm.com/digitalcameraengpcdetail?aid=000008172 . Hasselblad, Sony, Nikon, Pentax: adaptadores futuros; no reutilizar protocolos de GFX por analogía.

## 2. Modelo de protocolo

PS-001: `RawSequence` contiene identidad de frames, hashes, modelo, unidad/firmware si disponibles, modo, metadatos de exposición y CFA individual. `CameraProtocol` versionado declara número de tomas, orden de adquisición, desplazamientos por frame, unidades y dirección, escala de salida, convención de ejes, cobertura esperada y evidencia (manual, metadatos, experimento). Un protocolo genérico sintético no se registra como verificado para un fabricante. Cada desplazamiento describe el mapeo de coordenadas de muestra del frame al sistema común, no simplemente el movimiento mecánico del sensor.

```json
{"protocol_id":"generic_bayer_4phase_v1","status":"synthetic_reference",
 "coordinate_order":"x_y","mapping":"sample_to_reference","units":"native_pixel",
 "output_scale":1,"shifts":[[0,0],[1,0],[0,1],[1,1]],
 "expected_phases_per_position":{"R":1,"G1":1,"G2":1,"B":1}}
```

PS-002: detectar candidatos con metadatos (ExifTool complementario) y agrupación temporal; verificar orden, integridad, duplicados, ISO, exposición, apertura, foco, cámara, fase, dimensiones, modo. No confiar solo en nombre de archivo. Si orden o desplazamientos no se pueden verificar, permitir asignación explícita de protocolo/frames con informe, o rechazar. No corregir automáticamente variaciones de exposición o espectro. Conservar hashes y metadatos de cada frame.

## 3. Reconstrucción y propagación de máscaras

PS-003: ejecutar radiometría por frame según dominio de calibración y metadatos actuales. Correctores de sensor físicos (dark, PRNU, defectos) se aplican antes del desplazamiento si están disponibles y autorizados; no interpolar píxeles inválidos en modo estricto. Para cada muestra de frame k con fase c y posición de referencia p, acumular S_c(p)+=w_k z_k y W_c(p)+=w_k, con contador N_c independiente y máscara de validez. Fusionar primero R,G1,G2,B por separado. G=(G1+G2)/2 cuando ambas fases válidas, consistente con `EQUAL_CHANNEL_MEAN`; no permitir que más observaciones de una fase cambien inadvertidamente el peso relativo. Si se adopta otra ponderación, declarar variante y validar transferencia. No mezclar directamente canales de exposiciones con ganancia distinta sin normalización verificada.

PS-004: para desplazamientos enteros ideales, no interpolar; recortar a región común o conservar mapa de cobertura por canal y coordenadas. Para medias ponderadas usar acumuladores estables y evitar división por cero. Registrar fracción medida completa, inválida, saturada, interpolada y redundancia. Para 16 tomas, derivar ubicación sobre rejilla fina `p_fine=2*p_reference` y comprobar que las cuatro fases de cada subrejilla están cubiertas; no asumir que cuatro grupos consecutivos del fabricante representan fases completas. Reconstrucción estricta solo cuando offsets, cobertura y estabilidad son verificados. Un 400 MP de salida no garantiza 4× resolución óptica.

## 4. Registro y estabilidad fotométrica

PS-005: estimar desplazamiento residual mediante correlación de fase subpíxel, representación de luminancia auxiliar o matching entre planos comparables. No registrar mosaicos brutos ignorando diferencias CFA. Usar región común y textura suficiente, rechazar ambigüedad por patrones periódicos, reportar confianza y residuos en píxeles nativos. No adoptar un umbral universal; inicial experimental (p.ej. 0.1 px) sujeto a validación de sensibilidad de borde y resolución. El desplazamiento nominal no demuestra exactitud. La representación auxiliar no sustituye muestras de salida.

PS-006: evaluar diferencias de intensidad con mediciones del mismo canal registradas, regiones homogéneas o referencias de escena; distinguir ganancia global, deriva espectral, movimiento y ruido. No normalizar cada canal independientemente para hacer que todas las tomas parezcan coincidir. Sin solapamiento válido no estimar deriva con certeza. Validar con capturas independientes, iluminación estable, trípode, originales estáticos y control de vibración. Flash/LED requieren estabilidad temporal.

PS-007: cuando no coincide la rejilla, separar reconstrucción aproximada: modelo m_k=P_k D H T_k I+n_k (CFA, muestreo, PSF, desplazamiento y ruido). Interpolación/regularización se registra explícitamente, con sus efectos sobre fidelidad. Modo estricto rechaza secuencia si error fuera de límites; masked marca áreas no válidas; hybrid rellena con algoritmo autorizado y mapa de procedencia, nunca predeterminado. No presentar resultado híbrido como medición RGB íntegra.

## 5. Calibración cromática y manifiesto

PS-010: el DCP de CFA individual puede transferirse a pixel-shift si sensor, modo, dominio, escalas y condiciones de iluminación equivalentes. Validarlo por cámara; no asumir por extensión RAF. El manifiesto D90 de ejemplo no incluye protocolo ni validación multiframe, no es compatible con GFX. Para GFX solicitar manifiesto propio suficiente (DCP opcional para contraste o ruta alternativa), evaluar `fit_rgb` en parches de la misma escena, comprobar escalado, negro/blanco, neutral, DCP y ΔE de transferencia. La ganancia del manifiesto es específica de captura y no se reutiliza por defecto. Comparar por separado CFA única, fusión nativa y fusión superresolución.

PS-011: DNG combinado del fabricante: leer `PhotometricInterpretation`, `SamplesPerPixel`, CFA, dimensiones, `BlackLevel`, `WhiteLevel`, `LinearizationTable`, `AnalogBalance`, `ColorMatrix`, `AsShotNeutral`, opcodes; verificar qué se aplicó al decodificar. Clasificar como RGB lineal solo con evidencia; DNG no garantiza dominio nativo ni ausencia de WB. No ejecutar `raw.postprocess` ni demosaicing de nuevo. Si el fabricante no permite conocer la transformación, marcar ruta no verificada, usar como comparador y no como referencia metrológica absoluta.

## 6. Recursos y aceptación

PS-020: acumulación progresiva, buffers por bloques y almacenamiento temporal memmap/Zarr si necesario. 16 CFA de 100 MP uint16 ocupan ~3.2 GB; RGB 400 MP float32 ~4.8 GB. No exigir todos los frames y acumuladores en VRAM. Conservar coordenadas exactas entre tiles y evitar agujeros; exportar BigTIFF cuando el tamaño exceda capacidad TIFF clásico. Cancelar y limpiar temporales sin certificar archivo parcial.

| ID | Prueba |
|---|---|
| PS-T01 | Cuatro fases sintéticas con valores conocidos y desplazamientos enteros: recuperación exacta interior y máscara de borde |
| PS-T02 | 16 tomas sintéticas con shifts enteros/fraccionarios sobre rejilla 2×: cobertura y fase correctas |
| PS-T03 | Secuencia incompleta, duplicada, orden erróneo, patrón distinto: rechazo explícito |
| PS-T04 | Saturados, defectos, diferencias G1/G2: mapa de cobertura y fusión con peso igual |
| PS-T05 | Vibración, offsets subpíxel, iluminación variable: cuantificar sensibilidad y rechazar si supera criterio |
| PS-T06 | RAF GFX reales + DNG oficial + protocolo verificado: comparación registrada, no inferir RGB perfecto |
| PS-T07 | DCP GFX y carta independiente: validación tonal/cromática y escala |
| PS-T08 | 400 MP: equivalencia de tiles, memoria, exportación y trazabilidad |

H10 requiere validar al menos el modo disponible en nuestra GFX, no un listado nominal de modelos. Utilizar referencia pixel-shift para evaluar demosaicing con capturas individuales independientes si posible; si una captura contribuye a la referencia, declarar correlación y evitar métricas sesgadas. Bibliografía: Farsiu, Elad y Milanfar (2006), DOI 10.1109/TIP.2005.860336; Wronski et al. (2019), DOI 10.1145/3306346.3323024; Qian et al., PixelShift200 https://guochengqian.github.io/project/pixelshift200/ ; Tedla et al. (2025), publicación del proyecto. Licencias de datasets y software deben verificarse antes de distribuirlos.

PS-012: usar la misma definición cromática desde JSON autónomo o DCP binario; una ruta DCP-only no verifica transferencia de calibración. El manifiesto de una toma CFA no contiene automáticamente protocolo pixel-shift, ni autoriza copiar negros, blancos, escala o correcciones de sesión a las tomas de la secuencia. Calcular Dp y negros de cada captura en coordenadas físicas antes de desplazar; validar dominio resultante, G1/G2 y cobertura antes del color.


PS-013: el DCP embebido y contexto de evaluación del manifiesto actualizado permiten evaluar color sin sidecar DCP externo; no aportan por sí mismos protocolos multiframe. `sensor_readout_mode`, `raw_bit_depth` y `raw_compression` null impiden confirmar equivalencia de modo; obtener metadatos actuales para cada RAF y validar antes de fusionar. Las ROI de calibración deben transformarse a la rejilla común y documentar intersección/cobertura; no aplicar las coordenadas del NEF D90 a una secuencia GFX. Las referencias completas facilitan el contraste en una sesión compatible, no la transferencia de un perfil entre cámaras.
