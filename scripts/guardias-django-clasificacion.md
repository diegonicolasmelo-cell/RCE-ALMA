# Clasificación de las guardias de Diego que no pasan contra Django (bloque 4b + arnés con siembra y espía)

## Resumen para Manuel

1. **Antes** (`develop` = `08bc2a1`, sin siembra): 60 pasan, 41 no pasan, 1 no aplica.
   **Ahora** (rama `feature/guardias-arnes-siembra`, 10-dic-2026): **85 pasan, 16 no pasan, 1 no aplica**.
   En otra corrida completa salieron 84: las que cambian entre corridas son de latencia (ver punto 6).
2. Lo que cambió es **solo el arnés**. Ninguna guardia de Diego se editó, se relajó ni se marcó «no aplica».
   - **Espía en paralelo:** cada `POST /rce/api` sigue yendo a Django, y además el mismo sobre se anota en el `google.script.run` simulado de la guardia.
   - **Siembra por guardia** con datos inventados: `e2e/guardias-siembra/<guardia>.json` (39 archivos).
   - **`TEXTO_CONCISO=FALSE`** en la siembra de las 4 guardias que lo piden.
   - **Traza del espía** (`--traza` y campo `espia` del `--json`). Por cada POST anota la acción, los **nombres** de los campos y la **forma** de la respuesta (claves y largos) o su código de error. Nunca anota valores.
3. **25 de las 41 pasan ahora**, y en ninguna Django rechazó nada (la única excepción es `GET_ULT_CULTIVOS`, ver abajo). El espía no esconde rechazos: si una guardia pasa con algún rechazo de Django, la corrida la marca `PASA (*)` y lo imprime.
4. **(c) Defectos reales: 1, compartido con Apps Script.** `historial_cache`: la copia del historial que la pantalla guarda en el navegador (IndexedDB) lleva la columna `PAC_NOMBRE`. Diego promete que esa copia no lleva nombre ni RUT. Django entrega lo mismo que `api.gs` (paridad), así que el defecto está en el diseño compartido, no en el porte. **No se arregló en este PR.** Detalle en la tabla.
5. **(a) Diferencias deliberadas: 2** (`docs`, `episodio_turno`), las mismas de antes.
6. **(b) Limitaciones del arnés: 13.** Todas tienen evidencia del espía o de una llamada directa a Django. Ya no queda ninguna en «no se puede descartar (c)». Son de tres tipos:
   - **Multi-escenario (7).** La guardia cambia la respuesta de su simulado entre escenarios (`window._EVO = …`, `window._HIST = …`). Una base fija solo puede contestar uno. Con lo sembrado, el escenario sembrado pasa, y el resto pasa en espejo.
   - **Estado (2).** El simulado no guarda nada y Django sí.
   - **Latencia/datos (4).** Ventanas de 60–80 ms frente a la red real, o datos que no se pueden sembrar sin usar nombres reales.
7. Intermitentes por carga, según la corrida: `pivot`, `fallas_vm`, `stock`, `vm_lote`, `eventos_ui` (sus ventanas de 60–80 ms) y `panel_no_pisa_datos` (ventana de 140 ms). Solas pasan. En la corrida final `panel_no_pisa_datos`, `stock` y `vm_lote` pasaron, y `pivot` y `fallas_vm` no.

## Pantalla 0b22283 (PR D1, 10-dic-2026)

Corrida: `--rce-kine <copia de RCE-KINE en 0b22283> --paralelo 3`, con la pantalla congelada en 0b22283.
**91 pasan, 15 no pasan, 1 no aplica (de 107).** Diego agregó 5 guardias de navegador en 0b22283.
- Las 102 de antes: **87 pasan / 14 no pasan / 1 no aplica**, igual que en develop 627efe2 con la pantalla 499358a.
  Son las mismas 14, con los mismos ✅/❌. No hay regresiones.
- Las 5 nuevas: `dosis_numericas`, `eventos_celular_al_texto`, `identidad_cruzada` y `registro_navegar` pasan.
  `modo_edicion_ui` no pasa (4✅/4❌) y en espejo sí: **(b) falta la acción en Django.** Django responde
  «Acción desconocida» a `COORD_ANULADOS`. Las 7 COORD_* del modo edición se portan en el PR C.
- Sin cambios: `hoja_registro_dia` y `mover_camas` siguen marcadas `PASA (*)` (GET_ULT_CULTIVOS y el rechazo que provoca la guardia).

## Cómo se obtuvo la evidencia

```bash
cd servidor && .venv/bin/python manage.py rce_pantalla_traer
cd .. && NODE_PATH=<carpeta con playwright> node scripts/guardias-django.cjs --paralelo 5 --json /tmp/guardias.json
NODE_PATH=<carpeta con playwright> node scripts/guardias-django.cjs --sin-espejo --traza --solo <guardia>   # espía por guardia
node scripts/guardias-django.cjs --servir --guardia <guardia>      # Django con la siembra de esa guardia, para llamar a mano
node scripts/guardias-django.cjs --sin-siembra                     # diagnóstico: como antes (solo camas libres)
```

- **Corrida final** (10-dic-2026, `--paralelo 5`): 85 pasan, 16 no pasan (14 pasan en espejo), 1 no aplica.
- **Espía:** cada línea `espía: ACCION campos=[…] → ok forma` sale de esa corrida (`--traza` / `--json`). Ejemplo: `GET_EVO_TURNO campos=[idCama,patientId,turnoKey] → ok {actual:nulo,previa:{397 claves},pronoAbierto:valor,kaptus:{5 claves}}`. Si la guardia cierra la página antes de que llegue la respuesta, la línea dice «sin respuesta al cerrar la página».
- **Llamada directa:** con `--servir --guardia <g>` se abre la sesión de ensayo y se llama `/rce/api` a mano con el mismo sobre. Todos los datos son inventados.

## Tabla: las 16 que no pasan

Clases: **(a)** diferencia deliberada declarada · **(b)** limitación del arnés · **(c)** defecto real de Django o del adaptador.

| Guardia | Clase | Evidencia | `archivo:línea` | Qué hacer |
|---|---|---|---|---|
| historial_cache | **(c) compartido con Apps Script** + (b) | ❌ `la copia no lleva nombre ni RUT: false`. Django devuelve `GET_HISTORIAL_UNIDAD → evoCols: 396 columnas` y entre ellas está `PAC_NOMBRE`. La pantalla guarda la respuesta entera en IndexedDB (`histUnidadCargar → _huDisco('guardar', {d})`). En la base de ensayo el valor es `''`; con un ingreso real llevaría el nombre del paciente. `api.gs` hace lo mismo: arma `evoCols` con todas las claves de las filas de EVOLUCIONES, `PAC_NOMBRE` incluida (`v2/esquema.gs:30`). El comentario de Diego dice «No lleva nombre ni RUT (el historial no los trae)», y eso no se cumple en ninguno de los dos servidores. El 2.º ❌ (`la copia no la pisa: [false,35]`) es (b): la guardia cambia su simulado a FiO₂ 50 a mitad de camino | Django `servidor/rce/logica/timeline.py:163-177`; Diego `v2/svc_evoluciones.gs:1449-1462` e `index.html` `histUnidadCargar`/`_huDisco` (copia congelada ≈ línea 10047) | **No se arregló aquí.** Decidir con Diego: quitar `PAC_NOMBRE` (y `COD_PACIENTE`) de `evoCols` en GET_HISTORIAL_UNIDAD, o no guardarlas en la copia del navegador |
| evolucion_desde_kaptus | (b) multi-escenario | Escenario 2 (el sembrado): sus 6 asserts ✅ con Django (`GET_EVO_TURNO → kaptus:{5 claves}`; PEEP/PS/FiO₂ 6/8/35, SAS/GCS, sin DVA, verde 10:40). Desde el escenario 3 la guardia cambia `window._EVO` (extubación 11:00, eventos, etc.: 9 respuestas distintas) y Django sigue contestando lo sembrado. Espejo: 39 ✅ | `build/checks/evolucion_desde_kaptus.js:62-125` (`abrir({…kaptus})`) | Nada en Django. Para cubrirlo haría falta resembrar entre escenarios |
| evolucion_eventos_mas | (b) multi-escenario | Los ❌ son del escenario «sin celular» (`kaptus: null`); Django devuelve el control sembrado (`kaptus:{5 claves}`). Espejo pasa | `evolucion_eventos_mas.js:29,91-92` | ídem |
| evolucion_tr_resumen | (b) multi-escenario | El escenario A ✅ (KTR, tos, flujo pico). Los ❌ (válvula, KTM, «tose, moviliza…») vienen de otros `window._EVO` (líneas 65, 90, 108, 120, 149, 159). Espejo: 29 ✅ | `evolucion_tr_resumen.js:57-159` | ídem |
| evolucion_vent_resumen | (b) multi-escenario | El escenario A ✅ (ACVC: ΔP 13, Cest 29, GSA). B (CPAP/PS) y C (TQT/CTAF) cambian `window._EVO` (líneas 39, 58). Espejo pasa | `evolucion_vent_resumen.js:29-64` | ídem |
| sabana | (b) multi-escenario | 22 ✅ con Django (`GET_HISTORIAL_PACIENTE → evoluciones:lista(2), kaptus:lista(3)`). El único ❌ es «sin Kaptus: no hay columnas»: la guardia pone `window._HIST = {…, kaptus: []}` y Django sigue devolviendo los 3 controles sembrados. Espejo: 39 ✅ | `sabana.js:124-127` | ídem |
| pve_no_toca_los_dias | (b) multi-escenario | El escenario sembrado 1c (3 días previos + 1 reintubación) ✅. Los ❌ son de `abrir(null)` (1b, sin previa) y del «un solo tramo» (otra previa): Django devuelve siempre `previa:{397 claves}` | `pve_no_toca_los_dias.js:108-166` | ídem |
| plantillas_evolucion | (b) estado | 64 ✅. En el paso 4 la guardia guarda: `GUARDAR_EVOLUCION → ok {…TEXTO_GENERADO}`. Al reabrir en el paso 5, Django devuelve esa evolución (`GET_EVO_TURNO → actual:{396 claves}`, antes `actual:nulo`) y la pantalla abre el texto guardado, no el del motor. El simulado no guarda nada, así que en Diego siempre parte de cero. Espejo: 68 ✅ | `plantillas_evolucion.js:217-252` | Nada en Django (guardar y releer es lo correcto) |
| ayuda | (b) estado | Con la sesión firmada como la guardia («Klgo. M. Rojas»), Django guarda: `GUARDAR_SUGERENCIA → ok`, y luego `GET_SUGERENCIAS → lista(2)`. La guardia cuenta 1 selector porque su simulado no guarda. Con otra firma Django rechaza el envío y la guardia **pasaría** solo por el espía, sin que nada se guarde; ese «pasa» no se acepta y la siembra usa la firma que guarda | `e2e/guardias-siembra/ayuda.json` | Nada en Django |
| panel_ux | (b) datos de la guardia | `GUARDAR_EVOLUCION → VALIDACION «PVE: indica por qué NO se realizó…»` las 2 veces. La guardia manda `PVE_VAL:'no'` sin razón, y el propio validador de Diego lo rechaza (`v2/dominio_validacion.gs:192-194`). Su simulado no valida. Además prueba «falla de red y luego éxito», que Django no puede reproducir sin un proxy | `dominio_validacion.gs:192` | Nada en Django |
| coord_f5 | (b) arranque contra el servidor real | Con la siembra nueva (sesión de coordinación inventada `TK1`, firma MCC), tras el F5 Django contesta `COORD_ESTADO → {viva:true, firma, usuario, minutos}`. La pantalla restaura el candado **sola**, al arrancar, que es la función que se prueba. El único ❌ que queda es «tras recargar, la memoria de JS quedó limpia»: supone que al recargar nadie contesta (en `file://` no hay servidor). Antes (sin la sesión) fallaba el opuesto, «el bolsillo sigue». Ninguna base satisface las dos | `coord_f5.js:100-108`; siembra `coord_sesiones` en `e2e/guardias-sembrar.py` | Nada en Django |
| fallas_vm | (b) latencia | La guardia espera 60 ms tras `vmFallaRegistrar()`. Espía: `REGISTRAR_FALLA_VM campos=[descripcion,idVm] → sin respuesta al cerrar la página`. Llamada directa con su siembra: `REGISTRAR_FALLA_VM → ok`, `GET_VENTILADORES → estado:"Con falla"`, `GET_FALLAS_VM → total:2` | `fallas_vm.js:206-225` | Nada en Django |
| pivot | (b) latencia (intermitente) | `GET_PIVOT campos=[desde,hasta] → ok {filas:lista(4),total,truncado:false}`; la guardia mira a los 80 ms. Sola: **PASA** (16 ✅). En la 1.ª corrida completa también pasó | `pivot.js:80-82` | Nada |
| eventos_ui | (b) datos reales no sembrables (+ latencia intermitente) | Payload, `ANEXAR_EVENTO → ok`, `CONFIRMAR_DISPOSITIVOS → ok`: ✅. El ❌ fijo es `firma masculina`: la guardia espera el **nombre real** de un kinesiólogo de su roster (`Turnos.firmaTexto('DMV')`). No se siembran nombres reales. `popover se cierra` y `franja se oculta` (ventanas de 60 ms) fallan solo con carga | `eventos_ui.js:147` | Nada en Django |
| docs | **(a)** | `GET_DOCUMENTOS → NO_ENCONTRADO «Los documentos de la unidad siguen en Drive…»`. En espejo quedan 2 ❌, entre ellos `nombres de archivo escapados`: el filtro anti-XSS cambia `<` por `‹` | LEEME «Diferencias deliberadas con api.gs (bloque 2a)»; `rce/pantalla/filtro.js:11` | Nada en Django |
| episodio_turno | **(a)** | `EPISODIO_ESCALA campos=[escala,firma,idCama,items,patientId,valor] → ok`: el adaptador agrega `patientId` y la guardia compara el sobre exacto. La guardia firma con dos firmas distintas (MCC y MOW) y Django exige la de la sesión: una sesión, una firma | LEEME 4a «4b. `patientId` a la vista», familia 2e punto 3; `rce/pantalla/adaptador.js:60-63` | Nada en Django |

**Conteo de las 16:** (a) 2 · (b) 13 · (c) 1 (`historial_cache`, compartido con Apps Script).

## Las 25 que pasaron a «pasa» con el arnés nuevo

Pasan contra Django, con cero rechazos de Django en la corrida (`rechazos: []` en el `--json`). Lo que cambió en cada una:

- **Espía + cama sembrada:** apache, fio2_venturi, neuro_dve_pic (con firma de la sesión), via_aerea_previo, texto_manual, texto_congelado, ktm_suspension_motivo, transicion_ofrece_evento, mover_camas.
- **Solo espía:** rendimiento.
- **Siembra (RUT, CONFIG y cumpleaños inventados; camas ocupadas):** nota_synapse_cumple, piel_kaironda.
- **CONFIG `TEXTO_CONCISO=FALSE`:** v42, ktm_otro_pantalla, reporte_colega, pve_superada_sin_extubar.
- **Espía + datos:** buzon_campana (alertas y notificaciones), hoja_registro_dia (2 reintubaciones de un paciente inventado).
- **Controles del celular (KAPTUS_CONTROLES) e historia sembrados:** evolucion_grilla, evolucion_hemo_resumen, evolucion_neuro_resumen, retro_camas (ocupación del día), sabana_media_pantalla.
- **Stock y ventiladores sembrados:** stock, vm_lote (intermitentes con carga: fallaron en la 1.ª corrida completa y pasaron en la final y solas).

`hoja_registro_dia` sale `PASA (*)`. El único rechazo es `GET_ULT_CULTIVOS → «Acción desconocida»`, que también da Apps Script. Es un hallazgo ya avisado a Diego (`index.html:21230`), y la guardia no depende de esa respuesta.

## Qué no se pudo verificar

- Los escenarios 2.º en adelante de las 6 guardias multi-escenario contra Django. Para eso habría que resembrar la base entre escenarios, y eso exige tocar la guardia o interceptar su `window._EVO`. Esos escenarios los cubren el espejo (la página) y el oráculo de paridad (`scripts/rce-oraculo.cjs`, el servidor).
- El reintento tras una falla de red de `panel_ux`.
- Lo que la guardia evalúa en Node (sus `eval` de `.gs` y `sim/sim_srv.js`), que sigue probando el código de Diego.
