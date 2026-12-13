# Lectura y auditoría de metadatos de captura

- `src/scientific_raw/decoders/capture_metadata.py`: implementación propia que
  usa las APIs de rawpy/LibRaw y tifffile, dependencias ya declaradas.
- `src/scientific_raw/calibration/capture_audit.py`: comparación propia de
  condiciones de captura, sin aplicar correcciones.
- `tests/unit/test_capture_metadata_audit.py`: datos y dobles sintéticos propios.
- Referencia funcional: camera-calibrations, proyecto con licencia pendiente;
  no se ha copiado código. No se ha añadido ninguna dependencia.
- Verificación real y pruebas automatizadas: pendientes de ejecutar en el
  entorno Conda `raw-machine`, no localizado en este equipo.
