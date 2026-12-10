# Clasificación de las guardias de Diego que no pasan contra Django (bloque 4b)

## Resumen para Manuel

1. Se corrieron otra vez las 102 guardias de pantalla de Diego contra Django (`develop` = `08bc2a1`, 10-dic-2026). Resultado: 59 pasan, 42 no pasan y 1 no aplica. Las 41 de la lista son las mismas de `servidor/LEEME.md`; la 42.ª es `panel_no_pisa_datos`, que falla a ratos (ver nota al final).
2. **(c) Defectos reales de Django o del adaptador: 0.** En ninguna de las 41 apareció un comportamiento distinto al de Diego que no esté declarado.
3. **(a) Diferencias deliberadas, ya declaradas en `servidor/LEEME.md`: 2.** `docs`: el filtro anti-XSS cambia `<` por `‹`, y además los documentos siguen en Drive. `episodio_turno`: el adaptador agrega el paciente (`patientId`) y la firma la pone la sesión.
4. **(b) Limitaciones del arnés: 39.** La guardia no mira a Django. Mira su propio servidor de mentira, o espera datos que la base de ensayo no tiene (camas ocupadas, celular, stock, historia), o depende de la hora o la latencia.
5. En 22 de las 39 se comprobó qué hay debajo. Se sembró a mano lo que faltaba (una cama ocupada, una URL de CONFIG, un cumpleaños) y se miró lo que Django recibió y guardó: guardó lo mismo que la guardia esperaba. Seis pasan enteras así: `nota_synapse_cumple`, `piel_kaironda` y las 4 de TEXTO_CONCISO.
6. En las otras 17 no se pudo mirar debajo sin sembrar historia clínica completa. Quedan como «(b), no se puede descartar (c)»: no están resueltas. El respaldo del servidor para esas acciones es el oráculo de paridad (`scripts/rce-oraculo.cjs`), no estas guardias.
7. Lo más fácil de arreglar en el arnés tiene tres partes. (1) Un «espía en paralelo» en el gancho: cada `POST /rce/api` también se anota en el `google.script.run` de la guardia. (2) Sembrar por guardia la cama ocupada que la guardia inventa. (3) Pasar `--config TEXTO_CONCISO=FALSE` a las 4 que lo necesitan.
8. `panel_no_pisa_datos` es una carrera de la pantalla de Diego con la red real, no un dato que Django pise. En producción también puede pasar con Apps Script. Es para Diego.
9. Nada de esto se arregló ni se relajó: este archivo solo clasifica.
10. Las evidencias son comandos que se pueden repetir. Las trazas de diagnóstico se hicieron con una copia del gancho, fuera del repo, que además anota cada sobre de `/rce/api`. Todos los datos son inventados.

## Cómo se obtuvo la evidencia

```bash
cd /Users/manuelfuentes/Developer/RCE-ALMA && git switch develop && git pull
cd servidor && DEBUG=true .venv/bin/python manage.py rce_pantalla_traer
cd .. && NODE_PATH=<carpeta con playwright> node scripts/guardias-django.cjs --paralelo 5 --json /tmp/guardias.json
NODE_PATH=<carpeta con playwright> node scripts/guardias-django.cjs --solo v42,ktm_otro_pantalla,reporte_colega,pve_superada_sin_extubar --config TEXTO_CONCISO=FALSE --sin-espejo
NODE_PATH=<carpeta con playwright> node scripts/guardias-django.cjs --solo <guardia>        # una por una
```

- **Corrida completa (10-dic-2026, 14:2x):** 59 pasan, 42 no pasan (39 pasan en espejo), 1 no aplica (`desvinculacion`).
- **Traza:** para cada una de las 41 se levantó Django con `--servir --camas N [--firma X]`. La guardia se corrió con una copia del gancho que escribe `[traza] ACCION ok=… código mensaje | sobre || respuesta` por cada `POST /rce/api`. Los «sobres» citados abajo salen de ahí.
- **«Con siembra»:** misma traza, pero sobre una base con la cama de la guardia OCUPADA por un paciente inventado (`p<cama>`, ingreso anterior al turno, vía aérea coherente con el formulario). Después se leyó con `repo.leer('EVOLUCIONES')` / `repo.buscar('CAMAS_ESTADO', …)` lo que Django guardó.
- **Espejo** (vuelta 3 del puente): reemplaza `fetch` por el `google.script.run` de la guardia. Prueba la **página servida** (adaptador, filtro, CSP, sesión), **no el servidor**.

## Tabla

Clases: **(a)** diferencia deliberada declarada · **(b)** limitación del arnés · **(c)** defecto real de Django o del adaptador.
«✓ debajo» = con siembra se vio que Django recibe y guarda lo que la guardia esperaba. «(b), no se puede descartar (c)» = no se pudo mirar debajo.

| Guardia | Clase | Evidencia (comando + qué falló) | Sección de LEEME o `archivo:línea` | Qué hacer |
|---|---|---|---|---|
| apache | (b) espía + siembra, ✓ debajo | Corrida: `APACHE 25 viaja como PAC_APACHE2: null` (mira su `window._ll`). Traza: el sobre llega a Django con `PAC_APACHE2:"25"` y Django rechaza «La cama 3 está libre». Con siembra (cama 3 ocupada): `GUARDAR_EVOLUCION ok=true` y `CAMAS_ESTADO.APACHE2 = 25` | LEEME «Guardias de Diego contra Django», fila «espía»; `rce/logica/evolucion_comun.py:394` | Arnés: espía en paralelo + cama 3 ocupada |
| fio2_venturi | (b) espía + siembra, ✓ debajo | `la FiO₂ elegida viaja al guardado: null (esperado "28")`. Traza: sobres con `VENT_MODO:"MMV", VENT_FIO2:28` y luego `33`. Con siembra: EVOLUCIONES queda `VENT_MODO MMV, VENT_FIO2 33.0` (el re-guardado conserva) | ídem | ídem |
| neuro_dve_pic | (b) espía + siembra + firma, ✓ debajo | `NEURO_DVE viaja: undefined`. Traza: Django rechaza «No puedes firmar como Klgo. Test» (firma de la sesión). Con siembra y firma Klgo. Test: guarda `NEURO_DVE True, NEURO_DVE_ALTURA 15.0, NEURO_PIC_CAPTOR True, HEMO_PIC 12, HEMO_PPC 70` | LEEME familia 2e punto 3 (firma de la sesión) y fila «espía» | Arnés: espía en paralelo + cama + firma (el puente no la detectó: la vuelta 2 no la tomó) |
| via_aerea_previo | (b) espía + siembra, ✓ debajo | `payload · el turno guarda el PREVIO en VENT_*: null` (5). Con siembra: `ok=true`, EVOLUCIONES `VENT_VIA_AEREA Natural, VENT_MODO CNAF, VENT_FIO2 80` (el previo, como pide la guardia) | fila «espía» | ídem |
| texto_manual | (b) espía + siembra, ✓ debajo | `lo que viaja al servidor es la redacción del colega: "(no se guardó)"`. Con siembra (cama 4, TOT, ingreso 2026-01-01): 1.er guardado `ok=true`, la respuesta trae `TEXTO_GENERADO: "EVOLUCION REDACTADA A MANO…"` con `TEXTO_MANUAL:true`; el 2.º actualiza la misma fila con `TEXTO_MANUAL:false` | fila «espía» | ídem (sembrar VIA_AEREA TOT: si no, Django rechaza «Venía con Natural y queda con TOT…», igual que `dominio_validacion.gs` de Diego) |
| texto_congelado | (b) espía + siembra, ✓ debajo | `el guardado salió: false`. Con siembra: `ok=true` y EVOLUCIONES `TEXTO_GENERADO …«KTM contraindicada por inestabilidad hemodinámica.»`, `KTM_SUSPENDIDA True`; solo queda el ❌ del espía | fila «espía» | ídem |
| ktm_suspension_motivo | (b) espía + siembra, ✓ debajo | `…y el guardado sale hacia el servidor: 0 (esperado 1)`. Con siembra: guarda `KTM_NO_REALIZADA True, KTM_ALERTA True, KTM_ALERTA_RAZ "Desaturación sostenida"` | fila «espía» | ídem |
| transicion_ofrece_evento | (b) espía + siembra, ✓ debajo | `rechazar la oferta guarda igual (con el motivo escrito): false`. Traza: sobre con `TRANS_MOTIVO:"llegó ya extubado desde pabellón"`. Con siembra (cama 6, ingreso anterior al turno 2026-09-10): `ok=true` | fila «espía»; `rce/logica/evolucion_escritura.py:341` | ídem |
| panel_ux | (b) servidor simulado, ✓ debajo | `el primer intento salió (y falló): 0` / `a los 3 s sale el segundo intento: 0`. La guardia hace fallar a propósito el 1.er intento en su simulado y prueba el reintento. Django contesta `VALIDACION «PVE: indica por qué NO se realizó…»`, el mismo texto de Diego (`v2/dominio_validacion.gs:193`), y un rechazo de validación no se reintenta | fila «espía» | Arnés: no se puede reproducir «falla de red y luego éxito» con Django sin un proxy que corte la 1.ª petición |
| ayuda | (b) espía + datos, ✓ debajo | `la sugerencia viaja con texto y firma: undefined`, `lista las sugerencias del equipo: false`. Traza (firma Klgo. M. Rojas): `GUARDAR_SUGERENCIA {texto:"Probar sugerencia", firma:"Klgo. M. Rojas"} ok=true` y el `GET_SUGERENCIAS` siguiente la devuelve. El «equipo» (sugerencias ajenas) solo existe en el simulado | fila «espía»; LEEME familia 2f (firma de la sesión) | Espía en paralelo + sembrar SUGERENCIAS |
| eventos_ui | (b) espía + siembra + latencia, ✓ debajo | 13 ❌ (`payload idCama: null`, `select de firma poblado (roster 15…): 17`, `firma masculina`). Con siembra (cama 3): `ANEXAR_EVENTO {idCama:"3", tipo:"cultivo", turnoKey:"2026-12-10-Noche", firmaKine:"DMV", cultHallazgo:"BLEE+", hora:"16:30"} ok=true` y `CONFIRMAR_DISPOSITIVOS ok=true`. `popover se cierra tras guardar` mira a los 60 ms (el simulado responde en 5); el roster y el «Klgo./Klga.» son datos de KINESIOLOGOS | fila «espía» | Espía + cama + roster de 15 kinesiólogos inventados; la ventana de 60 ms no se arregla sin tocar la guardia |
| mover_camas | (b) siembra + espía, ✓ debajo | Corrida: `la cama ocupada ofrece el botón para mover al paciente: false` (no hay camas ocupadas). Con siembra (camas 1 y 3 ocupadas, 3 camas): 6 ✅ de pantalla; Django recibe `MOVER_A_CAMA_VACIA {idOrigen:"1", idDestino:"2"} ok=true` e `INTERCAMBIAR_CAMAS {idCamaA:"1", idCamaB:"3"} ok=true`; solo fallan los 3 ❌ del espía | fila «datos» | Espía en paralelo + camas ocupadas |
| nota_synapse_cumple | (b) siembra + reloj, ✓ PASA con siembra | Corrida: 11 ❌ (`el botón 🩻 sale UNA vez: 0`, mascota de cumpleaños). Con siembra (cama 4 con RUT inventado, `SYNAPSE_URL`, un kinesiólogo con `CUMPLE` = hoy 10-12): **codigo=0, todo verde** | fila «datos» | Sembrar RUT, SYNAPSE_URL y CUMPLE del día de la corrida (la guardia usa la fecha real) |
| piel_kaironda | (b) siembra, ✓ PASA con siembra | `tarjetas de cama ocupadas OPACAS y blancas: false` (no había ocupadas). Con 8 camas ocupadas: **codigo=0** | fila «datos» | Sembrar 8 camas ocupadas |
| v42 | (b) siembra de CONFIG, ✓ PASA | `texto · no-PVE dice la razón y que mantiene soporte: false`. Django (como Diego, `v2/esquema.gs:903`, `api.gs:285`) trae `TEXTO_CONCISO=TRUE`; la guardia supone CONFIG vacía. `--config TEXTO_CONCISO=FALSE`: **PASA** | fila «TEXTO_CONCISO»; `rce/logica/config.py:30` | Pasar `--config TEXTO_CONCISO=FALSE` a esta guardia |
| ktm_otro_pantalla | (b) siembra de CONFIG, ✓ PASA | `«Motivo ingreso» se sigue narrando natural: "(no hay línea)"`. Con `--config TEXTO_CONCISO=FALSE`: **PASA** (49 ✅) | ídem | ídem |
| reporte_colega | (b) siembra de CONFIG, ✓ PASA | `la «decisión médica» histórica se sigue narrando: false`. Con la config: **PASA** | ídem | ídem |
| pve_superada_sin_extubar | (b) siembra de CONFIG, ✓ PASA | `el texto del cliente narra igual que el servidor (paridad): false`. Con la config: **PASA** | ídem | ídem |
| rendimiento | (b) espía, ✓ debajo | `el arranque usa GET_BOOT (un solo viaje de datos): 0`. Traza: Django recibió exactamente 1 `GET_BOOT` al arrancar | fila «espía» | Espía en paralelo |
| buzon_campana | (b) espía + datos, ✓ en parte | `el boot manda el sello de versión al servidor: false`, `la campana marca 2 alertas: "0/true"`. Traza: `GET_BOOT` llega con `version:"7.18-ctaf-sin-vol-min"` y Django crea la notificación «🚀 Se publicó…» (`GET_NOTIFICACIONES` la devuelve). Las 2 alertas y la 2.ª notificación solo existen en el simulado | fila «espía» | Espía + sembrar ALERTAS/NOTIFICACIONES; lo de las alertas no se miró debajo |
| hoja_registro_dia | (b) espía + datos, ✓ en parte | `se le piden al servidor los pacientes presentes: null`, `el paciente con dos reintubaciones imprime 2: ""`. Traza: Django recibe `GET_REINTUB_N {pids:["p1","p2","p3"]}` y responde `{}` (no hay historia de esos pacientes). `GET_ULT_CULTIVOS` → «Acción desconocida», igual que Apps Script (hallazgo ya avisado a Diego) | fila «espía»; LEEME «Hallazgos para Diego» | Sembrar 2 reintubaciones de un paciente; las reintubaciones no se miraron debajo |
| coord_f5 | (b) arranque contra el servidor real, ✓ debajo | `…pero el bolsillo sigue en la pestaña` (+5; espejo tampoco pasa). La guardia instala su `gs` simulado **después** del F5. La página de Django, al arrancar, pregunta `COORD_ESTADO {token:"TK1"}` al servidor real, que responde `{viva:false}`, y bota el bolsillo como diseñó Diego. TK1 nunca existió en Django. En `file://` esa llamada no tiene a quién llegar | fila «coord_f5»; LEEME familia 2b | Arnés: abrir antes una sesión de coordinación real en Django (COORD_ENTRAR) y usar su token. Paridad de COORD_ESTADO: oráculo 2b |
| evolucion_desde_kaptus | (b) datos, no se puede descartar (c) | 30 ❌ (`PEEP, PS y FiO2 del celular: ["","",""]`). Traza: 9 × `GET_EVO_TURNO` → `{actual:null, previa:null, kaptus:null}`: no hay controles del celular sembrados. Espejo pasa | fila «datos» | Sembrar controles de Kaptus (TENS) de la cama 4 en el turno. Debajo: oráculo 2d `1_evo_turno` |
| evolucion_eventos_mas | (b) datos, no se puede descartar (c) | `el celular en la línea de tiempo, con su hora: []`. Mismo `GET_EVO_TURNO` vacío | ídem | ídem |
| evolucion_grilla | (b) datos, no se puede descartar (c) | `lo del celular sigue llegando: ""`. Ídem | ídem | ídem |
| evolucion_hemo_resumen | (b) datos, no se puede descartar (c) | `con datos del celular, hemodinamia es un resumen: false`. Ídem | ídem | ídem |
| evolucion_neuro_resumen | (b) datos, no se puede descartar (c) | `el S5Q llega del celular (1/5 ⇒ <3): ""`. Ídem | ídem | ídem |
| evolucion_tr_resumen | (b) datos, no se puede descartar (c) | `terapia respiratoria es un resumen: false` (10 ❌). Ídem | ídem | ídem |
| evolucion_vent_resumen | (b) datos, no se puede descartar (c) | `ventilación es un resumen con datos del celular: false`. Ídem | ídem | ídem |
| pve_no_toca_los_dias | (b) datos, no se puede descartar (c) | `el turno nuevo conserva los 3 días del tramo anterior: 0 (esperado 3)`. Traza: 6 × `GET_EVO_TURNO` de la cama 17 → `previa:null` | ídem | Sembrar el tramo anterior (evoluciones + reintubación) del paciente p17 |
| plantillas_evolucion | (b) datos + siembra, no se puede descartar (c) | 14 ❌ (`se aplicó SOLA la mía de la situación: null`). Las plantillas de MCC solo existen en el simulado; `GUARDAR_EVOLUCION` → «La cama 1 está libre» (también con la cama 3 ocupada: la guardia usa la cama 1) | ídem | Sembrar PLANTILLAS de MCC y la cama 1 ocupada; debajo: oráculo 2d `1_plantillas` |
| historial_cache | (b) datos, no se puede descartar (c) | `al abrir de nuevo, la copia del mismo día se usa al tiro: [true,null,true]`. Django devuelve `GET_HISTORIAL_UNIDAD {porPid:{}, evoCols:[]}` (vacío) | ídem | Sembrar historia de unidad |
| pivot | (b) datos, no se puede descartar (c) | `carga con GET_PIVOT y muestra el conteo sin identidad: false`. Traza: `GET_PIVOT → {filas:[], total:0}` | ídem | Sembrar evoluciones de 2026-06/07; debajo: oráculo 2i `07_guardia_pivot` |
| retro_camas | (b) datos, no se puede descartar (c) | `aparece el paciente que estaba ese día: false` (11 ❌). Traza: `GET_EVOS_DEL_DIA {fecha:"2026-07-28"} → []` | ídem | Sembrar ocupación histórica de 2026-07-28 |
| sabana | (b) datos, no se puede descartar (c) | 0 ✅ / 0 ❌: la guardia revienta (`TypeError … reading 'classList'`) porque `GET_HISTORIAL_PACIENTE → {evoluciones:[], kaptus:[]}` y no hay columnas que pintar. Espejo: 39 ✅ | ídem | Sembrar evoluciones y controles Kaptus de p3 |
| sabana_media_pantalla | (b) datos, no se puede descartar (c) | 0/0: `getComputedStyle … not of type 'Element'`; mismo historial vacío. Espejo: 48 ✅ | ídem | ídem |
| stock | (b) datos, no se puede descartar (c) | 25 ❌ (`la sección de stock aparece…: false`). Traza: `GET_STOCK → []`, `GET_VENTILADORES → []` | ídem | Sembrar STOCK y VENTILADORES; debajo: oráculo 2g `03_camas_stock` |
| fallas_vm | (b) datos, no se puede descartar (c) | `con descripción viaja {idVm, descripcion} sin foto: null`. Traza: `GET_VENTILADORES → []`, `GET_FALLAS_VM {idVm:"vm1"} → {fallas:[], total:0}`; en la corrida, `REGISTRAR_FALLA_VM` → «Ventilador no encontrado» | ídem | Sembrar el ventilador vm1; debajo: oráculo 2g `02_ventiladores` |
| vm_lote | (b) datos, no se puede descartar (c) | `se envía UNA sola llamada con todo el lote: 0`. Traza: `MOVER_VENTILADORES_LOTE` → «No se aplicó ningún movimiento» (no hay ventiladores) | ídem | Sembrar ventiladores y espía en paralelo |
| docs | **(a)** | Corrida: 7 ❌. Traza: `GET_DOCUMENTOS {refrescar:false}` y `{refrescar:true}` → `NO_ENCONTRADO «Los documentos de la unidad siguen en Drive…»`. En espejo queda 1 ❌: `nombres de archivo escapados (no inyectan HTML): false`. El nombre `<borrador>` llega como `‹borrador>` por el filtro | LEEME «Diferencias deliberadas con api.gs (bloque 2a)» (GET_DOCUMENTOS) y bloque 4a «4c. XSS almacenado» / tabla del filtro (`rce/pantalla/filtro.js:11`) | Nada en Django. Que Diego escape en la pantalla (ya pedido en 4c) |
| episodio_turno | **(a)** | Corrida: `viaja EPISODIO_ESCALA a la cama 3 con ECF 4 y la firma: undefined`. Espejo (sin servidor): el sobre es `{…,"firma":"MCC","patientId":"p3"}` y la guardia compara el sobre exacto, sin `patientId`. Con siembra (cama 3, firma MCC): `EPISODIO_ESCALA ok=true`. El `GUARDAR_EVOLUCION` de la misma guardia firma MOW y Django lo rechaza («tu firma es MCC»): una sesión, una firma | LEEME bloque 4a «4b. `patientId` a la vista» y familia 2e punto 3 (firma de la sesión); `rce/pantalla/adaptador.js:60-63` | Nada en Django. En el arnés: comparar el sobre sin `patientId` (no se puede sin tocar la guardia) |

**Conteo:** (a) 2 · (b) 39 (22 con algo verificado debajo, 17 «no se puede descartar (c)») · (c) 0.

## La 42.ª: `panel_no_pisa_datos` (fuera de las 41)

- Corrida completa: `ninguno deja rastro tras cambiarlo y devolverlo: 2`.
- `--solo panel_no_pisa_datos`: falló con 1.
- Traza (sola): pasó, `codigo=0`, con 99 `GET_EVO_TURNO`. En espejo pasa siempre.
- LEEME decía «pasa sola 3 de 3». Hoy falló una vez sola, así que no depende solo de la carga de la máquina.
- **Clase (b) reloj/latencia.** La guardia usa ventanas de 140 ms y su simulado responde en 5 ms. Con Django, una respuesta tardía de `GET_EVO_TURNO` cae dentro de la ventana y vuelve a llenar el formulario.
- Ese riesgo es de la **lógica de la pantalla de Diego**, no de Django. En producción la latencia de Apps Script también supera 140 ms. **Avisarle a Diego.**

## Qué no se pudo verificar

- Las 17 marcadas «no se puede descartar (c)». Sus acciones (`GET_EVO_TURNO` con Kaptus, `GET_HISTORIAL_*`, `GET_PIVOT`, stock, ventiladores, plantillas) solo las respalda el oráculo de paridad, no una corrida de pantalla con datos.
- Lo que la guardia evalúa en Node (sus `eval` de `.gs` y `sim/sim_srv.js`): sigue probando el código de Diego.
- Los ✓ «con siembra» se hicieron con una siembra mínima a mano. No hay una siembra por guardia en el repo.
