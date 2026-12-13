# Preview de alta fidelidad

HFP reutiliza el servicio de revelado científico con un TIFF float temporal y
conserva en scratch un mapa uint8 para pantalla. Los parámetros se toman al
inicio; los cambios posteriores marcan el resultado obsoleto. La salida de
pantalla supone sRGB y se limita a su gamut; el ICC del monitor no se consulta.
No se garantiza coincidencia con JPEG o TIFF entero, ni se implementan cancelación
o límite global de memoria. El EV solo de preview y parámetros que el exportador
no consume no se aplican. Se conserva la separación de mediciones y RAW.

Validación: Windows 10.0.26200, AMD64 Family 25 Model 68, entorno Conda Python
3.11.18, Qt offscreen. `python -m pytest tests/unit/test_hfp.py
tests/numerical/test_display_color.py tests/unit/test_mcp_server_and_gui.py
tests/unit/test_scratch.py -q` con caché desactivada y temporal aislado: 29
pruebas aprobadas. La conversión de color se compara con las transformaciones
existentes a tolerancia absoluta 1e-12; la integración de revelado utiliza una
captura sintética. No se ha comprobado fidelidad física ni HFP con RAW real y
perfil de la misma captura. El ICC de monitor permanece sin verificar.
