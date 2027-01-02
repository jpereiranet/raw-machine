<?xml version='1.0' encoding='utf-8'?>
<TS version="2.1" language="es">
  <context>
    <name>AgentTexts</name>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="121" />
      <source>Deviation explained by exposure ({ev:+.2f} EV): a scalar gain is enough; no non-linear curve needed.</source>
      <comment>advice.tone_exposure_only</comment>
      <translation>Desviación explicada por exposición ({ev:+.2f} EV): ganancia escalar suficiente; curva no lineal innecesaria.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="95" />
      <source>Negligible tone deviation (RMSE Y &lt; 0.01): the response already practically matches the reference.</source>
      <comment>advice.tone_negligible</comment>
      <translation>Desviación tonal despreciable (RMSE Y &lt; 0.01): la respuesta ya coincide prácticamente con la referencia.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="129" />
      <source>Noticeable tone difference after exposure (RMSE={rmse:.4g}): PCHIP curve available as an experimental adjustment.</source>
      <comment>advice.tone_nonlinear</comment>
      <translation>Diferencia tonal apreciable tras exposición (RMSE={rmse:.4g}): curva PCHIP disponible como ajuste experimental.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="56" />
      <source>Not recommended: the curve worsens the global ΔE00 ({before:.2f} → {after:.2f} over {count} patches).</source>
      <comment>advice.tone_worse_curve</comment>
      <translation>No recomendado: la curva empeora el ΔE00 global ({before:.2f} → {after:.2f} en {count} parches).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="66" />
      <source>Not recommended: the scalar gain worsens the global ΔE00 ({before:.2f} → {after:.2f} over {count} patches).</source>
      <comment>advice.tone_worse_gain</comment>
      <translation>No recomendado: la ganancia escalar empeora el ΔE00 global ({before:.2f} → {after:.2f} en {count} parches).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="109" />
      <source>Slight deviation (0.5 ≤ RMS ΔC*ab &lt; 1.5): optional fine correction.</source>
      <comment>advice.wb_mild</comment>
      <translation>Desviación leve (0.5 ≤ RMS ΔC*ab &lt; 1.5): corrección fina opcional.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="102" />
      <source>Negligible deviation (RMS ΔC*ab &lt; 0.5): the current balance is already practically neutral.</source>
      <comment>advice.wb_negligible</comment>
      <translation>Desviación despreciable (RMS ΔC*ab &lt; 0.5): el balance actual ya es prácticamente neutro.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="115" />
      <source>Noticeable deviation (RMS ΔC*ab ≥ 1.5): WB calibration recommended.</source>
      <comment>advice.wb_significant</comment>
      <translation>Desviación apreciable (RMS ΔC*ab ≥ 1.5): calibración WB recomendada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="85" />
      <source>Not recommended: minimal mean improvement against a rise of the maximum ΔE00 (max. {before:.2f} → {after:.2f} over {count} patches).</source>
      <comment>advice.wb_worse_max</comment>
      <translation>No recomendado: mejora media mínima frente a subida del ΔE00 máximo (máx. {before:.2f} → {after:.2f} en {count} parches).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="76" />
      <source>Not recommended: the WB adjustment worsens the global mean ΔE00 ({before:.2f} → {after:.2f} over {count} patches).</source>
      <comment>advice.wb_worse_mean</comment>
      <translation>No recomendado: el ajuste WB empeora el ΔE00 medio global ({before:.2f} → {after:.2f} en {count} parches).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="21" />
      <source>Auditing capture</source>
      <comment>agent.task_audit_capture</comment>
      <translation>Auditando captura</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="27" />
      <source>Evaluating chart noise</source>
      <comment>agent.task_chart_noise</comment>
      <translation>Evaluando ruido de carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="29" />
      <source>Analyzing detail</source>
      <comment>agent.task_detail</comment>
      <translation>Analizando detalle</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="33" />
      <source>Exporting image</source>
      <comment>agent.task_export</comment>
      <translation>Exportando imagen</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="19" />
      <source>Inspecting RAW</source>
      <comment>agent.task_inspect_raw</comment>
      <translation>Inspeccionando RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="31" />
      <source>Analyzing LCA</source>
      <comment>agent.task_lca</comment>
      <translation>Analizando LCA</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="25" />
      <source>Measuring point</source>
      <comment>agent.task_measure_point</comment>
      <translation>Midiendo punto</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="23" />
      <source>Validating calibration</source>
      <comment>agent.task_validate_cal</comment>
      <translation>Validando calibración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="46" />
      <source>Automatic CAL: {error}</source>
      <comment>agent.warn_auto_cal</comment>
      <translation>CAL automático: {error}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_texts.py" line="38" />
      <source>White balance changed to 'camera': the chosen source has no neutral of its own.</source>
      <comment>agent.warn_wb_reset_to_camera</comment>
      <translation>Balance de blancos cambiado a «camera»: el origen elegido no tiene neutral propio.</translation>
    </message>
  </context>
  <context>
    <name>AgentUiHighlighter</name>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="985" />
      <source>Auto-detect</source>
      <comment>highlighter.chart.auto_button</comment>
      <translation>Detectar auto</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="1001" />
      <source>Select CGATS</source>
      <comment>highlighter.chart.cgats_button</comment>
      <translation>Seleccionar CGATS</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="961" />
      <source>Chart selector</source>
      <comment>highlighter.chart.chart_combo</comment>
      <translation>Selector de carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="953" />
      <source>High-Fidelity Preview</source>
      <comment>highlighter.chart.hfp_button</comment>
      <translation>High-Fidelity Preview</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="993" />
      <source>Measure CFA</source>
      <comment>highlighter.chart.measure_button</comment>
      <translation>Medir CFA</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="977" />
      <source>Chart orientation</source>
      <comment>highlighter.chart.orientation_combo</comment>
      <translation>Orientación de la carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="969" />
      <source>Place chart</source>
      <comment>highlighter.chart.place_button</comment>
      <translation>Situar carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="1009" />
      <source>Use CAL</source>
      <comment>highlighter.chart.reset_button</comment>
      <translation>Usar CAL</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="1017" />
      <source>Show or hide chart</source>
      <comment>highlighter.chart.visibility_button</comment>
      <translation>Mostrar u ocultar carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="525" />
      <source>Apply BaselineExposure</source>
      <comment>highlighter.color_wb.baseline_check</comment>
      <translation>Aplicar BaselineExposure</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="535" />
      <source>Estimate/Apply WB</source>
      <comment>highlighter.color_wb.fine_tuning_btn</comment>
      <translation>Estimar/Aplicar WB</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="509" />
      <source>Apply HueSatMap</source>
      <comment>highlighter.color_wb.hsm_check</comment>
      <translation>Aplicar HueSatMap</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="517" />
      <source>Apply LookTable</source>
      <comment>highlighter.color_wb.look_check</comment>
      <translation>Aplicar LookTable</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="543" />
      <source>Reset WB</source>
      <comment>highlighter.color_wb.reset_btn</comment>
      <translation>Restablecer WB</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="501" />
      <source>WB source</source>
      <comment>highlighter.color_wb.wb_combo</comment>
      <translation>Origen WB</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="591" />
      <source>Demosaicing algorithm</source>
      <comment>highlighter.demosaicing.algo_combo</comment>
      <translation>Algoritmo de demosaicing</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="915" />
      <source>Analyze detail</source>
      <comment>highlighter.detail.analyze_btn</comment>
      <translation>Analizar detalle</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="923" />
      <source>Cancel detail analysis</source>
      <comment>highlighter.detail.cancel_btn</comment>
      <translation>Cancelar análisis de detalle</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="931" />
      <source>Export detail analysis</source>
      <comment>highlighter.detail.export_btn</comment>
      <translation>Exportar análisis de detalle</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="907" />
      <source>Detail map</source>
      <comment>highlighter.detail.map_combo</comment>
      <translation>Mapa de detalle</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="891" />
      <source>Detail analysis stage</source>
      <comment>highlighter.detail.stage_combo</comment>
      <translation>Etapa del análisis de detalle</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="899" />
      <source>Detail window size</source>
      <comment>highlighter.detail.window_combo</comment>
      <translation>Tamaño de ventana de detalle</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="837" />
      <source>Batch process</source>
      <comment>highlighter.export.batch_btn</comment>
      <translation>Procesamiento por lotes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="805" />
      <source>Color space</source>
      <comment>highlighter.export.cs_combo</comment>
      <translation>Espacio de color</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="813" />
      <source>Bit depth</source>
      <comment>highlighter.export.encoding_combo</comment>
      <translation>Profundidad de bit</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="829" />
      <source>Develop and export</source>
      <comment>highlighter.export.export_btn</comment>
      <translation>Revelar y exportar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="797" />
      <source>Output format</source>
      <comment>highlighter.export.format_combo</comment>
      <translation>Formato de salida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="821" />
      <source>JPEG quality</source>
      <comment>highlighter.export.quality_spin</comment>
      <translation>Calidad JPEG</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="759" />
      <source>Crop aspect ratio</source>
      <comment>highlighter.framing.aspect_combo</comment>
      <translation>Proporción del recorte</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="751" />
      <source>Edit crop</source>
      <comment>highlighter.framing.edit_crop</comment>
      <translation>Editar recorte</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="775" />
      <source>Remove crop</source>
      <comment>highlighter.framing.remove_crop</comment>
      <translation>Quitar recorte</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="735" />
      <source>Rotate left</source>
      <comment>highlighter.framing.rotate_left</comment>
      <translation>Girar a la izquierda</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="743" />
      <source>Rotate right</source>
      <comment>highlighter.framing.rotate_right</comment>
      <translation>Girar a la derecha</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="767" />
      <source>Swap crop width and height</source>
      <comment>highlighter.framing.swap</comment>
      <translation>Intercambiar ancho y alto del recorte</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="466" />
      <source>Offline camera data</source>
      <comment>highlighter.input.catalog_offline</comment>
      <translation>Datos de cámara sin red</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="474" />
      <source>Camera data status</source>
      <comment>highlighter.input.catalog_status</comment>
      <translation>Estado de los datos de cámara</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="458" />
      <source>Update camera data</source>
      <comment>highlighter.input.catalog_update</comment>
      <translation>Actualizar datos de cámara</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="493" />
      <source>Color source</source>
      <comment>highlighter.input.color_source_combo</comment>
      <translation>Origen del color</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="442" />
      <source>Load DCP profile</source>
      <comment>highlighter.input.dcp_btn</comment>
      <translation>Cargar perfil DCP</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="434" />
      <source>DCP profile path</source>
      <comment>highlighter.input.dcp_edit</comment>
      <translation>Ruta del perfil DCP</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="482" />
      <source>Calibration summary</source>
      <comment>highlighter.input.info_label</comment>
      <translation>Resumen de calibración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="426" />
      <source>Load CAL manifest</source>
      <comment>highlighter.input.manifest_btn</comment>
      <translation>Cargar manifiesto CAL</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="418" />
      <source>CAL manifest path</source>
      <comment>highlighter.input.manifest_edit</comment>
      <translation>Ruta del manifiesto CAL</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="450" />
      <source>Execution mode</source>
      <comment>highlighter.input.mode_combo</comment>
      <translation>Modo de ejecución</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="410" />
      <source>Load RAW</source>
      <comment>highlighter.input.raw_btn</comment>
      <translation>Cargar RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="402" />
      <source>RAW path</source>
      <comment>highlighter.input.raw_edit</comment>
      <translation>Ruta del RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="653" />
      <source>Noise radius</source>
      <comment>highlighter.noise.denoise_radius</comment>
      <translation>Radio de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="661" />
      <source>Noise strength</source>
      <comment>highlighter.noise.denoise_strength</comment>
      <translation>Fuerza de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="709" />
      <source>Evaluate noise</source>
      <comment>highlighter.noise.evaluate_button</comment>
      <translation>Evaluar ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="685" />
      <source>Noise patch size</source>
      <comment>highlighter.noise.patch_size</comment>
      <translation>Tamaño de bloque de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="677" />
      <source>Noise selectivity</source>
      <comment>highlighter.noise.selectivity</comment>
      <translation>Selectividad de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="716" />
      <source>Sigma B</source>
      <comment>highlighter.noise.sigma_b</comment>
      <translation>Sigma B</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="714" />
      <source>Sigma G1</source>
      <comment>highlighter.noise.sigma_g1</comment>
      <translation>Sigma G1</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="715" />
      <source>Sigma G2</source>
      <comment>highlighter.noise.sigma_g2</comment>
      <translation>Sigma G2</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="713" />
      <source>Sigma R</source>
      <comment>highlighter.noise.sigma_r</comment>
      <translation>Sigma R</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="701" />
      <source>Maximum signal</source>
      <comment>highlighter.noise.signal_max</comment>
      <translation>Señal máxima</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="693" />
      <source>Minimum signal</source>
      <comment>highlighter.noise.signal_min</comment>
      <translation>Señal mínima</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="669" />
      <source>Noise source</source>
      <comment>highlighter.noise.source</comment>
      <translation>Origen de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="610" />
      <source>Estimate or apply aberration</source>
      <comment>highlighter.optics.aberration_apply</comment>
      <translation>Estimar o aplicar la aberración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="618" />
      <source>Apply distortion</source>
      <comment>highlighter.optics.distortion_apply</comment>
      <translation>Aplicar la distorsión</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="642" />
      <source>Distortion source</source>
      <comment>highlighter.optics.distortion_source</comment>
      <translation>Origen de la distorsión</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="626" />
      <source>Analyze LCA values</source>
      <comment>highlighter.optics.lca_analyze</comment>
      <translation>Analizar valores de LCA</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="602" />
      <source>Chromatic aberration</source>
      <comment>highlighter.optics.lca_mode</comment>
      <translation>Aberración cromática</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="634" />
      <source>Copy lens from the .cal</source>
      <comment>highlighter.optics.manual_copy_cal</comment>
      <translation>Copiar la lente del .cal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="786" />
      <source>Numeric precision</source>
      <comment>highlighter.precision.precision_combo</comment>
      <translation>Precisión numérica</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="358" />
      <source>[AI Agent]</source>
      <comment>highlighter.prefix_ai_agent</comment>
      <translation>[Agente IA]</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="848" />
      <source>Sharpening amount</source>
      <comment>highlighter.sharpen.amount</comment>
      <translation>Intensidad del enfoque</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="872" />
      <source>Sharpening halo limit</source>
      <comment>highlighter.sharpen.halo_limit</comment>
      <translation>Límite de halos del enfoque</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="880" />
      <source>Sharpness loupe</source>
      <comment>highlighter.sharpen.loupe_button</comment>
      <translation>Lupa de enfoque</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="864" />
      <source>Sharpening noise threshold</source>
      <comment>highlighter.sharpen.noise_threshold</comment>
      <translation>Umbral de ruido del enfoque</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="856" />
      <source>Sharpening radius</source>
      <comment>highlighter.sharpen.radius</comment>
      <translation>Radio del enfoque</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="228" />
      <source>Running {tool_name}</source>
      <comment>highlighter.status_running_tool</comment>
      <translation>Ejecutando {tool_name}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="942" />
      <source>Cancel running task</source>
      <comment>highlighter.task.cancel</comment>
      <translation>Cancelar la tarea en curso</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="554" />
      <source>Exposure (EV)</source>
      <comment>highlighter.tone.ev_spin</comment>
      <translation>Exposición (EV)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="572" />
      <source>Estimate/Apply Tone</source>
      <comment>highlighter.tone.fine_tuning_btn</comment>
      <translation>Estimar/Aplicar Tonal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="580" />
      <source>Reset Tone</source>
      <comment>highlighter.tone.reset_btn</comment>
      <translation>Restablecer Tonal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/agent_highlighter.py" line="562" />
      <source>Tone source</source>
      <comment>highlighter.tone.tone_source_combo</comment>
      <translation>Origen tonal</translation>
    </message>
  </context>
  <context>
    <name>AnalysisTabs</name>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="149" />
      <source>Explanation &amp; diagnostics</source>
      <comment>analysis.common.detail_title</comment>
      <translation>Explicación y diagnóstico</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="577" />
      <source>Patch</source>
      <comment>analysis.delta_e.axis.x</comment>
      <translation>Parche</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="576" />
      <source>ΔE00</source>
      <comment>analysis.delta_e.axis.y</comment>
      <translation>ΔE00</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="553" />
      <source>Max ΔE00</source>
      <comment>analysis.delta_e.card.max</comment>
      <translation>ΔE00 máximo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="552" />
      <source>Mean ΔE00</source>
      <comment>analysis.delta_e.card.mean</comment>
      <translation>ΔE00 medio</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="554" />
      <source>Min ΔE00</source>
      <comment>analysis.delta_e.card.min</comment>
      <translation>ΔE00 mínimo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="555" />
      <source>Matched patches</source>
      <comment>analysis.delta_e.card.patches</comment>
      <translation>Parches asociados</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="614" />
      <source>Plot pending; place the chart and click Measure CFA.</source>
      <comment>analysis.delta_e.detail.empty</comment>
      <translation>Gráfico pendiente; sitúe la carta y pulse Medir CFA.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="744" />
      <source>Reference: {status}.
Guidance scale (CIE ΔE00): &lt; 1.0 barely perceptible difference; 1.0–2.0 slight deviation; &gt; 2.0 noticeable chromatic difference.
Provisional measurement on superpixel preview; bar colors approximated in display sRGB.</source>
      <comment>analysis.delta_e.detail.measured</comment>
      <translation>Referencia: {status}.
Escala orientativa (CIE ΔE00): &lt; 1,0 diferencia apenas perceptible; 1,0–2,0 desviación leve; &gt; 2,0 diferencia cromática apreciable.
Medición provisional sobre preview superpixel; colores de barras aproximados en sRGB de pantalla.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="641" />
      <source>No valid ΔE00 pairs ({status}). Load a compatible profile and a D50/2° Lab reference.</source>
      <comment>analysis.delta_e.detail.no_pairs</comment>
      <translation>Sin pares ΔE00 válidos ({status}). Cargue un perfil compatible y una referencia Lab D50/2°.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="698" />
      <source>After (hatched)</source>
      <comment>analysis.delta_e.legend.after</comment>
      <translation>Después (rayado)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="694" />
      <source>Before (solid color)</source>
      <comment>analysis.delta_e.legend.before</comment>
      <translation>Antes (color sólido)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="550" />
      <source>ΔE00 error per patch</source>
      <comment>analysis.delta_e.plot_title</comment>
      <translation>Error ΔE00 por parche</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="701" />
      <source>Provisional ΔE00 — Before → After</source>
      <comment>analysis.delta_e.state.before_after</comment>
      <translation>ΔE00 provisional — Antes → Después</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="727" />
      <source>Provisional ΔE00 — current measurement</source>
      <comment>analysis.delta_e.state.current</comment>
      <translation>ΔE00 provisional — medición actual</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="601" />
      <source>ΔE00 — unmeasured</source>
      <comment>analysis.delta_e.state.empty</comment>
      <translation>ΔE00 — sin medición</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="367" />
      <source>Edge index</source>
      <comment>analysis.lca.axis.x</comment>
      <translation>Índice de borde</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="364" />
      <source>Projected shift</source>
      <comment>analysis.lca.axis.y</comment>
      <translation>Desplazamiento proyectado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="351" />
      <source>B RMS before → after</source>
      <comment>analysis.lca.card.b_rms</comment>
      <translation>B RMS antes → después</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="349" />
      <source>Accepted edges</source>
      <comment>analysis.lca.card.edges</comment>
      <translation>Bordes aceptados</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="440" />
      <source>Found, not applied</source>
      <comment>analysis.lca.card.found_not_applied</comment>
      <translation>Encontrada, sin aplicar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="350" />
      <source>R RMS before → after</source>
      <comment>analysis.lca.card.r_rms</comment>
      <translation>R RMS antes → después</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="348" />
      <source>Status</source>
      <comment>analysis.lca.card.status</comment>
      <translation>Estado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="492" />
      <source>Projected shifts along the normals of accepted edges. RMS uses only verified regions; it is not an independent physical validation. Preview uses float32; export recomputes the fit.</source>
      <comment>analysis.lca.detail.base</comment>
      <translation>Desplazamientos proyectados sobre las normales de bordes aceptados. El RMS usa solo las regiones verificadas; no es una validación física independiente. La vista previa utiliza float32; la exportación vuelve a calcular el ajuste.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="536" />
      <source>Correction at the farthest corner: red {red} px, blue {blue} px.</source>
      <comment>analysis.lca.detail.corner_shift</comment>
      <translation>Corrección en la esquina más alejada: rojo {red} px, azul {blue} px.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="394" />
      <source>Choose Automatic or Manual as the aberration source in Optics to analyze the edges of this image.</source>
      <comment>analysis.lca.detail.empty</comment>
      <translation>Elija Automática o Manual como origen de la aberración en Óptica para analizar los bordes de esta imagen.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="506" />
      <source>Insufficient coverage to fit the full field; no correction applied. Edges: {count} (minimum {minimum}); sectors: {sectors} of 8 (minimum 4); max radius: {radius} (coverage reference 0.65); max radial sensitivity: {leverage} (minimum 0.12). Radius is normalized to the farthest corner. Many edges clustered in one area do not guarantee spatial coverage; a central chart may be insufficient. Sensitivity also depends on edge orientation.</source>
      <comment>analysis.lca.detail.insufficient_coverage</comment>
      <translation>Cobertura insuficiente para ajustar el campo completo; no se ha aplicado corrección. Bordes: {count} (mínimo {minimum}); sectores: {sectors} de 8 (mínimo 4); radio máximo: {radius} (referencia de cobertura 0.65); sensibilidad radial máxima: {leverage} (mínimo 0.12). El radio se normaliza a la esquina más alejada. Muchos bordes concentrados en una zona no garantizan cobertura espacial; una carta central puede ser insuficiente. La sensibilidad depende también de la orientación de los bordes.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="526" />
      <source>Limited radial coverage (max radius {radius}, reference 0.65). The linear fit is extrapolated outside measured zones; the result only has local evidence and does not guarantee corner accuracy.</source>
      <comment>analysis.lca.detail.low_radial_coverage</comment>
      <translation>Cobertura radial limitada (radio máximo {radius}, referencia 0.65). El ajuste lineal se extrapola fuera de las zonas medidas; el resultado solo tiene evidencia local, no garantiza precisión en las esquinas.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="414" />
      <source>Press Analyze values in Optics to measure the edges before and after them.</source>
      <comment>analysis.lca.detail.not_analyzed</comment>
      <translation>Pulse Analizar valores en Óptica para medir los bordes antes y después de aplicarlos.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="449" />
      <source>{channel} after</source>
      <comment>analysis.lca.legend.after</comment>
      <translation>{channel} después</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="448" />
      <source>{channel} before</source>
      <comment>analysis.lca.legend.before</comment>
      <translation>{channel} antes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="346" />
      <source>LCA: projected shift</source>
      <comment>analysis.lca.plot_title</comment>
      <translation>LCA: desplazamiento proyectado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="430" />
      <source>LCA — analysis only: optics corrections are off</source>
      <comment>analysis.lca.state.analysis_only</comment>
      <translation>LCA — solo análisis: las correcciones ópticas están desactivadas</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="384" />
      <source>LCA — no analysis</source>
      <comment>analysis.lca.state.empty</comment>
      <translation>LCA — sin análisis</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="426" />
      <source>LCA — applied to preview and export</source>
      <comment>analysis.lca.state.in_image</comment>
      <translation>LCA — aplicada a la vista previa y a la exportación</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="436" />
      <source>LCA — no correction</source>
      <comment>analysis.lca.state.no_correction</comment>
      <translation>LCA — sin corrección</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="411" />
      <source>LCA — manual values not analyzed</source>
      <comment>analysis.lca.state.not_analyzed</comment>
      <translation>LCA — valores manuales sin analizar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="424" />
      <source>LCA — preview diagnostics</source>
      <comment>analysis.lca.state.ready</comment>
      <translation>LCA — diagnóstico de previsualización</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="185" />
      <source>Normalized CFA signal</source>
      <comment>analysis.noise.axis.x</comment>
      <translation>Señal CFA normalizada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="186" />
      <source>Spatial variance</source>
      <comment>analysis.noise.axis.y</comment>
      <translation>Varianza espacial</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="170" />
      <source>Δ SNR</source>
      <comment>analysis.noise.card.delta_snr</comment>
      <translation>Δ SNR</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="169" />
      <source>Patches</source>
      <comment>analysis.noise.card.patches</comment>
      <translation>Parches</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="171" />
      <source>Source</source>
      <comment>analysis.noise.card.source</comment>
      <translation>Origen</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="168" />
      <source>Status</source>
      <comment>analysis.noise.card.status</comment>
      <translation>Estado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="197" />
      <source>Δ SNR dB</source>
      <comment>analysis.noise.col.delta_snr</comment>
      <translation>Δ SNR dB</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="193" />
      <source>Mean after</source>
      <comment>analysis.noise.col.mean_after</comment>
      <translation>Media después</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="192" />
      <source>Mean before</source>
      <comment>analysis.noise.col.mean_before</comment>
      <translation>Media antes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="194" />
      <source>Δ mean</source>
      <comment>analysis.noise.col.mean_delta</comment>
      <translation>Δ media</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="191" />
      <source>N</source>
      <comment>analysis.noise.col.n</comment>
      <translation>N</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="189" />
      <source>Patch</source>
      <comment>analysis.noise.col.patch</comment>
      <translation>Parche</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="190" />
      <source>Phase</source>
      <comment>analysis.noise.col.phase</comment>
      <translation>Fase</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="196" />
      <source>σ after</source>
      <comment>analysis.noise.col.sigma_after</comment>
      <translation>σ después</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="195" />
      <source>σ before</source>
      <comment>analysis.noise.col.sigma_before</comment>
      <translation>σ antes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="218" />
      <source>Place a chart and click Measure CFA.</source>
      <comment>analysis.noise.detail.empty</comment>
      <translation>Sitúe una carta y pulse Medir CFA.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="331" />
      <source>Same CFA masks on neutral patches. Spatial dispersion; does not measure temporal noise or texture preservation.</source>
      <comment>analysis.noise.detail.measured</comment>
      <translation>Mismas máscaras CFA en parches neutrales. Dispersión espacial; no mide ruido temporal ni preservación de textura.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="243" />
      <source>{phase} after</source>
      <comment>analysis.noise.legend.after</comment>
      <translation>{phase} después</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="242" />
      <source>{phase} before</source>
      <comment>analysis.noise.legend.before</comment>
      <translation>{phase} antes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="244" />
      <source>Model {phase}</source>
      <comment>analysis.noise.legend.model</comment>
      <translation>Modelo {phase}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="166" />
      <source>Noise: variance vs signal</source>
      <comment>analysis.noise.plot_title</comment>
      <translation>Ruido: varianza frente a señal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="329" />
      <source>Camera database profile</source>
      <comment>analysis.noise.source.database</comment>
      <translation>Perfil de base de datos</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="326" />
      <source>not applied</source>
      <comment>analysis.noise.source.none</comment>
      <translation>sin aplicar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="214" />
      <source>Noise — unmeasured</source>
      <comment>analysis.noise.state.empty</comment>
      <translation>Ruido — sin medición</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="314" />
      <source>Noise — {status}</source>
      <comment>analysis.noise.state.value</comment>
      <translation>Ruido — {status}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="280" />
      <source>Baseline measurement</source>
      <comment>analysis.noise.status.base</comment>
      <translation>Medición base</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="278" />
      <source>Local trial</source>
      <comment>analysis.noise.status.usable</comment>
      <translation>Ensayo local</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="791" />
      <source>Reference relative Y</source>
      <comment>analysis.oecf.axis.x</comment>
      <translation>Y relativa de referencia</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="793" />
      <source>Measured Y / reference white</source>
      <comment>analysis.oecf.axis.y</comment>
      <translation>Y medida / blanco de referencia</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="763" />
      <source>Gain / ΔEV</source>
      <comment>analysis.oecf.card.gain</comment>
      <translation>Ganancia / ΔEV</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="766" />
      <source>Global ΔE00</source>
      <comment>analysis.oecf.card.global_de</comment>
      <translation>ΔE00 global</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1043" />
      <source>Global ΔE00 ({count} p.)</source>
      <comment>analysis.oecf.card.global_de_count</comment>
      <translation>ΔE00 global ({count} p.)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1037" />
      <source>Global ΔE00 ({count} p.) — NOT REC.</source>
      <comment>analysis.oecf.card.global_de_not_rec</comment>
      <translation>ΔE00 global ({count} p.) — NO REC.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="962" />
      <source>Neutral levels</source>
      <comment>analysis.oecf.card.neutral_levels</comment>
      <translation>Niveles neutrales</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="765" />
      <source>Max nonlinearity</source>
      <comment>analysis.oecf.card.nonlin</comment>
      <translation>No linealidad máx.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="764" />
      <source>RMSE Y</source>
      <comment>analysis.oecf.card.rmse</comment>
      <translation>RMSE Y</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="942" />
      <source>RMSE Y (before → actual)</source>
      <comment>analysis.oecf.card.rmse_before_after</comment>
      <translation>RMSE Y (antes → real)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1014" />
      <source>Current RMSE Y</source>
      <comment>analysis.oecf.card.rmse_current</comment>
      <translation>RMSE Y actual</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1129" />
      <source>RMSE Y (base → scalar)</source>
      <comment>analysis.oecf.card.rmse_scalar</comment>
      <translation>RMSE Y (base → escalar)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="966" />
      <source>{status}. {count}/{total} neutral patches.
Reference Y derived from L*; not measured density.</source>
      <comment>analysis.oecf.detail.applied_no_diag</comment>
      <translation>{status}. {count}/{total} parches neutrales.
Y de referencia derivada de L*; no es densidad medida.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1019" />
      <source>{status}. {count}/{total} neutral patches.
Reference Y derived from L*; not measured density.
Click «Estimate Tone» to evaluate EV gain and candidate curve.</source>
      <comment>analysis.oecf.detail.base</comment>
      <translation>{status}. {count}/{total} parches neutrales.
Y de referencia derivada de L*; no es densidad medida.
Pulse «Estimar Tonal» para evaluar ganancia EV y curva candidata.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="851" />
      <source>Plot pending; place the chart, click Measure CFA, and then Estimate Tone.</source>
      <comment>analysis.oecf.detail.empty</comment>
      <translation>Gráfico pendiente; sitúe la carta, pulse Medir CFA y luego Estimar Tonal.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="880" />
      <source>The chart does not declare a neutral sequence in the catalog.</source>
      <comment>analysis.oecf.detail.no_neutral_catalog</comment>
      <translation>La carta no declara secuencia neutral en el catálogo.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="886" />
      <source>No valid neutral scale pairs.</source>
      <comment>analysis.oecf.detail.no_neutral_pairs</comment>
      <translation>Sin pares válidos de la escala neutral.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="925" />
      <source>After (actual applied)</source>
      <comment>analysis.oecf.legend.after_applied</comment>
      <translation>Después (aplicada real)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="917" />
      <source>Before (no curve)</source>
      <comment>analysis.oecf.legend.before</comment>
      <translation>Antes (sin curva)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="994" />
      <source>Current measurement</source>
      <comment>analysis.oecf.legend.current</comment>
      <translation>Medida actual</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1089" />
      <source>Gain proposal ({ev_shift} EV)</source>
      <comment>analysis.oecf.legend.gain_proposal</comment>
      <translation>Propuesta ganancia ({ev_shift} EV)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="911" />
      <source>Ideal (y = x)</source>
      <comment>analysis.oecf.legend.ideal</comment>
      <translation>Ideal (y = x)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1102" />
      <source>PCHIP curve (nodes)</source>
      <comment>analysis.oecf.legend.pchip_nodes</comment>
      <translation>Curva PCHIP (nodos)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1081" />
      <source>Current (uncorrected)</source>
      <comment>analysis.oecf.legend.uncorrected</comment>
      <translation>Actual (sin corregir)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="761" />
      <source>Tone response (OECF)</source>
      <comment>analysis.oecf.plot_title</comment>
      <translation>Respuesta tonal (OECF)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1146" />
      <source>Tone status: Applied in preview and export</source>
      <comment>analysis.oecf.state.applied</comment>
      <translation>Estado tonal: Aplicada en preview y exportación</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="934" />
      <source>Tone status: Curve applied (Before → Actual after)</source>
      <comment>analysis.oecf.state.applied_before_after</comment>
      <translation>Estado tonal: Curva aplicada (Antes → Después real)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1002" />
      <source>Tone status: Baseline measurement (not estimated)</source>
      <comment>analysis.oecf.state.base</comment>
      <translation>Estado tonal: Medición base (sin estimar)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="837" />
      <source>Tone status: unmeasured</source>
      <comment>analysis.oecf.state.empty</comment>
      <translation>Estado tonal: sin medición</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1169" />
      <source>Tone status: Estimated proposal (not applied)</source>
      <comment>analysis.oecf.state.not_applied</comment>
      <translation>Estado tonal: Propuesta estimada (no aplicada)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1155" />
      <source>Tone status: Estimated proposal (not recommended)</source>
      <comment>analysis.oecf.state.not_recommended</comment>
      <translation>Estado tonal: Propuesta estimada (no recomendada)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1214" />
      <source>Reference relative Y</source>
      <comment>analysis.wb.axis.x</comment>
      <translation>Y relativa de referencia</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1216" />
      <source>Lab deviation (measured − reference)</source>
      <comment>analysis.wb.axis.y</comment>
      <translation>Desviación Lab (medida − referencia)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1398" />
      <source>R/G | B/G adjustment</source>
      <comment>analysis.wb.card.gain_adj</comment>
      <translation>Ajuste R/G | B/G</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1477" />
      <source>Global ΔE00</source>
      <comment>analysis.wb.card.global_de</comment>
      <translation>ΔE00 global</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1484" />
      <source>Global ΔE00 ({count} p.)</source>
      <comment>analysis.wb.card.global_de_count</comment>
      <translation>ΔE00 global ({count} p.)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1482" />
      <source>Global ΔE00 ({count} p.) — NOT REC.</source>
      <comment>analysis.wb.card.global_de_not_rec</comment>
      <translation>ΔE00 global ({count} p.) — NO REC.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1486" />
      <source>{mean_before} → {mean_after} (max {max_after})</source>
      <comment>analysis.wb.card.global_de_val</comment>
      <translation>{mean_before} → {mean_after} (máx. {max_after})</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1185" />
      <source>Mean Δa*</source>
      <comment>analysis.wb.card.mean_da</comment>
      <translation>Δa* medio</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1547" />
      <source>Mean Δa* / Δb*</source>
      <comment>analysis.wb.card.mean_da_db</comment>
      <translation>Δa* / Δb* medio</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1186" />
      <source>Mean Δb*</source>
      <comment>analysis.wb.card.mean_db</comment>
      <translation>Δb* medio</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1188" />
      <source>Neutral patches</source>
      <comment>analysis.wb.card.neutral_patches</comment>
      <translation>Parches neutrales</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1187" />
      <source>RMS ΔC*ab</source>
      <comment>analysis.wb.card.rms_dc</comment>
      <translation>RMS ΔC*ab</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1389" />
      <source>RMS ΔC*ab (actual)</source>
      <comment>analysis.wb.card.rms_dc_actual</comment>
      <translation>RMS ΔC*ab (real)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1552" />
      <source>RMS ΔC*ab (predicted)</source>
      <comment>analysis.wb.card.rms_dc_pred</comment>
      <translation>RMS ΔC*ab (predicho)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1415" />
      <source>{status}. Curves measured after applying the candidate WB.</source>
      <comment>analysis.wb.detail.applied_no_diag</comment>
      <translation>{status}. Curvas medidas tras aplicar el WB candidato.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1467" />
      <source>{recommendation}
Reference: {status}.
Click «Estimate WB» to compute the proposal and compare before vs. predicted.</source>
      <comment>analysis.wb.detail.base</comment>
      <translation>{recommendation}
Referencia: {status}.
Pulse «Estimar WB» para calcular la propuesta y comparar antes vs. predicho.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1280" />
      <source>Plot pending; place the chart, click Measure CFA, and then Estimate WB.</source>
      <comment>analysis.wb.detail.empty</comment>
      <translation>Gráfico pendiente; sitúe la carta, pulse Medir CFA y luego Estimar WB.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1308" />
      <source>The chart does not declare a neutral sequence in the catalog.</source>
      <comment>analysis.wb.detail.no_neutral_catalog</comment>
      <translation>La carta no declara secuencia neutral en el catálogo.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1327" />
      <source>{status}. No valid neutral Lab pairs.</source>
      <comment>analysis.wb.detail.no_neutral_pairs</comment>
      <translation>{status}. Sin pares neutrales válidos en Lab.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1314" />
      <source>No compatible reference ({status}).</source>
      <comment>analysis.wb.detail.no_reference</comment>
      <translation>Sin referencia compatible ({status}).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1355" />
      <source>Δa* after (actual)</source>
      <comment>analysis.wb.legend.da_after_actual</comment>
      <translation>Δa* después (real)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1431" />
      <source>Δa* green − / magenta +</source>
      <comment>analysis.wb.legend.da_axis</comment>
      <translation>Δa* verde − / magenta +</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1343" />
      <source>Δa* before</source>
      <comment>analysis.wb.legend.da_before</comment>
      <translation>Δa* antes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1512" />
      <source>Current Δa*</source>
      <comment>analysis.wb.legend.da_current</comment>
      <translation>Δa* actual</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1532" />
      <source>Predicted Δa*</source>
      <comment>analysis.wb.legend.da_pred</comment>
      <translation>Δa* predicho</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1363" />
      <source>Δb* after (actual)</source>
      <comment>analysis.wb.legend.db_after_actual</comment>
      <translation>Δb* después (real)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1439" />
      <source>Δb* blue − / yellow +</source>
      <comment>analysis.wb.legend.db_axis</comment>
      <translation>Δb* azul − / amarillo +</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1349" />
      <source>Δb* before</source>
      <comment>analysis.wb.legend.db_before</comment>
      <translation>Δb* antes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1520" />
      <source>Current Δb*</source>
      <comment>analysis.wb.legend.db_current</comment>
      <translation>Δb* actual</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1538" />
      <source>Predicted Δb*</source>
      <comment>analysis.wb.legend.db_pred</comment>
      <translation>Δb* predicho</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1183" />
      <source>Neutral chromatic deviation (WB)</source>
      <comment>analysis.wb.plot_title</comment>
      <translation>Desviación cromática neutral (WB)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1372" />
      <source>WB status: Applied in preview and export</source>
      <comment>analysis.wb.state.applied</comment>
      <translation>Estado WB: Aplicado en preview y exportación</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1446" />
      <source>WB status: Baseline measurement (not estimated)</source>
      <comment>analysis.wb.state.base</comment>
      <translation>Estado WB: Medición base (sin estimar)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1267" />
      <source>WB status: unmeasured</source>
      <comment>analysis.wb.state.empty</comment>
      <translation>Estado WB: sin medición</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1603" />
      <source>WB status: Estimated proposal (not applied)</source>
      <comment>analysis.wb.state.not_applied</comment>
      <translation>Estado WB: Propuesta estimada (no aplicada)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/analysis_tabs.py" line="1589" />
      <source>WB status: Estimated proposal (not recommended)</source>
      <comment>analysis.wb.state.not_recommended</comment>
      <translation>Estado WB: Propuesta estimada (no recomendada)</translation>
    </message>
  </context>
  <context>
    <name>BatchDialog</name>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="436" />
      <source>Accept recipe transfer to matching-camera captures (deviations acknowledged)</source>
      <comment>batch.accept_deviations_chk</comment>
      <translation>Aceptar transferencia de receta a capturas de la misma cámara (desviaciones reconocidas)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="443" />
      <source>Apply the recipe crop to other captures of the same sensor size</source>
      <comment>batch.apply_crop_chk</comment>
      <translation>Aplicar el recorte de la receta a otras capturas del mismo tamaño de sensor</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="494" />
      <source>Audit Batch</source>
      <comment>batch.audit_btn</comment>
      <translation>Auditar lote</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="488" />
      <source>Click 'Audit Batch' to check camera compatibility and policies before starting.</source>
      <comment>batch.audit_placeholder</comment>
      <translation>Pulse «Auditar lote» para comprobar compatibilidad de cámara y políticas antes de iniciar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="843" />
      <source>Total: {total} | Process: {proc} | Skip: {skip} | Abort: {abort} | Needs auth: {auth} | Errors: {err}</source>
      <comment>batch.audit_summary_line</comment>
      <translation>Total: {total} | Procesar: {proc} | Omitir: {skip} | Abortar: {abort} | Req. autorización: {auth} | Errores: {err}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="497" />
      <source>Cancel</source>
      <comment>batch.cancel_btn</comment>
      <translation>Cancelar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="351" />
      <source>Overwrite</source>
      <comment>batch.collision_combo.opt_overwrite</comment>
      <translation>Sobrescribir</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="348" />
      <source>Skip existing</source>
      <comment>batch.collision_combo.opt_skip</comment>
      <translation>Omitir existentes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="354" />
      <source>Add suffix (_1, _2...)</source>
      <comment>batch.collision_combo.opt_suffix</comment>
      <translation>Añadir sufijo (_1, _2...)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="345" />
      <source>If output exists:</source>
      <comment>batch.collision_lbl</comment>
      <translation>Si la salida existe:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="370" />
      <source>Adobe RGB Linear</source>
      <comment>batch.cs_combo.opt_adobe_linear</comment>
      <translation>Adobe RGB lineal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="373" />
      <source>ProPhoto RGB Linear</source>
      <comment>batch.cs_combo.opt_prophoto_linear</comment>
      <translation>ProPhoto RGB lineal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="367" />
      <source>sRGB Linear</source>
      <comment>batch.cs_combo.opt_srgb_linear</comment>
      <translation>sRGB lineal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="364" />
      <source>XYZ D50 (scientific)</source>
      <comment>batch.cs_combo.opt_xyz_d50</comment>
      <translation>XYZ D50 (científico)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="361" />
      <source>Color space:</source>
      <comment>batch.cs_lbl</comment>
      <translation>Espacio de color:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="326" />
      <source>Batch Processing</source>
      <comment>batch.dialog.window_title</comment>
      <translation>Procesamiento por lotes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="839" />
      <source>Batch audit failed</source>
      <comment>batch.dlg_audit_error</comment>
      <translation>Error en la auditoría del lote</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="875" />
      <source>Export Batch Job JSON</source>
      <comment>batch.dlg_export_spec_title</comment>
      <translation>Exportar especificación JSON del lote</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="665" />
      <source>Select Input RAW Folder</source>
      <comment>batch.dlg_select_input_dir</comment>
      <translation>Seleccionar carpeta de entrada RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="676" />
      <source>Select Output Folder</source>
      <comment>batch.dlg_select_output_dir</comment>
      <translation>Seleccionar carpeta de salida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="655" />
      <source>Select Processing Recipe</source>
      <comment>batch.dlg_select_recipe</comment>
      <translation>Seleccionar receta de revelado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="870" />
      <source>Invalid batch configuration</source>
      <comment>batch.dlg_spec_error</comment>
      <translation>Configuración de lote no válida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="378" />
      <source>32-bit float (float32)</source>
      <comment>batch.encoding_combo.opt_float32</comment>
      <translation>32 bits flotante (float32)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="381" />
      <source>16-bit integer (uint16)</source>
      <comment>batch.encoding_combo.opt_uint16</comment>
      <translation>16 bits entero (uint16)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="375" />
      <source>Bit depth:</source>
      <comment>batch.encoding_lbl</comment>
      <translation>Profundidad de bits:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="770" />
      <source>Select an input folder containing RAW files.</source>
      <comment>batch.err_missing_input</comment>
      <translation>Seleccione primero una carpeta de entrada con archivos RAW.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="775" />
      <source>Select an output folder.</source>
      <comment>batch.err_missing_output</comment>
      <translation>Seleccione una carpeta de salida.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="764" />
      <source>Select a valid .recipe file first.</source>
      <comment>batch.err_missing_recipe</comment>
      <translation>Seleccione primero un archivo .recipe válido.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="495" />
      <source>Export Job JSON...</source>
      <comment>batch.export_spec_btn</comment>
      <translation>Exportar JSON de trabajo...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="657" />
      <source>Recipe (*.recipe);;All files (*.*)</source>
      <comment>batch.filter_recipe</comment>
      <translation>Receta (*.recipe);;Todos los archivos (*.*)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="360" />
      <source>Format:</source>
      <comment>batch.format_lbl</comment>
      <translation>Formato:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="341" />
      <source>Browse...</source>
      <comment>batch.input_browse_btn</comment>
      <translation>Examinar...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="340" />
      <source>Input folder:</source>
      <comment>batch.input_dir_lbl</comment>
      <translation>Carpeta de entrada:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="339" />
      <source>2. Input &amp; Output Folders</source>
      <comment>batch.io_group</comment>
      <translation>2. Carpetas de entrada y salida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="623" />
      <source>Warning: this recipe uses denoise_source='MANIFEST', which is bound by SHA-256 to the source RAW. Choose a manifest noise policy below for other captures.</source>
      <comment>batch.manifest_noise_warn_text</comment>
      <translation>Aviso: esta receta usa denoise_source='MANIFEST', vinculado por SHA-256 al RAW de origen. Elija debajo la política de ruido para otras capturas.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="461" />
      <source>Abort batch on mismatch</source>
      <comment>batch.mismatch_combo.opt_abort</comment>
      <translation>Abortar lote ante discrepancia</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="453" />
      <source>Authorize same camera, skip others</source>
      <comment>batch.mismatch_combo.opt_same_cam</comment>
      <translation>Autorizar misma cámara, omitir otras</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="458" />
      <source>Skip mismatched captures</source>
      <comment>batch.mismatch_combo.opt_skip</comment>
      <translation>Omitir capturas discrepantes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="449" />
      <source>On capture mismatch:</source>
      <comment>batch.mismatch_lbl</comment>
      <translation>Ante discrepancia de captura:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="481" />
      <source>Fallback to AUTO noise</source>
      <comment>batch.noise_policy_combo.opt_auto</comment>
      <translation>Usar ruido AUTO alternativo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="484" />
      <source>Disable denoising</source>
      <comment>batch.noise_policy_combo.opt_disable</comment>
      <translation>Desactivar reducción de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="478" />
      <source>Reject other captures</source>
      <comment>batch.noise_policy_combo.opt_reject</comment>
      <translation>Rechazar otras capturas</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="464" />
      <source>If recipe uses MANIFEST noise:</source>
      <comment>batch.noise_policy_lbl</comment>
      <translation>Si la receta usa ruido MANIFEST:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="344" />
      <source>Browse...</source>
      <comment>batch.output_browse_btn</comment>
      <translation>Examinar...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="343" />
      <source>Output folder:</source>
      <comment>batch.output_dir_lbl</comment>
      <translation>Carpeta de salida:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="358" />
      <source>3. Master Output &amp; Resampling</source>
      <comment>batch.output_group</comment>
      <translation>3. Salida máster y reescalado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="433" />
      <source>5. Transfer Authorization &amp; Noise Policy</source>
      <comment>batch.policy_group</comment>
      <translation>5. Autorización de transferencia y política de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="409" />
      <source>Generate JPEG proxies</source>
      <comment>batch.proxy_chk</comment>
      <translation>Generar proxies JPEG</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="429" />
      <source>Embed basic EXIF metadata in proxy JPEG</source>
      <comment>batch.proxy_exif_chk</comment>
      <translation>Incrustar metadatos EXIF básicos en el JPEG proxy</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="408" />
      <source>4. Parallel sRGB JPEG Proxy</source>
      <comment>batch.proxy_group</comment>
      <translation>4. Proxy JPEG sRGB paralelo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="413" />
      <source>1:1 (same pixel size as master)</source>
      <comment>batch.proxy_mode_combo.opt_1to1</comment>
      <translation>1:1 (mismo tamaño en píxeles que el máster)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="419" />
      <source>Downsampled (scale factor)</source>
      <comment>batch.proxy_mode_combo.opt_factor</comment>
      <translation>Reescalado (factor de escala)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="416" />
      <source>Downsampled (max edge px)</source>
      <comment>batch.proxy_mode_combo.opt_max_edge</comment>
      <translation>Reescalado (lado mayor en px)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="410" />
      <source>Proxy resolution:</source>
      <comment>batch.proxy_mode_lbl</comment>
      <translation>Resolución del proxy:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="423" />
      <source>Proxy JPEG quality:</source>
      <comment>batch.proxy_quality_lbl</comment>
      <translation>Calidad JPEG del proxy:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="421" />
      <source>Proxy target:</source>
      <comment>batch.proxy_size_lbl</comment>
      <translation>Tamaño objetivo del proxy:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="426" />
      <source>Proxy subfolder:</source>
      <comment>batch.proxy_subfolder_lbl</comment>
      <translation>Subcarpeta de proxies:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="383" />
      <source>JPEG quality:</source>
      <comment>batch.quality_lbl</comment>
      <translation>Calidad JPEG:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="695" />
      <source>Detected RAWs: {count}</source>
      <comment>batch.raw_count_fmt</comment>
      <translation>RAWs detectados: {count}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="685" />
      <source>Detected RAWs: 0</source>
      <comment>batch.raw_count_none</comment>
      <translation>RAWs detectados: 0</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="331" />
      <source>Browse...</source>
      <comment>batch.recipe_browse_btn</comment>
      <translation>Examinar...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="328" />
      <source>1. Processing Recipe (.recipe)</source>
      <comment>batch.recipe_group</comment>
      <translation>1. Receta de revelado (.recipe)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="584" />
      <source>Invalid recipe: {error}</source>
      <comment>batch.recipe_invalid</comment>
      <translation>Receta no válida: {error}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="330" />
      <source>Recipe:</source>
      <comment>batch.recipe_lbl</comment>
      <translation>Receta:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="333" />
      <source>No .recipe files found in the active RAW directory. Use Browse... to choose one.</source>
      <comment>batch.recipe_none_warn</comment>
      <translation>No se encontraron archivos .recipe en la carpeta del RAW activo. Pulse Examinar... para elegir una.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="599" />
      <source>Camera: {camera} | Mode: {mode} | Demosaic: {demosaic} | Denoise: {denoise} | Sharpness: {sharpen} | Turn: {turn}° | Crop: {crop} | Recipe output: {fmt} ({cs})</source>
      <comment>batch.recipe_summary_fmt</comment>
      <translation>Cámara: {camera} | Modo: {mode} | Demosaicing: {demosaic} | Ruido: {denoise} | Nitidez: {sharpen} | Giro: {turn}° | Recorte: {crop} | Salida receta: {fmt} ({cs})</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="342" />
      <source>Include subfolders</source>
      <comment>batch.recursive_chk</comment>
      <translation>Incluir subcarpetas</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="384" />
      <source>Enable linear downsampling</source>
      <comment>batch.resample_chk</comment>
      <translation>Activar reescalado lineal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="399" />
      <source>Area (box average)</source>
      <comment>batch.resample_method_combo.opt_area</comment>
      <translation>Área (promedio de caja)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="405" />
      <source>Bilinear</source>
      <comment>batch.resample_method_combo.opt_bilinear</comment>
      <translation>Bilineal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="402" />
      <source>Lanczos-3</source>
      <comment>batch.resample_method_combo.opt_lanczos3</comment>
      <translation>Lanczos-3</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="395" />
      <source>Resample filter:</source>
      <comment>batch.resample_method_lbl</comment>
      <translation>Filtro de reescalado:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="388" />
      <source>Scale factor (0..1]</source>
      <comment>batch.resample_mode_combo.opt_factor</comment>
      <translation>Factor de escala (0..1]</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="391" />
      <source>Max long edge (px)</source>
      <comment>batch.resample_mode_combo.opt_max_edge</comment>
      <translation>Lado mayor máximo (px)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="385" />
      <source>Downsample mode:</source>
      <comment>batch.resample_mode_lbl</comment>
      <translation>Modo de reescalado:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="393" />
      <source>Target size:</source>
      <comment>batch.resample_val_lbl</comment>
      <translation>Tamaño objetivo:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="496" />
      <source>Run in Background</source>
      <comment>batch.run_btn</comment>
      <translation>Ejecutar en segundo plano</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="466" />
      <source>Parallel files:</source>
      <comment>batch.workers_lbl</comment>
      <translation>Archivos en paralelo:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="467" />
      <source>Auto</source>
      <comment>batch.workers_spin.opt_auto</comment>
      <translation>Auto</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="469" />
      <source>RAW files developed at the same time. Auto chooses from free RAM and the size of the first RAW.</source>
      <comment>batch.workers_spin.tooltip</comment>
      <translation>Archivos RAW revelados a la vez. Auto elige según la RAM libre y el tamaño del primer RAW.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="949" />
      <source>Cancel Batch</source>
      <comment>batch_progress.cancel_btn</comment>
      <translation>Cancelar lote</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="950" />
      <source>Close</source>
      <comment>batch_progress.close_btn</comment>
      <translation>Cerrar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="984" />
      <source>Succeeded: {ok} | Skipped: {skip} | Failed: {fail}</source>
      <comment>batch_progress.counts_fmt</comment>
      <translation>Completados: {ok} | Omitidos: {skip} | Fallidos: {fail}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="954" />
      <source>No batch job running.</source>
      <comment>batch_progress.idle</comment>
      <translation>No hay ningún lote en ejecución.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="974" />
      <source>Status: {status} ({completed}/{total}){current}</source>
      <comment>batch_progress.status_fmt</comment>
      <translation>Estado: {status} ({completed}/{total}){current}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/batch_dialog.py" line="948" />
      <source>Batch Progress</source>
      <comment>batch_progress.window_title</comment>
      <translation>Progreso del lote</translation>
    </message>
  </context>
  <context>
    <name>ChartControls</name>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="152" />
      <source>Chart:</source>
      <comment>chart.chart_lbl</comment>
      <translation>Carta:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="244" />
      <source>Select CGATS reference</source>
      <comment>chart.dlg_select_cgats</comment>
      <translation>Seleccionar referencia CGATS</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="192" />
      <source>Cannot load catalog: {exc}</source>
      <comment>chart.err_catalog_load</comment>
      <translation>No se puede cargar catálogo: {exc}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="258" />
      <source>Invalid CGATS: {exc}</source>
      <comment>chart.err_invalid_cgats</comment>
      <translation>CGATS no válido: {exc}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="227" />
      <source>Manifest chart missing from catalog; manual selection required</source>
      <comment>chart.err_manifest_chart_missing</comment>
      <translation>Carta del manifiesto ausente en el catálogo; seleccione manualmente</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="236" />
      <source>Cannot read manifest chart: {exc}</source>
      <comment>chart.err_manifest_chart_read</comment>
      <translation>No se puede leer la carta del manifiesto: {exc}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="216" />
      <source>manifest too large</source>
      <comment>chart.err_manifest_too_large</comment>
      <translation>manifiesto demasiado grande</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="246" />
      <source>CGATS (*.txt *.cgats *.ti3 *.it8);;All (*.*)</source>
      <comment>chart.filter_cgats</comment>
      <translation>CGATS (*.txt *.cgats *.ti3 *.it8);;Todos (*.*)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="177" />
      <source>Load recipe</source>
      <comment>chart.load_recipe_button</comment>
      <translation>Cargar receta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="179" />
      <source>Check and load a recipe for the current RAW</source>
      <comment>chart.load_recipe_button.tooltip</comment>
      <translation>Comprobar y cargar una receta sobre el RAW actual</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="157" />
      <source>Measure CFA</source>
      <comment>chart.measure_button</comment>
      <translation>Medir CFA</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="155" />
      <source>Chart orientation (clockwise)</source>
      <comment>chart.orientation_combo.tooltip</comment>
      <translation>Orientación de la carta (sentido horario)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="153" />
      <source>Place</source>
      <comment>chart.place_button</comment>
      <translation>Situar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="158" />
      <source>Reference:</source>
      <comment>chart.reference_lbl</comment>
      <translation>Referencia:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="159" />
      <source>Use CAL</source>
      <comment>chart.reset_button</comment>
      <translation>Usar CAL</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="167" />
      <source>Sample</source>
      <comment>chart.sample_button</comment>
      <translation>Muestrear</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="165" />
      <source>Clear samples</source>
      <comment>chart.sample_clear</comment>
      <translation>Borrar muestras</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="176" />
      <source>Save recipe</source>
      <comment>chart.save_recipe_button</comment>
      <translation>Guardar receta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="170" />
      <source>ROI, analysis, and application pending</source>
      <comment>chart.status_pending</comment>
      <translation>ROI, análisis y aplicación pendientes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="163" />
      <source>Hide chart</source>
      <comment>chart.visibility_button</comment>
      <translation>Ocultar carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/chart_controls.py" line="161" />
      <source>Show chart</source>
      <comment>chart.visibility_show</comment>
      <translation>Mostrar carta</translation>
    </message>
  </context>
  <context>
    <name>ColorWbSection</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="118" />
      <source>Apply BaselineExposure (off by default)</source>
      <comment>color_wb.baseline_check</comment>
      <translation>Aplicar BaselineExposure (desactivado por defecto)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="129" />
      <source>Estimate WB</source>
      <comment>color_wb.fine_tuning_btn</comment>
      <translation>Estimar WB</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="137" />
      <source>Apply the estimated candidate WB to preview and export.</source>
      <comment>color_wb.fine_tuning_btn.tooltip_apply</comment>
      <translation>Aplicar el WB candidato estimado a la preview y exportación.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="132" />
      <source>Compute a WB proposal from the CFA chart measurement.</source>
      <comment>color_wb.fine_tuning_btn.tooltip_est</comment>
      <translation>Calcular una propuesta de WB a partir de la medición CFA de la carta.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="131" />
      <source>WB applied ✓</source>
      <comment>color_wb.fine_tuning_btn_applied</comment>
      <translation>WB aplicado ✓</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="130" />
      <source>Apply WB</source>
      <comment>color_wb.fine_tuning_btn_apply</comment>
      <translation>Aplicar WB</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="113" />
      <source>Apply HueSatMap (if available)</source>
      <comment>color_wb.hsm_check</comment>
      <translation>Aplicar HueSatMap (si disponible)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="122" />
      <source>Changes the colorimetry on purpose; export needs Fine Tuning mode.</source>
      <comment>color_wb.layers.tooltip</comment>
      <translation>Cambia la colorimetría a propósito; para exportar hace falta el modo Fine Tuning.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="115" />
      <source>Apply LookTable (off by default)</source>
      <comment>color_wb.look_check</comment>
      <translation>Aplicar LookTable (por defecto off)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="111" />
      <source>Camera (EXIF)</source>
      <comment>color_wb.wb_combo.opt_camera</comment>
      <translation>Cámara (EXIF)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="105" />
      <source>Evaluator (nominal profile)</source>
      <comment>color_wb.wb_combo.opt_evaluator</comment>
      <translation>Evaluador (perfil nominal)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="108" />
      <source>Measured (JSON measured_neutral)</source>
      <comment>color_wb.wb_combo.opt_measured</comment>
      <translation>Medido (JSON measured_neutral)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="102" />
      <source>WB source:</source>
      <comment>color_wb.wb_lbl</comment>
      <translation>Origen WB:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="85" />
      <source>Automatic</source>
      <comment>input.color_source.opt_auto</comment>
      <translation>Automático</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="86" />
      <source>CAL</source>
      <comment>input.color_source.opt_cal</comment>
      <translation>CAL</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="88" />
      <source>Camera database</source>
      <comment>input.color_source.opt_catalog</comment>
      <translation>Base de cámaras</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="87" />
      <source>DCP</source>
      <comment>input.color_source.opt_dcp</comment>
      <translation>DCP</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="93" />
      <source>Automatic uses the CAL, then the DCP. Without them, Fine Tuning mode uses downloaded camera data; Calibrated (scientific) mode only if you choose it. Camera data is downloaded in 1. Input &amp; Calibration.</source>
      <comment>input.color_source.tooltip</comment>
      <translation>Automático usa el CAL y, si no, el DCP. Sin ellos, el modo Fine Tuning usa los datos de cámara descargados; el modo Calibrated (científico) solo si los elige. Los datos de cámara se descargan en 1. Entrada y Calibración.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/color_wb.py" line="81" />
      <source>Color source:</source>
      <comment>input.color_source_lbl</comment>
      <translation>Origen del color:</translation>
    </message>
  </context>
  <context>
    <name>DemosaicingSection</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="62" />
      <source>AHD — Adaptive homogeneity</source>
      <comment>demosaicing.algo.opt_ahd</comment>
      <translation>AHD — Homogeneidad adaptativa</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="60" />
      <source>ARI — Adaptive residual iterative</source>
      <comment>demosaicing.algo.opt_ari</comment>
      <translation>ARI — Residual iterativo adaptativo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="51" />
      <source>Bilinear — Fast linear</source>
      <comment>demosaicing.algo.opt_bilinear</comment>
      <translation>Bilineal — Lineal rápido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="61" />
      <source>DCB — Color Bilinear + refinement</source>
      <comment>demosaicing.algo.opt_dcb</comment>
      <translation>DCB — Color Bilineal + refinamiento</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="57" />
      <source>DLMMSE (2005) — Directional LMMSE</source>
      <comment>demosaicing.algo.opt_dlmmse2005</comment>
      <translation>DLMMSE (2005) — LMMSE direccional</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="48" />
      <source>Malvar-He-Cutler (2004) — Linear</source>
      <comment>demosaicing.algo.opt_malvar2004</comment>
      <translation>Malvar-He-Cutler (2004) — Lineal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="55" />
      <source>Menon (2007) — DDFAPD</source>
      <comment>demosaicing.algo.opt_menon2007</comment>
      <translation>Menon (2007) — DDFAPD</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="56" />
      <source>MLRI — Minimized residual</source>
      <comment>demosaicing.algo.opt_mlri</comment>
      <translation>MLRI — Residual minimizado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="52" />
      <source>Superpixel 2×2 — Half resolution</source>
      <comment>demosaicing.algo.opt_superpixel</comment>
      <translation>Superpixel 2×2 — Resolución mitad</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="63" />
      <source>VNG4 — Variable number of gradients</source>
      <comment>demosaicing.algo.opt_vng4</comment>
      <translation>VNG4 — Número variable de gradientes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="109" />
      <source>Algorithm:</source>
      <comment>demosaicing.algo_lbl</comment>
      <translation>Algoritmo:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="132" />
      <source>Iterations:</source>
      <comment>demosaicing.iters_lbl</comment>
      <translation>Iteraciones:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="127" />
      <source>Directional refinement (refining)</source>
      <comment>demosaicing.menon_refining</comment>
      <translation>Refinamiento direccional (refining)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="124" />
      <source>Estimate noise from the image</source>
      <comment>demosaicing.noise_auto</comment>
      <translation>Estimar el ruido de la imagen</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="131" />
      <source>Noise variance:</source>
      <comment>demosaicing.noise_var_lbl</comment>
      <translation>Varianza de ruido:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="120" />
      <source>Uses default auxiliary matrix/white point.</source>
      <comment>demosaicing.note_ahd</comment>
      <translation>Usa matriz auxiliar/punto blanco por defecto.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="116" />
      <source>No additional parameters.</source>
      <comment>demosaicing.note_no_params</comment>
      <translation>Sin parámetros adicionales.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="129" />
      <source>Radius:</source>
      <comment>demosaicing.radius_lbl</comment>
      <translation>Radio:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="130" />
      <source>Regularization:</source>
      <comment>demosaicing.reg_lbl</comment>
      <translation>Regularización:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/demosaicing.py" line="122" />
      <source>Strict mode (strict)</source>
      <comment>demosaicing.sp_strict</comment>
      <translation>Modo estricto (strict)</translation>
    </message>
  </context>
  <context>
    <name>DetailTab</name>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="593" />
      <source>Analyze</source>
      <comment>detail.analyze_btn</comment>
      <translation>Analizar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="499" />
      <source>Coarse</source>
      <comment>detail.band.opt_coarse</comment>
      <translation>Gruesa</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="497" />
      <source>Fine</source>
      <comment>detail.band.opt_fine</comment>
      <translation>Fina</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="498" />
      <source>Medium</source>
      <comment>detail.band.opt_medium</comment>
      <translation>Media</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="496" />
      <source>Very fine</source>
      <comment>detail.band.opt_very_fine</comment>
      <translation>Muy fina</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="594" />
      <source>Cancel</source>
      <comment>detail.cancel_btn</comment>
      <translation>Cancelar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="476" />
      <source>Valid windows</source>
      <comment>detail.card.coverage</comment>
      <translation>Ventanas válidas</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="469" />
      <source>Fine detail (median, dB)</source>
      <comment>detail.card.fine</comment>
      <translation>Detalle fino (mediana, dB)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="473" />
      <source>HFER (median)</source>
      <comment>detail.card.hfer</comment>
      <translation>HFER (mediana)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="488" />
      <source>Noise floor</source>
      <comment>detail.card.noise</comment>
      <translation>Suelo de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="595" />
      <source>Export…</source>
      <comment>detail.export_btn</comment>
      <translation>Exportar…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="614" />
      <source>Frequency chart</source>
      <comment>detail.figures.tab_chart</comment>
      <translation>Gráfico de frecuencias</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="615" />
      <source>Statistics table</source>
      <comment>detail.figures.tab_table</comment>
      <translation>Tabla de estadísticas</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="396" />
      <source>Fixed scale, comparable between images.</source>
      <comment>detail.legend.fixed</comment>
      <translation>Escala fija, comparable entre imágenes.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="404" />
      <source>Grey hatching: not evaluable. Dark hatching: low confidence.</source>
      <comment>detail.legend.hatching</comment>
      <translation>Trama gris: no evaluable. Trama oscura: baja confianza.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="441" />
      <source>Noise floor unknown: noise cannot be told apart from detail here.</source>
      <comment>detail.legend.no_noise</comment>
      <translation>Suelo de ruido desconocido: aquí no se puede distinguir el ruido del detalle.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="398" />
      <source>Relative contrast of this image: not comparable between images.</source>
      <comment>detail.legend.relative</comment>
      <translation>Contraste relativo de esta imagen: no comparable entre imágenes.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="432" />
      <source>Where the other maps can be trusted, not how much detail there is. Percentages are of analysis windows; the statistics use only the valid ones.</source>
      <comment>detail.legend.reliability</comment>
      <translation>Dónde se puede confiar en los demás mapas, no cuánto detalle hay. Los porcentajes son de ventanas de análisis; las estadísticas usan solo las válidas.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="606" />
      <source>Spectral centroid</source>
      <comment>detail.map.opt_centroid</comment>
      <translation>Centroide espectral</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="604" />
      <source>Coarse band (16–64 px)</source>
      <comment>detail.map.opt_coarse</comment>
      <translation>Banda gruesa (16–64 px)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="602" />
      <source>Fine band (4–8 px)</source>
      <comment>detail.map.opt_fine</comment>
      <translation>Banda fina (4–8 px)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="598" />
      <source>Fine detail (very fine + fine)</source>
      <comment>detail.map.opt_fine_detail</comment>
      <translation>Detalle fino (muy fina + fina)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="605" />
      <source>High-frequency energy ratio (HFER)</source>
      <comment>detail.map.opt_hfer</comment>
      <translation>Proporción de energía de alta frecuencia (HFER)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="603" />
      <source>Medium band (8–16 px)</source>
      <comment>detail.map.opt_medium</comment>
      <translation>Banda media (8–16 px)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="607" />
      <source>Measurement reliability</source>
      <comment>detail.map.opt_state</comment>
      <translation>Fiabilidad de la medida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="601" />
      <source>Very fine band (2–4 px)</source>
      <comment>detail.map.opt_very_fine</comment>
      <translation>Banda muy fina (2–4 px)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="596" />
      <source>Map</source>
      <comment>detail.map_label</comment>
      <translation>Mapa</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="482" />
      <source>Approximate</source>
      <comment>detail.noise.opt_approximate</comment>
      <translation>Aproximado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="481" />
      <source>Modelled</source>
      <comment>detail.noise.opt_modelled</comment>
      <translation>Modelado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="483" />
      <source>Unknown</source>
      <comment>detail.noise.opt_unknown</comment>
      <translation>Desconocido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="630" />
      <source>Detail energy depends on scene texture, noise and demosaicing. A low value does not prove defocus, and no map says that any area is in focus.</source>
      <comment>detail.note</comment>
      <translation>La energía de detalle depende de la textura de la escena, el ruido y el demosaico. Un valor bajo no demuestra desenfoque y ningún mapa afirma que una zona esté enfocada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="613" />
      <source>Overlay</source>
      <comment>detail.opacity_label</comment>
      <translation>Superposición</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="611" />
      <source>Automatic scale</source>
      <comment>detail.scale.opt_auto</comment>
      <translation>Escala automática</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="612" />
      <source>Fixed scale</source>
      <comment>detail.scale.opt_fixed</comment>
      <translation>Escala fija</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="626" />
      <source>Radial frequency (cyc/px)</source>
      <comment>detail.spectrum.axis_x</comment>
      <translation>Frecuencia radial (cyc/px)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="628" />
      <source>Power (dB)</source>
      <comment>detail.spectrum.axis_y</comment>
      <translation>Potencia (dB)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="579" />
      <source>Capture (demosaic only)</source>
      <comment>detail.stage.opt_capture</comment>
      <translation>Captura (solo demosaico)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="582" />
      <source>Developed (current settings)</source>
      <comment>detail.stage.opt_developed</comment>
      <translation>Revelada (ajustes actuales)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="585" />
      <source>Capture: camera green without denoising, optics or profile. Developed: linear luminance after every current setting. Their values are not comparable.</source>
      <comment>detail.stage_combo.tooltip</comment>
      <translation>Captura: verde de cámara sin reducción de ruido, óptica ni perfil. Revelada: luminancia lineal tras todos los ajustes actuales. Sus valores no son comparables.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="577" />
      <source>Stage</source>
      <comment>detail.stage_label</comment>
      <translation>Etapa</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="296" />
      <source>Analysis cancelled.</source>
      <comment>detail.status.cancelled</comment>
      <translation>Análisis cancelado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="287" />
      <source>Load a RAW file and click Analyze.</source>
      <comment>detail.status.empty</comment>
      <translation>Cargue un archivo RAW y pulse Analizar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="295" />
      <source>Analysis failed.</source>
      <comment>detail.status.error</comment>
      <translation>El análisis ha fallado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="289" />
      <source>Analysis complete.</source>
      <comment>detail.status.ready</comment>
      <translation>Análisis completado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="288" />
      <source>Analyzing detail…</source>
      <comment>detail.status.running</comment>
      <translation>Analizando detalle…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="290" />
      <source>Outdated: a setting of this stage changed. Click Analyze again.</source>
      <comment>detail.status.stale</comment>
      <translation>Desfasado: cambió un ajuste de esta etapa. Pulse Analizar de nuevo.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="618" />
      <source>Band</source>
      <comment>detail.table.col_band</comment>
      <translation>Banda</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="619" />
      <source>cyc/px</source>
      <comment>detail.table.col_frequency</comment>
      <translation>cyc/px</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="621" />
      <source>Median dB</source>
      <comment>detail.table.col_median</comment>
      <translation>Mediana dB</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="620" />
      <source>Period px</source>
      <comment>detail.table.col_period</comment>
      <translation>Periodo px</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="622" />
      <source>P25 … P75</source>
      <comment>detail.table.col_range</comment>
      <translation>P25 … P75</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="367" />
      <source>Clipped</source>
      <comment>detail.validity.opt_clipped</comment>
      <translation>Recortada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="368" />
      <source>Invalid data</source>
      <comment>detail.validity.opt_invalid</comment>
      <translation>Datos no válidos</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="358" />
      <source>Low confidence</source>
      <comment>detail.validity.opt_low_confidence</comment>
      <translation>Baja confianza</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="361" />
      <source>No structure</source>
      <comment>detail.validity.opt_no_structure</comment>
      <translation>Sin estructura</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="364" />
      <source>Below noise floor</source>
      <comment>detail.validity.opt_noise</comment>
      <translation>Bajo el suelo de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="357" />
      <source>Valid</source>
      <comment>detail.validity.opt_valid</comment>
      <translation>Válida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="533" />
      <source>Point at the map to inspect one window.</source>
      <comment>detail.window.empty</comment>
      <translation>Apunte al mapa para inspeccionar una ventana.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="550" />
      <source>Window x={x} y={y} ({size} px): {state}
Fine detail {fine} dB · HFER {hfer} % · centroid {centroid} cyc/px</source>
      <comment>detail.window.info</comment>
      <translation>Ventana x={x} y={y} ({size} px): {state}
Detalle fino {fine} dB · HFER {hfer} % · centroide {centroid} cyc/px</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/detail_tab.py" line="592" />
      <source>Window</source>
      <comment>detail.window_label</comment>
      <translation>Ventana</translation>
    </message>
  </context>
  <context>
    <name>Evidence</name>
    <message>
      <location filename="../../src/scientific_raw/gui/evidence.py" line="303" />
      <source>Folder for the process evidence package</source>
      <comment>evidence.dialog_export</comment>
      <translation>Carpeta para el paquete de evidencia del proceso</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/evidence.py" line="324" />
      <source>Export process evidence…</source>
      <comment>evidence.menu_export</comment>
      <translation>Exportar evidencia del proceso…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/evidence.py" line="315" />
      <source>Exported to {path}

Keep this seal outside the package:
{seal}</source>
      <comment>evidence.msg_exported</comment>
      <translation>Exportado en {path}

Guarde este sello fuera del paquete:
{seal}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/evidence.py" line="69" />
      <source>Calibration</source>
      <comment>evidence.result_calibration</comment>
      <translation>Calibración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/evidence.py" line="68" />
      <source>Capture</source>
      <comment>evidence.result_capture</comment>
      <translation>Captura</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/evidence.py" line="70" />
      <source>Chart measurement</source>
      <comment>evidence.result_chart</comment>
      <translation>Medición de la carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/evidence.py" line="72" />
      <source>Exported image</source>
      <comment>evidence.result_export</comment>
      <translation>Imagen exportada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/evidence.py" line="71" />
      <source>Noise</source>
      <comment>evidence.result_noise</comment>
      <translation>Ruido</translation>
    </message>
  </context>
  <context>
    <name>ExportOutputSection</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="146" />
      <source>Batch Process...</source>
      <comment>export.batch_btn</comment>
      <translation>Procesamiento por lotes...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="131" />
      <source>Adobe RGB Linear</source>
      <comment>export.cs_combo.opt_adobe_linear</comment>
      <translation>Adobe RGB Lineal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="134" />
      <source>ProPhoto RGB Linear</source>
      <comment>export.cs_combo.opt_prophoto_linear</comment>
      <translation>ProPhoto RGB Lineal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="128" />
      <source>sRGB Linear</source>
      <comment>export.cs_combo.opt_srgb_linear</comment>
      <translation>sRGB Lineal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="125" />
      <source>XYZ D50 (scientific)</source>
      <comment>export.cs_combo.opt_xyz_d50</comment>
      <translation>XYZ D50 (científico)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="122" />
      <source>Color space:</source>
      <comment>export.cs_lbl</comment>
      <translation>Espacio de color:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="231" />
      <source>Export JPEG</source>
      <comment>export.dlg_export_jpeg</comment>
      <translation>Exportar JPEG</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="235" />
      <source>Export TIFF</source>
      <comment>export.dlg_export_tiff</comment>
      <translation>Exportar TIFF</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="220" />
      <source>JPEG requires an RGB space (sRGB, Adobe RGB, or ProPhoto), not XYZ D50.</source>
      <comment>export.dlg_incompatible_space_body</comment>
      <translation>JPEG requiere un espacio RGB (sRGB, Adobe RGB o ProPhoto), no XYZ D50.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="219" />
      <source>Incompatible space</source>
      <comment>export.dlg_incompatible_space_title</comment>
      <translation>Espacio incompatible</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="209" />
      <source>Missing calibration profile</source>
      <comment>export.dlg_missing_profile_title</comment>
      <translation>Falta perfil de calibración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="175" />
      <source>Load a RAW image first.</source>
      <comment>export.dlg_no_raw_body</comment>
      <translation>Cargue una imagen RAW primero.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="174" />
      <source>No RAW</source>
      <comment>export.dlg_no_raw_title</comment>
      <translation>Sin RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="193" />
      <source>Noise configuration</source>
      <comment>export.dlg_noise_title</comment>
      <translation>Configuración de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="139" />
      <source>32-bit float (float32)</source>
      <comment>export.encoding_combo.opt_float32</comment>
      <translation>32 bits flotante (float32)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="142" />
      <source>16-bit integer (uint16)</source>
      <comment>export.encoding_combo.opt_uint16</comment>
      <translation>16 bits entero (uint16)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="136" />
      <source>Bit depth:</source>
      <comment>export.encoding_lbl</comment>
      <translation>Profundidad de bit:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="187" />
      <source>CFA-NLM requires float64 precision</source>
      <comment>export.err_float64_required</comment>
      <translation>CFA-NLM requiere precisión float64</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="198" />
      <source>The selected color space requires a calibration profile. Load a calibration JSON or DCP profile before exporting. For an uncalibrated TIFF, select XYZ D50; its data remain in uncalibrated camera RGB.</source>
      <comment>export.err_missing_profile</comment>
      <translation>El espacio de color seleccionado requiere un perfil de calibración. Cargue un JSON de calibración o un perfil DCP antes de exportar. Para obtener un TIFF sin calibrar, seleccione XYZ D50; sus datos permanecen en RGB de cámara sin calibrar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="145" />
      <source>Develop and export...</source>
      <comment>export.export_btn</comment>
      <translation>Revelar y exportar...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="121" />
      <source>Format:</source>
      <comment>export.format_lbl</comment>
      <translation>Formato:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="144" />
      <source>JPEG quality:</source>
      <comment>export.quality_lbl</comment>
      <translation>Calidad JPEG:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="383" />
      <source>Cancellation requested; checked during noise analysis or filtering.</source>
      <comment>export.status_cancel_requested</comment>
      <translation>Cancelación solicitada; se comprueba al evaluar o filtrar ruido.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="367" />
      <source>Export completed: {filename}</source>
      <comment>export.status_completed</comment>
      <translation>Exportación completada: {filename}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="271" />
      <source>Processing and exporting {filename}...</source>
      <comment>export.status_processing</comment>
      <translation>Procesando y exportando {filename}...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="350" />
      <source>Step {step_id}: {op_id} v{version}; {in_dom} -&gt; {out_dom}; params={params}; dtype={dtype}</source>
      <comment>export.status_step</comment>
      <translation>Paso {step_id}: {op_id} v{version}; {in_dom} -&gt; {out_dom}; params={params}; dtype={dtype}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="241" />
      <source>Exporting image</source>
      <comment>export.task_exporting</comment>
      <translation>Exportando imagen</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="253" />
      <source>Exporting image...</source>
      <comment>export.task_exporting_ellipsis</comment>
      <translation>Exportando imagen...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="215" />
      <source>JPEG requires an RGB space, not XYZ D50.</source>
      <comment>export.warn_jpeg_rgb</comment>
      <translation>JPEG requiere un espacio RGB, no XYZ D50.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="170" />
      <source>Cannot export: load a RAW image first.</source>
      <comment>export.warn_no_raw</comment>
      <translation>No se puede exportar: cargue una imagen RAW primero.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/export_output.py" line="245" />
      <source>Another task is running; please wait until it finishes.</source>
      <comment>export.warn_task_busy</comment>
      <translation>Hay otra tarea en curso; espere a que termine.</translation>
    </message>
  </context>
  <context>
    <name>FineTuningControls</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/fine_tuning.py" line="137" />
      <source>Reset</source>
      <comment>fine_tuning.reset_btn</comment>
      <translation>Restablecer</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/fine_tuning.py" line="191" />
      <source>Run CFA measurement first</source>
      <comment>fine_tuning.tooltip_need_cfa</comment>
      <translation>Realice primero Medir CFA</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/fine_tuning.py" line="205" />
      <source>No changes to reset</source>
      <comment>fine_tuning.tooltip_no_changes</comment>
      <translation>Sin cambios que restablecer</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/fine_tuning.py" line="226" />
      <source>Clear the change and reset the image</source>
      <comment>fine_tuning.tooltip_reset</comment>
      <translation>Descartar el cambio y restablecer la imagen</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/fine_tuning.py" line="218" />
      <source>Candidate ready; switch Mode to 'Fine Tuning' in 1. Input &amp; Calibration to apply.</source>
      <comment>fine_tuning.tooltip_switch_calibrated</comment>
      <translation>Candidato listo; cambie Modo a 'Fine Tuning' en 1. Entrada y Calibración para aplicar.</translation>
    </message>
  </context>
  <context>
    <name>ForceQuit</name>
    <message>
      <location filename="../../src/scientific_raw/gui/force_quit.py" line="44" />
      <source>The running task will be cut off and unsaved settings will be lost. A diagnostic record is saved in {directory}.

Close now?</source>
      <comment>force_quit.question</comment>
      <translation>La tarea en curso se interrumpirá y se perderán los ajustes sin guardar. Se guarda un registro de diagnóstico en {directory}.

¿Cerrar ahora?</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/force_quit.py" line="43" />
      <source>Close application</source>
      <comment>force_quit.title</comment>
      <translation>Cerrar la aplicación</translation>
    </message>
  </context>
  <context>
    <name>FramingSection</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="184" />
      <source>Shape of the crop rectangle</source>
      <comment>framing.aspect_combo</comment>
      <translation>Forma del rectángulo de recorte</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="186" />
      <source>Free</source>
      <comment>framing.aspect_combo.free</comment>
      <translation>Libre</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="187" />
      <source>Original</source>
      <comment>framing.aspect_combo.original</comment>
      <translation>Original</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="182" />
      <source>Aspect ratio:</source>
      <comment>framing.aspect_label</comment>
      <translation>Proporción:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="174" />
      <source>Edit crop</source>
      <comment>framing.edit_crop</comment>
      <translation>Editar recorte</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="176" />
      <source>Drag the rectangle on the fast preview. Enter keeps it, Esc undoes the edit.</source>
      <comment>framing.edit_crop.tooltip</comment>
      <translation>Arrastre el rectángulo sobre la vista rápida. Intro lo conserva, Esc deshace la edición.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="191" />
      <source>Crops and turns the preview and the exported files without interpolating. The RAW and the measurements do not change.</source>
      <comment>framing.note</comment>
      <translation>Recorta y gira la vista previa y los archivos exportados sin interpolar. El RAW y las mediciones no cambian.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="189" />
      <source>Remove crop</source>
      <comment>framing.remove_crop</comment>
      <translation>Quitar recorte</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="172" />
      <source>↶ Rotate 90° left</source>
      <comment>framing.rotate_left</comment>
      <translation>↶ Girar 90° izquierda</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="173" />
      <source>Rotate 90° right ↷</source>
      <comment>framing.rotate_right</comment>
      <translation>Girar 90° derecha ↷</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="129" />
      <source>Framed size: {width} × {height} px</source>
      <comment>framing.size</comment>
      <translation>Tamaño encuadrado: {width} × {height} px</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="188" />
      <source>Swap width/height</source>
      <comment>framing.swap</comment>
      <translation>Intercambiar ancho/alto</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/framing.py" line="160" />
      <source>Turn added to the capture: {degrees}° clockwise</source>
      <comment>framing.turn</comment>
      <translation>Giro añadido a la captura: {degrees}° horario</translation>
    </message>
  </context>
  <context>
    <name>FunctionWorker</name>
    <message>
      <location filename="../../src/scientific_raw/gui/workers.py" line="35" />
      <source>Not enough disk space. Free some space or choose another temporary directory in Options → Preferences.</source>
      <comment>worker.err_disk_full</comment>
      <translation>No hay espacio suficiente en disco. Libere espacio o elija otro directorio temporal en Opciones → Preferencias.</translation>
    </message>
  </context>
  <context>
    <name>GuiState</name>
    <message>
      <location filename="../../src/scientific_raw/gui/state.py" line="196" />
      <source>CFA radius must be a non-negative even integer</source>
      <comment>state.err_cfa_radius</comment>
      <translation>El radio CFA debe ser un entero par no negativo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/state.py" line="211" />
      <source>Selectivity h must be between 0.1 and 4</source>
      <comment>state.err_h_range</comment>
      <translation>La selectividad h debe estar entre 0.1 y 4</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/state.py" line="226" />
      <source>Invalid noise source</source>
      <comment>state.err_noise_source</comment>
      <translation>Origen de ruido no válido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/state.py" line="219" />
      <source>RAW patch size must be an odd integer between 1 and 31</source>
      <comment>state.err_patch_size</comment>
      <translation>El tamaño de parche RAW debe ser un entero impar entre 1 y 31</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/state.py" line="177" />
      <source>Invalid sharpening settings: {error}</source>
      <comment>state.err_sharpen_settings</comment>
      <translation>Ajustes de enfoque no válidos: {error}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/state.py" line="268" />
      <source>Each manual sigma must be between 0 and 1</source>
      <comment>state.err_sigma_range</comment>
      <translation>Cada sigma manual debe estar entre 0 y 1</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/state.py" line="248" />
      <source>Manual signal range must be increasing and non-negative</source>
      <comment>state.err_signal_range</comment>
      <translation>El rango de señal manual debe ser creciente y no negativo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/state.py" line="207" />
      <source>Strength must be between 0 and 1</source>
      <comment>state.err_strength_range</comment>
      <translation>La fuerza debe estar entre 0 y 1</translation>
    </message>
  </context>
  <context>
    <name>HfpService</name>
    <message>
      <location filename="../../src/scientific_raw/gui/hfp_service.py" line="49" />
      <source>Select sRGB, Adobe RGB, or ProPhoto RGB in Export</source>
      <comment>hfp.err_color_space</comment>
      <translation>Selecciona sRGB, Adobe RGB o ProPhoto RGB en Salida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/hfp_service.py" line="53" />
      <source>Select a full-resolution demosaicing for HFP</source>
      <comment>hfp.err_demosaicing</comment>
      <translation>Selecciona un demosaicing de resolución completa para HFP</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/hfp_service.py" line="67" />
      <source>CFA-NLM requires float64 precision</source>
      <comment>hfp.err_float64_required</comment>
      <translation>CFA-NLM requiere precisión float64</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/hfp_service.py" line="44" />
      <source>Load a RAW file before generating preview</source>
      <comment>hfp.err_load_raw</comment>
      <translation>Carga un archivo RAW antes de generar la vista previa</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/hfp_service.py" line="146" />
      <source>Develop did not produce a three-channel RGB image</source>
      <comment>hfp.err_not_rgb</comment>
      <translation>El revelado no produjo una imagen RGB de tres canales</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/hfp_service.py" line="58" />
      <source>Preview requires a JSON or DCP calibration profile</source>
      <comment>hfp.err_profile_required</comment>
      <translation>La vista previa requiere un JSON o perfil DCP de calibración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/hfp_service.py" line="123" />
      <source>RAW file changed since inspection; reload it</source>
      <comment>hfp.err_raw_changed</comment>
      <translation>El archivo RAW cambió desde la inspección; recárgalo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/hfp_service.py" line="105" />
      <source>Review the checks and select a compatible calibration.</source>
      <comment>hfp.msg_blocked_action</comment>
      <translation>Revisa las comprobaciones y selecciona una calibración compatible.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/hfp_service.py" line="98" />
      <source>HFP blocked: calibration is incompatible with capture in Calibrated (scientific) mode.</source>
      <comment>hfp.msg_blocked_strict</comment>
      <translation>HFP bloqueada: calibración incompatible con la captura en modo Calibrated (científico).</translation>
    </message>
  </context>
  <context>
    <name>HistogramWidget</name>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/histogram_widget.py" line="166" />
      <source>Luminance</source>
      <comment>histogram.channel_combo.opt_luminance</comment>
      <translation>Luminancia</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/histogram_widget.py" line="187" />
      <source>Histogram of the HFP view in its export color space</source>
      <comment>histogram.hfp_button.tooltip</comment>
      <translation>Histograma de la vista HFP en su espacio de exportación</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/histogram_widget.py" line="194" />
      <source>Percentage of out-of-range samples (&lt;0: out-of-gamut / negative; &gt;1: highlight clipping)</source>
      <comment>histogram.range_label.tooltip</comment>
      <translation>Porcentaje de muestras fuera de rango (&lt;0: fuera de gamut / negativo; &gt;1: recorte de luces)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/histogram_widget.py" line="211" />
      <source>Linear</source>
      <comment>histogram.scale_combo.opt_linear</comment>
      <translation>Lineal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/histogram_widget.py" line="201" />
      <source>Histogram color space / tone curve (Linear or output gamma/TRC corrected)</source>
      <comment>histogram.scale_combo.tooltip</comment>
      <translation>Espacio de color / curva tonal del histograma (Lineal o gamma/TRC de salida corregido)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/histogram_widget.py" line="180" />
      <source>Run CFA measurement first</source>
      <comment>histogram.scope_button.tooltip_need_cfa</comment>
      <translation>Realice primero Medir CFA</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/histogram_widget.py" line="174" />
      <source>Toggle between full-image histogram and measured patches</source>
      <comment>histogram.scope_button.tooltip_toggle</comment>
      <translation>Alternar entre histograma de la imagen completa y de los parches medidos</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/histogram_widget.py" line="171" />
      <source>Full image</source>
      <comment>histogram.scope_full_image</comment>
      <translation>Imagen completa</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/histogram_widget.py" line="169" />
      <source>Selection</source>
      <comment>histogram.scope_selection</comment>
      <translation>Selección</translation>
    </message>
  </context>
  <context>
    <name>InputCalibrationSection</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="682" />
      <source>compatible</source>
      <comment>input.binding_compatible</comment>
      <translation>compatible</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="677" />
      <source>matching model (conditional)</source>
      <comment>input.binding_conditional</comment>
      <translation>modelo coincidente (condicional)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="680" />
      <source>incompatible model</source>
      <comment>input.binding_incompatible</comment>
      <translation>modelo incompatible</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="683" />
      <source>not applicable</source>
      <comment>input.binding_not_applicable</comment>
      <translation>no aplicable</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="681" />
      <source>unverified model</source>
      <comment>input.binding_unverified</comment>
      <translation>modelo sin verificar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="250" />
      <source>Download</source>
      <comment>input.catalog_download</comment>
      <translation>Descargar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="268" />
      <source>Downloaded on {date}</source>
      <comment>input.catalog_downloaded</comment>
      <translation>Descargados el {date}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="274" />
      <source>Update failed: {reason}. The downloaded copy is kept.</source>
      <comment>input.catalog_failed</comment>
      <translation>No se pudo actualizar: {reason}. Se conserva la copia descargada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="272" />
      <source>Not downloaded yet</source>
      <comment>input.catalog_missing</comment>
      <translation>Todavía no descargados</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="258" />
      <source>Load a RAW file first</source>
      <comment>input.catalog_no_camera</comment>
      <translation>Cargue primero un archivo RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="205" />
      <source>Offline</source>
      <comment>input.catalog_offline</comment>
      <translation>Sin red</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="210" />
      <source>Use only data already downloaded; never connect to the profile service.</source>
      <comment>input.catalog_offline.tooltip</comment>
      <translation>Usa solo los datos ya descargados; nunca conecta con el servicio de perfiles.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="186" />
      <source>Camera database: color, noise and lens data for the camera of the loaded RAW.</source>
      <comment>input.catalog_status.tooltip</comment>
      <translation>Base de cámaras: datos de color, ruido y objetivos para la cámara del RAW cargado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="248" />
      <source>Update</source>
      <comment>input.catalog_update</comment>
      <translation>Actualizar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="200" />
      <source>Download the camera profile data again. Only the camera make and model and the lens id are sent.</source>
      <comment>input.catalog_update.tooltip</comment>
      <translation>Vuelve a descargar los datos del perfil de la cámara. Solo se envían la marca, el modelo y el id del objetivo.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="260" />
      <source>Updating camera data…</source>
      <comment>input.catalog_updating</comment>
      <translation>Actualizando los datos de cámara…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="184" />
      <source>DB:</source>
      <comment>input.db_lbl</comment>
      <translation>BD:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="183" />
      <source>Load DCP profile</source>
      <comment>input.dcp_btn.tooltip</comment>
      <translation>Cargar perfil DCP</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="461" />
      <source>Select CAL manifest</source>
      <comment>input.dlg_select_cal</comment>
      <translation>Seleccionar manifiesto CAL</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="494" />
      <source>Select DCP profile</source>
      <comment>input.dlg_select_dcp</comment>
      <translation>Seleccionar perfil DCP</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="358" />
      <source>Select RAW image</source>
      <comment>input.dlg_select_raw</comment>
      <translation>Seleccionar imagen RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="626" />
      <source>Calibration incompatible with camera in Calibrated (scientific) mode: {reasons}</source>
      <comment>input.err_incompatible_strict</comment>
      <translation>Calibración incompatible con la cámara en modo Calibrated (científico): {reasons}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="463" />
      <source>CAL manifest (*.cal);;All files (*.*)</source>
      <comment>input.filter_cal</comment>
      <translation>Manifiesto CAL (*.cal);;Todos (*.*)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="739" />
      <source>No RAW or profile loaded.</source>
      <comment>input.info_label</comment>
      <translation>Sin RAW ni perfil cargado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="179" />
      <source>Load CAL manifest</source>
      <comment>input.manifest_btn.tooltip</comment>
      <translation>Cargar manifiesto CAL</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="198" />
      <source>Fine Tuning</source>
      <comment>input.mode_combo.opt_fine_tuning</comment>
      <translation>Fine Tuning</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="195" />
      <source>Calibrated (scientific)</source>
      <comment>input.mode_combo.opt_strict</comment>
      <translation>Calibrated (científico)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="192" />
      <source>Mode:</source>
      <comment>input.mode_lbl</comment>
      <translation>Modo:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="43" />
      <source>unknown</source>
      <comment>input.msg_unknown</comment>
      <translation>desconocido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="181" />
      <source>Optional DCP profile (*.dcp)...</source>
      <comment>input.placeholder_dcp_path</comment>
      <translation>Perfil DCP opcional (*.dcp)...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="177" />
      <source>CAL manifest (*.cal)...</source>
      <comment>input.placeholder_manifest_path</comment>
      <translation>Manifiesto CAL (*.cal)...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="173" />
      <source>Select RAW file...</source>
      <comment>input.placeholder_raw_path</comment>
      <translation>Seleccionar archivo RAW...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="175" />
      <source>Load RAW image</source>
      <comment>input.raw_btn.tooltip</comment>
      <translation>Cargar imagen RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="695" />
      <source>CAL from this capture (SHA-256)</source>
      <comment>input.sha_compatible</comment>
      <translation>CAL de esta captura (SHA-256)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="698" />
      <source>CAL from another capture (SHA-256)</source>
      <comment>input.sha_incompatible</comment>
      <translation>CAL de otra captura (SHA-256)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="701" />
      <source>Source capture unverified</source>
      <comment>input.sha_unverified</comment>
      <translation>Captura origen sin verificar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="475" />
      <source>CAL selected: {filename}</source>
      <comment>input.status_cal_selected</comment>
      <translation>CAL seleccionado: {filename}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="504" />
      <source>{filename} is not loaded: the CAL already carries this profile.</source>
      <comment>input.status_dcp_included</comment>
      <translation>No se carga {filename}: el CAL ya lleva este perfil.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="514" />
      <source>DCP selected: {filename}</source>
      <comment>input.status_dcp_selected</comment>
      <translation>DCP seleccionado: {filename}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="390" />
      <source>Inspecting {filename}...</source>
      <comment>input.status_inspecting</comment>
      <translation>Inspeccionando {filename}...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="728" />
      <source>Calibration: validation error</source>
      <comment>input.summary_cal_error</comment>
      <translation>Calibración: error de validación</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="730" />
      <source>Calibration: pending validation or unavailable</source>
      <comment>input.summary_cal_pending</comment>
      <translation>Calibración: validación pendiente o no disponible</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="659" />
      <source>ISO: {iso} | Time: {time} | f/: {fnum}</source>
      <comment>input.summary_capture_meta</comment>
      <translation>ISO: {iso} | Tiempo: {time} | f/: {fnum}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="711" />
      <source>Metadata: {ok} match · {diff} differ · {unv} unverified</source>
      <comment>input.summary_metadata_counts</comment>
      <translation>Metadatos: {ok} coinciden · {diff} difieren · {unv} sin verificar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="723" />
      <source>Metadata: unverified</source>
      <comment>input.summary_metadata_unverified</comment>
      <translation>Metadatos: sin verificar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="687" />
      <source>Active color: {source} · {binding}</source>
      <comment>input.summary_profile</comment>
      <translation>Color activo: {source} · {binding}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="674" />
      <source>Camera database</source>
      <comment>input.summary_source_catalog</comment>
      <translation>Base de cámaras</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="370" />
      <source>Inspecting RAW</source>
      <comment>input.task_inspecting_raw</comment>
      <translation>Inspeccionando RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="383" />
      <source>Inspecting RAW...</source>
      <comment>input.task_inspecting_raw_ellipsis</comment>
      <translation>Inspeccionando RAW...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="561" />
      <source>Validating calibration</source>
      <comment>input.task_validating_cal</comment>
      <translation>Validando calibración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="574" />
      <source>Validating calibration...</source>
      <comment>input.task_validating_cal_ellipsis</comment>
      <translation>Validando calibración...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="522" />
      <source>CAL removed: a session uses a CAL or a DCP, and the DCP was loaded. Its lens and noise data go with it.</source>
      <comment>input.warn_cal_removed</comment>
      <translation>CAL retirado: la sesión usa un CAL o un DCP, y se ha cargado el DCP. Sus datos de lente y ruido se retiran con él.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="445" />
      <source>Could not search for CAL: {error}</source>
      <comment>input.warn_cal_search</comment>
      <translation>No se pudo buscar CAL: {error}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="432" />
      <source>{filename} was found beside the RAW and not loaded: a DCP is loaded. Load that CAL to use it instead.</source>
      <comment>input.warn_cal_skipped</comment>
      <translation>Se encontró {filename} junto al RAW y no se ha cargado: hay un DCP cargado. Cargue ese CAL si quiere usarlo en su lugar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="322" />
      <source>Chart adjustments disabled: they were measured with another color source.</source>
      <comment>input.warn_chart_disabled</comment>
      <translation>Ajustes de carta desactivados: se midieron con otro origen de color.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="482" />
      <source>DCP removed: a session uses a CAL or a DCP, and the CAL was loaded.</source>
      <comment>input.warn_dcp_removed</comment>
      <translation>DCP retirado: la sesión usa un CAL o un DCP, y se ha cargado el CAL.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="374" />
      <source>Another task is running; please wait until it finishes.</source>
      <comment>input.warn_task_busy</comment>
      <translation>Hay otra tarea en curso; espere a que termine.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/input_calibration.py" line="337" />
      <source>White balance set to camera: the chosen source has no neutral of its own.</source>
      <comment>input.warn_wb_camera</comment>
      <translation>Balance de blancos cambiado a cámara: el origen elegido no tiene neutral propio.</translation>
    </message>
  </context>
  <context>
    <name>KnowledgeAuthDialog</name>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="210" />
      <source>Apply retention policy to current session</source>
      <comment>auth_dialog.apply_retention_btn</comment>
      <translation>Aplicar política de retención a la sesión actual</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="179" />
      <source>Auto (per user)</source>
      <comment>auth_dialog.channel_combo.opt_auto</comment>
      <translation>Automático (según usuario)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="176" />
      <source>Preferred channel:</source>
      <comment>auth_dialog.channel_label</comment>
      <translation>Canal preferido:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="221" />
      <source>Close</source>
      <comment>auth_dialog.close_btn</comment>
      <translation>Cerrar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="164" />
      <source>Server credentials</source>
      <comment>auth_dialog.creds_group</comment>
      <translation>Credenciales de servidor</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="435" />
      <source>Authentication failed: {detail}</source>
      <comment>auth_dialog.err_auth_failed</comment>
      <translation>Error de autenticación: {detail}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="405" />
      <source>Enter username and password before signing in.</source>
      <comment>auth_dialog.err_missing_credentials</comment>
      <translation>Introduce usuario y contraseña antes de iniciar sesión.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="386" />
      <source>Server check error: {detail}</source>
      <comment>auth_dialog.err_server_check</comment>
      <translation>Error comprobando servidor: {detail}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="350" />
      <source>Unknown error.</source>
      <comment>auth_dialog.err_unknown</comment>
      <translation>Error desconocido.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="492" />
      <source>Verification failed: {detail}</source>
      <comment>auth_dialog.err_verify_failed</comment>
      <translation>Error verificando: {detail}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="217" />
      <source>Check server</source>
      <comment>auth_dialog.health_btn</comment>
      <translation>Comprobar servidor</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="156" />
      <source>Sign in to the Metron CSK API to authorize the application and its local MCP agent to query scientific foundations, protocols, regulatory audits, UI help, and diagnostic rules.</source>
      <comment>auth_dialog.intro_label</comment>
      <translation>Inicia sesión contra la API de Metron CSK para autorizar a la aplicación y a su agente MCP local a consultar fundamentos científicos, protocolos, auditorías normativas, ayuda UI y reglas de diagnóstico.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="218" />
      <source>Sign in</source>
      <comment>auth_dialog.login_btn</comment>
      <translation>Iniciar sesión</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="220" />
      <source>Sign out</source>
      <comment>auth_dialog.logout_btn</comment>
      <translation>Cerrar sesión</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="303" />
      <source>unlimited</source>
      <comment>auth_dialog.msg_no_limit</comment>
      <translation>sin límite</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="301" />
      <source>per JWT</source>
      <comment>auth_dialog.msg_per_jwt</comment>
      <translation>según JWT</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="327" />
      <source>Re-enter your password to renew the token.</source>
      <comment>auth_dialog.msg_reenter_password</comment>
      <translation>Vuelve a introducir tu contraseña para renovar el token.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="307" />
      <source>Token: {token_preview} | Expires: {expires} (local policy: {ttl})</source>
      <comment>auth_dialog.msg_token_details</comment>
      <translation>Token: {token_preview} | Expira: {expires} (política local: {ttl})</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="338" />
      <source>The local MCP agent cannot query Knowledge DB until you sign in.</source>
      <comment>auth_dialog.msg_unauthenticated_hint</comment>
      <translation>El agente MCP local no podrá consultar Knowledge DB hasta iniciar sesión.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="172" />
      <source>Password:</source>
      <comment>auth_dialog.password_label</comment>
      <translation>Contraseña:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="185" />
      <source>Keep persistent token on disk across application sessions</source>
      <comment>auth_dialog.persist_chk</comment>
      <translation>Mantener token persistente en disco entre sesiones de la aplicación</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="174" />
      <source>password</source>
      <comment>auth_dialog.placeholder_password</comment>
      <translation>contraseña</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="170" />
      <source>username</source>
      <comment>auth_dialog.placeholder_username</comment>
      <translation>usuario</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="182" />
      <source>Token persistence and expiry</source>
      <comment>auth_dialog.retention_group</comment>
      <translation>Persistencia y caducidad de token</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="166" />
      <source>Metron CSK API server:</source>
      <comment>auth_dialog.server_url_label</comment>
      <translation>Servidor Metron CSK API:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="419" />
      <source>Authenticating against /v1/auth/login...</source>
      <comment>auth_dialog.status_authenticating</comment>
      <translation>Autenticando contra /v1/auth/login...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="365" />
      <source>Checking connectivity to /v1/health...</source>
      <comment>auth_dialog.status_checking_health</comment>
      <translation>Comprobando conectividad contra /v1/health...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="287" />
      <source>Signed in as '{username}' (role: {role}, client: {client_id}, env: {channel}).</source>
      <comment>auth_dialog.status_connected</comment>
      <translation>Conectado como '{username}' (rol: {role}, cliente: {client_id}, entorno: {channel}).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="319" />
      <source>Session expired for '{username}'.</source>
      <comment>auth_dialog.status_expired</comment>
      <translation>Sesión caducada para '{username}'.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="216" />
      <source>Session status</source>
      <comment>auth_dialog.status_group</comment>
      <translation>Estado de sesión</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="376" />
      <source>Server OK | env={env} | release={release_id}</source>
      <comment>auth_dialog.status_server_ok</comment>
      <translation>Servidor OK | env={env} | release={release_id}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="481" />
      <source>Token valid on server (/v1/auth/me): user={user} | client={client} | env={env}</source>
      <comment>auth_dialog.status_token_valid</comment>
      <translation>Token válido en servidor (/v1/auth/me): usuario={user} | cliente={client} | entorno={env}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="335" />
      <source>Not signed in.</source>
      <comment>auth_dialog.status_unauthenticated</comment>
      <translation>No autenticado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="466" />
      <source>Verifying token against /v1/auth/me...</source>
      <comment>auth_dialog.status_verifying</comment>
      <translation>Verificando token contra /v1/auth/me...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="207" />
      <source>Expire after N days</source>
      <comment>auth_dialog.ttl_mode_combo.opt_days</comment>
      <translation>Caducar a los N días</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="204" />
      <source>Expire after N hours</source>
      <comment>auth_dialog.ttl_mode_combo.opt_hours</comment>
      <translation>Caducar a las N horas</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="197" />
      <source>No local limit (per server JWT)</source>
      <comment>auth_dialog.ttl_mode_combo.opt_server</comment>
      <translation>Sin límite local (según JWT del servidor)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="192" />
      <source>Optional local expiry:</source>
      <comment>auth_dialog.ttl_mode_label</comment>
      <translation>Caducidad local opcional:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="168" />
      <source>Username:</source>
      <comment>auth_dialog.username_label</comment>
      <translation>Usuario:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="219" />
      <source>Verify token</source>
      <comment>auth_dialog.verify_btn</comment>
      <translation>Verificar token</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/knowledge_auth_dialog.py" line="153" />
      <source>Authentication — Metron CSK (API)</source>
      <comment>auth_dialog.window_title</comment>
      <translation>Autenticación — Metron CSK (API)</translation>
    </message>
  </context>
  <context>
    <name>LcaControls</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="179" />
      <source>Aberration applied ✓</source>
      <comment>optics.aberration_apply.applied</comment>
      <translation>Aberración aplicada ✓</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="178" />
      <source>Apply aberration</source>
      <comment>optics.aberration_apply.apply</comment>
      <translation>Aplicar aberración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="177" />
      <source>Estimate aberration</source>
      <comment>optics.aberration_apply.estimate</comment>
      <translation>Estimar aberración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="185" />
      <source>Apply the aberration correction to preview and export; click again to turn it off.</source>
      <comment>optics.aberration_apply.tooltip_apply</comment>
      <translation>Aplica la corrección de aberración a la vista previa y a la exportación; pulse de nuevo para desactivarla.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="180" />
      <source>Estimate the aberration from the image; nothing is applied yet.</source>
      <comment>optics.aberration_apply.tooltip_est</comment>
      <translation>Estima la aberración a partir de la imagen; todavía no se aplica nada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="286" />
      <source>Load a RAW file and choose a source first.</source>
      <comment>optics.aberration_apply.tooltip_unavailable</comment>
      <translation>Cargue primero un archivo RAW y elija un origen.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="291" />
      <source>Turn the aberration correction off and clear its values and estimate.</source>
      <comment>optics.aberration_reset.tooltip</comment>
      <translation>Desactiva la corrección de aberración y borra sus valores y la estimación.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="415" />
      <source>Estimated values; edit them from here.</source>
      <comment>optics.lca.adjusting</comment>
      <translation>Valores estimados; edítelos desde aquí.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="558" />
      <source>Analyzing…</source>
      <comment>optics.lca.analyzing_values</comment>
      <translation>Analizando…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="162" />
      <source>Blue:</source>
      <comment>optics.lca.blue_1</comment>
      <translation>Azul:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="163" />
      <source>Blue r³:</source>
      <comment>optics.lca.blue_3</comment>
      <translation>Azul r³:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="164" />
      <source>Blue r⁵:</source>
      <comment>optics.lca.blue_5</comment>
      <translation>Azul r⁵:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="505" />
      <source>Loaded as an approximation; edit it from here.</source>
      <comment>optics.lca.copied</comment>
      <translation>Cargado como aproximación; edítelo desde aquí.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="486" />
      <source>Estimated from the image ({status})</source>
      <comment>optics.lca.estimated</comment>
      <translation>Estimado de la imagen ({status})</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="480" />
      <source>Estimating…</source>
      <comment>optics.lca.estimating</comment>
      <translation>Estimando…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="328" />
      <source>Load a RAW file first</source>
      <comment>optics.lca.need_raw</comment>
      <translation>Cargue primero un archivo RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="520" />
      <source>No valid estimate ({status}); nothing changed.</source>
      <comment>optics.lca.no_estimate</comment>
      <translation>Sin estimación válida ({status}); no se ha cambiado nada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="159" />
      <source>Red:</source>
      <comment>optics.lca.red_1</comment>
      <translation>Rojo:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="160" />
      <source>Red r³:</source>
      <comment>optics.lca.red_3</comment>
      <translation>Rojo r³:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="161" />
      <source>Red r⁵:</source>
      <comment>optics.lca.red_5</comment>
      <translation>Rojo r⁵:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="367" />
      <source>Analyzing the image…</source>
      <comment>optics.lca.result.analyzing</comment>
      <translation>Analizando la imagen…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="369" />
      <source>The image could not be analyzed: {error}</source>
      <comment>optics.lca.result.error</comment>
      <translation>No se ha podido analizar la imagen: {error}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="379" />
      <source>Found at the farthest corner: red {red} px, blue {blue} px.</source>
      <comment>optics.lca.result.found</comment>
      <translation>Encontrado en la esquina más alejada: rojo {red} px, azul {blue} px.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="385" />
      <source>In the preview.</source>
      <comment>optics.lca.result.in_image</comment>
      <translation>En la vista previa.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="321" />
      <source>Taken from the lens data and applied after demosaicing; it is not measured on this image.</source>
      <comment>optics.lca.result.lens_data</comment>
      <translation>Procede de los datos de la lente y se aplica después del demosaicing; no se mide en esta imagen.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="345" />
      <source>Edge error (RMS): R {r_before} → {r_after} px, B {b_before} → {b_after} px.</source>
      <comment>optics.lca.result.manual</comment>
      <translation>Error en los bordes (RMS): R {r_before} → {r_after} px, B {b_before} → {b_after} px.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="340" />
      <source>Edges measured, but there is no before and after to compare ({status}).</source>
      <comment>optics.lca.result.no_comparison</comment>
      <translation>Bordes medidos, pero no hay un antes y un después que comparar ({status}).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="333" />
      <source>These values are not analyzed yet: press Analyze values.</source>
      <comment>optics.lca.result.not_analyzed</comment>
      <translation>Estos valores aún no están analizados: pulse Analizar valores.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="361" />
      <source>Not estimated yet: press Estimate aberration.</source>
      <comment>optics.lca.result.not_estimated</comment>
      <translation>Sin estimar todavía: pulse Estimar aberración.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="387" />
      <source>Not applied yet.</source>
      <comment>optics.lca.result.not_in_image</comment>
      <translation>Aún sin aplicar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="373" />
      <source>No correction from this image ({status}): it stays unchanged.</source>
      <comment>optics.lca.result.nothing</comment>
      <translation>Esta imagen no da ninguna corrección ({status}): queda sin cambios.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="168" />
      <source>Radial shift at the farthest corner, from the corrected position to where it is read.</source>
      <comment>optics.lca.term.tooltip</comment>
      <translation>Desplazamiento radial en la esquina más alejada, desde la posición corregida hasta donde se lee.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="174" />
      <source>Advanced terms</source>
      <comment>optics.lca_advanced</comment>
      <translation>Términos avanzados</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="191" />
      <source>Analyze values</source>
      <comment>optics.lca_analyze</comment>
      <translation>Analizar valores</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="193" />
      <source>Measure the edges of the image before and after these values.</source>
      <comment>optics.lca_analyze.tooltip</comment>
      <translation>Medir los bordes de la imagen antes y después de estos valores.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="201" />
      <source>Load .cal</source>
      <comment>optics.lca_copy_cal</comment>
      <translation>Cargar .cal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="200" />
      <source>Load profile</source>
      <comment>optics.lca_copy_profile</comment>
      <translation>Cargar perfil</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="143" />
      <source>Automatic</source>
      <comment>optics.lca_mode.opt_auto</comment>
      <translation>Automática</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="145" />
      <source>.cal</source>
      <comment>optics.lca_mode.opt_cal</comment>
      <translation>.cal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="146" />
      <source>Manual</source>
      <comment>optics.lca_mode.opt_manual</comment>
      <translation>Manual</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="142" />
      <source>Off</source>
      <comment>optics.lca_mode.opt_off</comment>
      <translation>Desactivada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="144" />
      <source>Lens profile</source>
      <comment>optics.lca_mode.opt_profile</comment>
      <translation>Perfil de lente</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="151" />
      <source>Lens profile needs a lens chosen above. Automatic and Manual need bilinear or Malvar demosaicing.</source>
      <comment>optics.lca_mode.tooltip</comment>
      <translation>Perfil de lente necesita un objetivo elegido arriba. Automática y Manual necesitan demosaico bilineal o Malvar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="138" />
      <source>Source:</source>
      <comment>optics.lca_mode_lbl</comment>
      <translation>Origen:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="175" />
      <source>px at the corner</source>
      <comment>optics.lca_unit</comment>
      <translation>px en la esquina</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lca_controls.py" line="199" />
      <source>Show analysis</source>
      <comment>optics.lca_view</comment>
      <translation>Ver análisis</translation>
    </message>
  </context>
  <context>
    <name>LensManualControls</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="109" />
      <source>Centre X:</source>
      <comment>optics.manual.center_x</comment>
      <translation>Centro X:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="110" />
      <source>Centre Y:</source>
      <comment>optics.manual.center_y</comment>
      <translation>Centro Y:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="234" />
      <source>Profile loaded; edit it from here.</source>
      <comment>optics.manual.copied</comment>
      <translation>Perfil cargado; edítelo desde aquí.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="104" />
      <source>Distortion k1:</source>
      <comment>optics.manual.k1</comment>
      <translation>Distorsión k1:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="105" />
      <source>Distortion k2:</source>
      <comment>optics.manual.k2</comment>
      <translation>Distorsión k2:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="106" />
      <source>Distortion k3:</source>
      <comment>optics.manual.k3</comment>
      <translation>Distorsión k3:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="107" />
      <source>Tangential p1:</source>
      <comment>optics.manual.p1</comment>
      <translation>Tangencial p1:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="108" />
      <source>Tangential p2:</source>
      <comment>optics.manual.p2</comment>
      <translation>Tangencial p2:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="111" />
      <source>Scale:</source>
      <comment>optics.manual.scale</comment>
      <translation>Escala:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="116" />
      <source>Radii are relative to the half diagonal. k1 below zero corrects barrel distortion; falloff below zero brightens the corners.</source>
      <comment>optics.manual.tooltip</comment>
      <translation>Los radios son relativos a la semidiagonal. k1 por debajo de cero corrige barril; una caída por debajo de cero aclara las esquinas.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="112" />
      <source>Falloff r²:</source>
      <comment>optics.manual.vig_1</comment>
      <translation>Caída r²:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="113" />
      <source>Falloff r⁴:</source>
      <comment>optics.manual.vig_2</comment>
      <translation>Caída r⁴:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="128" />
      <source>A chart is placed: the preview shows vignetting only. Clear it to see the geometry.</source>
      <comment>optics.manual_chart_notice</comment>
      <translation>Hay una carta colocada: la vista previa muestra solo el viñeteado. Quítela para ver la geometría.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="125" />
      <source>Load .cal</source>
      <comment>optics.manual_copy_cal</comment>
      <translation>Cargar .cal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="126" />
      <source>Load profile</source>
      <comment>optics.manual_copy_catalog</comment>
      <translation>Cargar perfil</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/lens_manual_controls.py" line="124" />
      <source>Show grid</source>
      <comment>optics.manual_grid</comment>
      <translation>Mostrar cuadrícula</translation>
    </message>
  </context>
  <context>
    <name>LoupeDialog</name>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="520" />
      <source>Cancel</source>
      <comment>loupe.cancel_button</comment>
      <translation>Cancelar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="512" />
      <source>Sharpness controls apply at once. After changing any other development setting, the image has to be developed again.</source>
      <comment>loupe.hint</comment>
      <translation>Los controles de Nitidez se aplican al momento. Si cambia cualquier otro ajuste del revelado, hay que volver a revelar la imagen.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="466" />
      <source>Pixels changed: {percent} %</source>
      <comment>loupe.info.changed</comment>
      <translation>Píxeles modificados: {percent} %</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="458" />
      <source>Crop {width}×{height} px at x={left}, y={top}</source>
      <comment>loupe.info.crop</comment>
      <translation>Recorte de {width}×{height} px en x={left}, y={top}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="479" />
      <source>Shown in sRGB, one image pixel per screen pixel.</source>
      <comment>loupe.info.display</comment>
      <translation>Mostrado en sRGB, un píxel de imagen por píxel de pantalla.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="472" />
      <source>Noise estimated from the image only: textured areas may be left as they are.</source>
      <comment>loupe.info.no_model</comment>
      <translation>Ruido estimado solo de la imagen: las zonas con textura pueden quedar como están.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="463" />
      <source>Without sharpening.</source>
      <comment>loupe.info.original</comment>
      <translation>Sin enfoque.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="510" />
      <source>Show without sharpening</source>
      <comment>loupe.original</comment>
      <translation>Mostrar sin enfoque</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="353" />
      <source>Development cancelled.</source>
      <comment>loupe.status.cancelled</comment>
      <translation>Revelado cancelado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="345" />
      <source>There is no developed image yet.</source>
      <comment>loupe.status.empty</comment>
      <translation>Todavía no hay una imagen revelada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="334" />
      <source>Developing the image…</source>
      <comment>loupe.status.running</comment>
      <translation>Revelando la imagen…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="338" />
      <source>Noise reduction on the CPU can take minutes. With a compatible GPU, choose it in Options &gt; Compute device.</source>
      <comment>loupe.status.slow</comment>
      <translation>La reducción de ruido en CPU puede tardar minutos. Si hay una GPU compatible, elíjala en Opciones &gt; Dispositivo de cálculo.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="348" />
      <source>Another development setting changed: this crop is out of date.</source>
      <comment>loupe.status.stale</comment>
      <translation>Ha cambiado otro ajuste del revelado: este recorte está desactualizado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="509" />
      <source>Sharpness loupe (100%)</source>
      <comment>loupe.title</comment>
      <translation>Lupa de enfoque (100 %)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/loupe_dialog.py" line="519" />
      <source>Develop again</source>
      <comment>loupe.update_button</comment>
      <translation>Revelar de nuevo</translation>
    </message>
  </context>
  <context>
    <name>MainWindow</name>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="162" />
      <source>Active tasks: {tasks}</source>
      <comment>agent.active_tasks</comment>
      <translation>Tareas activas: {tasks}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="370" />
      <source>Active tasks: none</source>
      <comment>agent.active_tasks_none</comment>
      <translation>Tareas activas: ninguna</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="163" />
      <source>none</source>
      <comment>agent.none</comment>
      <translation>ninguna</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="152" />
      <source>Failed</source>
      <comment>agent.status.failed</comment>
      <translation>Fallida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="150" />
      <source>Finished</source>
      <comment>agent.status.finished</comment>
      <translation>Finalizada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="140" />
      <source>Started</source>
      <comment>agent.status.started</comment>
      <translation>Iniciada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/tasks.py" line="251" />
      <source>Batch {status}: {ok} succeeded, {skip} skipped, {fail} failed.</source>
      <comment>batch.log_finished</comment>
      <translation>Lote {status}: {ok} completados, {skip} omitidos, {fail} fallidos.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/tasks.py" line="225" />
      <source>Batch job started ({batch_id}).</source>
      <comment>batch.log_started</comment>
      <translation>Lote iniciado ({batch_id}).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/tasks.py" line="231" />
      <source>Batch Error</source>
      <comment>batch.start_error_title</comment>
      <translation>Error de lote</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="682" />
      <source>Cancel</source>
      <comment>batch.status_cancel_btn</comment>
      <translation>Cancelar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="681" />
      <source>Details</source>
      <comment>batch.status_details_btn</comment>
      <translation>Detalles</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/tasks.py" line="277" />
      <source>Batch {status}: {completed}/{total}</source>
      <comment>batch.status_done_fmt</comment>
      <translation>Lote {status}: {completed}/{total}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/tasks.py" line="271" />
      <source>Batch: {completed}/{total}{current}</source>
      <comment>batch.status_running_fmt</comment>
      <translation>Lote: {completed}/{total}{current}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="236" />
      <source>Image or chart changed during detection; result discarded.</source>
      <comment>chart.detect.discarded</comment>
      <translation>La imagen o carta cambió durante la detección; resultado descartado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="304" />
      <source>Detection error</source>
      <comment>chart.detect.error_generic</comment>
      <translation>Error de detección</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="307" />
      <source>Detection error: {detail}</source>
      <comment>chart.detect.error_status</comment>
      <translation>Error de detección: {detail}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="312" />
      <source>Automatic chart detection error: {detail}</source>
      <comment>chart.detect.error_warning</comment>
      <translation>Error en detección automática de carta: {detail}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="259" />
      <source>Detected {count} charts. Adjust the ROI manually.</source>
      <comment>chart.detect.multiple</comment>
      <translation>Se detectaron {count} cartas. Ajuste el ROI manualmente.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="135" />
      <source>Load a preview before detecting the chart</source>
      <comment>chart.detect.need_preview</comment>
      <translation>Cargue una preview antes de detectar la carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="194" />
      <source>Detection without a valid chart</source>
      <comment>chart.detect.no_valid_chart</comment>
      <translation>Detección sin una carta válida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="245" />
      <source>Could not find the ColorChecker chart in the image.</source>
      <comment>chart.detect.not_found_msg</comment>
      <translation>No se ha podido encontrar la carta ColorChecker en la imagen.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="253" />
      <source>Chart not found</source>
      <comment>chart.detect.not_found_title</comment>
      <translation>Carta no encontrada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="143" />
      <source>Automatic detection requires ColorChecker Classic.</source>
      <comment>chart.detect.requires_classic</comment>
      <translation>La detección automática requiere ColorChecker Classic.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="174" />
      <source>Searching for ColorChecker chart…</source>
      <comment>chart.detect.searching</comment>
      <translation>Buscando carta ColorChecker…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="290" />
      <source>ColorChecker Classic chart detected automatically; verify the ROI before measuring.</source>
      <comment>chart.detect.success_log</comment>
      <translation>Carta ColorChecker Classic detectada automáticamente; revise el ROI antes de medir.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="159" />
      <source>Detecting chart</source>
      <comment>chart.detect.task_name</comment>
      <translation>Detectando carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="170" />
      <source>Detecting chart…</source>
      <comment>chart.detect.task_progress</comment>
      <translation>Detectando carta…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="230" />
      <source>Another task is in progress; wait for it to finish.</source>
      <comment>chart.diag.msg_task_busy</comment>
      <translation>Hay otra tarea en curso; espere a que termine.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="223" />
      <source>Calculating tone</source>
      <comment>chart.diag.task_tone</comment>
      <translation>Calculando tono</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="221" />
      <source>Calculating white balance</source>
      <comment>chart.diag.task_wb</comment>
      <translation>Calculando balance de blancos</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="654" />
      <source>Not recommended: it worsens the predicted global ΔE00 ({before:.3f} → {after:.3f} over {count} patches).</source>
      <comment>chart.diag.tone_predicted_worse</comment>
      <translation>No recomendado: empeora el ΔE00 global predicho ({before:.3f} → {after:.3f} en {count} parches).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="358" />
      <source>Lens geometry is now hidden in the preview; place or detect the chart again</source>
      <comment>chart.lens_geometry_hold</comment>
      <translation>La geometría del objetivo se ha ocultado en la vista previa; coloque o detecte la carta de nuevo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="636" />
      <source>provisional preview RGB and Lab</source>
      <comment>chart.measure.detail_rgb_lab</comment>
      <translation>RGB y Lab provisionales de preview</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="638" />
      <source>provisional camera RGB; Lab unavailable</source>
      <comment>chart.measure.detail_rgb_only</comment>
      <translation>RGB de cámara provisional; Lab no disponible</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="455" />
      <source>Cannot measure: {detail}</source>
      <comment>chart.measure.failed</comment>
      <translation>No se puede medir: {detail}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="629" />
      <source>{count} patches measured; DN and provisional preview color, saturation not excluded.</source>
      <comment>chart.measure.log</comment>
      <translation>{count} parches medidos; DN y color provisional de preview, sin excluir saturación.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="528" />
      <source>Select a calibration JSON or CGATS</source>
      <comment>chart.measure.need_cal_or_cgats</comment>
      <translation>Seleccione un JSON de calibración o CGATS</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="378" />
      <source>Load an up-to-date preview and place a compatible chart</source>
      <comment>chart.measure.need_preview</comment>
      <translation>Cargue una preview actualizada y sitúe una carta compatible</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="515" />
      <source>No profile: Lab unavailable</source>
      <comment>chart.measure.no_profile_lab</comment>
      <translation>Sin perfil: Lab no disponible</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="645" />
      <source>{count} patches measured; {detail}.</source>
      <comment>chart.measure.status</comment>
      <translation>{count} parches medidos; {detail}.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="386" />
      <source>Measuring chart</source>
      <comment>chart.measure.task_name</comment>
      <translation>Midiendo carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="401" />
      <source>Measuring chart and computing results…</source>
      <comment>chart.measure.task_progress</comment>
      <translation>Midiendo carta y calculando resultados…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="82" />
      <source>The ROI has changed; measure again.</source>
      <comment>chart.msg_roi_changed</comment>
      <translation>La ROI ha cambiado; vuelva a medir.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="356" />
      <source>{count} patches; cyan: catalog neutral; yellow: readout (60 % per side). Unverified.</source>
      <comment>chart.regions.summary</comment>
      <translation>{count} parches; cian: neutro del cat?logo; amarillo: lectura (60 % por lado). Sin verificar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="94" />
      <source>Select a chart from the catalog</source>
      <comment>chart.select_from_catalog</comment>
      <translation>Seleccione una carta del catálogo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="90" />
      <source>Calibrated (scientific) mode active: switch Mode to «Fine Tuning» in 1. Input &amp; Calibration to apply.</source>
      <comment>chart.strict_blocked</comment>
      <translation>Modo «Calibrated (científico)» activo: cambie Modo a «Fine Tuning» en 1. Entrada y Calibración para aplicar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="79" />
      <source>Calibrated (scientific) mode: chart adjustments disabled (candidates preserved).</source>
      <comment>chart.strict_disabled</comment>
      <translation>Modo Calibrated (científico): ajustes de carta desactivados (candidatos conservados).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="170" />
      <source>Tone curve or gain requires a candidate and Fine Tuning mode</source>
      <comment>chart.tone.require_candidate</comment>
      <translation>La curva o ganancia tonal requiere un candidato y modo Fine Tuning</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="126" />
      <source>Chart WB requires a candidate and Fine Tuning mode</source>
      <comment>chart.wb.require_candidate</comment>
      <translation>El WB de carta requiere un candidato y modo Fine Tuning</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/tasks.py" line="168" />
      <source>A batch is running and will be cancelled.</source>
      <comment>close.batch_running</comment>
      <translation>Hay un lote en curso y se cancelará.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/tasks.py" line="161" />
      <source>An export is running and may be left unfinished.</source>
      <comment>close.export_running</comment>
      <translation>Hay una exportación en curso y puede quedar sin terminar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/tasks.py" line="180" />
      <source>Close anyway?</source>
      <comment>close.question</comment>
      <translation>¿Cerrar de todos modos?</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/tasks.py" line="179" />
      <source>Work in progress</source>
      <comment>close.title</comment>
      <translation>Trabajo en curso</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/menus.py" line="199" />
      <source>Compute device: CPU.</source>
      <comment>compute.log_cpu</comment>
      <translation>Dispositivo de cálculo: CPU.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/menus.py" line="186" />
      <source>Compute device: GPU, {name}.</source>
      <comment>compute.log_gpu</comment>
      <translation>Dispositivo de cálculo: GPU, {name}.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/menus.py" line="192" />
      <source>Compute device: CPU, because no compatible GPU was detected ({reason}).</source>
      <comment>compute.log_no_gpu</comment>
      <translation>Dispositivo de cálculo: CPU, porque no se ha detectado ninguna GPU compatible ({reason}).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="381" />
      <source>Clear console</source>
      <comment>console.clear</comment>
      <translation>Borrar consola</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="377" />
      <source>Agent</source>
      <comment>console.tab.agent</comment>
      <translation>Agente</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="360" />
      <source>Execution log</source>
      <comment>console.tab.log</comment>
      <translation>Registro de ejecución</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="363" />
      <source>Scientific warnings ({count})</source>
      <comment>console.tab.warnings</comment>
      <translation>Advertencias científicas ({count})</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="436" />
      <source>Warning: {message}</source>
      <comment>console.warning_prefix</comment>
      <translation>Advertencia: {message}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="435" />
      <source>Could not export</source>
      <comment>detail.export.failed</comment>
      <translation>No se pudo exportar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="402" />
      <source>Detail analysis (*.json)</source>
      <comment>detail.export.filter</comment>
      <translation>Análisis de detalle (*.json)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="439" />
      <source>Detail analysis saved: {path}</source>
      <comment>detail.export.ok</comment>
      <translation>Análisis de detalle guardado: {path}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="415" />
      <source>Replace {files}?</source>
      <comment>detail.export.overwrite</comment>
      <translation>¿Sustituir {files}?</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="400" />
      <source>Export detail analysis</source>
      <comment>detail.export.title</comment>
      <translation>Exportar análisis de detalle</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="323" />
      <source>Another task is running</source>
      <comment>detail.task_busy</comment>
      <translation>Hay otra tarea en curso</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="319" />
      <source>Analyzing detail</source>
      <comment>detail.task_name</comment>
      <translation>Analizando detalle</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="537" />
      <source>switch Mode to «Fine Tuning» in 1. Input &amp; Calibration to apply.</source>
      <comment>diag.hint_switch_mode</comment>
      <translation>cambie Modo a «Fine Tuning» en 1. Entrada y Calibración para poder aplicar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="429" />
      <source>First measure the chart with a compatible profile and reference</source>
      <comment>diag.measure_first</comment>
      <translation>Primero mida la carta con perfil y referencia compatibles</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="381" />
      <source>Diagnostics returned no valid candidate</source>
      <comment>diag.no_valid_candidate</comment>
      <translation>Diagnóstico sin candidato válido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="589" />
      <source>Candidate curve: {levels} levels, measured range [{y0}, {y1}]; explicit proportional extrapolation; {hint} Linear RAW assumed and final demosaicing unverified.</source>
      <comment>diag.tone.curve_note</comment>
      <translation>Curva candidata: {levels} niveles, intervalo medido [{y0}, {y1}]; extrapolación proporcional explícita; {hint} RAW lineal supuesto y demosaicing final no verificados.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="602" />
      <source>Candidate curve unavailable: {reason}.</source>
      <comment>diag.tone.curve_unavailable</comment>
      <translation>Curva candidata no disponible: {reason}.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="407" />
      <source>Disable tone adjustment and re-measure before recalculating</source>
      <comment>diag.tone.disable_first</comment>
      <translation>Desactive el ajuste tonal y vuelva a medir antes de recalcularlo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="531" />
      <source>enable «Apply Tone» in Fine Tuning mode.</source>
      <comment>diag.tone.hint_calibrated</comment>
      <translation>active «Aplicar Tonal» en modo Fine Tuning.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="626" />
      <source>Provisional tone diagnostics: gain {gain}; RMSE Y {rmse_before} → {rmse_after}; {count} patches. Not applied; saturation and final render unverified. Candidate curve unavailable: {reason}.</source>
      <comment>diag.tone.provisional</comment>
      <translation>Diagnóstico tonal provisional: ganancia {gain}; RMSE Y {rmse_before} → {rmse_after}; {count} parches. No aplicada; saturación y revelado final sin verificar. Curva candidata no disponible: {reason}.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="564" />
      <source>Selected model: scalar gain ({gain}×); {hint} Linear RAW assumed and final demosaicing unverified.</source>
      <comment>diag.tone.scalar_note</comment>
      <translation>Modelo seleccionado: ganancia escalar ({gain}×); {hint} RAW lineal supuesto y demosaicing final no verificados.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="516" />
      <source>Tone diagnostics (CFA float64, L* cauchy): gain {gain}; RMSE Y {rmse_before} → {rmse_after}; {used_count} patches used, {rejected_count} excluded. Not applied; saturation excluded and final render unverified.</source>
      <comment>diag.tone.summary</comment>
      <translation>Diagnóstico tonal (CFA float64, L* cauchy): ganancia {gain}; RMSE Y {rmse_before} → {rmse_after}; {used_count} parches utilizados, {rejected_count} excluidos. No aplicada; saturación excluida y revelado final sin verificar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="619" />
      <source>Tone diagnostics unavailable: {detail}</source>
      <comment>diag.tone.unavailable_detail</comment>
      <translation>Diagnóstico tonal no disponible: {detail}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="439" />
      <source>Tone diagnostics unavailable: missing reference or neutral sequence</source>
      <comment>diag.tone.unavailable_ref</comment>
      <translation>Diagnóstico tonal no disponible: falta referencia o secuencia neutral</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="421" />
      <source>Updating preview; wait for it to finish before diagnosing</source>
      <comment>diag.wait_preview</comment>
      <translation>Actualizando preview; espere a que termine antes de diagnosticar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="865" />
      <source>Candidate neutral {neutral}; {used_count} patches used, {rejected_count} excluded; search bounds 0.1×–10× initial neutral; robust soft_l1 loss and tapered weight in shadows (Y&lt;0.18). Assumes linear RAW and scalar black level, unverified; {hint} Not validated with final demosaicing.</source>
      <comment>diag.wb.candidate_note</comment>
      <translation>Neutral candidato {neutral}; {used_count} parches utilizados, {rejected_count} excluidos; límites de búsqueda 0,1×–10× el neutral inicial; pérdida robusta soft_l1 y ponderación atenuada en sombras (Y&lt;0,18). Asume RAW lineal y negro escalar, sin verificar; {hint} No validado con demosaicing final.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="682" />
      <source>Disable candidate WB and re-measure before recalculating</source>
      <comment>diag.wb.disable_first</comment>
      <translation>Desactive el WB candidato y vuelva a medir antes de recalcularlo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="853" />
      <source>enable «Apply WB» to apply in Fine Tuning mode.</source>
      <comment>diag.wb.hint_calibrated</comment>
      <translation>active «Aplicar WB» para aplicar en modo Fine Tuning.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="729" />
      <source>WB unavailable: at least two matched neutral patches are required</source>
      <comment>diag.wb.need_two_patches</comment>
      <translation>WB no disponible: se necesitan al menos dos parches neutrales asociados</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="879" />
      <source>Not recommended: global ΔE00 {mean_before} → {mean_after} (max {max_before} → {max_after} across {count} patches).</source>
      <comment>diag.wb.not_recommended</comment>
      <translation>No recomendado: ΔE00 global {mean_before} → {mean_after} (máx. {max_before} → {max_after} en {count} parches).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="740" />
      <source>Provisional WB diagnostics: mean Δa* {da}, mean Δb* {db}; {count} patches.</source>
      <comment>diag.wb.provisional</comment>
      <translation>Diagnóstico WB provisional: Δa* medio {da}, Δb* medio {db}; {count} parches.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="895" />
      <source>WB candidate unavailable: {exc}. Not applied.</source>
      <comment>diag.wb.unavailable_reason</comment>
      <translation>Candidato WB no disponible: {exc}. No aplicado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart_tuning.py" line="714" />
      <source>WB unavailable: missing reference or neutral sequence</source>
      <comment>diag.wb.unavailable_ref</comment>
      <translation>WB no disponible: falta referencia o secuencia neutral</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="347" />
      <source>Scientific console &amp; warnings</source>
      <comment>dock.console.title</comment>
      <translation>Consola científica y advertencias</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="991" />
      <source>Scientific RAW Error</source>
      <comment>error.dialog_title</comment>
      <translation>Error en Scientific RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="980" />
      <source>Error: {message}</source>
      <comment>error.log_prefix</comment>
      <translation>Error: {message}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="987" />
      <source>Error: {detail}</source>
      <comment>error.status_prefix</comment>
      <translation>Error: {detail}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="984" />
      <source>Unknown error</source>
      <comment>error.unknown</comment>
      <translation>Error desconocido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="126" />
      <source>HFP (stale)</source>
      <comment>hfp.button.stale</comment>
      <translation>HFP (obsoleta)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="206" />
      <source>Stale preview
New HFP has not been generated.</source>
      <comment>hfp.canvas.not_generated</comment>
      <translation>Vista previa obsoleta
La nueva HFP no se ha generado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="128" />
      <source>Stale preview
Settings changed. Generate a new High-Fidelity Preview.</source>
      <comment>hfp.canvas.stale</comment>
      <translation>Vista previa obsoleta
La configuración ha cambiado. Genera una nueva High-Fidelity Preview.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="184" />
      <source>Generating High-Fidelity Preview…</source>
      <comment>hfp.status.generating</comment>
      <translation>Generando High-Fidelity Preview…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="161" />
      <source>Generating High-Fidelity Preview</source>
      <comment>hfp.task.name</comment>
      <translation>Generando High-Fidelity Preview</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="173" />
      <source>Generating High-Fidelity Preview…</source>
      <comment>hfp.task.progress</comment>
      <translation>Generando High-Fidelity Preview…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="108" />
      <source>High quality: {width}×{height} px · {demosaicing} · {precision} · {working_space} · assumed sRGB display</source>
      <comment>hfp.zoom.status</comment>
      <translation>Alta calidad: {width}×{height} px · {demosaicing} · {precision} · {working_space} · pantalla sRGB asumida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="228" />
      <source>no limit</source>
      <comment>kb.expires_never</comment>
      <translation>sin límite</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="210" />
      <source>[Knowledge DB] Signed out.</source>
      <comment>kb.signed_out</comment>
      <translation>[Knowledge DB] Sesión cerrada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="219" />
      <source>Server: {server}
Role: {role} | Visibilities: {vis}
Expires: {expires}</source>
      <comment>kb.tooltip.authenticated</comment>
      <translation>Servidor: {server}
Rol: {role} | Visibilidades: {vis}
Expira: {expires}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="236" />
      <source>Token has expired; sign in again.</source>
      <comment>kb.tooltip.expired</comment>
      <translation>El token ha caducado; vuelve a autenticarte.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="248" />
      <source>Sign in via AI Agent (MCP) -&gt; Knowledge DB Authentication...</source>
      <comment>kb.tooltip.unauthenticated</comment>
      <translation>Inicia sesión desde Agente IA (MCP) -&gt; Autenticación Knowledge DB...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="511" />
      <source>Calibration: source={source}, binding={binding}, integrity={integrity}</source>
      <comment>log.calibration_summary</comment>
      <translation>Calibración: fuente={source}, vinculación={binding}, integridad={integrity}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="508" />
      <source>No calibration selected.</source>
      <comment>log.no_calibration</comment>
      <translation>Sin calibración seleccionada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="455" />
      <source>Parameter {name}: {old!r} → {new!r}</source>
      <comment>log.param_changed</comment>
      <translation>Parámetro {name}: {old!r} → {new!r}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="260" />
      <source>Loupe: image developed in {seconds} s.</source>
      <comment>loupe.log_ready</comment>
      <translation>Lupa: imagen revelada en {seconds} s.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="239" />
      <source>Another task is running</source>
      <comment>loupe.task_busy</comment>
      <translation>Hay otra tarea en curso</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="235" />
      <source>Preparing the 100% loupe</source>
      <comment>loupe.task_name</comment>
      <translation>Preparando la lupa al 100 %</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="265" />
      <source>[MCP] Client configuration copied to clipboard:
{text}</source>
      <comment>mcp.config_copied</comment>
      <translation>[MCP] Configuración de cliente copiada al portapapeles:
{text}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="175" />
      <source>[MCP Error] Could not start MCP server: {exc}</source>
      <comment>mcp.start_error</comment>
      <translation>[MCP Error] No se pudo iniciar el servidor MCP: {exc}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="705" />
      <source>AI Agent (MCP)</source>
      <comment>menu.agent</comment>
      <translation>Agente IA (MCP)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="711" />
      <source>Clear agent highlights</source>
      <comment>menu.agent.clear_highlights</comment>
      <translation>Limpiar resaltados del agente</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="714" />
      <source>Copy MCP client JSON configuration</source>
      <comment>menu.agent.copy_config</comment>
      <translation>Copiar configuración JSON para cliente MCP</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="709" />
      <source>Follow agent</source>
      <comment>menu.agent.follow</comment>
      <translation>Seguir al agente</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="717" />
      <source>Knowledge DB Authentication...</source>
      <comment>menu.agent.kb_auth</comment>
      <translation>Autenticación Knowledge DB...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="720" />
      <source>Sign out of Knowledge DB</source>
      <comment>menu.agent.kb_logout</comment>
      <translation>Cerrar sesión Knowledge DB</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="707" />
      <source>Enable local MCP server</source>
      <comment>menu.agent.mcp_toggle</comment>
      <translation>Activar servidor MCP local</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="665" />
      <source>File</source>
      <comment>menu.file</comment>
      <translation>Archivo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="674" />
      <source>Process and Export…</source>
      <comment>menu.file.export</comment>
      <translation>Procesar y exportar…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="672" />
      <source>Load recipe…</source>
      <comment>menu.file.load_recipe</comment>
      <translation>Cargar receta…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="670" />
      <source>Open RAW…</source>
      <comment>menu.file.open_raw</comment>
      <translation>Abrir RAW…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="675" />
      <source>Quit</source>
      <comment>menu.file.quit</comment>
      <translation>Salir</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="671" />
      <source>Recent RAW files</source>
      <comment>menu.file.recent</comment>
      <translation>RAW recientes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/menus.py" line="108" />
      <source>Clear list</source>
      <comment>menu.file.recent.clear</comment>
      <translation>Vaciar lista</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="673" />
      <source>Save recipe…</source>
      <comment>menu.file.save_recipe</comment>
      <translation>Guardar receta…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="283" />
      <source>Options</source>
      <comment>menu.options</comment>
      <translation>Opciones</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/menus.py" line="160" />
      <source>Compute device</source>
      <comment>menu.options.compute</comment>
      <translation>Dispositivo de cálculo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/menus.py" line="172" />
      <source>CPU</source>
      <comment>menu.options.compute.cpu</comment>
      <translation>CPU</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/menus.py" line="163" />
      <source>GPU: {name} ({memory} GB)</source>
      <comment>menu.options.compute.gpu</comment>
      <translation>GPU: {name} ({memory} GB)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/menus.py" line="169" />
      <source>GPU: none compatible detected</source>
      <comment>menu.options.compute.no_gpu</comment>
      <translation>GPU: no se ha detectado ninguna compatible</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="286" />
      <source>Preferences…</source>
      <comment>menu.options.preferences</comment>
      <translation>Preferencias…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="292" />
      <source>Tools</source>
      <comment>menu.tools</comment>
      <translation>Herramientas</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="295" />
      <source>Batch Processing...</source>
      <comment>menu.tools.batch</comment>
      <translation>Procesamiento por lotes...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="388" />
      <source>View</source>
      <comment>menu.view</comment>
      <translation>Vista</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="392" />
      <source>Scientific console &amp; warnings</source>
      <comment>menu.view.console</comment>
      <translation>Consola científica y advertencias</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="397" />
      <source>Language</source>
      <comment>menu.view.language</comment>
      <translation>Idioma</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="129" />
      <source>Computing CFA statistics for the neutral scale…</source>
      <comment>noise.eval.computing</comment>
      <translation>Calculando estadísticas CFA de la escala neutral…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="76" />
      <source>Noise reduction applies only in Fine Tuning mode.</source>
      <comment>noise.eval.enable_denoise</comment>
      <translation>La reducción de ruido solo se aplica en modo Fine Tuning.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="142" />
      <source>Missing sensor-noise-core; install the local package packages/sensor-noise-core in the application environment to evaluate noise.</source>
      <comment>noise.eval.missing_core</comment>
      <translation>Falta sensor-noise-core; instale el paquete local packages/sensor-noise-core en el entorno de la aplicación para evaluar ruido.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="61" />
      <source>Place and measure a chart with an identified neutral sequence.</source>
      <comment>noise.eval.need_chart</comment>
      <translation>Sitúe y mida una carta con secuencia neutral identificada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="91" />
      <source>Another task is running</source>
      <comment>noise.eval.task_busy</comment>
      <translation>Hay otra tarea en curso</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="87" />
      <source>Evaluating chart noise</source>
      <comment>noise.eval.task_name</comment>
      <translation>Evaluando ruido de carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/analysis.py" line="95" />
      <source>Evaluating chart noise…</source>
      <comment>noise.eval.task_progress</comment>
      <translation>Evaluando ruido de carta…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="908" />
      <source>Browse…</source>
      <comment>prefs.browse</comment>
      <translation>Examinar…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="948" />
      <source>Wait for running jobs to finish before changing the directory</source>
      <comment>prefs.temp_dir.busy_error</comment>
      <translation>Espere a que terminen los trabajos antes de cambiar el directorio</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="931" />
      <source>Temporary directory</source>
      <comment>prefs.temp_dir.dialog_title</comment>
      <translation>Directorio temporal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="944" />
      <source>Select a temporary directory</source>
      <comment>prefs.temp_dir.empty_error</comment>
      <translation>Seleccione un directorio temporal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="913" />
      <source>Working files are stored in application-specific subfolders.</source>
      <comment>prefs.temp_dir.info</comment>
      <translation>Los archivos de trabajo se guardan en subcarpetas propias de la aplicación.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="911" />
      <source>Temporary directory:</source>
      <comment>prefs.temp_dir.label</comment>
      <translation>Directorio temporal:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="965" />
      <source>Temporary directory: {directory} · free: {free_bytes} bytes</source>
      <comment>prefs.temp_dir.updated</comment>
      <translation>Directorio temporal: {directory} · libre: {free_bytes} bytes</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="904" />
      <source>Options</source>
      <comment>prefs.title</comment>
      <translation>Opciones</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="472" />
      <source>BaselineExposure is unavailable or ambiguous for this camera. It has been turned off; the preview will be regenerated without it.</source>
      <comment>preview.baseline_unavailable_disabled</comment>
      <translation>BaselineExposure no está disponible o es ambiguo para esta cámara. Se ha desactivado; la vista previa se volverá a generar sin aplicarlo.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="551" />
      <source>LCA not in the preview</source>
      <comment>preview.lca.analysis_only</comment>
      <translation>LCA fuera de la vista previa</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="547" />
      <source>LCA applied</source>
      <comment>preview.lca.applied</comment>
      <translation>LCA aplicada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="545" />
      <source>LCA disabled</source>
      <comment>preview.lca.disabled</comment>
      <translation>LCA desactivada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="549" />
      <source>(local evidence)</source>
      <comment>preview.lca.local_evidence</comment>
      <translation>(evidencia local)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="555" />
      <source>no diagnostics</source>
      <comment>preview.lca.no_diagnostics</comment>
      <translation>sin diagnóstico</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="553" />
      <source>LCA not applied ({status})</source>
      <comment>preview.lca.not_applied</comment>
      <translation>LCA no aplicada ({status})</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="531" />
      <source>Preview computed on: {backend}</source>
      <comment>preview.log.backend</comment>
      <translation>Previsualización calculada en: {backend}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="561" />
      <source>Preview completed: {w}×{h} px; fraction &lt; 0: {below}, fraction &gt; 1: {above}; {lca}</source>
      <comment>preview.log.completed</comment>
      <translation>Vista previa completada: {w}×{h} px; fracción &lt; 0: {below}, fracción &gt; 1: {above}; {lca}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="404" />
      <source>Fast preview requested: RAW={raw_name}, WB={wb_mode}, exposure={ev} EV; algorithm=superpixel</source>
      <comment>preview.log.requested</comment>
      <translation>Vista previa rápida solicitada: RAW={raw_name}, WB={wb_mode}, exposición={ev} EV; algoritmo=superpixel</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="373" />
      <source>Updating preview; re-measurement pending...</source>
      <comment>preview.remeasure_pending</comment>
      <translation>Actualizando preview; remedición pendiente...</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="378" />
      <source>Settings changed; please re-measure.</source>
      <comment>preview.settings_changed</comment>
      <translation>La configuración ha cambiado; vuelva a medir.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="569" />
      <source>Preview updated: {lca}.</source>
      <comment>preview.status.updated</comment>
      <translation>Vista previa actualizada: {lca}.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="394" />
      <source>Generating preview</source>
      <comment>preview.task_name</comment>
      <translation>Generando vista previa</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="399" />
      <source>Generating preview…</source>
      <comment>preview.task_progress</comment>
      <translation>Generando vista previa…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="384" />
      <source>Updating preview…</source>
      <comment>preview.updating</comment>
      <translation>Actualizando vista previa…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="516" />
      <source>Fast preview (superpixel): {w}×{h} px · {lca}</source>
      <comment>preview.zoom.status</comment>
      <translation>Preview rápida (superpixel): {w}×{h} px · {lca}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/menus.py" line="115" />
      <source>The file no longer exists: {path}</source>
      <comment>recent.missing</comment>
      <translation>El archivo ya no existe: {path}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="73" />
      <source>Calibration</source>
      <comment>recipe.audit.calibration</comment>
      <translation>Calibración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="72" />
      <source>Capture</source>
      <comment>recipe.audit.capture</comment>
      <translation>Captura</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="136" />
      <source>Do you want to accept the differences and load the recipe for this image?</source>
      <comment>recipe.audit.confirm_question</comment>
      <translation>¿Desea asumir las diferencias y cargar la receta para esta imagen?</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="148" />
      <source>The crop of the recipe belongs to another sensor size and will not be applied.</source>
      <comment>recipe.audit.crop_other_size</comment>
      <translation>El recorte de la receta es de otro tamaño de sensor y no se aplicará.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="128" />
      <source>Evidence uses an unembedded external reference; charts will use the CAL reference.</source>
      <comment>recipe.audit.external_ref</comment>
      <translation>La evidencia usa una referencia externa no incluida; los gráficos usarán la referencia del CAL.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="92" />
      <source>  {field}: {status}
    Recipe: {left}
    Current: {right}</source>
      <comment>recipe.audit.mismatch</comment>
      <translation>  {field}: {status}
    Receta: {left}
    Actual: {right}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="81" />
      <source>  No session CAL available for comparison.</source>
      <comment>recipe.audit.no_session_cal</comment>
      <translation>  No hay CAL de sesión para comparar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="120" />
      <source>Session CAL is not validated or has changed since validation.</source>
      <comment>recipe.audit.unvalidated_cal</comment>
      <translation>El CAL de sesión no está validado o ha cambiado desde su validación.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="112" />
      <source>Unit identity and illumination are not verified.</source>
      <comment>recipe.audit.unverified_identity</comment>
      <translation>La identidad de la unidad y la iluminación no están verificadas.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="105" />
      <source>The recipe has no CAL: only the camera model can be checked.</source>
      <comment>recipe.audit.without_cal</comment>
      <translation>La receta no lleva CAL: solo se puede comprobar el modelo de cámara.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="198" />
      <source>Previous recipe deactivated; load it again for the new RAW.</source>
      <comment>recipe.discarded</comment>
      <translation>La receta anterior se desactivó; vuelva a cargarla para el nuevo RAW.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="33" />
      <source>Recipe (*.recipe)</source>
      <comment>recipe.file_filter</comment>
      <translation>Receta (*.recipe)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="182" />
      <source>Also apply the crop, drawn on another image of this sensor size</source>
      <comment>recipe.load.apply_crop</comment>
      <translation>Aplicar también el recorte, dibujado sobre otra imagen de este tamaño de sensor</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="173" />
      <source>Confirm recipe load</source>
      <comment>recipe.load.confirm_title</comment>
      <translation>Confirmar carga de receta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="168" />
      <source>Could not load recipe</source>
      <comment>recipe.load.failed</comment>
      <translation>No se pudo cargar la receta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="63" />
      <source>Load recipe</source>
      <comment>recipe.load.title</comment>
      <translation>Cargar receta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="43" />
      <source>Could not save recipe</source>
      <comment>recipe.save.failed</comment>
      <translation>No se pudo guardar la receta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="47" />
      <source>Recipe saved: {path}</source>
      <comment>recipe.save.ok</comment>
      <translation>Receta guardada: {path}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/recipes.py" line="31" />
      <source>Save recipe</source>
      <comment>recipe.save.title</comment>
      <translation>Guardar receta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="286" />
      <source>Limit of 20 samples reached; clear samples to continue</source>
      <comment>sample.limit_reached</comment>
      <translation>Límite de 20 muestras; borre las muestras para continuar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="308" />
      <source>Cannot measure sample: {exc}</source>
      <comment>sample.measure_failed</comment>
      <translation>No se puede medir la muestra: {exc}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="268" />
      <source>Load an up-to-date preview to sample</source>
      <comment>sample.need_preview</comment>
      <translation>Cargue una preview actualizada para muestrear</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="314" />
      <source>Sample has no valid CFA cells</source>
      <comment>sample.no_cfa_cells</comment>
      <translation>Muestra sin celdas CFA válidas</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="277" />
      <source>No calibrated profile: Lab unavailable</source>
      <comment>sample.no_profile</comment>
      <translation>Sin perfil calibrado: Lab no disponible</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/preview.py" line="321" />
      <source>Lab D50 · preview
No.      L*       a*       b*
</source>
      <comment>sample.overlay_header</comment>
      <translation>Lab D50 · preview
Nº       L*       a*       b*
</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="260" />
      <source>Could not clean up a temporary session: {failure}</source>
      <comment>scratch.cleanup_failed</comment>
      <translation>No se pudo limpiar una sesión temporal: {failure}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="269" />
      <source>Temporary directory unavailable: {exc}</source>
      <comment>scratch.unavailable</comment>
      <translation>Directorio temporal no disponible: {exc}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="547" />
      <source>2. White Balance &amp; Color</source>
      <comment>section.color_wb.title</comment>
      <translation>2. Balance de Blancos y Color</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="565" />
      <source>4. Demosaicing</source>
      <comment>section.demosaicing.title</comment>
      <translation>4. Demosaicing</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="621" />
      <source>10. Output &amp; Export</source>
      <comment>section.export.title</comment>
      <translation>10. Salida y Exportación</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="601" />
      <source>8. Crop &amp; Rotate</source>
      <comment>section.framing.title</comment>
      <translation>8. Recortar y girar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="538" />
      <source>1. Input &amp; Calibration</source>
      <comment>section.input.title</comment>
      <translation>1. Entrada y Calibración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="583" />
      <source>6. Noise</source>
      <comment>section.noise.title</comment>
      <translation>6. Ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="574" />
      <source>5. Optics</source>
      <comment>section.optics.title</comment>
      <translation>5. Óptica</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="610" />
      <source>9. Precision &amp; Execution</source>
      <comment>section.precision.title</comment>
      <translation>9. Precisión y Ejecución</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="592" />
      <source>7. Sharpness</source>
      <comment>section.sharpness.title</comment>
      <translation>7. Nitidez</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="556" />
      <source>3. Tone-OECF</source>
      <comment>section.tone.title</comment>
      <translation>3. Tono-OECF</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="233" />
      <source>KB: Session expired</source>
      <comment>status.kb.expired</comment>
      <translation>KB: Sesión caducada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="245" />
      <source>KB: Not authenticated</source>
      <comment>status.kb.unauthenticated</comment>
      <translation>KB: No autenticado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="187" />
      <source>MCP: Active ({url})</source>
      <comment>status.mcp.active</comment>
      <translation>MCP: Activo ({url})</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="195" />
      <source>MCP: Active ({url}) · Last action: {tool_name}</source>
      <comment>status.mcp.active_tool</comment>
      <translation>MCP: Activo ({url}) · Última acción: {tool_name}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/agent_plane.py" line="107" />
      <source>MCP: Inactive</source>
      <comment>status.mcp.inactive</comment>
      <translation>MCP: Inactivo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="326" />
      <source>Ready. Load a RAW file to begin.</source>
      <comment>status.ready</comment>
      <translation>Listo. Carga un archivo RAW para comenzar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="231" />
      <source>Delta-E</source>
      <comment>tab.delta_e</comment>
      <translation>Delta-E</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="236" />
      <source>Detail</source>
      <comment>tab.detail</comment>
      <translation>Detalle</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="234" />
      <source>LCA</source>
      <comment>tab.lca</comment>
      <translation>LCA</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="229" />
      <source>Measurements</source>
      <comment>tab.measurements</comment>
      <translation>Mediciones</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="235" />
      <source>Noise</source>
      <comment>tab.noise</comment>
      <translation>Ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="232" />
      <source>OECF</source>
      <comment>tab.oecf</comment>
      <translation>OECF</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="219" />
      <source>Preview</source>
      <comment>tab.preview</comment>
      <translation>Preview</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="233" />
      <source>WB</source>
      <comment>tab.wb</comment>
      <translation>WB</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="164" />
      <source>Another task is running; please wait until it finishes.</source>
      <comment>task.busy</comment>
      <translation>Hay otra tarea en curso; espere a que termine.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="976" />
      <source>Task cancelled.</source>
      <comment>task.cancelled</comment>
      <translation>Tarea cancelada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/window_parts/chart.py" line="438" />
      <source>Result discarded: session changed</source>
      <comment>task.discarded</comment>
      <translation>Resultado descartado: la sesión ha cambiado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/main_window.py" line="123" />
      <source>Scientific RAW — Workbench</source>
      <comment>window.title</comment>
      <translation>Scientific RAW — Workbench</translation>
    </message>
  </context>
  <context>
    <name>MeasurementsTable</name>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="76" />
      <source>Cells</source>
      <comment>measurements.col_cells</comment>
      <translation>Celdas</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="65" />
      <source>Patch</source>
      <comment>measurements.col_patch</comment>
      <translation>Parche</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="82" />
      <source>ΔE00 — no comparison</source>
      <comment>measurements.delta_none</comment>
      <translation>ΔE00 — sin comparación</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="141" />
      <source>Provisional ΔE00 — mean: {mean:.3f} | max: {mx:.3f} | min: {mn:.3f} | {count}/{total} patches — {status}</source>
      <comment>measurements.delta_provisional</comment>
      <translation>ΔE00 provisional — media: {mean:.3f} | máx: {mx:.3f} | mín: {mn:.3f} | {count}/{total} parches — {status}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="157" />
      <source>ΔE00 unavailable — {status}</source>
      <comment>measurements.delta_unavailable</comment>
      <translation>ΔE00 no disponible — {status}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="118" />
      <source>Decoded RAW DN; linear {name} RGB and D50 Lab computed from superpixel preview XYZ mean (float32). Provisional; unverified against final develop. Saturation not excluded.</source>
      <comment>measurements.desc_calibrated</comment>
      <translation>DN decodificados del RAW; RGB lineal {name} y Lab D50 calculados desde la media XYZ de la preview superpixel (float32). Provisional; sin verificar respecto al revelado final. Saturación sin excluir.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="85" />
      <source>No measurements. Place the chart and click Measure CFA.</source>
      <comment>measurements.desc_empty</comment>
      <translation>Sin mediciones. Sitúe la carta y pulse Medir CFA.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="97" />
      <source>Measurements pending; click Measure CFA.</source>
      <comment>measurements.desc_pending</comment>
      <translation>Mediciones pendientes; pulse Medir CFA.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="128" />
      <source>Decoded RAW DN; camera linear RGB from superpixel preview, provisional. No profile: working RGB and Lab unavailable. Saturation not excluded.</source>
      <comment>measurements.desc_uncalibrated</comment>
      <translation>DN decodificados del RAW; RGB lineal de cámara desde la preview superpixel, provisional. Sin perfil: RGB de trabajo y Lab no disponibles. Saturación sin excluir.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="112" />
      <source>Reference unavailable</source>
      <comment>measurements.ref_unavailable</comment>
      <translation>Referencia no disponible</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/measurements_table.py" line="62" />
      <source>Linear RGB:</source>
      <comment>measurements.rgb_lbl</comment>
      <translation>RGB lineal:</translation>
    </message>
  </context>
  <context>
    <name>NoiseSection</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="263" />
      <source>RAW radius, expressed as an even integer.</source>
      <comment>noise.denoise_radius.tooltip</comment>
      <translation>Radio RAW, expresado como entero par.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="277" />
      <source>Evaluate on chart</source>
      <comment>noise.evaluate_button</comment>
      <translation>Evaluar en carta</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="275" />
      <source>Noise reduction applies only in Fine Tuning mode.</source>
      <comment>noise.mode_hint</comment>
      <translation>La reducción de ruido solo se aplica en modo Fine Tuning.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="279" />
      <source>Preview does not include denoising. The Noise tab shows the local chart test; develop applies the correction to the full image.</source>
      <comment>noise.note_label</comment>
      <translation>La vista previa no incluye reducción de ruido. La pestaña Ruido muestra el ensayo local sobre carta; el revelado aplica la corrección a toda la imagen.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="269" />
      <source>RAW block size, expressed as an odd integer.</source>
      <comment>noise.patch_size.tooltip</comment>
      <translation>Tamaño de bloque RAW, expresado como entero impar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="267" />
      <source>Block:</source>
      <comment>noise.patch_size_lbl</comment>
      <translation>Bloque:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="261" />
      <source>Radius:</source>
      <comment>noise.radius_lbl</comment>
      <translation>Radio:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="215" />
      <source>its noise data is not valid</source>
      <comment>noise.reason.invalid</comment>
      <translation>sus datos de ruido no son válidos</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="214" />
      <source>it has no noise data</source>
      <comment>noise.reason.no_block</comment>
      <translation>no tiene datos de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="225" />
      <source>no profile at this ISO</source>
      <comment>noise.reason.no_iso</comment>
      <translation>no hay perfil para este ISO</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="228" />
      <source>no profile for this sensor mode</source>
      <comment>noise.reason.no_mode</comment>
      <translation>no hay perfil para este modo de sensor</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="218" />
      <source>it has no noise model</source>
      <comment>noise.reason.no_model</comment>
      <translation>no tiene modelo de ruido</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="222" />
      <source>camera data not downloaded</source>
      <comment>noise.reason.not_downloaded</comment>
      <translation>datos de cámara no descargados</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="219" />
      <source>it was measured on another capture</source>
      <comment>noise.reason.other_capture</comment>
      <translation>se midió en otra captura</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="266" />
      <source>Selectivity:</source>
      <comment>noise.selectivity_lbl</comment>
      <translation>Selectividad:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="271" />
      <source>Signal</source>
      <comment>noise.signal_hdr</comment>
      <translation>Señal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="273" />
      <source>Max:</source>
      <comment>noise.signal_max_lbl</comment>
      <translation>Máx:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="272" />
      <source>Min:</source>
      <comment>noise.signal_min_lbl</comment>
      <translation>Mín:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="243" />
      <source>Automatic</source>
      <comment>noise.source.opt_auto</comment>
      <translation>Automático</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="247" />
      <source>Camera profile database</source>
      <comment>noise.source.opt_external</comment>
      <translation>Base de perfiles de cámara</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="245" />
      <source>.cal</source>
      <comment>noise.source.opt_manifest</comment>
      <translation>.cal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="250" />
      <source>Manual: sigma per phase</source>
      <comment>noise.source.opt_manual</comment>
      <translation>Manual: sigma por fase</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="253" />
      <source>Automatic uses a .cal measured on this capture and completes or replaces it with the camera data already downloaded; without either, no noise is removed.</source>
      <comment>noise.source.tooltip</comment>
      <translation>Automático usa un .cal medido en esta captura y lo completa o sustituye con los datos de cámara ya descargados; sin ninguno de los dos no se reduce ruido.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="260" />
      <source>Source:</source>
      <comment>noise.source_lbl</comment>
      <translation>Origen:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="202" />
      <source>The .cal does not identify the intercept b; Automatic takes it from the camera database.</source>
      <comment>noise.source_status.b_hint</comment>
      <translation>El .cal no identifica la ordenada b; Automático la toma de la base de datos de cámaras.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="190" />
      <source>.cal not usable: {reason}</source>
      <comment>noise.source_status.cal</comment>
      <translation>.cal no utilizable: {reason}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="196" />
      <source>Camera database not usable: {reason}</source>
      <comment>noise.source_status.database</comment>
      <translation>Base de datos de cámaras no utilizable: {reason}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/noise.py" line="265" />
      <source>Strength:</source>
      <comment>noise.strength_lbl</comment>
      <translation>Fuerza:</translation>
    </message>
  </context>
  <context>
    <name>OpticsSection</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="244" />
      <source>Distortion applied ✓</source>
      <comment>optics.distortion_apply.applied</comment>
      <translation>Distorsión aplicada ✓</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="242" />
      <source>Apply distortion</source>
      <comment>optics.distortion_apply.apply</comment>
      <translation>Aplicar distorsión</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="246" />
      <source>Apply distortion and vignetting to preview and export; click again to turn it off. While a chart is placed the preview keeps the captured geometry.</source>
      <comment>optics.distortion_apply.tooltip_apply</comment>
      <translation>Aplica la distorsión y el viñeteo a la vista previa y a la exportación; pulse de nuevo para desactivarlos. Mientras haya una carta colocada, la vista previa conserva la geometría capturada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="546" />
      <source>Choose a source first.</source>
      <comment>optics.distortion_apply.tooltip_unavailable</comment>
      <translation>Elija primero un origen.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="549" />
      <source>Turn distortion and vignetting off and restore the manual values.</source>
      <comment>optics.distortion_reset.tooltip</comment>
      <translation>Desactiva la distorsión y el viñeteo y restaura los valores manuales.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="259" />
      <source>.cal</source>
      <comment>optics.distortion_source.opt_cal</comment>
      <translation>.cal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="260" />
      <source>Manual</source>
      <comment>optics.distortion_source.opt_manual</comment>
      <translation>Manual</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="257" />
      <source>Off</source>
      <comment>optics.distortion_source.opt_off</comment>
      <translation>Desactivada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="258" />
      <source>Lens profile</source>
      <comment>optics.distortion_source.opt_profile</comment>
      <translation>Perfil de lente</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="253" />
      <source>Source:</source>
      <comment>optics.distortion_source_lbl</comment>
      <translation>Origen:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="690" />
      <source>Measured lens from the CAL</source>
      <comment>optics.lens.cal_profile</comment>
      <translation>Lente medida del CAL</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="691" />
      <source>Camera database profile</source>
      <comment>optics.lens.database_profile</comment>
      <translation>Perfil de base de datos</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="283" />
      <source>Distortion</source>
      <comment>optics.lens.distortion</comment>
      <translation>Distorsión</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="704" />
      <source>Full frame: moves up to {shift} px, brightens up to {gain} %</source>
      <comment>optics.lens.effect</comment>
      <translation>Toma completa: desplaza hasta {shift} px y aclara hasta un {gain} %</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="657" />
      <source>{count} lenses; {matches} match the EXIF name “{exif}”</source>
      <comment>optics.lens.loaded</comment>
      <translation>{count} objetivos; {matches} coinciden con el nombre EXIF «{exif}»</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="629" />
      <source>Loading lenses…</source>
      <comment>optics.lens.loading</comment>
      <translation>Cargando objetivos…</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="693" />
      <source>Set by hand</source>
      <comment>optics.lens.manual_profile</comment>
      <translation>Ajustado a mano</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="626" />
      <source>Load a RAW file first</source>
      <comment>optics.lens.need_raw</comment>
      <translation>Cargue primero un archivo RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="677" />
      <source>Image NOT corrected. {detail}</source>
      <comment>optics.lens.not_corrected</comment>
      <translation>Imagen SIN corregir. {detail}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="426" />
      <source>Load the catalogue first</source>
      <comment>optics.lens.not_loaded</comment>
      <translation>Cargue antes el catálogo</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="422" />
      <source>{count} lenses loaded — type to search</source>
      <comment>optics.lens.search_hint</comment>
      <translation>{count} objetivos cargados: escriba para buscar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="367" />
      <source>Chromatic aberration</source>
      <comment>optics.lens.tca</comment>
      <translation>Aberración cromática</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="284" />
      <source>Vignetting</source>
      <comment>optics.lens.vignetting</comment>
      <translation>Viñeteado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="277" />
      <source>Choose your lens; type part of its name to search.</source>
      <comment>optics.lens_combo.tooltip</comment>
      <translation>Elija su objetivo; escriba parte del nombre para buscar.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="235" />
      <source>Only lenses for {focal} mm</source>
      <comment>optics.lens_focal</comment>
      <translation>Solo objetivos para {focal} mm</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="265" />
      <source>Load lens profiles</source>
      <comment>optics.lens_load</comment>
      <translation>Cargar perfiles de lente</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="270" />
      <source>Asks the camera profile service; only the camera make and model are sent.</source>
      <comment>optics.lens_load.tooltip</comment>
      <translation>Consulta el servicio de perfiles de cámara; solo se envían la marca y el modelo de la cámara.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="387" />
      <source>the focal length of the capture is unknown</source>
      <comment>optics.reason.no_focal</comment>
      <translation>la focal de la captura es desconocida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="374" />
      <source>it has no lens</source>
      <comment>optics.reason.no_lens</comment>
      <translation>no tiene lente</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="390" />
      <source>camera data not downloaded</source>
      <comment>optics.reason.not_downloaded</comment>
      <translation>datos de cámara no descargados</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="375" />
      <source>it was not measured for RAW</source>
      <comment>optics.reason.not_for_raw</comment>
      <translation>no se midió para RAW</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="378" />
      <source>measured on another camera</source>
      <comment>optics.reason.other_camera</comment>
      <translation>medida en otra cámara</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="384" />
      <source>measured at another focal length</source>
      <comment>optics.reason.other_focal</comment>
      <translation>medida a otra focal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="381" />
      <source>measured at another image size</source>
      <comment>optics.reason.other_size</comment>
      <translation>medida con otro tamaño de imagen</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="340" />
      <source>.cal lens not usable: {reason}</source>
      <comment>optics.source_status.cal</comment>
      <translation>Lente del .cal no utilizable: {reason}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="346" />
      <source>Camera database not usable: {reason}</source>
      <comment>optics.source_status.database</comment>
      <translation>Base de datos de cámaras no utilizable: {reason}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="334" />
      <source>From the .cal: {lens}</source>
      <comment>optics.source_status.from_cal</comment>
      <translation>Del .cal: {lens}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="354" />
      <source>Not in this lens profile: {names}</source>
      <comment>optics.source_status.missing</comment>
      <translation>No está en este perfil de lente: {names}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="509" />
      <source>• Aberration: {source}</source>
      <comment>optics.summary.aberration</comment>
      <translation>• Aberración: {source}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="517" />
      <source>Manual aberration is all zero: it changes nothing yet.</source>
      <comment>optics.summary.aberration_zero</comment>
      <translation>La aberración manual está toda a cero: aún no cambia nada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="527" />
      <source>Export needs Bilinear or Malvar demosaicing for this aberration correction.</source>
      <comment>optics.summary.demosaicing</comment>
      <translation>La exportación necesita demosaicing Bilineal o Malvar para esta corrección de aberración.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="512" />
      <source>• Distortion and vignetting: {source}</source>
      <comment>optics.summary.distortion</comment>
      <translation>• Distorsión y viñeteado: {source}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="522" />
      <source>Manual distortion is neutral: it changes nothing yet.</source>
      <comment>optics.summary.distortion_zero</comment>
      <translation>La distorsión manual es neutra: aún no cambia nada.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="491" />
      <source>No correction selected: choose a source in Aberration or Distortion.</source>
      <comment>optics.summary.nothing</comment>
      <translation>Ninguna corrección seleccionada: elija un origen en Aberración o en Distorsión.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="502" />
      <source>applied</source>
      <comment>optics.summary.state_applied</comment>
      <translation>aplicada</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="503" />
      <source>not applied yet</source>
      <comment>optics.summary.state_pending</comment>
      <translation>sin aplicar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="474" />
      <source>Aberration</source>
      <comment>optics.tab_aberration</comment>
      <translation>Aberración</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/optics.py" line="475" />
      <source>Distortion</source>
      <comment>optics.tab_distortion</comment>
      <translation>Distorsión</translation>
    </message>
  </context>
  <context>
    <name>PrecisionExecSection</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/precision_exec.py" line="84" />
      <source>Compute device: CPU (change it in Options &gt; Compute device).</source>
      <comment>precision.note_device_cpu</comment>
      <translation>Dispositivo de cálculo: CPU (se cambia en Opciones &gt; Dispositivo de cálculo).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/precision_exec.py" line="71" />
      <source>Compute device: GPU, {name} (change it in Options &gt; Compute device).</source>
      <comment>precision.note_device_gpu</comment>
      <translation>Dispositivo de cálculo: GPU, {name} (se cambia en Opciones &gt; Dispositivo de cálculo).</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/precision_exec.py" line="77" />
      <source>With float64, color and bilinear or Malvar demosaicing run on the CPU; noise reduction still uses the GPU.</source>
      <comment>precision.note_float64_stages</comment>
      <translation>Con float64, el color y el demosaico bilineal o Malvar se calculan en la CPU; la reducción de ruido sigue usando la GPU.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/precision_exec.py" line="68" />
      <source>Preview always runs in fast float32.</source>
      <comment>precision.note_label</comment>
      <translation>La vista previa siempre se ejecuta en float32 rápido.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/precision_exec.py" line="59" />
      <source>float32 (production / lower RAM)</source>
      <comment>precision.precision_combo.opt_float32</comment>
      <translation>float32 (producción / menor RAM)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/precision_exec.py" line="51" />
      <source>float64 (scientific reference)</source>
      <comment>precision.precision_combo.opt_float64</comment>
      <translation>float64 (referencia científica)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/precision_exec.py" line="47" />
      <source>Precision:</source>
      <comment>precision.precision_lbl</comment>
      <translation>Precisión:</translation>
    </message>
  </context>
  <context>
    <name>PreviewCanvas</name>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/preview_canvas.py" line="410" />
      <source>Invalid chart aspect ratio</source>
      <comment>preview_canvas.err_invalid_aspect</comment>
      <translation>Relación de aspecto de carta no válida</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/preview_canvas.py" line="431" />
      <source>Invalid chart corners</source>
      <comment>preview_canvas.err_invalid_corners</comment>
      <translation>Esquinas de carta no válidas</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/preview_canvas.py" line="404" />
      <source>Load a preview first</source>
      <comment>preview_canvas.err_load_preview</comment>
      <translation>Cargue primero una preview</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/preview_canvas.py" line="440" />
      <source>Detected ROI is too small</source>
      <comment>preview_canvas.err_roi_too_small</comment>
      <translation>El ROI detectado es demasiado pequeño</translation>
    </message>
  </context>
  <context>
    <name>PreviewService</name>
    <message>
      <location filename="../../src/scientific_raw/gui/preview_service.py" line="644" />
      <source>Authorization requires identified recipe and RAW</source>
      <comment>preview.err_auth_missing</comment>
      <translation>La autorización requiere receta y RAW identificados</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/preview_service.py" line="763" />
      <source>Chart adjustment requires a camera profile</source>
      <comment>preview.err_chart_requires_profile</comment>
      <translation>El ajuste desde carta requiere perfil de cámara</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/preview_service.py" line="318" />
      <source>Chart tonal gain cannot be combined with preview exposure</source>
      <comment>preview.err_gain_plus_ev</comment>
      <translation>La ganancia tonal de carta no se combina con exposición de preview</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/preview_service.py" line="326" />
      <source>Tonal gain must be finite and positive</source>
      <comment>preview.err_gain_positive</comment>
      <translation>La ganancia tonal debe ser finita y positiva</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/preview_service.py" line="542" />
      <source>LCA requires explicit black and white levels for each plane</source>
      <comment>preview.err_lca_levels</comment>
      <translation>LCA requiere niveles negro y blanco explícitos por plano</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/preview_service.py" line="141" />
      <source>Temporary preview is not a memory map</source>
      <comment>preview.err_memmap</comment>
      <translation>La preview temporal no es un mapa de memoria</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/preview_service.py" line="659" />
      <source>Recipe CAL has changed</source>
      <comment>preview.err_recipe_cal_changed</comment>
      <translation>El CAL de la receta ha cambiado</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/preview_service.py" line="726" />
      <source>Chart curve cannot be combined with preview exposure</source>
      <comment>preview.err_tone_plus_ev</comment>
      <translation>La curva de carta no se combina con exposición de preview</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/preview_service.py" line="717" />
      <source>Cannot combine chart tone curve with chart scalar gain</source>
      <comment>preview.err_tone_plus_gain</comment>
      <translation>No se combinan curva tonal y ganancia escalar de carta</translation>
    </message>
  </context>
  <context>
    <name>SharpnessSection</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="140" />
      <source>Strength of the enhancement. 0 leaves the image untouched.</source>
      <comment>sharpen.amount.tooltip</comment>
      <translation>Intensidad del realce. Con 0 la imagen no se toca.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="134" />
      <source>Amount:</source>
      <comment>sharpen.amount_lbl</comment>
      <translation>Intensidad:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="155" />
      <source>How much overshoot beside edges is held back. 1 allows none.</source>
      <comment>sharpen.halo_limit.tooltip</comment>
      <translation>Cuánto se contiene el sobreimpulso junto a los bordes. Con 1 no se permite ninguno.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="139" />
      <source>Halo limit:</source>
      <comment>sharpen.halo_limit_lbl</comment>
      <translation>Límite de halos:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="164" />
      <source>Loupe 100%</source>
      <comment>sharpen.loupe_button</comment>
      <translation>Lupa 100 %</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="132" />
      <source>Sharpening applies only in Fine Tuning mode.</source>
      <comment>sharpen.mode_hint</comment>
      <translation>El enfoque solo se aplica en modo Ajuste fino.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="150" />
      <source>Detail below this many times the noise is left as it is.</source>
      <comment>sharpen.noise_threshold.tooltip</comment>
      <translation>El detalle por debajo de este múltiplo del ruido se deja como está.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="137" />
      <source>Noise threshold (σ):</source>
      <comment>sharpen.noise_threshold_lbl</comment>
      <translation>Umbral de ruido (σ):</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="166" />
      <source>The fast preview does not show sharpening. See it in the loupe, in HFP or in the exported file.</source>
      <comment>sharpen.note</comment>
      <translation>La vista previa rápida no muestra el enfoque. Véalo en la lupa, en la HFP o en el archivo exportado.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="145" />
      <source>Size of the detail to reinforce: finer below 1, coarser above.</source>
      <comment>sharpen.radius.tooltip</comment>
      <translation>Tamaño del detalle que se refuerza: más fino por debajo de 1, más grueso por encima.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/sharpness.py" line="135" />
      <source>Radius (px):</source>
      <comment>sharpen.radius_lbl</comment>
      <translation>Radio (px):</translation>
    </message>
  </context>
  <context>
    <name>TaskDialog</name>
    <message>
      <location filename="../../src/scientific_raw/gui/task_dialog.py" line="56" />
      <source>Cancel</source>
      <comment>task_dialog.cancel</comment>
      <translation>Cancelar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/task_dialog.py" line="63" />
      <source>Cancelling… waiting for the current step to end.</source>
      <comment>task_dialog.cancelling</comment>
      <translation>Cancelando… esperando a que termine el paso en curso.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/task_dialog.py" line="57" />
      <source>Close application</source>
      <comment>task_dialog.force_quit</comment>
      <translation>Cerrar la aplicación</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/task_dialog.py" line="55" />
      <source>Working</source>
      <comment>task_dialog.window_title</comment>
      <translation>Trabajando</translation>
    </message>
  </context>
  <context>
    <name>ToneSection</name>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="91" />
      <source>Exposure:</source>
      <comment>tone.ev_lbl</comment>
      <translation>Exposición:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="111" />
      <source>Estimate Tone</source>
      <comment>tone.fine_tuning_btn</comment>
      <translation>Estimar Tonal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="119" />
      <source>Apply the candidate tonal curve or gain to preview and export.</source>
      <comment>tone.fine_tuning_btn.tooltip_apply</comment>
      <translation>Aplicar la curva tonal o ganancia candidata a la preview y exportación.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="114" />
      <source>Compute a candidate tonal curve or gain from CFA measurement.</source>
      <comment>tone.fine_tuning_btn.tooltip_est</comment>
      <translation>Calcular una propuesta tonal de curva o ganancia desde la medición CFA.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="113" />
      <source>Tone applied ✓</source>
      <comment>tone.fine_tuning_btn_applied</comment>
      <translation>Tonal aplicado ✓</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="112" />
      <source>Apply Tone</source>
      <comment>tone.fine_tuning_btn_apply</comment>
      <translation>Aplicar Tonal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="204" />
      <source>it has no tone curve</source>
      <comment>tone.reason.no_curve</comment>
      <translation>no tiene curva tonal</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="205" />
      <source>this color source does not carry the curve data</source>
      <comment>tone.reason.not_delivered</comment>
      <translation>este origen de color no trae los datos de la curva</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="208" />
      <source>the profile cannot be read</source>
      <comment>tone.reason.not_usable</comment>
      <translation>el perfil no se puede leer</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="92" />
      <source>Tone source:</source>
      <comment>tone.source_lbl</comment>
      <translation>Origen tonal:</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="191" />
      <source>The profile curve needs Fine Tuning mode.</source>
      <comment>tone.source_status.needs_fine_tuning</comment>
      <translation>La curva del perfil necesita el modo Fine Tuning.</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="185" />
      <source>Profile curve not usable: {reason}</source>
      <comment>tone.source_status.profile</comment>
      <translation>Curva del perfil no utilizable: {reason}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="94" />
      <source>None</source>
      <comment>tone.tone_source_combo.opt_off</comment>
      <translation>Ninguna</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="96" />
      <source>Chart: monotonic PCHIP curve</source>
      <comment>tone.tone_source_combo.opt_pchip</comment>
      <translation>Carta: curva PCHIP monótona</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="95" />
      <source>Profile curve (.cal / DCP)</source>
      <comment>tone.tone_source_combo.opt_profile</comment>
      <translation>Curva del perfil (.cal / DCP)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="97" />
      <source>Chart: scalar gain (1 param.)</source>
      <comment>tone.tone_source_combo.opt_scalar</comment>
      <translation>Carta: ganancia escalar (1 parám.)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/sections/tone.py" line="103" />
      <source>One tone adjustment at a time: the curve stored in the profile, or one fitted on the chart of this capture.</source>
      <comment>tone.tone_source_combo.tooltip</comment>
      <translation>Un solo ajuste tonal cada vez: la curva guardada en el perfil o una ajustada con la carta de esta captura.</translation>
    </message>
  </context>
  <context>
    <name>ZoomBar</name>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/zoom_bar.py" line="122" />
      <source>Fit</source>
      <comment>zoom_bar.fit_btn</comment>
      <translation>Ajustar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/zoom_bar.py" line="123" />
      <source>Fit image to viewer</source>
      <comment>zoom_bar.fit_btn.tooltip</comment>
      <translation>Ajustar imagen al visor</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/zoom_bar.py" line="117" />
      <source>No image</source>
      <comment>zoom_bar.info_empty</comment>
      <translation>Sin imagen</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/zoom_bar.py" line="102" />
      <source>Warning: low-quality preview with minimal adjustments</source>
      <comment>zoom_bar.preview_warning.tooltip</comment>
      <translation>Advertencia: previsualización de baja calidad con ajustes mínimos</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/zoom_bar.py" line="120" />
      <source>Fit</source>
      <comment>zoom_bar.zoom_combo.opt_fit</comment>
      <translation>Ajustar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/zoom_bar.py" line="121" />
      <source>Zoom in</source>
      <comment>zoom_bar.zoom_in_btn.tooltip</comment>
      <translation>Acercar</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/zoom_bar.py" line="128" />
      <source>Zoom: {percent}</source>
      <comment>zoom_bar.zoom_level_label</comment>
      <translation>Zoom: {percent}</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/zoom_bar.py" line="109" />
      <source>Current zoom of the displayed image (100% = one image pixel per screen pixel)</source>
      <comment>zoom_bar.zoom_level_label.tooltip</comment>
      <translation>Zoom actual de la imagen mostrada (100% = un píxel de imagen por píxel de pantalla)</translation>
    </message>
    <message>
      <location filename="../../src/scientific_raw/gui/widgets/zoom_bar.py" line="118" />
      <source>Zoom out</source>
      <comment>zoom_bar.zoom_out_btn.tooltip</comment>
      <translation>Alejar</translation>
    </message>
  </context>
</TS>
