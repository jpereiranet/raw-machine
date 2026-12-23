# Third-Party Notices

Este archivo registra las dependencias externas y sus licencias conforme a `docs/policies/software_license_policy.md`.

| Dependencia / Origen | Licencia | Uso en el proyecto | Notas |
|---|---|---|---|
| `numpy` | BSD-3-Clause | Procesamiento matricial de referencia | Núcleo |
| `scipy` | BSD-3-Clause | Operaciones científicas | Núcleo |
| `rawpy` | MIT | Adaptador de decodificación RAW | Enlace con LibRaw |
| `LibRaw` | LGPL-2.1 / CDDL-1.0 | Decodificación RAW subyacente (sin paquetes GPL) | Verificar distribución binaria |
| `colour-science` | BSD-3-Clause | Colorimetría de referencia | Núcleo |
| `colour-demosaicing` | BSD-3-Clause | Demosaicing Bilinear, MHC, Menon (H04) | Núcleo |
| `pydantic` | MIT | Contratos de datos y metadatos | Núcleo |
| `jsonschema` | MIT | Validación de contratos JSON | Núcleo |
| `tifffile` | BSD-3-Clause | Exportación TIFF / BigTIFF | Núcleo |
| `pyyaml` | MIT | Lectura del inventario científico YAML | Núcleo |
| `cupy-cuda12x` 14.0.1 | MIT | Backend GPU opcional | Extra `gpu`; no se redistribuye con el proyecto |
| `nvidia-cuda-nvrtc-cu12`, `nvidia-cuda-runtime-cu12` 12.1.105 | NVIDIA CUDA Toolkit EULA (propietaria) | Compilación y ejecución de kernels | Extra `gpu`; revisar la EULA antes de distribuirlos en un instalador |
| `cuda-pathfinder` | Apache-2.0 | Localización de librerías CUDA (dependencia de CuPy) | Extra `gpu` |
