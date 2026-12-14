# Pestaña vieja: acciones × resultado

Barrido de todas las escrituras del registro (`rce/api/registro.py` + `rce/api/acciones/`, cruzado con
`solo_lectura.ESCRITURAS`), las del celular que tocan a un paciente de una cama (enlace Kaptus) y las lecturas que
precargan un formulario de escritura. Pruebas: `test_pestana_vieja_barrido.py` (todo inventado).

**Escenario** (el mismo para todas): P1 en la cama 1 con datos (evolución con cambio de tubo, anexo, hito, medición,
evento y control del celular, gas, stock) → alta de P1 → ingreso de P2 en la cama 1. Se corre en 4 variantes:
`p2-sin-evolucion`, `p2-con-evolucion` (P2 ya guardó su evolución del turno), `p1-sin-evolucion-del-turno` (la última
evolución de P1 es del turno anterior) y `p1-trasladado` (en vez del alta, P1 pasa a la cama 3).

**Variantes de la petición** (lo que mandaría la pestaña vieja): (a) sin el campo del paciente, (b) en blanco,
(c) = P1, (d) con el id de un registro de P1. Por la pantalla (cookie) van todas; por el `token` del cuerpo, solo (c) y
(d): ahí el paciente es opcional por diseño (paridad con Diego, puerta de ensayo; `pid_pantalla.py`).

**Esperado**: rechazo sin escribir (foto de todas las hojas menos AUDIT_LOG, antes y después). Cada acción con campo de
paciente tiene además un control: con P2 la misma petición sí escribe. Un DEFECTO queda en `xfail(strict=True)`: el día
que se arregle, la prueba pasa y obliga a quitar la marca. Los 9 defectos del barrido se cerraron en
`fix/pestana-vieja-defectos` y, los dos del celular, en `fix/celular-manda-pid` (ver «Defectos» al final): hoy no queda
ninguno abierto.

## Registro (pantalla)

| Acción | Qué toca | a | b | c | d | Resultado |
|---|---|---|---|---|---|---|
| DAR_ALTA | egreso de la cama | R | R | R | — | rechaza |
| GUARDAR_IDENTIFICACION | ficha de la cama | R | R | R | — | rechaza |
| GUARDAR_METAS | metas de la cama | R | R | R | — | rechaza |
| CONFIRMAR_DISPOSITIVOS | fechas de dispositivos | R | R | R | — | rechaza |
| GUARDAR_HISTORIA_ENTREGA | historia de la cama | R | R | R | — | rechaza |
| LIMPIAR_CAMA | archiva y limpia la cama | R | R | R | — | rechaza |
| EQUIPO_FILTRO_FECHA | fecha de filtro HME/HEPA | R | R | R | — | rechaza |
| ASIGNAR_STOCK (delta > 0) | unidades a la cama | R | R | R | — | rechaza |
| MOVER_A_CAMA_VACIA | traslado del origen | R | R | R | — | rechaza |
| INTERCAMBIAR_CAMAS | dos camas | R | R | R | — | rechaza |
| GSA_PEGAR | gas del paciente | R | R | R | — | rechaza |
| ANULAR_EVENTO | evento de la evolución | R | R | R | — | rechaza |
| DESEGRESAR | egreso de P1 (idArchivo) | — | — | R | R | rechaza (la cama tiene a P2) |
| INGRESAR_PACIENTE | ingreso en la cama | R | — | — | — | rechaza (cama ocupada) |
| ANULAR_ANEXO | anexo de P1 (idProc) | — | — | — | R | rechaza (sin clave de coordinación; con ella, la evolución de P1 está en el archivo; nunca toca a P2) |
| GUARDAR_EVOLUCION | evolución + cama | R | R | R | R | rechaza (cerrado; un ingreso, ES_INGRESO, va sin paciente solo si la cama sigue libre: sobre una cama ocupada se rechaza, M1 del #79, `test_ingreso_de_pestana_vieja_sobre_cama_ocupada_no_escribe`) |
| AGREGAR_HITO | hito + cama | R | R | R | — | rechaza (cerrado) |
| EVAL_REGISTRAR | medición + hito + cama | R | R | R | R (anulaId de P1) | rechaza (cerrado) |
| EPISODIO_ESCALA | ECF/Barthel/Charlson + hito | R | R | R | — | rechaza (cerrado) |
| ANEXAR_EVENTO | evento + hito + cama | R | R | R | — | rechaza (cerrado; antes escribía en P2 en a/b si P1 no tenía evolución viva de la cama en ese turno) |
| COORD_CORREGIR | ficha (coordinación) | R | R | P1 | — | a/b rechazan (cerrado); con (c) corrige el egreso (o la ficha viva) de P1, que es lo que la pantalla mostraba: correcto |
| COORD_CORREGIR_EVENTO | evento del celular (idEvento) | — | — | — | P1 | por id: anula el evento de P1, no toca a P2 |
| COORD_ANULAR_CONTROL (#76) | control del celular (idControl) | — | — | — | P1 | por id: solo el control de P1 + su marca |
| COORD_CORREGIR_VALOR (#76) | valor de un control | — | — | — | P1 | por id: solo el control de P1 + su marca |
| COORD_RESTAURAR_EVENTO (#76) | evento anulado | — | — | — | P1 | por id: restaura el evento de P1; no revive a P1 en la cama ni toca a P2 |
| COORD_ANULAR_GSA (#76) | gas (idGsa) | — | — | — | P1 | por id: solo el gas de P1 |

R = rechaza sin escribir · D = defecto (escribe en P2) · P1 = escribe solo en el registro de P1 (lo que se veía), sin
tocar a P2 ni revivir a P1 (`test_coordinacion_por_id_va_a_p1_y_no_toca_a_p2`).

### No aplica (no son de un paciente)

Se corren tras el alta de P1 y el ingreso de P2 y no tocan ninguna hoja de paciente (`test_no_aplica_…`):
SET_BANNER, AGREGAR_FASE, PLANTILLA_GUARDAR, PLANTILLA_RETIRAR (configuración y catálogos);
GUARDAR_SUGERENCIA, SET_SUGERENCIA_ESTADO, COORD_AVISO (buzón y avisos);
COORD_CAMBIAR_CLAVE, COORD_PEDIR_CODIGO, COORD_RECUPERAR, COORD_RESTABLECER, COORD_PIN_RESTABLECER (cuentas);
GUARDAR_VENTILADOR, MOVER_VENTILADOR, MOVER_VENTILADORES_LOTE, BAJA_VENTILADOR, REGISTRAR_FALLA_VM, EQUIPO_EN_USO
(el equipo, no el paciente); EQUIPO_CHECK (la cama revisada en el turno); GUARDAR_STOCK, AJUSTAR_STOCK,
ASIGNAR_STOCK con delta < 0 (la unidad es de la cama); GUARDAR_ENTREGA_TURNO (foto de la unidad que entrega quien la
emite); SET_ASIGNACION_TURNO (cama → kine); COORD_MOVIL_UNIR (#76: une dos estadías del celular por id, no la cama del
RCE). `test_el_barrido_cubre_todas_las_escrituras` falla si una escritura nueva queda sin clasificar.

## Celular (enlace Kaptus, lado del RCE: `kaptus_acciones` / `kaptus_lote`)

| Acción | Qué toca | a | b | c | d | Resultado |
|---|---|---|---|---|---|---|
| ingresoRce (cama ocupada) | completa la ficha | R | R | R | — | rechaza OTRO_PACIENTE_EN_CAMA, también (e) sin pid con la hora de ingreso de P1 (< 36 h), (ev) con P1 en `pidVisto`, (el) vista libre y (ex) `pidVisto` sin sentido (cerrado 8) |
| egresoRce | alta | R | R | R | — | rechaza (exige pid; P1 → «ya estaba» / «en otra cama») |
| guardarHistoria | historia de la cama | R | R | R | — | a/b rechazan SIN_VINCULO (cerrado 7); (c) OTRO_PACIENTE_EN_CAMA; un pid mal formado, SIN_VINCULO |
| sincronizar (CONTROL / EVENTO) | control o evento | R | R | R | R | rechaza (antes del ingreso de P2 / P1 ya no está / id ya guardado). Con P1 trasladado, (c) va a P1 en su cama nueva: correcto |
| misCamas, ubicarEquipos, altaEquipo, fichaEquipo, guardarReferencia, purgarReferencia | asignación, equipos, identidad cifrada del celular | | | | | no aplica |

## Lecturas que precargan un formulario (pedido de la revisión del #77)

Quien mira a P2 abre el formulario; variantes: (a) sin patientId, (b) en blanco, (s) de solo espacios (M2 del #79), (p2) con P2. Defecto = la respuesta trae
algo de P1.

| Lectura | a | b | s | p2 | Resultado |
|---|---|---|---|---|---|
| GET_EVOLUCION | R | R | R | R | sin fuga desde la pantalla (cerrado): sin patientId (o en blanco, o de solo espacios) solo devuelve la evolución viva del paciente de la cama; si no (archivada de P1, o «dos pacientes en ese turno»), «sin evolución». **Por el `token` del cuerpo la fuga sigue** (diferencia declarada: paridad con Diego, puerta de ensayo) |
| GET_EVO_TURNO | R | R | R | R | sin fuga en los 4 escenarios: lee solo EVOLUCIONES vivas y el alta archiva (el traslado mueve) la evolución de P1. La rama de `evoluciones_lectura.py:283-292` («la primera del turno» sin pid) elegiría a P1 solo si su evolución siguiera viva con ID_CAMA de la cama; no se alcanzó por alta, traslado ni egreso del celular |
| GET_EVOLUCION_PREVIA | R | R | R | R | sin fuga |
| GET_EVALUACIONES | R | R | R | R | sin fuga |
| GET_CAMA | R | R | R | R | sin fuga |

## Defectos

### Cerrados en `fix/pestana-vieja-defectos`

1. Pantalla (GUARDAR_EVOLUCION, AGREGAR_HITO, EVAL_REGISTRAR, EPISODIO_ESCALA, ANEXAR_EVENTO, COORD_CORREGIR en a/b):
   el paciente es obligatorio desde la pantalla (`rce/api/pid_pantalla.py`, CAMPOS; GUARDAR_EVOLUCION de un ingreso,
   `ES_INGRESO`, va sin él porque la cama está libre). El servidor lo compara bajo el candado y nunca lo escribe; el
   marcador `sin-pid:<cama>` vale en GUARDAR_EVOLUCION (`evolucion_escritura._rechazo_por_cama` con
   `camas.pid_coincide`) y ANEXAR_EVENTO (`eventos.anexar_evento_rapido`: con el marcador la evolución se ubica por la
   cama). El adaptador (`rce/pantalla/adaptador.js`, `completar`) manda el paciente capturado AL ABRIR el formulario
   (`abrirPanel`, `escalaDesdeTarjeta`, `medirDesdeTarjeta`, `evAbrir`) y, sin formulario capturado (guardias de
   Diego que guardan sin abrir el panel), el del último pintado de la grilla (M3); nunca el de DB al enviar; AGREGAR_HITO no lo
   llama la pantalla 0b22283 y COORD_CORREGIR lleva el `COORD_PID` de `coordAbrir`.
2. `kaptus_acciones.ingreso` (a/b): sin pid, sin `ts` válido y sin un RUT que calce con el de la cama, rechaza
   OTRO_PACIENTE_EN_CAMA si fuera a escribir (diferencia con Diego). Reemplazado por el cerrado 8, que ya no confía en `ts`.
3. `kaptus_acciones.guardar_historia` (c): si el celular manda `pid`, se compara bajo el candado
   (`camas.guardar_historia_entrega` → `otro_paciente`) y responde OTRO_PACIENTE_EN_CAMA. `movil` lo reenvía si viene.
4. GET_EVOLUCION (a/b/s) desde la pantalla: sin patientId (o en blanco, o de solo espacios: M2 del #79) solo la
   evolución viva del paciente de la cama (diferencia con Diego; su pantalla 0b22283 no llama a GET_EVOLUCION). Por el
   `token` del cuerpo sigue devolviendo la archivada, como Diego.
5. GUARDAR_EVOLUCION con `ES_INGRESO` y sin paciente sobre una cama que ya está ocupada (M1 del #79): un formulario de
   ingreso abierto con la cama libre llega cuando otro kine ya ingresó a P2. Antes quedaba exento del pid y, como
   sobre una cama ocupada ES_INGRESO no cuenta, se escribía sobre P2. Desde la pantalla,
   `evolucion_escritura._rechazo_por_cama` lo rechaza bajo el candado («recarga con 🔄»); un ingreso real sobre una
   cama libre sigue andando (`test_ingreso_real_sobre_cama_libre_sigue_escribiendo`). Por el `token` sigue como Diego.
6. `movil.acciones.guardar_historia`: un `pid` que viene y no tiene forma de pid responde SIN_VINCULO (antes se
   descartaba y la historia se guardaba sin comparar).

### Cerrados en `fix/celular-manda-pid` (exigían cambiar la app)

La app manda el paciente que el usuario **tenía a la vista, fijado al abrir** el formulario (`src/celular/
pacienteALaVista.ts`), no el que el censo diga al guardar: un refresco entremedio lo cambiaría por P2.

7. `guardarHistoria` (a/b): el `pid` es obligatorio; sin él (o en blanco) responde SIN_VINCULO sin escribir, y con el de
   otro, OTRO_PACIENTE_EN_CAMA bajo el candado. La app lo toma solo del vínculo del episodio de la tarjeta. Que el censo
   tenga a alguien en la cama no prueba que sea el mismo (puede ser P1, que nadie egresó, y la tarjeta de P2): sin
   vínculo, la tarjeta no muestra ni deja editar la historia hasta que el kine responda «¿Es el mismo?» viendo a quién
   tiene el RCE (revisión del PR #112). Tampoco si el vínculo y el censo dicen pacientes distintos, ni si el RCE tiene
   la cama libre; en cada caso dice qué hacer antes de dictar. Sin censo (sin señal) deja escribir y lo advierte.
8. `ingresoRce` (e): en una cama ocupada, sin `pid` del vínculo ni un RUT que calce, se exige `pidVisto`: el paciente que
   la cama tiene ahora (y la regla de 36 h de Diego sigue, sumada). Desde el 13-dic-2026 también identifica el código de
   paciente o número de ficha, si a alguno le falta el RUT, y `libre` con la misma hora al minuto ya no basta: el
   reintento del propio ingreso trae su RUT o su código. Cualquier otra cosa —una app anterior que no manda nada, P1,
   «libre» sin un RUT ni un código que calcen— rechaza OTRO_PACIENTE_EN_CAMA, también cuando no habría nada que
   escribir: esa respuesta lleva el pid y el celular lo adoptaba como vínculo. El guardado compara otra vez bajo el
   candado. Un primer ingreso en cama libre exige RUT o, en NN, código o ficha (FALTA_IDENTIFICACION). Si `pid` o `pidVisto` nombran a otro paciente, se rechaza
   aunque el RUT calce (en Diego el RUT manda): el formulario precargaba el RUT de la cama. Con la cama vista libre el
   RUT lo tecleó el kine y sí vale (otro kine ya lo ingresó). En la app, «Completar en el RCE» de un episodio sin vínculo
   sobre una cama ocupada pide primero confirmar que es el mismo, mostrando a quién tiene el RCE, y solo precarga nombre y
   RUT si son del paciente de la tarjeta.

`pidVisto` va aparte de `pid` porque el Apps Script de Diego cambia de regla si le llega un `pid` en ingresoRce
(`svc_kaptus.gs`, `kaptusIngreso`) y en cambio descarta los campos que no conoce (`svc_movil.gs`, `mov_ingresoHaciaRce`
arma el cuerpo con una lista fija; `guardarHistoria` pasa solo correo, cama y texto). Mientras la app hable con él, estos
dos defectos **siguen abiertos allá** (salvo lo que la app ya no deja mandar). Lo prueba el escenario `23_paciente_a_la_vista` del oráculo.

### Residuos declarados (no son de la pestaña vieja)

- GUARDAR_EVOLUCION con `ES_INGRESO` sobre una cama que ya se ocupó, por el `token` del cuerpo: va sin paciente y,
  como en Diego, se guarda sobre el que la cama tiene (desde la pantalla se rechaza: cerrado 5).
- COORD_CORREGIR con un patientId que no está en ninguna parte cae a `idCama` (como `_coordUbicar` de Diego); la
  pantalla 0b22283 no manda `idCama` en esa acción.
- Celular, vínculo automático: **cerrado el 13-dic-2026**. Un episodio del teléfono sin vínculo se unía al paciente que el
  RCE tuviera en esa cama si sus ingresos estaban a menos de 36 h. Ahora la app nunca une por la hora
  (`src/core/reflejo-rce.ts`, `src/core/camas.ts`): une el RCE, por RUT o código, al recibir el ingreso; si no puede, la
  tarjeta pregunta «¿Es el mismo?» y el «No» se recuerda. Mientras no se sepa, sus controles, eventos y traslados no salen
  al RCE (iban solo con la cama y quedaban en el otro paciente); se mandan al vincularse. Queda una unión equivocada si alguien responde «Sí» por error:
  el botón para separarla va aparte.
- Celular, cama ya libre: `ingresoRce` de un episodio vinculado con P1 sobre la cama que P1 dejó y nadie ocupó abre una
  estadía nueva con sus datos (como Diego). No toca a otro paciente.
- Cama ocupada sin PATIENT_ID, o con uno que no tiene forma de pid: el censo del celular no la trae con su pid, así que su
  historia e identificación se escriben desde la pantalla del RCE.
