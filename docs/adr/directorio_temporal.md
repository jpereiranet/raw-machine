# Directorio temporal para trabajos de revelado

El servicio de revelado admite `scratch_directory` opcional. Si se proporciona,
Malvar guarda allí su memmap; si se omite conserva el comportamiento anterior.
GUI y MCP reservan un directorio único por trabajo dentro de una captura y no
eliminan esa captura mientras haya trabajos activos. La configuración se guarda
por usuario y no forma parte de la receta científica. El contenido original no
se mueve ni se elimina. El uso del directorio no garantiza un límite de RAM.

En el arranque de GUI y al crear un trabajo se recuperan únicamente directorios
marcados de sesiones abandonadas. Un bloqueo entre procesos protege sesiones
activas y un bloqueo del espacio de nombres serializa creación y recuperación.
Los arrays de la preview rápida (RGB para pantalla, RGB lineal y XYZ cuando
está disponible) se almacenan en archivos NPY mapeados de solo lectura. Las
referencias y vistas mantienen vivos los mapas y su reserva temporal; se
eliminan cuando el último consumidor los libera. GUI y MCP usan la misma ruta.
La generación inicial, el RAW decodificado y las operaciones del visor siguen
requiriendo memoria; no se garantiza un límite global ni un pico menor.
En Windows, los arrays de 8 MiB o más se copian con varios hilos sobre el archivo
NPY mapeado; NTFS reserva el archivo completo al crearlo, de modo que un disco
lleno se sigue notificando como error. En otros sistemas, y para arrays menores,
se usa `np.save`.
Una preview visible no impide cambiar el directorio; el anterior se conserva
hasta que se liberen sus mapas. Trabajos en ejecución sí bloquean el cambio.

Verificación realizada: pruebas aisladas con Python 3.12.9 en Windows 10.0.26200,
AMD64 Family 25 Model 68; se comprobó la persistencia, la limpieza diferida, la
protección de carpetas sin marca y la recuperación tras terminar un proceso hijo,
incluida la conservación de una sesión activa. Los cambios Python compilaron.
Con el entorno Conda `raw-machine`, Python 3.11.18 y las dependencias del proyecto,
`python -m pytest tests/unit/test_scratch.py -q -p no:cacheprovider` pasó 7
pruebas, incluidas preferencias GUI y configuración MCP. Con `QT_QPA_PLATFORM=offscreen`
y el paquete local de ruido en `PYTHONPATH`, pasaron 13 pruebas de MCP/GUI y 55
de la GUI y revelado H07 sintético. Se utilizó un `--basetemp` aislado porque el
temporal habitual de pytest denegó acceso. No se ha validado con capturas reales
ni el uso de memmap de Malvar en sensores de 25 MP o mayores.
Una ejecución conjunta de esas pruebas terminó con 75 aprobadas.

Preview en disco: una ejecución conjunta de GUI, MCP, chart, H07 y pruebas
numéricas terminó con 91 pruebas aprobadas en Conda 3.11.18, Windows 10.0.26200
y AMD64 Family 25 Model 68. Las pruebas cubren retención de vistas, cierre de
ventana, cambio de directorio y fallo de escritura. Además, una preview rápida
de la captura Bayer real de 6034 × 4028 se comparó antes y después de guardar
con SHA-256 sobre los bytes completos de las matrices RGB de pantalla y lineal:
ambos coincidieron exactamente; la carpeta se eliminó tras liberar los mapas.
No se comprobó XYZ con ese archivo sin perfil ni se midió el pico de RAM.

Verificación adicional del ejecutor Malvar con `memmap`: Windows 10.0.26200,
AMD64 Family 25 Model 68, Python Conda 3.11.18, float32, halo de 8 y bloques
1024 × 1024. Una matriz sintética Bayer de 5000 × 5000 (25 MP) generó 25
bloques y un archivo de 300.000.000 bytes; cuatro recortes, incluidos cruces
de bloques, coincidieron con Malvar sin bloques con `rtol=0`, `atol=1e-6`.
Un NEF Bayer real de 6034 × 4028 (24.304.952 píxeles visibles) produjo 24
bloques y un archivo de 291.659.424 bytes; cuatro recortes seleccionados
coincidieron bajo la misma tolerancia. Se leyó la captura original sin copiarla
al repositorio; el ejecutor se invocó explícitamente porque esa captura está
por debajo del umbral automático de 25 MP. Esto no demuestra activación
automática en el revelado completo para un RAW real mayor ni valida calidad
física. `tests/numerical/test_tiled_execution_h11.py` y `tests/unit/test_scratch.py`
aprobaron 14 pruebas conjuntamente, incluidos datos sintéticos variables y
equivalencia de bordes con el archivo mapeado.
