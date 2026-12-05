# ADR-005: neutral de cámara explícito en el revelado

Estado: aceptado para la interfaz de servicio; no valida los candidatos de carta.

La receta y el informe deben distinguir neutral efectivo del perfil y neutral suministrado. El servicio de revelado acepta `camera_neutral_override` opcional con tres valores finitos positivos, en la escala que el llamador proporciona. El valor requiere perfil y se suministra una sola vez al evaluador DCP; no se aplica una ganancia adicional. Tiene prioridad explícita sobre `wb_mode` y se conserva en parámetros del informe y hash de receta. Si no se aporta se mantiene el comportamiento anterior. No autoriza ni verifica automáticamente estimaciones de carta y no implica linealización, equivalencia de demosaicing o validación física. Los estados de GUI, invalidación y aplicación de ajustes requieren pruebas separadas.
