# ADR-006: curva tonal de carta experimental

Estado: aceptado para uso experimental explícito; no acredita precisión física.

Una curva calculada para la imagen actual se aplica a XYZ relativo D50 mediante `XYZ * T(Y)/Y`. Dentro de los nodos se interpola con PCHIP monótono; no se añaden nodos de ajuste. Fuera del intervalo se utiliza proporcionalmente la ganancia del extremo más cercano. Para Y cero o negativa se usa la ganancia del extremo inferior sin dividir por Y. No se recorta señal. Esta extrapolación es una política declarada de revelado, no una medición ni una predicción de respuesta del sensor. La escala de exposición separada no se combina automáticamente; la curva sustituye a la ganancia de ajuste tonal.

Se requiere selección explícita, perfil, nodos válidos y modo experimental en exportación; los nodos y la política se incluyen en el hash y el informe. El ajuste calculado desde superpixel y bajo la hipótesis RAW lineal queda `unverified` frente al demosaicing final. Modificar imagen, ROI, perfil o WB invalida candidatos dependientes. Validación con escenas y cartas independientes continúa pendiente.
