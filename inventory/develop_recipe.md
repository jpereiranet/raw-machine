# Formato de receta de revelado

- `src/scientific_raw/provenance/develop_recipe.py`: implementación propia,
  JSON versionado, hashes SHA-256 y conservación de bytes de recursos.
- `tests/unit/test_develop_recipe.py`: pruebas sintéticas propias ejecutadas en
  el entorno Conda del proyecto. Ninguna dependencia nueva.
- Carga, confirmación y aplicación implementadas; no se ha verificado con
  capturas reales. Las capas DCP activas no implementadas se rechazan.
- Versión 1.1.0: CAL como objeto JSON y copia textual original para verificar
  el hash exacto; se conserva lectura de 1.0.0. Pruebas sintéticas ejecutadas.
- `src/scientific_raw/calibration/recipe_audit.py`: comparación propia de
  matrices, contexto de evaluación y datos de dispositivo; sin nuevas
  dependencias ni autorización para aplicar. Prueba sintética en
  `tests/unit/test_recipe_audit.py`, ejecutada.
- `src/scientific_raw/provenance/recipe_adjustments.py`: validación propia de
  ajustes de carta y evidencia antes de la carga; prueba sintética en
  `tests/unit/test_recipe_adjustments.py`. No añade dependencias.
