# Autorización de transferencia de receta

Estado: implementado en carga, preview, HFP y exportación; verificación sintética, pendiente validación con RAW reales.

El CAL por sí solo sigue vinculado a su captura original. Para permitir en el
futuro una receta sobre otra captura, la comprobación de vínculo admite una
decisión explícita asociada a los hashes de receta, CAL, captura de origen y
captura de destino. La decisión no prueba equivalencia de luz, cámara o sesión.
Sin los cuatro hashes y aceptación explícita no se autoriza la transferencia.
Los llamadores deberán calcular los hashes de los recursos realmente usados,
conservar la comparación y decisión como evidencia y volver a evaluar al cambiar
alguno; no confiar en hashes facilitados por una receta sin verificarlos.

La GUI y MCP vinculan la aceptación a los recursos inspeccionados; la preview,
HFP, ruido y exportación vuelven a verificar la autorización. Al cambiar de RAW
se desactiva la receta. Los niveles DN pertenecen al RAW de destino. No se
altera ni se ejecuta el historial del manifiesto. El ruido MANIFEST de otra
captura no se transfiere automáticamente.

## Recetas sin CAL

La captura de origen y la cámara están en `source_capture` de la receta. La
autorización lleva `manifest_sha256` nulo y se apoya en los hashes de receta y
capturas. La única comparación posible es fabricante y modelo de cámara: si no
coinciden no se autoriza, con ninguna política de lote. La auditoría lo indica
(`recipe_without_cal`) y el lote anota
`CAPTURE_CONDITIONS_UNVERIFIED_NO_CAL` en las capturas transferidas. No se
comparan ISO, exposición ni apertura.

`resolve_authorized_recipe_inputs` resuelve el perfil en memoria y exige que
la autorización corresponda a los hashes verificados del CAL, receta y capturas.
Rechaza incluso una autorización ajena cuando el destino es la captura de
origen. La carga valida y restaura parámetros antes de usar este mecanismo.
