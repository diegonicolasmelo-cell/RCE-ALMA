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
que se arregle, la prueba pasa y obliga a quitar la marca.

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
| **GUARDAR_EVOLUCION** | evolución + cama | **D** | **D** | R | R | **defecto** |
| **AGREGAR_HITO** | hito + cama | **D** | **D** | R | — | **defecto** |
| **EVAL_REGISTRAR** | medición + hito + cama | **D** | **D** | R | R (anulaId de P1) | **defecto** |
| **EPISODIO_ESCALA** | ECF/Barthel/Charlson + hito | **D** | **D** | R | — | **defecto** |
| **ANEXAR_EVENTO** | evento + hito + cama | **D*** | **D*** | R | — | **defecto** (*solo si P1 no tiene evolución viva de la cama en ese turno: `p1-sin-evolucion-del-turno`, `p1-trasladado`; con ella la protege, de rebote, la evolución archivada o la ambigüedad) |
| **COORD_CORREGIR** | ficha (coordinación) | **D** | **D** | P1 | — | **defecto** en a/b; con (c) corrige el egreso (o la ficha viva) de P1, que es lo que la pantalla mostraba: correcto |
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
| **ingresoRce** (cama ocupada) | completa la ficha | **D** | **D** | R | — | **defecto**: completa a P2 con el RUT de P1 |
| egresoRce | alta | R | R | R | — | rechaza (exige pid; P1 → «ya estaba» / «en otra cama») |
| **guardarHistoria** | historia de la cama | **D** | **D** | **D** | — | **defecto**: va por número de cama, ignora el pid |
| sincronizar (CONTROL / EVENTO) | control o evento | R | R | R | R | rechaza (antes del ingreso de P2 / P1 ya no está / id ya guardado). Con P1 trasladado, (c) va a P1 en su cama nueva: correcto |
| misCamas, ubicarEquipos, altaEquipo, fichaEquipo, guardarReferencia, purgarReferencia | asignación, equipos, identidad cifrada del celular | | | | | no aplica |

## Lecturas que precargan un formulario (pedido de la revisión del #77)

Quien mira a P2 abre el formulario; variantes: (a) sin patientId, (b) en blanco, (p2) con P2. Defecto = la respuesta trae
algo de P1.

| Lectura | a | b | p2 | Resultado |
|---|---|---|---|---|
| **GET_EVOLUCION** | **D** | **D** | R | **defecto** (p2-sin-evolucion y p2-con-evolucion): sin paciente ubica `CAMA_<cama>_<turno>` también en EVOLUCIONES_ARCHIVO y devuelve la evolución de P1 egresado |
| GET_EVO_TURNO | R | R | R | sin fuga en los 4 escenarios: lee solo EVOLUCIONES vivas y el alta archiva (el traslado mueve) la evolución de P1. La rama de `evoluciones_lectura.py:283-292` («la primera del turno» sin pid) elegiría a P1 solo si su evolución siguiera viva con ID_CAMA de la cama; no se alcanzó por alta, traslado ni egreso del celular |
| GET_EVOLUCION_PREVIA | R | R | R | sin fuga |
| GET_EVALUACIONES | R | R | R | sin fuga |
| GET_CAMA | R | R | R | sin fuga |

## Defectos (sin arreglar; xfail strict)

1. `rce/api/pid_pantalla.py:22` (CAMPOS): GUARDAR_EVOLUCION, AGREGAR_HITO, EVAL_REGISTRAR, EPISODIO_ESCALA,
   ANEXAR_EVENTO y COORD_CORREGIR no exigen el paciente desde la pantalla. La comparación solo corre si viene:
   `timeline.py:242` (paciente_de_la_cama; la usan `timeline.py:268`, `evaluaciones.py:142` y `:255`),
   `evolucion_escritura.py:403/417` (PATIENT_ID), `eventos.py:235` (ANEXAR_EVENTO, solo sin evolución),
   `coordinacion.py:381` (ubicar cae a idCama). Escenario: (a)/(b) por la pantalla → escribe en P2.
2. `rce/logica/kaptus_acciones.py:441` (ingreso, cama ocupada): sin pid y con la cama de P2 sin RUT, completa a P2 con
   el RUT/datos que manda el celular viejo (de P1).
3. `rce/logica/kaptus_acciones.py:575` (guardar_historia): va solo por número de cama; la historia dictada para P1 queda
   en P2, con o sin pid.
4. `rce/logica/evoluciones_lectura.py:144-152` (GET_EVOLUCION sin patientId): devuelve la evolución archivada de P1 a
   quien abre la cama de P2.
