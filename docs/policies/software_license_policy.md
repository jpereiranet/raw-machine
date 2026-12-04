# Política de licencias y procedencia de software

ID: SR-POL-LIC | v0.1.0 | Propuesta de ingeniería para distribución propietaria comercial; no es dictamen jurídico. Antes de publicar instalador se exige auditoría de la compilación real, dependencias transitivas y jurisdicción.

LIC-001: registro por paquete/archivo: nombre, origen, commit o versión, hash, SPDX, avisos, modificaciones, dependencias, modalidad de enlace y condiciones de redistribución, estado de auditoría. Publicación de un artículo no concede automáticamente derechos de código, dataset o pesos. La disponibilidad pública en GitHub no equivale a licencia. No distribuir materiales de investigación privados o NC sin permiso.

| Origen | Política inicial |
|---|---|
| rawpy MIT | Integración; mantener copyright y licencia, auditar LibRaw incluido y binarios |
| LibRaw LGPL-2.1 / CDDL-1.0 | Seleccionar y cumplir vía aplicable; preferir enlace dinámico sustituible bajo LGPL, verificar empaquetado y obligaciones de código fuente/reenlace |
| Colour Demosaicing BSD-3-Clause | Integración con avisos y versión fijada |
| IPOL RI/MLRI/ARI BSD-2-Clause | Integrar código licenciado auditado, separar licencia del artículo |
| DCB original BSD-like 3-clause | Auditar archivos y dependencias; no asumir que todo el módulo de LibRaw es BSD |
| DLMMSE, AHD | Implementación independiente documentada desde publicaciones, verificar derechos/patentes |
| AMaZE/RCD y código GPL/AGPL | Comparación externa según condiciones; no incorporar ni traducir como supuesto código propietario |
| NC, research-only o sin licencia | No integrar/distribuir comercialmente sin permiso escrito |

LIC-002: la GPL permite actividad comercial; la restricción anterior es una decisión del proyecto para preservar el modelo propietario, no una prohibición general de vender. Separar herramientas externas usadas para benchmark de componentes distribuidos; revisar integración específica, no asumir que subprocess resuelve todo. MIT y BSD no eximen avisos de copyright. LGPL/CDDL tienen condiciones propias; registrar binarios y cambios, conservar textos y disponibilidad del código correspondiente según licencia y mecanismo de distribución. Auditar también runtime GPU, plugins, Qt/PySide6 y codecs antes de empaquetar.

LIC-003: en implementación independiente elaborar especificación matemática de fuente publicada, pseudocódigo propio y tests; registrar qué material se consultó y evitar suministrar al agente código incompatible para traducción. No afirmar clean-room formal sin separación y registros adecuados; comprobar posibles patentes vigentes y condiciones de datos. Si se incorporan componentes externos, mantener avisos de terceros y licencia junto al instalador.

LIC-004: CI inventaría dependencias y verifica listas de licencias; todo `unknown` bloquea distribución de componente, no investigación interna lícita. Antes de H15, revisión jurídica del binario completo y prueba de cumplimiento. Referencias verificadas: https://github.com/letmaik/rawpy/blob/main/LICENSE ; https://github.com/LibRaw/LibRaw/blob/master/COPYRIGHT ; https://github.com/LibRaw/LibRaw ; https://github.com/colour-science/colour-demosaicing/blob/develop/LICENSE ; https://www.ipol.im/pub/art/2021/358/ . Las licencias de upstream deben contrastarse con el commit realmente usado.
