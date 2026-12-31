"""Despacho de la puerta del celular: `doPost`/`doGet` de webapp.gs + `movilEsDelCelular`, `mov_procesarPost` y
`mov_procesarGet` de svc_movil.gs. Las funciones reciben el cuerpo (o los parámetros GET) ya leídos y la hora, y
devuelven el dict de la respuesta; la vista (`movil/vistas.py`) pone HTTP, CORS y el ERROR_INTERNO."""
from datetime import datetime

from django.conf import settings

from rce.api import solo_lectura
from rce.logica import autoria, indivisible, js
from rce.logica.candado import Ocupado

from . import (accesos, acciones, auditoria, auditoria_admin, avisos, codigo, coord_telefono, dotacion, huella, ingreso, llaves, pases,
               pautas, pc_respaldo, registros)

# Diferencias deliberadas con svc_movil.gs / webapp.gs (se copian a servidor/LEEME.md).
DIFERENCIAS = (
    "Una excepción responde {ok:false,error:'ERROR_INTERNO'} sin `detalle`: los errores no devuelven datos.",
    "POST sin llave válida (o con JSON ilegible) responde PUERTA_CERRADA directo: Pulse es otra puerta (bloque 3).",
    "GET sin token ni recurso responde PUERTA_CERRADA: Django no sirve aquí la página de Apps Script.",
    "registrarLlaves y registrarEstacion responden siempre REGISTRO_CERRADO: las llaves van al .env (decisión 3).",
    "Las llaves se comparan por su huella en tiempo constante; sin MOVIL_LLAVE_HASH la puerta está cerrada.",
    "login bloquea 15 min al 5.º fallo seguido (USUARIO_BLOQUEADO + minutos), tiene límite por origen y por correo "
    "(OCUPADO_REINTENTAR) y devuelve además `sesion` y `vence` (decisiones 1 y 2).",
    "definirPin respeta el bloqueo, un PIN actual errado cuenta como fallo y cambiar el PIN cierra las sesiones del "
    "correo.",
    "El PIN vive en movil.Credencial con el hasher de Django más MOVIL_PIMIENTA; no se muda el de la planilla.",
    "sincronizar, guardarReferencia y purgarReferencia escriben en UNA transacción: un lote > 200, un registro sin "
    "id o un DATO_NO_CIFRADO a mitad del lote no dejan nada escrito (hoy queda escrito lo anterior).",
    "purgarReferencia borra todas las filas del episodio y ninguna otra (hoy borra solo la última si la planilla trae "
    "duplicadas, y con un id repetido en el pedido borraría también la fila que sube a su lugar).",
    "Si el reenvío al RCE lanza, `rce` es {estado:'error'} sin `detalle`.",
    "El enlace con el RCE es una llamada interna: desaparece KAPTUS_SERVIDOR_TOKEN y RCE_SIN_RESPUESTA no lleva `http`.",
    "Con MOVIL_EXIGIR_SESION=1 toda acción con la llave de la app (salvo login y definirPin) exige `sesion` y que "
    "los autores declarados sean el de la sesión (SESION_INVALIDA); además todo ítem de paraRce trae `autor`, todo "
    "registro algún autor y las acciones que firman su `correo`, y la `firma` del cliente se descarta (la pone el "
    "servidor). Apagado por defecto: igual que hoy.",
    "Sin la base clínica (alias `rce`) toda petición con una llave válida responde SIN_BASE_CLINICA y nada más; sin "
    "llave válida, PUERTA_CERRADA.",
    "historias e ingresoRce dejan una fila en el registro de accesos (diseño 6.3) cuando entregan nombre o RUT; si "
    "la fila no se puede escribir, responden ERROR_INTERNO y la identidad no sale.",
    "KAPTUS_NOMBRES_CELULAR y KAPTUS_RUT_CELULAR valen apagado si falta su fila en CONFIG (decisión 5; hoy, "
    "encendido).",
    "Del lado del RCE, la parte del lote de desdeKaptus que va bajo candado y cada función de camas y equipos "
    "corren en una transacción: un error a mitad no deja nada escrito, y el mensaje lleva solo el tipo de error (hoy queda lo escrito y el mensaje).",
    "Los recortes de texto cuentan unidades UTF-16 como `slice` de JS, pero sin dejar medio carácter suelto.",
    "ingresoRce, en sus tres ramas, entrega nombre y edad solo con KAPTUS_NOMBRES_CELULAR encendido y RUT solo con "
    "KAPTUS_RUT_CELULAR encendido (hoy los entrega siempre).",
    "Con MOVIL_PRIMER_PIN=temporal (por defecto) el primer PIN exige como pinActual un PIN temporal vigente de "
    "coordinación (`manage.py movil_pin_temporal`); sin él, PIN_ACTUAL_INCORRECTO. El temporal no sirve para login "
    "(PIN_NO_DEFINIDO). Hoy el primer PIN lo define cualquiera con la llave de la app (MOVIL_PRIMER_PIN=libre).",
    "Toda petición cuenta por origen (MOVIL_LIMITE_PETICIONES_ORIGEN, 1200 por minuto); pasado el tope responde "
    "OCUPADO_REINTENTAR. Hoy no hay límite.",
    "Con RCE_SOLO_LECTURA=1 (corte, diseño 7.1) las acciones que escriben responden OCUPADO_REINTENTAR sin escribir; "
    "login, definirPin y las lecturas siguen. Una sesión abierta en la pantalla del RCE no sirve en el celular.",
    "Con MOVIL_EXIGIR_SESION, entradaHuella y errorCelular exigen `correo` y que sea el de la sesión (también un "
    "`rut` declarado cuenta como autor): nadie anota en la auditoría a nombre de otro. Sin el ajuste, igual que hoy.",
    "Con RCE_SOLO_LECTURA=1, errorCelular responde OCUPADO_REINTENTAR como en Diego (8e73e64: no está en "
    "_MOV_ACCIONES_LECTURA); pautaListar y auditoriaLeer siguen (lecturas) y pautaGuardar y pautaAnular se cortan.",
    "El pase del login (Supervisión, Coordinación y admin) vive en movil.Pase (solo su huella), no en Propiedades; "
    "un pase de más de 200 caracteres no se busca; cambiar el PIN o emitir un PIN temporal borra los pases del correo "
    "(en Diego solo supervisionCrearUsuarios); la pantalla del RCE no recibe pase.",
    "Con MOVIL_EXIGIR_SESION, pautaGuardar, pautaListar, pautaAnular y auditoriaLeer exigen además que el pase sea de "
    "la persona de la sesión (SESION_INVALIDA). Sin el ajuste, basta el pase, como en Diego.",
    "pautaGuardar exige una cama entera de 1 a 40 en las pautas con paciente (Diego acepta cualquier parseInt distinto "
    "de 0); pautaListar entrega la «RUT o CP» solo con KAPTUS_RUT_CELULAR encendido y deja fila en el registro de "
    "accesos cuando la entrega.",
    "auditoriaLeer entrega vacío el `detalle` de las filas del RCE (AUDIT_LOG.RESUMEN es columna de identidad: Diego "
    "deja ahí nombre y RUT en algunas acciones).",
    "errorCelular, antes de cambiar por «#» las corridas de 6 o más dígitos, cambia por «#» todo RUT con o sin puntos "
    "y guion («12.345.678-9», «9.876.543-k», también pegado a letras): en Diego un RUT con puntos o guion no tiene 6 "
    "dígitos seguidos y queda entero en la auditoría.",
    "guardarHistoria exige el `pid` del paciente que el celular tenía a la vista (sin él, SIN_VINCULO) y lo compara con "
    "el de la cama (OTRO_PACIENTE_EN_CAMA); ingresoRce en una cama ocupada, sin `pid` ni un RUT (o, si a alguno le "
    "falta, un código de paciente o número de ficha) que calce, exige en `pidVisto` al paciente de la cama: la hora de "
    "ingreso ya no une, ni siquiera al minuto. Un `pid` o `pidVisto` de otro paciente se rechaza aunque el RUT calce. Diego guarda por número de cama, "
    "completa con la hora a menos de 36 h, deja que el RUT mande sobre el pid y descarta los dos campos nuevos.",
    "Con MOVIL_SIN_LLAVE=1 (ingreso sin enlace, apagado por defecto) una petición sin llave se atiende como la app: "
    "login y definirPin van sin sesión y todo lo demás (POST y GET, con o sin llave) la exige con las reglas de "
    "MOVIL_EXIGIR_SESION; una llave inválida se rechaza y lo de estación sigue con la suya. Todo rechazo de login es "
    "PIN_INCORRECTO y todo rechazo de definirPin es PIN_ACTUAL_INCORRECTO (también bloqueado o con un correo que no "
    "existe), y la clave nueva lleva 8 caracteres o más.",
    "Con la sesión exigida, el titular de un episodio no cuenta como autor: el servidor le pone `rutAutor` = quien lo "
    "sube, sin tocar `rutTitular`, y el perfil que se revisa es el de quien sube. La fecha de filtro que la app copia "
    "del RCE (origen RCE, sin autor) se acepta y queda con `subidoPor`. En Diego se guardan tal como llegan.",
    "Con la sesión exigida, `leer` y `dotacion` también se piden por POST, para que la sesión no quede en la URL; sin el "
    "ajuste responden ACCION_DESCONOCIDA, como en Diego.",
    "Con MOVIL_SIN_LLAVE los fallos de ingreso del celular tienen su propio tope por origen "
    "(MOVIL_LIMITE_FALLOS_ORIGEN, 300 en 15 minutos), aparte del de la pantalla del RCE, que siempre tiene el suyo "
    "(RCE_LIMITE_FALLOS_ORIGEN, también 300).",
    "El PIN temporal es de 8 dígitos (en Diego, 6) y emitirlo borra el bloqueo y los fallos de esa persona, incluido el "
    "tope por correo: rige también con MOVIL_SIN_LLAVE y MOVIL_EXIGIR_SESION apagados.",
    "Con la sesión exigida, `cerrarSesion` borra la sesión que se presenta, y solo esa, y `leerReferencia` entrega por "
    "POST, con la llave de estación, lo mismo que `?recurso=referencia`, para que esa llave no quede en la URL; sin el "
    "ajuste ninguna hace nada: ACCION_DESCONOCIDA, o TOKEN_INVALIDO si `leerReferencia` llega con la llave de la app.",
    "Con MOVIL_CODIGO_CORREO=1 (apagado por defecto; además exige MOVIL_SIN_LLAVE) `pedirCodigo` y `definirConCodigo` "
    "dejan crear o recuperar la clave con un código de un solo uso que llega al correo de la dotación; ninguna dice si el "
    "correo existe. Sin el ajuste responden ACCION_DESCONOCIDA, como en Diego.",
    "Una acción que escribe guarda el cambio, su línea de bitácora y su registro de accesos en una sola transacción, "
    "o no guarda nada y responde OCUPADO_REINTENTAR (la app lo vuelve a mandar). En Diego la auditoría nunca rompe la"
    " operación: el cambio queda aunque la línea se pierda. Los ingresos, los rechazos y las lecturas siguen aunque "
    "la línea falle; el PIN (que vive en otra base) no cambia sin su línea.",
    "Lo que `sincronizar` manda al RCE entra a la cola de pendientes en la misma transacción que guarda las hojas del"
    " celular, antes de intentar la entrega, y sale al confirmarse; un ítem con un id que el RCE no acepta no entra y"
    " se rechaza solo. El lote entero del RCE es otra transacción con su línea KAPTUS_ENLACE. Lo que espera de un "
    "paciente se entrega antes que su egreso. Si el cierre de la cola no obtiene el candado, lo ya entregado se "
    "reenvía y se confirma sin repetirlo: controles y eventos por id; los egresos, que no quedan como evento, por id "
    "y hora. Un egreso con hora anterior (o del mismo minuto) al último desegreso de ese episodio se rechaza "
    "EGRESO_DESHECHO, sin dar el alta. Un ítem que hace fallar el lote se aparta con ERROR_INTERNO si lo demás entra."
    " En Diego, si no se obtiene el candado, lo nuevo que no llegó al RCE se pierde.",
    "Lo que escribe el celular se anota con su autor, la cama y el paciente: en AUDIT_LOG (KAPTUS_*; en Diego, «pulse» y "
    "KAPTUS sin paciente) y en MOVIL_AUDITORIA lo que entra a las hojas del celular (`registros_guardados`) y las "
    "correcciones del RCE que baja `leer` (`correcciones_rce`), que en Diego no dejan línea. El correo va tal cual si lo "
    "respalda la sesión y como `declarado:<correo>` si solo lo dice el teléfono (lo que tiene forma de RUT no cuenta como "
    "correo); si quien sube no es quien firma, se nombran los dos. Es una línea por paciente y autor en cada lote, con tipos, conteos e ids, y a lo más 30 por lote. "
    "`rce_perdido` ya no copia los registros enteros, solo lo que los ubica. Las columnas son las de Diego.",
    "El RUT es obligatorio mientras el paciente esté hospitalizado: ingresoRce en una cama libre sin RUT ni, en NN, un "
    "código de paciente o número de ficha (con algún número) responde RCE_FALTA_IDENTIFICACION, y leerHistorias dice en "
    "cada cama del censo si le falta (`faltaRut`), sin mandar el RUT. En Diego el RUT es opcional.",
    "Con MOVIL_HUELLA=1 (apagado por defecto; además exige MOVIL_SIN_LLAVE) se puede entrar con una llave del teléfono (huella o "
    "Face ID) que el servidor verifica: `opcionesIngresoHuella` e `ingresarHuella` van sin sesión, toda negativa es "
    "HUELLA_NO_RECONOCIDA y la sesión es la misma de `login`, que además trae `huella`. Activarla pide la sesión y la "
    "clave; cambiar la clave la invalida, y sin su línea de auditoría no abre. Sin el ajuste responden "
    "ACCION_DESCONOCIDA. En Diego la huella la mira solo el teléfono.",
    "Ninguna evaluación fuera de la hospitalización (Manuel, 14-dic-2026; en Diego, desde la 7.32), en la "
    "tarjeta, la evolución, Coordinación y el celular. Una sola regla, `rce/logica/rango.py`, por turno: desde "
    "el turno de ingreso (a las 02:00 del 5 es la Noche del 4; sin hora o con una futura, también la Noche del "
    "día anterior; el turno de la evolución de ingreso, si es el inmediatamente anterior, cuenta mientras "
    "Coordinación no fije el ingreso); sin fecha de ingreso no hay piso, pero el techo sí vale. Fuera de rango "
    "se rechaza entero y sin escribir: EVAL_REGISTRAR, GUARDAR_EVOLUCION con evaluaciones nuevas, el evento "
    "EVALUACION del celular (ANTES_DEL_INGRESO, aun con `pid`), la corrección de su hora y el cambio de la hora "
    "de ingreso desde la evolución si deja afuera mediciones que estaban dentro. Coordinación, al cambiar el "
    "ingreso (también solo la hora) o el egreso, no frena: responde cuántas quedan afuera (`fueraDeRango`). Una "
    "hora de ingreso futura se rechaza sin escribir; solo de madrugada, una desde las 12:00 con la fecha de hoy "
    "pasa al día anterior (`avisoIngreso`). Un ULT_MRC, ULT_FSS, ULT_PIM o TS_DATOS_VA fechado fuera del rango "
    "es de otro paciente, y también un ULT_DINAMO, ULT_COOP o ULT_PS (no llevan fecha) sin un registro propio: "
    "se lee vacío (tarjeta, campana, entrega, auditoría de calidad), la evolución siguiente no lo arrastra y el "
    "ingreso en una cama libre no lo hereda. Al corregir el ingreso, el espejo se rehace desde lo propio. "
    "`rce_limpiar_espejo` lista cama y campo, y con `--escribir` los vacía (cambio de datos: exige el OK de "
    "Manuel). Si la cama no tiene ingreso escrito y fijarlo en este turno dejaría afuera mediciones propias, la "
    "evolución se guarda, el ingreso queda vacío y `avisoIngreso` pide que Coordinación lo escriba. Al corregir "
    "un turno pasado se juzga con el ingreso ya guardado. Techo (Manuel, 15-dic-2026, como la 7.32): quien "
    "sigue hospitalizado no tiene nada de un turno posterior al de hoy («posterior al día de hoy»; la Noche en "
    "curso pasada la medianoche es de ayer y entra). Sin fecha de ingreso, ULT_COOP y ULT_PS se leen vacíos si "
    "la cama no tiene ULTIMO_TURNO_KEY o es de un turno posterior a hoy (la regla de Diego para ese caso; con "
    "fecha de ingreso sigue el respaldo por evolución). COORD_CORREGIR responde siempre `fueraDeRango` (0 = "
    "ninguna) y GUARDAR_EVOLUCION siempre `avisoIngreso` (\"\" = sin aviso), como Diego. En 0b22283 nada de esto "
    "se comprueba.",
    "Lo que el RCE rechaza por ANTES_DEL_INGRESO y trae `pid` queda en la cola y se reintenta en cada sincronía, "
    "sin tocar la cama: si se corrige el ingreso, entra solo y una vez, siempre en su episodio. Sale si el "
    "paciente ya no está o a los 7 días (`rce_perdido`). No frena el alta, y un egreso nunca espera así. Se anota "
    "al empezar a esperar y al salir sin entrar. Si mientras esperaba se corrigió su hora, vale la última; si se "
    "anuló, entra como anulado y no llega a la cama. En Diego todo rechazo sale de la cola.",
    "Con MOVIL_CONTROLES_DESDE_INGRESO=1 (apagado por defecto; encenderlo exige el acuerdo de Manuel y Diego) "
    "también los controles y los demás eventos del celular con `pid` entran solo desde el turno de ingreso: "
    "antes, ANTES_DEL_INGRESO, y esperan como en la 44. Una anulación pasa siempre (pero no hace entrar un "
    "control anterior al ingreso), y una corrección si no deja "
    "su evento antes del ingreso. Apagado es como en Diego: con `pid` no hay límite (su decisión del 8-dic, para "
    "el ingreso escrito tarde en el PC).",
    "Con MOVIL_PC_RESPALDO=1 (apagado por defecto; exige la sesión) el PC de las hojas APK puede tener un "
    "permiso propio que no vence con el turno: lo da y lo quita Coordinación o un administrador "
    "(`respaldoAutorizar` pide además su clave, `respaldoListar`, `respaldoQuitar`). Sin sesión y con él, de "
    "los pacientes con APK firmada, en cama o egresados hace a lo más MOVIL_RESPALDO_DIAS_EGRESO días, "
    "`respaldoLeer` entrega la ficha del celular (datos clínicos y texto libre, sin nombre ni RUT) y sus APK, "
    "y `respaldoRun` el RUT, con su fila en el registro de accesos a nombre del PC. Si a una ficha le "
    "pusieron dos episodios del RCE distintos, su RUT no sale. MOVIL_AUDITORIA lleva una línea por día y por IP "
    "del uso (`pc_respaldo_uso`) y de los intentos con uno quitado o vencido (`pc_respaldo_rechazado`). No depende de "
    "KAPTUS_RUT_CELULAR. No sirve para nada más ni escribe datos clínicos. Sin el ajuste responden "
    "ACCION_DESCONOCIDA. Diego no lo tiene.",
    "El rol TENS (primera fila del correo en MOVIL_USUARIOS, rol que empieza con TENS; Manuel, 21-dic-2026) no sube nada "
    "de kinesiología: el control por perfil lo trata como Supervisión (SOLO_LECTURA, también en ingresoRce, egresoRce y "
    "altaEquipo). Una sesión TENS, o sin la sesión exigida un correo TENS declarado, solo usa login, cerrarSesion, "
    "definirPin, pedirCodigo, definirConCodigo, las seis de la huella, entradaHuella, errorCelular, historias, "
    "dotacion (solo su propia fila, con `parcial`) y tensSincronizar; todo lo demás, por POST o GET (`leer` incluida), responde SOLO_TENS y deja "
    "`rechazo_rol_tens` en MOVIL_AUDITORIA. tensSincronizar (el servicio de `/tens/`) exige siempre la sesión, aunque "
    "MOVIL_EXIGIR_SESION esté apagado (sin ella, SESION_INVALIDA; con la de otro rol, NO_ES_TENS), y el autor, el nombre y "
    "la hora salen de la sesión, de MOVIL_USUARIOS y del servidor. A un TENS, historias le entrega solo cama y nombre de cada paciente y del censo "
    "cama, ocupada, pid, ingreso, sexo y edad: sin historias, RUT, diagnóstico ni enlaces. Sin MOVIL_EXIGIR_SESION un "
    "teléfono que no declara el correo del TENS no se reconoce como TENS: antes de dar de alta TENS reales tiene que "
    "estar encendido. Diego no tiene el rol TENS (lo trata como kinesiólogo).",
    "Las lecturas del censo y de los equipos (historias, inventario) dejan en AUDIT_LOG (KAPTUS_HISTORIAS, "
    "KAPTUS_INVENTARIO; en Diego, «pulse») a la persona: el correo de la sesión, `declarado:<correo>` si solo lo "
    "dice el teléfono, o «pulse» si no hay nadie a quien nombrar (plan TENS en RCE Kaptus, tarea 7; vale también "
    "para kinesiología). FIRMA KAPTUS y ENTIDAD PULSE siguen como en Diego. Quién vio un nombre queda además en "
    "el registro de accesos.",
    "historias entrega además el `diagnostico` de cada paciente (hasta 160 caracteres; si lleva un RUT, no sale) solo "
    "con la sesión vigente de alguien de Supervisión, para su hoja de pacientes (Manuel, 30-dic-2026). A los demás "
    "perfiles, o con un correo solo declarado, no les llega, como en Diego.",
)

# Lo único que usa una sesión TENS (PRD_TENS_EN_RCE_KAPTUS R2, R3), para leer y para escribir. `leer` queda fuera: entrega
# episodios, controles y eventos de kinesiología. `dotacion` le entrega solo su fila (`_dotacion`): sin ella la app no
# sabe quién entró en un teléfono nuevo.
PERMITIDAS_TENS = frozenset((
    "login", "cerrarSesion", "definirPin", "pedirCodigo", "definirConCodigo",
    "opcionesRegistroHuella", "registrarHuella", "opcionesIngresoHuella", "ingresarHuella", "listarHuellas",
    "quitarHuella", "entradaHuella", "errorCelular", "historias", "tensSincronizar", "dotacion",
))
SOLO_TENS = {"ok": False, "error": "SOLO_TENS"}

ACCIONES_CON_PASE = ("pautaGuardar", "pautaListar", "pautaAnular", "auditoriaLeer")

_IDENTIDAD = ("guardarReferencia", "purgarReferencia", "leerReferencia")
_SIN_SESION = ("login", "definirPin", "pedirCodigo", "definirConCodigo", "opcionesIngresoHuella", "ingresarHuella",
               "respaldoLeer", "respaldoRun")   # las dos últimas, con el permiso del PC (`pc_respaldo`)
# Acciones que Diego no tiene: solo existen con la sesión exigida.
_SOLO_CON_SESION_EXIGIDA = ("leer", "dotacion", "leerReferencia", "cerrarSesion", "examenes")
_SOLO_CON_CODIGO = ("pedirCodigo", "definirConCodigo")
_SOLO_CON_HUELLA = ("opcionesRegistroHuella", "registrarHuella", "opcionesIngresoHuella", "ingresarHuella",
                    "listarHuellas", "quitarHuella")
_SOLO_CON_RESPALDO = ("respaldoAutorizar", "respaldoListar", "respaldoQuitar", "respaldoLeer", "respaldoRun")
# Toda otra acción que no sea lectura corre en una transacción con su línea de bitácora (`rce.logica.indivisible`).
# `sincronizar` arma las suyas: lo del celular se guarda aunque el RCE no responda. `errorCelular` solo escribe su línea: no
# espera el candado de las escrituras clínicas.
# `tensSincronizar` escribe solo en la base `default`, bajo el candado de TENS (`tens.servicio.acceso.bajo_candado`).
ESCRIBEN_POR_SU_CUENTA = ("sincronizar", "errorCelular", "tensSincronizar")
ESPERA_CANDADO_S = 20
PUERTA_CERRADA = {"ok": False, "error": "PUERTA_CERRADA"}
TOKEN_INVALIDO = {"ok": False, "error": "TOKEN_INVALIDO"}
REGISTRO_CERRADO = {"ok": False, "error": "REGISTRO_CERRADO"}


def _con_registro(accion: str, cuerpo: dict, ahora: datetime, origen: str, hacer, quien: "str | None" = None) -> dict:
    """Corre una acción que puede entregar nombre o RUT y deja su fila en el registro de accesos (diseño 6.3) antes
    de devolver la respuesta. Si el registro falla, la excepción sube (ERROR_INTERNO): sin registro no sale nada.
    `quien`, si se da, manda sobre la sesión o el correo declarado (pautaListar: el dueño del pase)."""
    entregados: list = []
    respuesta = hacer(entregados)
    accesos.registrar(ahora=ahora, quien=quien or accesos.quien(cuerpo, ahora), desde=origen, accion=accion,
                      episodios=entregados)
    return respuesta


def _acciones() -> dict:
    """{accion: función(cuerpo, ahora, origen)}. Se arma en cada llamada para que una prueba pueda reemplazar una."""
    return {
        "guardarReferencia": lambda c, a, o: registros.guardar_referencia(c.get("referencias"), a),
        "purgarReferencia": lambda c, a, o: registros.purgar_referencia(c.get("episodioIds"), a),
        "leerReferencia": lambda c, a, o: {"ok": True, "referencias": registros.leer_referencias()},
        "login": ingreso.login,
        "cerrarSesion": lambda c, a, o: ingreso.cerrar_sesion(c),
        "definirPin": ingreso.definir_pin,
        "pedirCodigo": codigo.pedir_codigo,
        "definirConCodigo": codigo.definir_con_codigo,
        "opcionesRegistroHuella": huella.opciones_registro,
        "registrarHuella": huella.registrar,
        "opcionesIngresoHuella": huella.opciones_ingreso,
        "ingresarHuella": huella.ingresar,
        "listarHuellas": huella.listar,
        "quitarHuella": huella.quitar,
        # Entrar a Coordinación en el PC confirmando aquí (Manuel, 17-dic-2026): exigen la sesión aunque no se exija.
        "coordPendiente": coord_telefono.pendiente,
        "coordOpcionesHuella": coord_telefono.opciones_huella,
        "coordAprobar": coord_telefono.aprobar,
        "coordRechazar": coord_telefono.rechazar,
        "respaldoAutorizar": pc_respaldo.autorizar,
        "respaldoListar": pc_respaldo.listar,
        "respaldoQuitar": pc_respaldo.quitar,
        "respaldoLeer": pc_respaldo.leer,
        "respaldoRun": pc_respaldo.runs,
        "entradaHuella": avisos.entrada_huella,
        "errorCelular": avisos.error_celular,
        "registrarEstacion": lambda c, a, o: dict(REGISTRO_CERRADO),
        "sincronizar": lambda c, a, o: registros.sincronizar(c, a),
        # Lo del TENS (PRD_TENS_EN_RCE_KAPTUS R10): siempre con la sesión, aunque no se exija.
        "tensSincronizar": lambda c, a, o: _tens_sincronizar(c, a),
        # Las lecturas de los GET, para que la sesión no viaje en la URL; solo con la sesión exigida (_SOLO_CON_SESION_EXIGIDA).
        "leer": lambda c, a, o: registros.leer(js.o(c.get("desde"), ""), a),
        "dotacion": lambda c, a, o: _dotacion(c, a),
        "historias": lambda c, a, o: _con_registro("historias", c, a, o, lambda e: _historias(c, a, e)),
        # Datos clínicos sin identidad: solo con la sesión exigida (Diego, 17-dic-2026), nunca con la pura llave de la app.
        "examenes": lambda c, a, o: acciones.examenes(c.get("pid"), a),
        "inventario": lambda c, a, o: acciones.inventario(a),
        "ubicarEquipos": lambda c, a, o: acciones.ubicar_equipos(c.get("correo"), c.get("movimientos"), a),
        "ingresoRce": lambda c, a, o: _con_registro("ingresoRce", c, a, o,
                                                    lambda e: acciones.ingreso_rce(c.get("correo"), c.get("datos"), a, e)),
        "egresoRce": lambda c, a, o: acciones.egreso_rce(c.get("correo"), c.get("cama"), c.get("pid"),
                                                         c.get("destino"), a),
        "altaEquipo": lambda c, a, o: acciones.alta_equipo(c.get("correo"), c.get("nombre"), c.get("categoria"),
                                                           c.get("modelo"), a),
        "fichaEquipo": lambda c, a, o: acciones.ficha_equipo(c.get("correo"), c.get("equipo"), c.get("serie"),
                                                             c.get("confirmar"), a),
        "misCamas": lambda c, a, o: acciones.mis_camas(c.get("correo"), c.get("camas"), a),
        "guardarHistoria": lambda c, a, o: acciones.guardar_historia(c.get("correo"), c.get("cama"),
                                                                     c.get("texto"), a, pid=c.get("pid")),
        # 📋 Pautas IAAS (svc_pautas.gs) y 🛡️ auditoría (svc_movil_auditoria.gs): además de la llave, el pase.
        "pautaGuardar": lambda c, a, o: pautas.guardar(c.get("pase"), c.get("registro"), a),
        "pautaListar": lambda c, a, o: _con_registro(
            "pautaListar", c, a, o, lambda e: pautas.listar(c.get("pase"), c.get("mes"), a, e),
            quien=(pases.correo_de(c.get("pase"), a) or "")[:254] or None),
        "pautaAnular": lambda c, a, o: pautas.anular(c.get("pase"), c.get("id"), a),
        "auditoriaLeer": lambda c, a, o: auditoria_admin.leer(c.get("pase"), a),
    }


ACCIONES = ("registrarLlaves",) + tuple(_acciones())


def correo_tens(cuerpo: dict, ahora: datetime) -> "str | None":
    """El correo TENS que hace el pedido, o None. Manda la sesión vigente (se exija o no). Sin la sesión exigida también
    cuenta cualquier correo declarado (`ingreso._autores_declarados`): la app de hoy no manda sesión. Con la sesión
    exigida un correo declarado no cuenta (los declarados tienen que ser el de la sesión), así nadie averigua quién es
    TENS sin entrar. El rol sale de la dotación del servidor (`dotacion.tens`, primera fila)."""
    tens = dotacion.tens()
    if not tens:
        return None
    correo = ingreso.sesion_vigente(cuerpo.get("sesion"), ahora)
    if correo is not None:
        return correo if correo in tens else None
    if ingreso.sesion_exigida():
        return None
    return next((a for a in sorted(ingreso._autores_declarados(cuerpo)) if a in tens), None)


def rol_tens(cuerpo: dict, ahora: datetime) -> bool:
    return correo_tens(cuerpo, ahora) is not None


def _rechazo_tens(cuerpo: dict, ahora: datetime, accion: str) -> "dict | None":
    """SOLO_TENS, con su línea en MOVIL_AUDITORIA, si quien pide es TENS y la acción no es de las suyas."""
    if accion in PERMITIDAS_TENS:
        return None
    correo = correo_tens(cuerpo, ahora)
    if correo is None:
        return None
    # El detalle es el nombre de la acción solo si es una de la puerta: un texto del teléfono no llega a la auditoría.
    auditoria.registrar(ahora, correo, "rechazo_rol_tens", accion if accion in ACCIONES else "ACCION_DESCONOCIDA")
    return dict(SOLO_TENS)


_CENSO_TENS = ("cama", "ocupada", "pid", "ingreso", "sexo", "edad")


def _para_tens(respuesta: dict) -> dict:
    """historias para un TENS: sin historias ni enlaces; de cada paciente solo cama y nombre (fuera edad y RUT, aunque
    KAPTUS_RUT_CELULAR esté encendido) y de cada cama del censo solo cama, ocupada, pid, ingreso, sexo y edad."""
    if not isinstance(respuesta, dict) or respuesta.get("ok") is not True:
        return respuesta
    # Lista de lo que pasa, no de lo que se quita: una llave nueva de `historias` no le llega al TENS sin decidirlo.
    salida = {k: respuesta[k] for k in ("ok", "estado") if k in respuesta}
    salida["historias"] = []
    pacientes = [{"cama": p.get("cama"), "nombre": p.get("nombre")} for p in respuesta.get("pacientes") or []
                 if isinstance(p, dict) and p.get("nombre")]
    if pacientes:
        salida["pacientes"] = pacientes
    if respuesta.get("censo"):
        salida["censo"] = [{k: c[k] for k in _CENSO_TENS if k in c} for c in respuesta["censo"] if isinstance(c, dict)]
    return salida


def _dotacion(cuerpo: dict, ahora: datetime) -> dict:
    """La dotación entera; a un TENS, solo su fila y `parcial`, para que el teléfono la sume a la que tiene guardada."""
    correo = correo_tens(cuerpo, ahora)
    if correo is None:
        return {"ok": True, "dotacion": dotacion.leer_dotacion()}
    propia = dotacion.usuario_de(correo)
    return {"ok": True, "dotacion": [propia] if propia else [], "parcial": True}


def _tens_sincronizar(cuerpo: dict, ahora: datetime) -> dict:
    """tensSincronizar con la sesión de Kaptus: sin una vigente, SESION_INVALIDA (aunque no se exija); con la de alguien
    que no es TENS en la dotación, NO_ES_TENS. Autor y nombre salen de la sesión y de MOVIL_USUARIOS."""
    from tens.servicio.sincronizar import Quien, sincronizar_como
    correo = ingreso.sesion_vigente(cuerpo.get("sesion"), ahora)
    if correo is None:
        return {"ok": False, "error": "SESION_INVALIDA"}
    if correo not in dotacion.tens():
        return {"ok": False, "error": "NO_ES_TENS"}
    ficha = dotacion.ficha(correo) or {}
    return sincronizar_como(Quien(correo, ficha.get("nombre") or ""), cuerpo, ahora)


def _historias(cuerpo: dict, ahora: datetime, entregados: list) -> dict:
    respuesta = acciones.historias(cuerpo.get("camas"), ahora, entregados)
    if rol_tens(cuerpo, ahora):
        return _para_tens(respuesta)
    # El diagnóstico es para la hoja de pacientes de Supervisión: exige su sesión (un correo declarado no basta) y que ese
    # sea su perfil en la app, el de su primera fila en la dotación.
    ficha = dotacion.ficha(ingreso.sesion_vigente(cuerpo.get("sesion"), ahora) or "")
    if not ficha or not ficha["rol"].startswith("SUPERV"):
        for p in respuesta.get("pacientes") or []:
            p.pop("diagnostico", None)
    return respuesta


def limite_por_origen(origen: str, ahora: datetime) -> "dict | None":
    """Revisión M3: cuenta toda petición por origen (también la cortada), como TENS con `tens.limite`, con clave
    propia `mp:o:` y el umbral MOVIL_LIMITE_PETICIONES_ORIGEN. Pasado, OCUPADO_REINTENTAR (sin auditar)."""
    from tens.servicio import acceso, limite
    ahora = acceso.a_ms(ahora)

    def dentro():
        limite.limpiar(ahora)
        clave = limite.clave("mp:o:", origen)
        maximo, ventana = settings.MOVIL_LIMITE_PETICIONES_ORIGEN
        cortar = limite.excedido(clave, ahora, maximo, ventana)
        limite.anotar(clave, ahora)
        return acceso.error("OCUPADO_REINTENTAR") if cortar else None

    return acceso.bajo_candado(dentro)


def hay_base_clinica() -> bool:
    return "rce" in settings.DATABASES


def procesar_post(cuerpo, ahora: datetime, origen: str = "") -> dict:
    if not isinstance(cuerpo, dict):
        return dict(PUERTA_CERRADA)
    accion = cuerpo.get("accion")
    if accion == "registrarLlaves":
        return dict(REGISTRO_CERRADO)
    token = cuerpo.get("token")
    if not (llaves.atiende_app(token) or llaves.de_estacion(token)):
        return dict(PUERTA_CERRADA)
    identidad = accion in _IDENTIDAD
    if not (llaves.de_estacion(token) if identidad else llaves.atiende_app(token)):
        return dict(TOKEN_INVALIDO)
    tens = _rechazo_tens(cuerpo, ahora, accion if isinstance(accion, str) else "")
    if tens:
        return tens
    hacer = _acciones().get(accion) if isinstance(accion, str) else None
    if (hacer is None or (accion in _SOLO_CON_SESION_EXIGIDA and not ingreso.sesion_exigida())
            or (accion in _SOLO_CON_CODIGO and not codigo.activo())
            or (accion in _SOLO_CON_HUELLA and not huella.activo())
            or (accion in _SOLO_CON_RESPALDO and not pc_respaldo.activo())):
        return {"ok": False, "error": "ACCION_DESCONOCIDA"}
    cortada = solo_lectura.corta_movil(accion)   # interruptor de solo lectura (bloque 4a; diseño 7.1, paso 2)
    if cortada:
        return cortada
    if not identidad and accion not in _SIN_SESION and (accion != "registrarEstacion" or llaves.modo_sin_llave()):
        falta = ingreso.revisar_sesion(cuerpo, ahora)
        if falta:
            return falta
        if accion in ACCIONES_CON_PASE and _pase_ajeno(cuerpo, ahora):
            return {"ok": False, "error": "SESION_INVALIDA"}
    if accion in solo_lectura.MOVIL_LECTURAS:
        with autoria.subiendo(_quien_sube(cuerpo, ahora)):   # la línea de AUDIT_LOG de historias e inventario
            return hacer(cuerpo, ahora, origen)
    try:
        with autoria.subiendo(_quien_sube(cuerpo, ahora)):
            if accion in ESCRIBEN_POR_SU_CUENTA:
                return hacer(cuerpo, ahora, origen)
            return indivisible.todo_o_nada(lambda: hacer(cuerpo, ahora, origen), espera_s=ESPERA_CANDADO_S)
    except (Ocupado, indivisible.BitacoraFallo):   # no quedó nada: el celular lo vuelve a mandar
        return {"ok": False, "error": "OCUPADO_REINTENTAR"}


def _quien_sube(cuerpo: dict, ahora: datetime) -> autoria.Sube:
    """La persona de la sesión, si el pedido trae una que vale (se exija o no); si no, lo que declara el teléfono."""
    con_sesion = ingreso.sesion_vigente(cuerpo.get("sesion"), ahora)
    if con_sesion:
        return autoria.Sube(con_sesion, True)
    return autoria.Sube(autoria.correo(js.o(cuerpo.get("correo"), cuerpo.get("rutAutor"))), False)


def _pase_ajeno(cuerpo: dict, ahora: datetime) -> bool:
    """Con la sesión exigida: un pase vigente que no es de la persona de la sesión. Un pase que no sirve sigue su
    camino (la acción responde SESION_PAUTAS o NO_AUTORIZADO, como Diego)."""
    if not ingreso.sesion_exigida():
        return False
    dueno = pases.correo_de(cuerpo.get("pase"), ahora)
    return dueno is not None and dueno != ingreso.sesion_vigente(cuerpo.get("sesion"), ahora)


def procesar_get(parametros: dict, ahora: datetime) -> dict:
    token, recurso = parametros.get("token"), parametros.get("recurso")
    if not (js.verdad(token) or js.verdad(recurso) or llaves.modo_sin_llave()) or not llaves.puerta_configurada():
        return dict(PUERTA_CERRADA)
    if recurso == "referencia":
        if not llaves.de_estacion(token):
            return dict(TOKEN_INVALIDO)
        return {"ok": True, "referencias": registros.leer_referencias()}
    if not llaves.atiende_app(token):
        return dict(TOKEN_INVALIDO)
    tens = _rechazo_tens(parametros, ahora, "dotacion" if recurso == "dotacion" else "leer")
    if tens:
        return tens
    falta = ingreso.revisar_sesion(parametros, ahora)
    if falta:
        return falta
    if recurso == "dotacion":
        return _dotacion(parametros, ahora)
    return registros.leer(js.o(parametros.get("desde"), ""), ahora)
